# Messaging Models, and How RabbitMQ, Kafka and ActiveMQ Compare

## In one breath

A broker holds messages so that the sender does not have to wait for the receiver. The main choice is whether you want a list of jobs that empties as work is done, or a history that many readers can go through at their own pace.

## The problem it solves

A checkout request saves the order, then emails a receipt, then updates inventory, then tells analytics. All of it happens inside one request.

On a sale day the email provider takes eight seconds. Checkout now takes eight seconds. Workers pile up waiting, and good orders start failing because of a receipt nobody needed at once.

So stop calling those services directly. Save the order, publish one "order placed" message and return. Each consumer reads it when it can. This is called decoupling.

You meet this in background jobs, notifications, activity tracking and long running agent tasks.

## Building the picture

Start with one queue. The sender adds a message, a worker takes it. Add a second worker and they share the load.

Now inventory also wants the news. With one queue, each message goes to only one of them. So give each interested party its own copy. That is publish and subscribe.

Next, what if the worker crashes halfway? The broker should not discard the message when it hands it over, only when the worker says it is done. That reply is an acknowledgment.

But the worker may finish and crash before replying. The broker delivers again. So the same work can happen twice, and your worker must make repeats harmless.

Now a different wish. A new reporting team wants last week's orders. A queue has already thrown them away. So keep every message in order in a log, delete by age and let each reader remember its own position. That position is called an offset.

Follow one order through RabbitMQ. Checkout publishes a small message holding the order identifier, with the routing key "order placed." The exchange sees two bindings, so the email queue and the inventory queue each get a copy. An email worker takes its copy. The broker marks it as handed out but keeps it. The worker sends the receipt and acknowledges, and only then is it removed.

Meanwhile the inventory service is being redeployed. Its copy simply waits. Nothing about checkout or email is affected. When inventory returns, it catches up. That waiting is the value you are paying for.

## The mental model

Think of a post office with three services.

A take a number counter: each ticket is served by one clerk, whoever is free. That is a queue.

A newspaper: one edition, a copy for every subscriber. That is publish and subscribe.

A ledger of every parcel, kept for a week. Several auditors read it, each with a bookmark. One reads live, one is two days behind and a new one starts at the first page still kept. That is a log.

The picture breaks in that a clerk who drops a parcel loses it, while a broker set up properly delivers again.

The takeaway line is this. A queue is a to do list, and a log is a diary.

## The types, going deeper

### Queues and topics

**Queue.** Each message is handled by one consumer at a time. It does not guarantee only once, because of redelivery.

**Publish and subscribe.** Every subscriber receives the message, such as a price change going to several systems.

**Stream.** A continuing ordered series that consumers process as it arrives, and may replay.

### Delivery promises

At most once means messages may be lost but not repeated. At least once means never dropped under the broker's stated conditions, but possibly repeated. Exactly once is achieved only within particular boundaries. Across an email provider or a payment, plan for at least once and make the effect safe to repeat.

```python
if not await claim(message_id):
    return  # already handled
await send_receipt(order_id)
```

This records the message identifier before doing the work and skips it if already claimed. Note the gap: a crash after claiming and before sending loses the receipt. Real designs record progress or pass the identifier to the provider.

### What goes in a message

Decide whether the message carries the facts or only a pointer. "Order forty two was placed" is small, but every consumer must then call back for details, which recreates a dependency and may read newer data. Carrying the key facts makes consumers independent, but the message is bigger and may spread personal data widely.

Either way, include an identifier for the message, the time, the type and a version. Messages outlive the code that wrote them, so add fields without removing or renaming old ones.

### RabbitMQ

A classic broker. Producers publish to an exchange, which works like a sorting desk. Rules called bindings decide which queues get a copy, often using a routing key such as "order placed." Consumers take from queues and acknowledge.

Its native protocol is AMQP, and it also supports others, including MQTT for small devices and STOMP, a simple text protocol.

Safety has to be switched on. Use durable or replicated queues, such as quorum queues, mark messages as persistent, use publisher confirms so the sender knows the broker took them and acknowledge only after the work is done.

**When to pick it.** Task queues, routing by rules and per message retry and expiry.

**What it costs.** You run a cluster and watch queue depth. Replay is not natural with ordinary queues, though RabbitMQ also offers streams.

**How it fails.** Consumers fall behind and queues grow until memory or disk alarms stop publishers. Or a bad message is requeued forever. Send it to a dead letter queue after a limit.

### Kafka

A distributed log. A topic is split into partitions, each an append only sequence. Copies are kept on several brokers. Messages with the same key go to the same partition, so their order is kept, within that partition only.

Consumers form groups. In a classic group, each partition is read by one member, so adding members beyond the number of partitions does not help. Another group reads the same data independently.

Data stays for a configured time or size, whether read or not.

Kafka version 4 removed the separate coordination system called ZooKeeper, using its own method called KRaft. It also introduced share groups, which let several consumers share records more like a queue. Check how mature they are in your version.

**When to pick it.** High volume events, many independent readers, replay and data pipelines.

**What it costs.** Partition planning and more operational knowledge.

**How it fails.** A hot key overloads one partition. A slow consumer falls so far behind that unread data expires. Rebalances pause work.

### ActiveMQ and Artemis

A traditional broker written in Java. It offers queues and topics and works with the Java messaging interface, called JMS and now Jakarta Messaging. JMS is a programming interface, not a wire protocol. Clients in other languages use protocols such as AMQP, MQTT or STOMP.

There is ActiveMQ Classic and the newer Artemis. In late 2025 the project voted to make Artemis a separate Apache project.

**When to pick it.** Existing Java enterprise systems that already use JMS.

**What it costs.** Another broker and its operational knowledge, mostly worthwhile when you already need it.

**How it fails.** Choosing it for a new service out of habit, then finding fewer people on the team who know it.

### Comparing them in words

Ask five questions. Does a message disappear when handled? In RabbitMQ and ActiveMQ queues, yes; in a Kafka topic, no. Who decides where it goes? In RabbitMQ, the exchange and its bindings; in Kafka, the producer picks a topic and the key picks the partition. How do you scale consumers? Add workers to a queue, or add partitions and group members in Kafka. Can you replay? Easily in Kafka, not from an ordinary queue. How do you handle one bad message? Queue brokers can set it aside individually; in a Kafka partition, it blocks those behind it until you skip it or move it to another topic.

### What to watch

For any of them, watch the age of the oldest unhandled message, which tells you how late users' work is. Watch depth or consumer lag, the rate of redelivery, the dead letter queue and disk space on the brokers. A queue with no consumer at all should raise an alert quickly.

### When the broker is the problem

Brokers fail too. Run more than one copy across zones. Decide what the producer does when publishing fails: retry, store in an outbox or tell the user. Do not silently drop the message. Set limits on how large queues may grow, and know what happens at the limit, whether publishers are blocked, new messages refused or old ones thrown away.

Take a concrete case. The broker is unreachable for five minutes during a sale. With an outbox, orders are still saved along with their pending messages, and a publisher sends them when the broker returns. Without one, you have orders with no receipts and no record of which ones.

### Enterprise integration

A common ActiveMQ setting is a company's planning system sending inventory updates to queues that warehouse and billing systems consume. The systems are old, were built by different teams and must not be changed often. The broker lets a newer Python service join by speaking a supported protocol, without touching the others.

## In the real world

Analytics had a bug and wants to reprocess last Tuesday. With RabbitMQ queues, those messages were acknowledged and removed. With Kafka and a week of retention, you move the group's offset back and replay. Replaying repeats side effects, so emails must not be in that path without protection.

Now image resizing: each job should be done once, failed ones retried with delay and hopeless ones set aside. A queue broker gives much of that directly. In Kafka you build retry topics yourself.

For a medium sized company: background jobs fit RabbitMQ, event history with many readers fits Kafka and Java integration fits ActiveMQ. A small system may need none of them. A table in Postgres read with skip locked rows can be a perfectly good queue.

### A note on ordering and retries

These two pull against each other. If a message fails and you retry it later, newer messages overtake it. For a receipt that hardly matters. For account updates it does: an old change applied after a newer one undoes it. Either hold back later messages for the same key until the earlier one succeeds, which slows that key, or give each update a version and ignore anything older than what you have.

Say which you chose and why. Interviewers care more about that reasoning than about the broker's name.

## Where people get confused

Adding a broker does not remove failure. It moves it. Now messages can be late, repeated or stuck.

Saving to the database and publishing are two separate writes. If one fails, they disagree. Use an outbox: store the message in the same transaction and publish it afterwards.

## Questions to sit with

One. The worker sends the receipt and crashes before acknowledging.

Answer: It is delivered again. Make sending idempotent, ideally with a key the provider honours.

Two. Ten consumers, six partitions, one group.

Answer: Four sit idle.

Three. The queue grows all day.

Answer: Arrival exceeds processing. Add consumers, speed up the work or limit producers. Watch the age of the oldest message.

Four. Why can Kafka replay when a queue cannot?

Answer: Reading does not delete. Each group only moves its own position.

Five. You need strict order for each customer.

Answer: Key by customer, so one partition holds them, and process them one at a time.

Six. Can a Python service use a JMS broker?

Answer: Yes, over a wire protocol the broker supports.

Seven. An interviewer asks why not call the service directly.

Answer: Call directly when you need the answer now. Use a broker when the work can wait and the sender should survive the receiver being down.

## Practice

**Task one, forty five minutes.** Run RabbitMQ locally, kill a worker before it acknowledges. **Pass:** you see redelivery and handle it without a duplicate effect. **Fail:** automatic acknowledgment hides it.

**Task two, forty five minutes.** In Kafka, run two groups and reset one to the start. **Pass:** one replays while the other is unaffected. **Fail:** you cannot explain offsets.

**Task three, out loud, five minutes.** Choose for receipts, clickstream and agent runs. **Pass:** each has delivery, retry and replay reasons. **Fail:** the same broker for all without reason.

## Related docs

- [What is a protocol](What_is_a_Protocol.md)
- [Kafka internals](data/event_driven_kafka.md)
- [Idempotency and retries](data/idempotency_retries.md)
- [Distributed transactions](data/distributed_transactions.md)

## Sources

- [Reliability guide, RabbitMQ](https://www.rabbitmq.com/docs/reliability)
- [Kafka 4.0 release announcement](https://kafka.apache.org/blog/2025/03/18/apache-kafka-4.0.0-release-announcement/)
- [Apache Artemis becomes its own project](https://artemis.apache.org/news/artemis-tlp)
