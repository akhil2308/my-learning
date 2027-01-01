# Prefill, decode and the KV cache

## The short version

When a language model answers you, it does two very different jobs. First it reads your whole prompt in one go. Then it writes the answer one token at a time, and every new token is a complete trip through the model. The first job is called prefill. The second is called decode.

These two jobs stress the hardware in opposite ways. Reading the prompt is a lot of arithmetic done all at once, so it is limited by how fast the chip can calculate. Writing the answer is very little arithmetic per step, but every step has to pull the entire model out of memory again, so it is limited by how fast the chip can move bytes. That is why a model often pauses before the first word appears and then streams words at a steady rhythm, and why those two numbers get better or worse for completely different reasons.

What makes the writing phase affordable at all is a memory of work already done, called the key value cache, or KV cache. Without it, the model would re-read the entire conversation for every single new token. With it, the model keeps a small set of notes for every token it has seen and only does fresh work for the newest token. Those notes are what quietly fill your GPU memory in long conversations, and they are the main reason long context is expensive.

## The problem it solves, and where you meet it

Picture this. Your platform hosts an agent that runs on a self-hosted open-weight model, served with vLLM on a single large GPU. The agent has a long system prompt, about twelve thousand tokens once you count the instructions, the tool schemas and a few worked examples. Two complaints arrive in the same week. The first: in long agent sessions, users stare at a blank screen for two or three seconds before anything streams. The second: when about twenty people use it at once, new requests sit in a queue, and the GPU dashboard shows memory at over ninety percent, even though you know the model weights only take about half the card.

The wrong instincts are easy to reach for. You might assume the GPU is too slow and price out a card with more raw compute. You might lower the maximum output length, assuming long answers are the problem. You might suspect your FastAPI layer or the Python event loop, because that is code you own. None of these touches the real causes.

The real cause of the blank screen is prefill. Before the first token can appear, the model must process all twelve thousand system prompt tokens, plus the whole conversation so far, plus every tool result that has piled up. That work grows with the length of the input, and an agent's input grows every turn. The real cause of the full memory is the KV cache. Every active conversation keeps notes for every token it contains, and twenty conversations of twenty thousand tokens each add up to a lot of notes. Concurrency is capped by the cache, not by the weights.

The fixes follow from the causes. Reuse the computed notes for the shared system prompt across requests, which is prefix caching and has its own treatment in the serving doc. Keep the stable part of the prompt at the front so it can be reused. Cap the context length to what the product actually needs. Store the cache in a smaller number format. Prefer models whose attention design keeps fewer notes per token. And size the deployment with a simple memory calculation you will learn below, instead of by trial and error.

You meet this split everywhere. API pricing charges less for input tokens than for output tokens, and less again for cached input. Latency targets are reported as time to first token and time per output token, not as one number. Serving engines expose a setting for the maximum number of concurrent sequences and for the maximum model length, and both are really KV cache budgets. Out-of-memory errors at long context are usually cache, not weights.

The judgment this buys is telling apart two pairs of things that look identical from the outside. A response that is slow to start versus a response that is slow to stream. And memory that is full because of the model versus memory that is full because of the conversations.

## How it works

Start with what one forward pass does. The transformer and its attention mechanism have their own doc at 01-foundations/05_transformers_and_attention.md, so here is only the piece you need. At every layer, for every token, the model computes three vectors: a query, a key and a value. Attention lets a token look back at earlier tokens: its query is compared with the keys of every earlier token, those comparisons become weights, and the token takes a weighted blend of the earlier tokens' values. Causal masking means a token can only look backwards, never forwards.

Step one is prefill. When a request arrives, every prompt token is already known. So the model does not have to go one at a time. It stacks all the prompt tokens into one big matrix and pushes the whole matrix through each layer together. At each layer, the GPU loads a weight matrix from memory once and multiplies it against thousands of token vectors. Loading once and using thousands of times means a lot of arithmetic for every byte moved. That makes prefill compute-bound: the chip's arithmetic units are the bottleneck, and they are busy.

How much arithmetic? A useful rule of thumb is about two floating point operations per model parameter per token, plus an attention term that grows with the square of the prompt length. For an eight billion parameter model and a ten thousand token prompt, that is roughly one hundred sixty trillion operations before attention. A top data-centre GPU does on the order of a thousand trillion dense sixteen-bit operations per second at peak, and real kernels reach a fraction of peak, so you land in the range of a few tenths of a second. Double the prompt and you roughly double that, and a bit more at very long lengths because of the attention term.

Prefill produces two things. It produces the scores for the very first output token. And, as a side effect, it produces the keys and values for every prompt token at every layer. Those keys and values go into the KV cache.

Step two is time to first token. That is the wait for a free slot in the server's queue, plus prefill, plus sampling one token, plus network time. For long prompts, prefill dominates. This is why time to first token tracks input length and barely cares how long the answer will be.

Step three is decode. Now the model has one new token. It appends it to the sequence and runs a forward pass for that single token. At each layer it computes a query, key and value for just the new token, stores the new key and value in the cache, and runs attention: the new query against all the cached keys, then a blend of all the cached values. Then the next token is sampled, and the loop repeats until a stop token or a length limit.

Here is the crucial asymmetry. To produce that one token, the GPU still has to read every weight in the model from its main memory, the high bandwidth memory, or HBM, into the arithmetic units. But it only does about two operations per parameter, because there is only one token to multiply against. With sixteen-bit weights, that is about one operation per byte moved. A modern GPU can do hundreds of operations in the time it takes to move one byte from HBM. So during decode, the arithmetic units sit mostly idle, waiting for data. Decode is memory-bandwidth-bound. The doc at 04-inference/05_gpus_for_ai_engineers.md works through this ratio, called arithmetic intensity, in detail.

That gives you a clean lower bound on time per output token: the size of the weights divided by memory bandwidth. An eight billion parameter model in sixteen-bit form is about sixteen gigabytes. An H one hundred GPU moves about three point three five terabytes per second. Sixteen divided by three thousand three hundred and fifty is about five milliseconds per step, so a single user can never get more than roughly two hundred tokens per second from that setup, no matter how much compute the chip has. Real numbers are lower, because the cache also has to be read each step and kernels are not perfect.

Step four is why the cache exists, and why it is exact. Without a cache, generating token number one thousand would mean recomputing keys and values for all nine hundred and ninety-nine earlier tokens, at every layer, and then doing it again for token one thousand and one. Total work would grow with the square of the output length. But because of causal masking, an earlier token's key and value depend only on tokens before it. Adding new tokens later never changes them. So computing each key and value once and storing it is not an approximation. It produces exactly the same result as recomputing. The cache trades memory for compute, and the trade is free of any quality cost.

Step five is the memory math, which is the single most useful calculation in this doc. For each token, the cache stores one key vector and one value vector, at every layer, for every key value head. So the bytes per token are: two, for key and value, times the number of layers, times the number of key value heads, times the head dimension, times the bytes per number.

Walk it through for Llama three, seventy billion. Its configuration file lists eighty layers, sixty-four query heads but only eight key value heads, and a head dimension of one hundred twenty-eight. In sixteen-bit numbers, that is two bytes each. Two times eighty times eight times one hundred twenty-eight times two is three hundred twenty-seven thousand six hundred and eighty bytes, about a third of a megabyte per token. An eight thousand token conversation therefore holds about two and a half gigabytes of cache. A conversation at one hundred twenty-eight thousand tokens holds about forty gigabytes, which is half of an eighty gigabyte H one hundred for one user. Meanwhile the weights themselves, seventy billion parameters at two bytes, are about one hundred forty gigabytes, so you already need two such GPUs before a single conversation starts.

If that model had kept a full key value head for each of its sixty-four query heads, the cache would be eight times larger, about two and a half megabytes per token. That one design choice, sharing key value heads, is the difference between a long-context model being servable and not.

Step six is what you can now predict. The number of concurrent conversations is roughly the GPU memory left after weights and working space, divided by the cache per token times the average tokens per conversation. Decode steps get slower as conversations get longer, because each step reads the cache as well as the weights, and for long contexts the cache read can rival the weight read. And the server's throughput, meaning total tokens per second across all users, is a different number from the speed one user feels.

Step seven is the metrics that fall out. Time to first token measures prefill and queueing. Time per output token, also called inter-token latency, measures decode. End-to-end latency is time to first token plus time per output token times the number of output tokens. And aggregate throughput measures how well the server shares each weight read across many users. This is also why most hosted APIs charge several times more per output token than per input token: input tokens are processed in a dense, efficient batch, while each output token needs its own pass that leaves the arithmetic units underused.

## The picture to hold in your head

Picture a translator at a desk. Across the room, on a shelf, sits a huge reference binder: every rule of grammar and every word the translator knows. This binder is the model's weights. The translator's own brain is the GPU's arithmetic units, and it is very fast. The walk to the shelf and back, carrying that heavy binder, is memory bandwidth, and it is slow.

Prefill is the translator receiving the source document. They carry the binder over once, spread all the pages of the source out on the desk, and process every page against the binder in one sitting. As they go, they write a sticky note for each sentence: a short label saying what the sentence is about, and a short summary of what it says. The label is the key. The summary is the value. The sticky notes go on the desk. One carry of the binder serves thousands of sentences, so the translator's brain is the bottleneck, which is compute-bound work.

Time to first token is how long it takes from the document landing on the desk to the first translated word being written: mostly the reading time, plus any wait for the translator to be free.

Decode is writing the translation, one word at a time. And here is the painful rule of this job: for every single word, the translator must carry the whole binder over from the shelf again and flip through all of it. Then, before writing the word, they glance across every sticky note on the desk, compare their current thought against each label, and lean on the summaries of the notes that match. They write the word, add a new sticky note for it, and walk the binder back. The translator's brain is barely working. The walk is the bottleneck. That is a memory-bandwidth-bound job, and the time per word is basically the time of one round trip with the binder.

The sticky notes are the KV cache. Without them, the translator would have to re-read the entire source document and everything written so far, before every single word. With them, they only process the newest word. And the notes never need rewriting, because what an earlier sentence says does not change when you write a later one. That is causal masking.

The desk is GPU memory. The binder's shelf space takes part of it, and the sticky notes take the rest. A long document means a desk covered in notes. Twenty documents at once means twenty piles. When the desk is full, no new document can start, which is your queue of twenty users. Grouped key value heads are like writing one sticky note shared by several readers instead of one per reader: fewer notes, same desk.

What the analogy gets right: the two phases, the reason one is compute-bound and the other is bandwidth-bound, why the cache is exact, and why memory, not speed, caps concurrency. It also sets up the next doc nicely: if twenty translators could share one carry of the binder, each walk would serve twenty words. That is batching.

Where it breaks: a real GPU does not flip through weights one page after another; it streams them in parallel across many memory channels. The sticky notes are not one per token but one per token per layer per key value head, so the real desk holds many thin layers of notes. And attention is not a polite glance; it is an exact weighted average over every note, which is why reading the cache costs real bandwidth at long lengths.

## The types, from simple to deep

The variants that matter here are the ways people shrink, cap or move the KV cache, plus one technique that blends the two phases. They are ordered from the plain baseline to the most invasive.

### The plain full cache

This is the baseline every engine starts with. Every token gets a key and a value at every layer for every key value head, stored in sixteen-bit numbers, kept for the life of the request. In the translator picture, every sentence gets its full sticky note and nothing is ever thrown away. You pick it because it is exact and simple. It costs memory linearly in sequence length and in the number of concurrent requests, and the read cost per decode step grows with context. Everything below is a way to pay less for it.

### Fewer key value heads: grouped-query and multi-query attention

Instead of every query head having its own key and value head, several query heads share one. Multi-query attention shares a single key value head across all query heads. Grouped-query attention, the common middle ground, shares one key value head across a group, like the eight key value heads serving sixty-four query heads in Llama three, seventy billion. The cache shrinks by the sharing ratio, eight times in that example. This is an architecture choice made before training, so as a builder you get it by picking a model that has it, not by flipping a switch. The quality cost is small enough that nearly every recent open model uses it. The design itself is covered in 03-architectures/02_efficient_attention_and_hybrid_models.md.

### A smaller number format for the cache

You can store keys and values in eight-bit floating point, FP eight, instead of sixteen-bit. That halves the bytes per token. vLLM's documentation describes its FP eight cache as allowing roughly double the space for cache allocation, which means roughly double the concurrent tokens, with typically minimal accuracy loss when scales are calibrated. It also notes that, at the time of writing, its version does not deliver a latency gain, because the cache is converted back before attention rather than used directly. In the translator picture, the sticky notes are written in smaller handwriting. You pick it when memory caps your concurrency or your context length. The cost is a small, model-dependent accuracy risk, which you should measure on your own evaluation set. Number formats have their own doc at 04-inference/04_quantization.md.

### Capping the cache: sliding windows and attention sinks

Some models, or some layers within a model, only attend to the last few thousand tokens, called a sliding window. Their cache for those layers has a fixed maximum size no matter how long the conversation gets. In the picture, the translator keeps only the most recent sticky notes on the desk and bins older ones. Hybrid designs mix a few full-attention layers with many windowed ones, so most layers have a small, bounded cache while a few still see everything. Researchers also found that models put a lot of attention on the very first tokens, so streaming methods keep those first few notes, called attention sinks, plus the recent window. You pick these by choosing a model trained for them. The cost is that windowed layers cannot directly see far-back details, which is acceptable for chat and risky for tasks that need exact recall of something early in a long document.

### Compressing keys and values into a latent: multi-head latent attention

DeepSeek's models introduced multi-head latent attention. Instead of caching full keys and values, the model caches one small compressed vector per token per layer, and expands it back into keys and values when needed. The cache shrinks a lot compared with standard attention, while the model keeps the expressiveness of many heads. In the picture, each sticky note becomes a tight shorthand code that the translator can expand on the fly. You get it by picking a model built this way. The cost is more complex kernels and some extra compute during attention, which is a good trade in a bandwidth-bound phase. The details are in the efficient attention doc.

### Evicting or merging cache entries

Research methods such as H two O, short for heavy-hitter oracle, and SnapKV look at which past tokens actually receive attention and drop or merge the ones that rarely do. In the picture, the translator throws away sticky notes they have not glanced at in a long time. This works on a model you already have, at serving time. The cost is that it is approximate: unlike everything above it, it can change the output, and a token that looked unimportant early can matter later. Treat it as an experiment for very long contexts, not a default.

### Moving the cache: offloading and tiers

The cache does not have to live only in GPU memory. Engines and add-on layers can move cold cache blocks to CPU memory or even local disk, and pull them back when a request resumes. This turns the cache into a tiered store, much like Redis in front of PostgreSQL. In the picture, older sticky notes go into a filing cabinet next to the desk instead of the bin. It pays off when many requests share or resume long contexts, such as agent sessions that pause for a tool call. The cost is transfer time: pulling notes back over the CPU link is far slower than reading them from HBM, so it only wins when the alternative is recomputing a long prefill. Reuse across requests, which is where this gets powerful, is covered in 04-inference/02_serving_at_scale.md.

### Blending the phases: chunked prefill

Finally, a scheduling technique rather than a storage one. A long prefill can hog the GPU for hundreds of milliseconds, stalling every other user's decode step and making their streams stutter. Chunked prefill splits a long prompt into pieces and processes one piece alongside the ongoing decode steps of other requests in each iteration. In the picture, the translator reads a few pages of the new document on each binder trip while still writing one word for each existing job. It smooths inter-token latency for everyone at the cost of slightly longer time to first token for the long request. This is the bridge into batching, and it is treated properly in the serving doc.

## What to do with this, and when to ignore it

The defaults to reach for are few. Always measure time to first token and time per output token separately, in your tracing, as two attributes on the generation span; one combined latency number hides which phase is hurting. Do the KV cache arithmetic from the model's configuration file before you choose hardware or set concurrency limits. Set the engine's maximum model length to what your product needs, not the model's maximum, because the engine reserves cache budget against it. Turn on prefix caching and keep your stable prompt content at the front. Prefer models with grouped-query attention or latent attention for long-context work. Try an FP eight cache when memory is your constraint, and check quality on your own evaluation set before you ship it.

The trade-offs to hold: anything that makes the cache smaller trades memory for either a small accuracy risk or a model choice. Anything that helps time to first token, such as dedicating the GPU to one long prefill, tends to hurt everyone else's time per output token, and the reverse. And faster compute helps prefill, while faster memory helps decode.

When to ignore most of this: if you only call hosted APIs at modest volume, you cannot touch the cache layout or the engine. What still matters is the shape of it: keep prompts lean, order them so the provider's prompt caching hits, and remember that output tokens are the expensive ones. Also, for short prompts and short answers, a few hundred tokens each way, network time and queueing dominate, and optimising prefill or decode is wasted effort. And do not chase cache eviction research methods unless you have measured that full-precision cache memory is your binding constraint and the cheaper options above are exhausted.

## Scenarios where this pays off

The first scenario: streaming looks fast, but a multi-step agent run feels sluggish end to end. Each individual response streams smoothly. Underneath, every step of the agent loop sends the entire growing conversation, with every tool result appended, and every step pays a full prefill before its first token. Ten tool calls means ten prefills of an ever-longer context, and the time to first token stacks up. The fix is to make each step's prefix reusable: keep the system prompt and tool schemas identical and at the front, append rather than rewrite history, enable prefix caching, and compact old tool output, which is covered in 07-agents/04_harness_engineering_and_long_running_agents.md.

The second scenario: under load, latency spikes suddenly and the vLLM logs mention preemption. Mechanism: the KV cache ran out of blocks. To make room, the engine evicts some running sequences and later recomputes their prefill from scratch, which is wasted work at the worst time. The fix is to cap concurrency to what your cache math allows, reduce the maximum model length, move to an FP eight cache, or add GPU memory. Preemption is a symptom of cache budget, never of a code bug.

The third scenario: you upgrade to a GPU with roughly double the compute, and single-user tokens per second barely moves. Mechanism: decode is bound by memory bandwidth, and the new card's bandwidth went up much less than its compute. The fix is to compare bandwidth, not compute, when you buy for decode; to shrink the bytes each step reads by quantizing the weights; or to do more useful work per weight read with speculative decoding, which has its own doc at 04-inference/03_speculative_decoding.md.

The fourth scenario: a report-generation workflow costs far more than the token count of its prompts suggests. Mechanism: it produces long outputs, and output tokens are priced higher because each one needs its own bandwidth-bound pass. The fix is to constrain the output, for example with a structured format that drops filler, generate long boilerplate from templates rather than the model, or route the long writing step to a cheaper model, which 04-inference/06_cost_latency_and_routing.md covers.

The fifth scenario: a RAG endpoint has acceptable answers but a slow start, and the delay grows when you raise the number of retrieved chunks. Mechanism: thirty chunks of five hundred tokens is fifteen thousand tokens of prefill, so time to first token scales with retrieval depth. The fix is to rerank and pass fewer, better chunks, and to put stable content before variable content so the cached prefix is as long as possible. The retrieval side is in 06-building/03_retrieval_augmented_generation.md.

## Questions to answer out loud

Why is prefill compute-bound while decode is bandwidth-bound, on the same GPU and the same model?

Pause and answer.

In prefill, each weight matrix is loaded from HBM once and multiplied against thousands of prompt tokens, so there are many operations per byte moved and the arithmetic units are the limit. In decode, the same weights are loaded for a single token, about one operation per byte at sixteen-bit, far below what the chip can compute per byte, so the units wait on memory.

Why is the KV cache exact rather than an approximation?

Pause and answer.

Causal masking means a token's key and value depend only on tokens before it. Later tokens never change them. So storing them once and reusing them gives bit-for-bit the same attention result as recomputing them every step.

Work out the cache per token for a model with thirty-two layers, eight key value heads and a head dimension of one hundred twenty-eight, in sixteen-bit numbers.

Pause and answer.

Two for key and value, times thirty-two layers, times eight heads, times one hundred twenty-eight, times two bytes. That is one hundred thirty-one thousand and seventy-two bytes, one hundred twenty-eight kibibytes per token, so about one gigabyte for an eight thousand token conversation.

A user says the model is slow. What two measurements do you take first, and what does each point to?

Pause and answer.

Time to first token and time per output token. A high time to first token points at prefill length or queueing, fixed by shorter or reusable prompts and admission control. A high time per output token points at decode bandwidth or an overloaded batch, fixed by smaller weights, speculative decoding, or fewer concurrent sequences per GPU.

Why does grouped-query attention matter more to a serving engineer than to someone running one chat on a laptop?

Pause and answer.

It divides the cache per token by the sharing ratio. On a server, cache memory caps how many conversations fit at once and how long they can be, so an eight times smaller cache means many more concurrent users per GPU. On a laptop with one short chat, the weights dominate memory and the cache rarely binds.

## The practice problem

Measure the two phases on your laptop with a small model. Use Ollama or llama.cpp with a small open model of around one to three billion parameters. Ollama's generate endpoint returns, with each response, the prompt evaluation count and duration, which is your prefill, and the evaluation count and duration, which is your decode.

Before running anything, write down three predictions. First, the ratio of prefill time for a four thousand token prompt to prefill time for a five hundred token prompt. Second, whether time per output token will change noticeably between those two prompt lengths, and in which direction. Third, from the model's configuration, which lists layers, key value heads and head dimension, the KV cache size in megabytes for a four thousand token context at sixteen-bit, and compare it later with the KV buffer size that llama.cpp prints in its startup log for that context setting.

Then run each prompt length three times with a fixed output of two hundred tokens, at temperature zero, and take the median.

Pass if all three predictions hold: your prefill ratio lands within fifty percent of the measured ratio, your direction for time per output token is correct, and your cache size estimate is within twenty percent of the logged figure. Fail if any one of the three misses. A fail is useful only if you can then name the mechanism you mispredicted.

## The thirty-second version

Prefill processes the whole prompt in one pass, loading each weight once for thousands of tokens, so it is compute-bound and drives time to first token. Decode produces one token per pass and must re-read every weight for that single token, so it is bandwidth-bound and drives time per output token. The KV cache stores each token's key and value at every layer, and it is exact because causal masking means past keys and values never change. Cache bytes per token are two, times layers, times key value heads, times head dimension, times bytes per number, which for Llama three, seventy billion is about a third of a megabyte. The cache, not the weights, usually caps how many conversations a GPU can hold at once. Faster compute helps prefill, faster memory helps decode, and sharing one weight read across many users is the whole game of serving.

## Sources, for reading, not listening

- vLLM blog, Easy, Fast, and Cheap LLM Serving with PagedAttention: https://vllm.ai/blog/vllm
- Kwon and others, Efficient Memory Management for Large Language Model Serving with PagedAttention: https://arxiv.org/abs/2309.06180
- Meta Llama 3 70B Instruct configuration file, mirrored on Hugging Face: https://huggingface.co/Undi95/Meta-Llama-3-70B-Instruct-hf/raw/2bcd48402843d6ce93110dadeeebc015790cccd7/config.json
- NVIDIA H100 product page, memory capacity and bandwidth: https://www.nvidia.com/en-us/data-center/h100/
- vLLM documentation, Quantized KV Cache: https://docs.vllm.ai/en/latest/features/quantization/quantized_kvcache.html
- Agrawal and others, Taming Throughput-Latency Tradeoff in LLM Inference with Sarathi-Serve: https://arxiv.org/abs/2403.02310
- DeepSeek-V3 Technical Report, for multi-head latent attention context: https://arxiv.org/pdf/2412.19437
