# Hallucination and Grounding

Models confabulate: fluent, confident, wrong. You contain and verify it. You don't prompt it away.

## In plain words

Sometimes a language model states something false with complete confidence, like a citation to a paper that doesn't exist. This is called hallucination, or confabulation. It is not a bug that will be patched out in the next version. It comes from how these models work: they produce text that sounds right, and sounding right is not the same as being right. So the engineering job is to give the model the facts instead of trusting its memory, and to check what it says wherever you can.

## Why it matters: the problem

Picture an internal assistant your team built over FastAPI and Postgres. An engineer asks it, "What's the rate limit on our payments partner's refund endpoint?" The model has never seen that partner's docs. It answers anyway: "100 requests per minute, per the v2 API reference." The number sounds plausible and the citation looks real. Your engineer configures a client around it. The real limit is 10, and the first busy afternoon fills your logs with throttling errors.

Nothing in that answer looked wrong. That is the core danger. **The same polish applies to right and wrong answers**, so humans, and LLM judges too, over-trust fluent text.

This matters anywhere a model states facts: support bots quoting policy, RAG systems over internal docs, agents filling in tool arguments, code assistants naming library functions. The posture that works is **contain and verify**.

## How it works

Let's walk through why the rate-limit answer happened, one mechanism at a time.

First, **generation is next-token prediction, not lookup**. The model is not searching a database of facts. It produces the most plausible continuation of the text so far. Plausible and true are correlated, but imperfectly, and least of all in the long tail of rare facts. When the sentence reaches a slot shaped like a number, it gets filled with a number-shaped string. When it reaches a slot shaped like a citation, it gets a citation-shaped string.

Second, **training rewards answering**. Pretraining contains almost no "I don't know" signal for most gaps in knowledge. And the human raters used in Reinforcement Learning from Human Feedback, or RLHF, historically preferred confident answers. So models are tuned toward attempting an answer. Refusing is a behavior you must explicitly make room for.

Third, the model has **no internal fact-versus-guess distinction that it reliably reports**. If you ask it "how sure are you?", its stated confidence is weakly calibrated. Its token probabilities, called logprobs, carry some signal too, but RLHF tends to make them overconfident. See [sampling and decoding](../foundations/sampling_decoding.md). These are useful signals, never guarantees.

Fourth, fluency masks the failure, as we saw.

Now the fix, applied to the same question. You give the assistant a tool that fetches the partner's actual API docs, and you tell it to answer only from what the tool returned. If the docs don't contain the answer, it must say `INSUFFICIENT_DATA`. Then you require it to quote the exact sentence it relied on, and your code checks that the quote really appears in the fetched docs. Now a wrong number either can't happen or gets caught before it reaches the engineer.

## The mental model

Think of a very well-read colleague taking an exam. A closed-book exam asks them to recall facts from memory. They are articulate, they hate leaving a blank, and on obscure questions they will write something confident and plausible. Grounding turns it into an open-book exam: you hand them the right pages and say "answer only from these". Verification is the examiner checking that every quoted line really is on those pages.

Map it across. The colleague's memory is the model's weights. The open book is the retrieved context or tool output. "Answer only from these pages, and write 'not in the book' if it isn't there" is the grounding instruction plus the abstention path. The examiner with the page in hand is your verification code.

Where the analogy breaks: a human student usually knows when they're bluffing. The model often doesn't, and it cannot reliably tell you. Also, even with the book open, the model can misread a page or blend in something from memory. So open-book reduces the problem a lot but doesn't eliminate it.

## The types, from simple to deep

### Where it bites: the risk map

Before choosing defenses, know where to spend the budget.

High risk covers specific facts in the long tail, for example minor people, niche APIs, and exact numbers and dates. It covers **citations and references**, which are the classic fabrication. It also covers anything after the training cutoff, facts across languages, and arithmetic.

Lower risk covers general concepts, transformation tasks, and summarization of text you provided. Summarization still isn't zero risk, because outside "knowledge" can intrude into the summary.

*Pause here: which is riskier, asking the model to summarize a contract you pasted in, or asking it which court cases support a clause in that contract?*

The court cases, by far. The summary works from text in front of it. The case list asks for long-tail citations from memory, which is the classic fabrication.

The design rule: **the more retrieval-like the task, the less you should rely on the weights.** Move facts into the context.

### The mitigations, ranked

Ranked by effectiveness, strongest first, the stack is grounding, verification by construction, citations, confidence routing, and finally prompt-level hygiene. Below, they're walked from the simplest to adopt to the most involved, but keep the ranking in mind: the first two do most of the work.

### Prompt-level hygiene: helps, doesn't solve

This is the cheapest layer. Explicitly give the model permission to abstain. Ask it to distinguish facts from the provided context versus its general knowledge. Ask for sources first and then the answer. Use a lower temperature for factual tasks. These are real improvements, but marginal next to grounding and verification.

### Grounding: retrieve, don't recall

This is the strongest mitigation. Put the facts in the context, through RAG, tool calls or fresh API data, and instruct the model to answer **from the provided context only**. That converts open-book recall into reading comprehension, which is the regime models are good at.

The residual failure modes shift. One is faithfulness, meaning the model ignores or misreads the context, which you can measure, see [evals](evals.md). The other is retrieval misses.

*Pause here: you grounded the model, but you never told it what to do when the context has no answer. What happens?*

It confabulates. An unspecified failure mode becomes a confabulation. So an explicit **abstention path** is required, for example "if the context doesn't contain the answer, say INSUFFICIENT_DATA". See [prompt engineering](../building/prompt_engineering.md).

### Citations as UX and audit

Grounded answers cite chunk or source IDs. That gives you three things. Users can verify. Evals can check citation support, meaning "does the cited passage actually entail the claim?". And injected or poisoned content becomes visible, see [LLM and agent security](../llm_agent_security.md).

### Verification by construction

This is the cheapest big win. Where an output is checkable, check it in code. Generated SQL gets executed against the schema. Generated code gets run against tests. Extracted quotes get **string-matched against the source**, and quote-then-answer patterns make faithfulness mechanically verifiable. Numbers get recomputed with a calculator tool. URLs and citations get resolved to see if they exist.

Every claim you convert into a verifiable artifact leaves the trust-the-model regime. This pairs naturally with reflection loops, see [agent architectures](../building/agent_architectures.md).

### Confidence routing

The idea: when the system is unsure, don't ship the answer, escalate it.

Use logprob-based confidence on classification and extraction. Use self-consistency on reasoning, which means sampling n answers and measuring how often they agree. Use a judge-verifier pass on high-stakes generation. Then **route low-confidence outputs to a bigger model or a human** instead of shipping them. Calibrate the thresholds on labeled data, see [evals](evals.md).

### Measuring it

There are four measures. Faithfulness is the share of claims supported by the context, checked per claim with Natural Language Inference, or NLI, models or a judge. Abstention correctness asks whether it refuses when it should, so include unanswerable cases in the eval set. Citation precision asks whether the cited sources actually support the claims. And track the **hallucination-rate trend across model and prompt versions**.

Imagine your dashboard says your RAG bot has a zero percent hallucination rate, and it has never once abstained. That isn't good news. **A system that never abstains has an unmeasured hallucination rate, not a zero one.**

### Product posture

Match stakes to trust. Medical, legal and financial surfaces get grounding, citations and human review. A brainstorming tool doesn't need all that. Communicate uncertainty in the UI. And log user corrections, because they are free eval cases, see [LLM observability](llm_observability.md).

## Related

- [The RAG guide](../rag-guide.md): grounding infrastructure.
- [Evals](evals.md).
- [Sampling and decoding](../foundations/sampling_decoding.md): logprobs.
- [Structured outputs](../building/structured_outputs.md): abstention fields.
