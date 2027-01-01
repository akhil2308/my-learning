# Event-Driven Architecture & Kafka Internals

*Companion doc: `../Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md` compares brokers side by side. This one goes a level deeper: how Kafka actually works inside, and the architectural patterns people build on top of it.*

## In plain words

Kafka is not really a queue. It is a giant shared notebook that services write events into, one line after another, and reading a line never erases it. Everyone who is interested keeps their own bookmark and reads at their own pace. Because nothing disappears when someone reads it, many teams can follow the same stream, and anyone can flip back and re-read history. On top of that notebook, people build event-driven systems, where services announce facts like "an order was placed" and other services react, without anyone calling anyone directly.

## Why it matters: the problem

Picture your agent-building platform. When a user deploys an agent, several things must happen: billing records usage, monitoring starts a dashboard, the audit log writes an entry, and a search index picks up the new agent's name. The naive design is that the deploy API calls all four services over HTTP, one after another. Now the deploy endpoint is only as available as the weakest of those four. When monitoring is slow, deploys are slow. When the audit team adds a fifth consumer, they have to change your deploy code.

Event-driven design flips this. The deploy service writes one fact, `AgentDeployed`, into Kafka and moves on. Each of the other services reads that fact on its own schedule. If monitoring is down for ten minutes, it simply catches up when it comes back, because the event is still sitting in the log. A new team can start consuming tomorrow without touching your code, and can even replay last month's events to backfill.

In practice Kafka shows up in order pipelines, clickstream and telemetry ingestion, change-data-capture feeds out of Postgres, audit trails, and as the backbone feeding search indexes, caches and warehouses. The catch is a new set of ways to lose or duplicate data, nearly all of which come down to one question: when does the consumer say "I'm done with this message"?

## How it works

Let's follow one event, an `OrderPlaced` for order 7, from producer to consumer.

First, the order service produces the event to a topic called `order-events`. A **topic** is split into several **partitions**, and each partition is its own ordered, append-only log. Kafka picks the partition by hashing the record's key. With the key `order_id = 7`, the partition is the hash of 7 modulo the number of partitions, so every event for order 7 always lands in the same partition. That is what keeps them in order relative to each other.

Second, the event is appended to the end of that partition and gets an **offset**, which is simply its position number in the log, like line 1,042. The partition's leader broker stores it, and follower brokers copy it.

Third, consumers read. The shipping service runs three consumer processes, all in a **consumer group** called `shipping`. Kafka assigns each partition to exactly one consumer in that group, so the partition holding order 7 is read by just one shipping process, in order. Meanwhile the analytics team runs its own group called `analytics`, which independently reads every partition from its own position. The two groups don't affect each other at all.

Fourth, the shipping consumer processes the event, say by inserting a shipment row into Postgres, and then **commits its offset**. It tells Kafka "group `shipping` has finished up to offset 1,042 on this partition." If that process crashes and another takes over, the new one resumes from the last committed offset.

Fifth, the event stays in the log until the topic's retention time or size limit removes it, maybe after seven days. Reading it did not delete it. If the analytics team ships a bug and wants to reprocess, they rewind their group's offset and read the same events again.

*Pause here: in step four, what happens if the consumer crashes after inserting the shipment row but before committing the offset?*

The replacement consumer starts from the old committed offset, so it reads order 7's event again and tries to insert the shipment a second time. This isn't a rare edge case. It is the normal behaviour of a correctly built Kafka consumer, and it is why the rest of this doc keeps saying "make the consumer idempotent."

## The mental model

Think of Kafka as **a set of shared ledgers in a records office**, not a ticket queue at a deli counter.

- The office is the Kafka cluster.
- Each ledger book is a partition. A topic is a shelf of ledger books on one subject.
- Each numbered line in a book is an offset. Clerks only ever write on the next empty line, and nobody erases or edits old lines.
- The rule for which book a line goes into is "by customer": all of customer 7's entries go into the same book, so they read in the right order. That rule is the partition key.
- A team of readers is a consumer group. Each book is handed to exactly one reader on a team, so two readers never fight over the same book, and a team can have at most as many busy readers as there are books.
- Each team keeps its own bookmark in each book. That bookmark is the committed offset. Another team has different bookmarks, which is why many teams can read the same books without taking anything from each other.
- The office throws away pages older than a week, whether or not anyone has read them. That is retention by time or size, not by consumption.
- Photocopies of each book sit in other rooms. Those are the follower replicas.

Contrast that with a deli queue, which is what RabbitMQ or SQS feel like. You take a ticket, you're served, and your ticket is gone. Nobody else can be served from your ticket, and nobody can go back.

**Where the analogy breaks:** in a real office, adding a new ledger book wouldn't move existing customers. In Kafka, adding partitions changes the hash-modulo math, so new events for customer 7 may start landing in a different book from their old ones. The analogy also hides that a book can be taken from one reader and handed to another mid-page during a rebalance, which is where many duplicates come from.

## The types, from simple to deep

### 1. Topics, partitions and offsets: the storage layer

A topic splits into partitions, each an ordered, immutable log, and each record has an offset. Almost every Kafka guarantee depends on this layer.

The most important fact is that **ordering is guaranteed only within a partition**. There is no ordering across partitions. So events that must stay in order must share a partition, which means they must share a key, because `partition = hash(key) % num_partitions`. Choose the key as "the unit whose events must stay ordered", usually something like `user_id` or `order_id`.

The partition count is also your **parallelism ceiling**. Within one consumer group, the most useful consumers you can have equals the number of partitions, and extra consumers sit idle. You might plan to just add partitions later. The trouble is that changing the count changes the modulo, so keys get remapped and per-key ordering breaks at the transition. Consistent hashing exists to soften exactly this kind of remapping elsewhere; compare `consistent_hashing.md`. The practical advice is to overprovision modestly up front, for example three to six times the number of consumers you expect.

Retention is by time or size, not by consumption. Consumers reading the same topic don't take messages from each other, and replay just means rewinding offsets. **This is the property queues don't have.**

Replication works per partition: one leader plus followers, and producers and consumers talk to the leader. For durable writes, use `acks=all` with `min.insync.replicas=2`. The in-sync replicas, or ISR, are the followers caught up with the leader, so with those settings a write is only confirmed once at least two caught-up copies have it.

### 2. Consumer groups: the scaling layer

A consumer group is how you scale reading. Within a group, each partition is owned by exactly one consumer. That gives you the **competing-consumers** pattern, meaning several workers share the load, while per-key ordering is preserved. Different groups each get all the messages independently, which is classic publish-subscribe, because offsets are tracked per group.

**Rebalancing** happens when a consumer joins, leaves or dies: Kafka reassigns partitions among the group's members, and processing on the affected partitions pauses briefly. Frequent rebalances are a classic production pain. They usually come from crash-looping pods, or from processing so slow that the consumer doesn't poll again within `max.poll.interval.ms`, so Kafka decides it's dead and removes it. In older setups a rebalance paused the whole group. Cooperative rebalancing, and the newer consumer group protocol that became generally available in Kafka 4.0, move only the partitions that need to move. That shortens the pause, but it doesn't stop uncommitted messages from being redelivered.

**Consumer lag** is the latest offset in a partition minus the group's committed offset, and it is the single most important health metric. Growing lag means consumers are falling behind, and that is your backpressure signal; see `../requests/backpressure_load_shedding.md`.

Imagine it's 2 a.m. and lag on `order-events` is climbing. One consumer pod keeps getting killed by Kubernetes for running out of memory. Each death triggers a rebalance, which pauses partitions and redelivers whatever wasn't committed, so the group spends more time rebalancing than working. Adding consumers makes it worse, because more members means more rebalances. The fix is to stop the crash loop.

### 3. Delivery semantics: where the bugs live

The crux is **when the consumer commits its offset relative to doing the work.**

If you commit before processing, a crash after the commit but before the work finishes means the message is skipped forever. That is *at-most-once* delivery.

If you commit after processing, a crash after the work but before the commit means the message is redelivered and processed again. That is *at-least-once* delivery, and **it is the default reality** of any sane Kafka consumer.

*Pause here: Kafka advertises exactly-once semantics. Doesn't that make duplicates go away?*

Only inside Kafka. Producer idempotence plus Kafka transactions make exactly-once real for pipelines that read from Kafka, process, and write back to Kafka, which is what Kafka Streams does. The moment a side effect leaves Kafka, such as a database write or an email, you're back to at-least-once plus an idempotent consumer. You dedupe on the event ID, use an upsert, or use the inbox pattern, which is a table of processed event IDs written in the same transaction as the side effect. Design every consumer to be idempotent, and treat claims of exactly-once semantics, or EOS, with suspicion. The full pattern is in `idempotency_retries.md`.

The last trap is **poison messages**, records that always fail, perhaps because they're malformed. Since a partition is processed in order, one bad record halts everything behind it. The standard answer is to retry a fixed number of times, then send the record to a **dead-letter topic** and raise an alert, so the partition keeps moving.

### 4. Events as facts: the baseline of event-driven architecture

Event-driven architecture, or EDA, starts from one idea: services publish immutable facts, like `OrderPlaced`, rather than commands, like "ship this order." Consumers decide for themselves how to react. This decouples teams and runtimes, and new consumers attach without touching producers.

The costs are real. You get eventual consistency between services; see `consistency_models.md`. You lose easy visibility of a flow, so you need tracing across asynchronous hops. And you need **schema governance**, because events are now your public API. That means a Schema Registry with Avro or Protobuf, and backward-compatible evolution: add optional fields, and never repurpose an existing one.

You also have to publish reliably. If your service writes to Postgres and then separately publishes to Kafka, a crash between the two silently loses the event. Publish via the **outbox** pattern instead; see `distributed_transactions.md`.

There's also a choice about how much an event carries. An **event notification** is thin, carrying only something like `order_id`. Consumers then call back to the producer for the details, and the coupling you tried to remove comes back. **Event-carried state transfer** is fat, carrying a full snapshot. Consumers are self-sufficient, but payloads are bigger and versioning carries more weight. The sensible default is fat-ish: include what consumers need so they don't have to call back.

### 5. Event sourcing

In event sourcing, current state isn't stored directly. It is **derived**. You persist the full sequence of events, such as `AccountOpened`, then `Deposited(500)`, and so on, and fold over them to compute the current state. For speed, you snapshot periodically so you don't replay from the start every time.

The benefits are a free audit log, time travel ("what was the state last Tuesday?"), and the ability to build brand-new projections retroactively from history. The costs are heavy: you live with event schema evolution forever, querying is unfamiliar, and you must design event granularity carefully up front. So treat it as a **niche tool**. Apply it to the one aggregate that truly needs auditability, like a ledger or an order lifecycle, not to the whole system.

### 6. CQRS

Command Query Responsibility Segregation, or CQRS, separates the **write model** from the **read models**. The write model is normalized and enforces invariants. The read models are denormalized projections built by consuming events, for example into Postgres views, Elasticsearch, or Redis. Each side scales and evolves independently. The price is that reads are eventually consistent with writes, so the UI has to tolerate a short gap. CQRS pairs naturally with event-driven architecture and event sourcing, but it's overkill when a read replica would do.

### 7. Stream processing

Stream processing is the layer above plain consumers, for when your logic goes beyond "handle one message." It means stateful transforms over streams: joins, time windows and aggregations. The two names to know are Kafka Streams and Apache Flink.

### 8. When not to use Kafka

For simple task distribution, like sending an email or resizing an image, with no need for replay, ordering or fan-out, a queue such as SQS or RabbitMQ is **less machinery**. You get per-message acknowledgement, dead-lettering and delayed delivery built in, and no partition math. Kafka earns its complexity when you need multiple consumers of the same stream, replay, per-key ordering, high throughput, or stream processing. Recent Kafka releases have also been adding queue-style "share groups", where several consumers share a partition with per-message acknowledgement. Check how mature that is in your Kafka version before you rely on it.

## Practice rep (60 min, pass/fail) — Session 21 [INTERVIEW-CRITICAL]

*Covers this doc and `../Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md` in one rep.*

**The delivery-semantics drill.** Use a local Kafka with a single broker in `docker compose`, or pen and paper if you're short on time. Either way, the graded artifact is written.

1. Twenty-five minutes. Design, with a diagram and notes, a consumer for `order-events` that achieves **at-least-once delivery with exactly-once effect**. It uses manual offset commit *after* processing, an idempotent handler keyed by event ID (see `idempotency_retries.md`), and a dead-letter queue after a fixed number of failures. Annotate the two crash windows: a crash before commit leads to redelivery, and the dedupe catches it; a crash after processing but before commit is handled the same way. Also explain why committing *before* processing silently loses messages.
2. Twenty minutes. The rebalance question: what happens to in-flight messages when a consumer joins or leaves the group? Where can duplicates come from even with correct commits? Your answer must involve partition reassignment and the redelivery of uncommitted offsets.
3. Fifteen minutes. Quiz yourself in writing, one paragraph each. First, when does per-key ordering break? Think about repartitioning, a change of key, and retries done out of band. Second, choose Kafka or RabbitMQ for each of these: email sending, an audit log with replay, and a clickstream of 50,000 messages per second. Pick and justify each using the "when not to use Kafka" section.

**Pass:** both crash windows are annotated correctly, the rebalance answer names redelivery of uncommitted offsets, and all three quiz picks match this doc's decision logic, with reasons.
**Fail:** a design that commits offsets before processing, or ordering claims that ignore repartitioning.

## Related

- `../Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md`
- `distributed_transactions.md` (outbox)
- `consistency_models.md`
- `id_generation.md` (event IDs)
