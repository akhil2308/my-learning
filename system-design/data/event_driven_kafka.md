# Event Driven Architecture and Kafka Internals

## In one breath

Kafka is less like a queue and more like a shared logbook. Services write down what happened, one line after another, and reading a line does not erase it. Each reader keeps its own bookmark and goes at its own pace. The hard part is deciding when a reader may say, "I am done with this line."

## The problem it solves

Think about your agent building platform. When a user deploys an agent, several things should happen. Billing records it, monitoring sets up a dashboard, the audit log gets an entry, and search learns the new agent's name.

The simple design has the deploy endpoint call all four services, one after another. Now deploying works only when all four work. When monitoring is slow, deploys are slow. When a fifth team wants to know about deploys, they have to ask you to change your code.

Event driven design turns this around. The deploy service writes one fact, "agent deployed," and moves on. Each interested service reads that fact when it can. If monitoring is down for ten minutes, it catches up afterwards, because the fact is still there. A new team can start reading tomorrow without touching your code.

You meet this in order pipelines, in collecting clicks and telemetry, in streaming database changes out of Postgres, in audit trails, and in keeping search indexes and caches up to date. The price is a new family of ways to lose or repeat work.

## Building the picture

Start with the smallest version: one file that only grows. A producer, meaning a service that writes, adds a line at the end. A consumer, meaning a service that reads, remembers the number of the last line it finished. That line number is called an offset. This is already the heart of Kafka.

Now one file is too small and one reader too slow. So split it into several files, called partitions. The whole named collection is a topic. Follow one event, "order seven placed," in a topic called order events.

The producer must pick a partition. Each event carries a key, here the order number. Kafka hashes the key and uses it to choose, so every event about order seven lands in the same partition. That matters, because Kafka keeps order only inside a partition. Order seven's "placed" will always be read before its "cancelled." Events in different partitions have no order between them.

The event is appended and gets its offset. A partition lives on one server, called its leader broker, and other brokers copy it, so one machine failing does not lose it.

Now reading. The shipping service runs three processes that share a name, a consumer group. Kafka gives each partition to exactly one member of the group. So they split the work, and no two of them handle order seven at once. The analytics team runs a different group, which reads everything again with its own bookmarks. Neither group affects the other.

A shipping process reads order seven, writes a shipment row into Postgres, and then tells Kafka, "my group has finished up to this offset." That is a commit. If the process dies, its replacement starts from the last commit.

The event is not deleted by being read. It stays until the topic's time or size limit removes it. If analytics ships a bug, they can move their bookmark back and read the week again.

Pause here. The shipping process writes the row, and crashes before committing. What happens? The replacement reads order seven again and tries to create a second shipment. This is not a rare corner. It is the normal behaviour of a correctly built consumer, and the reason every consumer must be idempotent, which means doing it twice has the same effect as doing it once.

## The mental model

Picture a records office with shelves of ledgers.

The office is the Kafka cluster. A shelf on one subject is a topic. Each ledger book is a partition. Each numbered line is an offset, and clerks only write on the next empty line. The rule that all of one customer's entries go in one book is the partition key. A team of readers is a consumer group, and each book is handed to one reader in the team. Each team's bookmark is its committed offset. The office throws away old pages after a set time, whether anyone read them or not. Photocopies in another room are the replicas.

Compare that with the token counter at a bank. Your token is called, you are served, and the token is finished. That is how an ordinary message queue feels.

The picture misleads in two places. Adding a new book changes which book a customer's new entries go to. And a book can be taken from one reader and given to another partway through, which is where many repeats come from.

The takeaway line is this. Reading never removes anything, so every reader must keep its own place honestly.

## The types, going deeper

### Topics, partitions and keys

This is the storage layer, and most guarantees depend on it. Choose the key as the thing whose events must stay in order, usually a user or an order.

The number of partitions is the ceiling on parallel work within one group. A seventh reader on six partitions sits idle. You can add partitions later, but the key to partition calculation changes, so a key's new events may land somewhere else, and order across the change is lost. Start with somewhat more than you need, perhaps a few times the number of readers you expect.

**When to pick more partitions.** High throughput, or slow processing per event.

**What it costs.** More files and connections for the brokers, and longer recovery.

**How it fails.** A poor key sends most traffic to one partition. One huge customer becomes one overloaded reader while the others rest.

### Durability settings

Replicas that are fully caught up form the in sync replica set. A producer can ask for an acknowledgement from all of them. A second setting says how small that set may become before writes are refused.

```
replication.factor = 3
min.insync.replicas = 2
acks = all
```

With three copies, a minimum of two and acknowledgement from all in sync copies, a confirmed write exists on at least two machines.

**When to pick it.** Orders, payments, anything you cannot recreate.

**What it costs.** A little latency, and writes stop if too few copies are healthy.

**How it fails.** Setting acknowledgement from all but leaving the minimum at one. If the other copies fall behind, "all" means only the leader. Also, allowing an out of date copy to become leader trades lost data for availability.

### Consumer groups and rebalancing

Within a group, members compete for work. Across groups, everyone gets everything. So one system gives you both a work queue and publish and subscribe.

When a member joins, leaves or is judged dead, partitions are handed out again. This is a rebalance. A consumer can be judged dead simply because it took too long before asking for the next batch. Older protocols paused the whole group. Kafka version four made a newer protocol generally available, which moves partitions step by step. Consumers have to opt into it.

The health number to watch is consumer lag, the gap between the newest offset and the committed one. Growing lag means you are falling behind.

Imagine lag climbing at two in the morning. One reader keeps running out of memory and restarting. Every restart causes a rebalance, and uncommitted work is done again. Adding more readers does not help. Fix the crash.

**How it fails.** Slow handlers cause rebalances, which cause repeats, which make the handlers slower.

### Delivery guarantees

Everything turns on when you commit.

Commit before doing the work, and a crash means the event is skipped forever. That is at most once. Commit after doing the work, and a crash means the event is done again. That is at least once, and it is what you should normally want.

Exactly once exists, within limits. An idempotent producer stops its own retries from writing duplicates. Transactions let a program write to several partitions and commit its reading position as one all or nothing step. Together they work for pipelines that read from Kafka and write back to Kafka. Once you send an email or write to your own database, Kafka cannot take that back.

So for outside effects, make the consumer idempotent. Give every event an identifier. In the same database transaction as your change, insert that identifier into a table of processed events. If it is already there, skip. This is called the inbox pattern.

**How it fails.** The check and the change happen in separate transactions, and a crash falls between them.

### Poison messages

One record that always fails, perhaps because it is malformed, blocks everything behind it in that partition. Retry a few times, then move it to a separate dead letter topic, and raise an alert.

**What it costs.** That event is now out of order compared with later ones for the same key.

**How it fails.** Nobody watches the dead letter topic, and it becomes a quiet bin of lost orders.

### Events as facts

An event states something that happened, such as "order placed." A command asks for something, such as "ship this." With events, readers decide what to do, so new readers need no change to the writer.

A thin event carries only an identifier, and readers call back for details, which ties them to the writer again. A fuller event carries what readers need, at the price of size and careful versioning. Events are a public interface, so add optional fields, and never change the meaning of an old one. A schema registry enforces that.

The main price of events is that services are briefly out of step with one another, which is eventual consistency, so screens and downstream jobs must tolerate it.

Publishing safely needs care. If you save to the database and then separately publish, a crash in between loses the event. The outbox pattern writes the event into a database table within the same transaction, and a separate process publishes it from there.

**How it fails.** Nobody can see the whole flow any more, so carry a trace identifier on every event. Your OpenTelemetry work helps here.

### Event sourcing and separate read models

Event sourcing stores the full list of events and calculates current state from them, saving a snapshot now and then to avoid replaying everything. You get history and an audit trail. You also live with old event shapes forever.

A related idea has a long name, command query responsibility segregation, shortened to CQRS. One model handles writes and enforces rules. Separate read copies, built from events, serve queries, perhaps from a search engine or Redis.

**When to pick them.** One area that truly needs history, such as a ledger.

**What it costs.** Readers see changes late, and the screen must cope.

**How it fails.** Applied to the whole system, where a read replica would have done.

Processing that joins, counts over time windows or aggregates streams has its own tools, mainly Kafka Streams and Apache Flink.

### Queues, and when not to use Kafka

For handing out independent tasks, such as resizing images or sending emails, a queue such as RabbitMQ or Amazon's Simple Queue Service is less machinery. You get acknowledgement per message and dead lettering without planning partitions.

Kafka now has queue style reading too, called share groups. Several consumers can take records from the same partition and acknowledge them one by one. It was early access in version four, and the project calls it production ready in version four point two. Check your version. It does not give you the per key order that ordinary groups give.

Choose Kafka when several systems read the same stream, when you need replay or order per key, or when volume is very high.

## In the real world

LinkedIn, where Kafka was created, reported in 2019 that it handled more than seven trillion messages a day, across more than one hundred clusters and four thousand brokers.

Kafka itself has changed. Version four, released in 2025, was the first to run entirely without ZooKeeper, a separate coordination system that older clusters needed. Kafka now coordinates itself using a mode called KRaft. Interview answers that still require ZooKeeper are out of date.

## Questions to sit with

One. Events for one account are sometimes processed out of order. Give two likely causes.

Answer: The producer may not be using the account as the key, so its events go to different partitions. Or the partition count was increased, which moved the key. A third suspect is your own code, handing records from one partition to several threads, or retrying one later while newer ones carry on.

Two. A topic has six partitions and you run ten consumers in one group. Lag keeps growing. What do you do?

Answer: Four consumers are idle. Make each event cheaper to handle, or batch the database writes, or process different keys concurrently inside a consumer while committing carefully. Adding partitions raises the ceiling, but changes where keys go.

Three. Your consumer calls a payment provider and then commits. Finance finds some customers charged twice.

Answer: A crash or rebalance between the charge and the commit caused redelivery. Send the provider an idempotency key built from the event identifier, and record processed events. Exactly once settings in Kafka cannot undo an outside charge.

Four. Lag jumps every time you deploy. Why, and what helps?

Answer: Each stopping and starting member triggers a rebalance. Shut consumers down cleanly so they commit and leave, roll pods a few at a time, and consider the newer group protocol or stable member identities.

Five. A teammate saves an order to Postgres and then publishes the event. Occasionally shipping never hears about an order.

Answer: The process sometimes dies between the two steps. Write the event to an outbox table in the same transaction as the order, and publish from the table. Expect that to publish twice now and then, so readers must be idempotent.

Six. You need to send welcome emails, with no replay and no ordering. A colleague proposes Kafka because the company has it.

Answer: It is a fair choice if the cluster is already well run, with a dead letter topic and idempotent sending. On its own merits a plain queue is simpler. Say both, and decide by what your team can operate.

## Practice

**Task one, design rep, twenty five minutes.** Design a consumer for order events that never loses an order and never ships twice. Write where the commit happens, the inbox table, and the dead letter path. Then mark the crash before the database change, and the crash after it but before the commit. **Pass:** both crashes end in exactly one shipment. **Fail:** any commit before the work.

**Task two, forty five minutes, make duplicates happen.** Run a single Kafka broker in a container. Write a consumer that records each order in Postgres, sleeps, then commits. Kill it during the sleep and restart it. **Pass:** you show the duplicate, add a unique constraint on the event identifier, repeat, and show one row. **Fail:** you only read about it.

**Task three, twenty minutes.** With six partitions, start one consumer, then three, then eight, and print which partitions each one owns. **Pass:** you predict the assignment first, including who sits idle. **Fail:** you cannot explain the pauses you saw.

**Task four, out loud, five minutes.** Pick Kafka or a queue for email sending, an audit log that must be replayed, and fifty thousand click events a second. **Pass:** each choice comes with the property that decides it. **Fail:** you answer "Kafka is faster."

## Related docs

- [Messaging models compared](../Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md)
- [Distributed transactions and the outbox](distributed_transactions.md)
- [Idempotency and retries](idempotency_retries.md)
- [Consistency models](consistency_models.md)
- [Identifier generation](id_generation.md)

## Sources

- [Apache Kafka design, including delivery semantics](https://kafka.apache.org/43/design/design/)
- [Apache Kafka 4.0 release announcement](https://kafka.apache.org/blog/2025/03/18/apache-kafka-4.0.0-release-announcement/)
- [Apache Kafka 4.2 release announcement](https://kafka.apache.org/blog/2026/02/17/apache-kafka-4.2.0-release-announcement/)
- [Kafka at LinkedIn](https://engineering.linkedin.com/blog/2019/apache-kafka-trillion-messages)
