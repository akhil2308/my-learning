# Efficient attention and hybrid models

## The short version

Attention is the step where every word in a model's input looks back at every earlier word to decide what matters. It is the reason transformers are good at language, and it is also the reason long inputs get expensive. Double the length of a document and the number of look-backs roughly quadruples, while the memory the model needs to keep around for those look-backs doubles.

Efficient attention is the family of tricks that keep attention's quality while cutting one of those two costs. Some tricks change nothing about the maths and only change how the work is scheduled on the chip. Some shrink what the model stores about past words. Some let each word look at only a subset of the past. And some replace attention in most layers with a different mechanism that keeps a fixed-size summary instead of a growing record.

Why anyone bothers: in late 2026, the expensive part of serving a model to agents is rarely the first prompt. It is the hundred-thousand-token context that an agent drags through every step, and the memory that context occupies on the graphics card. The architecture choices in this doc decide how many users fit on one card, how fast each token comes out, and whether a million-token context is a product feature or a demo.

## The problem it solves, and where you meet it

Picture this. Your platform team self-hosts an open-weight seventy billion parameter model for an internal coding agent. Short chats feel fine. Then the agent starts loading whole repositories, and long sessions creep past one hundred thousand tokens. Two things happen. The number of concurrent sessions a single node can hold collapses from dozens to a handful, and the serving engine starts rejecting or queueing requests with out-of-memory errors even though GPU utilization looks low.

The wrong instinct is to treat it as a compute problem: add more GPUs, or switch to a faster card. That helps a little and costs a lot. The real cause is the key value cache, or KV cache: the stored keys and values for every past token, in every layer, kept so the model does not recompute them for each new token. Its size grows linearly with context length and with the number of concurrent users, and for a seventy billion parameter model with grouped-query attention it is roughly a third of a megabyte per token. One hundred thousand tokens is then around thirty-two gigabytes for a single session, which is most of the free memory on an eighty gigabyte card after the weights.

The fix is not a bigger cluster. It is picking a model whose attention design stores less per token, serving it with an engine that pages and shares that cache, and quantizing the cache if quality allows. The architecture choice made by the model's authors months earlier is what decides your headroom today. The memory maths of the KV cache has its own doc, at 04-inference/01_prefill_decode_and_the_kv_cache.md, and paging and prefix sharing live in 04-inference/02_serving_at_scale.md.

Where you meet this: every long-context product, every agent that keeps tool results in context, every retrieval pipeline that stuffs many chunks into one prompt, and every self-hosted deployment where cost per session matters. You also meet it when reading model cards, which now routinely say things like grouped-query attention with eight key value heads, multi-head latent attention, a three to one hybrid of linear and full attention, or sparse attention with a top-k indexer.

The judgment this buys: telling apart a workload that is slow because attention compute grows with the square of length, from one that is slow because the KV cache has eaten the memory and the batch has shrunk. They look identical from a latency dashboard. They have completely different fixes.

## How it works

Start with the mechanism this all modifies, which is self-attention. The transformer block and queries, keys and values are taught in 01-foundations/05_transformers_and_attention.md, so here is just the part that matters for cost.

Step one. Every token produces three vectors in every attention head: a query, which says what this token is looking for, a key, which says what this token offers, and a value, which is the content it hands over if chosen.

Step two. For a new token, the model compares its query against the key of every earlier token, producing one score per earlier token. Those scores go through the softmax function, which turns them into weights that sum to one.

Step three. The output is the weighted average of all the earlier values. That is the whole of attention: score everything, normalize, blend.

Step four. During training and during prefill, which is processing the prompt, this happens for every token against every earlier token at once. With a context of length n, that is about n squared comparisons per head per layer. During decode, which is generating one token at a time, each new token does n comparisons, but it needs the keys and values for all n earlier tokens, so those are kept in the KV cache.

Step five, the consequence. Two distinct costs fall out. Prefill compute grows with the square of context length. Decode memory and memory traffic grow linearly with context length, multiplied by the number of layers, the number of key value heads, and the size of each head. Every technique below attacks one or more of these factors: the square in prefill, the number of key value heads, the size of what is stored per head, the number of past tokens each query looks at, or the number of layers that use attention at all.

Step six, the hardware fact that shapes everything. A GPU has a huge but relatively slow main memory, called high bandwidth memory or HBM, and a tiny but very fast on-chip scratch memory, called shared memory or SRAM. Moving data between the two is often slower than the arithmetic itself. So an attention implementation that writes a giant n by n score matrix out to HBM and reads it back can waste more time on data movement than on maths. The GPU memory hierarchy has its own doc, at 04-inference/05_gpus_for_ai_engineers.md.

## The picture to hold in your head

Think of a meeting note-taker with a filing cabinet and a small desk.

Every time someone in the meeting speaks, the note-taker files an index card in the cabinet. The card's label is the key: a short tag saying what the remark was about. The card's body is the value: what was actually said. When a new question comes up, the note-taker holds that question in mind, which is the query, flips through the labels of every card in the cabinet, decides how relevant each one is, and writes an answer that blends the bodies of the most relevant cards. That is attention.

Map it onto the steps. Producing query, key and value is writing the card and holding the question. Scoring is reading every label. Softmax is deciding how much weight each card gets. Blending values is writing the answer. The KV cache is the cabinet itself, which only ever grows during a session. The cabinet lives down the hall, which is HBM, and the desk is the small fast surface next to the note-taker, which is SRAM. A long meeting means a full cabinet, a long walk per question, and many labels to read.

There is one more detail that matters later. A real model has many note-takers working in parallel, one per attention head, each looking for different things, and the note-taking repeats on every floor of the building, one floor per layer.

What the picture gets right: the cost of a question grows with the number of cards, the cabinet grows with the meeting, and the walk to the cabinet is often slower than the reading. Where it breaks: a real note-taker skims, while standard attention genuinely reads every label with full care. And in prefill, every remark in the meeting asks its question at the same time, which no human note-taker does. Keep both in mind.

## The types, from simple to deep

### FlashAttention: same maths, smarter use of the desk

What it is. FlashAttention, introduced by Tri Dao and colleagues in 2022, computes exactly the same attention output as the textbook version. It changes only how the work is scheduled on the GPU.

The mechanism. The textbook version computes the full matrix of scores, writes it to HBM, reads it back to apply softmax, writes the weights out, then reads them again to blend values. FlashAttention instead loads a block of queries and a block of keys and values onto the fast on-chip memory, computes scores for just that block, and folds them into a running result. The hard part is softmax, which normally needs to see all scores before it can normalize. FlashAttention uses a trick called online softmax: it keeps a running maximum score and a running sum for each query, and whenever a new block produces a higher maximum, it rescales the partial result it already has. When the last block is processed, the answer is exact. The full score matrix never exists in HBM, so memory use for attention drops from growing with the square of length to growing linearly, and the original paper reported wall-clock speedups of roughly two to four times.

In the picture, the note-taker stops spreading every card across a giant table in the hallway. They carry a small stack of cards to the desk, read those labels, update a running tally, and fetch the next stack. Same answer, far fewer walks.

The later versions are hardware fitting. FlashAttention-2 improved how work is split across the chip and reached up to about seventy percent of peak on the older A100 card, but only about thirty-five percent on the H100, because it did not use the newer card's features. FlashAttention-3, released in 2024 for the Hopper generation, overlaps data movement with matrix maths using separate groups of threads, interleaves softmax with the matrix multiplications, and supports eight-bit floating point. Its authors reported up to about seven hundred and forty trillion operations per second in sixteen-bit precision, roughly seventy-five percent of the H100's theoretical peak.

When you would pick it: always. Every serious serving engine and training stack uses a FlashAttention-style kernel by default. It costs you nothing in quality. Its limit is that it does not change the asymptotics of compute, and it does not shrink the KV cache. It makes the square cheaper per unit; it does not remove the square.

### Multi-query and grouped-query attention: share the cabinet

What it is. In standard multi-head attention, every head has its own keys and values, so the cache stores one key and one value per head per layer per token. Multi-query attention, proposed by Noam Shazeer in 2019, keeps many query heads but has all of them share a single key head and a single value head. Grouped-query attention, from Joshua Ainslie and colleagues in 2023, sits in between: query heads are split into groups, and each group shares one key value head.

The mechanism. The cache size is proportional to the number of key value heads, not the number of query heads. So a model with sixty-four query heads and eight key value heads stores one eighth of the cache that full multi-head attention would. Concretely, a seventy billion parameter model in the Llama three family has eighty layers, sixty-four query heads, eight key value heads, and a head size of one hundred and twenty-eight. Two vectors, key and value, times eighty layers, times eight heads, times one hundred and twenty-eight numbers, times two bytes each, comes to roughly three hundred and twenty kilobytes per token. With sixty-four key value heads it would be about two and a half megabytes per token. At one hundred and twenty-eight thousand tokens, that is the difference between about forty gigabytes and about three hundred and twenty gigabytes for one sequence.

In the picture, instead of sixty-four note-takers each keeping a private cabinet with their own labels, groups of eight note-takers share one cabinet. Each still asks their own question, but they read the same cards.

Why it works without wrecking quality: heads in a group still have different queries, so they still attend to different things. What they lose is the ability to describe past tokens in different ways. Multi-query attention, with one shared cabinet, loses noticeably more quality and can be less stable to train. The grouped-query paper showed you can convert an existing multi-head model with about five percent of its original pretraining compute, and land close to multi-head quality at close to multi-query speed.

When you would pick it: as a model consumer, you do not pick it, you check for it. Nearly every open-weight dense model released since 2023 uses grouped-query attention, and the number of key value heads on the model card is the single most important number for estimating your cache budget.

### Multi-head latent attention: store shorthand, expand on reading

What it is. Multi-head latent attention, or MLA, was introduced by DeepSeek in its V2 model in 2024 and carried into V3 and later. Instead of storing full keys and values per head, it stores one small compressed vector per token per layer, and reconstructs the per-head keys and values from it when needed.

The mechanism. Each token's hidden state is projected down into a low-dimensional latent vector. That latent is what goes into the cache. When attention runs, learned up-projection matrices turn the latent back into keys and values for every head. A neat piece of algebra lets the key up-projection be folded into the query side and the value up-projection be folded into the output side, so at decode time the model can attend directly over the compressed latents without ever expanding them. One wrinkle: rotary position embeddings, which encode position by rotating query and key vectors, do not survive that folding, so MLA keeps a small separate slice of each key that carries the rotary position information uncompressed. Rotary embeddings have their own doc at 01-foundations/06_positions_and_context_length.md.

DeepSeek reported that V2, with two hundred and thirty-six billion total parameters, cut its KV cache by about ninety-three percent compared with its earlier sixty-seven billion parameter dense model, and raised maximum generation throughput by up to about five point eight times. Serving engines in 2025 reported DeepSeek's per-token cache at around six hundred and fifty-six bytes per layer once quantized, which shows how small the latent is.

In the picture, the note-taker stops writing full cards and writes each remark in compact shorthand, one card per remark for all note-takers to share. When someone reads it, they expand the shorthand in their head into the version they care about.

When you would pick it: it is a model author's choice, and it matters most when you serve very long contexts at high concurrency. The cost is complexity. Kernels must be specialized for it, and support in serving engines arrived later than for grouped-query attention. If you are fine-tuning or converting models, MLA is harder to retrofit, though research on converting grouped-query models into MLA exists.

### Sliding window and local-global interleaving: only look at the recent past, mostly

What it is. In sliding window attention, each token attends only to the most recent fixed number of tokens instead of the entire past. Mistral's seven billion parameter model in 2023 used a window of four thousand and ninety-six tokens. Most current designs do not use the window everywhere. They interleave local layers, which use a short window, with global layers, which see everything.

The mechanism. A local layer's cache only ever holds the last window's worth of keys and values, so its memory is constant no matter how long the context grows. Its compute per token is also constant. Information from far back can still travel forward, because each layer's output already mixes in what earlier layers saw, so stacking layers stretches the effective reach. The global layers guarantee that precise long-range lookups remain possible. Google's Gemma three, released in 2025, uses five local layers for every global layer, with a local window of one thousand and twenty-four tokens. Its technical report showed that this kind of design cut the KV cache overhead in a long-context ablation from around sixty percent of memory to under fifteen percent, with little quality loss.

In the picture, most note-takers only keep a small tray of the last few hundred cards and throw out the oldest as new ones arrive. One floor in six still keeps the full cabinet.

When you would pick it: it is one of the cheapest and most robust ways to support long context. The cost is subtle. Pure sliding window models, with no global layers, lose the ability to retrieve a specific fact from far back. MiniMax reported in late 2025 that a hybrid sliding window experiment of theirs degraded as context grew, which they attributed to retrieval patterns that form early in pretraining and cannot easily be added later. Interleaving with full layers is the standard fix.

### Sparse attention: a quick skim, then a careful read

What it is. Sparse attention lets each query attend to a chosen subset of past tokens, picked by content rather than by recency. The current flagship example is DeepSeek Sparse Attention, introduced in the experimental V3.2 model in late 2025 and carried into the V3.2 release.

The mechanism. A small, cheap component called the lightning indexer scores every past token for each new query, using few heads and low precision, with serving code using eight-bit floating point. It then selects the top two thousand and forty-eight tokens, and the full attention, which in DeepSeek's case is MLA, runs only over those. The indexer still touches every past token, so its cost still grows with context length, but each touch is much cheaper than full attention. The expensive part, the careful read, becomes constant per token. DeepSeek's earlier research on native sparse attention, published in 2025, explored a related idea with compressed blocks and selected blocks learned end to end.

In the picture, before answering, the note-taker runs a finger down a thin card index that lists one word per card, picks the two thousand most promising cards, and only pulls those from the cabinet to read in full.

There is an important nuance for memory. Sparse attention mainly cuts compute and memory traffic, not cache capacity. The full cache is still stored, because you do not know in advance which cards the next query will want. Some newer designs store blocks off the fast memory and fetch only selected blocks. As of mid 2026, MiniMax had teased a block-level sparse attention for its upcoming M3 models with claims of up to about fifteen times faster decoding at a million tokens compared with its full-attention M2, but those are company claims from early profiling, not independent measurements.

When you would pick it: when you are serving contexts long enough that attention compute and cache reads dominate, typically beyond one hundred thousand tokens. The cost is engineering. You need kernels for the indexer and for gathering selected tokens, the indexer has its own cache, and selection is a learned guess that can miss.

### State space models and linear attention: replace the cabinet with a notebook

What it is. These are mechanisms that do not keep a record of every past token at all. They keep a fixed-size state that is updated as each token arrives, the way a recurrent neural network did, but designed so training can still run in parallel.

The mechanism, in two families. Linear attention starts from the observation that if you drop the softmax, attention can be rearranged: instead of comparing the query against every key, you keep a running matrix that accumulates the product of each key with its value, and the new query just reads from that matrix. The state is a fixed-size matrix per head, so memory and per-token compute are constant regardless of context length. Plain linear attention forgets badly, because everything gets added and nothing gets removed. Two improvements fixed much of that. Gating adds a learned decay so old content fades. The delta rule, used in DeltaNet and its gated variant Gated DeltaNet, makes each update a correction: the model checks what the state currently returns for this key, and writes only the difference between that and the new value, so it overwrites instead of piling up.

State space models came from signal processing. Mamba, published by Albert Gu and Tri Dao in December 2023, made the state update depend on the current input. That selection mechanism lets the model choose, per token, what to keep and what to drop, which earlier state space models could not do. Mamba's authors reported about five times the inference throughput of a similarly sized transformer and linear scaling in sequence length. Mamba-2, in 2024, showed a mathematical bridge between state space models and a form of linear attention, which is why the two families now look so similar.

In the picture, the note-taker keeps no cabinet. They keep one notebook page, and after each remark they rewrite the page to capture what still matters. Answering a question means reading only that page. The page never grows, so long meetings cost the same per question as short ones. The catch is obvious in the picture: if the meeting covered a phone number two hours ago and the page did not keep it, it is gone.

When you would pick it: pure state space or linear models shine at very long sequences where exact recall is not the point, such as audio, genomics, or streaming signals. For language, especially for agent work that needs to copy an exact string from far back, they fall short on recall-heavy tasks. That is why the frontier has moved to hybrids.

### Hybrid models: mostly notebooks, a few cabinets

What it is. A hybrid stacks mostly linear or state space layers with a minority of full attention layers. The linear layers carry the bulk of the computation cheaply, with constant memory. The few full attention layers keep the ability to look up anything exactly.

The mechanism. Because only a fraction of layers keep a growing cache, the KV cache shrinks roughly in proportion to that fraction, and long-context decoding speeds up accordingly. As of late 2026, the common ratio is about three linear layers to one full attention layer. Alibaba's Qwen3-Next, released in 2025 with eighty billion total parameters and about three billion active, uses Gated DeltaNet in thirty-six of its forty-eight layers and gated full attention in the rest, and the Qwen3.5 line kept that three to one pattern. Moonshot's Kimi Linear, released in late 2025, pairs its own refined delta-rule layer with MLA layers in roughly the same ratio, and its authors reported up to seventy-five percent less KV cache and up to six times faster decoding at a million tokens of context. NVIDIA's Nemotron line uses Mamba-2 layers mixed with attention. Several of these are also mixture of experts models, which is a separate axis covered in 03-architectures/01_mixture_of_experts.md.

In the picture, three floors out of four keep only a notebook page per note-taker, and every fourth floor keeps a full shared cabinet. Most of the building runs cheaply, and one floor in four can still look up the phone number.

The counterpoint matters. MiniMax used a hybrid of linear and full attention in its MiniMax-Text-01 model, then chose full attention for its M2 model in late 2025. Their published reasoning was that hybrids matched full attention on standard benchmarks at small scale but showed weaknesses in multi-hop reasoning at larger scale, that measuring this reliably was very expensive, and that serving infrastructure for linear attention was immature, with prefix caching and speculative decoding still open problems and linear state more sensitive to low precision. That is a credible, specific argument, and it is why hybrids are a live bet rather than settled practice.

When you would pick it: as a consumer, pick a hybrid when long-context throughput is the bottleneck and your evals show no loss on the recall patterns your agents actually rely on. The cost is that you are betting on newer kernels and newer serving support, and that your evals need to cover long-range exact recall, not just benchmark scores.

## What to do with this, and when to ignore it

The defaults. When choosing a self-hosted model, read three lines on the model card before anything else: the attention type, the number of key value heads or latent size, and the layer pattern. From those you can compute bytes per token of cache within a minute, and that number predicts how many concurrent long sessions you can serve more reliably than parameter count does. Prefer grouped-query or MLA models for long-context work. Treat FlashAttention-style kernels as a given and make sure your serving engine is actually using them for your model and card.

For hybrids and sparse attention, adopt them when you have measured that long context is your bottleneck, and only after an eval that tests what your system really does with long context: exact copying of identifiers, multi-hop lookups across tool results, needle-in-haystack retrieval at the lengths you actually use. Benchmarks that look fine at short context will not show you what MiniMax found.

The trade-off is always memory and speed against exact recall at distance. Grouped-query attention and MLA give up very little recall. Sliding window gives up recall within local layers and relies on global layers to recover it. Sparse attention gives up recall when the indexer misses. Linear layers give up recall by design.

When to ignore all this. If you use hosted frontier models through an API, you do not control any of it, and the provider's per-token prices already reflect their choices. Your levers are context engineering, prompt caching and routing, which have their own docs at 06-building/01_prompting_and_context_engineering.md and 04-inference/06_cost_latency_and_routing.md. Also ignore it if your contexts are short. Under roughly eight thousand tokens, attention is a small share of total compute and the weights dominate the memory, so architecture-level attention tricks barely move your bill.

## Scenarios where this pays off

Scenario one. You notice that your self-hosted agent cluster's throughput in tokens per second halves when the average session length doubles, even though GPU compute utilization stays low. Underneath, the KV cache is consuming memory so the engine can batch fewer sequences, and each decode step is reading more cache from HBM. The fix is a model with fewer key value heads or MLA, KV cache quantization to eight bits if evals allow, and prefix caching so shared system prompts and tool schemas are stored once. Re-measure concurrent sessions per node, not just latency.

Scenario two. You switch your retrieval pipeline from a model with full attention to a hybrid model for cheaper long-context serving, and the offline benchmark scores look identical. Two weeks later, support tickets show the agent quoting the wrong order identifier from a long tool result. Underneath, the linear layers summarized the context and the few full attention layers did not latch onto that exact string. The fix is an eval set of exact-copy and multi-hop questions at production context lengths, and either moving those lookups into structured tool calls or keeping the full attention model for that route.

Scenario three. Prefill time for one hundred and fifty thousand token prompts dominates your time to first token, and it scales worse than linearly as prompts grow. Underneath, prefill attention compute grows with the square of length, and at this size it outweighs the weight-related compute. The fix is to cache prefixes so repeated context is not re-prefilled, to chunk prefill so it interleaves with decode, and, if you control model choice, to prefer sparse or hybrid attention models for this workload.

Scenario four. A model card claims a one million token context window, and your team wants to drop RAG and just send everything. Underneath, the context window says what the model accepts, not what it uses well; local-global designs and sparse selection both trade some distant recall for cost, and every model degrades somewhat with length. The fix is to measure quality at your real lengths before redesigning, and to compare against retrieval, which is covered in 06-building/05_advanced_rag_agentic_and_graph.md.

Scenario five. You try to run a hybrid model on your serving engine and find that prefix caching or speculative decoding are disabled or slow for it. Underneath, a linear layer's state is a single summary of all prior tokens, so you cannot reuse part of it the way you can reuse part of a KV cache, and rolling back rejected speculative tokens requires saving state snapshots. The fix is to check your engine's support matrix before committing, and to budget for the missing optimizations when comparing costs.

## Questions to answer out loud

Why does FlashAttention speed attention up without changing its output?

Pause and answer.

Because the textbook implementation spends much of its time writing and reading the full score matrix to and from slow GPU main memory. FlashAttention processes blocks of queries, keys and values on fast on-chip memory, uses online softmax with a running maximum and running sum to rescale partial results, and never materializes the full matrix, so it does the same arithmetic with far less data movement.

Grouped-query attention cut the cache by a factor of eight in the seventy billion parameter example. What exactly was divided by eight, and what did the model give up?

Pause and answer.

The number of key value heads went from sixty-four to eight, and the cache is proportional to that count. Query heads stayed at sixty-four, so heads still ask different questions, but each group of eight now reads the same keys and values, losing some diversity in how past tokens are represented.

Why does multi-head latent attention need a separate uncompressed slice for position?

Pause and answer.

Because MLA saves work by folding the key up-projection into the query side, which only works if nothing position-dependent sits between them. Rotary embeddings rotate keys by position, which breaks the folding, so a small separate key component carries the rotary information while the rest stays compressed.

Does DeepSeek Sparse Attention reduce how much KV cache must be stored? Why or why not?

Pause and answer.

Not by itself. The lightning indexer must be able to score any past token, and the next query might select any of them, so the full MLA cache is still kept. What it reduces is the attention compute and cache reads per token, because full attention runs over two thousand and forty-eight selected tokens instead of the whole context.

Why have hybrids settled around three linear layers for every one full attention layer rather than going fully linear?

Pause and answer.

Because linear and state space layers compress the entire past into a fixed-size state, which is cheap but lossy, so exact recall of specific tokens from far back degrades. A minority of full attention layers restores that exact lookup, while the linear layers carry most of the computation with constant memory, cutting the cache roughly in proportion to the fraction of full layers.

## The practice problem

Goal: verify that you can predict KV cache size from a model config, and see the effect of grouped-query attention on real memory.

Pick a small open-weight model with grouped-query attention that runs on your laptop, such as a model in the one to three billion parameter range, using the Hugging Face Transformers library on CPU or Apple silicon. Before you run anything, open its configuration file and write down four numbers: number of layers, number of attention heads, number of key value heads, and head dimension. Then write down a prediction: the KV cache size in megabytes for a single sequence of eight thousand tokens in sixteen-bit precision, using two times layers times key value heads times head dimension times two bytes times tokens. Also write down what the size would be if the model used full multi-head attention instead.

Then measure. Run a forward pass over an eight thousand token input with caching enabled, take the returned past key values, and sum the bytes of every tensor in it. Compare to your prediction.

Pass: your measured cache size is within ten percent of your written prediction, and your multi-head counterfactual is larger by exactly the ratio of attention heads to key value heads. Fail: your prediction is off by more than ten percent, or you did not write the prediction down before measuring, or you cannot explain the gap by a specific mechanism such as a sliding window config, a different cache dtype, or layers that share caches.

## The thirty-second version

Attention scores a new token's query against every past key, softmaxes the scores and blends the past values, so prefill compute grows with the square of length and the KV cache grows linearly with it. FlashAttention keeps the maths identical but tiles the work onto fast on-chip memory with an online softmax, so it never writes the full score matrix to slow memory. Grouped-query attention shares each key value head across a group of query heads, cutting the cache by the group size, and multi-head latent attention stores one small compressed vector per token and expands it on use. Sliding window layers keep only recent keys and values, and current models interleave them with occasional global layers to keep long-range recall. Sparse attention uses a cheap indexer to pick a fixed number of past tokens for full attention, cutting compute per token but not stored cache. Linear attention and state space layers replace the cache with a fixed-size state that is cheap but lossy, which is why hybrids keep about one full attention layer in four.

## Sources, for reading, not listening

- https://arxiv.org/abs/2205.14135
- https://pytorch.org/blog/flashattention-3/
- https://arxiv.org/abs/2305.13245
- https://arxiv.org/abs/2405.04434
- https://vllm.ai/blog/deepseek-v3-2
- https://arxiv.org/html/2503.19786
- https://sebastianraschka.com/llm-architecture-gallery/models/gemma-3-27b.md
- https://arxiv.org/abs/2312.00752
- https://sebastianraschka.com/llm-architecture-gallery/hybrid-attention.md
- https://arxiv.org/abs/2510.26692
- https://huggingface.co/blog/MiniMax-AI/why-did-m2-end-up-as-a-full-attention-model
- https://venturebeat.com/technology/minimax-teases-upcoming-m3-model-with-new-sparse-attention-mechanism-and-15-6x-response-speed-boost
- https://developer.nvidia.com/blog/nvidia-hopper-architecture-in-depth/
