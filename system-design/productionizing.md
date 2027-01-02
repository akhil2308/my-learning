# Putting an Application into Production

## In one breath

A working feature is the start. Production means it keeps working for strangers at three in the morning. Assume every part will fail, every release might be bad and every input might be hostile.

## The problem it solves

It works on your machine. Then a dependency slows down and every request hangs. A release breaks something and nobody knows how to undo it. A customer reports an error and there is nothing in the logs. The disk fills with old records. The backup, it turns out, never ran.

None of these is a bug in the feature. They are missing habits around it. An interviewer asking "how would you productionise this?" wants to hear the categories and which you would do first.

## Building the picture

Walk the life of one service.

First it must start correctly. Settings come from outside the code, and missing ones stop it immediately with a clear message.

Then you must see inside it. Logs say what happened, measurements say how much and how often, and traces show where the time went.

Then the platform must manage it. It needs to know when to restart it and when to send it traffic, and it must stop without dropping requests.

Then the world must be allowed to misbehave. Set time limits on every call, retry carefully, refuse work when overloaded and stay partly useful when a dependency is down.

Then lock it: identity, permissions and input checks.

Then protect the data: controlled schema changes and backups you have restored.

Then ship safely: automated tests, one identified build and a rehearsed way back.

Finally, be told when users suffer, with instructions for what to do.

Follow one request through a production service. It arrives over an encrypted connection. The edge gives it an identifier and checks the rate limit. The service verifies the token, then checks this user owns the record. It validates the input. It queries the database with a time limit, through a pool. It calls another service with a time limit and a circuit breaker. It logs the outcome with the identifier, adds to its latency measurements and closes its trace spans. If the other service is down, it returns a reduced but honest answer.

Your feature was perhaps two of those steps. The others are what this page is about.

## The mental model

Think of opening a restaurant, not cooking a dish.

The recipe is your feature. Production is everything else: a fire exit, a smoke alarm, a supplier backup, a till that balances, staff who know what to do when the gas goes off and a way to pull a bad dish from the menu.

You do not build all of it before the first customer. You do put in the fire exit.

The takeaway line is this. Do first what prevents disaster and what lets you see.

## The types, going deeper

### Configuration

Values that differ between environments come from the environment, and the same image runs everywhere. Rebuilding for each environment means you ship something you did not test.

In FastAPI, a settings class can read and validate them at start. Feature flags separate releasing code from turning it on, and give you an off switch.

**How it fails.** Old flags accumulate until nobody knows which combinations work. Delete them.

### Logs, measurements, traces and errors

Write structured logs to standard output, each with a request identifier carried to every downstream call. Never log passwords, tokens or unnecessary personal data.

For each service measure request rate, errors and duration. Look at the slow percentiles, not only the average. For each resource, such as a pool or disk, look at how full it is, whether work is waiting and errors. Also watch a few business numbers, such as orders per minute.

OpenTelemetry traces follow one request across services. An error tracker groups exceptions and shows which release began them.

**What it costs.** Storage and money, which grow fast. Sample traces and set how long data is kept.

**How it fails.** Measurements labelled with user identifiers multiply until the metrics system falls over.

### Health and shutdown

A liveness check asks whether the process is stuck and should be restarted. A readiness check asks whether it can take traffic now.

Do not make liveness depend on the database. If the database blips, every copy restarts at once and makes it worse.

On the termination signal, stop taking new requests, finish current ones within a deadline, close connections and exit. Keep nothing important in memory or on local disk.

### Reliability

Give every network call a time limit: database, cache, queue and other services. One call without a limit can tie up every worker.

Retry only temporary failures of operations that are safe to repeat, with growing random delays and a cap. Accept an idempotency key on anything that creates or charges.

A circuit breaker stops calling a failing dependency for a while. Separate pools keep one slow dependency from consuming everything. Bounded queues and early refusal protect you under overload. Messages that keep failing go to a dead letter queue.

Decide what each failure looks like to the user. Without recommendations, show popular items. Without the cache, be slower. Without payments, say so and do not pretend.

**How it fails.** The fallback path has never run, and it has its own bug.

### Security

Verify identity, then check permission for the specific record on every request. Validate input by type and length. Use parameterised queries. Limit request rates. Encrypt connections. Scan dependencies. Give the database user and the running service only the rights they need. Keep a record of sensitive actions.

### Interface contracts

Decide how you will version before outside users depend on you. Return errors in one shape, with a code, a plain message and the trace identifier. Use status codes correctly, because clients decide whether to retry from them. Paginate every list from the start, preferably with a cursor. Keep the generated documentation accurate. Say how you will announce removals.

### Data

Keep schema changes as versioned files, run by the deployment. During a rolling release, old and new code run together, so change in steps: add the new column, write both, fill old rows, read the new one, then remove the old. This is expand and contract.

```sql
ALTER TABLE users ADD COLUMN display_name text;
```

This adds an optional column that old code simply ignores. Renaming an existing column in one step would break it.

Some changes lock large tables. Build indexes without blocking where the database allows, and set a lock time limit.

Size connection pools against the database limit. Know two numbers: how much data you may lose, called the recovery point objective, and how long recovery may take, the recovery time objective. Restore a backup on a schedule to prove both.

Watch for one query per row, index what hot queries filter on, and decide how long to keep growing tables.

**How it fails.** Replication is mistaken for backup, and a mistaken delete reaches every copy.

### Background work

Do not make users wait for email, documents or video. Queue it and answer "accepted" with a way to check. Expect messages more than once. Publish events through an outbox. Make sure scheduled jobs do not run once per replica. Alert when the oldest waiting message gets old.

### Performance

State targets as numbers, such as ninety nine percent of requests under three hundred milliseconds at five hundred a second. Load test until it breaks, in a safe environment, to learn what gives way first. Measure before optimising or caching.

### Delivery

Each change runs lint, type checks, tests and security scans, and produces one tagged image. Deploy that exact tag, never "latest." Use many fast tests, fewer tests against a real database and a few end to end checks. Test failure paths too.

Release small changes often, to a small share of traffic first, watch errors and latency, and keep a rehearsed one step rollback. Remember that rolling back code does not roll back data.

### Alerts and incidents

Page on what users feel, such as errors and slowness, not on high processor use alone. Every page needs an action and a runbook.

A service level objective is a target such as ninety nine point nine percent success over a month. The allowed failure, about forty three minutes of total outage in thirty days, is the error budget. Alert when it is being spent too fast.

After a real incident, write what happened and what will change, without blaming people.

### Runtime and the forgotten

Set resource requests and limits. Keep times in universal time and convert for display. Set billing alerts. Know each outside provider's limits and what you do when it is down. Write down why decisions were made. Ask what happens if each part, or a whole zone, disappears.

### What to do first

Pause here. You have one week. What comes first?

Secrets and settings out of the code. Then logs and error tracking, so you can see. Then health checks and clean shutdown. Then time limits everywhere. Then migrations in the pipeline and a restored backup. Then a few measurements and alerts, tests with rollback, and rate limits with permission checks. Tracing and the rest follow as real problems appear.

Permission checks move to the front the moment strangers' data is involved.

### Before launch

Write a short review that answers a few questions. What are the targets for availability and speed? What is the expected load, and what breaks first? What happens when each dependency is down? How do we roll back? Who is paged, and what do they do? What personal data is held, and can it be deleted?

If a question has no answer, that is a finding. Decide whether to fix it now or accept it openly.

### Single points of failure

Draw the parts and, for each, ask what happens if it stops. Databases, load balancers, queues, a single zone, an outside provider, and also one person who alone knows how to deploy. Run anything stateful across zones, and document what only one person knows.

Try it. Kill a pod in a test environment and watch. It costs almost nothing and often finds a missing readiness check or a lost job.

### Cost

Cost is an operational property too. Label resources by owner, set alerts on spending, shorten log retention and remove forgotten environments. For model calls, track spend for each request and customer, with a hard limit, because a loop can be expensive very quickly.

## In the real world

Google's book on running production systems names four signals for a user facing service: latency, traffic, errors and saturation. It advises paging mainly on symptoms and only when a person can act.

Follow a bad release. It goes to five percent of traffic. Errors rise, an alert fires and points to a runbook. The engineer rolls back in one step. The error tracker names the release and the line. Total harm is a few minutes for a few users.

## Questions to sit with

One. A slow third party takes your whole service down.

Answer: No time limit and a shared pool. Add limits, isolate that pool, break the circuit and degrade the feature.

Two. Every pod restarts during a database hiccup.

Answer: Liveness depends on the database. Move that to readiness or remove it.

Three. A release added a required column and old pods failed.

Answer: The change was not backward compatible. Add it as optional, fill it, then require it.

Four. You get forty alerts a night and ignore them.

Answer: Delete or demote those without an action. Alert on user symptoms and budget use.

Five. Your backups have never been restored.

Answer: You do not know that you have backups. Restore one and time it.

Six. An interviewer asks what differs for an agent service.

Answer: Long slow calls, cost per request, limits on steps and spending, saved run state, and measuring answer quality as well as errors.

Seven. Can you skip tracing for one service?

Answer: Often yes at first, though it still helps see where time goes. Add it when calls cross services.

## Practice

**Task one, forty five minutes.** Score one of your services against each heading above as done, partial or missing. **Pass:** evidence for each "done," and three gaps ranked by harm. **Fail:** ticks from memory.

**Task two, thirty minutes.** Make a dependency slow in a local setup and watch. **Pass:** you show the time limit and fallback working. **Fail:** you read the code instead.

**Task three, thirty minutes.** Rehearse a rollback and a database restore. **Pass:** you record how long each took. **Fail:** you describe how you would.

## Related docs

- [Stateless design](compute/stateless_design.md)
- [Backpressure and load shedding](requests/backpressure_load_shedding.md)
- [Caching](caching.md)
- [Idempotency and retries](data/idempotency_retries.md)
- [Infrastructure security](security/infrastructure_security.md)
- [Web and API attacks](security/web_api_attacks.md)

## Sources

- [Monitoring distributed systems, Google](https://sre.google/sre-book/monitoring-distributed-systems/)
