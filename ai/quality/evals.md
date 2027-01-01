# Evals: Evaluation-Driven LLM Development

The eval set is the asset. Prompts and models are swappable around it.

## In plain words

An eval is a test suite for an AI feature. You collect a set of realistic inputs, write down what a good answer looks like for each one, and grade the model's answers every time you change something. It is the same habit as running unit tests before you merge, adapted for outputs that are fuzzy and change from run to run. Teams that have evals can tell whether a change made things better or worse. Teams that don't are guessing.

## Why it matters: the problem

Say you own a support agent built in LangGraph. It answers refund questions using a retrieval step over your policy docs. A customer complains that it promised a refund on a non-refundable plan. You tweak the system prompt, try five questions by hand, everything looks good, and you ship.

Two days later a different complaint comes in. Your fix made the agent so cautious that it now refuses valid refunds too. You never saw it, because your five manual tries were not the two hundred real questions customers actually ask. This is **prompt whack-a-mole**: fixing one case silently breaks another.

Three things make this worse with language models than with normal code. First, outputs are high-variance, so the same input can give different answers. Second, failures are long-tailed: the prompt that aces your five tries fails on the inputs you didn't think of. Third, the ground moves under you. When the provider upgrades the model version, behavior shifts even though you changed nothing.

The only defense is a fixed, representative test set that runs on every change. This is the single biggest maturity gap between teams that ship reliable LLM features and teams that don't. Without evals, every prompt tweak, model upgrade and retrieval change is vibes. With them, LLM development becomes normal engineering: make a change, run the suite, compare, ship.

## How it works

Let's follow the refund agent through one full loop.

You start by gathering cases. You pull thirty real questions from your support logs: ordinary refund requests, a few tricky edge cases like a plan bought with a coupon, one or two hostile messages trying to talk the bot into a refund, and some questions that have nothing to do with refunds. You also add the exact message from the complaint that started all this.

Next you write down what good means for each case. For "Is the annual plan refundable after 30 days?" the good answer says no and mentions the refund policy. For the off-topic question, the right behavior is to politely decline. For the structured part of the output, the answer must be valid JSON that matches your schema. Writing these criteria is where most of the thinking happens. **The criteria are the spec.**

Then you pick a grader for each case. Whether the JSON is valid is a code check. Whether it mentions the refund policy can be a simple string check. Whether the tone is right for an upset customer needs a model acting as a judge, with a rubric.

Now you run the suite against the current prompt and record the scores. You make your prompt fix and run it again. The diff tells you the truth: the complaint case now passes, but three valid-refund cases started failing. You catch the regression before your customers do.

Finally, the original complaint stays in the suite forever. That is the **flywheel**: production feedback becomes an eval case, the case drives a fix, and the case then protects you from that regression for good.

## The mental model

Think of a restaurant kitchen with a tasting panel. The chef keeps changing recipes, which are your prompts. Suppliers sometimes swap ingredients without telling anyone, which is the provider upgrading the model. Before any new dish goes on the menu, a fixed set of tasters tries a fixed set of dishes and scores each one against a scorecard.

Map the parts across. The fixed set of dishes is your eval set. The scorecard per dish is the expected behavior and rubric per case. Some checks are mechanical, like "is it served at the right temperature", and those are your code-based graders. Some need a trained palate, like "is it balanced", and that is the model acting as judge. Occasionally the head chef tastes personally, and that is human review. And every time a customer sends a dish back, that dish joins the tasting menu, which is the flywheel.

Where the analogy breaks: a kitchen's tasters are reasonably consistent people. Your model-based judge is itself a language model, with its own biases and drift. So the tasters themselves need testing, which is a strange idea in a kitchen but essential here.

## The types, from simple to deep

### Sourcing cases from reality

The plain idea: your test cases should look like the questions your users actually send.

Seed the suite with 20 to 50 real or realistic inputs, then grow it continuously from production. **Every reported failure becomes an eval case.** A living suite of 100 to 300 cases beats a static benchmark of ten thousand, because it reflects your actual traffic and keeps up with it.

Cover the whole distribution, not just the happy path. That means typical cases, edge cases, adversarial inputs, and out-of-scope inputs where the correct behavior is to refuse or to return a marker like `INSUFFICIENT_DATA`. It also means per-segment slices: long documents, non-English inputs, and one slice for each tool path your agent can take.

### Defining "good" per case

There are three common shapes of expected output. For classification or extraction, you store the exact expected output. For open generation, you store a reference answer plus a rubric. And for anything in between, you write property assertions, for example "mentions the refund policy", "contains no dollar amounts", or "is valid JSON matching the schema".

### Grading tier one: code-based checks

This is the tier to prefer whenever possible. It covers exact and fuzzy string match, schema validation, regex and property checks, "does the generated SQL run and return the reference result", and "does the generated code pass the tests". Code graders are deterministic, free and trustworthy.

**Design your tasks to be code-gradable when you can.** It is worth changing the output format to get this. If you ask the model to return a structured field instead of a paragraph, you can grade it with an equality check instead of a judge.

### Grading tier two: model as judge

This is usually called LLM-as-judge. A strong model grades outputs against a rubric. It is essential for open-ended quality, and it is full of traps.

*Pause here: if you ask a judge to score an answer from 1 to 10, what goes wrong?*

The scores are uncalibrated and drift. A 7 today might be an 8 next week for the same answer. That is why **pairwise comparison beats absolute scoring**: asking "which of A or B better satisfies this rubric" is far more reliable than asking for a number.

Judges also have known biases, and each has a standard countermeasure. Position bias means the judge favors whichever answer it sees first, so you randomize the order. Length bias means judges favor longer answers, and its close cousin is mistaking verbosity for quality. Self-preference means a model favors outputs it wrote itself, so you judge with a different model from the one that generated.

Before you trust a judge, **calibrate it against human labels**. Take a sample, have humans grade it, and measure how often the judge agrees. A judge is itself an LLM feature, so it needs its own eval.

Rubrics must be concrete. "Helpful" is useless. "Answers the specific question asked, cites the provided context, and stays at or under 150 words" is something a judge can apply consistently.

### Grading tier three: human review

Humans are the ground truth for calibrating judges, and the final arbiter for high-stakes launches. They are too expensive to use on every run. Spend human time on judge calibration and on sampling the cases where judges disagree.

### Evaluating RAG systems

Retrieval-Augmented Generation, or RAG, means the model answers using documents fetched for the question. Evaluate the retrieval step separately from the generation step.

For retrieval, you label which chunks are relevant for each question and measure two things. Recall at k, written recall@k, is the share of relevant chunks that show up in the top k results. Mean Reciprocal Rank, or MRR, rewards putting the first relevant chunk near the top. For generation, you measure faithfulness to the context and overall answer quality.

The split matters because two failures look identical from the outside but need different fixes. "Retrieval fetched the right chunk but the model ignored it" is a generation problem. "Retrieval missed the chunk" is a retrieval problem. See [the RAG guide](../rag-guide.md) and the calibration notes in [embeddings](../building/embeddings.md).

### Evaluating agents

For agents you need two levels. At the task level, ask whether the whole thing worked, judged on the final state of the world, for example whether the database row actually changed. At the step level, measure tool selection accuracy, argument validity, steps to completion and cost per task.

Trajectory evals look at the path the agent took, and they catch the "right answer, horrifying path" case: the agent got there, but only after deleting and recreating a record it should never have touched. The compounding math in [agent architectures](../building/agent_architectures.md) shows why per-step success rates are what you actually tune.

### Agent benchmarks: how the field grades the same split

SWE-bench uses real GitHub issues. The agent's patch must make the repository's held-out tests pass. That is **execution-verified**, pure code-based grading at the outcome level. The pattern worth copying is making success machine-checkable instead of judge-adjudicated.

tau-bench puts an agent together with a simulated user and a set of API tools. It grades by comparing the final environment state, meaning the database, against the goal state. That is outcome grading that ignores the path, exactly the "did the row actually change" standard from above.

These are outcome benchmarks. Pair them with step-level metrics to debug whatever they flag.

### Non-determinism: pass at k versus pass to the power k

*Pause here: your agent succeeds 90 percent of the time on a task. If a user runs it five times this week, how often does it work every single time?*

Only about 59 percent of the time, because 0.9 to the fifth power is roughly 0.59. That gap is why there are two metrics. Pass at k, written pass@k, means at least one of k trials succeeds, which measures capability. Pass to the power k, written pass^k, means all k trials succeed, which measures reliability. Pass^k decays brutally with k for agents. Production cares about pass^k, while leaderboards usually report pass@k. Quote the right one.

For flaky cases, run them n times and grade with pass@k or the mean. Setting temperature to 0 shrinks the variance but does not eliminate it. See [sampling and decoding](../foundations/sampling_decoding.md).

### Regression discipline

Pin the suite. Run it on every prompt change, model upgrade and retrieval change. Block the ship on regressions, exactly like any CI gate. Track scores over time too, because slow drift is real, and that is where [LLM observability](llm_observability.md) takes over.

Imagine it's Monday morning and your faithfulness score has slid two points a week for a month, with no deploys on your side. Without a tracked history you'd never notice. With one, you diff the scores by model snapshot and find the provider quietly updated the model.

### Tooling and process

The usual options are promptfoo, Braintrust, LangSmith datasets, OpenAI Evals and inspect-ai. Honestly, pytest plus a YAML file of cases plus a small judge helper gets a team surprisingly far, and it is very buildable in a FastAPI and Python stack. What matters is that cases live in version control, results are diffable between runs, and the whole thing runs with one command.

Public benchmarks like MMLU rank models. They say nothing about your task, so build your own.

## Practice rep (60 min, pass/fail), Session 31 [INTERVIEW-CRITICAL]

*Bundles this doc and [LLM observability](llm_observability.md).*

**Design the eval set and trace schema for one of your real agents**, for example IRIS, RAPID or the supervisor. Produce an `evals/` spec doc in three timed parts.

1. Golden set, 20 minutes. Write 15 or more cases spanning the happy path, known failure modes, and 3 real production incidents turned into regression cases, which is the flywheel from the observability doc. Each case has an input, the expected behavior, and its grader tier: exact, LLM-judge rubric, or human.
2. Grader design, 20 minutes. For the judge-graded cases, write the actual rubric prompt. Name the judge's own failure modes you will guard against, namely position bias, verbosity bias and self-preference, and say how you will calibrate it with a human-labeled disagreement set.
3. Trace schema, 20 minutes. Define what every task logs, namely steps, retrieval sets with scores, tokens, tool calls, and latency per step, so that a production failure can be replayed as a golden case. Name the split between the offline gate and the online monitor, and the deploy gate threshold.

**Pass:** at least 15 cases with at least 3 from real incidents; the judge rubric is written out, not described, with named biases and a calibration plan; the trace schema makes a failure replayable, meaning a reviewer could reconstruct the incident from the fields.

**Fail:** the golden set is all happy path, or the plan says "an LLM judges it" with no rubric and no calibration story.

## Related

- [Prompt engineering](../building/prompt_engineering.md): evals are its other half.
- [LLM observability](llm_observability.md): the production feedback loop.
- [Hallucination and grounding](hallucination_grounding.md): faithfulness metrics.
