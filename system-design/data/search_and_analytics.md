# Search & Analytics at Scale (OLTP vs OLAP, Inverted Indexes, Columnar Stores)

*Postgres is a transaction machine. Two workloads eventually outgrow it.*

## In plain words

A normal database is built to grab or change a few specific records very quickly, like "fetch order 7" or "mark this payment done." Two other kinds of question don't fit that shape. One is search: "find me products that sound like what I typed, even with a typo, best match first." The other is analytics: "add up revenue by region by week for the last two years." Both are slow on a normal database for structural reasons, not because it's badly tuned, and each has its own kind of engine. The real skill is recognizing which kind of question you're looking at.

## Why it matters: the problem

Two scenarios, both on your Postgres-backed platform.

First, search. Users want to find agents in a marketplace. Someone types "wireles headphone" (typo intended) looking for an audio-transcription agent. Your v1 is `WHERE name ILIKE '%wireles%'`. It finds nothing because of the typo, it doesn't match "headphones", it can't rank results, and because of the leading wildcard it can't use a B-tree index, so it scans the whole table.

Second, analytics. The finance team wants a dashboard of token spend by customer by week for two years. Someone points the dashboard at the production primary. Every refresh runs a giant scan over hundreds of millions of rows.

Imagine it's 2 a.m. in Bangalore and a US-based finance analyst opens that dashboard. The scan pulls gigabytes of cold data through Postgres's shared buffers, evicting the hot pages your API depends on. Your p99 latency for real users triples, and nothing in the API code changed. That's why **you never run analytics on the transactional primary**.

## How it works

Let's follow both problems to their purpose-built engines.

Start with analytics. The query is `SELECT region, SUM(amount) ... GROUP BY region`. On a row store like Postgres, each row's columns sit together on disk. To read just `region` and `amount`, the database still reads *every column* of every row, because they're physically interleaved. A **column store** keeps each column in its own contiguous chunk instead. The same query reads only the `region` and `amount` chunks, often less than 5 percent of the bytes. And since a chunk holds values of one type, often repetitive, it compresses brutally well, and the CPU can process it in tight vectorized loops.

To get the data there, you don't point the warehouse at Postgres directly. A change data capture tool, or CDC, such as Debezium, tails Postgres's write-ahead log, or WAL, and streams every change into Kafka. A sink then loads those changes into the warehouse. The dashboard queries the warehouse, and the production primary never notices.

Now search. A B-tree answers "for this row, what's the value?" Search needs the opposite: "for this word, which rows contain it?" So the engine builds an **inverted index**, mapping each term to the list of documents that contain it. Before building it, every document goes through an analysis pipeline that lowercases, splits into words, and trims words to their stems, so "headphones" becomes "headphone". The query "wireles headphone" goes through the same pipeline, then a fuzzy match fixes "wireles" to "wireless". The engine looks up both terms, intersects the document lists, and ranks the results with a scoring formula called BM25.

*Pause here: why must the same analysis run on both the documents and the query?*

Because the index only contains processed terms. If documents are stemmed to "headphone" but the query keeps "headphones", the lookup misses. Index time and query time must agree on what a "term" is.

## The mental model

Think of a big **library**.

- The OLTP database is the **circulation desk**. It's brilliant at "check out book 4,217 to member 88" and "is this book on loan?" One record at a time, fast, and never wrong.
- An analytics question is the head librarian asking "how many books in each genre were borrowed per month over two years?" Doing that at the circulation desk means pulling every loan card, one by one, while members queue behind you. That's running analytics on the primary.
- A **column store** is like keeping a separate tally sheet for each attribute. One sheet lists only genres, another only dates. To answer the genre-by-month question, you read two sheets, not every card. And a sheet that says "fiction, fiction, fiction, fiction" can be written as "fiction times four", which is compression.
- The **inverted index** is the index at the back of a book, or the subject catalogue: look up "wireless", get the list of pages. The analysis pipeline is the cataloguer's rule that "Headphones", "headphone" and "HEADPHONES" all go under one entry.
- **CDC** is the clerk who copies every change from the circulation desk to the tally sheets and the catalogue, a little after the fact. So a book returned a minute ago might not be in the catalogue yet. That's eventual consistency.

**Where the analogy breaks:** a librarian's tally sheet would be easy to fix by hand, but a column store is genuinely bad at updating one record, because changing one "row" touches many separate column chunks. And unlike a library catalogue, a search engine doesn't just find matches, it ranks them, which is a statistical calculation, not a lookup.

## The types, from simple to deep

### 1. OLTP versus OLAP: two workload shapes

Online transaction processing, or OLTP, is what Postgres does: fetch or update a few rows by key, optimized for latency, concurrency and ACID guarantees (atomicity, consistency, isolation, durability). Storage is **row**-oriented, with the whole row together. It is the source of truth.

Online analytical processing, or OLAP, is what a warehouse does: scan millions of rows, touch a few columns, and aggregate. Storage is **column**-oriented, optimized for scan throughput and compression. Its data is usually seconds to hours behind the source.

**Why columnar wins analytics:** a row store reads every column of every row off disk for that `GROUP BY` query. A column store reads just `region` and `amount`, often under 5 percent of the bytes. Same-type columns compress very well, commonly ten to thirty times, using techniques like run-length encoding (storing "fiction times four" instead of four copies), dictionary encoding (replacing repeated strings with small integer codes) and delta encoding (storing differences between neighbouring values). They also vectorize on the CPU. The same logic runs in reverse: point lookups and updates on a column store are terrible. **Neither store is "better"; they're transposed for different access patterns.**

Quick reference:

| | OLTP (Postgres) | OLAP (warehouse) |
|---|---|---|
| Query shape | fetch/update few rows by key | scan millions of rows, few columns, aggregate |
| Storage | **row**-oriented (whole row together) | **column**-oriented |
| Optimized for | latency, concurrency, ACID | scan throughput, compression |
| Data freshness | the source of truth | seconds→hours behind |

### 2. Analytics engines

The managed warehouses are Snowflake, BigQuery and Redshift. **ClickHouse** is the self-hosted option for real-time analytics, superb for event and log analytics. DuckDB runs in-process, inside your Python program, and is often called the "pandas replacement" for local OLAP. Parquet isn't an engine; it's the columnar *file* format for data lakes.

### 3. Getting data there: CDC pipelines

Never run analytics on the OLTP primary. One fat scan evicts the buffer cache and tanks p99 for real users. A replica dedicated to internal queries is the honest interim hack.

The standard pipeline is **Debezium tailing the Postgres WAL, into Kafka, into a warehouse sink**. It's the same CDC machinery as the outbox pattern in `distributed_transactions.md`. When hours of lag are fine, batch ELT (extract, load, transform) is simpler: a tool like Fivetran or Airbyte copies the data, and dbt transforms it inside the warehouse.

### 4. Full-text search: the inverted index

Here's a tiny inverted index built from two documents.

```
Documents:  d1: "cheap wireless mouse"   d2: "wireless headphones"
Inverted index:
  wireless   → [d1, d2]
  mouse      → [d1]
  headphone  → [d2]        (after analysis)
```

Each term on the left points to the list of documents containing it. "wireless" appears in both, so it lists both. Note that d2 says "headphones", but the index stores "headphone", because the analysis pipeline stemmed it.

The **analysis pipeline** is the part that makes search feel smart, and it's applied to documents at index time *and* to queries. It tokenizes, lowercases, applies **stemming** (turning "headphones" into "headphone"), and handles synonyms and stopwords, the very common words like "the" that carry little meaning. Typo tolerance comes from fuzzy matching by edit distance, which counts how many single-letter changes turn one word into another, or from n-grams, which index overlapping fragments of words.

**Relevance ranking** is what separates search from `WHERE LIKE`. The standard scoring function, BM25, rewards a term that appears often in a document, rewards rare terms more than common ones, and normalizes for document length so long documents don't win just by being long.

### 5. Search engines, and Postgres first

The default dedicated engine is Elasticsearch or its fork **OpenSearch**: an inverted index sharded across nodes, plus aggregations, and the "E" of the ELK logging stack (Elasticsearch, Logstash, Kibana). **Meilisearch and Typesense** are lightweight, with a great developer experience for product search. Apache Lucene is the library under most of them.

But use **Postgres full-text search first**. A `tsvector` column with a GIN index (Generalized Inverted Index) handles stemming, ranking and modest scale with zero new infrastructure. It's the right v1 for most apps; for typo tolerance, the `pg_trgm` trigram extension helps. Graduate to a real engine when relevance tuning, typo tolerance, faceting, or index size demand it.

*Pause here: you add Elasticsearch. A user creates a product and immediately searches for it. It's not there. Bug?*

Not necessarily. **The search index is derived data**, updated from the source of truth through CDC or events, so it's *eventually consistent*. A just-created product may be unsearchable for a few seconds. Design the UX for it, for example by showing the new item directly after creation rather than via search. And because the index is derived, rebuilding it from the source is your recovery story.

### 6. Vector search: the 2020s addition

Vector search finds semantic similarity using embeddings and approximate nearest neighbour, or ANN, indexes, most commonly HNSW (Hierarchical Navigable Small World graphs). Your options are **pgvector** inside Postgres, which is your stack; dedicated stores like Qdrant or Milvus; or hybrid keyword-plus-vector search in OpenSearch. The same derived-data and sync rules apply. Ranking quality in retrieval-augmented generation, or RAG, comes from hybrid BM25 plus vector retrieval plus a reranker; see `../../ai/rag-guide.md`. This doc is the infrastructure view of the same pipeline.

### 7. Choosing

For "find rows matching text, ranked, typo-tolerant", start with Postgres full-text search and move to Meilisearch or OpenSearch as it grows. For dashboards and aggregations over history, use a warehouse like Snowflake or BigQuery, or ClickHouse. For real-time event and log analytics that you self-host, use ClickHouse. For log search while debugging, use Loki, which is cheap and label-based, or ELK for full text. For semantic and RAG retrieval, start with pgvector and move to a dedicated vector store at scale. And if you'll need all of the above tomorrow: ship Postgres today, and wire up CDC early, because it feeds every derived store.

Quick reference:

| Need | Reach for |
|---|---|
| "Find rows matching text, ranked, typo-tolerant" | PG FTS → Meilisearch/OpenSearch as it grows |
| Dashboards/aggregations over history | Warehouse (Snowflake/BigQuery) or ClickHouse |
| Real-time event/log analytics, self-hosted | ClickHouse |
| Log search for debugging | Loki (cheap, label-based) or ELK (full text) |
| Semantic/RAG retrieval | pgvector → dedicated vector store at scale |
| All of the above tomorrow | Ship Postgres today; wire CDC early — it feeds every derived store |

## Related

- `event_driven_kafka.md` and `distributed_transactions.md` (CDC and outbox feed derived stores)
- `consistency_models.md` (derived data is eventually consistent)
- `../../ai/rag-guide.md`
