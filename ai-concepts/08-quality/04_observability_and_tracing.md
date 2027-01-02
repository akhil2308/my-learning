# Observability and tracing for model applications

## The short version

Observability means being able to work out what your system did, and why, from the records it leaves, without adding new code after the fact.

For applications built on models, the ordinary signals of errors and latency are not enough. A request can succeed, return quickly and give a wrong answer. You also need to see what went into the model, what came out, which tools ran, how many tokens were used and whether the result was any good.

The central tool is a trace: the whole story of one request, as a tree of timed steps.

## The problem it solves, and where you meet it

A user reports that yesterday the assistant told them something wrong.

You search the logs. You find a line saying the request returned success in six seconds. Nothing tells you which documents were retrieved, what the prompt contained, which model version served it or whether a tool failed quietly on the way.

The wrong instinct is to try the question again and, when it answers correctly, close the ticket. The other is to log every prompt and response as plain text everywhere, and later discover you have copied customer data into a system many people can read.

The fix is to record each request as a trace with a span for every step, with the identifiers and numbers always captured, and the sensitive content captured deliberately, with access control and a retention limit. Then the ticket takes ten minutes: retrieval returned an old document, here it is.

You meet this when debugging, when the bill rises, when latency creeps and when someone asks whether quality got worse.

The judgment this buys is to tell apart a system that is broken from a system that is working and wrong. Only the first shows up in ordinary monitoring.

## How it works

You know tracing from services. A trace has one identifier and is made of spans. Each span has a name, a start, a duration, attributes and a parent.

For an agent, the tree looks like this when spoken aloud. At the top, one span for the whole agent run. Under it, a span for a model call, then a span for a tool execution, then another model call, then a retrieval, and so on. Loops become visible as repeated siblings. Where the time went is visible as the long span.

OpenTelemetry has conventions for naming these, called the generative AI semantic conventions. They give operation names such as chat, invoke agent, execute tool, retrieval and search memory, and attributes for the provider, the requested model, the model that actually answered, input and output tokens, tokens read from cache, tool names and conversation identifiers.

Two cautions. As of late 2026 these conventions are still marked as in development, so names can change, and they now live in their own repository. Pin the version of your instrumentation and expect some renaming.

And content is separate. Under these conventions, prompts and replies are not ordinary span attributes. Capturing them is opt in, precisely because they often hold personal data.

The usual plumbing applies. Instrument, send to a collector, and let the collector filter, redact, sample and export. Doing redaction in the collector means one place to get right, though the safest secret is the one never recorded at all.

Context must travel. If a run passes through a queue or a workflow engine, carry the trace context with the message, or you get disconnected fragments.

Finally, traces feed quality. Attach user feedback and automatic scores to the trace identifier. A bad score then leads you straight to the exact run.

## The picture to hold in your head

Think of tracking a parcel.

One tracking number. A line for each stop with a time. If it is late, you see where it sat. If it arrived damaged, you look at who handled it last.

The tracking number is the trace identifier. Each stop is a span. The contents of the parcel are the prompt and reply, which the carrier does not open and print on a public board.

What the picture gets right is one identifier, timed steps and care about contents. Where it breaks is that a parcel that arrives intact on time is a success. A request can do all that and still carry the wrong answer, so the tracking record needs a judgment about the contents attached from outside.

## The types, from simple to deep

### Structured logs

One record per model call with request identifier, model, tokens, latency and outcome.

An afternoon of work and already useful for cost. It cannot show the shape of a multi step run.

### Traces

Spans for every step, linked.

Choose them as soon as there is more than one call. The costs are instrumentation and storage.

### Metrics

Aggregates over time: request rate, errors, latency percentiles, time to first token, tokens per request, cost per tenant, tool failure rate, steps per run, how often a limit was hit.

Alert on these. Keep high variety values such as user identifiers out of metric labels, or the metrics store will suffer; that detail belongs in traces.

### Content capture

Full prompts and replies, stored separately with access control, retention and redaction.

Choose it for debugging and building test sets, where your privacy rules allow. The cost is risk.

### Quality signals

User thumbs, corrections, escalations, and judge scores on a sample of traffic.

This is what turns monitoring into improvement. A judge on every request doubles cost, so sample, and always score failures and complaints.

### Tools

You can send standard traces to a general back end such as Grafana, or use a product built for model applications, such as Langfuse or LangSmith, which add prompt views, datasets and scoring. Many teams use both. Prefer instrumentation based on open standards so that the destination can change.

### Sampling

Keeping every trace may be costly. Deciding at the start of a request is cheap and blind. Deciding after it finishes, in the collector, lets you keep every error, slow run, expensive run and complaint, plus a small share of the rest. It needs the collector to hold spans until the run ends, which is awkward for runs lasting many minutes.

### A walked example

The weekly bill has doubled with the same traffic.

The metric shows input tokens per request climbing since Tuesday. Output tokens are flat. Cached input tokens have dropped to almost nothing.

You open a recent trace. Each model call reports no cache read, and the calls within one run grow steeply. Comparing with a trace from Monday, the system prompt now begins with the current time, added in a change on Tuesday. The beginning of the prompt differs on every call, so the provider's cache never matches.

You move the time to the end. Cache reads return.

None of that needed the content of any user's message. Token counts, cache counts and a version attribute on the prompt were enough. Record those always.

### Reading a trace like an interviewer would ask

Suppose you are handed one slow run and asked what is wrong. Go in order.

First, look at the total and find the longest child. If one tool span holds most of the time, the problem is that service, and the model is innocent.

Second, count the model calls. Eight calls where two would do points to vague tool descriptions or unhelpful errors that force retries.

Third, look at input tokens from the first call to the last. Steep growth means large tool results are being carried forward.

Fourth, look for gaps with no span at all. That is time you are not measuring: waiting in a queue, starting a container, or code you never instrumented.

Fifth, read the finish reasons. A reply cut off because it hit the output limit often looks like a strange or broken answer to the user.

Saying those five checks aloud, in order, is a good answer to "how would you debug a slow agent," because it moves from the cheapest observation to the deepest.

### Service objectives for model features

Borrow the habit you already have from services. Choose a few measures users feel, such as time to first token and the share of runs that finish without error or limit. Set a target and an alert. Add one quality measure, such as the share of sampled runs the judge or a person marks acceptable. It is noisier than latency, so look at it over days and not minutes.

## What to do with this, and when to ignore it

Record on every model call: model requested and served, prompt version, token counts including cache, latency, time to first token, finish reason and error type.

Record on every tool call: name, duration, success and the size of the result.

Put the trace identifier in the response and in the feedback button, so a complaint arrives with its evidence.

Version prompts and tool definitions, and put the version on the span.

Decide your content policy before switching capture on: who can read it, how long it is kept, what is removed and how a deletion request reaches it.

Alert on things someone will act on: error rate, latency, cost per tenant, runs hitting limits.

Look at a handful of traces each week even when nothing is on fire.

The qualifier: for a script you run yourself, printing the prompt and reply is enough. The instrumentation earns its keep when other people use the system.

## Scenarios where this pays off

### Slow and nobody knows why

The symptom is long responses. The mechanism might be a slow tool, a queue or many model calls. The trace shows which in one look.

### Correct status, wrong answer

The symptom is a complaint with green dashboards. The mechanism is bad retrieval or context. The fix begins by reading the retrieval span and the prompt.

### A runaway loop

The symptom is a cost spike from few users. The mechanism is repeated tool calls. The fix is a step limit and an alert on steps per run.

### Broken traces across a queue

The symptom is half a story in each trace. The mechanism is context not passed with the message. The fix is to inject and extract it.

### Sensitive data in the telemetry

The symptom is customer details visible in a dashboard. The mechanism is content capture left on. The fix is to turn it off, redact in the collector, purge what was stored and restrict access.

### A first week plan

If a service has no tracing at all, do not try to capture everything. On the first day, add one span per model call with model, tokens, latency and errors. Next, wrap tool calls and retrieval, and join them under a parent for the run. Then put the trace identifier into your responses and logs. Only after that build a dashboard, with four charts: errors, latency, tokens and cost, and runs that hit a limit.

Content capture and judge scoring come later, once someone has agreed who may read what.

## Questions to answer out loud

Why is ordinary monitoring insufficient here?

Pause and answer.

A request can be fast and successful and still wrong or needlessly expensive. You need inputs, steps, tokens and quality signals.

What should a trace of an agent run contain?

Pause and answer.

A parent span for the run and children for each model call, tool call and retrieval, with models, tokens, timings, errors and versions.

Why is content capture opt in?

Pause and answer.

Prompts and replies often contain personal or confidential data, so storing them needs a deliberate policy.

Why not put user identifiers in metric labels?

Pause and answer.

The number of distinct series explodes. Keep per user detail in traces or logs.

How does tracing connect to evaluation?

Pause and answer.

Scores and feedback attach to traces, and bad traces become new test cases.

## The practice problem

Under an hour. Take a small agent and add OpenTelemetry spans by hand for the run, each model call and each tool call, exporting to the console.

Before running, write down how many spans one question will produce and which will be longest.

Run it, then make a tool fail.

You pass if predictions came first, the parent and child links are correct, token counts are on model spans, the failure is marked on the tool span and no prompt text appears. You fail if you relied on automatic instrumentation you cannot explain.

## The thirty-second version

Trace each request as a tree of model calls, tool calls and retrievals. Always record models, versions, tokens, timings and errors. Follow the OpenTelemetry generative AI conventions, remembering they are still in development. Capture content only deliberately, redact it and limit its life. Keep failures and expensive runs, attach quality scores and turn bad traces into tests.

## Sources, for reading, not listening

- OpenTelemetry, generative AI semantic conventions page, showing the move to a new repository: https://opentelemetry.io/docs/specs/semconv/gen-ai/
- Dash0, OpenTelemetry GenAI semantic conventions explained, September 2026: https://www.dash0.com/knowledge/opentelemetry-genai-semantic-conventions-explained

Connected docs in this section: 08-quality/02_evaluating_agents_and_llm_as_judge.md, 08-quality/03_hallucination_and_grounding.md, 04-inference/06_cost_latency_and_routing.md
