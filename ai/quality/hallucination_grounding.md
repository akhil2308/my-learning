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

## Practice rep (55 min, pass/fail)

Fifty-five minutes, pass or fail. You need an API key for any chat model and a short Python script. The goal is to watch confabulation happen, then contain it with grounding and catch it with code. Write your predictions down before each run.

1. **Provoke it, 15 minutes.** Write ten closed-book questions from the high-risk zone of the risk map: a function in a niche library, exact numbers from an obscure spec, three paper citations on a narrow topic, and a fact from after the model's training cutoff. Predict how many answers will be confident and wrong. Run them with no context, then check each answer yourself, resolving every citation and function name. Record right, wrong, or abstained for each.
2. **Ground it and verify by construction, 25 minutes.** Take one page of real documentation you know well, for example your own service's README. Write ten questions about it: six it answers, four it doesn't. Prompt the model to answer only from that page, to return JSON with a `quote` field and an `answer` field, and to answer exactly `INSUFFICIENT_DATA` when the page doesn't contain the answer. Then, in code, string-match every quote against the page. Predict how many of the four unanswerable questions it will correctly refuse.
3. **Confidence routing, 15 minutes.** Pick five of the grounded questions, including at least one the model got wrong or refused. Sample each five times at a higher temperature and measure how often the answers agree. Write down a routing rule, for example "below four out of five agreement, escalate to a human", and check whether it would have caught the failures you saw.

**Pass:** a `grounding_lab.md` file holds the closed-book results with each answer checked, and at least one confident fabrication found and described. The grounded run reports abstention correctness on the four unanswerable questions, and a quote-match rate computed by code. Every answer whose quote failed the string match is flagged automatically, not spotted by eye. Your routing rule is written with its threshold, along with whether it caught each failure.

**Fail:** quotes checked by eye, an eval set with no unanswerable questions, or any prediction written after the run.

## Self-check (5 questions, answers at bottom)

1. Give the four mechanisms that make a model confabulate.
2. Rank the mitigations from strongest to weakest, and say which two do most of the work.
3. You grounded the model in retrieved context, but it still made something up. Name two ways that happens.
4. What does "verification by construction" mean? Give three concrete examples.
5. Your dashboard shows a zero percent hallucination rate and the bot has never abstained. Why is that bad news, and what do you add to the eval set?

---

<details><summary>Answers</summary>

1. Generation is next-token prediction, not lookup, so a slot shaped like a number gets a number-shaped string. Training rewards answering, since there's little "I don't know" signal and raters liked confident answers. The model has no fact-versus-guess distinction that it reliably reports, so its stated confidence and logprobs are only weak signals. And fluency masks the failure, because right and wrong answers get the same polish.
2. Grounding first, then verification by construction, then citations, then confidence routing, and last, prompt-level hygiene. Grounding and verification do most of the work.
3. First, faithfulness failures, where the model ignores or misreads the context, or blends in memory. Second, retrieval misses, where the answer wasn't in the context at all, and with no explicit abstention path, that unspecified failure becomes a confabulation.
4. Wherever an output is checkable, you check it in code instead of trusting the model. Run generated SQL against the schema, run generated code against tests, and string-match extracted quotes against the source. You can also recompute numbers with a calculator tool and resolve URLs and citations to see if they exist.
5. A system that never abstains has an unmeasured hallucination rate, not a zero one. Add unanswerable cases to the eval set and measure abstention correctness, along with faithfulness and citation precision.

</details>

## Related

- [The RAG guide](../rag-guide.md): grounding infrastructure.
- [Evals](evals.md).
- [Sampling and decoding](../foundations/sampling_decoding.md): logprobs.
- [Structured outputs](../building/structured_outputs.md): abstention fields.
