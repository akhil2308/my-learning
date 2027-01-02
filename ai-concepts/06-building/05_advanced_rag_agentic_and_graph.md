# Advanced retrieval: query rewriting, agentic RAG and graph RAG

## The short version

Basic retrieval augmented generation, or RAG, takes the user's question, finds a few similar passages and hands them to a model to answer. It works surprisingly often and then fails in predictable ways.

The advanced methods each repair one particular failure. Some improve the question before searching. Some improve what each stored passage says about itself. Some compare question and passage more finely. Some let the model search repeatedly, like a person would. And some build a map of the whole collection so that broad questions can be answered.

None of them is an upgrade you apply everywhere. Each costs money or time, so the skill is to name the failure first and then pick the one method that addresses it.

## The problem it solves, and where you meet it

Your support assistant answers most questions well. Then a user asks, "why did it stop working after the update?"

The search returns passages about updates in general and misses the one that matters. The wrong instinct is to increase the number of passages from five to fifty. Now the model has more noise, answers cost more and the right passage is still absent.

Look at the question. "It" is whatever the user was discussing three messages ago. The search engine never saw that conversation. The fix is to rewrite the question into a complete one before searching: why does the export job fail after the version change.

A week later another user asks, "which of our services depend on a library that has a known security problem?" No single passage contains the answer. It needs one search for the problem, which names a library, and then another for the services using that library. A single retrieval cannot do this, because the second query is not known until the first has returned. Here the fix is to let the model search in steps.

And then a manager asks, "what are the main complaints across all of last quarter's tickets?" Similarity search returns the handful of tickets that resemble the word "complaints." That is not a summary of thousands. This needs a different structure altogether.

Three questions, three different failures, three different fixes. This shows up wherever people ask real questions of company documents, code or tickets.

The judgment this buys you is to tell apart a search that looked for the wrong thing from a search that could never have found the answer in one go, although both end with a confident and incomplete reply.

## How it works

Every method here changes one of four places in the pipeline. It helps to see them in order.

First is the query. What you search with need not be what the user typed.

Second is the stored text. What you index need not be the bare passage.

Third is the matching. How you score a passage against a query can be finer than comparing two single vectors.

Fourth is the control flow. Retrieval can happen once, or a model can decide when to search, what for and whether it has enough.

Before adding anything, find where your failures are. Take thirty questions that went wrong. For each, check whether the needed passage exists at all, whether it was retrieved among the top candidates, whether it survived into the prompt and whether the model used it. Four different answers point to four different repairs. If the passage was retrieved and ignored, no retrieval method will help.

Then change one thing and measure again. Retrieval is measured separately from answer quality: did the right passage appear in the top results.

## The picture to hold in your head

Think of asking a research librarian.

A poor one takes your words literally, fetches the five books with those words on the spine and hands them over.

A good one first asks what you mean, which is query rewriting. She knows each book's context, that this chapter about limits is from the manual for one particular product, which is contextual indexing. She checks pages line by line against your question rather than judging by the summary, which is late interaction and reranking. For a hard question she reads something, realises she needs another shelf and goes back, which is agentic retrieval. And for "what does this whole collection say about water," she relies on an overview she prepared earlier by grouping related books and summarising each group, which is graph RAG.

What the picture gets right is that each skill answers a different kind of difficulty. Where it breaks is that a librarian knows when she is unsure. A model in a search loop may stop early with confidence, or keep searching without getting anywhere, so you must set limits from outside.

## The types, from simple to deep

### Query rewriting and expansion

Before searching, have a small model turn the message into a standalone question, using the conversation to replace words such as "it" and "that one." You can also ask for a few different phrasings, search with each and merge the results, or split a compound question into parts.

Choose this for chat interfaces and vague wording. It costs one extra model call before retrieval, which adds latency. The risk is that the rewrite changes the meaning, for example by dropping an error code. Keep the original query in the search too.

### Hypothetical answers, HyDE

HyDE stands for hypothetical document embeddings. A question and its answer often look quite different as text. So ask a model to write a plausible answer, embed that invented passage and search with it. The invented details may be wrong, but its shape and vocabulary resemble real answers, so it lands near them.

Choose it when short questions fail to match long technical passages and you have no labelled data to train a better retriever. It costs a generation before every search. It can mislead badly when the model knows nothing about your domain and invents the wrong topic. Never show the invented text to the user.

### Contextual retrieval

A chunk that says "the limit was raised to five hundred" is useless if nobody knows which limit or which product. Contextual retrieval fixes this at indexing time. A model reads the whole document and writes a short description of where each chunk sits, which is attached to the chunk before embedding it and before adding it to the keyword index.

Anthropic reported, on their own test sets, that failures to retrieve the right chunk among the top twenty fell by about thirty-five percent with contextual embeddings, by about forty-nine percent when the keyword index was contextual too, and by about sixty-seven percent with reranking added. Treat those as evidence that it can help, not as what you will get.

Choose it when chunks lose their meaning out of context. The cost is a model call per chunk at indexing time, made much cheaper by caching the document in the prompt, and redoing it when documents change. A cheaper cousin is simply adding the document title and section headings to each chunk. Try that first.

### Late interaction, ColBERT

An ordinary embedding squeezes a whole passage into one vector, so fine detail is averaged away. A cross encoder reads question and passage together and is accurate, but must run at query time on every candidate.

Late interaction sits between them. ColBERT encodes each word piece of the passage into its own vector, ahead of time. At query time, each word piece of the question finds its best matching piece in the passage, and those best scores are added up.

Choose it when exact details inside long passages matter and single vectors blur them. The cost is storage, since a passage now has many vectors, and an engine that supports this kind of scoring.

A more common choice is to retrieve a broad candidate set cheaply and rerank the top of it with a cross encoder.

### Agentic retrieval

Here retrieval becomes a tool, and the model runs a loop. It decides what to search for, reads the results, judges whether they are enough and either answers or searches again. It may have several tools: document search, a database query, a code search.

Choose it when questions need several steps, where later searches depend on earlier results. The costs are real. Each step is another model call, so latency and spend multiply and vary from one question to the next. Failures are harder to reproduce. Set a maximum number of steps and a token budget, trace every search and decide what the assistant says when it runs out.

A cheaper half step is to add one check after retrieval: are these passages relevant enough? If not, rewrite and try once more, or say that nothing was found.

### Graph RAG

Graph RAG, in the form described by researchers at Microsoft, is aimed at questions about a whole collection, such as "what are the main themes?" A model first reads the documents and extracts entities and the relationships between them, forming a graph. The graph is split into clusters of closely connected entities, and a summary is written for each cluster. At question time, each summary produces a partial answer, and the partial answers are combined.

The authors reported that on broad questions over collections of about a million tokens, it gave more comprehensive and more varied answers than ordinary RAG.

Choose it when users really do ask broad questions, or when relationships between things are the point. The costs are a heavy indexing stage with many model calls, extraction errors that become permanent facts in the graph and the work of updating it when documents change. It is not a better way to look up a single fact.

The word graph is also used for something simpler: querying a knowledge graph you already have. If your dependencies are already in a database, query the database. Do not pay a model to rediscover them from prose.

### Long context instead of retrieval

Models now accept very long inputs, so why retrieve at all? For a small knowledge base, you often should not. Anthropic's guidance in the same contextual retrieval article was that under about two hundred thousand tokens, roughly five hundred pages, you can put the whole thing in the prompt, and prompt caching makes repeated use much cheaper.

Choose long context for a small and stable body of text, or for one document that must be read as a whole. Choose retrieval when the collection is large, changes often, has per user permissions or when cost per question matters. Long inputs do not guarantee attention to every part; the context length doc in this section explains that.

The two combine well: retrieve generously, then let a long context model read whole documents rather than fragments.

## What to do with this, and when to ignore it

The order I would try things in is this.

First, fix the basics. Sensible chunking, headings kept with their text, keyword and vector search together and a reranker. Most disappointing systems are weak here, and no clever method compensates.

Second, rewrite conversational queries. It is cheap and addresses a very common failure.

Third, add context to chunks if your failures are passages that cannot be understood alone.

Fourth, allow a second search, or a bounded loop, for questions that need steps.

Last, consider graph RAG, and only with a real list of broad questions that users ask.

At every step keep a fixed set of test questions with known good passages, and record retrieval success, answer quality, latency and cost. A method that improves one while tripling another may not be worth it.

Do not forget permissions. Every extra path to data, whether a second index, a summary or a graph, must respect who may see what. A cluster summary built from many documents can leak a restricted fact to someone who could never open the source. That is a strong reason to be careful with precomputed summaries in a multi tenant system.

The qualifier: if your test questions are answered well by simple retrieval, stop. If your users ask single fact questions of tidy documents, almost everything on this page is effort spent for nothing.

## Scenarios where this pays off

### Follow up questions fail

The symptom is that the first question in a chat works and the second returns nonsense. The mechanism is that the search receives only the latest message, full of references. The fix is to rewrite it into a standalone question.

### Identical looking chunks from different products

The symptom is an answer that quotes the right kind of setting for the wrong product. The mechanism is that chunks do not say what they belong to. The fix is metadata filtering where you can, plus titles or generated context on each chunk.

### Questions that need two hops

The symptom is a partial answer: the assistant names the vulnerable library but not the services. The mechanism is that one retrieval cannot form the second query. The fix is a bounded search loop, or a direct database query if the relationship is already stored.

### An agent that keeps searching

The symptom is slow, expensive replies and traces showing the same search repeated with small changes. The mechanism is a loop with no good stopping rule, often because the answer is not in the data. The fix is a step limit, detection of repeated queries and a clear "not found" reply.

### A request to summarise everything

The symptom is a summary based on a handful of documents presented as if it covered all. The mechanism is that similarity search returns a few items, not the collection. The fix is a batch job that processes every item and combines results, or a graph or cluster summary approach if the question recurs.

## Questions to answer out loud

How do you find which advanced method you need?

Pause and answer.

Take failed questions and locate the break: missing from the data, not retrieved, retrieved but cut before the prompt, or present and ignored. Each points to a different repair, and only the middle two are retrieval problems.

Why can a hypothetical answer search better than the question?

Pause and answer.

It resembles the target passages in wording and shape, so its embedding lands nearer to them, even if its details are wrong. It fails when the model guesses the wrong subject.

What does late interaction keep that a single vector loses?

Pause and answer.

A vector for each word piece, so a particular term in the query can match a particular term in the passage and not be averaged away. The price is much more storage.

When is an agent loop justified?

Pause and answer.

When later searches depend on earlier results, or the model must judge whether it has enough. It needs a step limit, a budget and tracing, because latency and cost become variable.

What is the permission risk of graph summaries?

Pause and answer.

A summary merges facts from many documents, including ones a given user cannot open. Unless the graph is built per permission group or filtered at source level, the summary can reveal them.

## The practice problem

Take under an hour with any small document set of your own.

Write fifteen questions with the passage that answers each. Include at least five follow up questions that use words like "it," and three that need two steps.

Before running anything, write down how many you expect plain retrieval to get right in its top five.

Measure that. Then add one method only, query rewriting, and measure again on the same questions.

You pass if the prediction was written first, both runs are recorded question by question and you can say for each remaining failure where the chain broke. You fail if you changed two things at once, or judged success by reading answers without checking which passages were retrieved.

## The thirty-second version

Basic retrieval fails in different ways, and each advanced method repairs one of them. Rewriting fixes vague or conversational queries. Hypothetical answers and contextual chunks close the gap between how questions and passages are worded. Late interaction and reranking recover fine detail. A bounded agent loop handles questions needing several steps. Graph summaries serve broad questions about a whole collection, at high indexing cost. Measure retrieval separately, change one thing at a time and stop when it is good enough.

## Sources, for reading, not listening

- Anthropic, Introducing Contextual Retrieval: https://www.anthropic.com/news/contextual-retrieval
- Gao and others, Precise Zero-Shot Dense Retrieval without Relevance Labels, HyDE: https://arxiv.org/abs/2212.10496
- Khattab and Zaharia, ColBERT: https://arxiv.org/abs/2004.12832
- Edge and others, From Local to Global, a Graph RAG approach: https://arxiv.org/abs/2404.16130

Connected docs in this section: 06-building/03_retrieval_augmented_generation.md, 06-building/04_vector_search_and_indexes.md, 01-foundations/06_positions_and_context_length.md, 07-agents/01_what_an_agent_is.md, 08-quality/01_evals_and_benchmarks.md
