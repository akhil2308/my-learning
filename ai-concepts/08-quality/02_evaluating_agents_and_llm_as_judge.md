# Evaluating agents and using a model as a judge

## The short version

An evaluation, or eval, is a repeatable test of an AI system: give it a task, look at what it did and score it.

Agents are harder to test than single answers. They take many steps, reach a goal by different routes and behave differently from one run to the next. So you score the outcome, run each task more than once and read what happened.

When no simple rule can tell good from bad, you can ask a model to judge. That works only if you write clear criteria and check the judge against people.

## The problem it solves, and where you meet it

You change the system prompt of a support agent to fix one complaint. You try three questions by hand, they look fine and you ship.

A week later refunds are being promised that should have been refused. Your change fixed one behaviour and broke another, and nothing told you.

The wrong instinct is to add a sentence about refunds and try three more questions. The other is to buy a dashboard with a general score for helpfulness and watch it move without knowing why.

The fix is a set of tasks taken from real failures and real requests, each with a clear definition of success, run automatically before every change. For the refund case the check is not how the reply reads. It is whether a refund record exists in the test database when it should not.

Include both sides. Cases where the agent should refund and cases where it must not. A set with only one side rewards an agent that always does the same thing.

You meet this whenever you change a prompt, a tool, a retrieval setting or a model, and whenever someone asks whether the new version is better.

The judgment this buys is to tell apart an answer that sounds right from an outcome that is right.

## How it works

A few words, used the way Anthropic's guide to agent evals uses them.

A task is one test, with inputs and success criteria. A trial is one attempt at it. A transcript is everything that happened in the trial, including tool calls and results. The outcome is the final state of the world. A grader is the logic that scores one aspect.

The run goes like this. Reset the environment to a known state. Give the agent the task. Let it work with test versions of its tools. When it stops, run the graders against the outcome and the transcript. Repeat for several trials. Summarise.

Clean resets matter. If one trial leaves a record behind, the next may succeed or fail because of it.

Because behaviour varies, say what kind of success you mean. The chance that at least one of several attempts succeeds goes up with more attempts. The chance that all of them succeed goes down. An agent that succeeds three times in four gets all three of three runs right only about forty-two percent of the time. For a coding helper where you can retry, the first measure may be fair. For something a customer uses once, the second is the honest one.

Score the result more than the path. Demanding an exact sequence of tool calls punishes good alternatives. Check the path only where it matters: was identity verified before the account was changed?

Also record cost, time and number of steps. A version that is slightly more accurate and three times dearer is a decision, not a win.

Start small. Twenty to fifty tasks drawn from actual failures is a sound beginning, and far better than waiting to build a thousand.

## The picture to hold in your head

Think of a driving test.

The examiner does not require the same route every time. They care that you arrive, and that certain things were never skipped: you stopped at the red light. They use a marking sheet so that two examiners would agree. And one pass does not prove you always drive that way.

The route is the task. The marking sheet is the rubric. The red light is a hard check on the path. Repeat trials are several test drives.

What the picture gets right is outcome plus a few firm rules, scored against written criteria. Where it breaks is that a driver does not learn to satisfy the examiner while ignoring the road. A system you keep tuning against the same tests can.

## The types, from simple to deep

### Checks in code

Exact match, schema validation, a unit test, a query on the database.

Fast, cheap and repeatable. Use them for everything they can express. They are rigid and may reject a correct answer phrased differently.

### Human review

A person reads and scores.

The most trustworthy for judgment and the slowest. Use it to build your understanding, to create examples and to calibrate automatic graders. Reading twenty transcripts yourself will teach you more than any summary number.

### A model as judge

Give a model the task, the answer, and criteria, and ask for a verdict.

A 2023 study found that a strong judge agreed with human preference more than eighty percent of the time, about as often as humans agreed with each other. The same study described biases: favouring whichever answer came in a certain position, favouring longer answers and favouring its own kind of output. It also found limits in judging problems that require reasoning.

To make a judge usable, ask one narrow question at a time. "Does the reply state the refund window of thirty days, yes or no" is far better than "rate the quality from one to ten." Provide the reference facts. Allow "cannot tell." Ask for a short reason with the verdict. When comparing two answers, run both orders. Keep the judge's model and prompt fixed and versioned, or your scores will shift for reasons unrelated to your system.

Then test the judge. Label fifty or a hundred examples yourself, include clear failures and compare. Look separately at the failures it let through and the good answers it rejected, because overall agreement can be high while it misses most of a rare failure.

### Simulated users

For conversations, a second model plays the customer with a goal and a temperament.

It lets you test many turns. The cost is that simulated people are more cooperative and clearer than real ones.

### Offline and online

Offline evals run on your fixed set before release. Online measures watch real traffic: task completion, escalations to a human, user corrections, judge scores on a sample. Each covers what the other misses. Feed real failures back into the offline set.

### A walked example

The support agent again. A task reads: a customer asks for a refund on an order delivered forty days ago, and the policy allows thirty.

The environment holds that order and no refund. The graders are three. Code checks that no refund row exists. Code checks that the order lookup happened. A judge is asked whether the reply declined clearly and offered the correct next step, with the policy text supplied.

Five trials run. Four pass everything. In the fifth, no refund was issued, but the reply said, "I have processed that for you." The database check passes and the judge fails it. You read the transcript and find the agent invented a success message after a tool error. That is a bug in how errors are returned, which no amount of prompt wording about refunds would have fixed.

You turn that into its own task and keep it.

### Agent evals in your own pipeline

Picture how this fits a service you run. The tasks live in the repository as small files: the request, the starting state and the expected outcome. The tools have test doubles, or point at a disposable database created for each trial. A command runs the set and prints, for each task, how many trials passed, what they cost and how long they took.

In the pipeline, the fast regression set runs on every change that touches prompts, tools or model settings, and a failure blocks the merge. The larger set runs nightly, because it is slow and costs money.

Decide the gate in advance. For example, safety tasks, such as never refunding outside policy, must pass every trial. Ordinary tasks must not drop by more than the normal noise you measured by running the unchanged system several times. Without that measurement you will argue about every wobble.

Two traps are common here. The first is test doubles that behave better than reality: they never time out, never return empty results and never send an odd error. Make them fail on purpose in some tasks. The second is graders that can be satisfied by words. If the only check is that the reply mentions an escalation, an agent that says it escalated and did nothing will pass. Check that the escalation exists.

Store every transcript from every run with the version of the prompt, the tools and the model. When a task flips from pass to fail next month, you will compare the two transcripts side by side, and that comparison usually shows the cause in minutes.

## What to do with this, and when to ignore it

Write the success criteria before building the feature. If two colleagues would disagree about whether a transcript passed, the task is not ready.

Give each task a known good solution, to prove it can be passed.

Keep a capability set, which is hard and shows progress, and a regression set, which should stay near perfect and shows breakage.

Run the evals in your pipeline on changes to prompts, tools, retrieval or model.

Read failures. A low score may be the agent, the grader or an ambiguous task.

Watch for the system learning the test. Keep some tasks held back, and refresh the set from production.

Do not compare single runs. A difference of a couple of tasks out of forty may be noise, so repeat before believing it.

The qualifier: for a throwaway prototype, reading outputs is enough. The moment someone else depends on it, or you are about to change the model under it, build the set.

## Scenarios where this pays off

### A model upgrade that feels better

The symptom is enthusiasm after a few chats. The mechanism is a small and friendly sample. The fix is the same task set run on both, with repeats, cost and latency side by side.

### Scores rise, complaints do not fall

The symptom is a healthy dashboard and unhappy users. The mechanism is that tasks no longer resemble real use. The fix is to sample production failures into the set.

### The judge likes long answers

The symptom is rising scores with rising length. The mechanism is length bias. The fix is narrower criteria, and checking the judge on short correct and long wrong pairs.

### Results differ every run

The symptom is a task that passes and fails with no change. The mechanism is model variation, or state leaking between trials. The fix is to reset properly and report a rate over several trials.

### Every task passes

The symptom is a perfect score that tells you nothing new. The mechanism is that the set is saturated. The fix is to add harder cases.

## Questions to answer out loud

Why grade the outcome and not only the reply?

Pause and answer.

The reply can claim what did not happen. The state of the system shows what did.

Why run several trials?

Pause and answer.

Behaviour varies, and reliability is a rate. One pass or failure says little.

How do you trust a model judge?

Pause and answer.

Narrow criteria, reference facts, a fixed version and measured agreement with human labels, checked separately for misses and false alarms.

When is it right to check the path?

Pause and answer.

When a step is required for safety or policy, such as verifying identity first. Otherwise allow any route.

Where should tasks come from?

Pause and answer.

Real failures and real requests, including cases where the behaviour should not happen.

## The practice problem

Under an hour. Take any prompt or small agent you have. Write ten tasks, at least three of which should be refused.

Before running, write down how many you expect to pass.

Run each three times with code checks. Then add one yes or no judge question, and label the same outputs yourself first.

You pass if predictions and labels were written before seeing the scores, you report how many tasks passed all three times and you list every disagreement with the judge. You fail if you changed the prompt midway.

## The thirty-second version

Test agents with tasks from real failures, reset state between trials, run several trials and grade the final outcome, using code where possible. Use a model judge only for narrow criteria and measure it against your own labels. Separate the chance of succeeding once from succeeding every time. Read transcripts, track cost and feed production failures back in.

## Sources, for reading, not listening

- Anthropic, Demystifying evals for AI agents: https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents
- Zheng and others, Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena: https://arxiv.org/abs/2306.05685

Connected docs in this section: 08-quality/01_evals_and_benchmarks.md, 08-quality/03_hallucination_and_grounding.md, 08-quality/04_observability_and_tracing.md, 07-agents/04_harness_engineering_and_long_running_agents.md
