# LSM Trees versus B-trees

**Level 10 · The Vault · Session 14 · [INTERVIEW-CRITICAL]**

*You're choosing which cost to pay: write it carefully now, or search for it later.*

## In plain words

Every database has to answer one boring question: when you save a value, where on disk does it go? There are two big families of answers. A B-tree gives every key one fixed home and edits that home in place whenever the value changes. An LSM tree, short for Log-Structured Merge tree, never edits anything; it writes new values into a fresh pile and tidies the piles up later in the background. The first makes reads simple and writes a bit fiddly. The second makes writes extremely cheap and pushes the mess onto reads and background cleanup.

## Why it matters: the problem

Picture an AI platform that logs every LangGraph agent step: each tool call, each token count, each latency sample. You start by putting this in a Postgres table with a couple of indexes. At a few hundred inserts a second it's fine. Then usage grows, and you're writing tens of thousands of rows a second. Suddenly your disks are busy all the time, insert latency climbs, and autovacuum can't keep up. Nothing is "broken". You've simply hit the wall that B-trees have under heavy write load: every insert has to find the right spot in each index and modify a page there, and those spots are scattered all over the disk.

That wall is exactly why LSM trees were invented. Cassandra, ScyllaDB, RocksDB and LevelDB are built on them. Postgres, MySQL with InnoDB, and SQLite are built on B-trees. You almost never pick one of these structures directly. **You pick a system, and the system has already picked its storage engine for you.** Knowing which one you inherited tells you how it will fail.

The trade in one sentence: **a B-tree pays at write time to keep reads simple; an LSM tree defers that cost to background compaction and to the read path.**

## How it works

Let's follow one write and one read through each engine.

### The LSM write

You write `k = v`. The engine does two things. First, it appends the change to a write-ahead log, or WAL, a file on disk that exists only so a crash doesn't lose the write. Second, it inserts the key into the memtable, a sorted structure that lives in RAM. And that's it. The write is done. No disk page was searched for. **The disk only ever sees sequential appends**, and that is the entire write-throughput story of LSM trees.

When the memtable fills up, typically at around 64 megabytes, the engine writes it out to disk in one sequential go as an SSTable, short for Sorted String Table. An SSTable is an immutable file holding sorted keys, a sparse index that says roughly where each range of keys sits inside the file, and a Bloom filter, which we'll get to in a moment.

### Compaction: the deferred bill

Flushed SSTables land in the first level, called L0, and those files overlap each other. One file might hold keys a to m, the next one keys c to z. Over time, background threads merge-sort them into L1, then L1 into L2, and so on. While merging, they throw away values that were overwritten and deletes that are old enough to drop. That merging is called compaction.

Compaction has a price. The same byte may be rewritten once per level, so across all levels a single logical write might cost 10 to 30 times its size in disk writes. That multiplier is called **write amplification**. And compaction competes with your real traffic for disk bandwidth. The classic LSM incident is "p99 latency spikes whenever compaction falls behind." The classic tuning war is the choice of compaction style, trading throughput against latency: leveled compaction is friendlier to reads, tiered compaction is friendlier to writes.

### The LSM read

Now you read key `k`. The engine checks the memtable first. If the key isn't there, it walks the SSTables from newest to oldest, checking each one that might contain it. Most files are ruled out instantly by their Bloom filter. A Bloom filter is a small in-memory bit array that answers "is this key possibly in this file?" with either "definitely not" or "maybe". With typical settings it wrongly says "maybe" about 1 percent of the time. For the files that pass, the sparse index narrows the search down to one block.

So point reads stay decent. Short range scans hurt, because a range has to be merged across every level. And the worst case would be a read for a key that doesn't exist, if there were no Bloom filters, because you'd have to check every single file. The number of files touched per read is called **read amplification**.

*Pause here: if nothing is ever edited in place, how does an LSM tree delete a key?*

It writes another record. A delete is a write of a special marker called a tombstone, which shadows any older values for that key until compaction finally drops both. Two strange consequences follow. Deleted data keeps taking up space for a while, which is **space amplification**. And a mass delete can make reads slower, because reads now have to step over piles of tombstones. That counterintuitive point is worth saying aloud in an interview.

### The B-tree write

The B-tree side works the way [session 10](postgres_internals_1_storage.md) described. The change goes to the WAL first. Then the engine walks down the tree to the right leaf page and modifies it in the buffer cache. That page is eventually flushed back to disk, and because the page could be anywhere, that's a random write. If the page is full, it splits. Under massive insert load, the set of dirty pages grows larger than the cache, and you get a storm of random disk input and output. That is precisely the wall LSM trees were built to avoid.

### The B-tree read

A read is one descent from the root to a leaf, usually three or four pages, landing on **one authoritative location** for the key. No merging, no Bloom filters, no lottery over whether compaction is running. Latency is predictable. Range scans are lovely, because the leaves are linked to their siblings, so you just walk sideways. This read predictability is why transactional databases default to B-trees.

## The mental model

Think of two ways to run a filing office.

The B-tree office has a giant cabinet with one labelled folder per customer. When a customer's address changes, a clerk walks to the right drawer, pulls out the folder and corrects it. Finding anything is easy, because there's exactly one folder to look in. But on a busy day the clerks spend all their time walking between drawers.

The LSM office has an inbox tray on the front desk. Every change is written on a slip and dropped in the tray, which takes no time at all. When the tray is full, a clerk sorts the slips and staples them into a dated bundle that never changes again. At night, other clerks merge older bundles into bigger, cleaner ones and throw away slips that were superseded. To answer "what's this customer's address?", you check the tray first, then the bundles from newest to oldest. Each bundle has a cover sheet that tells you which customers it definitely doesn't mention, so you skip most bundles without opening them.

Here's how the parts map. The cabinet folders are B-tree pages, and walking to a drawer is a random disk access. The inbox tray is the memtable. The stapled bundles are SSTables. The night clerks are compaction. The cover sheet is the Bloom filter. A slip that says "this customer left" is a tombstone.

Where the analogy breaks: real B-trees also keep a log, the WAL, so they aren't purely "walk to the drawer." And on solid-state drives random access is far cheaper than walking, so the gap there is more about page churn and wear than physical distance.

The diagram below shows both engines side by side. On the LSM side, a write goes into the memtable, backed by a WAL, the memtable flushes sequentially into L0 SSTables, and compaction pushes data down to L1 and L2. A read checks the memtable, then consults Bloom filters to skip files at each level. On the B-tree side, a write goes to the WAL and then modifies a page in place, and a read is a single root-to-leaf descent of three or four pages to one location.

```mermaid
flowchart TD
    subgraph lsm ["LSM: writes go down, reads go up"]
        W["write k=v"] --> MT["memtable (RAM, sorted)\n+ WAL for durability"]
        MT -- "full → flush (sequential!)" --> L0["L0 SSTables (immutable)"]
        L0 -- compaction --> L1["L1 (sorted, non-overlapping)"] -- compaction --> L2["L2 …"]
        R["read k"] --> MT
        R --> BF["bloom filters:\n'definitely not in this file'"] --> L0 & L1 & L2
    end
    subgraph btree ["B-tree: one home per key"]
        W2["write k=v"] --> WAL2["WAL"] --> PAGE["find the page,\nmodify in place\n(random I/O)"]
        R2["read k"] --> DESC["root→leaf descent\n(3-4 pages, one location)"]
    end
```

## The types, from simple to deep

### The three amplifications

This is the vocabulary that makes the whole topic click. **Write amplification** is how many bytes hit the disk for each byte you logically wrote. **Read amplification** is how many files or pages you touch to answer one read. **Space amplification** is how much disk you use per byte of live data. You can't minimize all three at once. Every storage design favours two and pays with the third. B-trees keep read amplification low and pay in random writes and page maintenance. LSM trees keep the write path cheap and pay later, in compaction and on reads. Naming the triangle out loud is the senior signal.

### Leveled versus tiered compaction

Leveled compaction keeps every level after L0 as a set of sorted files that don't overlap, so a point read checks about one file per level. It rewrites data aggressively to stay tidy. That lowers read and space amplification and pays with high write amplification. Tiered compaction lets several overlapping files pile up in a level before merging them all at once. It writes less, but reads have more files to check and more stale data sits on disk. Reach for leveled when reads matter, tiered when the firehose matters.

### Bloom filters

A Bloom filter is why LSM point reads survive at all. It turns most file probes into a quick memory lookup that answers "definitely not here." It only works for single keys, though. A range scan wants every key in an interval, so no membership test can help, and the overlapping files at every level must be merge-scanned regardless.

### Where each shows up in your actual stack

Postgres and MySQL are B-trees. Cassandra and ScyllaDB are LSM trees. RocksDB is an embedded LSM engine, and it hides inside a lot of things: Kafka Streams state stores, CockroachDB, TiKV, and many machine-learning feature stores. **Kafka itself is the LSM idea in its purest form**: append-only segments, nothing ever updated in place, and "compaction" meaning retention and keep-latest-per-key cleanup (see [event-driven Kafka](../system-design/data/event_driven_kafka.md)). Elasticsearch has the same shape for search, with segments that are merged over time.

### Where the dichotomy blurs

Modern engines borrow from each other. InnoDB's change buffering batches some index updates. Postgres uses fillfactor and HOT updates, which skip index maintenance for some updates, to soften part of the in-place pain. RocksDB's leveled-versus-tiered tuning lets you trade towards B-tree-like reads. The mental model still survives the blur.

## Opinions worth having

Default to a B-tree, because your source of truth is relational. You adopt an LSM engine by adopting a system, for example Cassandra for write scale, embedded RocksDB, or parts of the ClickHouse world. You almost never do it by swapping the engine under an existing app.

The honest trigger for LSM is a sustained write rate: tens of thousands of writes a second per node, time-series or event firehoses, queue-like data, where B-tree random input and output and index maintenance become the bottleneck. If your writes fit comfortably in Postgres with partitioning ([session 13](postgres_internals_4_replication.md)), they weren't LSM-scale.

When you inherit an LSM system, budget for compaction operations. Monitor pending compactions, size the disks with input and output headroom, and treat mysterious periodic p99 spikes as compaction until proven otherwise. Teams that treat Cassandra like a fast Postgres learn this during an outage.

Imagine it's 2 a.m. and your Cassandra cluster's p99 latency jumps every twenty minutes or so, with no change in traffic. The tempting guess is the network or a noisy neighbour. The right first guess is compaction or a memtable flush stealing disk and CPU from foreground reads, and the right first graph is pending compactions and compaction throughput laid over the latency spikes.

*Pause here: you could just move those agent-step logs to Cassandra. What would you be signing up for?*

Cheap writes, yes. But also compaction tuning, tombstone hygiene if you ever delete, and slower range scans for any "show me the last hour" dashboard. Often the cheaper answer is time-partitioned Postgres, or Kafka feeding a columnar store.

## Interview questions

**B-tree versus LSM: explain the trade.**
A B-tree updates pages in place, which means random disk writes but great, predictable reads with one location per key. An LSM tree turns writes into sequential appends, builds up compaction debt, and may read from many files. Land the one-liner: "you choose when to pay, at write time or at compaction and read time." Then name the three amplifications.

**Why is Cassandra so fast at writes?**
Every write is a memtable insert plus a sequential WAL append on that node. There's no read-modify-write and no page seek. Then volunteer the bill: compaction input and output, a more complex read path, and tombstones.

**How does an LSM read avoid checking every file?**
It checks newest first, uses a per-SSTable Bloom filter held in memory to rule out files that definitely don't have the key, and uses sparse indexes to jump to the right block. Leveled compaction also bounds how many candidate files there are per level.

**Why do deletes make Cassandra reads slower?**
Tombstones are writes that shadow data across levels until compaction removes them, and reads have to collect and reconcile them. Mass deletes mean tombstone scans, which is the famous anti-pattern behind "don't build a queue in Cassandra."

**Design storage for one million sensor readings a second.**
Say an LSM-family or log-structured store, or Kafka feeding a columnar store. Partition by time plus sensor, expect to budget for compaction or merging, and handle retention by dropping whole segments. Then contrast it explicitly: a single B-tree table dies at a million rows a second because of random index maintenance.

## Practice rep

Sixty minutes, pass or fail. This is a paper-plus-one-tool rep, no cluster needed. Install RocksDB bindings with `pip install rocksdict`, or use `sqlite3` as the B-tree control.

1. Measure the shape. Write one million small key-value pairs to RocksDB and to SQLite, using a single table and transactions of ten thousand rows each. Record wall time. For RocksDB, list the data directory before and after and count the SST files; then trigger or wait for compaction and count again.
2. Look at the read path. Time ten thousand random point reads on both. Then time ten thousand reads of missing keys on RocksDB, which is where Bloom filters do their work, and compare with `set_bloom_filter` disabled if the binding allows it.
3. Do the workload quiz, written and timed at fifteen minutes. For each workload, pick an engine family and defend it in at most two sentences using amplification vocabulary. (a) A payments ledger with balance lookups. (b) An IoT firehose at 500 thousand inserts a second, queried by last-hour dashboards. (c) A user-profile store that's 95 percent reads. (d) A message queue with seven-day retention. (e) An audit log, written once, read rarely by a regulator.

**Pass:** the measurements are recorded, meaning write times, SST counts before and after compaction, and hit versus miss read times, and all five quiz answers use write, read and space amplification correctly. The expected answers are: (a) B-tree, (b) LSM or log, (c) B-tree plus a cache, (d) log segments in the style of Kafka, (e) log or append-only with cheap cold storage.

**Fail:** any quiz justification that's vibes, like "Cassandra is webscale," instead of amplification arithmetic.

## Self-check

1. Why are LSM writes fast even on the same disk where B-tree writes are slow?
2. What are the three amplifications, and which two does a leveled-compaction LSM optimize, at whose expense?
3. Why does a Bloom filter help point reads but do nothing for range scans?
4. A Cassandra cluster shows p99 latency spikes roughly every 20 minutes with no traffic change. What's your first hypothesis and your first graph?
5. Kafka has no B-tree and no random updates. Which half of this doc is it, and what plays the role of compaction?

---

<details><summary>Answers</summary>

1. They convert random disk access into sequential access: append to the WAL and the in-memory memtable now, sort and merge later. B-trees must find and rewrite each key's page, which is bound by seeks on spinning disks, or by page churn on SSDs.
2. Write amplification is disk bytes per logical write, read amplification is files or pages per read, and space amplification is disk per live byte. Leveled compaction lowers read and space amplification by aggressively rewriting data, and pays with high write amplification.
3. It answers set membership for a single key: "is key k possibly in this file?" A range scan needs all keys in an interval, so every level's overlapping SSTables must be merge-scanned regardless.
4. Compaction or memtable flush bursts stealing disk and CPU from foreground reads. Graph pending compactions and compaction throughput against the latency spikes.
5. The LSM half, purified: append-only segments sorted by offset, immutable once written, read through a sparse offset index. Retention deletion and log compaction, which keeps the latest value per key, play compaction's role by dropping or merging whole segments.

</details>

## Related

- [Postgres Internals 1: Storage and B-trees](postgres_internals_1_storage.md)
- [Postgres Internals 4: WAL, Replication and Pooling](postgres_internals_4_replication.md)
- [Event-driven Kafka](../system-design/data/event_driven_kafka.md)
