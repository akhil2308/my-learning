# Lakehouses and Open Table Formats: Iceberg, Delta Lake and Hudi

## In one breath

Companies keep enormous amounts of data for analytics and machine learning, and for years they had to choose between two homes for it. A data warehouse is fast and reliable but expensive and closed. A data lake is cheap and open but messy and unreliable. A lakehouse is the idea of getting both: keep the data as ordinary open files on cheap object storage, and add a thin layer of bookkeeping on top, called a table format, that makes those files behave like a proper database table with safe updates, consistent reads and history. Because the format is open, any query engine can read the same table, so the data lives in one place instead of being copied around.

## The problem it solves

Picture a food delivery company in Bangalore. Orders live in PostgreSQL, the relational database that runs the app. The analytics team wants three years of orders to study delivery times by neighbourhood. The machine learning team wants the same data to train an estimated-arrival-time model. The finance team wants daily revenue.

Version one of their data platform is a data warehouse. Every night, a job copies the day's orders from Postgres into the warehouse. Analysts love it. But the warehouse bill grows every month, the data scientists complain that they cannot point their Python training jobs at it without exporting everything first, and each export creates another copy that slowly drifts out of date.

So they try version two, a data lake. They dump everything as files into an Amazon S3 bucket, one folder per day, and let every tool read the files directly. It is cheap and open. Then the problems arrive. A nightly job crashes halfway through writing a day's files, and the morning dashboard shows half a day of revenue, with nobody able to tell. A customer asks to have their data deleted under India's data protection law, and the only way to remove one customer's rows is to rewrite every file that mentions them, while other jobs are reading those same files. Someone adds a column, and half the old jobs break. A query that should touch one day has to list millions of files first, and listing is slow on object storage. People start calling the lake a data swamp.

Now the company runs both: a lake for the raw data and machine learning, and a warehouse for the dashboards, with copy jobs in between. Two systems, two bills, and two versions of the truth.

The lakehouse says: keep one copy, in the lake, in open file formats, and make it trustworthy. That is what open table formats do. Apache Iceberg came out of Netflix. Apache Hudi came out of Uber. Delta Lake came out of Databricks. Today Snowflake, Databricks, Google BigQuery, AWS, Confluent, Redpanda and DuckDB all read or write at least one of these formats, and AWS built Iceberg tables directly into S3 as a product called S3 Tables.

## Building the picture

Let's build a lakehouse from the simplest possible version and fix one problem at a time.

**Step one: a folder of files.** Start with a folder in S3 holding order files. To answer "what was yesterday's revenue," a query engine lists the folder, reads every file, and adds up the amounts. This works for a few files. It falls apart at scale, because every query reads everything.

**Step two: columnar files and partition folders.** So we do two things. First, we switch from text files like CSV to Apache Parquet, a columnar file format. Columnar means each column is stored together, so a query that needs only the amount column reads only that column, and the data compresses much better. Second, we split the data into folders by date, like "order_date equals 2026-12-31". Now a query for one day reads only one folder. This layout is often called the Hive layout, after Apache Hive, which popularised it, and Hive's metastore kept track of which folders belonged to which table. This is the classic data lake, and it is where most companies were around 2015.

**Step three: where it breaks.** The trouble is that the table is defined as "whatever files happen to be in these folders right now." That definition causes every problem in our story. If a writer is halfway through adding files, readers see half the data, because there is no single moment when the new data becomes visible. Two writers can collide. Updating one row means rewriting a whole file, and there is no safe way to swap the old file for the new one while others read. Listing huge folders on object storage is slow. And changing how the data is partitioned means moving every file. Netflix's proposal for Iceberg named exactly these weaknesses: no atomic changes, high latency for directory listings on cloud blob stores, and eventual consistency.

**Step four: the warehouse answer, and why it is not enough.** A warehouse solves all of this by owning the storage itself, in its own private format, behind its own query engine. It knows exactly which files make up a table at every moment. But only that engine can read them, you pay its prices, and your machine learning code cannot reach the files directly.

**Step five: track files, not folders.** Here is the key idea of a table format. Instead of saying "the table is whatever is in this folder," we keep a separate metadata record that lists exactly which data files make up the table. To add data, a writer first writes its new Parquet files, which nobody can see yet because no metadata points to them. Then it writes a new version of the metadata that includes those files. Then, in one atomic step, it switches the table's "current version" pointer from the old metadata to the new. Readers who started before the switch keep reading the old version, consistently. Readers who start after see the new version, completely. There is never a half-written state. Each version is called a snapshot. Because old snapshots are kept for a while, you get time travel for free: "show me the table as it was at 9 am yesterday" is just reading an older snapshot.

**Step six: make the metadata itself scale.** A big table might have millions of data files. If every commit rewrote one giant list of millions of files, commits would be slow and expensive. So Iceberg arranges its metadata as a small tree. At the top is a table metadata file, which holds the schema, the partitioning rules, and the list of snapshots. Each snapshot points to a manifest list. The manifest list points to several manifest files. Each manifest file lists a batch of data files, and for every data file it records statistics, such as the minimum and maximum value of each column in that file. This tree gives two big wins. First, a new commit writes only a new manifest for its new files, plus a new manifest list and metadata file, while reusing all the old manifests untouched. Second, a query planner can skip work without opening any data. If a file's recorded maximum order date is last March, a query for this week skips it just by reading the manifest. The manifest list also carries partition statistics, so whole manifests can be skipped too.

**Step seven: somebody has to hold the pointer.** We said a commit "switches the current pointer." Where does that pointer live, and how do we stop two writers from both switching it at once? That is the job of a catalog. A catalog stores, for each table name, the location of its current metadata file, and it offers one essential operation: compare-and-swap. A writer says, "change the pointer for the orders table from metadata version 41 to version 42, but only if it is still 41." If another writer got there first, the swap fails, and the loser must re-read the latest version, check whether its change still makes sense, rebuild its metadata on top, and try again. This is optimistic concurrency. Writers do not lock anything; they just detect collisions at commit time. Early catalogs were the Hive metastore and AWS Glue. The modern standard is the Iceberg REST catalog, an open HTTP interface that any engine can talk to, implemented by Apache Polaris, Unity Catalog, S3 Tables and others.

**Step eight: updates and deletes.** Now the data protection request. We need to delete one customer's rows from files that also hold millions of other rows. There are two strategies. Copy-on-write rewrites every affected file without those rows, then commits a snapshot that swaps old files for new ones. Reads stay fast, but writes are heavy. Merge-on-read instead writes a small delete file that says "in data file X, rows 17 and 4,023 are deleted," and readers apply it on the fly. Writes are cheap, but reads do a little extra work until a background job folds the deletes back into the data. Iceberg's version 2 format added delete files, and version 3 added deletion vectors, compact bitmaps that mark deleted row positions for one data file.

**Step nine: keep the house tidy.** A lakehouse that receives data every minute collects thousands of tiny files and thousands of snapshots. Tiny files make queries slow, and old snapshots keep deleted files alive in storage. So every lakehouse needs maintenance: compaction, which rewrites many small files into fewer large ones; snapshot expiry, which forgets snapshots older than some age; and orphan file removal, which deletes files that no snapshot references. Managed services like S3 Tables run this for you.

**Step ten: streams flowing in.** Finally, data does not only arrive in nightly batches. Orders, clicks and app events flow through Kafka all day. To land them in the lakehouse, a writer such as Apache Flink or a Kafka Connect sink collects events for a short interval and commits a snapshot each time. The commit interval is a dial. Commit every few seconds and the table is fresh but full of tiny files and snapshots. Commit every ten minutes and files are healthy but the table lags. Newer products blur the line further: Confluent's Tableflow and Redpanda's Iceberg Topics present Kafka topics directly as Iceberg tables.

So now hold the full picture. Data lives once, as Parquet files on object storage. A tree of metadata files records which files form each snapshot of each table, with statistics for skipping. A catalog holds the pointer to the current metadata and lets writers commit with compare-and-swap. Deletes are handled either by rewriting files or by writing small delete files. Maintenance jobs compact and clean. Streams commit new snapshots every few minutes. And because every one of these pieces follows an open specification, Spark, Trino, Snowflake, DuckDB, Flink and your own Python code can all read and write the same table.

## The mental model

Think of a huge city library that stores its books in a giant shared warehouse.

The books are the data files, sitting on warehouse shelves. Nobody finds a book by wandering the shelves. Instead, there are index cards. Each card describes a batch of books and notes, for each one, the range of topics it covers, so a librarian can rule out whole shelves without walking to them. Those cards are the manifests. A binder that lists which index cards are valid for a given edition of the catalogue is the manifest list, and each edition is a snapshot.

At the front desk sits one register with a single line in it: "The current catalogue edition is number 42." That register is the catalog. When the library receives new books, staff shelve them first, where nobody can find them yet. Then they write new index cards, assemble edition 43, and finally walk to the front desk and change the register from 42 to 43, but only if it still says 42. If a colleague changed it while they were working, they go back, merge their cards onto the newer edition, and try again. A reader who picked up edition 42 keeps a consistent view the whole time, and anyone can ask to see last month's edition.

When a book must be withdrawn, the library can reprint the whole shelf without it, which is copy-on-write, or slip a "withdrawn" note into the index, which is merge-on-read. At night, staff consolidate half-empty boxes and throw away editions nobody needs, which is compaction and snapshot expiry. And because the card format is a published public standard, readers from any other library, any query engine, can walk in and use the catalogue.

A traditional warehouse, in this picture, is a private library where only its own staff may touch the cards or the books.

The takeaway: **a lakehouse table is just files plus a tree of metadata plus one atomically swapped pointer, and everything else follows from that.**

## The types, going deeper

### Data lake, data warehouse and lakehouse

These are three architectures, and it is worth being precise about them before comparing formats.

A data warehouse stores structured data in a proprietary, managed format and runs SQL on it with its own engine. Think Snowflake's native tables, Amazon Redshift or Google BigQuery's managed storage. You pick it when you want fast SQL with minimal engineering. It costs money per byte and per query, and it locks the data to one engine. It fails when the machine learning team needs direct file access or when the bill outgrows the value.

A data lake stores raw files in open formats on cheap storage, usually partitioned folders of Parquet. You pick it for cheap, flexible storage of everything. It costs engineering effort and discipline. It fails in the ways our story showed: no transactions, no safe updates, slow listings, schema drift.

A lakehouse, a term popularised by a 2021 paper at the CIDR conference from Databricks' founders, keeps the lake's open files and adds warehouse features through a table format and catalog. The paper argued that this could fix the warehouse's problems of stale data, weak reliability, high cost and vendor lock-in, while supporting machine learning directly. You pick it when several engines and teams need the same data. It costs you a catalog to run, maintenance jobs, and more moving parts than a single warehouse.

### Apache Iceberg

Iceberg is the format we used in "Building the picture," so here we go into its internals.

The table metadata file is a JSON document holding the schema, partition specs, properties, and the list of snapshots, along with which snapshot is current. The Iceberg spec says every change creates a new metadata file and replaces the old one with an atomic swap, and that this atomic swap provides serializable isolation. A snapshot represents the state of the table at some time. In format versions 1 to 3, each snapshot points to a manifest list, which stores metadata about manifests including partition statistics and file counts, so planners can skip manifests. Manifest files contain one row per data file, with per-column lower and upper bounds, null counts and more. Manifests are reused across snapshots, so a small append does not rewrite metadata for the whole table. A version 4 format is under active development, and its draft replaces the manifest list with a single root manifest per snapshot.

Iceberg has two design choices worth knowing for interviews. The first is hidden partitioning. You declare partitioning as a transform of a column, such as "day of order_timestamp," and queries filter on the real column, not on a separate partition column. The spec describes this as planning reads using predicates on data values, not partition values, which separates logical queries from physical storage. Users never have to remember to add "and order_date equals ..." to make pruning work. The second is partition evolution. You can change the partitioning, say from daily to hourly, without rewriting old data. Old files keep their old spec, new files use the new one, and each spec has a unique ID.

Columns are tracked by numeric IDs rather than by name, which is what makes safe schema evolution possible: renaming a column does not confuse old files.

The format versions tell the story of what people needed. Version 1 managed large analytic tables of immutable files. Version 2 added row-level updates and deletes through delete files. Version 3, ratified in 2025, added deletion vectors, default column values, row lineage, the variant type for semi-structured data like JSON, geometry and geography types, nanosecond timestamps, and table encryption keys. Engines adopted it through 2025 and 2026; for example, Snowflake announced general availability of version 3 support in May 2026.

Here is how a commit works, written as Python-flavoured pseudocode so you can see the optimistic loop. It reads the current metadata, builds a new version, and retries if the catalog reports that someone else committed first.

```python
def commit_append(catalog, table_name, new_data_files, max_retries=5):
    for attempt in range(max_retries):
        base = catalog.load_table(table_name)              # current metadata, say v41
        manifest = write_manifest(new_data_files)          # new manifest for new files only
        manifest_list = write_manifest_list(base.current_manifests() + [manifest])
        new_meta = write_metadata(base, new_snapshot(manifest_list))   # v42
        ok = catalog.compare_and_swap(table_name,
                                      expected=base.metadata_location,
                                      new=new_meta.location)
        if ok:
            return new_meta
        # someone else committed: loop, re-read, rebuild on top of their snapshot
    raise RuntimeError("too much commit contention")
```

When to pick Iceberg: you want the widest engine support and a vendor-neutral standard. As of 2026 it is the format most vendors have converged on.

What it costs: you need a catalog, and you need maintenance jobs. Metadata files accumulate.

How it fails: too many small commits produce thousands of snapshots and tiny files, slowing planning. Concurrent writers to the same table contend at the catalog and retry. If maintenance deletes a snapshot that a long-running job is still reading, that job fails. And if two writers use different catalogs for the same table, you can lose commits entirely, because each thinks it owns the pointer.

### Delta Lake

Delta Lake, created by Databricks and now a Linux Foundation project, solves the same problem with a different shape. Instead of a tree of metadata files and an external pointer, a Delta table has a folder called underscore delta log inside the table directory. Each commit is a numbered JSON file: zero, one, two and so on. Each commit holds actions, such as "add this data file," "remove that data file," or "update the schema." The table's state at version N is the result of replaying all actions from zero to N. To keep that replay fast, Delta periodically writes a checkpoint, a Parquet file holding the full state at that version, so readers jump to the newest checkpoint and replay only the few commits after it.

Concurrency works by mutual exclusion on the next file number: only one writer can create commit number 43. On object storage, that requires an atomic "create only if absent" operation. For years, S3 lacked it, so since Delta Lake 1.2 in 2022, multi-cluster writes to S3 used DynamoDB as the coordinator, since its atomic put lets only one writer win each version. S3 added conditional writes with the If-None-Match header in August 2024, which is exactly the primitive this needs (see the object-storage-native systems doc). A rejected writer checks whether anything it read changed; if not, it retries on the new version without redoing its work.

Delta also has UniForm, short for Universal Format. After each Delta commit, UniForm asynchronously generates Iceberg or Hudi metadata pointing at the same Parquet files, so Iceberg readers can read a Delta table without a data copy. It is read-only from the Iceberg side, and its docs warn that an external Iceberg writer could cause data loss.

When to pick Delta: you are on Databricks, or you want tight integration with Apache Spark.

What it costs: broadest features inside the Databricks ecosystem, narrower elsewhere, though UniForm narrows the gap.

How it fails: very long logs without checkpoints slow down table loading. Cross-format reads through UniForm lag slightly behind, because conversion is asynchronous and frequent commits may be grouped.

### Apache Hudi

Hudi, short for Hadoop Upserts Deletes and Incrementals, was built at Uber and launched in late 2016, for a very specific pain. Uber's trip tables changed constantly, and the only way to absorb inserts, updates and deletes was for huge Spark jobs to rewrite entire datasets; some jobs used over a thousand executors and processed over 20 terabytes. Hudi was designed from the start for upserts and incremental processing.

Hudi keeps a timeline of all actions on a table, called instants, and table views are consistent as of an instant. It offers the two strategies we met earlier, and it named them. Copy-on-write tables store data only in columnar files and rewrite files on update. Merge-on-read tables write updates into row-based log files and compact them into columnar files later. Uber added merge-on-read after finding that some tables had updates spread across 90 percent of files, which meant rewriting around 100 terabytes. Hudi's other signature feature is the incremental pull: you can read a table as a stream of changes since a point in time, which lets you chain pipelines that process only what changed. By 2020, Uber reported a 150 petabyte lake with over 10 thousand tables and more than 500 billion records ingested per day. Hudi became a top-level Apache project in June 2020.

When to pick Hudi: heavy upsert and change-data-capture workloads where incremental processing matters more than broad engine support.

What it costs: more configuration and operational knobs than the others, and a smaller ecosystem of engines than Iceberg.

How it fails: merge-on-read tables with lagging compaction make reads slow, because readers must merge more and more log files.

### Interoperability, and the SQL-metadata alternative

Because companies ended up with tables in different formats, a layer of translation tools appeared. Apache XTable, an incubating Apache project formerly called OneTable, reads one format's metadata and writes the other formats' metadata over the same data files, so one table can be read as Delta, Hudi or Iceberg. Delta's UniForm does the same from the Delta side. Both have limits; for example, neither handled every kind of deletion file at the time of writing.

A different idea came from the DuckDB team in May 2025: DuckLake. Their argument is that keeping metadata as many small files on object storage is complicated, and that a plain SQL database is better at small, transactional metadata. DuckLake stores all metadata in a SQL database, such as PostgreSQL, SQLite or DuckDB, and keeps data as Parquet files on object storage. It reached a production-ready 1.0 in April 2026, with work toward Iceberg compatibility at the data level. Notice the echo of Iceberg's own design: even Iceberg now pushes the critical pointer into a catalog service. The debate is about how much of the metadata should live in a database and how much in files.

### Catalogs: Hive, Glue, REST, Polaris, Unity and S3 Tables

The catalog looked like a small detail in "Building the picture," but in practice it is where the industry's battles have been fought, because whoever runs the catalog controls access to the tables.

The oldest option is the Hive metastore, a service backed by a relational database. AWS Glue Data Catalog is Amazon's managed equivalent. Both work, but each engine needs a client for each catalog type, and there is no standard way to hand out storage permissions.

The Iceberg REST catalog specification fixed that. It defines an HTTP interface: a configuration endpoint, endpoints to list namespaces and tables, a GET to load a table's current metadata, and a POST to commit changes to a table. A commit carries a list of updates and a list of requirements, such as "assert that branch main still points at snapshot 7." If any requirement fails, the whole commit is rejected with HTTP status 409, Conflict, and the client refreshes and retries. There is also an endpoint to commit changes to several tables in one transaction. Crucially, the spec supports storage access delegation through a header named X-Iceberg-Access-Delegation. With vended credentials, the catalog hands the engine short-lived storage credentials scoped to just that table. With remote signing, the catalog signs each storage request itself. Either way, engines never need broad, long-lived access to the whole bucket, and the catalog becomes the place where security is enforced.

Several implementations appeared in 2024, in a burst of competition:

- Snowflake open-sourced Polaris Catalog on July 30, 2024, under the Apache 2.0 licence, as an implementation of the Iceberg REST spec, and it later entered the Apache incubator. Apache Polaris graduated to a top-level Apache project in February 2026.
- Databricks open-sourced Unity Catalog on June 13, 2024, under Apache 2.0, hosted at the Linux Foundation's LF AI and Data. Its first release implemented the Iceberg REST catalog API, and it also governs files, machine learning models and AI functions, not only tables.
- AWS launched S3 Tables on December 3, 2024, a new bucket type that stores Iceberg tables natively, and added Iceberg REST catalog APIs on March 13, 2025.

Nine days before open-sourcing Unity, Databricks also agreed to acquire Tabular, the company founded by Iceberg's original creators Ryan Blue, Daniel Weeks and Jason Reid, announced on June 4, 2024. Its stated aim was to bring Delta Lake and Iceberg closer together, starting with UniForm.

When to pick which: Polaris when you want a neutral, self-hostable REST catalog; Unity when you are on Databricks or need governance across tables and AI assets; S3 Tables or Glue when you are all-in on AWS; a small REST catalog like the ones that ship with DuckDB or PyIceberg for local development.

How catalogs fail: if the catalog is down, nothing can commit, and often nothing can even be read, because engines cannot find the current metadata. Writing to one table through two different catalogs is the classic way to lose data silently.

### S3 Tables: the lakehouse built into storage

S3 Tables deserve their own section because they show where this is heading. A table bucket is a third kind of S3 bucket, alongside general purpose and directory buckets. Inside it you create namespaces and tables, each with its own resource policy. AWS claims up to three times faster query throughput and up to ten times more transactions per second than self-managed Iceberg tables in ordinary buckets. The main reason is maintenance done for you: automatic compaction toward a target file size you can set between 64 and 512 mebibytes, snapshot expiry based on a minimum number to keep and a maximum age, and removal of unreferenced files. You pay for storage, requests, an object monitoring fee and compaction.

When to pick it: you are on AWS and do not want to run compaction yourself.

What it costs: somewhat higher storage and request prices than plain S3, plus maintenance fees, and a tie to AWS for the catalog.

### Streaming into the lakehouse

This is the most technical corner, and the one most relevant if you build event-driven systems.

The core tension is between freshness and file health. Every commit creates at least one new data file per partition touched and a new snapshot. A stream committing every ten seconds across 50 partitions creates about 430 thousand files a day. Queries slow down, and the metadata tree grows. So streaming writers batch, typically committing every one to fifteen minutes, and rely on compaction to merge files afterwards.

Upserts from change data capture add a second tension. When a row in Postgres changes, you want the lakehouse row to change too. Writers like Apache Flink often use equality deletes, which say "delete any row where order_id equals 123," because the writer does not know which file holds the old row. Equality deletes are cheap to write and expensive to read, because every reader must check every relevant row against them. Compaction, again, is what keeps this healthy.

Then there are products that turn the stream into the table:

- Confluent Tableflow, generally available since March 19, 2025, represents Kafka topics as Iceberg tables, with Delta Lake in preview at launch. It uses the Schema Registry as the source of truth for schemas, converts Avro, JSON or Protobuf into Parquet, applies schema changes like added fields, and compacts small files automatically. It syncs tables into catalogs like AWS Glue, Snowflake Open Catalog and Apache Polaris.
- Redpanda made Iceberg Topics generally available on April 7, 2025, in version 25.1. Topics are stored as Iceberg tables and registered automatically in a REST catalog, so engines can query them without a separate connector pipeline. Redpanda describes the table as kept close behind the topic, not perfectly real-time.
- Bufstream, the Kafka-compatible system built on object storage (see the object-storage-native systems doc), could archive topics directly as Iceberg tables, so the same Parquet files served both Kafka consumers and query engines, without a second copy.

Here is a short example using PyIceberg, the Python library for Iceberg, to show what this feels like from backend code. It connects to a REST catalog, appends a small batch of rows as one commit, and then reads with a filter that uses file statistics to skip data.

```python
import pyarrow as pa
from pyiceberg.catalog import load_catalog

catalog = load_catalog("lake", type="rest", uri="http://localhost:8181")
table = catalog.load_table("analytics.orders")

batch = pa.table({
    "order_id": pa.array([101, 102], pa.int64()),
    "city": ["Bangalore", "Chennai"],
    "amount": [349.0, 512.5],
})
table.append(batch)                       # one atomic commit, one new snapshot

recent = table.scan(row_filter="city = 'Bangalore'").to_arrow()
print(len(recent), [s.snapshot_id for s in table.snapshots()][-3:])
```

Each call to append is one snapshot, so calling it once per event would recreate the small-files problem in a few lines. Buffer and append in batches.

### Where it fits for a backend engineer

The lakehouse is not a replacement for your application database. Iceberg commits take hundreds of milliseconds or more, concurrent writers to the same table contend, and there are no indexes for point lookups in the usual sense. Keep orders in Postgres.

Where it fits is everything around the application. Change data capture from Postgres into Iceberg gives analysts and data scientists three years of history without touching your production replicas. Agent traces, LLM prompts and responses, and OpenTelemetry spans are append-heavy, rarely updated and huge; landing them in Iceberg on S3 and querying them with DuckDB or Trino is far cheaper than keeping them in a search cluster. Training and evaluation datasets benefit from snapshots: you can record exactly which snapshot an evaluation ran on and reproduce it later with time travel. And with S3 Tables or a managed REST catalog, a small team can have a real lakehouse without running Spark clusters.

## In the real world

Netflix built Iceberg because Hive tables on S3 were unreliable at its scale: directory listings were slow, changes were not atomic, and the object store was eventually consistent at the time. Netflix donated it to the Apache Software Foundation, and its creators later founded Tabular, which Databricks agreed to acquire in June 2024, at a price Databricks confirmed was over a billion dollars without giving the exact figure.

Uber built Hudi in 2016 because rewriting whole datasets with thousand-executor Spark jobs did not scale. By 2020 it reported a 150 petabyte lake, over 10 thousand tables, more than 500 billion records ingested a day and over a million queries a week on Hudi tables, with data latencies in the order of minutes.

Databricks' 2019 explanation of the Delta transaction log showed the numbered JSON commits and Parquet checkpoints that underlie Delta tables, and Delta remains the native format of the Databricks platform, with UniForm exposing the same tables to Iceberg readers.

In mid-2024, the catalog became the battleground. Databricks open-sourced Unity Catalog in June, Snowflake open-sourced Polaris in July, and both implemented the Iceberg REST catalog API. Polaris became a top-level Apache project in February 2026. AWS went further and built Iceberg into S3 itself with S3 Tables in December 2024, added REST catalog APIs in March 2025, and has since added Iceberg version 3 features.

Streaming vendors followed: Confluent's Tableflow and Redpanda's Iceberg Topics both reached general availability in spring 2025, turning Kafka-style topics into Iceberg tables. And DuckDB's DuckLake, released in May 2025 and 1.0 in April 2026, reopened the design debate by putting all metadata in a SQL database.

## Questions to sit with

1. A nightly job that writes to a plain Parquet folder crashes halfway through. What does a dashboard see, and what would it see if the same data were an Iceberg table?
Answer: With a plain folder, the dashboard sees whatever files landed, a partial day, with no signal that anything is wrong. With Iceberg, the new files are written but never referenced by a committed snapshot, so readers still see the previous complete snapshot. The orphaned files are cleaned up later by orphan file removal.

2. Your streaming job commits to an Iceberg table every five seconds. After a month, queries that used to take two seconds take forty. What happened, and what do you change?
Answer: Too many small files and snapshots. Each commit added tiny files and a new snapshot, so planning reads huge amounts of metadata and the engine opens thousands of small files. Increase the commit interval, run compaction regularly, and expire old snapshots, or use a managed service like S3 Tables that does this automatically.

3. Two teams write to the same Iceberg table, one through AWS Glue and one through a Polaris catalog pointed at the same S3 location. What goes wrong?
Answer: Each catalog holds its own "current metadata" pointer, so neither sees the other's commits. Commits overwrite each other's view of the table and data silently disappears from one side. A table must have exactly one catalog that owns its pointer.

4. A customer asks for their data to be deleted. Should you use copy-on-write or merge-on-read, and does the data actually disappear when the commit succeeds?
Answer: Either works. Copy-on-write is better for rare deletes on read-heavy tables; merge-on-read is better when deletes are frequent. In both cases, the old files still exist and are reachable through older snapshots until you expire those snapshots and remove unreferenced files, so a compliance delete is not complete until maintenance runs.

5. Why does Iceberg track columns by numeric ID instead of by name?
Answer: So schema evolution is safe. If you rename a column, old data files still refer to the same ID, so the engine reads them correctly. Name-based matching can silently mix up columns after a rename or a drop and re-add.

6. Why did Delta Lake on S3 need DynamoDB for safe multi-writer commits, and what changed in 2024?
Answer: A Delta commit must create the next numbered log file only if nobody else has, which needs an atomic create-if-absent operation. S3 did not offer one, so an external store provided the mutual exclusion. In August 2024, S3 added conditional writes with If-None-Match, which provides exactly that primitive.

7. Your product manager wants to serve the "order status" screen directly from the lakehouse to save money. What do you say?
Answer: No. Lakehouse tables are built for large scans, not low-latency point reads and frequent small updates. Commits are slow and contended, and there are no OLTP-style indexes. Serve the screen from Postgres or a cache, and feed the lakehouse from Postgres with change data capture.

## Practice

**Design exercise, 40 minutes.** Design the analytics and machine learning data platform for a food delivery company with 2 million orders a day in Postgres, a clickstream of 50 thousand events per second in Kafka, and three consumers: finance dashboards that need day-old data, an ETA model retrained weekly, and an ops dashboard that needs data within 10 minutes. A good answer must: choose a table format and justify it; name the catalog and how engines get storage credentials; describe how Postgres changes and Kafka events land in tables, with commit intervals; explain partitioning using hidden partitioning; describe compaction, snapshot expiry and orphan cleanup with rough schedules; explain how a data deletion request is completed end to end; and state what stays in Postgres. You pass if a reviewer can trace one order from the app database to the ETA model's training set and back to a specific snapshot. Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to find a related timed data-pipeline or analytics design rep.

**Coding lab, about 90 minutes.** Install PyIceberg with a local SQL catalog backed by SQLite, pointing at a local folder. Create an orders table partitioned by day of order timestamp. Append ten batches of a thousand rows each. Then write a test that proves three things: the table has exactly ten snapshots; reading the table at the fifth snapshot returns exactly five thousand rows; and a scan filtered to one day reads fewer data files than a full scan, which you can check through the scan's planned files. You pass when all three assertions hold. For a bonus, delete all rows for one city, then show that the current snapshot has none of them but the fifth snapshot still does, and explain in one sentence what it would take to make that deletion permanent.

**Debug this incident.** At 10 am, the finance dashboard shows yesterday's revenue as zero. The streaming job into the orders table reports success every five minutes. The Spark job that runs nightly compaction was upgraded last evening and now points to a new Glue database, while the streaming writer still uses the original Polaris catalog. Both reference the same S3 location. Explain what happened and how you fix it. A good answer: compaction committed through a different catalog, writing a new metadata file and possibly expiring snapshots or deleting files it believed unreferenced, because it did not see the streaming writer's recent commits. The dashboard, reading through one catalog, sees a version without yesterday's files. Stop the compaction job, identify the last good metadata file in Polaris, roll the table's pointer back to it or restore from the snapshot history, recover any deleted files from S3 versioning if enabled, and make one catalog the owner for all writers. You pass if you name "two catalogs, one table" as the root cause.

## Related docs

- [Object-storage-native systems](./object_storage_native_systems.md)
- [Change data capture and stream processing](./cdc_and_stream_processing.md)
- [Event-driven systems and Kafka](../data/event_driven_kafka.md)
- [Search and analytics](../data/search_and_analytics.md)
- [Consistency models](../data/consistency_models.md)
- [Distributed transactions](../data/distributed_transactions.md)
- [Observability at scale](./observability_at_scale.md)
- [Multi-tenancy and noisy neighbours](./multi_tenancy_noisy_neighbors.md)
- [Postgres at scale](./postgres_at_scale.md)
- [Database scaling](../database_scaling.md)
- [LSM trees versus B-trees](../../db/lsm_vs_btree.md)
- [Postgres internals: replication](../../db/postgres_internals_4_replication.md)

## Sources

- https://raw.githubusercontent.com/apache/iceberg/main/format/spec.md : the Apache Iceberg table spec, metadata, snapshots, manifests, commits, format versions.
- https://iceberg.apache.org/docs/nightly/rest-protocol/ : Iceberg REST protocol, commit endpoints and access delegation header.
- https://www.mintlify.com/apache/iceberg/api/rest/tables : reference for REST table endpoints, 409 on failed requirements, delegation values.
- https://opensource.googleblog.com/2025/08/whats-new-in-iceberg-v3.html : Google's summary of Iceberg v3 features.
- https://www.snowflake.com/en/blog/apache-iceberg-v3-table-spec-oss-shared-success : Snowflake on the ratified v3 spec.
- https://cwiki.apache.org/confluence/display/INCUBATOR/IcebergProposal : Iceberg's Apache incubator proposal from Netflix.
- https://www.databricks.com/blog/2019/08/21/diving-into-delta-lake-unpacking-the-transaction-log.html : how the Delta transaction log works.
- https://docs.delta.io/delta-uniform/ : Delta UniForm documentation and limitations.
- https://xtable.apache.org/ : Apache XTable project page.
- https://www.uber.com/blog/apache-hudi-graduation : Uber on building Hudi, copy-on-write, merge-on-read and scale numbers.
- https://vldb.org/cidrdb/2021/lakehouse-a-new-generation-of-open-platforms-that-unify-data-warehousing-and-advanced-analytics.html : the CIDR 2021 lakehouse paper abstract.
- https://www.snowflake.com/blog/polaris-catalog-open-source/ : Snowflake open-sources Polaris Catalog.
- https://polaris.apache.org/blog/2026/02/19/apache-polaris-graduates-to-top-level-project/ : Apache Polaris graduates.
- https://www.databricks.com/blog/open-sourcing-unity-catalog : Databricks open-sources Unity Catalog.
- https://www.databricks.com/company/newsroom/press-releases/databricks-agrees-acquire-tabular-company-founded-original-creators : Databricks agrees to acquire Tabular.
- https://www.techtarget.com/data-technologies/news/366588032/Databricks-1B-plus-Tabular-acquisition-adds-Iceberg-support : report that the Tabular deal was over one billion dollars.
- https://delta.io/blog/2022-05-18-multi-cluster-writes-to-delta-lake-storage-in-s3/ : why Delta on S3 used DynamoDB for multi-cluster writes.
- https://docs.snowflake.com/release-notes/2026/other/2026-05-07-iceberg-v3-ga : Snowflake release note for Iceberg v3 general availability.
- https://aws.amazon.com/about-aws/whats-new/2024/12/amazon-s3-tables-apache-iceberg-tables-analytics-workloads : S3 Tables launch.
- https://aws.amazon.com/jp/blogs/aws/new-amazon-s3-tables-storage-optimized-for-analytics-workloads/ : S3 Tables details, compaction, snapshot management, pricing components.
- https://aws.amazon.com/about-aws/whats-new/2025/03/amazon-s3-tables-apache-iceberg-rest-catalog-apis : S3 Tables adds Iceberg REST catalog APIs.
- https://aws.amazon.com/about-aws/whats-new/2024/08/amazon-s3-conditional-writes : S3 conditional writes with If-None-Match.
- https://confluent.io/blog/tableflow-is-now-generally-available : Confluent Tableflow GA.
- https://www.redpanda.com/blog/redpanda-25-1-iceberg-topics-ga : Redpanda Iceberg Topics GA.
- https://vutr.substack.com/p/bufstream-stream-kafka-messages-to : write-up of Bufstream's Iceberg integration.
- https://duckdb.org/2025/05/27/ducklake : DuckLake announcement.
- https://ducklake.select/2026/04/13/ducklake-10/ : DuckLake 1.0 release.
