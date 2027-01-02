# AWQ and GPTQ: Shrinking Models After Training, and How QAT and QAD Differ

*Two different stages of a model's life: compress a finished model, or train it to be small.*

## In plain words

A large language model is mostly a giant pile of numbers, and each number is normally stored with 16 bits of precision. Quantization means storing those numbers with fewer bits, often just 4, so the model takes about a quarter of the memory and runs on much smaller hardware. The catch is that rounding every number loses a little accuracy. There are two families of ways to do it. **AWQ and GPTQ take a finished model and compress it afterwards**, which is fast, cheap and easy. **QAT and QAD train, or retrain, the model so it expects to be compressed**, which is slow and expensive but gives the best quality.

## Why it matters: the problem

You want to run a 70 billion open-weight model on your own GPUs for an internal agent, because sending every request to an API is getting expensive. At 16-bit, 70 billion parameters at two bytes each is about 140 gigabytes of weights alone, before the KV cache. That means at least two 80 gigabyte GPUs just to load it. At 4-bit, it is about 35 gigabytes and fits on one card with room left for requests.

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

The two families differ in six ways. AWQ and GPTQ, which are post-training quantization, happen after the model is fully trained, while QAT and QAD happen during a training or fine-tuning phase. The first is cheap, minutes to a few hours on one GPU depending on model size, and the second is a real training run of hours or days on many GPUs. The first needs only a small calibration set, and the second needs substantial training data, though usually far less than pretraining. Accuracy is good for the first, roughly 98 to 99 percent of the original at 4 bits depending on the task, and best for the second, near lossless in many cases. The first is done by users, meaning people who deploy models, and the second by model creators such as Meta, Google and other labs.

## Opinions worth having

**Use AWQ or GPTQ if you just want to download and run a model** on your own machine or your own GPUs. Pick whichever format your serving engine supports best, and evaluate on your own task.

**Use QAT or QAD only if you are training or fine-tuning your own model** and need it to be extremely small and efficient for a specific device, like a phone or a hearing aid. Otherwise, take advantage of QAT checkpoints when model creators publish them.

## Practice rep (45 min, pass/fail)

Forty-five minutes, pass or fail. You need only Python and NumPy on your laptop, no GPU. You will build a toy version of the core AWQ idea and watch it work, then watch it break when the calibration data is wrong. Write every prediction in a file called `quant_lab.md` before you run anything.

1. **Memory math, 10 minutes.** Without a calculator first, write down the weights-only memory for a 7 billion and a 70 billion model at 16, 8 and 4 bits. Then check your numbers against the doc's 140 gigabytes and 35 gigabytes for 70 billion. Finally, open a model hub page for a 4-bit AWQ or GPTQ version of a 7 billion model and note its file size. If it is bigger than your estimate, write one sentence on where you think the extra comes from.
2. **Round-to-nearest versus activation-aware, 20 minutes.** Make a random weight matrix of 1024 rows by 4096 columns, and a batch of 256 activation rows where about 1 percent of the input channels are multiplied by 20, so they play the salient channels. Quantize the weights to 4 bits with plain round-to-nearest, in groups of 128 with one scale per group, and measure the relative error of the layer's output, the activations times the weights. Then do the AWQ trick: multiply the salient weight columns by a scale `s` before quantizing, and divide by `s` afterwards. Sweep `s` over 1, 1.5, 2, 4 and 8. Predict the shape of the curve first: does error keep falling as `s` grows, or is there a sweet spot?
3. **Wrong calibration, 15 minutes.** Keep the scales you picked using the first activation batch, but now test on a second batch whose large channels are a different random 1 percent. This is the "calibrated on generic English, served Hindi support chats" situation from the doc. Predict whether the gain survives, then measure.

**Pass:** all predictions written before running. The best `s` in part 2 gives clearly lower output error than `s` equal to 1, and you can say in one sentence why a very large `s` makes things worse again. In part 3 the gain shrinks or turns into a loss, and you explain it in one sentence that uses the words "salient channels" and "calibration set".

**Fail:** any prediction skipped, a part 2 result where scaling never helps and you can't explain why, or an explanation that says "AWQ keeps the important weights at higher precision", which is the simplified telling the doc warns about.

## Self-check (5 questions, answers at bottom)

1. Why does a 70 billion model need at least two 80 gigabyte GPUs at 16 bits but fit on one card at 4 bits?
2. AWQ finds roughly 1 percent of salient weights. What does it actually do with them, and why not simply keep them at high precision?
3. How does GPTQ keep a layer's output close to the original, and what is the Hessian approximation for?
4. In quantization-aware training, what is fake quantization, and why is the straight-through estimator needed?
5. Your new 4-bit model chats fine but fails multi-step arithmetic in a finance agent. What are your options, from cheapest to most expensive?

---

<details><summary>Answers</summary>

1. At 16 bits each parameter takes two bytes, so 70 billion parameters is about 140 gigabytes of weights before the KV cache, more than one 80 gigabyte card. At 4 bits it is about 35 gigabytes, which fits on one card with room left for requests.
2. It scales up the salient channels before quantizing and compensates for the scale elsewhere, so the rounding error on those weights becomes relatively smaller. Every weight still ends up in 4 bits, which keeps the kernels simple and fast. Mixed precision would make the hardware path messier.
3. It quantizes one column at a time, and after each column it updates the remaining unquantized weights to cancel the error it just introduced, measured on the calibration data. The Hessian approximation says how sensitive the layer's output is to each weight, so it knows how to spread the correction.
4. Fake quantization means rounding the weights to the low-precision grid in the forward pass and then using them as if they were real values, so the model sees its own rounding errors. Rounding has no useful gradient, so the straight-through estimator pretends rounding passes the gradient straight through, which lets training adjust the weights anyway.
5. First try the other post-training method or a calibration set that matches your real traffic. Next, move that workload to 8 bits. Finally, use a QAT release of the model if the creator publishes one. Either way, evaluate on that task, because aggregate benchmarks barely move when one capability gets hurt.

</details>

## Related

- [LoRA and PEFT](training/lora_peft.md), where QLoRA uses 4-bit quantization on the training side.
- [Inference internals](inference/inference_internals.md)
- [Cost engineering](inference/cost_engineering.md)
