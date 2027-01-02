# Backpressure, Load Shedding and Admission Control

## In one breath

When more work arrives than you can do, you must choose what happens. A system that refuses some work keeps serving. A system that accepts everything slows down until it serves nobody. Backpressure asks the sender to slow down, and load shedding drops work on purpose.

## The problem it solves

Your service handles a thousand requests a second. A sale starts and two thousand arrive. Nothing rejects them, so they wait in queues. Waiting grows to ten seconds. Users give up and press refresh, which adds more requests. Your servers are fully busy, and almost every answer they produce goes to someone who has already left.

This is called congestion collapse. The useful output, the work that actually reaches a waiting user, is called goodput, and it can fall close to zero while the machines run at full power.

Rate limiting stops one greedy client. This problem is different: every client is behaving, and there are simply too many.

You meet it in traffic spikes, slow databases, Kafka consumers falling behind and agent workflows that fan out into hundreds of model calls.

## Building the picture

Picture one worker that takes a tenth of a second per request. It can do ten a second. Send it eight a second and it copes, with small waits. Send twelve a second and two extra pile up every second. After a minute, a hundred and twenty are waiting, and a new arrival waits twelve seconds. The queue did not help. It only hid the problem and made it later.

So give the queue a limit. Now, when it is full, something must happen. Either the sender waits, or the sender is told no.

If the sender is your own code, making it wait is natural. It cannot produce more until there is room, and that slowness travels back to whoever feeds it. This is backpressure.

If the sender is the public, you cannot make the world wait politely. So you reject quickly and cheaply, before spending any real effort. This is load shedding.

Now notice that not all work is equal. Dropping a recommendation request is fine. Dropping a payment is not. So sort requests by importance and shed the least important first.

And notice the wasted work. A request that has waited longer than its caller is willing to wait should be thrown away, not processed. So each request carries its remaining time.

Last, the clients. If a rejected client retries instantly, your refusal created more traffic. Clients must wait, add randomness and give up eventually.

Follow an overload with and without protection. A service can handle two hundred requests a second and three hundred arrive. Without limits, a hundred extra pile up every second. After half a minute there are three thousand waiting, and a new request waits fifteen seconds. Callers give up after three. From then on, nearly everything the service completes is useless, and retries push arrivals above four hundred.

Now cap the waiting line at a hundred. The service still completes two hundred a second. A hundred a second are refused at once with a suggestion to come back. Those accepted wait about half a second and succeed. The same hardware and the same traffic give two hundred useful answers a second instead of nearly none.

## The mental model

Think of a popular restaurant at lunch.

The kitchen can cook only so fast. A good host lets people wait a little, then says "no tables for now, try in twenty minutes." A bad host seats everyone. Orders take an hour, people walk out after their food is started, and the kitchen cooks meals for empty chairs.

A limited waiting area is the bounded queue. Turning people away at the door is shedding. Telling the waiters to stop taking orders until the kitchen catches up is backpressure.

The picture breaks a little. A restaurant sees its crowd. A service often does not know how long requests have been waiting unless you measure it.

The takeaway line is this. Every queue needs a limit, and every limit needs a decision about who gets refused.

## The types, going deeper

### Bounded queues and concurrency limits

```python
sem = asyncio.Semaphore(50)

async def call_downstream(payload):
    async with sem:
        return await client.post(url, json=payload, timeout=2.0)
```

This allows fifty calls at once. Others wait for a free slot.

Be careful: the waiting tasks are themselves a queue. If you create a new task for every incoming item without limit, memory still grows. Limit where work enters, not only where it leaves.

**When to pick it.** Around every fragile dependency.

**What it costs.** A number to choose and tune.

**How it fails.** Too low and you waste capacity. Too high and it protects nothing.

### Backpressure that already exists

The network protocol TCP slows a sender when the receiver's buffer fills. HTTP/2 has flow control for each stream. Kafka consumers pull messages, so they take only what they can handle, and the growing backlog, called consumer lag, is visible pressure you can alert on.

It breaks with push and forget: unbounded task creation, unbounded thread pool queues and producers that never look at queue depth.

**How it fails.** Pressure reaches a synchronous caller with a timeout, and becomes errors. That is acceptable if those errors are handled.

### Load shedding

Reject at the entry, before parsing large bodies, opening database connections or running business logic. A refusal that costs a fraction of a millisecond protects work that costs a hundred.

Decide using signals that show overload directly. Time spent waiting in the queue is usually the best. Number of requests in progress is also good. Processor use alone is a poor signal, because a service stuck waiting on a database can be overloaded while the processor is idle.

Answer with too many requests, which is 429, or service unavailable, which is 503, and say when to retry.

**When to pick it.** Any public facing service.

**What it costs.** Some users are refused, and you must classify requests in advance.

**How it fails.** Health checks get shed, so the platform thinks healthy machines are dead and restarts them, which makes the overload worse. Give health checks their own priority.

### Priorities and reserved capacity

Label each request as critical or optional. Reserve part of your capacity for critical work, so a flood of listing requests cannot starve payment creation. Switching off optional features under pressure is also called graceful degradation, or brownout.

**How it fails.** Every team marks its traffic critical, and the labels mean nothing.

### Deadlines

Pause here. A user's app gives up after three seconds. Your request waited two and a half in a queue. Should you start a database query that takes two seconds?

No. Nobody will read the answer. Pass the remaining time to each next service, and let any step that cannot finish in time stop at once. The gRPC system carries deadlines like this. In plain web services you pass a header and check it.

**How it fails.** One layer ignores the deadline and keeps working, or machine clocks disagree when you send an absolute time.

### Adaptive concurrency

A fixed limit goes stale as code and hardware change. Adaptive limits measure their way to the right value. While latency stays near its normal level, raise the limit slowly. When latency rises, cut it sharply. Adding slowly and cutting by a fraction is the same idea TCP uses for congestion.

A related idea for queues is called CoDel, short for controlled delay. It watches how long items wait, not how many there are, and drops work when waiting stays above a target for a while.

**When to pick it.** Large fleets with changing load.

**What it costs.** Behaviour that is harder to predict.

**How it fails.** The limit follows a slow but healthy dependency downwards and refuses good traffic.

### The retry storm

Overload handling fails if clients hammer you. Clients should wait longer after each failure, add random variation, and obey the suggested retry time. A retry budget keeps retries to a small share of traffic, often around a tenth. A circuit breaker stops calling a dependency that is clearly down, and tries again after a pause.

Never retry an action that is not safe to repeat without an idempotency key.

### Where autoscaling fits

Adding machines takes time, often minutes, and does not help if the database is the limit. Shedding protects you in the seconds before new capacity arrives. Use both.

### Where people get confused

Backpressure and load shedding are not rivals. One slows a source you control, and the other refuses a source you cannot. A single system uses both at different boundaries.

A bigger queue is not more capacity. It absorbs a short burst, which is good. Against steady overload it only adds delay. Ask how long the overload lasts before choosing a size.

Returning an error is not failing. A fast, clear refusal is a working system protecting itself. Count refusals separately from crashes in your metrics, so an alert can tell the difference.

### Choosing what to drop

Decide this with the product owner before the bad day, and write it down. Which features may disappear? What does the user see? A checkout page without recommendations is fine. A checkout page that silently fails to charge is not. Then give each request a label at the edge and make sure it travels with the request to later services.

Some teams also serve the newest waiting request first during overload, because the oldest ones have most likely been abandoned. It is unfair to some, and it keeps more users successful.

## In the real world

Amazon's article on load shedding explains that a server under overload should protect the requests it can still finish within the client's timeout, and reject the rest cheaply.

Stripe describes a fleet level load shedder that reserves capacity for critical requests such as creating charges, and another that drops less important traffic gradually during incidents.

## Questions to sit with

One. Your queue grew without errors, then the service crashed. Why?

Answer: The queue had no limit, so overload became memory growth and then a crash. Bound it and decide between waiting and rejecting.

Two. Processor use is forty percent but requests time out.

Answer: The bottleneck is elsewhere, such as a connection pool or a slow dependency. Shed on waiting time or requests in progress.

Three. During an incident your servers keep getting restarted.

Answer: Health checks are failing because they queue behind normal traffic. Answer them separately and never shed them.

Four. An agent run fans out into two hundred model calls and the provider rejects most.

Answer: Limit concurrency per run and across the system, queue the rest, and back off with jitter on rejections.

Five. Your Kafka consumer lag keeps growing for an hour.

Answer: Consumers are slower than producers. Find the slow step, add partitions and consumers if it is parallel, and slow or shed producers if it is not.

Six. An interviewer asks how you know shedding works.

Answer: Load test past the breaking point and check that goodput levels off instead of falling.

Seven. Latency is high, and an engineer proposes raising every timeout.

Answer: Longer timeouts keep more requests in progress at once, which uses more memory and connections and deepens the overload. Find what is slow, and during overload shorten the wait and refuse earlier.

Eight. One large customer's batch job slows everyone else down, while staying within the rate limit.

Answer: Give customers fair shares of concurrency, not only of rate. A separate queue or pool for each tier, or for each large customer, means one flood fills only its own space.

One more to think about. The database is slow and your service adds more instances to cope. That sends even more work to the slow database. Cap concurrent calls to it across the fleet, shed the rest, and scale only the part that is actually short of capacity.

## Practice

**Task one, forty minutes.** Give a FastAPI service a slow endpoint and load it past capacity. Record goodput. Then add a concurrency limit that rejects at once. **Pass:** two graphs or tables of your own show goodput levelling off instead of collapsing. **Fail:** you only report request counts.

**Task two, thirty minutes.** Add a deadline header and abandon expired work. **Pass:** logs show expired requests never reach the database. **Fail:** they still do.

**Task three, out loud, five minutes.** Take stock of every queue and pool in a system you know. **Pass:** for each you state the limit and what happens when it is full. **Fail:** any answer is "I think it is unlimited" with no plan.

## Related docs

- [Queueing theory](queueing_theory.md)
- [Rate limiting](rate_limiting.md)
- [Idempotency and retries](../data/idempotency_retries.md)
- [Production readiness](../productionizing.md)

## Sources

- [Using load shedding to avoid overload, Amazon](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)
- [Scaling your API with rate limiters, Stripe](https://stripe.com/blog/rate-limiters)
