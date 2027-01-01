# AWQ & GPTQ: Shrinking Models After Training, and How QAT and QAD Differ

*Two different stages of a model's life: compress a finished model, or train it to be small.*

## In plain words

A large language model is mostly a giant pile of numbers, and each number is normally stored with 16 bits of precision. Quantization means storing those numbers with fewer bits, often just 4, so the model takes about a quarter of the memory and runs on much smaller hardware. The catch is that rounding every number loses a little accuracy. There are two families of ways to do it. **AWQ and GPTQ take a finished model and compress it afterwards**, which is fast, cheap and easy. **QAT and QAD train, or retrain, the model so it expects to be compressed**, which is slow and expensive but gives the best quality.

## Why it matters: the problem

You want to run a 70B open-weight model on your own GPUs for an internal agent, because sending every request to an API is getting expensive. At 16-bit, 70 billion parameters at two bytes each is about 140 gigabytes of weights alone, before the KV cache. That means at least two 80 gigabyte GPUs just to load it. At 4-bit, it is about 35 gigabytes and fits on one card with room left for requests.

So quantization is often the difference between "we can self-host this" and "we can't". In practice, most people downloading a model to run locally, or serving one with vLLM or a similar engine, pick an AWQ or GPTQ version from a model hub. QAT and QAD show up mostly in releases from the labs themselves, for example "QAT" checkpoints built for phones and small devices.

## How it works

Follow the common case: you have a finished 16-bit model and want a 4-bit version.

**Post-training quantization**, or PTQ, is the family AWQ and GPTQ belong to. You take the trained model, which might be Llama 3 or Qwen, and run a small calibration dataset through it, often just a few hundred example texts. The method watches how the numbers behave on real inputs, decides how to round each group of weights to 4 bits while losing as little as possible, and writes out a smaller model. Nothing is trained in the usual sense. This takes minutes for a small model and up to a few hours on a single GPU for a very large one.

**Quantization-aware training**, or QAT, works differently. During a training or fine-tuning phase, the model's forward pass simulates the 4-bit rounding, so the model sees its own low-precision errors and its weights adjust to work well despite them. When you finally quantize for real, the model is already used to it.

*Pause here: if PTQ is so cheap, why would anyone bother with QAT?*

Because rounding a finished model is damage the model never got to adapt to. At 4 bits PTQ is usually fine, but at very low bit widths, or on tiny models where every bit of quality counts, letting the model learn around the rounding makes a real difference.

## The mental model

Think of it as **compressing a video**.

Post-training quantization is like compressing a video file after you have filmed it. The footage is done, and you are just choosing how to throw away detail with the least visible damage. AWQ is a smart codec that notices which parts of the frame viewers actually look at, like faces, and protects those while compressing the background harder. GPTQ is a meticulous codec that compresses one piece at a time and then nudges the not-yet-compressed pieces to cancel out the error it just introduced.

Quantization-aware training is like an actor rehearsing specifically for a low-budget production. They know the camera is grainy and the sound is cheap, so they learn to perform well despite those limits. QAD is the same rehearsal with a famous actor in the room, who performs every scene first while the understudy tries to match them as closely as possible.

Mapping it back: the finished footage is the trained 16-bit model, the compressed file is the 4-bit model, faces are the salient weights, the scene-by-scene correction is GPTQ's error compensation, the rehearsal is training with simulated quantization, and the famous actor is the full-precision teacher model.

Where it breaks: video compression throws away detail you can see. Quantization throws away precision in numbers, and the "damage" shows up as small, sometimes surprising drops on particular tasks, which is why you still evaluate.

## The types, from simple to deep

### AWQ: Activation-aware Weight Quantization

Reach for AWQ when you want a good 4-bit model quickly, especially for serving on GPUs.

The insight is that not all weights matter equally. AWQ runs the calibration data through the model and looks at the activations, the values flowing into each layer. Weight channels that see large activations matter much more to the output. Roughly 1 percent of weights turn out to be salient.

A common simplified telling is that AWQ "leaves those 1 percent untouched". The real method is more hardware-friendly than that. **Instead of keeping some weights at high precision, AWQ scales up the salient channels before quantizing**, and compensates for the scale elsewhere, so that the rounding error on those important weights becomes relatively smaller. Every weight still ends up in 4 bits, which keeps the kernels simple and fast.

### GPTQ: accurate post-training quantization for generative pre-trained transformers

Reach for GPTQ when you want careful, mathematically grounded 4-bit compression. It is one of the most widely available quantized formats.

GPTQ quantizes a layer's weights one column at a time. After rounding each column, it updates the remaining unquantized weights to compensate for the error just introduced, so the layer's overall output on the calibration data stays as close as possible to the original. To decide how to compensate, it uses second-order information, an approximation of the Hessian matrix, which describes how sensitive the layer's output is to changes in each weight. That is the "math-heavy" part. It builds on earlier work called Optimal Brain Quantization.

*Pause here: AWQ and GPTQ both use a calibration set. What happens if your calibration text looks nothing like your real traffic?*

The method protects the weights that matter for the calibration text, not for your workload. Quantize with generic English and serve Hindi support chats, and you may see quality drop more than the headline numbers suggest. Calibrate on text that resembles what you will serve.

### QAT: Quantization-Aware Training

QAT is done during a training or fine-tuning phase. In every forward pass, weights are rounded to the low-precision grid and then used as if they were real values, which is called fake quantization. Rounding has no useful gradient, so training uses a trick called the straight-through estimator, which treats rounding as if it passed the gradient straight through. The rounding is not random. It is the same deterministic rounding the final model will use, so the model learns to adjust its internal logic to survive it. By the time you quantize for real, it is already an expert at working with low-precision numbers.

QAT is usually applied to an already-pretrained model as an extra training phase, not done from scratch. That phase is much shorter than pretraining, but it is real training, with many GPU-hours and a meaningful dataset.

### QAD: Quantization-Aware Distillation

QAD is the "pro mode" of QAT. There are two models: a full-precision teacher in 16-bit, and a student that uses quantized weights, for example 4-bit integers. The student is trained to match the teacher's output distribution token by token, rather than only matching the training labels. Every time the student's predictions drift from the teacher's, the loss pulls it back. Matching the teacher's full distribution gives a richer signal than labels alone, which is why it tends to recover the most quality.

Imagine it's 2 a.m. and your newly deployed 4-bit model is fine on chat but has started getting multi-step arithmetic wrong in your finance agent. That is a classic quantization casualty: aggregate benchmarks barely moved, but one capability lost more. Your options, in order of cost: try the other PTQ method or a better-matched calibration set, move to 8-bit for that workload, or use a QAT release of the model if the creator publishes one.

### Side by side

Putting the two families next to each other. PTQ methods like AWQ and GPTQ happen after the model is fully trained, while QAT and QAD happen during a training or fine-tuning phase. PTQ is cheap, from minutes to a few hours on one GPU. QAT and QAD are expensive, requiring a real training run of hours to days on many GPUs. PTQ needs little data, just a small calibration set, while QAT and QAD need a substantial training dataset, though not the full pretraining corpus. On accuracy, good 4-bit PTQ typically keeps something like 98 to 99 percent of the original quality on common benchmarks, depending on the model and task. QAT and QAD come closest to the original, often near-lossless. And PTQ is mostly done by users, the people deploying models, while QAT and QAD are mostly done by model creators such as Meta, Google and other labs.

Quick reference:

| Feature | **AWQ / GPTQ** (PTQ) | **QAT / QAD** |
| :--- | :--- | :--- |
| **When it happens** | **After** the model is fully trained. | **During** a training/fine-tuning phase. |
| **Cost to do it** | **Cheap.** Minutes to a few hours on 1 GPU, depending on model size. | **Expensive.** A real training run (hours/days on many GPUs). |
| **Data needed** | Little: a small "calibration" set. | **Substantial** training data, though usually far less than pretraining. |
| **Accuracy** | Good (roughly 98–99% of original at 4-bit, task-dependent). | **Best** (near-lossless in many cases). |
| **Who does it?** | **Users** (you, me, and people deploying models). | **Creators** (Meta, Google and other labs). |

## Opinions worth having

**Use AWQ or GPTQ if you just want to download and run a model** on your own machine or your own GPUs. Pick whichever format your serving engine supports best, and evaluate on your own task.

**Use QAT or QAD only if you are training or fine-tuning your own model** and need it to be extremely small and efficient for a specific device, like a phone or a hearing aid. Otherwise, take advantage of QAT checkpoints when model creators publish them.

## Related

- [LoRA and PEFT](training/lora_peft.md), where QLoRA uses 4-bit quantization on the training side.
- [Inference internals](inference/inference_internals.md)
- [Cost engineering](inference/cost_engineering.md)
