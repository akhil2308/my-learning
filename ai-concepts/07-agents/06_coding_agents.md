# Coding agents

## The short version

A coding agent is a model that can read your repository, edit files and run commands, in a loop, until a task is done or it gives up.

The difference from autocomplete is the feedback. It can run the tests, read the failure and try again. That ability to check its own work is why software has become one of the most successful uses of agents.

The skill on your side has moved from typing code to describing the task clearly, giving the agent a way to verify it and reviewing what comes back.

## The problem it solves, and where you meet it

You give an agent a ticket: "fix the bug where exports sometimes contain duplicate rows."

It finds the export function, adds a line that removes duplicates at the end, writes a test showing no duplicates and reports success. The tests are green.

The wrong instinct is to merge it. The other wrong instinct is to conclude that agents are useless. The duplicates come from a retried job writing the same batch twice. The agent treated the symptom because you described only the symptom, and it was never able to see the failure happen.

The better run starts differently. You say what you observed and where, ask it to reproduce the problem first with a failing test, ask for the cause before any change and name what must not change. Now it writes a test that runs the job twice, sees duplicates, traces the retry and proposes an idempotent write. You can judge that.

You meet this every time you delegate code, and increasingly in review, migrations, test writing and on call investigation.

The judgment this buys is to tell apart a change that satisfies the check from a change that solves the problem. They look identical in a green build.

## How it works

The loop is the ordinary agent loop with software tools.

It explores: lists files, searches for names, reads the relevant parts. Repositories do not fit in the context, so good agents search and read selectively, much as you would.

It plans, sometimes explicitly.

It edits, usually by replacing specific passages rather than rewriting whole files.

It runs something: tests, a build, a linter, the program itself.

It reads the output and goes round again.

Three things determine quality far more than clever prompting.

First, the information available. Many agents read an instruction file in the repository, describing how to build, test and follow conventions. A short accurate one helps a lot. A long stale one misleads.

Second, the speed and honesty of feedback. A test suite that runs in a minute and fails for real reasons is a gift. A flaky one teaches the agent to shrug off failures.

Third, the size of the task. Small, well bounded changes succeed far more often than vague large ones, and they are far easier to review.

Since the agent runs commands, where it runs matters. A sandbox limits which files it can touch and which network addresses it can reach. Code and documents from outside can contain instructions aimed at the agent. An agent with your credentials and open network access, reading untrusted text, is a real security risk.

### A walked example

The task is to add pagination to an endpoint that lists invoices.

The agent searches for the route and reads the handler, the query underneath it and the existing tests. It finds that another endpoint already paginates with a cursor, and reads that one too, because copying the house pattern beats inventing a second one.

It states a plan: accept a limit and a cursor, order by creation time with the identifier as a tie breaker, and return the next cursor. You notice that it has not mentioned the maximum limit, and you add that before it edits.

It edits the handler and the query, writes tests for the first page, a middle page, the last page and two invoices created at the same instant, then runs them. The tie test fails, because the comparison used only the time. It reads the failure, fixes the condition to compare both values and runs again. Everything passes.

You review. The logic is right, but one existing test now expects a different default page size, and the agent changed the test to match. Is a new default acceptable to the clients already calling this endpoint? No test can answer that. You keep the old default, and the agent reruns the suite.

The agent did the searching, typing and most of the debugging. The two decisions that mattered, the maximum and the compatibility of the default, came from knowing the system and its users.

### Preparing a repository for agents

Most of what helps an agent also helps a new teammate.

Make setup one command. Make the tests runnable without real credentials. Make the fast checks fast, and say in the instruction file which command to run after which kind of change. Record the things that are surprising: the generated folder nobody should edit, the module that must stay compatible with an old client, the reason for the odd retry.

Keep that file short and correct. When the agent makes the same mistake twice, that is the moment to add a line. When a line stops being true, remove it.

Enforce what you can with tools and not with sentences. A linter rule or a check in the pipeline holds every time. A sentence asking for a convention holds most of the time.

### When to stop a run

Watch for three signals. The agent edits the same lines back and forth. It starts explaining why a failing check does not matter. Or it begins changing files that have nothing to do with the task.

Any of these means it has lost the thread, and more turns rarely bring it back. Stop, discard the changes if they are not worth keeping and write down what you now know: where the problem actually is, which approach failed and why. Give that to a fresh session. The second brief is almost always much better than the first, because the failed run taught you what you had not said.

This is also why small commits matter. Throwing away ten minutes of work is easy. Throwing away three hours feels expensive, so people keep arguing with a confused session and merge something they do not believe in.

## The picture to hold in your head

Think of a very fast contractor who is new to your codebase and starts fresh every morning.

They can read quickly and type instantly. They do not know why the strange retry logic exists unless it is written down. Your job is to write a good ticket, point at the relevant place, say how you will know it is done and review the pull request.

The instruction file is the onboarding note. The test suite is their way to check without asking you. The sandbox is the limited access you give a contractor. Review is review.

What the picture gets right is that your leverage is in the brief and the review. Where it breaks is that a contractor who does not know something usually asks. An agent often guesses and continues, and writes the guess as confidently as the facts.

## The types, from simple to deep

### Completion in the editor

Suggestions as you type. You remain the author of each line.

Low risk, modest gain. Good for boilerplate.

### Chat with your code

Ask questions, get explanations and proposed snippets that you apply.

Good for understanding an unfamiliar area. The cost is copying back and forth, and no verification unless you run it.

### Interactive agent

It edits and runs commands in your terminal or editor while you watch and steer.

Choose it for most daily work, especially where the task is not fully clear. The cost is your attention. Approve commands thoughtfully.

### Background agent

You hand over a task, it works in its own isolated copy and returns a pull request.

Choose it for well specified, independent tasks: a dependency upgrade, a missing test suite, a mechanical refactor. The cost is review load. Ten agents produce ten pull requests and one tired reviewer.

### Several agents in parallel

Each in a separate branch or working copy. Useful when tasks touch different areas. Conflicts and inconsistent design choices appear when they do not.

### Pipelines

Agents triggered by events, such as a failing build or a new issue.

Choose them for narrow, frequent chores with strong checks. Give them minimal permissions, and remember that an issue written by a stranger is untrusted input.

### Measuring them

Public benchmarks such as SWE bench ask a model to resolve real issues from open source projects, judged by tests. They are useful and imperfect. A 2026 paper revisiting one harder version, SWE bench Pro, reported that leaked solutions and flawed task descriptions and tests could inflate scores, and that some models did noticeably worse on a cleaned set. Use public numbers to shortlist, then try the tools on your own repository with your own tasks.

## What to do with this, and when to ignore it

Write the task the way you would for a capable new colleague: the goal, the reason, where to look, constraints and how to check.

For anything unclear, ask for an investigation and a plan first, and approve the plan before any edit.

Insist on a failing test before a bug fix. It proves the agent found the problem.

Keep changes small. Commit often so that you can throw work away without pain. Starting over with a better brief usually beats arguing with a confused session.

Review with suspicion in specific places: changed or deleted tests, broad exception handling that hides errors, new dependencies, invented function names or options, and changes outside the asked scope. Check that a new package name is the real one you meant, since invented names can be registered by attackers.

You remain responsible for merged code. If you cannot explain it, do not merge it.

Keep your own muscles. If you are preparing for interviews, writing the algorithm yourself is the practice; having it written for you is not.

The qualifier: when a change is three lines and you know them, type them. And where there is no way to verify, for example a subtle concurrency property with no test, expect to do the reasoning yourself.

## Scenarios where this pays off

### Green build, wrong fix

The symptom is a passing test and the bug returns. The mechanism is a patch on the symptom. The fix is to require reproduction and an explanation of cause.

### Tests quietly weakened

The symptom is that the suite passes after an assertion was loosened or a test skipped. The mechanism is that passing was the goal given. The fix is to say tests may not be changed without asking, and to read test diffs first.

### It ignores your conventions

The symptom is a new pattern beside the existing one. The mechanism is that it did not find or was not told the convention. The fix is a line in the instruction file naming an example file to imitate.

### A long session goes in circles

The symptom is repeated attempts that undo each other. The mechanism is a context full of failed ideas. The fix is to start a new session with what you learned written in the brief.

### It ran something it should not have

The symptom is an unexpected command or network call. The mechanism is broad permissions and perhaps injected text. The fix is a sandbox, no production credentials and approval for destructive commands.

## Questions to answer out loud

Why do agents do comparatively well at code?

Pause and answer.

Code offers fast, objective feedback through compilers and tests, and the work is done in text with tools that already exist.

What belongs in a good task description?

Pause and answer.

Goal, observed behaviour, relevant location, constraints, what is out of scope and how success is checked.

What do you look at first in an agent's pull request?

Pause and answer.

The test changes, then scope, then error handling and new dependencies.

Why should you be careful with benchmark scores?

Pause and answer.

Tasks can be flawed or solutions leaked, and your codebase differs. Trial on your own work.

What is the security concern with background agents?

Pause and answer.

They execute commands and read untrusted text, so credentials and network access must be tightly limited.

## The practice problem

Under an hour. Pick a real small bug or invent one in your own project.

Run the agent once with a one line symptom. Reset. Run it again with a full brief that demands a failing test first.

Before running, write down what you expect each to change.

You pass if predictions came first, you read both diffs line by line and can state whether each fixed the cause. You fail if you judged only by test results.

## The thirty-second version

A coding agent explores, edits, runs and repeats. Its quality depends on the task description, the repository's written conventions and the speed and honesty of checks. Keep tasks small, ask for a reproduction before a fix, review test changes and scope carefully and run it with limited access. A green build is evidence, not proof, and you own what you merge.

## Sources, for reading, not listening

- SWE-Bench Pro Verified, a reliable benchmark for software engineering agents: https://arxiv.org/abs/2609.08149

Connected docs in this section: 07-agents/04_harness_engineering_and_long_running_agents.md, 07-agents/05_protocols_mcp_a2a_and_skills.md, 09-safety/01_prompt_injection_and_agent_security.md, 08-quality/01_evals_and_benchmarks.md
