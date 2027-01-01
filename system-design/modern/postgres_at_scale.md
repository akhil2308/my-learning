# Postgres at Scale: How Real Companies Stretch One Database Very Far

## In one breath

Postgres runs on one main machine, and most teams assume that means it cannot handle a truly huge product. In practice, some of the largest products in the world run on Postgres by protecting that main machine very carefully: sharing connections, sending reads elsewhere, caching, cleaning up old data, and stopping bad queries before they hurt. When one machine finally is not enough, they split the data across many Postgres databases by a key like user or workspace. This doc is about both halves: how far you can push one Postgres, and how companies split it when they must.

## The problem it solves

When ChatGPT launched its image generation feature in 2025, it went viral. OpenAI later wrote that more than 100 million new users signed up within a week, and write traffic to its main Postgres database jumped more than ten times. Every one of those signups, every new conversation record, every settings change, was a write, and all writes landed on one Postgres primary. It was the only severity zero incident on that database in the twelve months OpenAI described.

Now bring it closer to home. Imagine your agent-building platform. A large customer goes live on Monday morning, their agents start calling your API, and three things happen at once. Your Kubernetes autoscaler adds forty new API pods, each opening its own pool of database connections, and Postgres starts refusing new ones. A report endpoint that joins eight tables suddenly runs thousands of times a minute and pins the primary's CPU. And a background job that has been holding a transaction open since last night quietly stops autovacuum from cleaning up, so your hottest table swells with dead rows and every query on it slows down. Latency goes up, requests time out, clients retry, and the retries make everything worse.

None of these problems is "Postgres is too small". They are problems of connections, queries, cleanup and load control. And the companies that run Postgres at enormous scale are the ones that solved them, in roughly the same order, before they ever split the database.

Where this shows up: OpenAI runs ChatGPT's core metadata on a single Postgres primary with nearly fifty read replicas. Figma went from one Postgres instance on the largest machine AWS sold to a horizontally sharded fleet with its own query proxy. Notion split its main content tables into 480 logical shards in 2021 and tripled its fleet in 2023 without downtime. Instagram sharded Postgres in its early years and invented a compact, time-sortable ID scheme inside the database itself.

## Building the picture

Let's grow a Postgres deployment from one box to a fleet, adding one piece each time something breaks.

**Step one: one primary, apps connect directly.** Your API pods open connections straight to a single Postgres primary. Each connection in Postgres is a separate operating system process, with its own memory. For a small app this is perfect. It is simple, fast and fully consistent.

**Step two: too many connections.** The trouble starts when you scale the app tier. Fifty pods, each with a pool of twenty connections, is a thousand Postgres processes, most of them idle, all of them using memory and competing for CPU scheduling. Managed Postgres services put a hard ceiling on this; OpenAI notes that its Azure Postgres instances allow at most 5,000 connections each. Worse, opening a new connection is slow, because Postgres forks a process and authenticates, so bursts of new pods cause connection storms.

So you add a connection pooler, usually PgBouncer, between the apps and the database. Apps open as many cheap client connections to PgBouncer as they like. PgBouncer keeps a small number of real server connections to Postgres and lends one to a client only while the client is inside a transaction. A thousand app connections become perhaps a hundred real ones. In OpenAI's benchmarks, putting PgBouncer in front cut average connection time from 50 milliseconds to 5.

**Step three: reads overwhelm the primary.** Now the primary is busy answering reads it does not need to answer. So you add read replicas. The primary streams its Write-Ahead Log, or WAL, the record of every change, to replicas, which replay it and serve read-only queries. Most traffic in a typical product is reads, so this is a big win. But you now have a new thing to think about: replication lag. A replica is always a little behind. If a user saves a setting and the next page load reads from a replica, the user might see the old value. We will handle that in the deep section.

**Step four: put a cache in front.** Even replicas get expensive if every page load runs the same queries. So you put a cache, typically Redis, in front, and most reads never reach Postgres at all. This introduces a dangerous failure mode: when the cache empties, after a deploy, a Redis failover, or a popular key expiring, thousands of requests miss at once and all hit the database together. That is a cache miss storm, and it is one of the most common ways large Postgres deployments fall over. The fix is to let only one request per missing key go to the database and make the others wait for its result.

**Step five: protect the primary from your own code.** By now the primary mostly handles writes and the reads that must be perfectly fresh. What hurts it now is bad queries and bad behaviour. A twelve-table join generated by an ORM. A transaction left open while the code calls a slow external API. A backfill that updates fifty million rows as fast as it can. A retry loop that hammers the database the moment it slows down. So you add guardrails: timeouts on statements, on idle transactions and on lock waits; rate limits at several layers; a review habit for the SQL your ORM generates; and separate pools or even separate replicas for low-priority work, so a batch export cannot starve checkout.

**Step six: cleaning up after yourself.** Now the quiet problem. Postgres uses Multi-Version Concurrency Control, or MVCC. An UPDATE does not change a row in place. It writes a whole new version of the row and marks the old one as dead, and a DELETE just marks the row dead. Something has to come along later and reclaim those dead versions. That something is VACUUM, usually run automatically by autovacuum.

At small scale you never think about it. At large scale, vacuum becomes a first-class operational concern. If vacuum falls behind, tables and indexes bloat with dead rows, queries read more pages, and everything slows. If a long-running transaction is open, vacuum cannot remove any row version that transaction might still need to see, so a single forgotten transaction can stall cleanup across the whole database. And there is a cliff: Postgres transaction IDs are 32-bit numbers that wrap around, and if vacuum does not "freeze" old rows in time, Postgres eventually refuses new writes to protect your data. Notion has written that this exact fear, vacuum stalling and the threat of transaction ID wraparound, was what pushed it to shard.

**Step seven: big tables get split in time.** Some tables grow without bound: events, messages, audit logs. Deleting old rows from a giant table creates mountains of dead tuples for vacuum to chew through. So you partition the table by time, one partition per day or month. Queries that filter by time only touch the partitions they need, and removing old data becomes dropping a partition, which is instant and leaves nothing for vacuum.

**Step eight: move groups of tables to their own databases.** At some point the primary is simply too busy. The first split is usually by function, not by row. Tables for billing go to one database, tables for files go to another, tables for organisations to a third. This is vertical partitioning. Figma did exactly this and ended 2022 with about a dozen vertically partitioned databases. It is quick and effective, but it has a hard limit: it cannot split a single table. When one table alone is too big or too hot for the largest machine, you need the next step.

**Step nine: split the rows of a table across many databases.** This is horizontal sharding. You pick a shard key, the column almost every query includes, such as user id, workspace id or file id. Rows with the same key always live on the same shard, so most queries touch one shard and behave exactly like before. The clever trick every mature team uses is to create many more logical shards than physical machines: Notion has 480 logical shards, Instagram had several thousand. Each logical shard is usually a Postgres schema. A physical database hosts many logical shards, and when you add machines, you move whole logical shards rather than re-bucketing individual rows.

Routing can live in application code, as at Notion and Instagram, or in a proxy that parses SQL and routes it, as at Figma with its DBProxy service.

**Step ten: changing all of this without downtime.** Finally, every one of these steps, splitting out a database, resharding, upgrading Postgres, requires moving live data while traffic flows. The workhorse for that is logical replication: Postgres decodes changes from the WAL into row-level inserts, updates and deletes, and streams them to another database. You copy the existing data, keep the copy in sync, verify it, then flip traffic in a few seconds. Notion tripled its fleet this way.

Now step back and hold the whole picture. Apps talk to a pooler, never directly to Postgres. Reads go to a cache first, then to replicas. The primary handles writes and fresh reads, behind timeouts, rate limits and workload isolation. Autovacuum is tuned and watched, and long transactions are hunted down. Huge tables are partitioned by time. Groups of tables live in separate databases. When one table outgrows a machine, it is sharded by a key into many logical shards on fewer physical machines, with a routing layer in front. And logical replication is the moving van for every migration. That is Postgres at scale.

## The mental model

Think of a famous, very busy restaurant in Bengaluru, the kind with a queue down the street on a Sunday.

The head chef is the primary. Only the head chef can change an order or write a new dish into the order book. Everything that changes state goes through them.

The host at the door is PgBouncer. The restaurant has only a hundred seats, the real connections. Thousands of people want to eat, the client connections. The host does not give each person a permanent table. They seat you while you are actually ordering and eating, a transaction, and the moment you are done, the table goes to the next person. If the host is overwhelmed, the whole street jams, which is why Figma eventually built a smarter host.

The sous-chefs at side counters are the read replicas. Each has a copy of the order book that is a few seconds behind the head chef's. They can answer "what is in a masala dosa" all day, but if you just changed your order, ask the head chef.

The pass counter with dishes ready to go is the cache. Most customers are served from the pass. If the pass is suddenly emptied, everyone shouts at the kitchen at once, unless one runner is assigned to fetch each missing dish while others wait.

The cleaning crew is autovacuum. Every time a dish is changed, the old plate stays on the table as a dead plate until the crew clears it. If the crew is too slow, the restaurant fills with dirty plates. And the crew cannot clear a table while a diner is still sitting there, even if that diner finished eating hours ago and is just lingering over chai. That lingering diner is a long-running transaction.

When the restaurant truly cannot grow, the owner opens branches. Each branch has its own head chef and serves customers by neighbourhood, Koramangala, Indiranagar, Whitefield. The neighbourhood is the shard key. The owner wisely planned 480 neighbourhood zones, not 32, so that when a new branch opens, whole zones can move to it. The phone line that tells you which branch to call is the routing layer.

Takeaway: Postgres at scale is mostly the art of protecting one head chef, and only then the art of opening branches.

## The types, going deeper

### Connection pooling: PgBouncer and what comes after it

PgBouncer has three pool modes. In session mode, the default, a server connection is tied to a client for the client's whole session, which saves connection setup time but not much else. In transaction mode, a server connection is returned to the pool the moment a transaction finishes, which is where the big multiplexing wins come from. In statement mode, it is returned after every single statement, and multi-statement transactions are not allowed. Most large deployments use transaction mode. OpenAI reports running PgBouncer in statement or transaction mode.

Transaction mode has sharp edges, because consecutive transactions from one client may run on different server connections. Anything that relies on session state breaks or leaks: a `SET` that changes a setting for the session, session-level advisory locks, `LISTEN`, temporary tables, and, historically, prepared statements. Prepared statements used to be the biggest pain, since most drivers and ORMs use them. PgBouncer 1.21, released in October 2023, added support for protocol-level named prepared statements in transaction and statement modes, controlled by `max_prepared_statements`, which defaults to 200 in the current docs. SQL-level `PREPARE` and `EXECUTE` are still passed straight through and not tracked.

Here is a minimal pgbouncer configuration that shows the settings you will touch most. The two defaults to know are `default_pool_size` of 20 real connections per user and database pair, and `max_client_conn` of 100.

```ini
[pgbouncer]
pool_mode = transaction
max_client_conn = 5000          ; cheap client-side connections
default_pool_size = 40          ; real Postgres connections per user/db pair
max_prepared_statements = 200   ; protocol-level prepared statements in txn mode
server_idle_timeout = 60
query_wait_timeout = 30         ; fail fast instead of queueing forever
```

How big should the real pool be? Far smaller than people expect. A database server can only run as many queries truly in parallel as it has CPU cores and disk parallelism. Past that, more connections just add contention. Use Little's law from queueing theory: the connections you need equals queries per second times average query time in seconds. At 10 thousand queries per second with a 2 millisecond average, you need about 20 busy connections, so a pool of a few dozen leaves headroom. If your pool is in the thousands, you are hiding slow queries, not serving load.

Where you run the pooler matters. OpenAI runs each read replica's PgBouncer as its own Kubernetes deployment with several pods behind one Kubernetes Service, and co-locates proxies, clients and replicas in the same region. It also warns that idle timeouts must be set carefully to avoid connection exhaustion.

PgBouncer's limits show up at very large scale. Figma wrote about replacing it with its own service, PGKeeper. The reasons are a senior-level checklist of what a pooler should do. PgBouncer is single-threaded, so one instance cannot scale up, and many instances distribute load unevenly. It cannot prioritise critical traffic over background traffic. It has no backpressure or smart load shedding, and no protection against rapid connection churn, so recovering from overload can trigger another overload. Figma also could not simply move pooling into its DBProxy layer, because hundreds of stateless proxy replicas cannot share a pool of about 100 connections per Postgres instance. PGKeeper, written in Go, sits between DBProxy and Postgres, receives each query as a gRPC request tagged with its traffic tier and source, and passes it through admission control, a managed pool and execution. Admission control uses a priority-aware semaphore with CoDel, an algorithm that drops requests which have waited too long, and adaptive last-in-first-out ordering, plus fair sharing across traffic categories. It rate-limits connection creation with a token bucket. Figma reports a database availability objective above 99.99 percent since rollout and more than twenty incidents prevented in the fourth quarter of 2025 alone.

How pooling fails: a pool sized too large lets a slow query multiply into hundreds of concurrent slow queries. A pool with no wait timeout lets requests queue forever while clients time out and retry. And a pooler shared by the whole fleet becomes a single bottleneck, which is why Notion split its PgBouncer layer into separate clusters per group of shards.

### Read replicas and replication lag

A replica replays the primary's WAL. It lags for three reasons: the network, the replica's replay speed, and conflicts. A conflict happens when the primary's vacuum removes a row version that a long query on the replica is still reading. Postgres then either cancels the replica query or delays replay. The knob `max_standby_streaming_delay` decides how long replay waits, trading freshness for fewer cancelled queries. The knob `hot_standby_feedback` makes the replica tell the primary which row versions it still needs, which stops cancellations but means long replica queries now hold back vacuum on the primary. That is a classic trade-off to be able to explain.

Read-your-writes consistency is the everyday problem. After a user writes, their next read must see it. Simple options: send that user's reads to the primary for a few seconds after a write, or pin reads inside a write transaction to the primary, which OpenAI does by design. A more precise option uses WAL positions. After a write, record the primary's position, and only read from a replica that has replayed at least that far. The SQL below shows the two functions involved.

```sql
-- on the primary, right after the write commits
SELECT pg_current_wal_lsn();            -- e.g. 3A/7F0012C8, store it in the user's session

-- on a candidate replica, before serving that user's read
SELECT pg_last_wal_replay_lsn() >= '3A/7F0012C8'::pg_lsn AS caught_up;
```

Replicas are not free for the primary. The primary sends WAL to every replica, so each new replica adds network and CPU work on the primary. OpenAI, at nearly fifty replicas, is working with Azure on cascading replication, where some replicas relay WAL to others, which it says could support more than a hundred replicas, and it wants failover proven safe before production rollout. Cascading trades primary load for more lag at the leaves and more complex failover.

How replicas fail: lag spikes during heavy write bursts or vacuum storms, and code that assumed the replica was current shows stale data. A replica with a long-running analytics query, plus `hot_standby_feedback`, bloats the primary. And if all replicas in a region are near capacity, losing one overloads the rest, which is why OpenAI keeps multiple replicas per region with headroom.

### Guardrails: timeouts, rate limits, isolation and schema change rules

These are the cheapest high-impact settings in Postgres. Set them per role, so your web role and your batch role get different limits.

```sql
ALTER ROLE api_user   SET statement_timeout = '2s';
ALTER ROLE api_user   SET idle_in_transaction_session_timeout = '10s';
ALTER ROLE batch_user SET statement_timeout = '5min';
ALTER ROLE migrator   SET lock_timeout = '5s';
```

`statement_timeout` kills any single query that runs too long. `idle_in_transaction_session_timeout` kills sessions that opened a transaction and then went quiet, which OpenAI specifically calls out because those sessions block autovacuum. `lock_timeout` is critical for schema changes, for a subtle reason. An `ALTER TABLE` needs a strong lock. If it has to wait for one long-running query, it sits in the lock queue, and every ordinary query that arrives afterwards queues behind it. One waiting migration can freeze a hot table completely. A short lock timeout makes the migration give up and retry later instead.

OpenAI's schema rules are a good template for a very busy primary. Only lightweight schema changes are allowed, nothing that rewrites a whole table. Schema changes run under a strict five-second timeout. Indexes are created and dropped concurrently, with `CREATE INDEX CONCURRENTLY`. Backfills are rate-limited, even if that means they take more than a week. And new tables are no longer added to the main Postgres deployment at all; new features go to sharded systems.

Rate limiting belongs at several layers. OpenAI applies it in the application, the connection pooler, the proxy and the query layer, and its ORM layer can block a specific query digest entirely, a targeted kind of load shedding for the one query that is hurting everyone. Retries must back off; retry intervals that are too short turn a slowdown into a retry storm.

Workload isolation means that not all queries are equal. OpenAI splits traffic into high- and low-priority tiers served by separate instances, so an expensive low-priority feature cannot slow down a critical one. Figma's PGKeeper does the same inside the pooler with traffic tiers.

Query hygiene rounds this out. OpenAI describes a twelve-table join whose spikes caused past high-severity incidents, and now avoids complex multi-table joins on the primary, moving join logic into the application when needed, and reviews ORM-generated SQL.

### Vacuum at scale

Start with when autovacuum runs. For each table, autovacuum triggers when dead tuples exceed a threshold. The current formula in the docs is the minimum of a maximum threshold and the base threshold plus the scale factor times the number of rows. The defaults are a base of 50 rows, a scale factor of 0.2, meaning 20 percent of the table, and, since Postgres 18, a maximum threshold of 100 million rows. On a billion-row table, 20 percent is two hundred million dead rows before vacuum even starts, which is why the new cap exists, and why large tables almost always get per-table settings.

```sql
ALTER TABLE messages SET (
  autovacuum_vacuum_scale_factor = 0.01,   -- start at 1 percent dead rows
  autovacuum_vacuum_cost_limit   = 2000,   -- let vacuum do more work per cycle
  fillfactor = 90                          -- leave room on pages for HOT updates
);
```

Other defaults worth knowing: three autovacuum workers, a one-minute nap between checks, and a cost delay of two milliseconds. On a busy server with many large tables, three workers are often not enough. Postgres 18 added `autovacuum_worker_slots`, so the number of workers can be raised at runtime up to that ceiling without a restart.

Now the wraparound cliff, in numbers. Transaction IDs are 32 bits, so there are about four billion of them, and comparisons treat half as past and half as future. So every table must be vacuumed, and its old rows frozen, at least once every two billion transactions. Autovacuum forces an anti-wraparound vacuum when a table's oldest unfrozen transaction reaches `autovacuum_freeze_max_age`, 200 million by default. Rows are eligible for freezing once older than `vacuum_freeze_min_age`, 50 million by default. At `vacuum_failsafe_age`, 1.6 billion by default, vacuum drops its throttling to finish as fast as possible. The docs say warnings begin when the oldest transaction IDs are within about one hundred million of the wraparound point, and once fewer than three million remain, Postgres refuses to assign new transaction IDs, meaning your database stops accepting writes until you vacuum. Watch this query in your monitoring.

```sql
SELECT datname, age(datfrozenxid) AS xid_age
FROM pg_database ORDER BY xid_age DESC;
-- alert well before xid_age approaches autovacuum_freeze_max_age multiples
```

Recent releases improved vacuum a lot. Postgres 17 introduced a new memory structure for vacuum that uses less memory and removed the silent one-gigabyte cap on `maintenance_work_mem` for vacuum, and made freezing produce less WAL. Postgres 18 added eager freezing, controlled by `vacuum_max_eager_freeze_failure_rate`, so ordinary vacuums freeze some all-visible pages early and the big anti-wraparound vacuum later has less to do, plus new columns in `pg_stat_all_tables` such as `total_autovacuum_time`.

Why does Postgres have this burden? Andy Pavlo and Bohan Zhang, who later wrote OpenAI's Postgres post, laid it out in "The Part of PostgreSQL We Hate the Most" in 2023. Postgres copies the whole row on every update, even for one changed column. Dead rows sit in the same pages as live ones. Because indexes point to physical row locations, every update has to touch every index on the table, unless it qualifies as a Heap-Only Tuple, or HOT, update, which requires that no indexed column changed and that the new version fits on the same page. They report that on average roughly 46 percent of updates use HOT. That is why lowering `fillfactor` on hot, frequently updated tables, and avoiding indexes on columns you update constantly, pays off at scale. Autovacuum also never returns space to the operating system; to shrink a bloated table you need `VACUUM FULL`, which locks the table, or a tool like pg_repack that rebuilds it online.

How vacuum fails: a long transaction, an abandoned replication slot, or a replica with `hot_standby_feedback` holds back the cleanup horizon, and dead tuples pile up everywhere. An under-resourced autovacuum never catches up on the biggest table. And in the worst case, the anti-wraparound vacuum on a multi-terabyte table runs for days while the clock ticks.

### Partitioning big tables

Declarative partitioning splits one logical table into child tables by range, list or hash of a key. For append-heavy data, range partitioning by time is the default choice: each month's rows go to their own partition. The planner prunes partitions a query cannot touch, each partition has smaller indexes that fit in memory, vacuum works on smaller units, and retention becomes `DROP TABLE` or `DETACH PARTITION` on an old partition, instant and without dead tuples.

The costs: a primary key or unique constraint on a partitioned table must include the partition key, so a globally unique `id` alone is not enforceable across partitions. Queries that do not filter on the partition key scan every partition. And thousands of partitions slow down planning and use more memory, so partition as coarsely as works, often by month or week rather than by day. Partitioning is not sharding: all partitions still live on the same machine and the same primary. It solves table size and retention, not write throughput.

### Sharding designs: how to split rows across databases

The first decision is the shard key. It must be present in almost every query, it must keep related data together so common joins and transactions stay on one shard, and it must spread load evenly. Workspace or tenant id is ideal for collaborative SaaS, user id for consumer apps. A poor key forces scatter-gather queries, which hit every shard and, as Figma noted, add load comparable to having no sharding at all.

The second decision is logical versus physical shards. Always create far more logical shards than machines, so resharding means moving whole logical shards. Notion chose 480 because it divides evenly by many numbers, letting it grow from 32 hosts to 40 or 48 instead of being forced to double, as 512 would require. Instagram used several thousand logical shards mapped to far fewer servers.

The third decision is hash versus range placement. Figma hashes the shard key, which spreads rows evenly even when ids are sequential, at the cost of efficient range scans on the key.

The fourth decision is where routing lives. Application-level routing, used at Notion and Instagram, is a small library that maps key to logical shard to physical host. It is simple and fast, but every service must use it. A proxy that parses SQL, like Figma's DBProxy, centralises routing, can enforce which queries are allowed, and adds load shedding and observability, but it is a serious piece of software to build.

The fifth decision is ID generation, because a per-shard sequence gives duplicate ids across shards. Instagram's scheme is the classic answer, and it is small enough to hold in your head: a 64-bit id with 41 bits of milliseconds since a custom epoch, good for about 41 years, then 13 bits of logical shard id, then 10 bits of a per-shard sequence, allowing 1,024 ids per shard per millisecond. The ids sort by time and carry their shard inside them. Here is the same idea written as a Postgres function; it shifts the time left by 23 bits, adds the shard id shifted left by 10, and adds the sequence.

```sql
CREATE SEQUENCE shard_0042.id_seq;
CREATE FUNCTION shard_0042.next_id(OUT result bigint) AS $$
DECLARE
  epoch_ms bigint := 1704067200000;   -- custom epoch, 2024-01-01 UTC
  seq_id   bigint;
  now_ms   bigint;
  shard_id int    := 42;
BEGIN
  SELECT nextval('shard_0042.id_seq') % 1024 INTO seq_id;
  SELECT floor(extract(epoch FROM clock_timestamp()) * 1000) INTO now_ms;
  result := (now_ms - epoch_ms) << 23;
  result := result | (shard_id << 10);
  result := result | seq_id;
END;
$$ LANGUAGE plpgsql;
```

Postgres 18 also added a built-in `uuidv7()` function that produces time-ordered UUIDs, which keep index inserts local and are a good default when 128-bit keys are acceptable and you do not need the shard encoded in the id.

What sharding costs: no atomic transactions across shards unless you build them, no globally unique secondary indexes, schema changes that must run on every shard, and an ORM that does not understand any of it. Figma's list of still-unsolved problems after its first sharded table is exactly this list.

### Zero-downtime migrations with logical replication

Logical replication is how you split out a database, reshard, or do a major version upgrade without a maintenance window. The recipe:

1. Create the target databases with the schema, but create secondary indexes after the initial copy, not before. Notion found that this cut its sync time from three days to twelve hours.
2. On the source, create a publication for the tables you are moving. On the target, create a subscription. Postgres copies the existing rows, then streams every change.
3. Verify. Compare row counts and checksums on sampled ranges, and run dark reads: send a sample of real read queries to both sides and compare results.
4. Cut over per database: pause traffic in the pooler, wait until replication is fully caught up, point the pooler at the target, revoke application logins on the old database, and set up reverse replication from new to old so you can roll back. Then resume traffic.

```sql
-- on the source
CREATE PUBLICATION move_shards FOR TABLES IN SCHEMA shard_001, shard_002, shard_003;
-- on the target
CREATE SUBSCRIPTION move_shards
  CONNECTION 'host=old-db-07 dbname=app user=replicator'
  PUBLICATION move_shards;
```

Know the gaps. Logical replication does not replicate schema changes, so freeze DDL during a migration or apply it on both sides. It does not replicate sequence values, so set sequences on the target before cutover. Tables need a primary key or another replica identity for updates and deletes to replicate. And a replication slot that nobody is reading keeps WAL on the source forever, filling the disk, so set `max_slot_wal_keep_size` and monitor slots. Postgres 18 added `idle_replication_slot_timeout` to invalidate inactive slots automatically.

Recent releases made this much better. Postgres 17 added failover slots, logical replication slots synchronised to physical standbys so a subscriber can continue after the publisher fails over, using `sync_replication_slots` and the new `failover` option. It added `pg_createsubscriber`, which turns a physical standby into a logical replica, avoiding the slow initial copy on very large databases. And it made `pg_upgrade` preserve logical slots and subscription state, for upgrades from version 17 onwards. Postgres 18 made parallel streaming the default for new subscriptions and `pg_upgrade` now keeps planner statistics, so the first hours after an upgrade are no longer spent with bad plans.

How migrations fail: the initial copy is too slow for the write rate and never catches up, which is why Notion's 2021 migration used an audit log and a catch-up script instead of logical replication for its busiest table. Schema drift between source and target breaks replication mid-flight. Sequences start from one on the target and collide. And cutover without a rollback path turns a small bug into an outage.

## In the real world

### OpenAI: one primary, nearly fifty replicas, 800 million users

In January 2026, OpenAI published "Scaling PostgreSQL to power 800 million ChatGPT users". The architecture is deliberately unglamorous: one primary on Azure Database for PostgreSQL flexible server, in high-availability mode with a hot standby, and nearly fifty read replicas across multiple regions, serving millions of queries per second, mostly reads. Postgres load had grown more than ten times in a year.

The primary is not sharded. OpenAI judged that sharding existing workloads would mean changing hundreds of application endpoints and take too long. Instead, it moved shardable, write-heavy workloads to sharded systems such as Azure Cosmos DB, made new workloads default to sharded systems, and stopped adding new tables to the Postgres deployment. On the primary, it fixed application bugs that caused redundant writes, introduced lazy writes to smooth spikes, and rate-limited backfills.

Almost every technique in this doc appears in that post: PgBouncer cutting connection time from 50 to 5 milliseconds; a cache with a locking and leasing scheme so only one reader per missed key goes to Postgres; `idle_in_transaction_session_timeout` to protect autovacuum; high- and low-priority instance tiers; rate limits at four layers and the ability to block a single query digest; schema changes under a five-second timeout; and cascading replication in testing to go beyond a hundred replicas. Offloading reads also changed what a primary failure means: reads keep working, only writes fail, and so such an incident is no longer a SEV0.

The results OpenAI reports: replication lag near zero across nearly fifty replicas, client-side p99 latency in the low double-digit milliseconds, and five nines of availability. The honest caveat in the post is worth remembering too. OpenAI calls out MVCC write amplification, bloat and autovacuum tuning as real pain under heavy writes, and says it will keep exploring sharded Postgres or other distributed systems.

The lesson for you: a single Postgres primary can carry a staggering read-heavy load if you move writes away from it and treat every protective setting as part of the architecture.

### Figma: vertical partitioning, then horizontal sharding with a proxy

Figma's databases team described growth of almost a hundred times from 2020. In 2020 it ran a single Postgres database on AWS's largest physical instance. By late 2022 it had caching, read replicas and about a dozen vertically partitioned databases. Then single tables hit the wall: several terabytes and billions of rows each, with vacuum-related reliability problems and approaching the IOPS limit of Amazon RDS.

It evaluated CockroachDB, TiDB, Spanner and Vitess, and rejected them because a cross-store migration was risky and would throw away years of RDS Postgres expertise, with only months of runway. It rejected NoSQL because its data model depends on relational features. So it built horizontal sharding on top of RDS Postgres.

Three ideas make Figma's design worth studying. First, colos: groups of related tables that share a shard key, one of UserID, FileID or OrgID, and live together, so joins and full transactions within one key still work. Second, the split between logical and physical sharding. Before moving any data, Figma made the application read and write through Postgres views, each view a hash-range slice of a table, behind percentage-based feature flags with rollback in seconds. Load tests showed the overhead was minimal in most cases and under 10 percent in the worst. Only after the application behaved correctly against logical shards did it physically move data. Third, DBProxy, a Go service between the application and the connection pooler. It parses each query into an abstract syntax tree, a logical planner extracts the shard ids, and a physical planner maps them to databases and rewrites the query. It supports a deliberately limited subset of SQL, point and range queries and joins within a colo on the shard key, chosen from real production traffic to cover about 90 percent of common queries. Shadow frameworks predicted how live traffic would behave under candidate shard keys and compared reads through the views before anything was switched.

It took nine months to shard the first table end to end, shipped in September 2023. The failover caused about ten seconds of partial availability on primaries and none on replicas. Later, Figma replaced PgBouncer with PGKeeper, as described above.

### Notion: 480 logical shards, then a three-times expansion with no downtime

In October 2021, Notion described sharding its Postgres monolith. Database CPU spikes were waking on-call engineers, schema migrations had become unsafe, and most importantly, VACUUM was repeatedly stalling and the team feared transaction ID wraparound. It chose application-level sharding by workspace id, because every block belongs to exactly one workspace and users almost always work within one. Every table reachable from the `block` table was sharded.

It laid out 480 logical shards across 32 physical databases, 15 logical shards per database, each logical shard a Postgres schema. It sized this against constraints it set itself: at least 60 thousand IOPS, at most 500 gigabytes per table and 10 terabytes per physical database, over a two-year projection. Migration followed double-write, backfill, verify, switch. For double writes, it chose an audit log and catch-up script over logical replication, because logical replication struggled with the `block` table's write volume during the initial snapshot. The backfill ran for about three days on a 96-CPU `m5.24xlarge` machine. Verification sampled ranges and compared records, and dark reads fetched from both the monolith and the shards and logged mismatches, with verification written by different people from the migration code. The switch took a five-minute scheduled maintenance window. Its top lessons: shard earlier, aim for zero downtime, and use a combined primary key rather than a separate partition key.

By late 2022, load had grown again. Some shards exceeded 90 percent CPU at peak, many were near their provisioned IOPS, and the PgBouncer layer was hitting connection limits. In "The Great Re-shard", published July 2023, Notion described going from 32 databases to 96, taking each database from 15 logical schemas to 5. This time it used Postgres logical replication, three publications per old database each covering five schemas, and building indexes after the copy cut sync time from three days to twelve hours.

The PgBouncer problem is a great interview detail. About 100 PgBouncer instances each allowed up to 6 connections per shard, so 600 connections per shard. Pointing that same layer at three times as many shards would have tripled connections, and cutting per-shard limits too far caused query backlogs. So Notion split PgBouncer into separate clusters, one for unsharded databases and one per group of 24 shards across four groups, which also contained any PgBouncer problem to about a quarter of the fleet.

It validated with dark reads, comparing only queries that returned up to five rows, sampled, with a one-second pause before each dark read so replication could catch up, and saw near 100 percent equivalence. The cutover script ran per shard: pause traffic in PgBouncer, confirm replication had caught up, repoint PgBouncer, revoke logins on the old database and reverse replication for rollback, then resume. Users saw at most about a one-second spinner. Afterwards, peak CPU and IOPS hovered around 20 percent.

### Instagram: schemas as logical shards and IDs made inside Postgres

In an early Instagram engineering post, the team explained how it sharded Postgres with a small team. It created several thousand logical shards, each a Postgres schema containing every sharded table, mapped in application code to far fewer physical servers, so logical shards could move between servers without re-bucketing data.

For ids, it wanted time-sortable, 64-bit values with as few new moving parts as possible. It rejected UUIDs and similar application-generated ids because they need 96 bits or more and some do not sort by time, rejected Twitter's Snowflake service because it would add ZooKeeper and new servers, and rejected Flickr-style ticket databases as a potential write bottleneck and single point of failure. Instead it built the 41, 13 and 10 bit scheme described above as a PL/pgSQL function in each shard's schema, used as the column default, with the application reading the id back through `RETURNING`. It is one of the most copied designs in system design interviews, and it is a lovely example of solving a distributed problem with the boring tool you already have.

## Questions to sit with

Your API fleet scales from 20 to 80 pods during a launch and Postgres starts rejecting connections, even though CPU is at 40 percent. What is happening and what is the fix?
Answer: Each pod's own pool multiplies real connections past the server's limit, and each is a full Postgres process. Put a transaction-mode pooler like PgBouncer in front, size the real pool with Little's law, and keep per-pod pools small.

Autovacuum is running constantly on your biggest table, yet dead tuples keep rising and queries keep slowing. Name the first three things you check.
Answer: The oldest open transaction in `pg_stat_activity`, especially idle-in-transaction sessions; replication slots that are inactive or lagging; and replicas running long queries with `hot_standby_feedback` on. Any of these holds back the cleanup horizon so vacuum cannot remove dead rows.

A migration that adds a nullable column to a hot table took the whole product down for four minutes, even though adding a nullable column is instant. Why?
Answer: The `ALTER TABLE` waited in the lock queue behind a long-running query, and every normal query on that table queued behind the waiting ALTER. A short `lock_timeout` with retries would have made the migration step aside.

A user updates their profile and immediately sees the old version. Reads go to replicas. Give two fixes, one simple and one precise.
Answer: Simple: route that user's reads to the primary for a short window after a write. Precise: store the primary's WAL position after the write and only read from a replica whose replay position is at least that far.

Why did Notion pick 480 logical shards instead of 512, and why have logical shards at all?
Answer: Logical shards let you move whole shards between machines instead of re-bucketing rows. 480 divides evenly by many numbers, so the physical count can grow in small steps like 32 to 40 to 48, whereas 512 pushes you towards doubling.

Your cache cluster fails over and Postgres CPU jumps to 100 percent within seconds. What pattern from OpenAI's write-up prevents this?
Answer: A lock or lease per missing cache key, so only one request fetches from Postgres and repopulates the cache while others wait for that value, instead of every request hitting the database at once.

When would you tell a team not to shard yet, even though their primary is at 70 percent CPU?
Answer: When the load is mostly reads that replicas and caches can absorb, when a few expensive queries or ORM patterns account for most of the CPU, or when specific write-heavy workloads can move to another store. OpenAI serves hundreds of millions of users on one primary by doing exactly these things first.

## Practice

**Design exercise, 45 minutes.** Your agent platform stores runs, steps and tool-call logs in one Postgres. Steps are written at about 5 thousand rows per second, runs are read by the dashboard, and tool-call logs must be kept for 90 days. The primary is at 80 percent CPU and growing 15 percent a month. Design the next two years. A good answer must cover: connection pooling with pool sizes justified by Little's law; which reads go to replicas and how you handle read-your-writes for the run view; time partitioning of logs with a retention job that drops partitions; per-table autovacuum settings for the steps table; a guardrail set of timeouts per role; a shard key choice, tenant id or workspace id, with a logical shard count and reasoning; and a logical-replication migration plan with a rollback path. Pass check: you can state the primary's expected CPU after each step and the trigger that tells you to move to the next one. For a timed rep, Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to practise a similar design.

**Lab, 60 minutes.** In Docker, run Postgres 17 or newer and PgBouncer in transaction mode. Use `pgbench` with 500 clients against Postgres directly, then against PgBouncer with a pool of 20. Record transactions per second and average latency for both. Then open a transaction in a separate `psql` session and leave it idle, run an update-heavy `pgbench` script for five minutes, and watch `n_dead_tup` in `pg_stat_user_tables`. Pass check: you have numbers showing the pooled run matches or beats the direct run with far fewer server processes, and you can show dead tuples growing while the idle transaction exists and dropping after you set `idle_in_transaction_session_timeout` and vacuum.

**Lab, 45 minutes.** Set up logical replication between two Postgres containers for a table with a million rows. Create the target table without secondary indexes, let the copy finish, add indexes, then keep writing to the source while you perform a scripted cutover: pause writes, wait for the subscription's LSN to match the source, fix the sequence on the target, and switch the application. Pass check: a script compares row counts and a checksum of all rows on both sides after cutover and they match, and no inserted row has a duplicate id.

**Debug this incident.** At 2 am, writes on your main Postgres start failing with "database is not accepting commands that assign new transaction IDs to avoid wraparound data loss". Pass check: you explain what the error means, the exact steps to recover, including which sessions and slots to look for and that you must run a database-wide vacuum, and three preventive measures: alerting on `age(datfrozenxid)`, killing idle-in-transaction sessions, and monitoring for abandoned replication slots.

## Related docs

- [Distributed SQL and NewSQL](distributed_sql.md)
- [Database scaling](../database_scaling.md)
- [Caching](../caching.md)
- [Connection management](../requests/connection_management.md)
- [Backpressure and load shedding](../requests/backpressure_load_shedding.md)
- [Metastable failures and retry storms](metastable_failures_retry_storms.md)
- [CDC and stream processing](cdc_and_stream_processing.md)
- [ID generation](../data/id_generation.md)
- [Queueing theory](../requests/queueing_theory.md)
- [Postgres internals: storage](../../db/postgres_internals_1_storage.md)
- [Postgres internals: MVCC](../../db/postgres_internals_2_mvcc.md)
- [Postgres internals: EXPLAIN](../../db/postgres_internals_3_explain.md)
- [Postgres internals: replication](../../db/postgres_internals_4_replication.md)
- [OpenAI and ChatGPT case study](../case-studies/openai_chatgpt.md)
- [Figma case study](../case-studies/figma.md)

## Sources

- https://openai.com/index/scaling-postgresql/ — OpenAI, "Scaling PostgreSQL to power 800 million ChatGPT users", January 2026.
- https://www.figma.com/blog/how-figmas-databases-team-lived-to-tell-the-scale/ — Figma's horizontal sharding, colos, views and DBProxy.
- https://www.figma.com/blog/pgkeeper-building-the-bouncer-we-needed-for-postgres/ — Figma's PGKeeper replacement for PgBouncer.
- https://notion.com/blog/sharding-postgres-at-notion — Notion, "Herding elephants", October 2021.
- https://www.notion.com/blog/the-great-re-shard — Notion, "The Great Re-shard", July 2023.
- https://instagram-engineering.com/1cf5a71e5a5c — Instagram, "Sharding & IDs at Instagram".
- https://www.cs.cmu.edu/~pavlo/blog/2023/04/the-part-of-postgresql-we-hate-the-most.html — Pavlo and Zhang on Postgres MVCC costs.
- https://pgbouncer.org/config.html#max_prepared_statements — PgBouncer pool modes and defaults.
- https://www.postgresql.org/about/news/pgbouncer-1210-released-now-with-prepared-statements-2735/ — PgBouncer 1.21 prepared statement support.
- https://www.postgresql.org/docs/current/routine-vacuuming.html — vacuum, freezing and wraparound thresholds.
- https://www.postgresql.org/docs/current/runtime-config-vacuum.html — autovacuum parameter defaults.
- https://www.postgresql.org/docs/release/17.0/ — Postgres 17 release notes: failover slots, pg_createsubscriber, vacuum memory.
- https://www.postgresql.org/docs/current/release-18.html — Postgres 18 release notes: async I/O, vacuum changes, uuidv7, pg_upgrade statistics.
- https://www.postgresql.org/about/featurematrix/detail/logical-replication-slots-migrate-through-pg_upgrade-migrate — logical slots preserved through pg_upgrade.
