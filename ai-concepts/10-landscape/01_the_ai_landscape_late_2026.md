# The AI landscape, late 2026

## The short version

This is a snapshot taken at the start of January 2027. It will go out of date quickly, and model names will go first.

So it is organised around shifts that are likely to last longer than any release: models arrive very often, strong open weight models trail the best closed ones by a modest and uneven gap, reasoning and long agent tasks are normal, connecting agents to tools has become standardised and rules are catching up.

Hold the names loosely and the shifts firmly.

## The problem it solves, and where you meet it

Someone in a meeting says, "we should move to the new model, it is much better."

The wrong instinct is to agree because of a launch chart. The other wrong instinct is to say the current one works and refuse to look. Within a few months your choice may be dearer than it needs to be, or on a deprecation path.

What you want is a standing ability to answer: what changed, does it matter for our tasks and how would we know. That needs a map of the kinds of things that change and a small evaluation set of your own.

You meet this when choosing models, planning a budget, interviewing and deciding what to learn next.

The judgment this buys is to tell apart news that changes your design from news that only changes a name in your configuration.

## How it works

Think of the field as layers, from the bottom.

Chips and data centres set the price and supply of computation. Models are trained on them. Serving systems run the models. Interfaces and protocols connect them to tools. Applications and agents sit on top. Evaluation and governance run alongside every layer.

A change low down, such as cheaper inference, slowly changes what is worth building higher up. A change high up, such as a new protocol, changes your code but not what models can do.

When you hear news, place it in a layer and ask what it changes for you: quality on your tasks, cost, latency, privacy, or the amount of code you maintain.

## The picture to hold in your head

Think of a city's transport during a period of rapid building.

New vehicles appear every month. Roads and rail are extended more slowly. Traffic rules are written after the vehicles arrive. A person who memorises vehicle models is soon behind. A person who knows which routes they travel, and times the journey, can judge any new vehicle in a day.

Vehicles are models. Roads are infrastructure and protocols. Rules are regulation. Timing your own route is your evaluation set.

What the picture gets right is that your own route is the test. Where it breaks is that vehicles do not usually change what journeys are possible. Models sometimes do, so once in a while retry a thing that used to fail.

## The types, from simple to deep

### Frontier closed models

Used through an interface, with weights held by the maker.

Late 2026 was crowded. Anthropic announced Claude Fable 5.2 and Mythos 5.2 in November and Claude Opus 5.6 and Sonnet 5.6 in December. An industry roundup reports releases from Google in the Gemini 4 line in October and November, and a new GPT model from OpenAI in December. Several others released models in the same weeks.

The useful lesson is the pace. Any design that assumes one model for years is assuming something that has not been true.

Vendors now commonly offer a family at different sizes and prices. The practical design is routing: a cheaper model for ordinary work, a stronger one when a task calls for it, chosen by measurement.

### Open weight models

Weights you can download and run.

A December roundup described open models as trailing the closed frontier by a few months through 2025 and 2026. It also noted that several large late 2026 releases came without weights, or with weights promised later, so the gap at the very top may be widening while capable mid sized open models keep appearing.

Choose open weights for privacy, control, fixed versions or high steady volume. The cost is operating them. Read the licence, since open weights does not always mean free use.

### Reasoning and effort

Models that work through a problem before answering are ordinary now, often with a setting for how much effort to spend. Your job is choosing the setting per task, since effort costs time and money.

### Agents

The centre of attention moved from answering to doing: coding agents working for long stretches, browser and computer use, research assistants. The limiting factors are reliability, context over long tasks, cost and security, more than raw cleverness. That is where engineering skill counts.

### Standards

The Model Context Protocol revised its core in July 2026 to be stateless. The Agent to Agent protocol reached a first stable version, announced in April 2026. Agent skills became an open format. OpenTelemetry's conventions for generative AI were still in development.

### Rules

Europe amended the timetable of its AI Act in July 2026, pushing high risk duties to late 2027 and 2028. In the United States, states and the federal government continued to pull in different directions. India tightened rules on synthetic content and moved towards full data protection compliance in May 2027.

### What stayed the same

Tokens cost money. Context is finite. Models state false things with confidence. Untrusted text can hijack an agent. Evaluation on your own tasks beats public charts. Ordinary engineering, meaning queues, retries, permissions, tracing and tests, is most of what makes a system work.

## What to do with this, and when to ignore it

Keep a set of thirty to fifty tasks from your product. When a model appears that might matter, run it and compare quality, cost and latency. An afternoon, then decide.

Keep the model behind a thin interface, with its name in configuration, and record the version on every trace.

Watch deprecation notices for what you already use. Those are the news that forces action.

Set a fixed time, perhaps an hour every two weeks, to catch up. Ignore the rest of the stream.

For interviews, do not recite releases. Explain a mechanism, a trade off and how you would measure. That stays valid when every name here is old.

The qualifier: if your system works, meets its cost and has no deprecation ahead, you may ignore most announcements for months.

## Scenarios where this pays off

### A forced migration

The symptom is a retirement notice for a model you depend on. The mechanism is an unplanned dependency. With an evaluation set, it is a routine week.

### A bill that crept up

The symptom is rising spend. A newer smaller model may now pass your tasks. The fix is to test and route.

### A feature that failed last year

The symptom is a shelved idea. Models changed. Rerun the old tasks before dismissing it again.

### A benchmark driven switch

The symptom is a move justified by a public score, followed by complaints. The fix is your own tasks first.

### Vendor claims in a review

The symptom is a decision resting on a slide. The fix is to ask what was measured, on what and how often it was repeated.

### A walked example

A new model is announced and claims to be cheaper and better.

You check that it is available in your region and what happens to data. You run your forty tasks three times on both. Quality is equal on thirty seven, better on one and worse on two, both involving a strict output format. Cost is lower. You adjust the format handling, rerun, route a tenth of traffic to it, watch error rates and judge scores for a week and then move the rest, keeping the old one available.

Nothing in that depended on the marketing.

### How to read an announcement

Take the claim and ask five things. What was measured? A coding benchmark says little about your customer replies. Who measured it, the maker or someone independent? At what effort setting and price, since a headline score may use a costly mode you will not run? Is it available to you, in your region, with terms you can accept? And what breaks, meaning request formats, output habits, tool calling behaviour and rate limits?

Prompts that were tuned carefully to one model often behave differently on the next, including the next from the same maker. Budget for that. It is another reason to keep your prompts versioned and your tasks ready.

### Where your existing skills fit

Much of what the landscape now demands is backend engineering under a new name. Long agent runs need durable execution. Tool access needs authentication and authorisation. Cost control needs caching, routing and metering. Debugging needs tracing. Safety needs least privilege. Quality needs tests in the pipeline.

The parts that are new are narrower than they look: understanding how models fail, building evaluations for behaviour that varies and designing context. If you already run services in production, learn those three deeply and describe the rest in the vocabulary you now have. That is a strong position to interview from.

### What to watch in the coming year

These are questions and not predictions. Does the gap between open and closed models widen at the top? Do agents become reliable enough for longer work without review? Do the connection standards settle, or keep changing under your code? Do prices for a given level of quality keep falling, and does your spending fall with them or rise because you use more? And which rules actually get enforced? Check each against evidence when you return to this page.

## Questions to answer out loud

How would you evaluate a newly released model?

Pause and answer.

Run my own task set with repeats, compare quality, cost and latency, check data terms, then roll out gradually with a way back.

When would you choose open weights?

Pause and answer.

When privacy, control, version stability or steady high volume justify operating it.

What changed most in how systems are built?

Pause and answer.

More work is delegated to agents over long tasks, so reliability, context, security and observability matter more.

What has not changed?

Pause and answer.

The need to verify outputs, control permissions and measure on your own data.

How do you keep current without drowning?

Pause and answer.

Watch what you depend on, schedule a short regular review and let my evaluation set decide what matters.

## The practice problem

Under an hour. Pick one model you use and one alternative.

Write ten tasks from real work. Predict the winner on quality and on cost.

Run each twice on both.

You pass if predictions came first and you end with a written decision and the evidence for it. You fail if you decided from reputation.

## The thirty-second version

Releases are constant, open models trail closed ones by an uneven gap, reasoning and agents are normal, connection standards are settling and rules are still moving. None of that removes the need to evaluate on your own tasks, keep models replaceable and do the ordinary engineering. This snapshot is from January 2027, so verify before relying on it.

## Sources, for reading, not listening

- Anthropic newsroom: https://www.anthropic.com/news
- Vedcraft, frontier model roundup, November and December 2026: https://vedcraft.com/tech-news/ai-model-roundup-gpt-6-3-astra-mai-code-2-1-ergo/
- ProjectCOZY, the state of open-weight models, December 2026: https://projectcozy.me/blog/open-weight-models-december-2026
- Model Context Protocol blog, 2026-07-28 specification: https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Future of Privacy Forum, AI Act timeline: https://fpf.org/blog/the-ai-act-implementation-timeline-what-changes-under-the-ai-omnibus/

Connected docs in this section: 04-inference/06_cost_latency_and_routing.md, 08-quality/01_evals_and_benchmarks.md, 10-landscape/02_glossary.md
