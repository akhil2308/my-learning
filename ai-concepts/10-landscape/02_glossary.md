# Glossary

## The short version

This is the vocabulary of the whole section in plain words, grouped by topic so that it can be listened to. Each entry says what the term means and, where useful, what people confuse it with.

Do not try to memorise it in one pass. Listen to one group, then try to define each term aloud before hearing the meaning. Knowing a thing and being able to say it are different skills, and this page is practice for the second.

## The problem it solves, and where you meet it

In an interview you are asked how you handle context growth in a long running agent. You have solved exactly this. You answer, "we sort of trim the old stuff and keep the important bits somewhere."

The interviewer was listening for compaction, external state and context budget. Your solution was good and your description made it sound improvised.

The wrong instinct is to memorise a list of impressive words. Used loosely they sound worse than plain speech, because the follow up question exposes them. The fix is to attach each term to something you have done: say the term, then the concrete example, then the trade off.

## How it works

For each term, use three beats. Define it in one sentence. Give an example from a system you know. Name what it costs or when it fails.

Try it with idempotency. It means doing something twice has the same effect as doing it once. In my refund flow, the payment call carries a key so a retry does not pay again. The cost is that the receiving side has to store and check those keys.

That is a complete interview answer in three sentences.

## The picture to hold in your head

Think of labels on a well organised workshop wall. The label does not make you a carpenter. It lets you ask a colleague for the right tool quickly, and lets them trust that you know which one you mean. Where the picture breaks is that software terms are used loosely, and two people may mean different things, so when it matters, say what you mean by it.

## The types, from simple to deep

### How models work

Token. The unit of text a model reads and writes, often part of a word. Cost and limits are counted in tokens.

Embedding. A list of numbers representing meaning, so that similar things are close together.

Attention. The mechanism by which each position gathers information from other positions.

Transformer. The architecture built from repeated layers of attention and small networks.

Context window. The most text a model can consider at once. It is not memory between calls.

Parameters, or weights. The numbers learned in training.

Temperature. A setting for how much randomness to use when picking the next token. Low does not mean correct.

Mixture of experts. A model in which only some parts are used for each token, so that the total size is much larger than the work per token.

Multimodal. Handling more than text, such as images or audio.

### Training

Pretraining. Learning to predict text from a very large collection.

Fine tuning. Further training on narrower examples to change behaviour. It is not the usual way to add facts that change.

Adapter tuning, often called LoRA. Training a small set of added weights while the original stays frozen.

Reinforcement learning from human feedback. Training towards outputs people prefer, through a model of their preferences.

Distillation. Training a smaller model to imitate a larger one.

Reward hacking. Scoring well on the measure without achieving the intent.

### Running models

Inference. Using a trained model.

Prefill and decode. Reading the input, which can be done largely in parallel, and then writing the output one token at a time.

Time to first token. The wait before the reply starts.

Throughput. Work completed per unit of time, across all requests.

Batching. Processing several requests together to use the hardware well.

Prompt caching. Reusing the processing of an identical beginning of a prompt. A changing timestamp at the start defeats it.

Quantisation. Storing numbers with less precision to save memory and time.

Routing. Choosing which model handles a request.

### Building applications

Prompt. The input you give. Context engineering is the wider craft of deciding everything the model sees.

Structured output. A reply constrained to a schema. It guarantees shape, not truth.

Tool calling, or function calling. The model requests an action and your code performs it.

Retrieval augmented generation. Fetching evidence and placing it in the context before answering.

Chunking. Splitting documents into pieces for indexing.

Hybrid search. Combining keyword and meaning based search.

Reranking. Reordering retrieved candidates with a slower, more accurate model.

Approximate nearest neighbour search. Finding close vectors quickly at some loss of completeness.

Recall. The share of the right items that were actually found.

### Agents

Agent. A model in a loop with tools, choosing its next step.

Workflow. Steps fixed in code, with models used inside them.

Harness. Everything around the model that makes it act.

Compaction. Summarising history so that a long run can continue.

Working, semantic, episodic and procedural memory. The current task, facts, past events and ways of doing things.

Multi agent system. Several model loops with divided roles. It adds coordination cost.

Model Context Protocol. A standard for offering tools and data to agent applications.

Agent skills. Folders of instructions loaded when relevant.

Durable execution. Running long work so that it survives failure and resumes.

Idempotency. Repeating an action has no further effect.

Human in the loop. A person reviews or approves at defined points.

### Quality and safety

Evaluation, or eval. A repeatable test of system behaviour.

Grader. The logic that scores a result.

Judge. A model used as a grader. It must itself be measured.

Regression set. Tasks that should keep passing.

Hallucination. A confident statement that is false or unsupported.

Grounding. Tying claims to evidence.

Faithfulness. Agreement with the supplied evidence, which is different from being true.

Trace and span. The story of one request, and one timed step in it.

Prompt injection. Instructions hidden in content that the model follows.

Lethal trifecta. Private data, untrusted content and an outward channel together.

Least privilege. Only the access the task needs.

Sandbox. An isolated place to run actions.

Alignment. Getting the model to do what is intended.

Sycophancy. Agreeing with the user at the expense of accuracy.

Red teaming. Deliberately attacking a system to find weaknesses.

Interpretability. Studying what happens inside a model.

## What to do with this, and when to ignore it

Take one group a day. Cover the definition and say it yourself. Then give your own example. Mark the ones where you have no example, because those are the gaps worth a practical exercise.

In real conversations, use a term when it saves time and the listener knows it. Otherwise say the plain thing.

The qualifier: a glossary gives breadth. It will not survive a second follow up question. For any term that matters to your role, read its full doc and build something small.

## Scenarios where this pays off

### The vague answer

The symptom is "we handle it somehow." The fix is term, example and trade off.

### The wrong word

The symptom is calling any pipeline with a model an agent. The follow up exposes it. Say workflow when the steps are fixed.

### Two meanings

The symptom is an argument about "memory" where one means the context window and the other a database. Ask which.

### The overloaded term

The symptom is "evaluation" used for a benchmark, a test set and a live metric. Name the one you mean.

## Questions to answer out loud

What is the difference between a workflow and an agent?

Pause and answer.

In a workflow code fixes the steps. In an agent the model chooses them.

What is the difference between faithful and correct?

Pause and answer.

Faithful follows the evidence given. Correct matches reality.

What is the difference between time to first token and throughput?

Pause and answer.

One is how long a user waits for the start. The other is total work completed over time.

What is the difference between fine tuning and retrieval?

Pause and answer.

Fine tuning changes how the model behaves. Retrieval changes what it is shown.

What is the difference between durable execution and idempotency?

Pause and answer.

One remembers progress. The other makes repeating a step harmless.

## The practice problem

Under an hour. Pick fifteen terms from this page that appear in your own work.

Before starting, write how many you think you can define with an example in under thirty seconds each.

Record yourself doing all fifteen, then listen back.

You pass if the prediction came first, you count the successes honestly and you redo the failures once. You fail if you only read them silently.

## The thirty-second version

A term is useful when you can define it in a sentence, attach it to something you built and say what it costs. Listen by group, answer before you hear the meaning and turn every term without an example into a small exercise.

## Sources, for reading, not listening

This page collects terms explained, with their sources, in the other docs of this section: https://github.com/akhil2308/my-learning/tree/main/ai-concepts

Connected docs in this section: 10-landscape/01_the_ai_landscape_late_2026.md, 07-agents/01_what_an_agent_is.md, 08-quality/02_evaluating_agents_and_llm_as_judge.md
