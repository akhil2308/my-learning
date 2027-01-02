# Speculative decoding

## The short version

A language model writes one token at a time, and each token costs a full trip through the model. Speculative decoding is a trick that lets the model produce several tokens for roughly the price of one trip. A cheap helper guesses the next few tokens quickly. The big model then checks all those guesses in a single pass. Every guess it agrees with is kept for free. At the first guess it disagrees with, it throws the rest away and writes its own token instead.

The surprising part is that this changes nothing about the answer. Done correctly, the output follows exactly the same probabilities the big model alone would have produced. You are not trading quality for speed. You are using hardware that was sitting idle.

It works because of a fact from the prefill and decode doc: when a model writes one token, the GPU spends most of its time moving the model's weights out of memory, not doing arithmetic. Checking five tokens at once costs about the same memory traffic as writing one. So if the helper's guesses are right often enough, you get several tokens per trip instead of one, and the user sees text stream two or three times faster.

## The problem it solves, and where you meet it

Picture this. Your platform has a code assistant agent that rewrites files: a user asks for a refactor, the agent reads a four hundred line Python file, and writes back the whole file with a few functions changed. It runs on a self-hosted open-weight model of around seventy billion parameters, served with vLLM across two GPUs. Traffic is modest, a few dozen active users at peak. Users say the rewrite feels slow: the text streams at a steady pace, but a full file takes close to a minute.

Your first instinct is to look at the serving layer. You try raising the batch size, but traffic is low, so batches are already small and there is nothing to batch. You consider adding GPUs, but tensor parallelism across more cards helps each step only a little, and the cost doubles. You consider switching to a smaller model, but the smaller model makes mistakes in the refactor. The tokens per second for a single user is stuck near the limit set by memory bandwidth, the weights divided by how fast the card can read them, which 04-inference/01_prefill_decode_and_the_kv_cache.md works through.

The real cause is that each output token needs its own full read of the weights, and at low traffic there are not enough users to share that read. The arithmetic units sit idle most of every step. And here is the observation that unlocks it: most of the file the agent writes back is a copy of the file it just read. The big model is spending a full, expensive step to produce tokens that could be predicted by simply looking them up in the prompt.

The fix is speculative decoding. Turn on a lookup-based drafter that proposes the next several tokens by matching the recent output against the prompt. For a file rewrite, long runs of guesses are correct, and each step of the big model now confirms many tokens at once. For other traffic, where copying does not help, add a small trained draft head such as an EAGLE head. The output is unchanged; the stream is faster.

You meet this across the industry. Hosted providers use speculative decoding behind the scenes, which is one reason output speed for the same model can differ a lot between providers. vLLM, SGLang and TensorRT-LLM all support several flavours of it. Some open models, starting with DeepSeek V three, ship with extra prediction layers trained in so that the model can draft for itself. And code editors that offer a fast apply or predicted outputs feature are using the copy-heavy version of the same idea.

The judgment this buys is telling apart two situations that look the same from the dashboard: a deployment where single-user speed is low because the GPU is idle and waiting on memory, which speculation can fix, and a deployment where it is low because the GPU is already full of other users' work, where speculation adds load and can make things worse.

## How it works

Step one is the core asymmetry. During decode, producing one token means reading every weight from memory and doing about two operations per weight. The GPU could do hundreds of operations in the time it takes to move each byte. Now ask: what if instead of one new token, the model processed five tokens in this step? It would read the same weights once and multiply them against five vectors instead of one. The step time barely changes, because the step was limited by the read, not the arithmetic. This is exactly how prefill processes a whole prompt in one pass. The catch is that during decode we do not know the next five tokens yet. That is what the guesser is for.

Step two is drafting. A cheap source of guesses, called the drafter, proposes the next few tokens, typically somewhere between two and eight. The drafter can be a tiny separate model, a few extra layers bolted onto the big model, or no model at all, just a lookup in the text so far. What matters is that drafting these tokens is much cheaper than running the big model, which is called the target model, once per token.

Step three is verification. The target model takes the current sequence plus all the draft tokens and runs one forward pass over them together, the same way it runs prefill. Because of causal masking, the output at each position only depends on tokens before it. So this single pass gives the target's own probability distribution for the next token at every draft position: what it would have predicted after the real prefix, after the prefix plus draft token one, after the prefix plus draft tokens one and two, and so on. One pass, several predictions.

Step four is acceptance, for the simple case of greedy decoding, where the model always picks its single most likely token. Walk along the drafts in order. If the target's top choice at position one equals draft token one, accept it and move on. Keep going until the first position where they differ. At that position, throw away the draft token and everything after it, and use the target's own top choice instead. So every verification step produces at least one token, the target's own, and at best all the drafts plus one extra token the target predicted after the last draft. The result is identical, token for token, to what greedy decoding with the target alone would have produced.

Step five is acceptance when sampling, with temperature above zero. Now the target does not have one right answer; it has a distribution. The rule, from the 2022 Google paper by Leviathan and colleagues and the 2023 DeepMind paper by Chen and colleagues, is a form of rejection sampling. For each draft token, compare the probability the target gives it with the probability the drafter gave it. If the target likes it at least as much as the drafter did, always accept. If the target likes it less, accept with probability equal to the target's probability divided by the drafter's. If it is rejected, sample a replacement from a corrected distribution: the target's probabilities minus the drafter's, with anything negative set to zero, renormalised. The proof in those papers shows that the tokens you end up with are distributed exactly as if the target had sampled them itself. This is why speculative decoding is called lossless. The Leviathan paper reported two to three times faster generation on the T five XXL model with identical outputs, and the Chen paper reported two to two and a half times faster decoding on the seventy billion parameter Chinchilla model.

Step six is the cache bookkeeping. During verification the target writes keys and values into its KV cache for every draft position. When some drafts are rejected, the cache entries for those positions are simply discarded, by moving the cache's length pointer back. Nothing else needs undoing. With paged memory, covered in 04-inference/02_serving_at_scale.md, this is cheap.

Step seven is the arithmetic of the speedup. Call the chance that the target accepts any single draft token the acceptance rate. If the drafter proposes four tokens and the acceptance rate is eighty percent, the expected number of tokens produced per target pass works out to about three point three six. The formula from the Leviathan paper is one minus the acceptance rate raised to the power of the draft length plus one, all divided by one minus the acceptance rate. Intuitively, the first draft is accepted eighty percent of the time, the first two about sixty-four percent, the first three about fifty-one percent, and so on, plus the one bonus token you always get. If the acceptance rate drops to fifty percent, the same four drafts yield only about one point nine four tokens per pass.

The real speedup is that number divided by how much more expensive each step became. A speculative step costs one target pass, slightly slower than a normal decode step because it processes several positions, plus the cost of drafting. So a drafter that is accurate but slow can lose, and a drafter that is fast but often wrong can lose too. The sweet spot is a drafter that is nearly free and right most of the time on your kind of text.

Step eight is the condition that makes all of this work: spare compute. The whole argument rests on the GPU having idle arithmetic during decode. At low batch sizes, that is true. As the batch grows, the GPU's arithmetic fills up with other users' tokens, the step stops being limited by memory, and verifying extra draft positions starts to cost real time. Rejected drafts are pure waste of that compute. This is why vLLM's documentation describes speculative decoding as a tool for reducing inter-token latency in medium to low traffic, memory-bound workloads. At high traffic, the gain shrinks and can reverse.

## The picture to hold in your head

Go back to the translator from the prefill and decode doc, with the heavy reference binder on a shelf across the room. For every word of the translation, the translator has to walk to the shelf, carry the binder back, flip through it, write one word, and walk it back. The walk is the bottleneck. Their brain is idle most of the time.

Now give the translator an apprentice. The apprentice sits at the desk with a small pocket phrasebook, and while the translator is walking, the apprentice quickly pencils in a guess at the next four words. The phrasebook is the drafter. It is small enough to keep in a pocket, so guessing costs almost nothing.

When the translator returns with the binder, they do not write a word yet. They read the apprentice's four pencilled words in one sitting, checking each one against the binder while it is open on the desk. That is verification. Reading four pencilled words with the binder already open costs barely more than writing one word, because the expensive part was the walk.

The translator accepts pencilled words from the left until the first one they would not have chosen. They ink over the accepted ones, erase that wrong word and everything after it, and write their own word in its place. That is acceptance. If all four were good, they also write one more word of their own before walking the binder back, which is the bonus token. So each walk now produces between one and five words instead of exactly one.

The apprentice's pencilled sticky notes for rejected words get binned, which is the cache rollback.

When the translator is not picking the single best word but choosing among good options with some randomness, the rule becomes: if the master likes the apprentice's word at least as much as the apprentice did, keep it; if less, keep it only some of the time, in proportion; and if it gets rejected, the master picks a replacement, steering toward words the apprentice tends to underrate. The effect is that the final text reads as if the master wrote it alone, with exactly the master's style and variety.

Spare compute is the translator's idle brain during the walk. If the bureau is so busy that the translator is already writing words for thirty clients on every trip, their brain is no longer idle. Checking the apprentice's guesses for every client now takes real time, and every wrong guess is wasted effort. The apprentice becomes a distraction.

What the picture gets right: why checking several guesses costs about the same as writing one word, why accepted guesses are free, why the output is unchanged, why acceptance rate decides the payoff, and why a busy bureau gets less out of it.

Where it breaks: a real drafter does not work while the target is busy; most implementations draft and verify in turns, so drafting time adds to each step rather than hiding inside it, though some systems overlap them. And verification is not really reading left to right; the target computes all positions in parallel, and the left-to-right walk is only the acceptance rule applied afterwards.

## The types, from simple to deep

The variants differ almost entirely in where the guesses come from. They are ordered from the one that needs no training at all to the ones built into the model during pretraining.

### Lookup drafting: n-gram and prompt lookup

What it is: no draft model at all. The drafter takes the last few tokens generated and searches the prompt and the output so far for the same sequence. If it finds a match, it proposes the tokens that followed that match last time. This is called n-gram drafting or prompt lookup decoding. A more elaborate version, suffix decoding, builds a suffix tree over the prompt and over previous outputs, so it can propose long continuations that have appeared before, including in earlier requests.

When you pick it: whenever the output copies large parts of the input. File rewrites and code edits, RAG answers that quote documents, structured extraction that repeats field values from the source, and agents that echo tool output or repeat the same plan format every step. For those, acceptance can be very high and draft lengths long. What it costs: almost nothing, since drafting is a string search. The weakness is that on free-form text with little copying it rarely finds a match and gives little gain. vLLM's documentation rates these lookup methods as modest in gain but safe under peak traffic, because they add little load. In the picture, the apprentice has no phrasebook at all; they just notice that the sentence being translated matches one earlier in the document and copy it.

### A separate small draft model

What it is: a smaller model from the same family, for example a one billion parameter model drafting for a seventy billion parameter one. It runs autoregressively for a few tokens, then the target verifies. The two models must share a tokenizer, because draft tokens are passed to the target as token identifiers.

When you pick it: when a small sibling of your target model already exists and no trained draft head does. What it costs: the draft model's own weights and KV cache in GPU memory, and its own forward passes, one per draft token. A draft model that is a tenth the size of the target still costs a tenth of a target step per draft token, which adds up. Its acceptance rate depends on how closely its taste matches the target's, which is often worse than you would hope, because small models disagree with large ones on exactly the tokens that matter. In the picture, the apprentice carries a real but thinner binder of their own.

### Extra heads on the target: Medusa

What it is: instead of a separate model, bolt several extra output heads onto the target's final hidden state. Head one predicts the token after next, head two the one after that, and so on. All heads run in the same forward pass as the target, so drafting is nearly free. Because each head guesses independently, Medusa takes the top few candidates from each head and combines them into a small tree of possible continuations, then verifies the whole tree in one pass using an attention mask that lets each branch see only its own ancestors. This is tree attention.

When you pick it: when you can afford a short fine-tuning run for the heads. The Medusa paper, from early 2024, reported over two point two times speedup when training the heads on a frozen target, and two point three to three point six times when fine-tuning the heads and the target together. What it costs: training, and weaker guesses further out, since a head predicting three tokens ahead from one hidden state cannot see the tokens in between. Medusa also proposed a relaxed acceptance rule called typical acceptance that accepts more drafts, but that variant trades away the exact lossless guarantee. In the picture, the translator grows a few extra hands that scribble guesses while the binder is still open.

### Feature-level drafters: the EAGLE family

What it is: a single small transformer layer trained to draft using the target's own internal features rather than just tokens. The original EAGLE predicted the target's next hidden feature, then turned it into a token with the target's own output layer. Because it looks at the target's rich internal state, and at the token actually sampled, it drafts much more accurately than an independent small model. EAGLE-two added a dynamic draft tree that grows deeper where the drafter is confident and stays shallow where it is not. EAGLE-three, published in 2025, dropped feature prediction in favour of predicting tokens directly, fused features from low, middle and high layers of the target instead of only the top layer, and trained the drafter on its own multi-step guesses, which the authors call training-time test, so its accuracy does not collapse several tokens out.

When you pick it: as the default model-based drafter for a popular open model, because trained EAGLE heads are published for many of them and vLLM and SGLang support them directly. The EAGLE-three paper reported speedups up to about six and a half times over normal decoding in its best case, about one point four times better than EAGLE-two, and, in SGLang on an H one hundred with an eight billion parameter Llama model, about thirty-eight percent more throughput even at a batch size of sixty-four. Treat the headline as a best case on a favourable benchmark; real gains on your traffic will be lower. What it costs: a trained head per target model, some extra memory, and tight coupling, since the head only works with the exact target it was trained against. In the picture, the apprentice sits right next to the translator and reads over their shoulder, seeing not just the words written but the translator's notes and thought process.

### Multi-token prediction built into the model

What it is: the model is pretrained from the start to predict several future tokens at each position, not just the next one. A 2024 Meta paper by Gloeckle and colleagues trained models with several independent output heads on a shared trunk, and found that models predicting four tokens ahead could generate up to three times faster through self-speculation, with the benefit growing with model size. DeepSeek V three used a sequential version: small extra modules that each predict one further token while keeping the causal chain. During training this is mainly there to improve the model; at inference the modules become a built-in drafter. The DeepSeek V three report states that the second predicted token is accepted between eighty-five and ninety percent of the time across topics, giving about one point eight times the tokens per second.

When you pick it: whenever the model you are serving ships with these layers, since the engine can turn them on with no extra training. Several open model families released after DeepSeek V three include such layers. What it costs: it is a choice the model builder makes, so you cannot add it yourself, and the drafted depth is usually short, one or two tokens. In the picture, the translator has trained themself to think a word or two ahead while writing, so no apprentice is needed.

### Tree verification, dynamic draft length and lossy variants

What it is: techniques that sit on top of any drafter. Tree verification, already seen in Medusa and EAGLE, checks several alternative continuations at once and keeps the longest accepted branch. Dynamic speculation adjusts the draft length per step or per request, drafting long when recent acceptance is high and short or not at all when it is low or when the batch is full. Lossy variants relax the acceptance rule to keep more drafts, accepting tokens the target finds merely plausible rather than following its exact distribution.

When you pick it: dynamic length is worth having whenever traffic varies through the day, because it turns speculation down exactly when the GPU is busy. Lossy acceptance is only worth it if you have measured that the quality change is acceptable on your own evaluation set, because the lossless guarantee is the main reason speculation is safe to turn on without an eval. What it costs: tuning and, for lossy variants, the guarantee. In the picture, the apprentice pencils several alternative phrasings, the translator picks the longest good one, and on busy days the apprentice is told to stay quiet.

## What to do with this, and when to ignore it

The defaults are simple. If you serve an open model yourself and single-user streaming speed matters, turn on speculation. Start with lookup drafting if your outputs copy from inputs, which is common in agents, code edits and RAG; it is nearly free and needs no training. If the model ships with multi-token prediction layers, use them. Otherwise, use a published EAGLE-three head for your target if one exists. Reach for a separate draft model only when none of these is available.

Measure two numbers, not one. The acceptance rate, or equivalently the average accepted tokens per step, which engines report in their metrics. And the end-to-end inter-token latency and throughput at your real traffic level, because a high acceptance rate does not guarantee a speedup if drafting is slow or the batch is full. Measure at your peak concurrency, not just in a single-user test, because that is where speculation can turn from help into harm.

The trade-off to hold is latency against throughput. Speculation trades spare compute for lower latency. At low traffic that compute is free. At high traffic it is not, and a throughput-first system serving many users in large batches often gains little. If your deployment is optimised for cost per token at high utilisation, the batch is already doing the job speculation would do.

When to ignore it: if you only call hosted APIs, you cannot turn it on, though it explains why the same model can stream at very different speeds across providers, and why some providers offer predicted outputs for edits. If your workload is offline batch processing where nobody watches the stream, throughput is what matters, and large batches beat speculation. And do not chase lossy acceptance to squeeze out the last few percent; the lossless property is what makes this a free win rather than another thing to evaluate.

## Scenarios where this pays off

The first scenario: your file-rewriting code agent streams slowly at low traffic, and GPU arithmetic utilisation, not the busy percentage but the actual share of compute used, is low. Underneath, each output token is a full weight read, most output tokens are copies of the input file, and there are too few users to batch. The fix is n-gram or suffix drafting with a fairly long draft length. You should see the average accepted tokens per step jump well above two on rewrite requests.

The second scenario: you enable an EAGLE head, the single-user benchmark shows a big speedup, and then at the daily peak, median inter-token latency gets worse than before. Underneath, at peak the batch is large enough that the GPU is compute-bound, so verifying draft positions costs real time, and every rejected draft burns compute other users needed. The fix is dynamic speculation that lowers the draft length or turns it off above a batch size threshold, or a lookup drafter during peaks, since lookup adds little load.

The third scenario: after switching the drafter, acceptance rate drops sharply on one tenant's traffic but not others. Underneath, that tenant's agent runs at a high temperature, or in a language or domain the draft head was not trained on, so the drafter's distribution diverges from the target's. At higher temperature, the target's probability on any single token is lower, so the acceptance ratio falls. The fix is to measure acceptance per tenant and per temperature, consider a lower temperature where the product allows it, and train or pick a draft head on similar data. Sampling settings have their own doc at 01-foundations/07_sampling_and_decoding.md.

The fourth scenario: an evaluation shows tiny differences in outputs with speculation on versus off, and someone concludes speculation hurts quality. Underneath, standard speculative decoding is lossless in exact arithmetic, but floating point results depend on batch shape and kernel choice, so the target's logits can differ in the last bits between a one-token step and a multi-token verification step, which can flip near ties. vLLM's documentation notes that log probabilities are not guaranteed stable across runs or batch sizes. The fix is to compare distributions and task scores, not exact strings, and to confirm the engine uses the standard rejection sampler rather than a lossy variant.

The fifth scenario: a voice agent on your platform has a tight latency budget for each spoken reply, and the text to speech stage starves waiting for tokens. Underneath, the model's decode speed sets how fast words reach speech synthesis, and single-stream speed is bounded by memory bandwidth. The fix is speculation, which raises tokens per second for that one stream without changing the words. Latency budgets for voice are covered in 07-agents/08_voice_and_realtime_agents.md.

## Questions to answer out loud

Why does verifying five draft tokens cost roughly the same as generating one token normally?

Pause and answer.

Decode is bound by reading the weights from memory. Verification reads the weights once and multiplies them against five positions, like a tiny prefill. The arithmetic units were idle, so the extra positions add little time while the memory read is shared.

Why is speculative decoding lossless, rather than an approximation?

Pause and answer.

The target model checks every token. In greedy mode a draft is kept only if it equals the target's top choice. When sampling, each draft is accepted with probability equal to the smaller of one and the target's probability divided by the drafter's, and rejections are resampled from the target's probability minus the drafter's, with negatives clipped and renormalised. That procedure provably yields tokens distributed exactly as the target alone would sample them.

With an acceptance rate of eighty percent and four draft tokens, roughly how many tokens do you get per target pass, and why is that not the speedup?

Pause and answer.

About three point three six, from one minus point eight to the fifth, divided by point two. The speedup is lower because each speculative step costs one slightly heavier target pass plus the drafting time, so you divide the tokens per pass by the relative cost of the step.

Why can speculation make things worse at high traffic?

Pause and answer.

At large batch sizes the GPU's arithmetic is already used by other requests, so the step is compute-bound. Verifying extra draft positions then costs real time, and rejected drafts waste compute that other users needed, so total throughput and even latency can get worse.

What makes an EAGLE-style drafter more accurate than a separate small model of similar cost?

Pause and answer.

It reads the target model's own hidden features, and in EAGLE-three features from several layers, plus the token actually chosen, so it drafts from the target's internal state rather than forming its own independent view of the text. EAGLE-three also trains on its own multi-step guesses, so its accuracy holds up several tokens out.

## The practice problem

Measure prompt lookup speculation on your laptop. Use Hugging Face Transformers with a small model of around half a billion to one and a half billion parameters on CPU or a laptop GPU. Its generate function accepts a prompt lookup setting that turns on n-gram drafting from the prompt, with no draft model needed.

Prepare two prompts. The first asks the model to repeat a three hundred line Python file back with one function renamed, pasting the file into the prompt. The second asks for an original three hundred word story. Use greedy decoding and a fixed output length of three hundred tokens for both.

Before running anything, write down three predictions. First, the speedup in tokens per second from turning prompt lookup on, for the file rewrite prompt. Second, the same speedup for the story prompt. Third, whether the generated text with prompt lookup on will be identical, character for character, to the text with it off, for each prompt.

Then run each configuration three times and take the median tokens per second.

Pass if all three hold: your rewrite speedup prediction is within forty percent of the measured speedup, your story prediction correctly says whether the speedup is above or below one point two times, and your identical-output prediction is correct for both prompts. Fail if any one misses. If the outputs differ and you predicted identical, you fail, and you should then explain which source of numerical difference caused it.

## The thirty-second version

Decode is bound by reading weights from memory, so checking several tokens in one pass costs about the same as generating one. Speculative decoding has a cheap drafter propose the next few tokens and the target model verify them all in a single forward pass. Drafts are accepted left to right until the first disagreement, where the target substitutes its own token, so every step yields at least one token and at best all drafts plus one. A rejection sampling rule, accepting with the target's probability divided by the drafter's and resampling from the clipped difference, makes the output distribution identical to the target's alone. Expected tokens per pass depend on acceptance rate and draft length, and the real speedup also depends on drafting cost. Drafters range from free prompt lookup, to small draft models, to Medusa heads, to EAGLE heads that read the target's features, to multi-token prediction trained into the model, and all of them shrink in value when large batches have already used up the spare compute.

## Sources, for reading, not listening

- Leviathan, Kalman and Matias, Fast Inference from Transformers via Speculative Decoding: https://arxiv.org/abs/2211.17192v2
- Chen and others, Accelerating Large Language Model Decoding with Speculative Sampling: https://arxiv.org/abs/2302.01318
- Cai and others, Medusa: Simple LLM Inference Acceleration Framework with Multiple Decoding Heads: https://arxiv.org/abs/2401.10774
- Li and others, EAGLE-3: Scaling up Inference Acceleration of Large Language Models via Training-Time Test: https://arxiv.org/html/2503.01840v3
- Gloeckle and others, Better and Faster Large Language Models via Multi-token Prediction: https://arxiv.org/abs/2404.19737
- DeepSeek-V3 Technical Report, multi-token prediction and its use for speculative decoding: https://arxiv.org/pdf/2412.19437
- vLLM documentation, Speculative Decoding: https://docs.vllm.ai/en/latest/features/speculative_decoding/
