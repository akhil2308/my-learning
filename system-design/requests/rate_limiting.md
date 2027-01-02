# Rate Limiting and Throttling

## In one breath

Rate limiting decides how often a client may use your service, and says no to the rest. It keeps one user from crowding out others, slows down attackers, and protects what sits behind you. The counting rule is easy. Counting correctly across many servers is the real work.

## The problem it solves

Your API is healthy. Then one customer's script gets stuck in a loop and sends two thousand requests a second. Your servers spend their time on that one customer. Everyone else sees slow pages, then errors.

Or someone tries ten thousand passwords against your login page. Or a free user runs a costly report again and again and your bill climbs.

In each case you want to say, "you have had your share for now." You meet rate limiting in public APIs, login and password reset, calls you make to other people's APIs, and quotas on model tokens in AI products.

## Building the picture

Start with one server. Allow a hundred requests per minute per user. Keep a counter for each user and each minute. Add one for every request. Over a hundred, refuse. When the minute changes, start a new counter. This is the fixed window.

Now find the hole. A user sends a hundred requests in the last second of one minute, and another hundred in the first second of the next. Both counters are fine. Yet two hundred requests arrived in two seconds.

The honest fix is to look at the last sixty seconds from this exact moment. Record the time of every request, throw away the old ones, and count what remains. This is exact, and it costs memory for every request you remember.

The cheaper fix keeps only two counters, the previous minute and the current one, and estimates. If you are a quarter of the way into the current minute, then three quarters of the previous minute still falls inside your sliding sixty seconds. So take three quarters of the old count and add the new one. This is the sliding window counter.

Another way to think about it: people are bursty. A page load may need ten calls at once, then nothing. So give each user a bucket of tokens. The bucket holds, say, twenty. Tokens drip back at two per second. Each request spends one. A burst of twenty is allowed, and over time nobody exceeds two per second. This is the token bucket.

Now add a second server. Each keeps its own counter, so the user gets double the limit. With ten servers, ten times. The counter has to be shared, usually in Redis.

And one more trap. If you read the count, decide, and then write, two requests can read the same number and both pass. The check and the update must happen as one step.

Follow one token bucket with real numbers. The bucket holds ten tokens and refills at one per second. At noon a user's page loads and makes eight calls. All pass, and two tokens remain. Three seconds later there are five. The user clicks twice quickly, spending two, which leaves three. Then a script starts calling five times a second. The first three calls pass on the saved tokens, plus about one more for each second that goes by. Everything else is refused. The burst was welcome, and the flood settles to one per second.

Notice that nothing had to run in the background to refill the bucket. When a request arrives, you look at how long it has been since the last one and add that many tokens. The refill is arithmetic done on demand.

## The mental model

Think of the token counter at a government office, turned around.

You are handed a few tokens that refill slowly through the day. Each visit to the window costs one. If you saved some, you may visit several times in a row. If you have none, you are told to come back after a while.

The bucket size is how much burst you tolerate. The refill speed is your real limit.

The picture breaks with many servers. It is as if every window kept its own register, and a clever visitor walked down the line. There must be one shared register.

The takeaway line is this. Choose how much burst to allow, and make the counting atomic and shared.

## The types, going deeper

### Fixed window

One counter per client per time window, with an expiry.

**When to pick it.** Coarse limits such as a daily quota, where a burst at the boundary does no harm.

**What it costs.** Almost nothing.

**How it fails.** The boundary burst: up to twice the limit in a very short time.

### Sliding window log

In Redis this is a sorted set of timestamps. Remove entries older than the window, add the current one, and count.

**When to pick it.** Low limits where exactness matters, such as five login attempts a minute.

**What it costs.** Memory that grows with the limit. A limit of ten thousand means up to ten thousand entries per client.

**How it fails.** Large limits across many clients fill Redis. Also decide whether refused requests are recorded. If they are, a client who keeps hammering stays blocked.

### Sliding window counter

Two counters and a weighted sum.

```python
estimate = previous_count * (1 - elapsed_fraction) + current_count
```

The elapsed fraction is how far you are into the current window. At a quarter of the way, the previous window counts for three quarters.

**When to pick it.** A sensible default for general limits.

**What it costs.** Two numbers per client.

**How it fails.** It assumes requests in the previous window were spread evenly. If they were not, the estimate is slightly off.

### Token bucket

Store two values per client: tokens left and the time of the last refill. On each request, add the tokens earned since then, up to the maximum, and spend one if available.

**When to pick it.** Most API limits, because clients are naturally bursty.

**What it costs.** Two values per client, and two settings to explain, the rate and the burst.

**How it fails.** A burst that is too large still overloads a weak dependency.

### Leaky bucket

Requests join a queue that is drained at a steady speed. Where the token bucket lets bursts through, this one smooths them out.

**When to pick it.** When you call a fragile third party that wants a steady flow.

**What it costs.** Waiting time in the queue.

**How it fails.** The queue fills, and requests wait so long that the caller has already given up.

Nginx describes its request limiting as leaky bucket, with settings that allow bursts, so read the behaviour rather than the name.

### Making it work across servers

The usual answer is a small script inside Redis, which runs as a single step.

```python
LUA = '''
local n = redis.call('INCR', KEYS[1])
if n == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
return n
'''
count = await redis.eval(LUA, 1, key, 60)
allowed = count <= limit
```

This increments the counter and sets its expiry together, so a crash cannot leave a counter that never expires.

There are other choices. Each server can keep a local count and synchronise now and then, which is faster and lets a little extra through. The gateway can enforce limits so your services never see the excess. Or all requests from one user can be routed to one server, which breaks when that server list changes.

**When to pick exactness.** For billing. For protection, being a few percent out is fine.

**What it costs.** A network round trip on every request for the shared store.

**How it fails.** One very busy customer makes one Redis key hot.

### What to limit, and how to say no

You can limit by network address, user, API key, endpoint or customer organisation. Layer them. Many people in one office can share an address, so address alone is crude. An attacker can use many addresses, so login should also be limited per account.

When refusing, return the too many requests status, which is 429, and say when to retry. Many APIs also send headers showing the limit and how much remains, so good clients slow down on their own.

Decide what happens if Redis is down. Fail open means let everything through. Fail closed means refuse. General APIs usually fail open. Login and other security limits often fail closed, or fall back to a strict local limit.

Pause here. Rate limiting counts how often requests arrive. What if each request runs for a minute? Then a user within the rate can still hold hundreds of requests open. You also need a concurrency limit, which caps how many are running at once.

### Where people get confused

Rate limiting and throttling are often used as the same word. When people separate them, limiting means refusing the excess and throttling means slowing it down. Say which you mean.

A rate limit is not a quota. A rate limit protects the system over seconds or minutes. A quota is a business allowance over a day or a month. You usually need both, with different messages to the user.

A limit is also not capacity planning. If every user stays within their limit and the total still exceeds what you can serve, per user limits will not save you. That is the job of load shedding.

Finally, a limit you choose should come from measurement. Look at how real customers behave, set the limit comfortably above normal use, and run it in a watch only mode first, logging who would have been refused. Then turn on enforcement.

### Client side manners

If you are the caller, treat a refusal as information. Wait for the time the server suggests, add a little randomness, and slow your own sending rather than retrying at full speed. When you call a model provider from many workers, share one limiter among them, or each worker will believe it has the whole allowance.

## In the real world

Cloudflare wrote about using the sliding window counter. On four hundred million requests, only three thousandths of one percent were wrongly allowed or blocked.

Stripe describes running a request rate limiter and a concurrent request limiter, plus two load shedders that protect the whole fleet. They use a token bucket backed by Redis, and they let requests through if the limiter itself breaks.

## Questions to sit with

One. A limit of a hundred per minute is enforced in memory on eight servers. What does a user really get?

Answer: Up to eight hundred, depending on how requests are spread. Move the counter to a shared store, or enforce at the gateway.

Two. A client reads the count, sees ninety nine, and so do twenty others at the same moment.

Answer: All of them pass. Reading and writing must be one atomic step, such as a Redis script or an increment that returns the new value.

Three. Your mobile app makes fifteen calls on startup and users hit the limit immediately.

Answer: The limit does not allow bursts. Use a token bucket with a burst large enough for startup and a lower steady rate.

Four. Redis goes down. What happens to login?

Answer: Decide in advance. Failing fully open invites password guessing, so fail closed or use a strict local limit on each server.

Five. Your agent platform limits requests per minute, yet costs still explode.

Answer: Requests differ hugely in size. Limit by tokens or cost, and also cap concurrent runs and steps per run.

Six. An interviewer asks you to limit a global API in three regions.

Answer: A single global counter adds cross region delay to every request. Give each region a share of the limit, or count locally and reconcile, and say you accept some over admission.

Seven. A paying customer complains they are limited although their dashboard shows they are well under the limit per minute.

Answer: Their traffic is probably bursty, so they exceed a short term limit while the per minute average looks low. Show them both numbers, and check whether several limits are layered and a different one is firing, such as the per address limit behind their office network.

Eight. You call a provider that allows sixty requests a minute, from five workers.

Answer: The five must share one limiter, for example a token bucket in Redis, or a single queue drained at a steady rate. Giving each worker sixty means three hundred a minute and a wall of refusals. On a refusal, pause all of them, not only the one that was refused.

One more to think about. What would you say if asked whether rate limiting stops a large distributed attack? Not by itself. Thousands of sources can each stay under their limit. You need filtering at the network edge, often from a content delivery or protection provider, with rate limits as one layer behind it.

## Practice

**Task one, forty minutes.** Write a FastAPI dependency with a token bucket in Redis, using a script. Fire two hundred concurrent requests. **Pass:** the number allowed matches bucket size plus refill, and you show the count. **Fail:** more get through than your numbers explain.

**Task two, twenty minutes.** Write the fixed window version and prove the boundary burst with timestamps. **Pass:** you show nearly twice the limit inside two seconds. **Fail:** you only describe it.

**Task three, out loud, five minutes.** Design limits for a login endpoint. **Pass:** you cover per account and per address, the response, and what happens when Redis is down. **Fail:** one limit by address only.

## Related docs

- [Backpressure and load shedding](backpressure_load_shedding.md)
- [API gateway](api_gateway.md)
- [Web and API attacks](../security/web_api_attacks.md)
- [Consistent hashing](../data/consistent_hashing.md)

## Sources

- [How we built rate limiting capable of scaling to millions of domains, Cloudflare](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/)
- [Scaling your API with rate limiters, Stripe](https://stripe.com/blog/rate-limiters)
