# Queueing Theory for Engineers (The Why Behind Scaling Intuition)

## In plain words

Whenever work arrives at something that processes it, a queue forms, whether it's a checkout line, a thread pool or a database. Queueing theory is the math of how those lines behave. You only need two small results. One links how much is in flight to how fast it moves. The other shows that waiting time doesn't grow steadily as a system gets busier; it shoots up sharply near full. No proofs here, just what those results mean for the services you run.

## Why it matters: the problem

Your agent API runs at 85 percent CPU, and someone says "we're fine, there's 15 percent left." The next day traffic grows 10 percent and p99 latency triples. Nobody changed any code. Another team adds a queue in front of a slow service "to add capacity," and a week later the queue holds a million items and every request takes minutes.

Both surprises come from the same math. It explains why p99 explodes at 80 percent utilization, why "just add a queue" doesn't create capacity, and why removing 10 percent of load near saturation can cut latency by ten times. It's the reasoning behind pool sizing, autoscaling headroom, load shedding and capacity estimates.

## How it works

Follow one service that handles 500 requests per second at 200 milliseconds average latency.

First, **Little's Law** tells you how much concurrency it needs. The formula below is the whole law.

```
L = λ × W
concurrency = throughput × latency
```

L is the average number of requests in the system, lambda is the arrival rate, and W is the average time each spends inside. So 500 times 0.2 seconds gives **100 requests in flight** on average. You need at least 100 units of concurrency, meaning workers times connections, just to keep up.

Second, the **hockey stick** tells you how much headroom to leave. Say each worker group runs at 50 percent busy. Requests wait about one service time in the queue. Push it to 90 percent and they wait about nine service times. At 99 percent, about ninety-nine. That's why the 85 percent service fell over with only 10 percent more traffic.

## The mental model

Think of a supermarket checkout. Little's Law says the number of people in the checkout area equals how many arrive per minute times how long each stays. If 10 people arrive per minute and each spends 3 minutes, there are 30 people there on average.

The hockey stick is what happens when the cashier is busy almost all the time. With a cashier busy half the time, most people walk up to a free till. At 90 percent, any random cluster of arrivals builds a line that barely has time to drain before the next cluster. Arrivals are random, so lines form even when on average there's enough capacity.

Map it: shoppers are requests, cashiers are workers or connections, the line is the queue, and how busy the cashier is equals utilization, written with the Greek letter rho. One shopper with a full cart stuck in front of you is high variability, and it hurts everyone behind them.

Where it breaks: shoppers give up and leave politely. Software clients time out and then come back with a retry, which adds even more load. Real systems are worse than the checkout.

## The types, from simple to deep

### Little's Law in practice

It holds for any stable system: a whole service, one pool, one queue.

For **pool sizing**, the 500 requests per second at 200 milliseconds example gives 100 in flight, so you need at least 100 units of concurrency.

For **sanity checks**, if someone says "we'll handle 10,000 requests per second with 50 workers," that implies 5 milliseconds per request end to end. Is that plausible? Little's Law is a lie detector for capacity claims.

For the **reverse reading**, if the in-flight count is growing while throughput is flat, latency is growing. You're saturating.

### Utilization and latency: the hockey stick

For a queue with random arrivals, using the simple single-server model called M/M/1, waiting time grows like this.

```
wait time ∝ ρ / (1 − ρ)        where ρ = utilization

ρ = 50% → wait =  1× service time
ρ = 80% → wait =  4×
ρ = 90% → wait =  9×
ρ = 95% → wait = 19×
ρ = 99% → wait = 99×
```

Wait time is proportional to rho divided by one minus rho. At 50 percent utilization, the wait equals one service time. At 80 percent, four. At 90 percent, nine. At 95 percent, nineteen. At 99 percent, ninety-nine.

There are four consequences you've felt. First, **latency is nonlinear in load**. The last 20 percent of utilization causes almost all the queueing delay, which is why "CPU is only at 85 percent, we're fine" precedes outages.

Second, **headroom is a feature, not waste**. Running at roughly 60 to 75 percent utilization is the standard target because of this curve. The spare capacity buys flat latency and absorbs bursts.

Third, small load reductions near saturation give huge latency wins. Shedding 10 percent of traffic at 95 percent utilization drops it to about 85 percent, which cuts wait time roughly threefold. Right at 99 percent, the same cut is worth more than tenfold. This is the mathematical justification for load shedding.

*Pause here: you're at 90 percent and add 10 percent more servers. Roughly what happens to queueing delay?*

Utilization falls to about 82 percent, and wait time drops from nine service times to between four and five. You roughly halved the queueing delay with 10 percent more capacity, which is the curve working in your favor.

Fourth, **variance makes it worse**. Bursty arrivals and job sizes that vary a lot, which is the real world, queue more than the smooth-traffic formula predicts. Kingman's formula shows wait scales with variability squared. One slow endpoint sharing a worker pool with fast ones poisons the pool, so isolate heavy work using bulkheads, meaning separate pools, or separate queues.

### Queues don't add capacity, they buy time

A queue in front of a service smooths **bursts**. It cannot fix **sustained** overload, where the arrival rate lambda exceeds the service rate mu. If demand exceeds capacity for long, the queue grows without bound. First memory suffers, then latency for everyone, because every item waits behind the backlog. Eventually you serve requests whose clients gave up long ago.

So **bound every queue** and decide its overflow behavior: block, which is backpressure, or drop, which is shedding. An unbounded queue is a deferred outage. See `backpressure_load_shedding.md`.

Watch **queue depth versus queue delay**. A depth of 1,000 means nothing without the drain rate. 1,000 items drained at 10,000 per second is 100 milliseconds; drained at 10 per second it's 100 seconds. Alert on **estimated wait time**, depth divided by drain rate, or on item age, not raw depth.

Imagine it's 2 a.m. and your Celery queue alert fires at depth 5,000. Is that bad? If workers drain 5,000 a second, it's one second of work. If they drain 5 a second because the LLM provider is slow, it's 17 minutes, and every user's job is stuck behind it. Same depth, completely different emergency.

### Tail latency and fan-out amplification

Percentiles compound brutally under fan-out. If one backend call is slower than its p99 one percent of the time, a request that touches N backends is slow with probability one minus 0.99 to the power N.

```
N = 1   →  1% of requests hit a p99
N = 10  → ~10%
N = 100 → ~63%      ← "the tail at scale"
```

With one backend, 1 percent of requests hit a p99. With ten, about 10 percent. With a hundred, about 63 percent. That's "the tail at scale." **Your p99 becomes someone's p50 after fan-out.**

The mitigations go from simple to clever. Reduce fan-out, and parallelize what remains, so total time is the slowest branch rather than the sum. Use **request hedging**: after the p95 delay passes, send a duplicate to another replica and take the first answer. That needs idempotent reads, and you cap it so at most about 5 percent of requests are hedged. Use per-branch timeouts with partial results and graceful degradation. And attack the causes of tails: garbage-collection pauses, cold caches, connection setup, noisy neighbors, and that one unindexed query.

*Pause here: why hedge at the p95 delay rather than immediately?*

Because hedging immediately doubles your load. Waiting until p95 means only the slowest 5 percent get a duplicate, so you pay about 5 percent extra load to cut off most of the tail.

## Quick reference

These are the five things to remember.

- Concurrency equals throughput times latency; size pools with it and audit claims with it.
- Target roughly 60 to 75 percent utilization; latency grows like rho over one minus rho, and the curve is the argument.
- Bound every queue, and alert on queue delay, not depth.
- Sustained overload needs shedding or capacity, never "a bigger queue."
- Fan-out multiplies tail exposure, so fix tails or hedge.

## Related

- `backpressure_load_shedding.md`, `../resilience/capacity_estimation.md`, `../compute/horizontal_scaling_autoscaling.md`
