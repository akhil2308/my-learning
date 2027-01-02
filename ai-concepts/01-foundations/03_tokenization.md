# Tokenization

## The short version

A language model cannot read letters or words. It can only work with numbers. So before any text reaches the model, a separate program called a tokenizer chops the text into small pieces called tokens and replaces each piece with an identifying number from a fixed list. Common words usually become one token each. Rarer words get split into several pieces. Spaces, punctuation and parts of words all count.

That sounds like plumbing, and mostly it is. But the way text is cut decides three things you feel directly. It decides what you pay, because model APIs charge per token, not per word or per character. It decides how much fits in the model's working space, which is also measured in tokens. And it explains a family of strange failures, like a model that writes fluent essays but miscounts the letters in a short word.

The key idea to hold is this: the model sees the pieces, never the letters inside them. Almost every tokenization surprise follows from that.

## The problem it solves, and where you meet it

Picture a customer on your agent platform who runs a support agent for an Indian bank. You helped them estimate costs before launch. Your estimate used the rule of thumb that one token is about four characters of English text, about three quarters of a word. You measured the average conversation length in characters from their pilot, divided by four, multiplied by the price per token, and signed off on a monthly budget.

Two weeks after launch, their bill is roughly three times your estimate. At the same time, their traces show the agent's conversation summaries kicking in far earlier than expected, and some long conversations hitting the context limit and failing.

The wrong instinct is to suspect the provider's billing, or a bug that sends duplicate requests, or the agent looping. You spend an afternoon looking for duplicate spans in the traces and find none.

The real cause is in the traffic mix. The pilot was mostly English. After launch, a large share of users wrote in Hindi and Kannada, often mixing scripts in one message. The tokenizer for that model was trained on text that was mostly English and code. English words appear in its vocabulary as whole pieces, so a sentence of English becomes about one token per word. Kannada script appeared far less in the tokenizer's training text, so a Kannada word is split into many small pieces, sometimes down to individual bytes. The same meaning costs several times more tokens. Your character-based estimate was wrong because characters are not the unit. Tokens are, and the ratio between them depends on the language.

The fix is to measure with the real tokenizer. Run a sample of real conversations per language through the model's token counting endpoint or its published tokenizer, and budget per language. Set the summarisation threshold in tokens, not characters. Compare models on tokens for this customer's actual traffic, because a model with a tokenizer that handles Indian scripts better can be cheaper overall even at a higher price per token. And add a trace attribute for input and output token counts per request, so the next surprise shows up on a dashboard instead of an invoice.

You meet tokenization in every cost estimate, every context budget, every rate limit, every streaming response, every structured output, and every odd failure involving spelling, digits or whitespace. The judgment this doc buys is telling apart two situations that look identical: the model cannot reason about something, and the model cannot see it because of how it was cut. A second pair is a price difference between two models and a tokenizer difference between them, because the same text can be a different number of tokens on each.

## How it works

Start with the raw material. Text in a computer is stored as bytes using an encoding called U T F eight. An English letter takes one byte. Most Indian scripts, like Devanagari and Kannada, take three bytes per character. An emoji often takes four. Any text at all can be written as a sequence of bytes drawn from just two hundred and fifty-six possible values.

You could feed a model raw bytes, and some research models do. The problem is length. A model's compute and memory grow with the number of positions it processes, and attention's cost grows faster than that, as the transformer doc, 01-foundations/05_transformers_and_attention.md, explains. One byte per position makes every document three to four times longer than it needs to be in English, and far longer in other scripts. At the other extreme, you could give every whole word its own number. But there are millions of distinct words, names, typos and identifiers, and any word not in your list would be unreadable.

Subword tokenization is the compromise. Frequent chunks, like common words, get their own token. Rare words are built from smaller pieces. Nothing is ever unreadable, because in the worst case you fall back to single bytes.

The most common way to build such a vocabulary is byte pair encoding, or BPE. The idea comes from a 1994 data compression method by Philip Gage, and Rico Sennrich and colleagues adapted it for language in work published in 2016. Building the vocabulary is a training step, done once, before the model itself is trained. Here is how it goes.

First, take a large sample of training text and split it into its smallest units, single bytes in modern tokenizers. Those two hundred and fifty-six bytes are the starting vocabulary.

Second, count every pair of adjacent units across the whole sample. Find the single most frequent pair. In English text, that is often something like the letter t followed by the letter h.

Third, create a new token for that pair, add it to the vocabulary, and record the merge rule: t and h combine into th. Then rewrite the sample with every occurrence of that pair replaced by the new token.

Fourth, repeat. Count pairs again, now including the new token, merge the most frequent pair, record the rule. After th, you might merge th with e to get the, and later a space with the to get a token for the word the with a leading space. Keep going until the vocabulary reaches a target size chosen in advance, often somewhere between about fifty thousand and a quarter of a million tokens for modern models.

The result is two things: a vocabulary, which is a list mapping each token to a number, and an ordered list of merge rules.

Encoding new text at inference uses those merge rules. The text is split into bytes, and the merges are applied in the same order they were learned, combining adjacent pieces wherever a rule applies, until no more rules fit. The final pieces are looked up in the vocabulary, and out comes a list of numbers. That list is what the model actually receives. Decoding runs the other way: look up each number, join the bytes, and interpret them as U T F eight text.

Before merging, most tokenizers do a step called pre-tokenization. A regular expression first splits the text into rough chunks, such as runs of letters, runs of digits, punctuation and whitespace, and merges are only allowed within a chunk. This stops the tokenizer from learning silly tokens that glue the end of one word to the start of the next, like dog followed by a full stop. It is also where choices about numbers get made. Several widely used tokenizers, including the one behind GPT four and the one Meta used for Llama three, split long digit runs into chunks of at most three digits.

A detail that trips people up is the leading space. In most modern tokenizers, the space before a word is part of the word's token. So the word hello at the start of a text, and the word hello after a space, are usually two different tokens with two different numbers. The model learned them separately, though it learned they mean nearly the same thing.

Finally, the vocabulary also contains special tokens that never come from ordinary text. They mark the start and end of a document, and the boundaries of the system prompt, the user turn and the assistant turn in a chat. When you send a list of messages to a chat API, the server turns them into one token sequence with these markers in between. That flattening is the chat template, described in 01-foundations/01_what_an_llm_is.md.

Each token number then becomes a row lookup in the model's embedding table, a long list of numbers representing that token, which has its own doc, 01-foundations/04_embeddings_and_vector_space.md. At the other end, the model's output layer produces one score for every token in the vocabulary. So the vocabulary size directly sets the size of the first and last layers of the model.

Three consequences follow, and you will observe all of them. Token counts for the same text differ between models, because each model family trains its own tokenizer. Token counts for the same meaning differ between languages, because the tokenizer's training text decides which languages get long, efficient tokens. And the model has no direct view of the characters inside a token. It only knows the token's number, and whatever it managed to learn about that number during training.

## The picture to hold in your head

Hold an old-fashioned print shop with a big cabinet of rubber stamps. The printer has no pen. Every page must be built by pressing stamps. There is a stamp for each single letter and symbol, so anything can be printed. But pressing one letter at a time is slow, so over the years the shop has carved extra stamps for common combinations: th, ing, the word the with a space in front of it, the word because, even common fragments of code like a closing bracket followed by a semicolon.

Map the steps onto it. The cabinet is the vocabulary, and the number painted on the handle of each stamp is the token identifier. Building the cabinet is BPE training: the shop looked at a huge pile of past print jobs, found the two stamps most often pressed side by side, and carved a new stamp that does both at once, and kept doing that until the cabinet was full. Pre-tokenization is the shop rule that a stamp may never cross the gap between two words. Encoding is the typesetter composing a new page, always reaching for the combined stamps in the order they were carved. You pay by the number of stamps pressed, which is why the same sentence costs more if the cabinet lacks good stamps for it.

Now the key part. The model is a reader in another room who never sees the printed page. It only receives the list of handle numbers, in order. It has learned a great deal about what each number tends to mean from reading millions of such lists. But it never saw the letters carved on the stamp's face. If you ask how many letter r's are in a word that was printed with two big stamps, the reader has to remember the spelling of each stamp from its training, and that memory is patchy.

Multilingual cost fits the picture cleanly. The cabinet was built from a pile of past jobs that was mostly English and code, so those got the big efficient stamps. A language that was rare in that pile has few combined stamps, so its pages are built from many tiny ones, and every page costs more.

Here is where the picture breaks. A real print shop decides stamps by hand and can carve a new one tomorrow. A tokenizer's cabinet is fixed when the model is trained, and changing it later means the reader has to relearn what every number means, which is close to retraining the model. Also, the reader's knowledge of stamps is not a lookup of letters. It is a learned position in a high-dimensional space, which the next doc covers.

## The types, from simple to deep

### Character and byte level

The simplest approach gives every character, or every byte, its own token. The vocabulary is tiny, nothing is ever unknown, and spelling is fully visible to the model. In the print shop, this is a cabinet with only single-letter stamps.

The cost is length. Every text becomes several times more positions, which multiplies compute and memory and shrinks how much meaning fits in a fixed context window. Character-level models were common in early research but are rare in production language models. You would only pick this approach for narrow tasks where spelling is the point and texts are short.

### Word level

The opposite extreme gives every whole word its own token, splitting on spaces and punctuation. Older natural language processing pipelines worked this way. Each token carries a lot of meaning, so sequences are short.

The cost is the out-of-vocabulary problem. Any word not in the list, whether a new product name, a typo, a variable name in code or a word in another language, becomes a single placeholder token meaning unknown, and its content is lost. Vocabularies also balloon for languages with rich word forms. In the print shop, this is a cabinet of whole-word stamps with nothing to fall back on. It has effectively disappeared from large language models.

### Byte pair encoding, and byte-level BPE

BPE sits between the two, as described in the mechanism section. The important modern refinement is byte-level BPE, popularised by OpenAI's GPT two, whose vocabulary had fifty thousand two hundred and fifty-seven tokens. Starting from bytes rather than characters means every possible input, in any script, with any emoji, can be encoded without an unknown token. Later OpenAI tokenizers grew the vocabulary to about one hundred thousand tokens and then about two hundred thousand, and they ship in an open library called tiktoken. Meta moved from a vocabulary of about thirty-two thousand tokens in Llama two to one hundred and twenty-eight thousand in Llama three, and said this produced up to fifteen percent fewer tokens for the same text.

This is the default you will meet in most models. You do not pick it so much as inherit it. What it costs you is the set of quirks in the next sections.

### WordPiece and Unigram

Two close relatives build the cabinet differently. WordPiece, used by Google's BERT, also merges pieces bottom up, but it picks the merge that most increases the likelihood of the training text under a simple model, rather than the merge that is merely most frequent. In practice it behaves much like BPE.

Unigram, introduced by Taku Kudo in 2018, works top down. It starts with a very large candidate vocabulary and repeatedly removes the pieces whose loss hurts the training text least, until it reaches the target size. Because it keeps a probability for every piece, it can also sample different ways to split the same word during training, which makes the model more robust to spelling variation. Unigram is usually used through Google's SentencePiece library, which treats the input as a raw stream and encodes spaces as a visible marker character, so it works for languages like Japanese and Chinese that do not separate words with spaces. Google's Gemma three uses a SentencePiece tokenizer with a vocabulary of about two hundred and sixty-two thousand tokens, the same tokenizer as Gemini.

In the print shop, WordPiece carves new stamps by a slightly smarter rule than raw frequency, and Unigram starts with an overstuffed cabinet and throws away the least useful stamps. The cabinet you end up with is similar in spirit.

### Vocabulary size as a design trade-off

Why not a vocabulary of a million tokens? Because it is a trade-off with three sides.

A bigger vocabulary means shorter sequences, since more text gets its own combined token, which saves compute and fits more in the context window. It especially helps languages that a smaller vocabulary short-changed. But every token needs a row in the embedding table and a column in the output layer. With a vocabulary of two hundred and fifty thousand and a model width of a few thousand numbers, those two layers alone can hold over a billion parameters, a large share of a small model. The output layer must also compute a score for every token at every step, which costs compute. And rare tokens get few training examples, so the model learns them poorly, which leads to the glitch tokens described below.

Over the past few years the trend has been towards larger vocabularies, from tens of thousands to hundreds of thousands, as models grew and multilingual use mattered more. In print shop terms, a bigger cabinet means fewer presses per page, but every extra stamp takes shelf space and the reader has fewer chances to learn what rarely used stamps mean.

### Cost and multilingual effects

This is where tokenization reaches your invoice. Providers price per token and limit context in tokens, so what a task costs depends on how its text is cut. Aleksandar Petrov and colleagues at Oxford measured this in 2023 and found that translating the same text into different languages could change its token count by up to fifteen times on some tokenizers. Languages with non-Latin scripts and less web presence were hit hardest. On older tokenizers, many Indian languages cost several times more tokens than English for the same content. Newer tokenizers with larger, more multilingual vocabularies narrow the gap, but it has not closed.

Tokenizers also change between model versions from the same provider, so a per-token price comparison can mislead. When Anthropic released Claude Opus four point seven in April 2026, it said the new tokenizer could produce roughly one to one point three five times as many tokens for the same input, depending on content, and independent measurements on some prompts came out higher. A model with a lower price per token can cost more per task. The only honest comparison is to count tokens for your own traffic on each model, which is a theme of 04-inference/06_cost_latency_and_routing.md.

### Quirks: spelling, digits, whitespace and glitch tokens

Several well-known failures come straight from tokenization. Counting letters is hard because a word like strawberry may be two or three tokens, and the model must recall the spelling of each token from training rather than read it. Reversing a string or finding a character at a given position is hard for the same reason. Models have got much better at these tasks, partly by learning spellings and partly by spelling words out character by character in their reasoning, but the root cause remains.

Arithmetic is affected by how digits are chunked. If a tokenizer splits numbers into three-digit chunks from the left, then a number like one million two hundred thirty-four thousand five hundred sixty-seven is cut into chunks whose boundaries do not line up with thousands, hundreds and units, so column-by-column addition does not line up across two numbers. Research has shown that the chunking direction and width measurably change arithmetic accuracy. This is one reason reliable systems hand arithmetic to a code tool.

Whitespace causes subtle bugs. Because the leading space is usually part of the next word's token, a prompt that ends with a trailing space leaves the model in an odd state: it must produce a word token without its usual leading space, which is a less common token, and quality can drop. Code is sensitive too. Some tokenizers have dedicated tokens for runs of spaces so indentation is cheap, and others pay a token per space.

Glitch tokens are the strangest. In early 2023, researchers found that certain GPT tokens, the best known being the Reddit username SolidGoldMagikarp, made models behave bizarrely, refusing to repeat them or replying with unrelated words. The cause was a mismatch between the data used to build the tokenizer and the data used to train the model. The string was common enough in the tokenizer's data to earn its own token, but it almost never appeared in the model's training text, so its embedding was barely trained and sat in a meaningless spot. In the print shop, it is a stamp carved for a word that was everywhere in the old print jobs but that the reader was almost never shown.

### Special tokens and token-level security

Special tokens carry structure: the end of a message, the start of a tool call, the boundary of a system prompt. They must never be producible from ordinary user text, or a user could forge a system message. Well-built serving stacks encode user text with special tokens disabled, so a user who types the literal marker text gets it split into harmless ordinary pieces. If you run your own inference, check this setting in your tokenizer library. The wider topic of forged instructions has its own doc, 09-safety/01_prompt_injection_and_agent_security.md.

Tokens also matter for constrained generation. When a server forces output to match a JSON schema, it works at the token level, deciding at each step which tokens are allowed given the characters produced so far. Tokens that span a schema boundary, like a quote mark glued to a following comma, make this harder than it looks, which is covered in 06-building/02_structured_outputs_and_tool_calling.md.

### Beyond fixed tokenizers: byte-level models with learned patches

The newest direction tries to remove the fixed tokenizer altogether. Meta's Byte Latent Transformer, published in December 2024, reads raw bytes but groups them into variable-length patches on the fly. A small model predicts how surprising the next byte is. Where text is predictable, like the end of a common word, bytes are grouped into long patches. Where it is surprising, like the start of a new word or a rare name, patches are short. The big model then spends its compute per patch, not per byte, so it puts more effort where the text is harder. In a study of models up to eight billion parameters trained on four trillion bytes, the authors reported matching tokenizer-based models at equal training compute, with better robustness to noisy input and better handling of character-level tasks.

This is where the print shop picture breaks, because there is no fixed cabinet at all. It is closer to a typesetter who decides, word by word, how big a block to carve based on how predictable the next letters are. As of late 2026, production frontier models still use fixed subword tokenizers, and tokenizer-free models remain an active research line rather than the default.

## What to do with this, and when to ignore it

The default habit is to think in tokens, not words or characters. For any cost or context estimate, count tokens with the real tokenizer on a real sample of traffic. Most providers offer a token counting endpoint or publish their tokenizer, and tiktoken and the Hugging Face tokenizers library cover most open models. Record input and output token counts on every model call in your traces, tagged by model, so comparisons use real numbers. When you compare models on cost, compare cost per task on your own data, not price per million tokens.

For prompts, avoid trailing spaces at the end of a prompt that the model continues. Keep structured data compact, since indentation, repeated keys and long field names cost tokens on every call. Do not rely on the model for exact character operations, digit-by-digit arithmetic or counting, and give it a tool. If you serve users in languages other than English, measure their token cost separately, budget for it, and prefer models whose tokenizers handle those languages well.

Now the qualifier. You almost never choose a tokenizer. It comes welded to the model, and you cannot swap it without retraining. So there is no point studying BPE merge tables or vocabulary statistics for their own sake. What pays is the handful of consequences in this doc: cost varies by language and model, the model cannot see inside tokens, digits and whitespace are cut in particular ways, and token counts are the unit for every budget. Learn those, add token counts to your dashboards, and move on. The one exception is if you train or fine-tune an open model for a language that its tokenizer handles poorly, where extending the vocabulary can be worth the effort, as touched on in 02-training/04_fine_tuning_and_lora.md.

## Scenarios where this pays off

The first scenario starts with a cost dashboard showing one customer's spend per conversation at three times the platform average, with no difference in conversation length measured in messages. The mechanism is language mix: their users write in scripts the tokenizer splits into many short pieces, so each message is several times more tokens. The fix is to count tokens per language, show cost per language on the dashboard, and test models whose tokenizers are more efficient on that traffic.

The second scenario starts with an agent that fails a validation step because it returns an order number with two digits swapped or a digit missing, even though the number was in the prompt. The mechanism is that long digit strings are cut into chunks and the model must copy a sequence of chunk tokens exactly. Copying usually works, but near-duplicate numbers elsewhere in context, or a chunk boundary in an unusual place, raise the error rate. The fix is to keep identifiers in structured state and pass them through tool arguments that your code checks against the source, rather than trusting the model to retype them.

The third scenario starts with a context budget check that passes in your tests but fails in production with a context-length error. The mechanism is that your budget code estimated tokens from characters, or used a different model's tokenizer, and the real tokenizer produced more tokens for production text, especially code, JSON and non-English input. The fix is to count with the exact tokenizer of the model you call, leave headroom, and enforce the budget at the point where the final prompt is assembled.

The fourth scenario starts when you switch a high-volume extraction job to a new model version that is priced the same per token, and the bill goes up by about a quarter. The mechanism is a new tokenizer that produces more tokens for the same input. The fix is to re-baseline cost per request after any model change, using your own traffic, before you roll it out fully.

The fifth scenario starts with a self-hosted model where a user discovers that typing a certain string makes the model act as though the system prompt has ended. The mechanism is that your tokenizer call encoded user text with special tokens allowed, so the literal marker text became the real special token. The fix is to encode user content with special tokens disallowed, and to add a test that feeds every special token's text through your input path and checks it comes out as ordinary pieces.

## Questions to answer out loud

Why do modern tokenizers split text into subwords instead of whole words or single characters?

Pause and answer.

Whole words leave anything not in the list unreadable, and the list would need millions of entries. Single characters or bytes make sequences several times longer, which multiplies compute and memory and shrinks what fits in context. Subwords give common chunks their own token for short sequences, while rare words are built from smaller pieces down to bytes, so nothing is ever unknown.

Walk through how byte pair encoding builds its vocabulary.

Pause and answer.

Start from the two hundred and fifty-six byte values. Count every adjacent pair across a large training sample, merge the most frequent pair into a new token, record that merge rule, and rewrite the sample. Repeat until the vocabulary reaches its target size. Encoding new text applies the recorded merges in the same order, then maps the pieces to their numbers.

Why can a fluent model miscount the letters in a short word?

Pause and answer.

Because it never sees the letters. The word arrives as one to three token numbers, and the model only knows each number through what it learned in training. To count letters, it must recall the spelling of each token from memory, which is unreliable, rather than read characters that are actually in front of it.

Why can the same message cost different amounts in two languages, or on two models?

Pause and answer.

The tokenizer's vocabulary was built from training text where some languages were common and got long, efficient tokens, while others were rare and get split into many short pieces or single bytes. And each model family trains its own tokenizer, so the same text becomes a different number of tokens on each. Since pricing and context limits are per token, both the language and the model change the cost.

What goes wrong if user text is encoded with special tokens allowed?

Pause and answer.

Special tokens mark structure, such as the end of a turn or the start of the system prompt. If the tokenizer turns the literal marker text typed by a user into the real special token, the user can forge structure the model trusts, like ending the user turn and starting a fake system message. Encoding user text with special tokens disallowed splits that text into ordinary pieces with no structural meaning.

## The practice problem

Your goal is to measure how much tokenization depends on language and content, and to test your own intuition first. Use Python on your laptop with the tiktoken library and its two-hundred-thousand-token encoding called o two hundred k base, plus one open model's tokenizer through the Hugging Face transformers library, such as the Qwen two point five tokenizer.

Prepare four short texts of similar meaning and roughly similar length in characters: a paragraph of plain English, the same paragraph translated into Hindi, the same paragraph translated into Kannada, and a pretty-printed JSON object of about the same character count.

Before running anything, write down in a text file your prediction of the ratio of tokens to English tokens for each of the other three texts on the tiktoken encoding, for example the Hindi text being two point five times the English. Also write which of the two tokenizers you expect to give fewer tokens for the Kannada text.

Then count tokens for all four texts on both tokenizers, and compute the ratios. For one English word of your choice that splits into at least two tokens, print the individual pieces as text.

You pass if each of your three ratio predictions is within thirty percent of the measured ratio on the tiktoken encoding, and your call on which tokenizer is cheaper for Kannada is correct. You fail if any one of those four predictions misses. When you fail, write one sentence naming the mechanism you misjudged, whether it was how many bytes the script uses, how well the vocabulary covers the language, or how much whitespace and punctuation JSON costs.

## The thirty-second version

A tokenizer cuts text into subword pieces called tokens and maps each to a number, and the model only ever sees those numbers. Byte pair encoding builds the vocabulary by starting from bytes and repeatedly merging the most frequent adjacent pair, and encoding replays those merges in order. Pricing, rate limits and context windows are all in tokens, and the same text becomes different token counts on different models and in different languages. Languages that were rare in the tokenizer's training text get split into many short pieces, so they cost more and fit less. Because the model cannot see the letters inside a token, it struggles with spelling, counting characters and digit-level arithmetic. Always count with the real tokenizer on real traffic, and keep special tokens out of reach of user text.

## Sources, for reading, not listening

- Sennrich, Haddow and Birch, Neural Machine Translation of Rare Words with Subword Units, the BPE for language paper: https://arxiv.org/abs/1508.07909v2
- Kudo, Subword Regularization, the Unigram tokenizer paper: https://arxiv.org/abs/1804.10959v1
- Petrov and colleagues, Language Model Tokenizers Introduce Unfairness Between Languages: https://arxiv.org/abs/2305.15425v1
- Meta, Introducing Meta Llama 3, for the vocabulary size and token efficiency: https://ai.meta.com/blog/meta-llama-3/
- Google Developers Blog, Gemma explained: what's new in Gemma 3, for the vocabulary size: https://developers.googleblog.com/en/gemma-explained-whats-new-in-gemma-3
- Simon Willison, Claude Token Counter, now with model comparisons, quoting Anthropic on the Opus 4.7 tokenizer: https://simonwillison.net/2026/Apr/20/claude-token-counts/
- SolidGoldMagikarp, the original glitch token write-up: https://www.lesswrong.com/posts/aPeJE8bSo6rAFoLqg/solidgoldmagikarp-plus-prompt-generation
- Meta, Byte Latent Transformer: Patches Scale Better Than Tokens: https://arxiv.org/abs/2412.09871v1
