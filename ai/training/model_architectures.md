# Model Architecture Landscape: MoE, Multimodal, SSMs & Reading Model Cards

*Enough architecture literacy to read a model card or paper and predict cost, latency and behavior from the spec. Not enough to design networks, and that's the point.*

## In plain words

Almost every chat model today is built on the same basic design: a decoder-only transformer, described in [the transformers doc](../foundations/transformers_attention.md). The differences that matter to you are a handful of variations on that design. Some models only use part of their brain for each word, which makes them fast but heavy. Some can also see images or hear audio. Some replace attention with a cheaper way of remembering the past. And some are deliberately small. Each variation changes what the model costs to run, how fast it is, and where it is weak, and you can read most of that straight off the model card.

## Why it matters: the problem

Your team wants to self-host an open-weight model on your Kubernetes cluster to cut API costs. Someone finds a model card that says "400B total, 17B active" and says "great, it's basically a 17B model, it'll fit on one GPU." It does not. It needs the memory of a 400B model, roughly ten times what they budgeted. A week later, the same team picks a vision model for invoice extraction, and it misreads small line-item text because the images are being downscaled before the model ever sees them.

Both mistakes come from reading the spec line without knowing what it implies. This doc is that translation layer, used whenever you pick a model to host, choose a cheap tier for a routing setup, or estimate the bill for image-heavy workloads.

## How it works

Take the model card from the scenario and walk it line by line, the way you would in a design review.

"Mixture-of-Experts, 400B total, 17B active." That means each token only runs through about 17 billion parameters, so per-token compute and decode speed are like a mid-size model. But all 400 billion parameters must sit in GPU memory, because any token might be routed to any expert. So speed tracks the small number and memory tracks the big one.

"GQA, 8 KV heads." Grouped-query attention, or GQA, means several query heads share one set of keys and values, so the KV cache per request is smaller. That leads to more concurrent requests per GPU.

"Context 1M." That is the advertised window. The effective window is smaller, and you test it on your own task, as [context windows](../foundations/context_windows.md) explains.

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

*Pause here: you have one GPU with 80 gigabytes. Which fits better, a dense 30B model or an MoE with 120B total and 12B active?*

The dense 30B. At 16-bit it needs about 60 gigabytes. The MoE needs memory for all 120 billion parameters, roughly 240 gigabytes at 16-bit, even though each token only uses 12 billion of them.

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

A dense 8B or 70B model needs memory of about two bytes per parameter at 16-bit, so roughly 16 gigabytes for 8B, or about half a byte to 0.6 bytes per parameter at 4-bit, and its speed follows its parameter count. An MoE with "A total, B active" has speed and cost like B and memory like A. GQA with eight KV heads means a smaller KV cache, so more concurrency, covered in the [inference docs](../inference/inference_internals.md). A context of 128 thousand or one million tokens is advertised, the effective number is smaller, and you test it, per [context windows](../foundations/context_windows.md). "Reasoning" or a thinking budget means a test-time compute model, covered in [reasoning and test-time compute](../emerging/reasoning_test_time_compute.md). Vision-language means image tokens cost money, so check resolution handling. And the license, whether Apache, community or custom, matters, because open-weight is not unrestricted.

Quick reference:

| Spec line | What it tells you |
|---|---|
| Dense 8B / 70B | memory ≈ 2 bytes × params (fp16) or ~0.5–0.6 bytes × params (4-bit); speed ∝ params |
| MoE "A total, B active" | speed/cost ≈ B, VRAM ≈ A |
| GQA, kv_heads=8 | smaller KV cache → more concurrency (`../inference/`) |
| Context 128k/1M | advertised; effective is less — test (`../foundations/context_windows.md`) |
| "Reasoning" / thinking budget | test-time compute model (`../emerging/reasoning_test_time_compute.md`) |
| Vision-language | image tokens = cost; check resolution handling |
| License (Apache/community/custom) | open-weight ≠ unrestricted — read it |

## Related

- [Transformers & attention](../foundations/transformers_attention.md)
- [Inference internals](../inference/inference_internals.md)
- [The training pipeline](training_pipeline.md)
- [The emerging landscape](../emerging/emerging_landscape.md)
