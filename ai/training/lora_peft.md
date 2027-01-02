# LoRA and PEFT: Parameter-Efficient Fine-Tuning

*Companion to [the fine-tuning guide](../llm-fine-tuning.md). That one is the pipeline; this one is the mechanism and the decisions.*

## In plain words

Fine-tuning means training a working model a bit more on your own examples so it behaves the way you need. The old way changed every weight, which for a big model needs a room full of GPUs. Parameter-Efficient Fine-Tuning, or PEFT, freezes the original model and trains only a tiny add-on beside it. The most popular add-on, LoRA, won so decisively that "fine-tuning" now usually means LoRA.

## Why it matters: the problem

Your agent platform has five enterprise customers who each want their house style and ticket format. Full fine-tuning a 70 billion model updates all seventy billion weights, and the optimizer keeps extra state for each, adding up to hundreds of gigabytes and a GPU cluster per run. Then you serve five separate 70 billion copies.

With LoRA, each customer's customization is a small file, tens to a few hundred megabytes, and one shared base model serves them all. That is the difference between a project that never gets budget and one that ships. It is used for style and format adaptation, distilling expensive prompted workflows into cheap models, and per-tenant customization.

## How it works

Normal fine-tuning learns an update, delta W, for each big d-by-d weight matrix: millions of numbers each. LoRA bets the needed change is simple, so it constrains the update to be **low-rank**, the product of two skinny matrices.

```
W_effective = W_frozen + (α/r) · B·A        A: r×d,  B: d×r,   r ≪ d  (r = 4–64)

forward pass: h = W_frozen·x + B·(A·x)      — a cheap parallel branch
```

In words: the effective weight is the frozen original plus a scaled product of B and A. A squeezes the input from d dimensions down to r, and B expands it back. The rank r is tiny, usually four to sixty-four. In the forward pass the input goes through the frozen weight and through the cheap side branch, and the results add. Alpha over r scales the adapter's voice.

In a training run you freeze the base, attach A and B to chosen layers, and B starts at zero, so step one behaves exactly like the original. Only A and B get updated.

- Trainable parameters drop roughly a hundred to a thousand times. A 70 billion LoRA is tens to a few hundred megabytes, depending on rank and target layers, not hundreds of gigabytes.
- **Why it works:** task adaptation empirically lives in a low-dimensional subspace. You are steering a capable model, not teaching it from scratch, the same lesson as supervised fine-tuning in [the training pipeline](training_pipeline.md).
- **Zero inference overhead if you merge:** W prime equals W plus B times A folds the adapter into the base weights.

## The mental model

Think of the base model as **a highly trained chef**, and an adapter as **a laminated recipe card clipped to their station**: "for this restaurant, plate it like this, less salt." You don't send the chef back to culinary school, which is full fine-tuning. Cards are cheap, and you swap them per order.

The chef's training is the frozen weights, the card is A and B, the small writing space is the low rank, swapping cards is multi-adapter serving, and making the card a permanent habit is merging. Where it breaks: a card can't teach a cuisine the chef never learned. LoRA steers behavior well and adds knowledge poorly, which drives the decision section below.

## The types, from simple to deep

### Plain LoRA, and the knobs that matter

- **Rank r:** eight to sixteen by default, thirty-two to sixty-four for harder or style-heavy tasks. Diminishing returns beyond; more data beats more rank.
- **Alpha:** convention is two times r, effectively a learning-rate multiplier on the adapter.
- **Target modules:** the minimum is the attention query and value projections. Common best practice is **all linear layers**, query, key, value, output and MLP, a bigger quality gain than raising r.
- **Learning rate:** about one times ten to the minus four, roughly ten times full fine-tuning norms. LoRA is forgiving here.
- **Data far outweighs hyperparameters.** Five hundred to five thousand high-quality, consistent examples beat fifty thousand scraped ones. Format consistency in training data becomes behavior consistency at inference.

*Pause here: your LoRA isn't good enough. Raise rank from 16 to 64 first?*

Probably not. Check you are targeting all linear layers, then fix data quality. Rank is usually the last lever.

### QLoRA: the consumer-hardware unlock

For when the base model doesn't fit. The base is quantized to 4-bit in the NF4 format and frozen, LoRA adapters train in bf16, a 16-bit format, on top, and gradients flow through the quantized weights into the adapters. The paper also used double quantization and paged optimizers to save memory.

Result: a 65 to 70 billion class model on a single 48 gigabyte GPU, which is how the paper did 65 billion, though 70 billion is tight. A 7 to 13 billion model fits a gaming card or an M-series Mac, where Metal Performance Shaders, or MPS, support exists and MLX is the smoother Apple path. Quality roughly matches 16-bit LoRA for most tasks. QLoRA plus [AWQ and GPTQ](../AWQ%20&%20GPTQ.md), inference-side quantization, are the two halves of "big models on small hardware".

### Multi-adapter serving: the ops win

- **Per-tenant or per-task adapters:** one base in GPU memory plus N tiny adapters, hot-swapped or batched together. vLLM supports multi-LoRA serving. Massively cheaper than N fine-tuned copies.
- **A/B testing fine-tunes** becomes swapping megabyte-sized files.
- **Merge into the base** for zero-overhead single-task deployment.

### Other PEFT flavors

Name-checks for papers: prefix and prompt tuning learn soft tokens prepended to the input, mostly superseded. IA³ learns small scaling vectors. DoRA refines LoRA by splitting updates into magnitude and direction, for modest gains. LoRA and QLoRA are the default.

## Opinions worth having: when, and when not, to fine-tune

**Reach for LoRA when** a stable, high-volume, well-defined task needs consistent style, format or domain behavior and prompting plus few-shot has plateaued on your evals; when unit cost matters, for example distilling a prompted frontier model into a small one, per [cost engineering](../inference/cost_engineering.md); or when latency or self-hosting constraints are strict.

**Don't fine-tune for knowledge injection.** RAG wins: updatable, citable, no retraining. See [hallucination and grounding](../quality/hallucination_grounding.md) and the [RAG guide](../rag-guide.md). Also not for fast-changing behavior, since prompts deploy in minutes and retrains take days, and not before you have an eval set and a few hundred good examples, since you can't measure the win.

*Pause here: the model must "know" this quarter's pricing. LoRA or RAG?*

RAG. Pricing changes and must be cited. A LoRA bakes in a snapshot that goes stale.

Failure modes: overfitting to training phrasing, silently training on garbage labels, and **catastrophic forgetting**. Imagine it's 2 a.m. after a fine-tune deploy and tickets say the model can no longer write simple SQL, which the base did fine. Mitigate by mixing general data into training, keeping r modest, and evaluating broadly.

## Practice rep (55 min, pass/fail)

Fifty-five minutes, pass or fail. You build LoRA from scratch in PyTorch on a toy problem, then check the real thing with the `peft` library on a small model. Everything runs on a laptop CPU or an M-series Mac. Write your predictions down first.

**The parameter arithmetic, 10 minutes.** For one square weight matrix with d equal to 4,096, work out on paper how many numbers a full update has, and how many a LoRA update has at rank 8 and at rank 64. Predict the ratio for each. Then confirm the counts with three lines of Python.

**LoRA by hand, 25 minutes.** Write a small module that wraps a frozen `nn.Linear` with two trainable matrices, A with a small random start and B starting at zero, scaled by alpha over r. First check that at step zero its output matches the frozen layer exactly. Then make a toy target: the same frozen layer plus a random rank-4 change. Train a rank-4 adapter and a rank-1 adapter to match the target on random inputs. Predict which one reaches near-zero loss and which one stalls. Finally, merge the rank-4 adapter into the weight, W plus the scaled B times A, and check the merged layer gives the same outputs as the unmerged one.

**The real library, 20 minutes.** Load a small open model. Wrap it twice with `peft`: once targeting only the query and value projections, once targeting all linear layers, both at rank 16. Predict which has more trainable parameters, and by roughly how much, then call `print_trainable_parameters` on each. Save one adapter with `save_pretrained` and compare its size on disk with the base model's.

**Pass:** the paper arithmetic matches the code. The step-zero check passes with `torch.allclose`. The rank-4 adapter drives the loss close to zero while the rank-1 adapter stalls at a clearly higher floor, and you can say why in one sentence using the word "rank". The merged layer matches the unmerged one with `torch.allclose`. The two trainable-parameter counts and the adapter's size in megabytes are recorded in a `lora_lab.md` file, next to the base model's size.

**Fail:** B initialized to random values so the step-zero check fails, the base layer accidentally left trainable, or any prediction written after the run.

## Self-check (5 questions, answers at bottom)

1. In one or two sentences, what does LoRA constrain, and why does that work?
2. Why does B start at zero, and what does merging buy you at inference time?
3. Your LoRA isn't good enough. In what order do you pull the levers: rank, target modules, data?
4. What does QLoRA add, and what hardware does it unlock?
5. The model must know this quarter's pricing. LoRA or RAG, and why? Name one failure mode of fine-tuning to guard against.

---

<details><summary>Answers</summary>

It constrains each weight update to be low-rank, the product of two skinny matrices, so trainable parameters drop by roughly a hundred to a thousand times. It works because task adaptation empirically lives in a low-dimensional subspace. You're steering a capable model, not teaching it from scratch.

With B at zero, the adapter's product is zero, so step one behaves exactly like the original model, and training starts from a known-good place. Merging folds B times A into the base weights, so there's zero inference overhead for a single-task deployment.

First check you're targeting all linear layers, since that's usually a bigger gain than raising rank. Then fix data quality and consistency. Rank is usually the last lever, because more data beats more rank.

It quantizes the frozen base to 4-bit in the NF4 format and trains 16-bit LoRA adapters on top, with gradients flowing through the quantized weights. That puts a 65 to 70 billion parameter model on a single 48 gigabyte GPU, and a 7 to 13 billion parameter model on a gaming card or an M-series Mac, with quality roughly matching 16-bit LoRA for most tasks.

RAG. Pricing changes and must be cited, and RAG is updatable, while a LoRA bakes in a snapshot that goes stale. A failure mode to guard against is catastrophic forgetting, where the model loses skills the base had. Mitigate it by mixing general data into training, keeping the rank modest, and evaluating broadly.

</details>

## Related

- [The fine-tuning guide](../llm-fine-tuning.md), for the pipeline.
- [The training pipeline](training_pipeline.md), for where SFT sits.
- [AWQ and GPTQ](../AWQ%20&%20GPTQ.md)
- [Evals](../quality/evals.md). Measure before and after; non-negotiable.
