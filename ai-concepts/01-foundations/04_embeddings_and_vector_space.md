# Embeddings and vector space

## The short version

An embedding is a list of numbers that stands for the meaning of a piece of text. A model called an embedding model reads a sentence, a paragraph or a whole document and outputs a fixed-length list, often several hundred to a few thousand numbers long. The useful property is that texts with similar meanings get lists that are close to each other, and texts with unrelated meanings get lists that are far apart.

That turns meaning into geometry. Once every document in your knowledge base has its list of numbers, finding documents related to a question is no longer about matching words. You turn the question into its own list of numbers and look for the documents whose lists are nearest. A question about getting your money back can find a document titled refund policy even though they share no words.

This is the engine under semantic search, retrieval-augmented generation, agent memory, deduplication, clustering and recommendation. It is also how a language model represents every token internally. The important thing to hold is that the numbers only mean something relative to each other, and only inside the space one particular model created.

## The problem it solves, and where you meet it

Picture a retrieval-augmented generation pipeline, or RAG pipeline, on your agent platform. A customer's support agent answers questions from about two hundred thousand help-centre chunks stored in PostgreSQL with the pgvector extension. It has worked well for months. Then the customer's team reports that answers about anything added in the last three weeks are poor. The agent cites irrelevant pages or says it cannot find the information, even for questions that match a new article almost word for word.

You look at the retrieval spans in your traces. The search returns five chunks every time, with cosine similarity scores that look unremarkable, mostly between about a third and a half. Nothing is erroring.

The wrong instinct is to start tuning retrieval. Someone suggests smaller chunks, a reranker, a hybrid keyword search, or raising the number of results from five to twenty. Each of these might move the needle slightly, and each would hide the real problem.

When you check the ingestion worker's config history, you find the cause. Three weeks ago, a teammate switched the ingestion service to a newer, cheaper embedding model to cut costs. That model happens to output the same number of dimensions as the old one, so the database accepted the new vectors without complaint. But the query path still used the old model. Old documents and queries were coordinates in one model's space. New documents were coordinates in a completely different model's space. Comparing them is like comparing a latitude in one coordinate system with a number from a different map projection. The similarity scores were real arithmetic on meaningless pairs.

The fix is about bookkeeping, not tuning. Store the embedding model's name and version alongside every vector. Refuse writes and queries that do not match the index's model. When you change models, re-embed the entire corpus into a new index, evaluate it on a set of real questions, and then switch queries and documents over together. You also add a retrieval evaluation job that runs nightly, so a silent quality drop shows up as a number on a dashboard.

You meet embeddings in every RAG pipeline, every semantic cache, every agent memory store, every deduplication job and every recommendation feature. You also meet them inside every language model, where each token becomes an embedding before anything else happens. The judgment this doc buys is telling apart two situations that look identical in a trace: the documents are genuinely not similar to the query, and the vectors were never comparable in the first place. A second pair is similar versus relevant. Embeddings measure how alike two texts are, which is not always the same as whether one answers the other.

## How it works

Start with what a vector is. A vector is just an ordered list of numbers. A list of two numbers is a point on a flat map: how far east, how far north. A list of three is a point in a room. An embedding is the same idea with, say, seven hundred and sixty-eight or three thousand and seventy-two numbers, a point in a space with that many directions. You cannot picture that many directions, but the arithmetic is identical to the flat map. Each number is called a dimension.

Next, how do you measure whether two points are close? There are three common ways, and they are closely related.

The first is Euclidean distance, the straight-line distance between the two points, which is what a ruler measures on a map. The second is the dot product: multiply the two lists position by position and add up the results. The dot product is large when both vectors point the same way and are long. The third is cosine similarity, which is the dot product divided by the lengths of both vectors. That division removes length from the picture, so cosine similarity only measures the angle between the two vectors. It runs from one, meaning they point the same way, through zero, meaning they are unrelated at right angles, to minus one, meaning opposite directions.

Here is the connection that clears up most confusion. If every vector is first scaled to a length of exactly one, which is called normalising, then cosine similarity and the dot product become the same number, and Euclidean distance becomes a simple function of them, so all three rank neighbours in the same order. Many embedding models output normalised vectors for this reason, and vector databases let you pick any of the three. If your vectors are normalised, pick whichever the index computes fastest. If they are not, the choice changes results, and you should use what the model's documentation recommends.

Now, where do the numbers come from? The simplest example, and the one that made the idea famous, is word-to-vec, from Tomas Mikolov and colleagues at Google in 2013. The training task was simple: given a word, predict the words that tend to appear near it, or the reverse. Each word starts with a random vector, and training nudges the vectors so that words appearing in similar contexts end up with similar vectors. The idea behind it is old and has a slogan: you shall know a word by the company it keeps. Nobody told the model that cat and dog are both pets. They just keep similar company, words like fed, vet and sleeping, so their vectors drift together.

The famous side effect was that directions in the space carried meaning. Take the vector for king, subtract the vector for man, add the vector for woman, and the nearest word vector is often queen. A consistent direction seemed to encode something like gender, another something like tense, another the relation between a country and its capital. These analogies work less cleanly than the demos suggest, but the core lesson held: training for prediction arranges meaning into geometry.

Word vectors have a flaw. The word bank gets one vector, whether it is a riverbank or a bank that holds money. Modern embeddings fix this by using a transformer, the architecture described in 01-foundations/05_transformers_and_attention.md, which reads the whole passage and produces a vector for each token that depends on its context. To get one vector for a whole sentence or chunk, the model pools those token vectors, commonly by averaging them, or by taking the vector at one special position, often the first or the last token.

A transformer trained only to predict the next word does not automatically produce good sentence vectors, though. Its internal space is organised for predicting tokens, not for putting paraphrases close together. So embedding models get a second kind of training called contrastive learning. You gather huge numbers of pairs that should match, such as a question and the passage that answers it, a title and its article, or two paraphrases. For each pair, you embed both sides. The loss rewards the model when the matching pair is closer than the pair's side is to every other item in the same batch, which serve as free negative examples. Each training step therefore pulls true pairs together and pushes everything else apart. Sentence-BERT, from Nils Reimers and Iryna Gurevych in 2019, made this practical with a setup where both texts go through the same network, and most modern embedding models follow that pattern.

The best training sets also include hard negatives. These are items that look similar but are wrong, such as a passage about the refund policy for a different product. Without them, the model learns to separate refunds from recipes, which is easy, but not to separate two refund policies, which is what your users actually need.

Then comes use. You embed every document chunk once and store the vectors in an index. At query time, you embed the query with the same model, and ask the index for the nearest vectors. With a few thousand vectors, you can simply compare the query to every one. With millions, you need approximate search structures, which have their own doc, 06-building/04_vector_search_and_indexes.md.

Three consequences follow, and you will observe them. First, the space belongs to the model: vectors from two different models, or two versions of one model, are not comparable, even when they have the same number of dimensions. Second, absolute scores do not transfer: a cosine of zero point eight might mean near-identical for one model and merely same topic for another, so any threshold you set must be calibrated per model on your own data. Third, the embedding captures what the training pairs taught it to care about. If the model was trained on web questions and answers, it will be good at that relation and weaker on, say, matching an error code to the runbook that fixes it.

## The picture to hold in your head

Hold a huge city map where every piece of text has a home address. The embedding model is the city's surveyor. When a new text arrives, the surveyor reads it and assigns it an address. The rule the surveyor follows is that texts about the same thing should live in the same neighbourhood. Refund policies cluster on one street, password resets on another, and the streets about billing sit near each other in the same district.

Map the steps onto it. The list of numbers is the address, with one coordinate per dimension, except this city has hundreds or thousands of directions instead of just north and east. Cosine similarity is comparing the compass bearing from the city centre to each address, ignoring how far out it is. Normalising is moving every house onto the same circle around the centre, so only the bearing is left. Contrastive training is the surveyor learning the job: they are shown thousands of pairs of texts that belong together, and told to place each pair close and everything else in the batch further away. Hard negatives are the trick questions in that training, two houses that look alike from the street but should be in different districts. Search is standing at the query's address and asking who your nearest neighbours are.

The opening story fits this cleanly. Switching embedding models is hiring a new surveyor who laid out an entirely different city. The new surveyor's addresses have the same format, the same number of coordinates, so the post office accepts them. But an address from the new city, looked up on the old city's map, lands you on a random street.

Here is what the picture gets right. Meaning really is turned into location, nearness really is the search operation, and the map really belongs to the surveyor who drew it.

Here is where it breaks. A real city has two dimensions, where nearby and far behave the way your intuition expects. In a space with a thousand dimensions, geometry gets strange. Random points tend to be almost exactly at right angles to each other, so most pairs score near zero, and distances between neighbours bunch together. A real address is also one point that relates to all other places at once through simple distance. But a single point cannot encode every combination of relationships that a set of queries might need, which is a real mathematical limit covered near the end. Keep the map for locations, surveyors and neighbourhoods, and be careful whenever your intuition about two-dimensional distance is doing the work.

## The types, from simple to deep

### Static word embeddings

The simplest kind gives each word one fixed vector, regardless of context. Word-to-vec and a similar method from Stanford called GloVe are the classics. In the city map, every word gets one permanent house, so bank has to live somewhere awkward between the river district and the finance district.

They are tiny, fast and easy to understand, and they still appear in lightweight classifiers and in teaching. You would rarely pick them for search today, because they cannot tell senses apart and cannot represent a whole sentence well beyond averaging its words, which loses word order and negation. They matter mostly as the origin of the idea.

### Token embeddings inside a language model

Every language model starts with an embedding table: one learned vector per token in its vocabulary, described in 01-foundations/03_tokenization.md. Token numbers are swapped for these vectors at the very first step. Then every layer of the transformer updates each position's vector with information from the context, so by the upper layers the vector for bank in a sentence about rivers points somewhere quite different from bank in a sentence about loans.

These internal vectors are not designed for search, and you rarely use them directly. But understanding them explains a lot: it is why the model can tell word senses apart, why interpretability researchers find meaningful directions inside models, covered in 09-safety/03_interpretability.md, and why glitch tokens with barely trained embeddings behave so strangely. In the city map, this is a house whose address keeps shifting as the surveyor reads more of the surrounding text.

### Sentence and passage embedding models

This is the kind you use in RAG. A transformer encoder reads a chunk of text and outputs one vector for the whole thing, trained contrastively so that questions land near their answers. Because the query and the document are embedded separately and only compared at the end, this design is called a bi-encoder. Its great strength is that documents are embedded once, offline, so a search costs one query embedding plus a nearest-neighbour lookup.

You pick it as the default for semantic search, semantic caching and memory retrieval. The cost is that the query and document never see each other during embedding, so subtle relevance, like whether a passage actually answers the question or only mentions the same terms, can be missed. That is why production pipelines often add a reranker, a model that reads the query and each candidate together and scores them, at the price of extra latency. Rerankers and the rest of the pipeline are covered in 06-building/03_retrieval_augmented_generation.md.

### Asymmetric and instruction-tuned embeddings

A question and its answer do not look alike. A question is short and asks. An answer is long and tells. Many modern embedding models therefore treat the two sides differently. Some expect a short prefix on each input, such as a label marking it as a query or a passage, and quality drops noticeably if you leave it out. Others accept a natural-language instruction that describes the task, like find the support article that answers this customer question, so one model can shape its space for retrieval, clustering or classification.

The newest strong embedding models are built on top of language models. Alibaba's Qwen three embedding family, released in June 2025 in sizes from about six hundred million to eight billion parameters, supports task instructions, and its largest version ranked first on the multilingual version of the Massive Text Embedding Benchmark, or MTEB, at release. In the city map, instructions are telling the surveyor which kind of neighbourhood you care about today, by topic, by tone or by language, before they assign the address.

You pick these when quality matters and you can afford a larger model. The cost is that the prefix or instruction becomes part of your contract: change it, and you have changed the space as surely as changing the model. It must be identical at indexing and query time, and stored with the vectors like the model version. Leaderboard positions change every few months, so as of late 2026 treat any ranking as a shortlist to test on your own data, not an answer.

### Dimensions and Matryoshka embeddings

More dimensions give the space more room to separate fine distinctions, but each vector costs more to store and compare. The memory math is simple. A vector of one thousand five hundred and thirty-six numbers, stored as standard four-byte floating point, takes about six kilobytes. One million such vectors take about six gigabytes before any index overhead. An index structure on top can add a good deal more.

Matryoshka representation learning, from Aditya Kusupati and colleagues in 2022, lets you choose the size after the fact. Named after Russian nesting dolls, it trains the model so that the first few dozen numbers already form a usable embedding, the first few hundred a better one, and the full list the best one. The loss is applied at several prefix lengths at once, which forces the most important information to the front. You can then cut vectors down to save memory and speed search, losing a little quality. OpenAI's third-generation embedding models, at one thousand five hundred and thirty-six and three thousand and seventy-two dimensions, expose this through a dimensions setting that shortens the output. Google's EmbeddingGemma, a three hundred and eight million parameter open model released in September 2025, outputs seven hundred and sixty-eight dimensions and can be cut to five hundred and twelve, two hundred and fifty-six or one hundred and twenty-eight.

In the city map, a Matryoshka address reads like a postal code written from general to specific: the first part gets you to the district, the next part to the street, the last part to the exact house. Drop the last part, and you still arrive in the right area.

Two practical catches. If you truncate a vector yourself, you must normalise it again, because cutting changes its length. And truncation only works well for models trained this way. Cutting an ordinary embedding's tail throws away information at random. This matters for pgvector in particular: its graph index for the standard vector type supports up to two thousand dimensions, and its half-precision type up to four thousand, so a three-thousand-dimension model either needs half precision or a Matryoshka cut to be indexed there.

### Quantized and binary embeddings

Instead of cutting dimensions, you can shrink each number. Storing each dimension as a one-byte integer instead of four bytes cuts memory by four times with a small quality loss. Binary quantization goes further and keeps only whether each number is positive or negative, one bit per dimension, which cuts memory by thirty-two times and allows very fast comparison by counting matching bits. The quality loss is larger, so a common pattern is to search the binary vectors to get a generous shortlist, then re-score that shortlist with the full-precision vectors. In the city map, this is rounding every address to the nearest block, or even just to which side of each main road it is on, and then checking the exact addresses of the few houses that made the shortlist. Quantization as a general technique has its own doc, 04-inference/04_quantization.md.

### Multimodal embeddings

The same idea extends across kinds of data. OpenAI's CLIP, published in 2021, trained an image encoder and a text encoder together, contrastively, on image and caption pairs, so a photo of a dog and the text a dog on a beach land near each other in one shared space. That enables searching images with text, classifying images by comparing them to text labels, and finding screenshots that match a description. Newer multimodal embedding models also place documents with charts, tables and page layouts into the same space as text queries.

In the city map, two surveyors, one who reads pictures and one who reads words, were trained side by side until they agree on addresses. The cost is that the shared space is usually weaker at fine distinctions within one modality than a specialist model, and it only knows relations that were common in its training pairs. Multimodal models in general have their own doc, 03-architectures/03_multimodal_models.md.

### The limits of one vector

The deepest question is whether one vector per document can ever be enough. A 2025 paper from Google DeepMind, titled On the Theoretical Limitations of Embedding-Based Retrieval, argues that it cannot always be. It shows that the number of different top results that queries can pick out is capped by the number of dimensions, and that this holds even when the vectors are optimised directly on the test set. The authors built a deliberately simple dataset called LIMIT, built around queries about which people like which things, and state-of-the-art embedding models performed poorly on it, with recall in the top one hundred results below twenty percent, despite the task being easy for a person.

This is where the city map breaks in an instructive way. Each house has one address, and distance is the only relation. But if your queries ask for arbitrary combinations, like everyone who likes both hiking and chess but not opera, no single arrangement of houses can put the right set nearest for every such query once there are enough combinations.

The practical responses are the ones you already see in strong retrieval systems. Combine dense vectors with keyword search, so exact terms and combinations get a second route. Use multi-vector approaches that keep one vector per token and match at a finer grain, known as late interaction. Rerank with a model that reads query and document together. Use structured filters for the parts of the query that are really database conditions. Those techniques have their own doc, 06-building/05_advanced_rag_agentic_and_graph.md.

## What to do with this, and when to ignore it

Your defaults are these. Pick an embedding model by testing a short list on your own queries and documents, with a labelled set of at least a hundred real questions and their correct chunks, measuring how often the right chunk appears in the top five. Treat public leaderboards as the way to build the short list, not to choose. Store the model name, version, dimensions and any prefix or instruction alongside every vector, and enforce that queries and documents match. Normalise vectors and use cosine or dot product. Calibrate any similarity threshold, such as a semantic cache's hit threshold, per model on your own data, and never copy a threshold from a blog post. If memory or cost matters, prefer a Matryoshka-trained model and cut dimensions, or use binary quantization with a re-scoring step, and measure the quality loss on your evaluation set before shipping. Treat a model change as a migration: new index, full re-embed, evaluation, then cut over.

Remember that embedding similarity is not relevance. Two chunks that both talk about refunds will score high against each other even when one is about a different product or an outdated policy. For anything where the exact answer matters, add keyword search for identifiers and codes, a reranker for the final ordering, and metadata filters for conditions like product, region or date.

Now the qualifier. You do not need to understand contrastive losses or high-dimensional geometry to build a good retrieval system. Most quality gains in real RAG pipelines come from chunking, metadata, hybrid search and evaluation, not from the choice of embedding model once you are using a reasonable one. Chasing the top of a leaderboard for a small improvement is usually wasted effort next to fixing your chunking or adding a reranker. And for small corpora, where a few thousand documents fit in a long context window, or where queries are mostly exact identifiers, embeddings may not be the right tool at all. Keyword search or simply putting the documents in the prompt can be simpler and better.

## Scenarios where this pays off

The first scenario starts with retrieval quality collapsing for recent documents while scores look normal. The mechanism is mixed embedding spaces: documents and queries were embedded by different models or versions that happen to share a dimension count, so similarities are arithmetic on incomparable coordinates. The fix is to store the model identity with each vector, enforce a match on read and write, and re-embed the corpus on any model change.

The second scenario starts with a semantic cache that returns a cached answer about cancelling a subscription to a user asking how to pause one. The mechanism is that the two questions are very similar in embedding space, because they share almost all their words and topic, even though they need different answers. A similarity threshold copied from elsewhere was too loose for this model. The fix is to calibrate the threshold on labelled pairs from your own traffic, including near-miss pairs like this one, and to scope the cache to question types where near-duplicates really do share an answer.

The third scenario starts with an agent memory store that keeps retrieving the same few generic memories, like the user prefers concise answers, for almost every query. The mechanism is hubness, a high-dimensional effect where some vectors, often short and generic texts, sit close to a large share of all queries. The fix is to write memories as specific, self-contained statements, filter by memory type or recency before vector search, and rerank the candidates against the query.

The fourth scenario starts with search that works well in English but poorly for the same customer's users writing in Hindi or Kannada. The mechanism is that the embedding model's contrastive training pairs were mostly English, so its space puts non-English queries in poorly organised regions and does not align them well with the English documents that answer them. The fix is to evaluate per language, pick a model trained for multilingual retrieval, and consider embedding translated copies of key documents.

The fifth scenario starts with a pgvector migration that fails when you try to build an index on a new model's three-thousand-dimension vectors. The mechanism is the index's dimension limit for the standard vector type. The fix is to store the vectors in half precision, or use the model's Matryoshka truncation to a supported size and renormalise, and in either case to re-run your retrieval evaluation before switching traffic.

## Questions to answer out loud

What does cosine similarity measure, and when is it the same as the dot product?

Pause and answer.

It measures the angle between two vectors: their dot product divided by both lengths, running from one for the same direction to minus one for opposite. When every vector is normalised to length one, the division does nothing, so cosine similarity equals the dot product, and Euclidean distance becomes a function of it, so all three rank neighbours identically.

Why can you not compare vectors from two different embedding models, even when they have the same number of dimensions?

Pause and answer.

Each model learns its own arrangement of the space during training. The coordinates have no shared meaning between models, so the same dimension in two models encodes unrelated things. The dot product of an old-model vector and a new-model vector is valid arithmetic on incomparable numbers, producing scores that look normal and mean nothing.

How does contrastive training shape an embedding space?

Pause and answer.

It feeds the model pairs that should match, such as a question and its answering passage, and for each pair it rewards the model when the true partner is closer than every other item in the batch, which serve as negatives. Each step pulls matching pairs together and pushes non-matching items apart. Hard negatives, which look similar but are wrong, force the model to learn fine distinctions rather than just separating topics.

What does Matryoshka training change, and what must you do when you truncate?

Pause and answer.

It applies the training loss at several prefix lengths of the vector at once, so the most important information is packed into the first dimensions and each prefix is a usable embedding on its own. You can then keep only the first few hundred numbers to save memory and compute. Because cutting changes the vector's length, you must normalise it again before using cosine or dot product.

Why is embedding similarity not the same as relevance?

Pause and answer.

A bi-encoder embeds the query and each document separately and only compares the resulting points, so it scores how alike two texts are in the aspects its training emphasised, mostly topic and wording. A passage about the same topic that does not answer the question, or covers a different product or an outdated version, can still sit very close. Rerankers that read the query and document together, keyword search for exact terms, and metadata filters supply the missing judgment.

## The practice problem

Your goal is to see how an embedding space ranks meaning, and to measure the cost of shrinking vectors. Use Python on your laptop with the sentence-transformers library and Google's EmbeddingGemma model, or any small open embedding model that supports Matryoshka truncation.

Write twenty short support questions and twenty short help-article snippets, where each question has exactly one correct snippet. Make at least five of the snippets hard negatives: pairs of snippets that share vocabulary but answer different questions, such as cancelling versus pausing a subscription.

Before running anything, write down three predictions in a text file. First, the fraction of questions, out of twenty, whose correct snippet will rank first at the full seven hundred and sixty-eight dimensions. Second, the same fraction after truncating to one hundred and twenty-eight dimensions and renormalising. Third, the fraction after truncating to one hundred and twenty-eight dimensions without renormalising, using the dot product.

Then embed all forty texts, using the model's recommended query and document prompts, and for each question rank all twenty snippets by cosine similarity at full size. Repeat with the truncated and renormalised vectors, and then with the truncated vectors left unnormalised and ranked by raw dot product.

You pass if each of your three predictions is within two questions of the measured count. You fail if any one of them misses by three or more. When you fail, write one sentence naming the mechanism you misjudged: how well the model separates hard negatives, how much information Matryoshka training packs into the first dimensions, or how vector length distorts dot-product ranking once normalisation is skipped.

## The thirty-second version

An embedding is a fixed-length vector that places a piece of text at a point in a space where similar meanings sit close together. Embedding models get there through contrastive training, pulling matching pairs together and pushing other items in the batch apart, with hard negatives teaching fine distinctions. Cosine similarity measures the angle between vectors, and once vectors are normalised it equals the dot product and ranks the same as Euclidean distance. A space belongs to the model that made it, so vectors from different models or versions are never comparable, and similarity thresholds must be calibrated per model. Matryoshka training packs the most important information into the first dimensions so vectors can be cut short and renormalised, and quantization shrinks each number to save memory. One vector per document has real limits, which is why strong retrieval adds keyword search, reranking and filters.

## Sources, for reading, not listening

- Mikolov and colleagues, Efficient Estimation of Word Representations in Vector Space, the word2vec paper: https://arxiv.org/abs/1301.3781
- Reimers and Gurevych, Sentence-BERT: https://arxiv.org/abs/1908.10084
- Kusupati and colleagues, Matryoshka Representation Learning: https://arxiv.org/abs/2205.13147
- OpenAI, vector embeddings guide, for dimensions and shortening: https://developers.openai.com/api/docs/guides/embeddings.md
- Google Developers Blog, Introducing EmbeddingGemma: https://developers.googleblog.com/en/introducing-embeddinggemma/
- Qwen team, Qwen3 Embedding announcement: https://qwenlm.github.io/blog/qwen3-embedding
- Weller and colleagues, On the Theoretical Limitations of Embedding-Based Retrieval: https://www.arxiv.org/abs/2508.21038
- Neon documentation, pgvector, for index dimension limits: https://neon.com/docs/extensions/pgvector.md
