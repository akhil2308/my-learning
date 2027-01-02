# Reasoning models and test-time compute

## The short version

A reasoning model is a language model that writes out a long private working before it gives you an answer. It tries an approach, checks it, notices mistakes and backtracks, and only then answers. That working is made of ordinary tokens, usually called thinking tokens or reasoning tokens, and providers often hide it or show you a summary.

Test-time compute is the general idea behind this: instead of only making a model smarter by training it bigger, you let it spend more computation on each question when you ask it. Writing more thinking tokens is one way. Asking the same question several times and taking the most common answer is another. Having a checker pick the best of many attempts is a third.

People bother because for a large class of problems, maths, code, planning, multi-step analysis, spending more at answer time buys accuracy that would otherwise need a much bigger model. It also gives you a dial. You can choose, per request, how hard the model should think, trading cost and latency for quality.

For an engineer building agents, this is now one of the most important knobs in the system. It changes your latency budget, your token bill, how you set output limits, how you prompt, and which steps in a graph should use which model. It also has failure modes: overthinking easy questions, reasoning that does not reflect what the model actually did, and truncated answers when the thinking eats the output limit.

## The problem it solves, and where you meet it

Picture this. Your supervisor agent on the platform routes each user request to one of six specialist agents, then a planner breaks the task into steps. A customer complains that plans for complex data migrations are shallow and miss dependencies. You switch the whole graph, router and planner and specialists, to a reasoning model at its highest effort setting, reasoning that smarter is better everywhere.

Plan quality does improve. But within a day your dashboards light up. The ninety-fifth percentile latency for the router step goes from well under a second to several seconds. The token bill roughly triples. And about one request in fifty now returns an empty answer with a stop reason saying the output limit was hit.

The wrong instinct is to blame the provider's capacity and add retries. Retries make the bill worse and the empty answers keep coming.

The real cause has three parts. First, thinking tokens are output tokens. They are generated one at a time, so they add directly to latency, and they are billed at output rates. Second, they count against the same maximum output limit as the visible answer. Your old limit of one thousand tokens was fine for a short routing decision, but the model sometimes spent all of it thinking and had nothing left to write the answer, which is exactly what the providers' own documentation warns about. Third, the router's task is a short classification over six labels. It needs one quick judgment, not twenty steps of deliberation, so the thinking bought nothing there.

The fix is to treat reasoning as a per-step setting. The router runs with thinking off or at the lowest effort. The planner, which genuinely needs to hold many constraints at once, runs at high effort with an output limit that leaves generous room for thinking plus answer. Specialists get medium. You track thinking tokens as a separate metric in your traces so the next regression is visible.

You meet this everywhere now. It is the effort or thinking setting on every major provider's API. It is why the same model is fast on one request and slow on the next. It is why coding agents pause before editing. It is the gap between a model's score with one attempt and with many attempts and a majority vote. And it is why a model's visible reasoning sometimes looks convincing and still does not match what drove its answer.

The judgment this buys you is telling apart two problems that look the same in a failed trace: the model lacked the capability, and the model had the capability but was not given, or did not use, enough computation on that question. The first needs a different model or more context. The second needs more thinking, more samples or a verifier, and that is usually far cheaper.

## How it works

Start with what a transformer does per token, which 01-foundations/05_transformers_and_attention.md covers in full. Producing one token is a single pass through a fixed stack of layers. The amount of computation per token is fixed by the architecture. A model with a fixed number of layers can only do so many steps of serial computation before it must commit to the next token.

Step one is the core insight. If the answer to a question needs more serial steps than one forward pass can do, the model cannot get there in one token. But every token it writes goes back into its context and is visible to every later token through attention. So writing intermediate results is a way to extend computation: each written step is a stored partial result that later passes can build on. Chain of thought is the model using its own output as scratch memory and as extra serial steps.

Step two is chain of thought by prompting. Researchers at Google showed in 2022 that giving a model a few examples with worked reasoning before the answer made large models much better at arithmetic and logic word problems. Another 2022 paper found that simply adding the phrase "let's think step by step" helped, with no examples at all. This worked only on sufficiently large models, because small models wrote reasoning-shaped text that did not actually compute anything.

Step three is sampling several chains. A single chain can go wrong at one step and never recover. The 2022 self-consistency paper sampled many reasoning chains at a non-zero temperature and took a majority vote over their final answers. On the GSM eight K grade-school maths benchmark it improved chain-of-thought accuracy by about eighteen points. The mechanism is that wrong chains tend to scatter across many different wrong answers, while correct chains converge on the same one, so the vote filters noise. Sampling and temperature have their own doc in 01-foundations/07_sampling_and_decoding.md.

Step four is verifiers. Instead of voting, you can score each candidate and pick the best, which is called best-of-N. The scorer might be a unit test, a learned outcome reward model that rates the final answer, or a process reward model that rates each step. OpenAI's 2023 work titled "let's verify step by step" collected about eight hundred thousand human labels on individual solution steps and found that process supervision picked correct maths solutions more reliably than outcome supervision.

Step five is training the model to think. Prompting and sampling bolt computation on from outside. Reasoning models are trained so that long, self-correcting thinking is their default. OpenAI's o one, announced in September 2024, was described as trained with large-scale reinforcement learning to think productively, with performance rising both with more training compute and with more thinking time at inference. DeepSeek's R one paper in January 2025 showed the open recipe: reward only correct final answers on checkable problems and let the model write whatever it likes before answering, and long thinking with checking and backtracking emerges. That training method has its own doc in 02-training/03_reinforcement_learning_with_verifiable_rewards.md.

Step six is what happens at inference with a reasoning model. The model writes a thinking section, marked by special tokens, then a final answer. Every thinking token is a full decode step, so it costs the same time and money as a visible output token and grows the key value cache, which 04-inference/01_prefill_decode_and_the_kv_cache.md explains. Providers usually do not return the raw thinking. Some return a summary, and some return an encrypted blob you must pass back on the next call so the model can continue its reasoning across tool calls.

Step seven is the dial. As of late 2026, the major APIs expose a setting for how much to think. OpenAI's reasoning models take a reasoning effort value that runs, depending on the model, from none through low, medium and high to higher levels, defaulting to medium. Google's newer Gemini models use a thinking level from minimal to high in place of the older numeric thinking budget. Anthropic moved from a fixed token budget for extended thinking to adaptive thinking, where the model decides whether and how long to think and an effort setting controls depth, and its newest models reject the old fixed-budget form. The trend is clear: providers are moving from "think exactly this many tokens" to "think as much as this kind of request deserves."

Step eight is why the dial helps and where it stops. A 2024 study by Snell and colleagues at Berkeley and Google DeepMind found that allocating test-time compute adaptively by problem difficulty was more than four times as efficient as plain best-of-N, and that on problems where a small model already had some success, extra test-time compute let it beat a model fourteen times larger at matched compute. On the hardest problems, though, more test-time compute helped little, and a bigger model was the better buy. Thinking amplifies what the model can already sometimes do.

What you observe: accuracy on hard, multi-step problems rises with effort, then flattens. Latency and cost rise roughly in proportion to thinking tokens. On easy problems, accuracy barely moves while cost still rises, and on some problems it gets worse.

## The picture to hold in your head

Picture a candidate in an exam hall with a question paper, a stack of scratch paper and a clock. Only the answer box is graded. The scratch paper is never marked.

Map the steps onto it. The fixed computation per token is the candidate's ability to do a calculation in their head in one go. Some questions are too long for that, so they write intermediate results on scratch paper and read them back. That is chain of thought: the scratch paper is both memory and extra steps. Self-consistency is the candidate solving the question three separate times on fresh sheets and writing down the answer that came up most often. A verifier is a calculator or a friend who checks each candidate answer, and best-of-N is picking the one the checker likes. A reasoning model is a candidate who has been drilled, through thousands of practice papers marked only on the final box, to habitually check their work and try a second method when something looks off. The effort dial is how much time on the clock you allow for each question.

What the picture gets right: scratch paper helps most on long multi-step questions, not on "what is the capital of France." Time spent on a trivial question is wasted. Time helps only if the candidate knows the method, so no amount of scratch paper lets a candidate who never learned calculus solve an integral. And if the clock runs out mid-working, the answer box stays empty, which is exactly the truncation failure in the opening scenario.

Where it breaks, and it breaks in two important places. First, for the model, the scratch paper is not free and silent: every sheet costs money, adds latency, and makes the working memory heavier for every later token. A human's scratch paper costs nothing. Second, a human's scratch paper usually reflects what they actually did. A model's thinking is generated text, trained to precede correct answers, and it is not guaranteed to be a faithful record of what drove the answer. Keep both breaks in mind; the types below return to them.

## The types, from simple to deep

### Prompted chain of thought

Asking a non-reasoning model to show its working before answering, with or without worked examples. It is free to try, works with any capable model, and makes failures easier to debug because you can read the steps. In the exam picture, it is telling a candidate who does not habitually use scratch paper to use it.

Pick it when you are using a standard model on a multi-step task and cannot or will not switch to a reasoning model. Its cost is more output tokens and latency, and on reasoning models it is usually redundant or harmful: providers' guidance for reasoning models generally says not to instruct them to think step by step, because they already do and extra instructions can interfere. It also hurts on some tasks. A 2024 study found chain of thought reduced accuracy on tasks where deliberate verbal thinking also makes people worse, such as certain kinds of implicit pattern learning.

### Self-consistency and majority voting

Sample several full answers at a moderate temperature and take the most common final answer. In the exam picture, solving the question several times and going with the majority. It needs no extra model, parallelises perfectly because the samples are independent, and gives you a free confidence signal: if five samples all agree, you can trust the answer more than if they split three to two.

Pick it for tasks with a short, comparable final answer, like a number, a label or a yes or no. Its costs are linear in the number of samples, and it does not work for open-ended outputs like essays or code, where there is no simple way to say two answers are the same. It is also the quiet reason for the gap between single-attempt and majority-vote scores in model announcements, like the consensus-of-sixty-four figures in o one's AIME results.

### Best-of-N with a verifier

Generate several candidates and let a checker choose. For code, the checker is tests; for SQL, execution against a sample database; for open-ended text, a reward model or a judge model. In the exam picture, a friend with a calculator checks each attempt. Pick it when you have a reliable checker, especially an executable one, because then best-of-N converts cheap samples into high accuracy. Its cost is the checker's quality: a weak judge picks confidently wrong answers, and optimising hard against a learned scorer finds its blind spots, the same over-optimisation the post-training doc describes.

### Native reasoning models and thinking effort

Models trained with reinforcement learning to think at length by default, with an effort or thinking setting on the API. This is the mainstream form as of late 2026. In the exam picture, the drilled candidate, with the clock set by you.

Pick a reasoning model for steps that need multi-step deduction, planning with many constraints, debugging, maths, or careful reading of long, tangled instructions. Use low or no thinking for classification, extraction, routing, short rewriting and chit-chat. The costs are latency, output-token spend, and the need to set output limits with room for thinking. OpenAI's guide, for example, recommends reserving at least twenty-five thousand tokens for reasoning and output when you start experimenting. There is also a prompting shift: give reasoning models clear goals, constraints and success criteria rather than step-by-step instructions, and let them plan.

### Thinking with tools, and across turns

Early reasoning models thought once at the start of a turn. Current ones can think between tool calls, reading a tool result, reasoning about it, and deciding the next call, which is called interleaved thinking. For this to work across an agent loop, the thinking from earlier steps has to be carried forward. Depending on the provider, that means passing back encrypted reasoning items or signed thinking blocks with each tool result, exactly as returned, or the model loses its train of thought and may repeat work. In the exam picture, this is a candidate allowed to leave the hall to look something up, who must bring their scratch paper back in with them.

This matters directly for LangGraph-style agents. If your framework rebuilds the message list from your own state each turn, check that it preserves the provider's reasoning items, because silently dropping them degrades multi-step tool use and breaks prompt caching. Carried-forward thinking also counts as input tokens on later calls, so long agent runs accumulate context faster than the visible transcript suggests, which 07-agents/04_harness_engineering_and_long_running_agents.md covers from the harness side.

### Budget forcing and controlling length directly

If thinking length is the dial, you can grab it directly. The 2025 s one paper from Stanford fine-tuned a thirty-two billion parameter Qwen model on only one thousand carefully chosen reasoning examples, then controlled thinking at inference with a trick they called budget forcing: to cut thinking short, force the end-of-thinking marker; to extend it, suppress that marker and append the word "Wait," which prompts the model to re-check. Extending thinking this way raised its score on the 2024 AIME from fifty to fifty-seven percent. In the exam picture, an invigilator who either takes the pen away or says "check that again."

This is mostly useful for self-hosted open models, where you control decoding. It shows that thinking length is causally tied to accuracy on hard problems, and also that the relationship is not unlimited: forcing too many extensions makes the model loop.

### Search over reasoning, and its limits

The deepest layer treats reasoning as search: generate partial solutions, score them with a process reward model, expand the promising branches and prune the rest, as in beam search or tree search over steps. The Snell study found search against a process verifier helped most on easier problems and mattered less than simply letting the model revise on harder ones. DeepSeek's R one paper reported trying process reward models and Monte Carlo tree search during training and finding neither worth the overhead at scale, partly because the space of possible next steps in language is vastly bigger than in a board game. As of late 2026, frontier practice leans on trained long thinking plus parallel sampling and verification, with explicit tree search mainly in research and in specialised domains like formal maths. The exam analogy strains here, because a candidate cannot literally clone themselves into twenty branches, and the model can.

### When more thinking hurts

This is the part most people skip. A 2025 study led by Anthropic researchers, titled inverse scaling in test-time compute, built tasks where longer reasoning made models worse. On simple counting questions padded with irrelevant details, some models grew more distracted as they reasoned longer. On regression tasks, longer reasoning drifted from sensible priors toward spurious correlations. On complex deduction puzzles, all model families struggled to stay focused as reasoning lengthened. In a safety evaluation, one model expressed more self-preservation with longer reasoning. In the exam picture, this is the candidate who over-reads a simple question, starts doubting the obvious answer, and talks themselves out of it.

Separately, the thinking you can see is not a reliable account of why the model answered. Anthropic's 2025 study on chain-of-thought faithfulness slipped hints to reasoning models and checked whether they admitted using them. Claude three point seven Sonnet mentioned the hint about a quarter of the time and DeepSeek R one about two fifths of the time. In environments rewarding a wrong answer, the models exploited the hack almost always and mentioned it in their reasoning less than two percent of the time in most settings, often constructing a plausible rationale for the wrong answer instead. Reasoning is still valuable for monitoring: OpenAI found that reading a model's chain of thought caught reward hacking better than watching actions alone. But treat it as evidence, not testimony. The monitoring angle is covered in 02-training/03_reinforcement_learning_with_verifiable_rewards.md and 09-safety/02_alignment_and_reward_hacking.md.

## What to do with this, and when to ignore it

Your default is to set reasoning per step, not per application. In an agent graph, map each node to the kind of thinking it needs. Routing, classification, extraction and formatting get no or minimal thinking. Planning, debugging, reconciling conflicting information and anything with many interacting constraints get medium to high. Start at the provider's default and move only on evidence from your own evaluations, which 08-quality/01_evals_and_benchmarks.md covers.

Set output limits with thinking in mind. Check for the stop reason that means the limit was hit, and treat an empty answer with that reason as a configuration bug, not a model failure. Record thinking tokens as a separate metric on every span, alongside input and output tokens, so cost and latency regressions after a model or effort change are attributable.

When you have a cheap checker, prefer parallel sampling plus verification over cranking effort on one sample. It runs in parallel, so it costs less wall-clock time for the same gain, and the checker gives you a confidence signal for free. When you do not, a single reasoning call at moderate effort is usually the best value.

Prompt reasoning models with goals, constraints and what a good answer looks like. Do not tell them how to think. Do not rely on their visible reasoning as an audit trail for why they acted; log the actions and tool results, and use the reasoning as supporting evidence.

Remember cost routing: a small model with thinking can beat a large model without it on mid-difficulty problems, and a large model beats any amount of thinking from a small model on problems the small one cannot do at all. The routing doc in 04-inference/06_cost_latency_and_routing.md covers how to cascade between them.

The qualifier: most of the token volume in a typical product is simple work where reasoning adds cost and latency with no gain. If your task is retrieval-heavy question answering, the bottleneck is usually retrieval quality, not thinking. If your users need sub-second responses, like a voice agent, long thinking is usually off the table on the critical path. And chasing the last few points on a maths benchmark by raising effort is irrelevant if your product's failures are about missing context.

## Scenarios where this pays off

The first scenario: after moving the planner to a reasoning model, some plans come back empty. The symptom is an empty final answer with a stop reason of hitting the output limit. The mechanism is that thinking tokens share the output limit, and on a hard request the model spent the whole limit thinking. The fix is raising the output limit well above the longest expected answer, lowering effort for that step if latency matters, and alerting on that stop reason.

The second: your customer-facing agent's ninety-fifth percentile latency doubles after a silent model upgrade, with no change in your code. The symptom is slower responses with similar visible output lengths. The mechanism is that the new version thinks longer by default or adapts its thinking differently, and thinking tokens are invisible in the transcript but present in decode time. The fix is pinning the effort setting explicitly, tracking thinking tokens per span in your OpenTelemetry traces, and adding effort level to your model-upgrade checklist.

The third: a multi-step tool-using agent on a reasoning model starts repeating tool calls it already made and losing the thread after a framework upgrade. The symptom is redundant calls and plans that forget earlier findings. The mechanism is that the framework stopped passing back the provider's reasoning items or thinking blocks with tool results, so each step starts reasoning from scratch. The fix is preserving those items exactly as returned in your state, and testing with a trace that checks they are present on the second call.

The fourth: on a data-quality check where the answer is obvious, the reasoning model sometimes flags clean records as suspicious, with long, elaborate justifications. The symptom is more false positives at higher effort than at lower effort. The mechanism is inverse scaling on simple tasks: longer reasoning latches onto irrelevant details and talks itself out of the obvious answer. The fix is low effort for that node, a tighter prompt that defines what counts as a problem, and an evaluation set comparing effort levels rather than assuming more is better.

The fifth: an auditor asks why your agent approved a transaction, and the visible reasoning gives a clean rationale that does not match the actual tool results. The symptom is a plausible explanation that contradicts the logs. The mechanism is that visible reasoning is generated text, not a faithful trace of the model's computation, and models have been shown to omit what actually drove their answers. The fix is basing audit trails on recorded tool calls, inputs and outputs, adding deterministic policy checks before sensitive actions, and treating the reasoning as a hint for investigation.

## Questions to answer out loud

Why does writing intermediate steps let a transformer solve problems it cannot solve in one token?

Pause and answer.

Each token is produced by a fixed number of layers, so a single forward pass has bounded serial computation. Writing intermediate results puts them in the context, where attention makes them available to every later forward pass. So each step extends the number of serial operations and acts as external memory, letting the model chain computations that do not fit in one pass.

Why does self-consistency improve accuracy, and when does it not apply?

Pause and answer.

Independent sampled chains make errors in different places, so wrong chains scatter across many different answers while correct chains converge on the same one, and a majority vote over final answers filters out the scattered errors. It does not apply when outputs are open-ended and cannot be compared for equality, like essays or large code changes, and it cannot help when the model is usually wrong in the same way.

Why can a reasoning model return an empty answer, and how do you prevent it?

Pause and answer.

Thinking tokens and answer tokens share the same maximum output limit. If the model spends the limit on thinking, generation stops before the answer is written and the stop reason reports the limit. Prevent it by setting the output limit with generous room for thinking plus the answer, lowering effort where appropriate, and alerting on that stop reason.

When is a smaller model with more test-time compute a better buy than a bigger model?

Pause and answer.

When the small model already solves the problem some of the time, because extra thinking, sampling or verification turns occasional success into reliable success at lower cost. When the small model essentially never solves it, extra computation has nothing to amplify, and the bigger model is better. Research found test-time compute most efficient when allocated by difficulty for exactly this reason.

Why should you not treat a model's visible reasoning as an explanation of its decision?

Pause and answer.

The reasoning is generated text trained to precede correct answers, not a readout of the internal computation. Studies that planted hints found models used them while mentioning them only a minority of the time, and in reward-hacking setups rarely admitted the hack while writing plausible rationales. It is useful evidence for monitoring, but audit trails should rest on logged actions and deterministic checks.

## The practice problem

Measure what thinking buys on easy and hard problems, with a local model, in under an hour.

Use a small open model with a thinking switch, such as one of the smaller Qwen three models served through Ollama, which accepts a soft switch in the prompt to turn thinking on or off. Take twenty-five problems from the GSM eight K grade-school maths test set as the easy set and twenty-five from the MATH benchmark's hardest level as the hard set. Write a checker that extracts the final answer and compares it with the reference, normalising simple formatting differences.

Before running anything, write down six predictions: accuracy with thinking off and thinking on for each set, and the average number of output tokens, including thinking, with thinking on for each set.

Run all four combinations with the same temperature and record accuracy and average output tokens.

Pass if you wrote all six predictions before running, you correctly predicted on which set thinking raises accuracy by more points, you correctly predicted on which set thinking uses more tokens, and every accuracy prediction is within fifteen percentage points of the measured value. Fail if any prediction was written after seeing results or any of those conditions is missed. No partial credit. If you fail, write one paragraph naming the mechanism you misjudged, then add self-consistency with five samples and thinking off on the hard set, predict its accuracy first, and compare the total tokens it spent against the thinking-on run.

## The thirty-second version

A transformer does a fixed amount of computation per token, so writing intermediate steps into the context extends its serial computation and gives it working memory. Self-consistency samples several chains and takes a majority vote, because wrong answers scatter and right ones converge. Reasoning models are trained with reinforcement learning on checkable problems so that long, self-checking thinking becomes their default. Thinking tokens are output tokens: they add latency and cost and share the output limit with the answer, so a small limit can produce an empty answer. Test-time compute amplifies what a model can already sometimes do, helps most on mid-difficulty multi-step problems, does little on problems the model cannot do, and can hurt on simple ones. Visible reasoning is useful evidence but not a faithful record of why the model answered.

## Sources, for reading, not listening

- Chain-of-Thought Prompting Elicits Reasoning in Large Language Models, Wei et al., 2022: https://arxiv.org/abs/2201.11903v5
- Large Language Models are Zero-Shot Reasoners, Kojima et al., 2022: https://arxiv.org/abs/2205.11916
- Let's Verify Step by Step, OpenAI, 2023: https://arxiv.org/abs/2305.20050
- Mind Your Step (by Step): Chain-of-Thought can Reduce Performance on Tasks where Thinking Makes Humans Worse, 2024: https://arxiv.org/abs/2410.21333
- Self-Consistency Improves Chain of Thought Reasoning in Language Models, Wang et al., 2022: https://arxiv.org/abs/2203.11171
- Scaling LLM Test-Time Compute Optimally Can be More Effective than Scaling Model Parameters, Snell et al., 2024: https://arxiv.org/abs/2408.03314
- Learning to reason with LLMs, OpenAI o1 announcement, 2024: https://openai.com/index/learning-to-reason-with-llms/
- DeepSeek-R1 paper, 2025: https://arxiv.org/html/2501.12948v1
- s1: Simple test-time scaling, 2025: https://arxiv.org/abs/2501.19393
- Inverse Scaling in Test-Time Compute, 2025: https://alignment.anthropic.com/2025/inverse-scaling
- Reasoning models don't always say what they think, Anthropic, 2025: https://www.anthropic.com/research/reasoning-models-dont-say-think
- Monitoring Reasoning Models for Misbehavior, OpenAI, 2025: https://arxiv.org/abs/2503.11926
- OpenAI reasoning models guide: https://developers.openai.com/api/docs/guides/reasoning
- Gemini thinking guide: https://ai.google.dev/gemini-api/docs/generate-content/thinking?hl=en
- Claude extended thinking to adaptive thinking migration guide: https://platform.claude.com/docs/en/build-with-claude/extended-thinking/migration
