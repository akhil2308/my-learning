# Positions and context length

## The short version

A transformer, on its own, has no idea what order its tokens are in. Attention compares every token with every earlier token, and that comparison gives the same answer whether a word sat one place back or ten thousand places back. So every language model needs an extra ingredient that tells it where each token sits. That ingredient is called positional encoding, and the choice of how to do it decides how long a text the model can handle.

The context window is the longest input a model will accept in one go, counted in tokens. As of 2026, the big labs advertise windows from a couple of hundred thousand tokens up to around a million on some models. But there is a difference between how much a model will accept and how much it can actually use well. Models tend to use the start and the end of a long input better than the middle, and their accuracy drops as the input grows, even on easy tasks. Researchers call the first effect lost in the middle and the second context rot.

This doc explains how models learn position, why a model trained on short texts breaks on long ones, how labs stretch a model to longer windows after training, and why a bigger window does not mean the model reads all of it equally carefully. If you hold one thing, hold this: the advertised window is a limit on what fits, not a promise about what gets used.

## The problem it solves, and where you meet it

Picture this. You run a retrieval pipeline over internal policy documents. To improve recall, a teammate raises the number of retrieved chunks from eight to fifty, since the model has a window of one hundred and twenty-eight thousand tokens and fifty chunks only fill about forty thousand. Recall in the retriever goes up. Answer accuracy goes down. When you look at the failing traces, the correct chunk is in the context every time. It just tends to be somewhere around chunk twenty or thirty.

The wrong instinct is to assume the model is too weak and reach for a larger one, or to blame the retriever and tune the embedding model. The real cause has two parts. First, models trained mostly on text where the important parts are near the start or the end, and with attention patterns that favour the first tokens and the most recent ones, give less weight to the middle of a long input. Second, every extra chunk is a competitor. The softmax inside attention has to share a fixed budget across every token, and fifty chunks that look somewhat relevant split that budget far more than eight did. The correct chunk did not vanish; it was drowned.

The fix is to treat context as a scarce resource even when the window is large. Retrieve wide, then rerank and keep the best handful. Put the most relevant chunk at the start or the end, not in the middle. Strip near-duplicates. Measure answer accuracy against the number of chunks, rather than assuming more is better. Reranking and chunking have their own docs in the building folder; the point here is why the window size misled you.

This shows up everywhere you build. It is why a long-running agent gets worse after many turns and needs compaction, why a self-hosted model produces garbage past a certain length when its configuration is wrong, why needle-in-a-haystack scores look perfect while real tasks fail, and why a model advertised at a million tokens is not a substitute for retrieval.

The judgment this buys you is telling apart two failures that look identical in a trace: the information was not in the context, versus the information was in the context but the model could not use it at that position and that length. The first is a retrieval bug. The second is a layout and budget bug.

## How it works

Start with why position is missing. Inside attention, each token's query is compared with each earlier token's key by a dot product, which has its own doc on transformers and attention in the foundations folder. A dot product between two vectors depends only on the vectors themselves. If the word Priya appears at position five or at position five thousand, its key is the same vector, and so is its score. Without extra help, the model sees a bag of earlier tokens, not a sequence. It cannot tell "dog bites man" from "man bites dog" except through the causal mask, which only tells each token how many tokens came before it.

So position has to be injected. There are three broad places to put it. You can add a position signal to each token's vector at the very start, before the first block. You can add a penalty or bonus to the attention score based on how far apart two tokens are. Or you can transform the query and key vectors themselves, so that their dot product comes out different depending on their distance. Almost every modern open model uses the third approach, a method called rotary position embedding, or RoPE, published by Jianlin Su and colleagues in 2021.

Here is how RoPE works, step by step. Take a query vector with, say, one hundred and twenty-eight numbers in one attention head. Split it into sixty-four pairs. Treat each pair as a point on a flat plane, an arrow from the centre. Now rotate each arrow by an angle, and make the angle equal to the token's position times a fixed frequency for that pair. The first pair has a high frequency, so its arrow spins a large angle for every step of position. The last pair has a very low frequency, so its arrow creeps around slowly. The frequencies between them fall off geometrically, each one a fixed fraction of the one before. Do exactly the same to the key vectors.

Why rotate? Because of one property of rotations and dot products. If you rotate the query of the token at position one hundred by one hundred steps' worth of angle, and the key of the token at position ninety by ninety steps' worth, then their dot product only depends on the difference, ten steps. The absolute positions cancel. So the attention score between two tokens ends up depending on what they are and on how far apart they are, which is exactly what language needs. A verb cares that its subject is a few tokens back, not that the subject is at position four thousand and twelve.

The spread of frequencies matters. High-frequency pairs change a lot between neighbouring positions, so they let the model tell position one hundred from position one hundred and one; they are what resolves local word order. Low-frequency pairs barely change between neighbours but change meaningfully across thousands of tokens; they are what lets the model sense long distances. The slowest frequency is set by a number called the base, often written as theta. The original RoPE paper used a base of ten thousand. Llama three raised it to five hundred thousand, which slows down the slow pairs further and gives them more room before they complete a full turn.

Now the problem with length. During training, the model sees positions up to some maximum, say eight thousand tokens. For the fast pairs, that is many full turns, so every angle they can produce has been seen many times. For the slowest pairs, eight thousand tokens covers only part of one turn. If you now feed the model a text of thirty-two thousand tokens, those slow pairs are rotated to angles the model never saw during training. The attention heads that learned to read those pairs are suddenly given inputs outside their experience, and the scores they produce can be wildly off. The paper on position interpolation from Meta in 2023 showed that scores from extrapolating beyond the trained range can blow up, and in practice the model's output turns to nonsense soon after the trained length.

That is why context length is not a free setting. A model does not simply "have" a window. It has a trained range of positions, and pushing past it needs either a change to how positions map onto angles, or more training at longer lengths, and usually both.

Context extension works like this. Pick a target length, say sixteen times the original. Change the RoPE mapping so that the new longer range lands on angles the model has mostly already seen. Then continue training on long documents for a relatively short run, so the model learns to use the new range. The mapping methods differ in which frequencies they change and by how much, and that is what the types section walks through. Llama three point one is a worked example you can read in its public configuration file: the RoPE settings say the original maximum was eight thousand one hundred and ninety-two positions, a scaling factor of eight is applied with a per-frequency rule, and the maximum becomes one hundred and thirty-one thousand and seventy-two positions.

Finally, fitting a long input and using it well are two different things. Once positions are handled, a model can accept a long input without falling apart. Whether it can find and combine the right pieces across that input depends on what it was trained on, on how attention shares its budget, and on how the input is laid out. That gap is where lost in the middle and context rot live, and they are covered near the end of the types section.

Three consequences you can observe. First, a model run past its trained length without proper scaling does not degrade gently; it degrades suddenly, into repetition or gibberish. Second, a model given a long input that it can technically handle still gets less accurate as the input grows, and it gets least accurate for facts in the middle. Third, long inputs cost more than linearly in prefill time and fill memory with cached keys and values; that memory math has its own doc on prefill, decode and the key value cache, or KV cache, in the inference folder.

## The picture to hold in your head

Picture a clock with many hands, far more than three. The fastest hand sweeps around once every few seconds. The next one is a little slower, the next slower still, all the way down to a hand so slow it takes a whole day to go around once. Every token, when it enters the model, is stamped with the reading of this clock at its position. That stamp is RoPE: each pair of numbers in the query and key is one hand, and its angle is the reading of that hand.

When one token wants to know how far back another token is, it does not read the absolute time. It compares the two clock faces hand by hand and looks at the differences. The fast hands say "these two are three ticks apart." The slow hands say "these two are in roughly the same hour." Because only differences matter, the same pattern of differences means the same distance, whether it happened at nine in the morning or four in the afternoon. That is the relative-distance property.

Training on eight thousand tokens is like only ever seeing the clock between midnight and eight in the morning. The fast hands have gone around many times, so every position of theirs is familiar. But the slow day hand has only moved through a third of its dial. Show the model a text that runs to four in the afternoon, and the day hand points somewhere it has never pointed before. The model has never learned what that reading means, and its judgements about distance go haywire.

Context extension is adjusting the clock. One option is to slow the entire clock down, so a longer stretch of time fits inside the familiar morning dial. The cost is that the fast hands now move so slowly that neighbouring ticks look alike, and the model loses its sense of fine word order. A smarter option is to slow only the slow hands and leave the fast ones alone, so the fine ticks stay sharp and the day hand stays in familiar territory. That is the idea behind the better extension methods.

What the analogy gets right: position as a set of rotations at many speeds, distance as differences between readings, the failure past training length as a hand reaching an unfamiliar angle, and extension as changing the speeds.

Where it breaks. A clock tells you when something happened, not whether it matters. Lost in the middle and context rot are not clock problems. Even a model with a perfectly tuned clock can give too little attention to the middle of a long input, because attention is a shared budget and because of what the model saw in training. So carry the clock through the position methods, and switch to a different picture, which the last types sections name, for the usage problems.

## The types, from simple to deep

### Learned absolute positions

The simplest design, used by BERT and by the GPT two family, is a lookup table of position vectors, one per slot. Position zero has its own learned vector, position one has another, and so on up to a fixed maximum: five hundred and twelve for the original BERT, one thousand and twenty-four for GPT two. Each token's embedding has its position vector added to it before the first block.

In the clock picture, there is no clock at all; there is a row of numbered seats, and each seat has its own learned badge. It works well inside the trained range and is easy to implement. The cost is a hard wall: there is simply no vector for seat one thousand and twenty-five, so the model cannot go past its maximum without new training. It also learns each absolute position separately, so it has to learn that "three seats apart" means the same thing at seat ten and at seat nine hundred, which wastes capacity. You would not pick this for a new language model today.

### Sinusoidal positions

The original 2017 transformer used a fixed formula instead of a table. Each position gets a vector made of sine and cosine waves at many frequencies, fast to slow, and that vector is added to the token embedding. Nothing is learned.

This is the same many-handed clock as RoPE, but the reading is written onto the token once at the start, rather than built into every query and key comparison. The advantage over a table is that any position has a value, and the authors hoped the model would extrapolate. In practice, models trained this way still did poorly past their trained length, because the signal is mixed into the token's content and every later block has to learn to pull it back out. It is mostly of historical interest now, but it is the ancestor of RoPE's frequency spread.

### Relative position biases and ALiBi

A different family skips the clock and adds a number directly to the attention score based on distance. The best-known is attention with linear biases, or ALiBi, published by Ofir Press and colleagues in 2021. Before the softmax, each score gets a penalty proportional to how far back the key is, with a different slope per head. Some heads have steep slopes and effectively look only nearby; others have gentle slopes and can look far.

In the picture, there is no clock; there is a rule that voices from further away sound quieter, and some listeners are more hard of hearing than others. The paper showed that a one point three billion parameter model trained on inputs of one thousand and twenty-four tokens could run on inputs of two thousand and forty-eight and match a model trained on the longer length, while training about eleven percent faster. The cost is a built-in recency bias: distant tokens are always penalised, so tasks that need a precise fact from far back are harder. ALiBi saw use in some open models in 2022 and 2023, but RoPE won out in most model families.

### Rotary position embedding

This is the default in most open-weight models, including the Llama, Qwen, Mistral and DeepSeek families. The mechanism is the one described in the how-it-works section: rotate pairs of query and key numbers by position times a frequency, so attention scores depend on relative distance. It adds no parameters and little compute.

You pick it because it gives clean relative position, works with the key value cache since each key is rotated once at its own position and never again, and, most importantly, has a clear lever for extension: the frequencies. Its cost is the failure past training length described above, which is why all the extension methods below exist. The RoFormer paper also showed that RoPE has a long-term decay property: on average, the dot product between a query and a key shrinks as their distance grows, which is a soft recency bias built into the math.

### Position interpolation

The first widely used extension method for RoPE came from Meta researchers in 2023. Instead of letting positions run past the trained range, divide every position by the extension factor before computing the angles. To go from two thousand to thirty-two thousand tokens, position thirty-two thousand is treated as position two thousand, position sixteen thousand as position one thousand, and so on. Every angle now lands inside the trained range. The paper extended Llama models from seven to sixty-five billion parameters to windows of thirty-two thousand seven hundred and sixty-eight tokens with fewer than one thousand steps of fine-tuning.

In the clock picture, this is slowing the whole clock down by the same factor. The slow hands stay on familiar ground, which fixes the blow-up. The cost is that the fast hands slow down too, so two neighbouring tokens now differ by only a fraction of a tick on the fast hands. Local word order gets blurrier, and the model needs fine-tuning to relearn fine distinctions. The larger the factor, the worse this gets.

### Frequency-aware scaling, NTK and YaRN

The next step came from the open-source community in 2023 and was written up as a paper called YaRN, by Bowen Peng and colleagues. The insight was that different frequencies need different treatment. High-frequency pairs already go around many times inside the trained range, so they never see an unfamiliar angle and should be left alone. Low-frequency pairs are the ones that overflow, so they should be interpolated. In between, blend the two.

The first version of this idea, called NTK-aware scaling after the neural tangent kernel, a theory of how networks learn different frequencies, simply raised the RoPE base, which slows the slow pairs a lot and the fast pairs hardly at all. YaRN made the blend explicit, with a ramp that leaves fast pairs untouched, fully interpolates slow pairs and mixes the middle, and it added a small adjustment to the attention temperature so that scores do not become too flat at long lengths. The paper reports that YaRN reaches long windows with about ten times fewer training tokens and two and a half times fewer training steps than earlier methods. Llama three point one's own scaling rule, which its configuration file labels with the name llama three, is in the same family: a per-frequency scheme with a factor of eight, taking the model from eight thousand one hundred and ninety-two positions to one hundred and thirty-one thousand and seventy-two.

In the clock picture, this is slowing only the slow hands and leaving the second hand alone. You would pick a method like this whenever you extend a RoPE model, and if you self-host, you will meet it as a block of RoPE scaling settings in the model's configuration. The cost is that it still needs a training run on long data to work well; without that, the model technically accepts long inputs but uses them poorly. And if your serving software ignores the scaling block, the model silently runs with the wrong clock and falls apart past the original length.

### Long-context training

None of the mapping tricks teach a model to use a long window; they only stop positions from breaking it. The using part comes from continued training on long documents, often called long-context pretraining or mid-training, where the model sees books, long codebases and synthetic tasks that force it to connect information far apart. Labs generally do this in stages, raising the length step by step, because attention cost grows with the square of length and the longest runs are expensive. Pretraining itself has its own doc in the training folder.

This is the stage that decides the gap between advertised and effective context. Natural text rarely requires connecting a fact on page three to a question on page three hundred, so labs increasingly add synthetic long-range tasks. The cost is compute and, if done carelessly, a loss of quality on short tasks, which is why labs mix short data back in.

### Sliding windows, chunked attention and attention sinks

Another family limits how far each token looks. In sliding window attention, each token attends only to the last few thousand tokens. Stacked over many layers, information can still flow further, one window at a time, but each layer's reach is short. Mistral's first seven billion model used this. Chunked attention, used in some Llama four layers, splits the input into fixed blocks and lets tokens attend only within their own block.

A 2023 paper from MIT and Meta researchers, called Efficient Streaming Language Models with Attention Sinks, found something surprising about windows. If you simply drop old tokens from a window, a model trained with full attention collapses, because it had learned to park a large share of attention on the very first few tokens, whatever they contain. Those tokens act as a sink, a place to put attention when nothing in particular is relevant, since softmax weights must sum to one. Keeping the first few tokens in the cache forever, alongside a sliding window of recent ones, restored quality and let models stream for millions of tokens without retraining.

In the clock picture, a sliding window is a listener who only hears the last few minutes, plus, thanks to the sink finding, a permanent note of what was said at midnight. The sink finding also explains part of why the start of a prompt gets outsized attention. The cost is that facts outside the window are only reachable indirectly, which is weak for precise recall. These designs have their own doc on efficient attention and hybrid models in the architectures folder.

### No positional encoding, and hybrids

The most surprising variant uses no positional encoding at all in some layers, called NoPE. It works at all because the causal mask already leaks order: a token at position one thousand attends over one thousand earlier tokens, a token at position ten over ten, and the model can learn to read that difference. Research in 2023 and after found that NoPE layers can generalise to longer lengths better than RoPE layers in some settings, because there is no clock to overflow.

Llama four, released by Meta in April 2025, made this a design choice. According to Hugging Face's release write-up, three of every four layers use RoPE with chunked attention over blocks of eight thousand one hundred and ninety-two tokens, and every fourth layer uses NoPE with full causal attention across the whole input, plus a scaled softmax on those layers that Meta calls temperature tuning. Meta calls the combination interleaved RoPE, or iRoPE, and advertised a window of ten million tokens for the Scout model. In the clock picture, most floors of the building have a clock and listen locally, and every fourth floor has no clock but hears everyone.

The cost is complexity and uncertain real-world reach. An advertised window of ten million tokens says what fits; independent long-context tests have generally found effective use falls well short of advertised sizes, as the next sections describe.

### Lost in the middle

Now leave the clock. A 2023 paper by Nelson Liu and colleagues at Stanford tested models on multi-document question answering and on a synthetic key-value lookup, moving the relevant document to different positions. Accuracy was highest when the relevant information was at the start or the end of the input and dropped significantly when it was in the middle, even for models built for long context.

The best picture for this is a long meeting. People remember how it opened and what was said just now, and the middle blurs. The mechanisms are several, and they stack. Attention sinks and instruction-following habits pull weight toward the start. RoPE's long-term decay and local attention patterns pull weight toward recent tokens. And training data rarely makes the model depend on something buried in the middle of a long input. Later models have reduced the effect, but it remains a good default assumption. The cost of ignoring it is the retrieval failure in the opening story.

### Context rot and effective context

The broader effect is that quality drops as input grows, regardless of position. Three sets of findings are worth knowing. RULER, from NVIDIA researchers in 2024, tested seventeen models that all claimed windows of at least thirty-two thousand tokens, on thirteen tasks including multi-hop tracing and aggregation, and found only about half kept satisfactory performance at thirty-two thousand. NoLiMa, from 2025, removed literal word overlap between the question and the needle, so the model had to make a connection rather than spot matching words; of thirteen models claiming at least one hundred and twenty-eight thousand tokens, eleven fell below half of their short-input score by thirty-two thousand tokens, and even GPT-four-o dropped from about ninety-nine percent to about seventy percent. Chroma's Context Rot report, from July 2025, tested eighteen models and found that accuracy fell with length even on a task as simple as copying repeated words, that distractors hurt more as length grew, and, counterintuitively, that models did worse when the surrounding text was a coherent essay than when its sentences were shuffled.

The picture here is a desk that gets more cluttered. Everything you need is on it, but each extra sheet makes the right one harder to pick out, and sheets that look similar to the right one are the worst clutter of all. The mechanism underneath is that softmax attention shares a fixed budget, so every added token competes, and similar tokens compete hardest; plus the training data point above. This is the reason long-context models have not replaced retrieval, and the reason context engineering, which has its own doc in the building folder, is a discipline. As of late 2026, frontier labs compete on how reliably models use long windows, not only on how big the windows are, and measured reliability varies a lot by model and task.

## What to do with this, and when to ignore it

The first default: treat the advertised window as a ceiling, and find your own effective window. For any model you depend on, run a quick test on your own data, with your own question style, at a few lengths and positions. The number where accuracy starts to fall is the number you design around.

Second default: spend context like money. Retrieve wide, rerank, and keep only what is needed. For agents, compact or summarise old turns and isolate sub-agents so each sees only its slice; that has its own doc on harness engineering in the agents folder. Shorter context is cheaper, faster and usually more accurate.

Third default: lay out long inputs for the way models read. Put the task instructions and the most important material at the start or the end. Repeat critical instructions just before the generation point. Give every chunk a clear label, so the model's query has a distinctive key to find.

Fourth default, for self-hosting: respect the RoPE scaling block. Check that your inference server reads it, that the maximum length you serve matches what the model was trained to, and that any extension you apply comes with long-context training. A model pushed past its trained length by editing a number in the configuration file, with no training, will break.

When to ignore this. If your prompts stay under a few thousand tokens, positional encoding is invisible and you can forget all of it. You do not need to choose between RoPE and ALiBi unless you are pretraining a model. And do not over-correct: for whole-document tasks like summarising one contract or reviewing one long file, putting the full document in a long-context model often beats chopping it into retrieved pieces, because retrieval can miss cross-references. The rule is to measure, not to assume that either long context or retrieval always wins; that comparison has its own doc on advanced RAG in the building folder.

## Scenarios where this pays off

### More chunks, worse answers

Symptom: raising the number of retrieved chunks improves retriever recall but lowers final answer accuracy, and failing traces show the correct chunk was present. Underneath, the right chunk sits in the middle where attention is weakest, and many plausible chunks compete for the same softmax budget. The fix is to rerank and keep the top few, put the strongest chunk first or last, remove near-duplicates, and plot accuracy against chunk count to find the sweet spot.

### The agent gets dumber as the conversation gets longer

Symptom: a LangGraph supervisor agent handles its first ten tool calls well, then starts repeating tools, forgetting constraints from the start and contradicting earlier results. Underneath, the context has grown to tens of thousands of tokens of tool output, so context rot and lost in the middle are both in play: the original instructions are now far away and buried under similar-looking results. The fix is compaction, summarising old tool results into a short state block, restating the goal and constraints near the end of the context, and handing large sub-tasks to sub-agents with fresh, small contexts.

### The self-hosted model turns to gibberish past eight thousand tokens

Symptom: a Llama three point one model served on your Kubernetes cluster is fine on short inputs, but on long documents it repeats phrases or produces nonsense, starting abruptly around eight thousand tokens. Underneath, the serving stack is ignoring the RoPE scaling settings, so positions past the original eight thousand one hundred and ninety-two map to angles the model never saw. The fix is to use a server version that supports the model's rope type, confirm the configuration is read, and add a long-input regression test to your deployment pipeline.

### It passes the needle test and fails the real task

Symptom: a vendor's model scores near perfectly on needle-in-a-haystack at a million tokens, but on your task, which needs combining three facts spread across a long audit log, it misses often. Underneath, needle tests reward spotting a literal match, which attention does well, while your task needs multi-hop linking, and benchmarks like RULER and NoLiMa show that kind of task degrades much earlier. The fix is to build an eval from your own task at several lengths, and to pre-process: filter the log to relevant events before the model sees it.

### The instructions get ignored on long inputs only

Symptom: an output format rule in the system prompt is followed for short user inputs and dropped for long pasted documents. Underneath, the rule is at the far start, a long block of similar-looking text sits between it and the generation point, and its share of attention has shrunk. The fix is to restate the format rule after the document, just before the model answers, and to use structured output where possible; that has its own doc on structured outputs in the building folder.

## Questions to answer out loud

Why does a transformer need positional encoding at all?

Pause and answer.

Attention scores are dot products between queries and keys, and a dot product depends only on the two vectors, not on where the tokens sit. Without a position signal, the same word at any position gives the same key and the same score, so the model sees an unordered set, apart from the weak hint that the causal mask gives about how many tokens came before.

How does RoPE make attention depend on relative distance?

Pause and answer.

It splits each query and key into pairs and rotates each pair by an angle equal to position times a per-pair frequency. The dot product of two rotated vectors depends on the difference of their rotation angles, so the absolute positions cancel and only the distance between the two tokens remains.

Why does a RoPE model break past its trained length, and why do the slow frequencies matter most?

Pause and answer.

The fast-rotating pairs complete many full turns inside the trained range, so every angle they can produce has been seen. The slow pairs cover only part of a turn during training, so past the trained length they reach angles the model never learned to read, and attention scores go out of distribution. That is why frequency-aware methods like YaRN interpolate the slow pairs and leave the fast ones alone.

What is the difference between position interpolation and YaRN?

Pause and answer.

Position interpolation divides every position by the extension factor, which keeps the slow pairs in range but also slows the fast pairs, blurring local word order. YaRN treats frequencies differently: it leaves high frequencies untouched, fully interpolates low ones, blends the middle, and adjusts the attention temperature, so it keeps local resolution and needs less training to extend.

Why can a model with a million-token window still miss a fact in the middle of a forty-thousand-token prompt?

Pause and answer.

The window only says what fits without the positions breaking. Use depends on attention and training: softmax shares a fixed budget, so more tokens and especially similar-looking tokens dilute the weight on the right one; attention sinks and recency effects pull weight to the start and end; and training data rarely requires using facts buried in the middle. That is lost in the middle and context rot, and it is measured separately from the advertised window.

## The practice problem

Goal: find the effective context of a small local model and test whether your intuition about position and distractors is right.

Setup: pick a small instruct model with a stated context of at least sixteen thousand tokens that runs on your laptop through Ollama or the Hugging Face transformers library. Build a haystack from plain filler text, such as a public-domain book. Write ten needle facts of the form "the access code for the Pune warehouse is a particular six-letter word," each with a matching question. Insert one needle at five depths, the start, one quarter, halfway, three quarters and the end, and at three total lengths, two thousand, eight thousand and sixteen thousand tokens. Score an answer as correct only if it contains the exact word. Then build a distractor variant at sixteen thousand tokens and halfway depth, where three similar false facts about other warehouses are also inserted.

Before running anything, write down in a text file four predictions: the depth that will score worst at sixteen thousand tokens; the accuracy at sixteen thousand tokens and halfway depth, as a percentage; the accuracy at two thousand tokens and halfway depth; and how many percentage points the distractors will cost.

Then run all ten needles in every cell, with temperature set to zero, and record accuracy per cell.

Pass criteria. You pass only if all of these hold. Your predicted worst depth at sixteen thousand tokens is the one that actually scored worst, or tied for worst. Your predicted accuracy at sixteen thousand tokens and halfway depth is within twenty percentage points of the measured value. Your predicted distractor cost is within fifteen percentage points of the measured cost. If any one fails, you fail, and the write-up must say which prediction missed and which mechanism, position bias, dilution or distractor similarity, you misjudged.

## The thirty-second version

Attention scores are dot products, which ignore order, so position must be added separately. Most modern models use RoPE, which rotates pairs of query and key numbers by position times a frequency, so scores depend on relative distance. Slow-rotating pairs only cover part of a turn during training, so past the trained length they hit unfamiliar angles and the model breaks. Extension methods remap positions, with YaRN and the Llama three point one rule slowing only the slow frequencies, and then continued training on long documents teaches the model to use the new range. Fitting a long input is not the same as using it: softmax shares a fixed budget, so accuracy falls as input grows and is weakest in the middle. Treat the advertised window as a ceiling, measure your effective window, and spend context sparingly.

## Sources, for reading, not listening

- https://arxiv.org/abs/2104.09864
- https://arxiv.org/abs/2108.12409
- https://arxiv.org/abs/2306.15595v2
- https://arxiv.org/abs/2309.00071
- https://arxiv.org/abs/2309.17453v4
- https://arxiv.org/abs/2307.03172v3
- https://arxiv.org/abs/2404.06654v2
- https://arxiv.org/abs/2502.05167
- https://www.trychroma.com/research/context-rot
- https://huggingface.co/blog/llama4-release
- https://huggingface.co/allenai/llama-3.1-tulu-2-8b/raw/127f6803ee5674c44d9536e0226a8f3e473c8330/config.json
- https://yage.ai/share/long-context-benchmark-en-20260315.html
