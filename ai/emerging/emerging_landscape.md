# The Emerging Landscape (mid-2026 snapshot)

*A map of the ideas rising right now: enough on each to recognize it, place it, and know when to dig deeper.*

---

## In plain words

The AI field moves fast, and every month brings new names. This doc is a map, not a manual. For each idea it says what it is, where it fits, and whether it should change how you build today. It is deliberately a dated snapshot, to be pruned about every six months, because claims in this field go stale quickly. Ideas that grow up get their own doc. Ideas that fizzle get deleted.

## Why it matters: the problem

Say your team is planning the next version of your agent platform. In one week, someone wants to rebuild every integration around a new agent-to-agent protocol, someone wants every call on a reasoning model, and someone says retrieval is dead because context windows hit a million tokens. Each sounds plausible. Without a map, you either chase all of them and burn a quarter, or dismiss all of them and miss the one that matters.

You need a quick way to sort the news: already standard, real but early, or still a demo. This doc does that sorting, and it feeds two practical places: your cost and routing table in `../inference/cost_engineering.md`, and your architecture defaults in `../building/agent_architectures.md`.

## How it works

Every item gets the same three questions. Does it change my routing or cost table? Does it change my architecture defaults? Is it still just a demo?

Run one through. Take agent-to-agent protocols, the class Google's Agent2Agent, or A2A, belongs to. Routing and cost: no change. Architecture defaults: not yet, since adoption is early and most of your agents talk inside one system anyway. Demo: past it, but not a standard. Verdict: watch it, don't bet the architecture on it.

Now the Model Context Protocol, or MCP. It changes architecture defaults today, because it is how your agents should reach tools. It has graduated into its own doc, `mcp.md`.

*Pause here: why revisit this doc quarterly instead of just reading the news?*

Because the news says what is new, not what changed for you. The three questions force each item to show up as a concrete change in your tables and defaults, or get cut.

## The mental model

Think of the weather radar on a pilot's screen. It doesn't show the whole atmosphere, only the systems that matter for your route: storms overhead, storms forming far away, and storms breaking up. You check it before each flight, not once a year.

Storms overhead are ideas that already change how you build, like agents and MCP. Storms forming are early trends you watch, like agent-to-agent protocols and agent payments. Storms breaking up are hype that fizzled, which you delete. Checking before each flight is the quarterly skim, and your flight plan is your routing table and architecture defaults.

Where it breaks: weather doesn't care what you do. AI trends partly depend on what builders adopt, so a "forming" idea can become standard suddenly once a few big players commit.

## The currents, from simple to deep

There are three currents. Agentic systems are the center of gravity. Model-side currents change what models can do and cost. Practice-side currents change how teams build and govern.

### Agentic everything: the center of gravity

**Agents as the deployment unit.** The industry moved from "chat with a model" to "delegate a task to an agent": long-running, tool-using, checkpointed tasks. The durable ideas live in `../building/agent_architectures.md`; this is their moment.

**Multi-agent orchestration going mainstream.** The single do-everything agent is giving way to an orchestrator with specialist teams, the microservices moment for agents. It brings every consequence your `system-design/` folder predicts: handoff contracts, tracing, and failure isolation.

**Agentic coding as the proving ground.** Command-line and IDE agents, the Claude Code class of tools, now do multi-file, test-driven tasks lasting hours. Their pattern of a verify loop, tools and checkpoints is the template other domains copy. The skill shift is from writing code to **specifying, reviewing and evaluating agent work**.

**Computer-use agents.** Models operate a graphical interface through screenshots and clicks. It is the universal but slow fallback where no API exists. An API or MCP server always beats pixels when available, and reliability is still the gating factor.

**Agent interop protocols.** MCP covers agent-to-tool connections and has won (see `mcp.md`). A2A-class protocols cover how agents from different vendors discover each other and delegate. They are earlier on the adoption curve: watch, don't bet the architecture yet.

**Agent commerce and payments.** Agents transacting, for example paying for API calls or making purchases, with spend controls and delegated authority. Protocols are emerging, such as Google's Agent Payments Protocol and the Agentic Commerce Protocol from OpenAI and Stripe. The core issue: autonomy stops at the till. Early but inevitable. Treat it as budgets, allowlists and confirmation gates, the thinking of `../llm_agent_security.md` applied to money.

### Model-side currents

**Test-time compute and reasoning models.** The second scaling axis, spending more compute per query at inference time. Own doc: `reasoning_test_time_compute.md`.

**The small language model renaissance.** Distilled models of roughly one to eight billion parameters handle the volume tier. The slogan: frontier models design, small models execute (see `../training/model_architectures.md`).

**Open-weight pressure.** Strong open models from the DeepSeek, Qwen and Llama lineages, with heavy momentum from Chinese labs, keep shrinking the gap between frontier and free. Recheck build-versus-API and your routing tables quarterly (see `../inference/cost_engineering.md`).

**Native multimodality, or any-to-any.** Text, images, audio and video in and out of one model, including voice-native agents. Architecture: `../training/model_architectures.md`.

**Long-context economics.** Hybrid models mixing attention with state-space model layers are making million-token-class context fairly cheap. A state-space model, or SSM, carries a fixed-size running state instead of attending to every past token, so it scales better with length. This pressures retrieval-augmented generation, or RAG, but doesn't replace it: **retrieval is about quality and freshness, not just fitting things in** (see `../foundations/context_windows.md`).

*Pause here: if a model can read a million tokens cheaply, why keep a RAG pipeline?*

Because a big window still suffers context rot, still costs per token, and only knows what you put in it. Retrieval picks the right, current pieces; a big window is just a bigger tray.

### Practice-side currents

**Context engineering as a named discipline.** Curating what enters the window across a whole task. Own doc: `context_engineering.md`.

**Agent memory as a product surface.** Persistent, user-visible, cross-session memory is shipping in major assistants, so the three-kind memory taxonomy and memory-poisoning risks are mainstream concerns (see `../building/agent_memory.md`).

**Evals and governance becoming industrial.** Enterprises judge models on reliability under their own constraints, not benchmark scores. Regulation in the EU AI Act era pushes audit trails, logging and risk classification, so your observability stack in `../quality/llm_observability.md` doubles as compliance infrastructure.

**Automated prompt and agent optimization.** A model guides the evolution of prompts and agent scaffolds against an eval metric, in the DSPy and GEPA lineage. It makes "the eval is the asset" literal: given a good metric, the artifact optimizes itself (see `../building/prompt_engineering.md`).

**The experience-learning thesis.** The most speculative current: agents improving from their own interaction outcomes, through reinforcement learning on real tasks instead of static data. It is the research direction behind self-improving agents. In production today, the reality is the eval flywheel, done by hand.

Imagine review time comes and half these items haven't moved in six months. That is the signal to cut them. A map that only grows becomes the noise it was meant to filter.

## How to use this doc

Skim it quarterly. For each item, ask the three questions: does it change my routing or cost table, does it change my architecture defaults, and is it still just a demo? Promote items that graduate into their own doc, and delete items that fizzle.

Last reviewed: **2026-07**.

## Practice rep (50 min, pass/fail)

Fifty minutes, pass or fail. This is the quarterly review done for real, plus one small experiment so at least one verdict rests on your own numbers. You need an API key for one frontier model and one small model. Write everything in `landscape_review.md`.

1. **Triage, 20 minutes.** Take eight items from this doc, at least two from each current. For each, answer the three questions in one line apiece: does it change my routing or cost table, does it change my architecture defaults, is it still just a demo? Give a verdict of adopt, watch or cut, and one sentence of evidence from your own work or a primary source such as release notes or a spec, not a headline.
2. **Test one claim, 20 minutes.** Pick the small language model claim, that small models execute while frontier models design. Take fifteen volume-tier tasks from your own work, like field extraction or classification, with known answers. Predict the accuracy gap first, then run them on a small model and a frontier model, and log accuracy, latency and cost per task.
3. **Prune the map, 10 minutes.** Write the changes you would make to this doc: which items to cut, which to promote into their own doc, and which entry in your routing table or architecture defaults changes because of part two.

**Pass:** all eight items have three answers, a verdict and a piece of evidence that isn't a headline. Part two has a prediction written before the run and a logged comparison of accuracy, latency and cost. Part three names at least one concrete change, even if that change is "nothing moves, and here's why", tied to your part-two numbers.

**Fail:** any verdict without evidence, a part-two comparison that reports accuracy alone, or a review that only adds items and cuts none without saying why.

## Self-check (5 questions, answers at bottom)

1. What are the three questions you ask of every item on the map?
2. Why is the Model Context Protocol treated as standard, while agent-to-agent protocols are still "watch"?
3. If a model can read a million tokens cheaply, why keep a retrieval pipeline?
4. What is the skill shift that agentic coding brings?
5. Why does a map like this need pruning, and how often?

---

<details><summary>Answers</summary>

1. Does it change my routing or cost table? Does it change my architecture defaults? Is it still just a demo?
2. MCP already changes architecture defaults: it's how your agents should reach tools, and it has won for agent-to-tool connections. Agent-to-agent protocols are past the demo stage but early on adoption, and most agents talk inside one system anyway, so you watch them and don't bet the architecture yet.
3. A big window still suffers context rot, still costs per token, and only knows what you put in it. Retrieval is about quality and freshness, picking the right and current pieces, not just fitting things in.
4. From writing code to specifying, reviewing and evaluating agent work. The verify loop, tools and checkpoints of coding agents are the template other domains copy.
5. Claims in this field go stale fast, so it's a dated snapshot, skimmed quarterly and pruned about every six months. Ideas that grow up get their own doc, and ideas that fizzle get deleted, because a map that only grows becomes the noise it was meant to filter.

</details>

## Related

- Every doc in `emerging/`.
- `../inference/cost_engineering.md` and `../building/agent_architectures.md` absorb most of the practical fallout.
