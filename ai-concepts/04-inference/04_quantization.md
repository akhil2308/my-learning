# Quantization

## The short version

A language model is a huge pile of numbers. By default each of those numbers is stored with sixteen bits of precision, two bytes. Quantization means storing them with fewer bits instead, eight or four, sometimes even less, so the same model takes a half or a quarter of the memory.

That matters for two reasons. The first is fit: a model that needed two GPUs can fit on one, and a model that needed a server can fit on a laptop. The second is speed: when a model writes text, most of its time goes into moving those numbers out of memory, so moving half as many bytes makes each step close to twice as fast.

The cost is accuracy. Fewer bits means each number is rounded more coarsely, and the model's answers drift from what the full-precision model would say. The whole field of quantization is about rounding cleverly, so that the rounding lands where it hurts least. Done well, eight bits is close to free and four bits costs a little. Done badly, the model quietly gets worse in ways a quick chat will not show you.

## The problem it solves, and where you meet it

Picture this. Your team wants to self-host a seventy billion parameter open-weight model for the agent platform, so that customer data never leaves your cloud. You do the memory math from the prefill and decode doc: seventy billion parameters at two bytes each is about one hundred forty gigabytes of weights, before a single conversation's KV cache. That is two eighty gigabyte GPUs just to load it, and really more once you leave room for the cache. The budget allows one GPU.

Someone finds a four-bit version of the model on Hugging Face, about a quarter the size, and it loads on one card with room to spare. It answers chat questions fluently. Everyone is pleased. Two weeks later, the agent's tool calls start failing at a noticeably higher rate than they did in the hosted trial of the same model: malformed JSON arguments, a wrong enum value here, a skipped required field there. Long multi-step runs go off the rails more often in the later steps.

The wrong instincts are to blame the prompt, to add retries, or to conclude that the open model is simply worse than its benchmark scores suggest. You might also go the other way and conclude quantization is unsafe and buy the second GPU.

The real cause is that this particular four-bit version was made with a crude method, or with settings that damaged exactly the capabilities your agent leans on: precise structured output and long chains of dependent steps. Casual chat is forgiving; a misplaced comma in a tool call is not. And the team never measured: they checked that the model loaded and chatted, not that it passed your own agent evaluation set at the same rate as the full-precision model.

The fix has three parts. Choose the format to match the hardware and the bottleneck: on a recent data-centre GPU, eight-bit floating point weights and activations are close to lossless and fit this model on one card. If you need four bits, use a well-calibrated method such as AWQ or GPTQ, or a version the model's own lab trained to be quantized, rather than whatever file is most downloaded. And run your own evals on the quantized model before it ships, comparing task success, not just perplexity.

You meet quantization constantly. Nearly every open model has official or community quantized releases. Inference engines like vLLM, SGLang and TensorRT-LLM load quantized checkpoints directly. Ollama and llama.cpp default to four-bit files. NVIDIA's Hopper generation added eight-bit floating point to its tensor cores, and the Blackwell generation added four-bit floating point, so hardware and formats now move together. Some labs now train or post-train their models in low precision from the start: DeepSeek-V three was trained largely in eight-bit floating point, OpenAI's gpt-oss models shipped with their mixture of experts weights in a four-bit format, and Moonshot's Kimi K two Thinking used quantization-aware training for native four-bit weights.

The judgment this buys is telling apart two pairs of things that look identical. A quantized model that is as good as the original versus one that only seems as good on casual use. And a quantization that makes the model faster versus one that only makes it smaller.

## How it works

Step one is what a number format is. A floating point number is stored as three fields: a sign bit, some exponent bits that say roughly how big the number is, and some mantissa bits that give the precise digits within that size. More exponent bits give more range, from tiny to huge. More mantissa bits give more precision, meaning finer steps between neighbouring values.

The common formats differ only in how they split their bits. Thirty-two-bit float, FP thirty-two, has eight exponent bits and twenty-three mantissa bits, and it is what training used for years. Sixteen-bit float, FP sixteen, has five exponent bits and ten mantissa bits, so it is precise but its largest value is only about sixty-five thousand, and large values overflow. Brain float sixteen, BF sixteen, from Google, keeps all eight exponent bits of FP thirty-two and only seven mantissa bits, so it has the full range but coarser steps. BF sixteen is the default for training and serving modern models because range problems are worse than slight imprecision.

Eight-bit floating point, FP eight, comes in two main flavours. E four M three has four exponent bits and three mantissa bits, with a largest value of four hundred forty-eight; it is used for weights and activations. E five M two has five exponent bits and two mantissa bits, with more range and less precision; it is mostly used for gradients in training. Four-bit floating point, FP four, as used in the newest formats, is E two M one: one sign bit, two exponent bits, one mantissa bit. It can represent exactly eight magnitudes, zero, one half, one, one and a half, two, three, four and six, each positive or negative.

Integer formats have no exponent at all. INT eight has two hundred fifty-six evenly spaced levels. INT four has sixteen. Evenly spaced levels are good when the values you store are spread evenly, and bad when most values are small and a few are huge, which is exactly what neural network numbers tend to look like.

Step two is scaling, the heart of quantization. Sixteen levels cannot directly represent weights like point zero three and minus point one two. So you pick a scale factor. Take a group of weights, find the largest absolute value in the group, and choose the scale so that largest value maps to the largest level. Divide every weight by the scale, round it to the nearest level, and store the small integer. To use the weight, multiply the integer back by the scale. The scale itself is stored in higher precision, usually sixteen bits, once per group. Some schemes also store a zero point, an offset, so that a group whose values are not centred on zero can use all its levels. That is asymmetric quantization; without the offset it is symmetric.

The error you introduce is the rounding: each weight lands on the nearest level, so it can be off by up to half a step. The step size is the scale, and the scale is set by the largest value in the group. So one very large value in a group makes the step big for everyone in that group, and the small values, which are most of them, get rounded harshly, many of them to zero.

Step three is granularity: how many numbers share one scale. One scale for an entire weight matrix, per-tensor scaling, is cheap but fragile, because one outlier anywhere sets the step for millions of weights. One scale per output channel, per-channel, is better. One scale per small group of consecutive weights, per-group, with groups of one hundred twenty-eight a common choice for four-bit weights, is better still. The newest hardware formats go further, with a scale for every block of thirty-two or sixteen values. The trade is overhead: a sixteen-bit scale shared by one hundred twenty-eight four-bit weights adds one eighth of a bit per weight, while a scale per sixteen weights adds more.

Step four is deciding what to quantize. A model at inference has three kinds of numbers in play. The weights are fixed, known in advance, and make up most of the memory. The activations are the intermediate values flowing through the network for each token, computed fresh every step. And the KV cache holds keys and values for past tokens, which 04-inference/01_prefill_decode_and_the_kv_cache.md covers. Each can be quantized separately, and the shorthand for a scheme names them: W four A sixteen means four-bit weights and sixteen-bit activations; W eight A eight means eight bits for both.

Step five is what actually gets faster, and it depends on which of those you quantized. Recall that decode is limited by memory bandwidth: every step reads every weight. With weight-only quantization, the GPU reads four-bit weights from memory, expands them back to sixteen bits inside the chip, right next to the arithmetic units, and then does normal sixteen-bit math. The expansion costs a little arithmetic, but arithmetic was idle anyway. The memory read is a quarter the size. So weight-only quantization speeds up decode, roughly in proportion to the bytes saved, minus the expansion overhead. For a seventy billion parameter model, one hundred forty gigabytes at sixteen bits takes about forty milliseconds to read on an H one hundred with about three point three five terabytes per second of bandwidth, while four-bit weights with group scales, around thirty-five to forty gigabytes, take about eleven or twelve milliseconds. That is a ceiling; real kernels land below it.

But weight-only quantization does nothing for prefill, or for decode with very large batches, because those are limited by arithmetic, and the arithmetic is still sixteen-bit. To speed those up you must quantize the activations too, so the multiplication itself happens in eight-bit or four-bit on tensor cores that support it. A tensor core doing FP eight math does roughly twice the operations per second of the same chip doing sixteen-bit math, and FP four roughly doubles it again on hardware that supports it. That is the W eight A eight or W four A four path.

Step six is why activations are harder than weights. Weights are known ahead of time, so you can study them at leisure and choose scales carefully. Activations change with every input, so their scales must be estimated from sample data or computed on the fly. Worse, large language models develop a small number of activation channels with values tens of times larger than the rest. Tim Dettmers and colleagues' LLM dot int eight paper in 2022 showed these systematic outlier features emerging as models grow, and that naive eight-bit activation quantization breaks the model because of them. Their fix was to pull those few outlier channels out and multiply them in sixteen-bit while more than ninety-nine point nine percent of values used eight-bit. Later methods, below, found cheaper ways around the outliers.

Step seven is calibration. Most quantization methods look at the model running on a few hundred sample inputs, the calibration set, to see which weights and activation channels matter most, and then choose scales and roundings that minimise the error on the outputs, not just on the weights themselves. The calibration data matters: calibrate on generic English web text and deploy on code or Hindi, and the method has optimised for the wrong thing.

Step eight is where the quality goes. Each rounding is tiny. But a model has dozens of layers, each adding a little error to the next layer's input, and a long generation feeds the model's own slightly-off outputs back in as inputs. The damage shows up first where the model's choice between two tokens is close: exact numbers, rare facts, precise formats, code syntax, and long dependent reasoning. It shows up last on fluent general chat, which is why a quantized model can feel fine and still fail your agent's structured tool calls.

## The picture to hold in your head

Picture a tape measure with only a fixed number of tick marks on it. A full-precision tape has thousands of marks. A four-bit tape has just sixteen. Your job is to measure a pile of objects and write each measurement down as which tick mark it is nearest to.

The format is the design of the tape. An integer tape has its sixteen marks evenly spaced. A floating point tape has its marks bunched closely together near zero and spread further apart for larger lengths, which suits piles where most objects are small. That is what the exponent does. BF sixteen is a tape that reaches very far but with fairly coarse marks; FP sixteen is a tape with finer marks that stops sooner.

The scale is how far you stretch the tape. Before measuring a box of objects, you stretch the tape so its last mark just reaches the largest object in the box. Then every other object gets the nearest mark. You write down the stretch once on the box's label, and each object's mark number. To recover a length, read the mark number and multiply by the stretch.

The outlier problem is one enormous object in the box. To reach it, you stretch the tape so far that all the small objects, which are nearly everything, fall between the first two marks and get written down as zero.

Granularity is how many objects you put in each box. One giant box for the whole warehouse means one stretch for everything, and one outlier ruins it for all. Small boxes of one hundred twenty-eight objects, or sixteen, each with its own stretch, mean one outlier only spoils its own box. The price is a label on every box.

What to quantize is which piles you measure coarsely. The weights are a warehouse of fixed furniture you can measure carefully once. The activations are parcels arriving on a conveyor belt, a new batch every moment, so you have to stretch the tape in a hurry, and a few of the parcels are always oversized.

And here is why coarse tapes make things faster. Go back to the translator from the prefill and decode doc, who carries a heavy reference binder from the shelf for every word. Quantized weights are the same binder printed in a compact shorthand, a quarter of the weight. The walk, which was the bottleneck, gets four times lighter. The translator spends a moment expanding the shorthand in their head, but their head was idle during the walk anyway. That is weight-only quantization speeding up decode. If the translator also thinks in shorthand, doing the arithmetic itself in the compact form, that is activation quantization, and it speeds up the heavy reading of prefill.

What the picture gets right: why fewer marks means more rounding error, why the stretch is set by the largest value, why outliers are the enemy, why small boxes with their own labels help, and why a lighter binder speeds up the walk.

Where it breaks: real methods do not just pick the nearest mark. The best ones deliberately round some objects the wrong way so that the errors cancel out in what the model computes next, which no tape measure does. And the tape picture hides that the errors compound through dozens of layers.

## The types, from simple to deep

These run from the simplest and safest choices to the newest and most aggressive.

### Round to nearest, the baseline

What it is: pick a scale per group, round every weight to the nearest level, done. No calibration data. When you pick it: at eight bits, where the levels are fine enough that plain rounding is nearly harmless, and as the baseline every other method is measured against. What it costs: at four bits and below, plain rounding on per-tensor or per-channel scales loses noticeable quality, and at three bits it often breaks the model. In the tape picture, it is just reading the nearest mark.

### FP eight weights and activations

What it is: weights and activations both in FP eight, usually E four M three, with per-tensor or per-channel scales, running on tensor cores that do FP eight math natively, which means NVIDIA Hopper, Ada and later, and recent AMD accelerators. When you pick it: this is the default on a modern data-centre GPU. It halves weight memory, speeds up decode through bandwidth and prefill through compute, and it is about as close to free as quantization gets. A large 2024 study by Kurtic and colleagues, running over half a million evaluations across the Llama three point one family, found FP eight weights and activations effectively lossless at every model size they tested. What it costs: it needs supporting hardware; on older GPUs like the A one hundred there is no FP eight math, so the speedup disappears. In the tape picture, it is a tape with two hundred fifty-six marks, bunched near zero, and that is enough for almost everything.

### INT eight weights and activations, with SmoothQuant

What it is: eight-bit integers for both, which older hardware supports natively. The outlier problem bites here, so the standard trick is SmoothQuant, from 2022. It notices that activations are hard to quantize because of outlier channels, while weights are easy. So for each channel it divides the activation by a smoothing factor and multiplies the matching weight by the same factor. The product is mathematically unchanged, but the outliers in the activations shrink and the weights absorb a little of the difficulty. The paper reported up to one point five six times speedup and half the memory with minimal accuracy loss. When you pick it: on hardware without FP eight. What it costs: calibration, and somewhat more loss than FP eight; the Kurtic study found one to three percent accuracy degradation with careful tuning. In the tape picture, SmoothQuant shrinks the oversized parcels on the conveyor belt before measuring them, and compensates by slightly enlarging the matching furniture in the warehouse, which is easy to measure carefully.

### Four-bit weight-only: GPTQ

What it is: four-bit or three-bit weights, sixteen-bit activations, produced with a smarter rounding procedure. GPTQ, from Frantar and colleagues in 2022, quantizes a layer's weights one column at a time, and after rounding each column, it adjusts the not-yet-rounded columns to compensate for the error just introduced. It uses approximate second-order information, a measure of how sensitive the layer's output is to each weight, computed from calibration data. The paper quantized a one hundred seventy-five billion parameter model to three or four bits in about four GPU hours with little accuracy loss. When you pick it: when memory is the constraint and decode speed matters, with one GPU and low to moderate traffic. What it costs: calibration time and data, and the same quality sensitivity to calibration domain. In the tape picture, GPTQ measures one object, notices it rounded that one up a bit, and nudges its notes for the next objects down a bit so the total comes out right.

### Four-bit weight-only: AWQ

What it is: activation-aware weight quantization, from Lin and colleagues in 2023. Its observation is that a small fraction of weight channels, about one percent, matter far more than the rest, and you find them by looking at which channels see large activations, not by looking at the weights themselves. Rather than keeping those in higher precision, which hardware handles badly, AWQ scales up the important channels before quantization so they get relatively finer steps, and scales the matching activations down to keep the maths equivalent. It needs no backpropagation, so it is fast and less prone to overfitting the calibration set. When you pick it: the same situations as GPTQ; the two are close in quality, and which is better varies by model, so test both if a version of each exists. What it costs: calibration data, and like all weight-only methods, no speedup in compute-bound prefill. In the tape picture, AWQ finds the few pieces of furniture that get handled most often and gives them a stretch of tape with finer marks.

### GGUF k-quants in llama.cpp

What it is: the family of file formats Ollama and llama.cpp use for laptops and CPUs, with names like Q four K M or Q eight zero. The k-quant schemes use blocks with their own scales, nested inside super-blocks that quantize the scales themselves, and they mix precisions, giving more bits to the tensors that are most sensitive. The letter at the end, S, M or L, says how much mixing. An importance matrix, computed from calibration text, can guide where the bits go. When you pick it: any time you run locally on a Mac, a laptop GPU or a CPU. Q four K M is the common default, a little under five bits per weight on average; Q eight zero is near lossless at nearly twice the size. What it costs: these are weight-only formats tuned for llama.cpp's own kernels, not what you would serve from vLLM on a data-centre GPU. In the tape picture, it is a warehouse where the most delicate furniture gets a fine tape and the sturdy stuff gets a coarse one.

### KV cache quantization

What it is: storing the keys and values in FP eight or lower instead of sixteen bits. This halves the cache, which, as the prefill and decode doc showed, is often what limits how many conversations fit on a GPU. vLLM supports an FP eight cache. When you pick it: when concurrency or context length is capped by cache memory. What it costs: a small, model-dependent accuracy risk, larger for very long contexts, because the cache is read at every step and small errors in keys change where attention looks. Keys tend to have outlier channels too, so careful schemes treat keys and values differently. In the tape picture, it is measuring the sticky notes on the desk with a coarser tape, so more of them fit.

### Four-bit floating point with micro-block scales: MXFP four and NVFP four

What it is: four-bit floating point values in E two M one, each small block with its own scale, built into hardware. MXFP four, from the Open Compute Project's microscaling standard, uses blocks of thirty-two values sharing one power-of-two scale. NVFP four, NVIDIA's format for its Blackwell generation, uses blocks of sixteen values, each with an FP eight scale that can take fractional values, plus one thirty-two-bit scale per tensor. NVIDIA's description puts NVFP four at about four and a half bits per value including scales, around three and a half times smaller than FP sixteen and about one point eight times smaller than FP eight, and reports one percent or less accuracy loss on DeepSeek R one when quantized from FP eight. That is the vendor's own claim, so verify on your model. When you pick it: on Blackwell-class GPUs, where four-bit tensor core math makes both prefill and decode faster, and for models released in these formats, such as gpt-oss with its mixture of experts weights in MXFP four, which lets the one hundred seventeen billion parameter version fit on a single eighty gigabyte GPU. What it costs: hardware support, and four-bit activations are still delicate. In the tape picture, it is sixteen marks bunched near zero with a separate stretch written on every small box of sixteen or thirty-two objects, so outliers only ever spoil a tiny box.

### Quantization-aware training and native low precision

What it is: instead of rounding a finished model, train or fine-tune it with the rounding simulated in the forward pass, so the model learns weights that survive it. Google released quantization-aware trained versions of Gemma three, and reported that for the twenty-seven billion parameter model, the four-bit version drops from fifty-four gigabytes to about fourteen, fitting a twenty-four gigabyte consumer card, with the perplexity drop from quantizing cut by about half compared with quantizing after training. Moonshot's Kimi K two Thinking applied quantization-aware training during post-training to get native four-bit weights for its mixture of experts layers, with all its published benchmarks reported at that precision. At the far end, DeepSeek-V three was pretrained largely in FP eight, so low precision was never an afterthought. When you pick it: you usually do not do it yourself; you pick a model whose builders did. If you fine-tune, as in 02-training/04_fine_tuning_and_lora.md, QLoRA does train adapters on top of a frozen four-bit base model, which is a related but different idea. What it costs: training compute and access to the training pipeline. In the tape picture, it is building furniture that is designed from the start to be measured with a coarse tape, so no measurement falls awkwardly between marks.

## What to do with this, and when to ignore it

The defaults are clear. On a Hopper or newer data-centre GPU, serve FP eight weights and activations, with an FP eight KV cache if memory is tight. It is near lossless and speeds up both phases. If the model's lab publishes an official quantized or natively low-precision version, prefer it over a community conversion, because the lab evaluated it. If you need four bits on a data-centre GPU, use an AWQ or GPTQ checkpoint with group scales, or NVFP four on Blackwell. On a laptop, use Q four K M, and step up to Q five or Q eight if quality matters more than size.

Match the scheme to the bottleneck. If you serve one user at a time or low traffic, decode dominates and weight-only four-bit gives the best cost for the speed. If you serve heavy batched traffic, the arithmetic becomes the limit and you need activations quantized as well; the Kurtic study put it directly, finding four-bit weight-only most cost-efficient for one request at a time and eight-bit weights and activations better under continuous batching.

Always measure on your own tasks. Perplexity and general benchmarks hide the damage that hits tool calls, structured output, code and long reasoning. Run your agent evaluation set, the one from 08-quality/01_evals_and_benchmarks.md, on the quantized model next to the full-precision one, and compare task success rates, not vibes.

Be more careful with small models and very low bit widths. A seventy billion parameter model at four bits usually beats a smaller model at sixteen bits in the same memory, but a one billion parameter model at three bits is often badly damaged, because small models have less redundancy to absorb errors.

When to ignore this: if you only call hosted APIs, you do not choose the quantization, though you should know providers may serve the same open model at different precisions, which can explain quality differences between providers. If the model fits comfortably in sixteen bits and speed is fine, quantizing is optional. And do not chase two-bit and three-bit research methods for production unless you have measured that four-bit does not fit and you have evals to catch the damage.

## Scenarios where this pays off

The first scenario: your self-hosted agent's tool-call failure rate rises after moving to a four-bit community model, while chat quality seems unchanged. Underneath, coarse rounding perturbs the close calls between tokens, and structured output is full of close calls: a quote versus a comma, one enum value versus another. The fix is to run your tool-calling eval on both versions, move to FP eight or a better-calibrated four-bit checkpoint, and consider schema-constrained decoding so the format cannot drift, which 06-building/02_structured_outputs_and_tool_calling.md covers.

The second scenario: you quantize to four-bit weight-only and single-user streaming gets much faster, but time to first token on long RAG prompts does not improve at all. Underneath, prefill is compute-bound, and weight-only quantization expands the weights back to sixteen bits for the arithmetic, so the math is unchanged. The fix, if prefill matters, is to quantize activations as well, with FP eight on hardware that supports it, and to shorten the prompt or reuse cached prefixes as in 04-inference/02_serving_at_scale.md.

The third scenario: you apply FP eight on an older A one hundred cluster and see memory savings but no speedup, or even a slowdown. Underneath, that GPU has no FP eight tensor cores, so the engine stores FP eight but computes in sixteen-bit, converting every step. The fix is to use INT eight with SmoothQuant or four-bit weight-only kernels on that hardware, or to move the workload to newer GPUs. GPU generations are covered in 04-inference/05_gpus_for_ai_engineers.md.

The fourth scenario: a quantized model does well on your English evals but a Hindi and Kannada customer reports noticeably worse answers. Underneath, the quantization was calibrated on English text, so the method protected the weights and channels that matter for English and let others round harshly. The fix is to calibrate with data that matches your deployment, including your languages and domains, or to use a format like FP eight that needs little calibration.

The fifth scenario: after turning on an FP eight KV cache to fit more concurrent users, answers on very long documents start missing details from early in the context, while short conversations are fine. Underneath, the rounding in the cached keys slightly shifts attention scores, and over a long context, small shifts can move attention away from the one far-back token that mattered. The fix is to check long-context recall on your own documents before and after, keep the cache at sixteen bits for long-context endpoints, or use a scheme that scales keys more finely.

## Questions to answer out loud

Why does four-bit weight-only quantization speed up decode but not prefill?

Pause and answer.

Decode is bound by memory bandwidth, and four-bit weights are a quarter the bytes to read, while expanding them to sixteen bits uses arithmetic that was idle. Prefill is bound by arithmetic, and weight-only schemes still do the multiplication in sixteen-bit, so the compute is unchanged.

Why is one outlier value so damaging, and how does finer granularity help?

Pause and answer.

The scale for a group is set by its largest absolute value, so one outlier makes the step between levels large for every value sharing that scale, and the many small values round harshly or to zero. Smaller groups, each with its own scale, confine the outlier's damage to its own group.

What does SmoothQuant do, and why does the model's output not change?

Pause and answer.

It divides each activation channel by a smoothing factor and multiplies the matching weight row by the same factor. The matrix product is mathematically identical, but activation outliers shrink, moving quantization difficulty from the activations, which are hard to quantize, to the weights, which are easy.

What is the difference between how GPTQ and AWQ protect quality?

Pause and answer.

GPTQ rounds weights one column at a time and adjusts the remaining unrounded weights to compensate for the error, using second-order sensitivity from calibration data. AWQ finds the roughly one percent of weight channels that see large activations and scales them up before rounding so they get finer effective steps, with the inverse scale folded into the activations.

Why might a quantized model pass a casual chat test but fail your agent's eval?

Pause and answer.

Rounding error mostly flips tokens where the model's choice was close. Fluent chat has many acceptable next tokens, so small shifts do not matter, while structured output, code and long dependent reasoning have one right token at many steps, and errors compound over long generations.

## The practice problem

Measure the trade-off on your laptop with llama.cpp. Download one model of around seven or eight billion parameters in three GGUF versions: Q eight zero, Q four K M and Q two K. Use llama.cpp's benchmark tool for speed, and its perplexity tool on a fixed text file of a few thousand tokens for quality. Also write twenty short questions with exact answers, such as arithmetic, dates and a JSON output task, and score each version.

Before running anything, write down four predictions. First, the file size of the Q four K M version in gigabytes, calculated from the parameter count and a bits-per-weight estimate you choose and justify. Second, the ratio of decode tokens per second for Q four K M compared with Q eight zero. Third, the percentage increase in perplexity from Q eight zero to Q four K M, and from Q eight zero to Q two K. Fourth, how many of your twenty exact-answer questions each version gets right.

Then run everything.

Pass if all four hold: your file size is within fifteen percent of the actual file, your decode speed ratio is within thirty percent of the measured ratio, you correctly ordered the three versions on perplexity and correctly predicted whether Q two K's increase is more than three times Q four K M's, and your question scores are within two of the actual count for each version. Fail if any one misses. When you fail, name the mechanism you mispredicted: bits per weight including scales, bandwidth versus expansion overhead, or how error grows as levels shrink.

## The thirty-second version

Quantization stores each weight or activation with fewer bits, by choosing a scale per group, dividing, rounding to the nearest representable level and multiplying back when used. The scale is set by the largest value in the group, so outliers make everyone else's rounding coarse, and finer groups with their own scales limit the damage. Weight-only schemes like GPTQ and AWQ shrink the bytes read each decode step and so speed up bandwidth-bound decode, but not compute-bound prefill, which needs activations quantized too. FP eight weights and activations on supporting hardware are close to lossless, while four-bit needs careful calibration, and formats like MXFP four and NVFP four put a scale on every block of sixteen or thirty-two values. SmoothQuant moves outlier difficulty from activations to weights by an equivalent rescaling, and quantization-aware training teaches the model weights that survive rounding. Damage shows first on close token choices, structured output, code and long reasoning, so only your own task evals can tell you a quantized model is good enough.

## Sources, for reading, not listening

- Frantar and others, GPTQ: Accurate Post-Training Quantization for Generative Pre-trained Transformers: https://arxiv.org/abs/2210.17323
- Lin and others, AWQ: Activation-aware Weight Quantization for LLM Compression and Acceleration: https://arxiv.org/abs/2306.00978
- Xiao and others, SmoothQuant: Accurate and Efficient Post-Training Quantization for Large Language Models: https://arxiv.org/abs/2211.10438
- Dettmers and others, LLM.int8(): 8-bit Matrix Multiplication for Transformers at Scale: https://arxiv.org/abs/2208.07339
- Kurtic and others, Give Me BF16 or Give Me Death? Accuracy-Performance Trade-Offs in LLM Quantization: https://arxiv.org/abs/2411.02355
- NVIDIA developer blog, Introducing NVFP4 for Efficient and Accurate Low-Precision Inference: https://developer.nvidia.com/blog/introducing-nvfp4-for-efficient-and-accurate-low-precision-inference
- OpenAI gpt-oss-120b model card on Hugging Face: https://huggingface.co/openai/gpt-oss-120b
- Moonshot AI, Kimi K2 Thinking model card on Hugging Face: https://huggingface.co/moonshotai/Kimi-K2-Thinking
- Google Developers Blog, Gemma 3 QAT Models: https://developers.googleblog.com/en/gemma-3-quantized-aware-trained-state-of-the-art-ai-to-consumer-gpus/
- DeepSeek-V3 Technical Report, FP8 mixed-precision training: https://arxiv.org/pdf/2412.19437
- vLLM documentation, Quantized KV Cache: https://docs.vllm.ai/en/latest/features/quantization/quantized_kvcache.html
