# Database Scaling: Replication, Sharding and the Path Between

## In plain words

As an app grows, the database is usually the first thing to struggle, and the hardest thing to grow, because it holds the data that everything else depends on. You can't just start ten copies of it the way you start ten copies of a web server. So scaling a database is a ladder: you try the cheap, simple steps first, and you only climb to the hard ones, like splitting data across many machines, when the simple steps run out. Each rung buys you room and costs you some complexity.

## Why it matters: the problem

Picture a FastAPI app on one Postgres instance. It powers a LangGraph agent platform: users, agent configs, and a huge `runs` table that logs every agent execution. At launch everything's quick. A year later, the `runs` table has hundreds of millions of rows, dashboards that read it take seconds, and at peak the CPU on the database sits near 100 percent.

The tempting move is "let's shard". But sharding brings distributed-systems pain that never goes away. Often the real problem is a missing index, too many connections, or reads that a replica could serve. Knowing the order of the ladder, and being able to say why each rung comes before the next, is exactly what interviewers probe.

## How it works

Here's the ladder, in the order you should climb it. Read it top to bottom; each line is a rung, with what that rung means.

```
1. Optimize          → indexes, query tuning, connection pooling (PgBouncer)
2. Vertical scale    → bigger box (works far longer than people admit)
3. Add caching       → Redis in front (see caching.md)
4. Read replicas     → scale reads
5. Partitioning      → split tables within one instance
6. Sharding          → split data across instances (last resort)
```

Let's climb it with our agent platform.

Rung one, **optimize**. You run `EXPLAIN ANALYZE` on the slow dashboard query and find it scans the whole `runs` table. An index on the columns it filters by makes it fast. You also put PgBouncer, a connection pooler, in front of Postgres, so a hundred pods don't each hold dozens of idle connections.

Rung two, **vertical scale**. You move to a bigger machine with more CPU and memory. This works far longer than people admit.

Rung three, **caching**. Agent configs are read constantly and change rarely, so you put Redis in front of them. The details are in [caching.md](caching.md).

Rung four, **read replicas**. Dashboards and list views are read-heavy, so you add replicas that serve reads while the primary handles writes.

Rung five, **partitioning**. The `runs` table is still enormous. You split it by month inside the same Postgres instance, so queries for this week only touch this month's piece, and deleting old runs means dropping a whole month at once.

Rung six, **sharding**. Only if writes alone outgrow the biggest machine you can buy do you split data across separate database instances.

**The key point for interviews: jumping to sharding without exhausting rungs one to five is a red flag.** A single well-tuned Postgres on modern hardware can handle tens of thousands of queries per second.

*Pause here: why does vertical scaling come before replicas, when replicas sound more "scalable"?*

Because a bigger box changes nothing about your application. No new failure modes, no stale reads, no routing logic. Replicas add replication lag and a routing decision on every query. Take the free win first.

## The mental model

Think of a library that's getting too popular.

First you **organize the shelves** and add a good catalog, which is indexing and query tuning. Then you **move to a bigger building**, which is vertical scaling. Then you put a **"popular books" cart by the door** so people don't walk to the stacks for the bestsellers, which is caching. Then you open **reading rooms with photocopies** of the collection: people can read there, but new books and corrections only go into the main library, and the copies get updated a little later, which is read replicas and replication lag. Then you **split the main stacks into sections by year** inside the same building, which is partitioning. Finally, when one building can't hold the collection, you **open branch libraries**, each owning a slice of the books, say authors A to M in one branch and N to Z in another, which is sharding. Now nobody can borrow from two branches in one trip, which is the loss of cross-shard joins and transactions.

Where the analogy breaks: real photocopies don't drift, but replicas can briefly show old data. And moving books between branches is a weekend job in a library, while rebalancing live shards with traffic flowing is one of the hardest operations in backend engineering.

## The types, from simple to deep

### Replication: scaling reads

One **primary** takes all writes, and its changes stream to **replicas**, which serve reads. In Postgres, the stream is the Write-Ahead Log, or WAL, the record of every change that Postgres writes before applying it.

Here's the picture. The client sends writes to the primary. The primary streams its WAL down to two replicas. The client sends reads to the replicas.

```
            writes
Client ──────────────→ Primary
   │                      │ WAL stream
   │ reads          ┌─────┴─────┐
   └───────────→ Replica 1   Replica 2
```

**Async versus sync replication.** With **asynchronous** replication, the default, the primary confirms a write immediately and the replicas catch up afterward. It's fast, but if the primary crashes, the last few transactions may be lost, and replicas serve slightly stale data. That gap is called **replication lag**. With **synchronous** replication, the primary waits for a replica to acknowledge each write. Nothing is lost, but every write pays that extra latency, and a slow replica stalls all writes. The middle ground is quorum or semi-sync replication: wait for one of N replicas, so a single slow one can't stall you.

**The replication lag trap: read-your-own-writes.** A user updates their profile, which goes to the primary. The page reloads and reads from a lagging replica, and their change seems to have disappeared.

*Pause here: how would you fix that without sending every read to the primary?*

There are three common fixes. One, sticky reads: route a user's reads to the primary for some number of seconds after they write. Two, route only reads for data the user just modified to the primary. Three, track the Log Sequence Number, or LSN, which is a position in the WAL: record the LSN of the user's write in their session, and only read from replicas that have caught up to it.

**Failover.** When the primary dies, a replica gets promoted. In Postgres that's usually Patroni or a managed option like RDS Multi-AZ; in Redis it's Sentinel. Watch out for **split brain**, where two nodes both think they're the primary and both accept writes. **Fencing**, which forcibly cuts off the old primary, and **quorum**, which requires a majority vote to promote, prevent it.

### Partitioning: splitting a table within one instance

Partitioning splits one huge table into smaller physical pieces that the query planner can skip. There are three kinds. **Range** partitioning splits by something like date; it's perfect for time series, and you can drop an old partition instead of running a slow `DELETE`. **List** partitioning splits by a set of values, like region or tenant. **Hash** partitioning spreads rows evenly when there's no natural range.

Postgres supports this natively, with syntax like `PARTITION BY RANGE (created_at)`. It solves "one giant table" problems, like bloated indexes and slow vacuums, without any distributed-systems pain. Vacuum, by the way, is Postgres's background cleanup of dead rows, and it gets slow on giant tables.

### Sharding: splitting data across instances

Each **shard** is an independent database holding a slice of the data. Now writes scale too, but at the cost of significant complexity.

**Choosing the shard key is the decision that makes or breaks it.** The shard key decides which shard owns each row. A good key has **high cardinality**, meaning many distinct values, with an even spread, so no single shard runs hot. And it matches the **dominant query pattern**, so most queries hit just one shard. For a user-centric app, `user_id` is the classic choice, since all of a user's data lands together. Instagram, for example, sharded by user, with awareness of region. A **bad key** is `created_at` for write-heavy data, because every new write lands on the newest shard.

**Routing: how a query finds its shard.** **Hash-based** routing computes `shard = hash(key) % N`. That spreads data evenly, but when N changes, almost every key moves. **Consistent hashing** fixes that: keys and shards sit on a ring, and adding a shard only moves roughly one Nth of the keys. **Range-based** routing gives each shard a range of keys; it allows range scans, but risks hot spots. **Directory-based** routing uses a lookup service that maps each key to its shard; it's flexible, but adds a hop, and the directory becomes critical infrastructure.

*Pause here: you shard by `user_id`, and one user is a giant enterprise tenant with a thousand times the data of anyone else. What happens?*

That tenant's shard becomes a hot spot no matter how even the hash is. You'd give that tenant a dedicated shard, which a directory-based scheme makes easy, or shard by a finer key inside that tenant.

**What sharding breaks.** First, **cross-shard joins** are gone; you denormalize, or join in the application. Second, **cross-shard transactions** need Two-Phase Commit, or 2PC, where a coordinator asks every shard to prepare and then commit, or sagas, which are chains of local transactions with undo steps. Both are painful, so design so that transactions stay inside one shard. Third, **unique auto-increment IDs** stop working; you need Snowflake-style IDs, built from a timestamp, a machine ID and a sequence number, or UUIDv7, a UUID that starts with a timestamp so it sorts by time. Fourth, **rebalancing**: hot or oversized shards need splitting or migrating while live, and this is operationally the hardest part. Fifth, **analytics**: cross-shard aggregation is slow, so you ship data to a warehouse instead, using CDC, Change Data Capture, into an Online Analytical Processing, or OLAP, store.

Imagine it's 2 a.m. and one shard's disk is at 95 percent while the others sit at 40. That's rebalancing day, and you're splitting a live shard under traffic, which is why you don't climb to this rung lightly.

### Alternatives before, or instead of, manual sharding

**Managed distributed SQL.** CockroachDB, YugabyteDB, Spanner, Vitess for MySQL, and Citus, a Postgres extension, all handle sharding for you.

**Polyglot persistence.** Move the specific painful workload out and keep Postgres for the relational core: hot counters to Redis, an event firehose to Cassandra or Kafka, and search to Elasticsearch.

**Command Query Responsibility Segregation, or CQRS.** Separate the write model from read models that are fed by events, so each side scales independently.

## Interview questions

**The interviewer says reads are the bottleneck. What do you reach for?**
Cache plus read replicas. Reads are the easy case, because copies of data can serve them.

**And if writes are the bottleneck?**
Sharding, but only after vertical scaling and partitioning. Writes can't be served by copies, so eventually you must split ownership of the data.

**You just said "read replica". What should you say next?**
Always mention replication lag and the read-your-own-writes problem, and one fix for it, like sticky reads or LSN tracking.

**You just said "sharding". What should you say next?**
Always mention shard key choice and how painful resharding is, plus what breaks: joins, transactions and IDs.

**How does CAP show up in a replicated Postgres setup?**
CAP says that during a network partition you choose between consistency and availability. Sync versus async replication is exactly that trade, plus latency in normal operation: sync gives you no lost writes but slower and more fragile writes, async gives you fast writes but possible loss and stale reads. Strictly, the latency part is what the PACELC extension of CAP describes, which is a nice detail to add.
