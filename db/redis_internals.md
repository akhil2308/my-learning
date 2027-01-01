# Redis Internals

**Level 10 · The Vault · Session 15 · [INTERVIEW-CRITICAL]**
*Pairs with `../system-design/caching.md` (strategies) — this is the engine underneath.*

*It's fast because it does one thing at a time. That same fact is every way it breaks.*

## In plain words

Redis keeps all its data in memory and runs every command, one after another, on a single thread. Because nothing ever runs at the same time as anything else, it never needs locks, and every command is automatically all-or-nothing. That's a big part of why it's so fast. But it also means that if one command is slow, every other client waits behind it. Most of what you need to know about Redis in production follows from that one fact, plus two more questions: what happens when memory fills up, and what happens when the server crashes.

## Why it matters: the problem

Your LangGraph platform uses Redis for three things: caching LLM responses, storing user sessions, and rate limiting API keys. One afternoon, someone debugging a cache issue runs `KEYS *` from a shell against production, which holds 20 million keys. For the next few seconds, every request to your API that touches Redis hangs. Health checks time out, Kubernetes starts restarting pods, and the dashboard shows a latency wall at exactly that second.

A month later, a different failure. The cache fills up. The instance was set to evict only keys that have an expiry, but the session keys were written without one, and memory is full of them. Redis starts rejecting writes with `OOM command not allowed`, and checkout breaks because it can't write a session. That's the "our cache took down checkout" incident.

Both incidents come from the engine, not from your code being wrong. **Knowing how Redis executes, persists and evicts** is how you set it up so neither happens, and it's how you answer the "why is Redis fast, and when wouldn't you use it?" interview question with real depth.

## How it works

Let's follow a `GET`, then a poisoned command, then a crash, through the engine.

**Step one, an ordinary `GET user:42`.** Redis runs an event loop over epoll, the Linux mechanism that tells a program which of its many sockets have data ready, the [same shape you've seen before](../fundamentals/os/fds_sockets_epoll.md). epoll reports that a client's socket is readable. Redis parses the command, does one hash-table lookup in RAM, buffers the reply, and moves on to the next client. Microseconds. There's no lock acquisition anywhere, because there's only one thread executing commands. That's why `INCR`, `SETNX` and `LPUSH` are atomic for free, and why Redis-based rate limiters and locks work at all, as in [rate limiting](../system-design/requests/rate_limiting.md). Since version 6.0 Redis can use extra I/O threads to read and write sockets, but command execution stays on one thread.

Where does the speed come from? RAM, plus data-structure commands that cost constant or logarithmic time, not magic. A single instance does roughly a hundred thousand or more operations a second, and with pipelining, millions. **Anything that costs time proportional to the size of the data is a production question, not a command.**

**Step two, someone runs `KEYS *` on 20 million keys.** Or `SMEMBERS` on a giant set, `DEL` on a 5-gigabyte hash, or an unbounded `LRANGE`. Each of these is linear in the size of the data, and it runs on the only execution thread. Every other client, including your health checks, queues behind it for the full duration. The replacements are cursor-based iteration with `SCAN` and `SSCAN`, bounded ranges, and `UNLINK`, which frees memory on a background thread. **`SLOWLOG GET` is the first command of any Redis incident.**

*Pause here: if `KEYS` is that dangerous, why doesn't `SCAN` have the same problem? It visits every key too.*

Because `SCAN` does a small slice of the work per call and hands you a cursor to continue. Between calls, other clients get their turn. The total work is the same; it just never holds the only thread for long.

**Step three, big keys, the chronic version.** One 2-gigabyte hash means every operation touching it is slow, replication chokes on it, and eviction can't do anything useful with it. `redis-cli --bigkeys` finds them. The fix is in design, for example sharding the hash into `user:42:h1` through `user:42:hN`, not in tuning.

**Step four, persistence through RDB snapshots.** `BGSAVE` forks the process, using the copy-on-write mechanics you [measured in session 4](../fundamentals/os/processes_threads_scheduling.md). The child process writes out a frozen view of memory while the parent keeps serving. But every write the parent makes dirties a memory page, which then has to be copied. Under heavy writes, memory use climbs towards double. On a 60-gigabyte instance, the fork itself can stall the event loop for tens to hundreds of milliseconds while the kernel copies page tables. And a crash between snapshots loses everything since the last one.

**Step five, persistence through the AOF.** The Append-Only File, or AOF, appends every write command to a log. With `appendfsync everysec`, you lose at most about one second of writes. The file grows until an **AOF rewrite**, which is also a fork, compacts it. The real durability posture is RDB plus AOF on, at `everysec`, and you still don't call it a system of record. A cache that persists is not a database with write-ahead-log discipline; [contrast it with Postgres deliberately](postgres_internals_4_replication.md).

**Step six, memory fills up.** Say you set `maxmemory 8gb` with the `allkeys-lru` policy. When Redis crosses the line, it samples about five keys, evicts the least recently used of them, and repeats until it's back under. That's approximate Least Recently Used, or LRU, rather than exact. We'll look at the policies in detail below. Watch the rate of `evicted_keys` and your **hit ratio**. An eviction storm quietly turns your cache into a miss machine and shifts the full load onto Postgres, which is [stampede country](../system-design/caching.md).

**Step seven, replication and failover.** Redis has asynchronous replicas, and Sentinel or Redis Cluster can promote one if the primary dies. On failover, writes that the old primary acknowledged but hadn't yet replicated are lost, by design. That's exactly why a naive `SETNX` distributed lock isn't safe across failover, and why fencing tokens come back in, as in [consensus and coordination](../system-design/data/consensus_and_coordination.md).

## The mental model

Think of a famous street-food stall with one cook and a very fast griddle. Everything is within arm's reach; there's no walk to a store room. Orders come in from a long queue, and the cook does them strictly one at a time. Because there's only one cook, nobody ever bumps into anyone, and two orders can never get mixed up. That's why the stall is so fast and so reliable.

Now someone orders "one of everything on the menu, individually wrapped." The cook dutifully makes it, and the entire queue stands still for ten minutes. That's `KEYS *`. The polite version is the customer who says "start my big order, and do a few items between other people's orders." That's `SCAN`.

The counter has limited space. When it's full, the cook has to throw something away to make room. Which thing depends on the house rule: the oldest untouched item, the least popular item, or only items with a "sell by" sticker. If the rule says "only stickered items" and nothing has a sticker, the cook just refuses new orders. That's the eviction policy, and the `volatile-lru` trap.

At closing time, the owner photographs the counter so they can restock it tomorrow. That's the RDB snapshot. A more careful owner also keeps a receipt roll of every order, so they can replay the day. That's the AOF.

Here's the mapping in one breath: the cook is the single execution thread, the queue is the event loop, the counter is RAM, the house rule is the eviction policy, the photograph is RDB, and the receipt roll is AOF.

Where the analogy breaks: a real cook gets slower with fatigue; Redis doesn't. And taking the photograph in Redis means cloning the cook for a while, which briefly needs up to twice the counter space. That's the fork and its copy-on-write memory spike.

The diagram shows ten thousand clients sending `GET user:42`, `INCR counter` and the dangerous `KEYS *` into one event loop with a single execution thread, where commands run atomically and serially. The loop operates on in-memory data structures: strings, hashes, lists, sets, sorted sets backed by skiplists, streams, and HyperLogLog. When `maxmemory` is hit, the eviction policy kicks in with sampled LRU or LFU. A `fork()` creates a background child for RDB snapshots and AOF rewrites, with copy-on-write pages causing a memory spike. And the `KEYS *` client is shown blocking everyone behind it.

```mermaid
flowchart LR
    subgraph clients ["10k clients"]
        C1["GET user:42"] & C2["INCR counter"] & C3["KEYS * 💀"]
    end
    clients --> EL["event loop (epoll)\nONE execution thread\ncommands run atomically,\nserially"]
    EL --> DS["RAM data structures:\nstrings, hashes, lists,\nsets, zsets (skiplist),\nstreams, HLL"]
    EL -- "maxmemory hit" --> EV["eviction policy\n(LRU/LFU sampling)"]
    EL -- "fork()" --> BG["background child:\nRDB snapshot / AOF rewrite\n(CoW pages = memory spike)"]
    C3 -. "O(N) scan blocks\nEVERYONE behind it" .- EL
```

## The types, from simple to deep

### Persistence options

Persistence is a dial, not a switch. **No persistence** is fine for a pure cache that can be rebuilt. **RDB** snapshots, created with a fork and copy-on-write, give fast restarts but lose minutes of data on a crash. **AOF**, the command log, at `everysec` loses at most about a second, at the cost of bigger files and periodic rewrite forks. **Both together** is the production posture for anything you'd rather not lose. And because every fork of a big instance means a copy-on-write memory spike and a possible latency stall, **sizing must leave headroom**: in the worst case, close to double the memory, so plan for something like half the box free on a write-heavy instance.

### Eviction policies

Eviction is a policy you choose, not overflow protection you get for free. The default, `noeviction`, never evicts and instead makes writes fail when memory is full, which turns a full cache into a write-erroring outage. The `allkeys-lru` policy evicts the least recently used key from all keys. `allkeys-lfu`, added in version 4.0, evicts the Least Frequently Used, which holds up better when a one-off scan floods the cache with keys that are touched once. The `volatile-*` family, such as `volatile-lru` and `volatile-ttl`, only considers keys that have an expiry set.

That last detail is the trap. If nothing has a time-to-live, a `volatile-*` policy has nothing it's allowed to evict, so it behaves like `noeviction`, and writes start failing with `OOM command not allowed`. All of these are approximate: Redis samples a handful of keys each time, five by default, rather than tracking a perfect ordering.

### Cache versus store

The cleanest way to choose all of the above is to decide which role this Redis plays. A **cache** evicts freely, uses an LFU or LRU policy across all keys, has aggressive memory limits, persists with RDB only or not at all, and is losable by definition. A **store**, for sessions, rate-limit counters or queues, never evicts, alerts at around 80 percent memory, runs AOF at `everysec`, and has replicas. **Mixing the two postures on one instance** is how "we evicted the sessions" happens.

### Pipelines and Lua

When round trips dominate, batch them. A hundred sequential `GET`s cost a hundred network round trips; one pipeline costs one. For atomic multi-step logic, like a sliding-window rate limiter, use a Lua script or `MULTI`. Just remember that a Lua script also runs on the single thread, so a slow script blocks the loop for its whole run.

### Streams versus a real broker

Redis Streams are a fine light queue, with consumer groups. But replication is asynchronous and failover can lose acknowledged writes, so messages can be lost or delivered twice in a small window. The moment you need days of replay, control over ordering across partitions, or backpressure contracts at high throughput, that's Kafka, as in [event-driven Kafka](../system-design/data/event_driven_kafka.md).

### Where the model is shifting

Mainline Redis still executes commands on one thread. I/O threads have existed since 6.0 and have improved in recent Redis and Valkey releases. Valkey is the open-source fork, and Dragonfly and KeyDB are multi-threaded alternatives. The interview-safe frame: "execution is single-threaded in mainline Redis; the ecosystem is attacking that constraint."

## Opinions worth having

Run two Redises per system, at least conceptually: a cache and a store, configured as described above. Don't let one instance try to be both.

Ban linear-time commands in code review, not in incident review. That means `KEYS`, and unbounded `LRANGE`, `SMEMBERS` or `HGETALL` on structures that can grow without limit. Put a `SCAN`-based helper in your shared library so the lazy path is the safe path.

Pipeline or use Lua when round trips dominate, and remember the script itself blocks the loop.

When Redis is the wrong tool, say the real reason: its durability posture, with asynchronous everything; single-thread latency coupling; RAM economics at scale; and no query model. The wrong-tool list is a primary datastore for data you can't lose, a queue with delivery guarantees unless you use Streams consciously or a real broker, search, large blobs, and anything needing multi-key transactions across shards.

Imagine it's 2 a.m. and Redis p99 latency jumps to 400 milliseconds for a few seconds, every hour on the hour. `SLOWLOG GET` is clean. `INFO` shows the last `BGSAVE` started at the top of the hour and the fork took 300 milliseconds: a 50-gigabyte instance snapshotting on schedule, then fighting copy-on-write while the child writes. The fix is headroom, a smaller instance, or moving snapshots to a replica.

## Interview questions

**Why is Redis fast?**
RAM, constant-time data structures, zero locking because execution is single-threaded, and epoll multiplexing over many connections. The senior close: "and that single thread is also its failure mode; one linear-time command is a global stall."

**RDB versus AOF?**
RDB is a snapshot through a fork: fast restarts, minutes of loss, and a copy-on-write memory spike. AOF is a command log: at most about a second of loss at `everysec`, bigger files, and rewrites that also fork. The production posture is both, and it's still not a system of record.

**Your Redis latency spiked to 400 milliseconds for 30 seconds. Triage it.**
First `SLOWLOG GET`: is it a linear-time command or a big key? Then `INFO` fork statistics: was there a `BGSAVE` or AOF rewrite stall from copy-on-write? Then an eviction storm, from the `evicted_keys` rate. Swap and network last. Giving an ordered list is what makes it senior.

**How does eviction actually work, and what's the default trap?**
`maxmemory` plus sampled, approximate LRU or LFU. The default `noeviction` errors on writes when memory is full, and `volatile-*` with no expiries set falls into the same trap. The cache-versus-store policy split is the answer they want.

**When would you not use Redis?**
For data you can't lose, because asynchronous replication plus failover loses acknowledged writes. For large values or blobs, rich queries, or strict queue semantics. Bonus: bring up the lock-on-failover problem and fencing tokens unprompted.

## Practice rep

Sixty minutes, pass or fail: break Redis three ways. Start it with `docker run -d -p 6379:6379 redis:7`. Seed two million keys, with `redis-cli --pipe` or a ten-line Python loop that uses pipelines. Record baseline numbers with `redis-benchmark -t get,set -q`.

1. **The blocking command.** While a client loops on `GET`s, measuring per-operation latency continuously, run `KEYS *`. Record the latency wall in milliseconds, before and during. Repeat with `SCAN` in a loop and show the wall is gone.
2. **The big key.** Build one hash with a million fields. Time `HGETALL` against iterating with `HSCAN`. Run `redis-cli --bigkeys` and capture it flagging your monster. Then `DEL` it versus `UNLINK` it, and measure the difference in loop stall.
3. **The eviction storm.** Set `maxmemory 100mb` with policy `volatile-lru`, and write keys **without expiries**. Demonstrate the write failures, `OOM command not allowed`. Switch to `allkeys-lru`, write past the limit, and watch `INFO stats | grep evicted` climb as your earlier keys vanish. Then say which posture, cache or store, each configuration represents.

**Pass:** all three breakages reproduced with numbers, meaning the latency wall in milliseconds, `HGETALL` versus `HSCAN` timing, the `DEL` versus `UNLINK` stall, the OOM error text and the `evicted_keys` delta, logged in `redis_lab.md`, each with a one-sentence "the fix in production is ___".

**Fail:** any breakage not reproduced, or a fix sentence that names a command without naming the policy behind it, such as the posture, the review rule or the sizing.

## Self-check

1. Why are `INCR`-based counters race-free in Redis with zero locking code?
2. Size it for a 32-gigabyte write-heavy instance: what memory headroom does `BGSAVE` need, and why?
3. `volatile-lru` is configured and memory is full, but writes are erroring instead of evicting. Why?
4. Why is `UNLINK` safe where `DEL` on the same key is an incident?
5. Your team wants Redis Streams instead of Kafka "to reduce ops." Give the two questions that decide it.

---

<details><summary>Answers</summary>

1. Single-threaded execution. Commands are serialized by construction, so a read-modify-write happens with nothing interleaved. The event loop is the lock.
2. The worst case approaches double, because every page can be dirtied while the child snapshots copy-on-write-shared pages. Plan real headroom, commonly around half the memory free for write-heavy workloads, or the box swaps or runs out of memory mid-`BGSAVE`. This is [session 4's copy-on-write measurement, applied](../fundamentals/os/processes_threads_scheduling.md).
3. `volatile-*` policies only evict keys with a time-to-live set. If writes never set expirations, the set of eviction candidates is empty, and Redis degrades to `noeviction` behaviour, giving `OOM command not allowed`.
4. `DEL` frees the value synchronously on the execution thread, so a multi-gigabyte structure makes everyone wait. `UNLINK` removes the key from the keyspace immediately and frees the memory on a background lazy-free thread.
5. First: can you tolerate losing or re-delivering messages within a small window, given Streams' replication and failover posture? If the answer must be no, Streams is out. Second: do you need long replay retention, control over ordering across partitions, and consumer-scaling semantics at high throughput? If yes, Kafka. For light fan-out with modest guarantees, Streams is legitimately fine.

</details>

## Related

- [Caching strategies](../system-design/caching.md)
- [Rate limiting](../system-design/requests/rate_limiting.md)
- [Consensus and coordination](../system-design/data/consensus_and_coordination.md)
- [Event-driven Kafka](../system-design/data/event_driven_kafka.md)
- [Postgres Internals 4: WAL, Replication and Pooling](postgres_internals_4_replication.md)
