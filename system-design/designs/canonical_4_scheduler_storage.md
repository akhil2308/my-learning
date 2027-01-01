# Canonical Design 4: Distributed Job Scheduler + Object Storage

**Level 13 · The Arena · Session 26 · [INTERVIEW-CRITICAL]**

*One is "exactly-once under crashes". The other is "metadata is the database; bytes are the easy part".*

## In plain words

A job scheduler runs work later: "send this reminder at 9:00", "retry this webhook in five minutes", "run the nightly report". Many workers share the jobs, so the hard part is making sure each job runs, runs on time, and doesn't accidentally run twice when a worker crashes or freezes halfway. Object storage is a giant file cupboard like Amazon S3 or Dropbox: you put a file in under a name and get it back later, even if it's huge and even if disks fail. The surprising insight is that storing the bytes is the easy part. The hard part is the small index that says which bytes make up which file. Both designs are boring components plus sharp guarantees, and the senior move is to *state the guarantee first*, then show the mechanism that earns it.

## Why it matters: the problem

You've probably lived the scheduler problem already. Picture a fleet of Python workers on Kubernetes processing a `jobs` table in Postgres. A worker picks up "charge customer 7 for their subscription", calls the payment API, and then gets OOM-killed, terminated for running out of memory, before it marks the job done. Was the customer charged? If you re-run the job, you might charge them twice. If you don't, you might never charge them. Now a nastier version: the worker doesn't die, it freezes for 90 seconds in a garbage-collection pause. The system assumes it's dead and gives the job to another worker. Then the first worker wakes up and finishes too. Two workers, one job, two charges.

Meanwhile a partner's webhook endpoint goes down, and two million webhook retries pile up in the same worker pool as your billing jobs. Billing starts running hours late, and nothing alerts, because technically every job is "pending".

Object storage has its own version. A user uploads a 2-gigabyte video over a hotel's Wi-Fi, and the connection dies at 70 percent. You must never end up with a "file" that is 70 percent of a video and looks complete. And across a hundred petabytes of disks, some disk somewhere is silently flipping a bit every day. You need to notice before a customer does.

These show up everywhere: delayed jobs, cron at scale, retry queues, workflow engines, and every S3-compatible or Dropbox-style storage system. The interview for each comes down to a few guarantees.

For the **job scheduler**, the whole interview is four guarantees: don't lose jobs, with a durable enqueue; don't run twice, with a lease plus fencing; don't run late invisibly, with a timeliness target and a lag metric; and don't let one bad job starve the rest, with isolation and a dead-letter queue. Everything else is bookkeeping.

For **object storage**, you split the system in two on purpose. A **metadata service** is the hard, consistent, small part: names, versions and chunk maps. **Blob storage** is the easy, huge, dumb part: immutable chunks on many disks, replicated or erasure-coded.

## How it works

### The scheduler: one job, from submit to done

A producer calls `submit(job, run_at)` for "send reminder to user 42 at 9:00". The scheduler inserts a row into the `jobs` table with status pending and the run time, and commits that **before** acking the producer. Once the producer hears "ok", the job can't be lost.

At 9:00, several poller processes are all competing for due jobs. One of them runs a claim query that grabs up to a hundred pending jobs whose run time has passed, skipping any rows another poller has already locked. For each claimed job it sets the status to leased, sets a lease expiry 60 seconds from now, and increments the attempt counter. It dispatches the job to the right worker pool. The worker executes the job, which must be idempotent, and then acks, marking the job done.

If the worker crashes, nobody acks. The lease expiry passes, a reaper process flips the job back to pending, and another poller re-claims it. If the job keeps failing, after N attempts it moves to a dead-letter queue and a human gets alerted.

### Object storage: one upload, from PUT to GET

A client uploads `video.mp4`, 2 gigabytes. The chunker splits it into 8-megabyte chunks and computes each chunk's SHA-256 hash, which becomes that chunk's identity. Each chunk is written to blob nodes as an immutable object, either as three replicas or as erasure-coded shards, spread across different failure domains such as racks or availability zones. Only after every chunk is safely stored does the client commit one metadata record: key `video.mp4`, new version, ordered list of chunk IDs. **That commit, done last, is the atomic PUT.**

On a GET, the service reads the metadata record to find the chunk list, then fetches the chunks from the blob nodes, re-hashing each one to check it isn't corrupt.

## The mental model

Think of a large warehouse with a dispatch office on one side and storage shelves on the other.

The **dispatch office is the scheduler**. Jobs are slips pinned to a board, each with a time on it: that's the `jobs` table. Workers walk up, take slips that are due, and sign them out for 60 minutes on a clipboard. That's the claim with a lease. If two workers reach for the board at once, each just takes slips the other hasn't touched, rather than queueing behind each other; that's SKIP LOCKED. If a slip isn't returned before its sign-out runs out, a supervisor puts it back on the board; that's the reaper. Every time a slip is signed out, it gets a fresh stamp with a higher number, and the loading dock only accepts work carrying the latest stamp. So a worker who wandered off and comes back late with old paperwork is turned away. That's the fencing token. Separate boards for separate departments mean a flood of webhook slips can't bury the billing slips; those are bulkheads. And a slip that has failed five times goes to the manager's tray instead of back on the board; that's the dead-letter queue.

The **shelves are object storage**. Crates hold the actual goods, the chunks. Each crate is labelled with a fingerprint of its exact contents, the content hash, so identical crates are stored once and a damaged crate is obvious because its contents no longer match its label. The **catalogue cards** in the front office are the metadata: each card says "item video.mp4, version 3, is crates A, B, C in that order". An item only exists once its card is filed, and the card is filed last. Crates no card points to are swept up eventually.

Where the analogy breaks: physical crates with identical contents don't merge into one, and there's no physical equivalent of erasure coding, where a few "parity" crates let you rebuild any missing ones by arithmetic. Also, the warehouse supervisor can see a worker who's asleep; your scheduler can't tell a dead worker from a paused one, which is exactly why fencing exists.

The diagram has two parts. The top part is the job scheduler. A submit call with a job and run time writes to the jobs table, holding status, run time and attempts, which is durable before the ack. Several competing pollers select due jobs with FOR UPDATE SKIP LOCKED and lease them for 60 seconds, then dispatch them to worker pools isolated per queue. A worker executes, idempotently, and acks. If it crashes, the lease expires and the job is re-claimed. After N failures, it goes to the dead-letter queue. The bottom part is object storage. A 2-gigabyte PUT goes to a chunker that cuts 8-megabyte chunks whose ID is the SHA-256 of their content. Chunks go to blob nodes as immutable chunks, three replicas or erasure-coded 8 plus 4, across failure domains. The chunker also feeds the consistent metadata database, mapping key to version to chunk IDs, and that commit, done last, is the atomic PUT. A GET reads metadata first, then the blob nodes.

```mermaid
flowchart TD
    subgraph sched ["Job scheduler"]
        SUB["submit(job, run_at)"] --> JT["jobs table/log:\nstatus, run_at, attempts\n(durable BEFORE ack)"]
        TICK["pollers (N, competing):\ndue jobs FOR UPDATE\nSKIP LOCKED → lease 60s"] --> JT
        TICK --> Q["dispatch → worker pools\n(per-queue isolation)"]
        Q --> W["worker: execute\n(idempotent!) → ack"]
        W -- "crash: lease expires\n→ re-claimed" --> JT
        W -- "N failures" --> DLQ["dead-letter queue"]
    end
    subgraph store ["Object storage"]
        PUT["PUT video.mp4 (2GB)"] --> CH["chunker: 8MB chunks\nid = sha256(content)"]
        CH --> BS["blob nodes: immutable chunks\n3× replicas or EC(8+4)\nacross failure domains"]
        CH --> MD["metadata DB (consistent):\nkey → version → [chunk ids]\ncommit LAST = the atomic PUT"]
        GET["GET"] --> MD --> BS
    end
```

## The design, layer by layer

### Design A: job scheduler ("run this at 9:00", "retry this webhook", "nightly at scale")

**Layer 1: requirements, guarantee first.** You need one-shot delayed jobs and recurring crons. Scale: about 10,000 enqueues a second, and a million jobs coming due per minute at peak. Per-queue priorities. A job service level objective, or SLO: each job starts within some number of seconds of its due time. And the semantic, stated up front: **at-least-once execution with idempotent handlers**, which gives you exactly-once *effect*. [You have a whole doc on why](../data/idempotency_retries.md).

**Layer 2: durable enqueue.** The enqueue is a plain insert of id, queue, payload, run time and a pending status, committed before you ack the producer. Recurring crons are just rows that, when they complete, insert their next occurrence. You materialize the next fire time instead of evaluating cron expressions at query time.

**Layer 3: the claim, where correctness lives.** Many pollers race for due jobs. Here is the claim query each poller runs; it atomically picks a batch of due jobs nobody else holds and leases them.

```sql
UPDATE jobs
SET status = 'leased',
    lease_until = now() + interval '60 seconds',
    attempts = attempts + 1
WHERE id IN (
    SELECT id FROM jobs
    WHERE status = 'pending' AND run_at <= now()
    ORDER BY run_at
    LIMIT 100
    FOR UPDATE SKIP LOCKED
)
RETURNING *;
```

The inner select finds the oldest due pending jobs, up to a hundred. `FOR UPDATE` row-locks them, and **SKIP LOCKED** tells Postgres to skip rows already locked by a rival poller instead of waiting on them. So competing pollers grab disjoint batches without herding; it's [the job-queue cheat code from MVCC](../../db/postgres_internals_2_mvcc.md), session 11's machinery verbatim. The outer update marks them leased for 60 seconds and bumps the attempt counter, and `RETURNING` hands the claimed rows straight back to the poller.

If a worker crashes mid-job, `lease_until` passes, a reaper flips the job back to pending, and it gets re-claimed. **This is why handlers must be idempotent: the lease-expiry retry *is* the at-least-once.**

*Pause here: what happens if you drop SKIP LOCKED and keep just FOR UPDATE?*

Every poller tries to lock the same oldest rows. The first wins, and the rest queue up behind its locks, waiting. You have ten pollers doing the work of one, a lock convoy. SKIP LOCKED is what makes them parallel.

**Layer 4: the zombie problem. Say "fencing" here.** Worker A stalls, maybe in a long garbage-collection pause or a network partition. Its lease expires. Worker B re-claims the job and runs it. Then A wakes up and *finishes too*. Now there are two live executions. The lease alone can't stop A, because A doesn't know its lease expired. A must be **fenced**. Use the attempt number as a **fencing token**, and check it at every side-effect boundary. The job's database writes carry a guard in the style of "where attempts equals my token", or the idempotency key sent downstream includes the attempt. This comes [straight from consensus_and_coordination.md](../data/consensus_and_coordination.md), and that cross-reference is the senior flex of the whole design.

*Pause here: the lease and the fencing token both seem to be about ownership. What does each one actually do?*

The lease bounds how long until someone else can re-claim the job. The token makes staleness *checkable*: every side effect asks "am I still the current attempt?", so the zombie's writes are rejected. The lease decides when to hand the job over; the token takes the tools out of the old owner's hands.

**Layer 5: scaling the tick.** Postgres with SKIP LOCKED honestly serves somewhere around 5,000 to 10,000 claims a second. Past that, partition the due-time index, for example as a Redis sorted set per shard, reading due jobs with `ZRANGEBYSCORE`, or move to a Kafka-backed timer wheel. The *claim, lease and fence* logic survives every backend swap, and you should say that invariance explicitly. For cron *evaluation*, use one scheduler leader, elected with [the usual lease](../data/consensus_and_coordination.md), with stateless workers.

**Layer 6: operational guarantees.** Per-queue worker pools, so a `webhooks` backlog can't starve `billing`; that's the bulkhead pattern again ([backpressure_load_shedding.md](../requests/backpressure_load_shedding.md)). Exponential backoff with jitter on each retry. After N attempts, move the job to a **dead-letter queue**, or DLQ, with alerting, because a job that fails forever must become a human's problem visibly, not a retry loop's secret. And the one metric that matters: **schedule lag**, the current time minus the run time, measured at claim time. It's your canary for Little's Law, the rule that work in the system equals arrival rate times time spent; see [queueing_theory.md](../requests/queueing_theory.md).

Imagine it's Monday morning and schedule lag at the 99th percentile is climbing, yet worker CPU sits at 40 percent. Two likely culprits. One: the claim path is the bottleneck, because of lock contention, a single poller, or batches that are too small, so pollers can't drain the due set. You'd see jobs claimed per second flat while the due backlog grows. Two: one queue's slow jobs are occupying a shared pool, the missing bulkhead. You'd see per-queue lag diverge, with webhooks' lag exploding while billing's stays flat. A per-queue breakdown of schedule lag separates the two instantly.

### Design B: object storage (S3-flavored; Dropbox sync is one paragraph on top)

**Layer 1: requirements.** PUT, GET and DELETE by key, with versions. About eleven nines of durability, 99.999999999 percent. Objects from gigabytes to terabytes. Read-heavy. And strong read-after-write consistency. Know the current fact here: since December 2020, S3 gives strong read-after-write consistency for every PUT, including overwrites and deletes, and for list operations, not just for new keys.

**Layer 2: the split.** Clients never "save a file". They first write **chunks** to blob nodes, then commit a **metadata record**. The metadata service, Postgres or something Spanner-ish, is small and strongly consistent, and owns the mapping from key to current version to ordered chunk list to chunk locations. The blob layer owns dumb, immutable bytes at addresses that are the SHA-256 of each chunk.

**The metadata commit is the atomic unit.** A PUT that wrote 200 chunks but died before the metadata commit simply never happened. The orphaned chunks are garbage-collected later. That's how multi-gigabyte uploads get all-or-nothing semantics without distributed transactions.

*Pause here: a client uploads 500 chunks and crashes before committing. Is anything corrupted, and who cleans up?*

Nothing is corrupted. The chunks are content-addressed and *unreferenced*: no metadata record points at them, so no GET can ever see them, and observably the PUT never happened. An asynchronous garbage collector walks blob storage for chunks that have been unreferenced longer than a grace window and deletes them.

**Layer 3: content addressing earns three properties at once.** Dedup: the same chunk hash is stored once, which is massive for Dropbox-style workloads. Integrity: re-hash on read, so corruption is *detected*, then repaired from replicas. Immutability: an update writes new chunks and a new metadata version, with no in-place mutation anywhere. That's [the LSM worldview](../../db/lsm_vs_btree.md), the log-structured merge idea of never overwriting, at exabyte scale.

**Layer 4: durability arithmetic. Have this cold.** Three-way replication across failure domains costs 3 times the raw data in disk. **Erasure coding**, or EC, splits data into 8 data shards plus 4 parity shards spread across 12 failure domains. That costs 12 divided by 8, which is 1.5 times the raw data, and survives the loss of any 4 shards. So you get better durability *and* half the disk of three-way replication. The costs: a read touches 8 nodes, which is fine for large objects but painful for small or hot ones, and repair after losing a node is a cluster-wide read storm you must pace. The standard answer is **replicate hot and small objects; erasure-code warm and large ones**, tiering by access pattern.

To feel the numbers: storing 100 petabytes takes 300 petabytes of raw disk under three-way replication, but 150 petabytes under 8 plus 4 erasure coding. That's 150 petabytes saved, paid for with reconstruction reads, parity CPU, and repair storms you have to throttle.

**Layer 5: failure machinery.** Background scrubbers re-hash chunks on a schedule, a bit-rot patrol. A repair queue re-replicates under-replicated chunks, **prioritized by how many copies remain**, so a chunk with one copy left jumps the queue; that detail reads very senior. And placement spreads copies across racks and availability zones; see failure domains in [multi_region_dr.md](../resilience/multi_region_dr.md).

**Layer 6: the Dropbox delta on top.** Client-side chunking and hashing means that editing 10 megabytes inside a 2-gigabyte file uploads only about two chunks. Sync compares metadata trees, a namespace journal, and fetches the missing chunks. It's the same storage core, plus a per-client cursor into the metadata log, which is [chat's reconnect-cursor pattern](canonical_3_chat_presence.md) reused.

## Opinions worth having

**Postgres-as-queue is the correct v1, and you should say so unapologetically.** You get transactional enqueue alongside your business write, which is the outbox pattern for free, plus SKIP LOCKED, and only one system to operate. Migrate the due-index when *measured* claim throughput demands it. "We'd start with Kafka" for 200 jobs a second is résumé-driven design, and interviewers know it.

**In both designs, name the consistency boundary and keep it tiny.** For the scheduler, it's the claim row. For storage, it's the metadata record. Everything outside the boundary is allowed to be dumb, duplicated, retried and eventual, and that's what makes both systems scale. This one sentence transfers to nearly every design interview.

**Guarantee-first narration wins.** Say "at-least-once plus idempotent handlers plus fencing for zombies" before drawing any boxes, and "all-or-nothing PUT through metadata-commit-last" before any chunk math. Interviewers grade the invariants; the boxes are set dressing.

**Know where the v1s break.** For the scheduler: sub-second precision timers and millions of *distinct* fire times, which is timer-wheel territory, not rows. For storage: billions of *tiny* objects, where metadata becomes the bottleneck and you pack small objects into aggregate blobs, which is the whole thesis of Facebook's Haystack.

## Interview questions

**"Design a delayed-job system. How do you guarantee a job runs exactly once?"**
It's a trap. The correct opening is: "Exactly-once execution is unachievable under crashes; I'll give at-least-once with idempotent handlers and fencing, which equals exactly-once *effect*." Then walk the lease, SKIP LOCKED, and the attempt token.

**"A worker takes a job and dies, or stalls. Walk both."**
Dies: lease expiry, then the reaper, then a re-claim, then an idempotent re-run. Stalls, the zombie case: the re-claim *plus* a fencing token that invalidates the stale worker's side effects. Distinguishing the two cases is the senior marker.

**"How does S3 not lose data?"**
In layers. Replicas or erasure coding across failure domains, which is the durability math. Scrubbing plus prioritized repair, which is the patrol against entropy. Content hashes, for detection. Metadata-commit atomicity, so there are no torn writes. Quote the numbers: 1.5 times for erasure coding versus 3 times for replication.

**"Why split metadata from blobs?"**
They're different problems: small, hot, consistent and queryable versus huge, cold, immutable and dumb. The split lets each layer scale on its own axis and confines consistency, the expensive property, to the small layer.

**"How would you do a 5-gigabyte upload atomically over flaky networks?"**
Chunked multipart upload, with each chunk retried independently, and the content hash acting as each chunk's idempotency key. The metadata commit is the final atomic rename. Resume means asking the server which chunks it already has.

## Practice rep

Sixty minutes, pass or fail.

1. **Thirty-five minutes, recorded: scheduler design** against [`System Design Challenge Simulator.md`](../System%20Design%20Challenge%20Simulator.md). Demand these escalations: "a worker GC-pauses for 90 seconds and comes back", "the billing queue is backed up behind 2 million webhook retries", "the cron leader dies at 8:59:59", and "this job must run at 9:00:00, plus or minus one second".
2. **Fifteen minutes: object-storage lightning round.** Whiteboard the PUT path with metadata-commit-last, then answer: the erasure coding versus replication numbers; how corruption is caught; and how dedup falls out of content addressing.
3. **Ten minutes: self-grade** against this checklist. Was exactly-once disclaimed and rebuilt as effect? Was SKIP LOCKED named? Was the zombie and fencing case handled *distinctly* from the crash case? Are per-queue bulkheads and a DLQ present? Was metadata named as the consistency boundary?

**Pass:** all four scheduler escalations answered from within the design, where the fencing answer must reference the attempt token, not just "the lease"; fluent on the 1.5 times versus 3 times arithmetic in the lightning round; and a self-grade of at least 4 out of 5.
**Fail:** claiming exactly-once execution, or answering an escalation by bolting on a new component the base design should already have contained.

## Self-check

Five questions, answers at the bottom.

1. Why is a lease insufficient against a stalled worker, and what exactly does the fencing token change?
2. Write (from memory) the shape of the SKIP LOCKED claim query and explain why competing pollers don't serialize behind each other.
3. In the object store, a client uploads 500 chunks and crashes. What's the cleanup story and why was nothing corrupted?
4. Derive: 100 PB stored — disk bought under 3× replication vs EC(8+4)? What operational costs did EC's savings buy?
5. Your scheduler's schedule-lag P99 is climbing while worker CPU sits at 40%. Give the two most likely bottlenecks and the metric that separates them.

---

<details><summary>Answers</summary>

1. The lease can expire while the stalled worker is *unaware* it has lost it, so it resumes and completes side effects concurrently with the new owner. The fencing token, the attempt number, makes staleness *checkable at every side-effect boundary*: downstream writes guarded by the token reject the old attempt. The lease bounds the time until re-claim; the token takes the tools out of the zombie's hands.
2. `UPDATE ... SET status='leased', lease_until=..., attempts=attempts+1 WHERE id IN (SELECT id FROM jobs WHERE status='pending' AND run_at <= now() ORDER BY run_at LIMIT k FOR UPDATE SKIP LOCKED) RETURNING *`. SKIP LOCKED makes each poller skip rows already row-locked by rivals instead of queueing on them, so they get disjoint batches and there's no lock convoy.
3. The chunks are content-addressed and *unreferenced*: no metadata record points at them, so no GET can ever see them, and observably the PUT never happened, thanks to atomicity through committing metadata last. An asynchronous garbage collector walks blob storage for chunks unreferenced past a grace window and deletes them.
4. Under three-way replication, 300 petabytes of raw disk. Under 8 plus 4 erasure coding, 150 petabytes, so 150 petabytes saved. Bought with: reads that reconstruct from 8 shards, which means worse latency for small objects; parity CPU; and repair storms on node loss that must be rate-limited against foreground traffic. Hence the tiering: hot data replicated, cold data erasure-coded.
5. First, the claim path is the bottleneck: pollers can't drain the due set fast enough, because of lock contention, a single poller, or an undersized batch. You'd see claim throughput, jobs claimed per second, flat while the due backlog grows. Second, one queue's slow jobs are occupying a shared pool, the missing bulkhead. You'd see per-queue lag diverge, with webhooks' P99 exploding while billing's stays flat. A per-queue breakdown of schedule lag separates them instantly.

</details>
