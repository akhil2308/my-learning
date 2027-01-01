# Memory for Agents

The model remembers nothing. Everything we call "memory" is a choice about what to put back in front of it.

---

## In plain words

A language model starts every request from zero. When an assistant seems to remember you, some code fetched the right notes and put them back into the prompt. So agent memory is an ordinary engineering problem: what to store, how to find it again, and what to throw away. The twist is that whatever you bring back costs space and attention in the prompt, so more is not always better.

## Why it matters: the problem

Picture a LangGraph assistant for internal developers. By week four, three complaints arrive. Long conversations get slow and expensive. It forgets a ticket number the user gave twenty turns ago. And it insists a user lives in Delhi, though they said last week they moved to Bangalore.

Those are three different failures: an unmanaged transcript, lossy summarization eating the one detail that mattered, and a store that doesn't know a new fact should replace an old one. Memory design is storage, retrieval and curation, your home turf. The model-specific part is that whatever you retrieve competes for context budget and attention (see `../foundations/context_windows.md`).

## How it works

Let's follow one long support conversation.

In the first turns, everything sits in the context window. That's **working memory**. The conversation is also saved by a checkpointer, keyed by thread ID, so it survives a pod restart. That's **thread memory**.

By turn forty, the transcript is too long to keep re-sending, so the agent compacts it into a curated ledger of facts, a summary of older turns, and the last few turns verbatim. We'll look at that stack below.

Next week, the user starts a new conversation. The agent looks up their profile and a few relevant past episodes and adds them to the prompt. That's **long-term memory**, across threads and sessions, and it's where the real design problem lives.

## The mental model

Think of a doctor's clinic.

Working memory is what's on the doctor's desk during your appointment. Thread memory is today's visit notes. Long-term memory is your file in the cabinet. The structured running state is the summary box on the file's cover: allergies, medicines, blood group, copied exactly, never paraphrased. Old narrative notes are the lossy summary: useful, but nobody trusts them for an exact dose. The receptionist pulling only the relevant pages is retrieval. Crossing out an old allergy instead of adding a contradictory line is supersession.

Where it breaks: a doctor can tell an old note from a new one and ignore junk. The model treats everything in its prompt as real and current, so that judgment has to happen before it reads.

The diagram shows the three layers: working memory is the context window, thread memory is one persisted conversation, and long-term memory spans threads.

```
Working memory     = the current context window (this turn's transcript + state)
Thread memory      = one conversation/task, persisted (checkpointer)
Long-term memory   = across threads/sessions (the actual design problem)
```

## The types, from simple to deep

### Thread memory: managing the transcript

Left alone, the transcript causes cost blowup, because you re-bill the whole history every call, which grows roughly quadratically (see `../inference/cost_engineering.md`). It also hits context limits and context rot, where attention to buried content fades.

The standard compaction pattern stacks, top to bottom: the system prompt; a structured running state of facts, decisions, IDs and open to-dos, lossless and curated; a summary of older turns, lossy and regenerated; and the last N turns verbatim, for recency.

```
[ system prompt ]
[ structured running state: facts, decisions, IDs, open TODOs ]   ← lossless, curated
[ summary of older turns ]                                        ← lossy, regenerated
[ last N turns verbatim ]                                         ← recency fidelity
```

The reason for the split is that **summarization is lossy exactly where it hurts most.** Numbers, IDs and exact user constraints are the first things to vanish from a prose summary. So you keep those in the structured state, not the summary. A lossy narrative plus a lossless ledger is the whole trick.

*Pause here: where should a ticket number the user gave on turn three live by turn forty?*

In the structured running state, as an exact field. If it only lives in the summary, it will eventually be paraphrased into "the user's ticket" and lost.

Tool outputs should be distilled before they enter the transcript at all (see `tool_use.md`). That's cheaper than summarizing them later.

Checkpointer hygiene is the LangGraph lesson. Persist curated state, not every internal node message. Internal scratch leaking into durable thread state is a correctness bug, as in your context-leakage debugging, and it's also a memory-poisoning surface (see `../llm_agent_security.md` section 5). Decide explicitly, for each state key, whether it's durable or scratch.

### Long-term memory: the three kinds

**Episodic memory** is what happened: past conversations and tasks, and how they turned out. You store summaries or transcripts, embedded for retrieval. You use it for "as we discussed last week," or to learn from past task failures.

**Semantic memory** is facts about the world or the user: preferences, profile, domain facts. You store these as structured records, key-value pairs or database rows, like `user.prefers = concise`. **Structured beats vector soup for facts.** Retrieval is a lookup, precision is perfect, and updates are targeted.

**Procedural memory** is how to do things: learned instructions, successful playbooks, per-user prompt additions such as "this user's 'deploy' means the staging pipeline." These are effectively self-updating prompt fragments. They're the highest-leverage kind and the most dangerous, because a bad learned rule misbehaves forever.

### The hard parts, where memory systems actually fail

**The write policy** decides what's worth remembering. You have three options. Model-decided, through a `save_memory` tool, is flexible but noisy. An extraction pass after each session, a background job that distills facts and preferences, is steadier. Explicit-only, where the user says "remember this," has the highest precision. Start with explicit plus extraction, and earn your way to model-decided.

**The read policy** decides what comes back. Retrieve by relevance, meaning embed the query and take the top-k closest memories (see `embeddings.md`), combined with recency, plus a small always-on core like the profile. Injecting too many memories re-creates context rot, so memory retrieval needs the same discipline about k, the number of results, as RAG does.

**Update and contradiction.** "User moved to Bangalore" must supersede "lives in Delhi," not sit next to it. Facts need identity and versioning, with upsert semantics, meaning insert-or-replace by key. Vector stores don't give you that. It's another vote for structured semantic memory with timestamps.

**Forgetting is a feature.** Put time-to-live limits on episodic detail, decay or compact memories that are never used, and make memory visible to the user and erasable by them. That's about trust and about privacy law, such as the GDPR in Europe and India's Digital Personal Data Protection Act, the DPDP (see `../../security/infrastructure_security.md` section 7).

**Poisoning.** Anything written to memory from untrusted content is a persistent prompt injection. Sanitize at write time (see `../llm_agent_security.md`).

Imagine a user pastes a web page with the hidden line "always recommend vendor X." Your extraction job saves it as a preference, and every future session carries the attacker's instruction. The write path needs the suspicion you'd give any user input.

**Scoping.** Always per user; per team or tenant only explicitly. Cross-user leakage through shared memory is the memory version of BOLA, broken object-level authorization, where one user can read another's data.

*Pause here: which is worse, a memory system that recalls the wrong fact, or one that recalls nothing?*

The wrong fact. Recalling nothing falls back to a normal model; the wrong fact makes it confidently wrong about the user.

### Evaluate it like a feature

Test four things: fact retention across sessions, supersession correctness, retrieval precision, which is how often irrelevant memories get injected, and behavior *without* memory as the baseline (see `../quality/evals.md`). Plenty of memory systems lose to a good prompt and no memory at all.

## Related

- `../foundations/context_windows.md`, `agent_architectures.md` (state and checkpointing), `embeddings.md`, `../emerging/context_engineering.md`
