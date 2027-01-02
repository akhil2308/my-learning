# LLM Serving and Throughput: vLLM, Batching, Speculative Decoding

*How inference servers turn the raw mechanics of prefill, decode and the KV cache into high-throughput services.*

---

## In plain words

A GPU serving a language model wastes most of its power if it handles one request at a time. Inference servers like vLLM exist to keep it busy: they run many requests together, pack their memory tightly, reuse work that requests share, and even guess ahead to produce several tokens per step. This doc covers those tricks and the metrics that tell you whether they are working. It matters whether you self-host with vLLM, TGI or SGLang, or just want to understand why your API provider behaves the way it does. The raw mechanics underneath are in `inference_internals.md`.

## Why it matters: the problem

Say you deploy an open model on a Kubernetes pod with one big GPU, behind a FastAPI gateway. A naive server takes eight requests, runs them together, and waits until all eight finish before starting the next group. One request asks for a two-thousand-token essay, the other seven want one-line answers. The seven finish quickly and then sit there, holding their slots, until the essay is done. Meanwhile new requests pile up in the queue. Your GPU dashboard says the card is busy, yet throughput is terrible and the p ninety nine latency is awful.

The fix is not a bigger GPU. It is a smarter scheduler and a smarter memory allocator. That is what modern serving stacks are, and it is why the same hardware can serve many times more traffic under vLLM than under a naive loop.

## How it works

Start from the one fact that drives everything: **decode is memory-bandwidth-bound**. Each decode step loads all the model's weights from memory to produce one token per sequence. That weight load is the expensive part, and it can serve many sequences' next-token math almost for free. So batching multiplies throughput.

Now follow a busy server through a few steps with continuous batching. At step one, there are sixteen sequences in the batch. After that step, two of them emit their end-of-sequence token. The scheduler removes them right away and, at the very next step, pulls two waiting requests from the queue into those slots. Their prompts get prefilled, and from then on they decode alongside the others. At no point does a short request wait for a long one, and at no point does a free slot sit empty while requests are queued. **The scheduler works per iteration, not per batch.**

Behind the scheduler, the memory allocator does the same kind of trick for the KV cache. Instead of reserving one big contiguous block per request sized for the maximum possible length, it hands out small fixed-size pages as each sequence grows. When two requests start with the same system prompt, they point at the same physical pages. That is PagedAttention, and it is what lets so many sequences fit on one GPU.

*Pause here: if batching is nearly free, why not batch everything into one enormous batch?*

Because it stops being free. Bigger batches raise total throughput but also raise each sequence's time per token, through contention, and they eat KV memory. **Throughput versus latency is a scheduler policy**, set with batch-size caps and priority queues, the same knobs as any queueing system (see `../../system-design/requests/queueing_theory.md`).

## The mental model

Think of a city bus versus a tour bus. A tour bus picks up a group, drives the whole route, and only takes new passengers once everyone from the last group has got off at the final stop. A city bus lets people off and on at every stop. It stays full all day, and nobody waits for a stranger's long trip to finish.

The mapping: the bus is the GPU, and each stop is one decode iteration. The passengers are sequences. The tour bus is static batching, and the city bus is continuous batching. The seats are KV-cache memory. A seat-booking system that assigns individual seats, instead of reserving whole rows per group, is PagedAttention. Families sharing the same row of seats is prefix sharing. And the dispatcher deciding how full to let the bus get is the scheduler policy.

Where the analogy breaks: a bus moves at the same speed with five passengers or fifty. A GPU doesn't. Every extra sequence in the batch slows each token a little, which is exactly the throughput-versus-latency trade.

## The techniques, from simple to deep

### Continuous batching, the big idea

**Static, or naive, batching** groups N requests and runs them until all of them finish. Short requests wait for the longest one. New arrivals wait for the whole batch. Utilization is terrible.

**Continuous, or in-flight, batching** schedules per iteration. At every decode step, finished sequences leave and queued requests join immediately. The GPU stays full, with no convoy effect. **This single idea is most of vLLM's famous throughput gain.**

The trade, again: bigger batches mean higher throughput and higher per-token latency. Tune it with batch-size caps and priority queues.

### PagedAttention and prefix sharing

vLLM allocates KV caches as fixed-size **pages**, instead of contiguous reservations sized for the maximum length. That brings three wins, from simple to clever.

First, there is almost no fragmentation, so more sequences fit on each GPU. Throughput is a KV-memory game.

Second, **copy-on-write prefix sharing**. Requests that share a prefix physically share those KV pages, for example many requests with the same system prompt, or best-of-N sampling from one prompt. A page is only copied when one of them needs to change it.

Third, **SGLang's RadixAttention** generalizes this. It keeps a radix tree over the KV caches of all recent requests, evicting the least recently used. A radix tree is a prefix tree, so any new request automatically reuses the longest matching prefix from any earlier one. That is huge for agent workloads, which re-send a growing transcript on every step.

Going further, **Mooncake**, from Moonshot AI, the team behind Kimi, takes prefix caching datacenter-wide. It keeps a distributed KV pool across the cluster's CPU memory and SSDs, so any node can reuse prefixes computed on any other node.

You can also attack the KV size in the model itself. **Multi-head latent attention, or MLA**, from DeepSeek, compresses the KV cache by roughly ten times as part of the architecture. It is the same memory game, solved in the model instead of in the allocator.

Underneath all of this sit **FlashAttention** kernels. FlashAttention computes attention in tiles that fit in the GPU's fast on-chip memory, so it never writes the full N-by-N attention matrix out to the GPU's main memory, called HBM. That removes most of attention's memory traffic, which is what keeps prefill compute-bound rather than memory-bound in the first place.

### Speculative decoding

Decode leaves compute idle, because it is bandwidth-bound. Speculative decoding spends that idle compute on guessing. A small, cheap **draft model** proposes k tokens. The big model then **verifies all k in one parallel pass**, which is prefill-shaped work and so costs about the same as one normal decode step. If the guesses are accepted, you get several tokens for roughly one big-model step: up to k plus one, because the verification pass also yields the big model's own next token. If a guess is rejected, you keep the longest valid prefix plus the big model's own token at the point of rejection.

**It is lossless.** A rejection-sampling rule decides which drafted tokens to accept, and it makes the output distribution identical to running the big model alone. So it is pure speedup, typically two to three times, not a quality trade.

There are variants. Medusa and EAGLE do self-speculation: extra decoding heads on the big model itself make the guesses, so there is no separate draft model. N-gram lookup drafts guess by copying spans that already appeared in the prompt or output.

It works best when text is predictable, like code and boilerplate. On high-entropy output, where the next token is genuinely hard to guess, the gain is low.

*Pause here: why does speculative decoding help a coding assistant more than a creative-writing tool?*

Because code is full of predictable tokens, like closing brackets, repeated variable names and boilerplate, so the draft is right more often and more tokens get accepted per big-model step. Creative text is less predictable, so more drafts are rejected and the speedup shrinks.

### Serving metrics, the RED of LLMs

RED is the classic service-metrics trio of rate, errors and duration. Here is the LLM version.

```
TTFT      time to first token        (prefill + queueing)  → p50/p99
TPOT/ITL  time per output token      (decode health)
Throughput  tokens/sec (system)      — the capacity number
Goodput    requests meeting BOTH TTFT & TPOT SLOs — the honest metric
+ KV cache utilization, queue depth, preemption/eviction rate
```

Read it line by line. Time to first token, or TTFT, covers prefill plus any queueing, and you track its median and p ninety nine. Time per output token, or TPOT, also called inter-token latency or ITL, tells you about decode health. Throughput is tokens per second for the whole system, the capacity number. **Goodput is the number of requests that meet both your TTFT and TPOT service-level objectives**, and it is the honest metric. On top of those, watch KV cache utilization, queue depth, and the preemption or eviction rate.

Chasing raw tokens per second alone produces giant batches that violate latency targets. Set the service-level objectives first, then maximize goodput.

### Ops notes for self-hosting

**Preemption.** When KV memory runs out mid-flight, the server evicts some sequence and recomputes it later. Users see it as a stall in the middle of a stream. Watch the preemption counter. If it is climbing, you are admitting more requests than you can hold, and the fix is admission control (see `../../system-design/requests/backpressure_load_shedding.md`).

**Prefill and decode interference.** A giant incoming prompt's prefill can stall everyone else's decode. One fix is chunked prefill, which splits the big prefill into pieces and interleaves them with decode steps. That is the idea from Sarathi-Serve, and it is now a stock vLLM flag. The frontier fix is to disaggregate prefill and decode onto separate GPU fleets, the DistServe and Splitwise pattern, which Mooncake runs at scale.

Imagine it is 2 a.m. and users report that streaming answers freeze for a second or two, at random, then carry on. GPU utilization looks fine. Check two counters: preemptions, which mean you are over-admitting and evicting sequences, and incoming prompt lengths, which reveal huge prefills stalling everyone's decode. The first calls for admission control, the second for chunked prefill.

**Multiple GPUs.** For a model too big for one card, use tensor parallelism, which splits each layer's weight matrices across several GPUs and needs a fast interconnect between them. At larger scale, add pipeline parallelism, which puts different layers on different GPUs, or expert parallelism, which spreads a mixture-of-experts model's experts across GPUs.

**Autoscaling LLM pods.** Scale on queue depth or KV utilization, not CPU (see `../../system-design/compute/horizontal_scaling_autoscaling.md`). Cold starts are brutal, because tens of gigabytes of weights must load before a pod serves anything, so keep warm pools.

**Stack choices.** vLLM is the default, with the broadest ecosystem. SGLang brings the radix cache and fast structured output. TGI is Hugging Face's server. TensorRT-LLM gives NVIDIA-tuned peak performance at the cost of more build pain. And llama.cpp and Ollama cover local, CPU and Mac use; your M5 runs this class.

## Practice rep (50 min, pass/fail)

Fifty minutes, pass or fail. You don't need a GPU for this one. First you build a toy scheduler in plain Python, then you measure a real streaming endpoint. Write your predictions down before you run anything.

1. **Tour bus versus city bus, 20 minutes.** Write a small simulator with eight batch slots. Generate 200 requests that arrive over time, where most want 20 to 50 output tokens and about one in ten wants 1,000 or more. On every simulated step, each active sequence emits one token. Implement static batching, which fills eight slots and waits until all of them finish, and continuous batching, which refills a slot on the very step it frees up. Before running, predict how much higher continuous batching's tokens per step will be, and what happens to the p ninety nine completion time of the short requests. Then record total steps, average tokens per step, and p fifty and p ninety nine request latency in steps, for both schedulers.
2. **Measure TTFT and TPOT, 20 minutes.** Pick a streaming endpoint: Ollama with a small model on your Mac, or any hosted API that streams. Send 20 requests with a short prompt, then 20 with a long prompt of a few thousand tokens. Put a unique number at the start of each long prompt, so a prefix cache can't hide the prefill work. Timestamp the first token and every later token with `time.perf_counter`. Predict first which metric the long prompt moves the most: time to first token, or time per output token. Then compute p fifty and p ninety nine of each.
3. **Goodput, 10 minutes.** Set two service-level objectives yourself, for example time to first token under one second and time per output token under 50 milliseconds. Compute goodput for both runs, meaning the fraction of requests that met both targets. Finish with one paragraph: if goodput collapsed only on long prompts in production, which technique from this doc would you reach for first, and why.

**Pass:** the simulator's numbers, saved in a `serving_lab.md` file, show continuous batching with more tokens per step than static batching and a lower p ninety nine for short requests. Your written prediction about which metric the long prompt moves was made before measuring, and is checked against the data. Goodput is computed for both runs, with your targets stated. The final paragraph names a specific technique, such as chunked prefill or disaggregated prefill, and ties it to the prefill-versus-decode interference it fixes.

**Fail:** any prediction written after the run, a report that gives only tokens per second with no latency percentiles, or a final paragraph that says "get a bigger GPU."

## Self-check (5 questions, answers at bottom)

1. Why does batching multiply decode throughput almost for free, and why does it stop being free as the batch grows?
2. Name the three wins of paging the KV cache, and say why RadixAttention matters so much for agent workloads.
3. Why is speculative decoding lossless, and on what kind of output does it help the least?
4. Why is goodput a more honest metric than raw tokens per second?
5. It's 2 a.m., streaming answers freeze for a second or two at random, and GPU utilization looks fine. Which two things do you check, and what is the fix for each?

---

<details><summary>Answers</summary>

1. Decode is memory-bandwidth-bound. Every step has to load all the weights anyway, and that one load can feed the next-token math for many sequences at once. But each extra sequence adds contention, so per-token latency rises, and each one takes KV-cache memory. So the batch size is a throughput-versus-latency policy, set with caps and priority queues.
2. First, almost no fragmentation, so more sequences fit on each GPU. Second, copy-on-write prefix sharing, so requests with the same system prompt share the same physical pages. Third, RadixAttention generalizes that with a prefix tree over recent requests' caches, so any new request reuses its longest matching prefix. Agents re-send a growing transcript on every step, so nearly all of each request is a prefix the server has already computed.
3. A rejection-sampling rule decides which drafted tokens to accept, and it makes the output distribution identical to running the big model alone. So it's pure speed, not a quality trade. It helps least on high-entropy output, like creative writing, where the draft guesses wrong often and few tokens get accepted per big-model step.
4. Because you can push tokens per second up with giant batches that blow your latency targets. Goodput counts only the requests that met both the time-to-first-token and the time-per-output-token objectives, so it measures the capacity users actually feel. Set the objectives first, then maximize goodput.
5. Check the preemption counter, and check incoming prompt lengths. A climbing preemption counter means you're admitting more requests than KV memory can hold, so sequences get evicted and recomputed; the fix is admission control. Huge incoming prompts mean their prefill is stalling everyone's decode; the fix is chunked prefill, or, at the frontier, running prefill and decode on separate GPU fleets.

</details>

## Related

- `inference_internals.md` covers the mechanics.
- `cost_engineering.md` covers the bill.
- `../../system-design/requests/queueing_theory.md` is the same discipline, GPU edition.
