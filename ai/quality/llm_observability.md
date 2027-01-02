# Observability for LLM Applications

Standard telemetry, plus capturing the content, plus measuring quality continuously.

## In plain words

Normal monitoring tells you when a request was slow or crashed. AI features add a new kind of failure that normal monitoring can't see: the request succeeded, returned quickly, and the answer was wrong. Sometimes subtly, sometimes only now and then, sometimes only visible across thousands of answers. LLM observability means recording what the model was actually given and what it said, and continuously measuring whether the answers are any good.

## Why it matters: the problem

Imagine it's 2 a.m. and nothing is paging. Your FastAPI service is green: p ninety nine latency is fine, error rate is zero, every pod is healthy in Kubernetes. Meanwhile your LangGraph research agent has been telling users for six hours that a product is out of stock, because a retrieval step started pulling an old inventory snapshot. Every request was a 200. Classic observability, covered in [productionizing](../../system-design/productionizing.md) section 2, was never built to notice this.

The morning brings a second surprise: the bill. One agent got stuck in a loop retrying a failing tool call and burned through a week's token budget overnight.

Both failures were invisible to request-level metrics. You need traces where the unit is the whole agent task, metrics specific to language models like tokens and cost, and a quality layer that grades live answers. This applies anywhere models run in production: chat products, RAG over internal docs, multi-agent systems, and every eval pipeline that needs real cases.

## How it works

Follow one agent task from start to finish.

A user asks your supervisor agent a question. A trace starts, tagged with a trace ID, the user, the agent name and the agent version. The supervisor node makes an LLM call, and that call becomes a span recording the model, the prompt version, tokens in and out, Time To First Token, or TTFT, and the cost.

The supervisor hands off to a researcher node. That node runs a retrieval, logged with the query, the IDs of the top k chunks and their scores, and then another LLM call. Then an executor node makes three tool calls, each logged with the tool name, the arguments, the latency and any error. The trace ID is propagated into every one of those downstream tool calls, the agent version of correlation IDs. Finally the answer goes back to the user, and if the user later clicks thumbs-down, that feedback attaches to the same trace.

Picture that tree. The task sits at the root, with one branch per node, and each branch shows what gets recorded.

The supervisor node records a model call with its model, prompt version, tokens in and out, time to first token and cost. The researcher node records a retrieval, with the query, the top results and their scores, followed by a model call. The executor node records each tool call with its name, arguments, latency and error. The last branch holds the final answer and, eventually, the user's feedback. The root carries the trace identifier, user, agent and version.

The key idea is that the trace contains the payloads, the actual prompts and completions. When someone asks "why did it answer that?", you can open the trace and see exactly what was in the context.

Meanwhile, a background job runs cheap graders on a sample of finished traces, and the bad ones flow into a review queue and then into the eval set. That loop, covered below, is the real point of the whole system.

## The mental model

Think of an airline's flight data recorder plus a maintenance program. Classic monitoring is the control tower: it knows whether each plane took off and landed on time. But a plane can land on time with a failing engine. The flight recorder captures everything that happened inside the flight, including the cockpit voice. The maintenance team reviews flagged flights, and every incident becomes a new item on the pre-flight checklist.

Map the parts. The control tower is your RED metrics. The flight recorder is the full trace with prompts and completions. A flight is one agent task, not one radio call. The cockpit voice recording is the captured content. The maintenance review of flagged flights is the human review queue. And the growing pre-flight checklist is your eval set, which every incident gets added to.

Where the analogy breaks: planes have mostly deterministic failures, and a recorder is read only after an incident. With LLMs, quality degrades quietly and statistically, so you read a sample of the recordings continuously, not just after a crash.

## The types, from simple to deep

### Traces: the unit is the task, not the request

An agent task is a set of LLM calls, tool calls, retrievals and retries spread across nodes, and possibly across services. You need the full tree under one trace.

The **OpenTelemetry GenAI semantic conventions** exist for exactly this. They define span attributes for the model, token counts, tool names and so on. Use them so that LLM spans live in the same traces as your FastAPI and database spans. If you already run OpenTelemetry, this is additive, not a parallel stack. You can route LangGraph or LangChain callbacks into OpenTelemetry exporters, or use platforms that speak it, such as LangSmith, Langfuse, Braintrust or Arize Phoenix.

**Capture prompts and completions**, with PII scrubbing rules and retention limits. PII means Personally Identifiable Information. Without the content, "why did it answer that?" is unanswerable. You can sample if volume demands it.

*Pause here: you're sampling ten percent of traces to save storage. Which traces must never be sampled out?*

Errors and low-confidence answers. Those are exactly the ones you'll need later, so keep all of them and sample only the healthy traffic.

### Metrics layer one: system health

This is the familiar RED set, short for Rate, Errors and Duration, broken down per model and per endpoint. It covers request rate, error rate including API errors, timeouts and rate-limit hits, and percentiles for TTFT and Time Per Output Token, or TPOT. See [serving throughput](../inference/serving_throughput.md). It also covers provider availability, which is what your multi-provider fallback decisions come from.

### Metrics layer two: LLM-specific health

This layer watches the machinery that is unique to language models.

Track token usage in and out, and **cost, attributed** per user, per feature, per agent and per node. Cost anomaly alerts catch runaway loops before the invoice does, see [cost engineering](../inference/cost_engineering.md).

Track the **schema or parse failure rate** for structured outputs, the **tool-call error rate per tool**, retry rates, agent iterations per task, and cache hit rate for both the prompt cache and any semantic cache. Also track how often guardrails and refusals trigger.

### Metrics layer three: quality, the new layer

This is the part classic monitoring has no equivalent for.

**Online evals** run cheap graders on a sample of live traffic: faithfulness to context, judge scores against a rubric, and abstention rate. These are the mechanics from [evals](evals.md), applied continuously.

**User feedback signals** come in two kinds. Explicit feedback is thumbs up or down. Implicit feedback is regenerate clicks, immediate rephrasings, task abandonment, and escalations to a human agent. Implicit signals are higher-volume and less biased, so don't ignore them.

**Drift watch** means tracking score trends per model version and over time. Provider-side model updates shift behavior even under a pinned prompt, and a slow slide in eval scores is your early warning.

### The feedback flywheel: what it's all for

This flow starts with production traces. You sample them and flag failures, such as low judge scores, thumbs-downs and schema failures. Flagged traces go to a human review queue, reviewed ones become labeled cases, and those are appended to the eval set. Then you fix the issue, and the case protects against that regression from then on.

```
production traces → sample/flag failures (low judge score, thumbs-down, schema fail)
   → human review queue → labeled cases → APPEND TO EVAL SET → fix → regression-protected
```

**This loop is the actual product of observability.** Telemetry that never becomes eval cases is a dashboard, not a system. Make "promote trace to eval case" a one-click internal tool.

### Debugging playbook

When the agent does something weird, open the full trace and find which node did it, which prompt version it ran, and what was in its context. The usual culprit is polluted context, often a big tool output dumped into the prompt.

When quality drops and nothing was deployed, suspect a provider model change. Diff the eval scores by model snapshot, and check whether the prompt-cache hit rate collapsed.

*Pause here: cost spiked overnight with no traffic increase. Where do you look first?*

The attribution metric. It points you to the culprit, which is usually a runaway loop showing up as high iterations per task, transcript growth, or a drop in cache hits.

When latency spikes, split TTFT from TPOT. A high TTFT points to prefill or queueing, while a high TPOT points to decode contention, see [inference internals](../inference/inference_internals.md).

When schema failures appear sporadically, cluster the failing inputs. They almost always share a trait, like length, language, or a particular edge case, and that trait becomes a new eval slice.

Quick reference:

If the agent did something weird, open the full trace and check which node ran, which prompt version and what was in the context; usually the context was polluted by a tool dump. If quality dropped and nothing was deployed, suspect a provider model change, so compare evaluation scores by model snapshot and check whether prompt cache hits collapsed. For a cost spike, use your attribution metric to find a runaway loop, transcript growth or a cache hit drop. For a latency spike, split time to first token from time per output token, which separates prefill and queueing from decode contention, as covered in [inference internals](../inference/inference_internals.md). For sporadic schema failures, cluster the failing inputs, because they usually share a trait such as length, language or an edge case, and that becomes a new evaluation slice.

### Alerting

Alert on symptoms, following section 11 of [productionizing](../../system-design/productionizing.md). Good alerts are a cost-per-minute anomaly, the schema failure rate going above some x percent, the judge score dropping by more than some y over an hour, the tool error rate per tool, and burn on your provider error or latency SLO. **Every alert should link to the traces behind it.**

## Practice rep (55 min, pass/fail)

Fifty-five minutes, pass or fail. You build a toy agent with fake tools, trace it with the OpenTelemetry Python SDK, then break it and debug it from the traces alone. No real model calls are needed; fake the token counts. Write your predictions down before each run.

1. **Trace one task, 20 minutes.** Write three plain Python functions that stand in for a supervisor node, a researcher node and an executor node. The researcher does a fake retrieval and a fake LLM call, and the executor makes three tool calls, one of which raises an error. Wrap everything in spans under a single root span for the task, and put the task's user, agent name and agent version on the root. On each LLM span, set GenAI semantic convention attributes such as `gen_ai.request.model`, `gen_ai.usage.input_tokens` and `gen_ai.usage.output_tokens`, plus the prompt and completion text. Export to the console, or to a local Jaeger or Phoenix container if you have Docker. Predict how many spans one task produces, then count them.
2. **The runaway loop, 20 minutes.** Change the executor so it retries the failing tool twenty times before giving up. Run five tasks. From the exported span data alone, compute tokens and cost per node, using any made-up price per thousand tokens, and compute iterations per task. Predict which node will own most of the cost. Then write an alert rule as a short function that fires when cost per task goes above three times the normal baseline, and show that it fires.
3. **Sampling and the flywheel, 15 minutes.** Write a sampler that keeps every trace with an error and ten percent of healthy ones. Run it over a hundred synthetic traces with a known number of errors, and predict how many it keeps. Then write `promote_to_eval_case(trace)`, which pulls the input, the context and the answer out of the span attributes and appends one line to an `eval_cases.jsonl` file, with an empty label field for a human to fill in.

**Pass:** every span in a task shares one trace ID and forms the supervisor, researcher and executor tree under the root. The GenAI attributes and the prompt and completion text are present on every LLM span. Per-node cost is computed from span data, not from your own counters, and it identifies the looping node. The alert fires on the loop and stays quiet on a normal run. The sampler keeps every error trace. The eval case file contains real payloads that someone could actually review.

**Fail:** spans from one task that end up in separate traces, cost computed outside the traces, a sampler that drops any error trace, or a prediction written after the run.

## Self-check (5 questions, answers at bottom)

1. Why is the unit of a trace the agent task, not the individual request?
2. Name the three layers of metrics for an LLM application, with two examples each.
3. You sample ten percent of traces to save storage. Which traces must never be sampled out, and why?
4. Quality dropped this week and nobody deployed anything. What do you suspect first, and how do you check it?
5. Describe the feedback flywheel, and explain why telemetry that never becomes eval cases is "a dashboard, not a system."

---

<details><summary>Answers</summary>

1. Because one agent task is many LLM calls, tool calls, retrievals and retries spread across nodes and possibly services. Only the full tree under one trace lets you answer "why did it answer that?", especially when it also captures the actual prompts and completions.
2. System health, the familiar rate, errors and duration set: request rate, error rate, and time-to-first-token and time-per-output-token percentiles. LLM-specific health: token usage and attributed cost, schema failure rate, tool-call error rate per tool, iterations per task and cache hit rate. Quality: online evals on sampled live traffic, explicit and implicit user feedback, and drift over time.
3. Errors and low-confidence answers. Those are exactly the traces you'll need for debugging and for new eval cases, so keep all of them and sample only the healthy traffic.
4. A provider-side model change, since that shifts behavior even under a pinned prompt. Diff the eval scores by model snapshot, and check whether the prompt-cache hit rate collapsed.
5. Production traces are sampled and failures flagged, from low judge scores, thumbs-downs and schema failures. Those go to a human review queue, become labeled cases, and get appended to the eval set. Then you fix the issue, and that case guards against the regression from then on. Without that last step, you can watch failures but never lock in the fix, so the same bug can quietly come back.

</details>

## Related

- [Evals](evals.md): the flywheel's other end.
- [Cost engineering](../inference/cost_engineering.md).
- [Productionizing](../../system-design/productionizing.md), sections 2 and 11.
