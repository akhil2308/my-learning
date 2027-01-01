# Sampling and decoding

## The short version

A language model does not actually write text. At each step it produces a score for every token in its vocabulary, a long list of numbers saying how plausible each possible next token is. Something outside the network then has to pick one token from that list, append it, and run the model again. That picking step is called decoding, and when it involves randomness, it is called sampling.

The same model can sound crisp, rambling, creative, repetitive or broken depending only on how you pick. Temperature, top-p and the other knobs on every model API are all settings for this one step. They do not change what the model knows. They change which of its guesses you act on.

This doc walks from the raw scores to a chosen token: how scores become probabilities, how temperature reshapes them, how the common filters cut off unlikely tokens, how greedy and beam search differ from sampling, how constraints force valid output, and why even a temperature of zero does not always give the same answer twice. If you hold one thing, hold this: the model hands you a probability for every token, and every decoding setting is a rule for reshaping or trimming that list before one token is drawn.

## The problem it solves, and where you meet it

Picture this. Your platform has an extraction step: a model reads a support ticket and returns one of twelve category labels, plus a short reason, as JSON. It works in testing. In production, about one call in a few hundred returns a label that is not on the list, like "billing issue" instead of "billing", or JSON with a trailing sentence after the closing brace. Someone also notices that running the same ticket twice sometimes gives different labels.

The wrong instinct is to add more prompt instructions, in capital letters, and then to add a retry loop. That lowers the rate but does not fix the cause. The real cause is in decoding. The API default temperature was around one, so the model was sampling from its full distribution. For most tickets the right label has a probability near one and gets picked. But on ambiguous tickets, a dozen plausible continuations share the probability, including off-list phrasings, and sampling will occasionally pick a low-probability one. Once it has written "billing" and then a space, the next-token distribution is now about how to continue a label it has already bent. One unlucky draw early on shapes every later step.

The fix follows from the mechanism. For a classification step, use a low temperature so the top choice wins almost always. Better still, use constrained decoding, where the server masks out every token that would break the schema, so an off-list label is not just unlikely but impossible. If you need a confidence signal, read the log probabilities of the label tokens instead of asking the model how sure it is. And accept that even at temperature zero, a hosted model may not be perfectly repeatable, for reasons covered below, so design tests that tolerate it.

This shows up everywhere you build. It is why a creative writing feature needs different settings from a tool-calling step, why agent loops sometimes get stuck repeating themselves, why evals run at one temperature disagree with production at another, why reasoning models from some providers reject your temperature setting, and why "it gave a different answer this time" is not automatically a bug.

The judgment this buys you is telling apart two failures that look identical in a trace: the model thought the wrong answer was most likely, versus the model thought the right answer was most likely but your decoding settings let a less likely token through. The first is a model or prompt problem. The second is a configuration problem, and you can often prove which by looking at the log probabilities.

## How it works

Start where the transformer ends. After the last block, the final vector for the current position is multiplied by an output matrix, giving one number per vocabulary entry. For Llama three, that is about one hundred and twenty-eight thousand numbers. These raw scores are called logits. They can be any size, positive or negative, and only their differences matter. The transformer doc in this folder covers how they are produced.

Step one: turn logits into probabilities with the softmax function. Raise the mathematical constant e to the power of each logit, then divide each result by the sum of all of them. Every value becomes positive, and together they add up to one. Because of the exponent, a logit that is one point higher makes a token about two point seven times as likely, and a logit that is five points higher makes it about one hundred and fifty times as likely. A concrete case: if three candidate tokens have logits of two, one and zero, softmax gives probabilities of about sixty-seven percent, twenty-four percent and nine percent.

Step two: apply temperature. Before the softmax, divide every logit by a number called the temperature. A temperature of one leaves things alone. A temperature below one makes the gaps between logits bigger, so the distribution gets sharper and the top token dominates. A temperature above one shrinks the gaps, so the distribution flattens and unlikely tokens get more chance. In the same example, at a temperature of one half, the three probabilities become about eighty-seven, twelve and two percent. At a temperature of two, they become about fifty-one, thirty-one and nineteen percent. As temperature approaches zero, the top token's probability approaches one, which is why temperature zero is treated as always taking the top token.

Step three: optionally filter. Many tokens in a vocabulary of over a hundred thousand have tiny but non-zero probability. Individually they are negligible, but together this long tail can hold a few percent of the probability mass, and drawing from it produces the odd misspelling or off-topic word. Filters cut the tail. Top-k keeps only the k most likely tokens. Top-p keeps the smallest set of most likely tokens whose probabilities add up to at least p. Min-p keeps any token whose probability is at least some fraction of the top token's probability. After filtering, the survivors' probabilities are rescaled to add up to one again.

Step four: pick. Greedy decoding simply takes the single most likely token. Sampling draws one token at random, where each token's chance equals its probability after steps two and three. A random number generator produces a value between zero and one, and the token whose slice of the cumulative probabilities contains that value is chosen. A seed fixes the sequence of random values.

Step five: repeat. The chosen token is appended to the input, the model runs one more step, reusing cached keys and values for everything before it, and produces a fresh set of logits for the next position. The key value cache, or KV cache, and the cost of this loop have their own doc in the inference folder. This continues until the model emits an end-of-sequence token, a stop string appears, or a maximum length is reached.

Two more steps slot into this loop in real systems. Penalties and biases edit the logits before temperature: a repetition, frequency or presence penalty lowers the logits of tokens that have already appeared, and a logit bias adds a fixed amount to chosen tokens. Constraints edit them too: in constrained decoding, a grammar or schema decides which tokens are legal next, and every other token's logit is set to minus infinity, which makes its probability zero.

Three consequences you can observe. First, decoding is sequential and path-dependent: one unusual early token changes every later distribution, so small settings changes can produce very different outputs. Second, the model's own probabilities are available to you, through log probabilities on many APIs, and they are a better signal of uncertainty than asking the model to rate its confidence. Third, the same settings can still produce different outputs on hosted services, because the logits themselves wobble slightly from run to run, which the last types section explains.

## The picture to hold in your head

Picture a raffle drum at a village fair, refilled fresh for every single word.

Before each word, every candidate token is given raffle tickets in proportion to its logit after softmax. The favourite might get six hundred and seventy tickets out of a thousand, the runner-up two hundred and forty, a third ninety, and a hundred thousand long shots get a fraction of a ticket each. That allocation is the probability distribution.

Temperature is a rule for redistributing tickets before the draw. Low temperature is a rich-get-richer rule: the favourite is handed most of everyone else's tickets. High temperature is a share-the-wealth rule: tickets are spread more evenly, so long shots get a real chance. Temperature zero is skipping the draw and handing the prize to whoever held the most tickets.

The filters are rules about who is allowed in the drum at all. Top-k says only the k biggest ticket holders may enter. Top-p says the biggest holders go in one by one until the drum holds, say, ninety percent of all tickets, and everyone else is turned away. Min-p says anyone holding less than, say, a tenth of what the favourite holds is turned away. After the turn-away, the remaining tickets are what is drawn from.

Drawing is the draw: a hand goes in and pulls one ticket. The seed is a rigged but repeatable hand that always pulls the same position in the drum. Greedy decoding is no hand at all.

Then the winning word is announced, written on the board, and the drum is emptied and refilled for the next word, with new ticket counts that depend on everything now on the board.

Constrained decoding is a steward at the drum who tears up the tickets of anyone the rules forbid, for example any token that would make the JSON invalid, before the draw. Penalties are a steward who confiscates some tickets from anyone who has already won recently.

What the analogy gets right: probability as tickets, temperature as redistribution, filters as entry rules, sampling as a draw, and the fact that each word gets a fresh drum whose contents depend on earlier winners.

Where it breaks. A real raffle's ticket counts are fixed and written down. Here, the counts are computed by a huge arithmetic pipeline, and on shared servers they can come out very slightly different each time, which matters for determinism. And beam search, in the types below, does not fit one drum at all; it is better pictured as running several boards in parallel, and the section says so.

## The types, from simple to deep

### Greedy decoding

Always take the most likely token. In the fair, no draw happens; the biggest ticket holder wins every time.

It is simple, fast and, in principle, repeatable. You would pick it for short, closed-answer tasks such as classification, extraction, routing and tool selection, where there is one right answer and variety is a bug. The cost shows up in longer free text: greedy output tends to be bland and can fall into loops, repeating a phrase, because once a phrase has been said, repeating it often becomes the single most likely continuation. The 2019 paper by Ari Holtzman and colleagues, The Curious Case of Neural Text Degeneration, named this problem: likelihood is a good training objective but, used as a decoding objective, produces text that is bland and strangely repetitive.

### Pure sampling with temperature

Draw from the full distribution after dividing logits by a temperature. In the fair, everyone is in the drum, and the redistribution rule sets how lopsided the ticket counts are.

You would pick a temperature near one for open-ended writing, brainstorming, generating varied synthetic data, or anywhere you want different outputs across calls. Lower values, somewhere between zero and one half, suit factual answers and code, where you still want the occasional alternative phrasing. The cost of pure sampling is the long tail. With a hundred thousand long shots each holding a sliver of a ticket, the chance that at least one of them wins at some point in a long answer is substantial, and one bad token can derail what follows. High temperature makes this much worse. That is the reason the filters below exist.

### Top-k

Keep only the k most likely tokens, then sample among them. It was popularised by story-generation work from Facebook researchers in 2018. In the fair, only the top k ticket holders are allowed in the drum.

It is cheap and cuts the tail. You would pick it as a simple safety rail, commonly with k somewhere in the tens. Its cost is that k is fixed while the shape of the distribution is not. When the model is confident, the top two tokens might hold nearly all the probability, so a k of fifty lets in forty-eight tokens that should never win. When the model is unsure, say choosing among many reasonable adjectives, a k of fifty might cut off good options. The right number of candidates changes at every step, and top-k cannot see that.

### Top-p, or nucleus sampling

Sort tokens from most to least likely, keep adding them until their probabilities sum to at least p, and sample only among those. This is the method introduced in the 2019 degeneration paper, which called the kept set the nucleus. In the fair, the biggest holders enter one by one until the drum holds, say, ninety percent of all tickets, and the rest are turned away.

It adapts to the distribution. When the model is confident, the nucleus might be one or two tokens. When it is unsure, the nucleus widens to dozens. You would pick it as the general default for open-ended text, with p often around nine tenths. Its cost is an interaction with temperature. Top-p is applied after temperature, so at a high temperature the flattened distribution needs many more tokens to reach ninety percent, and the nucleus fills with junk. Many providers advise adjusting temperature or top-p, not both, because their effects compound.

### Min-p

Keep every token whose probability is at least some fraction of the top token's probability, and sample among those. It was proposed in a 2024 paper, Turning Up the Heat, by Minh Nguyen and colleagues, and has been adopted in open-source frameworks including Hugging Face Transformers and vLLM. In the fair, anyone holding less than, say, a tenth as many tickets as the favourite is turned away.

The mechanism ties the cutoff to the model's confidence. If the favourite holds ninety percent, the bar is nine percent, so almost everything else is removed. If the favourite holds only ten percent, the bar falls to one percent, and many options stay. The authors argue this holds up better than top-p at high temperatures, which is exactly where top-p lets junk in. You would pick it when you want creative, high-temperature output without incoherence, mostly in self-hosted setups since hosted APIs often do not expose it. Its cost is another parameter to tune, and less support on commercial APIs.

### Penalties, biases and stop sequences

These edit logits or end the loop rather than choosing among survivors. A repetition penalty divides or lowers the logits of tokens already in the output. Frequency and presence penalties, as exposed on some APIs, subtract an amount from a token's logit that grows with how often it has appeared, or that applies once it has appeared at all. A logit bias adds or subtracts a fixed amount for specific tokens, which can ban a token entirely. Stop sequences end generation when a given string appears. In the fair, these are stewards who adjust ticket counts before the redistribution, and a bell that ends the fair early.

You would pick penalties to break loops in long free text, and logit bias to forbid specific tokens. The costs are real. A repetition penalty cannot tell a lazy repeat from a necessary one, so it can hurt code and structured data, where the same variable names, brackets and keys must repeat. Logit bias works on tokens, not words, so banning a word means banning every token it can be split into, which can have surprising side effects; the tokenization doc in this folder covers why tokens are not words.

### Beam search

Keep several partial outputs at once, say four, called beams. At each step, extend every beam with its most likely next tokens, score every extension by its total log probability so far, and keep only the best four overall. At the end, return the highest-scoring complete sequence.

The raffle drum does not fit this well. A better picture is four scribes each writing a draft, and after every word, an editor looks at all the possible next words across all four drafts, keeps the four best-scoring drafts, and throws the rest away. It is a search for the most probable whole sequence, not a draw.

Beam search was the standard for machine translation and speech recognition, where there is roughly one correct output and finding the most likely whole sentence matters. For open-ended chat and writing, it tends to produce generic and repetitive text, for the same reason greedy does, only more so, because it is even better at finding high-likelihood bland sequences. It also costs several times the compute, since it runs several sequences. Hosted chat APIs generally do not offer it. You would pick it today mostly in narrow sequence-to-sequence tasks with a self-hosted model.

### Constrained decoding

At every step, compute which tokens are legal under a grammar, such as a JSON schema, a regular expression or a list of allowed labels, and set every other token's logit to minus infinity before sampling. In the fair, the steward tears up every ticket that would break the rules.

The engineering challenge is speed. Checking a hundred thousand tokens against a grammar at every step is expensive. Systems like Outlines and XGrammar precompute as much as possible. XGrammar, from researchers at Carnegie Mellon and collaborators in 2024, represents the grammar as a pushdown automaton, which is a state machine with a stack for tracking nested structure like brackets. It observed that for most tokens, legality can be decided from the current state alone and cached, and only a small set of tokens need the full stack checked at runtime; for Llama three point one with a JSON grammar, the paper reports about one thousand one hundred such tokens out of about one hundred and twenty-eight thousand. It also computes the mask on the processor while the graphics card runs the model, so the overhead is mostly hidden.

You would pick constrained decoding any time output must parse: tool calls, extraction, classification into fixed labels. Most hosted providers now offer it as structured outputs. Its cost is subtle. The mask forces the model onto a legal path, but if the model wanted to go somewhere illegal, the forced path may be one it considered unlikely, and the content can get worse even as the format gets perfect. Schema design matters, for example putting a reasoning field before the answer field. All of this has its own doc on structured outputs and tool calling in the building folder.

### Determinism, and why temperature zero is not enough

In principle, greedy decoding with the same weights and the same input gives the same output every time. In practice, on hosted services and many self-hosted servers, it does not. The usual explanation is that floating-point arithmetic is not associative, meaning adding the same numbers in a different order can give slightly different results, and graphics cards run many additions in parallel.

A September 2025 post from Thinking Machines Lab, titled Defeating Nondeterminism in LLM Inference, argued that this is only part of the story. The key cause, they found, is that the numerical kernels inside a serving engine are not batch-invariant: the result for your request depends slightly on how many other requests happened to be batched with it, because the kernels choose different ways of splitting the work at different batch sizes. Since server load changes constantly, so does the batch size, so the logits for your request wobble. When two tokens are nearly tied, a wobble in the last decimal places flips which one is on top, and from that token on, the outputs diverge. In their experiment, as reported in coverage of the post, a large Qwen three model given the same prompt one thousand times at temperature zero produced eighty distinct completions, all identical for the first hundred or so tokens and then splitting at a near-tie. They released batch-invariant kernels that made outputs identical, at a real speed cost in their unoptimised version.

In the fair, the draw is not the problem. The ticket counting machine itself gives slightly different counts depending on how many other fairs it is counting for at the same time, and when two holders are nearly tied, the winner flips.

You would care about this when you need reproducibility: regression tests on prompts, debugging a production trace, or reinforcement learning where the sampler and trainer must agree. The practical responses are to test on behaviour and not exact strings, to record seeds and log probabilities, and, if you self-host and truly need bit-identical outputs, to use batch-invariant kernels and accept the throughput cost.

### Sampling in reasoning models and speculative decoding

Two newer developments change what the knobs mean. First, reasoning models generate long hidden or visible chains of thought before answering. As of 2026, several providers restrict sampling settings on these models; for example, developers report that OpenAI's GPT-five reasoning models reject custom top-p and accept only the default temperature. The reasoning is that these models were trained with a particular sampler and depend on it to explore during thinking. Reasoning models have their own doc in the reasoning folder.

Second, speculative decoding makes generation faster by having a small draft model guess several tokens and the big model check them in one pass. Its acceptance rule is designed so that the final output follows exactly the same distribution as sampling from the big model alone, so your temperature and filters still mean what they meant. It has its own doc in the inference folder.

## What to do with this, and when to ignore it

The defaults to reach for. For classification, extraction, routing and tool calling, use a temperature of zero or close to it, and use constrained decoding so invalid output is impossible. For code and factual answers, a low temperature, somewhere up to about one half, with top-p around nine tenths, is a sensible starting point. For creative writing, brainstorming and synthetic data, use a temperature near one with top-p or, if available, min-p. For reasoning models, leave sampling at the provider's defaults.

Change one knob at a time. Temperature and top-p interact, so moving both at once makes it hard to tell which helped. Set them in your eval harness to exactly what production uses, and record them in your traces, because an eval at one setting says little about behaviour at another; the doc on observability and tracing in the quality folder covers capturing this.

Use log probabilities as a tool. When an API exposes them, the probability of a label token is a direct readout of the model's uncertainty for that decision, cheap to log and useful for routing uncertain cases to a human or a bigger model. It beats asking the model to rate its own confidence in words.

When to ignore this. If your output is wrong at temperature zero, decoding is not the problem; the model ranked the wrong answer highest, and you need a better prompt, better context or a better model. Do not spend days tuning top-k for a hosted chat feature where the provider's defaults are already reasonable. And do not treat nondeterminism as a bug to hunt unless you have a concrete need for bit-identical output; for most product work, the fix is tests that check meaning rather than exact text.

## Scenarios where this pays off

### Labels that are not on the list

Symptom: a classification step occasionally returns a label outside the allowed set, or wraps valid JSON in extra prose. Underneath, sampling at a default temperature occasionally draws low-probability tokens on ambiguous inputs, and once drawn, later tokens follow the bent path. The fix is temperature zero plus constrained decoding with an enum of labels, and logging the label's log probability so ambiguous tickets can be routed to review.

### The agent loops on the same tool call

Symptom: a LangGraph agent calls the same search tool with the same query five times in a row. Underneath, at low temperature the most likely next action after a certain history is to repeat the last action, and greedy-style decoding keeps picking it; each repetition makes repeating again even more likely. The fix is mostly in the harness, not the sampler: detect repeated identical calls, inject an observation saying the result has not changed, and cap retries. A small temperature increase can break ties, but a repetition penalty is risky here because tool names and argument keys legitimately repeat.

### The regression test flakes

Symptom: a prompt regression test that compares exact output strings fails about one run in twenty, even at temperature zero with a fixed seed. Underneath, the hosted model's logits wobble with server batch size, and when two tokens are near-tied, the top one flips, so outputs diverge from that point. The fix is to assert on parsed structure or on a judged property, not exact text, to log log probabilities so near-ties are visible, and, if you self-host and need exact replay, to run batch-invariant kernels.

### Creative output turns to word salad

Symptom: a marketing copy feature with temperature raised to one point five starts producing sentences that drift into nonsense halfway through. Underneath, high temperature flattens the distribution so the long tail gains real probability, and top-p at nine tenths, applied after temperature, now admits hundreds of tokens. The fix is to lower temperature toward one, tighten top-p, or switch to min-p if your serving stack supports it, since min-p's cutoff rises with the favourite's probability.

### Structured output is valid but worse

Symptom: after turning on strict schema mode, parse errors drop to zero but the quality of extracted fields gets noticeably worse. Underneath, the mask forces tokens the model did not favour, for example forcing the answer field first so the model commits before it has reasoned. The fix is schema design: add a reasoning or evidence field before the answer field, avoid overly tight patterns that fight natural phrasing, and evaluate content quality separately from validity.

## Questions to answer out loud

What does temperature actually do to the distribution, mechanically?

Pause and answer.

It divides every logit by the temperature before the softmax. Because softmax exponentiates logits, dividing by a number below one widens the gaps and concentrates probability on the top tokens, while dividing by a number above one narrows the gaps and spreads probability into the tail. As temperature approaches zero, the top token's probability approaches one, which is greedy decoding.

Why is top-p generally preferred over top-k?

Pause and answer.

Top-k keeps a fixed number of tokens regardless of the distribution's shape, so it lets in junk when the model is confident and cuts good options when the model is unsure. Top-p keeps the smallest set whose probabilities sum to p, so the set shrinks when the model is confident and widens when it is not, adapting at every step.

How does min-p differ from top-p, and why does that matter at high temperature?

Pause and answer.

Min-p keeps tokens whose probability is at least a fraction of the top token's probability, so its cutoff rises and falls with the model's confidence. Top-p is applied after temperature, and at high temperature the flattened distribution needs many more tokens to reach the p threshold, so the nucleus fills with low-quality tokens; min-p's relative cutoff still removes them.

Why does greedy decoding on a hosted model sometimes give different outputs for the same input?

Pause and answer.

The logits themselves are not bit-identical across runs, because serving kernels are not batch-invariant: the arithmetic order, and so the rounding, depends on how many requests are batched together, which changes with load. When two tokens are nearly tied, a tiny wobble flips which is on top, and because decoding is sequential, the outputs diverge from that token onward.

What does constrained decoding guarantee, and what does it not?

Pause and answer.

It guarantees that every emitted token keeps the output legal under the grammar, by setting illegal tokens' logits to minus infinity before sampling, so the output always parses. It does not guarantee the content is right; if the model wanted an illegal token, the forced legal path may be one it found unlikely, which can lower quality, so field order and schema design still matter.

## The practice problem

Goal: build your own sampler from real logits and confirm you can predict exactly what each setting does.

Setup: on your laptop, load a small model such as GPT two or a small Qwen model with the Hugging Face transformers library. Pick one prompt, for example "The capital city of the country I would most like to visit is", and get the logits for the next token. Write a short Python function that takes a logit vector and applies temperature, then top-k, top-p or min-p, then samples, using only basic array operations, not the library's built-in sampler.

Before running anything, write down in a text file four predictions. First, the number of tokens that survive top-p at nine tenths with temperature one. Second, the same number at temperature one point five. Third, the number that survive min-p at one tenth with temperature one. Fourth, the probability of the single most likely token at temperature one half, as a percentage.

Then measure. Compute the survivor counts and the top-token probability exactly from the logits. Then draw two thousand samples from your sampler at temperature one with top-p at nine tenths, count how often each surviving token appears, and compare those frequencies with the exact probabilities after filtering.

Pass criteria. You pass only if all of these hold. Every token's empirical frequency over two thousand draws is within three percentage points of its exact filtered probability, which proves your sampler is correct. Your prediction of whether the top-p survivor count goes up or down from temperature one to one point five is correct. Your predicted top-token probability at temperature one half is within ten percentage points of the exact value. If any one fails, you fail, and the write-up must say which prediction was wrong and which step of the mechanism, temperature scaling, filtering order or renormalisation, you misjudged.

## The thirty-second version

The model outputs one logit per vocabulary token, and softmax exponentiates and normalises them into probabilities. Temperature divides logits before softmax: below one sharpens the distribution, above one flattens it, and zero means always take the top token. Top-k keeps a fixed number of tokens, top-p keeps the smallest set summing to p, and min-p keeps tokens above a fraction of the top token's probability, then the survivors are renormalised and one is drawn. Decoding is sequential, so one unlikely early token changes every later distribution. Constrained decoding sets illegal tokens' logits to minus infinity so output always parses, but it can force tokens the model did not favour. Temperature zero is not perfectly repeatable on shared servers, because batch-size-dependent arithmetic wobbles the logits and flips near-ties.

## Sources, for reading, not listening

- https://arxiv.org/abs/1904.09751
- https://arxiv.org/abs/2407.01082
- https://arxiv.org/html/2411.15100v3
- https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/
- https://simonwillison.net/2025/Sep/11/defeating-nondeterminism
- https://towardsdatascience.com/why-temperature-0-isnt-deterministic/
- https://community.openai.com/t/gpt-5-removed-parameters-logprob-top-p-temperature/1345768
