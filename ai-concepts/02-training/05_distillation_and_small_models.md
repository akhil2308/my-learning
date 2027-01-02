# Distillation and small models

## The short version

Distillation is how you teach a small model to do what a big model does. Instead of training the small model only on the raw right answers, you let it learn from the big model's full opinion about every answer: not just which word is best, but how likely every other word was. That richer signal teaches far more per example than a plain right or wrong, so the small model ends up much better than it would be if you trained it alone on the same data.

Why anyone bothers: big models are slow and expensive to run, and most of what a product asks a model to do is narrow and repetitive. A small model that has been taught well can answer in a fraction of the time, for a fraction of the cost, and sometimes on the user's own phone or laptop with no network at all.

The big model is called the teacher and the small model is called the student. Almost every small open model you have heard of in the last two years was made partly this way. And the same idea runs inside the systems you build: a frontier model plans and designs, and small, taught models carry out the repetitive steps.

The one idea to keep from this doc is that a student can only learn what fits in it and only learns well from the situations it will actually face. Most distillation failures are one of those two things.

## The problem it solves, and where you meet it

Picture your agent-building platform a few months from now. A large customer runs a support agent built as a supervisor graph in LangGraph. Every incoming message first goes through a routing node that decides which of twelve specialist sub-agents should handle it, and it also extracts three fields: the product, the urgency, and whether the customer sounds angry. The router runs on a frontier model through an API because that was the fastest way to ship. It is accurate. It is also the single biggest line on the customer's bill, because it runs on every message, and it adds the better part of a second to every response before any real work starts.

Your first instinct is the obvious one. You have six months of logs. Each log has the customer message and the frontier model's routing decision. You take fifty thousand of them, fine-tune a small open model of a couple of billion parameters to reproduce the decisions, and evaluate on a held-out slice of the same logs. It scores close to the frontier model. You ship it.

A week later, things go wrong in two ways. First, the long tail: messages in mixed Hindi and English, messages that paste a stack trace, messages that ask two things at once. The small model gets these badly wrong, far worse than its test score suggested. Second, a stranger failure: on multi-turn conversations, once the small model makes one slightly odd extraction early, the next turns drift further off, as if it has never seen a conversation go wrong before. It has not. Every training example it ever saw came from the frontier model's clean, correct trajectories.

The real causes are specific. The test set was drawn from the same pool as the training set, so it hid the long tail. The training signal was only the teacher's final chosen answer, one label per example, which throws away most of what the teacher knew about how close the alternatives were. And the student was only ever shown the teacher's own paths, never its own mistakes, so it never learned how to recover from them. That last problem has a name, exposure bias, and it is the main thing modern distillation methods fix.

The fix looks like this. Keep the frontier model as the teacher. Where you can get the teacher's probabilities over tokens, train on those rather than just its chosen answers. Sample the training situations from the student's own outputs on real traffic, and have the teacher grade each of the student's steps, which is called on-policy distillation. Build the test set from freshly logged real messages, labelled by hand, including the ugly ones. And keep a cheap escape hatch: when the small model is unsure, route the message to the frontier model.

Where you meet distillation in real systems. Nearly every small open model release is distilled from a bigger sibling: Google's Gemma two small models, Meta's Llama three point two one and three billion parameter models, NVIDIA's Minitron family, Apple's on-device model, and the DeepSeek R one distilled models. Inside products, you meet it whenever a team moves a narrow step of an agent from a frontier model to a small one. And you meet it as a security and legal issue, because distilling a competitor's model through its API is exactly what labs now detect and forbid.

The judgment this buys you is telling apart two situations that look identical on a dashboard: the small model is bad at this task because it is too small to hold the skill, and the small model is bad at this task because it was taught badly. The first needs a bigger student or a narrower task. The second needs a better teaching signal and better data, and is usually the real answer.

## How it works

Start with what a model outputs. At every position a language model produces a score for every token in its vocabulary, and the softmax function turns those scores into probabilities that add up to one. Tokenization has its own doc at 01-foundations/03_tokenization.md, and the softmax and sampling step has its own doc at 01-foundations/07_sampling_and_decoding.md.

Step one: notice what ordinary training throws away. In pretraining and fine-tuning, the target at each position is the one token that actually came next in the data. The loss, called cross-entropy, only asks how much probability the model put on that one token. This target is called a hard label. It says the right answer is "Paris" and that every other token is equally wrong. But a good model knows that "the French capital" is a fine continuation too, and that "banana" is absurd. A hard label cannot say that.

Step two: use the teacher's whole distribution as the target. Run the teacher on the same text, take its probabilities over the whole vocabulary at each position, and train the student to match that distribution. This target is called a soft label. The idea was named and popularised in a 2015 paper by Geoffrey Hinton, Oriol Vinyals and Jeff Dean. Hinton called the information in the small probabilities dark knowledge: the teacher's sense of which wrong answers are nearly right. One training example now carries a ranked opinion over tens of thousands of options instead of one correct token, so the student learns much more per example.

Step three: measure the mismatch with a divergence. The standard measure of how far one probability distribution is from another is the Kullback-Leibler divergence, or KL divergence. It is zero when the two distributions match and grows as they disagree. Forward KL, which is the classic choice, averages over what the teacher thinks is likely, so it punishes the student for putting low probability anywhere the teacher puts high probability. That pushes the student to spread itself over everything the teacher considers possible. Reverse KL averages over what the student thinks is likely, so it punishes the student for putting probability where the teacher would not. That pushes the student to pick the teacher's main mode and commit to it. For a small student that cannot copy everything, committing to the teacher's best behavior is often what you want, and reverse KL is the choice in most recent language model work.

Step four: soften with temperature. A confident teacher puts nearly all its probability on one token, and the tiny leftover probabilities on the rest carry the dark knowledge but barely affect the loss. Hinton's trick was to divide the teacher's scores by a temperature above one before the softmax, for both teacher and student during training. That flattens the distribution so the second and third choices become visible in the loss. The paper also scales the soft loss by the square of the temperature so that its gradients stay comparable in size to the hard loss, and mixes the two losses. At serving time the student runs at temperature one as usual.

Step five: decide where the training text comes from. This is the choice that matters most for language models, and it has three options. You can use a fixed corpus of existing text and run the teacher over it to get soft labels, which is what pretraining-scale distillation does. You can have the teacher generate responses and train the student to imitate them, which is called sequence-level distillation, after a 2016 paper by Yoon Kim and Alexander Rush. Or you can have the student generate responses and have the teacher grade every token of them, which is on-policy distillation. The first two are off-policy: the student learns from text it did not write.

Step six: understand why the source of text matters. A student trained only on the teacher's text learns what to do in the situations the teacher gets into. At serving time, the student writes its own text, one token at a time, and each token becomes part of the input for the next. After its first small mistake, it is in a situation the teacher never got into, so it has no training for it, and errors compound. That is exposure bias. On-policy distillation removes it by construction: the training situations are exactly the ones the student creates, mistakes included, and the teacher says at each step what it would have done there.

Step seven: accept the capacity limit. A student with a fraction of the teacher's parameters cannot hold everything the teacher holds. Distillation transfers the skills that fit. Narrow skills, like routing, extraction, a fixed format, or a reasoning style for maths problems, fit surprisingly well into small models. Broad world knowledge, like obscure facts across every domain, does not. What you observe: a distilled student often matches the teacher on the task you distilled and falls well behind on everything else.

## The picture to hold in your head

Think of a master chef training an apprentice who will run a small branch kitchen.

The hard-label way is showing the apprentice only finished plates. Here is the dish, it is correct, copy it. The apprentice learns something, but not why, and not what the acceptable alternatives were.

Soft labels are the master tasting alongside the apprentice and giving a full opinion at each step: mostly salt here, a squeeze of lemon would also be fine, a little butter is acceptable, sugar would be a disaster. That is the teacher's full probability distribution. The apprentice learns the shape of good judgment, not just one outcome.

Temperature is asking the master to talk less bluntly. A very confident master only ever says "salt" and never mentions the runners-up. Asking them to think aloud makes the lemon and the butter audible, so the apprentice hears them.

Off-policy distillation is the apprentice studying the master's recipe cards and watching the master cook. Sequence-level distillation is a stack of recipe cards the master wrote out specially. It works, until the apprentice is alone in the branch kitchen, oversalts the stock, and has no idea how to recover, because the master never oversalted anything in front of them. That is exposure bias.

On-policy distillation is the apprentice cooking in their own kitchen while the master stands beside them and tastes every step, saying at each one what they would have done from exactly this point, mistakes and all. The master does not take over the pan. The apprentice keeps their own dish and gets a correction at every step.

The capacity limit is the branch kitchen being small. It has two burners and one oven. The master can teach the branch to make the twelve dishes on its menu as well as the main restaurant does. The master cannot teach it to make all three hundred dishes of the main restaurant, because there is not enough room or equipment.

What the picture gets right: the value of graded opinions over single answers, why learning in your own kitchen beats studying cards, and why a small kitchen should have a short menu.

Where it breaks: a real master explains with reasons, and a teacher model gives only numbers, a probability for each token with no explanation. And in the real method, the student sometimes disagrees with the teacher in a way that would be better, but the loss still pulls it toward the teacher. So distillation mostly pulls the student toward the teacher, not past it. Reinforcement learning with verified rewards can push past a teacher, and that has its own doc at 02-training/03_reinforcement_learning_with_verifiable_rewards.md.

## The types, from simple to deep

### Training on teacher outputs, the plain version

What it is: generate answers with a strong model, then fine-tune a small model on those answers as if they were human-written examples. This is sequence-level distillation, though many people just call it fine-tuning on synthetic data.

The mechanism is ordinary supervised fine-tuning, covered in 02-training/04_fine_tuning_and_lora.md. The only difference is that the targets were written by a model. The generation side is its own topic, with its own doc at 02-training/06_synthetic_data.md.

When to pick it: when the teacher is behind an API that gives you only text, not probabilities. This is the most common situation for product teams, because closed frontier APIs return at most a handful of top probabilities per token.

What it costs: you pay for every teacher generation, and you get the weakest signal of the methods here, one answer per prompt. You also inherit exposure bias. In the chef picture, this is the stack of recipe cards.

A striking example of how far it goes: DeepSeek published six distilled models in January 2025, made by fine-tuning Qwen and Llama base models, from one and a half to seventy billion parameters, on about eight hundred thousand samples generated with their R one reasoning model. Plain fine-tuning, no reinforcement learning. Their thirty-two billion parameter distilled model scored seventy-two point six percent on the AIME 2024 maths benchmark. A model of the same size trained from the same base with their large-scale reinforcement learning recipe scored forty-seven. Their conclusion was that for small models, distilling from a stronger model beats trying to grow the skill with reinforcement learning, though pushing the frontier itself still needs stronger base models and more reinforcement learning.

### Logit distillation, the classic version

What it is: the Hinton method. Run the teacher on the same inputs, take its full probability distribution at every position, and train the student to match it with a KL divergence loss, usually mixed with the ordinary hard-label loss.

The mechanism is steps two to four. The word logits just means the raw scores before the softmax.

When to pick it: when you own or can run the teacher, so you can read all its probabilities, and when teacher and student share a tokenizer, so position by position their vocabularies line up. Distilling across different tokenizers is possible but messy, and is an active research area.

What it costs: you need to run the teacher forward on every training token, and storing full distributions over a vocabulary of over a hundred thousand tokens is enormous, so real systems either compute the teacher live during training or keep only the top few dozen probabilities per position. In the chef picture, this is the master tasting and grading every step, on the master's own cooking.

The evidence that it works at scale comes from small model releases. Google trained its Gemma two two and nine billion parameter models with distillation from a larger model, on two trillion and eight trillion tokens respectively, which the report says is more than fifty times the compute-optimal amount for their size. In an ablation, a two billion parameter model trained on five hundred billion tokens averaged sixty-seven point seven on three benchmarks when distilled from a seven billion parameter teacher, against sixty point three trained from scratch. The idea is that a teacher's soft labels let you keep extracting useful signal from data long after hard labels would have stopped teaching much. Compute-optimal training, and why you might train small models far past it, has its own doc at 01-foundations/08_scaling_laws.md.

Logit distillation is also the classic older example: DistilBERT in 2019 reported a model forty percent smaller and sixty percent faster than BERT that kept ninety-seven percent of its language understanding, trained with a loss that combined the hard-label loss, the distillation loss and a term aligning hidden states.

### Pruning plus distillation

What it is: instead of starting the student from scratch, start from the teacher itself, cut it down, and then use distillation to heal the damage.

The mechanism: estimate how important each part of the teacher is, by running a small calibration set through it and measuring how much each layer, attention head and hidden channel contributes. Remove the least important ones. Removing whole layers is called depth pruning, and shrinking the width of layers is called width pruning. The cut model is now broken in places. Retrain it with logit distillation from the uncut teacher, which is much cheaper than training from zero because most of the knowledge survived the cut.

NVIDIA's Minitron work is the clearest public recipe. They pruned Llama three point one eight billion parameters down to four billion and found width pruning generally beat depth pruning after retraining. They also first fine-tuned the teacher on their own distillation data, which they call teacher correction, because the teacher gave poorer guidance on data unlike what it was trained on. Their earlier study on their own Nemotron models reported needing up to forty times fewer training tokens per additional model than training from scratch. Meta's Llama three point two one and three billion parameter text models were also made by pruning, with logits from Llama three point one eight and seventy billion parameter models used to recover performance.

When to pick it: when you want a family of sizes from one big model and you control the training pipeline. It is a lab or serious platform technique, not a weekend one.

What it costs: engineering effort, a calibration and evaluation loop for choosing what to cut, and the usual capacity limit. In the chef picture, this is taking an experienced chef from the main kitchen, assigning them to the small branch, and retraining them on its short menu, instead of hiring a new cook off the street.

### On-policy distillation

What it is: the student generates its own responses, and the teacher scores every token of them, giving a dense correction at every step.

The mechanism: for each prompt, sample a response from the student. Run the teacher on that same response and read the teacher's probability for each token the student chose. The per-token training signal is the reverse KL at that token, which in practice is the student's log probability of its token minus the teacher's log probability of the same token. Where the student chose something the teacher finds unlikely, that is a strong push away. Where the student chose what the teacher would have chosen, there is almost no push. The method was formalised in 2023 by Rishabh Agarwal and colleagues at Google as generalized knowledge distillation, and made widely known in late 2025 by a Thinking Machines Lab write-up.

Why it is so efficient: it combines the best of the two other families. Like reinforcement learning, it trains on the student's own outputs, so it fixes exposure bias. Like distillation, it gives a signal at every token instead of one pass or fail at the end of a long response. Reinforcement learning has to discover which of thousands of tokens caused the failure. On-policy distillation is told directly.

The numbers from that write-up, which rely partly on Alibaba's Qwen three technical report: starting from an eight billion parameter student already fine-tuned on four hundred thousand teacher-written reasoning examples, which scored sixty percent on AIME 2024, about one hundred and fifty steps of on-policy distillation reached about seventy percent. They estimated that reaching the same score with more plain fine-tuning would need around two million examples and many times more compute. The Qwen three report's own comparison put reinforcement learning at about seventeen thousand nine hundred GPU hours against about eighteen hundred for on-policy distillation, with on-policy distillation also scoring higher.

The same write-up showed a second use that matters for product work. They fine-tuned a model on internal documents to teach it company knowledge, which raised its score on internal questions but dropped its instruction-following score from eighty-five to forty-five percent, classic catastrophic forgetting. Then they ran on-policy distillation using the original model as the teacher, on general chat prompts. Instruction-following came back to eighty-three percent while most of the new knowledge stayed. So distillation is also a repair tool: the old model teaches the new one to behave like itself again. Forgetting is covered in 02-training/04_fine_tuning_and_lora.md.

When to pick it: when you can run the teacher to get per-token probabilities on arbitrary text, teacher and student share a tokenizer, and you care about the student's behavior over long or multi-step outputs, which is exactly the agent case.

What it costs: you need the teacher running during training, a sampling loop for the student, and infrastructure close to a reinforcement learning setup. A closed API that returns only text cannot be the teacher here. In the chef picture, this is the master tasting the apprentice's own cooking at every step.

### Small models and on-device models

What it is: not a training method but the destination. A small language model is loosely anything from a few hundred million to around ten billion parameters, small enough to serve cheaply on one GPU or to run on a phone or laptop.

The mechanism that makes them work is a stack of the ideas above and in neighbouring docs: distillation from a large teacher, training on far more tokens than compute-optimal, aggressive quantization so the weights take fewer bits, which has its own doc at 04-inference/04_quantization.md, and architecture choices that save memory.

Two concrete examples show the design pressure. Apple's 2025 on-device model has about three billion parameters, compressed to two bits per weight with quantization-aware training, with low-rank adapters added to recover lost quality. It splits its layers into two blocks and lets the second block reuse the first block's key value cache, which the report says cuts cache memory and time to first token by about thirty-seven and a half percent. It was distilled from a larger mixture-of-experts teacher. Google's Gemma three two hundred and seventy million parameter model, from August 2025, goes further down: about one hundred and seventy million of its parameters are in the embedding table, because of a vocabulary of about a quarter of a million tokens, and only about one hundred million are in the transformer blocks. Google positions it explicitly not as a chat model but as a base to fine-tune for one narrow, high-volume task like extraction, sentiment or routing.

When to pick a small model: the task is narrow and repeated, latency or cost dominates, data must stay on the device for privacy, or the app must work offline. The anchor picture's branch kitchen with a short menu is exactly this.

What it costs: broad knowledge, long-context reliability, and robustness to unusual inputs. A small model is sharp on its menu and brittle off it.

### Frontier designs, small models execute

What it is: an architecture pattern for agent systems. A large model does the open-ended work, such as planning, decomposing tasks and handling the rare hard cases, and small specialised models do the narrow, high-volume steps, such as routing, extraction, classification and formatting tool calls.

The mechanism ties this doc to your day job. A 2025 NVIDIA position paper titled Small Language Models are the Future of Agentic AI argued that most calls an agent makes are narrow and repetitive, that a fine-tuned small model can handle them, and that serving a seven billion parameter model is, citing other sources, ten to thirty times cheaper than serving a model of seventy to one hundred and seventy-five billion parameters. It estimated, not measured, that roughly forty to seventy percent of model calls in three open agent frameworks could be handed to small models. It proposed a loop: log the agent's internal model calls, remove personal data, cluster the calls into recurring task types, pick a small model per cluster, fine-tune it, optionally distilling from the large model, and repeat as usage changes.

This is the same pattern as model routing and cascades, covered in 04-inference/06_cost_latency_and_routing.md, and the supervisor and planner-executor architectures in 07-agents/02_agent_architectures_and_multi_agent.md. Distillation is the step that turns the frontier model's logged behavior into a small model for one node of the graph.

What it costs: one more model per task type to train, version, evaluate and monitor, and a routing decision that can itself be wrong. In the chef picture, this is a restaurant group where the head chef designs the menus and handles the special orders, and a set of branch kitchens each cook a short menu at volume.

### Distillation through an API, and why labs fight it

What it is: using a competitor's model as your teacher by sending it millions of prompts through its public API and training on the responses. Technically this is just sequence-level distillation. Legally and commercially, it is what most frontier labs' terms of service forbid for building competing models.

In February 2026, Anthropic published a report describing what it called distillation attacks: campaigns that it said used about twenty-four thousand fraudulent accounts and over sixteen million exchanges with Claude, attributed to three labs it named, DeepSeek, Moonshot AI and MiniMax, with a focus on extracting reasoning traces. It described detecting them with classifiers and behavioral fingerprinting of API traffic, including spotting prompts designed to elicit chain-of-thought for training data. Treat the specific attributions as Anthropic's claims.

What this means for you: if your team wants to distill a closed model's outputs into a product model, read that provider's terms first. Most allow using outputs in your own product and forbid using them to train a model that competes with the provider, and the line between those is a legal question, not an engineering one. Open-weight models with permissive licences are the clean teachers.

## What to do with this, and when to ignore it

The default for product work is a three-step ladder. First, prove the narrow task is stable and measurable with a frontier model and a good prompt. Second, fine-tune a small open model on the frontier model's outputs for that task, with a test set drawn from real traffic and labelled by hand. Third, only if the small model breaks on long or multi-step outputs, move to on-policy distillation with an open teacher you can run. Most teams stop happily at step two.

Pick the student size by the breadth of the task, not by hope. A classifier or extractor with a fixed schema can live in a model under one billion parameters. A router that must understand messy multilingual customer messages wants a few billion. A general assistant you want to run locally wants the biggest model the hardware allows, and will still know less than the teacher.

Always keep a fallback. The small model should return a confidence or an abstain, and low-confidence cases go to the frontier model. That turns the capacity limit from a correctness problem into a cost problem, which is the one you can tune.

Measure the real saving end to end. A small self-hosted model only saves money if it is busy. A GPU serving your small model at ten percent utilisation can cost more per request than a frontier API call, and the serving side has its own doc at 04-inference/02_serving_at_scale.md.

When to ignore all this. If your volume is low, the frontier model is already cheap enough, and latency is fine, distillation is effort with no payoff. If your task changes every few weeks, you will spend your life re-distilling. If you only use closed models and have no plan to self-host, the logit and on-policy methods are out of reach anyway, and the practical question is only which smaller hosted model to route to. And if the task needs broad, fresh knowledge, no small student will hold it: that is a retrieval problem, covered in 06-building/03_retrieval_augmented_generation.md.

## Scenarios where this pays off

The router is great offline and bad on real traffic. The symptom is a distilled routing model scoring within a point of the frontier model on the test set, then misrouting code-mixed and multi-question messages in production. The mechanism is a test set sampled from the same synthetic pool as training, which shares its blind spots, plus a student trained only on the teacher's common cases. The fix is a test set from freshly logged real traffic, labelled by hand, with the hard slices reported separately, and a confidence threshold that sends the low-confidence tail back to the frontier model.

The distilled agent drifts on long conversations. The symptom is a small model that handles single turns well but goes progressively off the rails after one early odd step in a multi-turn session. The mechanism is exposure bias: it was trained only on the teacher's clean trajectories and never on its own mistakes. The fix is on-policy distillation on trajectories the student itself generates, with an open teacher that can score every token, or at minimum mixing student-generated conversations, corrected by the teacher, into the training set.

A customer fine-tune broke instruction following. The symptom is a model fine-tuned on a customer's internal documents that now knows their product but ignores system-prompt rules it used to follow. The mechanism is catastrophic forgetting through shared weights. The fix is on-policy distillation with the original model as teacher on general instruction prompts, which restores the old behavior while keeping most of the new knowledge.

The small model is cheaper per token and more expensive per month. The symptom is a monthly bill that went up after moving a step off the frontier API. The mechanism is a dedicated GPU sitting mostly idle, because the traffic for that one step is spiky and low. The fix is to share a GPU across several small task models or LoRA adapters on one base, or to use a small hosted model, and to compute cost per request at real utilisation before migrating.

Legal asks where the router's training data came from. The symptom is a compliance review blocking a release. The mechanism is that the small model was trained on outputs from a closed provider whose terms restrict using outputs to build competing models, and from customer logs whose data agreement did not cover training. The fix is a data provenance record for every training set, a permissively licensed open teacher where possible, and customer consent or anonymisation before logs become training data.

## Questions to answer out loud

Why does a soft label teach more than a hard label?

Pause and answer.

A hard label gives one correct token and treats every other token as equally wrong. A soft label is the teacher's full probability distribution over the vocabulary, so it also encodes which wrong answers are nearly right and which are absurd. That ranked information, the dark knowledge, gives the student far more signal per example, so it learns the shape of the teacher's judgment rather than just its top choice.

What does temperature do during distillation, and why scale the loss by its square?

Pause and answer.

Dividing the logits by a temperature above one flattens the softmax, so the small probabilities on second and third choices become large enough to affect the loss. Flattening also shrinks the gradients by roughly the square of the temperature, so the soft loss is multiplied by the temperature squared to keep its gradient size comparable to the hard-label loss it is mixed with.

What is exposure bias, and how does on-policy distillation remove it?

Pause and answer.

A student trained only on text the teacher wrote learns what to do in the teacher's situations. At inference it feeds its own tokens back as input, so after its first mistake it is in a state it never trained on, and errors compound. On-policy distillation trains on responses the student itself samples, with the teacher scoring each token, so the training states are exactly the states the student reaches, mistakes included.

Why is on-policy distillation cheaper than reinforcement learning for the same gain?

Pause and answer.

Reinforcement learning gives roughly one reward per whole response, so the model must work out which of many tokens deserved credit or blame, which needs many samples. On-policy distillation gives a dense signal at every token, the reverse KL between student and teacher for the chosen token, so each sampled response teaches far more and far fewer steps are needed.

When can a closed frontier API act as your teacher, and when can it not?

Pause and answer.

It can be the teacher for sequence-level distillation, where you only need its generated text as training targets, subject to its terms of service. It cannot be the teacher for logit or on-policy distillation, because those need the teacher's full per-token probabilities, including on text the student wrote, and closed APIs return at most a few top probabilities per token.

## The practice problem

Goal: see with your own eyes that soft labels beat hard labels on the same data, in under an hour, on a laptop.

Pick a small open classification task: intent classification over ten intents, using any public dataset, or three hundred support messages you label yourself across ten routing classes. For the teacher, use a mid-sized open instruction model that runs on your machine, or a fine-tuned classifier you train first. For the student, use a tiny model, such as a small BERT-style encoder or the smallest decoder you can run, with a classification head.

Take five hundred training examples and a test set of at least two hundred. Record the teacher's accuracy on the test set, and save the teacher's probability over the ten classes for every training example.

Before running anything, write down three predictions: the student's test accuracy trained on hard labels alone, the student's test accuracy trained on the teacher's soft labels at temperature four mixed with hard labels, and the gap between them in percentage points.

Then train two students with identical settings and seeds, one per recipe, and measure.

Pass, if both hold: the soft-label student beats the hard-label student on the test set by at least two percentage points, and your predicted gap is within five percentage points of the measured gap. Fail if either misses. If the soft-label student does not win, check before anything else that the teacher is actually more accurate than the hard-label student; a teacher that is worse than the student's baseline has nothing to teach.

## The thirty-second version

Distillation trains a small student to match a large teacher's full probability distribution instead of only the correct token, and that soft label carries the teacher's sense of which wrong answers are nearly right. Temperature flattens the teacher's distribution so those second choices show up in the loss. Off-policy distillation trains on text the teacher wrote and suffers exposure bias, because the student never learns to recover from its own mistakes. On-policy distillation has the student generate and the teacher score every token with reverse KL, which is dense like distillation and on the student's own states like reinforcement learning, so it reaches the same gains far cheaper. Pruning a large model and healing it with distillation is how most small open model families are made. A small student holds narrow skills well and broad knowledge badly, so give it a short menu, a confidence threshold, and a frontier model to fall back on.

## Sources, for reading, not listening

- Distilling the Knowledge in a Neural Network, Hinton, Vinyals and Dean, 2015: https://arxiv.org/abs/1503.02531
- DistilBERT, a distilled version of BERT, Sanh and others, 2019: https://arxiv.org/abs/1910.01108v1
- On-Policy Distillation of Language Models: Learning from Self-Generated Mistakes, Agarwal and others, 2023: https://arxiv.org/abs/2306.13649
- On-Policy Distillation, Thinking Machines Lab, 2025: https://thinkingmachines.ai/blog/on-policy-distillation/
- DeepSeek-R1 paper, distillation results in the discussion section: https://arxiv.org/html/2501.12948v1
- Gemma 2 technical report: https://arxiv.org/html/2408.00118v2
- How to Prune and Distill Llama 3.1 8B to Minitron 4B, NVIDIA: https://developer.nvidia.com/blog/how-to-prune-and-distill-llama-3-1-8b-to-an-nvidia-llama-3-1-minitron-4b-model
- Distilling Llama 3.1 8B into 1B in torchtune, PyTorch blog, on Llama 3.2 small models: https://pytorch.org/blog/llama-into-torchtune/
- Apple Intelligence Foundation Language Models Tech Report 2025: https://arxiv.org/html/2507.13575v3
- Introducing Gemma 3 270M, Google: https://developers.googleblog.com/en/introducing-gemma-3-270m/
- Small Language Models are the Future of Agentic AI, NVIDIA, 2025: https://arxiv.org/html/2506.02153v2
- Detecting and preventing distillation attacks, Anthropic, February 2026: https://anthropic.com/news/detecting-and-preventing-distillation-attacks
