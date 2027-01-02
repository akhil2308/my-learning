# Fine-tuning and LoRA

## The short version

Fine-tuning means taking a model that already exists and training it a little more on your own examples, so that it changes how it behaves. The base model already knows language, code and a lot about the world. Fine-tuning nudges it toward one job: always answering in your format, always calling your tools the right way, always sounding like your product.

Doing this the old way meant changing every one of the model's billions of numbers, which needs a lot of expensive memory and leaves you with a full new copy of the model for every job. LoRA, short for low-rank adaptation, is the trick that made fine-tuning cheap. You freeze the original model and train a small add-on that sits beside it. The add-on is often well under one percent of the size of the model, and you can swap add-ons in and out like attachments.

The most important thing to learn here is not how LoRA works. It is when to fine-tune at all. Most problems people try to fix with fine-tuning are better fixed with a better prompt or with retrieval. Fine-tuning is good at changing behavior. It is bad at teaching facts.

## The problem it solves, and where you meet it

Picture this. Your platform hosts a support agent for a customer. The customer complains that the agent does not know their product well: it invents settings that do not exist and gets pricing wrong. Someone on the team says the obvious thing: we have three hundred pages of product docs, let us fine-tune the model on them so it knows the product.

You run the fine-tune. The loss goes down nicely. You test it, and the agent now sounds much more like the product docs. It uses the right vocabulary and the right tone. But it still invents settings, and now it invents them more confidently, in the house style, so they are harder to spot. Two weeks later the pricing page changes and the model is quoting the old price, because the old price is baked into its weights.

The wrong instinct was treating a knowledge problem as a training problem. Fine-tuning on a few hundred pages does not give the model a reliable lookup table of facts. Each document is seen a few times, the gradient updates spread that information thinly across shared weights, and what mostly gets learned is the surface: the words, the tone, the shape of an answer. The model learns to sound like it knows. The real fix was retrieval: fetch the relevant doc page at question time and put it in the prompt, so the facts are fresh and checkable. Retrieval has its own doc, at 06-building/03_retrieval_augmented_generation.md.

Now flip the story. A month later the same agent must output a strict ticket-classification object with one of forty internal category codes, plus a tool call in your platform's format, on every single turn. Prompting gets it right ninety-something percent of the time, but at your volume the misses add up, and the prompt with all forty categories and twenty examples is long, so every call pays for those tokens. Here fine-tuning is exactly right. The task is a behavior: a fixed format, a fixed label set, a fixed style. A small model fine-tuned on a few thousand labelled tickets can do it more reliably than a big model with a long prompt, at a fraction of the cost per call.

Where you meet this in real systems: tool-calling reliability for a custom tool schema, classification and routing steps inside an agent graph, structured extraction from messy documents, a consistent brand voice, a domain dialect like legal or medical shorthand, and the per-customer customization that agent-building platforms like to sell. Post-training at the labs, the work that turns a raw model into a chat assistant, is also fine-tuning at huge scale, and has its own doc at 02-training/02_post_training_sft_rlhf_dpo.md.

The judgment this buys you is telling apart two failures that look identical in a demo: the model does not know something, and the model does not behave the way you want. The first is a context problem, fixed with prompts and retrieval. The second is a training problem, and fine-tuning is the tool.

## How it works

Start with what fine-tuning actually does. A model is a long list of numbers called weights, arranged in big grids called matrices. Training means showing the model an example, measuring how wrong its prediction was with a number called the loss, computing for every weight which direction would reduce that loss, and moving each weight a tiny step in that direction. The doc at 01-foundations/02_how_neural_networks_learn.md covers this loop in full. Fine-tuning is the same loop, started from a trained model instead of random numbers, run on your small dataset.

Step one: build the dataset. For supervised fine-tuning each example is a prompt and the ideal response. The loss is usually computed only on the response tokens, so the model learns to produce answers, not to predict your prompts. A few hundred to a few thousand clean examples is typical for a narrow behavior. Quality and consistency matter more than volume: if two examples disagree on the format, the model learns the disagreement.

Step two: full fine-tuning, the expensive baseline. Every weight is trainable. For each weight, training keeps the weight itself, its gradient, and, with the common Adam optimizer, two running averages per weight that smooth out the updates. In a common mixed-precision setup that adds up to roughly sixteen bytes per parameter before you count activations. For a seven billion parameter model that is on the order of one hundred and twelve gigabytes, which already means multiple large data-center GPUs. And the output is a complete new copy of the model, fourteen gigabytes or so at sixteen-bit precision, for every customer or task.

Step three: notice that the change is simple. The key observation behind LoRA, from the 2021 paper by Edward Hu and colleagues at Microsoft, is that the change fine-tuning makes to a weight matrix tends to have low intrinsic rank. Rank, in plain terms, is how many genuinely independent directions a change has. A matrix with four thousand rows and four thousand columns can in principle push in four thousand independent directions at once. But the update needed to teach a model one narrow behavior seems to need far fewer: a handful of directions, combined.

Step four: write the change as two thin matrices. Instead of learning a full update to a weight matrix, LoRA learns two skinny matrices. Call them A and B. A squeezes the input down to a small number of dimensions, called the rank, often eight, sixteen or sixty-four. B expands it back out. Their product has the same shape as the original weight matrix, but it can only express changes of that low rank. During training, the original weight is frozen and only A and B learn. The layer's output becomes the frozen weight's output plus the output of the thin path through A and B, scaled by a constant.

Do the arithmetic for one square matrix with four thousand and ninety-six rows and columns. The full matrix has about sixteen point eight million numbers. A rank sixteen adapter has sixteen times four thousand and ninety-six for A plus the same for B, which is about one hundred and thirty-one thousand numbers. That is one hundred and twenty-eight times fewer. Across the whole of a very large model, the original paper reported cutting trainable parameters by ten thousand times and GPU memory needs by three times, for GPT-three at one hundred and seventy-five billion parameters.

Step five: start from no change. B is initialized to zeros and A to small random values. So at the first training step, the product of B and A is exactly zero and the model behaves exactly like the base model. Training then grows the adapter away from zero only as far as the data demands. This is why a LoRA run never starts by wrecking the model.

Step six: train only the adapter. Gradients still flow backward through the frozen weights, because the loss depends on them, but you never store optimizer state for them or update them. Memory now goes to the frozen weights at their storage precision, the activations, and the tiny adapter with its optimizer state. A seven billion parameter base at sixteen-bit precision is about fourteen gigabytes, which fits on a single large consumer or workstation GPU, with room for activations if you keep batches modest.

Step seven: ship or merge. The finished adapter is a small file, often tens of megabytes. At serving time you can keep it separate and add its path to each layer, or merge it: multiply B by A once, add the result into the frozen weight, and you have an ordinary model with zero extra latency. The original paper stressed this point, because older adapter methods added extra layers that every request had to pass through.

What you observe from all this: a LoRA run on a small dataset finishes in minutes to hours on one GPU, produces a file you can version like code, and leaves the base model untouched, so a bad adapter is a rollback of one file.

## The picture to hold in your head

Think of the base model as a large printed city map that took years to survey. It is detailed and mostly right, and reprinting it is enormously expensive.

Full fine-tuning is reprinting the whole map with your corrections. You can change anything, every street and every label. But it costs a fortune, you need a whole print shop, and you end up with a separate full map for each customer. You can also accidentally smudge neighborhoods you never meant to touch while redrawing your own.

LoRA is a transparent overlay sheet laid on top of the printed map. You draw your corrections on the overlay and leave the map itself alone. The rank is how many pens you are allowed: with eight pens you can draw eight independent kinds of correction, combined in different strengths across the map. Starting B at zero is starting with a clean, empty overlay, so on day one the map looks exactly as printed. Training is drawing on the overlay only where your examples show the map is wrong for your purpose. Shipping the adapter is handing someone the overlay sheet, which weighs almost nothing. Merging is laminating the overlay onto a copy of the map so it becomes one sheet again.

Prompting and retrieval fit the same picture. A prompt is a sticky note clipped to the map for today's trip: cheap, temporary, gone next trip. Retrieval is clipping the relevant page of a street directory to the map at the moment you need it, so it is always the latest directory. Fine-tuning changes the map itself, so it should be reserved for things that are true on every trip.

What the picture gets right: the frozen original, the cheap separable correction, swapping overlays per customer, laminating at the end, and why you would never reprint the map to note today's road closure.

Where it breaks: a real overlay correction is local, one street. A LoRA correction is not local. Each of the low-rank directions changes how the layer responds to every input, a little, so an adapter trained on support tickets also shifts behavior on poetry. That is why adapters can still cause forgetting, though less than full fine-tuning. And "pens" is a loose image for rank: rank means independent directions in a very high-dimensional space, not physical strokes.

## The types, from simple to deep

### Full fine-tuning

What it is: every weight trainable, standard training loop, small learning rate, your data.

The mechanism is the loop from step two. It has the most capacity to change the model, which matters when the dataset is large and genuinely new to the model, such as continued pretraining on billions of tokens of a new language or code base.

When to pick it: you are a lab or a well-funded team, the change is large, and you can afford one full model copy per variant. In the map picture, you are reprinting because the city has changed so much an overlay would be unreadable.

What it costs: the memory math above, a full copy per variant, and the highest risk of catastrophic forgetting, which gets its own section below.

### Adapters and soft prompts, the older parameter-efficient methods

Before LoRA there were two families. Bottleneck adapters, introduced by Neil Houlsby and colleagues in 2019, insert small extra layers inside each transformer block and train only those. They work, but every request must pass through the extra layers, which adds latency that you cannot merge away.

Prefix tuning and prompt tuning, from 2021, freeze the whole model and instead learn a few dozen fake token embeddings that are prepended to every input. Think of it as learning the perfect sticky note, written in the model's private vocabulary rather than in words. They are extremely small, but in practice they tend to be less reliable than LoRA on harder tasks, and they eat into the context window.

When to pick them: today, rarely. You will meet them in older papers and in the vocabulary of the parameter-efficient fine-tuning field, usually called PEFT, which is also the name of the Hugging Face library that implements most of these methods.

### LoRA

What it is: the low-rank overlay from the mechanism section, applied to some or all of the weight matrices.

The practical knobs are the rank, the scaling constant usually called alpha, which matrices get adapters, and the learning rate. The research has moved on these defaults. Early tutorials put adapters only on the attention query and value matrices. A 2025 study from Thinking Machines Lab, titled LoRA Without Regret, found that attention-only LoRA underperforms even when given the same number of trainable parameters, and that you should apply LoRA to all weight matrices, especially the MLP layers, which hold most of the parameters. The same study found the best LoRA learning rate is about ten times the best full fine-tuning learning rate, fairly stable across ranks. When those conditions held, and the dataset was small to medium, LoRA matched full fine-tuning.

There is a capacity limit, and it is the overlay running out of pens. When the dataset carries more new information than the adapter can hold, LoRA falls behind full fine-tuning. A 2024 paper with the blunt title LoRA Learns Less and Forgets Less tested this on code and math. For continued pretraining on about twenty billion tokens, and for large instruction datasets, standard LoRA trailed full fine-tuning substantially. They found full fine-tuning learns changes with ten to one hundred times higher rank than typical LoRA settings. The other half of the title is the good news: LoRA preserved the base model's skills outside the target domain much better.

When to pick it: the default for almost every product fine-tune, meaning narrow behavior, thousands to hundreds of thousands of examples, one GPU.

What it costs: some capacity, a little extra compute per step compared with doing nothing, and a hyperparameter search that is cheap but not free. Rank sixteen to sixty-four on all layers, with the learning rate set about ten times higher than you would for full fine-tuning, is a sensible first try.

### QLoRA

What it is: LoRA where the frozen base model is stored at four-bit precision, published by Tim Dettmers and colleagues in 2023.

The mechanism: the frozen weights are compressed to four bits each, a quarter of the sixteen-bit size, using a number format they designed called four-bit NormalFloat, which spaces its sixteen possible values to match the bell-curve shape that trained weights tend to have. When a layer runs, its weights are expanded back to sixteen bits on the fly for the multiplication, and the LoRA adapter itself stays at full sixteen-bit precision and trains normally. Two further tricks save memory: double quantization, which compresses the small scaling constants that the four-bit scheme needs, and paged optimizers, which move optimizer state out to CPU memory during spikes instead of crashing. The paper reported fine-tuning a sixty-five billion parameter model on a single forty-eight gigabyte GPU while matching sixteen-bit fine-tuning quality on their tests.

In the map picture, QLoRA keeps a cheaper, lower-resolution photocopy of the map under the overlay, while the overlay itself is drawn in full ink. Because the overlay learns against the photocopy, it can partly learn to correct the photocopy's blur as well as your task.

When to pick it: when the model you want does not fit in memory for ordinary LoRA, which is common for hobby and laptop work and for very large open models. The number formats themselves are covered in 04-inference/04_quantization.md.

What it costs: slower steps, because of the constant expanding and compressing, and an awkward choice at serving time. The adapter learned against four-bit weights, so merging it into the original sixteen-bit weights gives a slightly different model from the one you evaluated. Evaluate the exact configuration you will serve.

### DoRA and the other variants

Dozens of LoRA variants exist. The one worth knowing by name is DoRA, weight-decomposed low-rank adaptation, from 2024. It splits each weight matrix into a magnitude, how big each column is, and a direction, which way it points. It trains the magnitude directly and applies LoRA only to the direction. The motivation was an analysis showing that full fine-tuning and LoRA change magnitude and direction in different patterns, and DoRA moves closer to full fine-tuning's pattern. It often helps a little, it merges like LoRA, and it costs a bit more compute in training. Treat the rest of the zoo the same way: try them only after your data and your all-layer LoRA baseline are solid, because data quality moves the result far more than the variant.

### Serving many adapters at once

This is where LoRA stops being a training trick and becomes a platform feature, which is directly relevant to an agent-building platform. Because adapters are small and the base is shared, one GPU can hold one copy of the base model and many adapters, and serve requests for different customers in the same batch. The S-LoRA system from Berkeley, published in 2023, showed serving thousands of concurrent adapters on a single GPU by paging adapter weights in and out of GPU memory alongside the key value cache, and by using custom kernels that apply a different adapter to each request in the batch. Mainstream serving engines such as vLLM now support multiple LoRA adapters per base model.

In the map picture, this is one printed map on the table and a filing cabinet of overlays, with the clerk sliding the right overlay on for each customer who walks up.

What it costs: some throughput compared with one merged model, a cap on adapter rank and on how many adapters stay hot in GPU memory, and the operational work of versioning and routing adapters. It does not let you mix adapters trained on different base models.

### LoRA for reinforcement learning

The newest finding is that LoRA is especially good for reinforcement learning fine-tunes, where the model is rewarded for outcomes rather than shown target text. The LoRA Without Regret study found reinforcement learning matched full fine-tuning even at rank one. Their explanation is information-theoretic: a reinforcement learning episode gives back roughly one bit of information, a single pass or fail, compared with hundreds of tokens of target text in supervised learning, so there is simply far less to store. Even a rank one adapter on an eight billion parameter model has about three million parameters, plenty for that. How these reward-based methods work has its own doc at 02-training/03_reinforcement_learning_with_verifiable_rewards.md.

## Catastrophic forgetting

This deserves its own section because it is the main way fine-tuning bites you in production. Catastrophic forgetting is when training on a new task degrades skills the model had before. The mechanism is shared weights: the same matrices that encode general instruction-following also encode everything else, and the gradient for your task does not know or care what else those weights were doing. Push them hard toward ticket classification and some other behavior moves as a side effect.

The symptoms are specific. The fine-tuned model aces your task but stops following instructions it used to follow, loses its safety behavior, gets worse at reasoning, or answers everything in your task's format, including questions that have nothing to do with tickets.

The defenses, in order of cost. Use LoRA rather than full fine-tuning, since it forgets less. Train for fewer steps and at the lowest learning rate that works, because forgetting grows with how far the weights travel. Mix general instruction data into your training set, a technique called replay, so the gradient also keeps the old skills in place. Always evaluate on a general benchmark alongside your task benchmark, so you can see forgetting rather than discover it from users. A newer repair technique is to distill the original model's behavior back into the fine-tuned one on general prompts, which is covered in 02-training/05_distillation_and_small_models.md.

## What to do with this, and when to ignore it

The default order of attack is prompt first, then retrieval, then fine-tuning. Write the best prompt you can, with clear instructions and good examples, and measure it. If the failures are about missing or stale facts, add retrieval. Only if the failures are about consistent behavior, and you have a measurement showing prompting has plateaued, fine-tune. Prompting and context engineering have their own doc at 06-building/01_prompting_and_context_engineering.md.

Good reasons to fine-tune: a strict output format or tool-calling style that prompting gets wrong a few percent of the time at high volume; moving a narrow step from a big expensive model to a small cheap one; cutting a very long prompt full of examples down to nothing, which saves tokens on every call; a style or dialect that is hard to describe but easy to show.

Bad reasons: teaching facts that change; teaching facts at all, if they need to be cited; fixing a vague prompt; making a small model generally smarter. Fine-tuning sharpens a skill the base model nearly has. It does not create one from nothing.

When you do fine-tune, the defaults are: LoRA on all linear layers, rank sixteen to sixty-four, learning rate around ten times what full fine-tuning would use, a few epochs at most, a held-out test set of real examples that never appears in training, and a general-skills benchmark to catch forgetting. Spend your effort on the data: deduplicate it, make the format perfectly consistent, and include hard and edge cases, not just the easy middle.

When to ignore all this: if you use only closed frontier models through an API, much of the knob-turning here is hidden behind a provider's fine-tuning product, and the decision of whether to fine-tune matters far more than how. If your task changes every week, fine-tuning is a treadmill: you will spend your time retraining instead of shipping. And if the frontier model with a good prompt is already cheap enough and good enough, fine-tuning is engineering vanity. Measure the bill before optimizing it.

## Scenarios where this pays off

The agent stops calling tools correctly after a model upgrade. The symptom is a jump in schema-validation errors on your custom tool the day you move to a new base model. The mechanism is that your prompt was tuned to the old model's quirks, and if you had a LoRA adapter it was trained against the old base and cannot be reused. The fix is to re-run your prompt evals on the new base first, and if you fine-tune, keep the training data and pipeline versioned so retraining an adapter for a new base is a job you run, not a project you start.

The fine-tuned classifier is great on the test set and bad in production. The symptom is offline accuracy in the high nineties and live accuracy far lower. The mechanism is almost always data: the test set was split from the same synthetic or hand-curated pool as the training set, so it shares its quirks, while real traffic has typos, mixed languages and categories nobody wrote examples for. The fix is a test set drawn from real logged traffic, labelled by hand, and never touched during training.

The fine-tuned model got worse at everything else. The symptom is user complaints that the assistant now formats casual questions as tickets, or ignores system-prompt instructions it used to respect. The mechanism is catastrophic forgetting from too many steps or too high a learning rate on narrow data. The fix is fewer steps, LoRA if you used full fine-tuning, replay of general instruction data, and a general benchmark in your evaluation gate.

Per-customer customization blows up the GPU bill. The symptom is a separate deployment per customer, each mostly idle. The mechanism is that full fine-tunes produce full model copies, each needing its own GPU memory. The fix is a shared base with per-customer LoRA adapters served in one multi-adapter deployment, which turns many idle GPUs into one busy one.

The QLoRA model scores differently in production than in evaluation. The symptom is a small but real quality drop after deployment. The mechanism is that the adapter learned against four-bit base weights, but production merged it into sixteen-bit weights, or served it on a different quantization, so the adapter's corrections no longer line up with the blur it learned to fix. The fix is to evaluate the exact serving configuration, and to serve in the same precision you trained against if the difference matters.

## Questions to answer out loud

Why is fine-tuning a poor way to teach a model your product's facts?

Pause and answer.

Each fact appears in a few examples, the gradient spreads it thinly across weights shared with everything else, and the model mostly learns the surface pattern of answering in that domain. Recall is unreliable, the model cannot cite where the fact came from, and updating a fact means retraining. Retrieval puts the current fact in the context window at question time, where the model can read and quote it.

Why does a LoRA run start out behaving exactly like the base model?

Pause and answer.

One of the two adapter matrices, B, is initialized to zeros, so the product of B and A is zero and the adapter adds nothing to any layer's output. Training moves the adapter away from zero only as far as the loss demands.

Where does LoRA's memory saving actually come from?

Pause and answer.

From not storing gradients and optimizer state for the frozen weights. Full fine-tuning with Adam keeps roughly sixteen bytes per parameter for weights, gradients and two optimizer moments. LoRA keeps the frozen weights at storage precision and keeps optimizer state only for the tiny adapter. QLoRA cuts further by storing the frozen weights at four bits.

Why does LoRA work at very low rank for reinforcement learning but sometimes fall short for continued pretraining?

Pause and answer.

Capacity versus information. A reinforcement learning episode returns roughly one bit, a pass or fail, so even a rank one adapter can store everything the run teaches. Continued pretraining on billions of tokens carries far more new information, and the full update it needs has much higher rank than a small adapter can express.

How does serving many LoRA adapters on one GPU work, and what does it require?

Pause and answer.

One copy of the shared base model stays in GPU memory. Small adapter weights are paged in alongside it, and the serving kernel applies a different adapter to each request in a batch, so many customers share the base model's memory and compute. It requires that every adapter was trained against the same base model.

## The practice problem

Goal: see the parameter math and the forgetting trade-off with your own eyes, in under an hour.

Pick a small open instruction model of about half a billion to one and a half billion parameters, one that runs on your laptop. Make a narrow task: turning a free-text support complaint into a fixed JSON object with a category from a list of ten and a priority from three levels. Write or generate about three hundred training examples and fifty held-out test examples that you check by hand. Also pick twenty general questions with known short answers, unrelated to tickets.

Before running anything, write down four predictions. First, the exact number of trainable parameters for a rank eight LoRA on all linear layers, computed by hand from the model's published layer sizes. Second, the base model's score on the fifty test examples, counting a response as correct only if it parses and both fields match. Third, the LoRA model's score on the same fifty. Fourth, how many of the twenty general questions the LoRA model will still get right, compared with the base model.

Then train with the Hugging Face PEFT library, rank eight, all linear layers, two or three epochs, and measure all four numbers.

Pass, if all three hold: your hand-computed trainable parameter count is within five percent of what the library reports; the LoRA model gets at least forty-five of fifty test examples fully correct; and the LoRA model loses no more than two of the twenty general questions compared with the base. Fail if any one of these misses, and if the parameter count is the one that misses, find which matrices you forgot before doing anything else.

## The thirty-second version

Fine-tuning changes behavior well and teaches facts badly, so facts go to retrieval and consistent formats and styles go to fine-tuning. LoRA freezes the base model and learns the change as two thin matrices whose product has low rank, which cuts trainable parameters by orders of magnitude. One of those matrices starts at zero, so training begins from exactly the base model. QLoRA stores the frozen base at four bits and trains a full-precision adapter on top, which fits much larger models on one GPU. LoRA should go on all layers with a learning rate around ten times full fine-tuning's, and it falls short only when the data carries more information than the adapter's rank can hold. Fine-tuning on narrow data forgets other skills through shared weights, so always gate releases on a general benchmark as well as your task.

## Sources, for reading, not listening

- LoRA: Low-Rank Adaptation of Large Language Models, Hu and others, 2021: https://arxiv.org/abs/2106.09685
- QLoRA: Efficient Finetuning of Quantized LLMs, Dettmers and others, 2023: https://arxiv.org/abs/2305.14314
- LoRA Learns Less and Forgets Less, Biderman and others, 2024: https://arxiv.org/abs/2405.09673
- LoRA Without Regret, Thinking Machines Lab, 2025: https://thinkingmachines.ai/blog/lora/
- DoRA: Weight-Decomposed Low-Rank Adaptation, 2024: https://arxiv.org/abs/2402.09353
- S-LoRA: Serving Thousands of Concurrent LoRA Adapters, 2023: https://arxiv.org/abs/2311.03285
- On-Policy Distillation, Thinking Machines Lab, on repairing forgetting: https://www.thinkingmachines.ai/blog/on-policy-distillation/
