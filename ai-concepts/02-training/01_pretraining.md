# Pretraining

## The short version

Pretraining is the first and by far the biggest phase of building a language model. You take a model that knows nothing, show it trillions of words of text, and at every position ask it one question: what comes next? Every time it guesses wrong, you nudge its internal numbers so the right answer becomes a little more likely. Do that trillions of times and the model ends up holding a compressed picture of grammar, facts, code, arithmetic habits and the way people argue.

The result is called a base model. A base model is not a chat assistant. Ask it a question and it may answer, or it may continue your question with three more questions, because it is a document continuer. Turning it into an assistant is the job of post-training, which has its own doc.

People bother with this phase because it is where almost all of a model's knowledge and raw ability comes from. Later phases mostly shape how that ability is presented. Pretraining also eats most of the compute, so the choices made here, above all which text goes in and how much, are the most expensive choices in the whole pipeline.

For an engineer who never trains a model, the practical value is this: pretraining decides what a model knows, what it is weak at, when its knowledge stops, and which languages and domains it handles well. Knowing that lets you diagnose problems that no amount of prompting will fix.

## The problem it solves, and where you meet it

Picture this. Your platform gets a customer who wants an agent that answers questions about Indian Goods and Services Tax notices for small businesses. You wire up a strong open-weight model, write a careful system prompt, and test it. On general tax concepts it sounds fluent. On specifics, like which notification changed a rate, or what a particular form section means after a recent amendment, it confidently invents numbers and section references.

The wrong instinct is to fine-tune. Someone on the team collects three thousand question and answer pairs from the customer's support history and proposes a supervised fine-tuning run to "teach it GST." That run finishes, the model's tone gets closer to the customer's, and the invented section numbers keep appearing. Some get worse, because now the model has learned to produce answers in a confident house style about facts it still does not have.

The real cause sits in pretraining. A model's factual knowledge is laid down when it reads its pretraining corpus. A fact the model saw thousands of times in different phrasings, like the boiling point of water, becomes stable. A fact it saw a handful of times, like a niche tax notification, is stored weakly or not at all. And anything published after the corpus was collected simply is not there. That date is the knowledge cutoff. Fine-tuning on a few thousand examples is too small a signal to lay down reliable new facts, and research on exactly this question found that models learn new facts slowly during fine-tuning and become more prone to hallucinate as they absorb them.

The fix is to stop asking the model's weights to be the source of truth. Retrieval augmented generation, which has its own doc in 06-building/03_retrieval_augmented_generation.md, puts the current notification text in the context window, and the model's pretrained reading and reasoning ability does the rest. If the domain were large and stable enough, say billions of tokens of legal text, continued pretraining would be the heavier option, but that is a budget decision, not a default.

You meet pretraining in real systems constantly, usually without naming it. It is the knowledge cutoff in a model card. It is why one model writes clean Rust and another writes plausible nonsense. It is why a model handles Hindi well but stumbles on Tulu. It is why a model can recite the MIT license word for word. It is why public benchmark scores sometimes look too good, because the test questions leaked into the training text. And it is why a freshly released base model behaves strangely in a chat interface.

The judgment this buys you is telling apart two failures that look identical in a transcript: the model does not know something, versus the model knows it but is not presenting it well. The first is a pretraining gap, and you fix it with context or a different model. The second is a post-training or prompting issue, and you fix it with instructions, examples or fine-tuning.

## How it works

Start with the raw material. Labs collect text from many sources: crawled web pages, with the public Common Crawl archive as the usual backbone, plus source code from public repositories, books, scientific papers, mathematics, encyclopedic text, and increasingly synthetic text written by other models. The raw web is mostly junk by volume: navigation menus, spam, cookie banners, keyword lists and endless near-copies of the same page.

Step one is extraction. Crawled pages arrive as HTML. A text extractor strips markup and keeps the main content. This sounds trivial and is not: the FineWeb project found that extracting text from the raw HTML archives with a dedicated extractor gave better models than using the pre-extracted text files Common Crawl provides.

Step two is filtering. Cheap rules come first: keep pages identified as the target language with enough confidence, drop pages that are too short, have too many repeated lines, too few sentences that end in punctuation, or too much boilerplate like lorem ipsum. Then come model-based filters, where a small classifier scores each page for quality or educational value and low scorers are dropped. FineWeb-Edu did this by having a seventy billion parameter Llama three model rate about four hundred and sixty thousand pages for educational value, training a small classifier on those ratings, and running it over the whole corpus. Keeping only pages that scored three or above out of five shrank fifteen trillion tokens to about one point three trillion, and models trained on that smaller set did better on knowledge and reasoning benchmarks.

Step three is deduplication. Exact duplicates are easy to find with hashes. Near duplicates, like the same article syndicated across fifty sites with different headers, need a technique called MinHash, which turns each document into a short signature such that similar documents get similar signatures, letting you find near copies without comparing every pair. Duplication matters because a repeated document is effectively trained on many times, which wastes compute and pushes the model toward memorizing that text word for word.

Step four is cleanup for safety and honesty. Personal information like email addresses gets masked, known toxic sources get dropped, and benchmark test sets get searched for and removed so the model is not trained on the exam. That last step is called decontamination, and it is imperfect, which is why the evaluation doc in 08-quality/01_evals_and_benchmarks.md treats contamination as a standing risk.

Step five is tokenization. The text is cut into tokens using the model's vocabulary, which has its own doc in 01-foundations/03_tokenization.md. From here on, everything is counted in tokens, and a token is roughly three quarters of an English word.

Step six is the mixture. The cleaned sources are not poured in at their natural sizes. The team picks weights: how much web, how much code, how much math, how many languages. Meta's report on Llama three describes a final mix of roughly half general knowledge, a quarter math and reasoning, about seventeen percent code and about eight percent multilingual text. Those weights are found by training many small models on candidate mixes and seeing which ones score best, because a full-size run is far too expensive to experiment with.

Step seven is packing. Documents are concatenated and cut into fixed-length training sequences, for example eight thousand tokens each, so every sequence fills the context window with no wasted padding.

Step eight is the training loop itself. A batch of sequences goes through the network. At every position in every sequence, the model outputs a probability for every token in the vocabulary. The loss is the cross-entropy, which in plain words is how surprised the model was by the token that actually came next: the lower the probability it gave the true token, the higher the loss. Because of the causal mask described in 01-foundations/05_transformers_and_attention.md, each position only sees earlier tokens, so one sequence of eight thousand tokens yields eight thousand prediction exercises at once. Backpropagation, which has its own doc in 01-foundations/02_how_neural_networks_learn.md, computes how each weight should change to reduce the loss, and an optimizer, almost always a variant called AdamW, applies a small step.

Step nine is the schedule. The learning rate, meaning how big each step is, starts tiny, warms up over thousands of steps, then decays slowly over the rest of the run. Batches are enormous. Llama three's largest model started with batches of about four million tokens and doubled twice, ending at about sixteen million tokens per step. Large batches give a stable gradient estimate and keep thousands of GPUs busy.

Step ten is parallelism. No single GPU can hold a frontier model or process its data in a reasonable time. The model and the batch are split across thousands of accelerators: each holds a slice of the batch, a slice of the layers, or a slice of each layer's matrices, and they exchange results over fast interconnects every step. Llama three's largest model trained on up to sixteen thousand H one hundred GPUs and used about three point eight times ten to the power of twenty-five floating point operations.

Step eleven is surviving the run. A run lasting weeks on thousands of machines will hit failures. Meta reported four hundred and sixty-six job interruptions in a fifty-four day window, with about seventy-eight percent of the unexpected ones traced to hardware, mostly GPUs. The defense is checkpointing: saving the full model and optimizer state regularly so a crash costs only the work since the last save. The other danger is a loss spike, where the loss suddenly jumps because of a bad batch or numerical instability, and the standard response is to roll back to an earlier checkpoint and skip or reshuffle data. DeepSeek's V three report made a point of saying it had no irrecoverable loss spikes and no rollbacks, which tells you how normal those events are elsewhere.

Step twelve is the ending. In the last stretch, teams lower the learning rate toward zero while shifting the mix toward their highest-quality data: curated math, code, textbooks, and sometimes instruction-style text. This is called annealing, and a dedicated version with its own data mix is often called mid-training. Long-context extension usually happens here too: the model is trained on progressively longer sequences so it can use a bigger context window. Llama three went from eight thousand to about one hundred and twenty-eight thousand tokens of context in six stages using about eight hundred billion tokens.

What comes out is a base model plus a pile of intermediate checkpoints. You would observe a loss curve that falls steeply at first and then keeps creeping down for the whole run, never quite flattening, which is the shape the scaling laws in 01-foundations/08_scaling_laws.md describe.

## The picture to hold in your head

Picture a reader in a huge library with a strip of card. On every page, the reader slides the card down so it covers everything after the current word, guesses the next word, then slides the card one word further to check. Wrong guesses sting a little, and each sting adjusts the reader's instincts slightly. The reader never takes notes and never keeps the books. All that remains at the end is a sharpened instinct for what comes next.

Map the steps onto it. Collecting data is stocking the library. Extraction is tearing out the adverts and the binding glue so only the actual text is on the page. Filtering is the librarian refusing to shelve junk mail and phone directories, and the model-based filter is a trusted teacher pre-reading a sample and telling the librarian what good material looks like. Deduplication is removing the forty photocopies of the same pamphlet, because otherwise the reader reads it forty times and ends up reciting it. Decontamination is pulling the final exam paper off the shelves so the reader cannot memorize it. The mixture is the librarian's reading plan: half general shelves, a quarter maths, a sixth programming manuals. The training loop is the card-sliding itself, and the loss is the sting. The learning rate is how much one sting changes the reader's instincts: big early on, tiny by the end. Checkpoints are bookmarks and a photograph of the reader's state, so a fire alarm does not send them back to page one. Annealing is the last weeks before an exam, when the reader slows down and studies only the best textbooks.

What the analogy gets right is the key fact that the reader keeps no copies. Knowledge lives only in the instinct, which is why rare facts are fuzzy and frequent facts are solid, and why the reader can sound sure about a page they glimpsed once. It also captures that the librarian's choices matter more than the reader's effort.

Where it breaks: there is not one reader but thousands of copies reading different pages at the same moment and pooling their stings into one shared change each step. That is data parallelism, and no human library works that way. The analogy also undersells the scale. No reader could cover fifteen trillion tokens, which is on the order of tens of millions of books. And "instinct" hides that the model is building internal structure, features and circuits, which the interpretability doc in 09-safety/03_interpretability.md digs into.

## The types, from simple to deep

### The plain next-token objective

The default objective is causal language modeling: predict each token from all the tokens before it, scored by cross-entropy. It is simple, it uses every token as a training example, and it matches exactly how the model is used at inference, one token at a time. On the card picture, it is the basic card slide. Nearly every frontier text model uses it as the backbone. Other objectives exist, like masking random words and predicting them from both sides, which is how older encoder models such as BERT were trained, but for generative models the causal objective won because generation is causal.

The cost is that the objective is indifferent to truth. A false claim repeated across the web is as good a prediction target as a true one. Everything later in the pipeline is partly about correcting for that.

### Heuristic filtering

The cheapest curation is rules: language identification, length limits, repetition limits, punctuation ratios, banned-word lists and URL blocklists. These are fast enough to run over petabytes and catch the worst junk. FineWeb's pipeline stacks rules borrowed from earlier datasets with a few custom ones, and tests each by training small models with and without it. That testing matters: one popular rule, dropping lines that do not end in punctuation, removed about thirty percent of tokens for little gain, so they left it out.

Pick heuristics first, always. Their cost is bluntness. A rule that removes spam also removes poetry, code comments and some non-English text, and the bias it introduces is invisible unless you look.

### Model-based quality filtering

Here a classifier decides what to keep. You label a sample by hand or with a large model, train a small fast classifier on those labels, and score everything. FineWeb-Edu is the clean public example, and the effect was large: a corpus less than a tenth the size trained better models on knowledge-heavy benchmarks.

In the library picture, this is the trusted teacher pre-reading samples. The cost is that you have now encoded the teacher's taste into the whole corpus. Filter too hard for "educational" and you lose conversational, creative and informal text, and with it some of the model's range. Labs tune this trade by keeping some unfiltered data in the mix.

### Deduplication, and the surprise inside it

Exact dedup uses hashes of whole documents or lines. Near dedup uses MinHash over word sequences. Some pipelines also drop lines that repeat too often across documents, which strips boilerplate like footers. Llama three used all three levels: URL level, document level with MinHash across the corpus, and line level.

The surprise came from FineWeb. Deduplicating globally across all ninety-six crawl snapshots removed up to ninety percent of older data and gave worse models than deduplicating each snapshot separately. When the team looked, the text that survived global dedup was lower quality than the text it removed: content that appears in many crawls tends to be good content people keep republishing, and the unique leftovers skewed toward ads and keyword lists. So aggressive dedup can secretly upsample junk. In the library picture, the librarian removed every book that had multiple copies and was left mostly with one-off flyers. The lesson is to measure dedup choices with small training runs, not assume more is better.

### Mixtures, curricula and annealing

The mixture decides what the model becomes. More code in the mix improves code and, many teams report, structured reasoning. More multilingual text improves other languages but costs a little English quality at a fixed budget. Mixtures are found with proxy runs on small models, and some teams change the mixture over time, which is a curriculum.

The late-stage version is annealing or mid-training. Llama three's report says annealing on high-quality data noticeably lifted its eight billion parameter model on grade-school math while making little difference to the largest model. Olmo three, a fully open model family, made this its own named phase: about six trillion tokens of main pretraining, then about one hundred billion tokens of curated math, code, question answering and thinking traces, then a long-context stage. Mid-training is where pretraining and post-training now blur, since labs insert instruction-like data here to prepare the model for what follows.

You pick a strong annealing mix when your target skills are narrow and your best data is small. The cost is that whatever you anneal on dominates the model's final habits, so a contaminated annealing set does disproportionate damage.

### Continued pretraining

Continued pretraining takes an existing base model and keeps running the same next-token objective on a new corpus, usually a domain like law, medicine or a language. Code-specialized and math-specialized model families have been built this way. It is the right tool when you have a large body of domain text, billions of tokens rather than thousands of examples, and the base model's coverage is genuinely thin.

Its costs are real. You need serious compute, and you risk catastrophic forgetting, where general skills degrade as the model specializes. Teams counter that by mixing some general data back in. The fine-tuning doc in 02-training/04_fine_tuning_and_lora.md covers forgetting and the cheaper alternatives.

### Long-context extension

Training on very long sequences from the start is wasteful, because attention cost grows with sequence length and most documents are short. So models are pretrained at a modest length and extended near the end, often with adjustments to the positional encoding. The mechanism and its pitfalls, including why models extended this way still lose track of the middle, are in 01-foundations/06_positions_and_context_length.md. In the library picture, the reader spends most of the time on short pages and only near the end practices holding a whole book in mind.

### Objective and systems tweaks at the frontier

The deepest layer is a set of changes to how the training computation itself is done. Multi-token prediction adds extra heads that predict two or more tokens ahead, which DeepSeek V three used as an extra training signal and which can later speed up inference, covered in 04-inference/03_speculative_decoding.md. Low-precision training does the arithmetic in eight-bit floating point formats to cut memory and time; DeepSeek V three trained this way at scale, and the number formats are explained in 04-inference/04_quantization.md. Mixture of experts architectures, which have their own doc in 03-architectures/01_mixture_of_experts.md, change the economics so a model with six hundred and seventy-one billion total parameters activates only about thirty-seven billion per token, as DeepSeek V three does. And synthetic data, written by other models to fill gaps in the natural web, is now a standard ingredient with its own doc in 02-training/06_synthetic_data.md.

These do not map cleanly onto the library picture, because they are about how the reader's brain is built and powered rather than what the reader reads. That is the honest limit of the analogy.

### A note on scale, as of late 2026

Token counts have climbed fast. Llama three's largest model saw about fifteen point six trillion tokens. DeepSeek V three saw about fourteen point eight trillion. Alibaba says its Qwen three family was pretrained on about thirty-six trillion tokens across one hundred and nineteen languages and dialects. These are published figures for specific open models; frontier closed labs mostly do not publish theirs, so treat any number you hear for those as a guess.

## What to do with this, and when to ignore it

Your default stance should be that pretraining is a fixed layer you choose, not a layer you build. You will almost never pretrain a model. What you will do is pick base models, and pretraining tells you what to check. Read the data section of a model's technical report, not just the benchmark table. Check the knowledge cutoff. Check whether your languages and domains were deliberately in the mix. If a model card says nothing about multilingual data, assume your Kannada users will see weaker quality and test before promising anything.

For knowledge gaps, reach for retrieval first. Put the facts in context. For skill gaps on a narrow format, reach for prompting and then fine-tuning. Reach for continued pretraining only when you have billions of tokens of domain text, a budget for days of multi-GPU training, and evidence that retrieval and fine-tuning both fell short.

Treat public benchmark scores as partially contaminated by default, because decontamination is imperfect and benchmarks live on the web the corpus was scraped from. Your own private evaluation set is the only score you fully trust.

The qualifier: most of the internals here, optimizer settings, batch schedules, parallelism layouts, failure rates, are irrelevant to application work. If you find yourself tuning a learning rate warmup for a product feature, you have probably wandered into the wrong layer. The parts that matter to you are what went into the corpus, what was left out, and when it was collected. Learn the rest for interviews and for reading technical reports fluently, and stop there unless you join a team that trains models.

## Scenarios where this pays off

The first scenario: your coding agent keeps generating calls to a library function that was renamed six months ago. The symptom is code that looks idiomatic and fails at import. The mechanism is the knowledge cutoff: the corpus captured the old interface thousands of times and the new one never. The fix is to put the current documentation or type stubs in context, through retrieval or a tool that reads the installed package, rather than prompting harder.

The second: a customer reports that your support agent's Kannada answers are stilted and occasionally wrong while English answers are excellent. The symptom is a quality gap by language. The mechanism is the pretraining mix and the tokenizer: lower-resource languages get a small share of tokens and are often split into more tokens per word, so the model has seen less and pays more per word. The fix is to evaluate several models specifically on your languages, prefer ones whose reports describe broad multilingual mixes, and budget for the higher token count.

The third: a new open model posts a remarkable score on a public coding benchmark, but on your internal tasks it is ordinary. The symptom is a gap between public and private scores. The mechanism is contamination: benchmark problems and solutions were on the web and some survived decontamination, so the model partly memorized them. The fix is to make decisions on your own held-out tasks and to treat a public score as a ceiling, not a forecast.

The fourth: a teammate downloads a base model checkpoint instead of the instruct version and wires it into the chat endpoint. The symptom is answers that continue the user's message, invent a second user turn, or ramble into forum-thread format. The mechanism is that a base model only learned to continue documents. The fix is to use the post-trained version, or, if you truly need the base model, frame the prompt as the start of a document whose natural continuation is your answer.

The fifth: during an evaluation, the model reproduces a long license header or a well-known code file almost verbatim. The symptom is suspiciously exact text. The mechanism is that heavily duplicated text in pretraining gets memorized rather than generalized. The fix is to treat verbatim output as a licensing and leakage risk, add output checks where it matters, and never assume the model is "paraphrasing" text it saw thousands of times.

## Questions to answer out loud

Why does fine-tuning on a few thousand question and answer pairs fail to teach a model reliable new facts?

Pause and answer.

Factual knowledge is laid down by seeing a fact many times in varied contexts during pretraining, which spreads it across the weights robustly. A few thousand examples is a tiny, narrow signal by comparison; the model learns those facts slowly, and research shows that as it does, its tendency to hallucinate rises, because it is learning to answer confidently beyond what it reliably knows.

Why does deduplication improve a model, and how can it backfire?

Pause and answer.

Duplicates get trained on many times, which wastes compute and pushes the model to memorize those passages instead of generalizing. It backfires when dedup is so aggressive that it removes good content that is widely republished and leaves unique junk behind, which is what FineWeb found with global dedup across all crawl snapshots.

Why does one training sequence of eight thousand tokens give eight thousand training examples?

Pause and answer.

The causal mask lets every position attend only to earlier tokens, so the model makes an independent next-token prediction at every position in a single forward pass, and the loss is summed over all of them.

What is annealing and why do labs put their best data at the end?

Pause and answer.

Annealing lowers the learning rate toward zero while shifting the mix toward the highest-quality data. With small steps late in training, the model consolidates rather than overwrites, and the final data has an outsized influence on its habits, so that is where curated math, code and instruction-like text gives the most lift per token.

How would you tell whether a wrong answer is a pretraining gap or a presentation problem?

Pause and answer.

Put the relevant facts in the context window and ask again. If the answer becomes right, the model lacked the knowledge, which is a pretraining gap. If it stays wrong or badly formed with the facts in front of it, the problem is in instruction following, reasoning or format, which belongs to prompting and post-training.

## The practice problem

Train two tiny character-level models on a laptop and measure what duplication does to generalization.

Use the Shakespeare character example from Andrej Karpathy's nanoGPT repository, which trains a small model on about one megabyte of text in minutes on a laptop CPU or Apple silicon. Make two training files of exactly the same length. File A is the normal training split. File B keeps the first quarter of the training text, then repeats that same quarter three more times, so it has the same size but only a quarter of the unique text. Use the same held-out validation text for both.

Before running anything, write down three predictions: the final validation loss for model A, the final validation loss for model B, and whether the gap between training loss and validation loss will be larger for A or for B.

Train both with identical settings for the same number of iterations, about two thousand is enough, and record final training and validation loss for each.

Pass if you wrote all three predictions before training, your predicted ordering of the two validation losses matches the measured ordering, and your prediction about which model shows the larger train-validation gap matches what you measured. Fail if any prediction was written after seeing results, or if either the ordering or the gap prediction was wrong. There is no partial credit. If you fail, write one paragraph explaining which mechanism you misjudged, then rerun with B built from one tenth of the text repeated ten times and predict again.

## The thirty-second version

Pretraining teaches a model to predict the next token over trillions of tokens, and that one objective is where nearly all its knowledge and raw skill come from. Every position in every sequence is a training example, scored by how surprised the model was by the true next token. Data curation, meaning extraction, filtering, deduplication and decontamination, shapes the model more than any other choice, and model-based quality filters can make a smaller corpus train a better model. The mixture of web, code, math and languages decides what the model is good at, and annealing on the best data at the end has outsized influence. Rare or recent facts are weakly stored or missing, so you fix knowledge gaps with retrieval, not fine-tuning. A base model only continues documents; post-training is what turns it into an assistant.

## Sources, for reading, not listening

- The Llama 3 Herd of Models, Meta, 2024: https://ar5iv.labs.arxiv.org/html/2407.21783
- The FineWeb Datasets, Hugging Face, 2024: https://arxiv.org/abs/2406.17557 and https://arxiv.org/html/2406.17557v2
- DeepSeek-V3 Technical Report, 2024: https://arxiv.org/html/2412.19437v1
- Qwen3 announcement, Alibaba, 2025: https://qwenlm.github.io/blog/qwen3/
- Olmo 3 technical report, Ai2, 2025: https://arxiv.org/pdf/2512.13961
- Does Fine-Tuning LLMs on New Knowledge Encourage Hallucinations? Gekhman et al., 2024: https://arxiv.org/abs/2405.05904
