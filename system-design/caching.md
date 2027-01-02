# Caching Strategies

## In one breath

A cache keeps a copy of something close by, so you do not have to fetch it from far away every time. It makes systems much faster and takes a lot of weight off the database. The price is that the copy can be old. Most caching work is deciding how old is acceptable and what happens when the copy is missing.

## The problem it solves

Your agent platform loads the same agent configuration on every request. It changes perhaps once a week, and you read it thousands of times a minute. Each read goes to Postgres, and the database spends most of its effort answering the same question again.

So you put Redis in front, and everything is calm. Then one afternoon a very popular configuration expires from the cache. Two thousand requests arrive in the same second, all find nothing, and all run to Postgres together. The database stalls, requests pile up, and the thing meant to protect the database has just knocked it over.

You meet caching everywhere: in the browser, at servers near the user, inside your application, in Redis, and inside the database itself. In design interviews it is usually the first answer to "reads are too slow," and the follow up questions are about everything that can go wrong.

## Building the picture

Start with no cache. Every request for user forty two reads Postgres. It is always correct, and always costs a database round trip.

Add the most common pattern, called cache aside. The application looks in Redis first. If the user is there, that is a hit, and the database is never touched. If not, that is a miss. The application reads Postgres, puts a copy in Redis with an expiry time, and returns it. The expiry is called time to live.

Now the user changes their name. The application writes the new name to Postgres, and then deletes the cached copy. The next read misses and loads the fresh row.

Why delete it, and not write the new value into the cache? Because two updates can reach the database in one order and reach the cache in the other, leaving the older name sitting there. Deleting does not care about order. Deleting twice is the same as deleting once.

Is it now safe? Not quite. Picture a reader who misses, reads the old name from Postgres, and then pauses. Meanwhile a writer updates the database and deletes the key. The reader wakes up and stores the old name. The cache is now wrong until it expires. This is why you keep an expiry even when you delete on write. It is the safety net that limits how long any mistake can live.

Next problem: the crowd. A popular key expires, and every request misses at once. This is called a stampede. The fix is to let only one request rebuild the value while the others wait briefly, or keep serving the slightly old copy. This is called single flight.

Another problem: many keys that were loaded together also expire together. Add a little randomness to each expiry so they spread out. This is called jitter. Note what jitter does not do. It cannot help when one single key is the popular one.

And one more: what if Redis goes down? Every request now reaches Postgres, which has grown used to seeing a small fraction of them. A cache should be a speed layer, not something correctness depends on, but you must still check that the database can survive losing it, or shed load until the cache returns.

## The mental model

Picture a tea stall near a railway station.

The wholesale market across town is the database. It has everything, and going there takes an hour. The small shelf at the stall is the cache. Reaching for milk on the shelf is a hit. Sending the boy to market is a miss. The "use before evening" rule is the expiry. A full shelf means something must go to make room, which is eviction. When the supplier changes the recipe of the tea powder, the owner throws out the old packet and does not try to fix it. And when the milk runs out just as a train arrives, and everyone sends their own boy to market at once, that is a stampede. A sensible owner sends one.

The picture breaks here. The owner can smell bad milk. A cache cannot tell that its copy is stale, and will serve it confidently.

The takeaway line is this. A cache is a copy that is allowed to be wrong for a while, so decide how long.

## The types, going deeper

### Where caches live

A request passes several caches before it reaches a table, and it helps to name them from the user inwards. The browser keeps files on the user's own device. A content delivery network keeps copies at servers near the user. An API gateway or reverse proxy can store whole responses. Your application can hold values in its own memory. Then comes a shared cache such as Redis or Memcached. Finally the database keeps recently used pages in memory, which Postgres calls shared buffers.

The closer to the user a cache sits, the faster it is and the harder it is to clear. You can delete a Redis key this instant. You cannot reach into a million browsers. So long browser lifetimes suit files whose names change whenever their content changes.

A cache inside the application is the fastest shared option you control, but each copy of the service has its own. Ten pods can hold ten different versions of the same value. Use it for things where a few seconds of disagreement is harmless.

Most design questions are about the shared cache in the middle, and the rest of this section is about that one.

**How it fails.** Two layers each add their own delay, so a value you expected to be five minutes old is an hour old. Write down the lifetime at every layer.

### Cache aside

The application checks the cache, and on a miss loads and stores. Writes go to the database and then delete the key.

```python
def get_user(user_id):
    raw = redis.get(f"user:{user_id}")
    if raw is None:
        user = db.query(User, user_id)
        redis.setex(f"user:{user_id}", 3600, serialize(user))
        return user
    return deserialize(raw)

def update_user(user_id, data):
    db.update(User, user_id, data)
    redis.delete(f"user:{user_id}")
```

**When to pick it.** This is the default.

**What it costs.** The first read after a write is slow, and there is a short window of stale data.

**How it fails.** The delete is lost because the process dies after the database write. The expiry is what saves you.

### Read through

Like cache aside, but the cache layer itself fetches from the database on a miss. **When to pick it:** you want the loading logic in one place. **What it costs:** a library or service that supports it. **How it fails:** that layer becomes something every read depends on.

### Write through

Each write goes to the cache, which writes the database before confirming. **When to pick it:** data read soon after writing. **What it costs:** slower writes, and you fill memory with things nobody may read. **How it fails:** if the two writes are not both applied, they disagree.

### Write behind

Writes go to the cache and are saved to the database later, in batches. **When to pick it:** counters, views, likes, where losing a few is acceptable. **What it costs:** you need a reliable flusher. **How it fails:** the cache dies before flushing and the data is gone.

### Eviction and expiry

When memory fills, something must leave. Least recently used is the sensible default. Least frequently used suits a stable set of favourites. In Redis you set a memory limit and an eviction policy. One trap: some policies only evict keys that have an expiry, so keys written without one can fill memory until Redis refuses new writes.

### Stampede protection

There are three tools. A lock lets one request rebuild while others wait or use the old copy. Refresh ahead renews the key in the background before it expires. Early probabilistic refresh has each request, with a small chance that rises near expiry, rebuild early.

```python
if redis.set(f"lock:{key}", token, nx=True, ex=5):
    rebuild_and_store(key)
```

The first line only succeeds for one caller. The lock has its own expiry, so a crashed caller cannot hold it forever.

**How it fails.** The rebuild takes longer than the lock, so a second caller starts.

### Penetration

Requests for things that do not exist always miss, so they always reach the database. Someone can do this on purpose with random identifiers. Cache the "not found" answer for a short time, or keep a Bloom filter, a compact structure that can say "definitely not present."

**What it costs.** Memory, and a newly created item may look missing until the short entry expires.

### Hot keys

One key, such as a celebrity profile, can overload the single cache server that owns it. Keep several copies under slightly different names and read a random one, or hold it in the application's own memory for a few seconds.

**What it costs.** Updates must now reach every copy.

### Keeping it fresh at scale

Beyond expiry, you can react to database changes. A tool such as Debezium reads the database's change log, and a consumer deletes the affected keys. This catches writes made by any code path. Versioned keys are another trick: put a version number in the key name, and bump it to abandon the old entry.

### Redis or Memcached

Redis offers rich data structures, optional persistence and clustering, and runs commands on one main thread. Memcached is simpler, uses several threads, and stores plain values. Choose Redis unless you have a reason not to, mostly because the same server can also do rate limiting, locks and queues.

### Measuring whether it works

The first number is the hit rate, the share of reads answered by the cache. A common rule of thumb is that a read heavy service below about eighty percent deserves a second look. Also watch evictions, memory use, and how long a miss takes.

A high hit rate can still hide trouble. Ninety nine percent sounds excellent, but if the one percent that misses is the expensive report, users still wait. And moving from ninety nine to ninety eight percent doubles the traffic reaching the database.

**When to pick these.** From the first day, before any tuning.

**What it costs.** A few counters and a dashboard.

**How it fails.** Measuring one average across all keys, so a badly designed group of keys disappears inside a healthy total.

### What not to cache

Do not cache something that changes more often than it is read. Do not cache results that differ for every request, because nobody will ever ask twice. Be careful with anything personal: if the key forgets to include the user or the tenant, one customer can be shown another's data. That mistake is far worse than a slow page.

For language model products there is a tempting version of this, where you reuse an earlier answer for a question that merely looks similar. Treat it with care. Two questions can read alike and need different answers, and the answer may depend on who is asking. Keep the tenant in the key, and test what counts as similar before trusting it.

## In the real world

Facebook published a paper on how they ran Memcached at very large scale. They used cache aside, deleted on write for the reason above, and had a process that reads the database's committed changes and broadcasts the deletes. They added a mechanism called leases, a token given to one client on a miss, which deals with both stale writes and stampedes. For keys prone to stampedes, the peak database query rate fell from about seventeen thousand a second to about thirteen hundred. They also kept a small spare pool of servers to take over when cache machines failed.

## Questions to sit with

One. A user updates their profile and still sees the old one. The code deletes the key after writing. Give two explanations.

Answer: A concurrent reader stored the old value after the delete, or the read that filled the cache came from a lagging replica. Read from the primary when filling after a write, and keep a short expiry. A failed delete is a third cause.

Two. At midnight every day the database spikes. The cache is warm all day.

Answer: Many keys were probably written together with the same lifetime, or a nightly job flushes them. Add jitter to expiries and stop bulk flushing. If it is one key, use single flight instead.

Three. Your hit rate is forty percent. What do you check?

Answer: Whether users ask for the same things at all, whether keys include something that makes each one unique, whether expiry is too short, and whether memory is so small that items are evicted before reuse.

Four. A teammate caches account balances for five minutes.

Answer: Ask what happens when someone spends during those five minutes. Decisions about money must read the source of truth. Caching a balance for display can be fine if the screen says so and the spend path never trusts it.

Five. Redis restarts and the site falls over, although Redis is "only a cache."

Answer: The database can no longer take the full read load. Warm the cache gradually, limit concurrent rebuilds, shed less important requests, and size the database with this case in mind.

Six. Someone requests millions of user identifiers that do not exist.

Answer: That is penetration. Cache the misses briefly, validate identifier format early, rate limit the caller, and consider a Bloom filter.

## Practice

**Task one, sixty minutes, make a stampede.** Build a FastAPI endpoint with a fake database call that sleeps half a second, cached for ten seconds. Send one hundred concurrent requests across an expiry and count the database calls. **Pass:** you record the number, predicted first, and the latency spike. **Fail:** you say "it felt slow."

**Task two, thirty minutes, fix it three ways.** Add a lock, then jitter, then refresh ahead, measuring database calls each time. **Pass:** the lock gives about one call per expiry, refresh ahead gives none on the request path, and you show jitter does not help a single key. **Fail:** you present jitter as a hot key fix.

**Task three, fifteen minutes, write the decision.** Say which fix you would ship for one very popular key, for thousands of keys expiring together, and for data that must never be stale. **Pass:** the third answer is allowed to be "do not cache it." **Fail:** one answer for all three.

## Related docs

- [Redis internals](../db/redis_internals.md)
- [CDN and edge](data/cdn_and_edge.md)
- [Consistent hashing](data/consistent_hashing.md)
- [Consistency models](data/consistency_models.md)

## Sources

- [Scaling Memcache at Facebook](https://pdos.csail.mit.edu/6.824/papers/memcache-fb.pdf)
