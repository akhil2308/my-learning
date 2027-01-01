# Context Engineering

*The skill that replaced "prompt engineering" once we started building agents: deciding what the model gets to see, at every step of a task.*

---

## In plain words

A model can only work with what is in front of it right now: the context window. That holds the instructions, the tool descriptions, fetched documents, the conversation so far, and every tool result. Context engineering is choosing what goes into that window, in what form and order, for the whole length of a task. Prompt engineering writes one good message; context engineering designs how information flows through a running system. Most of what makes an agent good or bad turns out to be this.

## Why it matters: the problem

Picture a LangGraph agent that triages support tickets. At step two it calls an internal orders API, and the tool hands back the full JSON payload: forty orders, every field, about twelve thousand tokens. That blob now sits in the transcript. At step three the model sees it again. At step four, again. Every later call pays for it, waits for it, and has to look past it to find the one order that matters.

By step nine, the agent quotes a shipping date from the wrong order. Nothing is broken in the code. The model had too much noise in front of it and latched onto the wrong piece. It is a context problem, not a model problem, and it shows up in every production agent: coding agents, research agents, supervisor graphs, long chats with memory.

The premise comes from `../foundations/context_windows.md`: **context is a finite and degrading resource**, an attention budget. Long contexts don't just cost more, they get worse, an effect called context rot. So every token earns its seat. Each one costs money, because it is re-sent every step (see `../inference/cost_engineering.md`), each one dilutes attention, and each one is something the model might latch onto wrongly, like a stale result or a poisoned web page.

## How it works

Think of the context as a bill with line items. Here is the shape of it.

```
context = system rules + tool schemas + memory + retrieved knowledge
        + transcript + tool results + current task
each line item: is it needed NOW, at this fidelity, at this position?
```

The first line lists everything that can enter the window. The second is the question you ask of each item: is it needed now, in full or as a summary, and is it in the right place?

Walk the ticket agent through it. The system rules are needed every step, so they stay near the top. Tool schemas stay, but only for the tools this node uses. The orders result is needed, but not at full fidelity, so an extraction step at the tool boundary keeps the three fields of the one relevant order. Twelve thousand tokens become about two hundred. Older turns get compacted into a short structured summary that keeps the ticket and customer IDs exactly. The task is restated at the very end, where attention is strongest.

*Pause here: why filter the tool result at the boundary instead of asking the model to ignore the noise?*

Because the boundary is where you pay once. Let the blob in, and you pay for it every later step while trusting the model to ignore it every time.

## The mental model

Think of a surgeon's tray. A good scrub nurse lays out exactly the instruments this operation needs, in order, not the whole supply room "just in case". Something unusual gets fetched when asked for. Used gauze gets cleared. The patient's chart hangs on the wall, ready to look up.

The tray is the context window. The instruments are the tools and documents for this step. Fetching on request is just-in-time loading. Clearing gauze is compaction. The chart on the wall is externalized state in a file or database. The nurse is you, the context engineer.

Where it breaks: a surgeon simply ignores an instrument they don't need. A model doesn't. Anything on the tray can pull its attention, so clutter makes it worse, not just slower.

## The techniques, from simple to deep

Most of these you know from other docs. Context engineering is seeing them as one discipline.

**Curate the inputs.** The simplest one: let in only what the task needs. That means retrieval over stuffing, fetching and reranking the top few chunks instead of pasting every document (see `../rag-guide.md`). It means just-in-time loading, fetching things when needed, often through a tool, instead of preloading in case. And it means a minimal tool set per node, since every extra schema costs tokens and makes tool choice harder, the selection tax in `../building/tool_use.md`.

**Distill at every boundary.** Boundaries are where bloat gets in. Summarize or truncate tool outputs before they enter the transcript. Have sub-agents report in structured schemas, not prose dumps. Turn documents into relevant extracts. Filter once at the door instead of paying every step after.

**Compact over time.** The compaction pattern from `../building/agent_memory.md` has three parts: structured state kept losslessly, a lossy summary of older turns, and the most recent turns kept word for word. Long-horizon agents live or die on this.

**Isolate with sub-agents.** A subtask gets a fresh, empty window. It does its messy exploration there, and only the distilled result comes back to the parent. This **context isolation is the strongest argument for multi-agent architectures**, stronger than the "org chart" story people usually tell (see `../building/agent_architectures.md`).

**Position deliberately.** Models attend best to the start and end of a context and worst to the middle, the U-shaped curve in `../foundations/context_windows.md`, and prompt caching only reuses an exact prefix. So: stable content first to keep the cache warm, rules early, evidence in the middle, the task restated last.

**Externalize state.** Use the file system, a database or a scratchpad as extended memory. The agent writes intermediate results out of context and reads them back on demand, like notes to itself or a plan saved as a file. Context holds pointers and the working set, not the archive.

*Pause here: if you write state to a file, haven't you just moved the problem?*

Not quite. The file costs nothing until read, and the agent reads only the part it needs. In context, it would cost tokens and attention every step.

**Trust-tier what enters.** The deepest one, because it is security. Tag retrieved, web and tool content with its provenance, meaning where it came from. Untrusted tiers must not trigger consequential actions without a gate, such as human approval. `../llm_agent_security.md` has the threat model; the point here is that security is a context-engineering concern too.

## The failure modes, by name

Name these in code reviews.

**Context pollution** is the ticket-agent bug: one giant raw tool dump early on poisons every later step. It is the single most common agent bug.

**Context clash** is stale earlier state contradicting fresh data, and the model may pick either. Supersede explicitly: update the structured state instead of just appending.

**Instruction burial** is a critical rule at token forty thousand of a hundred-thousand-token transcript. Rules live in the system zone, restated if needed, not in the flow.

**Compaction amnesia** is a summary that dropped the one ID that mattered. IDs, numbers and decisions go in the lossless ledger.

**Poisoned persistence** is bad content written into memory or state that replays forever (see `../building/agent_memory.md`).

Imagine it is 2 a.m. and an agent that worked for weeks starts refunding the wrong customers. A week ago, a malformed tool result was saved to long-term memory, and every session since has loaded it. The fix is in what you allow into memory, not in the prompt.

## Making it engineering, not folklore

**Look at your contexts.** Regularly read the full rendered prompt at each agent step, which means your tracing must capture them (see `../quality/llm_observability.md`). Most fixes are obvious once you see what the model saw.

**Measure it.** Track tokens per step across a task, the bloat curve. Track context share by category, such as tools versus transcript versus retrieval. Track cache-hit rate. And plot eval scores against context size to find your own rot threshold (see `../quality/evals.md`).

**Review context architecture like schema design.** Per agent, decide and write down what enters state, at what fidelity, who compacts, and what persists. This doc plus your habit of an architecture markdown file for the SupervisorNode is the practice.

## Practice rep (50 min, pass/fail)

Fifty minutes, pass or fail. You need Python, an API key, and either LangGraph or a plain hand-written loop. You will rebuild the ticket agent from this doc, watch context pollution happen, fix it at the boundary, and then write your first context bill. Write predictions in `context_lab.md` before each run.

1. **Pollution, then distillation, 20 minutes.** Build a ticket agent whose orders tool returns forty fake orders with every field, around twelve thousand tokens of JSON. Give it a nine-step task that ends with "what's the shipping date for this customer's latest order?", where several other orders have similar-looking dates. Log the input tokens at every step; that's your bloat curve. Run it five times and count wrong shipping dates. Then add an extraction step at the tool boundary that keeps only the three fields of the relevant order, and run five more times. Predict the step-nine input tokens and the number of wrong answers for both versions first.
2. **Instruction burial, 15 minutes.** Take a long transcript, tens of thousands of tokens of realistic filler, and put one rule in its middle: "always start your reply with the ticket ID". Run five times and count how often the reply follows it. Then move the rule into the system zone and restate the task at the very end, and run five more. Predict both compliance counts.
3. **Write the context bill, 15 minutes.** Render the full prompt your agent sent at step five of part 1, before the fix. Measure what share of it is system rules, tool schemas, transcript, tool results and the current task. Write a short bill in `context_lab.md`: each line item, its share, and for each one whether it was needed now, at this fidelity, in this position.

**Pass:** predictions written first. Both bloat curves are logged, and after the fix the tool-result share at step nine is small instead of the biggest line item. The distilled version gives the right shipping date in five runs out of five. Part 2 reports both compliance counts honestly, with the rules-first, task-last version at least as good as the buried one. The context bill names the biggest line item and one concrete change for it.

**Fail:** any prediction skipped, a "fix" in part 1 that tells the model to ignore irrelevant orders instead of filtering at the boundary, or a context bill written from memory instead of from the rendered prompt.

## Self-check (5 questions, answers at bottom)

1. Why filter a tool result at the boundary instead of asking the model to ignore the noise?
2. What is context isolation, and why is it called the strongest argument for multi-agent architectures?
3. In what order should you position stable content, rules, evidence and the current task, and why?
4. What are context clash and compaction amnesia, and what is the fix for each?
5. An agent that worked for weeks starts refunding the wrong customers at 2 a.m. What is the likely cause, and where is the fix?

---

<details><summary>Answers</summary>

1. Because the boundary is where you pay once. Let the blob in, and you pay for it in money, latency and attention on every later step, while trusting the model to ignore it every time. A model doesn't ignore clutter the way a person does.
2. A subtask gets a fresh, empty window, does its messy exploration there, and sends back only a distilled result. The parent's context stays clean. That protection of the attention budget is a stronger reason for sub-agents than the org chart story.
3. Stable content first, so the prompt cache, which only reuses an exact prefix, stays warm. Rules early, evidence in the middle, and the task restated at the end. Models attend best to the start and end of a context and worst to the middle.
4. Context clash is stale earlier state contradicting fresh data, and the model may pick either; you fix it by superseding, updating the structured state instead of appending. Compaction amnesia is a summary that dropped the one ID that mattered; you fix it by keeping IDs, numbers and decisions in a lossless ledger.
5. Poisoned persistence. A malformed tool result was saved to long-term memory, and every session since has loaded it. The fix is in what you allow into memory, not in the prompt.

</details>

## Related

- `../foundations/context_windows.md` is the physics of context.
- `../building/agent_memory.md` and `../building/agent_architectures.md` are the mechanisms.
- `../inference/cost_engineering.md` is the bill.
