# Interpretability

## The short version

Interpretability is the study of what is happening inside a model when it produces an output.

A neural network is billions of numbers. We can read every one of them and still not know why it gave a particular answer. Interpretability tries to turn those numbers into concepts and steps that a person can follow, and to test the account by changing things inside and seeing what changes outside.

It matters because behaviour alone cannot tell you whether a model got the right answer for the right reason.

## The problem it solves, and where you meet it

A model screens support tickets for urgency. It performs well in tests.

In use, it turns out to mark tickets urgent mostly when they are written in capital letters. The tests happened to have urgent tickets written that way.

You discover this only by accident. Accuracy looked fine. Asking the model why would produce a sensible sounding reason about outages and deadlines.

The wrong instinct is to trust that explanation. A model's description of its own reasoning is another output, produced the same way as any other. It may or may not reflect what actually drove the answer.

There are two kinds of fix. From outside, you change one thing at a time in the input and watch the output: rewrite the same ticket in lower case. From inside, researchers look for the internal signals that drive the decision. The first you can do today. The second is what this field is about.

You meet the outside version every time you debug a prompt. You meet the inside version when reading safety research, or when a claim is made that a model is or is not doing something internally.

The judgment this buys is to tell apart an explanation a model offers from evidence about what it computed.

## How it works

Start with what is inside. As text passes through the layers, each position carries a long list of numbers, called an activation vector.

The first hope was that each artificial neuron stands for one idea. Mostly it does not. One neuron responds to several unrelated things, and one idea is spread over many neurons. The explanation is that a model has more concepts to represent than it has dimensions, so it packs them as overlapping directions. This is called superposition.

So researchers look for directions, not single neurons. A common tool is a sparse autoencoder. It is a second, small network trained to rewrite each activation as a combination of a few items from a very large dictionary. The items, called features, are often recognisable: a particular city, code errors, a tone of flattery.

Finding a feature is not proof of anything. The test is intervention. Turn the feature up or remove it and see whether behaviour changes as the story predicts. Correlation suggests; intervention supports.

Features can then be linked into circuits: this feature activates that one, which leads to this word. Anthropic described work of this kind on one of its smaller models, likening it to building a microscope.

Some findings are worth knowing. When writing rhyming lines, the model picked the rhyme word in advance and wrote towards it, and changing that internal target changed the line. For a question about the capital of the state containing a city, there was an intermediate step representing the state, and swapping it changed the answer. When adding numbers, it used parallel paths, one for rough size and one for the last digit, yet when asked how it did it, it described the carrying method taught at school.

That last one is the key lesson. The explanation and the computation differed.

The authors are clear about limits. The method captured only a fraction of the computation, some of what it showed might come from the tool itself, and even short prompts took hours of human effort to understand.

## The picture to hold in your head

Think of debugging a large service with no source code, only the ability to record memory while it runs.

Raw memory tells you nothing. You find patterns that appear whenever a certain thing happens. You guess what one represents. You change it while running and see whether behaviour changes as expected. Slowly you draw a call graph.

The memory is the activations. The recurring patterns are features. The edit is intervention. The call graph is a circuit.

What the picture gets right is that understanding is reconstructed and then tested. Where it breaks is that real software was designed with named functions. A network was not designed, and there may be no tidy function there to find.

## The types, from simple to deep

### Behavioural testing

Vary inputs and watch outputs. Change a name, reorder options, remove a sentence.

Cheap and available with any model. It tells you what affects the answer, not how.

### Attribution

Estimate which parts of the input most influenced the output, by removing or masking them in turn.

Useful for debugging retrieval answers. The cost is many calls, and influence is not explanation.

### Reading the model's reasoning

Many models produce reasoning text before answering.

Helpful for debugging and monitoring. The research above shows it can differ from the real computation, so treat it as a clue and never as a proof.

### Probes

Train a simple classifier on internal activations to detect a property, such as whether a statement is true.

Needs access to the weights. A probe can find that information is present without showing that the model uses it.

### Features and dictionaries

Sparse autoencoders give a searchable vocabulary of internal concepts.

Costly to train, incomplete and dependent on choices made in building them.

### Circuits

Trace how features cause one another for a specific behaviour, and confirm by intervention.

The deepest and most laborious level.

### Steering

Add or subtract a direction in the activations to change behaviour, for example to make a model more or less formal.

Powerful on open models. Side effects are common, so evaluate broadly after steering.

### A walked example

Back to the ticket screener, using only outside methods.

You take twenty urgent and twenty ordinary tickets. For each you make variants: all lower case, all capitals, the same content with the word urgent removed, and the same complaint worded calmly.

Calm outages come back as ordinary. Shouted trivia comes back as urgent. Now you know the decision leans on style. You rewrite the instructions to define urgency by effect on users, add examples of calm serious cases and measure again on the variants.

If you held the weights, you might further find an internal feature for shouting feeding the decision, remove it and check that accuracy on calm outages improves. That would be evidence about mechanism, and not just about behaviour.

### How this shows up in design reviews

Someone will propose, let us ask the model to explain each decision and store the explanation for audit. It sounds responsible. Say what it gives and what it does not.

It gives a readable note that may help a reviewer spot nonsense. It does not give a record of cause. Store it if you like, labelled as the model's description, and store beside it the things that are facts: the exact input, the retrieved passages, the versions, the extracted values and the rule that was applied to them.

If the reviewer needs to know whether a protected attribute influenced a result, the explanation is no help, since a model is unlikely to announce it. A paired test is: change only a name or another marker of the attribute, run many pairs and compare outcomes. That measures influence directly, on your own system, with no access to its insides.

### Where the field might take your tooling

It is reasonable to expect monitoring that watches internal signals, for example one that flags when a model's internal features suggest it is being deceived or is inventing. Treat such claims like any detector. Ask how often it misses, how often it raises false alarms and on what data that was measured. An internal signal is not automatically more reliable than an external one. It is another instrument, and instruments need calibration.

## What to do with this, and when to ignore it

As an application engineer, use the outside methods routinely. Make paired inputs that differ in one way and put them in your evals.

Do not present a model's stated reason to a user or auditor as the cause of a decision. Say what inputs it had and what checks were applied.

For decisions that affect people, prefer designs whose reasons are explicit: extract facts with the model, then apply written rules in code. The rules are the explanation, and they are a true one.

Follow the research as a source of better monitoring, not as something you can buy to certify a system today.

When you read that a model "thinks" or "plans" something, ask what intervention supports it.

The qualifier: if you only need to know whether outputs are good, evaluation is the tool and you need no interpretability at all.

## Scenarios where this pays off

### A plausible reason, wrong cause

The symptom is an explanation that does not survive a changed input. The mechanism is narration after the fact. The fix is paired tests.

### Position decides the winner

The symptom is a judge preferring whichever answer comes first. The mechanism is order influence. You find it by swapping. The fix is to run both orders.

### Answers ignore the documents

The symptom is the same reply with or without retrieval. The mechanism is reliance on trained knowledge. Removing the passage and seeing no change exposes it. The fix is clearer grounding and quote checks.

### An audit asks why

The symptom is a question you cannot answer from a single model output. The fix is to restructure so that the decision is rules over extracted facts.

### Accuracy from a shortcut

The symptom is failure on a new customer's style. The mechanism is a surface cue. The fix is varied test data.

### Keeping the two levels apart

When you discuss this, name which level your evidence is on. Behavioural evidence says that changing this input changes that output. Mechanistic evidence says that this internal part carries the effect, shown by changing the part. The first is what most product teams can gather, and it is enough to fix most problems. Do not dress it up as the second.

## Questions to answer out loud

Why not just read the neurons?

Pause and answer.

Most respond to several things and most concepts are spread across many. Features are directions.

What makes an interpretation believable?

Pause and answer.

Intervening on the proposed part changes behaviour as predicted.

Can you trust a model's account of its reasoning?

Pause and answer.

Only as a clue. Research found cases where it differed from the internal computation.

What is a sparse autoencoder for?

Pause and answer.

To rewrite activations as a few features from a large dictionary that people can inspect.

What can you do without the weights?

Pause and answer.

Vary inputs, attribute influence by removing parts and test consistency.

## The practice problem

Under an hour. Pick any classification prompt you have. Take ten inputs and make three variants of each, changing only style.

Before running, write down which change you expect to flip the most labels.

Run all forty and count flips. Ask the model to explain two of the flips.

You pass if the prediction came first, flips are counted per change and you note whether the explanations mentioned the real difference. You fail if you accepted the explanation without testing it.

## The thirty-second version

Interpretability tries to explain model outputs by what happens inside. Concepts are spread as overlapping directions, which tools such as sparse autoencoders turn into features, linked into circuits and tested by intervention. Coverage is still partial, and a model's own explanation may not match its computation. In practice, test with inputs that differ in one way and keep consequential rules in code.

## Sources, for reading, not listening

- Anthropic, Tracing the thoughts of a large language model: https://www.anthropic.com/research/tracing-thoughts-language-model

Connected docs in this section: 01-foundations/04_embeddings_and_vector_space.md, 08-quality/02_evaluating_agents_and_llm_as_judge.md, 09-safety/02_alignment_and_reward_hacking.md
