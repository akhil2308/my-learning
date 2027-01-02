# Sampling and Decoding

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

For extraction, classification and generating tool arguments, use a temperature from 0 to 0.2 with schema enforcement. For agent reasoning and planning steps, use 0 to 0.5 and keep it low, because agents compound randomness across steps. For prose shown to users, use about 0.7. For creative or idea generation, use 1.0 or higher, or generate several and keep the best.

## Practice rep (50 min, pass/fail)

Fifty minutes, pass or fail. Part one is plain NumPy. Parts two and three need an API key, and part three needs a provider whose API can return logprobs. Write predictions in `decoding_lab.md` before each run.

1. **Build the sampler, 15 minutes.** Take a toy logit vector of ten tokens, with one clear winner, two close runners-up and a long tail. Write a function that applies temperature, then softmax, then top-p truncation, and samples one index. Draw ten thousand samples at temperatures of 0.2, 1.0 and 1.5, each with top-p at 1.0 and at 0.9. Predict how often the top token wins in each setting, then count.
2. **Reproduce the ticket bug, 20 minutes.** Write a prompt that classifies a support ticket into one of six labels. Pick five tickets, including two that are honestly ambiguous. Run each ticket ten times at temperature 0.8 and ten times at zero, and record the distinct labels and any label not in your enum. Then add a schema or enum constraint and repeat the 0.8 run.
3. **Logprobs as confidence, 15 minutes.** For the same five tickets at temperature zero, read the logprob of the chosen label token. Predict which tickets will be least confident first. Pick a threshold that would send the doubtful ones to review.

**Pass:** your sampler shows the top token's share rising as temperature falls, and top-p of 0.9 removing tail tokens completely, with counts logged. Part two shows more distinct labels at 0.8 than at zero on the ambiguous tickets, and no out-of-enum labels once the constraint is on. Part three ranks the two ambiguous tickets as the least confident, or you explain in one sentence why they weren't.

**Fail:** any prediction missing, a sampler that truncates before applying temperature without you noting it, or a write-up that claims temperature zero makes outputs exactly identical.

## Self-check (5 questions, answers at bottom)

1. What are logits, and what does temperature do to them before softmax?
2. Why did top-p age better than top-k?
3. Give two reasons the same request at temperature zero can still produce different text.
4. Why is beam search mostly unused for chat models?
5. Name two practical uses of logprobs in a production service, and the caveat about trusting them.

---

<details><summary>Answers</summary>

Logits are the raw scores the model's final layer gives every token in the vocabulary. Temperature divides them before softmax: a low temperature stretches the gaps so the top token dominates, and a high one shrinks them so the tail gets a real chance.

Top-p keeps the smallest set of tokens whose probabilities add up to p, so it adapts. It's narrow when the model is confident and wide when it's unsure. Top-k always keeps the same number, whatever the shape of the distribution.

Floating-point math isn't associative, so different batch compositions or kernels give slightly different scores, and mixture-of-experts routing is sensitive to that. Providers also change infrastructure under you. When two tokens nearly tie, a tiny wobble flips the pick and the text diverges.

It drifts toward bland, repetitive text. Open-ended generation wants sampling. Beam search stays standard in translation.

Reading the label token's logprob as a confidence score to route doubtful cases to review or a bigger model, and flagging low-probability spans in factual claims as a cheap hallucination smell test. Debugging where a generation went off the rails is a third. The caveat: RLHF-trained models are overconfident, so treat logprobs as relative, not as true probabilities.

</details>

## Related

- [Transformers & attention](transformers_attention.md), for where logits come from.
- [Structured outputs](../building/structured_outputs.md)
- [Reasoning and test-time compute](../emerging/reasoning_test_time_compute.md)
