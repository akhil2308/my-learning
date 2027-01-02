# GPUs for AI engineers

## The short version

A graphics processing unit, or GPU, is a chip with thousands of small arithmetic units that all do the same kind of maths at once. Neural networks are mostly one operation, multiplying big grids of numbers together, so a chip built to do that operation in bulk runs them far faster than an ordinary processor.

The catch is that arithmetic is rarely what limits you. A modern data-centre GPU can do its arithmetic hundreds of times faster than it can fetch numbers from its own main memory. So most of what decides how fast a model runs, how many users fit on a card, and which card you should rent, comes down to moving data: how much has to be moved, how far, and how many times each number gets reused once it has arrived.

Why anyone bothers: if you host models, tune serving, or argue about infrastructure cost, you need a way to predict performance from a spec sheet, and a way to tell whether a slow system is starved for arithmetic or starved for data. That one distinction explains why generating text is slow, why batching works, why quantization speeds things up, and why a newer card with twice the arithmetic sometimes barely helps.

## The problem it solves, and where you meet it

Picture this. Your team self-hosts an open-weight model of about eight billion parameters for an internal agent, served with vLLM on one H one hundred in a Kubernetes cluster. The Grafana dashboard, fed by the NVIDIA exporter, shows GPU utilization pinned near one hundred percent all day. Someone proposes a second card because the first is maxed out. Someone else notices that a single user gets about one hundred and fifty tokens per second, and that with thirty concurrent users each still gets nearly the same speed, while the card's total output has grown almost thirtyfold. That does not sound like a card that is maxed out.

The wrong instinct is to trust the utilization number. The metric that most dashboards show as GPU utilization measures the fraction of time at least one piece of GPU code, called a kernel, was running. It says nothing about how much of the chip's arithmetic was used. A card can show one hundred percent while its matrix units sit idle most of the time, waiting for memory.

The real picture comes from two numbers on the spec sheet. As of late 2026, NVIDIA lists the H one hundred SXM at about three point three five terabytes per second of memory bandwidth, and about nine hundred and eighty-nine trillion sixteen-bit operations per second of dense matrix throughput. Dividing one by the other says the chip can do roughly three hundred operations in the time it takes to bring in one byte from main memory. Generating one token for one user does about one operation per byte of weights read. So at one user the chip is using well under one percent of its arithmetic, and adding users is almost free until each weight read is shared across a few hundred tokens.

The fix is not a second card yet. It is measuring the right things: memory bandwidth utilization and tensor core activity, which NVIDIA's data-centre monitoring tool exposes as separate profiling metrics. Then raise concurrency, or batch size, until one of those two saturates, and only then buy hardware, choosing it by whichever limit you actually hit.

Where you meet this: capacity planning for self-hosted models, choosing between card types and cloud offers, reading benchmark claims, explaining why output tokens cost more than input tokens, deciding whether quantization or speculative decoding will help, and debugging throughput that does not scale with hardware.

The judgment this buys: telling apart a workload that is compute-bound, meaning the arithmetic units are the bottleneck, from one that is memory-bound, meaning data delivery is. They look identical on a utilization graph. One is helped by more arithmetic; the other by more bandwidth, fewer bytes, or more reuse of each byte.

## How it works

Step one, the chip is many small processors. An H one hundred contains one hundred and thirty-two streaming multiprocessors, or SMs. Each SM is a small processor in its own right with its own scheduler, its own registers and its own fast scratch memory. Work is launched as a kernel, a function that runs as a grid of many thread blocks, and the hardware spreads those blocks across the SMs. Threads run in groups of thirty-two called warps, and every thread in a warp executes the same instruction at the same time on different data. The consequence: GPUs are fast only when there is a lot of identical, independent work, and a kernel with too few blocks leaves most SMs idle.

Step two, there are two kinds of arithmetic unit. Each SM has ordinary units that do one multiply or add at a time per thread, and tensor cores, which multiply small tiles of matrices in one instruction. The gap between them is enormous. NVIDIA lists the H one hundred at about sixty-seven trillion ordinary thirty-two-bit operations per second, against about nine hundred and eighty-nine trillion for sixteen-bit matrix work on tensor cores, roughly fifteen times more. The consequence: matrix multiplications are cheap, and everything else in a model, such as the softmax function, normalization, activation functions and elementwise additions, runs on the slow path. This is why FlashAttention restructures attention so the non-matrix work is fused in, which 03-architectures/02_efficient_attention_and_hybrid_models.md explains.

Step three, memory comes in tiers. Closest to the arithmetic are registers, about two hundred and fifty-six kilobytes per SM on the H one hundred. Next is shared memory, a scratchpad that a thread block manages itself, configurable up to about two hundred and twenty-eight kilobytes per SM. Then a level two cache of about fifty megabytes, shared by the whole chip. Then high bandwidth memory, or HBM, eighty gigabytes on the H one hundred, stacked right next to the chip and delivering about three point three five terabytes per second. Beyond the card, there is the host computer's memory over the PCI Express link, which NVIDIA lists at one hundred and twenty-eight gigabytes per second for this card, counting both directions together, and other GPUs over NVLink, listed at nine hundred gigabytes per second, also counting both directions. Each step outward is larger and slower. HBM is about twenty-five times faster than the PCI Express link, and the on-chip memories are much faster again.

Step four, every number must travel inward before it can be used. A tensor core can only multiply values sitting in registers. So a matrix multiplication loads tiles of the inputs from HBM into shared memory, from shared memory into registers, multiplies, accumulates, and writes results back out. Well-written kernels, such as those in the cuBLAS and CUTLASS libraries, load each tile once and reuse it for many multiplications before discarding it. The consequence: the same mathematical operation can be fast or slow depending entirely on how many times each number is fetched from HBM.

Step five, count operations per byte. Arithmetic intensity is the number of operations a piece of work does for each byte it moves from HBM. Take the core operation of a language model: a weight matrix with d rows and d columns, multiplied by the vectors of B tokens. It does two operations per weight per token, one multiply and one add, so about two times d squared times B operations. It must read the weights once, which in sixteen-bit form is two bytes each, so about two times d squared bytes. Divide and the intensity is about B operations per byte. The consequence is the single most useful fact in this doc: for the weight matrices of a transformer, arithmetic intensity is roughly equal to the number of tokens processed together.

Step six, compare against the chip's balance point. Divide peak arithmetic by peak bandwidth and you get the intensity at which the chip switches from waiting on memory to waiting on arithmetic. For the H one hundred in sixteen-bit, that is about nine hundred and eighty-nine trillion divided by three point three five trillion, about two hundred and ninety-five operations per byte. Below that, the work is memory-bound, and speed equals bandwidth times intensity. Above it, the work is compute-bound, and speed is flat at peak. This two-part picture, a sloped line that meets a flat ceiling, is called the roofline model, from Samuel Williams, Andrew Waterman and David Patterson in 2009, and the corner where slope meets ceiling is called the ridge point.

Step seven, apply it to inference. During prefill, a prompt of thousands of tokens goes through each weight matrix together, so B is in the thousands, far above the ridge, and prefill is compute-bound. During decode, each user contributes one token per step, so B equals the number of users in the batch. One user means an intensity of about one, far below the ridge, and the step takes as long as it takes to stream every weight from HBM. The two phases are covered in full in 04-inference/01_prefill_decode_and_the_kv_cache.md. The consequence you observe: decode speed for one user is set by the weights' size divided by bandwidth, and batching more users is nearly free until the batch approaches the ridge point.

Step eight, the exception that batching cannot fix. Attention during decode reads each user's own key value cache. Nothing in that read is shared between users, so adding users adds bytes in proportion to the extra operations, and intensity stays low, around one or a few operations per byte depending on how many query heads share each key value head. The consequence: at long contexts and big batches, attention's cache reads become the dominant memory traffic, and no amount of batching moves them toward the ridge. Only shrinking the cache helps.

Step nine, capacity is a separate wall. Everything above is about speed. Separately, the weights, every user's cache, temporary activations and the framework's own working space must all fit in HBM at once. An eight billion parameter model in sixteen-bit takes about sixteen gigabytes; a seventy billion parameter model takes about one hundred and forty, which does not fit on one eighty gigabyte card at all. When capacity runs out first, you cannot batch enough users to reach the ridge, and the card stays memory-bound no matter how well the kernels are written.

## The picture to hold in your head

Think of a restaurant kitchen with a warehouse across the street.

The chefs are the tensor cores: extremely fast, happy to chop and combine at a furious rate. Each chef has a cutting board right in front of them, which is the registers, and the team shares a counter, which is the shared memory. Behind the kitchen is a small pantry, which is the level two cache. The bulk of the ingredients live in a huge warehouse across the street, which is HBM, and a fleet of trucks shuttles between the warehouse and the kitchen. The trucks' combined capacity per minute is the memory bandwidth. A supplier across town is the host computer's memory, reached by a slow road, which is the PCI Express link. A covered walkway to the restaurant next door is NVLink.

The kitchen's output is limited by whichever runs out first: the chefs' hands or the trucks. The ratio between the two, how many dishes the chefs could prepare for each truckload the fleet can deliver, is the ridge point, and on a modern card it is large. Arithmetic intensity is how many dishes you actually make from each truckload.

Now the key scene. The recipe for one generated token is the entire model: every ingredient in the warehouse. For one customer, you truck the whole warehouse over, make a single small dish, and truck it back. The chefs spend most of their time waiting at the door. That is memory-bound decode. If thirty customers order at the same moment, one trip of the warehouse serves thirty dishes, and the chefs finally get busy. That is batching. Prefill is a banquet: thousands of plates from one delivery, so the chefs become the limit. Each customer's notes about their own order, which is their key value cache, must also be trucked over every time, and those cannot be shared between customers, which is why long conversations hurt even with big batches.

What the picture gets right: the chefs' speed rarely sets the pace, reuse of each delivery is everything, and capacity in the warehouse is a separate limit from the trucks' speed. Where it breaks: real trucks carry data in parallel through many lanes, the cutting boards and counter are managed by software in ways no kitchen is, and a GPU does not literally send weights back, it just discards its copies. Keep the picture for the structure, not for the mechanics of motion.

## The types, from simple to deep

### Memory capacity: does it fit at all

What it is. The first question for any deployment is whether weights, caches and working space fit in the card's HBM, or across several cards.

The mechanism. Weights take parameters times bytes per parameter: two bytes in sixteen-bit, one in eight-bit, about half a byte in four-bit. The cache takes bytes per token times tokens per user times users, and the per-token formula is worked through in the prefill and decode doc. Serving engines such as vLLM reserve a fixed fraction of memory up front and carve the remainder into cache blocks, so the real number of users you can hold is set by what is left after weights. As of late 2026, common capacities are eighty gigabytes on the H one hundred, about one hundred and forty-one on the H two hundred, about one hundred and eighty usable on the B two hundred, one hundred and ninety-two on AMD's MI three hundred X, and two hundred and eighty-eight gigabytes of the newer HBM four memory on NVIDIA's Rubin, which began its ramp in the second half of 2026.

In the picture, this is how big the warehouse is. If the whole recipe book and every customer's notes do not fit, nothing else matters.

When you would pick it: capacity is always the first check. The cost of running out is not slowness but refusal: preempted requests, queues, or the need to split a model across cards, which brings communication costs.

### Memory bandwidth: the speed limit for generating tokens

What it is. The rate at which HBM can deliver bytes to the chip. For decode at modest batch sizes, it is the number that sets speed.

The mechanism. Time per decode step is at least the bytes read, meaning the weights plus every batched user's cache, divided by bandwidth. For an eight billion parameter model in sixteen-bit, sixteen gigabytes divided by three point three five terabytes per second is about five milliseconds, so one user can never exceed about two hundred tokens per second on an H one hundred. Real kernels reach perhaps seventy to ninety percent of peak bandwidth. The H two hundred is the cleanest illustration of this whole doc: it uses the same compute die as the H one hundred, but with faster, larger memory at about four point eight terabytes per second, and it decodes faster because of that alone. The B two hundred is listed at about eight terabytes per second, and Rubin at about nineteen point two after NVIDIA revised its shipping specification down from an earlier twenty-two.

In the picture, this is the trucks' total capacity per minute.

When you would pick it: when choosing hardware for interactive generation, compare bandwidth first. The useful efficiency metric is model bandwidth utilization, the bytes that must be read per step divided by step time, as a fraction of peak bandwidth. It tells you how close your serving stack is to the physical limit, which the misleading utilization number never will.

### Compute and the precision ladder: the speed limit for prefill and training

What it is. The tensor cores' peak rate, which sets the ceiling for compute-bound work: prefill, training and fine-tuning, and heavily batched decode.

The mechanism. Tensor core throughput roughly doubles with each halving of number width. The H one hundred is listed at about nine hundred and eighty-nine trillion dense operations per second in sixteen-bit and about one thousand nine hundred and seventy-nine trillion in eight-bit floating point. The Blackwell generation added four-bit floating point, and the B two hundred is listed by SemiAnalysis at about two thousand two hundred and fifty trillion in sixteen-bit, four thousand five hundred in eight-bit and nine thousand in four-bit, all dense. Narrower numbers help twice over: more operations per second, and fewer bytes to move per weight, which raises effective bandwidth for memory-bound work as well. The formats and their quality costs have their own doc at 04-inference/04_quantization.md.

An important trap: many spec sheets headline figures with sparsity, which assume a special pattern where two of every four weights are zero. NVIDIA's own H one hundred page lists three thousand nine hundred and fifty-eight trillion eight-bit operations, with a footnote saying with sparsity; the dense figure is half. Almost no language model in production uses that pattern, so halve any number marked that way.

In the picture, this is how fast the chefs work, and narrower numbers are like prepping smaller portions: each chef finishes more of them per minute, and each truck carries more.

The useful efficiency metric here is model FLOPs utilization, or MFU: the operations the model mathematically needs per second divided by the chip's dense peak. Good large-scale training runs have been reported in roughly the thirty to fifty percent range; treat any claim far above that with suspicion.

### The roofline: putting the two limits on one picture

What it is. A way to predict the best possible speed for any piece of work from just two chip numbers and the work's arithmetic intensity.

The mechanism. Achievable operations per second equal the lower of two values: peak compute, or bandwidth times intensity. On a chart with intensity along the bottom and speed up the side, that is a rising slope that bends into a flat roof at the ridge point. Plot any kernel at its intensity and you see which limit it is under and how far it is from that limit. The ridge point rises every generation because compute grows faster than bandwidth: on the listed numbers, about two hundred and ninety-five operations per byte for the H one hundred in sixteen-bit, and about two hundred and eighty for the B two hundred in sixteen-bit but about five hundred and sixty in eight-bit and over a thousand in four-bit. The consequence: each generation needs bigger batches to be kept busy, which is one reason serving engines invest so heavily in batching.

In the picture, the roofline is the kitchen's output chart: on quiet nights, output rises with every extra customer per delivery, and on busy nights it is flat at the chefs' maximum.

When you would pick it: use it before every hardware or optimization decision. If a kernel is far below the slope, it is badly written. If it is on the slope, the fix is fewer bytes or more reuse. If it is at the roof, the fix is fewer operations or narrower numbers.

### Kernels, fusion and launch overhead: the small costs that add up

What it is. The practical gap between the roofline and real performance comes from how work is split into kernels.

The mechanism. Each kernel reads its inputs from HBM and writes its outputs back. A chain of small elementwise operations, such as add a bias, apply an activation, then normalize, done as three kernels, reads and writes the same tensor three times. Fusion combines them into one kernel that reads once and writes once. Separately, launching a kernel has a fixed CPU-side cost of microseconds, and during decode a model may launch hundreds of kernels per step, each doing very little work. CUDA graphs record a whole sequence of launches once and replay it with a single call, which is why serving engines capture graphs for common batch sizes. Compilers such as the PyTorch compiler and hand-written libraries of fused kernels exist largely to remove these round trips.

In the picture, fusion is sending one truck with ingredients for three prep steps instead of three trucks, and launch overhead is the paperwork for each delivery, negligible for a banquet and crippling for a single small plate.

When you would pick it: you rarely write these kernels yourself, but you choose engines and settings that use them. The cost of ignoring it shows up at small batch sizes, where a naive Python-driven loop can be several times slower than the bandwidth limit predicts.

### Multi-GPU communication: when the model is bigger than one warehouse

What it is. When weights or caches do not fit on one card, or one card is too slow, the model is split across several, and the cards must exchange partial results.

The mechanism. In tensor parallelism, each weight matrix is split across cards, each card computes its slice, and the results are combined with an all-reduce, a collective step that sums values across all cards, typically twice per transformer layer. That traffic must cross between cards every layer, so it needs NVLink, which NVIDIA lists at nine hundred gigabytes per second for the H one hundred and about double that for Blackwell, rather than the PCI Express link at a fraction of that. In pipeline parallelism, different layers live on different cards and only activations pass between them, which tolerates slower links but introduces idle bubbles unless many requests are in flight. Rack-scale systems such as NVIDIA's NVL seventy-two designs connect seventy-two GPUs on one NVLink domain so that very large mixture of experts models can spread experts across them. The strategies themselves, and expert parallelism, belong to 04-inference/02_serving_at_scale.md.

In the picture, several kitchens share a recipe by each preparing part of every dish and passing bowls through the covered walkway. The walkway's width decides whether splitting helps or hurts.

When you would pick it: split within one NVLink-connected server first, across servers only when you must, and size the split to the smallest number of cards that fits weights and the cache you need. Each extra card adds communication, and on slow links it can make things slower.

### Reading your GPU in production

What it is. The measurements that tell you which limit you are under.

The mechanism. The NVIDIA data-centre GPU manager, or DCGM, and its Prometheus exporter, which is how most Kubernetes clusters collect GPU metrics, expose profiling counters beyond the coarse utilization number: the fraction of time the tensor pipes are active, the fraction of time the memory interface is busy, and how active the SMs are. Memory-interface activity near its maximum with tensor activity low is the signature of memory-bound decode. High tensor activity is compute-bound prefill or large batches. Both low while the utilization number reads high means the card is waiting on something else: small kernels, the CPU, the network, or your own request handling. Pair these with engine metrics such as batch size, cache usage and preemptions, and with request-level traces, which 08-quality/04_observability_and_tracing.md covers.

In the picture, instead of asking whether the kitchen lights are on, you count how often the chefs are chopping and how full the trucks are.

When you would pick it: from the first day of any self-hosted deployment. The cost is small: enabling profiling metrics has some overhead, and some counters cannot be collected at the same time, so follow DCGM's guidance on which groups to enable together.

## What to do with this, and when to ignore it

The defaults. For any self-hosted model, do three calculations before you benchmark anything. Capacity: weights plus cache for your target users and context must fit with headroom. Decode floor: bytes read per step divided by bandwidth gives the best possible time per token. Batch for the ridge: the chip's ridge point in your number format tells you roughly how many concurrent decode streams it takes before compute becomes the limit. Then benchmark, and compare against those floors. A result far worse than the floor means a software problem, not a hardware one.

When buying or renting, match the card to the limit. Interactive chat and agents with modest batches want bandwidth and capacity per dollar. Prefill-heavy work, such as long-document processing, and training want compute per dollar. Very large models want capacity and fast links. Always halve sparsity figures and compare dense numbers at the precision you will actually run.

The trade-off to hold: batching raises throughput and cost efficiency but, once past the ridge or when caches crowd memory, it raises each user's latency. Quantization cuts bytes and raises both speed and capacity, at some quality risk. More cards add capacity and speed but add communication.

When to ignore this. If you use hosted APIs only, the provider has already made every decision here, and your levers are prompts, caching, routing and output length, covered in 04-inference/06_cost_latency_and_routing.md. If you run small models for occasional batch jobs, a cheaper card with enough memory is fine and none of the fine tuning pays back. And do not write custom kernels to chase the last few percent unless you have measured that a specific kernel is far below its roofline and matters to total cost.

## Scenarios where this pays off

Scenario one. The dashboard shows one hundred percent GPU utilization and a colleague wants a second card. Underneath, the utilization metric counts time with any kernel running, while decode at low batch leaves the tensor cores mostly idle and the memory interface doing the work. The fix is to add DCGM's tensor activity and memory activity metrics to the dashboard, raise the engine's maximum concurrent sequences until memory activity plateaus or latency targets are hit, and only then size new hardware.

Scenario two. You move from an H one hundred to a card with roughly double the listed compute and single-user tokens per second improves far less than expected. Underneath, single-user decode is on the sloped part of the roofline, so it scales with bandwidth, and the new card's bandwidth grew much less than its compute. The fix is to compare bandwidth for latency-bound workloads, use the new card's extra compute by serving larger batches, or reduce bytes per step with quantization or speculative decoding, which 04-inference/03_speculative_decoding.md covers.

Scenario three. Throughput is fine with short chats but collapses when agents carry one hundred thousand tokens of context, even though the batch size is the same. Underneath, each user's key value cache must be read every step and cannot be shared, so attention's memory traffic grows with context and stays at low arithmetic intensity however big the batch. The fix is a model with fewer key value heads or compressed attention, an eight-bit cache, prefix caching for shared context, and capping context per request.

Scenario four. Splitting a seventy billion parameter model across two GPUs in separate servers turns out slower per token than expected, worse than the same model on two GPUs in one server. Underneath, tensor parallelism does an all-reduce roughly twice per layer, every step, and across servers that traffic runs over the network instead of NVLink, so each step waits on communication. The fix is to keep tensor parallelism inside an NVLink-connected server, use pipeline parallelism across servers, or quantize so the model fits on fewer cards.

Scenario five. A small model served from your own FastAPI wrapper is several times slower than the bandwidth floor predicts at batch size one. Underneath, the model is so small that each step is dominated by hundreds of tiny kernel launches and Python overhead, not by reading weights. The fix is a serving engine that captures CUDA graphs and fuses kernels, rather than a hand-rolled generation loop.

## Questions to answer out loud

Why does adding users to a decode batch barely slow each user down, up to a point?

Pause and answer.

Because each decode step must stream all the weights from HBM regardless of how many tokens use them, and at small batch sizes that read dominates the step. Extra users add operations almost for free, since intensity for the weight matrices is roughly the batch size and stays below the ridge point; only their own cache reads add bytes. Past the ridge, or when caches grow large, steps start slowing.

What is the ridge point of an H one hundred in sixteen-bit, and what does it tell you?

Pause and answer.

About nine hundred and eighty-nine trillion operations per second divided by about three point three five terabytes per second, roughly three hundred operations per byte. Work with lower arithmetic intensity is memory-bound and runs at bandwidth times intensity; work above it is compute-bound. For transformer weight matrices, intensity is about the number of tokens processed together, so you need a few hundred tokens per weight read to use the chip's arithmetic.

Why does batching not help attention's memory traffic during decode?

Pause and answer.

Because each sequence attends over its own key value cache, and no other sequence can reuse those bytes. More sequences add cache bytes in proportion to the operations they add, so arithmetic intensity stays near one or a few operations per byte, well below the ridge. Only smaller caches, through fewer key value heads, compression or quantization, reduce it.

Why can the H two hundred decode faster than the H one hundred even though their compute is the same?

Pause and answer.

Because decode at modest batch sizes is bandwidth-bound: time per step is the bytes read divided by memory bandwidth. The H two hundred raises bandwidth from about three point three five to about four point eight terabytes per second and capacity to about one hundred and forty-one gigabytes, so each step streams faster and more caches fit, with no change in arithmetic.

What does it mean when a spec sheet marks a figure as with sparsity, and how should you use it?

Pause and answer.

It assumes a pattern where two of every four weights are zero, which the tensor cores can skip, doubling the headline rate. Production language models almost never use that pattern, so the dense figure, half the headline, is the one to compare and to use for ridge points and utilization.

## The practice problem

Goal: verify that you can predict where a matrix multiplication switches from memory-bound to compute-bound on your own machine, using only measured peak numbers.

Use PyTorch on your laptop, on Apple silicon with the Metal backend or on a CPU, in sixteen-bit floating point. First measure two peaks. For bandwidth, time a large tensor copy of about one gigabyte, averaged over several runs, and divide bytes read plus bytes written by time. For compute, time a large square matrix multiplication of about eight thousand on each side and divide two times the side cubed by the time. Make sure to synchronize the device before stopping each timer, or the numbers are meaningless.

Before going further, write down three predictions. One: the ridge point, your peak operations per second divided by peak bytes per second. Two: the time for multiplying an eight thousand by eight thousand weight matrix by a single vector, predicted as the weight bytes divided by your bandwidth. Three: the batch size at which multiplying that same weight matrix by a batch of vectors reaches its maximum throughput, predicted as roughly the ridge point, because intensity is about equal to the batch size.

Then measure. Multiply the weight matrix by batches of one, two, four and so on, doubling up to about two thousand, and record achieved operations per second at each size.

Pass: the single-vector time is within thirty percent of your bandwidth prediction, and the smallest batch size that reaches eighty percent of the highest throughput you measured is within a factor of two of your predicted ridge point. Fail: either check misses, you wrote a prediction after measuring, or you cannot name the specific mechanism behind a miss, such as the weight matrix fitting in a cache, missing device synchronization, or the sixteen-bit path falling back to slower code on your hardware.

## The thirty-second version

A GPU is many streaming multiprocessors whose tensor cores multiply matrix tiles roughly fifteen times faster than ordinary arithmetic, fed through a hierarchy of registers, shared memory, a level two cache and high bandwidth memory. Arithmetic intensity is operations per byte moved from HBM, and for a transformer's weight matrices it is roughly the number of tokens processed together. The ridge point, peak compute divided by peak bandwidth, is about three hundred operations per byte on an H one hundred in sixteen-bit, so single-user decode at about one operation per byte is bandwidth-bound and prefill with thousands of tokens is compute-bound. Batching shares each weight read across users, but each user's key value cache is read separately, so attention's traffic stays memory-bound however big the batch. Capacity decides whether weights and caches fit at all, bandwidth decides decode speed, and compute decides prefill and training speed. The dashboard's utilization number only counts time with a kernel running, so measure tensor activity and memory activity instead, and halve any figure marked with sparsity.

## Sources, for reading, not listening

- https://www.nvidia.com/en-us/data-center/h100.html
- https://developer.nvidia.com/blog/nvidia-hopper-architecture-in-depth/
- https://inferencex.semianalysis.com/chips/h100
- https://inferencex.semianalysis.com/chips/b200
- https://www.tomshardware.com/uk/news/nvidia-h200-gpu-announced
- https://servethehome.com/nvidia-updates-rubin-gpu-specs-as-first-production-hardware-arrives
