# Backpressure, Load Shedding & Admission Control

## In plain words

Sometimes more legitimate work arrives than your system can do. Rate limiting doesn't help here, because no single client is misbehaving; there's simply too much demand. You have two honest options: ask the senders to slow down, which is backpressure, or deliberately turn some work away, which is load shedding. **A system that rejects some work keeps serving. A system that accepts everything collapses and serves no one.** Handling overload is a behavior you design, not an accident you hope to avoid.

## Why it matters: the problem

It's launch day and your agent API gets three times its normal traffic. Each request waits on a Postgres pool and an LLM call, so queues form and latency climbs. Clients time out at 10 seconds and retry, so effective load rises further. Your servers keep working on requests whose clients already gave up. Queued requests eat memory, garbage collection kicks in, and throughput drops below even normal capacity. CPU shows 100 percent busy, yet goodput, the useful completed work, goes to zero.

That's **congestion collapse**. The fix applies at every layer: bound the queues, reject early, and make retries polite. You see these ideas in API gateways, Kafka consumers, Envoy, Netflix's concurrency limiter and every well-run payment system.

## How it works

Follow the same launch day with defences in place. Requests hit the gateway, which checks how long requests have been waiting in the queue. Once queue wait passes the target, the gateway starts returning a cheap 503 with a `Retry-After` header before doing any work: no JSON parsing, no database pool, no business logic. It sheds low-priority traffic first, analytics and crawlers, and keeps checkout working.

Requests that get through carry a deadline. The API knows a request has 2 seconds left, so if its database call can't finish in that budget, it aborts instead of wasting work. Inside the service, a semaphore caps calls to the fragile LLM provider at 50 in flight, so excess callers wait instead of piling on. Clients see the 503, back off with random jitter, and stay inside a retry budget.

The result: some users see "try again shortly," but everyone admitted gets fast answers, and goodput plateaus at capacity instead of collapsing.

## The mental model

Think of a popular restaurant on a Saturday night. A bad restaurant seats everyone who walks in. The kitchen drowns, every table waits an hour, diners walk out after ordering, and the kitchen keeps cooking for empty tables. A good restaurant has a host who says "45-minute wait, or come back later," which is load shedding. It has a fixed number of tables, which is a bounded queue. Waiters only bring orders as fast as the kitchen calls for them, which is backpressure. Reservations get priority over walk-ins, which is prioritized shedding. And a waiter who learns a table already left cancels their order, which is deadline propagation.

Where it breaks: hungry diners don't usually come back every ten seconds and ask again. Software clients do, which is why the client side of the contract, polite retries, is part of the design.

## The types, from simple to deep

### Backpressure

Backpressure means the downstream signals the upstream to slow down, pushing resistance back toward the source instead of buffering forever.

The foundation is **bounded queues everywhere**. An unbounded queue just converts overload into an out-of-memory crash later. When a bound is hit, you either block the producer, which is backpressure, or reject, which is shedding. Both beat unbounded.

Natural backpressure already exists in TCP, through flow-control windows, in HTTP/2, through per-stream flow control, in Kafka consumers, because the pull model means consumers take only what they can handle and consumer lag is the visible backpressure, and in async frameworks, where asyncio semaphores bound concurrent tasks.

It breaks with fire-and-forget push. Typical examples are spawning an `asyncio.create_task` per request with no semaphore, unbounded thread-pool queues, and producers that ignore queue depth.

Here's how you bound concurrency to a fragile downstream.

```python
# Bounding concurrency to a fragile downstream
sem = asyncio.Semaphore(50)          # max 50 in-flight calls
async def call_downstream(payload):
    async with sem:                   # producers wait — backpressure
        return await client.post(url, json=payload, timeout=2.0)
```

The semaphore allows at most 50 calls in flight. A 51st caller waits at `async with sem` until a slot frees up, so the pressure is felt by the caller instead of the downstream. The 2-second timeout keeps a slow downstream from holding slots forever.

*Pause here: the semaphore makes callers wait. Is waiting forever acceptable?*

No. Waiting is still a queue. In a real service you'd also bound how long callers wait for the semaphore, or how many may wait, and reject beyond that.

### Load shedding

When you can't slow the source, like traffic from the public internet, **drop work deliberately and cheaply**.

Reject early: shed at the gateway or entry point, before deserialization, database pools or business logic spend resources. A rejection that costs a tenth of a millisecond protects work that costs 100 milliseconds.

Shed by priority. Not all requests are equal, so shed health-check crawlers and analytics before checkout and payments. That requires classifying requests by endpoint, customer tier or an explicit `criticality` header.

Pick the right signal. Queue depth, or better, **queue wait time** is best, because it directly measures overload. In-flight request count, p99 latency and memory also work. CPU alone is a lagging, noisy signal.

Respond with 429 or 503 plus `Retry-After`, as cheap static responses. Never render an expensive error page under overload.

Propagate deadlines. Pass the request's remaining time budget downstream, for example in an `x-request-deadline` header. Any hop that can't finish within the budget aborts immediately. That stops the waste of doing work for dead clients.

### Admission control and adaptive concurrency

Static limits like "max 200 in flight" need manual tuning and go stale as code and hardware change. **Adaptive concurrency** measures its way to the limit instead.

Netflix's concurrency-limits library is the well-known example. Its gradient and TCP-Vegas-style limits track latency: when latency rises compared with the no-load baseline, the limit shrinks; when things look healthy, it probes upward. The library also offers an AIMD limit, meaning Additive Increase, Multiplicative Decrease, the classic scheme from TCP congestion control: grow the limit by one step at a time, and cut it sharply on trouble.

For queues, there's **CoDel**, short for Controlled Delay. It drops requests that have waited longer than a target, for example 5 milliseconds. It controls queueing delay directly rather than queue length.

Why limits must exist at all is covered in `queueing_theory.md`: latency explodes near 100 percent utilization.

### The retry storm: the client side of the contract

Overload handling fails if clients retry aggressively. Imagine it's 2 a.m., a database blip makes every request fail for five seconds, and ten thousand clients retry immediately, three times each, in lockstep. The blip is over, but you're now facing four times your normal load, and the system never recovers. You've been DDoSed by your own clients.

So clients need four habits. Exponential backoff with full jitter, meaning random delays, is mandatory. A retry budget caps retries at about 10 percent of requests; beyond that, stop retrying, because you're the DDoS now. Circuit breakers stop hammering a dependency that's clearly down. And clients honor `Retry-After`, and never retry non-idempotent operations without idempotency keys.

*Pause here: why "full jitter" instead of plain exponential backoff?*

Because plain backoff keeps clients synchronized. If they all failed at the same moment, they all retry at 1 second, then 2, then 4, still in waves. Randomizing the delay spreads them out.

## Checklist

- [ ] Every queue and pool in the system is **bounded**, and you have an inventory of them.
- [ ] The entry point sheds on queue wait time, with cheap 429 or 503 responses.
- [ ] Requests are classified, so shedding is priority-aware.
- [ ] Deadlines propagate, and expired work is abandoned.
- [ ] Clients use backoff with jitter, a retry budget and a circuit breaker.
- [ ] You load test past the breaking point and verify that goodput *plateaus* instead of collapsing.

## Related

- `queueing_theory.md` for the math, `rate_limiting.md` for per-client limits, and `../../system-design/productionizing.md` section 4.
