# Database Scaling: Replication, Sharding and the Path Between

## In one breath

The database is usually the first thing to strain as a system grows, and the hardest to scale, because it holds the data that everything else depends on. There is a ladder of fixes, from cheap and safe to expensive and painful. Climb it in order. Splitting your data across machines is the last rung, not the first.

## The problem it solves

Your agent platform keeps every run in one Postgres database. At first dashboards load instantly. A year later the runs table is huge, the dashboard takes eight seconds, and at busy hours new runs are slow to save.

Someone says, "We need sharding," meaning splitting the data across several databases. It sounds serious and senior. It would also take months, break queries that join tables, and might not even fix the dashboard, whose real problem is a missing index.

Knowing the order of the ladder is what stops that. You meet it in every system design interview, and in every growing product.

## Building the picture

Start with one database on one machine. All reads and all writes go there.

The first rung is to make it do less work. Find the slow queries and look at their plans. Often a query reads the whole table to return twenty rows, and an index fixes it. Also add a connection pooler such as PgBouncer, so hundreds of application processes do not each hold open connections that cost memory.

The second rung is a bigger machine. It feels unsophisticated, and it works far longer than people admit. Your code does not change at all, and no new ways to fail appear.

The third rung is a cache, so repeated reads never reach the database.

The fourth is read replicas, copies that receive every change and answer reads. This creates a new problem. The copies lag, so a user can save something and not see it.

The fifth is partitioning. Split one enormous table into pieces inside the same database, say one piece per month. A query for this week touches only this month's piece, and removing old data means dropping a whole piece, not deleting millions of rows.

Notice that every rung so far leaves one machine taking all the writes. When writes alone outgrow the largest machine you can buy, you reach the last rung, sharding. Each shard is a separate database holding a slice of the data, so writes can spread out. And now you pay: a question that spans slices must ask several databases.

## The mental model

Think of a library that is getting too popular.

A better catalogue is indexing. A bigger building is a bigger machine. A trolley of bestsellers by the door is a cache. Reading rooms full of photocopies are replicas, and a correction reaches the photocopies a little late. Arranging the shelves by year is partitioning. Opening separate branches, each holding part of the collection, is sharding, and now you cannot borrow from two branches in one visit.

The picture breaks in one place. Moving books between branches can wait for a holiday. Moving live data between shards happens while people are writing to it.

The takeaway line is this. Reads are cheap to copy; writes are expensive to split.

## The types, going deeper

### Finding the real bottleneck

Before choosing a rung, find out which resource is full. If the processor is busy, look for queries doing too much work. If the disk is busy, the data you touch may no longer fit in memory. If queries wait on locks, more hardware will not help, because they are waiting for each other. If connections run out, that is a pooling problem.

Do the multiplication too. Twenty pods with a pool of twenty connections each want four hundred connections, while Postgres usually allows one hundred by default. A pooler lets many clients share a few real connections.

**When to pick it.** Before every other choice.

**What it costs.** An hour with the slow query log and the plans.

**How it fails.** Guessing, then spending weeks building the fix for a problem you do not have.

### Tuning and pooling

Indexes, better queries, and a pooler. **When to pick it:** always first. **What it costs:** every index slows writes a little and uses disk. **How it fails:** the pooler in transaction mode breaks features that assume one connection per session, such as some prepared statements and session settings.

### Vertical scaling

More memory, processors and faster disk. **When to pick it:** whenever it buys enough time. **What it costs:** money, and a short failover to change machines. **How it fails:** there is a largest machine, and one machine is still one point of failure.

### Read replicas

One primary takes writes and streams its change log to replicas.

With asynchronous replication, the primary confirms at once and replicas follow. It is fast, but a crash can lose the most recent changes, and reads can be stale. With synchronous replication, the primary waits for a replica to confirm. Nothing confirmed is lost, but writes are slower and a stuck replica can stall them. A middle setting waits for any one of several.

The stale read that users notice is their own change. Send a user's reads to the primary for a few seconds after they write. Or record the log position of their write, and only use a replica that has caught up to it.

Promoting a replica when the primary dies is called failover, handled by tools such as Patroni or by a managed service. The danger is two machines both believing they are primary, called split brain. A majority vote and fencing, which cuts the old primary off, prevent it.

**When to pick it:** reads far outnumber writes. **How it fails:** replication lag grows during heavy writes, exactly when you lean on replicas most.

### Partitioning

Range partitioning splits by value ranges such as dates. List partitioning splits by named groups such as region. Hash partitioning spreads evenly when there is no natural grouping. Postgres supports all three.

```sql
CREATE TABLE runs (
    id bigint, tenant_id bigint, created_at timestamptz
) PARTITION BY RANGE (created_at);
```

This declares a table whose rows are routed into monthly or weekly child tables that you create.

**When to pick it:** one very large table, especially time based. **What it costs:** you must create new partitions on schedule. **How it fails:** a query that does not filter on the partition column has to look in every piece.

### Sharding and the shard key

The shard key decides which database holds a row, and it is the decision that makes or breaks the design. Pick a column with many distinct values, spread evenly, and present in your most common queries, so each query touches one shard. A user or tenant identifier often works. A creation time is usually a bad key, because all new writes land on one shard.

There are three ways to route. Hashing the key spreads evenly but scatters ranges, and you should use consistent hashing or fixed logical shards so growth does not move everything. Ranges allow scans but create hot spots. A directory, a lookup table saying where each key lives, is flexible but must never go down.

### What sharding breaks

Joins across shards are gone, so copy the data you need alongside, or join in application code. Transactions across shards need a two phase commit or a sequence of compensating steps called a saga, so design to keep each transaction in one shard. Auto incrementing identifiers no longer stay unique, so use time ordered identifiers such as version seven universally unique identifiers. Reports across everyone move to a separate analytics store fed from the change log. And rebalancing a hot or oversized shard while live is the hardest operation of all.

### Moving to shards while live

Nobody gets to stop the product for a week, so the move is done in steps. First, make the application able to write to both the old database and the new shards, or stream changes from old to new. Second, copy the historical data across in the background. Third, compare the two until they agree. Fourth, move reads over gradually, perhaps one tenant at a time. Fifth, move writes, and keep a way back until you trust it.

Logical shards make later growth much easier. You create many more small shards than you have machines, each being a schema or a database. Adding a machine then means moving whole small shards, not splitting rows apart.

**When to pick it.** Any time you change where data lives, including leaving one Postgres for another.

**What it costs.** Weeks of careful work, double the storage for a while, and extra load on a database that is already strained.

**How it fails.** The two sides drift apart because one write path was missed, such as a script or a background job that bypasses the application.

### Alternatives to hand rolled sharding

Distributed SQL databases such as CockroachDB, YugabyteDB and Spanner split data for you. Vitess does it for MySQL and Citus for Postgres. You can also move one painful workload elsewhere: hot counters to Redis, an event flood to Kafka or Cassandra, search to a search engine, and keep Postgres for the core. Separating the write model from read models built from events is another route.

**What they cost:** higher latency for some operations, and new things to operate. **How they fail:** a poor key is still a poor key, however automatic the splitting.

### A word on consistency

Replication is where the abstract trade off between consistency and speed becomes a setting you choose. Waiting for replicas buys safety and costs time on every write. Not waiting buys speed and accepts that a crash may lose the newest changes. Say which you chose and why, and choose per kind of data where the database allows it.

## In the real world

Notion wrote about sharding their Postgres. They did it because vacuum, the background job that cleans up dead rows, kept stalling, and they feared running out of transaction numbers, which would stop writes. They chose the workspace identifier as the shard key, since most requests stay within one workspace. They created four hundred and eighty logical shards spread over thirty two physical databases. That number divides evenly many ways, so they could add machines later without uneven spreading. Their own lessons included that they should have sharded earlier, before the old database was so strained.

## Questions to sit with

One. Dashboards are slow and the database processor is at thirty percent. Do you add replicas?

Answer: Probably not. A slow query on a quiet server is usually a missing index, reading too much, or waiting on a lock. Look at the query plan first. Replicas add capacity, not speed per query.

Two. After adding replicas, users say their new agent is missing from the list.

Answer: Replication lag. Route that user's reads to the primary briefly, or wait for a replica that has their write. Keep others on replicas.

Three. Writes are saturating the primary. A teammate suggests three more replicas.

Answer: Replicas do not help writes, and each one adds replication work. Reduce write volume, batch, move the heavy stream elsewhere, scale up, and only then shard.

Four. You shard a multi tenant product by tenant, and one customer is a third of all traffic.

Answer: That shard is hot. Give the large tenant its own shard, which a directory or logical shard mapping allows, or split that tenant further by a second key.

Five. Old run records must be deleted monthly, and the delete jobs hurt performance.

Answer: Partition by month and drop the oldest partition. It is near instant compared with deleting rows and cleaning up afterwards.

Six. An interviewer says, "Just shard it." What do you say?

Answer: Say what is saturated first, reads or writes, and walk the ladder. If it really is writes beyond one machine, name the shard key, how you will reshard, and what queries stop working.

## Practice

**Task one, thirty minutes.** Create a table with a million rows, run a filtered query with EXPLAIN ANALYZE, add an index, and run it again. **Pass:** you record both timings and explain the change in plan. **Fail:** you only report that it got faster.

**Task two, thirty minutes.** Partition a table by month and show that a query for one month reads one partition. **Pass:** the plan proves it, and you can say what happens without the date filter. **Fail:** you assume it without looking.

**Task three, out loud, five minutes.** Choose a shard key for an agent platform with tenants, agents and runs. **Pass:** you name the dominant query, the hot tenant problem, and one query that now spans shards. **Fail:** you choose a key without naming a query.

## Related docs

- [Caching](caching.md)
- [Consistent hashing](data/consistent_hashing.md)
- [Consistency models](data/consistency_models.md)
- [Postgres replication and failover](../db/postgres_internals_4_replication.md)
- [Identifier generation](data/id_generation.md)

## Sources

- [Sharding Postgres at Notion](https://notion.com/blog/sharding-postgres-at-notion)
