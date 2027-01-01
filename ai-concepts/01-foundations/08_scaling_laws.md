# Scaling laws

## The short version

Scaling laws are the discovery that language models get better in a smooth, predictable way as you spend more on them. Make the model bigger, train it on more text, or spend more computing power, and its error on predicting the next token falls along a curve you can draw in advance. That predictability is the reason labs were willing to spend hundreds of millions of dollars on a single training run: they could estimate what they would get before they started.

The curve has a particular shape. Each time you multiply your spending by ten, you get roughly the same improvement as the last time you multiplied by ten. So progress is steady if you think in multiples, and brutally expensive if you think in dollars. Going from good to a bit better costs ten times more, and the next bit costs ten times more again.

Two refinements matter in practice. First, there is a best way to split a fixed budget between making the model bigger and training it on more data, and the first widely used answer to that question turned out to be wrong. Second, since 2024, labs have found a second place to spend compute: not in training, but at the moment the model answers, by letting it think for longer. If you hold one thing from this doc, hold this: quality improves with the logarithm of what you spend, so every choice about models, data and thinking time is a choice about where the next tenfold goes.

## The problem it solves, and where you meet it

Picture this. Your team's extraction agent gets the right answer on about seventy percent of a hard internal eval. A product manager asks whether moving from the mid-sized model in a family to the largest one will get you to ninety-five percent. The larger model costs about five times more per token. The wrong instinct is to run the eval on the big model once, see a jump to seventy-eight percent, and then either declare victory or conclude the big model is not worth it, with no sense of where the curve is heading.

The scaling view asks a different question. If you run the same eval on the small, medium and large models of one family, and plot the score against a measure of model size on a logarithmic axis, do the three points lie roughly on a line? If they do, you can see how much each multiple of size buys, and you can see immediately that reaching ninety-five percent by size alone would take several more multiples that do not exist yet. If the points are flat, size is not the bottleneck at all; the failure is in the task specification, the context or the tools. And if the curve is steep, you might get more by spending on a cheaper lever on the same axis, like letting the mid-sized model think longer or sampling several answers and voting.

The fix is to stop treating model choice as a single before-and-after test and to treat it as reading a curve. This shows up everywhere you build. It decides whether a bigger model, a fine-tune, more retrieval or a reasoning budget is the right spend. It explains why small open models trained on enormous amounts of data punch above their weight, why providers sell reasoning effort as a dial, why claims that a model suddenly gained an ability deserve scepticism, and why people talk about a data wall.

The judgment this buys you is telling apart two situations that look identical from one data point: a failure that more scale will steadily reduce, versus a failure that scale does not touch. The first is a budget decision. The second is an engineering problem that no purchase will fix.

## How it works

Start with what gets measured. During pretraining, a model is scored by its loss: the average cross-entropy on next-token prediction, which is roughly how surprised the model is by each real next token in held-out text. Lower loss means better prediction. Pretraining has its own doc in the training folder, and cross-entropy is covered in the doc on how neural networks learn in this folder.

Three quantities go into a training run. The number of parameters, which is how big the model is. The number of training tokens, which is how much text it reads. And the compute, which is the total number of arithmetic operations spent. These are linked by a simple, widely used approximation: training compute is about six times the number of parameters times the number of tokens. The reason is that every token passes through every parameter once forward and twice backward during training, and each pass costs about two operations per parameter. So the compute for a run is fixed the moment you choose a model size and a data size.

A worked example shows the rule holds. Meta's Llama three paper from 2024 reports that the flagship model, with four hundred and five billion parameters, was trained on fifteen point six trillion tokens using about three point eight times ten to the power of twenty-five operations. Six times four hundred and five billion times fifteen point six trillion comes out at almost exactly that.

Now the law. In 2020, a team at OpenAI led by Jared Kaplan trained many models of different sizes on different amounts of data and found that loss falls as a power law in each of model size, data size and compute, with trends that held over more than seven orders of magnitude. A power law means that when you plot loss against compute on logarithmic axes, you get a straight line. In plain terms, each tenfold increase in compute cuts the improvable part of the loss by the same fraction.

The improvable part matters, because loss does not go to zero. Language has inherent unpredictability: after "the meeting is on", many dates are plausible, and no model can know which one the writer meant. So the fuller form of the law, used in later work, says loss equals a floor that no model can beat, plus one term that shrinks as parameters grow, plus another that shrinks as tokens grow. Each of the two shrinking terms follows its own power law. If the model is too small, its term dominates and more data barely helps. If the data is too little, its term dominates and a bigger model barely helps.

That leads to the allocation question. Given a fixed compute budget, how should you split it between model size and tokens? The 2020 paper concluded that you should favour very large models trained on relatively modest data, stopping well before they stop improving. In 2022, a DeepMind team led by Jordan Hoffmann revisited this with over four hundred models ranging from seventy million to over sixteen billion parameters, trained on five billion to five hundred billion tokens. They found that model size and data should grow together: every doubling of parameters should come with a doubling of tokens. By that standard, the big models of the time were badly undertrained.

They proved it with a model called Chinchilla: seventy billion parameters trained on about one point four trillion tokens, using the same compute as their earlier two hundred and eighty billion parameter model, Gopher, which had seen about four times less data. Chinchilla beat Gopher and other larger models across a wide range of tasks, reaching sixty-seven and a half percent on the Massive Multitask Language Understanding benchmark, or MMLU,, more than seven points above Gopher. The widely quoted rule of thumb from this work is roughly twenty training tokens per parameter for a compute-optimal run.

Then comes the step from loss to abilities. Loss is smooth and predictable. What you care about, like accuracy on a benchmark or success on a task, is not the same thing. A small drop in loss can mean a large change in whether the model gets a multi-step answer entirely right. Labs now predict downstream performance in two stages: first predict how the model's probability on correct answers will improve with compute, then map that probability to accuracy with an S-shaped curve. The Llama three paper reports that this two-step method, extrapolated across four orders of magnitude of compute, predicted its flagship's score on a reasoning benchmark quite accurately.

Finally, the second axis. Everything above is about training compute. In September 2024, OpenAI's post introducing its o-one reasoning model showed performance improving smoothly with two things: more reinforcement learning compute during training, and more time spent thinking at answer time. That opened a second curve, test-time compute, which is a way of spending compute per question instead of once during training.

Three consequences you can observe. First, improvements arrive on a log scale, so a model one size up in a family gives a noticeable but not transformative gain, and closing the last few percent on a hard task by size alone is usually unaffordable. Second, small models trained on far more data than the twenty-to-one rule are common, and they are good, because the rule optimises training cost, not serving cost. Third, when a provider offers a reasoning effort or thinking budget setting, you are choosing a point on that second curve.

## The picture to hold in your head

Picture a student preparing for the hardest exam of their life, with a notebook and a library.

The notebook is the model's parameters. A bigger notebook has more pages and can hold more detailed notes. The library is the training data. Every book the student reads is a batch of tokens. The student's study hours are compute, and here is the key rule: every time the student reads a page from the library, they must go through the entire notebook and revise every page of notes in light of it. So the cost of reading one page grows with the size of the notebook. Total study hours are notebook size times pages read, which is the six-times-parameters-times-tokens rule.

The student's exam score is the loss. Early on, every hour of study helps a lot. Later, each extra hour helps less, and the pattern is regular: doubling total study hours always buys about the same improvement, never more. That is the power law.

There is a floor. Some exam questions are genuinely ambiguous, and no student, however prepared, can get them all right. That is the irreducible loss.

Now the allocation question. The student has a fixed number of hours. One option is a huge notebook and a short reading list: most of the notebook stays vague, because there was not enough reading to fill it. Another is a tiny notebook and an enormous reading list: the student reads everything but cannot hold it all, and later books overwrite earlier notes. The best result comes from matching the notebook size to the reading list. Kaplan's team leaned toward the big notebook; Chinchilla showed the reading list needed to grow just as fast, at roughly twenty pages read for every page of notebook.

Then consider how the notebook will be used. If this student will be consulted millions of times after the exam, carrying a giant notebook to every consultation is expensive. It is better to use a smaller notebook and spend many more study hours filling it very carefully, even though that is not the cheapest way to pass the exam itself. That is overtraining, and it is why small production models read far more than twenty pages per page.

The library is finite. Eventually the student has read every good book. They can reread books, which helps less each time, or have other students write new books for them, which can help if carefully checked and can poison the notes if not. That is the data wall and synthetic data.

And the exam itself can allow scratch paper. If the student may work through a problem step by step, checking and retrying, they can answer harder questions with the same notebook. More time per question buys more score, along its own curve. That is test-time compute.

What the analogy gets right: cost grows with notebook size times reading, diminishing but regular returns, the floor, the balance between notebook and reading, the serving-cost argument for smaller notebooks, the finite library and scratch paper as a separate spend.

Where it breaks. A model does not store books as notes on pages; knowledge is spread across parameters in overlapping ways, which has its own doc on interpretability in the safety folder. The exam score in the analogy feels like accuracy, but loss is average surprise on next tokens, which is smoother than any accuracy score. And a student's revision strategy changes as they learn, while a fixed training recipe does not; improvements to the recipe itself, like better data filtering, shift the whole curve rather than moving along it. Keep the student for allocation and for the second axis, but be careful using it for abilities.

## The types, from simple to deep

### The Kaplan scaling laws

The first systematic result, from OpenAI in 2020. Loss falls as a power law in parameters, in data and in compute, over more than seven orders of magnitude. The paper also found that architectural details like the ratio of width to depth mattered little within a wide range, and that larger models were more sample-efficient, learning more from each token.

In the student picture, this is the discovery that study hours buy score on a regular curve, and that a bigger notebook learns more per page read. You would use this result to justify planning: it is what made it reasonable to train a large model once, expensively, and expect a predictable gain. Its cost, as it turned out, was the allocation advice. The conclusion to favour very large models on modest data came partly from how the experiments were set up, including training schedules that were not tuned for each run length. Following it produced models like GPT three and Gopher, large and, by later standards, undertrained.

### Chinchilla and compute-optimal training

The 2022 DeepMind correction. Using three different methods to find the best split of a fixed budget, all three agreeing, the team concluded that parameters and tokens should be scaled in equal proportion. Chinchilla, at seventy billion parameters and about one point four trillion tokens, beat models four times its size trained on the same compute.

In the student picture, this is matching the notebook to the reading list. You would use it when the goal is the best model for a fixed training budget, which is the right goal for research and for one-off frontier runs. Its practical rule of thumb, about twenty tokens per parameter, is worth remembering as a reference point, not as a law of nature; later replication attempts have argued over the precise fitted numbers. Its cost is that it ignores what happens after training. A compute-optimal model is the cheapest way to reach a given loss, not the cheapest way to serve it.

### Inference-aware scaling and overtraining

The correction to Chinchilla for the real world. A 2023 paper by Nikhil Sardana and colleagues added inference cost to the calculation and found that when a model will serve a large volume of requests, on the order of a billion, the best choice is a model smaller and trained longer than Chinchilla-optimal. Serving cost scales with parameters, so shrinking the model and paying more once during training wins over its lifetime.

This is now standard practice. The Llama three paper says plainly that its smaller models were trained for much longer than is compute-optimal, and that they performed better than compute-optimal models at the same inference budget. The Llama three family was trained on over fifteen trillion tokens, so its eight billion parameter model saw close to two thousand tokens per parameter, far beyond the twenty-to-one reference. Epoch AI's 2024 analysis estimated the seventy billion parameter Llama three at about ten times overtrained.

In the student picture, this is the heavily consulted student with a small, carefully filled notebook. You would favour overtrained models for anything you serve at volume: routing, classification, extraction, and the worker steps in your agents. The cost is that extra training has diminishing returns too, and that the extra tokens have to come from somewhere, which leads straight to the data wall. Small models and distillation have their own doc in the training folder.

### Emergent abilities, and the debate

In 2022, a paper by Jason Wei and colleagues, Emergent Abilities of Large Language Models, described abilities that seemed absent in smaller models and then appeared sharply at a certain scale, such as multi-step arithmetic or certain reasoning benchmarks. On a plot of accuracy against model size, these look like a flat line near chance followed by a sudden jump.

In 2023, Rylan Schaeffer and colleagues at Stanford argued in Are Emergent Abilities of Large Language Models a Mirage that much of this sharpness comes from the metric, not the model. If you score a multi-step answer as fully right or fully wrong, then a model that is steadily improving at each step will score near zero until each step is reliable enough, and then suddenly score well. When the same models are scored with continuous metrics, such as the probability assigned to the correct answer or partial credit, the improvement looks smooth and predictable.

In the student picture, the exam marks a five-step problem as all or nothing. The student's understanding of each step improves steadily, but the grade stays at zero until they get all five steps right at once. The jump is in the grading, not in the student.

You would use this debate to read capability claims critically. The practical lesson is to measure with continuous metrics where you can, like the log probability of correct answers, so you can see progress coming. The honest caveat is that the debate is not fully settled: some researchers argue that certain capabilities do change qualitatively with scale, and that smoothness under a chosen metric does not make the practical jump in usefulness any less real. For your purposes, the point is that an all-or-nothing score hides trends that a graded score reveals.

### Compute trends and the data wall

The supply side of scaling. Epoch AI, a research group that tracks these trends, estimated in 2024 that training compute for frontier models grew about four to five times per year from 2010 to mid-2024. Hardware, larger clusters and bigger budgets have all contributed. That growth has to be fed with data, because a compute-optimal run needs tokens in proportion to parameters.

Epoch's 2024 estimate put the effective stock of quality human-written public text at roughly three hundred trillion tokens, with wide uncertainty, from about one hundred trillion to about one thousand trillion. Under current trends, they projected that models would be trained on close to all of it at some point between 2026 and 2032, sooner if models are heavily overtrained. At the NeurIPS conference in December 2024, Ilya Sutskever, a co-founder of OpenAI, described this as peak data, saying that compute keeps growing but we have but one internet.

In the student picture, this is the library running out of new books. The responses fall into a few families, each with its own doc. Repeat data for more passes, which helps but with quickly diminishing returns. Filter harder and weight the best data more, which shifts the curve. Use data that was not in the public web, such as licensed, private or multimodal data; multimodal models have their own doc in the architectures folder. Generate synthetic data, which works when the outputs can be checked and risks a slow degradation called model collapse when they cannot; synthetic data has its own doc in the training folder. As of late 2026, how binding the data wall really is remains debated, and labs disclose little about their data mixtures.

### The second scaling axis: post-training and test-time compute

The newest shift. Instead of spending all compute once on pretraining, spend more on reinforcement learning after pretraining, and spend more per question at answer time. OpenAI's September 2024 post on o-one showed smooth improvement with both, and noted that the constraints on scaling this approach differ substantially from those of pretraining. Reinforcement learning with verifiable rewards, the main method behind this, has its own doc in the training folder.

Test-time compute can be spent in several ways: writing a long chain of thought before answering, sampling many answers and voting, or generating candidates and checking them with a verifier. A 2024 paper by Charlie Snell and colleagues at Berkeley and Google found that allocating test-time compute adaptively, per prompt, was more than four times as efficient as simply sampling many answers and picking the best. In a comparison with matched total compute, a smaller model with more thinking outperformed a model fourteen times larger, but only on problems where the smaller model already had a reasonable success rate. On problems it could not solve at all, more thinking did not substitute for a bigger model.

In the student picture, this is the scratch paper. A student who roughly knows the material gains a lot from time to work carefully. A student who never learned the topic gains little, however long they sit there. Training compute builds the knowledge; test-time compute helps use it.

You would reach for this axis when the task has a checkable answer and a mid-sized model is already partly successful: maths, code with tests, structured planning. The costs are latency, since thinking tokens are generated one at a time, and money, since you pay per token for every one of them, on every request. That is the crucial economic difference: pretraining compute is paid once and amortised across every user, while test-time compute is paid again on each call. Reasoning models and thinking budgets have their own doc in the reasoning folder, and the cost trade-offs of routing between models have their own doc in the inference folder.

## What to do with this, and when to ignore it

The defaults to carry into your work. Think in multiples. When comparing models, ask what each tenfold in cost buys, and expect the gain to shrink in absolute terms at every step. A model one size up rarely turns a failing system into a working one.

Read the curve before buying. When a model family offers several sizes, run your eval on at least three of them and plot the results against size on a logarithmic axis. A clear slope says scale is your lever and lets you estimate what the next size buys. A flat line says the problem is elsewhere: context, retrieval, tools or task definition.

Use graded metrics. Track the log probability of correct answers, partial credit or pass rates over many samples, not only all-or-nothing accuracy, so you can see whether a change is moving you toward success before it crosses the line. The eval docs in the quality folder cover building these.

Prefer small, heavily trained models for volume. For worker steps in agents, classification and extraction, an overtrained small model is usually the best value, and it may be fine-tuned further for your task.

Treat reasoning effort as a budget. Turn it up for hard, checkable steps where the model is already partly right, and keep it low for routing, formatting and easy lookups. Measure accuracy against thinking tokens on your own eval, because the curve for your task is what matters.

When to ignore this. Scaling laws describe averages over huge data sets and training runs. They say little about one specific prompt or one specific bug, and they do not tell you which model is better on your task. If your failures come from missing context, wrong tools or an ambiguous spec, no amount of scaling insight will help; fix the system. And treat any precise extrapolation from a vendor, or from a blog post, about when a capability will arrive as a forecast with wide error bars, not a law.

## Scenarios where this pays off

### Will the bigger model fix it

Symptom: an agent step fails on about thirty percent of hard cases, and the team wants to move to the largest model in the family at several times the cost. Underneath, gains from size come on a logarithmic curve, and the failure might not be size-limited at all. The fix is to run the eval on the small, medium and large sizes and plot them. If the slope is clear, estimate what the larger size buys and compare it to the cost. If it is flat, investigate the context and tools instead, and do not spend the money.

### The small model beats expectations

Symptom: a small open model of around eight billion parameters matches a much larger older model on your extraction task, and a colleague assumes the benchmark is wrong. Underneath, the small model was trained on far more tokens than a compute-optimal recipe would use, because its makers optimised for serving cost, and the older large model was undertrained by modern standards. The fix is to trust your own eval, and to default to small, heavily trained models for high-volume steps while reserving large models for steps where the eval shows a real gap.

### The reasoning dial helps one step and wastes money on another

Symptom: turning a reasoning model's effort setting to high improves a planning step a lot, but the monthly bill jumps and a routing step shows no improvement. Underneath, test-time compute helps most where the model is already partly successful and the problem benefits from step-by-step work, and it is paid per request rather than once. The fix is to set effort per step: high for planning and code generation with tests, low for routing and formatting, with each choice backed by a plot of accuracy against thinking tokens from your own eval.

### The capability appears out of nowhere

Symptom: a new model release is described as having suddenly gained the ability to do a task your product needs, after previous versions scored near zero. Underneath, an all-or-nothing metric can make steady improvement look like a jump, and the new model might be only somewhat better at each step. The fix is to test with a graded metric on your own data: score partial progress or per-step correctness across model versions. If the trend was visible all along, you can plan the next upgrade; if the jump is real on your data, you have evidence rather than marketing.

### Fine-tuning data gives less each time

Symptom: fine-tuning a model on two thousand labelled examples gave a big improvement, four thousand gave a smaller one, and eight thousand gave less still, and the team wonders whether the pipeline broke. Underneath, gains from data follow a power law, so each doubling buys a similar and shrinking absolute gain. The fix is to plot accuracy against the logarithm of example count, extrapolate to see what the next doubling would buy, and compare that with improving data quality or label consistency, which can shift the whole curve. Fine-tuning has its own doc in the training folder.

## Questions to answer out loud

Why is training compute about six times parameters times tokens?

Pause and answer.

Every training token passes through every parameter in a forward pass and a backward pass, and the backward pass costs about twice the forward pass. Each pass costs about two arithmetic operations per parameter per token, a multiply and an add, so one forward plus one backward comes to about six operations per parameter per token. Multiply by the number of tokens and you get total compute.

What did Chinchilla change about how labs allocate a training budget?

Pause and answer.

The earlier view favoured very large models on modest data. Chinchilla's experiments on over four hundred models found that parameters and tokens should grow in equal proportion, roughly twenty tokens per parameter at the optimum, and demonstrated it by training a seventy billion parameter model on about one point four trillion tokens that beat a two hundred and eighty billion parameter model trained with the same compute.

Why do labs deliberately train small models far past the compute-optimal point?

Pause and answer.

Compute-optimal minimises training cost for a given loss, but serving cost scales with parameters and is paid on every request. For a model serving a large volume of traffic, a smaller model trained on many more tokens reaches the target quality with much cheaper inference, so the extra one-time training cost is recovered over its lifetime.

What is the argument that emergent abilities are a mirage?

Pause and answer.

Many emergent jumps were measured with all-or-nothing metrics, such as exact match on a multi-step answer. If per-step reliability improves smoothly with scale, the chance of getting every step right stays near zero until per-step reliability is high, then rises quickly, so the metric shows a jump. Scored with continuous metrics like the probability of the correct answer, the same models improve smoothly.

How does test-time compute differ from training compute, economically and in what it can do?

Pause and answer.

Training compute is spent once and amortised across every request, while test-time compute is spent again on every request as extra generated tokens, adding latency and cost each time. Test-time compute helps a model use what it already knows, through longer reasoning, sampling and verification, so it works well where the model is partly successful, but it cannot substitute for knowledge the model never learned.

## The practice problem

Goal: fit a scaling curve yourself and test whether it predicts a model you have not measured.

Setup: the EleutherAI Pythia suite is a set of models of different sizes all trained on the same data in the same order, which makes it ideal for this. Load the seventy million, one hundred and sixty million, four hundred and ten million and one billion parameter Pythia models with the Hugging Face transformers library. Take a held-out text you choose, such as a few long Wikipedia articles published after the Pythia training data was collected, and cut it into about fifty thousand tokens. For each model, compute the average per-token cross-entropy loss on that text. For each model, count its non-embedding parameters directly from the loaded model rather than trusting the name.

Before measuring anything, write down in a text file two predictions. First, your gut estimate of how much lower the loss of the one billion model will be than that of the seventy million model, as a percentage. Second, after measuring only the first four models but before fitting anything, your guess of the loss of the one point four billion parameter Pythia model.

Then measure the four models, fit a straight line to the logarithm of loss against the logarithm of non-embedding parameters, and use the line to predict the loss of the one point four billion model. Only then load and measure that model.

Pass criteria. You pass only if all of these hold. The fitted line's extrapolated prediction for the one point four billion model is within three percent of its measured loss. Your gut estimate of the loss drop from seventy million to one billion is within ten percentage points of the measured drop. If either fails, you fail, and the write-up must say which one missed, and whether the miss came from the curve itself, such as a bend that a straight line cannot capture because of the irreducible floor, or from your intuition about how fast returns diminish.

## The thirty-second version

Training compute is about six times parameters times tokens, because every token passes forward and backward through every parameter. Loss falls as a power law in parameters, data and compute, so each tenfold in spending buys a similar fraction off the improvable loss, above a floor that no model can beat. Chinchilla showed that parameters and tokens should grow together, at roughly twenty tokens per parameter for the cheapest training, but serving cost makes labs train small models far longer than that. Apparent sudden abilities often come from all-or-nothing metrics on steadily improving models, so graded metrics reveal trends early. Compute has grown about four to five times a year, and quality public text is finite, which is the data wall. Test-time compute is a second axis, paid on every request, that helps a model use what it already knows but cannot replace what it never learned.

## Sources, for reading, not listening

- https://arxiv.org/abs/2001.08361v1
- https://arxiv.org/abs/2203.15556
- https://ar5iv.labs.arxiv.org/html/2407.21783
- https://arxiv.org/abs/2401.00448v3
- https://arxiv.org/abs/2206.07682v2
- https://arxiv.org/abs/2304.15004v2
- https://epoch.ai/blog/training-compute-of-frontier-ai-models-grows-by-4-5x-per-year
- https://epoch.ai/blog/will-we-run-out-of-data-limits-of-llm-scaling-based-on-human-generated-data
- https://the-decoder.com/openai-co-founder-says-ai-is-reaching-peak-data-as-it-hits-the-limits-of-the-internet/
- https://openai.com/index/learning-to-reason-with-llms/
- https://arxiv.org/abs/2408.03314
