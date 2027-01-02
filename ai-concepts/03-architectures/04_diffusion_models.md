# Diffusion models

## The short version

A diffusion model makes something, usually an image or a video, by starting from pure random static and cleaning it up a little at a time until a picture appears. It learns how to do that cleaning by practising the opposite: take real pictures, bury them under random noise, and learn to guess what noise was added.

That is a very different way to generate than a language model's. A language model writes one token after another, left to right, and never goes back. A diffusion model works on the whole output at once, starting with a rough blur and refining every part of it together, from the overall layout down to the fine detail.

Why anyone bothers: this is the technique behind nearly every image and video generator of the last few years, and it is now being tried for text as well, because refining many tokens in parallel can be much faster than writing them one by one. If you ever serve, tune, price or integrate a generator, the number of cleaning steps and what each step costs decide your latency and your bill.

## The problem it solves, and where you meet it

Picture this. Your platform team adds an image generation tool that agents can call, for example to produce a header image for a generated report or a product mock-up for a sales deck. You self-host an open-weight text-to-image model behind a FastAPI endpoint on one data-centre GPU. A single image takes several seconds. When three agents call the tool at once, latency climbs past ten seconds, requests time out, and finance asks why one GPU is so busy for a feature so few people use.

The wrong instinct is to treat it like serving a language model. You reach for more batching, a faster card, or a quantized copy of the model. Each helps a little. None changes the shape of the problem.

The real cause is how many times the model runs per image. A diffusion model does not produce an image in one pass. It runs its full network once per denoising step, and the default settings for many open models use dozens of steps. On top of that, the standard way of making images follow the prompt closely, called classifier-free guidance, runs the network twice per step: once with your prompt and once without it. Fifty steps with guidance is on the order of one hundred full passes through a network with billions of parameters for a single image. Batching only spreads that cost; it does not remove it.

The fix is to attack the step count and the passes per step. Move to a model trained with flow matching, which follows straighter paths and tolerates fewer steps, or to a distilled few-step variant, which some papers report can match its many-step teacher in about four steps. Use guidance-distilled models that bake guidance into one pass. Generate at a lower resolution and upscale. Then measure time per step and steps per image separately, because they have different fixes.

Where you meet this: image and video generation services, image editing and inpainting features, product photography and marketing pipelines, image tools exposed to agents, text-to-speech systems that use diffusion-style decoders, and, increasingly, fast text generators that use diffusion instead of writing token by token.

The judgment this buys: telling apart a generator that is slow because each step is expensive from one that is slow because it takes many steps. On a latency graph, both are just slow. The first is fixed by the usual inference tools, such as quantization, a faster card, or a smaller resolution. The second is fixed only by a different sampler, a different training objective, or a distilled model.

## How it works

Start with the training side, because generation only makes sense once you know what the network learned.

Step one, define a way to destroy data. Take a real image, which is a grid of numbers. Add a small amount of random noise, drawn from the familiar bell-shaped distribution. Add a bit more. Keep going. After enough additions, nothing of the image is left; it is pure static that looks the same as any other static. This gradual destruction is the forward process. It has no learned parts. It is a fixed recipe, and its schedule says how much noise is present at every point along the way, from zero at the start to total at the end. The 2020 paper that made this approach practical, denoising diffusion probabilistic models by Jonathan Ho and colleagues, used one thousand such steps.

Step two, a shortcut that makes training cheap. Because each addition is just more bell-curve noise, you never have to walk through the steps one by one. Any noise level can be reached in a single jump: take the clean image, scale it down a little, and add scaled noise in one go. So a training example is built like this: pick a real image, pick a random noise level, draw random noise, and mix them at that level.

Step three, train a network to guess the noise. The network receives the noisy image and the noise level, and it predicts what noise was mixed in. The loss is simply how far its guess is from the noise you actually added. That is the whole training signal: a plain regression, the same kind of squared-error loss used throughout machine learning, which 01-foundations/02_how_neural_networks_learn.md explains. Because training covers every noise level, one network learns to clean images that are almost clean and images that are almost pure static.

Step four, generate by running the destruction backwards. To make a new image, start from pure random static. Ask the network what noise it sees. Subtract a portion of that predicted noise, which gives a slightly cleaner image at a slightly lower noise level. Repeat. Each repetition is one sampling step, and each step is one full pass through the network. After the last step, you have an image that did not exist before.

Step five, notice the coarse-to-fine order. At high noise levels, the only thing the network can recover is the big structure: where the sky is, where a figure stands, what the main colours are. Fine texture is indistinguishable from noise at that stage. At low noise levels, the structure is already fixed, and the network's work is fine detail: hair, text, edges. The consequence you observe: composition is decided in the first part of sampling, and the last steps polish. This is also why editing methods that start from a partly noised version of an existing image keep its layout and change its details.

Step six, steer with a prompt. An unconditioned model makes plausible images of anything. To make it follow text, the network also receives a representation of the prompt, typically from a text encoder such as the CLIP text encoder or a larger language-model encoder, and it learns to predict noise given both the noisy image and the prompt. In older designs the image network reads the prompt through cross-attention layers; in newer transformer designs, text and image tokens attend to each other directly.

Step seven, exaggerate the prompt's effect. Models trained only that way follow prompts loosely. The near-universal fix is classifier-free guidance, introduced by Ho and Tim Salimans. During training, the prompt is randomly dropped for some examples, so the same network learns both a prompted prediction and an unprompted one. At each sampling step, you run both, take the difference, which is roughly the direction the prompt pushes, and then step further in that direction than the prompted prediction alone would. The amount of extra push is the guidance scale. The original Stable Diffusion release used a default of seven point five. The consequence: strong prompt adherence and saturated, punchy images, at the price of two network passes per step and less variety between samples.

Step eight, shrink the canvas. Running all of this on full-resolution pixels is very expensive, because a five hundred and twelve pixel square image in colour has about three quarters of a million numbers, and every step processes all of them. Latent diffusion, from Robin Rombach and colleagues in work published in 2022 that became Stable Diffusion, first trains a separate autoencoder that compresses images into a much smaller grid, called the latent, and decodes latents back into images. Stable Diffusion's first version used a compression factor of eight on each side, so a five hundred and twelve pixel image became a sixty-four by sixty-four latent with four channels, about forty-eight times fewer numbers. All the denoising happens on the latent. One decoder pass at the end turns it into pixels. The consequence: cheap steps, and a quality ceiling set by the autoencoder, which is why small text and faces were historically weak spots.

## The picture to hold in your head

Think of a sculptor who works from a rough block of stone.

The sculptor is the network. Every commission starts from a fresh, randomly shaped block, which is the pure static. The sculptor looks at the block and asks one question: which parts of this stone are not the statue? Then they chip some of it away, which is subtracting the predicted noise. They look again, and chip again. Each look and cut is one sampling step.

Early passes are big, rough cuts that settle the pose and proportions, because at that point nothing finer is visible. Late passes are small, careful cuts: fingers, folds of cloth, the eyes. That is the coarse-to-fine order.

The sculptor learned the craft the opposite way round. Their teacher took finished statues, roughed them up to various degrees, and asked the apprentice to say exactly what had been added. After enough practice at every degree of roughness, the apprentice can look at any block and see what does not belong.

The written commission is the prompt. Classifier-free guidance is the sculptor asking, at each pass, what would I cut if I were following the commission, and what would I cut if I were just carving any statue, and then leaning harder in the direction of the difference. Latent diffusion is the sculptor working on a small clay model instead of full-size marble, with a skilled craftsman who scales the finished model up to marble in one go at the end. The craftsman's skill caps how fine the final detail can be.

What the picture gets right: many passes, each one a full look at the whole piece; big decisions first and details last; and the idea that the skill being learned is spotting what does not belong. Where it breaks: a real sculptor only removes material, while a diffusion sampler can also add fresh randomness at each step, and the network does not hold a plan of the finished statue; it only ever answers the one question of what noise it sees at this level. Text diffusion, near the end, stretches this picture further, and that section says where.

## The types, from simple to deep

### Pixel-space denoising with a U-Net: the original recipe

What it is. The first successful diffusion models denoised full-resolution pixels directly, with a convolutional network shaped like the letter U. It shrinks the image step by step to capture overall structure, then expands it back, with skip connections that carry fine detail across. This is the setup of the 2020 DDPM paper.

The mechanism is exactly the how-it-works steps without the latent: predict noise on the pixel grid, subtract, repeat, using a long chain of steps.

In the picture, this is the sculptor working directly in full-size marble, with no clay model, taking a very large number of small cuts.

When you would pick it: rarely, today. It is worth knowing because the vocabulary of noise schedules, noise prediction and steps comes from here. The cost was enormous sampling time, because both the canvas and the step count were large.

### Faster samplers: fewer, bigger cuts

What it is. The trained network does not dictate how many steps you take. A sampler is the rule for how far to move along the noise schedule at each step and how to combine the network's predictions. DDIM, from 2020, showed that the same trained network could be sampled deterministically in far fewer steps, often fifty instead of a thousand. Later samplers borrowed from the numerical methods used to solve differential equations and brought good results down to roughly twenty or thirty steps for many models.

The mechanism. Sampling can be described as following a smooth path from noise to data, and each network call tells you the local direction of that path. A naive sampler takes many tiny steps along it. A higher-order sampler uses one or two extra evaluations, or its memory of the last few, to estimate the curve and take much longer strides without drifting off it. Deterministic samplers also mean the same starting static and prompt always produce the same image, which matters for reproducibility.

In the picture, the sculptor learns to make fewer, bolder cuts by judging the curve of the form from the last few looks, rather than nibbling.

When you would pick it: always tune the sampler and step count before anything else. It costs nothing to try. The limit is that a curved path still needs a fair number of steps; below some count, images go soft or break up.

### Latent diffusion: work on the clay model

What it is. As described in step eight, latent diffusion moves denoising into the compressed space of a separately trained autoencoder. Stable Diffusion, released in 2022, made this approach the open-source default, with a U-Net of about eight hundred and sixty million parameters and a frozen CLIP text encoder reading the prompt through cross-attention.

The mechanism. Because the latent has tens of times fewer numbers than the image, each step is tens of times cheaper. The autoencoder is trained once, with losses that reward perceptual quality, and then frozen. Nearly every modern image and video model, whatever its denoiser, works in a latent space.

In the picture, this is the clay model and the craftsman.

When you would pick it: it is the default. The costs are the autoencoder's limits, because anything it cannot reconstruct, such as very small text, the denoiser cannot produce, and a fixed extra decode step at the end. Later models raised latent quality, for example by using more channels per latent position.

### Conditioning and control: telling the sculptor more than words

What it is. Beyond text prompts, diffusion models can be conditioned on images, depth maps, edge sketches, poses, masks and reference styles. Inpainting fills a masked region consistent with the rest. Image-to-image starts from a partly noised version of an input image instead of pure static. Add-on networks such as ControlNet inject spatial guides into a frozen model. LoRA adapters, which 02-training/04_fine_tuning_and_lora.md covers, are widely used to teach a diffusion model a style, product or character from a few dozen images.

The mechanism. All of these are extra inputs the denoiser sees at every step, or changes to where sampling starts. Starting from a partly noised input image works because of the coarse-to-fine order: the early, structural steps are skipped, so the input's layout survives and only the details are re-imagined. The strength setting is simply how much noise you add before starting.

In the picture, the sculptor gets a pose sketch pinned to the wall, or is handed an existing statue with one arm roughed off and asked to redo just the arm.

When you would pick it: whenever the output must match something specific, such as a brand layout or a product shape, which covers most business uses. The cost is extra compute per step for add-on networks and a real risk that several controls fight each other.

### Diffusion transformers: replacing the U-Net

What it is. A diffusion transformer, or DiT, introduced by William Peebles and Saining Xie in work first posted in 2022, replaces the U-Net with a plain transformer over latent patches. The latent is cut into small squares, each becomes a token, and the transformer denoises the token sequence. This is the same patching idea that vision encoders use, which 03-architectures/03_multimodal_models.md explains.

The mechanism. The noise level and prompt are fed in by modulating each block's normalization, or as extra tokens. Stability AI's Stable Diffusion three paper in 2024 introduced a multimodal variant in which text tokens and image tokens keep separate weights but attend to each other in one joint attention, so information flows both ways instead of the image only reading the text. Its authors argued this improved text comprehension and typography in the generated image. Because it is a transformer, everything learned about scaling and serving transformers applies, including FlashAttention-style kernels from 03-architectures/02_efficient_attention_and_hybrid_models.md.

In the picture, the sculptor stops working with a fixed set of tools shaped for one block size and switches to a general-purpose method that gets reliably better the more practice and the bigger the workshop.

When you would pick it: as a consumer, you are picking it whenever you choose a recent image or video model, since most are transformer-based. The cost is attention's growth with the square of token count, which bites hard for high resolutions and for video.

### Flow matching and rectified flow: a straight path from static to image

What it is. Flow matching, from Yaron Lipman and colleagues, and rectified flow, from Xingchao Liu and colleagues, both first posted in 2022, reframe training. Instead of learning to predict noise along a curved noise schedule, the network learns a velocity: the direction and speed to move from a noisy point toward the data. In rectified flow the training path is a straight line between a clean sample and pure noise.

The mechanism. Build a training example by picking a point part-way along the straight line between an image and some random noise. The target is simply the difference between the noise and the image, which is the constant velocity along that line. The network learns to predict that velocity at any point. Sampling then integrates that velocity field from noise back to data. Because the paths are straighter than those of classic diffusion, a sampler can take fewer, larger steps with less error. The Stable Diffusion three paper compared rectified flow with several classic diffusion formulations in a large study, reported it performed better for high-resolution text-to-image, and found it helped to focus training on middle noise levels rather than sampling them uniformly. Its largest model had about eight billion parameters. Black Forest Labs' FLUX models, first released in 2024, are also rectified-flow transformers.

In the picture, the apprentice used to be shown statues roughed up along a wandering path and had to retrace it. Now every training example is a point on a straight line between block and statue, and the apprentice learns to say which way is straight toward the statue from here. Straight routes need fewer cuts.

When you would pick it: it is now the common training objective for new image and video models, so again you mostly pick it by picking a recent model. For you, the consequence is that good results at low step counts, often in the twenties or below, are realistic. The cost is that straight training paths do not guarantee perfectly straight learned paths, so very low step counts still need distillation.

### Distillation to a few steps: the apprentice who cuts in one go

What it is. Step distillation trains a student model to match, in one to four steps, what a many-step teacher produces. Approaches include progressive distillation, which repeatedly halves the step count; consistency models, which learn to map any point on a path straight to its endpoint; and adversarial diffusion distillation, from Stability AI in 2023, which combines matching the teacher with a discriminator that judges realism. That paper reported that its student, in four steps, matched the quality of its many-step teacher, and that a single step beat earlier one-step methods. Guidance distillation separately trains a model to produce the guided result in one pass instead of two.

The mechanism. The teacher's full sampling run defines where a given starting static should end up. The student is trained to jump there directly, or in a handful of hops. The adversarial part matters because pure matching in very few steps tends to produce blurry averages; a realism critic pushes the student toward sharp, committed outputs.

In the picture, a master sculptor trains an apprentice to look at a raw block and make the four decisive cuts that get almost all the way there.

When you would pick it: for interactive or high-volume generation, and for the scenario at the top of this doc. The cost is some loss of diversity and fine quality, reduced responsiveness to unusual prompts, and fewer knobs: guidance scale and step count often stop meaning anything.

### Video diffusion: sculpting in space and time

What it is. Video models treat a clip as a block of latents across width, height and time, and denoise the whole block together. OpenAI's technical report on Sora, in February 2024, described compressing video into a latent space in both space and time, cutting it into spacetime patches that act as tokens, and denoising them with a diffusion transformer, training on clips at their native length, resolution and aspect ratio.

The mechanism. Denoising all frames at once is what keeps objects consistent from frame to frame: a patch at one moment attends to the same region a moment later. The cost explodes with duration and resolution, because the number of tokens multiplies across all three axes and attention over them grows with the square. The Sora report itself listed limitations such as physical interactions like glass shattering not being modelled accurately and objects appearing spontaneously in long samples.

In the picture, the sculptor now carves a flip-book: a whole stack of statues at once, each a moment later than the last, carved together so the figure moves smoothly.

When you would pick it: marketing video, product demos, synthetic training data. The cost is seconds to minutes of GPU time per clip, which makes most video generation an offline batch job rather than a request-response API call, and that changes how you design the surrounding workflow.

### Text diffusion: filling in a whole page at once

What it is. Diffusion for text replaces left-to-right writing with parallel refinement of a whole block of tokens. Because tokens are discrete, the noise is usually not bell-curve static but masking. The forward process replaces tokens with a special mask token at random, up to a fully masked sequence. The network learns to predict the original tokens at the masked positions, seeing the whole sequence in both directions, with no causal mask. Generation starts from an all-masked block, predicts every position, keeps the confident predictions, re-masks the rest, and repeats.

Examples. LLaDA, published in 2025, was an eight billion parameter masked diffusion model trained from scratch on about two point three trillion tokens, and its authors reported it competitive with a similar-sized autoregressive Llama three model on several benchmarks, better on some and worse on others. Inception Labs' Mercury Coder models, reported in 2025, were measured by the independent benchmarker Artificial Analysis at about one thousand one hundred tokens per second for the smaller model on an H one hundred. Google DeepMind's experimental Gemini Diffusion page reports about one thousand four hundred and seventy-nine tokens per second of sampling speed, and its published benchmarks show it trailing Gemini two point zero Flash-Lite on several reasoning and knowledge tests. In June 2026, Google released DiffusionGemma as experimental open weights: a mixture of experts model with about twenty-six billion total and about three point eight billion active parameters, generating blocks of two hundred and fifty-six tokens in parallel, with Google's own blog stating that quality is below standard Gemma four and that the speed advantage shrinks in high-throughput cloud serving.

Why parallel can be faster. Autoregressive decode is limited by memory bandwidth, not arithmetic: each new token requires reading all the model's weights from GPU memory to do very little maths, which 04-inference/01_prefill_decode_and_the_kv_cache.md and 04-inference/05_gpus_for_ai_engineers.md work through. A diffusion step reads the weights once and predicts hundreds of positions together, so the arithmetic done per byte read is far higher, much like prefill. If a block needs far fewer refinement steps than it has tokens, it finishes sooner. When a server already batches many users, autoregressive decode is already doing lots of arithmetic per weight read, so the advantage narrows, which matches what Google's blog says.

In the picture, this is where the sculptor breaks down, and it is better to say so. Masked text diffusion is closer to a crossword solver who pencils a guess into every square, inks in the answers they are sure of, erases the doubtful ones and tries again with more letters now fixed. The shared idea is refining the whole piece over several passes instead of finishing one part before starting the next.

When you would pick it: as of late 2026, for latency-critical, low-concurrency generation such as code completion in an editor or on-device use, if your evals show the quality is acceptable. The cost is a real quality gap on many tasks against the best autoregressive models, immature serving support, awkward handling of variable-length output, and weaker fit with the KV cache tricks that make autoregressive serving cheap. Treat it as a fast-moving research direction, not a default.

## What to do with this, and when to ignore it

The defaults. For image generation you buy through an API, the levers are resolution, count, and which model tier; pick the fastest tier that passes a small visual eval for your use, and cache outputs for repeated prompts. For self-hosted generation, choose a recent flow-matching transformer model, start with its recommended sampler and step count, then measure quality as you cut steps. If latency matters, go straight to a distilled or guidance-distilled variant. Always measure time per step and steps per image separately, and remember guidance can double the passes.

Design around the latency. Image generation at several seconds, and video at minutes, is not a synchronous tool call in an agent loop. Put it behind a job queue or a durable workflow, return a handle, and let the agent continue; 07-agents/09_durable_execution_for_agents.md covers that pattern.

The trade-off to hold: steps against quality, guidance strength against diversity and naturalness, and resolution against cost, with the autoencoder setting a ceiling that no sampler tuning can lift.

When to ignore this. If you only call a hosted image API occasionally, none of the internals affect you beyond price and latency per image. Text diffusion can be ignored for production choices for now unless you have a specific latency problem that autoregressive speed-ups, such as speculative decoding in 04-inference/03_speculative_decoding.md, cannot solve. And do not assume a generator can render exact text, logos or counts because it renders faces well; test those specifically.

## Scenarios where this pays off

Scenario one. Your self-hosted image tool takes about eight seconds per image on an idle GPU and users complain. Underneath, the pipeline runs fifty steps with classifier-free guidance, which is about a hundred denoiser passes, plus the text encoder and the final decode. Quantizing the denoiser shaves time per step but not the step count. The fix is a distilled or guidance-distilled variant at four to eight steps, or a flow-matching model at a lower step count, verified with a side-by-side visual eval on your real prompts.

Scenario two. Marketing complains that generated product images show the brand name misspelled. Underneath, fine text is at the limit of what the latent autoencoder can reconstruct and what the denoiser learned, and the text prompt only loosely constrains letter shapes. The fix is to generate the image without the text and overlay the real logo or wording in a normal image library afterwards, or to choose a model whose evals specifically cover typography.

Scenario three. An image-to-image feature meant to restyle a user's photo either barely changes it or produces an unrelated image. Underneath, the strength setting decides how much noise is added before sampling starts, which decides how many of the coarse structural steps are re-run. Low strength skips them and only touches texture; high strength re-runs them and discards the layout. The fix is to expose or tune strength deliberately, usually in the middle of its range, and to add a structural control such as an edge map if layout must survive.

Scenario four. A video generation feature quietly becomes your biggest GPU cost line. Underneath, tokens multiply across width, height and duration, and attention grows with the square of that count, so a clip twice as long at the same resolution costs more than twice as much. The fix is short clips at low resolution for drafts, upscaling only the approved ones, and running generation as a queued batch workload with per-request cost tracking in your observability stack.

Scenario five. A teammate proposes a diffusion language model to speed up your agent platform's responses. Underneath, its advantage comes from predicting many tokens per weight read, which is largest at low concurrency, while your serving is already heavily batched, and the model trails strong autoregressive models on reasoning benchmarks. The fix is to benchmark it at your real concurrency and on your own agent evals against speculative decoding on your current model, and to adopt it only for the routes where it wins on both.

## Questions to answer out loud

What exactly does a diffusion network learn to predict during training, and how is a training example built?

Pause and answer.

It learns to predict the noise that was mixed into a clean sample at a given noise level, or in flow matching, the velocity between noise and data. A training example takes a real image, picks a random noise level, draws random noise, and mixes them in one jump at that level; the loss is the squared difference between predicted and actual noise.

Why does classifier-free guidance double the cost of each step, and what does it buy?

Pause and answer.

Because at every step the network runs once with the prompt and once without it, then the sampler moves further along the difference between the two predictions. That exaggerates the prompt's influence, giving much stronger prompt adherence, at the price of two passes per step and less variety.

Why is latent diffusion so much cheaper than pixel diffusion, and what does it cost in quality?

Pause and answer.

Because the denoiser runs on a compressed latent with tens of times fewer numbers, for example sixty-four by sixty-four by four instead of five hundred and twelve by five hundred and twelve by three, so every step is far cheaper and only one decoder pass touches pixels. The cost is that anything the autoencoder cannot reconstruct, such as very small text, cannot appear in the output.

Why do rectified flow models tolerate fewer sampling steps than classic diffusion models?

Pause and answer.

Because they are trained along straight lines between noise and data and learn a velocity along those lines. A sampler following a nearly straight path can take large steps with little error, while a curved path forces small steps to avoid drifting off it.

Why can a text diffusion model generate faster than an autoregressive model of similar size, and when does that advantage shrink?

Pause and answer.

Autoregressive decode reads all weights from memory for each single token, so it is bandwidth-bound with the arithmetic units mostly idle. A diffusion step reads the weights once and predicts a whole block of positions, doing far more arithmetic per byte, so if the block needs many fewer steps than it has tokens, it finishes sooner. The advantage shrinks under heavy batching, because batched autoregressive decode already shares each weight read across many users.

## The practice problem

Goal: verify that you can predict how a diffusion pipeline's latency splits between step count, guidance and fixed costs, and then confirm it.

Use the Hugging Face Diffusers library with a small, openly available text-to-image model that runs on your laptop, on Apple silicon or a consumer GPU; a small Stable Diffusion variant at its native resolution is fine. Fix the prompt, the seed and the resolution. First run one warm-up image and discard its timing.

Before anything else, write down three predictions. One: the time per denoising step with guidance on, which you will estimate from a twenty-step run. Two: the total time for a forty-step run, predicted from your per-step estimate plus a fixed overhead for the text encoder and the final decode. Three: how much faster each step becomes with guidance turned off, by setting the guidance scale to one, which makes the pipeline skip the unconditioned pass.

Then measure. Time a twenty-step run, a forty-step run, and a twenty-step run with guidance off, each with a fresh generator seeded the same way. Derive per-step time and fixed overhead from the twenty and forty step runs.

Pass: your forty-step prediction is within fifteen percent of the measured time, and your prediction of the speed-up from turning guidance off is within fifteen percent of the measurement. Fail: either prediction misses by more than fifteen percent, any prediction was written after a run, or you cannot name the specific mechanism behind a miss, such as the two guidance passes being batched into one call, memory swapping at that resolution, or the decoder dominating the fixed cost.

## The thirty-second version

Diffusion training adds bell-curve noise to real data at a random level in one jump and trains a network to predict that noise, which is a plain regression. Generation starts from pure static and repeatedly subtracts predicted noise, one full network pass per step, settling composition first and detail last. Classifier-free guidance runs the network with and without the prompt at every step and steps further along the difference, doubling the passes for much stronger prompt adherence. Latent diffusion does all of this on a small compressed latent from a separately trained autoencoder, which makes steps cheap but caps fine detail. Flow matching trains along straight lines between noise and data, so samplers can take fewer, bigger steps, and distillation trains a student to jump to the teacher's result in one to four steps. Text diffusion masks and unmasks a whole block of tokens in parallel, which does far more arithmetic per weight read than autoregressive decode, so it is fastest at low concurrency and its advantage narrows under heavy batching.

## Sources, for reading, not listening

- https://arxiv.org/abs/2112.10752
- https://github.com/vdmdev/stable-diffusion
- https://arxiv.org/html/2403.03206v1
- https://arxiv.org/abs/2311.17042
- https://openai.com/index/video-generation-models-as-world-simulators/
- https://arxiv.org/html/2502.09992v3
- https://arxiv.org/abs/2506.17298
- https://deepmind.google/models/gemini-diffusion/
- https://blog.google/innovation-and-ai/technology/developers-tools/diffusion-gemma-faster-text-generation/
