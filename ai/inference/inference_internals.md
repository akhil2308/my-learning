# LLM Inference Internals: Prefill, Decode and the KV Cache

*The foundation for all reasoning about LLM serving, cost and latency. It is a capacity-planning problem you already know, wearing a GPU.*

---

## In plain words

When a language model answers you, it does two very different jobs. First it reads your whole prompt, all at once. Then it writes the answer, one word-piece at a time, and each new piece needs a full trip through the model. Reading is fast and keeps the GPU busy. Writing is slow, because the GPU spends most of its time fetching the model's weights from memory rather than doing math. To avoid redoing work, the model keeps notes on every token it has seen, called the KV cache, and those notes take up a lot of GPU memory. Almost every question about LLM speed and price comes back to these three things.

## Why it matters: the problem

Say you run a FastAPI service in front of a self-hosted model on Kubernetes. Short prompts are snappy. Then a team starts sending forty-thousand-token documents, and three things happen at once. Users see a long blank pause before any text appears. Everyone else's streaming slows down. And under load, the server starts stalling responses halfway through, even though the CPU graphs look calm.

Without the model of prefill, decode and the KV cache, those three symptoms look like one vague "the model is slow" problem. With it, they are three separate, diagnosable causes: a long prefill, decode contention, and KV memory exhaustion. The same model explains why API providers charge more for output than input, why "be concise" saves money, and why batching is the whole game for serving (see `serving_throughput.md`).

## How it works

Follow one request: a two-thousand-token prompt that gets a three-hundred-token answer.

### Phase one: prefill, which processes the prompt

All two thousand input tokens go through the model **in parallel**, as one big matrix multiply per layer. This is **compute-bound**: the GPU's math units are the limit, and GPUs love this kind of work. Prefill determines the **time to first token, or TTFT**. It scales with input length, and somewhat worse than linearly, because attention compares every token with every other token.

### Phase two: decode, which generates the output

Now the model produces one token per forward pass, in sequence. Each pass must load **all of the model's weights** from GPU memory just to produce a single token. So decode is **memory-bandwidth-bound**: the math units sit idle, waiting for weights to stream in. Decode determines the **time per output token, or TPOT**, which is roughly constant per token.

Put together, latency looks like this.

```
latency ≈ TTFT(input_len) + output_tokens × TPOT
```

That says total latency is roughly the time to first token, which depends on input length, plus the number of output tokens times the time per output token. For our request, if TPOT were an illustrative thirty milliseconds, the three hundred output tokens alone would take about nine seconds, while the prefill of two thousand tokens might take well under a second.

Three consequences fall out of this. **Output tokens cost far more than input tokens**, which is why API pricing is asymmetric, with output commonly three to five times the input price and sometimes more. "Be concise" is a latency optimization and a cost optimization at the same time. And **batching fixes decode efficiency**: if one weight load can serve many sequences at once, you amortize the expensive part. That is the whole premise of `serving_throughput.md`.

*Pause here: if decode is limited by memory bandwidth, not math, what happens to the cost of one more sequence in the batch?*

It is nearly free, up to a point. The weights are being loaded anyway, so adding another sequence's math to the same pass costs very little. The limit becomes memory for that sequence's KV cache, which is the next topic.

### The KV cache

In attention, each token is turned into a key and a value vector, its K and V. To generate token N, the model attends to the keys and values of all the tokens before it. Without caching, it would recompute those for all N minus one prior tokens at every step. That is on the order of n squared work per token, and n cubed for the whole sequence. The fix: **store every token's K and V vectors after they are first computed**. Each new token computes only its own K and V and attends against the cache.

The cache is large, and it grows linearly with sequence length. Here is the formula and an example.

```
KV bytes ≈ 2 (K&V) × layers × kv_heads × head_dim × bytes_per_val × seq_len
e.g. a 70B-class model at fp16 ≈ ~0.3–0.5 MB per token
→ a 32k-token conversation ≈ 10–16 GB of GPU memory — for ONE sequence
```

In words: the bytes needed are two, for keys and values, times the number of layers, times the number of KV heads, times the size of each head, times the bytes per number, times the sequence length. For a seventy-billion-parameter-class model at 16-bit precision, that comes to roughly a third to half a megabyte per token. So a thirty-two-thousand-token conversation needs roughly ten to sixteen gigabytes of GPU memory, for one sequence.

To check that figure, take a Llama 2 70 billion-style configuration: eighty layers, eight KV heads, a head size of one hundred twenty-eight, and two bytes per value. Multiply it out and you get about 0.33 megabytes per token. Note that this already assumes grouped-query attention, explained below. With a full KV head for each of its sixty-four query heads, it would be eight times larger, about 2.6 megabytes per token.

So **GPU memory is the weights plus the KV caches of every sequence in flight**, and your concurrent capacity is a KV-memory budget. Little's Law applies unchanged: the number of sequences in flight equals the request rate times how long each one lasts (see `../../system-design/requests/queueing_theory.md`).

## The mental model

Think of a restaurant kitchen with one big walk-in fridge at the back. When a table's order arrives, the whole team preps every ingredient for it at once, in parallel. That is fast and keeps every cook busy. Then the dishes go out one course at a time, and for each course the cook has to walk to the fridge and back. The cooking takes seconds. The walk is what takes time.

The mapping: the order ticket is the prompt, and the parallel prep is prefill. Each course is one output token, and the walk to the fridge is loading the weights from memory, which is why decode is bandwidth-bound. Carrying ingredients for twenty tables in one trip is batching. Each table's notes on the counter, about what they ordered and what has already been served, are that sequence's KV cache. Counter space is GPU memory, and when it fills up, no new tables can be seated.

Where the analogy breaks: a real cook's notes for a table stay roughly the same size. A KV cache grows with every token generated, so a long conversation slowly eats the counter, even if nothing new is ordered.

## The techniques, from simple to deep

### Shrinking the KV cache

These exist because KV size limits how many sequences you can serve at once.

**Grouped-query and multi-query attention, or GQA and MQA.** Many query heads share a few KV heads, which makes the cache about four to eight times smaller. This is standard in modern models.

**KV quantization and sliding windows.** KV quantization stores the cache in 8 or 4 bits instead of 16. Sliding-window attention caps how far back the model attends, which caps how much it must cache.

**PagedAttention, from vLLM.** Instead of reserving one contiguous slab of memory per sequence sized for the maximum length, the cache is allocated in fixed-size pages. That kills fragmentation and makes it possible to share cache pages between requests with a common prefix. It is the operating system's virtual-memory idea applied to the KV cache (see `serving_throughput.md`).

**Prefix or prompt caching.** Keep the KV of a stable prefix, such as the system prompt plus tool schemas, across requests, so you pay its prefill only once (see `cost_engineering.md`).

### Quantization, on the weights side

Fewer bits per weight means less memory and faster decode. Because decode is bandwidth-bound, fewer bytes per weight means more tokens per second. Going from 16-bit floating point to 8-bit integers is close to lossless. Going to 4 bits with methods like AWQ and GPTQ costs a little quality for big wins (see `../AWQ & GPTQ.md`). It is why running a 4-bit seventy-billion-parameter model on modest hardware is viable at all.

### Latency anatomy: a debugging map

This is the most practical part. If the time to first token is high but streaming is fine once it starts, suspect a long input, a cold prompt cache, or queueing before prefill. If the first token comes quickly but streaming is slow, suspect the time per output token: contention in the batch, memory bandwidth, or the attention cost of a long context. If both get worse under load, suspect KV memory exhaustion, which leads to queueing and preemption (see `serving_throughput.md`).

Quick reference, the same map as a table:

If the time to first token is high but streaming is fine, suspect a long input, a cold prompt cache or queueing before prefill. If the first token is fine but streaming is slow, look at the time per output token: batch contention, memory bandwidth or the attention cost of a long context. If both degrade under load, suspect the key value cache running out of memory, which causes queueing and preemption, covered in the serving throughput doc.

Imagine it is 2 a.m. and your p ninety nine time to first token has tripled, while streaming speed looks normal. That points away from the GPU's decode health and toward prefill: maybe a deploy put a timestamp at the top of the system prompt and broke the prompt cache, or a new client is sending huge prompts and requests are queueing before prefill.

*Pause here: what single change makes an interactive app feel faster without making it any faster?*

Streaming. **Always stream for interactive user experience**, because the latency people perceive is the time to first token, not the total time (see the server-sent events section of `../../system-design/requests/async_request_patterns.md`).

## Practice Rep (60 min, pass/fail) — Session 30 [INTERVIEW-CRITICAL]

*This rep bundles this doc, `serving_throughput.md` and `cost_engineering.md` into one economics exercise.*

**The task: build the cost and latency model for a concrete agent workload**, as a spreadsheet or a `cost_model.py`. Here is what you are given. An agent makes eight LLM calls per task. Each call averages four thousand input tokens and five hundred output tokens. Sixty percent of the input is cacheable, because it is a stable system prompt plus tools. There are one hundred thousand tasks per day, using a frontier model at its posted prices.

Compute six things:

1. Tokens per day, in and out.
2. Cost per day, naive.
3. Cost per day with prompt caching on the cacheable portion.
4. The savings percentage, and where it comes from, using the levers in `cost_engineering.md`.
5. The split between time to first token and total latency, meaning prefill versus decode from `inference_internals.md`, and which lever helps which.
6. At what queries per second you would self-host, and what has to be true to break even, meaning utilization, from `serving_throughput.md`.

**Pass:** all six numbers are derived with stated assumptions. The caching savings are correctly attributed to input-token reduction on the cached fraction. And you can say which optimization cuts time to first token, namely prefill and caching, versus which raises throughput, namely batching, without conflating them.

**Fail:** output tokens are treated as cacheable, or latency levers and cost levers get muddled.

## Related

- `serving_throughput.md`
- `cost_engineering.md`
- `../foundations/transformers_attention.md`
- `../AWQ & GPTQ.md`
