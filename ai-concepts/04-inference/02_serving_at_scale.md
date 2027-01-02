# Serving at scale

## The short version

A single request to a language model wastes most of a GPU. During the writing phase, the chip spends almost all its time hauling the model's weights out of memory, and only a sliver of time doing arithmetic with them. Serving at scale is the craft of making that one expensive haul of the weights do useful work for many users at once, without making any single user wait too long.

That craft comes down to a handful of ideas. Put many conversations into the same step, and let them join and leave that step freely instead of waiting for each other. Store each conversation's working memory in small fixed-size pages, so memory is not wasted on empty reserved space. Remember work that many requests share, like a long system prompt, so it is computed once. Split the reading phase and the writing phase onto different machines when they get in each other's way. And when one model is too big for one GPU, cut it across several GPUs in a way that matches the hardware you have.

Two open-source engines package most of these ideas, vLLM and SGLang, and commercial stacks build on the same mechanisms. If you understand the mechanisms, the engine settings stop looking like magic numbers and start looking like budgets you can reason about.

## The problem it solves, and where you meet it

Picture this. Your platform moves its agent builder from a hosted API to a self-hosted open-weight model of around thirty billion parameters, to cut cost and keep customer data in your own cloud. A teammate writes the first version of the serving layer the obvious way: a FastAPI service that loads the model with a plain Hugging Face pipeline, takes requests off a queue, and handles them one at a time on a single GPU. It works perfectly in the demo.

Then the platform goes live. With five concurrent agent runs, users wait tens of seconds before anything happens. The GPU utilisation graph reads close to one hundred percent, so everyone concludes the card is maxed out and the plan becomes buying four more GPUs.

The teammate then tries the next obvious thing: batch requests together. Collect eight requests, run them as one batch, return the results. Throughput improves, but a new complaint appears. A user who asked a one-line question now waits as long as the user who asked for a two-page report, because the batch is not finished until its longest member finishes. Memory also runs out at a batch size far smaller than the arithmetic suggests, because the code reserves room for the maximum possible output length for every request up front.

The wrong instincts here are to buy hardware because the utilisation graph looks full, or to tune the batch size by trial and error. The utilisation graph is misleading: it reports whether a kernel was running, not how much of the chip that kernel used. A single decode step for one user keeps the GPU "busy" while its arithmetic units sit mostly idle waiting on memory, which 04-inference/01_prefill_decode_and_the_kv_cache.md explains in detail.

The real causes are three. Requests are scheduled as whole units, so short requests wait for long ones. Memory for the key value cache, or KV cache, is reserved for the worst case instead of allocated as it grows, so most of it sits empty. And every agent step re-reads the same long system prompt and tool schemas from scratch. The fix is not hand-written batching at all. It is to put a real serving engine like vLLM or SGLang behind the FastAPI layer, which gives you continuous batching, paged KV memory and prefix caching out of the box, and then to size and route it with the ideas in this doc.

You meet these mechanisms everywhere models are served. Every hosted API runs some version of them, which is why their prices per token are as low as they are. Cached input discounts at the big providers are prefix caching with a price tag. Engine flags such as the maximum number of concurrent sequences, the fraction of GPU memory to use, and the tensor parallel size are the knobs of the mechanisms below. And Kubernetes-native projects like llm-d, and NVIDIA's Dynamo, exist because routing requests to the right replica turned out to matter as much as what happens inside one replica.

The judgment this buys is telling apart two pairs of things that look the same. A GPU that is busy versus a GPU that is doing useful work. And a cluster that needs more hardware versus a cluster that is throwing away reusable work because of how requests are routed.

## How it works

Start from the fact doc one established: a decode step has to read every weight from memory, and that read, not the arithmetic, sets the step time. Everything in serving follows from asking how to share that read.

Step one is static batching, the thing the teammate built. If eight requests decode together, the GPU reads each weight matrix once and multiplies it against eight token vectors instead of one. The arithmetic per byte goes up roughly eightfold, and since the chip had idle arithmetic to spare, the step takes only a little longer. So eight users get a token in roughly the time one user used to. This is the whole reason batching works. The flaw is in the word static: the batch is formed once, runs until every member is finished, and only then does the next batch start. Finished requests leave empty seats, and new arrivals wait outside.

Step two is continuous batching, also called iteration-level scheduling. It was introduced by the Orca system, published at the OSDI conference in 2022. Instead of scheduling whole requests, the scheduler makes a decision at every single decode step. After each step, any request that produced a stop token leaves the batch immediately, and any waiting request can join at once. The batch is a revolving door, not a sealed room. The Orca paper reported about thirty-six point nine times higher throughput than NVIDIA FasterTransformer at the same latency on a GPT-three scale model, though that comparison was against a system without this scheduling, so take it as the size of the idea rather than a number you will see. The consequence you observe is that short requests finish fast even under load, and the GPU never idles with empty seats.

There is a wrinkle. Different requests in one batch are at different lengths, so their attention computations have different shapes. Orca handled this with what it called selective batching: the big weight multiplications are batched across all requests, because those do not care about sequence length, while the attention part is handled per request. Modern engines do the same thing with attention kernels that accept a ragged mix of sequence lengths in one call.

Step three is the memory problem continuous batching creates. Each request in the batch needs its own KV cache, and that cache grows by one token every step. Older systems allocated one contiguous slab of GPU memory per request, sized for the maximum possible length. A request that might produce two thousand tokens but actually produces two hundred wastes ninety percent of its slab. Slabs of different sizes also leave gaps between them, which is fragmentation. The vLLM paper found that existing systems wasted a large share of KV memory this way, and wasted memory means fewer requests fit in the batch, which means less sharing of each weight read.

Step four is PagedAttention, the idea behind vLLM, published at the SOSP conference in 2023. It borrows virtual memory from operating systems. GPU memory for the cache is carved into fixed-size blocks, each holding the keys and values for a small fixed number of tokens, typically sixteen. Each request gets a block table, a list mapping its logical token positions to whichever physical blocks happen to be free. Blocks do not need to be next to each other. When a request fills its last block, the engine hands it one more. When it finishes, its blocks go back to the pool. The attention kernel follows the block table to find each request's keys and values wherever they live. The paper reports near-zero waste in KV memory, and two to four times the throughput of the best earlier systems at the same latency, with bigger gains for longer sequences and larger models.

The consequence is that the number of requests in flight is now limited by the tokens that actually exist, not by worst-case reservations. It also makes memory sharing cheap: two requests can point at the same physical block, and a block is only copied when one of them needs to change it, which is copy on write. That single property unlocks the next step.

Step five is prefix caching. If two requests begin with the same tokens, their keys and values for those tokens are identical, for the same reason the cache is exact in the first place: causal masking means a token's key and value depend only on what came before it. So the engine can compute the shared prefix once and let every later request point at the same blocks. vLLM does this by hashing each full block. The hash of a block combines the hash of the block before it with the exact token identifiers inside it, plus extra keys such as which LoRA adapter is active, image hashes for multimodal input, or a per-tenant salt. Because each hash includes its parent, a block's hash identifies the entire prefix up to that point, not just its own sixteen tokens. When a new request arrives, the engine hashes its prompt block by block and walks forward until the first miss. Everything before the miss is reused and skips prefill entirely.

Finished requests do not free their blocks immediately. The blocks go to a free queue with their hashes intact, and are only overwritten when memory is needed, least recently used first. So a system prompt that is hit every few seconds stays warm indefinitely. SGLang's version, called RadixAttention, keeps a radix tree of token sequences on the CPU side pointing at cache pages on the GPU, which makes it natural to share not just one prefix but branching trees of them, such as many agent branches forking from one conversation. The SGLang team reported up to five times higher throughput than earlier systems on workloads with heavy prefix sharing, and found no noticeable overhead when there is nothing to share, so it is always on.

Step six is the collision between the two phases. With continuous batching, a new request's prefill has to happen somewhere. If it runs as one giant step, every decoding user in the batch waits for it, and their streams stutter. Chunked prefill, mentioned in doc one, splits a long prompt into pieces and mixes one piece into each step alongside ongoing decodes, so no single step gets huge. This helps, but the two phases still share one GPU and still interfere: prefill wants big compute-heavy steps, decode wants many small fast ones.

Step seven is prefill decode disaggregation. Instead of mixing the phases, run them on separate GPUs or separate machines. A prefill worker processes the prompt, produces the KV cache, and ships that cache over a fast network link to a decode worker, which then streams the answer. DistServe, published at OSDI in 2024, framed the goal as goodput: the rate of requests served while meeting both a time to first token target and a time per output token target. It reported serving up to seven point four times more requests, or meeting a twelve point six times tighter latency target, compared with systems that mixed the phases. Microsoft's Splitwise and Moonshot AI's Mooncake, the serving system behind the Kimi assistant, reached similar designs. The cost is the transfer: the cache for a long prompt can be gigabytes, so this needs fast interconnects and a transfer library such as NVIDIA's NIXL. vLLM's own documentation is blunt that disaggregated prefill does not improve raw throughput. It lets you tune the two latencies separately and stops prefill from wrecking decode tail latency.

Step eight is what happens when the model does not fit on one GPU. There are four ways to cut it, and the types section below walks through each. The short version: tensor parallelism splits every layer across GPUs, pipeline parallelism gives each GPU a different slice of layers, expert parallelism puts different experts of a mixture of experts model on different GPUs, and data parallelism simply runs whole copies side by side.

Step nine is routing across replicas. Once you have several engine replicas, a plain round-robin load balancer scatters requests that share a prefix across replicas that do not have it cached. A cache-aware router looks at which replica already holds the longest matching prefix, weighs that against how loaded each replica is, and sends the request there. Both llm-d and Dynamo ship routers of this kind, as of late 2026.

## The picture to hold in your head

Go back to the translator from doc one, with the heavy reference binder on a shelf across the room. Now the translator works in a busy translation bureau with many clients.

Static batching is the translator taking eight jobs at once: on each trip to the shelf, they write one word for each of the eight jobs. One walk, eight words. But they will not accept a new job until all eight are done, so a client with a one-line letter waits while someone's two-page report is finished.

Continuous batching is the bureau changing its rule: after every trip to the shelf, any finished job leaves and any waiting job takes its place. The walk is always shared by as many jobs as there are seats.

The desk is still GPU memory, and the sticky notes are still the KV cache. The old way gave every job a fixed rectangle of desk, sized for the longest letter it might possibly need, drawn in permanent marker. Most rectangles sat half empty. PagedAttention replaces the rectangles with a tray of identical small cards, each holding sixteen sticky notes. A job takes cards from the tray as it needs them, wherever they are on the desk, and keeps an index card listing which cards are its own, in order. Nothing is reserved that is not used.

Prefix caching is noticing that every contract from the same law firm starts with the same two pages of boilerplate. Instead of re-reading those pages for each contract, the translator keeps the sticky notes for the boilerplate on a shared card, and every contract's index card simply points at it. The hash chain is the card's label: not just "page two", but "page two of the boilerplate that started with exactly these words", so a different firm's page two never gets confused with it. Old shared cards stay on the desk until the desk is full, and the ones nobody has touched longest get cleared first.

Disaggregation is splitting the bureau into two rooms. In the reading room, translators who are fast readers take in new documents and write all the sticky notes. A trolley carries the finished notes down the corridor to the writing room, where translators who are good at the steady one-word-per-trip rhythm produce the output. Neither room interrupts the other. The trolley is the network link, and for a long document it carries a lot of notes.

Cache-aware routing is the receptionist at the front door who knows which writing desk already has the law firm's boilerplate card, and sends the firm's next contract to that desk unless it is already swamped.

What the picture gets right: sharing one walk across many jobs, why finished jobs should leave immediately, why small interchangeable cards beat reserved rectangles, why shared boilerplate only has to be read once, and why the reading and writing rhythms fight each other.

Where it breaks: a real GPU does not write one word per job in sequence. It multiplies one weight matrix against all the jobs' vectors at the same instant, which is why batching is nearly free until the arithmetic units fill up. The picture also hides the point where batching stops being free: once the batch is large enough, each step becomes limited by arithmetic rather than by the walk, and adding more jobs slows everyone down. And the model-splitting strategies in the next section fit the bureau picture only partly, which is noted where it happens.

## The types, from simple to deep

These are the serving techniques, from the ones every engine gives you by default to the ones you only reach for at cluster scale.

### Continuous batching

What it is: per-step scheduling where requests join and leave the batch at every decode step. The mechanism is in step two above. You do not pick it; every serious engine does it, including vLLM, SGLang, NVIDIA's TensorRT-LLM, Hugging Face Text Generation Inference and llama.cpp's server. What it costs is a scheduler that runs every step, and a new tension: the more requests in the batch, the higher total throughput, but the slower each individual step, so each user's tokens per second falls. Engines expose this as a cap on concurrent sequences and a cap on tokens per step. In the bureau, it is the revolving door.

### Paged KV memory

What it is: the cache stored in fixed-size blocks with a per-request block table. You get it by using vLLM, SGLang or any modern engine. The one knob that matters is how much GPU memory the engine may claim. vLLM's default is to take about ninety percent of the card at startup, load the weights, and carve all the rest into cache blocks. That is why a vLLM process looks like it is using nearly all of its GPU even when idle, and why running two engines on one card needs that fraction lowered for both. The cost is a small amount of indirection in the attention kernel. In the bureau, it is the tray of identical cards.

### Preemption, the pressure valve

When blocks run out mid-flight, the engine has to make room. It picks a running request, usually the most recent, and either throws its blocks away to recompute them later or swaps them out to CPU memory. Recompute is the common default because recomputing a prefill is often faster than moving gigabytes over the CPU link. You observe this as sudden latency spikes and preemption warnings in the logs. It is not a bug; it is the engine telling you your concurrency exceeds your cache budget. In the bureau, it is clearing someone's cards off the desk and making them start reading again later.

### Prefix caching

What it is: reuse of cache blocks across requests that share a leading run of tokens. In vLLM it is automatic prefix caching, hash based, and enabled by default in its current engine. In SGLang it is RadixAttention. You pick it always, and then you design prompts for it: stable content first, variable content last, and no timestamps or request identifiers near the top, because one changed token near the start invalidates every block after it. For multi-tenant platforms, the per-tenant salt keeps one tenant's cached prefix from being matched by another, which matters because cache hits are measurable through timing and that can leak information. The cost is almost nothing when there is no reuse. In the bureau, it is the shared boilerplate card.

### Tensor parallelism

What it is: every layer's weight matrices are split across several GPUs, so each GPU holds a slice of every layer. The standard recipe comes from Megatron-LM. In the feed-forward block, the first matrix is split by columns so each GPU computes its share of the hidden units independently, and the second is split by rows so each GPU produces a partial sum. Attention is split by heads, which are independent by design. After each of the two blocks, the GPUs add their partial results together in an operation called an all-reduce. That is two all-reduces per layer in the forward pass, for every layer, for every decode step.

When you pick it: when the weights plus a useful cache do not fit on one GPU, and the GPUs are joined by a very fast link, meaning NVLink inside one server. It also speeds up each decode step, because each GPU reads only its slice of the weights, so the bandwidth of several GPUs adds up. What it costs: all that communication. Across a slow link, like ordinary PCIe between consumer cards or the network between servers, the all-reduces dominate and scaling collapses. The rule of thumb is to keep tensor parallelism inside one server. In the bureau, this is where the picture starts to strain: it is like tearing every page of the binder into vertical strips, giving each strip to a different translator, and having them shout partial answers to each other twice per chapter.

### Pipeline parallelism

What it is: the layers are divided into consecutive groups, and each GPU or server holds one group. A token's activations flow from the first group to the second, and so on. Only the activations at the boundaries cross the link, once per group, which is far less traffic than tensor parallelism. When you pick it: to span servers, when a model is too big for one eight-GPU box. What it costs: a single request now passes through the stages one after another, so it gets no speedup from the extra GPUs, and stages sit idle unless the engine keeps several micro-batches flowing through the pipeline at once, the way an assembly line only pays off when it is full. A common layout for very large dense models is tensor parallelism inside each server and pipeline parallelism across servers. In the bureau, it is an assembly line: the first translator handles chapters one to ten of the binder, passes a note down, and the next handles eleven to twenty.

### Data parallelism and replicas

What it is: whole copies of the model, each serving its own requests. This is the simplest scaling of all and the one your Kubernetes experience already covers: more pods behind a load balancer. When you pick it: whenever one copy fits comfortably and you need more capacity. What it costs: the weights are duplicated, and each copy has its own separate cache, so prefix reuse only happens if related requests land on the same copy. That is the reason cache-aware routing exists. In the bureau, it is opening a second bureau across the street.

### Expert parallelism

What it is: for a mixture of experts model, where each token only uses a few of many expert networks per layer, different experts live on different GPUs. Each token is sent to the GPUs holding its chosen experts, processed, and sent back. This send and return is an all-to-all exchange rather than an all-reduce. Mixture of experts itself has its own doc at 03-architectures/01_mixture_of_experts.md.

When you pick it: for large mixture of experts models like the DeepSeek family, where the total parameters are huge but only a fraction is active per token. What it costs: irregular communication, and load imbalance, because some experts are more popular than others and the GPUs holding them become hot spots. DeepSeek released a load balancer that places extra copies of popular experts on more GPUs, and a communication library called DeepEP with one mode tuned for large prefill batches and another tuned for low-latency decode. A worked example: in May 2025 the SGLang team served DeepSeek on twelve servers of eight H one hundred GPUs each, combining disaggregation with wide expert parallelism. They reported roughly fifty-two thousand input tokens and twenty-two thousand output tokens per second per server for two thousand token inputs, and up to five times the output throughput of plain tensor parallelism on the same hardware. Those figures are specific to that model, hardware and workload, and they are already old by late 2026, but they show why the big labs serve this way.

Attention in such deployments is often run as data parallel across the GPUs, so each GPU keeps the full cache for its own requests instead of a slice of everyone's cache. In the bureau, expert parallelism is a building of specialist translators, one for legal terms and one for medical terms, with messengers running each sentence to the right specialists and back. The picture fits the routing but hides how much messenger traffic it takes.

### Prefill decode disaggregation

What it is: separate pools of workers for the two phases, with the KV cache shipped between them. The mechanism is in step seven. When you pick it: when you have strict targets for both time to first token and time per output token, long prompts, and enough traffic to keep two pools busy. It lets each pool use its own parallelism, for example more tensor parallelism for prefill, and lets you scale the pools independently as the mix of long prompts and long answers changes. What it costs: the transfer of the cache, which needs fast links, a transfer layer such as NIXL or Mooncake's, and operational complexity. As of late 2026, vLLM still labels its disaggregated prefill feature experimental, while Dynamo and llm-d build their architectures around it. In the bureau, it is the reading room, the writing room and the trolley.

### Cache-aware routing and tiered cache

What it is: the layer above the engines. A router scores every replica by how much of the incoming prompt it already has cached and by its current load, and sends the request to the best balance of the two. Below it, a tiered cache manager moves cold blocks from GPU memory to CPU memory, local disk or shared storage, and pulls them back when a conversation resumes. Dynamo's KV Block Manager does this, as do add-ons like LMCache. When you pick it: multiple replicas and workloads with heavy prefix reuse, which describes almost every agent platform. What it costs: another distributed system to run, and stale routing decisions if the router's view of each cache lags. In the bureau, it is the receptionist and the filing cabinet of old cards.

## What to do with this, and when to ignore it

The defaults are clear. Never serve a model with a hand-written loop or a plain Hugging Face pipeline in production; use vLLM or SGLang, or TensorRT-LLM if you are committed to NVIDIA and want the last bit of speed. Between vLLM and SGLang, both are mature as of late 2026; vLLM has the widest model and hardware support, and SGLang has an edge on workloads with heavy prefix sharing and structured generation, so benchmark both on your real traffic rather than trusting anyone's chart.

Keep prefix caching on and design every prompt for it. Set the maximum model length to what the product needs, because the engine budgets cache against it. Measure goodput, not throughput: the requests per second that meet both your time to first token and time per output token targets. Throughput alone rewards making everyone wait in a bigger batch.

Scale in this order. First, fit on one GPU, quantizing if needed, which 04-inference/04_quantization.md covers. Then add replicas with data parallelism. Use tensor parallelism only inside one server with NVLink. Add pipeline parallelism only when the model will not fit in one server. Reach for expert parallelism when the model is a large mixture of experts. Reach for disaggregation when you have measured that prefill is hurting decode tail latency and chunked prefill has not fixed it.

The trade-off to hold is the latency throughput curve. Bigger batches raise total tokens per second and lower each user's tokens per second. There is no setting that maximises both; there is only the point on the curve your product needs.

When to ignore most of this: if you only call hosted APIs, none of these knobs are yours, though the ideas still tell you why cached input is cheap and why a stable prompt prefix pays. If you run a single replica at low traffic, continuous batching and paging are already on by default, and disaggregation, expert parallelism and fancy routing are wasted effort. Do not build a multi-pool, cache-routed cluster for a model that serves a few requests a minute.

## Scenarios where this pays off

The first scenario: your team scales the vLLM deployment from one pod to four behind a standard Kubernetes service, and average time to first token gets worse, not better. Underneath, round-robin routing spreads each tenant's agent sessions across four separate caches, so every replica has to prefill each tenant's long system prompt itself and the prefix hit rate collapses to a quarter of what it was. The fix is a cache-aware router, such as the gateway in llm-d, or at minimum session affinity keyed on tenant and agent, so requests that share a prefix land on the replica that holds it.

The second scenario: prefix cache hit rate is near zero even on one replica, although every request uses the same twelve thousand token system prompt. Underneath, the prompt template puts the current date and time, or the request identifier, in the first few lines. One different token in the first block changes that block's hash, and because every later hash includes its parent, every block after it misses too. The fix is to move anything that varies to the end of the prompt and to check the engine's prefix cache hit metric after every template change.

The third scenario: users complain that streaming answers freeze for half a second at random, always when someone uploads a long document. Underneath, the long document's prefill runs in the same steps as everyone else's decode, and every decoding user waits for it. The first fix is chunked prefill with a smaller chunk budget, trading a little time to first token for the long request against smoother streams for everyone. If that is not enough, separate prefill and decode pools.

The fourth scenario: you split a seventy billion parameter model across two consumer-class GPUs joined only by PCIe with tensor parallelism, and it is barely faster than a much smaller model on one card. Underneath, two all-reduces per layer per step across a slow link dominate the step time. The fix is to use pipeline parallelism across slow links, use a server with NVLink, or quantize the model to fit on one GPU.

The fifth scenario: an agent pauses for thirty seconds on a slow tool call, and when it resumes, its next step's time to first token is as long as the very first step. Underneath, during the pause the engine evicted the conversation's blocks under memory pressure, and the whole history had to be prefilled again. The fix is a tier below GPU memory for cold blocks, such as CPU offload or LMCache, so a resumed session pulls its cache back instead of recomputing it, and keeping tool results compact so there is less to recompute. How the agent harness manages that context is covered in 07-agents/04_harness_engineering_and_long_running_agents.md.

## Questions to answer out loud

Why does batching make decode cheaper per user when it makes each step slightly slower?

Pause and answer.

Decode is bound by reading the weights from memory. Batching multiplies each weight matrix, once loaded, against many users' token vectors, so one memory read serves many tokens. The arithmetic units were idle anyway, so the step gets only a little longer while the tokens per step multiply.

What exactly goes wrong with static batching, and what does continuous batching change?

Pause and answer.

Static batching schedules whole requests, so a batch runs until its longest member finishes, finished requests leave empty slots, and new requests wait. Continuous batching schedules at every decode step, so finished requests leave immediately and waiting requests join immediately, keeping the batch full.

Why does a block's hash in vLLM include the hash of the block before it?

Pause and answer.

Because a token's key and value depend on every earlier token, two blocks with identical tokens but different histories have different cache contents. Chaining the parent hash makes each block's identity stand for the entire prefix, so reuse is only ever exact.

Why is tensor parallelism kept inside one server while pipeline parallelism is used across servers?

Pause and answer.

Tensor parallelism needs two all-reduces per layer on every decode step, which only fast links like NVLink can afford. Pipeline parallelism only passes activations once per stage boundary, so it tolerates slower links between servers, at the cost of no per-request speedup and idle stages unless the pipeline is kept full.

Disaggregation does not raise raw throughput. So what is it for?

Pause and answer.

It stops compute-heavy prefill steps from interrupting latency-sensitive decode steps, and lets each phase use its own hardware, parallelism and scaling. That raises goodput, the rate of requests that meet both a time to first token target and a time per output token target, even if total tokens per second stays the same.

## The practice problem

Measure continuous batching and prefix caching on your laptop. Start llama.cpp's server with a small model of around one to three billion parameters, with eight parallel slots enabled so it batches concurrent requests. Write a short Python script that fires requests with a fixed output of one hundred fifty tokens at temperature zero, and records each request's total time and tokens per second.

Before running anything, write down three predictions. First, the ratio of aggregate tokens per second across all requests with eight concurrent requests compared with one request at a time. Second, the ratio of per-request tokens per second at eight concurrent compared with one. Third, for a request whose first two thousand tokens are identical to the previous request's, how much lower its time to first token will be than for a request with a fresh two thousand token prompt, as a ratio.

Then run each configuration five times and take the median. The server reports prompt and generation timings in its response, which gives you time to first token directly.

Pass if all three predictions land within fifty percent of the measured ratio. Fail if any one misses. A fail only counts as learning if you can then name which mechanism you mispredicted.

## The thirty-second version

Decode is bound by reading weights from memory, so serving is the art of sharing one weight read across many users in a batch. Continuous batching schedules at every step, so finished requests leave and new ones join immediately instead of waiting for the slowest member. PagedAttention stores the KV cache in small fixed blocks with a per-request block table, so memory is allocated as tokens appear rather than reserved for the worst case. Prefix caching chains block hashes so any request that shares an exact leading run of tokens reuses those blocks and skips their prefill. Disaggregation puts prefill and decode on separate workers and ships the cache between them, raising goodput rather than raw throughput. Tensor parallelism splits every layer and needs fast links inside one server, pipeline parallelism splits layer ranges across servers, expert parallelism spreads a mixture of experts model's experts, and data parallelism adds replicas that need cache-aware routing.

## Sources, for reading, not listening

- Yu and others, Orca: A Distributed Serving System for Transformer-Based Generative Models, OSDI 2022: https://www.usenix.org/conference/osdi22/presentation/yu
- Kwon and others, Efficient Memory Management for Large Language Model Serving with PagedAttention: https://arxiv.org/abs/2309.06180
- vLLM design docs, Automatic Prefix Caching: https://docs.vllm.ai/en/latest/design/prefix_caching/
- vLLM docs, Disaggregated Prefilling: https://docs.vllm.ai/en/v0.36.0/features/disagg_prefill/
- LMSYS blog, Fast and Expressive LLM Inference with RadixAttention and SGLang: https://www.lmsys.org/blog/2024-01-17-sglang
- Zheng and others, SGLang: Efficient Execution of Structured Language Model Programs: https://arxiv.org/abs/2312.07104
- Zhong and others, DistServe: Disaggregating Prefill and Decoding for Goodput-optimized LLM Serving: https://arxiv.org/abs/2401.09670v3
- Shoeybi and others, Megatron-LM: https://arxiv.org/pdf/1909.08053
- LMSYS blog, Deploying DeepSeek with PD Disaggregation and Large-Scale Expert Parallelism on 96 H100 GPUs: https://lmsys.org/blog/2025-05-05-large-scale-ep/
- NVIDIA developer blog, Dynamo 1.0: https://developer.nvidia.com/blog/nvidia-dynamo-1-production-ready
- Red Hat Developer, Getting started with llm-d: https://developers.redhat.com/articles/2025/08/19/getting-started-llm-d-distributed-ai-inference
