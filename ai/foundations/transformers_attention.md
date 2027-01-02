# Transformers and Attention: The Data-Flow View

*What happens to your prompt inside the model, traced as data, with no math derivations.*

## In plain words

A language model reads a sequence of tokens and guesses the next one, adds that guess, and does it again. Inside, the text flows through a stack of identical layers, and in each layer every token looks back at the earlier tokens and pulls in what is relevant. That looking-back step is attention, the core idea of the transformer. Once you see the flow, things click: why long prompts cost so much, why answers stream out, and why examples in a prompt work.

## Why it matters: the problem

You run a self-hosted model on Kubernetes. A product team doubles the retrieved context to "give it more to work with". Time to first token goes from under a second to several, GPU memory per request jumps, and pods get killed for running out of memory under load. Same week, someone asks why the model doesn't know something from last month, and someone else asks why forcing answer-before-explanation hurt accuracy.

All three come from how data flows through a transformer. That flow explains context limits, cost structure, latency, and half of prompt engineering, and it underpins [inference internals](../inference/inference_internals.md).

## How it works

Here is the whole pipeline in one line.

```
text → tokenizer → token IDs → embeddings → N transformer blocks → logits → sampled token → (append, repeat)
```

In words: text becomes IDs, IDs become vectors, vectors pass through a stack of blocks, the result becomes scores over the vocabulary, one token is picked and appended, and the loop repeats. Follow "The cat sat because it" through it.

1. **Tokenize.** Text becomes integer IDs at roughly four characters per token. See [tokenization](tokenization.md).
2. **Embed.** Each ID looks up a vector with thousands of dimensions. Order matters too: modern models use rotary position embeddings, or RoPE, which rotate the query and key vectors inside each attention layer according to position.
3. **Transformer blocks, thirty to a hundred or more.** Each has **attention**, where tokens exchange information, and an **MLP**, a feed-forward network applied to each token on its own, where most parameters and much of the "knowledge" live. Residual connections mean each block refines a running representation rather than replacing it. By the later layers, "it" carries the information that it means "the cat".
4. **Logits, then sampling.** The final vector at the last position becomes a probability distribution over the vocabulary. One token is sampled, per [sampling and decoding](sampling_decoding.md), say "was". It is appended and everything runs again.

**LLMs generate one token at a time, each needing a full forward pass.** Everything about inference cost follows from this.

### Attention, walked through

For each token, attention asks: which earlier tokens matter to me right now? Every token emits a **query**, what I'm looking for, a **key**, what I contain, and a **value**, what I'll contribute. Each position scores its query against all earlier keys, softmaxes the scores into weights, and takes the weighted sum of values. So "it" can pull information from "the cat" ten tokens back. Attention is a learned, content-based routing table, recomputed at every layer.

**Multi-head** means many routing tables in parallel, each specializing, for example in syntax, coreference or position. **Causal masking** means tokens only attend backwards, which is what makes it a generator.

## The mental model

Think of **a meeting where everyone holds three sticky notes**: a question they want answered, a label for what they know, and the information they can share. Each person reads everyone's labels, decides how much to listen to each, and blends what they hear into their own understanding. This runs in many rounds, with several side conversations per round. Rule: you can only listen to people who arrived before you.

People are tokens, the notes are query, key and value, deciding how much to listen is softmax, rounds are layers, side conversations are heads, the arrival rule is the causal mask, and private thinking between rounds is the MLP. Where it breaks: real people remember last week. Here the weights are fixed, and the only memory is who is in the room, the context.

## The types, from simple to deep

The consequences you feel daily, from most visible to most subtle, then model-card vocabulary.

### No scratch memory

The only working memory is the token stream. Chain-of-thought works because intermediate tokens are the scratchpad, so **forcing an answer-first format removes the space to compute**. See [reasoning and test-time compute](../emerging/reasoning_test_time_compute.md).

*Pause here: why is "answer, then explain" less accurate?*

The answer token is produced before any reasoning tokens exist to attend to. The explanation becomes an after-the-fact justification.

### Parameters are frozen knowledge, context is the working set

Weights don't change at inference. Fresh facts must arrive through context, via RAG or tools, which is the entire justification for the [RAG guide](../rag-guide.md).

### In-context learning is attention at work

Few-shot examples work because attention routes information from them into the generation. No weights change. "Learning" in the prompt is retrieval plus routing, which is why format consistency in examples matters so much.

### The KV cache

Keys and values of past tokens are cached so each new token doesn't recompute history. This key-value cache, or KV cache, grows linearly with context and is the central object of serving economics. See [inference internals](../inference/inference_internals.md).

### Quadratic attention

Every token attends to every prior token, so attention compute grows with the square of context length. Naively the score matrix's memory does too, but kernels like FlashAttention avoid storing it, so in practice the memory that bites is the linearly growing KV cache. Either way long context costs disproportionately, and "just stuff everything in" also degrades quality, per [context windows](context_windows.md).

Imagine it's 2 a.m. and those pods are dying again. Now you can reason it through: bigger prompts mean slower prefill from quadratic compute, and a bigger KV cache per request means fewer requests per GPU before memory runs out.

*Pause here: is a thousand extra tokens costlier on a short prompt or a long one?*

The long one. Each new token attends to everything before it.

### Vocabulary for model cards

- **Decoder-only** is the left-to-right generator above: the GPT and Llama lineages and, by all public indications, other modern chat LLMs such as Claude. **Encoder** models like BERT read bidirectionally, for embeddings and classification, not generation.
- **Parameters**, as in 7 billion or 70 billion, are total learned weights, a rough proxy for capability and cost. With **Mixture-of-Experts, or MoE**, only a fraction are active per token. See [model architectures](../training/model_architectures.md).
- **Hidden dimension, layers and heads** are width, depth and routing capacity, internals you rarely need beyond reading papers.

## Practice rep (60 min, pass/fail)

Sixty minutes, pass or fail. Parts one and two run on a laptop CPU, with NumPy and the Hugging Face `transformers` package using the small GPT-2 model. Part three needs an API key for any chat model. Write your predictions in `attention_lab.md` before each run.

1. **Attention by hand, 20 minutes.** In NumPy, write single-head causal attention for a sequence of eight tokens with sixteen-dimensional random embeddings. Make query, key and value projections, score each query against the keys, apply the causal mask, softmax each row, and take the weighted sum of values. Then change the embedding of the last token and check which output rows change. Predict the answer first.
2. **Feel the KV cache, 20 minutes.** With GPT-2, generate 200 new tokens from the same prompt twice, once with `use_cache=True` and once with `use_cache=False`, and time both. Predict the ratio first. Then time a single forward pass, the prefill, on prompts of about 100, 400 and 800 tokens, and note how the time grows.
3. **Answer-first versus reasoning-first, 20 minutes.** Write ten multi-step word problems with known answers, the kind that need three or four arithmetic steps. Ask the model each one twice: once with "give only the final number, then explain", and once with "work through the steps, then give the final number". Score both formats.

**Pass:** your attention function's mask makes every row of the weight matrix sum to one, with zeros above the diagonal, and changing the last token changes only the last output row, which you predicted. The run without the cache is clearly slower than the run with it, and you explain the gap in one sentence that says the cache stores past keys and values so history isn't recomputed. Part three has a scored table of twenty answers and a one-sentence explanation that uses the idea that reasoning tokens are the model's only scratchpad.

**Fail:** any prediction missing, a mask that lets a token attend forwards, or an explanation of the cache speedup or the answer-first result that doesn't mention what the model can attend to.

## Self-check (5 questions, answers at bottom)

1. In one breath, trace the pipeline from your text to the next token.
2. What are the query, key and value for a single token, and what does attention do with them?
3. Why does forcing "answer first, then explain" tend to hurt accuracy?
4. Why does doubling retrieved context slow down time to first token and cut how many requests fit on one GPU?
5. The model doesn't know about something from last month, yet few-shot examples in the prompt change its behaviour right away. Square those two facts.

---

<details><summary>Answers</summary>

Text becomes token IDs, the IDs become vectors, the vectors flow through a stack of transformer blocks, each with attention and an MLP, the final vector becomes scores over the vocabulary, one token is sampled and appended, and the whole loop runs again.

The query is what the token is looking for, the key is what it contains, and the value is what it will contribute. Each position scores its query against all earlier keys, softmaxes the scores into weights, and takes the weighted sum of the values. It's a learned, content-based routing table, recomputed in every layer.

The only working memory is the token stream. If the answer comes first, it's produced before any reasoning tokens exist to attend to, so the explanation becomes an after-the-fact justification.

Attention compute grows with the square of context length, so prefill gets slower. And the KV cache grows linearly with context, so each request holds more GPU memory and fewer requests fit before memory runs out.

Weights are frozen at inference, so new facts can only arrive through context. Few-shot examples work because attention routes information from them into the generation. Nothing was learned in the weights; it's retrieval plus routing inside the prompt.

</details>

## Related

- [Tokenization](tokenization.md)
- [Sampling and decoding](sampling_decoding.md)
- [Context windows](context_windows.md)
- [Inference internals](../inference/inference_internals.md)
