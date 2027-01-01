# Messaging Models, and How RabbitMQ, Kafka and ActiveMQ Compare

## In plain words

Sometimes one part of your system needs to tell another part that something happened, but it shouldn't have to wait around for the answer. A message broker is a middleman that holds those notes for you. The sender drops a message off and gets on with its life. The receiver picks it up when it's ready. Because neither side talks to the other directly, you can restart, scale or replace either one without the other noticing. RabbitMQ, Kafka and ActiveMQ are three popular middlemen, and they differ mostly in how they store messages and who gets to read them.

## Why it matters: the problem

Picture a FastAPI checkout endpoint. When an order comes in, it saves the order to Postgres, then calls the email service to send a receipt, then calls the inventory service, then pushes an event to analytics. All of that happens inside one HTTP request.

Now imagine it's a sale day and the email provider starts taking eight seconds per call. Your checkout endpoint now takes eight seconds too. Your worker pool fills up with requests waiting on email. New customers get timeouts, and orders that would have been perfectly fine start failing, all because of a receipt nobody needed instantly.

**The fix is to stop calling those services directly.** The endpoint saves the order, drops one "order placed" message on a broker, and returns. The email worker, the inventory worker and the analytics pipeline each read that message on their own schedule. If email is slow, only email is slow. This idea is called **decoupling**: the sender and the receivers don't need to be connected, or even running, at the same time.

You see this pattern everywhere: background jobs, notifications, clickstream analytics, or queueing long-running agent runs for a LangGraph worker.

## How it works

Let's follow one order message through RabbitMQ, the classic broker.

First, the checkout service is the **producer**. It publishes a message, say a small JSON body with the order ID, and attaches a **routing key** like `order.placed`. It doesn't send the message to a queue directly. It sends it to an **exchange**, which is RabbitMQ's sorting desk.

Second, the exchange looks at its routing rules, called bindings, and decides which **queues** should get a copy. Maybe the `emails` queue and the `inventory` queue are both bound to `order.placed`, so each gets its own copy.

Third, a **consumer**, the email worker, pulls the message from the `emails` queue and sends the receipt.

Fourth, when the work is done, the consumer sends an **acknowledgment**, or ack, back to the broker. Only then does RabbitMQ delete the message. If the worker crashes before acking, RabbitMQ puts the message back and hands it to another worker.

*Pause here: if the email worker sends the receipt and then crashes just before it acks, what happens?*

The broker never got the ack, so it redelivers the message, and the customer may get two receipts. This is called **at-least-once delivery**, and it's the normal guarantee. The practical lesson is that consumers should be **idempotent**, meaning that processing the same message twice is harmless. For example, the worker can record "receipt sent for order 42" and skip it the second time.

## The mental model

Think of a post office with three different services.

The first is a **ticket counter with a take-a-number line**. Each ticket is handled by exactly one clerk, whichever one is free next. That's the point-to-point queue: each message goes to one worker, and adding clerks speeds up the line.

The second is a **newspaper subscription**. The publisher prints one edition, and every subscriber gets their own copy. That's publish-subscribe: one message, many receivers.

The third is the **post office's logbook**. Every parcel that passes through gets written, in order, into a big ledger that's kept for, say, a week. Different auditors read the ledger, each with their own bookmark. One auditor reads live, another is two days behind, and a new auditor can start from the first page. That's a stream, which is how Kafka works. The bookmark is called an **offset**.

Mapping it back: the post office is the broker, the sorting desk is the exchange, the lines are queues, the edition is a topic, and the ledger is Kafka's log.

Where the analogy breaks: a real ledger never loses pages, but a Kafka topic deletes old data after its retention period. And a real clerk who drops a parcel loses it, while a broker redelivers any message that was never acknowledged.

## The types, from simple to deep

### The three messaging models

**Point-to-point, or queue-based.** Messages go into a queue, and only one consumer processes each message. You reach for this when you want to share out work, which means task distribution or load balancing across workers. The textbook example is an order processing system where each order is handled by exactly one worker. One honest correction to the usual phrasing: a queue gives each message to one consumer at a time, but it doesn't strictly guarantee no duplication, because of the redelivery case we just paused on.

**Publish-subscribe, or topic-based.** Messages go to a topic, sometimes called a channel, and every subscriber gets the same message. You reach for this when broadcasting events, like notifications or updates. The example is stock price updates fanning out to several trading systems at once.

**Stream processing.** Data is published as a continuous, ordered stream, and consumers process it in real time or near real time. You reach for this in event-driven systems and real-time analytics. The example is tracking user activity on a website as it happens.

### RabbitMQ: the flexible router

RabbitMQ is a traditional message broker, written in Erlang, and it supports both point-to-point and publish-subscribe. It's best for task queuing, request-response systems and lightweight event distribution.

Its data flow is the one we walked through: producers send to an exchange, the exchange routes to queues by routing key, consumers fetch from the queues, and acknowledgments confirm receipt. The standard use case is e-commerce order processing, where each order in the queue goes to one worker.

Its key strengths are reliability, flexible routing through exchanges, and protocol choice. Its native protocol is the Advanced Message Queuing Protocol, or AMQP. It also speaks MQTT, a lightweight protocol popular with Internet of Things devices, and STOMP, the Simple Text Oriented Messaging Protocol, through plugins.

The reliability needs a footnote. RabbitMQ only guarantees that messages aren't lost when you set it up for that: durable queues, persistent messages, publisher confirms so the producer knows the broker stored the message, and consumer acks. Skip those and a broker restart can lose messages.

### Apache Kafka: the distributed log

Kafka is a distributed event streaming platform rather than a classic broker. It's best for high-throughput, real-time data streaming, event sourcing and log aggregation.

Here's the flow. Producers write events to **topics**, and each topic is split into **partitions**. A partition is an append-only log: new events go on the end, and nothing in the middle changes. Each partition is copied to several brokers for fault tolerance, with the number of copies set by the topic's replication factor. Consumers read at their own pace and track their progress with an offset. Because the data stays put, a consumer can rewind and replay. Data is kept for a configured retention period, so events are still there even if nobody read them right away.

The standard example is real-time analytics on user behavior. Clicks and views stream into a Kafka topic, and analytics systems read the stream to generate insights.

Its key strengths are scalability, since a cluster handles millions of messages per second; persistence, since it stores data for the retention period; and stream processing, through tools like Kafka Streams. It speaks its own native protocol rather than AMQP.

*Pause here: why can Kafka let a new consumer replay last week's events, when RabbitMQ can't?*

Because RabbitMQ deletes a message once it's acknowledged; a queue is a to-do list. Kafka never deletes on read; a topic is a history, and each consumer just moves its own bookmark. Replay is cheap because reading changes nothing.

One modern note: newer Kafka versions run without ZooKeeper, using a built-in mode called KRaft, and RabbitMQ has added log-style streams. The line has blurred a little, but the core designs still differ.

### ActiveMQ: the Java enterprise broker

ActiveMQ is a traditional message broker like RabbitMQ, but older and built in Java. It's best for legacy systems and integration with Java applications. There are two lines today: ActiveMQ Classic, and ActiveMQ Artemis, its newer, higher-performance successor.

Its flow is simple. Producers send messages to a **destination**, which is either a queue or a topic. Queues make sure one consumer processes each message. Topics broadcast to all subscribers. Acknowledgments and transactions make it reliable. The standard example is Enterprise Resource Planning, or ERP, integration: inventory updates go onto queues for backend systems to process.

Its key strengths are compatibility with the Java Message Service, or JMS, which makes it a natural fit for Java ecosystems; reliability through message durability and transactions; and support for several protocols. Here the earlier version of this doc had a small mix-up worth fixing. JMS is a Java programming interface, not a wire protocol. ActiveMQ implements the JMS interface for Java code, and on the wire it speaks its own OpenWire protocol plus AMQP, MQTT and STOMP. JMS has since been renamed Jakarta Messaging, but most people still say JMS.

*Pause here: if JMS isn't a wire protocol, can a Python service talk to ActiveMQ?*

Yes. The Python service just uses one of the wire protocols, like STOMP or AMQP, while the Java services use JMS. That's exactly how ActiveMQ bridges legacy Java systems and newer platforms.

### What goes wrong: picking the wrong one

Imagine it's 2 a.m. and your analytics team asks why last Tuesday's dashboard is missing data. A bug in the analytics consumer was fixed this morning, and they want to reprocess Tuesday's clicks. If those clicks flowed through RabbitMQ, they're gone: they were acknowledged and deleted days ago. If they flowed through Kafka with a week of retention, you reset the consumer's offset to Tuesday and replay. Flip it around, and Kafka for image-resizing jobs means building per-message retries and routing yourself, which RabbitMQ gives you out of the box.

### Which one for a medium-sized company

**RabbitMQ** fits task-oriented workflows: email notifications, order fulfillment systems, and background jobs such as resizing uploaded images.

**Kafka** fits high-scale, real-time systems: event-driven microservices, real-time data pipelines such as streaming logs for analysis, and user activity tracking and processing.

**ActiveMQ** fits legacy or Java-heavy environments: integrating Java-based ERP systems, connecting legacy systems with modern platforms, and finance and banking systems with strict JMS requirements.

### Quick reference

In words: RabbitMQ is a message broker focused on reliability and routing, best for task queues, with moderate scalability and queue-based storage. Kafka is an event streaming platform focused on scale and speed, best for event processing, with high scalability and log-based storage per topic. ActiveMQ is a message broker focused on Java integration, best for legacy systems, with moderate scalability and queue-based storage.

| Feature              | RabbitMQ            | Apache Kafka        | ActiveMQ           |
|----------------------|---------------------|---------------------|--------------------|
| **Type**             | Message Broker      | Event Streaming     | Message Broker     |
| **Focus**            | Reliability, Routing| Scalability, Speed  | Java Integration   |
| **Best for**         | Task queues         | Event processing    | Legacy systems     |
| **Scalability**      | Moderate            | High                | Moderate           |
| **Persistence**      | Queue-based         | Topic-based (logs)  | Queue-based        |
| **Protocol Support** | AMQP, MQTT, STOMP   | Kafka-native        | JMS API; OpenWire, AMQP, MQTT, STOMP |

## Opinions worth having

Choose by the shape of the work. A job one worker should do once wants a queue, and RabbitMQ is the easy default. A fact that many systems may want to read, now or next week, wants a log, which means Kafka. ActiveMQ fits when you already live in a Java and JMS world. Choose well, and a medium-sized company gets communication that is reliable and able to grow.
