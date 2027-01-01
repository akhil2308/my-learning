# Synthetic data

## The short version

Synthetic data is training or testing data that a model wrote instead of a person. You ask a strong model to produce example questions, answers, conversations, code, or whole textbook chapters, you throw away the bad ones, and you train or evaluate another model on what is left.

People bother because good human data is slow, expensive and running out. Hiring experts to write ten thousand careful examples takes months. A strong model can write them in an afternoon. And for many skills, like writing code that passes tests or solving maths problems with a checkable answer, you can generate answers and automatically keep only the ones that are verifiably right, which gives you data that is in some ways cleaner than what people write.

The catch is that a model generating data can only write what it already knows, in the way it likes to write it. Left alone, synthetic data is narrower, more uniform and more confidently wrong than real data. So the real skill is not generating it. It is steering the generation toward variety, checking every example, and keeping real data in the mix.

The one idea to hold from this doc: generation is cheap and verification is the product. Whatever you can check automatically, you can make a lot of. Whatever you cannot check, you should treat as a rough draft.

## The problem it solves, and where you meet it

Picture a new customer on your agent-building platform. They want an agent that handles refund and exchange requests for an online electronics shop, using six tools you have wired up: look up an order, check the return window, start a refund, start an exchange, create a support ticket, and hand off to a human. They have no logs yet, because the agent does not exist. You need a test set to know whether the agent works, and the customer would like a small fine-tuned model for the tool-choosing step to keep costs down.

The instinct is to open a chat with a frontier model and say: write five thousand realistic customer messages about refunds and exchanges, with the correct tool call for each. It happily obliges. You split them into training and test, fine-tune, and the small model scores ninety-something percent on the test set. Everyone is pleased.

In the first week of real traffic, accuracy is far lower. You read the failures. Real customers write in fragments, mix Hindi and English, paste order numbers in the wrong format, ask about two orders in one message, are angry, are sarcastic, ask for a refund on something that is clearly outside the return window and will not accept no. The synthetic messages were none of those things. They were polite, complete, single-intent, well-spelled, and strangely similar to each other. Half of them started with the same few openings. And about one in twenty had a wrong tool call, because the generator itself misjudged the return window rule, and the same mistake appeared in both the training and the test set, so the test set rewarded the error.

The real cause was three things at once. The generator wrote from its own most likely patterns, so the data piled up in the middle of the distribution and missed the tails. Nothing checked the labels, so the generator's own mistakes became ground truth. And the test set came from the same pipeline as the training set, so it could not see any of this.

The fix looks like this. Seed the generation with a few dozen real or realistic messages, written by someone who has worked a support queue. Force variety on purpose, by giving each generation call a different persona, tone, language mix, order situation and number of intents, picked by code rather than left to the model. Verify every label by actually running the tool logic against a fake order database: if the return window check says the order is outside the window, a refund call is wrong, whatever the generator said. Remove near-duplicates with embeddings. Keep a separate test set that is not synthetic at all: fifty to a hundred messages written by humans, and as soon as real traffic arrives, replace it with real logged messages labelled by hand. And once real traffic flows, use it as the seed for the next round. That last step is a data flywheel.

Where you meet synthetic data in real systems: almost everywhere now. The instruction-tuning and preference data behind most open models is mostly model-written; NVIDIA reported in 2024 that over ninety-eight percent of the alignment data for its Nemotron four model of three hundred and forty billion parameters was synthetic. Reasoning models are trained on model-written chains of thought that were kept only when the final answer checked out. Tool-calling models are trained on generated function calls that were executed to confirm they work. Small models are distilled on teacher outputs, which is synthetic data by another name and has its own doc at 02-training/05_distillation_and_small_models.md. And on your side, synthetic test sets, simulated users and generated edge cases are how you evaluate an agent before it has any traffic.

The judgment this buys you is telling apart two things that look identical as a big file of examples: a dataset that teaches a model the real task, and a dataset that teaches it to imitate the generator's habits. The difference is not in the volume. It is in whether the examples were diversified on purpose, verified against something outside the generator, and checked against real data.

## How it works

Step one: decide what the data is for. Synthetic data serves three different jobs, and each one has different rules. Training data for a behavior, like a format or a tool-choosing style, needs coverage and correct labels. Training data for knowledge or reasoning needs correctness above all, because a wrong example teaches a wrong fact. Evaluation data needs to be independent of whatever produced the training data, or it measures nothing. Mixing these up is the most common mistake.

Step two: write the seeds. Every good pipeline starts from a small set of human-written examples, often a few dozen to a few hundred, that show the task, the format and the difficulty. The generator is then asked to produce new examples like these but different. Seeds anchor the generator to the real task instead of its own idea of the task.

Step three: generate with controlled variety. A model asked the same question many times mostly returns variations of its most likely answer, because sampling draws from the model's probability distribution and the bulk of that probability sits in a few typical patterns. Raising the temperature adds noise, not meaningful variety. Sampling and temperature have their own doc at 01-foundations/07_sampling_and_decoding.md. Real variety comes from changing the prompt itself on every call: a different persona, topic, difficulty, format, language or constraint, chosen by code from lists you control. This moves each call to a different region of the generator's distribution, instead of sampling the same region again.

Step four: generate the answers, often separately. For instruction data, a second call produces the response to each generated question, sometimes by a stronger or differently prompted model. For reasoning and code, you usually generate many candidate answers per question, because you are about to throw most of them away.

Step five: verify. This is the step that makes or breaks the dataset. Where there is an outside check, use it. Code is run against tests. Maths answers are compared with a known result or checked by a solver. Tool calls are parsed against their schema and executed against a sandbox. Structured outputs are validated against their schema. Where there is no outside check, the fallback is a model acting as a judge with a written rubric, which is weaker, biased in known ways, and covered in its own doc at 08-quality/02_evaluating_agents_and_llm_as_judge.md. Keeping only the candidates that pass a check is called rejection sampling.

Step six: filter and deduplicate. Remove exact and near-duplicates, usually by comparing embeddings and dropping anything too close to something already kept, which embeddings have their own doc for at 01-foundations/04_embeddings_and_vector_space.md. Remove examples that are too short, too long, refusals, or off-task. Remove any example that overlaps with your test sets or public benchmarks, because a synthetic pipeline can easily regenerate a benchmark question it memorised, which is called contamination.

Step seven: mix with real data and train. Synthetic data is usually a portion of the training mix, not all of it. The real data anchors the distribution to reality, and as the model collapse section below explains, removing it entirely is the one thing known to go badly wrong over repeated rounds.

Step eight: measure on real data and loop. Evaluate on a held-out set of real examples. Look at the failures. Add seeds and generation conditions that target them. Regenerate. What you observe when this loop works: each round, the failures shift from the common middle of the task toward genuinely rare cases, and the synthetic share can grow without the real-data score dropping.

## The picture to hold in your head

Think of a tutor preparing a student for an exam by writing a practice workbook.

The seeds are a few real past papers. The tutor studies them to learn the style, the difficulty and the kind of trick the examiners like.

Generation is the tutor writing new practice questions in that style. Left to themselves, tutors write the questions they find natural, which are the typical ones. They rarely write the strange question that actually appears on the exam once every five years. Forced variety is the tutor working through the syllabus topic by topic, with a checklist, and writing questions on each topic including the obscure ones, in different formats and at different difficulties.

Verification is the answer key being checked. For maths, the tutor can plug each answer back in and see if it works. For an essay question, the tutor can only ask a colleague to read the model answer and say whether it seems good, which is the weaker judge-based check.

Deduplication is noticing that twenty of the questions are the same question with the numbers changed, and keeping two.

Keeping real data in the mix is making the student also do the real past papers, not only the tutor's invented ones.

The independent test set is the real exam. A workbook test written by the same tutor will only test what the tutor thought of. The real exam tests what the examiners thought of.

Model collapse is what happens when next year's tutor learned the subject only from this year's workbook, and writes next year's workbook from that, and so on. Each generation, a few obscure topics drop out, because no one remembered to include them. After several generations, the workbook covers a narrow, repetitive slice of the subject, and nobody notices because every workbook is internally consistent.

The data flywheel is the tutor reading the student's actual exam scripts each year, seeing which questions went wrong, and writing the next workbook around those weaknesses.

What the picture gets right: seeds set the style, variety must be forced from outside, checkable subjects make reliable workbooks, the real exam must not be written by the tutor, and recycling workbooks without fresh real material slowly narrows what is taught.

Where it breaks: a human tutor has an independent sense of the syllabus and can notice a missing topic. A generator model has no syllabus apart from what it learned, so its blind spots are invisible to it: it cannot tell you what it would fail to think of. That is why the topic lists and the verification have to come from outside the model, from you.

## The types, from simple to deep

### Rephrasing and augmentation

What it is: take real examples and have a model rewrite them in other words, styles or formats, so one real example becomes several.

The mechanism: because the content comes from a real source, facts and coverage are inherited from reality. The model only changes surface form. An Apple study from 2024, called Rephrasing the Web, prompted an instruction-tuned model to rewrite noisy web pages in styles such as a Wikipedia-like article or a question-and-answer format, and trained on a mix of real and rephrased text. On a noisy web crawl dataset they reported pretraining about three times faster, with perplexity more than ten percent better on average at the same compute.

When to pick it: you have real data, but too little, or in the wrong style. For your platform, rewriting a customer's twenty real support messages into two hundred variations in different tones and language mixes is exactly this.

What it costs: it cannot add coverage the originals lack. In the workbook picture, this is rewording the past papers, not writing questions on new topics.

### Seeded generation, the self-instruct family

What it is: start from a small pool of human-written task examples and have a model generate new tasks, inputs and outputs in the same spirit, then filter and repeat.

The mechanism comes from the 2022 Self-Instruct paper by Yizhong Wang and colleagues. Starting from one hundred and seventy-five human-written seed tasks, they had a model generate new instructions, inputs and outputs, filtered out invalid and near-duplicate ones, added the survivors to the pool, and fine-tuned the original model on the result. They reported a thirty-three percent absolute improvement over the untuned model on a benchmark of held-out instruction tasks. Stanford's Alpaca, in March 2023, used the same seeds with an OpenAI model to generate fifty-two thousand demonstrations for under five hundred dollars in API cost, then fine-tuned Meta's seven billion parameter LLaMA on them. That was the moment synthetic instruction data went mainstream.

Evol-Instruct, from the WizardLM work in 2023, added a twist: take a generated instruction and ask the model to evolve it, by adding a constraint, requiring more reasoning steps, making it more specific, or complicating the input, so the pool grows in difficulty as well as size.

When to pick it: you need instruction or conversation data for a task with no existing dataset.

What it costs: the data inherits the generator's style, its mistakes and, for closed models, its terms of service. In the workbook picture, this is the tutor writing new questions from a few past papers, and adding harder versions of each.

### Attribute and persona driven generation

What it is: make variety explicit by conditioning each generation call on a set of attributes picked by code.

The mechanism: define the axes that matter for your task. For a support agent, that might be persona, mood, language mix, channel, order state, number of intents and whether the request is legitimate. Sample a combination for each call and put it in the prompt. Tencent's Persona Hub work in 2024 took this to an extreme, building a collection of about a billion synthetic personas drawn from web text, and using a different persona in each prompt to push a generator into producing very different maths problems, instructions and knowledge texts.

When to pick it: always, in some form, whenever you generate more than a few hundred examples. It is the main cure for the polite, uniform, single-intent data in the opening story.

What it costs: you must know the axes of variation, which needs domain knowledge, and combinations can be unrealistic, such as a furious customer writing a perfectly formal letter, so verification still matters. In the workbook picture, this is the syllabus checklist.

### Textbook-quality pretraining data

What it is: generate large volumes of clean, explanatory text, like textbooks and exercises, to pretrain or mid-train a model, instead of or alongside raw web text.

The mechanism: raw web text is noisy, repetitive and badly organised for learning. Clean, well-structured explanations teach more per token. Microsoft's phi-one paper in 2023, titled Textbooks Are All You Need, trained a one point three billion parameter coding model on about six billion tokens of filtered web data plus about one billion tokens of synthetic textbooks and exercises generated with GPT three point five. It reported fifty point six percent on the HumanEval coding benchmark, a strong result for its size at the time, after about four days on eight GPUs. Later small models from several labs have leaned heavily on synthetic pretraining text. Pretraining data mixtures have their own doc at 02-training/01_pretraining.md.

When to pick it: you are a lab, or building a small specialist model from near scratch. Product teams rarely do this.

What it costs: generating billions of tokens is expensive, the text carries the generator's knowledge and errors, and strong benchmark results from small textbook-trained models have sometimes raised questions about overlap between generated data and benchmarks. In the workbook picture, this is writing the whole textbook, not just the practice questions.

### Verified generation: rejection sampling and self-taught reasoning

What it is: generate many candidate answers per problem and keep only those that pass an automatic check.

The mechanism: for problems with a checkable answer, like maths, code with tests, or tool calls that can be executed, sample many attempts, run the check, and keep the passing ones as training examples. The STaR method from 2022, the Self-Taught Reasoner by Eric Zelikman and colleagues, did this with reasoning: have the model write a chain of reasoning and an answer, keep the reasoning only when the answer was correct, fine-tune on the kept reasoning, and repeat with the improved model. For problems it got wrong, it was shown the correct answer and asked to write reasoning that leads there, which they called rationalization. Each round, the model can solve harder problems, so the data gets harder too.

The same idea drives tool-calling data. Salesforce's APIGen pipeline in 2024 collected three thousand six hundred and seventy-three executable APIs across twenty-one categories, generated function-calling examples, and passed each through three checks in order: the format is valid, the call actually executes, and the result actually answers the question. It released sixty thousand verified examples, and reported that models of one and seven billion parameters trained on them performed strongly on the Berkeley function-calling leaderboard for their size.

When to pick it: whenever an outside check exists. This is the highest-value kind of synthetic data because the verifier, not the generator, decides what is correct. It is also the bridge to reinforcement learning from verifiable rewards, which uses the same checks as a live reward signal and has its own doc at 02-training/03_reinforcement_learning_with_verifiable_rewards.md.

What it costs: you need the checker, plus many samples per problem, most of which are discarded. And a check can be fooled: code that special-cases the test inputs passes tests and is still wrong. In the workbook picture, this is the maths section, where every answer in the key has been plugged back in.

### Preference and feedback data from models

What it is: have models produce the comparisons and ratings used in preference training, rather than human annotators.

The mechanism: generate several responses to a prompt, then have a judge model, guided by a written set of principles or a rubric, say which is better or score each one. These labels train a reward model or feed a preference method directly. Preference training and reinforcement learning from AI feedback have their own doc at 02-training/02_post_training_sft_rlhf_dpo.md. The Nemotron four alignment data, over ninety-eight percent synthetic, was built largely this way, with a separately trained reward model doing the scoring.

When to pick it: preference data at a scale humans cannot label, with humans labelling a smaller set to calibrate and audit the judge.

What it costs: the judge's biases become the trained model's values. Judges tend to prefer longer answers, answers in their own style and answers that appear first, and a model trained against them learns to exploit those preferences, which is a form of reward hacking covered in 09-safety/02_alignment_and_reward_hacking.md. In the workbook picture, this is the colleague marking essays: useful at scale, but with tastes of their own.

### Simulated users and environments for agents

What it is: generate whole multi-turn interactions, with one model playing the user, another playing the agent, and a simulated environment playing the tools and databases.

The mechanism: give a user-simulator model a persona and a hidden goal, such as exchange a laptop bought three weeks ago for a different colour and refuse store credit. Let it talk to your agent, which calls tools against a fake database. At the end, compare the database state to the expected final state. The tau-bench benchmark from Sierra in 2024 built its retail and airline tests exactly this way, with a language-model user and a check on the final database state, and also measured how often an agent succeeded consistently across repeated runs of the same task. The same setup generates training trajectories: keep the conversations that reached the right end state.

When to pick it: evaluating or training multi-turn agents before real traffic exists, and stress-testing them afterwards with adversarial personas. This is the most directly useful type for an agent-building platform. Agent evaluation has its own doc at 08-quality/02_evaluating_agents_and_llm_as_judge.md.

What it costs: simulated users are more cooperative, more consistent and more articulate than real ones, and they can drift from their goal or reveal it too early. The verification by final state is the strong part. The realism of the user is the weak part. In the workbook picture, this is a mock oral exam with a colleague playing examiner: good practice, but the colleague is kinder than the real examiner.

## Model collapse

This deserves its own section because it is the long-term risk of everything above. Model collapse is what happens when models are trained on data produced by earlier models, generation after generation, with the original real data gradually replaced.

The mechanism was set out in a 2024 Nature paper by Ilia Shumailov and colleagues. Every model is an imperfect estimate of its training data. It underweights rare events, because finite samples contain few of them and the model's capacity and training procedure smooth them further. When the next model trains on samples from this one, the rare events are rarer still, and some vanish entirely from the sample. Repeat, and the errors compound. They described early collapse, where the tails of the distribution disappear, and late collapse, where the model converges on a narrow distribution with much lower variance that bears little resemblance to the original. In their language model experiment, fine-tuning a one hundred and twenty-five million parameter OPT model over successive generations on only its predecessors' text degraded it steadily, while keeping a random ten percent of the original real data in each generation left only minor degradation.

The good news came from a 2024 follow-up, Is Model Collapse Inevitable, by Matthias Gerstgrasser and colleagues. The collapse results assumed each generation replaced the previous data. When synthetic data is accumulated alongside the real data rather than replacing it, they found test error stays bounded no matter how many generations pass, across language models, image models and molecule models.

What this means in practice: never let synthetic data fully replace real data, keep the original real data permanently in the mix, track the provenance of every example so you know what was generated by what, and measure diversity as well as accuracy, because collapse first shows up as lost variety, not lost accuracy. The wider worry, that the web itself is filling up with model-written text that future models will scrape, is why labs increasingly value data with known human origin.

## What to do with this, and when to ignore it

The default for product work: use synthetic data freely for training behaviors and for early evaluation, and never trust it as the final judge. Concretely, write a few dozen seeds by hand, generate with explicit attribute lists, verify every label against something that is not the generator, deduplicate with embeddings, and keep a real, hand-labelled test set that no generator ever touched.

Use a different model, or at least a different prompt and pipeline, for generating test data than for generating training data. If the same generator makes both, they share its blind spots and its mistakes, and your test score becomes a measure of agreement with the generator.

Prefer checkable tasks. If a task has an outside verifier, like code execution, a schema, a database end state or a maths answer, invest in the verifier first and generate as much as you like. If it does not, generate less, judge with a rubric, and have humans audit a sample of every batch.

Build the flywheel as soon as real traffic exists. Log real interactions with consent and with personal data removed, mine them for failures, turn the failures into new seeds and generation conditions, and regenerate. Real traffic should steadily take over from synthetic data as the backbone of your test sets.

Watch the legal side. Many closed model providers' terms forbid using their outputs to train models that compete with them, and customer data used as seeds may not be licensed for training. Also, synthetic data is not automatically private: a generator seeded with real customer messages can reproduce names, order numbers and other details from them, so scrub the seeds.

When to ignore all this: if you have plenty of real, labelled data for your task, use it, and use synthetic data only to fill named gaps. If your task is a one-off prompt that a frontier model already handles, you do not need a dataset at all, just a small eval set. And if you cannot describe how you would check an example is right, generating thousands of them just produces thousands of unchecked guesses.

## Scenarios where this pays off

The fine-tuned tool router scores ninety-five percent offline and much lower live. The symptom is a large gap between the synthetic test set and production accuracy. The mechanism is a test set drawn from the same generator as the training set, sharing its narrow, polite, single-intent style and its labelling mistakes. The fix is a hand-written or real-traffic test set, attribute-driven generation for training, and labels verified by executing tool logic against a sandbox database.

The synthetic dataset has ten thousand examples but the model behaves as if it saw a few hundred. The symptom is weak generalisation despite a big file. The mechanism is near-duplication: the generator returned variations of the same few patterns, so the effective size of the dataset is small. The fix is embedding-based deduplication, measuring how many clusters the data actually covers, and adding persona and constraint attributes to each generation call.

The agent looks great against the simulated user and stumbles with real customers. The symptom is high success in simulated multi-turn tests and frustrated real users who give information out of order or change their mind. The mechanism is a user simulator that is too cooperative and articulate, so the agent never practised recovering from messy turns. The fix is adversarial personas in the simulator, such as impatient, vague or goal-changing users, and folding transcripts of real failed conversations back in as new simulator scripts.

The reward model prefers long answers and the assistant becomes verbose. The symptom is responses growing longer over successive training rounds without getting better. The mechanism is a judge model with a length bias producing the preference labels, and the trained model learning to exploit it. The fix is controlling for length in the judge's rubric or scoring, a human-labelled audit set to measure the judge's agreement, and penalising length directly if needed.

Each retraining round makes the model a little blander. The symptom is a slowly shrinking range of phrasings, topics and answer styles across releases, with accuracy flat. The mechanism is early model collapse: each round trains partly on the previous model's outputs, and the tails are thinning. The fix is accumulating rather than replacing data, keeping the original real data permanently in the mix, tagging each example's provenance, and tracking a diversity metric release over release.

## Questions to answer out loud

Why does raising the temperature not give you diverse synthetic data?

Pause and answer.

Temperature only flattens the sampling distribution within the same prompt, so you get noisier variations around the same typical patterns, plus more errors. Real diversity comes from changing the prompt on every call, with different personas, topics, constraints and formats chosen by code, which moves each call to a different region of the generator's distribution.

What is rejection sampling in synthetic data generation, and what makes it reliable?

Pause and answer.

Generating many candidate answers per problem and keeping only those that pass an automatic check, such as tests passing, a maths answer matching, or a tool call executing correctly. It is reliable because the verifier, which is independent of the generator, decides correctness, so the generator's own mistakes are filtered out rather than learned. It is only as good as the check, which can be gamed.

Why must the test set not come from the same pipeline as the training set?

Pause and answer.

Because both then share the generator's blind spots, style and labelling mistakes. A model that learns those habits scores well on a test built from the same habits, so the score measures agreement with the generator, not performance on the real task. An independent, real or hand-written test set is the only thing that exposes the gap.

What is the mechanism of model collapse?

Pause and answer.

Each model underrepresents rare events from its training data because of finite sampling and the smoothing of training. When the next model trains on its outputs, the rare events become rarer or vanish, and the errors compound over generations: first the tails disappear, then the distribution narrows toward a low-variance version of itself. Replacing real data causes it; accumulating synthetic data alongside the original real data keeps error bounded.

In the STaR method, what is rationalization and why is it needed?

Pause and answer.

Rationalization is showing the model the correct answer to a problem it failed and asking it to write reasoning that leads to that answer, then training on that reasoning. Without it, the model only ever trains on problems it could already solve, so it stops improving on the hard ones. Rationalization gives it training signal on exactly the problems it got wrong.

## The practice problem

Goal: measure how much forced variety matters, in under an hour.

Pick any instruction model you can call, local or by API. Choose a narrow task: customer messages about a refund for an online shop. Generate two batches of two hundred messages each. For the plain batch, use the same prompt every time: write a realistic customer message asking about a refund. For the steered batch, build the prompt per call from attributes picked at random by your code: one of ten personas, one of five moods, one of four language mixes including mixed Hindi and English, one of five order situations, and either one or two intents.

Then embed all four hundred messages with any sentence embedding model and, for each batch separately, count how many messages have at least one other message in the same batch with a cosine similarity above zero point nine. Call that the near-duplicate count.

Before running anything, write down two predictions: the near-duplicate count for the plain batch, and for the steered batch.

Pass, if both hold: the steered batch's near-duplicate count is less than half the plain batch's, and each of your two predictions is within twenty-five messages of the measured count. Fail if either misses. If the steered batch does not halve the count, inspect which attribute the generator ignored, because a generator that drops an attribute from the prompt is the first thing to catch.

## The thirty-second version

Synthetic data is model-written training or test data, and it is cheap to generate but only as good as the check applied to it. A generator asked the same thing repeatedly returns its most typical patterns, so variety has to be forced by changing the prompt with code-chosen personas, topics and constraints, not by raising the temperature. The most valuable synthetic data is verified data, where an outside check like tests, a schema or an executed tool call keeps only correct examples. A test set must come from a different source than the training set, ideally real and hand-labelled, or it only measures agreement with the generator. Training generation after generation on model output with the real data replaced causes model collapse, first losing the rare tails and then narrowing the whole distribution. Accumulating synthetic data alongside real data keeps error bounded, and a flywheel from real traffic keeps the data tied to reality.

## Sources, for reading, not listening

- Self-Instruct: Aligning Language Models with Self-Generated Instructions, Wang and others, 2022: https://arxiv.org/abs/2212.10560
- Alpaca: A Strong, Replicable Instruction-Following Model, Stanford CRFM, 2023: https://crfm.stanford.edu/2023/03/13/alpaca.html
- Textbooks Are All You Need, Gunasekar and others, 2023: https://arxiv.org/abs/2306.11644
- Rephrasing the Web, Maini and others, Apple, 2024: https://arxiv.org/abs/2401.16380v1
- Scaling Synthetic Data Creation with 1,000,000,000 Personas, Tencent AI Lab, 2024: https://arxiv.org/html/2406.20094v1
- STaR: Bootstrapping Reasoning With Reasoning, Zelikman and others, 2022: https://arxiv.org/abs/2203.14465
- APIGen: Automated Pipeline for Generating Verifiable and Diverse Function-Calling Datasets, 2024: https://arxiv.org/abs/2406.18518
- Nemotron-4 340B Technical Report, NVIDIA, 2024: https://arxiv.org/abs/2406.11704
- tau-bench: A Benchmark for Tool-Agent-User Interaction in Real-World Domains, 2024: https://arxiv.org/abs/2406.12045
- AI models collapse when trained on recursively generated data, Shumailov and others, Nature, 2024: https://pmc.ncbi.nlm.nih.gov/articles/PMC11269175/
- Is Model Collapse Inevitable? Breaking the Curse of Recursion by Accumulating Real and Synthetic Data, Gerstgrasser and others, 2024: https://arxiv.org/abs/2404.01413
