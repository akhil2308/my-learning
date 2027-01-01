# Capacity Estimation & Back-of-Envelope Math

*The number one system-design interview skill, and a genuinely useful engineering habit.*

## In plain words

Capacity estimation is sizing a system in about two minutes, with round numbers, before you build it. You guess how many users you'll have and what they do, turn that into requests per second, bytes stored and bytes moved, and compare the result to what one machine can handle. The goal is never precision. It's catching mistakes that are off by a factor of ten or more, like "that's 50 terabytes a day, one Postgres won't do," and justifying your architecture with arithmetic instead of vibes.

## Why it matters: the problem

Imagine you propose "a FastAPI service in front of one Postgres" for a new feature. Two weeks after launch it's falling over. When someone finally does the math, the feature gets 40,000 read requests per second at peak, and a well-tuned Postgres node does maybe 5,000 to 20,000 simple queries per second. Nobody did the two-minute estimate that would have said "cache and replicas" on day one.

Or a smaller, sneakier version. Imagine it's 2 a.m. and your API starts throwing "too many connections" errors right after a routine autoscaling event. Your pods scaled from 5 to 10, each with a connection pool of 20. That's 200 connections, against a Postgres default `max_connections` of 100. No code changed; a multiplication nobody did just came due.

This shows up everywhere in practice: system design interviews, design docs, deciding whether you need Redis at all, sizing a Kubernetes deployment, choosing a connection pool, and budgeting a GPU fleet for an LLM-backed agent product.

## How it works

The method has five steps and takes about two minutes. We'll walk one example through it, a Twitter-like service, and then reuse the method for everything else.

**State the assumptions first.** 200 million daily active users, or DAU. Each posts twice a day. The read-to-write ratio is 100 to 1. A post is about 300 bytes of metadata, 10 percent of posts carry a 200-kilobyte image, and we keep everything for five years.

**Step one: users to actions.** Multiply DAU by actions per user per day. 200 million times 2 is 400 million posts a day.

**Step two: queries per second.** Divide by the seconds in a day, rounded to 100,000, then multiply by a peak factor, and split reads from writes. 400 million divided by 100,000 is 4,000 writes per second on average, and with a peak factor of 3, about 12,000 at peak. Reads are 100 times writes: 400,000 per second on average, about 1.2 million at peak. Always state the read-to-write ratio: about 100 to 1 for feeds, 3 to 1 for chat.

**Step three: storage.** Items per day times bytes per item times retention, keeping media separate from metadata, because media dominates everything. Metadata: 400 million times 300 bytes is 120 gigabytes a day, about 44 terabytes a year, about 220 terabytes over five years. Images: 40 million a day times 200 kilobytes is 8 terabytes a day, about 15 petabytes over five years. **Blobs outweigh metadata by about 60 to 1.**

**Step four: bandwidth.** Queries per second times payload size. 400,000 reads per second times about a kilobyte is about 400 megabytes per second for metadata alone. Images push it to several gigabytes per second, so a content delivery network, or CDN, is mandatory.

**Step five: sanity-check against the anchors and conclude.** The numbers force the architecture. Reads need aggressive caching, because 1.2 million per second is a Redis-fleet and CDN problem, not a database problem. 220 terabytes of metadata means sharded storage; see `../database_scaling.md`. Images go to S3 plus a CDN from day one; see `../data/cdn_and_edge.md`. And 12,000 writes per second at peak is fine for a partitioned write path, like Kafka ingest into a sharded database.

Here's the same calculation as a compact block, the way you'd write it on a whiteboard.

```
Writes:  200M × 2 = 400M posts/day ≈ 4k WPS avg → ~12k WPS peak
Reads:   100× writes ≈ 400k RPS avg → ~1.2M RPS peak

Storage (metadata): 400M × 300B ≈ 120 GB/day ≈ 44 TB/yr → ~220 TB / 5yr
Storage (images):   40M × 200KB ≈ 8 TB/day  → ~15 PB / 5yr   ← blobs dominate 60:1

Bandwidth (read, metadata only): 400k RPS × ~1KB ≈ 400 MB/s; images push it to multi-GB/s → CDN mandatory
```

The first two lines are steps one and two; WPS and RPS mean writes and reads per second. The storage lines are step three, with the arrow marking that blobs dominate. The last line is step four.

Three habits make this work. State assumptions out loud. Round aggressively, to one significant figure. And keep units visible, because unit errors are the classic failure.

*Pause here: why divide by 100,000 when a day has 86,400 seconds?*

Because the 15 percent error doesn't matter at this level of precision, and dividing by a power of ten is something you can do in your head while talking. If you need to tighten it, note that the true average is about 15 percent higher.

## The mental model

Think of capacity estimation as **planning a restaurant before you open it**.

- Daily active users are the number of guests you expect each day. Actions per user is how many dishes each orders.
- Queries per second is orders per minute at the kitchen pass, and the peak factor is the dinner rush. You staff for the rush, not the daily average.
- The read-to-write ratio is like how many people look at the menu versus actually cook. Menus are cheap to copy, which is caching.
- Storage is your pantry and freezer. Metadata is the spice rack; images are whole sides of beef. You plan the freezer around the beef.
- Bandwidth is the width of the kitchen door. If dishes can't get out fast enough, you open a second counter outside, which is the CDN.
- The throughput anchors are what one chef or one stove can do per hour. You divide the rush by that to get how many stoves you need.
- Running at two-thirds utilization is not booking every table every night, so a surprise party doesn't collapse the service.

**Where the analogy breaks:** in a kitchen, twice the guests roughly means twice the work. In computers, latency jumps by factors of a thousand between levels, from memory to disk to network to another continent. Those jumps, not linear scaling, drive most architecture decisions.

## The types, from simple to deep

### 1. Conversion shortcuts

These are the mental-math tricks you use every time. Here they are as a block to memorize.

```
1 day ≈ 100,000 s  (86,400 — round to 10⁵ for mental math)
1M requests/day ≈ 12 RPS average
peak ≈ 2–5× average   (consumer traffic; pick 3× if unsure and say so)
2³⁰ ≈ 10⁹ (GB), 2⁴⁰ ≈ 10¹² (TB)
```

A day is about 100,000 seconds. A million requests a day is about 12 requests per second on average. Consumer traffic peaks at two to five times the average; if you're unsure, pick three and say so. And two to the thirtieth is about a billion, a gigabyte; two to the fortieth is about a trillion, a terabyte.

### 2. The latency ladder

The latency ladder tells you how long basic operations take, and it's the source of nearly every caching and locality argument. Here are approximate 2020s numbers.

```
L1 cache                          ~1 ns
Main memory reference           ~100 ns
Read 1MB from RAM               ~10 µs
NVMe SSD random read          ~20–100 µs
Read 1MB from SSD              ~200 µs–1 ms
Same-AZ network round trip     ~0.5 ms
Cross-AZ round trip             ~1–2 ms
Cross-region (same continent) ~20–80 ms
Cross-continent (IN↔US-East) ~180–250 ms
HDD seek                        ~10 ms
```

From the top: a CPU's L1 cache answers in about a nanosecond, and main memory in about 100 nanoseconds. Reading a megabyte from RAM takes about 10 microseconds. A random read from an NVMe SSD takes 20 to 100 microseconds, and reading a megabyte from an SSD takes between 200 microseconds and a millisecond. A round trip inside one availability zone, or AZ, is about half a millisecond; across zones, one to two milliseconds. Crossing regions on one continent is 20 to 80 milliseconds, and India to US-East is 180 to 250 milliseconds. A spinning hard disk seek is about 10 milliseconds.

**The ratios are the lesson.** A memory reference is a few hundred to a thousand times faster than a random SSD read. A random SSD read is in turn roughly a hundred to a thousand times faster than a cross-region round trip, depending on whether you compare a single random read or a full megabyte. So **a cache hit in memory replaces a cross-region call at about a millionth of the latency**. Every caching, CDN and locality argument is this ladder.

### 3. Throughput anchors

These are what one node of a common component can roughly do. They are order-of-magnitude numbers and depend heavily on tuning.

```
Postgres (tuned, simple queries)      ~5k–20k QPS per beefy node
Redis                                  ~100k+ ops/s per node
Kafka                                  ~100s of MB/s per broker
Single app pod (FastAPI, light I/O)    ~1k–5k RPS
NVMe disk                              ~1–3 GB/s sequential, ~100k+ IOPS
```

A beefy, tuned Postgres node handles roughly 5,000 to 20,000 simple queries per second. Redis does over 100,000 operations per second per node. A Kafka broker moves hundreds of megabytes per second. A single FastAPI pod with light I/O serves roughly 1,000 to 5,000 requests per second. An NVMe disk does one to three gigabytes per second sequentially and over 100,000 I/O operations per second, or IOPS.

### 4. Sizing compute and connections with Little's Law

Little's Law says the number of requests in flight equals throughput times latency. Here it is as the formula to remember.

```
concurrency = throughput × latency          (see ../requests/queueing_theory.md)
```

So if you target 5,000 requests per second at 100 milliseconds average latency, you have 500 requests in flight at any moment. If one async pod comfortably handles about 100 in flight, that's about 5 pods at 100 percent, so **run 8 to 10**. That gives you 60 to 70 percent utilization, because queueing delay shoots up like a hockey stick as you approach full utilization.

*Pause here: you now have 10 pods. Each has a database connection pool of 20. What did you just break?*

Postgres. Ten times twenty is 200 connections, and Postgres's default `max_connections` is 100. You need PgBouncer or smaller pools. *This multiplication is the number one real-world capacity bug*; see `../requests/connection_management.md`.

### 5. Memory and cache sizing

The standard move is "cache the hot 20 percent." With 500 million items at a kilobyte each, the total is 500 gigabytes, so the hot set is about 100 gigabytes. That's a few Redis nodes, or one big one. Always compare the working-set size to available RAM before assuming "we'll cache it."

### 6. Worked example: a GPU fleet for LLM serving

The same method sizes GPU fleets, with tokens instead of bytes. Two terms first. Time to first token, or TTFT, is how long until the first word of the answer appears; it's driven by prefill, the phase where the model reads the whole input. Time per output token, or TPOT, is how fast the following words stream; it's driven by decode, the phase that generates output one token at a time.

**Assume:** an internal agent product with 2 million requests a day, an average of 2,000 input tokens and 300 output tokens per request, and a peak factor of 3. The service-level objectives, or SLOs, are TTFT under 2 seconds and TPOT under 50 milliseconds. Our anchor, which is order-of-magnitude and tuning-dependent like the others: one 8-GPU H100 node serving a 70-billion-parameter-class model with continuous batching does roughly 10,000 output tokens per second within the TPOT SLO, and roughly 30,000 prefill tokens per second; see `../../ai/inference/serving_throughput.md`.

Here's the calculation.

```
Requests: 2M/day ≈ 20 RPS avg → ~60 RPS peak
Decode:   60 × 300  =  18k output tok/s → 18k/10k ≈ 2 nodes at 100%
Prefill:  60 × 2000 = 120k input tok/s  → 120k/30k ≈ 4 nodes at 100%  ← binding (input:output ≈ 6.7:1)
```

Two million a day is about 20 requests per second, about 60 at peak. Decode needs 60 times 300, or 18,000 output tokens per second, which is about 2 nodes at full utilization. Prefill needs 60 times 2,000, or 120,000 input tokens per second, which is about 4 nodes. Prefill is the binding constraint, because input outweighs output by about 6.7 to 1.

**The conclusions the math forces:** agent workloads are usually **prefill-bound**, with long transcripts and short answers, so size on prefill, not decode. That's 4 nodes at 100 percent; with the two-thirds utilization headroom from earlier, **launch on about 6 nodes**.

From there, the real lever is prefix caching, not more GPUs; see the PagedAttention and RadixAttention sections of `../../ai/inference/serving_throughput.md`. Agent transcripts reshare earlier turns, so a realistic 70 percent prefix-hit rate cuts *effective* prefill to about 36,000 tokens per second. At that point decode, at 18,000 tokens per second or about 2 nodes, becomes binding instead, and the fleet should shrink toward 3. Budget the uncached number, and expect to scale down once you've measured the cache hit rate in production rather than assumed it.

Finally, know which SLO binds. TTFT is a prefill and queueing number. TPOT is a decode and batch-size number. Growing batches for throughput trades away TPOT; the useful measure is goodput, meaning throughput that still meets the SLO, as `../../ai/inference/serving_throughput.md` explains.

*Pause here: if you sized this fleet on decode alone, how wrong would you be?*

You'd provision about 2 nodes when you need about 4 at full load, and about 6 with headroom. TTFT would blow through its 2-second SLO at peak, because prefill would queue up.

## Cheat card

- A million requests a day is about 12 per second; a day is about 100,000 seconds; peak is about three times average.
- RAM is far faster than SSD, which is far faster than the network, which is far faster than cross-region, with jumps of roughly a thousand.
- Blobs dominate storage. Use a CDN for bytes, a cache for reads, and sharding for writes.
- Concurrency is requests per second times latency, and you run at about two-thirds utilization.
- Always check pods times pool size against the database's `max_connections`.
- Say your assumptions, compute, compare to the anchors, and conclude with an architecture.

## Practice rep (60 min, pass/fail) — Session 22 [INTERVIEW-CRITICAL]

**Three timed estimates, five minutes each, out loud, recorded.** Use the five-step method, with no calculator beyond rough powers of ten.

1. **Instagram-scale photo upload:** 500 million DAU, 10 percent post one photo a day, 2 megabytes on average. Work out uploads per second, storage per year, and bandwidth at peak, using a peak factor of 5.
2. **Your rate limiter (session 23):** a 50,000 requests-per-second API with a token bucket per key in Redis. Work out Redis operations per second, memory for 10 million active keys at about 100 bytes per bucket, and the shard count at 100,000 operations per second per instance.
3. **WhatsApp-scale message fan-out:** 2 billion messages a day. Work out messages per second on average and at peak, the connection-server count at 500,000 idle connections per box, and the delivery-receipt amplification, at three times.

Then spend 10 minutes checking each against the anchors in this doc, such as requests per second per server and the storage ladder, and mark where you were more than ten times off.

**Pass:** all three are completed inside five minutes each, with assumptions stated *before* any arithmetic. Final numbers are within ten times of the reference: uploads about 600 per second on average; photos about 100 terabytes a day, which is about 35 petabytes a year; the limiter about 1 gigabyte, with one shard plus headroom making two; and messages about 23,000 per second on average. Each estimate ends with an architectural conclusion, like "fits N boxes", not a bare number.
**Fail:** any estimate that starts computing before stating assumptions, or a result presented without the so-what conclusion.

## Related

- `../requests/queueing_theory.md` (why the headroom)
- `../database_scaling.md`
- `../data/cdn_and_edge.md`
- `../System Design Challenge Simulator.md` (practise these numbers there)
