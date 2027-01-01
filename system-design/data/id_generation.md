# ID Generation at Scale

*`BIGSERIAL` is perfect, until it isn't.*

## In plain words

Every row, order or event needs a name that no other thing will ever have. On a single database, the easy answer is a counter: 1, 2, 3, and so on. That counter stops working once you have many databases, many regions, or code that needs to name something before it ever reaches the database. It also tells the outside world how busy you are. So "give me a unique ID" turns into a real design question, and luckily there's a small set of standard answers.

## Why it matters: the problem

Say your platform stores agent runs in a Postgres table with a `BIGSERIAL` primary key. Life is good. Then three things happen in one quarter.

You shard the `runs` table across four Postgres instances, and every shard's sequence starts at 1. Now there are four different run number 1s. You add a Temporal-style workflow engine that wants to create the run's ID before the database insert, so it can attach that ID to the first event it emits. A counter can't give you that without a round trip. And a customer notices their run URLs go `/runs/10001`, `/runs/10002`, works out roughly how many runs you do a day, and tries `/runs/10003` to see if it belongs to someone else.

This is where ID design shows up in practice: sharded databases, multi-region writes, event and message IDs used for deduplication, offline-first clients, and any ID that appears in a URL.

## How it works

Let's walk through why the counter breaks, and what we actually need instead.

Auto-increment breaks in four ways. First, **sharding**: every shard's sequence starts at 1, so IDs collide. The workaround of offset or interleaved sequences, where shard one counts 1, 5, 9 and shard two counts 2, 6, 10, works but is brittle to operate. Second, if you keep one central sequence for every shard, it becomes a **bottleneck and a single point of failure**, or SPOF. Third, **you can't know the ID before the insert**: the app has to make a round trip to the database first, which hurts batch building, event IDs and offline-first clients. Fourth, **sequential IDs leak information**: they reveal your volume, and they invite enumeration, where someone walks `/orders/10001`, `/orders/10002` and so on. Pair that with the BOLA discussion (Broken Object Level Authorization) in `../security/web_api_attacks.md`.

From those failures, here's the requirements checklist. The ID must be globally unique. It must need no coordination on the hot path. It should be **roughly time-sortable**, which is the underrated one. It should be compact. And it should be unguessable if it's exposed.

*Pause here: why would "time-sortable" matter for a primary key? Uniqueness is the whole job, isn't it?*

Because of how a B-tree index works. A primary key index keeps keys in sorted order. If new keys are always bigger than old ones, every insert lands at the right-hand edge of the index, on a page that's already hot in memory. If new keys are random, every insert lands on some random page, which may have to be read from disk and split. On a big table, that difference shows up directly in write throughput. That is the whole story of the options below.

Now let's follow one ID being born under the modern default, UUIDv7. Your FastAPI handler receives a "start run" request. Before touching Postgres, it calls a `uuid7()` function. That function reads the current Unix time in milliseconds and puts it in the first 48 bits, adds a few fixed version bits, and fills the remaining 74 bits with randomness. No database, no coordinator, no network call. The handler attaches the ID to the workflow event, then inserts the row. Because the ID starts with the timestamp, this run's ID sorts after every run created a millisecond ago, so the insert lands at the right edge of the index. Because the tail is random, nobody can guess the next one.

## The mental model

Think of IDs as **the way a giant warehouse labels incoming boxes**.

- The plain counter is one clerk at the single loading dock with a number stamp. It works perfectly while there's one dock. Open a second dock with its own stamp starting at 1, and you get duplicate labels. Make every dock walk over to the one clerk, and the clerk becomes the queue.
- A random UUIDv4 is every worker grabbing a lottery ticket and sticking it on the box. No coordination and no duplicates in practice, but when you shelve boxes in label order, each new box goes somewhere random in the aisles, and you're constantly reshuffling shelves. That reshuffling is the B-tree page split.
- A UUIDv7, ULID or Snowflake ID is a label that starts with the arrival time and ends with something unique to that dock or that moment. New boxes always go at the end of the aisle. That end-of-aisle shelving is index locality.
- A Snowflake ID's "dock number" is the worker ID. Somebody has to hand out dock numbers so two docks never share one, and that's the coordination problem Snowflake can't escape.
- A public short code is a separate claim-check ticket you give the customer, which maps to the warehouse's internal label. The customer never sees the internal numbering.

**Where the analogy breaks:** real clocks at different docks can disagree, and can even jump backwards. Warehouse clerks wouldn't stamp a box with a time earlier than the last one, but a computer whose clock was corrected backwards by NTP (Network Time Protocol) will, unless you guard against it.

## The types, from simple to deep

### 1. Auto-increment (`BIGSERIAL`)

This is the counter. You reach for it on a single Postgres instance, for internal-only IDs that are never exposed. Honestly, it remains fine there. It's 8 bytes, perfectly ordered, and needs zero thought. It fails for all four reasons above the moment you shard, generate IDs outside the database, or expose them publicly.

### 2. UUIDv4 (random)

A UUIDv4 is 128 random bits. Zero coordination, unguessable, and supported everywhere. You reach for it when you just need uniqueness and don't care about index performance, or when you're already on it in an existing system.

**The hidden cost is index locality.** B-tree inserts land at random positions, which leads to page splits, churn through cold pages, bloated indexes and poor range scans. On big tables, the write degradation is measurable. It's also 16 bytes instead of 8, and that doubling is multiplied across every foreign key and every index that includes it. If you stay on UUIDv4 in an existing system, know that the index-locality tax is what you're paying.

### 3. UUIDv7 (timestamp-prefixed): the modern default

Here is the bit layout of a UUIDv7, from the most significant end.

```
48 bits unix-ms timestamp │ version bits │ 74 bits randomness
```

The first 48 bits are milliseconds since the Unix epoch, which is what makes the IDs sort by creation time. The version and variant bits sit in the middle as fixed markers. The 74 random bits make collisions practically impossible and the ID unguessable.

Because it's time-ordered, inserts append to the right edge of the index, so locality is restored. It keeps UUID compatibility, so it fits a plain Postgres `uuid` column. It's still unguessable, and it can be generated anywhere with no coordination. It's standardized in RFC 9562, `uuid7` libraries exist in every major language, and Postgres 18 has a native `uuidv7()` function.

The trade is that **creation time is readable from the ID**. That's usually fine, but occasionally a privacy consideration, for example if the ID would reveal when an account was created.

### 4. Snowflake IDs (Twitter lineage)

Snowflake packs an ID into a single 64-bit integer. Here's the layout.

```
64 bits:  timestamp-ms (41) │ machine/worker id (10) │ per-ms sequence (12)
```

The top 41 bits are a millisecond timestamp, so IDs sort by time. The next 10 bits identify the worker that generated it, which allows 1,024 workers. The last 12 bits are a counter that resets every millisecond, which allows 4,096 IDs per worker per millisecond. One remaining bit is the unused sign bit, so the integer stays positive.

That gives you a 64-bit integer, half the storage of a UUID, that is k-sorted by time (roughly in time order, within a small window), at about four million IDs per second per machine. You reach for it when storage and index bytes really matter at huge scale and you have the infrastructure maturity to run it.

**The operational catch is the worker ID.** Assigning unique worker IDs *is* a coordination problem. You solve it with a lease from ZooKeeper or etcd, a Kubernetes StatefulSet ordinal, or by deriving it from the IP address; see `consensus_and_coordination.md`.

**The other catch is clock skew.** If the machine's clock moves backwards, the generator can produce timestamps it has already used, and therefore duplicate IDs. You need NTP discipline, and the generator should refuse to generate, or wait, when it sees the clock go backwards. This is the classic Snowflake incident.

Here's what that incident looks like. Imagine it's 2 a.m. and your dedupe table suddenly starts rejecting brand-new orders as "already processed." The cause is that NTP stepped one worker's clock back by 200 milliseconds after a VM migration. That worker re-issued 200 milliseconds' worth of IDs it had already handed out, and your idempotency layer correctly treated them as duplicates. The generator should have noticed the backward clock and paused.

Variants are everywhere. Instagram puts a shard ID in the middle and generates IDs *inside* Postgres with a PL/pgSQL function. Discord uses its own Snowflake. Sony's Sonyflake is another take.

### 5. Interesting alternates

**ULID** is 48 bits of time plus 80 bits of randomness, written in Crockford base32, for example `01ARZ3NDEKTSV4RRFFQ69G5FAV`. It's lexicographically sortable *as a string*. Think of it as UUIDv7's spiritual twin that's nicer to read.

**NanoID and other short codes** are URL-friendly short random strings, good for invite codes and short links. The size versus collision probability trade is a birthday-bound calculation, so actually check it: collisions show up far sooner than intuition says, roughly when you've issued about the square root of the number of possible codes.

**KSUID**, from Segment, is 32 bits of seconds plus 128 bits of randomness.

**Database ticket servers and block allocation** use a central table to hand out plain integers to app nodes. Flickr's well-known ticket servers hand out one ID per request from a MySQL table, with two servers interleaving odd and even numbers for availability. A common variant, sometimes called hi/lo or segment allocation, hands each app node a whole range at a time so it only talks to the allocator occasionally. Both are simple, but the allocator is back on the availability path.

*Pause here: you need a six-character public invite code. Should you just make it random and hope?*

No, do the birthday math first. Six characters of a 64-symbol alphabet gives about 69 billion codes, and you'd expect a first collision after only a few hundred thousand codes. That's fine if you check for uniqueness on insert and retry, but not fine if you assume codes never collide.

### 6. Putting it together: what to pick

For a new, general-purpose system, pick **UUIDv7**, or ULID if you want nicer strings. When storage and index bytes matter at huge scale and you have the infrastructure maturity, use a Snowflake-style 64-bit ID. On a single Postgres with internal-only IDs and no exposure, `BIGSERIAL` honestly remains fine. For public-facing reference codes, use a random short ID like a NanoID *mapped to* an internal ordered ID. For event and message IDs used in deduplication, use UUIDv7: being sortable helps debugging, and uniqueness is what makes idempotency possible; see `distributed_transactions.md`.

Three rules sit on top of that. Use the **dual-ID pattern**: an internal ordered primary key for joins and locality, plus an external random ID for the API surface, which decouples performance from exposure. Never parse business meaning out of an ID beyond rough time; put meaning in columns. And if you're staying on UUIDv4 in an existing system, know the index-locality tax is what you're paying.

Quick reference:

| Situation | Pick |
|---|---|
| New system, general purpose | **UUIDv7** (or ULID) |
| Storage/index bytes matter at huge scale, infra maturity exists | Snowflake-style 64-bit |
| Single Postgres, internal-only IDs, no exposure | `BIGSERIAL` honestly remains fine |
| Public-facing reference codes | Random short ID (NanoID) *mapped to* an internal ordered ID |
| Event/message IDs for dedupe | UUIDv7 — sortable helps debugging, uniqueness enables idempotency (`distributed_transactions.md`) |

## Related

- `../database_scaling.md` (sharding is what forces this)
- `consensus_and_coordination.md` (worker-ID assignment)
- `../security/web_api_attacks.md` (enumeration)
