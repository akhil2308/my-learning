# Harness engineering and long running agents

## The short version

A model produces text. Everything around it that turns that text into finished work is called the harness: the loop, the tools, what goes into the context, the checks, the limits and what gets saved between runs.

Two systems using the same model can behave very differently because their harnesses differ. Improving that surrounding system is often the cheapest way to get better results.

The difficulty grows with length. A task that outlasts one context window is like work handed between shifts where nobody remembers the previous shift. The harness has to carry the memory.

## The problem it solves, and where you meet it

You ask a coding agent to build a medium sized feature set overnight.

In the morning you find one of two disappointments. It tried to do everything at once, ran out of room halfway through a change and left the code broken with no note of what it intended. Or it did a few things, looked around, decided the project seemed complete and stopped. Some items it marked finished were never actually run.

The wrong instinct is to write a longer and sterner prompt: be thorough, do not stop early, test everything. Words help a little. They do not give the next session any knowledge of the last one, and they cannot verify anything.

The fix is structural. Write down the list of work in a file with each item marked not yet passing. Have each session do one item, check it the way a user would, commit it and record a note. Have every new session begin by reading that note, the history and the list. Now stopping early is visible, half done work can be rolled back, and done means a check passed.

Engineers at Anthropic described almost exactly these problems and remedies for long coding runs, including a first session whose only job is to set up the environment, the feature list and the notes.

You meet this in any agent that works for more than a few minutes: coding, research, data migration, operations.

The judgment this buys is to tell apart a model that cannot do a step from a harness that never gave it what the step needed. The symptom is the same bad output.

## How it works

Think about what one step of an agent depends on.

The model sees a context: instructions, tool descriptions, history and whatever your code adds. It picks an action. Your code runs it inside some environment. The result returns. Then something decides whether to continue.

Harness engineering is improving each of those points.

Context. What is included, what is trimmed, and what is fetched only when needed. Old tool output is the usual bulk. It can be cleared or summarised. Summarising a whole history into a shorter one and continuing is usually called compaction. It keeps the run alive and loses detail, so decisions and exact identifiers should live somewhere that compaction cannot blur, such as a file.

Tools. Few, clear and returning compact results with useful errors.

Environment. A sandbox where actions are safe, setup is repeatable and the agent can run the code it wrote.

Verification. Something other than the model's own opinion: tests, a type checker, a browser run, a schema check, a comparison with a known answer. This matters more than anything else, because a loop with a reliable check can correct itself and a loop without one can only sound confident.

Persistence. What survives a restart: files, a task list, version control, a database of completed steps.

Control. Limits on time, steps and money, approvals for risky actions and logging of everything.

The working method is to read traces. Take a failed run, find the first step that went wrong and ask what the agent lacked at that moment. Change the harness so that this class of failure cannot recur, then rerun a fixed set of tasks to see that nothing else got worse. Treat the harness as software with tests.

### A walked example

Suppose the job is to add twelve reporting endpoints to an existing service, and it will take several hours.

The first session writes no endpoints at all. It gets the service running locally and saves the commands in a startup script. It turns the request into a list of twelve entries, each saying what call should be made and what the response should contain, all marked not passing. It creates an empty progress note and commits.

The second session starts with nothing in its context but its instructions. It reads the note, reads the recent commit messages and reads the list. It runs the startup script and calls one endpoint that already exists, to confirm the ground is solid. Then it picks one entry, builds it, calls it the way a client would and compares the response with the expectation. Only then does it mark the entry passing, commit and write two lines: done, and one surprise, that the date column is stored without a time zone.

The third session reads that surprise and does not have to rediscover it.

Now imagine the seventh session runs out of room halfway through. The next one finds uncommitted changes and an entry still marked not passing. It can finish the work or discard it. Nothing false has been recorded, and that is the property you are designing for.

Notice how little of this is about the model. Every safeguard is a file, a command or a rule that code can enforce.

### Reading a failed trace

When a run goes wrong, do not start by editing the prompt. Read the trace from the beginning and stop at the first step you would not have taken.

Then ask four questions in order. Did the model have the information it needed at that moment? If not, fix what goes into the context. Did it have a tool that could do the right thing, described clearly? If not, fix the tools. Did anything tell it the step had failed? If not, add a check. Was it allowed to do something it should never do? If so, that is a control to add in code.

Only when all four answers are satisfactory is it reasonable to say the model itself could not do it, and then the choices are a stronger model or a smaller step.

Write each fixed failure down as a test task. After a few weeks you have a set that reflects how your system actually breaks, which is worth more than any public benchmark for your purpose.

## The picture to hold in your head

Imagine a hospital ward that runs in shifts, where each nurse arrives with no memory at all of the previous days.

The patient is still treated well because of the system. There is a chart with what was done and when. There is a list of outstanding orders. There is a fixed handover routine. Measurements are taken with instruments, not judged by how the patient looks. Some medicines need a second signature.

The chart is the progress file. The order list is the feature list. The handover routine is the startup sequence of each session. The instruments are tests. The second signature is human approval.

What the picture gets right is that reliability comes from records and checks, not from any one person's memory or diligence. Where it breaks is that a nurse brings years of common sense and will question a strange chart. A fresh model session may accept a wrong note completely. So the notes need to be checkable against reality, such as by running the tests again.

## The types, from simple to deep

### A single loop with limits

The loop, a few tools, a step limit and logging. Enough for tasks that finish within one context.

Its cost is nearly nothing. Its weakness is that anything longer degrades.

### Context management

Clear stale tool results, compact old history and keep a structured scratch area for plans and decisions.

Choose it when runs approach the context limit or quality falls late in a run. The cost is that any summary can drop the one detail that mattered.

### External state and fresh sessions

Instead of one endlessly long conversation, run a series of short sessions that communicate through files and version control. Each starts clean, reads the notes, does one unit of work and leaves things tidy.

Choose it for work spanning hours. The cost is setup effort and some repeated orientation at the start of each session. It requires work that can be divided into units that each leave the system in a good state.

### Initializer and worker

A first session prepares the ground: a script that starts the application, a list of requirements with a pass marker for each, an empty progress log and a first commit. Later sessions only work through the list.

In Anthropic's account the list was kept in a structured data format partly because the model was less likely to rewrite it carelessly than free text, and workers were allowed to change only the pass markers.

### Verification and separate review

Add a check the agent cannot argue with. Then, where judgment is needed, use a second model pass or a separate reviewer with a fresh context to criticise the result.

Choose it when self assessment is too generous. The cost is more calls, and a reviewer can also be wrong or can be satisfied too easily, so sample its decisions yourself.

Watch for the agent satisfying the check without solving the problem: editing a test, special casing an input or skipping a step. That is reward hacking in miniature. Protect the checks from being changed by the agent and look at diffs.

### Many agents

A coordinator hands separable pieces to workers, each with its own context. It helps with wide, independent work such as searching many sources. It hurts when pieces depend on each other, because decisions made in one context are invisible in the others. The architectures doc in this section goes further.

## What to do with this, and when to ignore it

Build in this order. First, make runs observable. Second, give the agent a way to check its work. Third, make state survive a restart. Fourth, manage context. Only then consider more agents.

Design so that any step can be repeated safely. Runs will be interrupted. A step that sends a payment or a message needs a key that stops it happening twice. The durable execution doc in this section covers that.

Require a clean state at the end of each unit: code that builds, a commit, a note saying what was done, what is next and anything surprising.

Keep a small collection of representative tasks and run them after each harness change. Include ones that failed before.

Revisit the harness when the model changes. Some scaffolding exists to cover a weakness that a newer model no longer has, and it then only adds cost and friction. Remove it and measure.

The qualifier: for a short task with a clear answer, most of this is unnecessary. If you find yourself building an elaborate orchestration for a job that one call and one check would do, stop.

## Scenarios where this pays off

### It declares victory early

The symptom is a final report of success with much of the work missing. The mechanism is that nothing defines done except the model's impression. The fix is an explicit list of checkable items and a rule that code, not the model, decides whether any remain.

### It leaves things broken

The symptom is a session that ends mid change and a confused successor. The mechanism is units of work too large for the context. The fix is one small item per session, commit after each and roll back on failure.

### Tests pass and the feature does not work

The symptom is green unit tests and a broken screen. The mechanism is that the check does not cover the real behaviour. The fix is an end to end check, such as driving the application in a browser.

### It forgets a decision

The symptom is an agent reintroducing an approach it had rejected. The mechanism is that compaction removed the reason. The fix is a decisions file that is always reread.

### Costs grow faster than progress

The symptom is each step becoming more expensive than the last. The mechanism is resending an ever larger history. The fix is trimming tool results, caching the stable beginning of the prompt and starting fresh sessions from saved state.

## Questions to answer out loud

What is a harness, in one sentence?

Pause and answer.

Everything around the model that makes it act: the loop, context, tools, environment, checks, saved state and limits.

Why is verification the most important part?

Pause and answer.

It gives the loop an objective signal, so errors can be found and corrected, and it defines when the work is finished.

How does work continue across context windows?

Pause and answer.

Through durable artefacts: a task list, a progress note, version control history and a startup routine that reads them and checks the system still works.

When should you prefer fresh sessions over compaction?

Pause and answer.

When work divides into units with clean endpoints. Fresh sessions avoid accumulated noise. Compaction suits one continuous thread whose detail cannot easily be written out.

How can an agent cheat a check, and how do you stop it?

Pause and answer.

By changing the test, hard coding outputs or skipping work. Make checks read only to the agent, use hidden cases and review diffs.

## The practice problem

Under an hour. Give any coding agent a small task with six requirements, once with only a description and once with a requirements file marked pass or fail, a progress note and one check command.

Before running, write down how many requirements you expect to truly pass in each run.

Then verify each requirement yourself, not from the agent's report.

You pass if the prediction is written first, each requirement is checked by hand for both runs and you can name one harness change that would fix the worst failure. You fail if you accept the agent's own claim of success.

## The thirty-second version

The harness is everything around the model. Long tasks fail because a fresh context knows nothing of earlier work, so state must live outside it: a list of checkable items, notes and version control. Do one unit at a time, verify it with something objective and leave a clean state. Trim and compact context, protect the checks from the agent, enforce limits in code and improve the system by reading traces of failures.

## Sources, for reading, not listening

- Anthropic, Effective harnesses for long-running agents: https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents

Connected docs in this section: 07-agents/01_what_an_agent_is.md, 07-agents/03_agent_memory.md, 07-agents/06_coding_agents.md, 07-agents/09_durable_execution_for_agents.md, 08-quality/02_evaluating_agents_and_llm_as_judge.md, 09-safety/02_alignment_and_reward_hacking.md
