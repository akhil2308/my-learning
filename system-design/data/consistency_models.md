# Consistency Models, CAP and PACELC

## In one breath

As soon as you keep more than one copy of some data, the copies can disagree for a while. A consistency model is a promise about what a reader will see during that time. Stronger promises are easier to reason about, but they make the system slower and less available. The skill is choosing, for each piece of data, the weakest promise your users will not notice.

## The problem it solves

Take a very ordinary stack. A FastAPI service writes to one main Postgres database. A second copy, the read replica, receives changes a moment later. Redis sits in front to serve popular reads.

A user edits her display name and presses save. The write goes to the main database, which is called the primary. The page reloads, and that read is sent to the replica, which is three hundred milliseconds behind. She sees her old name. She thinks the save failed, presses save again, and files a bug.

Nothing is broken. The primary makes one promise and the replica makes a weaker one, and nobody decided which promise this screen needed. Your everyday stack is already a mix of consistency levels, whether or not anyone chose it.

You meet this with database replicas, with caches, with systems spread across regions, with Kafka and DynamoDB, and in every interview where someone says the words "eventual consistency."

## Building the picture

Start with one database on one machine and one copy of the data. A write finishes, and every later read sees it. There is nothing to discuss. This is the feeling every stronger model is trying to preserve.

Now add a copy, so that a machine failure does not lose everything and so reads can be shared. The question appears at once. When does the copy learn about a write?

One choice: the primary waits until the copy confirms before telling the user "saved." The copies agree, but every write now takes an extra network trip, and if the copy is unreachable, writes stop.

The other choice: the primary answers at once and sends the change afterwards. That is asynchronous replication. Writes are fast and do not care whether the copy is healthy, but for a short window the copy is behind. That window is your display name bug.

Walk the bug again. The write commits on the primary. A read sent to the primary now sees it. A read sent to the replica sees the old value until the change arrives. If writes stop, the replica will catch up, but nothing says when.

Now ask what the user actually needs. Other people seeing her new name a second late? Nobody will notice. Her seeing her own old name? She will notice immediately. So the requirement is narrow: a person should always see their own changes. This promise is called read your own writes.

There are several ways to keep it. A common one is to send her reads to the primary for a few seconds after she writes, while everyone else keeps using the replica. The Redis copy needs attention too, because routing around the replica does nothing about a stale cache entry. Delete or update that entry when she saves.

That is the whole method in small form. Name the promise each piece of data needs. Name the odd behaviour you are willing to accept. Then choose the mechanism.

## The mental model

Think of a company with a master price list at head office, and photocopies pinned up in every branch.

Head office is the primary. Branch copies are replicas and caches. A branch that phones head office before quoting any price is always correct but slow. A branch that reads its pinned copy, and gets a fresh one now and then, is fast but sometimes out of date. The manager who has just changed a price, and remembers to quote the new one before the new photocopy arrives, is reading her own writes. And when the phone lines go down, each branch must choose. Stop quoting, or keep quoting from a copy that may be old.

The picture has a limit. A real company has an obvious head office. Some databases let any copy accept writes, so two branches can change the same price in different ways, and somebody must settle it later.

The takeaway line is this. Every copy is a promise about how wrong it is allowed to be, and for how long.

## The types, going deeper

We go from the weakest promise to the strongest, and then to the tools.

### Eventual consistency

If writes stop, all copies will end up the same. That is the whole promise. It says nothing about how long it takes or what you read meanwhile.

**When to pick it.** Like counts, view counts, search indexes, recommendation lists.

**What it costs.** You write code that can live with old or out of order values.

**How it fails.** Someone treats "usually a few milliseconds" as a guarantee. Then replication falls behind during a busy hour, and the window becomes minutes.

### Session guarantees

These promises are about what one user sees, and they are the practical middle ground. Read your own writes means you see your own updates. Monotonic reads means your view never goes backwards, so a comment you saw does not vanish on refresh because you landed on a slower copy. Monotonic writes means your writes take effect in the order you made them. Writes follow reads means something you write after reading is ordered after what you read.

**When to pick them.** Almost any screen where a person edits their own things.

**What they cost.** The system must remember something about the session, such as which copy to use or how recent a copy must be.

**How they fail.** The user switches from laptop to phone. The phone is a new session to your code, and the promise is silently lost.

### Causal consistency

Things that depend on each other appear in the same order everywhere. A reply never shows up before the message it answers. Two unrelated messages may appear in different orders to different people, and that is allowed.

**When to pick it.** Chat threads, comments, collaborative tools.

**What it costs.** The system has to track what depended on what.

**How it fails.** The dependency travels outside the system. A friend phones you to say "I replied," and the database knows nothing about that phone call.

### Sequential consistency

Everyone sees all operations in one single order, and each client's own operations stay in the order it issued them. But that order may lag behind real clock time.

**When to pick it.** You will rarely choose it by name. It matters mostly as the step between causal and the strongest model.

**What it costs.** Nodes must coordinate to agree on one order.

**How it fails.** A write has finished according to your watch, yet another client does not see it yet. This is permitted.

### Linearizability

The strongest promise about single items. The system behaves as if there were exactly one copy, and once a write has finished, every later read returns it or something newer. People often call it strong consistency.

**When to pick it.** Account balances, the last seat or the last item in stock, revoking a password or a session, and distributed locks.

**What it costs.** Machines must agree before answering, usually through a majority vote called a quorum, or a consensus protocol. That adds network round trips, and across continents they are long.

**How it fails.** When the network splits, the side without a majority stops answering. That is the design working.

Related words confuse people here. Serializable is about transactions that touch many items: they behave as if run one at a time, in some order. Linearizable is about real time on a single item. Having both together is called strict serializable.

### CAP, stated precisely

During a network partition, which means some machines cannot reach others, a distributed system must choose for each operation. Either refuse some requests so that answers stay correct, called CP, or keep answering everywhere and let copies drift apart, called AP.

Three points fix the usual misuse. First, partitions are not optional, so you cannot "choose CA" for a system spread over a network. Second, the choice is per operation, so one system can refuse writes and still serve old reads. Third, the C in CAP means linearizability specifically, not "some kind of consistency."

### PACELC, the more useful version

This is a framing by the researcher Daniel Abadi. Read it as a sentence. If there is a partition, choose availability or consistency. Else, in normal running, choose latency or consistency.

The second half is what you live with every day. With no failure at all, a stronger promise still costs time, because someone has to be asked. Cassandra and the original Dynamo design lean towards availability during partitions and speed otherwise. Google's Spanner is usually described as choosing consistency in both cases.

### Quorums, a dial you can turn

Some databases let you set the promise per request. Say there are three copies. You choose how many must confirm a write, and how many must answer a read.

The rule is that if the read count plus the write count is greater than the number of copies, the two groups must share at least one copy, so a read meets the latest write.

```
N = number of copies, W = copies that confirm a write, R = copies asked on a read

R + W > N    the groups overlap
R + W <= N   faster, but a read can miss the latest write
```

With three copies, two and two is the balanced choice. Writing to all three and reading one gives fast reads, but one dead machine blocks writes. One and one is fastest and weakest.

**How it fails.** Overlap alone does not give linearizability. Concurrent writes, failed writes that reached only some copies, and substitute nodes used during outages all break the neat picture. Treat it as "very likely fresh." Where correctness is absolute, use consensus.

Pause here. With five copies, you write to three. How many must you read to be sure the groups overlap? Three, because three plus three is six, which is more than five.

### Conflicts, the price of always accepting writes

If both sides of a partition accept writes, you get two versions of the truth.

Last writer wins keeps the version with the newest timestamp. It is simple, and it silently throws one write away. Worse, clocks on different machines disagree, so "newest" may be wrong.

Version vectors record which machine has seen which updates. They can tell an old copy apart from a true conflict, and hand both versions to your application.

Conflict free replicated data types, shortened to CRDT, are data structures built so that copies always merge to the same result. Counters and sets work well, and they are used in collaborative editing. A rule such as "the balance must never go below zero" does not fit, because two sides can each spend the last hundred rupees.

Application merge means your own rule decides, such as combining two shopping carts.

To order events without trusting wall clocks, systems use logical clocks, which count events and not seconds. Spanner takes another road with a service called TrueTime, which reports the time together with how uncertain it is.

### Where each model lives in your stack

Reads and writes on a single Postgres primary see committed data at once, while its asynchronous replicas are eventual. A Redis cache is eventual too, and its window is the expiry time or the delay in deleting stale entries. Kafka keeps order only inside one partition. Spanner and CockroachDB offer strong guarantees across machines, and you pay for them in latency.

## In the real world

Amazon's paper on Dynamo describes merging shopping carts when versions conflict. An item added to a cart is never lost, but the paper admits that a deleted item can come back. The team chose that, because losing an addition was worse for the business. The same paper gives three copies, with two for reads and two for writes, as a common setting.

DynamoDB, Amazon's hosted database service, uses eventually consistent reads by default. You can ask for a strongly consistent read on a table, at twice the price. Global secondary indexes, which are alternative lookups on other fields, only offer eventual reads. That catches people who write an item and immediately search for it through an index.

Google's Spanner promises what it calls external consistency. Before a commit becomes visible, it waits until the clock uncertainty has passed. Google's documentation says this is usually a few milliseconds and mostly overlaps with the replication traffic anyway.

## Questions to sit with

One. You show a like count on a video. Which promise does it need, and what can go wrong?

Answer: Eventual is enough. Two people may see different numbers for a few seconds and nobody cares. But the person who just pressed like should see the button stay pressed, which is read your own writes for their own action, not for the total.

Two. Two shoppers try to buy the last phone at the same moment in a flash sale.

Answer: This needs one place to decide, atomically. Decrement the stock on the primary with a condition that it is above zero, or use an equivalent conditional write. A cache or a replica may show "one left" to both, and that is fine, as long as only the authoritative write can succeed once.

Three. After adding read replicas, users say comments appear and then disappear when they refresh. What is happening?

Answer: Each refresh may reach a different replica, and they lag by different amounts. This breaks monotonic reads. Keep each user on the same replica, or remember how far they have read and only use replicas at least that far.

Four. A teammate says, "We use quorum reads and writes, so we are strongly consistent."

Answer: Overlap helps, but it does not settle concurrent writes, or a write that failed after reaching one copy, or stand-in nodes during an outage. Ask what anomaly would be unacceptable. If the answer is a double spend, use a transaction or a consensus system.

Five. A user changes their password. Another device is still logged in, and session data is cached for ten minutes.

Answer: For up to ten minutes a stolen session keeps working. Security revocation should not be eventual. Check a session version against the authoritative store, or delete the cached sessions at the moment of the change.

Six. In an interview you are asked how your news feed stays consistent. What must your answer include?

Answer: The promise for each kind of data, the odd behaviour you accept, why users will not mind, and the mechanism. Saying only "eventual consistency" tells the interviewer nothing.

## Practice

**Task one, the sorting drill, thirty minutes in writing.** For each of these, write the promise needed, the odd behaviour you accept, and the mechanism in your own stack: a bank balance after a transfer, a like count, your own profile edit, a group chat thread, the last unit at checkout, a build status badge, cursor positions in a shared document, and session revocation after a password change. **Pass:** all eight name both the behaviour and a mechanism, and you can defend each. A fair starting answer is strong for balance, stock and revocation, your own writes for the profile, causal for the chat, monotonic reads for the badge, and eventual for likes and cursors. **Fail:** any row that says "eventual" without naming what can look wrong.

**Task two, make the bug happen, forty five minutes.** Run a Postgres primary and replica with containers. Write a row to the primary and read it at once from the replica in a loop. If it is too fast to see, pause replay on the replica with the statement below, and resume it afterwards.

```sql
SELECT pg_wal_replay_pause();
SELECT pg_wal_replay_resume();
```

**Pass:** you capture a stale read, then fix it for the writing user only, and show that other users still read from the replica. **Fail:** you send every read to the primary.

**Task three, out loud, five minutes.** Explain CAP and then PACELC to an imaginary junior, using your display name bug. **Pass:** you say what C means, that partitions are not optional, and what you pay when nothing is broken. **Fail:** you say "pick two of three" and stop.

## Related docs

- [Database scaling](../database_scaling.md)
- [Consensus and coordination](consensus_and_coordination.md)
- [Distributed transactions](distributed_transactions.md)
- [Multi region disaster recovery](../resilience/multi_region_dr.md)

## Sources

- [Consistency models map, Jepsen](https://jepsen.io/consistency/models)
- [Consistency tradeoffs in modern distributed database design, Daniel Abadi](https://cs.umd.edu/~abadi/papers/abadi-pacelc.pdf)
- [Dynamo paper, Amazon](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)
- [DynamoDB read consistency](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/HowItWorks.ReadConsistency.html)
- [TrueTime and external consistency, Google Cloud](https://docs.cloud.google.com/spanner/docs/true-time-external-consistency)
