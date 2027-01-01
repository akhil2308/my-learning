# Postgres Internals 4: WAL, Replication and Pooling

**Level 10 · The Vault · Session 13 · [INTERVIEW-CRITICAL]**
*Pairs with `../system-design/database_scaling.md` (the design ladder) — this is the mechanics underneath it.*

*Everything durable is a log first. Everything scalable is a lag trade.*

## In plain words

Before Postgres changes any actual data, it writes a note describing the change into a log, and makes sure that note is safely on disk. That log is the real source of truth. If the server crashes, Postgres replays the log to rebuild whatever was lost from memory. Copies of the database on other machines, called replicas, stay up to date by receiving the same log and replaying it too. Because they receive it a little later, they're always slightly behind. Most of what this session covers is about living with that "slightly behind", and about the fact that Postgres connections are expensive, so you need a pooler in front of it.

## Why it matters: the problem

Picture your agent platform on Kubernetes. Forty API pods, each with a SQLAlchemy pool of 50 connections, all pointing at one Postgres primary. That's 2,000 connections, and each one is a separate operating-system process on the database server. The database spends more time juggling processes than running queries. That's the pooling problem.

Now add a read replica to take load off the primary. A user saves an agent configuration, the next request reads it from the replica, and the save isn't there yet. The user thinks it failed and saves again. That's replica lag, and the read-your-own-writes problem.

Then one night the primary's node dies. Something has to notice, pick a replica, promote it, and make sure the old primary can never come back and keep accepting writes. And with asynchronous replication, the last few hundred milliseconds of commits that users were told succeeded may simply be gone.

All of this comes from one idea, the write-ahead log, and every scaling choice on top of it is a trade between durability, latency and lag.

## How it works

Let's follow one `COMMIT`, then a primary failure, end to end.

**Step one, the commit.** Your transaction changes pages in `shared_buffers`, Postgres's memory cache, and at the same time describes each change as a record in the WAL, the write-ahead log. When you `COMMIT`, Postgres forces the WAL to disk with `fsync`. That's the moment your data becomes durable. **Commit durability is the WAL flush, and nothing else.** The data pages themselves may stay dirty in memory for minutes. If the box dies, recovery replays the WAL from the last checkpoint, which is a periodic point where all dirty pages were written out. Two consequences follow. Commit latency is roughly WAL flush latency. And when disks or virtual machines lie about `fsync`, acknowledging a write before it's really durable, that's how databases lose data "impossibly." Crash recovery, replication, and point-in-time recovery, or PITR, are all the same thing underneath: replay the WAL.

**Step two, streaming.** Processes called WAL senders stream those records to replicas, which replay them continuously. This is physical replication: byte-level page changes, so the replica is an exact copy. There's also **logical replication**, which decodes the WAL into row changes. That works across Postgres versions, for selected tables, and for change data capture, which connects to the outbox pattern in [distributed transactions](../system-design/data/distributed_transactions.md).

**Step three, the asynchronous reality.** By default replication is asynchronous. The replica applies a record maybe 20 to 500 milliseconds later, or minutes later under heavy writes, or when long queries on the replica conflict with replay. Any read that hits the replica in that window sees the past. That's the read-your-own-writes problem your stack already routes around, covered in [consistency models](../system-design/data/consistency_models.md). Measure lag in both bytes and seconds: `pg_stat_replication` on the primary, and `pg_last_wal_replay_lsn()` on the replica. An LSN, or Log Sequence Number, is simply a position in the WAL.

**Step four, the primary dies.** Postgres has no built-in failover. A tool like Patroni does it. Patroni's health checks fail, and it makes a decision through a distributed lock held in etcd, which is Raft in your stack, as in [consensus and coordination](../system-design/data/consensus_and_coordination.md). It picks the most caught-up replica, promotes it with `pg_promote`, and repoints the service endpoint or virtual IP.

*Pause here: the old primary wasn't actually dead, just cut off from the network. What happens when it comes back?*

If nothing stops it, it keeps accepting writes while the new primary does too. Two of those things must be true or you'll be famous.

The first is **fencing**. The old primary, if merely partitioned rather than dead, must be prevented from accepting writes. Otherwise you get **split-brain**: two primaries, two diverging WAL histories, and a merge that no tool will do for you. This is why Patroni demotes a primary that loses its lease in the distributed configuration store, which is the lease-plus-fencing-token argument from the fencing doc.

The second is the **lost tail**. With asynchronous replication, commits that were acknowledged to users during the last lag window existed only on the dead primary. Your Recovery Point Objective, or RPO, meaning how much data you can lose, is above zero by construction. If the business can't accept that, set `synchronous_commit=on` with `synchronous_standby_names`. Now a hiccup on the standby stalls **every commit** on the primary, so you run two or more synchronous standbys with a quorum, like `ANY 1 (...)`, to win back some availability.

**Step five, meanwhile, connections.** Every Postgres connection is a forked backend process, costing a few megabytes plus scheduling overhead; around 500 is already generous. Two thousand app connections means two thousand processes contending. Pools in asyncpg or SQLAlchemy help per app instance, but 40 pods times a pool of 50 is still 2,000. **pgbouncer** in transaction mode multiplexes: a server connection is lent out for one transaction and handed back at commit, so ten thousand client connections can ride on about 50 server connections.

**Step six, partitioning.** When single tables get unwieldy, you partition them, for example `PARTITION BY RANGE (created_at)`, monthly. The planner prunes to the relevant partitions, so `WHERE created_at > now() - '7 days'` touches only one or two. Autovacuum works on human-sized chunks. And retention becomes `DROP TABLE events_2024_01`, which is instant and leaves no bloat, instead of a week-long `DELETE` plus vacuum.

## The mental model

Think of a bank branch's paper ledger in the age before computers.

Every transaction is first written into a bound journal, in ink, in order. Only later does a clerk update the individual customer cards in the filing cabinet. If the cabinet catches fire, you can rebuild every card from the journal. The journal is the WAL, the cards are data pages, and the moment the ink is dry is the commit. The clerk's periodic "all cards are up to date as of this page" bookmark is the checkpoint.

Head office keeps copies by receiving photocopies of the journal pages every so often, which they then apply to their own cards. That's streaming replication. Because the photocopies arrive by courier, head office is always a little behind, which is replica lag. If the branch burns down, whatever was written since the last courier is gone: the lost tail. Insisting the courier confirm receipt before you tell a customer "done" is synchronous replication, and it means a stuck courier stops all business at the branch.

If the branch manager goes missing, head office appoints a new manager. But if the old one turns up and keeps stamping receipts, you have two branches writing two different journals. Taking away the old manager's stamp is fencing.

The pooler is the teller window. Hundreds of customers queue in the lobby, but there are only a handful of tellers. Each customer gets a teller for one transaction and then goes back to the queue. That's fine, unless a customer expected the same teller to remember them from last time. That's session state breaking under transaction pooling.

Where the analogy breaks: a real courier delivers batches, while Postgres streams continuously, so lag is usually milliseconds, not hours. And head office's copy is byte-for-byte identical, not re-typed.

The diagram shows the primary, where a `COMMIT` goes to WAL append and `fsync`, which is where durability happens, and data pages are written later at checkpoints. The WAL streams asynchronously to replica 1, labelled with lag from a tenth of a second to unbounded, and synchronously to replica 2, where commit waits for an acknowledgement. The app sends writes through pgbouncer, which squeezes ten thousand client connections into 50 server connections, and sends lag-tolerant reads to replica 1. Patroni, backed by etcd or Consul, health-checks everything, promotes a replica, and fences the old primary.

```mermaid
flowchart LR
    subgraph primary ["Primary"]
        TXN["COMMIT"] --> WAL["WAL append + fsync\n(durability happens HERE)"]
        WAL -.->|"later, checkpoints"| PAGES["data pages"]
    end
    WAL -- "stream (async)" --> R1["replica 1\nreplay WAL\n⚠ lag: 0.1s–∞"]
    WAL -- "stream (sync: commit\nwaits for ack)" --> R2["replica 2"]
    APP["app"] -- writes --> PB["pgbouncer\n10k client conns →\n50 server conns"] --> primary
    APP -- "reads that tolerate lag" --> R1
    PAT["Patroni + etcd/consul:\nhealth-check, promote,\nfence old primary"] -.-> primary & R1 & R2
```

## The types, from simple to deep

### Asynchronous versus synchronous replication

**Asynchronous** is the default. Commits are fast because they don't wait for any replica. You pay with replica lag, meaning stale reads, and a data-loss window on failover. **Synchronous** means a commit waits for the standby to confirm. You lose no acknowledged data, an RPO of zero, but commit latency now includes the round trip to the standby, and if the standby is down or cut off, commits on the primary hang. You've coupled your availability to the standby's. The standard mitigation is quorum syntax, like `ANY 1 (s1, s2)`, with multiple candidates, plus monitoring, plus a documented decision to degrade to asynchronous in an emergency. Frame it in interviews as a triangle of RPO, RTO, which is Recovery Time Objective or how long you're down, and latency, and name numbers.

### Physical versus logical replication

Physical replication ships page-level byte changes, so the replica is an exact copy of the whole cluster, on the same major version. Logical replication ships decoded row changes. Reach for it to replicate selected tables, to replicate across versions during an upgrade, or to feed change data capture.

### pgbouncer's pooling modes

pgbouncer has three modes. **Session** mode gives a client a server connection for its whole session. Semantics are perfect, but you're back to the original problem of one backend per client. **Transaction** mode lends a server connection for one transaction at a time, and it's the production default. **Statement** mode lends one per statement, and it breaks even more, because it doesn't allow multi-statement transactions at all.

The tax of transaction mode is that anything that assumes a session breaks. Session-level prepared statements break, `SET` of configuration parameters breaks, advisory locks break, and `LISTEN/NOTIFY` breaks. The reason is simple: the client's next transaction may run on a different backend process, which never saw the `PREPARE` or the `SET`. Modern drivers mostly cope, and pgbouncer 1.21 and later supports protocol-level prepared statements. Stateless-per-transaction apps, which is the Kubernetes norm, never relied on session state anyway. But you must know which mode you run.

### Partitioning, and what it isn't

Declarative partitioning splits one logical table into many physical tables behind one name, by range, list or hash. Reach for it when one table has become unwieldy, especially append-heavy time-series tables. You get partition pruning, vacuum on manageable chunks, and instant retention by dropping old partitions. The costs: every unique constraint must include the partition key, and queries that span partitions fan out across them. It is **not** sharding. It's still one server. When write volume outgrows the box, that's sharding, a different doc and a different life.

### Failover orchestration

Failover is detection, a consensus-backed promotion, fencing of the old primary, and rerouting clients. Patroni with an etcd lease is the real-world mechanism when self-hosted; otherwise your cloud's managed failover. The hard parts, which are lease management, fencing and promoting exactly one replica, are consensus problems.

## Opinions worth having

Run asynchronous replication with honest lag handling. Route only lag-tolerant reads to replicas, and pin reads that follow a write to the primary for a short while. Choose synchronous only for genuinely can't-lose-a-row flows, and then budget for the latency and the extra standby. Most teams that claim "we need sync" actually need an idempotent retry.

pgbouncer in transaction mode is table stakes for Kubernetes deployments. Pods churn, pools multiply, and Postgres processes don't scale. Put it beside the database, or use RDS Proxy or something similar, keep `max_connections` low, around 100 to 200, and treat "pool exhausted" as backpressure, not as a reason to raise the cap. [Queueing theory says hi](../system-design/requests/queueing_theory.md).

Never hand-roll failover. Use Patroni or the cloud's managed failover. Your bash script will solve the consensus problem wrong on the night it matters.

Partition by time from day one on append-heavy tables: events, logs, messages. Retrofitting partitioning onto a two-terabyte live table is a project. Starting with it is a line of DDL.

Where this breaks: multi-region active-active writes. Physical replication can't do it, because there's a single WAL timeline. That needs logical replication with conflict handling, or a distributed SQL engine, or, usually, accepting a single write region, as in [multi-region disaster recovery](../system-design/resilience/multi_region_dr.md).

Imagine it's 2 a.m. and every write to your primary is hanging, while reads are fine. CPU is idle. The cause is the synchronous standby: its node was drained for a Kubernetes upgrade, and with a single name in `synchronous_standby_names`, every commit is waiting for an acknowledgement that will never come. That's why you run quorum with two or more standbys.

*Pause here: you set `synchronous_commit=on` to guarantee no data loss. Did you also just guarantee more downtime?*

With a single synchronous standby, yes. You traded RPO for availability. Quorum commit is how you get most of both.

## Interview questions

**How does Postgres not lose your data on a crash?**
The WAL is written before the data, and flushed with `fsync` at commit. Recovery replays the WAL since the last checkpoint. Senior garnish: commit latency is WAL flush latency, and checkpoints trade recovery time against input and output spikes.

**Asynchronous versus synchronous replication: what's the real trade?**
Asynchronous: RPO equals the lag window, and replicas serve stale reads. Synchronous: RPO of zero, but commit latency adds the standby round trip, and a dead standby can halt writes, so you use quorum-style `ANY 1` across two or more standbys. Frame it as the RPO, RTO and latency triangle, and name numbers.

**Walk me through a failover, including what goes wrong.**
Detection, then a consensus-backed promotion, then fencing the old primary, then rerouting clients. Name split-brain and the asynchronous lost tail explicitly, and mention Patroni with an etcd lease as the real-world mechanism.

**Why pgbouncer if my ORM already pools?**
Pools multiply per pod, and Postgres backends are processes. Transaction-mode multiplexing collapses ten thousand client connections to dozens of backends. Then volunteer the gotchas, session state, prepared statements and advisory locks, because that's the part that proves production experience.

**When partitioning versus sharding?**
Partitioning is one node with planner pruning, instant retention drops and sane vacuuming; it solves big-table problems. Sharding is many nodes; it solves big write volume or big dataset problems, and imports routing, rebalancing and cross-shard pain. Say "partition first, shard when the box runs out", and defend it.

## Practice rep

Sixty minutes, pass or fail. Use Docker Compose to run a primary, a replica, and pgbouncer. The Bitnami PostgreSQL images used to make streaming replication about ten lines of environment variables; Bitnami changed its free image catalogue in 2025, so check that the image you pick is still published, or set up replication on the official `postgres` image with `pg_basebackup` instead.

1. **See the WAL.** Run `SELECT pg_current_wal_lsn()`, write ten thousand rows, and watch the LSN advance. On the replica, run `SELECT pg_last_wal_replay_lsn(), now()-pg_last_xact_replay_timestamp()` and record the lag.
2. **Make lag visible.** Write on the primary and immediately read on the replica in a loop until you catch a stale read. If it's too fast to catch, add load with `pg_sleep`, or set `recovery_min_apply_delay` on the replica to hold back replay. Record the staleness you observed.
3. **Failover drill.** Kill the primary container, promote the replica with `pg_ctl promote` or `pg_promote()`, point a client at it, and prove writes work. Write down which committed-but-unreplicated rows would have been lost. Engineer one: commit with the replica paused, then kill the primary.
4. **pgbouncer modes.** Through transaction mode, demonstrate one thing that works, plain transactions from 100 concurrent clients over 5 server connections, shown with `SHOW POOLS`. And one thing that breaks, such as a session-level `SET application_name`, or advisory lock visibility across "the same" connection.

**Pass:** lag numbers recorded; a stale read caught; a successful promotion with a written sentence on the exact data-loss window; and the pgbouncer works-and-breaks pair demonstrated with output pasted. All four go in a `replication_lab.md` log.

**Fail:** failover "worked" but you can't say what was lost and why, or you can't explain the pgbouncer breakage mechanism.

## Self-check

1. At the moment `COMMIT` returns, what is guaranteed to be on disk, and what isn't?
2. Why can a synchronous standby reduce availability, and what's the standard mitigation?
3. What is fencing, and what specifically goes wrong in a failover without it?
4. Why does pgbouncer's transaction mode break session-level prepared statements, and why doesn't that break most modern apps?
5. Your `events` table needs 13-month retention. Compare a monthly `DELETE WHERE created_at < ...` with dropping partitions, in terms of what you learned in sessions 10 and 11.

---

<details><summary>Answers</summary>

1. Guaranteed: the transaction's WAL records, flushed with `fsync`. Not guaranteed: the data pages themselves. They sit dirty in `shared_buffers` until a checkpoint or the background writer flushes them, and recovery rebuilds them from the WAL.
2. With `synchronous_standby_names`, every commit waits for the standby's acknowledgement, so a standby that's down or partitioned makes commits on the primary hang. Mitigation: multiple candidates with quorum syntax, like `ANY 1 (s1, s2)`, monitoring, and a documented decision to degrade to asynchronous in emergencies.
3. Fencing is guaranteeing that the demoted primary can't serve writes: kill it, block it, or revoke its lease or virtual IP. Without it, a partitioned-but-alive old primary keeps accepting writes while the new one does too. That's split-brain: two divergent WAL histories, no automatic merge, and manual data surgery.
4. The client's next transaction may run on a different backend process, which never saw the `PREPARE` or `SET`. Modern drivers and pgbouncer negotiate protocol-level prepared statements, or re-prepare per connection, and stateless-per-transaction apps, the Kubernetes norm, never relied on session state anyway.
5. `DELETE` writes an `xmax` on every row, as in session 11: millions of dead tuples, massive WAL and replication traffic, vacuum debt and index bloat, for days. Dropping a partition, with `DROP TABLE` on it, optionally after `ALTER TABLE ... DETACH PARTITION`, unlinks a physical table: instant, almost no WAL, zero bloat, and its indexes vanish with it. You time-partition append-heavy tables precisely to earn this.

</details>

## Related

- [Database scaling](../system-design/database_scaling.md)
- [Consistency models](../system-design/data/consistency_models.md)
- [Consensus and coordination](../system-design/data/consensus_and_coordination.md)
- [Distributed transactions](../system-design/data/distributed_transactions.md)
- [Multi-region disaster recovery](../system-design/resilience/multi_region_dr.md)
- Previous: [Postgres Internals 3: Reading EXPLAIN ANALYZE](postgres_internals_3_explain.md)
