# Caching Strategies

The highest-leverage performance tool in backend systems, and the home of one of the two hardest problems in computer science: cache invalidation and naming things.

## In plain words

A cache is a small, fast copy of data you read often, kept close to where you need it. Instead of asking the slow database the same question a thousand times, you ask once, remember the answer, and serve the remembered copy. That makes things faster and takes pressure off the database. The catch is that the copy can go out of date. Almost every caching problem is about keeping that copy fresh enough without losing the speed.

## Why it matters: the problem

Picture a FastAPI service with a `GET /users/{id}` endpoint. Every call runs a Postgres query that joins three tables and takes about 40 milliseconds. At a hundred requests per second that's fine. Then your product gets featured somewhere, traffic jumps to five thousand requests per second, and most of those requests are for the same few thousand users. Postgres CPU pins at 100 percent, the connection pool runs dry, and every endpoint, not just this one, starts timing out.

Put Redis in front of that query and most requests never touch Postgres. A Redis read takes well under a millisecond. The database goes back to handling only the misses and the writes.

That's why caches show up at every layer of a real system: browsers, Content Delivery Networks, API gateways, your app's memory, Redis, and inside the database itself. In AI work, the same idea caches embeddings, retrieval results for a Retrieval-Augmented Generation (RAG) pipeline, or expensive model responses for repeated prompts.

## How it works

Let's follow the default pattern, called cache-aside, through one user profile.

A request asks for user 42. The app first checks Redis for the key `user:42`. Nothing is there yet, which is a **miss**. So the app reads user 42 from Postgres, stores a copy in Redis with a time to live, or TTL, of one hour, and returns it.

The next request for user 42 checks Redis and finds it, which is a **hit**. Postgres is never touched.

Later, user 42 changes their name. The app writes the change to Postgres and then **deletes** the `user:42` key from Redis. It doesn't write the new value into the cache; it just removes the old one.

The next read misses, loads the fresh row from Postgres, and caches it again. Here's that pattern in Python.

```python
def get_user(user_id):
    user = redis.get(f"user:{user_id}")
    if user is None:                      # miss
        user = db.query(User, user_id)
        redis.setex(f"user:{user_id}", 3600, serialize(user))  # always set TTL
    return user

def update_user(user_id, data):
    db.update(User, user_id, data)
    redis.delete(f"user:{user_id}")       # invalidate, don't update
```

In `get_user`, the `redis.get` is the cache check, and the `if user is None` branch is the miss path. The `setex` call stores the value with an expiry of 3600 seconds, which is one hour, so even if invalidation ever fails, the stale copy dies on its own. In `update_user`, the database write comes first, and then `redis.delete` throws away the old copy.

*Pause here: why delete the key on a write, instead of just writing the new value into the cache?*

Because writing the new value races with other writers. Two updates can reach the database in one order and reach the cache in the other, leaving the cache holding the older value indefinitely. A delete doesn't care about order: deleting twice is the same as deleting once, which is what we mean by **idempotent**. The next reader simply reloads the truth.

## The mental model

Think of a busy restaurant kitchen. The walk-in fridge at the back holds everything, but walking there for every order is slow. So the line cook keeps a small tray of prepped ingredients right at the station: chopped onions, sauce, the things used every few minutes.

Mapping it back: the walk-in fridge is the **database**, the source of truth. The station tray is the **cache**. Reaching into the tray is a hit; walking to the fridge is a miss. The label that says "toss after two hours" is the **TTL**. When the tray is full and something new needs space, the cook throws out whatever hasn't been used lately, which is **eviction**. When the head chef changes the sauce recipe, the cook dumps the old sauce from the tray rather than trying to adjust it, which is **invalidation by delete**.

The layers of a system are like a chain of these trays. Here they are from the client inward. Read it top to bottom: the browser cache sits closest to the user, then the CDN at the network edge, then the gateway, then the app's own memory, then Redis or Memcached, and finally the database's own internal caches.

```
Client (browser cache)
  → CDN (static assets, edge caching)
    → API Gateway / Reverse Proxy (response caching)
      → Application (in-process cache, e.g. LRU dict)
        → Distributed Cache (Redis / Memcached)
          → Database (buffer pool, query cache)
```

Each layer trades freshness for speed: the closer to the user, the faster, and the harder to keep fresh. Most backend design questions are about the **distributed cache** layer, Redis or Memcached. One small update: the "query cache" in the last line is a MySQL feature that MySQL 8 removed; Postgres never had one, and relies on its buffer pool, called shared buffers.

Where the analogy breaks: a cook can see the tray and notice the sauce looks off. A cache can't tell its copy is stale. It will happily serve wrong data until a TTL or an invalidation removes it.

## The types, from simple to deep

### Write strategies: how cache and database stay in sync

**Cache-aside, also called lazy loading. This is the default.** The app reads the cache first; on a miss, it reads the database and fills the cache. Writes go to the database and then delete the cache key. Reach for it almost always. Its strengths are that it only caches what's actually read, and a cache failure doesn't mean a system failure, since the app can fall back to the database. Its weaknesses are that the first read after a write is a miss, which is a latency spike, and there's a brief window for stale reads. One example of that window: a reader misses, loads the old row, the writer updates the database and deletes the key, and then the slow reader stores the old row it loaded. The TTL is what eventually cleans that up.

**Write-through.** Writes go to the cache, and the cache synchronously writes to the database. The cache is always fresh, but writes are slower, because every write pays for both. Reach for it with read-heavy data that must never be stale.

**Write-behind, also called write-back.** Writes go to the cache, and the cache flushes them to the database later, asynchronously, in batches. Writes are the fastest of all, but there's a **data loss risk** if the cache dies before it flushes. Reach for it with metrics, counters and like-counts, where losing a few increments is acceptable.

**Read-through.** Like cache-aside, but the cache itself, not your app, loads from the database on a miss. Your app code gets cleaner, but you need a cache layer or library that supports it.

### Eviction: what gets thrown out when memory is full

**LRU, Least Recently Used.** Throw out whatever hasn't been touched for the longest time. It's the default choice and behaves well in general.

**LFU, Least Frequently Used.** Throw out whatever is used least often. It's better when there's a stable hot set of keys that should always stay. In Redis that's the `allkeys-lfu` policy.

**TTL-based expiry.** Every key expires after a set time. This is your safety net against permanent staleness, so **always set a TTL**, even when you also invalidate explicitly.

In Redis you set this up with two settings: `maxmemory`, the memory cap, and `maxmemory-policy`, the eviction rule, for example `allkeys-lru`.

### The classic failure modes, which interviewers love

**Cache stampede, also called thundering herd.** A hot key expires, thousands of requests miss at the same moment, and all of them hit the database at once.

Imagine it's 2 a.m. and your p99 latency, the latency that the slowest one percent of requests see, triples every hour on the hour. The culprit is a homepage key with a one-hour TTL: each time it expires, a few hundred requests rebuild it together, and Postgres buckles for a few seconds.

There are three fixes. The first is a **lock, or single-flight**: the first request to miss takes a short lock, with a command like `SET key_lock NX EX 5`, meaning "set only if it doesn't exist, expire in five seconds". That request rebuilds the value, while the others wait or serve the stale copy. The second is **probabilistic early refresh**: requests refresh the value a little before it expires, with a probability that rises as the TTL runs out, so one lucky request usually rebuilds it early. The third is **jittered TTLs**: `TTL = base + random(0, spread)`, so keys don't all expire together.

*Pause here: does jitter help the homepage key in that 2 a.m. story?*

No. Jitter spreads out many keys so they don't expire at once. A single hot key still expires at one moment, jittered or not. For one hot key, you need the lock or early refresh.

**Cache penetration.** Requests for keys that **don't exist**, for example someone hammering your API with random or malicious IDs, always miss, so they always hit the database. The fix is to cache the negative result too, storing something like `"NULL"` with a short TTL, or to put a Bloom filter in front. A Bloom filter is a compact structure that can tell you "definitely not present" cheaply, so you skip the database for IDs that can't exist.

**Hot key.** One key, like a celebrity's profile, gets so much traffic that it overwhelms the single cache node that holds it. The fixes are to replicate that key across nodes with suffixes, like `user:123:#1` through `user:123:#N`, and have readers pick one at random, or to add a tiny in-process cache in front of Redis so most reads never leave the app.

**Stale data and invalidation bugs.** The eternal problem. The mitigations are short TTLs as a backstop; event-driven invalidation, where Change Data Capture, or CDC, with a tool like Debezium watches the database's change log and deletes cache keys whenever a row changes; and versioned keys, like `user:123:v42`, where a change bumps the version so old entries are simply never read again.

### Redis versus Memcached

Redis has rich data structures: lists, sets, sorted sets and streams. Memcached stores plain strings only. Redis can optionally persist to disk using snapshots, called RDB, or an append-only file, called AOF; Memcached has no persistence. Redis scales out with Redis Cluster and gets automatic failover from Sentinel; Memcached leaves sharding to the client. Redis executes commands on a single-threaded core, which is fast enough for most workloads, though since version 6 it can use extra threads for network input and output. Memcached is multi-threaded.

Default to **Redis**. The data structures alone justify it: sorted sets for rate limiting, distributed locks, and publish-subscribe. A recent footnote: after Redis changed its license in 2024, the Linux Foundation forked it as Valkey, which many cloud providers now offer as a drop-in replacement.

Quick reference:

| | Redis | Memcached |
|---|---|---|
| Data structures | rich (lists, sets, sorted sets, streams) | strings only |
| Persistence | optional (RDB/AOF) | none |
| Clustering | Redis Cluster / Sentinel | client-side sharding |
| Threading | single-threaded core (fast enough) | multi-threaded |

## Opinions worth having

**Cache-aside plus a TTL plus jitter covers about 90 percent of cases.** Start there and only add machinery when a measurement asks for it.

**Invalidate by deleting, never by updating.** The delete is order-safe; the update is a race waiting to happen.

**Every key gets a TTL. No exceptions.** It's the backstop for every invalidation bug you haven't found yet.

**Measure your hit rate.** If a read-heavy service is below roughly 80 percent, revisit your key design or your TTLs.

**The cache is a performance layer, not a correctness layer.** With the cache down, the system should still work, just slower.

*Pause here: what's the test for that last rule?*

Turn Redis off in staging and run your test suite and a small load test. If anything returns wrong data or errors instead of just getting slower, something is depending on the cache for correctness.

## Practice rep (60 minutes, pass/fail) — Session 20 [INTERVIEW-CRITICAL]

**Reproduce a stampede, then kill it three ways.** Set up a local Redis and a FastAPI endpoint backed by a slow "database" function that sleeps for 500 milliseconds, using cache-aside with a 10 second TTL.

1. Fifteen minutes. Load it with 100 concurrent clients. At a TTL expiry boundary, capture the stampede: count the concurrent database calls in that window, which should spike toward 100, and capture the p99 cliff.
2. Thirty minutes. Fix it three separate ways, re-measuring the database call count each time.
   a. **Lock or single-flight:** the first miss takes a Redis `SET NX` lock and rebuilds; the others serve stale or wait.
   b. **TTL jitter:** use `ttl = 10 + random(0,3)` across keys. Show that it helps when many keys expire together, but NOT in the single hot key case. Measure it and say so.
   c. **Refresh-ahead:** a background task refreshes the key at the TTL minus 2 seconds, so expiry never happens on the request path.
3. Fifteen minutes. Write the decision note: which fix you'd ship for one hot key, for thousands of keys expiring together, and for a cache that must never serve stale data.

**Pass:** the stampede is captured with numbers, meaning concurrent database calls before and after; all three fixes measurably cap database calls, with the lock at about one call per expiry and refresh-ahead at zero on the request path; and the decision note matches each fix's properties.

**Fail:** jitter presented as a hot key fix, or "it feels faster" without the database call counts.
