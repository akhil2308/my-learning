# Postgres Internals 2: MVCC and Locking

**Level 10 · The Vault · Session 11 · [INTERVIEW-CRITICAL]**

*Readers never block writers, because "update" secretly means "insert plus obituary".*

## In plain words

When you change a row in Postgres, it doesn't overwrite the old row. It writes a new copy and marks the old one as replaced. Each query looks at the table through a snapshot, a frozen idea of which changes had finished when it started, and sees only the copies that match that snapshot. So a long report can keep reading the old balance while a payment writes the new one, and neither waits for the other. The price is that old copies pile up, and a background cleaner called VACUUM has to remove them. This whole design is called Multi-Version Concurrency Control, or MVCC.

## Why it matters: the problem

Picture a FastAPI wallet service. Two requests arrive at the same moment to deduct 30 from account 7, which has a balance of 100. Your code does what feels natural: `SELECT balance`, compute 100 minus 30 in Python, then `UPDATE ... SET balance = 70`. Both requests read 100, both write 70, and one deduction simply vanishes. No error, no warning. That's a **lost update**, and it happens at Postgres's default isolation level.

Then there's the opposite failure. Someone leaves a `psql` session open inside a transaction over the weekend, or a LangGraph worker opens a transaction and then waits on a slow LLM call. That one idle transaction stops VACUUM from cleaning anything newer than its snapshot, across the whole database. Tables bloat, queries crawl, and in the worst case the cluster creeps towards transaction-ID wraparound.

MVCC explains both. It's why Postgres reads scale so well, why your read-then-write code races, which isolation level catches which bug, and why VACUUM is not optional hygiene but **the other half of the design**.

## How it works

Let's follow two sessions racing on the same statement: `UPDATE accounts SET balance = balance - 30 WHERE id = 7`.

Every row version, or tuple, carries two transaction IDs in its header. `xmin` is the transaction that created this version. `xmax` is the transaction that deleted or replaced it, and it's empty while the version is current.

**Step one, session A updates.** Session A is running as transaction 105. It finds the current version of row 7, version 1, with balance 100, `xmin` of 90 and an empty `xmax`. It stamps `xmax = 105` on version 1, and inserts version 2, with balance 70 and `xmin = 105`. Nothing is overwritten. A now holds the row lock on row 7, which any `UPDATE` takes implicitly, until it commits or rolls back.

**Step two, a reader arrives.** Meanwhile transaction 100, a long report that started earlier, selects row 7. Its snapshot says transaction 105 hadn't committed when the report began. So version 1 is still visible to it, and it reads 100. **No blocking, and no dirty read.** Visibility is worked out per tuple, roughly like this: was `xmin` committed and visible to my snapshot? Is `xmax` empty, uncommitted, or invisible to me? If both answers are yes, I see this version.

**Step three, session B tries the same update.** B has to lock the same row, so it **blocks** and waits for A. Readers don't block writers, but writers do block writers. A commits. Now there's a fork in the road, depending on isolation level.

Under **Read Committed**, the default, B re-fetches the latest committed version, version 2 with balance 70, and applies its own update to get 40. That's correct here, because the update is relative to the current value and it's one atomic statement. But split it into a `SELECT` and then an `UPDATE ... SET balance = 70 - 30` computed in app code, and B works from a stale read. That's the lost update, the database twin of a Python race condition.

Under **Repeatable Read**, B's snapshot covers the whole transaction and still shows version 1. Updating a row that changed underneath that snapshot raises `ERROR: could not serialize access due to concurrent update`. Your app must **retry the transaction**. Repeatable Read turns silent anomalies into loud errors.

*Pause here: Repeatable Read caught the conflicting update. Is it now fully safe?*

Not quite. It catches two transactions writing the same row, but not two transactions writing different rows based on what they both read. That's write skew, and only Serializable catches it. We'll get to it in the types section.

**Step four, the bill arrives through VACUUM.** Version 1 is dead once no running snapshot can see it any more. Autovacuum reclaims dead tuples, maintains the visibility map that index-only scans rely on ([session 10](postgres_internals_1_storage.md)), and, critically, **freezes** old tuples. Transaction IDs are only 32 bits, so they wrap around, and freezing marks old rows as "visible to everyone forever" so they never appear to be from the future. If freezing falls too far behind, Postgres protects itself by refusing to start new write transactions until you vacuum. That's an outage, and it has taken down real companies.

## The mental model

Think of a shared office whiteboard, the one where the team tracks how much budget is left. The rule is that nobody ever erases anything. To change the number, you cross out the old line, write your name next to the crossing-out, and write the new number below it with your name. That's `xmax` on the old version and `xmin` on the new one.

Anyone glancing at the board brings a note saying "I trust only changes signed by people who had finished before I looked." That note is the snapshot. So someone who started reading before you finished your edit still sees the old number, and nobody has to wait for anybody to read.

Two people who want to change the same line at the same time do have to queue: only one person can hold the marker for a line at once. That's the row lock.

Eventually the board fills up with crossed-out lines. A cleaner comes round and wipes away lines that nobody could possibly still be looking at. That's VACUUM. And if one colleague has been staring at the board since Monday with a very old note, the cleaner can't wipe anything newer than Monday. That's the long-running transaction pinning the vacuum horizon.

Where the analogy breaks: on a real whiteboard you'd see all the crossed-out lines at once. In Postgres, each query sees exactly one version per row, the one its snapshot allows, and never the history.

The diagram shows one heap page for account 7 with two versions. Version 1 has balance 100, created by transaction 90 and deleted by 105. Version 2 has balance 70, created by 105, with no `xmax`. They're linked by a ctid chain. Transaction 100, whose snapshot predates 105's commit, sees version 1. Transaction 110, which started after the commit, sees version 2. Transaction 105 wrote version 2 and holds the row lock. VACUUM will reclaim version 1 once it's invisible to every snapshot.

```mermaid
flowchart TD
    subgraph heap ["Heap page: account id=7"]
        V1["version 1: balance=100\nxmin=90 (created by txn 90)\nxmax=105 (deleted by txn 105)"]
        V2["version 2: balance=70\nxmin=105, xmax=∅"]
        V1 -. "ctid chain" .-> V2
    end
    subgraph txns ["Concurrent transactions"]
        T100["txn 100 (snapshot taken\nbefore 105 committed):\nsees version 1 → 100"]
        T110["txn 110 (after commit):\nsees version 2 → 70"]
        T105["txn 105: the UPDATE\nwrote v2, holds row lock"]
    end
    T100 --> V1
    T110 --> V2
    VAC["VACUUM: v1 dead & invisible\nto all snapshots → reclaim"] -.-> V1
```

## The types, from simple to deep

### The three isolation levels Postgres really has

**Read Committed** is the default. Each statement gets a fresh snapshot. It's the lowest-surprise level, and its signature anomaly is the lost update in read-then-write application code.

**Repeatable Read** takes one snapshot for the whole transaction. If you try to update a row that changed since your snapshot, you get a serialization error and must retry.

**Serializable** is Repeatable Read plus tracking of read and write dependencies between transactions. It aborts one transaction whenever the pattern couldn't have happened in some serial, one-at-a-time order.

Dirty reads, seeing another transaction's uncommitted data, don't exist in Postgres at any level. If you ask for Read Uncommitted, you get Read Committed in a trenchcoat.

### Fixing the lost update

There are three fixes, and they form the same hierarchy as in [threads, locks and queues](../fundamentals/concurrency/threads_locks_queues.md), one layer up. The best is an atomic conditional update: `UPDATE accounts SET balance = balance - 30 WHERE id = 7 AND balance >= 30`, then check how many rows were affected. Second is pessimistic locking with `SELECT ... FOR UPDATE`, which takes the row lock at read time so nobody else can change it before you write. Third is optimistic concurrency, `UPDATE ... WHERE version = :v`, which works well when contention is low; if zero rows changed, someone beat you and you retry.

### Write skew and Serializable

Write skew is when two transactions read overlapping data, each writes something different based on what it read, both commit, and the combined result breaks a rule that no serial order would allow. The classic example is two on-call doctors. The rule is that at least one must be on call. Each doctor's transaction reads "two doctors on call" and removes itself. Each wrote a different row, so there's no row conflict, and Repeatable Read lets both through. Now nobody is on call. Overlapping room bookings are the same shape.

Serializable catches this using Serializable Snapshot Isolation, or SSI, which tracks read-write dependencies between concurrent transactions and aborts one when it spots a dangerous cycle. It costs bookkeeping overhead and a retry rate. **Every Serializable app must have retry loops**, or it's just Repeatable Read with extra steps.

### Deadlocks

A deadlock is two transactions each waiting for a lock the other holds. A locks row 1 and then wants row 2. B locks row 2 and then wants row 1. Both wait forever, in theory. Postgres detects deadlocks rather than preventing them. After waiting `deadlock_timeout`, which defaults to one second, it walks the waits-for graph, finds the cycle, and aborts one victim with `ERROR: deadlock detected`, logging both queries. Prevention is boring and works: touch rows in a consistent order, for example `ORDER BY id` in the locking select or sorting your batch updates, keep transactions short, and never wait on external input or output, like an HTTP call or an LLM call, in the middle of a transaction.

### What blocks what

Plain reads never block behind writes, because the reader simply picks the older committed version. Writers block writers on the same row, until commit. And DDL like `ALTER TABLE` takes a heavy lock that blocks everything, reads included.

### VACUUM, the horizon, and wraparound

VACUUM can only remove a dead tuple once it's older than the oldest snapshot still running. That oldest snapshot is the horizon. A long-running transaction, even one that only reads, pins the horizon. Nothing younger than it can be vacuumed. Tables bloat, the visibility map decays, and wraparound pressure grows. **Long idle-in-transaction sessions are a cluster-wide hazard**, so set `idle_in_transaction_session_timeout`. An unconsumed replication slot can hold the horizon back in the same way.

## Opinions worth having

Stay on Read Committed, and add explicit locking where it matters. For the few read-then-decide-then-write flows, use `SELECT ... FOR UPDATE`, or a single atomic `UPDATE ... WHERE` with a rows-affected check. It's the lowest-surprise setup, and it's what your team already half-assumes.

Use Serializable when invariants span rows, like scheduling constraints, budget caps, or uniqueness-style rules across rows, and only if you're willing to build retries. When you'd be wrong: high-contention hot rows under SSI lead to abort storms. Redesign the data, with counters or queues, instead.

`SELECT ... FOR UPDATE SKIP LOCKED` is the job-queue cheat code. Workers grab unclaimed rows without all piling onto the same lock. Postgres as a queue is legitimate up to roughly a thousand jobs a second; past that, use a real queue, as in [event-driven Kafka](../system-design/data/event_driven_kafka.md).

Treat `idle in transaction` as an incident, not a smell. It blocks VACUUM globally. Alert on it from `pg_stat_activity`, and time it out.

Deadlock errors and serialization failures are retryable by design. Wrap write transactions in a bounded retry with jitter. Teams that don't do this end up "fixing" deadlocks by removing the very locking that made them correct.

Imagine it's 2 a.m. and a table that should be 5 gigabytes is 60. Autovacuum logs say it's running. You check `pg_stat_activity` and find a session from an analytics notebook, idle in transaction since Friday afternoon. Kill it, and the next vacuum pass can finally reclaim the space.

*Pause here: why would a transaction that only reads cause bloat?*

Because its snapshot might still need to see old versions, so VACUUM isn't allowed to remove anything that snapshot could see. Reading is free for locks, but not for cleanup.

## Interview questions

**How does MVCC work in Postgres?**
Each row has versions stamped with `xmin` and `xmax`. Snapshots filter which versions you can see. Readers never block writers, and VACUUM reclaims dead versions. The senior add: name the cost unprompted, which is bloat, vacuum work and wraparound. MVCC is a trade, not magic.

**Explain isolation levels and what Postgres actually gives you.**
Read Committed takes a snapshot per statement, so lost updates are possible in read-then-write app code. Repeatable Read takes a snapshot per transaction and raises serialization errors on conflict, so you retry. Serializable uses SSI to catch write skew, at the cost of a retry rate. Postgres has no dirty reads at any level; Read Uncommitted is Read Committed in a trenchcoat.

**Two requests decrement the same inventory row. What can go wrong at each level, and what's the fix?**
Walk through the race. The fixes are an atomic conditional update with a rows-affected check, which is best, `FOR UPDATE`, which is fine, or an optimistic `WHERE version = :v`, which is good for low contention. Bonus: if it's really a work queue, `SKIP LOCKED`.

**What is write skew?**
Two transactions read overlapping data, each writes based on what it read, both commit, and the combined result violates an invariant no serial order would allow. On-call doctors, overlapping bookings. Repeatable Read misses it; Serializable catches it through dependency tracking.

**Why is a transaction that's been open for six hours dangerous even if it only reads?**
Its snapshot pins the vacuum horizon. Dead tuples everywhere become unreclaimable, which means bloat, a decaying visibility map, and wraparound pressure. And any locks it holds age like milk.

## Practice rep

Sixty minutes, pass or fail. Use the same container as session 10. Open **two `psql` sessions side by side**, call them A and B, and produce each phenomenon on demand.

1. **MVCC visibility.** In A, run `BEGIN; UPDATE accounts SET balance=70 WHERE id=7;` and don't commit. In B, run a `SELECT`; it must still see 100, without blocking. Commit A, and B now sees 70. Then run `SELECT xmin, xmax, ctid FROM accounts WHERE id=7` before and after, to expose the version machinery.
2. **Lost update.** At Read Committed, script the app-style sequence, a `SELECT balance`, a computation, then `UPDATE ... SET balance = <computed>`, interleaved across A and B so that one decrement vanishes. Then fix it twice: once with `FOR UPDATE`, and once with an atomic `UPDATE ... SET balance = balance - 30 WHERE balance >= 30` plus a rows-affected check.
3. **Serialization failure.** Repeat the race under `BEGIN ISOLATION LEVEL REPEATABLE READ` and capture the `could not serialize` error.
4. **Deadlock.** A locks row 1 then row 2; B locks row 2 then row 1, using `SELECT ... FOR UPDATE` with a sleep in between. Capture `deadlock detected` and identify the victim. Then show that the ordering fix, where both lock with `ORDER BY id`, makes it impossible across five attempts.

**Pass:** all four phenomena reproduced, and fixed where applicable, with the exact error messages and the `xmin` and `xmax` observations pasted into an `mvcc_lab.md` log. You can say in one sentence each why the fix works.

**Fail:** any phenomenon you couldn't summon on demand. If you can't cause it, you don't control it.

## Self-check

1. Where does Postgres store the information that decides whether a row version is visible to your query?
2. Why doesn't a plain `SELECT` ever block behind an `UPDATE`, and what does block?
3. What's the difference between how Read Committed and Repeatable Read handle updating a row that changed since your snapshot?
4. Give the write-skew example and say which isolation level is the first to stop it.
5. Autovacuum is "keeping up", but a table is still ballooning with dead tuples. Name the two usual suspects.

---

<details><summary>Answers</summary>

1. In the heap tuple header: `xmin`, the creating transaction, and `xmax`, the deleting or updating transaction, evaluated against your snapshot plus commit status. Notably not in indexes, which is why heap visits and the visibility map exist.
2. MVCC: the reader's snapshot simply selects the older committed version, so no lock is needed. Blocking happens writer against writer on the same row, with the row lock held until commit, and with DDL like `ALTER TABLE` against everything.
3. Read Committed waits for the lock, then re-reads the newest committed version and proceeds, because its snapshot is per statement. Repeatable Read keeps its transaction snapshot and raises a serialization error instead, pushing correctness to your retry logic.
4. Two doctors each read "two doctors on call", and each removes themselves. Both commit, and nobody is on call, which no serial order allows. Neither transaction's write touched a row the other wrote, so Repeatable Read passes it. **Serializable**, through SSI, detects the dangerous read-write dependency cycle and aborts one.
5. First, a long-running or idle-in-transaction session pinning the horizon: vacuum runs, but can't remove tuples younger than the oldest snapshot. Second, autovacuum thresholds or cost limits that are too conservative for this table's churn, so it's "running" but throttled or infrequent for that table; tune the per-table `autovacuum_vacuum_scale_factor` and cost settings. Also acceptable: an unconsumed replication slot holding the horizon back.

</details>

## Related

- Previous: [Postgres Internals 1: Storage and B-trees](postgres_internals_1_storage.md)
- [Threads, locks and queues](../fundamentals/concurrency/threads_locks_queues.md)
- [Event-driven Kafka](../system-design/data/event_driven_kafka.md)
