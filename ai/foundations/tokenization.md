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

## Practice rep (45 min, pass/fail)

Forty-five minutes, pass or fail. You need Python and the `tiktoken` package, installed in a throwaway virtual environment. Write every prediction in a file called `token_lab.md` before you run anything.

1. **The token tax, 15 minutes.** Pick one paragraph of a support article, about a hundred English words, and get the same paragraph in Hindi, from a translator tool or your own writing. Also write the same fact as compact JSON with short keys, and again with long descriptive keys. Predict the token count of each, then count them with one encoding, for example `tiktoken.get_encoding("cl100k_base")`, and compute words per token and characters per token for the English.
2. **See what the model sees, 15 minutes.** Print the decoded pieces for "strawberry", "tokenization", "1234567", "hello" and " hello" with a leading space, using `enc.decode([t])` on each token ID. Then take a normal prompt, paste a zero-width space and a non-breaking space into it, and compare the token IDs with the clean version. Write one sentence on why a letter-counting question is hard for the model.
3. **The feasibility check, 15 minutes.** Write a small function that takes a list of documents, a context window size and a reserve for instructions and output, counts tokens per document, and says whether everything fits or how many windows' worth it is. Run it on a folder of your own Markdown notes.

**Pass:** all predictions are written down before running, and the direction is right for at least four of the five comparisons in part one. You show the Hindi paragraph costing more tokens than the English one, and the long-key JSON costing more than the short-key JSON, with the numbers logged. Part two shows that "hello" and " hello" get different token IDs and that the invisible characters change the ID sequence. The part-three function counts tokens, not characters.

**Fail:** any prediction missing, a budget that counts characters or words instead of tokens, or an explanation of the strawberry problem that doesn't mention that the model sees chunks rather than letters.

## Self-check (5 questions, answers at bottom)

1. In two sentences, how does Byte-Pair Encoding build its vocabulary, and why can it never hit an unknown word?
2. Why does the same support article cost more, and fit less, in Hindi than in English?
3. Why is "how many r's in strawberry" hard for a model that writes good code?
4. Your latency is too high. Why is asking for shorter output usually a bigger win than trimming the prompt?
5. You measured token counts with one provider's tokenizer and are moving to another model family. Can you reuse the numbers?

---

<details><summary>Answers</summary>

1. It starts from raw bytes and keeps merging the most frequent adjacent pair into a new token until the vocabulary reaches its target size. Because everything bottoms out in bytes, any text can be written with byte-level tokens, so nothing is ever unknown, only more expensive.
2. Underrepresented languages got fewer merges when the vocabulary was built, so the same meaning splits into more, smaller tokens, often two to four times as many. You pay per token and the window is counted in tokens, so the cost goes up and the effective context goes down.
3. The model never sees letters. It sees chunks like "str" and "awberry", so the letters inside a chunk aren't directly visible to it. Character work like counting, reversing or exact lengths belongs in a code tool.
4. Output tokens are generated one at a time, so latency scales with output length far more than with input length. Terse output is a latency optimization.
5. No. Tokenizers differ per model family, so token counts, costs and context fits aren't portable. Recount with the target model's own tokenizer.

</details>

## Related

- [Transformers & attention](transformers_attention.md)
- [Context windows](context_windows.md)
- [Cost engineering](../inference/cost_engineering.md)
