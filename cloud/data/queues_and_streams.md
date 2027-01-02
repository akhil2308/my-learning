# Queues and streams

## In one breath

A queue holds work until somebody does it, and then the work is gone. A stream keeps a record of what happened, and many readers can go through it at their own pace. Both let one service stop waiting for another, and both will sometimes deliver the same thing twice.

## The problem it solves

A user uploads a document to your API. The service must extract the text, split it, create embeddings and save them. Doing all of that inside the request takes a long time, and the client times out.

The wrong fix is to start a background task inside the web process and return at once. It works in testing. Then you deploy, the process is replaced, and every task that was running disappears without a trace. No one knows which documents were never processed.

The second wrong fix is to add a queue and assume the problem is solved. A worker takes a message, spends six minutes on it, and the queue decides the worker has died because its time limit was shorter. A second worker starts the same job. The user now has every paragraph indexed twice.

The real job has three parts. The work must survive a crash. Doing it twice must be harmless. And work that can never succeed must be set aside where a person can see it.

You meet this whenever a request is too slow to finish while the caller waits, when one event must reach several systems, and when traffic arrives faster than you can process it.

## Building the picture

Start with the simplest version. The API writes a message saying, process document number forty two. A worker reads it, does the job and deletes it. The API answers immediately.

Now let the worker crash halfway. If reading a message removed it, the work is lost. So queues do not remove a message when it is read. They hide it for a while. The worker deletes it only after finishing. If the worker says nothing and the time runs out, the message appears again for someone else.

That hiding time has different names. Amazon calls it a visibility timeout. Azure calls it a lock. Google calls it an acknowledgement deadline. The idea is the same, and it is a lease: you hold the message for a limited time, and you must finish or ask for more.

This creates the next problem. The worker might finish the job and crash just before deleting the message. The message comes back and the job runs again. No setting on the queue fully removes this, because your database and the queue are two separate systems. So the worker must be idempotent, which means that doing the same job twice gives the same result as doing it once.

For the document, that could mean deriving each chunk's identifier from the document and its position, and replacing rows instead of inserting new ones.

Next, imagine a message that always fails, perhaps a corrupted file. It is delivered, fails, returns and fails again, forever. So after a set number of attempts, the queue moves it to a second queue for failed messages, called a dead letter queue. Someone must watch that queue. A dead letter queue nobody reads is only a slower way of losing data.

Finally, suppose three different teams care that a document was uploaded. With one queue, each message goes to one worker, so they would steal from each other. You need either a copy of the message for each team, or a stream that each team reads separately.

## The mental model

Think of the difference between a pile of tickets at a counter and a printed logbook.

Tickets are a queue. A clerk takes one, handles it and throws it away. More clerks clear the pile faster.

The logbook is a stream. Entries are added at the end and stay for a while. Each reader keeps a bookmark. The accounts team can be on page ten while the search team is on page three, and a new team can start from page one.

The takeaway line is this. A queue hands out tasks, a stream keeps history, and in both your handler must survive seeing the same thing twice.

## The types, going deeper

### Queues, publish and subscribe, and streams

A queue gives each message to one consumer among many. Use it for tasks.

Publish and subscribe gives each message to every subscription. Use it when one event has several independent interests. Within one subscription, several workers can still share the load.

A stream, also called a log, is split into partitions. Events are appended to a partition and kept for a retention period, whether or not anyone has read them. A consumer remembers its position, called an offset, and can move backwards to replay.

### The names on each cloud

On Amazon, the queue is SQS, publish and subscribe is SNS, and the stream is Kinesis, with managed Kafka also available. EventBridge routes events by rules.

On Azure, Service Bus offers queues and topics, Event Hubs is the stream and Event Grid routes events.

On Google Cloud, Pub/Sub covers both queue style and publish and subscribe use. One subscription shared by many workers behaves like a queue, and several subscriptions give each reader its own copy. Google also offers a managed Kafka service.

### Timeouts and limits

These are defaults worth knowing, because the defaults cause the surprises. Check the current documentation before relying on them.

Amazon SQS hides a received message for thirty seconds by default, and you can extend that up to twelve hours from the first receive. Messages are kept for four days by default and at most fourteen days. A message can be up to one mebibyte, and a larger payload belongs in object storage with a pointer in the message.

Azure Service Bus locks a message for one minute by default and five minutes at most, and a longer job renews the lock.

Google Pub/Sub waits ten seconds for an acknowledgement by default, up to six hundred seconds, and client libraries usually extend it for you.

The practical rule is to set the timeout a little above your normal job time, and to extend it while a long job is still making progress. Too short causes duplicate work. Too long means a crashed job waits a long while before anyone retries it.

### Delivery guarantees

At most once means a message may be lost but is never repeated. At least once means it is never silently lost but may be repeated. Most systems you will use are at least once.

Exactly once is the phrase to be careful with. Some services offer it inside their own boundary, under stated conditions. It does not automatically cover your email provider or your database. In an interview, say that you get exactly once effects by combining at least once delivery with idempotent handling.

### Ordering

Strict order across everything means one lane, and one lane limits speed. What you usually need is order for each key, for example all events for one order or one document.

Amazon offers first in, first out queues with a message group identifier. Kafka, Kinesis and Event Hubs keep order within a partition, and a partition key sends related events to the same one. Choose a key with many different values, or one busy key will fill one partition while the others sit idle.

### Partitions and consumer groups

In a stream, a consumer group is one application reading the stream. Each partition is read by one active member of the group at a time. So the number of partitions limits how many members can do useful work.

If you have six partitions and start ten readers, four of them wait. Choose the partition count with future growth in mind, because changing it can be restricted, and it can change which partition a key goes to.

Readers save their position, which is called checkpointing or committing. Save it after the work is done. If you save it before, a crash skips events.

### The outbox pattern

Your API saves an order in the database and then publishes an event. If it crashes between the two, the order exists and nobody hears about it. Reversing the order gives an event for an order that was never saved.

The fix is to write the order and a row in an outbox table in one database transaction. A separate process reads the outbox and publishes, marking rows as sent. It may publish twice, which is fine because consumers are idempotent.

### Backpressure

A queue absorbs a burst. It does not absorb a permanent shortfall. If messages arrive at a hundred a second and you process eighty, the backlog grows by twenty every second, without end.

Watch the age of the oldest message more than the count. Age tells you how late your users' work is. Then add workers, make each job cheaper, or slow the producers and say so honestly.

More workers also mean more database connections and more calls to outside services. Scale up to the limit of the slowest thing behind the queue, and no further.

### A walked example

The API receives the upload and stores the file in object storage. In one transaction it writes the document row as pending, plus an outbox row. It returns the document identifier with a status of accepted.

A publisher sends a small message holding the identifier, not the file. A worker receives it and checks the row. If the document is already indexed, it deletes the message and stops.

Otherwise it parses and embeds, extending its lease as it goes. It writes the chunks using stable identifiers, marks the document ready in the same transaction, and only then deletes the message.

If the embedding provider is rate limiting, the worker releases the message with a delay that grows on each attempt. If the file is corrupt, retrying cannot help, so it marks the document failed with a reason and does not burn through every attempt.

### Where a workflow engine fits

A queue carries one step well. When a job has many steps, waits for hours, needs compensation or must remember where it was, you start building state machines by hand. That is the point to consider a durable workflow engine such as Temporal, or a cloud workflow service.

### Streams compared with queues, in one decision

Ask whether anyone will need to read the same events again. If the answer is yes, because you may rebuild a search index or add a new consumer later, use a stream and set retention to match.

If the answer is no, and each item is a task with its own retries and failure handling, use a queue. It is simpler to operate and one bad message does not block the ones behind it.

In a stream, one event that always fails can hold back its whole partition. You must decide in advance to retry, set it aside to another place or stop.

## In the real world

Think about an agent platform where users start long runs. The API records the run and queues it, so a deployment does not lose work. Each step saves its result, so a redelivered message continues rather than starts again. An action with an outside effect, such as sending an email, carries an idempotency key and records that it happened. Runs that keep failing land somewhere visible, with the reason attached.

## Questions to sit with

### A job takes ten minutes and the visibility timeout is thirty seconds. What happens?

Think before listening on.

Answer: The message reappears while the first worker is still busy, so other workers start the same job, and this repeats. You get duplicate effects and wasted capacity, and the message may even be moved to the dead letter queue. Extend the lease while working, and keep the handler idempotent.

### Does a first in, first out queue mean I can skip idempotency?

Think before listening on.

Answer: No. It can remove some duplicates and keep order within a group, but your worker can still finish the side effect and crash before confirming. The outside world does not know about the queue's guarantee, so the handler still has to protect itself.

### You add more consumers to a stream and throughput does not change. Why?

Think before listening on.

Answer: The consumers may already outnumber the partitions, so the extra ones are idle. Or one partition is hot because of a skewed key. Or the limit is behind the consumers, such as a slow database. Check lag for each partition before changing anything.

### The dead letter queue has ten thousand messages. What do you do?

Think before listening on.

Answer: Do not replay them blindly. Read a sample and group them by failure reason. Fix the cause, confirm the handler is safe to repeat, then move them back in small batches while watching error rates and downstream load. Discard the ones that are no longer meaningful, and record that you did.

### When would you not add a queue?

Think before listening on.

Answer: When the caller needs the result right away and the work is quick, when the volume is tiny and a database table polled by one worker is enough, or when the team cannot yet monitor backlog and failures. A queue moves errors out of sight unless you make them visible.

## Practice

First, build a worker on any queue that sleeps longer than the visibility timeout. You pass if you can see the same message processed twice in your logs and then stop it by extending the lease.

Second, make the worker fail on one particular message. You pass if that message reaches the dead letter queue and the others keep flowing.

Third, add a unique key so that processing a message twice changes the database once. You pass if you kill the worker between the write and the delete and the data is still correct.

## Related docs

The event driven Kafka and idempotency docs in the system design data folder go further into streams and safe retries. The backpressure doc in the requests folder and the durable execution doc in the modern folder continue from here.

## Sources

- Amazon SQS, visibility timeout: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html
- Amazon SQS, message quotas: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/quotas-messages.html
- Google Cloud Pub/Sub, subscription properties: https://docs.cloud.google.com/pubsub/docs/subscription-properties
- Microsoft, Service Bus locks and settlement: https://learn.microsoft.com/azure/service-bus-messaging/message-transfers-locks-settlement
- Microsoft, Event Hubs features: https://learn.microsoft.com/azure/event-hubs/event-hubs-features
