# Retrieval-augmented generation

## The short version

A language model only knows what was in its training data, which stops at some date and never included your company's private documents. Retrieval-augmented generation, usually called RAG, is the pattern of looking up the few passages from your own documents that matter for a question, pasting them into the prompt, and asking the model to answer from them instead of from memory.

People bother with it for four plain reasons. The model's memory goes stale, and updating a database is far cheaper than retraining a model. The model has never seen your private runbooks, contracts or tickets. A model with nothing to read will happily invent a plausible answer, and handing it the source text cuts that down sharply. And when the answer comes from a passage, you can show the user which passage, which is how people learn to trust it.

The surprising part is where the difficulty lives. Generation is the easy half. Retrieval is the hard half, because if the right passage never reaches the prompt, no model, however strong, can answer correctly. Most RAG bugs are search bugs wearing a language model costume.

## The problem it solves, and where you meet it

Picture an internal support assistant on your agent platform. It answers questions from engineers using the platform's runbooks and design docs, which you have chunked and stored in PostgreSQL with the pgvector extension. An engineer asks what the retry limit is for the activity that pushes images in the deploy workflow. The assistant answers, confidently, three retries. The real configuration says five, and a runbook says so plainly.

The wrong instinct is to blame the model. You try a bigger model, then you add a stern line to the system prompt telling it to answer only from the provided context. The answer stays wrong, because the model is doing exactly what you asked. It is answering from the context it was given, and the context was wrong.

So you open the trace and read the five chunks that were actually retrieved. Three are from a generic Temporal guide about retry policies in general, which mentions three as an example. One is an old version of the runbook from before the limit was raised. The chunk that holds the real number is missing entirely. When you find it in the table, you see why. The chunker cut the runbook every five hundred tokens without looking at structure, so the line that says maximum attempts five ended up in a chunk that had lost its heading. Nothing in that chunk mentions the deploy workflow or image pushing, so its embedding sits nowhere near the question. Meanwhile the exact activity name the engineer typed would have matched that runbook instantly in a keyword search, but the pipeline only did vector search.

The fix has four parts. Chunk along headings, and prefix every chunk with its heading path, so the chunk carries the words deploy workflow and image push even when the body does not. Run keyword search beside vector search and fuse the two lists. Mark superseded documents with version metadata and filter them out in the query. And build a small set of questions with known answering passages, so you can measure whether retrieval found the right chunk before you ever look at the generated answer.

You meet this pattern in support bots, internal documentation search, coding assistants that read a repository, legal and policy question answering, and every agent tool named something like search knowledge base. In your own platform, any agent with a retrieval tool is running a RAG pipeline inside its loop.

The judgment this buys you is the ability to tell two failures apart that look identical from outside. One is a retrieval failure, where the right passage never reached the prompt. The other is a generation failure, where the passage was there and the model ignored it, misread it or was distracted by something else. Both show up as a wrong answer. They have completely different fixes, and you can only tell them apart by looking at what was retrieved.

## How it works

A RAG system has two halves that run at different times. Indexing runs ahead of time, whenever documents change. Querying runs on every question. The steps below are in the order they depend on each other.

First, you load and parse documents. A PDF, a web page and a Markdown file all have to become clean text, ideally with structure kept: which text is a heading, which is a table, which is a code sample. Parsing is unglamorous and it decides a great deal. A table flattened into a stream of numbers with no column names is a table nobody can retrieve.

Second, you chunk. You split each document into passages, typically a few hundred tokens each. There are three reasons to split rather than store whole documents. An embedding squeezes a passage into one point in meaning space, and a whole document about ten topics becomes a blurry average of all ten. The prompt has a budget, so you want to send the relevant paragraph, not the whole manual. And citations are only useful when they point at something small enough to check.

Third, you attach metadata to every chunk: the source document, the heading path, the tenant it belongs to, who may read it, the document version and when it was last updated. Metadata is what lets you filter later, and filtering is where permissions and freshness are enforced.

Fourth, you embed. Each chunk goes through an embedding model, which returns a vector, a list of several hundred or a few thousand numbers placed so that passages with similar meaning land near each other. The embeddings and vector space doc in the foundations part covers what those numbers mean and why closeness tracks meaning.

Fifth, you store. In PostgreSQL that means a table with the text, the metadata columns, a vector column and usually a full-text search column, plus an approximate nearest neighbour index on the vector column so search does not have to compare against every row. How those indexes work, and how they fail, has its own doc, the vector search and indexes doc in this building part.

That is indexing. Querying starts when a question arrives.

Sixth, you may rewrite the question. A follow-up like what about staging means nothing on its own, so the pipeline turns it into a standalone question using the conversation. Rewriting techniques are covered in the advanced RAG doc in this building part.

Seventh, you embed the question with the same embedding model you used for the chunks. Using a different model, or even a different version of the same model, puts the question in a different coordinate system, and similarity becomes noise.

Eighth, you retrieve candidates. The vector search returns the chunks nearest the question vector. A keyword search runs beside it and returns chunks that share rare exact terms with the question, like an error code or an activity name. Both searches apply the metadata filters inside the query itself, so a user can never receive a chunk they are not allowed to see.

Ninth, you fuse the two candidate lists into one ranking. The usual method is reciprocal rank fusion, which ignores the raw scores and uses only each chunk's position in each list. The next section explains why.

Tenth, you rerank. A reranker is a model that reads the question and one candidate passage together and outputs a relevance score. You run it on the fused shortlist, perhaps thirty to a hundred chunks, and keep the top few.

Eleventh, you assemble the context. You take the top chunks that fit your token budget, remove near duplicates, put the strongest first, and label each with a short identifier the model can cite.

Twelfth, you generate. The prompt tells the model to answer only from the labelled passages, to cite the identifier for each claim, and to say it does not know when the passages do not contain the answer.

Thirteenth, you check. Code verifies that every cited identifier was actually in the context, and optionally that any quoted text appears in the cited passage. Answers that fail are retried or flagged.

There is one idea underneath steps seven through ten that explains the whole shape. An embedding model is what is called a bi-encoder: it encodes the question and each passage separately. That is why you can embed millions of passages in advance and compare a new question against all of them in milliseconds. The cost is that the question and the passage never meet inside the model, so the comparison is coarse. A reranker is a cross-encoder: the question and the passage go in together, and every word of one can attend to every word of the other, which is far more accurate. But it has to run once per pair at query time, so you can only afford it on a short list. RAG retrieval is a funnel: a cheap, wide first stage built for recall, then an expensive, narrow second stage built for precision.

## The picture to hold in your head

Think of a trial lawyer working with a paralegal and a large records archive.

The lawyer is the language model. She is articulate, quick and persuasive, and she will argue from whatever exhibits are on her desk. She has not read the archive. If you hand her the wrong folder, she will make a fluent, confident argument from the wrong folder.

The archive is your document store. Before any trial, someone has to file it. Parsing is getting the papers out of their boxes in readable order. Chunking is deciding how to split each file into folders. Split badly, and one folder holds the bottom half of a contract with no title page, so nobody can tell what it is about. Prefixing each chunk with its heading path is stapling a cover sheet to every folder that says which case and which section it belongs to. Metadata is the stamp on the folder: client name, confidentiality level, date, superseded or current.

The paralegal has two catalogues. One is a topic catalogue, where folders are shelved near other folders about similar subjects. That is vector search. It finds the folder about retry policies even when the request said attempt limits. The other is an exact-word index at the back of the archive, listing every place a specific name or code appears. That is keyword search. It finds the folder mentioning one particular activity name instantly, where the topic catalogue might shelve it among a hundred general retry folders. A good paralegal checks both catalogues and favours folders that show up high in both, which is fusion.

The paralegal pulls perhaps forty folders, too many for the lawyer's desk. So a senior paralegal reads each folder against the actual question and keeps the best five. That is reranking: slow, careful, only possible because the pile is already small.

The desk is the context window. It holds a limited number of folders, and the lawyer pays most attention to whatever is on top. Context assembly is choosing which five go on the desk and in what order. Each folder carries an exhibit number, and the lawyer must name the exhibit for every claim she makes. That is citation. And a good lawyer says the records do not cover this rather than improvising, which is abstention.

The analogy gets the division of labour right: the answer can only be as good as the folders on the desk, and the lawyer cannot fix a bad pull. It also gets the funnel right, where wide cheap search comes before narrow careful reading.

It breaks in one important place. A real paralegal understands the request. Vector search does not understand anything. It finds folders whose meaning coordinates are close to the request's coordinates, which usually tracks relevance but can be fooled by a folder that sounds similar and says the opposite, like a document describing what the retry limit used to be. Keep that gap in mind. The topic catalogue is a similarity machine, not a comprehension machine.

## The types, from simple to deep

### Naive RAG

This is the version in every tutorial. Split documents into fixed windows of a few hundred tokens with some overlap, embed them, store them, embed the question, take the five nearest chunks, paste them into the prompt.

In the paralegal picture, the archive is cut into folders with a paper guillotine every fixed number of pages, there is only the topic catalogue, and the first five folders it suggests go straight on the desk.

Pick it for a prototype or a demo, or when your documents are short, uniform and written in plain prose. It costs almost nothing to build. Its failures are predictable: chunks that lose their headings, exact identifiers that vector search misses, and no protection against near-duplicate or outdated chunks crowding out the right one.

### Structure-aware chunking

The next step up is chunking that respects the document. Recursive splitting tries to cut at the largest natural boundary first, sections, then paragraphs, then sentences, and only falls back to smaller boundaries when a piece is still too long. Heading-aware splitting keeps the heading path with every chunk. Semantic chunking embeds sentences and cuts where the meaning shifts. Parent and child retrieval, sometimes called small to big, indexes small chunks for precise matching but sends the larger parent section to the model, so the answer has surrounding context.

There is useful evidence here. Chroma published a study in July 2024 that measured chunking strategies at the level of individual tokens, checking how much of the truly relevant text each strategy retrieved and how much irrelevant text came along. They found differences of up to about nine points of recall between strategies. Plain recursive splitting at about two hundred tokens with no overlap was consistently strong across their metrics. Overlap generally hurt efficiency by retrieving the same tokens twice, though it helped recall in some settings. And one widely used default, eight hundred tokens with four hundred of overlap, scored at or near the bottom on most measures. Their dataset was small, about three hundred thousand tokens across five corpora, so treat this as evidence about direction rather than a law.

In the picture, this is filing the archive by its own tabs and dividers instead of the guillotine, with a cover sheet on every folder. Pick it as your default. It costs a little parsing work and sometimes an extra model call per document.

### Hybrid search

Hybrid search runs keyword search beside vector search and fuses the results. Keyword search is classically scored with a formula called BM twenty-five, which rewards a chunk for containing the query's words, rewards rare words much more than common ones, and dampens the reward for repeating a word many times. It is excellent at exact identifiers, error codes, product names, people's names and anything the embedding model never learned well. Vector search is excellent at paraphrase. Each covers the other's blind spot.

The fusion step is where people go wrong. You cannot simply add a keyword score to a vector similarity. Keyword scores have no fixed range and change with the corpus, while cosine similarity lives between minus one and one, so in a plain sum the keyword score tends to win by sheer magnitude. Reciprocal rank fusion sidesteps this. For each chunk, it adds one divided by a constant plus the chunk's rank, summed over every list the chunk appears in. The constant is usually sixty, a value from the original 2009 paper by Cormack, Clarke and Buettcher, chosen because results were not very sensitive to it. A chunk ranked second in one list and fifth in the other beats a chunk ranked first in only one list, because agreement between two independent searches is strong evidence.

In PostgreSQL you can build this yourself: one query against the vector index, one against a full-text index, and a fusion step in SQL or in Python. One honest caveat: PostgreSQL's built-in full-text ranking is not BM twenty-five and does not use corpus-wide word rarity the same way, though it fills the same role of catching exact terms. Extensions exist that add true BM twenty-five. In Redis, as of version eight point four, there is a single hybrid search command that runs a full-text search and a vector search together and fuses them, with reciprocal rank fusion as the default and a default constant of sixty, or a weighted linear blend if you prefer.

In the picture, this is the paralegal checking both the topic catalogue and the exact-word index. Pick it almost always. It costs a second index and a second query, which on PostgreSQL is cheap.

### Reranking

A reranker re-scores the fused shortlist with a cross-encoder or with a language model prompted to judge relevance. You typically retrieve somewhere between thirty and a hundred and fifty candidates, rerank, and keep the top five to twenty.

The gains are real and measurable. In Anthropic's contextual retrieval write-up from September 2024, adding a reranker on top of their improved hybrid search cut the rate of failing to retrieve the right chunk further, to about two thirds below their baseline overall. The contextual part of that work belongs to the advanced RAG doc in this building part, but the reranker's contribution is the lesson here: the second stage of the funnel is worth paying for.

In the picture, this is the senior paralegal reading the forty folders against the actual question. Pick it whenever answer quality matters more than about a hundred milliseconds of latency. It costs a model call per candidate, so the size of the shortlist is the main latency dial, and reranking a hundred candidates on a CPU is a common way to blow your latency budget.

### Filtering, permissions and freshness

Filtering is not an optional quality tweak; it is where security and correctness live. Every chunk carries a tenant identifier and an access list, and every query includes those as conditions in the same SQL statement as the vector search. Superseded versions are either deleted on re-index or carry a current flag that the query requires.

The subtle mechanism is that approximate vector indexes usually find nearest neighbours first and apply your conditions afterwards. If a tenant owns one percent of the rows and you ask for ten results, the index may find forty nearest neighbours, all from other tenants, and return almost nothing. The vector search and indexes doc explains why this happens and how iterative scans, partial indexes and exact search fix it.

In the picture, this is the confidentiality stamp and the date on each folder, and a rule that the paralegal may only pull from the client's own shelves. Pick it always. It costs index design work and some thought about small tenants.

### Grounded generation and citations

The final stage is making the model's answer traceable. Each passage gets a short identifier, the prompt requires a citation per claim, and code verifies that cited identifiers exist and that quoted spans actually appear in the cited passage. The prompt also gives the model explicit permission to say the passages do not answer the question. Without that permission, models fill gaps with plausible text.

Order matters too. A 2023 study by Liu and colleagues, Lost in the Middle, found that models used information at the start and end of a long context much better than information buried in the middle, giving a U-shaped curve of accuracy against position. Newer models have improved, but the practical lesson holds: send fewer, better passages and put the strongest first. The positions and context length doc in the foundations part covers why this happens, and the hallucination and grounding doc in the quality part covers abstention and citation checking in depth.

In the picture, this is the exhibit number on every folder and a judge who checks each one. Pick it always for anything user-facing. It costs a little prompt engineering and a verification pass.

### Beyond plain text

Real corpora contain tables, scanned pages, slides and diagrams. Tables usually need special parsing so each row keeps its column names, or a separate path that turns the table into structured rows you can query with SQL. Scanned or visually dense pages can be handled by embedding page images directly with a vision model, an approach the advanced RAG doc covers under late interaction. Questions that are really aggregations, like how many incidents hit the deploy workflow last month, are not retrieval problems at all; they are database queries, and the right move is a tool that runs SQL.

In the picture, this is admitting that some exhibits are photographs and spreadsheets, and the paralegal needs different handling for them. Pick these when your evaluation shows failures concentrated on such documents, and not before.

## What to do with this, and when to ignore it

Here is the default stack to reach for on a new corpus. Parse with structure. Chunk recursively along headings at a few hundred tokens, with the heading path prefixed to every chunk, and little or no overlap. Store text, metadata, a vector column and a full-text column in one PostgreSQL table. Retrieve with both vector and keyword search, with tenant, permission and version filters inside the query. Fuse with reciprocal rank fusion. Rerank about fifty candidates down to about five. Label passages, require citations, allow abstention, verify citations in code.

Before you tune anything, build a golden set: fifty or so real questions, each tagged with the chunk or chunks that answer it. Measure retrieval on its own, using recall at k, which is the fraction of questions whose answering chunk appears in the top k results. Then measure answer quality separately. If recall at ten is poor, no prompt change will help. If recall is good and answers are wrong, the problem is assembly or generation. The evals and benchmarks doc in the quality part covers building such sets.

The main trade-offs are chunk size, which trades precision against context, shortlist size before reranking, which trades recall against latency, and how many passages go to the model, which trades coverage against distraction and cost.

Now the qualifiers, where RAG is the wrong tool and chasing it wastes effort.

If the whole knowledge base is small, skip retrieval. Anthropic's guidance in late 2024 was that a knowledge base under about two hundred thousand tokens can simply go in the prompt, with prompt caching to make repeated calls cheap. The cost and latency doc in the inference part covers caching. A few dozen runbooks may fit entirely.

If the question needs an aggregate over many records, use SQL, not similarity search. Retrieval returns a handful of passages; it cannot count thousands.

If you want the model to change how it writes or behaves rather than what facts it knows, that is a fine-tuning or prompting question, covered in the fine-tuning and LoRA doc in the training part.

If the data changes every few seconds, like a deploy's live status, do not index it. Give the agent a tool that calls the live API.

And if you are evaluating only final answers, you are flying blind. The single most common waste of time in RAG work is tuning prompts to fix what is actually a retrieval failure.

## Scenarios where this pays off

### A citation shows another customer's document

The symptom is a support ticket: a user from one tenant sees a cited snippet that clearly belongs to another tenant. The mechanism is usually one of two things. Either the tenant filter was applied in application code after retrieval, and a code path skipped it, or a semantic cache in Redis was keyed only on the question's embedding, so a similar question from a different tenant got a cached answer. The fix is to put the tenant and permission conditions inside the SQL statement that does the vector search, consider PostgreSQL row-level security as a second wall, and include the tenant and permission set in every cache key.

### Small tenants get thin answers

The symptom is that answers for your smallest customers are noticeably worse, and traces show only one or two passages retrieved when you asked for ten. The mechanism is the approximate index finding nearest neighbours across all tenants and then discarding the ones that fail the tenant filter. The fix is iterative index scans, a partial index or partitioning for large tenants, or plain exact search when the filtered set is small, all covered in the vector search and indexes doc.

### The bot keeps citing a deprecated runbook

The symptom is answers that were correct last quarter. The mechanism is a re-indexing job that inserts new chunks but never deletes the chunks of the old version, so two versions compete and the older one sometimes wins on similarity. The fix is document-level upserts: store a content hash and document identifier on every chunk, delete all chunks for a document before inserting its new chunks in the same transaction, and filter on a current-version flag.

### The right passage was retrieved but the answer is still wrong

The symptom is a trace where the correct chunk sits at position seven of ten, and the answer follows the chunk at position one, which is a similar-sounding but wrong document. This is a generation-side failure, the other half of the judgment this doc is about. The mechanism is distraction plus the model's weaker use of the middle of the context. The fix is a reranker so the right chunk rises to the top, fewer passages sent, and a prompt that asks the model to quote the supporting sentence before answering.

### Latency doubles after adding a reranker

The symptom is the ninety-fifth percentile latency jumping from about seven hundred milliseconds to over a second and a half. The mechanism is that the reranker runs once per candidate, and someone set the candidate count to a hundred and fifty. The fix is to measure recall at different shortlist sizes on your golden set, usually discovering that thirty or fifty candidates keep nearly all the recall, run the keyword and vector searches in parallel, and cache question embeddings in Redis so repeated questions skip the embedding call.

## Questions to answer out loud

Why can you not fix a retrieval failure by improving the prompt?

Pause and answer.

Because the prompt only controls how the model uses the passages it receives. If the answering passage was never retrieved, the model has no source for the correct fact, so instructions to stay grounded just make it ground itself in the wrong passages. You diagnose this by checking whether the answering chunk appears in the retrieved set, which is recall at k on a golden set.

Why is reranking done only on a shortlist and not on the whole corpus?

Pause and answer.

Because a reranker is a cross-encoder that must read the question and each passage together, so it runs once per pair at query time and nothing can be precomputed. An embedding model encodes passages separately ahead of time, so comparing against millions is cheap. The funnel uses the cheap bi-encoder for recall over everything, then the expensive cross-encoder for precision over a few dozen.

Why does reciprocal rank fusion use ranks instead of adding the scores?

Pause and answer.

Because keyword scores and vector similarities live on different, shifting scales: keyword scores are unbounded and corpus dependent, while cosine similarity sits between minus one and one. Adding them lets the larger scale dominate. Using one over a constant plus the rank makes each list contribute on the same footing, and rewards chunks that both searches rank highly.

What does prefixing a chunk with its heading path actually change?

Pause and answer.

It changes the text that gets embedded and keyword indexed. A chunk whose body says only maximum attempts five now also contains the words deploy workflow and image push, so its vector moves closer to questions about that workflow and its keyword entry matches those terms. The model also sees the heading when it reads the passage, which helps it interpret the content.

Why must filters run inside the same query as the vector search?

Pause and answer.

Two reasons. Correctness: if filtering happens afterwards in application code, any path that forgets it leaks data, and caches can bypass it. Completeness: if the filter runs after a fixed-size nearest neighbour search, most candidates can be discarded, leaving too few results, so the database has to know about the filter while it searches.

## The practice problem

Use your own notes as the corpus: the Markdown files in this learning repository work well. Run PostgreSQL with pgvector locally in Docker. Chunk the files along headings, with the heading path prefixed to each chunk, at roughly two hundred to four hundred tokens. Embed the chunks with any embedding model you already have access to, and add a full-text search column on the same table.

Write thirty questions. For each, record by hand the chunk identifier that answers it. Make at least ten of them depend on an exact term, like a tool name, a setting name or an acronym, and at least ten of them paraphrase the text rather than reusing its words.

Before running anything, write down three predictions: recall at ten for vector search alone, recall at ten for keyword search alone, and recall at ten for both fused with reciprocal rank fusion using a constant of sixty. Also predict which of the three wins, and on which group of questions vector search alone does worst.

Then run all three configurations over all thirty questions and record, for each question, whether the answering chunk appeared in the top ten.

You pass if you have measured recall at ten for all three configurations on all thirty questions, your predicted winner is the measured winner, and your prediction for the fused configuration is within ten percentage points of the measured value. You fail if any of those is not true. If you fail, write one paragraph naming the mechanism that made your prediction wrong, for example that your exact-term questions were fewer than you thought or that your embedding model handles acronyms better than expected. Expect this to take about forty-five minutes once the database is running.

## The thirty-second version

RAG means retrieving the passages relevant to a question and putting them in the prompt so the model answers from them rather than from memory. Retrieval is the hard half, because a passage that never reaches the prompt cannot be used by any model. Chunking along document structure, with headings attached, decides whether a passage can be found at all. Hybrid search pairs keyword search for exact terms with vector search for paraphrase, fused by rank because their scores live on different scales. A reranker reads question and passage together, which is accurate but costly, so it only runs on a shortlist. Measure retrieval separately with recall at k, because a wrong answer can come from retrieval or from generation, and only the trace tells you which.

## Sources, for reading, not listening

- Anthropic, Introducing Contextual Retrieval, September 2024: https://www.anthropic.com/engineering/contextual-retrieval
- Chroma Research, Evaluating Chunking Strategies for Retrieval, July 2024: https://www.trychroma.com/research/evaluating-chunking
- Redis blog, Reciprocal rank fusion: https://redis.io/blog/reciprocal-rank-fusion/
- Redis docs, FT.HYBRID command: https://redis.io/docs/latest/commands/ft.hybrid/
- Liu et al., Lost in the Middle: How Language Models Use Long Contexts: https://arxiv.org/abs/2307.03172v3
- pgvector documentation, filtering and operators: https://access.crunchydata.com/documentation/pgvector/0.8.3/pdf/pgvector.pdf

Connected docs in this section: 01-foundations/04_embeddings_and_vector_space.md, 01-foundations/06_positions_and_context_length.md, 06-building/04_vector_search_and_indexes.md, 06-building/05_advanced_rag_agentic_and_graph.md, 08-quality/01_evals_and_benchmarks.md, 08-quality/03_hallucination_and_grounding.md, 04-inference/06_cost_latency_and_routing.md, 02-training/04_fine_tuning_and_lora.md
