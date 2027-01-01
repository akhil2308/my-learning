# Embeddings Deep-Dive

Turning text into points in space, so that "similar meaning" becomes "close together." This is the companion that `../rag-guide.md` assumes: the properties and gotchas of the vectors themselves.

---

## In plain words

An embedding is a list of numbers standing for the meaning of a piece of text. A model places the text as a point in a space with hundreds or thousands of directions, and texts that mean similar things land near each other, so "how do I reset my password" lands close to "forgot my login." Once text is points, you can search by meaning, group, dedupe and route with simple distance math.

## Why it matters: the problem

Picture a help-centre search on Postgres. A user types "can't get into my account" and keyword search misses the article "Resetting your password." You switch to embeddings and paraphrases work. Then new bugs appear. A search for invoice "INV-20931" returns three other invoices. "Does the plan cover dental" ranks first a chunk saying it does *not*. And your 0.8 relevance threshold starts letting junk through after a model upgrade.

All of these come from how embeddings behave. They power RAG retrieval, semantic search, clustering, dedup, recommendations and classification, so their quirks are basic hygiene for an AI backend.

## How it works

Let's follow one help-centre article from storage to search.

You split the article into chunks of about one idea each, respecting headings, and prepend a little context like the title and section. Each chunk goes through an embedding model, which returns a vector of, for example, 1536 numbers, usually normalized to length one. You store it in Postgres with pgvector, beside the raw text and the model's name and version.

At query time, the question goes through the same model, with a `query:` prefix if the model expects one. The approximate nearest-neighbour index, usually HNSW, finds the closest stored vectors. You merge them with keyword results, a reranker reorders them more carefully, and the best few go to the language model.

## The mental model

Think of a huge supermarket where the manager has arranged every product by what it's for, not by its name.

Pasta sits near sauce, sauce near parmesan, cleaning products far away. The embedding model is the manager placing products; a vector is a shelf location; a query is you saying "something for dinner," and nearest-neighbour search is walking there and looking around. The HNSW index is the signage that gets you to the right aisle without walking every one.

Where it breaks, usefully: two near-identical cereal boxes, one gluten-free and one not, sit side by side, and the layout can't tell you which has the label you need. That's the negation and exact-identifier problem below. And a store has three dimensions; embedding space has hundreds, where distance intuitions fail.

## The types, from simple to deep

### What the vector captures, and what it doesn't

An embedding model compresses a text's meaning, as the model was trained to see it, into somewhere between 256 and 3072 dimensions. Classically these models are BERT-style bidirectional encoders, meaning they read the whole text in both directions at once. Many of today's strongest embedding models are instead built on decoder-style language models. Either way, they are contrastively trained on pairs, meaning they learn by pulling matching pairs together and pushing mismatched ones apart.

The notion of similarity is the one they were trained on. Retrieval models are tuned so that queries sit near their *answers*, which is called asymmetric retrieval, not just near paraphrases. That's why some models want `query:` and `passage:` prefixes, and skipping them measurably hurts.

Embeddings have bag-of-meaning tendencies. Negation, as in "covers X" versus "does not cover X," numbers, dates and exact identifiers all embed weakly. They're semantically tiny but lexically decisive. **This is the argument for hybrid search.** BM25, the classic keyword-ranking algorithm, catches what vectors blur: IDs, part numbers, negations. Vectors catch what keywords miss: synonyms and paraphrase. Hybrid search plus a reranker is the default-good stack (see `../rag-guide.md`).

*Pause here: why did "INV-20931" return the wrong invoices?*

To an embedding model, every invoice number looks like "some invoice number"; the digits barely move the vector. BM25 would have nailed it.

One vector per chunk means averaging. A chunk about five topics embeds as a muddy average of all five. So **chunking strategy is embedding strategy.** Make chunks semantically coherent by respecting headings and paragraphs, size them to one idea, typically roughly 200 to 500 tokens, and add some overlap. Contextual enrichment, which means prepending the document title and section, or a one-line context written by a language model, to each chunk before embedding, sharply improves retrieval of chunks that only make sense in context.

### Similarity math: the three facts you need

First, **cosine similarity** is the default. Most modern models emit normalized vectors, and for normalized vectors, cosine similarity equals the dot product and ranks results in the same order as Euclidean distance. So the metric choice mostly stops mattering *if* you normalize. Match the metric to what the model was trained with, and stay consistent.

Second, **scores are relative, not absolute.** A score of 0.82 means "closer than 0.79," not "82 percent relevant." Score distributions vary by model and corpus. Thresholds must be calibrated per corpus on labeled examples (see `../quality/evals.md`), and re-calibrated whenever the model changes. That's exactly why your 0.8 threshold broke after the upgrade.

Third, **high-dimensional intuition fails.** Everything is "kind of far" from everything. Ranking survives; raw distances mislead. Trust the top-k order plus a reranker, not distance magnitudes.

### Operational realities

**Embeddings are model-versioned.** Vectors from different models, or different versions of the same model, live in **incompatible spaces**. Never mix them in one index. A model upgrade means re-embedding the corpus, so plan for it: store the raw text and the model version alongside each vector, and treat re-embedding as a batch job (batch APIs in `../inference/cost_engineering.md` make it cheaper).

Imagine a teammate upgrades the model for new documents only, to save time. Old and new vectors share one index, and search doesn't crash; it just gets quietly worse, because distances across the two spaces mean nothing. Storing the model version per row is what makes that bug findable.

**Matryoshka embeddings**, from Matryoshka Representation Learning, or MRL, are trained so that the first part of the vector is usable on its own, like nested dolls. You can store and search at 256 to 512 dimensions, which is cheap and fast, and optionally rescore the top candidates at full dimension. This directly attacks vector-store cost at scale.

**Dimension times count is your bill.** Ten million chunks, times 1536 dimensions, times 4 bytes per number, is roughly 60 gigabytes of raw vectors before any index overhead. Quantized vectors, stored as 8-bit integers or even single bits, plus MRL, shrink that dramatically at a modest cost in recall.

*Pause here: what's the cheapest way to cut that 60 gigabytes by a large factor without re-architecting?*

Truncate with a Matryoshka model, quantize to int8, rescore the top candidates at full precision, and measure recall before and after.

**Approximate nearest-neighbour indexes, like HNSW**, which stands for Hierarchical Navigable Small World graphs, are approximate by design. You trade recall, latency and memory using parameters like `ef`, the search breadth, and `M`, the number of links per node. Measure recall at k against exact search on a sample; don't assume it. pgvector gives you HNSW inside Postgres, which is your stack, right up until index size or queries per second say you need a dedicated vector store (see `../../system-design/data/search_and_analytics.md`).

**Freshness and consistency.** The index is derived data. Feed it from change data capture or an outbox, accept that it's eventually consistent, and filter it by permissions per tenant. That's the RAG version of broken object-level authorization (see `../llm_agent_security.md` section 4).

### Beyond retrieval: cheap wins

- **Near-duplicate detection and dedup** works for documents, tickets and cached LLM answers. A semantic cache embeds the query, and if a very close past query exists, serves its answer.
- **Clustering and labeling** helps you explore a corpus: embed everything, cluster with HDBSCAN or k-means, then have a language model name each cluster.
- **Lightweight classification** means embedding plus logistic regression. It trains in seconds and often beats prompting for stable label sets, at close to zero inference cost.
- **Routing** embeds the request and picks the specialist agent or prompt whose centroid, the average vector of its examples, is nearest. It's cheaper than a language-model router call.

## Related

- `../rag-guide.md` (the pipeline these vectors feed), `../../system-design/data/search_and_analytics.md` (the infrastructure view), `../quality/evals.md` (retrieval metrics: recall at k, and mean reciprocal rank, or MRR)
