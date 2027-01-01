# Distributed Consensus & Coordination

Some questions must have exactly one answer across all your machines, even while machines crash and networks flake.

## In plain words

When several servers work together, they sometimes have to agree on a single fact. Who is in charge right now? Does anyone hold this lock? Which version of the config is current? Consensus is the machinery that lets a group of machines agree on such answers, even when some of them are down or can't talk to each other. You will rightly never write this machinery yourself. But you use systems built on it every day, like Kubernetes, and its failure modes leak into your systems.

## Why it matters: the problem

Picture a Postgres setup with a primary and a standby. A small watchdog on each box decides when to promote the standby. One afternoon the network between the two boxes drops for thirty seconds. The standby can't reach the primary. Is the primary dead, or is only the link down?

Here is the hard truth: **you cannot tell these two cases apart.** From the inside, a dead machine and an unreachable machine look identical. If the standby assumes the primary is dead and promotes itself while the old primary is still serving clients, you now have two primaries. Both accept writes. Their data diverges, and when the network heals, someone's writes get thrown away. This is called **split brain**, and every consensus mechanism is ultimately an answer to it.

You meet this in leader election for databases, in Kubernetes controllers, in Kafka's controller, in distributed locks, and in any "exactly one worker should do this" job.

## How it works

The universal answer is the **majority quorum**. With N nodes, any decision needs a strict majority of votes, which is floor of N over 2, plus one. For three nodes that's two votes. For five nodes it's three.

Why does this work? Because two separate majorities can't exist at the same time. If the network splits a five-node cluster into a group of three and a group of two, only the group of three can reach three votes. So at most one side of any partition can make decisions. The other side knows it doesn't have a majority, and it stops.

Let's run the Postgres story again with a three-node coordination cluster deciding who is primary. The network splits, and the old primary ends up alone. It can no longer reach a majority, so it can't renew its claim to leadership, and it must stop accepting writes. The other two nodes form a majority, agree the old leader is gone, and elect a new one. One leader, never two.

Three consequences fall straight out of this.

- Clusters are odd-sized, usually 3 or 5, because 4 nodes tolerate only 1 failure, the same as 3, at more cost.
- To tolerate f failures, you need 2f plus 1 nodes.
- The minority side loses availability on purpose, which is the CP behaviour described in `consistency_models.md`.

*Pause here: you have a five-node etcd cluster and two nodes die. Can you still write?*

Yes. Three of five is still a majority. Lose a third node and writes stop, by design.

## The mental model

Think of a housing society committee with five members that must approve every decision by majority vote.

The committee members are the nodes. A decision is a committed write. The rule "you need three signatures" is the majority quorum. If two members are away on holiday, the remaining three can still pass decisions. If the committee splits into two rooms that can't talk, only the room with three people can sign anything, so two conflicting decisions can't both pass. The chairperson, who proposes motions and collects signatures, is the leader. The minutes book, where every passed motion is written in order, is the replicated log.

Where the analogy breaks: real committee members can phone each other to check if someone is really sick. Machines can't. A silent node might be dead, slow, or cut off, and nobody can tell which. That uncertainty is the whole reason the rules are so strict.

## The types, from simple to deep

### Raft in five sentences

Raft is the consensus algorithm inside etcd, Consul, CockroachDB, TiKV and Kafka's KRaft mode. It was designed to be understandable, unlike its famous predecessor Paxos. Here it is in five sentences.

1. Each node is a follower, a candidate, or the leader, and time is divided into numbered terms.
2. A follower that stops hearing the leader's heartbeat starts an election: it increments the term, votes for itself, and asks others for votes, and a majority makes it leader. Randomised election timeouts stop the cluster from splitting votes forever.
3. All writes go through the leader, which appends them to its log and replicates the entries to followers.
4. An entry acknowledged by a majority is committed, which means it is durable even if the leader dies the next instant.
5. Elections only pick candidates whose logs are up to date, so committed entries survive leadership changes.

Now the operational leakage you'll actually feel. Leader elections cause brief blips of write unavailability, usually seconds. A flappy network causes election storms, where leaders keep changing. **A slow disk on the leader slows every write**, because the log fsync sits on the write path. And losing quorum, say 2 of 3 nodes down, means a full write outage, by design.

### The coordination services

You don't run Raft yourself. You run a **coordination service** that runs it and gives you simple building blocks. The main ones are etcd, which is the brain of Kubernetes; ZooKeeper, used by Kafka before KRaft and by HBase; and Consul.

They all offer roughly the same primitives. A small, strongly consistent key-value store. **Compare-and-swap**, meaning "set this key to B only if it is currently A". **Leases**, which are keys with a time to live, or TTL, that vanish if not renewed. And **watches**, which notify you when a key changes. From those, everything else is built: leader election, service discovery, distributed locks, and versioned config.

One firm rule: they store coordination metadata, kilobytes of it, at a low write rate. Never put application data in them.

### Distributed locks, the pragmatic tiers

Locks come in tiers, and the most underrated one is the simplest.

**Tier 0: Postgres advisory locks or `SELECT ... FOR UPDATE`.** If all your workers already share a Postgres, use its locks. They can be tied to a transaction, Postgres detects deadlocks, and they cost you nothing extra. For "only one worker processes this row", this is often the right answer.

**Tier 1: a single Redis lock.** This is fine when the lock is about efficiency, not correctness. Here is the pattern.

```
SET lock:job42 <random_token> NX PX 30000     # acquire with TTL
# release: Lua script — delete ONLY if value == my token
```

The first line sets the key only if it doesn't exist, which is the `NX` part, with a 30-second expiry, the `PX 30000` part, and stores a random token unique to you. The release step runs a small Lua script that deletes the key only if it still holds your token. That token check stops you from deleting someone else's lock after yours expired while you were mid-work.

But there's a flaw you can't fix. Imagine it's 2 a.m. and your worker hits a long garbage-collection pause, or a network stall, longer than the TTL. The lock expires. Another worker takes it. Your worker wakes up, still believing it holds the lock, and carries on. Now there are two holders. That's acceptable when the lock only avoids duplicate work, like two nodes running the same cron job, which wastes compute but corrupts nothing.

There's a multi-Redis quorum variant called **Redlock**, and it is famously disputed, most notably in Martin Kleppmann's critique. If you find yourself reaching for it, you actually need Tier 2.

*Pause here: the lock expired while the worker was paused. Who should stop the stale worker from writing?*

Not the lock service. It has already moved on. The thing being written to has to stop it. That's Tier 2.

**Tier 2: fencing tokens, locks for correctness.** The lock service hands out a **monotonically increasing token** with every grant: 33, then 34, then 35. The protected resource, say your storage service or database, remembers the highest token it has seen and **rejects any request carrying an older one**. Now the zombie holder, the one that paused, expired and resumed, shows up with token 33 after the resource has already seen 34, and gets rejected. The catch is that the resource must take part. That's the part naive locking misses.

### Leader election as a pattern

"Exactly one instance does X", like a scheduler or a singleton consumer, is really a held lease. You take a lease in etcd, Consul, or a Kubernetes Lease object, and renew it on a heartbeat. If you lose the lease, you must **stop acting immediately**.

The hard part is the zombie leader that doesn't notice it lost the lease, perhaps because it was paused. The fix is fencing again: whatever it writes to must reject its stale token. Kubernetes controllers do exactly this through the client library's leader-election support.

## Related
- `consistency_models.md` (quorums), `../database_scaling.md` (failover/split-brain), `distributed_transactions.md`, `event_driven_kafka.md` (KRaft)

## Practice Rep (60 min, pass/fail) — Session 18 [INTERVIEW-CRITICAL]

**Tell the fencing story until it's yours.** There are three artifacts, each timed.

1. Twenty minutes. Record yourself, unaided, telling the "distributed lock without fencing" failure from start to end: client A acquires the lock with a TTL, then a GC pause or network partition hits, the TTL expires, B acquires the lock, A wakes and writes, and the data is corrupted. Then give the fix: a monotonically increasing fencing token checked by the *resource*, not the lock service. You must explain why a TTL alone can never be sufficient.
2. Twenty minutes. Whiteboard leader election for a singleton cron scheduler using a lease, in etcd or a Kubernetes Lease. Show acquire, renew, lose, and the zombie-leader window. Annotate where "stop acting immediately" happens, and what enforces it if the leader doesn't notice.
3. Fifteen minutes. Write the five-line answer to "what does Raft actually give you?" That is: a replicated log with a single order, majority-quorum durability, leader-based writes, safety for the minority side of a partition, and liveness only with a majority. Then write the two-line answer to "why don't you write your own?"

**Pass:** the recording covers why TTL is insufficient and that the token is checked at the resource; the lease diagram shows the zombie window explicitly; the Raft answer names quorum for both durability and availability.

**Fail:** a fencing story where the *lock service* rejects the stale client, which is wrong because the resource must do it, or a Raft answer that describes the algorithm's internals instead of its guarantees.
