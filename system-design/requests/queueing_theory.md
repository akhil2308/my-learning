# Queueing Theory for Engineers (The Why Behind Scaling Intuition)

## In one breath

Whenever work arrives faster than it can be handled, even for a moment, it has to wait in a line. How long it waits does not grow gently as a system gets busier; it shoots up sharply near full. A line can absorb a short rush, but it cannot create capacity. Once you can see the line, many mysteries about slow systems stop being mysteries.

## The problem it solves

Your agent API has been running at around eighty five percent CPU for a week. Someone looks at the dashboard and says, "We're fine, there's fifteen percent left." The next day traffic grows by ten percent. The slowest one percent of requests, which engineers call the ninety ninth percentile latency, gets several times worse. Nobody changed any code.

Another team has a slow downstream service. They put a queue in front of it "to add capacity." A week later the queue holds a million items, and a user's request takes many minutes. Most of those users left long ago, but the workers are still faithfully processing their requests.

Both surprises come from the same small body of math, called queueing theory. It is the study of lines. You only need two results from it, plus a few consequences, and no proofs.

You meet it everywhere. It is how you decide how many workers and database connections a service needs. It is why autoscaling aims well below full. It is the reason for load shedding, which means deliberately rejecting some requests so the rest can succeed. And in a system design interview, it is what lets you say why a design will fall over, not just that it might.

## Building the picture

Start with the smallest possible system. One worker handles one request at a time, and each request takes one hundred milliseconds. That worker can finish ten requests a second. This maximum is the service rate. The number of requests showing up each second is the arrival rate.

Suppose requests arrive exactly five per second, perfectly spaced, and each takes exactly the same time. The worker is busy half the time and idle half the time. Nobody ever waits. The fraction of time the worker is busy is called utilization, and here it is fifty percent.

Now remove the perfection. Real users do not arrive on a metronome. Sometimes three requests land in the same instant, and then nothing comes for a while. When three land together, one is served and two wait. So a line forms even though, on average, the worker has plenty of spare time. This is the first idea to hold on to: queues come from unevenness, not just from overload.

Turn the traffic up. At five requests a second there are long quiet gaps, so any line drains quickly. At nine a second, the worker is busy ninety percent of the time, and the gaps are tiny. A small cluster of arrivals builds a line, and before it can drain, the next cluster arrives. The line has almost no chance to empty.

That is why waiting time bends upward. In the simplest textbook model, with random arrivals and one worker, the average wait is the utilization divided by whatever is left over, times the time one request takes. At fifty percent busy, that is fifty over fifty, so you wait about one service time. At eighty percent, it is eighty over twenty, so about four. At ninety percent, about nine. At ninety five percent, about nineteen. At ninety nine percent, about ninety nine.

Read those again with our one hundred millisecond request. Half busy, you wait a tenth of a second. Ninety nine percent busy, you wait about ten seconds for a tenth of a second of work. People call this shape the hockey stick, flat for a long stretch and then suddenly nearly vertical.

Now one more problem appears. You decide to fix a slow system by adding a queue. If the extra traffic is a short spike, this works beautifully. The queue holds the burst and the worker catches up during the next quiet moment. But if requests keep arriving faster than the service rate, there is no next quiet moment. The queue grows without limit. First it eats memory. Then every request waits behind the whole backlog. Finally you are serving people who gave up.

So the fix is not a bigger queue. It is a limit on the queue, plus a decision about what happens when the limit is reached. You can make the sender wait, which is called backpressure. Or you can refuse the request, which is called shedding.

## The mental model

Picture a supermarket with one billing counter.

Shoppers are requests. The cashier is a worker, or a database connection. The line of trolleys is the queue. How much of the hour the cashier is actually scanning is the utilization. A shopper with an overflowing trolley, stuck right in front of you, is a slow request holding up fast ones.

When the cashier is busy half the time, you usually walk straight up. When the cashier is busy almost all the time, a few people arriving together create a line that lasts the whole evening. Opening the shop doors wider does nothing. Marking out more floor space for the line does nothing either. Only faster billing, more counters, or fewer shoppers helps.

One place the picture misleads. A shopper who gives up simply walks away. A software client that gives up often sends the same request again, which adds even more load. Real systems are less polite than supermarkets.

The takeaway line is this. Spare capacity is not waste; it is what keeps the line short.

## The types, going deeper

### Little's Law, how much is in the building

This is the most intuitive result and the one you will use most. The average number of things inside a system equals the rate they arrive, multiplied by the average time each one spends inside.

In engineering words, concurrency equals throughput times latency. A service handling five hundred requests a second, with each taking two hundred milliseconds, has about one hundred requests in flight on average. If each request holds a worker and a database connection for its whole life, you need at least a hundred of each just to keep up, before any headroom.

Little's Law is written like this.

```
L = lambda times W
concurrency = throughput times latency
```

The wonderful part is how little it assumes. It does not care how arrivals are spread or how the work is scheduled. It holds for a whole service, a single connection pool, or one queue, as long as the system is stable, meaning the line is not growing forever.

**When to pick it.** Use it for sizing pools, and for checking claims. If someone says they will handle ten thousand requests a second with fifty workers, each of which does one thing at a time, that means every request finishes in five milliseconds. If a request calls a language model, that claim cannot be true.

**What it costs.** Nothing, but it only speaks about averages.

**How it fails.** People size a pool for the average and forget bursts. It also fails you if you read it backwards carelessly. When the number in flight is climbing while throughput stays flat, latency must be growing. That is not a reason to add connections to a struggling database. It is a sign that something is saturated.

### The hockey stick, how long you wait

The simple model behind the numbers above has a formal name: M M 1. It means random arrivals, random service times, and one server.

```
average wait = service time times utilization / (1 - utilization)

50 percent busy, wait is about 1 service time
80 percent busy, about 4
90 percent busy, about 9
95 percent busy, about 19
99 percent busy, about 99
```

Four consequences follow, and you have probably felt all of them.

First, the last stretch of utilization causes most of the pain. This is why "CPU is only at eighty five percent" so often comes just before an outage.

Second, headroom is a feature. Many teams aim somewhere around sixty to seventy five percent on the resource that limits them. That is a rule of thumb, not a law.

Third, near full, small changes in load make huge changes in waiting. Drop ten percent of your traffic when you are at ninety five percent busy, and you fall to about eighty five and a half. The wait goes from nineteen service times to about six, roughly a third. Do the same at ninety nine percent and the wait falls about twelve times.

Pause here. You are at ninety percent busy, and you add ten percent more capacity. Roughly what happens to waiting? Utilization falls to about eighty two percent, and the wait drops from nine service times to between four and five. Ten percent more machines nearly halved the queueing delay.

Fourth, and this is where people get confused, the exact numbers above are for one server. A pool of many workers sharing one line does much better at the same utilization, because it is unlikely that all of them are busy at once. The shape still bends upward near full, but the bend comes later. So quote the formula as an intuition, and measure your own system for the real curve.

**When to pick it.** Use it to argue for headroom and to set autoscaling targets.

**What it costs.** Headroom is money spent on machines that look idle.

**How it fails.** Average CPU over a minute hides one second bursts where you were at full. And the limiting resource may not be CPU at all. It may be a connection pool or a rate limit at your model provider.

### Variability, why real traffic is worse

Two systems can have the same average load and very different lines. The difference is unevenness, both in when requests arrive and in how long each one takes.

A well known approximation called Kingman's formula says the wait grows with the square of that unevenness, combined across arrivals and service times. You do not need the formula. You need the consequence: a mix of very fast and very slow requests in one pool is much worse than either alone.

Say one endpoint returns a user profile in ten milliseconds, and another runs a thirty second agent task. Put both on one worker pool, and a handful of agent tasks can occupy every worker. Now the profile lookup takes thirty seconds too. The fix is to give slow work its own pool or its own queue. This isolation is called a bulkhead, after the walls that stop one flooded section of a ship from sinking the rest.

**When to pick it.** Split pools when request durations differ by an order of magnitude or more.

**What it costs.** Separate pools share spare capacity less well, and there are more numbers to tune.

**How it fails.** You split the application workers but both pools still share one database connection pool, so the slow work starves the fast work one layer down.

### Bounded queues and queue delay

A queue depth of one thousand means nothing by itself. If workers drain ten thousand items a second, that is a tenth of a second of waiting. If they drain ten a second, it is one hundred seconds.

So watch the delay, not the depth. Estimate it as depth divided by the drain rate, or measure the age of the oldest item. That is Little's Law again, used on the queue.

Imagine your background job queue pages you at two in the morning with five thousand items. If workers finish five thousand a second, go back to sleep. If the model provider is slow and workers finish five a second, that is about seventeen minutes of backlog, and every new user is standing at the back of it. Same depth, completely different emergency.

**When to pick it.** Every queue should have a limit and a stated behaviour when full. Block the sender when the work must not be lost and the sender can slow down. Reject when a late answer is worthless.

**What it costs.** Some requests get an error even though you could eventually have served them.

**How it fails.** The limit is set so large that it never triggers before users give up. Or rejected clients retry immediately, and the rejection turns into more traffic. Retries need a delay that grows, with some randomness added.

### Fan-out and the tail

This is the most advanced piece, and interviewers like it. Fan-out means one user request calls many backends and waits for all of them.

Suppose each backend is slow for only one request in a hundred. Call one backend, and one percent of your users see a slow response. Call ten, and about ten percent do. Call one hundred, and about sixty three percent do, assuming the slow moments are independent. The rare case for one server has become the normal case for the user.

The arithmetic is one minus the chance that every call is fast.

```
chance of a slow request = 1 - 0.99 ** N

N = 1     1 percent
N = 10    about 10 percent
N = 100   about 63 percent
```

The first defence is to fan out less, and to run what remains in parallel, so the total time is the slowest branch and not the sum. The second is a timeout on each branch, returning a partial answer where that is acceptable. The third is hedging. You send the request to one replica. If no reply has arrived by the time ninety five percent of requests normally finish, you send a second copy elsewhere and take whichever answers first.

Pause here. Why wait before sending the second copy? Because sending both at once doubles your load. Waiting means only the slowest few percent get a duplicate.

Also attack the causes of slow outliers directly: garbage collection pauses, cold caches, opening new connections, noisy neighbours on a shared machine, and the one query with no index. A common cap is to hedge no more than about five percent of requests.

**When to pick it.** Hedging suits reads that are safe to repeat and that have replicas.

**What it costs.** A few percent of extra load, and code to cancel the loser.

**How it fails.** Hedging a write that is not idempotent, meaning not safe to repeat, can charge a customer twice. And if the whole system is overloaded, hedging pours fuel on it, so cap the share of requests that may be hedged.

## In the real world

Google engineers Jeffrey Dean and Luiz André Barroso described the fan-out problem in a paper called The Tail at Scale. Their example is the one above: one slow response in a hundred, spread across a hundred servers, affects sixty three percent of requests. In one of their BigTable benchmarks, reading a thousand keys spread over one hundred servers, sending a hedged request after ten milliseconds cut the ninety nine point nine percentile latency from one thousand eight hundred milliseconds to seventy four, while sending only two percent more requests.

Amazon's Builders' Library article on load shedding describes the other side. As a service nears overload, latency climbs, clients time out, and the server keeps finishing work nobody is waiting for. The article uses the word goodput for the requests handled successfully and quickly enough to be useful. Rejecting excess requests early keeps goodput steady.

Facebook wrote about this in an article called Fail at Scale. They limit how long a request may sit in a server's queue, using an idea borrowed from network routers called controlled delay. If the queue has not emptied recently, they allow only a very short wait, about five milliseconds, and otherwise about one hundred. They also switch from first in, first out to last in, first out when a queue builds up, because the oldest requests are the ones whose users have most likely given up.

## Questions to sit with

One. A service takes two hundred requests a second, and each takes three hundred milliseconds. Your database pool has forty connections, and each request holds one for its entire duration. What happens?

Answer: Little's Law says about sixty requests are in flight. You have forty connections, so the pool is the limit, and it can serve only about one hundred and thirty three requests a second. The rest queue for a connection and latency climbs. Either give the pool more room, if the database can take it, or hold the connection for less of the request. Releasing it during a slow model call is usually the better fix.

Two. Your queue of background jobs is growing by fifty items a second during office hours, and drains overnight. Is this a problem?

Answer: It depends on the promise made about each job. Nightly reports are fine. A job a user is watching is not, because by afternoon it waits behind hours of backlog. Measure the age of the oldest item against that promise, and add workers or split the urgent jobs into their own queue.

Three. Average CPU is fifty percent, yet the slowest requests are terrible. Give two explanations that fit.

Answer: Either load is bursty, so the machine hits full for a second at a time and the average hides it, or the limiting resource is not CPU. A connection pool, a lock, a thread pool, or a downstream rate limit can be at ninety five percent while CPU rests. Look for the queue, and you find the bottleneck.

Four. During an incident, a teammate proposes raising the request queue limit from one hundred to ten thousand to stop the errors.

Answer: If arrivals exceed the service rate, this swaps quick errors for slow timeouts, and uses more memory. The errors fall on the graph while users get nothing. Keep the queue short, shed the excess, and add capacity or reduce the work per request.

Five. A search request calls twenty shards, and each shard is slow one time in a hundred. The team wants to double the shards to forty. What happens to the slow requests?

Answer: At twenty, about eighteen percent of requests include at least one slow shard. At forty, about thirty three percent. Each shard holds less data, which may make it faster, but the exposure to a slow one has nearly doubled. Hedged reads or partial results are worth adding at the same time.

Six. Your retries fire immediately, three times, whenever a call times out. Why is this dangerous at ninety percent utilization?

Answer: Timeouts appear exactly when the system is slow. Each one then creates up to three more requests, which can multiply load several times and push utilization past full. Use a growing delay with randomness, and a budget that limits retries to a small share of all traffic.

## Practice

**Task one, ten minutes, on paper.** Your service takes eight hundred requests a second with an average of one hundred and fifty milliseconds. Work out the requests in flight. Then do it again for the case where a dependency slows the average to two seconds. **Pass:** you get one hundred and twenty, then one thousand six hundred, and you can name which pool or limit in your own stack would run out first. **Fail:** you cannot say what runs out.

**Task two, forty five minutes, see the hockey stick.** Write a small FastAPI endpoint that holds a semaphore of size one while sleeping for a random time averaging one hundred milliseconds. Drive it with random arrivals at five, eight, nine, and nine and a half requests a second. A starting point for the handler is below.

```python
lock = asyncio.Semaphore(1)

@app.get("/work")
async def work():
    async with lock:
        await asyncio.sleep(random.expovariate(1 / 0.1))
    return {"ok": True}
```

Write down your predicted waits before you run it. **Pass:** you have a table of predicted and measured waits for the four loads, and you can explain any gap. Short runs near full are very noisy, and saying so counts. **Fail:** you report a feeling without numbers.

**Task three, twenty minutes.** Repeat task two with a semaphore of size ten and ten times the traffic. **Pass:** you show that at the same utilization the wait is much lower, and you can explain why in two sentences. **Fail:** you expected the same curve and cannot explain the difference.

**Task four, design rep, out loud.** An agent platform has fast status checks and slow agent runs on one worker pool. Explain in ninety seconds how you would separate them, what limit each queue gets, and what a caller sees when it is full. **Pass:** you mention separate pools, a bounded queue, a clear rejection, and the shared database connection trap. **Fail:** your answer is only "autoscale it."

## Related docs

- [Backpressure and load shedding](backpressure_load_shedding.md)
- [Capacity estimation](../resilience/capacity_estimation.md)
- [Horizontal scaling and autoscaling](../compute/horizontal_scaling_autoscaling.md)

## Sources

- [The Tail at Scale, Dean and Barroso](https://www.andrew.cmu.edu/user/gaurij/18-847F-Readings/tail_at_scale.pdf)
- [Using load shedding to avoid overload, Amazon](https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload)
- [Fail at Scale, Communications of the ACM](https://cacm.acm.org/practice/fail-at-scale)
