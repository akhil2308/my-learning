# Evals and benchmarks

## The short version

An eval is a repeatable test for an AI system. You keep a fixed set of inputs, you run your system on them, you score what comes back with a rule you wrote down in advance, and you get a number you can compare against yesterday's number. A benchmark is the same thing made public, so that many teams and many models can be compared on one shared set of questions.

People bother because language models do not fail the way normal code fails. A normal function either returns the right value or throws. A model returns something fluent every time, and the only way to know whether a change made it better or worse is to measure it on many cases at once. Without evals, every prompt edit, model swap or retrieval tweak is a guess that feels like progress.

The hard part is not running the test. The hard part is choosing cases that look like your real traffic, writing scoring rules that agree with what a careful human would say, and knowing when a difference between two numbers is real and when it is noise. Public benchmarks add one more trap: the questions leak into training data, so a high score can mean the model has seen the answers.

## The problem it solves, and where you meet it

Picture the supervisor agent on your platform. It reads an incoming customer request and routes it to one of six sub-agents: billing, deployment, workflow debugging, account access, documentation lookup, or a human. A customer complains that their deployment questions keep landing in documentation lookup. A teammate rewrites the routing prompt to add two sentences about deployment keywords, tries the customer's five example messages by hand, sees all five routed correctly, and ships it on Friday.

On Tuesday a different customer reports that their access problems now go to the deployment agent. Nobody connects the two events for a day, because the Friday change "worked". When someone finally reads the routing logs, the deployment keywords in the new prompt include the word "access", as in access logs, and the model now leans toward deployment for anything mentioning access.

The wrong instinct is to try more examples by hand, or to look at a public leaderboard and conclude that a stronger routing model would fix it. More hand testing just moves the blind spot. A leaderboard measures how a model does on someone else's questions, scored someone else's way, and says almost nothing about whether it routes your six categories correctly.

The real cause is that there was no fixed set of representative cases that every change had to pass. The prompt change fixed one slice of traffic and broke another, and nothing was watching the other slice.

The fix is a golden set: a few hundred real routing requests pulled from production traces, each labelled with the correct destination by someone who knows the product. Every prompt or model change runs against the whole set before it ships, and the result is reported per category, not just as one total. The Friday change would have shown deployment accuracy going up and account access accuracy dropping sharply, and it would not have shipped. On top of that, a sample of live traffic is scored every day, so drift shows up as a line on a dashboard rather than as a customer complaint.

You meet this everywhere a model sits in a product: prompt changes, model upgrades from a provider, switching to a cheaper model to save cost, changing the chunk size in a RAG pipeline, adding a tool to an agent. Every one of these is a change to behaviour that unit tests do not see.

The judgment this buys is telling apart two things that look identical on a demo. The first is a real improvement versus a lucky draw on a handful of examples. The second is a model that is better in general versus a model that is better on your task. Both pairs look the same when you are eyeballing five outputs.

## How it works

Step one is deciding what good means for this task, in words specific enough that two people would agree on a verdict. For routing, good means the request lands in the correct one of six destinations. For a summariser, good might mean every claim in the summary appears in the source and the three most important facts are present. If you cannot write this down, you cannot evaluate, and that is useful to discover early.

Step two is collecting cases. The best cases come from real traffic, especially from failures users reported, because those are the inputs your system actually meets. You add edge cases on purpose, and you balance the set so it contains cases where a behaviour should happen and cases where it should not. A set that only contains deployment questions cannot tell you the router over-sends to deployment.

Step three is writing graders. A grader is the code or the procedure that turns an output into a score. Some graders are exact: did the output parse as valid structured data, does the routing label equal the expected label, did the generated code pass its tests. Some graders need judgment, and for those you use a human or another model acting as a judge. Model judges have their own doc in this folder, evaluating agents and LLM as judge, so here it is enough to know they exist and need checking.

Step four is running trials. Because sampling makes model outputs vary from run to run, one run per case is one draw from a distribution. You run each case several times, or you fix the sampling settings, and you record every output, not just the score. The sampling and decoding doc in the foundations folder explains why even temperature zero does not guarantee identical outputs in practice.

Step five is aggregating with uncertainty. You average the scores, and you also compute how much that average would move if you had drawn a different sample of cases. The standard error of the mean does this: it shrinks as you add cases, roughly with the square root of the count. Anthropic's research team has argued that eval scores should always be reported with this error bar, and that when cases come in groups, such as several questions about the same document, the error bar must be computed per group. They found that on popular evals the grouped error bars were over three times larger than the naive ones.

Step six is comparing. When you compare an old prompt and a new prompt, both have run on the same cases, so you compare them case by case and look at the distribution of differences. This paired comparison removes the variance that comes from some cases simply being harder than others. Anthropic reported that question-level scores between frontier models correlate at roughly zero point three to zero point seven, which means a paired comparison is much tighter than comparing two separate averages.

Step seven is deciding and feeding back. You ship, roll back or iterate. Then the failures you see in production become new cases in the set, so the eval grows toward the shape of your real traffic over time.

## The picture to hold in your head

Think of a busy restaurant kitchen that takes its food seriously.

The head chef writes down a standard for each dish: how salty, how hot when it reaches the table, what goes on the plate. That is step one, defining good.

The kitchen keeps a list of standard tasting plates: the signature dishes, the ones regulars order most, and the dish a customer sent back last month. That list is the golden set from step two, and the sent-back dish is the production failure that became a case.

Tasting has a checklist. Some checks are instruments: a probe thermometer reads the temperature, a scale weighs the portion. Some checks need a palate: the senior chef tastes and says whether the balance is right. Instruments are code graders, the palate is a human or model judge, and that is step three.

The same recipe comes out slightly different every time, so the chef tastes three plates of a new dish, not one. That is step four, multiple trials.

Three plates are evidence, not a verdict. A dish that passes two of three might be fine or might be inconsistent, and the chef knows the difference between "probably good" and "certainly good". That is step five, the error bar.

When a cook proposes a new recipe, the chef tastes old and new side by side, on the same day, from the same batch of ingredients, so that the only thing that differs is the recipe. That is the paired comparison in step six.

Finally, the chef watches what comes back to the dishwashing station half eaten, and reads the reviews. That is online evaluation, and a dish that keeps coming back becomes a new tasting plate, which is step seven.

What the picture gets right: evaluation is a habit with fixed reference points, not a one-time inspection, and the most valuable reference points come from your own customers' complaints. Where it breaks: a kitchen's taster is a reasonable stand-in for the diner, while in AI systems many outputs can be checked exactly by code, which no palate can do. And a recipe does not secretly memorise the tasting list, whereas a model can memorise a public benchmark. Keep both breaks in mind as the doc goes deeper.

## The types, from simple to deep

### Vibe checks and spot checks

The simplest evaluation is a person trying a few inputs and reading the outputs. It is fast and it catches obvious breakage, like a prompt that now answers in the wrong language. It cannot detect a five percent regression, it is biased toward inputs the person thinks of, and it leaves no record. In the kitchen, this is the cook tasting a spoonful from the pot. Useful, necessary, and not a quality system. Keep it as the first step of error analysis, not as the decision.

### Assertion checks

The next level is turning properties you care about into code. The output must parse against a schema. It must not contain an internal hostname. A routing label must be one of six allowed values. A generated SQL query must run without error against a test database. These are the probe thermometer and the scale. They are cheap, deterministic and fast enough to run on every commit in continuous integration.

Their cost is coverage. An assertion only checks what you thought to assert, and it is brittle against valid variation: a regular expression that expects the word "refund" fails an answer that says "money back". Use assertions for hard constraints and format, and do not stretch them to judge quality.

### Golden sets with reference answers

A golden set pairs each input with an expected output. For classification, routing and extraction, scoring is exact match or field-level accuracy, and this is the backbone of most production evals. For open-ended outputs, people used to compare against a reference with word-overlap scores like ROUGE or embedding similarity. Practitioners such as Hamel Husain argue these generic similarity scores are rarely useful as quality measures for language model outputs, because two correct answers can share few words and a wrong answer can share many. They are still handy as a signal for finding outputs worth reading.

The cost of a golden set is labelling time from someone who knows the domain, and maintenance as the product changes. The common mistake is building it from inputs the team invented instead of inputs users sent.

### Error analysis, which decides what to measure

Before writing graders for anything open-ended, you need to know what actually goes wrong. The method Husain describes borrows from qualitative research. You read real traces and write a free-form note on the first failure in each, which they call open coding. Then you group the notes into a small taxonomy of failure types, called axial coding, and count each type. They suggest working through a pool of roughly one hundred diverse traces and stopping when new traces stop revealing new failure types.

The output is a ranked list of failure modes specific to your system, like "routes access questions to deployment" or "summary drops the deadline". Each one becomes a targeted grader. This is the kitchen reading the sent-back plates and noticing that most complaints are about one sauce. It costs a few hours of senior attention and saves weeks of measuring the wrong thing.

### Capability suites and regression suites

Anthropic's guidance on agent evals separates two jobs. A capability suite asks what the system can do and should start with a low pass rate, so there is room to see improvement. A regression suite asks whether the system still does what it used to, and should sit near one hundred percent. When a capability task is reliably passed, it graduates into the regression suite.

The distinction matters because the two suites are read differently. A drop of two points on a regression suite is an alarm. A rise of two points on a capability suite might be noise. The same guidance suggests that twenty to fifty tasks drawn from real failures is a good start, because early changes tend to have large effects that a small set can detect.

### Online evaluation

Offline evals run on a fixed set before shipping. Online evals measure live traffic after shipping. They come in three forms. Implicit signals are things users do: thumbs down, regenerating an answer, abandoning a session, escalating to a human, editing the generated text heavily. Sampled scoring runs your graders or a model judge on a random slice of production outputs every day. Controlled experiments split traffic between the old and new version and compare business outcomes such as resolution rate.

Online evaluation sees the true input distribution, which no golden set fully captures, but it sees problems only after users do, its signals are noisy and delayed, and implicit feedback is biased toward the users who bother to click. In the kitchen, this is the dishwashing station. It is where you discover the dish you never thought to put on the tasting list. Online scoring is only possible if every output is captured with its inputs, which is the job of tracing, covered in the observability and tracing doc in this folder.

### Public benchmarks

A public benchmark is a shared question set with a shared scoring rule. Some test knowledge, like multiple-choice exams across many subjects. Some test reasoning in hard science questions written by domain experts. Some test agents, like SWE-bench, which gives a model a real GitHub issue and checks whether its patch passes the project's tests. Some are arenas: LMArena, formerly called Chatbot Arena, shows a person two anonymous answers to their own prompt, asks which is better, and fits a rating to millions of these votes using the Bradley-Terry model, a statistical model for ranking from pairwise wins. The Arena team moved from online Elo to Bradley-Terry because models do not change over time the way chess players do, so fitting all the votes at once gives more stable ratings.

Benchmarks are useful for a first shortlist of models and for tracking the field. They are a food inspection or a famous restaurant guide: a common yardstick everyone can read. They are weak evidence about your task, because their questions, their scoring and their notion of "good" are not yours.

### Contamination, saturation and gaming

Three forces erode public benchmarks, and each maps to a kitchen failure.

Contamination is the leaked inspection checklist. Benchmark questions and answers get published on the web, the web becomes training data, and the model has effectively seen the exam. In February 2026 OpenAI announced it would stop reporting SWE-bench Verified. It audited one hundred thirty-eight problems its o three model did not reliably solve and found that about fifty-nine percent had material problems in their tests or descriptions, such as tests that demanded one specific implementation. It also found that every frontier model it tested could reproduce the original human-written fix, or verbatim problem details, for some tasks, which is strong evidence of contamination. It recommended reporting the public split of SWE-bench Pro instead until cleaner evals exist. The coding agents doc in the agents folder goes further into benchmark issues for coding.

Saturation is the hygiene check every restaurant passes. Once top models all score near the ceiling, the benchmark stops separating them. A 2026 study by the Evaluating Evaluations Coalition looked at sixty text benchmarks and found nearly half showed high saturation. The strongest predictors were age and test set size: older benchmarks and smaller test sets saturate more. Interestingly, the study found no meaningful difference between benchmarks with public and private test sets, which suggests hiding the test set alone does not protect a benchmark. Expert-curated benchmarks held up better at comparable ages.

Gaming is the kitchen that cooks for the inspector instead of the diner. A 2025 paper called The Leaderboard Illusion reported that some providers privately tested many model variants on the Arena before release and published only the best, with Meta testing twenty-seven private variants before Llama four. It also estimated that Google and OpenAI each received roughly a fifth of all Arena data, while eighty-three open-weight models together received under a third. The general lesson is Goodhart's law: once a measure becomes a target, it stops being a good measure.

The practical defence is to keep a private, regularly refreshed eval built from your own traffic, which nobody trains on because nobody outside your company has it.

### The statistics of a trustworthy number

At this depth, evaluation is a measurement problem. Anthropic's five recommendations are a good checklist. Report the standard error of the mean next to every score, and the ninety-five percent interval as the mean plus or minus about two standard errors. Cluster the standard errors when cases share a source. Reduce within-case variance by sampling each case several times and averaging, or, for multiple choice without reasoning, by scoring the probability the model gives to the correct answer. Compare systems with paired differences on the same cases. And use power analysis before you start, to know how many cases you need to detect the size of change you care about.

A rough feel for the numbers helps. With one hundred independent cases and a true pass rate around eighty percent, the standard error is about four points, so the ninety-five percent interval spans about sixteen points. A three point improvement is invisible at that size unless the paired comparison is much tighter than the separate averages. This is why a team arguing about a two point gain on fifty cases is usually arguing about noise. In the kitchen, this is the chef who knows that three plates cannot separate a good recipe from a slightly better one.

### Eval-driven development

The deepest use of evals is as the steering wheel for development, the same way test-driven development uses tests. You write the eval for a behaviour before you build it, watch it fail, then change prompts, retrieval, tools or models until it passes, while the regression suite guards everything else. Every production incident adds a case. Every model upgrade from a provider is gated on the suite rather than on the release notes.

What it costs is discipline and infrastructure: a dataset store, a runner that executes cases in parallel against a pinned configuration, stored outputs for every run so you can read them, and a report that shows per-slice deltas with error bars. The payoff is that a model swap, which is a frightening change without evals, becomes a routine afternoon.

## What to do with this, and when to ignore it

The default is simple. Start with error analysis on real traces, not with a metric library. Build a golden set of a few dozen to a few hundred cases from production, labelled by someone who knows the domain. Use exact graders wherever the task allows, and binary judge checks for specific failure modes where it does not. Run several trials per case. Report per-slice results with error bars and paired deltas. Gate every prompt, model and retrieval change on it in continuous integration. Sample live traffic daily with the same graders.

Treat public benchmarks as a filter, not a decision. Use them to pick two or three candidate models, then run your own eval to choose between them. When a vendor announces a large benchmark gain, ask whether the benchmark is old, small, or public enough to be contaminated, and assume part of the gain will not show up on your task.

The trade-off to watch is cost. Each eval run spends tokens and, for judged evals, spends judge tokens too. A suite of five hundred cases with five trials each and a judge call per output is thousands of model calls per run. Keep a fast regression subset for every commit and the full suite for releases.

The qualifier: if your feature is a thin wrapper where a person reviews every output before it matters, such as a draft that a human always edits, a heavy eval programme is wasted effort, and spot checks plus user feedback are enough. If the task has no agreed notion of correct, like open creative writing, invest in human preference comparisons rather than pretending a rubric is objective. And do not chase decimal points on a suite of fifty cases. Below a few hundred cases, look for big moves and read the outputs.

## Scenarios where this pays off

The first symptom is that a provider releases a new version of the model you use, and your dashboards look normal, but support tickets about "weird answers" double within a week. Underneath, the new version follows formatting instructions differently, and your downstream parser silently falls back to a default when it cannot parse. The fix is a regression suite with a schema assertion and per-field accuracy that runs against any new model version before the pinned version is changed, so the parsing failures appear as a red number before rollout.

The second symptom is that switching from a large model to a smaller, cheaper one passes your eval at ninety-four percent against ninety-five, and the team celebrates, but escalations rise. Underneath, the aggregate hides a slice: the small model is much worse on multi-step workflow debugging requests, which are only eight percent of the set. The fix is to report every slice separately with its own error bar, and to weight slices by business cost rather than by count.

The third symptom is that a prompt change shows a four point gain on a fifty-case set, and next week the gain has vanished. Underneath, the standard error on fifty cases near eighty percent is over five points, so the gain was noise. The fix is a paired comparison with several trials per case, a power calculation before the experiment, and a rule that changes under twice the paired standard error are treated as no change.

The fourth symptom is that the RAG assistant scores well on your golden set but users complain it cannot answer questions about features released last month. Underneath, the golden set was built a year ago and contains no questions about new features, so it is measuring a frozen product. The fix is a pipeline that samples recent production questions into a review queue every week, so labelled new cases flow into the set continuously.

The fifth symptom is that a candidate model tops a public coding leaderboard, but on your internal repository tasks it is no better than what you have. Underneath, the leaderboard benchmark is old, public and likely contaminated, and its tasks come from popular open-source projects that look nothing like your private codebase. The fix is a private task set built from your own merged pull requests, graded by your own test suites.

## Questions to answer out loud

Why is a single run per case not enough to evaluate a language model change?

Pause and answer.

Because sampling makes each output a draw from a distribution, so one run measures luck as much as quality. Several trials per case, averaged, reduce the within-case variance, and the remaining spread tells you how consistent the system is, which matters on its own for production.

What does a paired comparison remove that comparing two averages does not?

Pause and answer.

It removes the variance caused by some cases being harder than others. Both systems answer the same cases, so you look at the per-case difference, and the difficulty of each case cancels out. When the two systems' per-case scores are correlated, the standard error of the difference is much smaller than the combined errors of two separate averages.

Why can a benchmark with a hidden test set still become unreliable?

Pause and answer.

Because saturation comes from repeated exposure and from small test sets, not only from leaked answers. Once top models cluster near the ceiling, the benchmark cannot separate them, and teams that tune against it repeatedly overfit to its style. The 2026 saturation study found no meaningful difference between public and private test sets, with age and test set size the strongest predictors.

What is the difference between a capability suite and a regression suite, and how do you read a drop on each?

Pause and answer.

A capability suite measures what the system is learning to do and should start with a low pass rate, so small moves are expected and often noise. A regression suite holds behaviours the system already has and should sit near one hundred percent, so even a small drop is a real alarm that something previously working broke.

Why should error analysis come before choosing metrics?

Pause and answer.

Because generic metrics measure properties that may not be your failures. Reading real traces, noting the first failure in each and grouping the notes into a taxonomy tells you which failure modes actually occur and how often, so each grader you build targets a real, ranked problem instead of a number that only looks like quality.

## The practice problem

Build a tiny eval harness and prove it catches a regression you plant on purpose. Budget under an hour.

Pick a narrow task you can label quickly: classify thirty short support messages into four categories such as billing, bug report, feature request and account access. Write the thirty messages yourself or take anonymised ones from real work, and label each one. Write a prompt that does the classification with any model you have access to, at its default settings.

Write a script that runs every case five times, scores each output by exact match to the label, and reports the mean pass rate, the standard error of the mean across cases, and per-category accuracy.

Now make a second prompt that you deliberately break in one specific way: add a sentence that says messages mentioning "login" are usually about bugs. Your script must then run both prompts on the same cases and report the paired difference in pass rate with a ninety-five percent interval, computed from per-case differences.

Before running anything, write down three predictions: the baseline pass rate, the size of the drop from the broken prompt, and which category will lose the most accuracy.

Pass means all of the following are true. Your predictions were written down before the first run. The harness produces both reports from one command. The paired interval for the broken prompt lies entirely below zero, meaning the harness detected the planted regression. And the per-category report shows the largest drop in account access. Fail means any of these is missing. If the interval crosses zero, your set is too small or too easy to catch a real regression, and the fix is more cases in that category, not a different statistic.

## The thirty-second version

An eval is a fixed set of real cases, a grader written in advance, and a number you compare across changes. The best cases come from production traffic and reported failures, found through error analysis that reads traces and groups failures into types. Because outputs vary, you run several trials per case and report the score with a standard error, clustered when cases share a source. You compare two versions with paired per-case differences, which cancel out case difficulty and shrink the error bar. Public benchmarks are a shortlist tool that decays through contamination, saturation and gaming, so the decision is made on a private eval nobody can train on. Eval-driven development gates every prompt, model and retrieval change on a regression suite and turns every incident into a new case.

## Sources, for reading, not listening

- Anthropic, A statistical approach to model evaluations: https://www.anthropic.com/engineering/statistical-approach-to-model-evals
- Anthropic, Demystifying evals for AI agents, January 2026: https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents
- OpenAI, Why we no longer evaluate SWE-bench Verified, February 2026: https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/
- Akhtar, Reuel, Soni et al., When AI Benchmarks Plateau: A Systematic Study of Benchmark Saturation: https://arxiv.org/html/2602.16763
- Singh et al., The Leaderboard Illusion: https://arxiv.org/abs/2504.20879
- LMSYS, Chatbot Arena move to the Bradley-Terry model: https://lmsys.org/blog/2023-12-07-leaderboard
- Hamel Husain, error analysis in the AI Evals FAQ: https://hamel.dev/blog/posts/evals-faq/why-is-error-analysis-so-important-in-llm-evals-and-how-is-it-performed.html
- Hamel Husain, AI Evals FAQ: https://hamel.dev/blog/posts/evals-faq/
