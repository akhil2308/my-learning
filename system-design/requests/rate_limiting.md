# Rate Limiting & Throttling (Deep Dive)

## In plain words

Rate limiting caps how fast any one client can use your system, for example 100 requests a minute per user. It does three jobs at once: it keeps things fair between clients, it protects you from abuse like password guessing and scraping, and it keeps one heavy client from overloading everyone else. The counting itself is easy. **The hard part is counting consistently when your service runs on many machines.**

## Why it matters: the problem

One customer's buggy script fires 5,000 requests a second at your agent API. Each triggers a paid LLM call and eats the provider quota everyone shares. Meanwhile an attacker tries thousands of passwords a minute against `/login`. So you add a limit, then notice it lives in each pod's memory across 10 pods, so "100 per minute" is really 1,000. Rate limiting lives in API gateways, Nginx, Cloudflare and almost every SaaS API you've called.

## How it works

Follow one client through a token bucket enforced in Redis. The bucket holds up to 20 tokens and refills at 10 a second. A request lands on any pod, which runs one atomic Lua script in Redis that refills the bucket for the elapsed time and takes a token if one is there. The client bursts 20 requests and all succeed. The 21st finds no token and gets a 429, Too Many Requests, with a `Retry-After` header, so a well-behaved client waits and continues at about 10 a second. Because every pod checks the same Redis key, the limit holds wherever the request lands.

## The mental model

Think of an arcade. Your cup holds at most 20 tokens, an attendant adds 10 every second without overfilling, and each game costs one. A full cup lets you burst 20 games, but over time you average 10 a second, and an empty cup means you wait. The cup size is the burst, the refill is the long-term rate, a game is a request, and an empty cup is a 429. A fixed window is "100 games per clock minute," and a leaky bucket is a turnstile letting people through at a steady pace.

Where it breaks: an arcade has one attendant. You have many pods, and if each keeps its own cup for you, you get many cups. That's the distributed problem.

## The types, from simple to deep

### Fixed window

Keep one counter per client per time window, with a key like `user:123:minute:1720000`. It's simple and constant-time, written O of 1.

Its flaw is the **boundary burst**. A client can send 100 requests at 11:59:59 and another 100 at 12:00:01. That's 200 requests in two seconds, all "within limits," because they fall into two different minute windows.

### Sliding window log

Store the timestamp of every request, for example in a Redis sorted set, and count the entries in the last N seconds. It's exact, but memory grows with the limit, O of the limit per key, which gets expensive at high limits.

Here's a Redis sliding window log, run atomically through a pipeline or a Lua script.

```python
# Redis sliding window (atomic via pipeline/Lua)
now = time.time()
pipe.zremrangebyscore(key, 0, now - window)   # drop old entries
pipe.zadd(key, {str(uuid4()): now})
pipe.zcard(key)                               # count = current rate
pipe.expire(key, window)
```

The first command drops entries older than the window, the second adds this request with a random ID and the current time as its score, the third counts what's left as the current rate, and the last sets an expiry so idle keys clean up.

*Pause here: this code adds the request before checking the count. What does that mean for rejected requests?*

They still get recorded, so a client hammering you while over the limit keeps itself locked out. Some systems want that; if you don't, check the count first inside a Lua script and only add when allowed.

### Sliding window counter: the pragmatic default

Blend the previous and current fixed windows with a weight: count equals the current window's count plus the previous window's count times the fraction of it that still overlaps the sliding window. It's near-exact with constant memory. This is what Cloudflare uses.

### Token bucket

A bucket holds up to `burst` tokens, refilled at `rate` per second, and each request spends one. It **allows controlled bursts** while enforcing a long-term average. That's usually the right behavior for APIs, because clients are bursty by nature. AWS API Gateway uses token buckets. Nginx's `limit_req` is documented as a leaky bucket, but with its `burst` parameter, and especially with `nodelay`, it behaves much like a token bucket.

### Leaky bucket

Requests enter a queue that drains at a constant rate. It smooths output perfectly, which is good when the *downstream* needs a steady flow, for example when calling a fragile third-party API. The price is added queueing latency.

The choice is simple. For API limits, use a token bucket. For accurate billing or quotas, use a sliding window counter. For smoothing calls *you make* to others, use a leaky bucket.

### Distributed rate limiting: the real problem

With N app nodes, local counters allow N times the limit. There are four options.

The **centralized store**, Redis with a Lua script, does one atomic check-and-increment. It's accurate, but adds a Redis round trip per request and makes Redis critical to the hot path. This is the standard answer.

**Local cache with async sync** keeps counters on each node and syncs them to Redis periodically. It's fast and slightly over-admits during sync gaps, which is usually acceptable.

**Gateway-level** enforcement happens at the single entry point, using the Envoy ratelimit service, Kong or API Gateway. It's the cleanest place, because app nodes never see excess traffic.

**Client-partitioned** limiting consistent-hashes users to nodes, so each user's counter lives on one node; see `../data/consistent_hashing.md`.

The trade-off is precision versus cost. Exact global limiting is expensive, while "roughly 1,000 a minute, occasionally 1,050" is fine for protection. Only billing needs exactness.

### Design decisions

**Dimensions.** You can limit per IP address, which is crude because NATs and offices share IPs, or per user, per API key, per endpoint, or per tenant. Real systems layer several, for example 5 per minute per IP on login *and* 1,000 per second globally.

**Response contract.** Return 429 with a `Retry-After` header and the `X-RateLimit-Limit`, `X-RateLimit-Remaining` and `X-RateLimit-Reset` headers, so well-behaved clients regulate themselves.

**Fail-open versus fail-closed.** Imagine it's 2 a.m. and Redis goes down, so every rate-limit check errors. Do you admit everything, favoring availability, or reject everything, favoring protection? The default is fail-open for general APIs and fail-closed for auth endpoints, because an unlimited login endpoint is an open door for password guessing.

**Tiering.** Limits are often a product feature, such as 100 requests a day on free and 10,000 a day on pro. Keep the config per key, not hardcoded.

**Concurrency limiting.** Rate limiting caps *rate*. Concurrency limiting caps how much work is in flight at once, using semaphores. You often need both, because a client within its rate limit can still hold 500 slow requests open at once; see the backpressure doc.

*Pause here: why isn't per-IP limiting enough for a login endpoint?*

Because attackers rotate through many IPs, and many real users share one IP behind an office NAT. You layer it with per-account limits on the username being attacked.

## Related

- Backpressure and load shedding (`backpressure_load_shedding.md`), for what to do when limits aren't enough.
- Security uses (`../security/web_api_attacks.md` section 5).
- LeetCode: Logger Rate Limiter (359) and Design Hit Counter (362).
