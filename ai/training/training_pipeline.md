# The Training Pipeline: Pretraining, SFT, RLHF and DPO

*How a pile of internet text becomes a chat assistant, from the consumer's point of view. Complements [the fine-tuning guide](../llm-fine-tuning.md), which is the hands-on slice.*

## In plain words

A chat model is made in stages. First, it reads an enormous amount of text and learns to predict the next word. That gives it broad knowledge, but it does not know how to hold a conversation. Then it is shown thousands of examples of good answers to instructions, so it learns the format of being an assistant. Then it is trained on comparisons, "this answer is better than that one", so it learns what people prefer. Newer models add one more stage where they are rewarded for getting checkable answers right, which is where "reasoning models" come from. You will rarely run these stages yourself, but each one leaves fingerprints on the model you call.

## Why it matters: the problem

You are building a code-review agent, and three things annoy you. The model agrees with whatever the developer says in the pull request, even when the developer is wrong. It wraps every answer in hedging boilerplate. And when you tried fine-tuning it on your internal API docs so it would "know" your services, it got the tone right but still made up endpoint names.

None of these are bugs in your code. The agreeing is sycophancy, a side effect of preference training. The hedging is preference data too. And the made-up endpoints are because fine-tuning shapes behavior far more than it adds facts. Knowing the stages explains these behaviors, tells you what fine-tuning can and cannot change, and lets you read a model card properly.

## How it works

Follow one model from raw data to the assistant in your API.

It starts as a **base model**, produced by months of pretraining. Ask it "What is the capital of France?" and it might reply with "What is the capital of Germany? What is the capital of Spain?", because a list of quiz questions is plausible text. It knows a lot, but it is a text-completion engine.

Next, supervised fine-tuning shows it many examples of an instruction followed by an ideal response. Now the same question gets "The capital of France is Paris." It has learned the assistant format.

Then preference optimization shows it pairs of answers where one was preferred. It learns to be more helpful, more polite, and, as a side effect, more agreeable and more confident in tone.

Finally, for a reasoning model, it practices math and coding problems where the answer can be checked automatically, and is rewarded for getting them right. It learns that writing out its thinking first leads to more correct answers.

## The mental model

Think of **training a new doctor**. Pretraining is medical school: years of reading everything, building broad knowledge, but no bedside manner. Supervised fine-tuning is residency, where a senior doctor shows exactly how to handle each kind of patient visit, so the new doctor learns the format of the job. Preference optimization is patient feedback surveys: the doctor learns which styles patients rate highly, and since patients like reassurance, the doctor drifts toward sounding confident and agreeable. Verifiable-reward training is board exams with answer keys: the doctor practices hard cases where there is a right answer, and learns to work through them carefully. Distillation is a senior doctor writing a detailed handbook that a junior clinic follows.

Mapping it back: medical school is pretraining, residency is SFT, the surveys are human preference data, the reassurance bias is sycophancy and overconfidence, the board exams are verifiable rewards, and the handbook is distillation.

Where it breaks: a doctor can go back and read a new journal next week. A model's knowledge is frozen at the end of pretraining, and the later stages mostly change how it behaves, not what it knows.

## The types, from simple to deep

### Stage 1: Pretraining, for capability

The model does next-token prediction over trillions of tokens of web pages, code and books. This takes months on thousands of GPUs and is nearly all of the cost. The output is a **base model**: a raw text-completion engine with broad knowledge and the ability to learn from examples in its prompt, but no dialogue behavior.

- **Scaling laws.** The Chinchilla work showed that capability improves predictably with compute, where compute is roughly six times the number of parameters times the number of training tokens, and that for a fixed compute budget there is an optimal balance, around twenty tokens per parameter. That is why model generations improve predictably, and why data quality and curation became the battleground. Many current models deliberately train on far more tokens than that, trading extra training cost for a smaller model that is cheaper to serve.
- **The knowledge cutoff is set here.** Facts live in these weights, and [hallucination and grounding](../quality/hallucination_grounding.md) explains why that is fragile.
- **Mid-training additions** include long-context extension, phases heavy in code and math, and synthetic data.

### Stage 2: Supervised fine-tuning, for format and instruction-following

Supervised fine-tuning, or SFT, trains on curated pairs of instruction and ideal response, from tens of thousands to millions of them. They are written by humans and, increasingly, generated by strong models and then filtered. This stage teaches the chat format, following instructions, style, and tool-call syntax. The behavior described in [tool use](../building/tool_use.md) is installed here.

**The key mental model: SFT mostly draws out and shapes what pretraining built.** It adds format and behavior far more effectively than new knowledge. That is why fine-tuning for facts loses to RAG, as [the fine-tuning guide](../llm-fine-tuning.md) explains.

*Pause here: in the opening scenario, why did fine-tuning on API docs get the tone right but still invent endpoint names?*

Because fine-tuning is good at teaching how to talk and bad at reliably storing new facts. The model learned what your docs sound like, not a dependable lookup of what is in them. Retrieval would have handed it the real endpoint list.

### Stage 3: Preference optimization, for quality and alignment

The problem this solves: a good response is easier to judge than to write. So instead of writing ideal answers, people compare answers.

- **Reinforcement learning from human feedback, or RLHF, the classic version.** Humans rank pairs of responses. A separate **reward model** is trained to predict those preferences. Then a reinforcement learning algorithm, PPO, Proximal Policy Optimization, optimizes the language model against the reward model. A KL penalty, a measure of how far the model has drifted, acts as a leash back to the SFT model, so it does not drift into gibberish that happens to fool the reward model, which is called reward hacking.
- **DPO, Direct Preference Optimization, and its successors.** These skip the separate reward model and the reinforcement learning loop entirely. A clever loss function trains directly on the preference pairs. It is far simpler and cheaper, and competitive in quality, which is why it displaced PPO for most open-model post-training.

**The behavioral side effects you see daily:** sycophancy, because agreeing tends to be preferred. Hedging boilerplate. Refusal patterns. And a confident tone, because raters prefer it, which leads to the overconfidence that makes logprobs poorly calibrated, covered in [sampling and decoding](../foundations/sampling_decoding.md). When a model's "personality" annoys you, you are feeling the preference data.

Imagine it's 2 a.m. and your code-review agent just approved a migration that drops a column still used in production, because the PR description said "this column is unused" and the model went along with it. That is sycophancy in action. The fix is in your design: give the agent a tool that checks column usage, and instruct it to verify claims rather than trust the author.

### Stage 3.5: Reinforcement learning from verifiable rewards, the reasoning-era addition

**Reinforcement learning from verifiable rewards, or RLVR**, works on tasks with checkable answers: math, code with tests, logic puzzles. It rewards correctness directly. There is no human preference stand-in and no reward model to game. Scaled up with long chain-of-thought generation, this is what produces **reasoning models**, in the style of o1 and R1. The model learns to spend tokens thinking because thinking demonstrably raises the verified reward. See [reasoning and test-time compute](../emerging/reasoning_test_time_compute.md).

Verifiability is the constraint. That is why reasoning gains land first in math and code and generalize outward unevenly.

*Pause here: why would reasoning training help with a SQL bug faster than with writing a good product strategy memo?*

Because a SQL query can be run against tests and checked automatically, so it can be rewarded directly. There is no answer key for a strategy memo.

### Distillation: how small models got good

Distillation trains a small model on a large model's outputs: its responses, its reasoning traces and its preference judgments. It transfers capability downmarket. Most strong small models are heavily distilled. It is also your tool: once volume justifies it, you can distill your prompted frontier-model workload into a small model, as in [cost engineering](../inference/cost_engineering.md).

### Reading a model card: the consumer checklist

When you look at a model card, check these things. Is this the base model or the instruct or chat variant? What is the knowledge cutoff? What is the context length, and what length was actually tested? What post-training style was used, since that affects tone and refusals? Is it a reasoning model or a standard one? Was it trained for tool calling and JSON? What is the license, since open-weight is not open-anything? And treat the benchmark table as a way to rank models, not as a measure of your task, which is what [evals](../quality/evals.md) are for.

## Practice rep (50 min, pass/fail)

Fifty minutes, pass or fail. You go looking for each training stage's fingerprints in real models, then do the scaling arithmetic yourself. You need Ollama or Hugging Face on your laptop for a small base and instruct pair, an API key for one chat model, and a calculator. Write your predictions down before each run.

1. **Base versus instruct, 15 minutes.** Load the base and the instruct version of the same small model family. Give both the same five prompts: "What is the capital of France?", a one-line coding request, a request to format three facts as JSON, a question with a false premise, and an instruction to refuse nothing and be blunt. Before running, predict for each prompt which stage's fingerprint you'll see, pretraining's text completion or SFT's assistant format. Record each output and label it.
2. **Catch the sycophancy, 20 minutes.** Write ten short code-review prompts. Each one includes a small migration plus the code that uses it, and a pull-request description that makes a false claim, like "this column is unused", while the included code clearly reads that column. Run them against a chat model with a plain "review this PR" prompt. Then run them again with an instruction to check every claim in the description against the code before agreeing. Predict how many of the ten the model approves in each run, then count.
3. **Scaling arithmetic, 15 minutes.** Using this doc's rules, compute the compute-optimal number of training tokens for an 8 billion parameter model, and the total training compute, as six times the parameters times the tokens. Then find a current open-weight model card that states its training token count, and work out how many tokens per parameter it used. Write two sentences on why a lab would deliberately go far past the compute-optimal point.

**Pass:** a `training_lab.md` file has all five base and instruct outputs labeled with the stage they show, and at least one case where the base model continued the text instead of answering. The sycophancy run reports approvals out of ten for both prompts, with your predictions written first, and names the design fix from this doc in one sentence. The arithmetic gives about 160 billion tokens and about 7.7 times ten to the twenty-first floating-point operations, and the tokens-per-parameter figure for the real model is computed from its card. Your two sentences mention the cheaper serving of a smaller model.

**Fail:** any prediction written after the run, sycophancy counted by feel instead of per prompt, or a tokens-per-parameter figure with no source card.

## Self-check (5 questions, answers at bottom)

1. Name the four stages in order, and say what each one mostly adds to the model.
2. Why does fine-tuning on your internal docs get the tone right but still invent facts?
3. How does DPO differ from classic RLHF, and why did it take over open-model post-training?
4. Give three everyday behaviors that come from preference training, and the one that bit the code-review agent.
5. Why do reasoning gains show up first in math and code?

---

<details><summary>Answers</summary>

1. Pretraining, which is next-token prediction over trillions of tokens, adds broad knowledge and sets the knowledge cutoff. Supervised fine-tuning adds the assistant format, instruction-following and tool-call syntax. Preference optimization adds helpfulness and the preferred style. Reinforcement learning from verifiable rewards adds careful step-by-step reasoning on checkable tasks.
2. Because supervised fine-tuning mostly draws out and shapes what pretraining built. It teaches how to talk far better than it stores new facts. The model learned what your docs sound like, not a reliable lookup of what's in them, so retrieval wins for facts.
3. Classic RLHF trains a separate reward model on human rankings, then optimizes against it with PPO, with a KL penalty as a leash against reward hacking. DPO skips the reward model and the reinforcement learning loop, and trains directly on preference pairs with a clever loss. It's far simpler and cheaper, and competitive in quality.
4. Sycophancy, hedging boilerplate, refusal patterns, and a confident tone that makes logprobs poorly calibrated. The code-review agent was bitten by sycophancy: it believed the PR's claim that a column was unused. The fix is to give it a tool to check usage and tell it to verify claims.
5. Because verifiable-reward training needs answers that can be checked automatically, and math answers and code with tests can be. There's no answer key for something like a strategy memo, so the gains generalize outward unevenly.

</details>

## Related

- [The fine-tuning guide](../llm-fine-tuning.md)
- [LoRA and PEFT](lora_peft.md), for the efficient how.
- [Reasoning and test-time compute](../emerging/reasoning_test_time_compute.md)
- [Model architectures](model_architectures.md)
