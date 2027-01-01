# Tokenization

*Models never see letters or words. They see tokens, which drive both their quirks and your bill.*

## In plain words

Before a model reads your text, the text is chopped into pieces called tokens: usually a common word, a chunk of a word, or some punctuation. Each piece is swapped for a number from a fixed dictionary, and the model only ever works with those numbers. It never sees individual letters. That explains why models stumble at counting letters, why some languages cost more, and why you pay per token rather than per word.

## Why it matters: the problem

You build a RAG pipeline over Hindi and English support articles, with two-thousand-character chunks, assuming about five hundred tokens each because that is the English rule of thumb. The Hindi chunks come out two to four times larger in tokens. Retrieved context overflows, truncation silently cuts the best chunk, and the Hindi product costs several times the English one for the same content.

Nothing in your code mentioned tokens, and that was the bug. Tokens are the unit of cost, context limits and latency, so they matter in chunking, truncation, memory summarization, billing and prompt debugging.

## How it works

The dictionary, or vocabulary, is built before training with Byte-Pair Encoding, or BPE, in two steps. Start from raw bytes. Then repeatedly merge the most frequent adjacent pair into a new token: "t" plus "h" becomes "th", then "th" plus "e" becomes "the". Stop when the vocabulary hits its target size, typically fifty thousand to a quarter of a million entries.

Common words end up as one token, and rare words split into pieces, so "tokenization" becomes "token" and "ization". Because everything bottoms out in bytes, there is a byte fallback: anything can be represented, with no unknown-token failures. Here is roughly what that does to real inputs.

```
"The quick brown fox"      → 4 tokens      (common English ≈ 0.75 words/token)
"antidisestablishmentarianism" → ~6 tokens
'{"user_id": 42}'          → ~8 tokens     (JSON syntax is token-dense)
Hindi/Japanese text        → often 2–4× more tokens than equivalent English
```

In words: a common English phrase is about a token per word, and English averages roughly three quarters of a word per token. One rare long word costs around six. A tiny JSON object costs around eight, because braces, quotes and colons are tokens too. Hindi or Japanese often costs two to four times the English equivalent.

## The mental model

Think of **a court stenographer's shorthand, invented from years of listening to English**. Phrases heard constantly get one squiggle. Rare words get spelled out in several small squiggles. Anything unheard can still be written letter by letter, just slowly.

The squiggle dictionary is the vocabulary, inventing squiggles for frequent phrases is BPE merging, and letter-by-letter writing is the byte fallback. Where it breaks: a stenographer can read squiggles back as letters. The model cannot. It only sees the squiggle, so "how many r's" asks about something it never directly saw.

## The types, from simple to deep

### Character-level tasks fail

"How many r's in strawberry" is hard because the model sees something like "str" and "awberry", not letters. Same for reversing strings, exact character counts and some wordplay. Don't build features on character manipulation; use code tools.

### Numbers are weird

Digits chunk inconsistently, so "1234" might be "12" and "34". That causes arithmetic quirks, and is another vote for calculator or code tools.

*Pause here: why might a strong reasoner still botch adding two long numbers?*

It is not adding digits. It is predicting chunks of digits whose boundaries don't line up with place value.

### Whitespace matters

"hello" and " hello" with a leading space are different tokens. Trailing spaces in prompts can degrade completions, and indentation in code eats tokens.

### The non-English tax

Underrepresented languages get fewer vocabulary merges, so more tokens: higher cost and an effectively smaller context for the same text. This matters for Indian-language products.

### Tokenizers differ per model family

Token counts, and so costs and context fits, aren't portable. Count with the target model's tokenizer: tiktoken for OpenAI, while Anthropic and Hugging Face have their own.

### Engineering consequences

1. **Cost.** Billing is per token, in and out. For English, about three quarters of a word, or four characters, per token. Code and JSON are denser than prose, and verbose keys are pure cost: `{"u":42}` versus `{"user_identifier":42}`. Weigh that against readability.
2. **Context budgeting.** Limits are in tokens, not characters, so RAG chunk sizes, truncation and memory summarization must count tokens. See [agent memory](../building/agent_memory.md).
3. **Latency.** Output tokens are generated one by one, so latency scales with output count far more than input. **Asking for terse output is a latency optimization.** See [inference internals](../inference/inference_internals.md).
4. **Logit bias and banned tokens** work on token IDs, one reason exact-string constraints are awkward. [Structured outputs](../building/structured_outputs.md) does it properly.
5. **Special tokens** like `<|im_start|>` and role markers structure a chat. User text with lookalike sequences is an injection vector. Providers escape them, but watch for it in raw-completion pipelines. See [agent security](../llm_agent_security.md).

Imagine it's 2 a.m. and a prompt that worked yesterday produces garbage for one customer. The text looks identical. You print the token IDs and find a zero-width space and a non-breaking space pasted from a Word doc.

## Opinions worth having

Keep a token counter in dev tooling and log token counts per request, the core of cost observability, per [LLM observability](../quality/llm_observability.md). When a prompt behaves oddly, look at its tokenization, because invisible whitespace and unicode issues are real. And estimate before building: documents times tokens per document, against the context window, is a thirty-second feasibility check.

*Pause here: ten thousand documents at two thousand tokens each, and a two-hundred-thousand-token window. Can you just put them all in?*

No. That is twenty million tokens, a hundred windows' worth. You need retrieval.

## Related

- [Transformers & attention](transformers_attention.md)
- [Context windows](context_windows.md)
- [Cost engineering](../inference/cost_engineering.md)
