# Mixture of experts

## The short version

A mixture of experts, usually shortened to MoE, is a way of building a very large model that only uses a small part of itself for each word it processes. Instead of one big block of computation that every word passes through, the model has many smaller blocks, called experts, and a small decision-maker, called the router, that picks a few experts for each word. The rest sit idle for that word.

Why anyone bothers: it breaks the link between how much a model knows and how much it costs to run. A model's knowledge lives in its parameters, and more parameters generally means a smarter model. In an ordinary model, every parameter is used for every word, so doubling the parameters doubles the work. In a mixture of experts, you can have ten or thirty times more parameters than you actually use per word. You get much of the quality of a huge model for the computing cost of a small one.

There is a catch, and it is the thing to remember. Every expert must still sit in memory, because any word might need any expert. So a mixture of experts model is cheap in arithmetic but expensive in memory, and moving words between experts spread across many GPUs is its own engineering problem.

Most of the largest open-weight models released since 2025 work this way, including the DeepSeek, Qwen, Kimi, Llama four and OpenAI open-weight families. Knowing how it works tells you how to size hardware for them, why their speed behaves strangely, and what their model names actually mean.

## The problem it solves, and where you meet it

Picture this. Your platform team wants to self-host an open model for a customer with strict data rules. Someone proposes Qwen three thirty B A three B. The name says thirty billion total parameters and three billion active, and the model card confirms about thirty point five billion total and three point three billion activated per token. Three billion sounds small. The team sizes a single GPU with twenty-four gigabytes of memory, reasoning that a three billion parameter model at sixteen-bit precision needs only about seven gigabytes of weights.

The server fails to load the model. Out of memory. The wrong instinct was to treat active parameters as model size. All thirty point five billion parameters must be resident, because the router can send any token to any of the model's one hundred and twenty-eight experts in each layer. At sixteen bits, that is about sixty-one gigabytes of weights before any key value cache.

So the team moves to an eighty gigabyte GPU. Now the model loads, and a single user gets very fast responses, close to what a three billion parameter dense model would give. Then they load test with fifty concurrent agent sessions. Throughput per GPU is good but not nearly the ten times better than a thirty billion dense model that the ratio suggested, and tail latency is ragged. Under a large batch, the fifty sessions' tokens get routed to nearly all the experts in every layer, so every step now reads nearly all thirty billion parameters from memory, not three. And some experts are busier than others on this customer's traffic, so the GPU waits on the busiest ones.

The real picture is that a mixture of experts model has two sizes. Its total parameter count decides memory. Its active parameter count decides arithmetic per token. Which one decides speed depends on batch size and on whether you are bound by memory bandwidth or by compute, which is covered in 04-inference/05_gpus_for_ai_engineers.md. The fix is to size memory by total parameters, quantize the experts if memory is tight, expect the best speedups at moderate batch sizes, and for the biggest models spread experts across GPUs, which is called expert parallelism.

Where you meet this in real systems: in every model card that says "total" and "active", in the memory math for self-hosting open models, in serving engines such as vLLM and SGLang that have special machinery for these models, which has its own doc at 04-inference/02_serving_at_scale.md, in API pricing, where providers can charge little for huge models because their per-token compute is small, and in training, where mixture of experts is how labs get more quality from the same compute budget.

The judgment this buys you is telling apart two numbers that look like the same number on a model card: the parameters a model has, which you must store, and the parameters a model uses per token, which you must compute. Confusing them gets hardware sizing, cost estimates and latency predictions wrong in opposite directions.

## How it works

Start with where experts live. A transformer is a stack of blocks, and each block has two main parts: attention, which lets each token look at other tokens, and a feed-forward network, often called the MLP, which processes each token on its own through two or three large weight matrices. The transformer block has its own doc at 01-foundations/05_transformers_and_attention.md. In most transformers, the MLP holds roughly two thirds of the parameters. In a mixture of experts model, the attention part is usually left alone and the MLP is replaced.

Step one: replace one MLP with many. Instead of one feed-forward network per block, there are many, each the same shape, often smaller than the original. Each is called an expert. A model might have eight, sixty-four, one hundred and twenty-eight, or a few hundred experts per layer.

Step two: add a router. The router is a small learned matrix. For each token arriving at the layer, it multiplies the token's hidden vector by this matrix to produce one score per expert, then turns those scores into weights, usually with a softmax or, in some recent models, a sigmoid.

Step three: pick the top k. The router keeps only the k experts with the highest scores for that token, where k is small, often one, two or eight. This is called top-k routing. All other experts are skipped for this token. Their parameters exist but do no work.

Step four: run the chosen experts and blend. The token's vector goes through each chosen expert. Their outputs are added together, each multiplied by the router's weight for that expert. The result goes back into the residual stream, the running vector that carries each token through the layers, exactly as a normal MLP's output would.

Step five: repeat per token, per layer. Routing is decided independently for every token at every mixture of experts layer. The word "bank" in one sentence might go to experts three and fifty in layer ten, and to experts eighty-one and twelve in layer eleven. Neighbouring tokens in the same sentence can go to entirely different experts.

Step six: see why this saves compute. Each token only does the arithmetic of k experts, not all of them. If a layer has one hundred and twenty-eight experts and routes to eight, each token uses one sixteenth of that layer's expert parameters. The ratio of total experts to active experts is sometimes called sparsity. Total parameters grow with the number of experts. Compute per token grows only with k and the size of each expert.

Step seven: see why this costs memory and communication. Because the router might send any token to any expert, every expert must be loaded. And in a batch of many tokens from many requests, the tokens scatter across the experts, so the hardware must gather each expert's tokens together, run the expert, and send results back. On one GPU that is a shuffle in memory. Across many GPUs it is network traffic, and that is where most of the engineering pain lives.

Step eight: train the router along with everything else. The router is trained by ordinary gradient descent, since the blend weights are differentiable. Picking the top k is not smooth, but the gradient flows through the weights of the chosen experts, which is enough. There is a trap here, which the load balancing section covers: left alone, the router tends to collapse onto a few favourite experts.

What you observe: a mixture of experts model trains to a given quality with much less compute than a dense model of the same total size, serves each token with the arithmetic of a much smaller model, and needs the memory of the full model.

## The picture to hold in your head

Think of a large hospital with many floors.

Each floor is one layer of the model. Every patient walks through every floor, in order.

On each floor there is a triage nurse and a corridor of specialist doctors. The triage nurse is the router. The specialists are the experts.

When a patient arrives on a floor, the nurse takes a quick look and sends them to a small number of specialists, say two. That is top-k routing with k of two. Each specialist examines the patient and writes a note, and the nurse combines the notes, giving more weight to the specialist she was more confident about. That combined note goes with the patient to the next floor. That is the weighted blend going back into the residual stream.

The patient does not see every doctor. That is the compute saving: each patient's visit costs two consultations per floor, not forty.

But the hospital must employ and house every doctor, because the nurse might send any patient to any of them. That is the memory cost. The payroll and the building size follow the total number of doctors, not the number any one patient sees.

Some hospitals also have a general practitioner on every floor whom every patient sees, in addition to the specialists. That is a shared expert, and it is covered below.

Load balancing is the hospital administrator's problem. If the nurse sends everyone to the same two famous doctors, they have a queue out of the door while thirty others drink coffee. The hospital is paying for forty doctors and getting the throughput of two.

Capacity is each doctor's number of appointment slots per hour. If a doctor's slots are full, the extra patients are either sent to their second choice or simply skip that doctor and walk to the next floor with no note from this floor. That second case is called token dropping.

Expert parallelism is what happens when the hospital gets so big that the specialists are spread across several buildings. Now patients must be driven between buildings on every floor, and the shuttle bus, which is the network between GPUs, becomes the bottleneck.

What the picture gets right: total staff decides the building size, consultations per patient decide the cost of a visit, a bad triage nurse wastes most of the staff, appointment slots force trade-offs, and spreading across buildings creates a transport problem.

Where it breaks, and this matters: in a real hospital, specialists are specialists in something you can name, like cardiology or dermatology. In a trained mixture of experts model, experts mostly do not specialise by topic. The Mixtral paper looked for this and found no obvious pattern by subject: experts were used in similar proportions for academic physics, medical abstracts and philosophy papers. What they found instead was structure tied to syntax and surface form, such as the same expert handling indentation in Python code, and neighbouring tokens often going to the same experts. So do not picture a maths expert and a history expert. Picture doctors who have each become good at some hard-to-name slice of pattern. Also, a patient here is a single token, not a whole request, and it meets a different pair of doctors on every floor.

## The types, from simple to deep

### The classic sparse layer

What it is: the original modern design, from a 2017 Google paper by Noam Shazeer and colleagues titled Outrageously Large Neural Networks. It put a layer of up to thousands of experts between the layers of a recurrent network, with a trained gating network picking a few per example, and reported over a thousand times more model capacity for only minor losses in computational efficiency, with a largest model of about one hundred and thirty-seven billion parameters, for language modelling and translation.

The mechanism was top-k routing with noise added to the router scores during training, so that different experts got a chance to be picked, plus extra loss terms to encourage balanced use.

When you meet it: as history and vocabulary. GShard, from Google in 2020, brought the design into transformers and showed how to shard experts across many accelerators, which is the origin of expert parallelism.

What it costs: it worked, but training was unstable and the engineering was heavy, which is why it took years to become mainstream. In the hospital picture, this is the first hospital with a triage nurse at all.

### Top-one routing, the Switch Transformer

What it is: route each token to exactly one expert per layer. This was the key simplification of the 2021 Switch Transformer paper by William Fedus, Barret Zoph and Noam Shazeer at Google.

The mechanism: with k of one, there is no blending, less computation, and less communication, since each token goes to only one place. To handle load, each expert gets a fixed capacity, the number of tokens it can accept per batch, set to the batch's tokens divided by the number of experts, times a capacity factor a little above one. Tokens beyond capacity are dropped: they skip the expert and pass to the next layer unchanged through the residual connection. They also added an auxiliary load-balancing loss, described in the next section. The paper reported up to seven times faster pretraining than a comparable dense model at the same compute, and trained models past a trillion parameters.

When to pick it: it is a design you will mostly read about. Modern models prefer more experts with larger k, because blending several experts gives the router a smoother, easier learning problem.

What it costs: dropped tokens lose a layer's processing, and capacity factors trade wasted slots against dropped tokens. In the hospital picture, this is one specialist per patient per floor, with strict appointment slots.

### Load balancing, the problem inside every type

What it is: the set of techniques that keep the router from sending most tokens to a few experts.

The mechanism of the problem: early in training, some experts are randomly slightly better. The router sends them more tokens. They get more gradient updates, improve faster, and become even more attractive. This rich-get-richer loop is called routing collapse. Experts that get few tokens barely train, so the model wastes most of its parameters, and in distributed training, the GPUs holding popular experts become the bottleneck while the others idle.

The classic fix is an auxiliary loss. For each expert, measure the fraction of tokens actually sent to it and the average router probability it received, multiply those two together, sum across experts, and add a small multiple of that sum to the training loss. This sum is smallest when both are spread evenly, so the gradient nudges the router toward balance. The trouble is that this extra loss fights the main objective: pushing the router to be fair also pushes it away from the best choice for each token, and a strong balancing weight measurably hurts quality.

The newer fix, from DeepSeek, is auxiliary-loss-free balancing, used in DeepSeek V three in late 2024. Each expert gets a bias number that is added to its router score only when choosing the top k, not when computing the blend weights. After each training step, the bias is lowered a little for overloaded experts and raised a little for underloaded ones. So balance is enforced by a slow feedback controller outside the gradient, and the main loss is left alone. They kept a very small sequence-level balancing loss as a safety net, and reported dropping no tokens at all during training.

In the hospital picture, the auxiliary loss is a rule the nurse is graded on, fairness alongside accuracy, which sometimes makes her send a patient to the wrong doctor to keep the numbers even. The bias method is the administrator quietly adjusting each doctor's visibility at the front desk, a little each day, based on yesterday's queue, while the nurse keeps judging on medical grounds.

### Fine-grained and shared experts

What it is: two ideas from the DeepSeekMoE paper in January 2024 that most large open models now use in some form. First, split experts into many smaller ones and route to more of them. Second, add one or more shared experts that every token always passes through.

The mechanism of fine-grained experts: instead of sixteen experts with two active, use sixty-four experts each a quarter the size, with eight active. Compute per token is about the same. But the number of possible combinations of active experts explodes, so the model can compose much more specific mixtures for each token, and each expert can be narrower. DeepSeek V three used two hundred and fifty-six routed experts per layer with eight active per token. Moonshot's Kimi K two, from July 2025, pushed to three hundred and eighty-four experts with eight active, about one trillion total parameters and thirty-two billion active, and its report states that in their experiments, increasing sparsity, meaning more total experts for the same active count, improved performance at the cost of harder infrastructure.

The mechanism of shared experts: some knowledge is needed by nearly every token, such as basic grammar. Without a shared expert, every routed expert must learn a copy of it, wasting capacity. A shared expert holds the common knowledge once, and the routed experts can specialise. DeepSeek V three and Kimi K two each have one shared expert per layer. Meta's Llama four Maverick, from April 2025, has one hundred and twenty-eight routed experts and a shared expert, sends each token to the shared expert plus one routed expert, and alternates mixture of experts layers with ordinary dense layers. Meta gives it seventeen billion active and four hundred billion total parameters.

When to pick it: this is the current default design for large models.

What it costs: more, smaller experts means more routing decisions, more small matrix multiplications, which GPUs run less efficiently than a few big ones, and more communication in distributed settings. In the hospital picture, fine-grained experts are replacing ten general specialists with forty narrower ones and having each patient see four, and the shared expert is the general practitioner on every floor.

### Other routing schemes

What it is: alternatives to each token choosing its experts.

Expert-choice routing, proposed by Google in 2022, flips the direction: each expert chooses the tokens it scores highest, up to its capacity. Load is perfectly balanced by construction. But some tokens get many experts and some get none, and because an expert's choice depends on all the tokens in the batch, it fits poorly with generating text one token at a time, so it is rare in today's language models.

Other variations you will see in model cards include using a sigmoid instead of a softmax for router scores, which DeepSeek V three does, normalising the chosen experts' weights so they sum to one, adding a small penalty on large router scores for numerical stability, and limiting how many machines a token's experts may live on to cap network traffic. DeepSeek V three sent each token to experts on at most four machines.

In the hospital picture, expert choice is the doctors picking patients from the waiting room rather than the nurse assigning them.

### Upcycling

What it is: turning an already trained dense model into a mixture of experts model instead of training one from scratch. The technique, called sparse upcycling, was described by Google researchers in 2022.

The mechanism: copy the dense model's MLP into every expert of a new mixture of experts layer, add a freshly initialised router, and continue training. At the start, every expert is identical, so the model behaves like the dense one. Training then pushes the experts apart. Apple's 2025 technical report, for example, described upcycling a dense model into a sixty-four expert model and then using that as a teacher for its small on-device model, which connects to 02-training/05_distillation_and_small_models.md.

When to pick it: when you have a good dense checkpoint and want more capacity without paying for a full pretraining run.

What it costs: the experts start out identical and can stay too similar, and the quality ceiling is usually below a model trained sparse from the start at the same total compute. In the hospital picture, this is hiring forty copies of one excellent general doctor and letting them gradually develop their own specialities.

### Expert parallelism and serving

What it is: the systems side. How you run a mixture of experts model across many GPUs.

The mechanism: dense models are usually split across GPUs by cutting each weight matrix into slices, which is tensor parallelism, or by giving each GPU a range of layers, which is pipeline parallelism. Mixture of experts models add a third option: put different experts on different GPUs. For each mixture of experts layer, every GPU looks at its tokens, asks the router where each token goes, and sends each token to the GPU that holds its expert. This exchange, where every GPU sends to every other GPU, is called an all-to-all. The experts run, and a second all-to-all sends results back. Two all-to-alls per layer, in every layer, is why mixture of experts models are so sensitive to the network between GPUs.

DeepSeek V three trained on two thousand and forty-eight GPUs using sixty-four-way expert parallelism spread over eight machines, and wrote custom communication code and a pipeline schedule that overlaps this traffic with computation. DeepSeek also described serving-side tricks such as keeping extra copies of heavily used experts on more GPUs, because on real traffic some experts are consistently hotter than others. The Mixtral paper's finding that neighbouring tokens tend to go to the same experts makes this worse, since bursts of similar tokens pile onto the same GPU.

What you observe when serving: at small batch sizes, decoding is limited by how fast weights can be read from GPU memory, and a mixture of experts model only reads the active experts, so it is fast, close to a dense model of the active size. At large batch sizes, tokens touch most experts, so memory reads approach the full model, but the arithmetic per token is still only the active part, so the model is efficient if the hardware has enough memory and fast links. The key value cache, which is governed by attention, not by experts, is unchanged by any of this, and has its own doc at 04-inference/01_prefill_decode_and_the_kv_cache.md.

In the hospital picture, this is the multi-building hospital and its shuttle buses, plus putting extra copies of the busiest specialists in several buildings.

## What to do with this, and when to ignore it

When you read a model card, always find both numbers. Total parameters tell you the memory for weights: multiply by two bytes at sixteen-bit precision, one byte at eight-bit, half a byte at four-bit. Active parameters tell you roughly the compute per token and the speed at low batch sizes. OpenAI's gpt-oss one hundred and twenty B, from August 2025, is a clean example: about one hundred and seventeen billion total parameters and about five point one billion active, so it needs the memory of a large model and runs with the arithmetic of a small one.

For self-hosting, a mixture of experts model is a good deal when you have the memory and moderate to high traffic. It is a poor deal when memory is your constraint and traffic is low, because you pay to store the whole model and use a sliver of it. A dense model with the same active parameters needs a fraction of the memory, and a dense model of the same total size is far slower per token. Quantization helps more than usual here, because expert weights dominate memory, and the formats are covered in 04-inference/04_quantization.md.

For single-GPU and laptop use, the models that fit well are small mixtures of experts whose total size fits in memory, like the thirty billion total, three billion active class. They feel fast because decoding reads only the active experts.

For multi-GPU serving, use a serving engine with real expert parallelism support and measure under your own traffic, because expert load imbalance depends on your data. A benchmark on generic chat can hide a hot expert that your customer's code-heavy traffic overloads.

For fine-tuning, the usual advice from 02-training/04_fine_tuning_and_lora.md applies, with two additions. The router is often frozen, because training it on a small narrow dataset can unbalance it. And LoRA on every expert adds up, because there are so many experts, so many teams adapt attention and shared experts first and measure before touching routed ones.

When to ignore all this: if you only call models through an API, the architecture is hidden and what matters is the price and latency you observe, not the expert count. If you are choosing between two APIs, do not prefer one because it is or is not a mixture of experts; measure. And do not try to interpret individual experts as topic specialists or route your own traffic by guessing which expert handles it. The experts do not map to topics you could name, as the hospital picture's caveat says.

## Scenarios where this pays off

The model does not fit. The symptom is an out-of-memory error loading a model whose name suggests only a few billion parameters. The mechanism is that every expert must be resident, so memory follows total parameters, not active. The fix is to size memory from the total count, plus the key value cache, and quantize the weights if needed.

Throughput under load is worse than the ratio promised. The symptom is excellent single-user latency but only modest throughput gains at high concurrency compared with a dense model of the same total size. The mechanism is that large batches touch most experts in each layer, so memory traffic approaches the full model, and imbalanced routing leaves GPUs waiting on the busiest expert. The fix is to profile expert load on your real traffic, tune batch size to the point where latency and throughput balance, and, on multi-GPU setups, use expert replication for hot experts if your serving engine supports it.

A multi-GPU deployment is slow even though each GPU is underused. The symptom is low GPU utilisation with high step times on an expert-parallel deployment. The mechanism is the two all-to-all exchanges per layer saturating a slow interconnect, so GPUs idle while tokens travel. The fix is to keep expert parallelism within machines that share fast links, use the serving engine's communication overlap features, and prefer fewer, larger expert-parallel groups over spanning a slow network.

A fine-tune on a narrow dataset made the model worse at everything else. The symptom is a mixture of experts model fine-tuned on support tickets that degrades on general tasks more than a dense model did under the same recipe. The mechanism is that training the router on narrow data shifts which experts get used, so experts that held general skills get starved or overwritten. The fix is to freeze the router, adapt attention and shared experts first, mix in general data, and check a general benchmark before release.

The cost comparison between two models is wrong. The symptom is a spreadsheet that says a four hundred billion parameter model costs fifteen times more to serve than a twenty-seven billion dense one. The mechanism is pricing compute by total parameters, when per-token compute follows active parameters, about seventeen billion for a model like Llama four Maverick. The fix is to compute memory from total parameters and compute from active parameters, then measure real throughput on your hardware before deciding.

## Questions to answer out loud

What is the difference between total and active parameters, and what does each decide?

Pause and answer.

Total parameters count every expert in every layer, and all of them must be in memory because the router can send any token to any expert. Active parameters count what one token actually uses, the attention, any dense layers, the shared experts and the k chosen routed experts. Total decides memory for weights; active decides arithmetic per token and, at small batch sizes, how many bytes must be read per decoding step.

Why does a router collapse onto a few experts without load balancing?

Pause and answer.

Experts that happen to be slightly better early get more tokens, so they receive more gradient updates and improve faster, which makes the router send them even more. Underused experts barely train and fall further behind. Balancing breaks this loop, either with an auxiliary loss on the product of each expert's token fraction and average router probability, or with DeepSeek's per-expert bias adjusted after each step.

How does auxiliary-loss-free balancing avoid hurting quality?

Pause and answer.

It adds a bias to each expert's score only when selecting the top k, not in the blend weights, and updates that bias outside the gradient by lowering it for overloaded experts and raising it for underloaded ones. The main training loss is never distorted by a fairness term, so the router's gradient stays focused on choosing well while the bias steers load.

What do shared experts and fine-grained experts each fix?

Pause and answer.

Fine-grained experts split capacity into many smaller experts with more active per token, which keeps compute the same but greatly increases the number of expert combinations, so each token gets a more specific mixture and each expert can be narrower. Shared experts are always active and hold common knowledge once, so the routed experts do not each waste capacity learning the same basics.

Why is expert parallelism so sensitive to the network?

Pause and answer.

With experts on different GPUs, every mixture of experts layer needs an all-to-all exchange to send each token to the GPU holding its chosen experts and a second all-to-all to bring the results back. That is two rounds of every-GPU-to-every-GPU traffic per layer, in every layer, so interconnect bandwidth and latency directly add to step time unless the communication is overlapped with computation.

## The practice problem

Goal: see routing, sparsity and load imbalance with your own eyes, in under an hour on a laptop.

Write a tiny mixture of experts layer in PyTorch: eight experts, each a two-layer MLP, a linear router, and top-two routing with softmax weights over the chosen two. Put it inside a small model, for example two transformer blocks with the mixture of experts layer replacing the MLP, and train it for a few thousand steps on a small character-level text dataset. Train it twice: once with no balancing loss, and once with the standard auxiliary balancing loss at a small weight such as one hundredth. After training, run a held-out batch through each model and count the fraction of tokens routed to each expert.

Before running anything, write down three predictions. First, the total and active parameter counts of your mixture of experts layer, computed by hand. Second, for the model trained without balancing, the fraction of tokens that go to its single busiest expert. Third, the same for the model trained with balancing.

Then measure.

Pass, if all three hold: your hand-computed parameter counts match what PyTorch reports exactly; the busiest expert in the balanced model receives less than twenty-five percent of routing slots, where perfect balance is twelve and a half; and your two busiest-expert predictions are each within ten percentage points of the measured value. Fail if any one misses. If the unbalanced model is already balanced, train it longer or raise the learning rate before concluding anything, because collapse takes time to appear.

## The thirty-second version

A mixture of experts replaces each transformer MLP with many expert MLPs and a router that sends each token, at each layer, to its top few experts, blending their outputs by the router's weights. Each token does the arithmetic of only its chosen experts, so compute follows active parameters while every expert must sit in memory, so memory follows total parameters. Without balancing, the router collapses onto a few experts, and modern models fix this with a small auxiliary loss or with DeepSeek's per-expert bias adjusted outside the gradient. Fine-grained experts give each token a more specific mixture at the same compute, and shared experts hold common knowledge once. Experts specialise by surface patterns rather than nameable topics. Spreading experts across GPUs needs two all-to-all exchanges per layer, which makes the interconnect and expert load imbalance the main serving problems.

## Sources, for reading, not listening

- Outrageously Large Neural Networks: The Sparsely-Gated Mixture-of-Experts Layer, Shazeer and others, 2017: https://arxiv.org/abs/1701.06538
- Switch Transformers, Fedus, Zoph and Shazeer, 2021: https://arxiv.org/abs/2101.03961
- Mixtral of Experts, Mistral AI, 2024, including the routing analysis: https://ar5iv.labs.arxiv.org/html/2401.04088
- DeepSeekMoE: Towards Ultimate Expert Specialization, Dai and others, 2024: https://arxiv.org/abs/2401.06066
- DeepSeek-V3 Technical Report, 2024: https://arxiv.org/html/2412.19437v1
- DeepSeek-V3 technical details summary, for the layer and expert counts: https://gonzoml.substack.com/p/deepseek-v3-technical-details
- Kimi K2: Open Agentic Intelligence, Moonshot AI, 2025: https://arxiv.org/html/2507.20534v2
- The Llama 4 herd, Meta, April 2025: https://ai.meta.com/blog/llama-4-multimodal-intelligence/
- Qwen3-30B-A3B model card: https://huggingface.co/Qwen/Qwen3-30B-A3B
- gpt-oss-120b architecture notes, Sebastian Raschka: https://sebastianraschka.com/llm-architecture-gallery/models/gpt-oss-120b.md
- Apple Intelligence Foundation Language Models Tech Report 2025, on upcycling: https://arxiv.org/html/2507.13575v3
