# Metastable Failures and Retry Storms: When a System Can't Get Back Up

## In one breath

Some outages don't end when their cause ends. A short hiccup slows a system down, clients get impatient and try again, and those extra attempts keep the system overloaded long after the hiccup is gone. The system is running, busy even, but doing almost nothing useful, and it stays stuck until someone forcibly cuts the load. These are called metastable failures, and the tools that prevent them, like retry budgets, backoff with jitter, load shedding and careful recovery, are some of the most important ideas in running large systems.

## The problem it solves

It's 8 pm on a big sale day. Your shopping app's order service talks to a database that normally runs at about 70 percent of its capacity. At 8:02, a routine background job locks a hot table for 20 seconds. Requests pile up. The app's clients have a 2-second timeout, so most of those requests time out. Every client is configured to retry three times. The mobile app also retries. So does the API gateway in front of the order service.

At 8:03 the background job finishes. The lock is gone. The cause is gone. But the database is now receiving three or four times its normal traffic, because every user action has turned into a burst of retries. Its queue is full of requests whose clients already gave up. It spends all its time doing work nobody is waiting for. Latency stays above the timeout, so more requests time out, so more retries arrive. The database is at 100 percent CPU and its useful output is close to zero.

At 8:20 someone restarts the database. It comes up with an empty cache, gets hit by the full retry flood, and falls over again. At 8:45 the team finally blocks most traffic at the gateway, lets in only 5 percent, waits for the database to recover, and ramps traffic back up over twenty minutes. A 20-second lock caused a one-hour outage.

This pattern has a name. In 2021, Nathan Bronson and colleagues published a paper at the HotOS workshop called "Metastable Failures in Distributed Systems." In 2022, Lexiang Huang and colleagues followed with "Metastable Failures in the Wild" at OSDI, a top systems conference. They studied 21 serious incidents with public reports, including four each at AWS, Google Cloud and Microsoft Azure, and others at IBM, Spotify, Elasticsearch and Apache Cassandra. They found at least 4 of 15 major AWS outages in the previous decade were metastable. The outages lasted from 1.5 hours to over 73 hours. Retries were the most common thing keeping them going, in more than half the incidents.

You will meet this in any system with clients that retry, caches that can go cold, queues that can fill, or garbage-collected runtimes that slow under memory pressure. In other words, almost every system you will ever build.

## Building the picture

### Step one: a server with a queue, and it's fine

Start simple. One server can handle 1,000 requests per second. It normally gets 700. Requests that arrive while it's busy wait in a queue.

Now a burst comes. For ten seconds, 1,300 requests per second arrive. The queue grows by 300 requests each second, so it reaches about 3,000. When the burst ends, the server still has 300 requests per second of spare capacity, because 1,000 minus 700 is 300. It drains 3,000 queued requests in about ten seconds. Everyone waited a bit longer, and then everything was normal.

This is a stable system. A temporary overload causes a temporary problem.

### Step two: add client timeouts, and work starts getting wasted

Now add something every real client has: a timeout. Say clients give up after 2 seconds.

During the burst, the queue grows so long that a request waits 3 seconds before the server starts on it. By then the client has given up. But the server doesn't know that. It takes the request off the queue and does the full work anyway. It then sends the answer to nobody.

This is the difference between throughput and goodput. Throughput is how many requests the server completes. Goodput is how many it completes in time for someone to use the answer. AWS's Builders' Library defines goodput as the part of throughput that is handled without errors and with low enough latency. During overload, throughput can stay high while goodput falls toward zero. Marc Brooker, an engineer at AWS, described this state as "Up, but down. Working, but broken."

Timeouts alone don't keep the system stuck, though. Once the burst ends, the queue still drains, just with some wasted work.

### Step three: add retries, and the loop closes

Now the clients retry. A timed-out request is sent again. That seems harmless, since retries hide small blips and make dashboards look better.

But look at when retries happen. They happen when requests fail. Requests fail when the server is overloaded. So the server receives extra load exactly when it has the least room. The AWS Builders' Library calls retries "selfish": a retrying client takes more of the server's time to improve its own chances.

Now replay the burst. The queue grows, requests start timing out, clients retry. The burst ends, so the organic load returns to 700 per second. But the retries are still coming. If most requests are timing out and each gets retried twice, the server receives something like 2,000 requests per second. That is above its capacity of 1,000. The queue never drains. Latency stays high, so timeouts continue, so retries continue.

The trigger, the burst, is over. But the system stays broken. Something inside it is keeping it broken. This is a metastable failure.

### Step four: naming the three states

Bronson's paper gives us the words. A system is in a **stable** state when load is low enough that it recovers from any temporary overload on its own. Our server at 30 percent load would be stable.

It is in a **vulnerable** state when it is healthy, but a big enough trigger would tip it into a bad state it can't leave by itself. The paper stresses that the vulnerable state is not an overloaded state. Our server at 70 percent, with aggressive retries, looks perfectly healthy. It is vulnerable.

It is in a **metastable failure** state when it is stuck in overload with very low goodput, held there by what the paper calls a sustaining effect. The word metastable comes from physics: a state that looks steady but sits near a cliff, like a ball resting in a shallow dip on a hillside.

The key insight is where the blame goes. The paper says: "We consider the root cause of a metastable failure to be the sustaining feedback loop, rather than the trigger." The burst was only the push. The retry loop was the real problem. Many different triggers, a deploy, a network blip, a garbage-collection pause, can all push the same system into the same stuck state. If you only fix the trigger, the next different trigger will do it again.

### Step five: retries multiply across layers

So far we had one layer of retries. Real systems have many.

A user taps a button. The mobile app calls the API gateway, retrying up to three times. The gateway calls the order service, retrying three times. The order service calls the inventory service, retrying three times. The inventory service calls the database, retrying three times. Each layer sees failures and retries independently.

Google's SRE book works the numbers. With three retries, which means four attempts, at each of three layers above a database, "a single user action may create 64 attempts," which is 4 times 4 times 4, on the database. AWS's Builders' Library gives a similar example: five layers, each retrying three times, means the database can see 243 times the load, "making it unlikely to ever recover."

This is retry amplification, and it is why a retry storm can grow so fast. One failure deep in the stack explodes upward into dozens of attempts, all aimed back down at the component that is already struggling.

### Step six: retries are not the only loop

Retries are the most common sustaining effect, but not the only one. The OSDI paper splits them into two families.

The first is **workload amplification**: the failure makes each user action cost more. Retries are the classic case. Another is an expensive error path. If your error handling writes detailed logs, or calls another service, or builds a large stack trace, then the failure path uses more resources than the success path, and errors make the shortage worse. The HotOS paper recommends that distributed systems have "highly-optimized error paths." Spotify's 2013 outage in the study was amplified by extra logging on the failure path.

The second is **capacity degradation amplification**: the failure keeps shrinking the system's capacity. Two examples matter a lot.

A cache is the first. Suppose your cache serves 90 percent of reads, so only 10 percent reach the database. The database is sized for that 10 percent. If the cache empties, every read hits the database. The HotOS paper points out that losing a 90 percent hit-rate cache causes a ten times query amplification. The database is now far over capacity. It slows down, so the cache refills slowly, so the database stays overloaded.

Garbage collection is the second. The OSDI paper describes a case at Twitter during a peak load test. A longer queue meant more objects in memory, which meant more garbage collection work. Garbage collection competed with request processing for CPU, so requests took longer, so the queue grew longer still. The success rate stayed below target even after load was reduced, and recovered only when operators restarted the service.

### Step seven: the efficiency paradox

Here is the uncomfortable part. Almost every sustaining effect is a feature you added on purpose, to make things better.

Retries improve availability on a normal day. Caches let a small database serve huge traffic. Running servers at 70 percent instead of 30 percent saves money. The HotOS paper says it directly: paradoxically, the root cause of these failures is often features that improve the efficiency or reliability of the system.

The OSDI paper adds that vulnerability is not a yes or no property. It is a degree. How close normal load runs to capacity, how strong the amplification is, and how big and long the trigger is all decide whether a given push tips you over. Running hotter, with stronger amplification, means a smaller trigger is enough.

So the goal is not to remove retries and caches. It is to keep their benefits while putting limits on the feedback loops they create.

### Step eight: the first family of fixes, weaken the amplification

Now we start adding defences, one at a time.

First, limit retries per request. Google's SRE book recommends at most three attempts for a request.

Second, limit retries per client, as a fraction of normal traffic. This is a retry budget. Google's SRE book describes a per-client budget where retries are allowed only while they are below 10 percent of requests. The maths is striking. With only a per-request limit, the worst case is load growing to just under three times normal. With a 10 percent budget, it grows to only about 1.1 times. One way to build a budget is a token bucket: each success adds a fraction of a token, say a tenth, and each retry costs a whole token. When the bucket is empty, you stop retrying. Brooker calls this his favourite "better retries" approach.

Third, retry at only one layer. Google's book says "requests should only be retried at the layer immediately above the layer that is rejecting them." AWS's best practice for low-cost operations is to retry at a single point in the stack. This turns 64 or 243 times amplification back into a small number.

Fourth, spread retries out in time with exponential backoff plus jitter. Backoff means waiting longer after each failure. Jitter means adding randomness, so a thousand clients that failed at the same moment don't all retry at the same moment. Google's SRE book says: "Always use randomized exponential backoff when scheduling retries."

Fifth, let the server say "don't retry." Google's systems return a specific "overloaded; don't retry" response when a backend sees that its peers are overloaded too. A client that sees it gives up instead of adding load.

### Step nine: the second family of fixes, protect the server from itself

Weakening amplification helps, but you don't control every client. So the server has to defend itself.

Start with admission control: limit how many requests the server works on at once. Little's law tells you that the number of requests in the system equals the arrival rate times the time each one spends there. If your server can handle 100 requests at once with good latency, the 101st should be rejected immediately, not queued. A fast, cheap rejection is much better than a slow failure. AWS notes that the latency of shedding a request should be extremely low compared with other requests.

A fixed limit is hard to choose, and the right number changes as the code and the hardware change. So Netflix built adaptive concurrency limits. Borrowing from how TCP congestion control works, the server watches its own latency. When latency stays near the best it has seen, it raises its limit. When latency climbs, which means a queue is forming, it lowers the limit. Netflix open-sourced this as the Java library concurrency-limits.

Next, shed load by priority. Not all requests are equal. When the server must say no, it should say no to the least important work first. Netflix classifies requests: a user pressing play is critical, while a pre-fetch that guesses what the user might want next is not. In one production incident, described by InfoQ in 2024, Netflix's limiter cut pre-fetch availability to as low as 20 percent while keeping user-initiated request availability above 99.4 percent. AWS's guidance notes that load balancer health checks should be the very last thing shed, because a server that fails health checks gets removed, which makes the overload worse for everyone else.

### Step ten: the third family of fixes, stop doing doomed work

Remember the server in step two that finished requests whose clients had already left. Stop doing that.

Propagate deadlines. The client sets a deadline, and every hop passes along the time remaining. A server that dequeues a request with no time left drops it instantly.

Bound your queues, and put a time limit on waiting. A request that waited too long is probably abandoned.

Change the order under overload. Normally a queue is first in, first out. But in overload, the oldest request is the one most likely to be abandoned. Facebook's "Fail at Scale" article describes adaptive LIFO: process first in, first out normally, but switch to last in, first out when a queue builds, so the freshest requests, whose users are still waiting, are served first. They pair it with a version of CoDel, short for Controlled Delay, which caps how long requests can wait once a standing queue forms. The HotOS paper also lists switching to LIFO as a policy change that keeps goodput high in overload.

### Step eleven: the fourth fix, circuit breakers, with care

A circuit breaker sits in the client. When calls to a dependency fail too often, the breaker opens and the client stops calling for a while, failing fast instead. After a pause, it lets a few test calls through. If they succeed, it closes again.

Circuit breakers stop a client from pounding a dead dependency. But they have two real problems. First, they are modal: the client is either calling or not, and it can flip back and forth, which is hard to reason about. Second, in a sharded system, Brooker warns that "Circuit breakers are designed to turn partial failures into complete failures." If one shard of a database is down, a breaker that trips for the whole database cuts off customers whose data lives on healthy shards. Breakers work best when they are scoped to the unit that actually fails, or when the server tells clients which subset it can't handle.

### Step twelve: recovery, and the cold-start trap

Finally, think about getting out. The OSDI paper found that directly shedding load, by throttling, dropping requests or changing workload parameters, was the main recovery method in over half the incidents. Fixing the trigger alone doesn't work once the loop is running.

Google's SRE book gives a concrete recovery recipe. Fix or paper over the trigger. Then cut load hard, even to 1 percent of traffic if needed, until the crashing stops. Let servers become healthy. Then ramp load back gradually. Its example: a service healthy at 10 thousand queries per second that started crashing at 11 thousand, with only 10 percent of its servers healthy, would need to drop to about a thousand queries per second.

The ramp matters because recovering servers are weak. A restarted process has cold caches, empty connection pools and, in Java, code that the JIT compiler hasn't optimised yet. If it gets full traffic immediately, it falls over again. That is what happened to Google Cloud's us-central1 region in June 2025: as Service Control tasks restarted, they created a "herd effect" that overloaded the underlying Spanner table, because Service Control lacked randomized exponential backoff. Google had to throttle task creation to recover.

### The full picture

Now hold the whole system in your head. A server has finite capacity and a queue. Clients time out and retry, caches hide most of the real load, and the runtime slows under memory pressure. All of these are fine on a normal day, but each can form a loop that keeps the system overloaded after a trigger passes. You weaken the loops with per-request limits, retry budgets, retries at one layer, jittered backoff and "don't retry" signals. You protect the server with concurrency limits, adaptive limits and priority shedding, with cheap rejections. You stop doomed work with deadlines, bounded queues, queue time limits and LIFO under overload. You use circuit breakers scoped to what actually fails. And when you do get stuck, you shed load hard, restart to clear queues if needed, warm caches, and ramp back slowly.

## The mental model

Think of a busy customer care phone line.

On a normal day, calls are answered within two minutes. Agents can handle the flow. That is the stable state.

One evening the booking system behind the agents freezes for ten minutes. Every call takes much longer. The hold queue grows. Callers have a patience limit. After five minutes on hold, they hang up. That is the client timeout.

But they don't just hang up. They redial. Immediately. That is the retry. And the customer's family member, worried, also calls from another phone. That is a retry at another layer.

Meanwhile, agents keep picking up calls in the order they arrived. Half the time, the caller at the front of the queue already hung up. The agent says "hello?" to silence and moves on. That is wasted work, throughput without goodput.

The booking system comes back at minute ten. The cause is gone. But the queue is now twice as long as normal, full of redials, and half the calls picked up are already dead. The line stays jammed all evening.

Now the fixes map naturally. A recorded message that says "we're very busy, please call back in 30 minutes" is a "don't retry" signal with a backoff hint. Giving each caller a slightly different callback time is jitter. A rule that a caller only gets three redials a night is the per-request limit. A rule that redials can't be more than a tenth of the day's calls is a retry budget. Answering the most recent caller first, because the oldest has likely hung up, is adaptive LIFO. A separate line for emergencies, always answered first, is priority shedding. Refusing to put more people on hold once the wait is over ten minutes is a bounded queue. And new agents on their first day are slow until they learn the screens, which is the cold cache, so you don't give them the hardest calls in the first hour.

The takeaway: an overloaded system isn't stuck because of what broke it, it is stuck because of how it reacts, so design the reaction.

## The types, going deeper

### A small model of the stable region

A toy model makes the danger concrete. Let the server's capacity be C requests per second and the normal load be L. Suppose a trigger makes every request fail, and each client retries up to N times.

With no retries, load stays at L. With N retries and everything failing, load becomes L times 1 plus N. Brooker puts it this way: at 100 percent failure rate, the system does 1 plus N times as much work. With three retries, that is four times the load.

For the system to recover on its own, the amplified load must fit under capacity. So with three retries, L times 4 must be below C, which means L must stay below 25 percent of capacity. If you run at 70 percent, you are deep in the vulnerable zone.

Now add a 10 percent retry budget. The worst case becomes about L times 1.1. To recover, L times 1.1 must be below C, so L can be up to about 90 percent of C. The retry budget alone moved your safe operating point from 25 percent to about 90 percent. That is why retry budgets matter more than almost any other single setting.

The OSDI paper makes a related point formally: without a cap on retries, a system has no stable region at all, because a large enough trigger can always push it over.

### Triggers: load spikes versus capacity drops

The OSDI paper sorts triggers into two kinds. Load-spike triggers raise demand: a celebrity posts, a match ends, a marketing push goes out. Capacity-decreasing triggers lower supply: a rack fails, a bad deploy makes code slower, a network change halves bandwidth, a cache is flushed. About 45 percent of the incidents had engineer errors among their triggers, such as a buggy config or code deploy, and about 35 percent had load spikes. 45 percent had more than one trigger.

This matters for design reviews. People test for load spikes with load tests. They less often test for capacity drops, such as "what if a third of the fleet restarts at once and their caches are cold?" Both tip the same balance.

### Retry policy, in detail

A good retry policy has five parts.

Retry only what can succeed. Don't retry bad requests, authorization failures or other permanent errors. Google's book is explicit about this.

Retry only what is safe. AWS's view is that APIs with side effects aren't safe to retry unless they provide idempotency. An idempotency key makes a retried payment or order harmless.

Limit attempts per request, typically three at most.

Limit retries per client with a budget. The token bucket version is simple. Here is a small Python class: every success deposits a tenth of a token, every retry withdraws one token, and retries are refused when the bucket is empty.

```python
class RetryBudget:
    def __init__(self, capacity: float = 10.0, deposit: float = 0.1):
        self.tokens = capacity
        self.capacity = capacity
        self.deposit = deposit

    def on_success(self):
        self.tokens = min(self.capacity, self.tokens + self.deposit)

    def try_spend_retry(self) -> bool:
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False      # budget exhausted: fail fast, don't retry
```

With a deposit of a tenth, retries can be at most about 10 percent of successes over time, which is the 1.1 times bound from before. AWS describes a local token bucket in the same spirit: retry freely while tokens last, then fall back to a fixed low rate.

Retry at one layer. Usually the layer right above the one that failed. Other layers pass the error up quickly.

Brooker's simulation of these strategies has one more subtle finding. Both the retry token bucket and the retry circuit breaker keep state per client. With many clients each sending a trickle of traffic, as in serverless or container-heavy systems, each client's estimate is noisy. In his simulation, breakers tripped too early and token buckets didn't deplete fast enough. Neither fully solves the problem with limited per-client knowledge, which is why server-side protection is still needed.

### Exponential backoff with jitter

Backoff means waiting longer between each attempt: for example, 100 milliseconds, then 200, then 400, up to a cap. Without randomness, every client that failed together retries together, so you get synchronized waves.

Brooker's 2015 AWS Architecture Blog post compared variants in a simulation with up to 100 contending clients. Without backoff, total work grew with the square of the number of clients. Backoff without jitter helped only slightly. Adding jitter cut the number of calls by more than half at 100 clients. Full Jitter did the least work. Decorrelated Jitter finished slightly fastest. Equal Jitter took much longer. The conclusion was that jittered backoff "should be considered a standard approach for remote clients."

Here are the three jitter variants from that post, written as Python. Full Jitter picks a random wait between zero and the capped exponential value. Equal Jitter keeps half the backoff and randomises the other half. Decorrelated Jitter grows from the previous sleep.

```python
import random

def full_jitter(base, cap, attempt):
    return random.uniform(0, min(cap, base * 2 ** attempt))

def equal_jitter(base, cap, attempt):
    temp = min(cap, base * 2 ** attempt)
    return temp / 2 + random.uniform(0, temp / 2)

def decorrelated_jitter(base, cap, prev_sleep):
    return min(cap, random.uniform(base, prev_sleep * 3))
```

Two notes. A cap on backoff creates a new steady retry rate at the cap, so the real fix is still to limit attempts. And jitter applies to more than retries. Periodic jobs, cache expiry times and poll intervals should also be spread out, or they will line up and stampede.

### Client-side adaptive throttling

Google's SRE book describes a clever client-side control. Each client tracks, over the last two minutes, how many requests it tried, called requests, and how many the backend accepted, called accepts. Normally they are equal. When the backend starts rejecting, accepts fall behind. The client then starts rejecting some requests locally, before they ever reach the network, with a probability given by the formula maximum of zero and, requests minus K times accepts, divided by requests plus one.

K is a multiplier. Google generally prefers K of 2, which lets the client send about twice what the backend is accepting, so the backend still sees enough traffic to know when it recovers. Lower K throttles harder. The nice property is that rejected requests cost the backend nothing at all.

```python
def local_reject_probability(requests: int, accepts: int, k: float = 2.0) -> float:
    return max(0.0, (requests - k * accepts) / (requests + 1))
```

### Circuit breakers

A classic breaker has three states. Closed means calls flow normally while the breaker counts failures. Open means calls fail immediately for a cool-down period. Half-open means a few trial calls are allowed, and their results decide whether to close or reopen.

Pick a breaker when a dependency can be fully down and you want to stop wasting threads and time on it, or when you have a good fallback such as a cached answer. Its costs are modal behaviour and the risk of turning a partial failure into a full one. Brooker's alternatives are to break per shard or per customer, or to have the server tell clients which subset of requests it can't serve. Use breakers for dependencies that fail as a unit. Prefer retry budgets and server-side shedding for everything else.

### Concurrency limits, static and adaptive

A static concurrency limit caps how many requests a server works on at once. Set it from a load test: find the concurrency at which latency starts to climb, and stop a little below it. It's simple and predictable, but it goes stale when code or hardware changes.

Netflix's adaptive version compares the best latency seen with no queueing, the minimum round trip time, to the latency it is seeing now. The ratio is called the gradient. The blog gives the update rule as: new limit equals current limit times gradient, plus queue size. When there is no queue, the gradient is near one, and the added queue size lets the limit grow. When a queue forms, the gradient falls below one and the limit shrinks. The default queue size is the square root of the current limit, which grows fast when the limit is small and gently when it is large. The result is a sawtooth, like TCP's congestion window, probing for capacity and backing off.

Netflix notes a nice side effect. Because each server enforces its own limit, and client-side load balancing sends a retry to a different server, a single retry usually lands on a server with room. So the combination of server-side limits and one retry rarely turns into a retry storm.

### Load shedding by priority

Priority shedding needs two things: a way to label requests and a signal that says when to start shedding.

For labels, Google's SRE book describes four criticality levels: critical plus for requests with serious user-visible impact, critical as the default for production, sheddable plus for batch jobs that tolerate partial unavailability, and sheddable for work that tolerates frequent partial and occasional full unavailability. Netflix uses four levels too: critical, degraded, best-effort and bulk. Priority travels with the request, so downstream services honour the original caller's priority.

For the signal, Netflix services mostly shed based on CPU utilisation, starting only after the target utilisation is reached and shedding more critical traffic progressively as load rises. For input-output bound services, they added latency-based shedding. In experiments with a load six times the autoscaling volume, the limiter shed non-critical requests first, then critical ones, and latency stayed acceptable.

AWS adds useful priority rules. Health checks come first. Work that finishes a started task outranks work that starts a new one, so that in-flight workflows can complete. Later pages of a paginated result outrank first pages, so users already partway through aren't abandoned.

One warning from AWS: fast rejections make your latency graphs lie. If you shed 60 percent of requests in a millisecond each, median latency looks wonderful even while successful requests are slow. Track latency of successful requests separately.

### Queue discipline: bounds, deadlines, TTL and LIFO

AWS describes queue-based systems as bimodal. They are either nearly empty or badly backlogged, and once arrivals outpace processing, recovery can take a long time. So queues need rules for overload.

Bound them. A queue that can grow forever will, and every item in it is latency for someone.

Give items a time limit. AWS recommends a maximum wait time, with requests that waited too long discarded so the server can work on fresher ones. Check the deadline after dequeuing, before doing any work.

Prefer fresh work under overload. Facebook's adaptive LIFO switches to last in, first out when a queue builds. Facebook's CoDel variant uses two numbers. If the queue has not been empty for the last N milliseconds, queue time is capped at M milliseconds. Otherwise, the cap is N. Facebook reported that M of 5 milliseconds and N of 100 milliseconds "tends to work well across a wide set of use cases," and that the values "tend not to need tuning." So when a standing queue forms, requests that wait more than about 5 milliseconds are dropped.

For asynchronous message queues, AWS suggests sidelining old traffic into a separate backlog queue, worked only after the live queue catches up, which approximates LIFO. It also suggests spillover queues for customers who exceed their rate, shuffle sharding so one customer's spike lands on only a few queues, dead-letter queues with an alarm on any message in them, and heartbeats for long-running work so a slow message isn't redelivered to a second worker, doubling the load.

Here is a compact adaptive LIFO queue with a CoDel-style cap. It serves oldest first when healthy, newest first under a standing queue, and drops requests that have waited past the current cap.

```python
import collections, time

class AdaptiveLifoCodel:
    def __init__(self, m_ms=5, n_ms=100):
        self.q = collections.deque()
        self.m, self.n = m_ms / 1000, n_ms / 1000
        self.last_empty = time.monotonic()

    def put(self, item):
        self.q.append((time.monotonic(), item))

    def get(self):
        now = time.monotonic()
        if not self.q:
            self.last_empty = now
            return None
        overloaded = now - self.last_empty > self.n
        cap = self.m if overloaded else self.n
        while self.q:
            enq, item = self.q.pop() if overloaded else self.q.popleft()
            if now - enq <= cap:
                return item
            # too old: drop it cheaply and try the next one
        self.last_empty = now
        return None
```

### Cold caches and the recovery stampede

A cache often hides most of your real load. That makes it a capacity component, whether you meant it to be or not. Google's SRE book suggests treating caches as latency caches, where losing them makes things slower but still works, rather than capacity caches, where losing them overloads the backend. If you can't afford that, you must plan for the cache going cold.

Facebook's 2013 paper on scaling memcache gives three techniques.

Cold cluster warmup. When a new or emptied cache cluster comes online, its clients read misses from a warm cluster instead of the database. The paper says this brought cold clusters back to full capacity "in a few hours instead of a few days." Warmup is switched off once the cold cluster's hit rate stabilises.

Gutter servers. About 1 percent of the cache servers in a cluster are kept as a gutter pool. When a cache server stops responding, clients send its requests to the gutter instead of the database. The paper explains why they don't simply rehash keys to the remaining servers: a single hot key can account for 20 percent of a server's requests, so rehashing can overload whichever server inherits it and cascade.

Leases. To stop many clients from stampeding the database for the same missing key, the cache hands out a lease token for a key only once every 10 seconds. Others wait briefly and usually find the value filled in. For keys prone to stampedes, the peak database query rate fell from 17 thousand per second to 1.3 thousand per second.

Beyond caches, recovery itself is a load spike. Restart tasks with jittered delays. Throttle how many start at once. Admit traffic to recovering servers slowly. AWS's EC2 team, after October 2025, committed to throttling that rate-limits incoming work based on queue size. Facebook, bringing services back after its October 2021 outage, warned that suddenly reversing a large dip in power use "could put everything from electrical systems to caches at risk," and restored load gradually.

### Detecting a metastable failure, and testing for one

The HotOS paper suggests watching a characteristic metric: something the trigger affects that "only returns to normal after the metastable failure resolves." Database latency and timeout rate are examples. Retry rate is another excellent one. If your retry rate stays high after the trigger has cleared, you are probably in a sustaining loop.

The paper also recommends outlier hygiene: the same root cause often shows up earlier as latency outliers or small clusters of errors. Chasing those on a quiet day is how you find the loop before it finds you.

To test, overload on purpose. Run a load test past capacity, then drop the load back to normal, and check that the system returns to normal by itself. Inject a capacity drop: kill a third of the servers, or flush the cache, at normal load. Measure goodput, not just throughput. A system that passes a normal load test but fails the "overload, then back off" test is vulnerable.

## In the real world

**AWS us-east-1, October 19 and 20, 2025.** A race condition in DynamoDB's DNS automation left the regional endpoint with an empty DNS record from 11:48 PM to about 2:40 AM Pacific time. EC2's DropletWorkflow Manager, which maintains a lease for each physical host, depended on DynamoDB, so its leases timed out. When DynamoDB came back at 2:25 AM, the manager tried to re-establish all the leases at once. The work took so long that it timed out, and queued retries piled up. AWS's summary states that the manager "had entered a state of congestive collapse and was unable to make forward progress in recovering droplet leases." The trigger was gone, but the system was stuck. Engineers throttled incoming work and, at 4:14 AM, began selectively restarting manager hosts to clear the queues. All hosts had leases by 5:28 AM. Then a second loop began. Network Load Balancer health checks flapped because new instances were brought into service before their networking was ready, nodes were repeatedly removed and added back, and the extra health-check load triggered automatic zone failover that removed capacity. AWS disabled automatic health-check failover at 9:36 AM. Remediations include throttling EC2 data propagation based on queue size, a velocity control limiting how much capacity a load balancer can remove during health-check failover, and a test suite for the lease recovery workflow. This is a metastable failure in almost textbook form.

**Google Cloud, June 12, 2025.** After a bad policy record crashed Service Control globally, most regions recovered within about two hours. The large us-central1 region took longer, because restarting Service Control tasks created a herd effect on the underlying Spanner table. Google's report says Service Control lacked randomized exponential backoff. Google throttled task creation and routed traffic to multi-regional databases. One remediation was to audit all systems for randomized exponential backoff.

**AWS, December 7, 2021.** At 7:30 AM Pacific time, an automated activity to scale capacity of a service in the main AWS network triggered unexpected behaviour from a large number of clients inside AWS's internal network. A surge of connection activity overwhelmed the networking devices between the two networks. Delays caused "even more connection attempts and retries," which led to persistent congestion. AWS's clients were designed to back off, but "a latent issue prevented these clients from adequately backing off during this event." That code path had been in production for years. Network devices fully recovered by 2:22 PM, and some services later. AWS disabled the scaling activity and fixed the backoff bug.

**Twitter, from the OSDI 2022 paper.** During a peak load test, a longer queue raised memory pressure and garbage collection, which slowed processing and lengthened the queue. Success rate stayed below target even after load shedding, until operators restarted the service. The authors later reproduced garbage-collection metastability with a small Java program and found that larger heaps reduced vulnerability.

**The OSDI 2022 study.** Across 21 incidents, outages lasted from 1.5 to 73.53 hours, with 4 to 10 hours the most common range. One AWS incident in April 2011 affecting EC2 and RDS lasted 66.7 hours, triggered by a network configuration change and sustained by retries. Recovery relied on direct load shedding in over half the cases.

**Netflix.** Netflix's Zuul gateway, in 2020, tagged every request with a priority score and dropped those below a dynamic threshold when CPU, error rate or latency rose, and validated the priorities with chaos experiments on small groups of real users. In 2024, it pushed prioritised shedding into individual services like the Play API, using its concurrency-limits library, and kept user-initiated requests above 99.4 percent availability while pre-fetch requests dropped to 20 percent during an incident.

**Facebook memcache.** Cold cluster warmup, gutter servers at about 1 percent of the cluster, and leases that cut a stampede's peak database rate from 17 thousand to 1.3 thousand queries per second.

## Questions to sit with

Your service ran fine for two years at 70 percent utilisation. Yesterday, a 30-second network blip caused a 3-hour outage. What do you look at first?

Answer: The sustaining loop, not the blip. Check retry counts at every layer, whether the retry rate stayed high after the blip ended, whether queues held stale requests, and whether a cache emptied. The blip was only the trigger. The two years of quiet just meant no trigger had been big enough yet.

Four services each retry three times. A user complains of one slow button. How many requests can reach the database in the worst case?

Answer: Each layer makes up to four attempts, so four to the power four, which is 256 attempts from one click. Fix it by retrying at one layer only and adding a retry budget.

Your cache hit rate is 95 percent. What happens to database load if the cache is flushed?

Answer: Database reads go from 5 percent of traffic to 100 percent, a twenty times jump. Unless the database is sized for that, it will overload, the cache will refill slowly, and you may be stuck. Use warmup from a peer cache, leases against stampedes, and admit traffic gradually.

A teammate proposes adding a circuit breaker for the sharded user database. What's your concern?

Answer: If one shard fails, a database-wide breaker will cut off users on healthy shards too, turning a partial failure into a total one. Scope the breaker per shard, or rely on retry budgets and server-side shedding instead.

Your latency dashboard shows median latency dropping from 80 milliseconds to 5 milliseconds during an incident. Good news?

Answer: Probably not. Fast rejections from load shedding can drag the median down while successful requests are slow. Look at latency of successful requests and at goodput, not overall median.

The database recovered, but when you restored full traffic it fell over again within a minute. Why?

Answer: Recovering servers are weak: cold caches, empty connection pools, unoptimised code. Full traffic plus queued retries is a spike. Ramp traffic slowly, starting around a few percent, and warm caches before opening the gates.

Why process newest requests first when overloaded? Isn't that unfair to the people who waited longest?

Answer: The people who waited longest have probably given up already. Serving them wastes capacity on answers nobody reads, while making new requests wait long enough to also be abandoned. Under overload, serving the newest first maximises the number of users who actually get an answer.

## Practice

**Coding lab, 60 minutes: a retry budget that holds under failure.** In Python, build a client wrapper with full-jitter exponential backoff, at most three attempts per request, and the token-bucket retry budget from this doc. Write a simulator where a fake server fails a configurable fraction of calls. You pass if, at 100 percent failure, the server sees at most about 1.1 times the base request count over a long run, and at 5 percent failure the client-visible success rate is above 99 percent. Also write a test showing that without the budget, load at 100 percent failure is four times the base.

**Coding lab, 60 minutes: see a metastable failure happen, then prevent it.** Write a discrete-event simulation of one server with capacity 1,000 requests per second, base load 700, clients with a 1-second timeout, and three retries per request. Inject a 10-second period where capacity drops to 300. You pass the first part if your simulation shows goodput staying near zero long after capacity returns. Then add a bounded queue with a time-to-live, a retry budget, and adaptive LIFO. You pass the second part when goodput returns to normal within 30 seconds of the capacity recovering.

**Design exercise, 40 minutes: overload protection for a payments API.** Design overload protection for a payments API handling 20 thousand requests per second at peak, with three internal service layers and a Postgres cluster. Requirements: payment authorisations must keep working when the database loses half its capacity, refund status checks and reports may degrade, and the system must recover on its own within 5 minutes after a 2-minute database stall. A good answer includes retries at one layer only, with idempotency keys, a retry budget, jittered backoff, deadline propagation, per-service concurrency limits, priority labels with authorisations highest, bounded queues with time limits, a "don't retry" overload response, a characteristic metric such as retry rate with an alert, and a recovery runbook that sheds to a small percentage and ramps. For a timed rep, Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to practise payment-style design problems under time pressure.

**Debug this incident.** At 19:00 the inventory database had a 45-second failover. At 19:01 it was healthy. At 19:30 it is still at 100 percent CPU, the order API's error rate is 60 percent, and the retry rate at the gateway is ten times normal. Restarting the database at 19:15 made it worse for five minutes. Write down your next five actions in order, and why. A good answer: cut traffic at the edge to a small fraction, disable or sharply limit retries at all but one layer, let the database recover and its queues drain, ramp traffic back in steps while watching goodput and retry rate, and then, in the postmortem, name the sustaining loop, such as multi-layer retries without budgets and a queue without a time limit, rather than the failover.

## Related docs

- [Control plane and data plane](control_plane_data_plane.md)
- [Cell-based architecture](cell_based_architecture.md)
- [Multi-tenancy and noisy neighbours](multi_tenancy_noisy_neighbors.md)
- [Deterministic simulation testing](deterministic_simulation_testing.md)
- [Observability at scale](observability_at_scale.md)
- [Backpressure and load shedding](../requests/backpressure_load_shedding.md)
- [Queueing theory](../requests/queueing_theory.md)
- [Rate limiting](../requests/rate_limiting.md)
- [Connection management](../requests/connection_management.md)
- [Idempotency and retries](../data/idempotency_retries.md)
- [Caching](../caching.md)
- [Capacity estimation](../resilience/capacity_estimation.md)
- [Outages of 2024 and 2025, case studies](../case-studies/outages_2024_2025.md)

## Sources

- https://sigops.org/s/conferences/hotos/2021/papers/hotos21-s11-bronson.pdf : Bronson et al., "Metastable Failures in Distributed Systems," HotOS 2021.
- https://rolandtanglao.com/2022/03/26/p2137-hotos21-s11-bronson : Blog post quoting the HotOS paper's abstract and linking the PDF.
- https://www.usenix.org/system/files/osdi22-huang-lexiang.pdf : Huang et al., "Metastable Failures in the Wild," OSDI 2022.
- https://www.usenix.org/publications/loginonline/metastable-failures-wild : USENIX login summary of the OSDI 2022 study and its numbers.
- https://brooker.co.za/blog/2021/05/24/metastable/ : Marc Brooker's explanation of metastable failures.
- https://brooker.co.za/blog/2022/02/28/retries.html : Brooker's simulation of retry token buckets and retry circuit breakers.
- https://www.brooker.co.za/blog/2022/02/16/circuit-breakers.html : Brooker on circuit breakers turning partial failures into complete ones.
- https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/ : AWS Architecture Blog on backoff and jitter variants.
- https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter : AWS Builders' Library on timeouts, retries and backoff.
- https://builder.aws.com/content/3Eun1EEyX6p2e3VYNyRLSJzLuMV/using-load-shedding-to-avoid-overload : AWS Builders' Library on goodput, load shedding and priorities.
- https://builder.aws.com/content/3EuRcgkTP1MI0c7zM8W6HL3WIqA/avoiding-insurmountable-queue-backlogs : AWS Builders' Library on queue backlogs, LIFO-ish processing and spillover.
- https://sre.google/sre-book/addressing-cascading-failures/ : Google SRE book on cascading failures, retries, cold caches and recovery.
- https://sre.google/sre-book/handling-overload/ : Google SRE book on adaptive throttling, retry budgets and criticality.
- https://queue.acm.org/detail.cfm?id=2839461 : Facebook's "Fail at Scale," with adaptive LIFO and CoDel.
- https://netflixtechblog.medium.com/performance-under-load-3e6fa9a60581 : Netflix on adaptive concurrency limits.
- https://www.infoq.com/news/2024/11/netflix-load-shedding/ : InfoQ on Netflix's service-level prioritised load shedding.
- https://www.infoq.com/news/2020/11/netflix-load-shedding/ : InfoQ on Netflix's 2020 prioritised load shedding in Zuul.
- https://pdos.csail.mit.edu/6.824/papers/memcache-fb.pdf : Facebook's "Scaling Memcache at Facebook," NSDI 2013.
- https://aws.amazon.com/message/101925/ : AWS summary of the October 19 and 20, 2025 us-east-1 outage, including congestive collapse.
- https://aws.amazon.com/message/12721 : AWS summary of the December 7, 2021 us-east-1 outage.
- https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW : Google Cloud incident report for June 12, 2025, including the herd effect.
- https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/ : Facebook on the October 4, 2021 outage and gradual restoration.
