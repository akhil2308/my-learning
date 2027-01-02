# Agent memory

## The short version

A language model remembers nothing between calls. Whatever seems like memory is your program putting earlier information back into the input.

Agent memory is the set of decisions about that: what to keep, where to keep it, when to bring it back and when to change or delete it.

The hard part is not storage. Any database can hold text. The hard part is choosing what is worth keeping and fetching the right piece at the right moment, without filling the limited input with noise or preserving things that are wrong.

## The problem it solves, and where you meet it

A user tells your assistant on Monday, "we deploy to the Mumbai region, and never suggest anything that needs downtime." On Thursday the assistant proposes a plan with a ten minute outage.

The wrong instinct is to save every conversation and search it. Do that and on Thursday the search returns a long discussion about downtime from some other project, but not the one sentence that was a standing rule.

The real issue is that different kinds of information need different handling. A standing constraint should be present every single time, not retrieved by luck. A past event should be found when relevant. The state of the current task belongs in the current run.

So the fix is to extract the durable preference when it is stated, store it in a small profile that is always included, record where and when it came from and let the user see and correct it.

Then in March the team moves to another region. If your memory only ever adds, it now holds two contradicting facts and picks whichever the search happens to return. So updating and retiring are as necessary as saving.

You meet this in assistants, coding agents, support bots and any task that spans more than one sitting.

The judgment this buys is to tell apart something the model never received from something it received and did not follow. Both look like forgetting, and they have completely different repairs.

## How it works

Follow one turn.

A message arrives. Your program gathers what the model should see: the instructions, any standing facts about this user, relevant pieces fetched from storage, the recent conversation, the state of the current task and the new message.

The model replies. It can only use what was in that bundle or learned in training.

Afterwards, or during the turn through a tool, something decides whether anything is worth writing. It might be the model calling a "remember this" tool, or a separate process that reads the conversation later and extracts facts.

Next time, some of those writes are read back in.

So memory has four operations: write, read, update and delete. Systems that fail usually do the first two and neglect the others.

Writing while the user waits is simple and the fact is available at once, but it adds delay and relies on the model noticing in the moment. Writing in the background is cheaper for the user and can look over the whole conversation, but the fact may not be there for a few seconds or minutes.

Reading can be automatic, where your code fetches before every turn, or on request, where the model searches when it thinks it needs to. Automatic reading is reliable and may waste space. Reading on request saves space and fails when the model does not realise there is something to look up.

## The picture to hold in your head

Think of a good doctor with many patients.

On the front of your file is a short box: allergic to this, takes that medicine. She reads it every time. That is the always included profile.

Behind it are dated notes of past visits, which she looks through when today's complaint suggests it. That is retrieved history.

Her medical knowledge is not in your file at all. That is what the model learned in training, plus reference material.

Her clinic's procedure for taking blood pressure is a routine, not a fact about you. That is procedural memory.

And what is on her mind right now, this appointment, is working memory. It does not survive unless she writes something down.

What the picture gets right is that a few critical things are always in view, the rest is looked up and notes need dates and authors. Where it breaks is judgment: a doctor doubts a note that looks odd. A model tends to believe whatever is placed in front of it, including a note that someone planted.

## The types, from simple to deep

A research paper on language agents, known as CoALA, borrowed terms from cognitive science that are now widely used. It describes working memory for the current decision, and long term memory that is episodic, semantic and procedural.

### Working memory

The information in use right now: the goal, recent messages, tool results and notes on progress. In practice it is mostly the context window plus the structured state your program keeps.

Manage it by keeping tool results short, summarising older turns and keeping exact values, such as identifiers and decisions, in structured fields rather than in a summary that may blur them. In LangGraph, the graph state and its saved checkpoints play this role for a single thread.

The cost of neglect is long runs that drift or overflow.

### Conversation history

The raw record of what was said. The simplest approach keeps the last several turns. A better one keeps recent turns word for word and a running summary of older ones.

Keep the raw log even if the model sees a summary, because summaries lose detail and you may need to rebuild them. The cost of a summary is that an error in it persists.

### Semantic memory

Facts about the world and the user, not tied to one occasion: the region, the preferred language, that a service is owned by a particular team.

Two shapes work well. A profile is a small structured record that is updated in place and always included. It is easy to inspect and cannot contradict itself if each field has one value. A collection is many small facts searched when needed. It grows without limit and needs merging and expiry.

Put constraints and preferences that must never be missed in the profile. Put the long tail in the collection.

### Episodic memory

Records of particular events: last time this alert fired, we restarted the consumer and it did not help.

It is valuable for agents that repeat similar tasks. Store the situation, what was done and how it turned out. The outcome is the important part; without it the agent may copy a past mistake. The cost is retrieval: finding a past case that is truly similar is harder than finding similar words.

### Procedural memory

How to do things: instructions, playbooks, skills and the agent's own code. The paper also counts knowledge built into the model's weights.

Most of this should be written and reviewed by people and versioned like code. An agent that rewrites its own instructions can improve, or can quietly degrade, so treat any self written procedure as a proposed change that needs review and a test.

### Retrieval and ranking

Similarity search alone is a weak way to recall. Filter first by user, project and permission. Then combine similarity with recency and importance. A fact stated yesterday should usually beat a conflicting one from a year ago.

Store with each memory its source, its time, who it is about and whether the user stated it or the system inferred it. An inferred guess should never carry the weight of a stated fact.

### Updating and forgetting

When a new fact arrives, compare it with what is stored. It may be new, a duplicate, a replacement or a contradiction you cannot resolve. Replace or mark the old one as superseded. Do not simply append.

Deletion is a requirement, not a nicety. People will ask you to forget, and privacy law in many places gives them that right. Deletion must reach the original text, summaries made from it, search indexes and caches. Design for that on the first day, because tracing what came from where afterwards is very hard.

### Memory poisoning

Anything written into memory will be read as trustworthy later. If an attacker can influence what is written, the effect lasts across sessions.

Researchers showed an attack, called MINJA, in which an ordinary user, using only normal queries, planted records in an agent's shared memory that were later retrieved for other queries and steered the agent's behaviour.

The defences are boundaries. Do not share memory between users by default. Do not write instructions found in documents, web pages or tool results into memory as if they were the user's wishes. Record the source of every entry, validate before writing, let users view their memories and be able to remove everything derived from a bad source.

## What to do with this, and when to ignore it

The design I would start with is modest.

Keep the current task in structured state. Keep the conversation log, with a summary of older parts. Add a small profile per user with a handful of fields, always included. Only then add a searchable collection of facts, and only with a measured need.

Make memory visible to the user, with edit and delete. It builds trust and it is your best bug detector.

Be selective about writing. Store what will still matter later: preferences, constraints, decisions and outcomes. Do not store passwords, tokens or sensitive personal details just because they appeared.

Treat memory as data when you put it in the prompt. Label it as remembered information with its date, not as instructions.

Test memory directly. Write cases such as: state a fact, change it later, ask again. State something private as one user and try to retrieve it as another. Ask to forget, then check every store.

Watch the cost. Every remembered item included in a prompt is paid for on every turn and competes for the model's attention.

The qualifier: if each task is independent, such as translating a document, you need no long term memory at all. If the facts already live in your database, query it at the time of use. Copying them into a memory store creates a second version that goes stale.

## Scenarios where this pays off

### A stated constraint is ignored

The symptom is advice that breaks a rule the user gave last week. The first check is whether the rule was in the prompt. If it was not, the write or the read failed, and a standing rule belongs in the profile. If it was there, the problem is how it is presented or what contradicts it.

### Old facts keep returning

The symptom is the assistant using a setup the team abandoned. The mechanism is append only memory with no superseding. The fix is to update on contradiction and rank by time.

### One user sees another's detail

The symptom is a name or project appearing for the wrong person. The mechanism is retrieval without a strict user filter, or a shared store. The fix is to enforce scope in the query itself and test it with two accounts.

### A forgotten thing comes back

The symptom is that a deleted fact reappears. The mechanism is that it survives in a summary or an index. The fix is to record the origin of derived items and delete or rebuild them all.

### Long sessions lose the plot

The symptom is a coding agent repeating work it had finished. The mechanism is that early decisions were summarised away. The fix is a progress file or structured state holding decisions and completed steps, reread at the start of each round.

## Questions to answer out loud

Why is saying "the model forgot" usually inaccurate?

Pause and answer.

The model keeps nothing between calls. Either the information was never put into this call's input, or it was there and was not used. Inspecting the actual prompt tells which.

What belongs in an always included profile, and what belongs in a searched collection?

Pause and answer.

Few, stable and critical items such as constraints and preferences go in the profile, because they must never depend on search. Numerous situational facts go in the collection.

What happens if memory only appends?

Pause and answer.

Contradictions and duplicates pile up, retrieval returns stale facts by chance and quality falls as the store grows.

How does memory poisoning differ from ordinary prompt injection?

Pause and answer.

It persists. A malicious entry written once can affect later sessions and possibly other users, long after the original input is gone.

What does deleting a memory actually involve?

Pause and answer.

Removing the source record and everything derived from it, including summaries, embeddings, indexes and caches, which requires knowing where each item came from.

## The practice problem

Take under an hour. Build a tiny memory for a command line assistant using a single database table holding the user, the fact, the source, the time and whether it is superseded.

Write five test conversations, including one where a fact changes and one where a second user asks about the first user's fact.

Before running them, write down which you expect to fail.

Then run them, and print the exact prompt sent for each answer.

You pass if predictions came first, the changed fact shows only its new value, the second user gets nothing and you can point to the prompt that proves each result. You fail if you judged by the reply alone without reading the prompt, or if the old value still appears.

## The thirty-second version

Models keep nothing between calls, so memory is what your program writes and puts back. Working memory is the current task, semantic memory holds facts, episodic memory holds past events with outcomes and procedural memory holds how to act. Keep critical constraints always in view and search for the rest. Update and delete, do not only append. Scope strictly by user, record sources and treat anything written to memory as a possible attack that persists.

## Sources, for reading, not listening

- Sumers and others, Cognitive Architectures for Language Agents, CoALA: https://arxiv.org/abs/2309.02427
- Dong and others, Memory Injection Attacks on LLM Agents via Query-Only Interaction, MINJA: https://arxiv.org/abs/2503.03704

Connected docs in this section: 07-agents/01_what_an_agent_is.md, 07-agents/04_harness_engineering_and_long_running_agents.md, 06-building/01_prompting_and_context_engineering.md, 06-building/04_vector_search_and_indexes.md, 09-safety/01_prompt_injection_and_agent_security.md, 09-safety/04_governance_and_regulation.md
