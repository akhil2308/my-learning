# Canonical Design 2: News Feed + Notification System

**Level 13 · The Arena · Session 24 · [INTERVIEW-CRITICAL]**

*Both are fan-out problems, and the answer is always "hybrid, split by cardinality".*

## In plain words

A news feed is the scrolling list of recent posts from the people you follow. A notification system is the machinery that decides when to ping you, on which channel, and with what message. They look like different products, but underneath they're the same question: **one thing happened, and many people care about it, so when do you do the work of telling them?** You can do it the moment the thing happens, you can do it the moment someone asks, or you can split the difference. Learn that vocabulary once and you can use it twice in the same interview.

## Why it matters: the problem

Picture a social app with 10 million daily active users. The average person follows 200 accounts. Now one account, a cricket star, has 10 million followers, and posts during a match.

If your design copies every new post into every follower's feed at the moment of posting, that one post becomes 10 million cache writes. They take minutes to finish, the queue clogs, and everyone else's posts wait behind the celebrity's. If instead your design builds each feed only when someone opens the app, every page load has to fetch recent posts from 200 accounts, merge them and rank them. At more than a thousand page loads a second, that's hundreds of thousands of random reads a second hitting your database, and it dies. **Neither approach survives on its own**, and the numbers are what prove it.

Notifications fail in a quieter, more embarrassing way. Seven friends like your photo in two minutes, and your phone buzzes seven times. Or an email provider slows down, and because email and push share one worker pool, your one-time-password, or OTP, push messages sit stuck behind a backlog of marketing emails. The user can't log in, and it's because of a newsletter.

You'll meet this pattern well beyond social apps: activity feeds in SaaS dashboards, "your order shipped" messages, alerting systems, and even an agent platform that has to tell an approver a task is waiting. Both designs lean on infrastructure you already have docs for: Kafka as the event spine ([event_driven_kafka.md](../data/event_driven_kafka.md)), Redis lists and sorted sets for feed caches, and idempotency keys for delivery ([idempotency_retries.md](../data/idempotency_retries.md)).

## How it works

### The feed: one post, from "publish" to someone's screen

Say Meera, an ordinary user with a few hundred followers, publishes a post. The post is written to Postgres first, because Postgres is the source of truth. At the same time, an event goes onto a Kafka topic of post events. Fan-out workers consume that event. They check how many followers Meera has. She's well under the threshold, so the workers look up her follower list, which is sharded and cached, and push the new post's ID onto the front of each follower's feed list in Redis, trimming each list so it never grows beyond about 800 entries.

Now say the cricket star posts. The fan-out workers see a follower count far above the threshold and do nothing per follower. The post simply sits in Postgres and in a "recent posts by celebrities" index.

Later, Arjun opens his app and requests his feed. The service fetches Arjun's pushed list from Redis, which is just a list of post IDs. It also pulls the recent posts of the handful of celebrities Arjun follows. It merges the two, then **hydrates** the IDs, meaning it fetches the full post content for each ID in one multi-get from a post cache, falling back to the database for misses. It applies light ranking and returns one page plus a cursor for the next page. That cursor is a pair, timestamp and post ID, so the next page is a keyset query, "everything older than this", rather than an OFFSET.

### Notifications: one event, from trigger to buzz

Now Priya likes Meera's post. The likes service emits a domain event to Kafka. It doesn't know anything about phones or push tokens; turning *events* into *notifications* is the notification service's job. The event lands on a topic for social events, partitioned by the recipient's user ID.

The notification service reads it and runs it through a filter stage. Does Meera allow like-notifications on push? Is it her quiet hours? Has she already been told about this exact event? Has she hit her cap for the hour? Social events like this one then wait in a short batching window. When six more likes arrive in the next couple of minutes, the window closes and produces one notification: "Priya and 6 others liked your post." That gets rendered from a template and dropped onto the push channel's queue, where a push worker sends it through Apple's or Google's push service, records the delivery status, and attaches an idempotency key so a retry can't double-send.

An OTP takes a different road through the same building. It skips batching entirely and goes onto its own high-priority queue.

## The mental model

Think of a town's postal system.

For the **feed**, each follower has a letterbox at their door: that's their feed list in Redis. When an ordinary person writes something, the postman photocopies it and drops a copy in each follower's letterbox. That's fan-out on write, also called push. But nobody photocopies the national newspaper ten million times. Instead it's pinned to a noticeboard in the town square, and when you go to read your mail, you also glance at the few noticeboards you care about. That's fan-out on read, also called pull. Your feed is your letterbox merged with those noticeboards. Hydration is opening the envelopes: the letterbox holds slips with post IDs, and you fetch the actual content when you read.

For **notifications**, picture the post office's sorting room. A clerk checks each item against the recipient's instructions, like "no deliveries on Sundays", which are preferences and quiet hours. Another clerk throws away exact duplicates, which is dedup. Someone else stops a single address getting a hundred items a day, which is the rate cap. Seven postcards for the same person get bundled into one envelope, which is batching. Then items are loaded onto separate vans, one each for courier, ordinary post and telegram, which are the per-channel queues and workers. If the courier van breaks down, the ordinary post still goes out. Registered mail, which is your OTP, never waits in the bundling tray.

Where the analogy breaks: a real letterbox is permanent, but your feed list is disposable. If Redis loses it, you rebuild it from the posts and the follow graph, because it's derived data. And a real sorting room can afford to be slow; this one has a few seconds.

The diagram below has two parts. The top part is the feed with hybrid fan-out. A user's post goes to a Kafka topic of post events, which feeds fan-out workers. If the author is normal, with up to roughly 10,000 followers, the workers push the post ID into each follower's Redis feed list. If the author is a celebrity, they skip and just mark the post in a celebrity index. On the read side, a feed request merges the user's pushed list with recent posts pulled from celebrities they follow, then hydrates IDs into posts from cache and ranks them. The bottom part is the notification pipeline. Events like a like, a reply or an order shipping are ingested into Kafka, pass through a filter of preferences, dedup, rate caps and a batching window, get rendered from templates, and fan out to three separate workers for push, email and SMS. All three write to a delivery-status store with idempotency keys.

```mermaid
flowchart TD
    subgraph feed ["Feed: hybrid fan-out"]
        POST["user posts"] --> KAF["Kafka: post-events"]
        KAF --> FO["fan-out workers"]
        FO -- "author is normal\n(≤~10k followers)" --> PUSH["push post_id into each\nfollower's Redis feed list"]
        FO -- "author is celebrity" --> SKIP["skip — mark in\ncelebrity index"]
        READ["GET /feed"] --> MERGE["merge: my pushed list\n+ pull recent posts from\ncelebrities I follow"] --> HYD["hydrate ids → posts\n(cache) → rank"]
    end
    subgraph notif ["Notifications: pipeline"]
        EV["events (like, reply,\norder-shipped)"] --> ING["ingest → Kafka"]
        ING --> FIL["filter: prefs, dedup,\nrate caps, batching window"]
        FIL --> RT["render templates"]
        RT --> CH1["push worker (APNs/FCM)"] & CH2["email worker"] & CH3["SMS worker"]
        CH1 & CH2 & CH3 --> ST["delivery status store\n+ idempotency keys"]
    end
```

## The design, layer by layer

### Design A: news feed

**Layer 1: requirements and numbers.** You need a follow graph, posting, and a personalized feed in reverse-chronological order, or close to it. Feed loads should have a 99th-percentile latency, or p99, under 200 milliseconds. Scale: 10 million daily active users, about one post per user per day, which is about 115 posts a second on average and ten times that at peak. Each user loads the feed about ten times a day, which is about 1,200 feed loads a second. So the system is **read-heavy but write-amplified**, which is the interesting kind: few writes, but each write can turn into many.

Then make the consistency call out loud. Your own post must appear to *you* instantly; that's called read-your-writes consistency. Your followers seeing it within a few seconds is fine; that's eventual consistency. Saying this explicitly is the [consistency_models.md](../data/consistency_models.md) discipline.

**Layer 2: the core decision, push, pull or hybrid.** Walk through both pure options with numbers.

Pure fan-out on read: each feed load fetches recent posts from 200 followees, merges and ranks them. That's 200 random reads per page load, times 1,200 loads a second, and the database dies. Caching helps, but the merge itself stays hot.

Pure fan-out on write: each post inserts its ID into every follower's precomputed feed, a Redis list capped at about 800 entries. Reads become a single list fetch, which is wonderfully fast. But an account with 10 million followers turns one post into 10 million writes spread over minutes, so the feed is stale and the queue is clogged.

The **hybrid**: fan out on write for authors under a follower threshold, around 10,000, and fan out on read for the few thousand celebrity accounts above it. The read path becomes "my pushed list, plus recent posts of the celebrities I follow, merged and ranked". The work now scales with the *median* user, and celebrities only cost a small merge per reader.

*Pause here: where does a threshold like 10,000 actually come from? Is it just a number people quote?*

It comes from arithmetic. Suppose your fan-out workers can sustain about 50,000 feed-cache writes a second, and you want a post visible to followers within 30 seconds. That gives a budget of 1.5 million writes per post. But many posts fan out at the same time and share that budget, so the real threshold is the worker throughput times the visibility target, divided by the number of posts fanning out concurrently. That's why practical thresholds land far lower, somewhere from 10,000 to 100,000. Showing that shape is what the interviewer wants, not the exact number.

**Layer 3: write path mechanics.** The post lands in Postgres as the source of truth, plus a Kafka event. Fan-out workers consume, look up follower lists, which are sharded and cached, and run `LPUSH` plus `LTRIM` into each follower's feed list. Workers must be idempotent by post ID, because Kafka consumers will see redeliveries; it's [at-least-once, as always](../data/idempotency_retries.md). And the feed caches are **disposable derived data**: they can be rebuilt from the follow graph and the posts. That's what makes Redis an acceptable home for them; see the cache posture in [redis_internals.md](../../db/redis_internals.md).

**Layer 4: read path mechanics.** Fetch my feed list, which is IDs only. Hydrate from the post cache with a multi-get, sending misses to the database. Apply light ranking. Return a page plus a cursor. The cursor is the pair of timestamp and post ID, used for keyset pagination, never OFFSET, because OFFSET makes the database walk and discard every earlier row. The same index logic is in the [storage doc](../../db/postgres_internals_1_storage.md).

**Layer 5: failures to volunteer.** First, fan-out lag: the workers fall behind and feeds get stale. That's measurable and alertable as Kafka consumer lag. Second, a user with a cold or empty cache: fall back to building the feed on read. **The pull path is your recovery path**, which is a hidden benefit of the hybrid. Third, hot post hydration: one viral post ID sits in everyone's feed, so its cache entry is hammered. Replicate that post-cache entry; don't try to shard it. It's the same lesson as [the viral short link](canonical_1_shortener_ratelimiter.md).

Imagine it's the World Cup final. A player with 50 million followers posts, and at the same moment a few hundred thousand ordinary fans post too. Your dashboard shows the fan-out workers twenty minutes behind. If that celebrity had been misclassified as a normal account, that's your culprit: one post enqueued 50 million writes. With the hybrid working correctly, the celebrity post never fans out at all. The risk moves to the read side instead, where one post-cache key is now in every feed. That's why the design has to name both the threshold and the hot-key fix.

### Design B: notification system

**Layer 1: requirements and numbers.** Multiple triggers, both social ones like likes and transactional ones like "order shipped". Multiple channels: push, email, SMS and in-app. User preferences and quiet hours. No duplicates. No spamming, which means rate caps plus batching. And delivery tracking. For scale, say 50 million notifications a day, which is about 600 a second on average. That's throughput-boring: **the design is all in the semantics**.

**Layer 2: ingest.** Producers emit domain events to Kafka, and the notification service owns turning *events* into *notifications*. That decoupling means the order service never needs to know about push tokens. Use one topic per event class, and partition by user ID, which gives you per-user ordering for free; see [Kafka partitioning](../data/event_driven_kafka.md).

*Pause here: why partition by user ID rather than by event type or at random?*

Three reasons. Per-user ordering: state changes for one user, like "new" and then "read", arrive in order. Locality for the batching window: all of one user's events reach the same consumer, so that user's batching state lives on one worker's shard. And parallelism that grows naturally with the number of users.

**Layer 3: the filter stage is the product.** This is where the real design lives, and you should draw it as separate boxes.

Preferences come first: channel opt-ins and quiet hours, stored as a Postgres row per user and cached.

Dedup comes next, in two forms. Exact dedup uses the event ID as an idempotency key. Semantic dedup asks "have we already notified this user about this comment thread in the last hour?"

The rate cap is a token bucket per user per channel, [the same Lua bucket from session 23](canonical_1_shortener_ratelimiter.md).

Batching holds social events in a short window, stored as a Redis sorted set per user and flushed by a timer, so you emit "Priya and 6 others liked your post" instead of seven pings.

And transactional events, like an OTP or "order shipped", **bypass batching entirely**. Say that split explicitly.

**Layer 4: delivery.** Each channel gets its own worker pool consuming its own queue. That isolation is a **bulkhead**: if Apple's push service, APNs, slows down, it can't back up email; see [backpressure_load_shedding.md](../requests/backpressure_load_shedding.md). Provider calls are wrapped in retries with idempotency keys. Hard email bounces and invalidated push tokens are fed back to prune the target list. Delivery status, meaning sent, delivered and opened, is written to a tracking store. That store powers both "don't re-send this" and the metrics that prove the system works.

**Layer 5: failures to volunteer.** A provider outage makes queue depth grow, so you shed the lowest-priority class first, marketing before OTP, using priority queues. A worker crash can cause duplicate delivery, so you rely on at-least-once processing plus provider idempotency keys. A bulk trigger, like "everyone you know just joined!", causes a thundering herd, so you pre-shard the blast into paced batches.

*Pause here: for most notifications you accept at-least-once and dedupe. Why would you deliberately flip to at-most-once for SMS OTPs?*

Because of the cost asymmetry. A duplicate OTP costs real money per SMS and makes the user distrust the message. A lost OTP, on the other hand, already has a user-visible recovery path: the "resend code" button. So for that one class, losing occasionally is cheaper than duplicating occasionally.

## Opinions worth having

**Say "hybrid" early, and derive it rather than arriving at it.** The fan-out trade is famous. What differentiates you is the *threshold arithmetic*, 10,000 followers against 115 posts a second against the merge cost per read, rather than reciting "Twitter does hybrid."

**Feeds are derived data.** Treat the cache as rebuildable, or you'll design it like a database, with the wrong durability posture and the wrong failure story. The pull path doubles as disaster recovery, so design it in on purpose.

**In notifications, fight for the boring split: transactional is not engagement.** They differ in latency, seconds versus whenever; in loss tolerance, never versus meh; in batching, no versus yes; and so they need different queues. Most real-world notification incidents come from these two classes sharing a pipe.

**Know where the hybrid advice breaks.** Small networks, around a million users or fewer with bounded follower counts, are simpler and perfectly fine with pure fan-out on write. And purely algorithmic feeds, TikTok-style with no follow graph, are a ranking-service problem where fan-out vocabulary barely applies. Recognize the prompt before deploying the pattern.

## Interview questions

**"Fan-out on write or read?"**
Derive both costs using the celebrity number, land on the hybrid with an explicit threshold, and note that the pull path doubles as cold-cache recovery. This is *the* question, and the derivation is the answer.

**"How does a new post reach followers? Walk the pipeline."**
Postgres commit, then a Kafka event, then fan-out workers that are idempotent and lag-monitored, then follower Redis lists, then at read time a merge with the celebrity pull and hydration. For a bonus, name the staleness target, the service level objective or SLO for feed freshness, and say where you'd measure it.

**"How do you prevent notification spam?"**
Three mechanisms, in order. Preferences and quiet hours, which is the product layer. A token bucket per user per channel, which is the rate layer. A batching window with digest rendering, which is the aggregation layer. Then add the transactional bypass.

**"Exactly-once notifications?"**
An at-least-once pipeline, plus event-ID dedup, plus provider idempotency keys, gives you approximately exactly-once *effect*. For OTP and SMS, flip to at-most-once and justify it with the cost asymmetry. That's a straight application of [idempotency_retries.md](../data/idempotency_retries.md); cite the two-generals problem if they push.

**"A celebrity with 50 million followers posts during peak. What breaks and what saves you?"**
Nothing fans out, because they're on the pull path, which is the whole point. The risk moves to the read side: the post-cache entry becomes a hot key, so replicate it, and the ranking merge gets a little more expensive, but it's bounded at one extra sorted-set read per feed load per followed celebrity.

## Practice rep

Sixty minutes, pass or fail: a simulator round, then a numbers drill.

1. **Thirty-five minutes: full feed design** against [`System Design Challenge Simulator.md`](../System%20Design%20Challenge%20Simulator.md) with escalations. Demand that it throws you these three: "a celebrity posts during the World Cup final", "fan-out workers are 20 minutes behind", and "a user reports a missing post". Record yourself.
2. **Fifteen minutes: notification lightning design.** Whiteboard the pipeline stages from memory, with the transactional versus engagement split and all three anti-spam mechanisms.
3. **Ten minutes: self-grade** against this checklist. Was the fan-out threshold derived with arithmetic, not asserted? Was the feed cache declared derived and rebuildable? Was a staleness SLO named? Does the notification pipeline show dedup, rate cap and batching as separate boxes? Was the OTP delivery-semantics exception stated?

**Pass:** the recording includes the threshold arithmetic and answers all three escalations without stalling, and the checklist scores at least 4 out of 5.
**Fail:** "hybrid because Twitter" without the derivation, or a notification design where dedup, batching and rate limiting are one hand-waved box.

## Self-check

Five questions, answers at the bottom.

1. Derive: at what follower count does fan-out-on-write stop making sense, given fan-out workers can sustain ~50k feed-cache writes/s and you want post-visibility within 30 s?
2. Why is the feed cache's data-loss story completely different from the notification tracking store's?
3. A user opens the app and their feed is empty (cache lost). What's the graceful path and why does hybrid make it cheap?
4. Why partition the notification Kafka topics by user_id?
5. Your PM wants read receipts to trigger "seen" notifications at feed-scroll speed. What breaks in the current design, and what's the honest counter-proposal?

---

<details><summary>Answers</summary>

1. The budget is 50,000 writes a second times 30 seconds, which is 1.5 million cache writes per post before the visibility target is blown. So accounts above roughly 1 to 1.5 million followers must be on the pull path. In practice you set the threshold far lower, somewhere around 10,000 to 100,000, because many posts fan out *concurrently* and share the budget. The point is showing the shape of the arithmetic: threshold equals worker throughput times the visibility target, divided by the number of concurrent posts.
2. The feed cache is derived data, rebuildable from posts and the follow graph, so losing it costs latency, not truth; `allkeys-lru` eviction is fine. The delivery tracking store is a record of side effects that already happened, like emails already sent. Losing it causes duplicate sends and breaks the "don't re-notify" logic, so it needs the durability posture of a real store.
3. Detect the empty or cold list, assemble the feed on read by fetching followees' recent posts, merging and ranking, serve it, and repopulate the cache in the background. The hybrid makes this cheap because the on-read merge path already exists and runs every day for celebrities. It's tested recovery, not an emergency code path.
4. Per-user ordering, so state changes like "read" versus "new" arrive in order. Locality for the batching window, because all of a user's events hit the same consumer, so their sorted set lives on one worker's shard. And natural parallelism that scales with the number of users.
5. "Seen" events arrive at roughly feed-load times page-size scale, ten to a hundred times the notification volume, flowing into a pipeline sized for about 600 a second, and batching semantics are wrong for presence-like signals. The counter-proposal: read receipts are ephemeral presence state, carried over an in-app websocket or a last-read cursor (see `../requests/async_request_patterns.md`), not notifications. Only digest-worthy aggregates, like "your post hit 1,000 views", enter the notification pipeline.

</details>
