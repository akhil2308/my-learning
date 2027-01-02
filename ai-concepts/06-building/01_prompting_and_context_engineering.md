# Prompting and context engineering

## The short version

A language model has no memory between calls. Every time you call it, it sees one block of text, and everything it will do comes from that block: the instructions, the examples, the documents, the conversation so far, the list of tools it may use. That block is called the context. Prompting is writing the instructions well. Context engineering is the bigger job of deciding what goes into that block on every single call, in what order, and what gets left out.

People bother with it because it is the cheapest lever you have. Changing the context costs nothing to deploy, takes effect on the next call, and very often fixes a failure that looked like the model being too weak. A model that gets the wrong answer was usually either shown the wrong thing, shown too much, or not told clearly what was wanted.

The surprising part is that more context is not better. Models get measurably worse as the context fills with things that do not matter, even well before the window is full. So the skill is less about finding more to add and more about curating: the smallest set of tokens that gives the model what it needs for the next step.

## The problem it solves, and where you meet it

Picture an incident triage agent on your platform, built in LangGraph. A supervisor node talks to the on-call engineer and delegates to tools that query Kubernetes, pull pod logs, search the runbooks and read recent deploys. The engineer opens the session by saying: we think the payments worker is leaking memory, do not restart anything in production, just find the cause.

For the first ten or so turns it is excellent. Then, around forty tool calls in, things go strange. The agent calls the same log query it already ran three times. It proposes a rollout restart of the production deployment, which the engineer explicitly ruled out at the start. Its summaries begin to mention a cache eviction theory that one early log line hinted at and later evidence disproved. And your cost dashboard shows each call in this session is costing far more than calls in short sessions, well beyond what the extra length alone would explain.

The wrong instinct is to treat this as a model capability problem. You switch to a bigger model, and you add a line to the system prompt in capital letters saying never restart production. It helps a little, for a while, then the same pattern returns.

So you open the trace and read the actual messages list that went into the failing call. It is about one hundred and forty thousand tokens long. Most of it is raw log output from tool results, thousands of lines each, kept verbatim in the LangGraph state because the messages key simply appends everything. The engineer's constraint about not restarting anything is in the very first human message, now buried under more than a hundred thousand tokens of logs. The early, wrong cache eviction hypothesis appears in four separate assistant messages, each one restating it, so the model keeps seeing it as established. And the system prompt begins with a line that includes the current time to the second, which means the start of the prompt is different on every call, so the provider's prompt cache never gets a hit and you pay full price for the whole prefix each time.

None of this is the model being weak. It is the model doing its best with a context that is long, noisy, self-contradicting and unstable.

The fix has five parts. Stop keeping raw tool output in the message history: store full logs in Redis or object storage, and put a short summary plus a handle in the message, so the agent can fetch details again if needed. Clear old tool results once they have been used, keeping only the last few. Add a small structured field to the graph state, a running notes block with the goal, the constraints and the current hypothesis, and re-inject it near the end of every prompt, so the restart constraint is always close to where the model is reading. Send log analysis to a sub-agent with its own clean context, which reads the ten thousand lines and returns a page of findings. And move the timestamp out of the system prompt into the latest user turn, so the stable prefix stays identical and cacheable.

You meet this everywhere. Every chat product has a history that grows. Every agent accumulates tool results. Every RAG system decides how many passages to include. Every multi-agent system decides what one agent tells another. Every one of those is a context engineering decision, whether or not anyone made it deliberately.

The judgment this buys you is the ability to tell two failures apart that look identical from outside. One is a capability failure, where the model genuinely cannot do the task even with a clean, focused context. The other is a context failure, where the model could do it but was given too much, too little, the wrong order or contradictory material. Both show up as wrong answers. The test is simple and almost nobody runs it: take the failing call, hand-build the ideal short context for it, and call again. If it now succeeds, you have a context problem, and a bigger model is the expensive way to hide it.

## How it works

Start with what a model call actually is. The model receives a sequence of tokens and predicts the next one, then the next, until it stops. The chat format with system, user and assistant roles is a convention layered on top: the provider turns your list of messages, your tool definitions and your system prompt into one long token sequence with special marker tokens between the parts. What a large language model is, and why prediction produces useful behaviour, is covered in the what an LLM is doc in the foundations part.

Second, the model has no state between calls. The conversation only seems continuous because your code sends the whole history again every time. In LangGraph terms, the messages key in your state is the model's entire memory of the session, and whatever reducer appends to it is deciding what the model remembers. That is why context engineering is mostly your code's job, not the model's.

Third, every token in the context competes for the model's attention. Inside the transformer, each position computes how much to draw from every earlier position, and those weights are normalised so they add up to one. Adding more tokens does not give the model more attention to spend, it spreads the same attention across more candidates. Anthropic's engineering team describes this as an attention budget that every token draws down. The mechanism of attention itself is in the transformers and attention doc in the foundations part.

Fourth, position matters. Models tend to use information at the start and the end of a long context more reliably than information in the middle, the finding from the 2023 Lost in the Middle paper. Newer models have improved, but the practical lesson still holds: what the model most needs should sit near the end, close to where it starts generating, or at the very start. The positions and context length doc in the foundations part covers why.

Fifth, quality degrades with length even when the task stays easy. Chroma's July 2025 context rot report tested eighteen models and found that performance fell as input grew, even on simple retrieval tasks. On one conversational memory benchmark, every model family did better when given only the relevant excerpt, about three hundred tokens, than when given the full history of about one hundred and thirteen thousand tokens that also contained it. Distractors, meaning passages that are on topic but do not answer the question, hurt more as the input grew. This is the core reason curation beats accumulation.

Sixth, the model follows patterns it sees in the context more strongly than instructions it is told. If the history shows the assistant doing something four times, the fifth time is likely. If an example shows a format, the output tends to copy that format, including its accidents. This is in-context learning, and it works whether you intended the pattern or not.

Seventh, there is a cost mechanism tied to order. Providers cache the internal state computed for the start of a prompt, the key value cache, so that a later request starting with exactly the same tokens can skip recomputing them. The cache matches on an exact prefix: the first token that differs ends the match, and everything after it is computed and billed at full price. On Anthropic's API as of late 2026, a cache read is billed at roughly a tenth of the normal input price on many models, and writing to the cache costs a little more than normal input. How the key value cache works is in the prefill, decode and KV cache doc in the inference part, and the pricing side is in the cost, latency and routing doc.

Put together, these seven facts explain every context engineering technique. The model only knows what is in this call. Attention is a fixed budget spread thinner by every token. Position changes how well something is used. Length and distraction degrade quality. Patterns in the context get copied. And a stable, identical prefix is dramatically cheaper than a changing one.

## The picture to hold in your head

Think of a locum doctor covering a hospital ward, one shift at a time.

The doctor is very capable but has never worked on this ward, and forgets everything the moment the shift ends. Every shift, a new locum walks in knowing only what is on the desk. That is the model: no memory between calls, everything comes from what you hand over.

The desk holds a handover folder. At the front are the hospital's standing orders, which are the same every day: how this ward works, what the doctor may and may not do. That is the system prompt. Behind it is a list of the equipment on the trolley and what each item is for. Those are the tool definitions. Then come a few filled-in example charts showing how notes should be written here. Those are few-shot examples. Then the patient's chart itself, every note and test result since admission. That is the conversation history and the tool results. And on top, a sticky note with the question for this shift. That is the latest user message.

The folder has a fixed thickness it can hold, which is the context window. But the real limit is the doctor's attention. A doctor handed a four-hundred-page chart will skim, and will read the first pages and the last pages more carefully than page two hundred. A critical allergy written once on page three, under a mountain of routine blood results, gets missed. That is attention spreading thin and the lost-in-the-middle effect.

Context engineering is the ward clerk's job of preparing that folder for every shift. Compaction is rewriting a fat chart into a clean two-page summary: diagnosis, current plan, allergies, what has been ruled out. Clearing old tool results is filing away last week's routine blood results while keeping a note that they were normal. A sub-agent is ordering a specialist consult: the cardiologist reads the full echocardiogram report in their own office and sends back a one-page letter, so the locum never has to read the raw data. The running notes block is the whiteboard at the bedside with the goal and the do-not-do list, updated each shift and always in view. And prompt caching is photocopying the standing orders in advance: as long as the standing orders stay word for word identical and come first, the copy shop can hand over pre-made copies instantly and cheaply. Change one word at the top, even the date, and the whole batch must be reprinted.

What the analogy gets right is the division of responsibility. The doctor can only be as good as the folder, and a bad folder produces confident mistakes from a competent doctor. It also gets right that more pages are not better: a tight handover beats a complete one.

It breaks in two places. A real locum would notice a contradiction in the chart and ask about it. A model usually will not ask unless you give it a way and permission to, and it often resolves contradictions by quietly picking one side, frequently the side stated most often. And a real doctor reads in order and knows which note is newest. A model does see order, but a claim repeated four times in old assistant messages can outweigh one correction stated once, which is why a wrong hypothesis that was restated often keeps coming back. Keep both gaps in mind: the model neither asks nor weighs evidence the way a careful person would.

## The types, from simple to deep

### Clear instructions and prompt structure

The foundation is a prompt that says what is wanted plainly. A good prompt states the task, who the output is for, what good looks like, what to do when the input does not fit, and the exact output format. The most common failure is not bad wording but missing information: the writer knows the context and forgets the model does not.

Structure helps the model find things. Separate the parts clearly, with Markdown headers or with XML-style tags around each document and each section, so the model can tell instructions from data. Anthropic's long context guidance recommends putting long documents near the top and the question and instructions at the end, and reports that putting queries at the end improved response quality by up to thirty percent in their tests on complex multi-document inputs. Treat that number as a vendor's internal measurement, but the direction matches the position effects above.

Two habits pay off everywhere. Tell the model why a rule exists, because a model that knows the reason generalises it to cases you did not list. And tell it what to do instead, not only what not to do, because a bare prohibition leaves it guessing.

In the ward picture, this is writing the standing orders and the sticky note clearly. Pick it always. It costs only the discipline of writing down what you assumed was obvious.

### Few-shot examples

A few-shot prompt includes a small number of worked input and output pairs. The technique was made famous by the 2020 GPT three paper, Language Models are Few-Shot Learners, which showed that large models could pick up a task from examples in the prompt without any training.

What examples actually teach is subtler than it looks. A 2022 study by Min and colleagues found that on classification and multiple-choice tasks, replacing the correct labels in the examples with random labels caused only a small drop in accuracy. What mattered more was that the examples showed the format, the range of possible answers and what typical inputs look like. So examples are mostly a format and distribution signal. Later work argued labels do matter more in some settings, so do not take this as licence to write wrong examples, but do take it as a warning: the model will copy your examples' shape very faithfully, including their length, their tone and their mistakes.

That faithfulness has a downside the Manus team described in July 2025: an agent reviewing a batch of twenty resumes fell into a rhythm, repeating its own earlier actions because the history was full of near-identical examples of itself. They fixed it by adding small, structured variation in phrasing and formatting. The general rule is to use a few diverse, canonical examples rather than many similar ones, and to watch for the agent's own history acting as accidental few-shot examples.

In the ward picture, these are the example charts in the folder. Pick them when format or judgment is hard to describe in words. They cost tokens on every call, so they belong in the stable cached prefix.

### System prompts and the right altitude

The system prompt is the standing part: role, rules, tone, tool usage policy, output conventions. Anthropic's September 2025 context engineering write-up frames the key decision as altitude. Too low, and the prompt is a brittle tree of if-this-then-that rules that breaks on the first case nobody listed. Too high, and it is vague advice that assumes context the model does not have. The right altitude is specific enough to guide behaviour and general enough to let the model handle unlisted cases with good judgment.

Their recommended process is empirical: start with a minimal prompt on the strongest model you can use, run it against real cases, and add instructions or examples only in response to observed failures. This is the opposite of the common habit of writing a three-thousand-word prompt up front.

In the ward picture, this is writing standing orders that explain principles, not a thousand-row flowchart. Pick the minimal-then-grow process always. The cost is that you need a small evaluation set to see the failures, which the evals and benchmarks doc in the quality part covers.

### Asking the model to think first

For tasks that need several steps of reasoning, asking the model to work through the problem before answering often improves the answer, because the intermediate tokens give it somewhere to do the computation. With modern reasoning models this is increasingly built in as a thinking phase with its own budget, and over-prompting a reasoning model to think step by step can be redundant. The mechanism, and when thinking helps or hurts, is in the reasoning models and test-time compute doc in the reasoning part.

The context engineering angle is what happens to that thinking afterwards. Thinking tokens from earlier turns take up space. Anthropic's API, as of late 2026, has a context editing option that can clear old thinking blocks, and the trade-off is between keeping cache hits and freeing space. In your own LangGraph agents, keep reasoning out of the persistent state unless later steps really need it.

### Selecting what goes in

Once you move from a single prompt to an agent, the question becomes what to load for this step. There are two philosophies.

The first is to load ahead of time. You retrieve documents, memories and examples before the call and paste them in. This is RAG, covered in its own doc, the retrieval augmented generation doc in this building part.

The second is just in time. The agent keeps lightweight references, like file paths, record identifiers or saved queries, and uses tools to pull in content only when it needs it. Anthropic describes Claude Code as a hybrid: project instruction files are loaded up front, while files are found and read at runtime with search tools. Just in time keeps the context small and current, at the cost of extra tool calls and latency.

Tools are part of what you select, too. Every tool definition sits in the context on every call. Drew Breunig's June 2025 write-up on how contexts fail collected evidence that more tools can mean worse tool use, including a case where a small quantized open model failed a task when offered forty-six tools but succeeded when offered nineteen. Loading only the tools relevant to the current phase is a real quality lever, with a cache cost covered in the last type below. Tool design itself is in the structured outputs and tool calling doc in this building part, and agent memory stores are in the agent memory doc in the agents part.

In the ward picture, selecting is the clerk choosing which sections of the hospital record go in today's folder and which equipment goes on the trolley. Pick just in time for agents that explore, and ahead of time for single-shot question answering.

### Compressing what is already in

Long-running conversations and agents grow. Compression keeps them within budget, and it comes in rising degrees of aggressiveness.

The lightest is trimming: keep the system prompt and the last so many messages, drop the rest. LangChain ships a message-trimming helper for exactly this. It is cheap but forgets early constraints, which is exactly what bit the triage agent.

Next is tool result clearing. Once a tool result has been used, replace it with a short placeholder saying it was removed, keeping the call itself so the model knows it happened. Anthropic calls this one of the lightest forms of compaction, and their API offers it as a server-side option that by default starts clearing once input passes one hundred thousand tokens and keeps the three most recent tool results. In your own graph, you can do the same in a node that rewrites old tool messages before the next model call.

Then there is compaction proper: when the context nears a threshold, ask a model to summarise the history so far, and start a new context from that summary plus the most recent turns. Claude Code does this, continuing with the summary and the handful of most recently used files. Anthropic's API added server-side compaction in beta, with both on-demand and threshold-triggered modes as of late 2026. The hard part is the summary prompt. Anthropic's advice is to tune for recall first, making sure nothing the later work needs is dropped, and only then for brevity. Constraints, decisions made, things ruled out and open questions are what compaction most often loses.

Finally there are restorable compressions, a Manus idea: instead of deleting a web page or file from the context, keep its URL or path, so the agent can fetch it back. Nothing is truly lost, only parked outside the context.

In the ward picture, this is rewriting the fat chart into a discharge-style summary, filing old results, and keeping a reference to where the full record lives. Pick clearing first because it is predictable, and compaction when conversations run long. Compaction costs an extra model call and some risk of losing detail, so test it against your golden cases.

### Isolating context

Isolation means some information never enters the main context at all.

Sub-agents are the clearest case. A sub-agent gets a narrow task and a clean context, does all its messy exploration there, and returns only a condensed result. Anthropic's write-up gives a typical shape: a sub-agent might burn through tens of thousands of tokens exploring, but returns a summary that is often one to two thousand tokens. The main agent's context stays clean. How to arrange these, and when multi-agent is worth it, is in the agent architectures and multi-agent doc in the agents part, and the harness mechanics are in the harness engineering and long-running agents doc.

State schemas are the quieter case. In LangGraph, not every key in your state has to be shown to the model. You can keep raw tool output, intermediate data and bookkeeping in separate state fields, and build each prompt from a deliberate subset. The messages list becomes one input among several, not a dumping ground.

Structured notes are the third case. The agent writes a to-do list, a plan or findings into a file or a state field, and that note is re-injected near the end of each prompt. Manus calls this recitation: by rewriting its to-do list as it goes, the agent keeps the overall goal near the end of the context, where attention is strongest, across tasks that average around fifty tool calls. That is exactly the fix for the forgotten restart constraint.

In the ward picture, this is the specialist consult letter and the bedside whiteboard. Pick sub-agents when a subtask generates a lot of raw material that the main task only needs conclusions from. They cost extra model calls, extra latency and the risk that the summary leaves something out.

### Cache-aware layout

The most advanced layer is arranging the context so the expensive part never changes. Manus called key value cache hit rate the single most important metric for a production agent, because agents read far more than they write: they reported an average input to output ratio of about one hundred to one. With cached input roughly ten times cheaper than uncached on the model they used, the layout of the prompt becomes a cost decision.

The rules follow from the exact-prefix mechanism. Put stable things first: tools, then system prompt, then examples, then history. Never put a timestamp, a request identifier or a random value near the top. Make the history append-only: do not rewrite earlier messages, because a change at position five thousand throws away the cache from there on. Serialise deterministically: if your code turns a Python dictionary into JSON, make sure key order is stable, or two logically identical prompts will differ in bytes. And think twice before adding or removing tool definitions mid-session, since tool definitions come first and changing them invalidates everything after. Manus kept the full tool list fixed and instead restricted which tools the model could pick at each step, by masking at decoding time.

Notice the tension with compression. Clearing old tool results and compaction both rewrite the middle of the context, which breaks the cache. That is why Anthropic's clearing option has a setting to clear at least a minimum number of tokens at a time: clear rarely, in big chunks, so the cost of rebuilding the cache is paid back by the space saved.

In the ward picture, this is keeping the standing orders word for word identical and at the front so the copy shop can reuse them. Pick it as soon as you have agents with long loops or high traffic. It costs discipline in how your code builds prompts.

## What to do with this, and when to ignore it

Here is the default to reach for. Write a short, clear system prompt that explains reasons, and grow it only in response to failures you have seen. Use a few diverse examples where format or judgment is hard to describe. Put stable material first and the live question last. Build every prompt deliberately from state rather than appending everything to one messages list. Keep raw tool output out of the history, store it elsewhere with a handle, and clear old results. Keep a small notes block with goal, constraints and current plan, and re-inject it near the end. Use sub-agents for noisy subtasks. Keep the prefix byte-stable for caching.

Then measure. Log token counts per call, cache hit rates and the size of each part of the prompt, which the observability and tracing doc in the quality part covers. Most context problems are invisible until you look at the actual assembled prompt, and most teams never do.

The main trade-offs are completeness against focus, where more context can help recall but hurts attention, cache stability against freshness, where rewriting history saves space but costs cache hits, and isolation against coherence, where sub-agents keep contexts clean but can lose details in their summaries.

Now the qualifiers, where this knowledge does not pay off.

If your calls are short and single-shot, like classifying a ticket or extracting fields from a form, there is no context to manage beyond the prompt itself. Write a clear prompt with a few examples and move on. Compaction and sub-agents are irrelevant.

If a clean, hand-built context still fails, stop tuning the context. You have a capability problem, and the answer is a stronger model, a reasoning model, fine-tuning or breaking the task down. The fine-tuning and LoRA doc in the training part covers when training beats prompting.

If you find yourself polishing individual words in a prompt for small gains, you are probably past the point of useful return. Modern models are far less sensitive to exact wording than models from a few years ago. Time is better spent on what information reaches the model, not how it is phrased.

And do not chase long context windows as a substitute for curation. A million-token window makes it possible to include everything. The context rot evidence says that including everything is usually worse than including the right things.

## Scenarios where this pays off

### The agent forgets a constraint from the first message

The symptom is an agent that obeys a user's rule early in a session and violates it after many turns, exactly like the restart proposal in the triage story. The mechanism is that the rule lives in one early message, now far from the end of a long context and surrounded by distractors, and possibly trimmed away entirely by a last so-many-messages policy. The fix is a constraints field in the graph state, extracted once when the user states a rule and re-injected near the end of every prompt, plus a compaction prompt that is explicitly required to preserve constraints.

### A wrong hypothesis keeps coming back

The symptom is an agent that keeps returning to a theory it already disproved. The mechanism is that the theory was stated in several assistant messages, and repetition in the context acts as strong evidence, while the single disproof is one message among many. This is what Breunig calls context poisoning. The fix is to keep a current-hypothesis field in the notes block that gets overwritten, not appended, and to compact or clear the old reasoning turns so the stale claim stops being restated.

### Costs triple after a harmless-looking change

The symptom is a jump in cost per session after someone added the current date and time to the system prompt, or started shuffling retrieved examples, or changed how the tool list is built. The mechanism is the exact-prefix cache: anything that changes near the start of the prompt invalidates the cache for everything after it. On your dashboard, cache read tokens drop to near zero. The fix is to move the volatile value into the latest user message, sort anything that is generated, serialise JSON with a fixed key order, and alert on cache hit rate the way you alert on error rate.

### Adding more tools made the agent worse

The symptom is that after you connected another batch of tools to the supervisor, it started picking the wrong tool for simple requests. The mechanism is that every definition sits in the context, overlapping names and descriptions compete, and selection accuracy falls as the menu grows. The fix is to group tools by phase or specialist and give each sub-agent only its own set, to merge overlapping tools, and to sharpen descriptions, which the structured outputs and tool calling doc covers. If you must keep one large set for caching reasons, restrict which ones can be chosen at each step rather than removing definitions.

### The multi-turn version is worse than the single-turn version

The symptom is that a task done well from one complete request is done badly when the same information arrives piece by piece over several turns. The mechanism is that the model commits to early guesses based on partial information, and those guesses stay in the context. A Microsoft and Salesforce study cited in Breunig's write-up found an average drop of thirty-nine percent when prompts were split across turns. The fix is to gather requirements first and then restate them as one complete specification before the real work begins, and in LangGraph, to have a node that rewrites the accumulated requirements into a single clean brief for the worker.

## Questions to answer out loud

Why does adding more relevant-sounding material to a prompt sometimes make the answer worse?

Pause and answer.

Because attention weights are normalised across all positions, so each added token spreads the same attention budget thinner. On-topic passages that do not answer the question act as distractors, and their harm grows with input length, as Chroma's context rot tests showed. Information in the middle of a long context is also used less reliably than information at the ends.

Why does putting a timestamp at the start of a system prompt increase cost?

Pause and answer.

Because prompt caching reuses computed key value state only for an exact token prefix. A timestamp that changes every request makes the prefix differ from the first few tokens, so nothing after it can be read from cache, and the whole prompt is computed and billed at the full uncached rate.

What do few-shot examples mainly teach the model?

Pause and answer.

Mostly the format, the space of possible answers and what typical inputs look like, rather than the specific correct mappings, as the Min and colleagues study found when random labels caused only a small drop. The model copies the examples' shape closely, which is why similar examples, including the agent's own repeated history, can push it into a rut.

Why does compaction tend to lose constraints, and how do you protect them?

Pause and answer.

Because a summary prompt compresses towards what seems important for the narrative, and a one-line rule stated once early on looks minor next to a long investigation. Protect constraints by storing them in a separate state field that is never summarised and always re-injected, and by tuning the compaction prompt for recall first, checking that decisions, constraints and ruled-out options survive.

What is the trade-off between clearing old tool results and prompt caching?

Pause and answer.

Clearing rewrites content in the middle of the context, so the cached prefix ends at the first changed position and everything after must be recomputed at full price. You gain space and focus but pay a cache rebuild. The way to balance it is to clear rarely and in large chunks, so the tokens saved outweigh the one-time cost.

## The practice problem

Build a tiny experiment on context rot using your own material. Pick one fact from your notes, like a specific configuration value from one of your runbooks, and write a question whose answer is exactly that fact. Then build four contexts: the relevant paragraph alone, the paragraph plus about five thousand tokens of unrelated notes, the paragraph plus about five thousand tokens of related notes that discuss similar topics but do not contain the answer, and the paragraph buried in the middle of about fifty thousand tokens of related notes. Write twenty such questions, each with its own fact.

Before running anything, write down your predicted accuracy, out of twenty, for each of the four contexts, and which of the two five-thousand-token conditions you expect to hurt more.

Then run all eighty calls against one model you have access to, at temperature zero, and score each answer as right or wrong by exact match on the fact.

You pass if you ran all eighty calls, your prediction of which five-thousand-token condition hurts more matches the result, and your predicted ranking of the four conditions from best to worst matches the measured ranking. You fail if any of these is not true. Ties in the measured results count as matching either order. If you fail, write one paragraph naming the mechanism you underestimated, for example that the model handled distractors better than expected, or that position mattered more than length. Expect about forty-five minutes.

## The thirty-second version

The model has no memory, so each call it knows only the context you send, and context engineering is choosing that context deliberately every time. Attention is normalised across all tokens, so extra material spreads it thinner, and distractors hurt more as input grows. Information near the start and end is used more reliably than information in the middle, so put the live question and key constraints last. The model copies patterns it sees, so examples and its own history shape its output strongly. Compress with tool result clearing and compaction, isolate noisy work in sub-agents, and keep goals in a notes block that is re-injected. Keep the prompt prefix byte-identical, because caching only works on an exact prefix and cached input is several times cheaper.

## Sources, for reading, not listening

- Anthropic, Effective context engineering for AI agents, September 29, 2025: https://anthropic.com/engineering/effective-context-engineering-for-ai-agents
- Chroma Research, Context Rot: How Increasing Input Tokens Impacts LLM Performance, July 2025: https://www.trychroma.com/research/context-rot
- Manus, Context Engineering for AI Agents: Lessons from Building Manus, July 2025: https://manus.im/blog/Context-Engineering-for-AI-Agents-Lessons-from-Building-Manus
- Drew Breunig, How Contexts Fail and How to Fix Them, June 2025: https://dbreunig.com/2025/06/22/how-contexts-fail-and-how-to-fix-them.html
- Lance Martin, Context Engineering for Agents, June 2025: https://rlancemartin.github.io/2025/06/23/context_engineering
- Latent Space wiki, context engineering, on the term's origin: https://latent.space/wiki/context-engineering/
- Min et al., Rethinking the Role of Demonstrations, 2022: https://arxiv.org/abs/2202.12837
- Simon Willison, notes on Anthropic's long context prompting tips, August 2024: https://simonwillison.net/2024/Aug/26/long-context-prompting-tips/
- Claude docs, Prompt caching: https://platform.claude.com/docs/build-with-claude/prompt-caching
- Claude docs, Context editing: https://platform.claude.com/docs/en/build-with-claude/context-editing
- Claude docs, Compaction overview: https://platform.claude.com/docs/en/build-with-claude/compaction.md

Connected docs in this section: 01-foundations/01_what_an_llm_is.md, 01-foundations/05_transformers_and_attention.md, 01-foundations/06_positions_and_context_length.md, 04-inference/01_prefill_decode_and_the_kv_cache.md, 04-inference/06_cost_latency_and_routing.md, 05-reasoning/01_reasoning_models_and_test_time_compute.md, 06-building/02_structured_outputs_and_tool_calling.md, 06-building/03_retrieval_augmented_generation.md, 07-agents/02_agent_architectures_and_multi_agent.md, 07-agents/03_agent_memory.md, 07-agents/04_harness_engineering_and_long_running_agents.md, 08-quality/01_evals_and_benchmarks.md, 08-quality/04_observability_and_tracing.md, 02-training/04_fine_tuning_and_lora.md
