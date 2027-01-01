# How neural networks learn

## The short version

A neural network is a big mathematical function with a huge number of adjustable settings inside it. You feed it an input, like a sentence or an image, and it produces an output, like a guess about the next word or a label. At the start the settings are random, so the guesses are garbage. Learning means adjusting those settings, a little at a time, until the guesses get good.

The way it adjusts them is surprisingly simple to say. You show the network an example where you know the right answer. You measure how wrong its guess was, as a single number. Then, for every single setting, you work out whether nudging it up or down would have made that number smaller, and you nudge every setting a tiny step in the helpful direction. Repeat that millions of times on millions of examples, and the settings drift into a shape that makes good guesses.

That is the whole idea behind training every large language model you use. The hard parts are doing it efficiently for billions of settings at once, keeping the process stable, and making sure the network learns the general pattern rather than memorising the examples you showed it. This doc builds all of that from zero.

## The problem it solves, and where you meet it

Picture a small project on your agent platform. The supervisor agent routes every incoming request to one of twelve sub-agents, and you are paying a frontier model to make that routing decision thousands of times an hour. You decide to train a small, cheap classifier to do the routing instead. You generate about eight thousand labelled examples, partly from real logs and partly by asking a big model to write variations of each intent. You fine-tune a small open model on them for ten passes over the data. The training loss falls beautifully towards zero. On your held-out test set, accuracy is ninety-eight percent. You ship it.

A week later the support channel fills up with misrouted requests. When you sample production traffic and label it by hand, the classifier is right about seventy percent of the time.

The wrong instinct is to train harder. Someone suggests more passes over the data, or a bigger model, or more synthetic examples. All of that treats the problem as the network not having learned enough. It had learned too much of the wrong thing.

When you look closely, two things went wrong. First, the synthetic examples were written from a few dozen templates, and your random split put near-identical paraphrases of the same template in both the training set and the test set. The test set was not measuring generalisation at all. It was measuring recall of sentences the model had effectively already seen. Second, ten passes over a small dataset let the network fit the quirks of the template wording, like particular verbs and phrasings that real users never type. The network learned a rule that was true of your data and false of the world.

The fix is about data and about when to stop. Split the data by template, so no template family appears on both sides. Hold out a slice of real production traffic as the true test set. Watch the validation loss during training, and stop at the point where it stops improving, which here turns out to be after two passes, not ten. Add weight decay, which gently pulls the settings back towards zero so the network prefers simpler explanations. Accuracy on real traffic comes back to the low nineties.

You meet this every time a model is trained or fine-tuned, whether it is a router, an embedding model, a reward model or a frontier language model. You also meet it indirectly every time you read a training report, a loss curve or a benchmark claim. The judgment this doc buys is the ability to tell apart two situations that look identical on a training dashboard: a network that has learned the general pattern, and a network that has memorised its training data. A second pair that looks the same is an optimisation failure, where the learning process itself is broken, versus a data failure, where the process works perfectly and learns the wrong lesson.

## How it works

Start with the smallest unit, the artificial neuron. It takes in a list of numbers. It multiplies each input by its own weight, adds the results together, and adds one more number called the bias. So a neuron with three inputs computes the first input times the first weight, plus the second input times the second weight, plus the third input times the third weight, plus the bias. Then it passes that sum through a simple bending function, called an activation function, and outputs the result. The weights and the bias are the adjustable settings. Together, across a whole network, they are called the parameters.

The bending function matters more than it looks. The most common early choice was called the rectified linear unit, or ReLU, which simply outputs the sum if it is positive and zero otherwise. Modern language models use smoother relatives with names like GELU and SwiGLU. Without some bend, stacking neurons would be pointless. A chain of multiplications and additions is still just one multiplication and addition, so a hundred layers without bending could only ever draw straight lines through the data. The bend is what lets many layers together build curved, complicated decision boundaries.

Next, neurons are arranged in layers. A layer is a row of neurons that all read the same inputs, each with its own weights. The outputs of one layer become the inputs of the next. In practice a whole layer is computed at once as a matrix multiplication, a big grid of weights multiplied by the input list, which is exactly the kind of work graphics processors are built for. A network with an input layer, several hidden layers and an output layer is called a multi-layer perceptron, and it is the basic building block inside every transformer.

Passing an input through all the layers to get an output is called the forward pass. For a language model, the output is a score for every token in the vocabulary, turned into probabilities. That part has its own doc, 01-foundations/01_what_an_llm_is.md.

Now you need to say how wrong the output was, as one number. That number is the loss, and the rule that computes it is the loss function. For a language model, the standard loss is cross-entropy: take the probability the model gave to the token that actually came next, and compute its negative logarithm. If the model gave the right token a probability of one, the loss is zero. If it gave it a probability of one in a thousand, the loss is about six point nine. The logarithm makes confident wrong answers extremely expensive, which pushes the model to spread probability honestly. For a regression problem, where the answer is a number, the usual loss is the squared difference between the guess and the truth.

Here is the central question of learning. You have one loss number and maybe billions of parameters. For each parameter, you want to know: if I increased this one slightly, would the loss go up or down, and by how much? That quantity, for one parameter, is the partial derivative of the loss with respect to that parameter. The full list of them, one per parameter, is called the gradient. The gradient points in the direction where the loss rises fastest. So to make the loss smaller, you step the opposite way.

That stepping rule is gradient descent. For every parameter, subtract the learning rate times its gradient. The learning rate is a small number, commonly somewhere around one ten-thousandth for large models, that controls how big a step you take. Too small and training crawls. Too large and each step overshoots, the loss bounces or explodes, and you see it on the dashboard as a spiky curve or as the value becoming not-a-number.

The obvious way to find a gradient would be to nudge each parameter one at a time and re-run the network to see what happens to the loss. With a billion parameters, that is a billion forward passes for a single step, which is hopeless. The trick that makes deep learning possible is called backpropagation. It was popularised for neural networks in a 1986 paper in Nature by David Rumelhart, Geoffrey Hinton and Ronald Williams.

Backpropagation rests on the chain rule from calculus. If the loss depends on the output, and the output depends on the last layer's weights, and the last layer depends on the layer before it, then the effect of an early weight on the loss is the product of all the little local effects along the chain. So you start at the loss and walk backwards through the network, layer by layer. At each layer you take the gradient that arrived from above, multiply it by that layer's own local derivative, and pass the result further down. Along the way, each layer also records the gradient for its own weights. One backward pass, costing roughly twice the compute of the forward pass, gives you the gradient for every parameter at once.

There is a memory consequence you will observe. To compute those local derivatives on the way back, each layer needs the values it produced on the way forward. Those stored values are called activations, and during training they often use more memory than the weights themselves, especially with long sequences. That is why training needs far more graphics processor memory than inference, and why a trick called activation checkpointing exists: throw away most activations and recompute them during the backward pass, trading extra compute for less memory.

In practice you never compute the gradient on the whole dataset at once. You take a small random batch of examples, maybe a few hundred sequences, compute the average loss on that batch, backpropagate, and step. This is stochastic gradient descent, where stochastic means random, because each batch gives a noisy estimate of the true gradient. The noise turns out to be useful. It shakes the parameters out of narrow, fragile solutions and tends to land them in broad, flat regions that generalise better. One full pass through the training data is called an epoch. Large language models are usually pretrained for about one epoch over their main data, because they have so much text, while small fine-tuning jobs often run several.

So the full training loop is four steps, repeated. Take a batch. Run the forward pass and compute the loss. Run the backward pass to get the gradient. Update every parameter with the optimiser. Then log the loss, and every so often measure it on held-out validation data that the network never trains on.

That last measurement is where learning and generalisation separate. The training loss tells you how well the network fits the examples it has seen. The validation loss tells you how well it handles new examples from the same source. If both fall together, the network is learning general patterns. If training loss keeps falling while validation loss flattens and then rises, the network has started fitting noise and quirks specific to the training set. That is overfitting. Its opposite, underfitting, is when both losses stay high because the network is too small, trained too briefly, or given a learning rate that never lets it settle.

## The picture to hold in your head

Hold a sound engineer at a mixing desk, trying to make a live band's recording match a reference track. The desk is enormous, with billions of knobs, and every knob changes the sound a little. The engineer cannot see the reference waveform. All they get, after each attempt, is a single number from a meter telling them how far the current mix is from the reference.

Map the steps onto it. The knobs are the parameters. The signal flowing from the microphones through each bank of the desk to the speakers is the forward pass, and each bank of knobs is a layer. The meter reading is the loss. A helper who, after each attempt, hands the engineer a sheet saying for every single knob "turning this one clockwise would lower the meter, by about this much" is the gradient. The way that helper produces the sheet is backpropagation: they trace the signal path backwards from the speakers, bank by bank, working out how much each bank contributed to the error, rather than wiggling every knob one at a time and listening again. How far the engineer actually turns each knob after reading the sheet is the learning rate. Listening to a short playlist of clips before deciding the turns, instead of one clip, is the batch.

Overfitting is the engineer who has tuned the desk so that the twenty rehearsal clips sound perfect on the meter, but the real concert, with a different room and a different crowd, sounds awful. The desk learned the rehearsal room, not the band. Validation is keeping a few clips aside that the engineer is never allowed to tune on, and checking the meter on them every so often.

Here is what the picture gets right. There is one number being minimised, the adjustments are small and repeated, and the clever part is getting a direction for every knob from one backward trace rather than trial and error.

Here is where it breaks. A real engineer understands music and can reason about why a knob matters. Gradient descent has no understanding at all. It only ever sees the local slope under its feet for the current batch. It also cannot see the whole landscape of possible settings, so it can never know whether a much better mix exists somewhere far away. Keep the desk for the mechanics of the loop, and drop it when you think about what the network ends up representing, which is stranger and more distributed than any set of labelled knobs.

## The types, from simple to deep

### A single neuron and linear models

The simplest learner is one neuron with no hidden layers: a weighted sum and, for classification, a squashing function that turns the sum into a probability. That is logistic regression, and it has been in statistics for decades. It can only separate data with a straight line, or a flat plane in more dimensions. On the mixing desk, it is one bank of knobs wired straight to the speakers.

You would pick it when the signal is simple and you want something fast, cheap and easy to inspect, such as a spam score over a handful of features, or a probe trained on top of a frozen model's internal vectors to test whether some concept is present. It costs almost nothing to train. What it cannot do is learn any interaction between features that is not already present in the inputs.

### Deep networks and why depth helps

Add hidden layers with bending functions in between and you get a deep network. A classic result called the universal approximation theorem says that even one wide enough hidden layer can approximate any reasonable function. That sounds like depth is unnecessary, but in practice depth wins, because each layer can reuse the features built by the layer below. Early layers find simple patterns, later layers combine them into more abstract ones, and the network needs far fewer parameters than one enormous flat layer would.

On the desk, depth is a long signal chain with many banks in series, where each bank shapes the sound the previous bank produced. The cost is that gradients must travel a long way back. Each layer multiplies the passing gradient by its local derivative, and if those factors are mostly below one, the gradient shrinks towards nothing by the time it reaches the early layers. That is the vanishing gradient problem. If they are mostly above one, it grows until it overflows, which is the exploding gradient problem. For years this made networks deeper than a handful of layers very hard to train.

### The tricks that made depth trainable

Three ideas fixed it, and all three are inside every transformer. The first is the residual connection. Instead of each layer replacing its input, it computes a change and adds it to the input. The gradient then has a direct path back through the additions, untouched by multiplications, so it reaches early layers at full strength. On the desk, it is like every bank having a bypass wire that carries the original signal straight through, with the bank only adding its adjustment on top. The transformer doc, 01-foundations/05_transformers_and_attention.md, calls this path the residual stream.

The second is normalisation. Layer normalisation and its cheaper cousin, root mean square normalisation or RMSNorm, rescale each position's numbers to a steady size before a layer uses them. That stops values drifting ever larger or smaller as they pass through dozens of layers, which keeps the local derivatives in a sane range.

The third is careful initialisation. The starting random weights are scaled according to how many inputs each neuron has, so that at the very first step the signal neither shrinks nor grows as it passes through the stack. Get this wrong and training can fail before it starts.

### Optimisers: from plain steps to Adam

Plain stochastic gradient descent uses the same learning rate for every parameter and reacts only to the current batch. Two improvements matter. Momentum keeps a running average of recent gradients and steps along that average, so noise from individual batches cancels out while the consistent direction builds up speed. On the desk, the engineer stops reacting to every single clip and instead turns knobs in the direction the last several sheets agreed on.

The optimiser almost everyone uses for language models is Adam, introduced by Diederik Kingma and Jimmy Ba in 2014, and usually in its AdamW form from Ilya Loshchilov and Frank Hutter. Adam keeps two running averages per parameter: one of the gradient, which is momentum, and one of the squared gradient, which measures how large and noisy that parameter's gradients tend to be. It then divides the step by the square root of the second average. The effect is a separate, automatically tuned learning rate for every parameter. Parameters with huge, jumpy gradients take cautious steps. Parameters with tiny, steady gradients take relatively bigger ones. AdamW changes how weight decay is applied, subtracting a small fraction of each weight directly rather than mixing it into the gradient, which makes the regularisation behave as intended.

The cost is memory. Adam stores two extra numbers for every parameter. With mixed precision training, a common accounting from Microsoft's ZeRO paper is about sixteen bytes per parameter: two bytes for the working weights, two for the gradient, and twelve for a full-precision master copy of the weights plus the two Adam averages. So a seven billion parameter model needs roughly one hundred and twelve gigabytes just for weights, gradients and optimiser state, before a single activation is stored. That is why full fine-tuning a mid-sized model needs several graphics processors, and why parameter-efficient methods exist, which have their own doc, 02-training/04_fine_tuning_and_lora.md.

### Learning rate schedules

The learning rate is rarely held constant. The standard recipe starts with warmup, where the rate climbs from near zero to its peak over the first few thousand steps. Early on, Adam's running averages have seen almost nothing, so its per-parameter estimates are unreliable, and a full-size step could throw the network into a bad region it never recovers from. After warmup, the rate decays, often following a cosine curve down to a small fraction of the peak. Large steps early explore broadly. Small steps late settle precisely into a low point.

A newer alternative, called warmup-stable-decay, holds the rate flat for most of training and decays it sharply at the end, so a lab can branch off the flat stretch and run a short decay whenever it wants a usable checkpoint. On the desk, the schedule is the engineer making bold sweeping turns at the start of the session and finishing with the tiniest careful touches.

### Regularisation and the fight against memorising

Regularisation is anything that makes the network prefer general solutions over memorised ones. Weight decay pulls every weight slightly towards zero at each step, so a weight only stays large if it keeps earning its place by reducing the loss. Dropout randomly switches off a fraction of neurons on each training step, so no single neuron can become a fragile point of failure and the network has to spread knowledge across many of them. Early stopping simply halts training when validation loss stops improving, which is what rescued the router in the opening story.

The strongest regulariser of all is more and more varied data. A network cannot memorise what it sees only once, and it cannot learn a template quirk that is not in the data. That is why large language models, trained for about one pass over trillions of tokens, overfit far less than a small model trained for ten passes over eight thousand examples. It is also why data deduplication is a first-class step in pretraining, covered in 02-training/01_pretraining.md. Duplicated documents are effectively extra epochs on those documents, and that is where memorisation of training text creeps in.

On the desk, regularisation is a rule that every knob slowly drifts back to its centre unless there is a good reason to keep it turned, plus being forced to tune with random knobs taped over so the mix cannot depend on any single one.

### Mixed precision and numerical stability

Numbers inside a graphics processor have limited precision. Full precision, called thirty-two-bit floating point, is accurate but slow and memory hungry. Modern training does most of the arithmetic in sixteen-bit formats, and the most popular is bfloat sixteen, or BF sixteen, which keeps the same range of sizes as thirty-two-bit but fewer digits of accuracy. Keeping the range matters more than keeping digits, because gradients span many orders of magnitude and the older sixteen-bit format would underflow tiny ones to zero. A full-precision master copy of the weights is kept for the updates, because adding a minuscule step to a large weight in low precision can round the step away entirely. Frontier labs increasingly push parts of training down to eight-bit formats. Number formats get a full treatment in 04-inference/04_quantization.md.

You observe precision problems as loss spikes, sudden jumps in the loss curve that sometimes recover and sometimes send the run to not-a-number. Standard defences are gradient clipping, which caps the overall size of the gradient before each step, lower learning rates, and care with the parts of the network where values can grow without limit, like the attention scores.

### Newer optimisers: Muon and matrix-aware updates

Adam treats every parameter as an independent number. But most parameters in a language model live in weight matrices, and a newer optimiser called Muon treats each matrix as a whole. Roughly, it orthogonalises the momentum for each weight matrix, reshaping the update so it pushes evenly in all of the matrix's important directions instead of letting a few dominant directions soak up the step. It also keeps one running average instead of Adam's two. Moonshot AI trained Kimi K two, a mixture of experts model with about one trillion total parameters and thirty-two billion active, on fifteen and a half trillion tokens with a Muon variant called MuonClip, which adds a cap on attention scores, and reported no loss spikes during pretraining. As of late 2026, Adam-style optimisers remain the default almost everywhere, with Muon-style ones now a real option at large scale. The mixing desk strains here, because a real desk has no notion of moving a whole bank in a balanced way.

### The puzzles of generalisation: double descent and grokking

Classical statistics said that a model with more parameters than training examples should overfit badly. Deep networks routinely have far more parameters than examples and still generalise. Two findings sharpen the puzzle.

The first is double descent, described at scale by Preetum Nakkiran and colleagues at OpenAI and Harvard in 2019. As you grow a model, test error first falls, then rises as the model becomes just big enough to memorise the training set exactly, then falls again as it keeps growing. The bad zone is where the model has just enough capacity to fit every example, noisy ones included, and only one awkward way to do it. Past that, there are many ways to fit the data, and training tends to find smooth ones.

The second is grokking, reported by Alethea Power and colleagues at OpenAI in 2022. On small tasks like modular arithmetic, a network first memorises the training set, with perfect training accuracy and chance-level validation accuracy. Then, long after it seems to have overfitted, usually with weight decay on, validation accuracy suddenly jumps to near perfect. Follow-up interpretability work showed a compact general algorithm forming slowly while weight decay eroded the bulky memorised one. It is mostly a small-problem phenomenon and no reason to train every overfitted fine-tune forever, but it is a sharp reminder that training loss alone says little about what was learned. The desk has no clean mapping here, because this is a fact about the landscape of settings, not about the engineer's method.

## What to do with this, and when to ignore it

Your defaults for any training or fine-tuning job are simple. Use AdamW with warmup and a decaying schedule. Keep a validation set that is truly separate from training, split by source or template rather than by random row, and include real production data in it whenever you can. Plot training and validation loss on the same chart, and stop when validation stops improving. Deduplicate before you split. Use BF sixteen mixed precision and gradient clipping. When the loss explodes, lower the learning rate before you touch anything else. When validation accuracy is suspiciously high, suspect leakage before you celebrate.

Learn to read the curve. Both losses high and flat means underfitting or a broken pipeline, such as labels shuffled against inputs. Training loss falling while validation rises means overfitting, and the fix is data, regularisation or stopping earlier, not more training. Sudden spikes mean instability, and the fix is a smaller learning rate, clipping or checking precision. A curve that drops suspiciously fast to near zero on a hard task usually means the answer is leaking into the input.

Now the qualifier. Most of your work on the agent platform does not train neural networks at all. You call models through APIs and shape their behaviour with prompts, retrieval and tools. For that work, what you need from this doc is the vocabulary to read model cards, training reports and fine-tuning dashboards, and the instinct that learned behaviour reflects the training data, including its flaws. You do not need to derive backpropagation by hand or tune Adam's internal constants. Reach for training only when prompting and retrieval have been measured and fall short, which has its own doc, 02-training/04_fine_tuning_and_lora.md. And do not chase optimiser news. The difference between Adam and Muon matters to a lab spending millions on one run. It will not matter to your router.

## Scenarios where this pays off

The first scenario starts with a fine-tuning dashboard where the loss suddenly reads not-a-number after a few hundred steps. The mechanism is exploding values: the learning rate is too high for this model, or warmup was skipped, or a sixteen-bit format overflowed on a large activation. One huge update poisons the weights, and every later computation inherits it. The fix is to lower the peak learning rate, add warmup, enable gradient clipping, and switch to BF sixteen if you were using the older sixteen-bit format.

The second scenario starts with an embedding model you fine-tuned on your company's documents. Retrieval on your test queries improves, but retrieval on general questions gets noticeably worse. The mechanism is that gradient descent only improves the loss it is given. Every step moved the weights towards your narrow data and nothing pulled them back towards general competence, so earlier skills were overwritten. That is called catastrophic forgetting. The fix is to mix general data into the fine-tuning set, lower the learning rate, train fewer steps, or use a parameter-efficient method that leaves most original weights untouched.

The third scenario starts with an out-of-memory error when you try a full fine-tune of a seven billion parameter model on one eighty-gigabyte graphics processor. The mechanism is the sixteen-bytes-per-parameter accounting, about one hundred and twelve gigabytes before activations. The fix is to shard the optimiser state across several processors, use activation checkpointing, or switch to LoRA, which trains a small number of added parameters and keeps the big weights frozen.

The fourth scenario starts with a reward model your team trained to score agent responses. It scores well on the validation set, but in use it rewards long, confident-sounding answers regardless of correctness. The mechanism is that the network learned whatever feature most cheaply reduced its loss on the training labels, and in that data longer answers were more often labelled good. It generalised a shortcut, not the intended concept. The fix is to build validation examples that break the shortcut, like short correct answers and long wrong ones, and to balance the training data so length stops predicting the label. Reward hacking has its own doc, 09-safety/02_alignment_and_reward_hacking.md.

The fifth scenario starts with a teammate presenting a fine-tuned model with ninety-nine percent test accuracy on a task where the frontier models reach eighty. The mechanism is almost always leakage: duplicated or near-duplicated examples across the split, or a field in the input that encodes the answer, like a ticket category name hidden in the ticket identifier. The network did exactly what gradient descent rewards and found the easiest signal. The fix is a group-aware split and a fresh test set collected after training finished.

## Questions to answer out loud

What is the gradient, and why does gradient descent step against it?

Pause and answer.

The gradient is the list of partial derivatives of the loss with respect to every parameter. Each entry says how much the loss would rise for a tiny increase in that parameter. The whole list points in the direction of steepest increase, so subtracting the learning rate times the gradient moves every parameter in the direction that most quickly lowers the loss on the current batch.

Why is backpropagation so much cheaper than nudging each weight and re-running the network?

Pause and answer.

Because of the chain rule. The effect of any weight on the loss is the product of local derivatives along the path from that weight to the output. Backpropagation computes those products once, starting at the loss and walking backwards layer by layer, reusing the gradient arriving from above at each layer. One backward pass, about twice the cost of a forward pass, yields the gradient for every parameter, instead of one extra forward pass per parameter.

How do you tell overfitting from underfitting on a loss chart?

Pause and answer.

Underfitting shows both training and validation loss staying high, because the network lacks capacity, training time or a workable learning rate. Overfitting shows training loss continuing to fall while validation loss flattens and then rises, because the network is fitting noise and quirks of the training set that do not transfer. The gap between the two curves is the signal.

What do residual connections and normalisation do for a deep network?

Pause and answer.

A residual connection has each layer add a change to its input rather than replace it, so the gradient has a direct additive path back to early layers and does not shrink through a long chain of multiplications. Normalisation rescales each position's values to a steady size before each layer, so activations and local derivatives stay in a stable range across dozens of layers. Together they keep gradients from vanishing or exploding.

Why does Adam cost so much memory, and what does it buy?

Pause and answer.

Adam stores two running averages per parameter, one of the gradient and one of the squared gradient, usually in full precision alongside a master copy of the weights, which is about twelve extra bytes per parameter in mixed precision training. It buys a per-parameter adaptive step size: parameters with large, noisy gradients take small steps and parameters with small, steady gradients take relatively larger ones, which makes training faster and much less sensitive to the choice of learning rate.

## The practice problem

Your goal is to watch overfitting happen and to catch it with a validation curve. Use PyTorch on your laptop with a tiny network, a multi-layer perceptron with two hidden layers of about two hundred and fifty-six neurons each, trained on a small slice of the MNIST handwritten digits dataset: one thousand training images and a separate ten thousand image test set. Train with Adam at a learning rate of one thousandth, a batch size of sixty-four, no weight decay and no dropout, for one hundred epochs. Record training loss, test loss and test accuracy after every epoch.

Before running anything, write three predictions in a text file. First, the epoch number at which test loss reaches its lowest value. Second, whether training accuracy at epoch one hundred will be above ninety-nine percent. Third, whether test loss at epoch one hundred will be higher than its lowest value, and by roughly what factor.

Then run it, and plot both loss curves on one chart. Then run a second time with weight decay set to one ten-thousandth and dropout of one half after each hidden layer, and before that second run, write down whether you expect the best test accuracy to go up or down.

You pass if all four predictions hold: your predicted best epoch is within ten epochs of the real one, your training-accuracy call is right, your call on whether final test loss exceeds the minimum is right with a factor within two times of the real ratio, and your call on the direction of change from regularisation is right. You fail if any one of them misses. When you fail, write one sentence naming the mechanism you misjudged, whether it was how fast a network memorises a small dataset, how the validation curve turns, or how regularisation trades training fit for generalisation.

## The thirty-second version

A neural network is layers of weighted sums passed through bending functions, and its weights are the adjustable parameters. Training runs a forward pass, measures wrongness as one loss number, and uses backpropagation, the chain rule applied backwards through the layers, to get the gradient for every parameter in a single pass. Gradient descent then steps every parameter against its gradient, usually with AdamW, which adapts the step size per parameter, under a warmup and decay schedule. Residual connections, normalisation and careful initialisation keep gradients from vanishing or exploding in deep stacks. Overfitting is training loss falling while validation loss rises, and the cures are more varied data, regularisation and stopping early, not more training. The training loss alone never tells you whether a network has learned the pattern or memorised the examples.

## Sources, for reading, not listening

- Rumelhart, Hinton and Williams, Learning representations by back-propagating errors, Nature, 1986: https://www.doi.org/10.1038/323533A0
- Loshchilov and Hutter, Decoupled Weight Decay Regularization, the AdamW paper: https://arxiv.org/abs/1711.05101
- Kimi Team, Kimi K2: Open Agentic Intelligence, for MuonClip and the parameter and token counts: https://arxiv.org/abs/2507.20534v1
- PyTorch blog, Using the Muon optimizer with DeepSpeed: https://pytorch.org/blog/using-muon-optimizer-with-deepspeed/
- Rajbhandari and colleagues, ZeRO: Memory Optimizations Toward Training Trillion Parameter Models, for the sixteen bytes per parameter accounting: https://arxiv.org/abs/1910.02054
- OpenAI, Deep Double Descent: https://openai.com/index/deep-double-descent
- Power and colleagues, Grokking: Generalization Beyond Overfitting on Small Algorithmic Datasets: https://arxiv.org/abs/2201.02177
