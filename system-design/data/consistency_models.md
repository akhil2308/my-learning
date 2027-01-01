# Consistency Models, CAP & PACELC

Once your data lives in more than one place, "what does a read return?" stops having an obvious answer. This doc turns CAP from a slogan into a working tool, which is the gap named in `my problem.md`.

## In plain words

As soon as you keep copies of data, in replicas, caches or other regions, those copies can briefly disagree. A consistency model is a promise about what a reader will see while that happens. A strong promise says every reader always sees the latest value, as if there were only one copy. A weak promise says the copies will agree eventually, but for a while you might see old data. Stronger promises cost speed and availability. The real skill is choosing, for each piece of data, the weakest promise your users won't notice.

## Why it matters: the problem

Take a very ordinary stack: a FastAPI service, a Postgres primary, and a read replica fed by asynchronous replication, with Redis in front for hot reads.

A user edits their display name and hits save. The write goes to the primary. The page reloads, and the read is routed to the replica, which is 300 milliseconds behind. The user sees their old name and thinks the save failed. They click save again, and file a bug.

Nothing is broken. You simply have a system where the primary gives one promise and the replica gives a weaker one, and nobody decided which promise this screen needed. That's the theme of this doc. Your default stack is already a mixed-consistency system. You meet these choices in database replication, caches, multi-region setups, Kafka, DynamoDB, and in every interview question about "eventual consistency".

## How it works

Let's walk the profile edit through, and fix it.

Step one: the write lands on the Postgres primary and commits. On the primary itself, the data is now linearizable, meaning any read sent there sees it.

Step two: the change streams to the replica asynchronously. Until it arrives, a replica read returns the old name. That's eventual consistency: if writes stop, the replica will catch up, but nothing promises when.

Step three: ask what the user story actually needs. Other users seeing the new name a second late? Nobody notices. The author seeing their own old name? Everyone notices. So the requirement is a session guarantee called **read-your-own-writes**: you always see your own updates.

Step four: pick a mechanism. A common one is to route the author's reads to the primary for a short window after they write, say a few seconds, as described in `../database_scaling.md`. Everyone else keeps reading from replicas.

That's the whole method in miniature: name the model each piece of data needs, name the anomaly you're accepting, then pick the mechanism.

*Pause here: the Redis cache in front of the database also holds the old name. Does routing to the primary fix that?*

No. A cache is eventual by construction; its staleness window is its TTL or its invalidation lag. You'd also need to invalidate or update the cached profile on write.

## The mental model

Think of a company with one master price list at head office and photocopies pinned up in every branch.

Head office is the primary. The branch photocopies are the replicas and caches. A strong promise, linearizability, is like every branch phoning head office before quoting any price: always correct, but slow, and if the phone lines are down, the branch can't quote at all. A weak promise, eventual consistency, is like branches reading their pinned copy and getting a fresh one faxed over now and then. Fast and always available, but sometimes out of date. Read-your-own-writes is the branch manager who just changed a price remembering to quote the new one, even before the new photocopy arrives.

A network partition is the phone lines between branches going down. Now each branch must choose: stop quoting, which is consistency, or keep quoting from possibly stale copies, which is availability.

Where the analogy breaks: in a real company, head office is the obvious single source of truth. In many distributed databases, any replica can accept writes, so there may be no head office at all, and two branches can change the same price in different ways. That's where conflict resolution comes in.

## The types, from simple to deep

### CAP, stated precisely

CAP says that during a **network partition**, when nodes can't talk to each other, a distributed system must choose, for each operation, between two behaviours. **CP** means refuse some requests to stay consistent; for example, a node on the minority side won't serve writes. **AP** means keep serving everywhere, accept that copies diverge, and reconcile later.

Three clarifications fix the most common misuse.

First, P is not optional. Partitions happen. CAP asks what you do when they do. A "CA system" is roughly just a single-node system.

Second, it's per operation, not per database. The same system can do CP writes and AP reads.

Third, the C in CAP means linearizability, the strongest model, not "some consistency".

### PACELC, the more useful framing

PACELC extends CAP: if there is a Partition, choose Availability or Consistency; Else, in normal operation, choose Latency or Consistency.

The second half, the "else latency or consistency" part, is what you feel every day. Even with zero partitions, strong consistency costs latency, because it needs coordination round trips, and those are brutal across regions. Some examples: DynamoDB is PA/EL, available and fast, eventual by default. Spanner is PC/EC, consistent always, and it pays in latency. Cassandra is tunable per query.

### The consistency spectrum

Here are the models from weakest to strongest.

**Eventual consistency** says that if writes stop, replicas converge eventually. There's no promise about when, or what reads see in the meantime. It's what async replication and most caches give you by default.

**Session guarantees** are the practical middle tier, and they're about one client's view. Read-your-own-writes means you see your own updates; it's the replica-lag bug users actually notice. **Monotonic reads** means your view never goes backwards in time between your reads. There are also **monotonic writes**, where your writes apply in the order you made them, and **writes-follow-reads**, where a write you make after reading something is ordered after the thing you read.

**Causal consistency** says operations that depend on each other appear in the same order everywhere. A reply never appears before the post it answers. Independent, concurrent operations may appear in different orders on different replicas. It's the sweet spot for many social and collaborative systems.

**Sequential consistency** says all clients see the same order of operations, but that order may lag behind real time.

**Linearizability**, or strong consistency, says every read sees the latest completed write, and the system behaves as if there were one copy. The cost is consensus or a quorum on the request path.

The design question for each data type is: what does the user story break under? An account balance needs strong consistency. A like-count can be eventual, and nobody can tell. A profile edit needs read-your-own-writes at minimum.

### Quorums: tuning the dial

Some databases let you set the dial directly. With N replicas, you write to W of them and read from R of them.

```
R + W > N  →  read and write sets overlap → reads see latest write ("strong-ish")
R + W ≤ N  →  faster, eventual
```

The first line says that if R plus W is greater than N, the set of replicas you read from must overlap the set you wrote to, so a read finds the latest write. The second says that if they don't overlap, you're faster but only eventual.

With N equal to 3: W of 2 and R of 2 is balanced. W of 3 and R of 1 gives fast reads but fragile writes, since one down node blocks writes. W of 1 and R of 1 is the yolo setting. Cassandra and Dynamo-style stores expose this per query, with levels like `QUORUM`, `ONE` and `LOCAL_QUORUM`.

One caveat. Quorum overlap alone isn't full linearizability once you add failures and concurrent writes. Treat it as "very strong reads", and use real consensus, covered in `consensus_and_coordination.md`, where correctness is absolute.

### Conflicts: the tax you pay for AP

If you accept writes on both sides of a partition, you'll get conflicting versions to reconcile. There are four main strategies, from simplest to most capable.

**Last-writer-wins** keeps the version with the latest timestamp. It's simple, but it silently drops one write, and clocks lie, as the clock note below explains.

**Version vectors** track which replica has seen which updates. They let you tell a true conflict from a merely stale read, and surface both "sibling" versions to the application, which is what classic Dynamo did.

**Conflict-free Replicated Data Types, or CRDTs,** are data types that merge mathematically, with guaranteed convergence: counters, sets, and the technology behind collaborative editors, which ties to your README's note on Operational Transformation and CRDTs. The constraint is that your operation must fit a CRDT shape. Increments and adds fit. An invariant like "balance must stay at or above zero" does not.

**Application merge** means showing both versions and asking the user, or applying domain rules, like the famous Dynamo example of taking the union of two shopping carts.

*Pause here: why can't you just compare timestamps to find the latest write?*

Because physical clocks on different machines skew, so "last" is genuinely ambiguous. That's why logical clocks exist: Lamport clocks, hybrid logical clocks or HLC, and Spanner's TrueTime, which uses atomic clocks and GPS to bound the clock uncertainty.

### Where each model lives

Here's the practical map for the systems you use.

A Postgres primary is linearizable for reads and writes on the primary, while its async replicas are eventual. So your default stack is already mixed. A Redis cache in front of the database is eventual by construction, with a staleness window equal to its TTL or invalidation lag. Kafka gives strong ordering only within a partition. DynamoDB is eventual by default, with a flag for strongly consistent reads. Spanner and CockroachDB are strongly consistent and pay in latency.

Imagine an interviewer asks how your feed service stays consistent, and you say "we'll use eventual consistency" and stop. That's the trap. **The interview move: never say "eventual consistency" without immediately saying which anomaly you're accepting and why users won't notice.**

## Related
- `../database_scaling.md` (replication lag), `consensus_and_coordination.md`, `distributed_transactions.md`, `../resilience/multi_region_dr.md`

## Practice Rep (60 min, pass/fail) — Session 17 [INTERVIEW-CRITICAL]

**The classification drill.** For each feature below, write three things: the required consistency model (linearizable, causal, read-your-writes, monotonic reads, or eventual), the *anomaly you're accepting*, and one sentence on why users won't notice, or why you can't accept it. Spend at most 4 minutes on each, in writing.

1. Bank account balance shown after a transfer
2. Instagram like-count
3. Your own profile edit, viewed immediately after saving
4. A group-chat thread (replies versus original)
5. Inventory decrement at checkout for the last unit
6. CI pipeline status badge
7. Collaborative doc cursor positions
8. Password change, where all sessions must see it

Then map each one to a *mechanism* in your default stack: primary read, replica read, quorum, cache TTL, or Kafka partition ordering.

**Pass:** all 8 are classified with the anomaly named, and at least 6 match the reference reasoning. The reference is: 1, linearizable-ish per account; 2, eventual; 3, read-your-writes; 4, causal; 5, linearizable or atomic; 6, monotonic reads is enough; 7, eventual; 8, linearizable revocation. Every row names a mechanism, not just a model.

**Fail:** any row that says "eventual consistency" without a named anomaly. That's the exact interview mistake this doc warns against.
