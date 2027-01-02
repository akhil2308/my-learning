# Advanced RAG: End-to-End Architecture and Optimization

Moving beyond the "Hello World" of RAG, where you stuff text into a vector store, means optimizing every step of the pipeline. Advanced RAG is about a dozen small, critical optimizations.

## In plain words

RAG stands for Retrieval-Augmented Generation. Instead of trusting what a language model remembers, you first search your own documents for the passages that answer the question, then hand those passages to the model and ask it to answer from them. The simple version takes an afternoon to build and works in a demo. It breaks in production because every stage, how you cut up documents, how you search, how you pick the best results, how you prompt, and how you measure, has its own quiet failure. Advanced RAG is the set of fixes for each of those stages.

## Why it matters: the problem

Say you're building a RAG assistant for an IT helpdesk, with documents in Postgres and embeddings in pgvector. The basic version loads each manual, splits it every 1000 characters, embeds the pieces, and at query time returns the five most similar pieces to the model.

A user types: "Error code AX-992". Vector search returns pieces about "system failures", "bugs" and "crashes", because those are semantically close. It completely misses the one manual page that contains "AX-992", because a code like that has no semantic meaning in English. The model, given five vaguely related passages, writes a confident and useless answer.

That's one failure. There are others waiting. A table in a PDF was extracted as garbled text, so the right answer was never searchable. The chunk that matched was cut off mid-procedure, so the model got step 3 without steps 1 and 2. The right passage was retrieved but buried in the middle of a long prompt, where models pay least attention. And nobody notices any of it, because the team checks quality by eyeballing five questions.

RAG is used everywhere a model needs facts it wasn't trained on: internal knowledge bases, support bots, documentation search, legal and medical lookup, and as the grounding layer behind most enterprise assistants.

## How it works

Let's follow one question through an advanced pipeline: "How do I fix error AX-992 on the VPN client?"

Long before the question arrives, ingestion has done its work. The VPN manual was parsed with a PDF tool that kept tables intact. It was split by its own section headers rather than every 1000 characters, into large "parent" sections, and each parent was split again into small "child" chunks. Every child carries metadata: the source file, the section title, the date it was last modified, a one-line summary of itself, and a pointer to its parent. The child chunks were embedded into the vector store, and the same text was indexed for keyword search too.

Now the question arrives. A query transformation step asks a model for a few rephrasings, for example "VPN client error AX-992 troubleshooting" and "AX-992 connection failure fix". Each version goes to two searches in parallel. Vector search finds chunks that are close in meaning, like ones about VPN connection failures. Keyword search, using an algorithm called BM25, finds the chunk containing the exact string "AX-992". The two ranked lists are merged with Reciprocal Rank Fusion, and the chunk that appears high in both lists jumps to the top.

The merged list has 25 candidates. A cross-encoder, a slower and more precise model, reads the question together with each candidate and scores how relevant it really is. The top 5 survive. For each surviving child chunk, the system looks up its parent section, so the model gets the whole troubleshooting procedure rather than a fragment.

The prompt places the most relevant sections at the very beginning and the very end, tells the model to answer only from the context, to say so if the answer isn't there, and to cite the page. If a quick check decides the context is not good enough, an agentic loop rewrites the query or tries a different tool and searches again.

Finally, this question and its answer are part of an evaluation set. Retrieval is scored on whether the AX-992 chunk was found and how high it ranked. The answer is scored on whether it stayed faithful to the context and actually addressed the question.

## The mental model

Think of a big reference library with a research assistant.

Ingestion is cataloging. Each book is cut into index cards, chunking, and each card is labeled with the book, chapter and date, which is metadata. Vector search is a shelf arranged by topic: walk to "network problems" and you find related cards nearby. Keyword search is the alphabetical index at the back of every book, where "AX-992" is listed with an exact page. Hybrid search is asking both the topic shelf and the index, and trusting cards that both point to. Re-ranking is a senior librarian who reads each candidate card against your exact question and keeps the five best. Parent document retrieval is the librarian handing you the whole chapter a good card came from, not just the card. Generation is the writer at the desk who must answer using only what's on the desk, and evaluation is checking a sample of finished answers against the books.

Where the analogy breaks: a librarian understands what you mean. Vector search doesn't understand anything; it only measures distance between lists of numbers. And unlike a writer, the model doesn't read the desk evenly, it pays most attention to the first and last things it's handed.

## The pipeline, stage by stage, from basic to advanced

### Stage 1: Data ingestion and processing

This is the first part of the "R", retrieval, and **the most common failure point. If the data is garbage, the output is garbage.**

The basic approach is to load a file, like `load("doc.txt")`, and split it every 1000 characters. The advanced strategy has four parts.

**Smart chunking.** Semantic chunking splits on topic changes using embedding similarity. Document-specific chunking follows the document's own structure: HTML by `<section>`, Markdown by `##` headers, and code by functions. Overlap between chunks of one or two sentences is good, so a thought cut at the boundary appears in both, but too much overlap just adds noise. The deep dive on chunking below covers each strategy.

**Cleaning and extraction.** For PDFs, use tools like `unstructured.io` or `PyMuPDF` to extract tables and images correctly. A table should never end up as garbled text.

**Metadata injection.** Attach rich metadata to every chunk. That includes the source, such as the URL or filename; the content location, such as the chapter or section title; temporal data, such as the date created or modified; and a one-sentence summary of the chunk itself.

**Multi-modal content.** Use vision models, for example GPT-4o or LLaVA, to write text descriptions of images and diagrams, and index those descriptions.

### Stage 2: Indexing

This is the second part of the "R": where the processed data is stored for retrieval.

The basic approach is a single FAISS vector store. FAISS is a popular library for fast vector search. The advanced strategy has three parts.

**Hybrid search** combines vector search, which is semantic, with keyword search using BM25. This handles acronyms and specific names much better. It gets its own deep dive below.

**Multiple indices** serve different kinds of questions. A summary index answers high-level questions. A full-text chunk index answers specifics. A knowledge graph handles relationships between entities, for example "Who is the CEO?".

**Fine-tuning the embedding model** on domain data, such as medical or legal text, helps when the base embedding model fails on the jargon.

### Stage 3: Retrieval

This is the third part of the "R": finding the RIGHT context, not just similar context.

The basic approach is `similarity_search(query, k=5)`, which returns the five closest chunks. The advanced strategy has two parts: transforming the query, and re-ranking the results.

**Query transformation** comes in three flavors. Multi-query generates three to five variations of the user's question and searches for all of them, which helps when the user's wording differs from the documents' wording. Step-back prompting generates a broader, more abstract question to pull in high-level context first. HyDE, short for Hypothetical Document Embeddings, has a model write a hypothetical answer, then embeds and searches for that answer instead of the question, because an answer looks more like the documents than a question does.

*Pause here: what does each of these buy, and what does each cost?*

All three buy recall, a better chance that the right chunk is found. All three cost at least one extra model call before retrieval even starts, so they add latency and money. HyDE has an extra risk: if the hypothetical answer is wrong, you search confidently in the wrong direction.

**Re-ranking** is critical. It works in three steps. Retrieve a large candidate set, for example `k=25`. Re-rank them with a **cross-encoder** that re-scores each one against the query. Select the top 5 re-ranked chunks. The deep dives below explain why this works.

### Stage 4: Generation

This is the "G": synthesizing the answer.

The basic approach is a prompt like "Context: {x}, Question: {y}, Answer:". The advanced strategy has three parts.

**Prompt engineering** enforces behavior, for example "If unknown, state unknown" and "Cite sources [Page X]".

**Context handling** places the most relevant chunks at the very beginning and the very end of the prompt. This avoids the "Lost in the Middle" effect, where models use information in the middle of a long context less reliably than information at the edges.

**Agentic RAG** builds an agent that can self-correct. Its loop is: retrieve, check whether the context is good, and if not, rewrite the query or use a tool such as web search, then retry.

### Stage 5: Evaluation

This is the "E": moving from a vibe check to metrics.

The basic approach is eyeballing five questions. The advanced strategy measures components separately and end to end.

**Component metrics** for retrieval are Hit Rate, whether a relevant chunk appeared in the results at all, and MRR, Mean Reciprocal Rank, which rewards ranking the first relevant chunk near the top.

**End-to-end metrics** use a strong model as a judge, an approach called LLM-as-judge, for example GPT-4 or a current equivalent. It grades three things. Faithfulness asks whether the answer stayed true to the context, with no hallucinations. Answer relevance asks whether it addressed the question. Context relevance asks whether the retrieved text was actually useful.

Tools for this include RAGAs, TruLens and LangSmith. See [evals](quality/evals.md) for how to build and calibrate the suite.

Imagine it's the week after launch and users say answers got worse, but nobody can say whether retrieval or generation broke. With separate retrieval metrics you check recall first: if the right chunk is still being found, the problem is in generation, and if it isn't, no prompt change will save you.

## Deep dives

### Similarity search versus semantic search

These two terms get mixed up constantly, and the distinction is simple.

**Similarity search is the engine, the "how".** It's the mathematical mechanism, such as k-Nearest Neighbors, or k-NN, and Hierarchical Navigable Small World graphs, or HNSW, which is a fast approximate method. It finds vectors close to each other in high-dimensional space. It's "dumb": it only knows numbers.

**Semantic search is the job, the "why".** It's the goal of finding documents that are meaningfully related to the query.

The connection: you use a similarity search engine on semantic embeddings to perform a semantic search.

### How re-ranking works

Re-ranking is a two-stage filter that balances speed and accuracy.

Stage one is retrieval, optimized for recall. The goal is fast and broad. Vector search pulls the top 50 candidates. The problem is that the vector store is fast but not perfectly precise.

Stage two is re-ranking, optimized for precision. The goal is slow and accurate. A **cross-encoder** takes each query and chunk pair and outputs a relevance score. You sort by the new score and take the top 5.

Why is the cross-encoder more precise? A normal embedding model is a bi-encoder: it embeds the query and each chunk separately, and compares them afterwards, so the query never "sees" the chunk. A cross-encoder reads the query and the chunk together in one pass, so it can notice that "AX-992" in the query matches a specific line in the chunk. That joint reading is why it's accurate, and also why it's too slow to run over the whole corpus. You only run it over the shortlist.

### Chunking strategies in depth

**Recursive chunking** is the smart default. It splits hierarchically: first by paragraph, then by line, then by space, only going finer when a piece is still too big.

**Content-aware chunking** splits based on the file's own structure: Markdown headers like `##`, classes and functions in code, and tables in PDFs.

**Semantic chunking** splits on topic changes. It calculates the cosine distance between consecutive sentences, and if the meaning jumps past a threshold, it starts a new chunk.

**Parent document retrieval**, also called small-to-big, is covered in its own section below.

*Pause here: what's the failure mode of naive fixed-size chunking?*

It cuts wherever the character count runs out, which is often mid-sentence, mid-table or mid-procedure. A chunk can end up with a question but not its answer, or step 3 without steps 1 and 2. Each fragment then embeds poorly, because it isn't about one complete thing.

### Cross-encoder input format

Unlike a bi-encoder, which embeds single texts, a cross-encoder acts as a judge for a **pair** of texts. The input is a list of pairs, each a query and a chunk. The output is a relevance score per pair, not a vector.

This Python snippet builds the list of pairs and asks the model to score them.

```python
# The model needs a list of pairs to judge interaction
input_pairs = [
    (query, chunk_1),  # Pair 1
    (query, chunk_2),  # Pair 2
    (query, chunk_3)   # Pair 3
]

# Model processes pairs and returns scores
scores = cross_encoder_model.predict(input_pairs)
# Output: [0.45, 0.12, 0.98] -> Chunk 3 is the winner
```

Each tuple pairs the same query with a different chunk. The `predict` call returns one score per pair, in the same order, so in the example chunk 3 scores highest and wins. One detail: depending on the model, these scores may be raw logits rather than values between 0 and 1. Only their order matters for ranking, so don't compare them across different models or treat them as probabilities unless you apply a sigmoid.

### Parent document retrieval: small-to-big

This strategy combines the precision of small chunks with the context of large ones. Small chunks embed precisely because each is about one thing. Large chunks give the model enough surrounding context to answer well. You search with the small ones and answer with the big ones.

The build workflow has four steps. First, create parent chunks by splitting the document into large logical sections, for example by H2 headers, and store them in a key-value document store. Second, create child chunks by splitting each parent into small pieces, for example 200 characters each. Third, glue them with metadata: each child gets a pointer to its parent, like `{"parent_id": "parent_chunk_3"}`. Fourth, embed and store only the child chunks in the vector store.

The runtime flow also has four steps. The query hits the vector store. The match finds the small, specific `child_chunk`. A lookup uses the `parent_id` to fetch the full `parent_chunk` from the document store. And generation sends the parent chunk to the model for maximum context.

## Keyword search: TF-IDF and BM25

To master advanced RAG, you have to respect the old guard. Vector search, also called dense or semantic search, is the shiny new tool. But TF-IDF and BM25 are the bedrock of traditional search, also called **sparse search** or **keyword search**. In an advanced RAG pipeline we rarely use vector search alone anymore. We use **hybrid search**, vector plus BM25.

### TF-IDF: the grandfather of search

TF-IDF stands for **Term Frequency, Inverse Document Frequency**. It's a statistical formula that converts text into numbers, as vectors, based on how important each word is. It asks two simple questions.

The first is term frequency: how often does the word appear in this document? If "Apple" appears 10 times in document A and once in document B, document A is probably more relevant to a search for "Apple". More occurrences means a higher score.

The second is inverse document frequency: how rare is this word across all documents? This is the clever part. A word like "the" appears constantly in every document. If we only used term frequency, "the" would be the most important keyword in the world. Inverse document frequency penalizes common words. "The", "is" and "and" get a low score and are effectively ignored. "Quantum", "RAG" and "Tesla" get a high score and are focused on.

The simplified math multiplies the two together.

$$\text{Score} = \text{TF (Frequency in this doc)} \times \text{IDF (Rarity in all docs)}$$

In words: a word scores high in a document when it appears often there and rarely everywhere else. The result is that TF-IDF finds documents containing your search terms, with extra points when those terms are rare and specific.

### BM25: the smart TF-IDF

BM25, short for Best Matching 25, is the modern standard. It evolved from TF-IDF and fixes its two biggest flaws. If you use Elasticsearch, OpenSearch, Solr or Lucene, you're using BM25 by default.

**Fix one: term saturation, the spam fix.** In its basic form, TF-IDF grows linearly with the count. A document that says "Galaxy" once gets X points, and one that says it 1,000 times gets 1,000 times X. That lets keyword stuffing dominate the results. BM25 puts the count on a saturation curve. Mentioning "Galaxy" once is good. Three times is better. But each extra mention adds less and less, and the score approaches a ceiling, so a hundred mentions scores only modestly more than three. The plateau stops spam from winning. A tuning parameter usually called k1, commonly somewhere around 1.2 to 2, controls how fast it saturates.

**Fix two: document length normalization, the "short is sweet" fix.** Long documents, like a 500-page book, naturally contain more words, so they score higher just by being long. BM25 compares each document's length to the average document length in your collection. If a short tweet mentions "Python Code" twice, it's likely very relevant. If a long textbook mentions it twice, it's likely a footnote. So BM25 boosts the shorter document. A parameter usually called b, commonly 0.75, controls how strongly length is normalized.

### Why RAG needs keyword search: hybrid

You might ask: vectors understand meaning, so why go back to counting words?

Because **vectors have a blind spot: exact matches.** Back to the helpdesk. The user types "Error code AX-992". Vector search might return documents about system failures, bugs or crashes, because those are semantically similar, and totally miss the document with "AX-992", because the code has no semantic meaning in English. BM25 looks for the exact string "AX-992" and finds the right manual page immediately.

The hybrid architecture works in four steps. First, the user asks a question. Second, two searches run in parallel: path A sends the query to the vector store, the dense retriever, and gets the top 10 conceptual matches, while path B sends it to the BM25 index, the sparse retriever, and gets the top 10 keyword matches. Third, the two lists are merged with **Reciprocal Rank Fusion**, or RRF. A document that appears in both lists rockets to the top, as the highest-confidence result, while one that appears in only one list stays lower. Fourth, you get the best of both worlds: semantic understanding and keyword precision.

Under the hood, RRF gives each document a score of one divided by a constant plus its rank, summed over every list it appears in. The constant is commonly 60. Because it uses ranks rather than raw scores, it doesn't matter that BM25 scores and cosine similarities live on completely different scales.

## Practice rep (60 min, pass/fail), Session 33 [INTERVIEW-CRITICAL]

**Defend your RAG design against 6 adversarial questions, written, 8 minutes each.** Answer as if to a skeptical staff engineer.

1. "Your retrieval quality is bad. How do you *know* whether it's retrieval or generation?" Use the funnel and recall@k per stage, from [AI system design stories](../system-design/designs/ai_system_design_stories.md).
2. "Why HyDE, multi-query, or contextual compression? What does each buy, and what does each cost?"
3. "A doc was deleted for compliance but still gets cited. Which component failed?"
4. "You upgraded the embedding model. Walk the migration without downtime or mixed-space corruption."
5. "Chunking strategy: defend yours, and show the failure mode of naive fixed-size chunking."
6. "At 10 million docs, what's your index and its memory footprint?" Give numbers.

**Pass:** all 6 answered; number 1 gives a measurable per-stage diagnosis, not "improve the prompt"; number 4 is a blue-green versioned reindex, never in place; number 6 has an actual gigabyte figure with the arithmetic.

**Fail:** any answer that resolves a retrieval problem by tweaking the generation prompt, or an embedding migration done in place.

## Resources

- [Video](https://www.youtube.com/watch?v=swvzKSOEluc)
- [RAG architectures](https://humanloop.com/blog/rag-architectures)

## Related

- [Evals](quality/evals.md)
- [Hallucination and grounding](quality/hallucination_grounding.md)
- [LLM and agent security](llm_agent_security.md): corpus poisoning and retrieval authorization.
- [Embeddings](building/embeddings.md)
