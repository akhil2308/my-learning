# Distributed Consensus and Coordination

## In one breath

Some questions must have exactly one answer, even while machines crash and the network misbehaves. Who is in charge right now? Who holds this lock? Consensus is how a group of machines agrees on such answers. You will almost never write it yourself, but you rely on it every day.

## The problem it solves

You run a scheduler that sends a daily report. To survive a machine failure, you run two copies. Both send the report. So you add a rule: only the leader sends.

Then the network between them breaks. The standby cannot hear the leader. Is the leader dead, or only unreachable? It cannot tell. If it takes over while the old leader is still working, you have two leaders. With a report that is annoying. With a database that accepts writes in both places, data diverges and some of it is lost. This is called split brain.

You meet this in database failover, in Kubernetes controllers, in distributed locks, and in any job where "exactly one worker" matters.

## Building the picture

With two machines, there is no safe answer. When they cannot talk, each sees the same thing: silence. Any rule that lets one take over lets both.

Add a third. Now make a rule: to act, you need the agreement of a majority, here two of three. If the network splits, one side has two and the other has one. Only the side with two can decide. There can never be two majorities at the same moment, so there can never be two leaders with valid authority.

This rule is called a quorum, and it explains several habits. To survive one failure you need three machines, and to survive two you need five. Four machines tolerate only one failure, the same as three, and cost more. And the smaller side deliberately stops serving. It chooses to be correct over being available.

Majority tells us who may decide. We still need everyone to agree on a sequence of decisions. The widely used method is called Raft. One machine is elected leader for a numbered period, called a term. All changes go to the leader, which writes them into an ordered log and copies the entries to the others. Once a majority has stored an entry, it is committed and will survive. If the leader goes quiet, the others wait a random short time and one stands for election. Voters refuse a candidate whose log is behind, so committed entries are not lost.

The random waiting matters. If all stood at once, votes would split again and again.

Walk through one leader failure with five machines. The leader is handling writes. A client asks to set the configuration version to forty two. The leader adds it to its log and sends it to the four others. Two of them store it and reply. With the leader itself, that is three of five, so the change is committed, and the client is told it succeeded.

Now the leader's machine loses power. The others stop hearing heartbeats, which are small regular messages that say "I am alive." One waits out its random timer, moves to the next term and asks for votes. A machine that missed version forty two cannot win, because at least one voter in any majority has it and will refuse. The new leader has the change. Clients saw a few seconds of failed writes, and nothing that was confirmed was lost.

Suppose instead the old leader was only cut off, together with one follower. It still thinks it leads. It can accept a request, but it can never collect three copies, so it can never confirm anything. When the network heals, it sees a higher term, steps down, and throws away its unconfirmed entries.

## The mental model

Think of a housing society committee with five members.

Decisions need three signatures. If two members are stuck on the wrong side of a flooded road, the other three carry on, and the two can decide nothing. The secretary writes the minutes in order, and a resolution counts once three have copies. If the secretary stops answering, someone calls an election for a new term, and nobody votes for a candidate whose minute book is missing pages.

The picture breaks in one place. A committee member knows they have been away. A computer that was frozen for thirty seconds may not know any time passed, and may carry on acting as secretary.

The takeaway line is this. Only a majority may decide, and old authority must be checked where it is used.

## The types, going deeper

### Coordination services

Instead of running consensus yourself, you use a service built on it, such as etcd, which Kubernetes uses to store its state, or ZooKeeper, or Consul. They give you a small, consistent key value store, an atomic "change only if unchanged" operation, keys that expire unless renewed, called leases, and notifications on change.

**When to pick them.** For leader election, configuration and service discovery.

**What they cost.** Another critical cluster to run.

**How they fail.** Used as a general database. They are built for small amounts of important data at low write rates. Losing the majority stops all writes, by design.

Kafka used to depend on ZooKeeper and now coordinates itself with a Raft based mode called KRaft.

### Quorums are not the same as consensus

Some databases let you choose how many copies must answer a read and a write. If the two numbers add up to more than the number of copies, a read overlaps with the latest write. That is useful, but it does not by itself give one agreed order of operations, or safely elect one owner. Concurrent writes can still conflict and need a rule to merge them.

**When to pick consensus.** When there must be one answer, such as who is primary, or whether a username is taken.

**What it costs.** Every write waits for a majority, and distance between machines becomes delay.

**How it fails.** Stretched across far regions, every write pays the round trip, and a slow link causes elections.

### Reading from the cluster

A machine that believes it is leader may have been replaced a moment ago. So a read served straight from its memory can be stale. Systems either confirm leadership with a majority before answering, or rely on a time based lease, or offer a faster read that admits it may be old. Know which one your client is using before you trust a value for a decision.

### Watches

A watch asks the service to tell you when a key changes, instead of asking again and again. Kubernetes controllers work this way: they watch the desired state and act to make reality match. **How it fails.** A disconnected watcher misses changes, so it must reload the current state and resume from a known version.

### What you feel in operation

A leader election means a few seconds without writes. A flapping network causes repeated elections. A slow disk on the leader slows every write, because entries must be safely on disk before they count.

### Efficiency locks

```
SET lock:job42 <random-token> NX PX 30000
```

This sets the key only if it does not exist, and expires it after thirty seconds. To release, delete it only if it still holds your token, using a small script so the check and delete happen together.

**When to pick it.** To avoid duplicated work, where running twice only wastes money.

**What it costs.** Very little.

**How it fails.** Your process pauses longer than the expiry, perhaps in garbage collection. The lock expires, another worker takes it, and you wake up believing you still hold it. A longer expiry only makes this rarer.

### Fencing tokens

For correctness, the lock service gives out a number that only goes up with each grant. Every write carries the number. The thing being written to remembers the highest it has seen and rejects anything older.

Walk it through. Worker A gets token thirty three and freezes. The lock expires. Worker B gets thirty four and writes. Worker A wakes and writes with thirty three. The storage refuses.

Pause here. Who does the refusing? The resource, not the lock service. The lock service cannot stop a frozen process from talking directly to your database.

**When to pick it.** Whenever two writers would corrupt data.

**What it costs.** The protected resource must take part.

**How it fails.** The resource ignores the token, or the lock system cannot produce increasing numbers. Critics have pointed out that the multi server Redis method called Redlock does not provide them.

### Use your database

If all the contenders already share one Postgres, use it. Selecting rows for update, or advisory locks, are tied to transactions and sessions and include deadlock detection.

**When to pick it.** "Only one worker may process this row."

**What it costs.** Locks held open occupy connections.

**How it fails.** A session level advisory lock used through a transaction pooler ends up on a different connection than you think.

### Leader election

Hold a lease, renew it regularly, and stop acting the moment you cannot renew. Kubernetes controllers do this with lease objects.

The hard part is the old leader that does not notice. Renewal timing assumes clocks and pauses behave. So where a mistake is costly, fence the actions too, or make them idempotent.

### A worked choice

Three workers must never process the same invoice twice. Start with the database you already have: claim the row with a lock that skips rows others hold, and record the result in the same transaction. No new system, and no expiry to get wrong. Reach for a coordination service only when the contenders share no database, or when you must pick a long lived leader.

Then ask the question that settles most debates. If two workers did this at once, what would break? If the answer is "we waste a little compute," a simple expiring lock is enough. If the answer is "money moves twice," the resource itself must refuse the second one.

## In the real world

Martin Kleppmann's article on distributed locking separates locks used for efficiency from locks used for correctness. For the first, he suggests a single Redis server and accepting that it is approximate. For the second, he recommends a consensus system or a database with strong guarantees, with fencing tokens enforced on every access.

## Questions to sit with

One. You have two data centres and put two voting nodes in one and one in the other. What happens if the first fails?

Answer: The remaining single node has no majority, so writes stop. To survive the loss of a whole site you need voters in three places, even if the third is small.

Two. Someone proposes a four node cluster for safety.

Answer: It tolerates one failure, as three does, with more machines to coordinate. Use three, or five to survive two.

Three. Your nightly job ran twice despite a Redis lock.

Answer: Probably a pause or slow run outlasted the expiry, or a failover lost the key. Renew the lock while working, and make the job idempotent so a second run is harmless.

Four. A paused worker overwrote newer data.

Answer: The lock alone could not stop it. Add a version or fencing token and have the database reject older ones, for example by updating only where the stored version is lower.

Five. Writes to your coordination cluster became slow but nothing is down.

Answer: Check the leader's disk latency first, then the network to a majority. Every write waits for both.

Six. An interviewer asks what Raft gives you and why not write your own.

Answer: One agreed order of changes that survives failures of a minority, with no progress without a majority. Writing it correctly under every failure is very hard, and proven implementations exist.

## Practice

**Task one, twenty minutes, record yourself.** Tell the lock without fencing story from start to finish. **Pass:** you explain why an expiry alone can never be enough, and you put the token check at the resource. **Fail:** the lock service rejects the stale worker.

**Task two, twenty minutes, on paper.** Design leader election for one cron scheduler: acquire, renew, lose. **Pass:** you mark the window where two may act and say what protects you then. **Fail:** you assume the old leader always notices.

**Task three, thirty minutes.** Start a three node etcd cluster in containers. Stop one node and write, then stop a second and write. **Pass:** you predict both results first and record them. **Fail:** you only read about it.

## Related docs

- [Consistency models](consistency_models.md)
- [Database scaling](../database_scaling.md)
- [Distributed transactions](distributed_transactions.md)
- [Kafka internals](event_driven_kafka.md)

## Sources

- [How to do distributed locking, Martin Kleppmann](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)
