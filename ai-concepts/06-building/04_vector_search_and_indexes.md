# Vector search and indexes

## The short version

A computer can turn a piece of text into a long list of numbers, called an embedding, arranged so that texts with similar meanings get similar lists. Vector search is the job of finding, among millions of stored lists, the ones closest to the list for your question.

Doing that exactly means comparing the question with every stored item. That is accurate and slow. So we usually use an approximate index, which looks at only a small part of the data and returns nearly the right answers very much faster.

The whole subject is one trade. You give up a little completeness to gain a lot of speed, and you decide how much of each. The measure of completeness is called recall: of the true nearest items, what fraction did you actually get back.

## The problem it solves, and where you meet it

Picture this. Your retrieval system works well in testing. It has fifty thousand chunks in Postgres with the pgvector extension, and every question finds the right passage.

Six months later there are five million chunks, spread across many customers. Two complaints arrive. Queries have become slow, so someone adds an approximate index, and they become fast. Then a small customer reports that the assistant often says it found nothing, although the document is plainly there.

The wrong instinct is to blame the embedding model and try a bigger one. The real cause is the index meeting the filter. The index searches all customers' vectors, hands back its nearest forty, and only then is the customer filter applied. If this customer owns one percent of the data, on average less than one of those forty belongs to them.

The fix is about how the search is run, not about the model. You can let the index keep scanning until enough matching rows are found, give large customers their own partial index or partition, or for a small customer skip the approximate index altogether and compare against just their rows, which is exact and fast.

You meet this in every retrieval system, in recommendations, in duplicate detection and in long term memory for agents.

This knowledge lets you tell apart two failures that look identical from outside. One is that the embedding model does not consider the right text similar to the question. The other is that the text is similar, but the index never returned it. Comparing with an exact search tells you which in a minute.

## How it works

Start with the exact method. Every chunk has been turned into a vector, a list of perhaps several hundred or a few thousand numbers. Your question is turned into a vector by the same model. To find the closest, compute a distance between the question and every stored vector, then keep the smallest few.

The common distance for text is cosine distance, which looks at the direction of two vectors and ignores their length. If the vectors have all been scaled to length one, then cosine distance, straight line distance and the inner product all rank items in the same order, and the inner product is cheapest. What matters is that you use the measure your embedding model was made for, and that the index is built with the same measure you query with. If they differ, the database may quietly ignore the index.

The cost of exact search grows in direct proportion to the data. Ten times the chunks means ten times the work for every query. For a few thousand or even some hundreds of thousands of vectors, depending on your hardware and patience, that is perfectly acceptable, and it gives perfect recall.

Now the approximate idea. The trick is to organise the vectors in advance so that a query only visits a promising neighbourhood. There are two popular ways to organise them, one as a graph and one as clusters. Both have a setting that says how hard to look. Looking harder gives better recall and takes longer.

That setting is the heart of operating vector search. There is no single correct value. You choose it by measuring. Take a few hundred real questions, run each one exactly to get the true nearest items, then run each through the index and count how many of the true ones came back. That fraction is recall. Plot it against query time for a few settings and pick the point you can live with.

Two costs are easy to forget. Building an index takes time and memory. And an index takes space, sometimes as much as the vectors themselves or more. A graph index in particular wants to live in memory. When it no longer fits and pieces must be read from disk, latency jumps.

## The picture to hold in your head

Think of finding a particular kind of restaurant in a large country that you do not know.

The exact method is to visit every restaurant in the country and compare. You will certainly find the best match, after a very long time.

The graph method is to travel by a network of roads. First take a motorway that jumps between regions, moving each time towards the region that sounds more like what you want. Then switch to main roads within that region, then side streets, asking at each stop which neighbouring place is closer to your taste. You arrive quickly. Occasionally you end up on a very good street while the best place was across a river with no bridge.

The cluster method is to divide the country into districts beforehand. You decide which few districts look right, then visit every restaurant inside only those. If the perfect place sits just over a district border, you miss it unless you also search the neighbouring district.

What the picture gets right is that speed comes from not looking everywhere, and that the misses happen at the edges. Where it breaks is the geography. Real space has two dimensions and our vectors have hundreds, where almost everything is far from almost everything else, and intuition about borders is weak. That is why you measure recall and do not reason it out.

## The types, from simple to deep

### Exact search

No index at all. Compare the query with every candidate row.

Choose it when the candidate set is small, whether because the whole collection is small or because a selective filter, such as one customer or one document, leaves only a few thousand rows. An ordinary index on the filter column plus an exact distance sort is often the best design for many small tenants. The cost grows with the number of candidates. Keep it available even when you have approximate indexes, because it is your measuring stick for recall.

### The graph index, HNSW

HNSW stands for hierarchical navigable small world. It builds layers of graphs. Every vector is in the bottom layer. A random and shrinking share also appear in higher layers, which act as express routes. A search enters at the top, moves greedily towards the query, drops down a layer and repeats. At the bottom it keeps a list of the best candidates found and expands them until nothing better turns up.

Three settings matter. The first is how many links each item keeps, called m. The second is how large a candidate list is used while building, called ef construction. The third is how large a candidate list is used while searching, called ef search. In pgvector the defaults at the time of checking are sixteen links, a build list of sixty-four and a search list of forty.

Raise ef search first when recall is low, because it needs no rebuild. Raising the other two gives a better graph at the price of slower builds and, for more links, more memory.

Choose HNSW as the usual default. It gives good recall at low latency and accepts new rows without retraining. Its costs are memory and build time, and deletions, which leave work behind that maintenance has to clean up.

### The cluster index, IVF

IVF stands for inverted file. At build time the vectors are grouped into clusters, each with a centre. At query time the search finds the nearest few centres and compares only the vectors in those clusters. The number of clusters is called lists, and the number searched is called probes.

The pgvector guidance, as a starting point, is lists equal to the number of rows divided by a thousand for up to a million rows, and the square root of the number of rows above that. More probes give better recall and slower queries.

Choose IVF when you want a smaller and faster to build index and your data is fairly stable. The important trap is that the centres are learned from the data present at build time. If you build on an empty or tiny table, or if the kind of content later changes a lot, the clusters fit badly and recall falls. Rebuild after large loads.

### Compressing the vectors

Memory is usually the limit, so make each vector smaller.

The gentlest step is storing each number in half precision, which halves the size with usually little loss. In pgvector this is the halfvec type. It also matters for a practical reason: the ordinary vector type can be indexed up to two thousand dimensions, and the half precision type up to four thousand. If your embedding model returns three thousand numbers, this is the difference between having an index and not.

A harder step is binary quantisation, which keeps only whether each number is positive, one bit each. Comparing bits is very fast and the index is tiny, but a lot of detail is lost. The usual remedy is two stages: retrieve a generous set of candidates using the bits, then rescore those with the full vectors.

Product quantisation is a third method. It cuts each vector into short pieces, and for each piece stores only the number of the most similar entry in a small learned code book. Distances are then approximated by looking up precomputed values. It compresses strongly and is often combined with clusters. Dedicated vector libraries offer it, and you should check whether your database does before assuming so.

Some embedding models are also trained so that you can keep only the first part of each vector and lose little. The embeddings doc in this section covers that.

### Filtering, the part that bites

Real queries say "the nearest items that belong to this customer, are not deleted and are in this language."

There are three approaches. Filter after searching is the simplest and is what an approximate index tends to do; it starves selective filters, as in the story above. Filter before searching and then compare exactly is perfect when the filter is narrow. Filtering during the search, where the index keeps going until enough matches are found, is what pgvector calls iterative scanning.

In Postgres you have further tools. A partial index covers only the rows matching a condition and suits a few large distinct values. Partitioning the table suits many values, and each partition gets its own index.

### Dedicated vector databases

Systems such as Qdrant, Milvus and others are built around these indexes, with filtering inside the graph traversal, sharding and compression options.

Choose one when vector search is large or central enough to justify a second data store. The cost is keeping it in step with your main database, including deletes and permission changes. The search and analytics doc in the system design section covers that sync problem.

## What to do with this, and when to ignore it

Here are the defaults I would start from.

Start with no approximate index. Measure how slow exact search really is with your filters applied. Many applications never need more.

When you do need an index, use HNSW in the database you already run. Check that the distance operator in your query matches the one the index was built for, and confirm with the query plan that the index is used.

Build a recall test before tuning anything. A few hundred real queries and an exact search are enough. Rerun it after changing the model, the settings or the volume of data.

Treat tenant and permission filters as part of the index design, not as a line added to the query later. And test with your smallest tenant, not your largest.

Plan the model change. Vectors from different embedding models cannot be compared. Changing models means embedding everything again, so store the model name next to each vector and be ready to fill a new column while serving the old one.

Now the qualifier. If your collection is small, or every query is narrowed to a few thousand rows, then graph settings and compression are wasted effort. And if users mostly search for exact strings, such as order numbers and error codes, keyword search matters more than anything here.

## Scenarios where this pays off

### A small tenant gets empty results

The symptom is that one customer's assistant often finds nothing while others are fine. The mechanism is that the approximate search returns a fixed number of neighbours from everyone and the filter removes nearly all of them. The fix is iterative scanning, a partition or partial index, or exact search for small tenants.

### Fast queries became slow without any code change

The symptom is a steady climb and then a sharp jump in latency. The mechanism is that the index has outgrown memory and parts are being read from disk. Check index size against available memory. The fix is half precision, fewer dimensions, more memory or splitting the data.

### Recall fell after a large import

The symptom is that answers about newer documents got worse, with a cluster index in place. The mechanism is that cluster centres were learned before this content existed. The fix is to rebuild the index and compare recall before and after.

### The index is simply ignored

The symptom is that adding an index changed nothing. The mechanism is usually that the query orders by a different distance than the index was built for, or orders by an expression wrapped around the distance, or has no limit. The fix is to order by the plain distance operator with a limit, then read the query plan.

### The agent forgets things it stored

The symptom is that a long term memory lookup misses a fact saved yesterday. The mechanism may be filtering by user after an approximate search, or a memory phrased very differently from the question. The first is the index. The second is the embedding. Run the exact search: if it finds the memory, blame the index.

## Questions to answer out loud

Why can an approximate index return nothing for a tenant whose documents clearly exist?

Pause and answer.

The index finds a fixed number of nearest neighbours across all the data, and the tenant filter is applied afterwards. If the tenant is a small share, none of those neighbours may be theirs. Iterative scanning, per tenant partitions or exact search over the tenant's rows fixes it.

What does recall mean here and how do you measure it?

Pause and answer.

It is the fraction of the true nearest items that the index returns. You get the truth by running the same queries with exact search, then compare the two result sets for a sample of real queries.

When is no index the right choice?

Pause and answer.

When the candidate set for each query is small, either because the collection is small or a selective filter narrows it. Exact search then has perfect recall, needs no build or extra memory and handles filters naturally.

Which setting do you change first when graph recall is low, and why?

Pause and answer.

The search candidate list, ef search, because it takes effect per query with no rebuild. If that is not enough, rebuild with more links or a larger build list, paying in memory and build time.

Why is changing the embedding model a migration and not a configuration change?

Pause and answer.

Each model defines its own space, so old and new vectors cannot be compared. Every item must be embedded again and reindexed, usually into a new column or collection, before traffic switches over.

## The practice problem

Take one hour on a laptop with Postgres and pgvector.

Load at least one hundred thousand vectors, real or random, and give each row a tenant number so that one tenant holds about one percent.

Before running anything, write down two predictions: the recall you expect from an HNSW index at default settings, and how many results the small tenant will get when you ask for ten.

Then take one hundred query vectors. Compute the true top ten with exact search. Measure recall and time through the index at three values of ef search. Then run the same queries filtered to the small tenant, with iterative scanning off and then on.

You pass if you have both predictions written before the measurements, a recall figure and timing for each setting, and you can explain the small tenant result from the mechanism. You fail if you report speed without recall, or if you cannot say why the filtered results changed.

## The thirty-second version

Vector search finds the stored embeddings closest to a query embedding. Exact search compares everything and is perfect but grows with the data. Graph indexes walk layered neighbourhoods and cluster indexes search only the closest groups, both trading recall for speed through one effort setting. Filters applied after an approximate search can starve small tenants. Compression buys memory at the cost of detail, often repaired by rescoring. Always measure recall against exact search before trusting a setting.

## Sources, for reading, not listening

- pgvector, README with index types, defaults, limits and filtering: https://github.com/pgvector/pgvector
- Malkov and Yashunin, Efficient and robust approximate nearest neighbor search using Hierarchical Navigable Small World graphs: https://arxiv.org/abs/1603.09320

Connected docs in this section: 01-foundations/04_embeddings_and_vector_space.md, 06-building/03_retrieval_augmented_generation.md, 06-building/05_advanced_rag_agentic_and_graph.md, 07-agents/03_agent_memory.md
