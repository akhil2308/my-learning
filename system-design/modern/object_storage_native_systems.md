# Object-Storage-Native Systems: Building Databases and Streams Directly on S3

## In one breath

For a long time, serious databases and message queues kept their data on disks attached to their own servers, and copied that data between servers to keep it safe. A new generation of systems does something that sounds backwards at first: it treats a cloud object store like Amazon S3 as the one true home of the data, and keeps the servers themselves almost empty, holding only a cache. The servers become cheap and replaceable, the storage becomes nearly bottomless and very cheap, and a large hidden network bill disappears. The price you pay is that object storage is slow and charges you per request, so the whole design is about hiding that slowness and batching those requests.

## The problem it solves

Picture a logistics company in Bangalore that tracks every delivery bike. Each bike sends its location every few seconds, and the company pushes all of it into Apache Kafka, the popular event streaming platform. At peak they ingest about one gibibyte of data every second. They run Kafka the textbook way: brokers spread across three Availability Zones, which are separate data centres inside one cloud region, and every message replicated three times so that losing a data centre loses nothing.

The system works beautifully. Then the finance team opens the cloud bill. The largest line item is not the servers, and not the disks. It is a line called inter-AZ data transfer. Every time a byte crosses from one Availability Zone to another, AWS charges for it, about one cent per gigabyte when it leaves a zone and about one cent when it enters the other. Kafka crosses zones constantly. A producer in zone A writes to a leader that is often in zone B. That leader copies the message to followers in zones A and C. Consumers in other zones read it again. WarpStream's founders worked through this arithmetic in 2023 and estimated that, even in the best case, a classic three-zone Kafka setup pays about 5.3 cents in cross-zone fees for every gibibyte streamed, and that this traffic can be 70 to 90 percent of the cost of a high-throughput Kafka workload. At one gibibyte per second, that is roughly 137 thousand dollars a month in network fees alone, for moving data around inside one region.

Now notice something odd. Amazon S3 already keeps your data in at least three Availability Zones, and reading from or writing to an S3 bucket from a server in the same region carries no data transfer charge at all. S3 storage costs about 2.3 cents per gigabyte per month. So the cloud will replicate your data across zones for you, for free, as long as you route it through S3. That single observation is what kicked off the object-storage-native movement.

Where this shows up today:

- Diskless Kafka-compatible streaming: WarpStream (acquired by Confluent in 2024), AutoMQ, Bufstream, Confluent's Freight clusters, and the accepted Apache Kafka proposal KIP-1150, Diskless Topics.
- Databases that separate compute from storage: Amazon Aurora, Neon's serverless Postgres (now part of Databricks), and many cloud data warehouses.
- Search and vector databases: turbopuffer, which serves vector and full-text search for companies like Cursor, and Amazon's own S3 Vectors.
- Embedded storage engines: SlateDB, a RocksDB-style key-value library that writes straight to object storage.

## Building the picture

Let's build this up from the simplest possible version, one piece at a time.

**Step one: a single server with a disk.** Start with one Kafka broker on one machine. Producers send messages, the broker appends them to a log file on its local disk, and consumers read from that file. It is fast, because a local disk write takes well under a millisecond. It is also fragile, because if that machine dies, the data dies with it.

**Step two: copy the data to other servers.** So we add two more brokers and replicate every partition three times. To survive the loss of a whole data centre, we put one broker in each Availability Zone. Now the system is durable. But look at what the servers are doing. Each one is holding a full copy of its data on expensive block storage, and each write is being shipped across zone boundaries twice for replication. The brokers are stateful. If you want to add a broker, you must move partitions onto it, which means copying terabytes of data across the network. Scaling up for a traffic spike takes hours, not seconds.

**Step three: notice the bill.** This is where the cross-zone fee from the story enters the picture. Replication traffic crosses zones. Producer traffic crosses zones. Consumer traffic crosses zones. You are paying the cloud provider a toll for every byte that walks between its buildings. Kafka was designed in a world of company-owned data centres where the network inside the building was free. In the cloud, that assumption broke.

**Step four: let object storage do the replication.** Here is the big move. Instead of brokers copying data to each other, each broker writes incoming data directly to S3. S3 already spreads it across three or more zones. The transfer into S3 from the same region is free. The broker does not need to keep the data on its own disk at all. We have separated compute, the servers that accept and serve requests, from storage, the place the data durably lives. The servers are now stateless. Adding one is as easy as starting a container, because there is nothing to copy onto it.

**Step five: the trouble is that S3 is slow and charges per request.** AWS's own guidance is that small-object latency on S3 is roughly 100 to 200 milliseconds. Compare that with under a millisecond for a local disk. Worse, S3 charges per request: about half a cent for every thousand PUT requests. If you wrote every Kafka message as its own S3 object, and you had 100 thousand messages per second, you would spend over a million dollars a month on PUT requests alone. So we cannot write message by message.

**Step six: batch everything.** The fix is to buffer. Each server collects incoming messages in memory for a short window, for example a quarter of a second, and then writes one object containing everything it received, from many different topics and partitions, in a single PUT. WarpStream's default is to write a file every 250 milliseconds. Now each server does about four PUTs per second, no matter how many messages flow through it. The request bill drops from over a million dollars a month to a few hundred. The producer only gets its acknowledgement once that file is safely in S3, which is why this style of system has higher write latency. You have traded milliseconds for money.

**Step seven: somebody has to keep the order.** We have a new problem. Three stateless servers are all writing batch files to S3 at the same time, each file mixing many partitions. Kafka promises that messages within a partition have a strict order and a numbered position called an offset. Who decides that the message about bike 42 in file X comes before the message in file Y? S3 itself has no idea. So we add a small, fast metadata service, sometimes called a coordinator or sequencer. After a server writes a file to S3, it tells the coordinator, "file X contains these ranges for these partitions," and the coordinator assigns the offsets and records the commit. This metadata is tiny compared with the data itself, so it can live in a strongly consistent store. WarpStream built its own metadata store for this. Bufstream used etcd. Kafka's own KIP-1150 work splits this into a separate proposal, KIP-1164, the Diskless Coordinator.

**Step eight: make reads efficient.** Consumers now have to find their messages across many small files that each hold slices of many partitions. Reading all of them directly from S3 would be slow and would multiply GET costs. Two things fix this. First, a background process called compaction rewrites many small mixed files into fewer, larger files organised by partition, which are cheap to read later. Second, the servers keep a cache of recent data in memory and on local NVMe solid-state drives, which are the fast flash disks attached to the machine. Most consumers read the latest data, so most reads hit the cache. Because each zone has its own servers with their own caches, a consumer reads from a server in its own zone, and no data crosses zones on the read side either.

**Step nine: the storage itself had to get better.** None of this would be safe on the S3 of a decade ago. Until December 2020, S3 was eventually consistent for some operations, which meant that a listing immediately after a write might not show the new file, and an overwritten object might briefly return the old version. You cannot build a database on storage that sometimes forgets your last write. Since December 2020, S3 has offered strong read-after-write consistency for all requests, including listings, at no extra cost. Then in 2024 came conditional writes. In August 2024, S3 added the If-None-Match header, which means "create this object only if it does not already exist." In November 2024, it added If-Match with an ETag, which means "overwrite this object only if it is still the version I last saw." These two headers give you compare-and-swap, the basic building block of coordination. Two writers can race to create the same file, and exactly one will win. A writer can update a pointer file only if nobody else changed it first. Suddenly, some systems can coordinate using S3 itself, without a separate database.

**Step ten: the fast lane.** Finally, AWS added a faster tier. S3 Express One Zone, launched in November 2023, offers single-digit millisecond latency and up to ten times faster access than S3 Standard, with request costs 50 percent lower. In April 2025, AWS cut its prices again, by up to 85 percent for reads. The catch is in the name: it stores data in only one Availability Zone. So systems that use it for durability write to several Express buckets in different zones and wait for a quorum. WarpStream does exactly this, then later moves the data to regular S3 during compaction. Other systems, like AutoMQ, put a small fast write-ahead log on block storage or a shared file system and flush to S3 behind it.

So now hold the full picture. You have stateless servers in each zone. They batch incoming writes into files and put those files into object storage, which replicates across zones for free. A small metadata service orders and commits those files. Compaction tidies them up. Caches in each zone serve most reads locally. Optional fast tiers like S3 Express or a write-ahead log cut latency when you need it. This same shape, durable log plus object storage as the source of truth plus stateless compute with a cache, appears in streaming systems, relational databases, vector search and embedded key-value stores.

## The mental model

Think of a chain of neighbourhood bookshops across a city, with one enormous central warehouse.

In the old model, every shop kept its own full stock in its back room, and whenever a new book arrived at one shop, couriers carried copies to two other shops across town, so that a fire in one shop would not lose anything. The city charges a toll for every courier trip across district lines. The back rooms are expensive, and opening a new shop means stocking its back room from scratch, which takes days.

In the new model, all books live in the central warehouse. The warehouse itself keeps copies in three separate buildings, so it never loses anything. Delivery between the warehouse and any shop in the city is toll-free. But the warehouse vans are slow, and the warehouse charges per van trip, not per book. So each shop collects all the books that arrived in the last quarter of a second, packs them into one box, and sends one van. A catalogue clerk at a central desk records which box contains which books and in what order, so everyone agrees on the sequence. At night, warehouse staff repack the mixed boxes into tidy boxes, one per subject. Each shop keeps a small shelf of recent bestsellers, so most customers never wait for a van. And for urgent orders, there is an express counter that is very fast but sits in just one building, so urgent books get sent to three express counters at once.

Map it back. The shops are stateless brokers or compute nodes. The back rooms are local disks. The courier toll is the cross-zone data transfer fee. The central warehouse is S3. The per-van charge is the per-request price. Packing one box per quarter second is batching. The catalogue clerk is the metadata coordinator. Repacking at night is compaction. The bestseller shelf is the memory and NVMe cache. The express counter is S3 Express One Zone.

The takeaway: **let object storage own durability and replication, make compute stateless, and spend your engineering effort on batching, ordering and caching to hide the latency.**

## The types, going deeper

### Tiered storage: the halfway house

The gentlest version is not diskless at all. Tiered storage keeps the recent, hot part of the log on local disks, replicated the normal way, and moves older segments to object storage. Kafka's version of this is KIP-405, and the Apache Kafka 3.9 release in November 2024 declared tiered storage production-ready.

When to pick it: you run ordinary Kafka, your retention is long, and your disks are the problem. Moving week-old data to S3 lets you keep months of history cheaply and makes brokers lighter to rebalance.

What it costs: almost nothing in latency, because the hot path is unchanged. But it does not touch the cross-zone bill, because recent data is still replicated broker to broker across zones. It fixes storage cost, not network cost.

How it fails: consumers that suddenly read old data pull from S3 and can be slow. Remote fetches compete with the write path for broker resources, which is why Kafka 3.9 also added ways to cap upload and download rates. Compacted topics are a known gap for tiered storage, and that gap matters later for diskless Kafka too.

### Fully diskless, leaderless streaming

This is the design from the "Building the picture" section in its purest form. There are no partition leaders. Any server can accept writes for any partition. Data goes straight to object storage, and a metadata service assigns order.

**WarpStream** was the first well-known example, announced in July 2023 with a post titled "Kafka is dead, long live Kafka." It runs as a single stateless Go binary that WarpStream calls an Agent. Any Agent can act as leader for any topic, commit offsets for any consumer group, or act as coordinator. Data and metadata are kept apart: metadata lives in a separate metadata store for each virtual cluster, while the data sits in object storage. That split is what makes its "bring your own cloud" model work, where the Agents and the data run inside the customer's own cloud environment. In WarpStream's test, a 140 mebibyte per second workload with three consumers cost under 15 dollars a day in cross-zone fees, against an estimated 641 dollars a day on classic Kafka. The cost is latency. At launch, WarpStream reported p99 produce latency of about 400 milliseconds and end-to-end latency of about a second. With S3 Express One Zone, AWS's write-up of WarpStream reports about four times lower end-to-end latency, and WarpStream has since added a low-latency mode it calls Lightning Topics, which it says brings median produce latency to about 33 milliseconds. Confluent acquired WarpStream in September 2024, and IBM in turn announced in December 2025 that it would acquire Confluent, at an enterprise value of about 11 billion dollars.

**Bufstream**, built by Buf, took the same approach with two twists: it validates messages against Protobuf schemas at the broker, and it can write topics directly as Apache Iceberg tables, which connects streaming to the lakehouse (see the lakehouse doc). Bufstream is a good case study in correctness. In November 2024, the testing firm Jepsen published an analysis. It described Bufstream as three parts: stateless agents that speak the Kafka protocol, the object store holding record chunks, and a coordination service, which was etcd at the time, that decides which chunks are committed and in what order. Jepsen found five bugs, including stuck consumers from stale cached offsets and lost writes in one transaction path, all fixed by version 0.1.3. It judged the architecture sound. It also found that Kafka's own transaction protocol has fundamental problems that affect Kafka itself, not just Bufstream. In May 2026, CoreWeave acquired Bufstream from Buf to use inside its AI platform.

**Confluent Freight clusters** brought the idea into Confluent Cloud. They became generally available on AWS in February 2025. Freight uses a "direct write" mode that writes data straight to object storage, skipping broker replication. Confluent says this makes Freight up to 90 percent cheaper than self-managed Kafka for suitable workloads, and it says plainly that the trade is latency: normal Confluent clusters run under 100 milliseconds, while Freight accepts latency of up to a second or two. The target use cases are logging, observability, batch pipelines and AI or machine learning data ingestion, where a second of delay does not matter.

**KIP-1150, Diskless Topics**, is the effort to put this inside Apache Kafka itself, led by engineers at Aiven. The first version was published in April 2025. It competed with two other proposals: KIP-1176, which would ship the active log segment through fast cloud storage so followers fetch from there instead of from the leader, and KIP-1183, a unified shared storage layer. The community compared them, KIP-1183's authors dropped theirs and backed KIP-1150, and some ideas from KIP-1176 were folded in. The KIP-1150 vote passed on March 2, 2026. It is a "meta" proposal that sets the direction. The detailed design is split into KIP-1163, Diskless Core, and KIP-1164, the Diskless Coordinator. Aiven's implementation, called Inkless, is developed in the open as a feature branch and has run in production for some Aiven customers. It is not yet merged into a Kafka release, and the Aiven team itself warns it will be a long process. For reference, tiered storage took over two years from draft to acceptance. Known gaps at the time of the discussion included compacted topics and transactions.

When to pick a diskless, leaderless design: high-throughput streams where you care far more about cost and elasticity than about tens of milliseconds. Logs, telemetry, clickstreams, IoT, change data capture feeding a warehouse.

What it costs: higher produce and end-to-end latency, a dependency on a metadata service that is now on the critical path, and, for now, missing features like compacted topics and full transaction support in some implementations.

How it fails: if the metadata service is slow or down, nothing commits, even though S3 is healthy. If batches are too small, request costs explode. If compaction falls behind, readers face a swamp of tiny files. If S3 throttles a hot prefix, you see 503 Slow Down errors; AWS documents at least 3,500 writes and 11,000 reads per second per partitioned prefix, scaling up gradually.

### Shared storage with a fast write-ahead log

The second family keeps a leader-based, Kafka-like model but swaps the storage layer. Writes go first to a small, fast, durable write-ahead log, and are then flushed to object storage in batches. The write-ahead log, or WAL, is just an append-only record of changes that can be replayed after a crash.

**AutoMQ** is the main example. It is a fork of Kafka that keeps Kafka's network and compute layers and replaces the storage layer with a library it calls S3Stream. Brokers hold no durable local state, which the AutoMQ docs say enables partition reassignment in seconds and continuous automatic rebalancing. For the WAL, AutoMQ offers several choices: object storage itself, regional block storage such as EBS, or shared file systems such as Amazon EFS or FSx. The open-source edition supports only S3-compatible storage for the WAL. In an AWS Storage blog post from June 2026, AutoMQ with Amazon FSx for NetApp ONTAP as the WAL reported average write latency of about 6 milliseconds and p99 of about 13 milliseconds, with end-to-end p99 of about 18 milliseconds, on a benchmark of 300 megabytes per second of writes. The same post estimated that a one gigabyte per second workload with three-day retention would cost about 18 thousand dollars a month on this design, against about 317 thousand on traditional Kafka. Treat vendor cost comparisons as best-case illustrations, not guarantees.

When to pick it: you want most of the cost savings but need latency close to classic Kafka, say under 20 milliseconds at p99.

What it costs: an extra storage service to pay for and operate, and the WAL's capacity and throughput become limits you must size.

How it fails: the WAL is now the hot path. If it slows down, every producer slows down. If brokers in several zones share one WAL, that WAL's own availability guarantees become yours.

### Compute and storage separated databases

Long before diskless Kafka, relational databases went through the same shift. The idea is identical: make the database server stateless and let a shared, replicated storage layer own durability.

**Amazon Aurora** is the landmark. Its 2017 SIGMOD paper describes a custom storage service rather than raw S3, but the thinking is the same. Each database volume is split into 10 gigabyte segments. Each segment is stored six times, two copies in each of three zones. A write is durable once four of the six copies acknowledge it, and a read needs three of six. That combination lets Aurora lose a whole zone and still write, and lose a zone plus one more node without losing data. The key trick is that the database server sends only redo log records across the network, never full data pages. The storage nodes rebuild pages from the log themselves. The paper puts it simply: "as far as the engine is concerned, the log is the database." The result was 7.7 times fewer I/O operations per transaction than mirrored MySQL and about 35 times more transactions in the authors' 30-minute test.

**Neon** applied this pattern to open-source Postgres, with object storage at the bottom. It has three layers. Compute nodes are ordinary Postgres processes that hold no durable state and use memory and local NVMe as a cache. Safekeepers receive the Postgres WAL; a transaction commits once a quorum of safekeepers acknowledges it, using the Paxos consensus protocol. The Pageserver sits behind them and rebuilds any page as of any point in the log on demand, backed by object storage that holds the long-term history. Because history is immutable, creating a branch of your database is just a metadata operation pointing at a moment in time. That makes instant copy-on-write branches and instant point-in-time restores possible, and it lets compute scale to zero when idle. This turned out to matter for AI agents. When Databricks announced its agreement to acquire Neon in May 2025, it said Neon's telemetry showed over 80 percent of new databases were being created automatically by AI agents rather than humans. Databricks now runs the same architecture as Lakebase Postgres.

When to pick this: you want a familiar database, fast failover, storage that grows without planning, cheap branching for testing or per-tenant databases, or scale-to-zero for many small, idle databases.

What it costs: a read that misses the compute cache becomes a network call to the storage layer, which is slower than a local disk. Tail latency depends on the cache hit rate.

How it fails: cold compute after a scale-to-zero wakes up with an empty cache, so the first queries are slow. A storage-layer incident affects every database sharing it, which is a noisy-neighbour and blast-radius concern.

### Object-storage-native search and vector databases

Vector search is a perfect fit for this pattern, because most vector data is cold. An AI coding assistant might index millions of code repositories, but only a small fraction are being queried at any moment.

**turbopuffer** is the clearest example. Its founder laid out the cost argument per terabyte per month: about 3,600 dollars to keep data in memory with three SSD replicas, about 600 dollars for three SSD replicas alone, about 70 dollars for S3 with an SSD cache, and about 20 dollars for S3 alone. That is why turbopuffer makes object storage the source of truth. Every write appends a file to a per-namespace write-ahead log in object storage, so a successful write is durable there. Each namespace can commit one WAL entry per second, with concurrent writes batched into it. Query nodes cache each namespace on NVMe and in memory, and any node can serve any namespace. turbopuffer publishes its own numbers: on one million documents, a cold query that must read from object storage takes about 874 milliseconds at the median, while a warm, cached query takes about 14 milliseconds. A write of 500 kilobytes takes about 165 milliseconds at the median. Queries are strongly consistent by default. Cursor, the AI code editor, was its first large customer and reportedly cut its costs by about ten times after migrating.

**Amazon S3 Vectors** is AWS building the same idea into S3 itself. It reached general availability on December 2, 2025, with up to 2 billion vectors per index. AWS says infrequent queries return in under a second and frequent ones in around 100 milliseconds or less, and claims up to 90 percent lower cost than specialised vector databases.

When to pick it: large numbers of tenants or namespaces, most of them cold, where you can tolerate a slow first query.

What it costs: cold-query latency measured in hundreds of milliseconds, and write latency in the same range. A common trick is a "pre-flight" query that warms the cache when a user opens a page, before they actually search.

How it fails: a sudden burst of traffic to many cold namespaces at once, say after a cache-node restart, turns into a burst of slow queries and S3 GETs.

### Embedded engines on object storage, and compare-and-swap

The most technical piece is an embedded storage engine, a library you link into your own program, like RocksDB or SQLite, except that it writes to object storage.

**SlateDB** is the main example. It was created by Chris Riccomini and collaborators, presented in October 2024, and is written in Rust with bindings for Go, Java, Node.js and Python. It is a log-structured merge tree, or LSM tree, a design where writes go to an in-memory table and are periodically flushed as sorted, immutable files that are later merged by compaction (see the LSM doc). SlateDB flushes those sorted files to object storage instead of local disk. Writes are batched to reduce PUT costs. Each write returns a handle, and you choose whether to wait for it to be durable in object storage or return immediately and accept a small risk of loss. Reads are sped up by block caches, bloom filters, and local disk caches of the sorted files. It supports a single writer with many readers. It is Apache 2.0 licensed, part of the Commonhaus Foundation, and lists adopters including Dropbox and Prisma.

Why only one writer? Because two processes that both think they own the database would corrupt it. The classic defence is fencing: when a new writer takes over, it must make the old writer unable to commit. S3's conditional writes make this possible. A manifest file describes the current state of the database, and a writer may only replace it if its ETag still matches the version it read. A stale writer's update fails. Here is a small Python sketch of that compare-and-swap using boto3. It reads the current manifest, then tries to write a new one only if nobody changed it in between.

```python
import boto3, json
from botocore.exceptions import ClientError

s3 = boto3.client("s3")

def commit_manifest(bucket, key, update_fn):
    obj = s3.get_object(Bucket=bucket, Key=key)
    etag = obj["ETag"]
    manifest = json.loads(obj["Body"].read())
    new_manifest = update_fn(manifest)          # e.g. add a new SST file
    try:
        s3.put_object(Bucket=bucket, Key=key,
                      Body=json.dumps(new_manifest),
                      IfMatch=etag)              # only if unchanged
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "PreconditionFailed":
            return False                         # someone else won: retry or step down
        raise
```

The same pattern with IfNoneMatch set to a star lets exactly one writer create a file such as "epoch 7". Whoever creates it is the owner of epoch 7, and everyone else learns they lost.

When to pick an embedded object-storage engine: you are building your own system, such as a stream processor's state store, a per-tenant metadata store, or a serverless function that needs durable state, and you want bottomless, cheap, durable storage without running a database cluster.

What it costs: writes that wait for durability take as long as an S3 PUT, so tens to hundreds of milliseconds on S3 Standard. Every flush and every cache miss is a billed request.

How it fails: tiny flush intervals blow up request costs. Forgetting fencing leads to split-brain writers. A writer that does not wait for durability can lose the last batch on a crash.

### The arithmetic you should be able to do on a whiteboard

Three numbers drive every design in this doc. Memorise their rough sizes, because prices change.

First, cross-zone transfer on AWS is about 2 cents per gigabyte that crosses a zone boundary, counting one cent out and one cent in. For a replicated, three-zone system, multiply your ingest rate by how many times each byte crosses zones. For classic Kafka with replication factor three, that is about two replication copies plus roughly two thirds of producer traffic.

Second, S3 Standard requests cost about half a cent per thousand PUTs and 0.04 cents per thousand GETs. Your request bill is flushes per second per server, times servers, times seconds in a month. Batch size, not message count, decides this.

Third, storage is about 2.3 cents per gigabyte per month on S3 Standard, with replication across zones included. Block storage costs several times more per gigabyte, and a three-replica system pays for it three times over.

Here is a short Python function that compares the two approaches for a given ingest rate. It is a rough model, useful for building intuition, not for procurement.

```python
def monthly_costs(ingest_gib_per_s, servers=6, flush_ms=250):
    secs = 30 * 24 * 3600
    gib = ingest_gib_per_s * secs
    classic_cross_az = gib * 0.053            # WarpStream's best-case estimate
    puts = servers * (1000 / flush_ms) * secs
    diskless_puts = puts / 1000 * 0.005
    return {"classic_cross_az_usd": round(classic_cross_az),
            "diskless_put_usd": round(diskless_puts)}

print(monthly_costs(1.0))
# roughly 137 thousand dollars versus about 300 dollars
```

The lesson from that function is that the diskless design's cost barely depends on throughput, while the classic design's network cost grows linearly with it. That is why the savings are largest for the biggest, most boring streams.

## In the real world

WarpStream's 2023 launch post is the clearest statement of the economic argument. It estimated 5.3 cents of cross-zone fees per gibibyte streamed for classic Kafka in the best case, reported its own test workload costing under 15 dollars a day in cross-zone fees against an estimated 641 dollars for Kafka, and was honest that this came with roughly 400 milliseconds of p99 produce latency at the time. Confluent bought WarpStream a little over a year after launch, and then built a similar "direct write" mode into its own Freight clusters, which is a strong signal the economics are real.

Aiven pushed the idea into open-source Kafka. After a long community debate between three competing proposals, KIP-1150 was accepted in March 2026, and Aiven reports running its Inkless implementation in production for some customers and testing it with deterministic simulation from Antithesis.

On the database side, Aurora's paper showed in 2017 that shipping only the log and letting storage rebuild pages gave 7.7 times fewer I/Os per transaction. Neon carried the idea to open Postgres with object storage underneath, and its branching and scale-to-zero turned out to be exactly what AI agents wanted, which is a big part of why Databricks bought it.

turbopuffer shows the pattern outside streaming. By keeping vectors in object storage and caching hot namespaces on NVMe, it serves Cursor's index of billions of vectors across millions of codebases, with roughly 14 millisecond warm queries and sub-second cold ones.

And AWS keeps adding the primitives that make all of this possible: strong consistency in 2020, S3 Express One Zone in 2023, conditional writes and appends to Express objects in 2024, and S3 Vectors in 2025.

## Questions to sit with

1. Your team wants to move a payments event stream from Kafka to a diskless Kafka-compatible system to cut costs. The payments service needs a fraud check within 50 milliseconds of each event. Is this a good fit?
Answer: Probably not on pure S3 Standard, where produce latency alone is in the hundreds of milliseconds. Either keep that stream on classic Kafka or pick a design with a fast WAL or S3 Express tier, and measure p99 end to end. Move the high-volume, latency-tolerant streams like logs first.

2. After migrating to a diskless system, your S3 request bill is ten times higher than your estimate. What is the most likely cause?
Answer: Batches are too small. Either the flush interval was lowered to cut latency, or there are far more server instances than planned, each flushing several times a second. Request cost scales with flushes, not bytes. Check the flush interval and the number of agents.

3. Why could you not safely build a SlateDB-style engine on S3 in 2019?
Answer: S3 was eventually consistent for some operations then, so a reader might not see a just-written manifest or might see an old version, and there were no conditional writes, so there was no compare-and-swap for fencing writers. Strong consistency arrived in December 2020 and conditional writes in August and November 2024.

4. S3 is healthy, but your diskless Kafka cluster has stopped accepting writes. Where do you look first?
Answer: The metadata or coordination service. Data can be in S3, but nothing is committed until the coordinator assigns offsets. Jepsen's Bufstream analysis found exactly this kind of issue, where agents did not notice an expired etcd lease and stayed unavailable.

5. A vector search product built on object storage has great average latency but terrible p99 every morning at 9 am. What is happening?
Answer: Cold namespaces. Overnight, caches evicted many tenants, and the morning rush hits them all at once, each cold query needing several object storage round trips. Warm likely namespaces ahead of time, or use a pre-flight query when a user logs in.

6. Why does S3 Express One Zone not, on its own, give you the durability you need for a streaming system?
Answer: It stores data in only one Availability Zone, so a zone outage makes that data unavailable. Systems like WarpStream write to several Express buckets in different zones and wait for a quorum, then move data to regular multi-zone S3.

7. Aurora and Neon separate compute and storage, but neither sends full pages to storage. Why?
Answer: Because the log is much smaller than the pages it changes, so shipping only the log cuts network I/O dramatically. Storage nodes replay the log to produce pages on demand. Aurora measured 7.7 times fewer I/Os per transaction this way.

## Practice

**Design exercise, 40 minutes.** Design a telemetry ingestion pipeline for a fleet of 200 thousand delivery bikes that each send a 1 kilobyte location event every 2 seconds, with 7-day retention, consumers in two teams, and a budget target of under 5 thousand dollars a month for the streaming layer. A good answer must: compute the ingest rate, which is about 100 thousand events per second or roughly 100 megabytes per second; estimate cross-zone fees for classic three-zone Kafka versus a diskless design; choose a flush interval and show the resulting PUT bill; describe the metadata service and what happens when it fails; explain how consumers avoid cross-zone reads; and state the end-to-end latency users should expect. You pass if your cost numbers are within a factor of two of a careful calculation and you name at least three failure modes. If you want a timed rep on a related streaming or logging design, Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to try one.

**Coding lab, 60 to 90 minutes.** Using MinIO locally or a real S3 bucket, implement a tiny "single-writer log" in Python. Writers append batches as numbered objects, and a manifest object lists committed batches. Use IfMatch on the manifest and IfNoneMatch on batch objects. Then write a test that starts two writers at once against the same log and proves that after 100 commits each, the manifest contains exactly 200 batches with no duplicates and no lost entries, and that a writer whose manifest update fails detects it. You pass when the test is green ten runs in a row. Note that conditional write support varies across S3-compatible stores, so check your store's docs.

**Debug this incident.** You run a diskless Kafka-compatible cluster on S3 Standard. At 2 pm, consumer lag starts climbing on one large topic, producers are fine, CPU on agents is low, and S3 shows a spike of 503 Slow Down responses on GET requests. Compaction was paused last night during a deploy and never resumed. Explain what is happening and the order of fixes. A good answer: without compaction, the topic has accumulated a huge number of small mixed files; consumers reading outside the cache must GET many tiny objects, hitting per-prefix request limits and getting throttled. Resume compaction first, add retries with jittered backoff on the consumer read path, and add an alert on compaction lag and small-file count. You pass if you name compaction as the root cause and per-prefix throttling as the mechanism.

## Related docs

- [Event-driven systems and Kafka](../data/event_driven_kafka.md)
- [Messaging models compared: RabbitMQ, Kafka, ActiveMQ](../Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md)
- [Lakehouses and open table formats](./lakehouse_open_table_formats.md)
- [Change data capture and stream processing](./cdc_and_stream_processing.md)
- [Postgres at scale](./postgres_at_scale.md)
- [Distributed SQL](./distributed_sql.md)
- [Multi-tenancy and noisy neighbours](./multi_tenancy_noisy_neighbors.md)
- [Deterministic simulation testing](./deterministic_simulation_testing.md)
- [Replication and quorums](../foundations/replication_and_quorums.md)
- [Consensus and coordination](../data/consensus_and_coordination.md)
- [Caching](../caching.md)
- [LSM trees versus B-trees](../../db/lsm_vs_btree.md)
- [Postgres internals: replication](../../db/postgres_internals_4_replication.md)

## Sources

- https://aws.amazon.com/about-aws/whats-new/2020/12/amazon-s3-now-delivers-strong-read-after-write-consistency-automatically-for-all-applications : AWS announcement of S3 strong consistency, December 2020.
- https://aws.amazon.com/about-aws/whats-new/2024/08/amazon-s3-conditional-writes : S3 conditional writes with If-None-Match, August 2024.
- https://amazonaws.cn/en/new/2024/amazon-s3-adds-new-functionality-for-conditional-writes : S3 If-Match conditional writes with ETags, November 2024.
- https://aws.amazon.com/about-aws/whats-new/2023/11/amazon-s3-express-one-zone-storage-class : S3 Express One Zone launch, November 2023.
- https://aws.amazon.com/blogs/aws/up-to-85-price-reductions-for-amazon-s3-express-one-zone : S3 Express One Zone price cuts, April 2025.
- https://aws.amazon.com/about-aws/whats-new/2024/11/amazon-s3-express-one-zone-append-data-object : appends on S3 Express One Zone, November 2024.
- https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html : S3 request rate limits per prefix and typical latency.
- https://docs.aws.amazon.com/us_en/AmazonS3/latest/userguide/storage-class-intro.html : S3 storage classes and how many zones each uses.
- https://aws.amazon.com/s3/pricing/ : S3 pricing, GET price and free in-region transfer.
- https://upstash.com/blog/aws-s3-pricing-explained-2026 : summary of S3 Standard storage and request prices.
- https://aws.amazon.com/blogs/architecture/exploring-data-transfer-costs-for-aws-managed-databases : AWS on cross-zone transfer charges.
- https://aws.amazon.com/blogs/architecture/overview-of-data-transfer-costs-for-common-architectures : AWS on free S3 access via gateway endpoints in-region.
- https://warpstream.com/blog/kafka-is-dead-long-live-kafka : WarpStream launch post with cross-zone cost arithmetic and latency numbers.
- https://aws.amazon.com/blogs/storage/how-warpstream-enables-cost-effective-low-latency-streaming-with-amazon-s3-express-one-zone : WarpStream on S3 Express One Zone, quorum writes, 250 ms flushes.
- https://techcrunch.com/2024/09/09/confluent-acquires-streaming-data-startup-warpstream/ : Confluent acquires WarpStream.
- https://newsroom.ibm.com/2025-12-08-ibm-to-acquire-confluent-to-create-smart-data-platform-for-enterprise-generative-ai : IBM announces acquisition of Confluent.
- https://www.confluent.io/en-gb/blog/freight-clusters-are-generally-available : Confluent Freight clusters GA, direct write, latency trade-off.
- https://aiven.io/blog/kip-1150-accepted-and-the-road-ahead : KIP-1150 acceptance and follow-up KIPs.
- https://cwiki.apache.org/confluence/display/KAFKA/The+Path+Forward+for+Saving+Cross-AZ+Replication+Costs+KIPs : comparison of KIP-1150, KIP-1176 and KIP-1183.
- https://kafka.apache.org/blog/2024/11/06/apache-kafka-3.9.0-release-announcement/ : Kafka 3.9, tiered storage production-ready.
- https://docs.automq.com/automq/architecture/overview : AutoMQ architecture and WAL options.
- https://aws.amazon.com/blogs/storage/achieving-sub-10ms-latency-and-94-cost-savings-with-diskless-kafka-using-automq-and-amazon-fsx-for-netapp-ontap/ : AutoMQ with FSx benchmark and cost estimate.
- https://jepsen.io/analyses/bufstream-0.1.0 : Jepsen analysis of Bufstream.
- https://vutr.substack.com/p/bufstream-stream-kafka-messages-to : write-up of Bufstream's Protobuf validation and Iceberg archiving.
- https://buf.build/blog/coreweave-acquires-bufstream : CoreWeave acquires Bufstream.
- https://pdos.csail.mit.edu/6.824/papers/aurora.pdf : Amazon Aurora SIGMOD 2017 paper.
- https://blog.acolyer.org/2019/03/25/amazon-aurora-design-considerations-for-high-throughput-cloud-native-relational-databases/ : summary of the Aurora paper.
- https://neon.com/docs/introduction/architecture-overview : Neon architecture, safekeepers, pageserver, object storage.
- https://neon.com/docs/introduction/neon-and-lakebase : Neon and Databricks Lakebase.
- https://databricks.com/company/newsroom/press-releases/databricks-agrees-acquire-neon-help-developers-deliver-ai-systems : Databricks agrees to acquire Neon.
- https://turbopuffer.com/architecture : turbopuffer architecture and latency numbers.
- https://turbopuffer.com/blog/turbopuffer : turbopuffer founding post with storage cost comparison and Cursor.
- https://aws.amazon.com/blogs/aws/amazon-s3-vectors-now-generally-available-with-increased-scale-and-performance : S3 Vectors GA.
- https://github.com/slatedb/slatedb : SlateDB repository and design.
- https://thenewstack.io/slatedb-bottomless-databases-built-on-cloud-object-stores/ : SlateDB talk write-up.
