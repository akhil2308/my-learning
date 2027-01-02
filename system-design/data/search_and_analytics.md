# Search and Analytics at Scale

## In one breath

An ordinary database is built to fetch and change a few rows quickly. Searching text and summing millions of rows are different jobs, with different data layouts. The skill is recognising which job you have.

## The problem it solves

A shopper types "wireles headphone," with a spelling mistake, and expects good results with the best first. Your database query looks for that exact text and returns nothing.

Your manager asks for revenue by region and week for two years. The query reads every order ever placed, takes minutes, and while it runs, checkout gets slow.

Neither is a sign of a bad database. It is being asked to do work it was not shaped for. You meet this in product search, log search, dashboards, reporting and retrieval for language models.

## Building the picture

Start with how Postgres usually stores a table: one whole row after another. To find order number five hundred, an index points to the row, and you read all of it together. That is ideal for an application.

Now sum the amount for each region. You need two columns, but the database reads every column of every row, including addresses and notes. So turn the layout on its side and store each column together. The query reads only region and amount. Values of one kind, stored side by side, also compress very well. This is a column store.

The price is that fetching or changing one whole row now means visiting many places.

Search has a similar turn. A database index answers "for this row, where is it?" or "which rows have this exact value?" Search needs "which documents contain this word?" So build a list for every word, naming the documents that contain it. This is an inverted index.

Words need preparation. Split the text, lowercase it, reduce "headphones" to "headphone," and handle common words and synonyms. Do the same to the query, or the two will not match.

Then rank. A document that mentions a rare word several times is probably better than one that mentions a common word once.

Finally, these special stores are copies. The real data stays in your database, and changes flow to the copies a little later.

Follow one search. A shopper types "wireless mice." The same preparation is applied to it, so it becomes the base words "wireless" and "mouse." The index looks up each word and gets two lists of product identifiers. Products on both lists are the candidates. Each is scored, the best twenty are chosen, and only then are their details fetched.

Notice what never happened: nobody read every product. The work depends on how many products contain those words, not on how many you sell.

Now follow one total. Two years of orders, a hundred million of them. The column store opens the date column to find the range, then the region and amount columns, and skips the rest. Large blocks whose dates fall outside the range are not read at all.

## The mental model

Think of a library.

The shelves hold whole books, which is the row store: find one and take everything. The index at the back of a textbook lists each term and its pages, which is the inverted index. A librarian's ledger that has one long column of prices, separate from titles, lets you total the value of the collection without opening a single book, which is the column store.

The ledger and the index are made from the books. If they burn, you rebuild them. If a new book arrives, they are out of date until someone updates them.

The takeaway line is this. Keep one source of truth, and build differently shaped copies for different questions.

## The types, going deeper

### Transactions against analysis

The two workloads have names. Online transaction processing, shortened to OLTP, means many small reads and writes by key, with correctness guarantees. Online analytical processing, OLAP, means large scans that aggregate a few columns, where throughput matters and slightly old data is acceptable.

Do not run heavy analysis on the primary database. A large scan competes for memory and disk and hurts real users. A read replica reserved for reports is an honest first step. Watch that long queries on a replica can be cancelled or can delay replication.

### Analytical engines

Managed warehouses include Snowflake, BigQuery and Redshift. ClickHouse is popular for fast analysis of events and logs. DuckDB runs inside your own program, which is handy for local analysis. Parquet is a column based file format used to keep large datasets in object storage.

**When to pick them.** Dashboards and questions over large history.

**What they cost.** A second system, a pipeline to feed it and money that scales with data scanned or stored.

**How they fail.** Someone uses one to look up single records by key, thousands of times a second, and it performs badly. Also, a careless query can scan everything and cost a lot.

### Moving the data across

Change data capture reads the database's own change log and streams each change onwards. A tool such as Debezium can send changes from Postgres into Kafka, and from there into a warehouse or search engine. Batch loading every few hours is simpler and fine when freshness does not matter.

**When to pick which.** Streaming for minutes or seconds of delay, batches for daily reporting.

**What it costs.** Streaming adds components to run and watch.

**How it fails.** The consumer stops and the database keeps old log files for it until the disk fills. Alert on replication lag and on retained log size. Schema changes can also break the pipeline.

### Search inside Postgres

```sql
SELECT name FROM products
WHERE search_vector @@ websearch_to_tsquery('english', 'wireless mouse')
ORDER BY ts_rank(search_vector,
         websearch_to_tsquery('english', 'wireless mouse')) DESC
LIMIT 20;
```

The search vector is a stored, prepared form of the text, with words reduced to their base forms. A special index, called GIN, makes the match fast. The query finds matches and orders them by a relevance score.

**When to pick it.** The first version of most products. No new system, and results stay consistent with your data.

**What it costs.** Index upkeep and load on the main database.

**How it fails.** It does not correct spelling by itself. A trigram extension can help with near matches. Rich filtering counts and fine relevance tuning become awkward at larger scale.

### Search engines

Elasticsearch and OpenSearch split an inverted index across machines and also aggregate results. Meilisearch and Typesense are lighter and pleasant for product search. Lucene is the library underneath Elasticsearch and OpenSearch.

The usual ranking method is called BM25. It rewards words that appear often in a document but rarely across the collection, with diminishing returns for repeats, and adjusts for document length.

**When to pick one.** Typo tolerance, filters with counts, tuned relevance or very large indexes.

**What it costs.** A cluster with its own capacity planning, and a sync pipeline.

**How it fails.** Badly chosen splitting of the index, memory pressure and a mapping that must be rebuilt because a field type was wrong. Plan how to rebuild an index while serving the old one, then switch.

### The sync problem

Search results lag behind the truth. A product just added may not appear for a few seconds. A deleted one may still appear.

Pause here. A seller adds an item and immediately searches for it. What should they see? Do not promise instant search. Show their own listing page from the database, and let search catch up. For prices and stock, check the database again before acting.

Make updates safe to repeat, and ignore older versions that arrive late. Keep the ability to rebuild the whole index from the source, and practise it.

**How it fails.** The application writes to the database and the index separately. One write fails and they drift apart forever. Use an outbox or change capture instead.

### Vector search

Keyword search matches words. Vector search matches meaning: text is turned into a list of numbers, called an embedding, and similar meanings sit near each other. Finding the nearest ones exactly is slow, so approximate indexes such as HNSW trade a little accuracy for speed.

You can do this inside Postgres with the pgvector extension, or use a dedicated store such as Qdrant or Milvus.

**When to pick hybrid search.** Retrieval for language models, where exact terms such as error codes and meaning both matter. Combine keyword and vector results, then reorder the top ones with a reranking model.

**What it costs.** Embedding every document, and doing it again when the model changes.

**How it fails.** Filtering by tenant or permission after an approximate search can leave too few results, or leak data if the filter is forgotten.

### Logs

For debugging, Loki indexes only labels and is cheap. A full text stack indexes everything and costs more. Never use a high variety value, such as a user identifier, as a Loki label.

### Designing the stored shape

In analysis and search you often copy related data together instead of joining at query time. A product document may carry its category name and seller rating, so one lookup is enough. The price is that when the seller's rating changes, every copy must be updated.

Warehouses often arrange data as a central table of events, such as sales, surrounded by descriptive tables, such as product and date. This is a star schema. Splitting large data by date, called partitioning, lets queries skip most of it.

### Judging search quality

Fast and wrong is still wrong. Keep a list of real queries with the results you would expect, and rerun it whenever you change analysis or ranking. Measure how often the right item appears in the top few, and watch searches that return nothing, which show missing synonyms and products.

The same habit applies to retrieval for language models. If the right passage is not retrieved, the model cannot answer from it, so measure retrieval separately from the answer.

## In the real world

The Postgres documentation explains why pattern matching is not enough for search: it does not understand word forms, it cannot rank results and it is slow without index support. Its answer is a prepared document form made of normalised words.

A common path goes like this. A small shop uses Postgres search. Reports move to a replica. When reports grow, change capture feeds a column store. When shoppers complain about typos and filters, the same stream feeds a search engine. The database remains the truth throughout.

## Questions to sit with

One. Your dashboard query slows the whole application.

Answer: Move it off the primary. Start with a replica, and move to a column store if scans keep growing.

Two. Why is a column store faster for totals and slower for updates?

Answer: A total reads only the needed columns, which compress well. Changing one row touches every column's storage separately.

Three. A deleted product still appears in search.

Answer: The delete did not reach the index, or arrived before an older update. Check the pipeline, handle deletes explicitly and version the documents.

Four. Users search for an error code and vector search returns unrelated text.

Answer: Embeddings are weak on exact identifiers. Add keyword search and combine the two.

Five. The index must change its field types.

Answer: Build a new index beside the old from the source, replay recent changes, switch an alias and then delete the old one.

Six. An interviewer asks whether to add a search engine on day one.

Answer: Usually not. Start with Postgres, design an outbox early and move when a specific need appears.

Seven. Analysts want yesterday's numbers only.

Answer: A nightly batch is enough. Do not build streaming for a daily report.

## Where people get confused

A read replica is not an analytics system. It has the same row layout and only moves the load elsewhere.

A search index is not a database to trust. Treat it as disposable.

And approximate nearest neighbour search is not exact. If you need every matching record, such as for compliance, use an exact query.

## Practice

**Task one, forty minutes.** Load a hundred thousand rows into Postgres and compare pattern matching with full text search. **Pass:** you record both query plans and timings. **Fail:** you do not look at the plan.

**Task two, thirty minutes.** Run a grouped total on the same data in Postgres and in DuckDB over Parquet. **Pass:** you record both and explain the difference by layout. **Fail:** only numbers with no reason.

**Task three, out loud, five minutes.** Design how products reach a search index. **Pass:** one source of truth, repeat safe updates, deletes, lag and rebuild. **Fail:** write to both from the application.

## Related docs

- [Kafka internals](event_driven_kafka.md)
- [Distributed transactions](distributed_transactions.md)
- [Consistency models](consistency_models.md)
- [Database scaling](../database_scaling.md)

## Sources

- [Full text search introduction, PostgreSQL documentation](https://www.postgresql.org/docs/current/textsearch-intro.html)
