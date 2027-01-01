# Context Windows & Long Context

*Advertised context is not effective context.*

## In plain words

A model has no memory between requests. Everything it can use has to be handed to it in one bundle: the system prompt, the chat history, retrieved documents, tool results, and what it has written so far. That bundle is the context window, the model's whole working memory. Marketing says "a million tokens", but the model reads the start and end of a long bundle well and gets sloppier in between. Long context is real; useful context is smaller.

## Why it matters: the problem

Picture a LangGraph support agent. Each turn it calls tools that return full JSON payloads from your internal API. By turn twenty the transcript is eighty thousand tokens. Your bill climbs, because a stateless API re-sends and re-bills the whole conversation every turn. Time to first token creeps up, because the model reads all of it before saying anything. And answers quietly get worse: the agent quotes an order status from a stale tool result in turn four instead of the fresh one in turn nineteen.

Nothing crashed. You filled the model's desk with junk. That is why context management shows up in retrieval pipelines, agent memory, prompt caching and sub-agent design.

## How it works

Follow that agent's request.

First, the window is a hard limit on total tokens per request, **input and output together**. Exceed it and your stack either errors or silently truncates. Know which one yours does: silent truncation causes the weirdest bugs, because the model never saw the part that got cut.

Second, cost follows what you send. On turn twenty you pay for all twenty turns again, so a chat's cumulative cost grows roughly with the square of the number of turns unless you cache or compact. See [cost engineering](../inference/cost_engineering.md).

Third, latency. Before generating anything, the model runs a prefill pass over the input, and attention's cost grows with the square of input length, as [the transformers doc](transformers_attention.md) explains. A two-hundred-thousand-token prompt has a noticeable wait before the first token.

Fourth, quality. Even when everything fits, the model does not weigh it all equally. That is the types section below.

## The mental model

Think of **a desk in a library reading room**. The reader can only use what is on the desk. They are sharp with the top page and the page they are writing, and skim the middle of the pile. Every irrelevant photocopy is something they might pick up by mistake. And the library charges per page every time they sit down, which is every turn.

The desk is the window, pages are tokens, the top and bottom of the pile are the start and end of the prompt, and the per-page fee is per-token billing. Where it breaks: a real reader can fetch a book or remember yesterday. The model can do neither unless you give it a tool or put the memory back on the desk.

## The types, from simple to deep

### Lost in the middle

Hide a fact in a long context and plot accuracy by position: you get a U shape, good at the start and end, worse in the middle. Placement is leverage. Put instructions and critical material at the start, restate the task at the end, and accept that the middle is where evidence goes to be ignored.

*Pause here: your retriever returns ten chunks. Where should the best one go?*

At the start or the end, never in position five.

### Context rot

Performance drops as context grows, **even when the extra tokens are relevant**. More candidates for attention means more dilution and more distraction by near-matches. Needle-in-a-haystack benchmarks, one fact in clean filler, wildly overstate real capability. Reasoning over several facts degrades much earlier than the advertised limit.

### Distraction, and over-trusting context

Plausible but irrelevant content gets used: stale tool outputs, earlier mistakes in the transcript, contradictory chunks. The model weighs presence heavily, so garbage in context is worse than no context. This is also why poisoned retrieval works, as [agent security](../llm_agent_security.md) covers.

Imagine it's 2 a.m. and the agent told a customer their refund was denied. The trace shows the refund approved in turn eighteen, but an old denial from a failed attempt still sat verbatim in turn six. The fix is not a better model. It is not letting stale tool output stay in the transcript.

Working assumption: **treat high-quality reasoning capacity as a fraction of the advertised window**, degrading gradually, and measure it for your task with [evals](../quality/evals.md) rather than trusting the spec sheet.

### Engineering the window

From easiest habit to most architectural:

1. **Curate, don't stuff.** With retrieval-augmented generation, or RAG, the top few relevant chunks usually beat whole documents. Retrieval is context quality engineering, not just a size workaround. See the [RAG guide](../rag-guide.md).
2. **Tool results are context too.** A full JSON dump pollutes. Truncate or summarize tool outputs before they enter the transcript, one of the highest-return habits in agent building.
3. **Positional strategy.** System rules at the top, few-shot examples early, evidence in the middle, and the question plus output format last.
4. **Prompt-cache-friendly layout.** Stable prefix first, meaning system prompt, tool schemas and reference docs, and volatile content last. Cache hits cut cost and time to first token, or TTFT. See [cost engineering](../inference/cost_engineering.md).
5. **Compaction for long sessions.** Summarize older turns, keep recent turns verbatim, and keep a structured state of facts, decisions and open to-dos. Summaries are lossy, so keep IDs, numbers and decisions explicit there. See [agent memory](../building/agent_memory.md).
6. **Sub-agents as context isolation.** Give a subtask a fresh window and return only the distilled result. That is context architecture, not just code organization. See [context engineering](../emerging/context_engineering.md).

*Pause here: why keep IDs in a structured block instead of trusting the summary?*

Because "the customer had an order issue" is a fine summary, and useless when the next tool call needs order 48213.

### How long context got long

Name-checks for papers: rotary position embeddings, or RoPE, can be scaled so a model trained short extrapolates long; attention variants like sliding-window and sparse patterns; and better long-context training data. These extension techniques are part of why quality at extreme lengths varies so much between models claiming the same window.

## Related

- [Transformers & attention](transformers_attention.md), for the quadratic why.
- [Context engineering](../emerging/context_engineering.md), the discipline built on this.
- [Agent memory](../building/agent_memory.md)
- [Cost engineering](../inference/cost_engineering.md)
