# Reasoning Models and Test-Time Compute

*The scaling story gained a second axis: instead of only training a bigger model, you let the same model think longer on each question.*

---

## In plain words

For years, the way to get a better model was to spend more compute training it. Then a second way appeared: spend more compute while answering. A reasoning model writes out a long chain of thinking before it gives its answer. It tries approaches, checks itself and backs up when it is wrong. The more thinking you let it do, the more often it gets hard problems right. The price is that every bit of that thinking costs time and money on every request.

## Why it matters: the problem

Say you run a LangGraph pipeline with two kinds of work. One node extracts invoice fields into JSON. Another node analyzes a tricky reconciliation, where three ledgers disagree and the model has to figure out why. Someone switches the whole graph to a reasoning model at high effort, because it "scored better on benchmarks".

The reconciliation node gets noticeably better. The extraction node gets no better at all, but each call now takes ten seconds instead of one, and the monthly bill jumps several times over. The users of the extraction endpoint start timing out.

That is the core tension of this era. Thinking is a powerful dial, but it is a dial, with a cost on every turn. Knowing when to turn it up, and when to leave it at zero, is now part of routing (see `../inference/cost_engineering.md`). You see this choice in coding agents, research agents, math and analysis tools, and any place where an answer can be checked.

## How it works

Two pieces explain it: what happens at inference time, and how the model was trained to do it.

**Mechanically**, the model first emits an extended thinking phase. Providers often hide it or show only a summary. In it, the model explores approaches, checks itself and backtracks. Then it writes the final answer. Why does more text help? Because in a transformer, the generated tokens are the model's only scratchpad (see `../foundations/transformers_attention.md`). Each token is one more pass through the network, so **more thinking tokens means more serial computation steps** before the answer.

**For training**, the recipe is reinforcement learning from verifiable rewards, or RLVR. Reinforcement learning means the model is rewarded for good outcomes rather than shown the right text. Verifiable means the outcome can be checked automatically, for example a math answer compared to the known result, or code run against tests. Over many rounds, the model learns that thinking longer raises its verified correctness. It **discovers** behaviors like self-correction and backtracking on its own, rather than being hand-taught them (see `../training/training_pipeline.md` section 3.5). DeepSeek-R1's open replication made this recipe common knowledge.

Follow the reconciliation example through. The request arrives. The model spends a few thousand thinking tokens: it lists the three ledgers, notices a currency mismatch, tests that theory against two entries, finds that it does not explain the third, and backs up to discover a duplicated transaction. Then it writes a two-paragraph answer. The user waited for all those thinking tokens before seeing a word, and you were billed for every one of them.

*Pause here: if the training reward comes from checkable answers, where would you expect the gains to be smallest?*

On fuzzy tasks where nothing can be checked automatically, like writing quality or casual chat. The gains are largest in math, code, logic and structured analysis, and transfer unevenly elsewhere. On fuzzy tasks, a standard model at the same cost may match or beat a reasoning model.

## The mental model

Think of an exam where you can choose how long to spend on each question. A student who answers instantly does fine on easy questions. On a hard proof, the student who uses scratch paper, tries an approach, crosses it out and tries again, does much better. But scratch paper is not free here: imagine every sheet costs money and the clock keeps running.

The mapping: the scratch paper is the thinking tokens. The time spent is latency. The cost per sheet is the price of output tokens. The student's habit of checking work and crossing out was not taught line by line; it was learned from being graded on right answers, which is RLVR. And choosing how long to spend per question is the effort knob.

Where the analogy breaks: a student gets tired and sloppy over a long exam. A model does not tire, but it can ruminate. Thinking longer without new information can circle the same wrong idea, which is why tools and verification often beat pure thinking.

## The new cost and latency model

Thinking tokens are output tokens. They are billed at the output price, and they are generated one after another before the user sees anything. Here is the rough shape.

```
reasoning request ≈ (hidden thinking: 100s–10,000s tokens) + visible answer
→ 5–100× the latency and cost of a standard call for hard problems
```

In words: a reasoning request is a hidden thinking phase of anywhere from hundreds to tens of thousands of tokens, plus the visible answer. For hard problems, that leads to roughly five to a hundred times the latency and cost of a standard call. Treat that range as a rough order of magnitude; it depends heavily on the model and the effort setting.

Three practical consequences follow.

**Effort and budget knobs make thinking a dial.** Providers offer settings like low, medium and high, or an explicit token budget. That gives you per-request tuning of quality against cost, a new routing dimension. Easy requests go to a standard model. Hard requests in domains you can verify go to a reasoning model, with the effort scaled to the stakes.

**User experience needs care.** Hide the wait behind streamed thinking summaries or progress updates. Reasoning models are for tasks, not quick chat ping-pong.

**Prompting changes.** These models need **goals and constraints, not step-by-step instructions**. "Think step by step" scaffolding and heavy few-shot chain-of-thought examples are redundant or even harmful. State the problem and the success criteria, then get out of the way.

## The forms of test-time compute, from simple to deep

The general principle is to spend inference compute to buy accuracy. One long chain of thought is only one way to do it.

**Sequential: a longer chain of thought.** This is the reasoning-model default and the simplest form. The model just thinks for longer in one line of reasoning.

**Parallel: best-of-N and self-consistency.** Sample N separate solutions, then pick one, either by majority vote, which is self-consistency, or by a verifier choosing the best (see `../foundations/sampling_decoding.md`). Reach for this when single attempts are noisy but often right, and you can afford N calls.

**Verifier-guided: generate, check, revise.** Generate an answer, check it with tests, a judge model or a reward model, then revise or re-sample. This is strongest **when checking is much cheaper than solving**, like running unit tests on generated code.

**Agentic: spend the compute on tool loops.** Instead of thinking harder, the model searches, runs code and iterates (see `../building/agent_architectures.md`). For many real tasks, an agent loop with a standard model beats pure thinking, because fresh information beats rumination.

These compose. A reasoning model plus tools plus verification is the current ceiling for hard tasks, and it is the recipe behind frontier coding and research agents.

## Engineering implications

**Routing is now three-dimensional.** You choose model size, thinking effort, and whether to give it agentic tools, per class of task, and you validate each choice on your evals (see `../quality/evals.md`).

**Verification is the bottleneck skill.** The whole paradigm leans on checkable outcomes. Designing your tasks to be verifiable, with tests, schemas or ground truth, pays twice. It gives you better accuracy today without any training, through verifier-guided sampling. And it makes you ready for RLVR if you ever post-train your own model (see the verification section of `../quality/hallucination_grounding.md`).

**Distillation flows downhill.** Reasoning traces from big models are used to fine-tune small models into competent reasoners. Expect capable, cheap reasoning tiers to keep appearing, and keep re-checking your routing table.

**Don't pay the reasoning tax where it buys nothing.** Extraction, formatting and simple question answering rarely benefit. Measure it. The signature failure of this era is defaulting everything to the most expensive thinking setting.

Imagine it is 2 a.m. and your p ninety nine latency on the invoice endpoint has tripled since yesterday's deploy, with no code change in that node. The culprit is a config change that set the default effort to high for the whole graph. The fix is per-node routing, with effort set explicitly, and an alert on thinking tokens per request.

*Pause here: for your supervisor graph, which nodes would you route to a reasoning model?*

Typically only the planner or the hardest analysis worker, the nodes whose output can be checked and whose mistakes are expensive. The router, the extractors and the formatters stay on standard or small models.

## Practice rep (60 min, pass/fail)

Sixty minutes, pass or fail. You need an API key for a provider that offers a reasoning model with an effort or thinking-budget setting, and reports thinking tokens in its usage data. Write predictions in `reasoning_lab.md` before each run.

1. **Turn the dial, 25 minutes.** Build two small sets of checkable tasks with known answers. Ten easy ones, like pulling three fields out of an invoice into JSON. Ten hard ones, like multi-step logic puzzles or a small ledger reconciliation with one planted duplicate. Run both sets on a standard model, and on the reasoning model at low and at high effort. Log accuracy, thinking tokens, total latency and cost per task for each. Predict, before running, where the extra thinking will and won't pay off.
2. **Parallel instead of longer, 20 minutes.** On the hard set, sample five answers from the standard model at a moderate temperature and take the majority vote, which is self-consistency. Compare its accuracy and total cost with the reasoning model at high effort from part one.
3. **Write the routing table, 15 minutes.** For a supervisor graph you know, list every node and give each one a model size, an effort setting and a yes or no on tools, with a one-line reason tied to your numbers from parts one and two. Add the alert you would set on thinking tokens per request.

**Pass:** predictions written first, and your logged numbers show the reasoning model gaining little or nothing on the easy set while costing clearly more per task, and gaining on the hard set. You compare self-consistency with the reasoning model on both accuracy and cost, whichever wins. Your routing table keeps extraction and formatting nodes on standard or small models with effort off, and justifies any reasoning node with a checkable output.

**Fail:** any prediction missing, a comparison that reports accuracy without cost and latency, or a routing table that sets one effort level for the whole graph.

## Self-check (5 questions, answers at bottom)

1. Why do more thinking tokens make a transformer more capable on a hard problem?
2. What does reinforcement learning from verifiable rewards reward, and why does that make the gains uneven across tasks?
3. How are thinking tokens billed, and what does that do to latency?
4. How should you prompt a reasoning model differently from a standard one?
5. Name the four forms of test-time compute, and say when an agent loop beats pure thinking.

---

<details><summary>Answers</summary>

1. Generated tokens are the model's only scratchpad, and each token is one more pass through the network. So more thinking tokens means more serial computation before the answer.
2. It rewards outcomes that can be checked automatically, like a math answer matching the known result or code passing tests. The model learns that thinking longer raises verified correctness, so gains are largest in math, code, logic and structured analysis, and smaller on fuzzy tasks nobody can check.
3. They're output tokens, billed at the output price and generated one after another before the user sees anything. For hard problems that's roughly five to a hundred times the latency and cost of a standard call, depending on the model and effort setting.
4. Give it goals and constraints, not step-by-step instructions. "Think step by step" scaffolding and heavy few-shot chain-of-thought examples are redundant or even harmful. State the problem and the success criteria.
5. Sequential, meaning a longer chain of thought; parallel, meaning best-of-N or self-consistency; verifier-guided, meaning generate, check and revise; and agentic, meaning tool loops. An agent loop wins when the task needs fresh information, because searching or running code beats rumination.

</details>

## Related

- `../training/training_pipeline.md` covers RLVR.
- `../inference/cost_engineering.md` covers routing and cost.
- `../building/agent_architectures.md` covers agent loops.
- `context_engineering.md` covers what goes into the window.
