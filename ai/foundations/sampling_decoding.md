# Sampling & Decoding

*How one token gets picked, and the knobs you control on every request.*

## In plain words

At each step a model does not produce a word. It produces a probability for every token it knows: "the" at forty percent, "a" at twenty, and a long tail of unlikely options. Something has to pick one. That picking rule is decoding, and sampling is the family of rules that pick with controlled randomness. These are the dials on every API call, and they explain why the same prompt gives different answers, what "creativity" is, and several classes of production bugs.

## Why it matters: the problem

Your FastAPI service classifies support tickets with an LLM and writes the label into a Postgres column. In production, about one ticket in fifty gets a label not in your enum, and a re-run gives a different label. The cause: a shared client wrapper defaults temperature to 0.8, great for friendly replies, terrible for picking one of six labels.

That is the everyday shape of decoding bugs: classification, agent tool arguments, JSON extraction, and every "same prompt, different behavior" ticket. Decoding also hands you free signals, like confidence scores, if you know where to look.

## How it works

The model has read "The capital of France is", and its final layer outputs a raw score for every token in the vocabulary. These scores are **logits**. Then temperature rescales them and softmax turns them into probabilities that sum to one, as this formula shows.

```
p_i ∝ exp(logit_i / T)
```

In words: each token's probability is proportional to e raised to its logit divided by T. A small T stretches the gaps so the top token dominates. A large T shrinks them so the tail gets a real chance.

Next the tail is trimmed, for example by top-p, keeping only the most likely tokens up to a probability threshold. "Paris" alone probably covers over ninety percent, so the kept set is tiny. One token is drawn from what is left, weighted by probability, appended, and the loop runs again.

## The mental model

Think of **a waiter told "surprise me"**. The kitchen gives them a list of dishes, each scored for fit. Temperature is how adventurous the waiter is: low, they always bring the house favorite; high, maybe the octopus. Top-p is crossing out everything outside the top handful first, so even an adventurous pick stays sensible. Repetition penalties are remembering you had pasta yesterday.

The scored list is the logits, adventurousness is temperature, crossing out the tail is top-p or top-k, and yesterday's meal is a frequency penalty. Where it breaks: the model picks token after token, and each pick reshapes the next list, so one odd early pick can send the whole answer elsewhere.

## The types, from simple to deep

### Temperature

- As T approaches zero, the distribution sharpens toward the single top token, greedy decoding: focused, prone to repetition.
- At T of one, you get the model's raw learned distribution.
- Above one, it flattens: diverse, then increasingly incoherent.

Practical bands: extraction, classification and code at zero to 0.3; a general assistant at 0.5 to 0.8; brainstorming and creative work at 0.9 to 1.2.

### Top-p and top-k

Both truncate the tail before sampling. Top-k keeps the k most likely tokens. **Top-p, or nucleus sampling, keeps the smallest set whose cumulative probability reaches p.** It adapts: narrow when the model is confident, wide when unsure, which is why it aged better than top-k. A common setting is 0.9 to 1.0. Tune temperature or top-p, not both aggressively.

### Penalties

Frequency, presence and repetition penalties discourage reusing tokens. They are a blunt fix for loops. First fix the prompt, or reduce the context rot that often causes loops, per [context windows](context_windows.md).

### Why temperature zero still isn't deterministic

*Pause here: if temperature zero always takes the top token, how can the same request differ?*

Because the scores wobble. Floating-point math is not associative, so different batch compositions or kernels give slightly different numbers. Mixture-of-experts routing is sensitive to that, and providers change infrastructure under you. When two tokens nearly tie, a tiny wobble flips the pick and the text diverges.

The design rule: **never build logic that requires bitwise-identical LLM outputs.** Validate semantically, with schemas and tests. Seeds, where offered, are best-effort.

### Beyond one token at a time

- **Greedy** takes the top token each step: locally optimal, globally mediocre.
- **Beam search** keeps B candidate sequences. It is standard in translation but mostly unused for chat models, because it drifts toward bland, repetitive text, and open-ended generation wants sampling.
- **Best-of-N and self-consistency** sample N full answers and pick by majority vote or a verifier or reward model, the crude ancestor of [test-time compute scaling](../emerging/reasoning_test_time_compute.md).
- **Speculative decoding** is a serving optimization, not a quality knob. See [serving throughput](../inference/serving_throughput.md).
- **Constrained decoding** masks invalid tokens each step to force JSON or a grammar. See [structured outputs](../building/structured_outputs.md).

### Logprobs: the underused output

Most APIs can return per-token log-probabilities, called logprobs.

- **Confidence for classification:** read the label token's logprob, and route low-confidence cases to review or a bigger model.
- **A cheap hallucination smell test:** low-probability spans in factual claims correlate with confabulation. Imperfect but free. See [hallucination and grounding](../quality/hallucination_grounding.md).
- **Debugging:** see exactly where a generation went off the rails.

Calibration caveat: models trained with reinforcement learning from human feedback, or RLHF, are systematically overconfident, so treat logprobs as relative, not absolute probabilities.

Imagine it's 2 a.m. and your agent is emitting tool calls with invented parameter names. Nobody touched the prompt. A config deploy moved the planner's temperature from 0.2 to 0.7, and agents compound randomness across steps.

## Opinions worth having

Extraction, classification and tool arguments: temperature zero to 0.2, plus schema enforcement. Agent reasoning and planning: zero to 0.5, kept low because randomness compounds across steps. User-facing prose: around 0.7. Creative work: 1.0 or more, or best-of-N.

**Log the sampling parameters with every request.** "Same prompt, different behavior" is often a silently changed temperature, and parameters belong in your prompt-versioning story, per [prompt engineering](../building/prompt_engineering.md).

On retries after malformed output, consider bumping temperature slightly to escape the same bad mode, then validate.

*Pause here: why not retry at the same temperature?*

At low temperature the same input tends to land in the same bad output. A little randomness gives the retry a different path.

Quick reference:

| Task | Setting |
|---|---|
| Extraction, classification, tool-arg generation | temp 0–0.2 (+ schema enforcement) |
| Agent reasoning/planning steps | temp 0–0.5 — agents compound randomness across steps; keep it low |
| User-facing prose | temp ~0.7 |
| Creative / idea generation | temp 1.0+, or best-of-N |

## Related

- [Transformers & attention](transformers_attention.md), for where logits come from.
- [Structured outputs](../building/structured_outputs.md)
- [Reasoning and test-time compute](../emerging/reasoning_test_time_compute.md)
