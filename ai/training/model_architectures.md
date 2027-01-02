# Model Architecture Landscape: MoE, Multimodal, SSMs and Reading Model Cards

*Enough architecture literacy to read a model card or paper and predict cost, latency and behavior from the spec. Not enough to design networks, and that's the point.*

## In plain words

Almost every chat model today is built on the same basic design: a decoder-only transformer, described in [the transformers doc](../foundations/transformers_attention.md). The differences that matter to you are a handful of variations on that design. Some models only use part of their brain for each word, which makes them fast but heavy. Some can also see images or hear audio. Some replace attention with a cheaper way of remembering the past. And some are deliberately small. Each variation changes what the model costs to run, how fast it is, and where it is weak, and you can read most of that straight off the model card.

## Why it matters: the problem

Your team wants to self-host an open-weight model on your Kubernetes cluster to cut API costs. Someone finds a model card that says "400 billion total, 17 billion active" and says "great, it's basically a 17 billion model, it'll fit on one GPU." It does not. It needs the memory of a 400 billion model, roughly ten times what they budgeted. A week later, the same team picks a vision model for invoice extraction, and it misreads small line-item text because the images are being downscaled before the model ever sees them.

Both mistakes come from reading the spec line without knowing what it implies. This doc is that translation layer, used whenever you pick a model to host, choose a cheap tier for a routing setup, or estimate the bill for image-heavy workloads.

## How it works

Take the model card from the scenario and walk it line by line, the way you would in a design review.

"Mixture-of-Experts, 400 billion total, 17 billion active." That means each token only runs through about 17 billion parameters, so per-token compute and decode speed are like a mid-size model. But all 400 billion parameters must sit in GPU memory, because any token might be routed to any expert. So speed tracks the small number and memory tracks the big one.

"GQA, 8 KV heads." Grouped-query attention, or GQA, means several query heads share one set of keys and values, so the KV cache per request is smaller. That leads to more concurrent requests per GPU.

"Context 1 million." That is the advertised window. The effective window is smaller, and you test it on your own task, as [context windows](../foundations/context_windows.md) explains.

"Vision-language." Images become tokens, so they cost money, and you need to check how the model handles resolution.

"License: community." Open-weight does not mean unrestricted. Read it.

## The mental model

Think of a model as **a hospital**. A dense model is a small clinic where every doctor sees every patient: everyone is involved every time, so capability and cost rise together. A Mixture-of-Experts model is a large hospital with many specialist departments and a triage desk. Each patient only visits one or two departments, so each visit is quick, but you still have to pay rent on the whole building. A multimodal model is a hospital with a radiology department that turns scans into written reports the doctors can read. A state-space model is a doctor who keeps one running summary note on each patient instead of their full file: compact and fast, but details get lost. A small model is a well-run urgent-care clinic that handles most of the volume and sends hard cases upstairs.

Mapping it back: departments are experts, the triage desk is the router, the rent on the building is GPU memory for total parameters, the radiology reports are image tokens, the summary note is the SSM's fixed-size state, and urgent care is the small-model tier in a cascade.

Where it breaks: hospital departments are designed by humans with clear specialties. MoE experts are learned, and their "specialties" are often not human-readable at all.

## The types, from simple to deep

### Dense versus Mixture-of-Experts

**Dense** is the simple baseline: every parameter participates in every token, so capability and cost scale together.

**Mixture-of-Experts, or MoE**, replaces each transformer block's MLP with N expert MLPs plus a **router**, a small learned network that sends each token to the top k experts, usually one or two. The headline consequence is that **total parameters are not the same as active parameters.** Models in the class of roughly 400 billion total and 17 to 37 billion active compute like a mid-size model while storing frontier-scale knowledge.

The trade you feel operationally: compute per token follows the active parameters, so decode is fast and cheap. But **memory follows the total parameters**, because all experts must be resident. So MoE is great for providers with big GPU fleets and awkward for self-hosting, where you pay the memory bill of the total size and get the speed of the active size.

There are quirks. Routing adds training instability, which needs load-balancing losses to keep experts evenly used. It adds slightly higher output variance, because routing is sensitive to tiny numeric differences, which is one reason temperature zero is not deterministic, covered in [sampling and decoding](../foundations/sampling_decoding.md). And serving needs expert parallelism, which is complex. Most frontier open-weight models are now MoE, and many closed frontier models reportedly are too. When a card says "A total, B activated", read it as speed of B and memory of A.

*Pause here: you have one GPU with 80 gigabytes. Which fits better, a dense 30 billion model or an MoE with 120 billion total and 12 billion active?*

The dense 30 billion. At 16-bit it needs about 60 gigabytes. The MoE needs memory for all 120 billion parameters, roughly 240 gigabytes at 16-bit, even though each token only uses 12 billion of them.

### Multimodal models

The **dominant pattern is often called late fusion.** A vision encoder, typically a Vision Transformer or ViT, turns an image into a set of token-like embeddings. Those are projected into the language model's embedding space, and the transformer then attends over text tokens and image tokens the same way. Images are "just more tokens". That is why image inputs consume large token counts, which is cost, and why fine detail such as small text or dense charts degrades when images are downscaled. **Resolution and tiling policy is a real quality knob.**

**Early fusion, or natively multimodal**, models are trained on interleaved modalities from scratch. This is increasingly the frontier norm, and it enables native image generation and tighter reasoning across modalities.

Audio and video follow the same recipe: encoders turn them into token streams. Video is many frames, which means a token explosion, hence aggressive frame sampling.

In practice, OCR-style extraction from clean documents is strong. Precise spatial reasoning, counting and reading tiny text remain weak spots. Evaluate on your own documents, as in [evals](../quality/evals.md).

Imagine it's 2 a.m. and your invoice pipeline is suddenly misreading amounts on one vendor's invoices. The new vendor sends dense, multi-page scans with tiny print, and your preprocessing shrinks each page to one image. The fix is tiling the page into crops, not a different prompt.

### State-space models and hybrids: the attention challengers

The motivation: attention's compute grows with the square of the length, and the KV cache grows linearly with it, as [inference internals](../inference/inference_internals.md) covers. **State-space models, or SSMs, such as the Mamba family**, process the sequence recurrently, carrying a fixed-size state forward. Memory does not grow with sequence length, compute grows only linearly, and there is no KV cache blowup. That has enormous appeal for long context and cheap inference.

**The catch:** a fixed-size state must compress the history. Precise long-range recall, like "quote line 3 of the doc", suffers compared with attention's exact lookup.

*Pause here: why can attention quote line 3 exactly, while an SSM struggles?*

Attention keeps every past token's key and value around and can look any of them up directly. An SSM only has its running summary, and whatever didn't make it into the summary is gone.

**Where it landed: hybrids.** These use mostly SSM or linear-attention layers with periodic full-attention layers, in the style of Jamba and its successors. They capture most of the efficiency while keeping recall. Expect the "cheap long-context" tier to be hybrid, while pure transformers hold the quality frontier.

There is a related efficiency lineage inside transformers themselves: grouped-query and multi-query attention, GQA and MQA, sliding-window attention, and attention sinks. Same war, incremental weapons.

### Small language models

**Small language models, or SLMs**, in the 1 to 8 billion parameter range, such as the Phi, Gemma and small Qwen families, punch far above their size thanks to data curation and distillation from frontier models, covered in [the training pipeline](training_pipeline.md). Their roles: the cheap tier in routing and cascades, as in [cost engineering](../inference/cost_engineering.md); on-device and edge inference, and an M-series Mac runs these locally; fine-tuning targets, as in [LoRA and PEFT](lora_peft.md); and specialist agent workers, as in [agent architectures](../building/agent_architectures.md). The pattern: **the frontier model designs the workflow, and small models run the volume.**

### Reading a model card: spec to consequence

Bringing it together, here is how each common spec line translates.

A dense 8 billion or 70 billion model needs memory of about two bytes per parameter at 16-bit, so roughly 16 gigabytes for 8 billion, or about half a byte to 0.6 bytes per parameter at 4-bit, and its speed follows its parameter count. An MoE with "A total, B active" has speed and cost like B and memory like A. GQA with eight KV heads means a smaller KV cache, so more concurrency, covered in the [inference docs](../inference/inference_internals.md). A context of 128 thousand or one million tokens is advertised, the effective number is smaller, and you test it, per [context windows](../foundations/context_windows.md). "Reasoning" or a thinking budget means a test-time compute model, covered in [reasoning and test-time compute](../emerging/reasoning_test_time_compute.md). Vision-language means image tokens cost money, so check resolution handling. And the license, whether Apache, community or custom, matters, because open-weight is not unrestricted.

Quick reference:

A dense model of 8 or 70 billion parameters needs about two bytes per parameter in 16 bit, or about half a byte in 4 bit, and speed follows the parameter count. For a mixture of experts listed as a total and an active count, speed and cost follow the active count while video memory follows the total. Grouped query attention with a small number of key value heads means a smaller cache and more concurrency. An advertised context of 128 thousand or a million is not the effective one, so test it, as the context windows doc explains. A reasoning or thinking budget means the test time compute model applies. For vision language models, image tokens are a cost, so check how resolution is handled. Finally, read the license, whether Apache, community or custom, because open weight does not mean unrestricted.

## Practice rep (55 min, pass/fail)

Fifty-five minutes, pass or fail. This one is spec reading turned into numbers. You need a browser for Hugging Face model pages, a little Python, and for the last part an API key for any vision-capable model. Write your predictions down before you check anything.

1. **Three model cards, 20 minutes.** Pick three open-weight models on Hugging Face: one dense model of around 8 billion parameters, one Mixture-of-Experts model, and one vision-language model. For each, write your predictions first: memory for the weights at 16-bit and at 4-bit, whether decode speed follows total or active parameters, the number of KV heads, the advertised context, and the license type. Then open each model's card and its `config.json` and check every line. Look for fields like `num_key_value_heads` and the expert counts.
2. **A memory calculator, 20 minutes.** Write a Python function that takes a `config.json`, a precision, a context length and a number of concurrent sequences. It should return weight memory using the bytes-per-parameter rule from this doc, plus KV-cache memory using the formula from [inference internals](../inference/inference_internals.md). Run it on your dense model and your MoE. Predict, for an 80 gigabyte GPU at 16-bit, which of the two fits and how many 8-thousand-token sequences the one that fits can hold at once.
3. **Resolution is a quality knob, 15 minutes.** Take one dense page with small printed numbers, such as a scanned invoice or a spec sheet. Send it to a vision model twice: once as a single downscaled image, and once tiled into four crops. Ask for the same ten small values both times. Predict which wins on accuracy and which costs more tokens, then read the token counts from the API's usage field.

**Pass:** a `model_cards_lab.md` file holds all three cards' predictions next to the verified values, with every wrong prediction explained in one sentence. The calculator's output for the MoE shows memory sized by total parameters, not active, and your fit verdict for the 80 gigabyte GPU matches it. The tiling run records accuracy out of ten and token counts for both versions.

**Fail:** the MoE's memory estimated from its active parameters, KV cache left out of the memory calculation, or any prediction written after checking.

## Self-check (5 questions, answers at bottom)

1. A card says "400 billion total, 17 billion active." What does each number tell you, and why is this model awkward to self-host?
2. You have one 80 gigabyte GPU. Which fits better, a dense 30 billion model or an MoE with 120 billion total and 12 billion active, and why?
3. Why do image inputs cost a lot of tokens, and why does a vision model misread small print on downscaled pages?
4. What do state-space models gain over attention, what do they give up, and where did the field land?
5. Name three roles for small language models, and the one-line pattern that sums them up.

---

<details><summary>Answers</summary>

1. Each token only runs through about 17 billion parameters, so compute and decode speed are like a mid-size model. But all 400 billion must sit in GPU memory, because any token might go to any expert. You pay the memory bill of the total size and get the speed of the active size, which suits big provider fleets and not a small cluster.
2. The dense 30 billion. At 16-bit it needs about 60 gigabytes. The MoE needs memory for all 120 billion parameters, roughly 240 gigabytes at 16-bit, even though each token uses only 12 billion of them.
3. In the dominant late-fusion pattern, a vision encoder turns the image into token-like embeddings that the language model attends over like text, so images are just more tokens, and they cost money. If the page is shrunk before encoding, fine detail is lost before the model sees it. Tiling the page into crops is the fix, not a different prompt.
4. They carry a fixed-size state forward, so memory doesn't grow with sequence length, compute grows only linearly, and there's no KV-cache blowup. The catch is that the fixed state must compress history, so precise long-range recall suffers. The field landed on hybrids: mostly state-space or linear-attention layers with periodic full-attention layers.
5. The cheap tier in routing and cascades, on-device and edge inference, fine-tuning targets, and specialist agent workers. The pattern: the frontier model designs the workflow, and small models run the volume.

</details>

## Related

- [Transformers & attention](../foundations/transformers_attention.md)
- [Inference internals](../inference/inference_internals.md)
- [The training pipeline](training_pipeline.md)
- [The emerging landscape](../emerging/emerging_landscape.md)
