# Observability and cost

## In one breath

Observability is being able to ask what your system is doing from the data it sends out, including questions you did not plan for. Cost awareness is knowing what each part of the system spends and why. They belong together, because both start with measuring per request, per feature and per owner.

## The problem it solves

A user says the assistant was slow this morning. You have thousands of log lines, a processor chart that looks normal and no way to follow that one request. You guess, restart something and hope.

Then the monthly bill arrives at double the usual. It shows services and totals, but not which feature or which team caused it. Logging itself turns out to be one of the larger lines.

The wrong fix is to collect everything and keep it forever. The other wrong fix is to cut logging and shrink machines until something breaks.

The real job is to collect the signals that answer real questions, to alert people only when users are being hurt, and to know what a unit of your business costs, such as one conversation or one processed document.

You meet this in every production system, in incident reviews and in the interview question, how would you know it is broken?

## Building the picture

Start with logs. A log is a record of one event. Make each one structured, meaning fields a machine can filter, not a sentence to be searched by hand.

Logs tell you about single events. They are expensive to count across millions of requests. So add metrics, which are numbers measured over time: requests, errors, response time, queue depth. Metrics are cheap to store and quick to graph, but they cannot tell you about one particular request.

So add traces. A trace follows one request through every service. Each step is a span with a start, a duration and some attributes. The slow step now stands out.

Then connect the three. Put the trace identifier in every log line. Now you go from an alert on a metric, to an example trace, to the logs of the failing step.

This only works if the identifier travels with the request, through HTTP headers and also inside queue messages. Where it is dropped, the story ends.

Finally, add meaning. Record which tenant, which feature and which version. Without these you know something is slow, but not for whom or since which release.

Where it breaks: every extra label and every stored event costs money. A metric labelled with a user identifier creates a separate series for each user, which is called high cardinality, and the bill and the database both suffer.

## The mental model

Think of a doctor.

Metrics are the temperature and pulse, which say that something is wrong. Traces are the scan, which shows where. Logs are the patient's diary, which says what happened at a particular moment. The household budget is cost: you need to know not just that money went out, but on what.

The takeaway line is this. Alert on what users feel, investigate with traces and logs, and measure cost in units you care about.

## The types, going deeper

### OpenTelemetry

OpenTelemetry is the vendor neutral standard for producing this data. Its current signals include traces, metrics, logs and baggage, which is context carried along with a request. Profiles, which show where code spends resources, are still being developed.

The usual shape is a software development kit in each service and a collector that receives, filters and forwards the data. The collector is a good place to remove sensitive fields, sample traces and send to more than one backend without changing application code.

### The cloud services

Amazon offers CloudWatch and X-Ray. Azure offers Azure Monitor with Application Insights. Google Cloud offers Cloud Monitoring, Cloud Logging and Cloud Trace. Many teams also use Grafana with Prometheus, Loki and Tempo, or a commercial platform.

Each cloud also records who did what to your resources: CloudTrail on Amazon, the activity log on Azure and audit logs on Google Cloud. Those answer security and change questions, and they are the first place to look after an unexplained change.

### What to measure

Google's reliability book names four golden signals: latency, traffic, errors and saturation. Saturation means how full something is, such as connections, memory or queue age.

Look at percentiles, not averages. If the average is one second, one user in a hundred might still be waiting twenty. The ninety fifth and ninety ninth percentiles show that tail.

Separate the latency of successful and failed requests. A fast error can make the average look better during an outage.

For a service using language models, add tokens in and out, time to the first token, tool call failures, retries and a quality measure from evaluations or user feedback.

### Objectives and error budgets

A service level indicator is a measurement, such as the share of requests that succeed quickly. A service level objective is the target, such as ninety nine and a half percent over thirty days. A service level agreement is a promise to a customer with consequences.

The error budget is what is left over: the amount of failure you are allowed. If the budget is healthy, ship faster. If it is nearly gone, slow down and fix reliability. It turns an argument into a number.

### Alerting

Alert on symptoms that users feel, and investigate causes afterwards. A high processor reading with happy users is not a reason to wake anyone. Rising errors are.

Every alert should need a person, now, and should say what to do first. An alert that is usually ignored teaches people to ignore the important one.

Alerting on how fast the error budget is burning works well. A fast burn pages someone. A slow one opens a ticket.

Also alert on silence. A worker that stopped entirely produces no errors at all, so watch queue age or the time since the last success.

### Sampling

Keeping every trace is often too expensive. Head sampling decides at the start of a request, which is simple but may discard the interesting ones. Tail sampling decides after it finishes, so you can keep all errors and slow requests and a small share of the rest. Tail sampling needs the collector to hold spans for a while, which takes memory.

Metrics should count every request even when traces are sampled.

### Sensitive data

Logs and traces easily capture passwords, tokens, personal details and full prompts. Once stored, they are copied to places with wider access. Decide what may be recorded, remove or mask it before it leaves the service, limit who can read it and set how long it is kept.

### Where cloud money goes

The large lines are usually compute that is running, databases, storage that only grows, data transfer, logging and, for you, model calls.

Common waste includes idle test environments, oversized machines, disks and snapshots nobody uses, logs kept forever and data crossing zones or regions without reason.

### Making cost visible

Tag or label every resource with owner, environment and service, and enforce it in infrastructure code. Separate accounts, subscriptions or projects for each environment make the split clear with little effort.

Set budgets and anomaly alerts, so you hear about a jump in a day and not at the end of the month. Remember that a budget alert informs you. It usually does not stop spending.

Then compute a unit cost: total spend for a feature divided by the units it served, such as cost per thousand conversations. A bill that doubles while usage triples is good news.

### Lowering cost in a sensible order

First, delete what is not used. Second, right size what is oversized, using measured usage. Third, switch things off when nobody needs them, and scale with demand. Fourth, commit to usage you are sure of, through savings plans, reservations or committed use discounts. Fifth, use cheap interruptible capacity for work that can restart. Only then redesign.

Committing first is a classic mistake, because you lock in the waste.

For model calls, send less context, cache repeated results, use a smaller model where it passes your evaluations and set limits per tenant. Always measure quality alongside cost, or you will save money by becoming worse.

### A walked investigation

The error budget alert fires. The error chart shows timeouts starting at ten fifteen, only on the chat route. The deployment record shows a release at ten ten.

You open a slow trace. The retrieval span takes eight seconds, and inside it there are forty separate database queries where there used to be one. The trace identifier leads to logs showing the new code path.

You roll back first, confirm that latency returns, and then fix the query at leisure. Afterwards you add a test that fails if that path issues many queries.

Notice the order. Stop the harm, then understand it completely.

### Cost of observing

The tools that watch the system have their own bill. Log ingestion is often the largest part. Log levels you can change without a release, sampling, shorter retention for noisy data and cheaper storage for old data all help. Keep what you need for security and audit according to its own rules.

### Runbooks and learning from incidents

An alert should link to a short runbook: what this means, what users see, the first checks and the safe ways to stop the harm. Write it while calm. The person woken at three in the morning may not be the one who built the service.

After an incident, write down what happened, in order, and what made it possible. Avoid blaming a person. Ask why the system let a normal mistake cause harm, and why it took as long as it did to notice.

Then choose a few concrete actions with owners. Often the most valuable one is a signal that would have shown the problem earlier, followed by a way to limit how far it can spread.

Test your alerts from time to time by causing the condition in a safe environment. An alert that has never fired may be broken, and you will only learn that during the incident it was meant to catch.

## In the real world

For a multi agent system, give each run one trace and each model call and tool call its own span, with the model name, token counts, outcome and duration. Carry the run identifier through queues and workflow steps. Then one question, why did this run cost ten times more than usual, has an answer: you can see the agent that looped and the tool that kept failing. Add a step limit and a spend limit so the next loop stops itself.

## Questions to sit with

### All dashboards are green but users say it is broken. How?

Think before listening on.

Answer: You are measuring the machines and not the user's experience. The average may hide a slow tail, one tenant or region may be failing, or the response may succeed with a wrong result. Measure from the user's side, split by tenant and add a check of the real path.

### Why not put the user identifier as a metric label?

Think before listening on.

Answer: Each distinct value creates its own time series, so storage and query cost grow with your user count. Put it on traces and logs, which are built for individual detail, and keep metric labels to a small known set.

### The bill jumped forty percent overnight. Where do you look?

Think before listening on.

Answer: Break the cost down by service, then by resource and tag, and compare with the previous day. Check the audit log for new resources or changes, then usage: traffic, logging volume, data transfer and model tokens. Also consider that a key may have been stolen, and revoke it if so.

### What would you alert on for a background worker?

Think before listening on.

Answer: Age of the oldest message, failures landing in the dead letter queue and time since the last successful job. Processor use alone says little, and a stopped worker can look perfectly calm.

### Is more data always better for debugging?

Think before listening on.

Answer: No. Noise makes the useful record harder to find, costs money and increases the chance of storing something sensitive. Collect what answers a question you expect, keep high detail for errors and slow requests, and review what nobody has ever queried.

## Practice

First, instrument two small services with OpenTelemetry and call one from the other. You pass if one trace shows both, with the trace identifier in the logs.

Second, write one service level objective for a service you know and calculate the error budget in minutes or requests. You pass if you can say what you would do when half is spent in one day.

Third, estimate the cost of one request, including model tokens. You pass if you can name the largest part and one safe way to lower it.

## Related docs

The capacity estimation doc in the system design resilience folder helps with the arithmetic. The queueing theory doc in the requests folder explains why saturation hurts latency.

## Sources

- OpenTelemetry, signals: https://opentelemetry.io/docs/concepts/signals/
- Google, Site Reliability Engineering, monitoring distributed systems: https://sre.google/sre-book/monitoring-distributed-systems/
- Amazon Well-Architected, cost optimization pillar: https://docs.aws.amazon.com/wellarchitected/latest/cost-optimization-pillar/welcome.html
