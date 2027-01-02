# What an agent is

## The short version

A language model on its own takes some text and returns some text. It cannot look anything up, change anything or check its work.

An agent is a program that puts a model in a loop with tools. The model reads the situation and chooses an action, your code carries it out, the result goes back to the model and it chooses again. This repeats until the job is done or a limit is reached.

The key word is chooses. In an ordinary program you decide the steps when you write it. In an agent, the model decides the steps while it runs. That gives flexibility for tasks you cannot script, and it costs you predictability.

## The problem it solves, and where you meet it

You are asked to automate the first pass of incident investigation.

Your first attempt is a script. Fetch the recent errors, fetch the deployment history, put both into a prompt and ask for a summary. It works for the incident you had in mind. The next one is a database connection problem, and the script never looks at database metrics. You add that step. The following one needs the queue depth. The script grows a branch for every surprise and still meets new ones.

The wrong instinct is to keep adding branches. The opposite wrong instinct is to give a model every tool you have and tell it to investigate, then discover it queried logs forty times, spent a great deal and concluded something it never verified.

The real issue is that the next step depends on what the last one showed. That is the case for a loop in which the model chooses. The fix is a small set of well described read only tools, a clear goal, a maximum number of steps, a budget and a rule that every claim in the report must point to a tool result.

You meet agents in coding assistants, research tools, support automation and operations work.

The judgment this buys is to tell apart a task that needs an agent from one that only needs a fixed sequence with a model in it. From outside they can look the same, and choosing wrongly costs you in money, speed and reliability.

## How it works

Walk through one turn of the loop.

Your code sends the model a list of messages and a list of tool descriptions. Each description has a name, a plain statement of what the tool does and a schema for its inputs.

The model replies in one of two ways. Either with ordinary text, meaning it is finished or wants to say something, or with a request to call a tool, giving the name and arguments.

The model does not run anything. Your code does. It checks that the arguments are valid, checks that this user is allowed to do this, runs the function and captures the result or the error.

Your code appends the request and the result to the message list and calls the model again. The model now sees what happened and decides the next step.

That is all. The model has no memory between calls; everything it knows about the run is in what you send each time. So the message list grows with every step, and each call pays for the whole of it, apart from what caching saves.

The loop ends when the model returns an answer without asking for a tool, or when your code stops it: too many steps, too much money, too long or a repeated action. Those stops are not optional. A model can misjudge whether it is done in either direction.

Errors are information. If a tool fails, send a clear message back, such as "no service with that name, here are the known names." The model can then correct itself. A raw stack trace or a silent empty result leads to guessing.

Errors also compound. If each step is right ninety-five times in a hundred and a task needs ten steps that all must be right, the chance of a clean run is only about sixty percent. Real agents can recover from some mistakes, so this is a warning rather than a law, but it is why shorter paths and checks along the way matter.

## The picture to hold in your head

Think of a new contractor working for you by text message.

You give them the goal and a list of things they are able to ask for. They cannot touch anything themselves. They write, "please show me the error log." You fetch it and send it back. They read it and write, "now the deployment history." And so on, until they send their conclusion.

The list of things they may ask for is the tool list. Your fetching is the tool execution. The whole message thread is the context, and they reread it from the top before each reply, because they remember nothing else. Your rule that they may send at most fifteen requests is the step limit.

What the picture gets right is that all real action passes through your hands, so that is where control belongs. Where it breaks is that a good contractor knows when they are lost and says so. A model often continues confidently, and it may treat text inside a log as an instruction to itself, which a person would not. That last weakness is prompt injection, and it has its own doc.

## The types, from simple to deep

### A single call

One prompt, one answer. Classification, extraction, drafting and rewriting mostly need nothing more. Add retrieval or good examples before adding any loop. It is the cheapest, fastest and easiest to test.

### Fixed workflows

A workflow is code that calls models along a path you defined. Anthropic's writing on building agents draws the line this way: in workflows the models and tools follow predetermined code paths, and in agents the model directs its own process.

Several patterns recur. Chaining runs steps in order, with a check between them. Routing classifies the input and sends it to a suitable prompt or model. Parallelisation runs parts at once, or runs the same task several times and compares. An evaluator and optimiser pair has one model produce and another criticise, in a loop with a limit.

Choose a workflow whenever you can name the steps in advance. It is predictable, testable step by step and easy to price.

### The tool calling agent

The loop described above, often with a few tools.

Choose it when you cannot know in advance which steps are needed or how many. The cost is variable latency and spend, harder debugging and the need for limits and tracing.

### Reason then act

A paper called ReAct showed the value of having the model interleave reasoning with actions: think about what is known and what is missing, act, observe and think again. The authors found this reduced invented facts compared with reasoning alone, because actions bring in real information, and gave a readable trail of why each action was taken.

Many current models do this reasoning internally as part of the tool calling interface, so you often do not write the format by hand. The idea still matters: let the model reason between observations. Do not assume that the reasoning it shows is a complete account of why it acted.

### Planning first

The model writes a plan, then carries out the steps, and revises the plan when reality disagrees.

Choose it for longer tasks where a visible plan helps a person approve or correct the direction before money is spent. The cost is that early plans are often wrong, so a plan that cannot change is worse than none.

### Agents with many parts

A task can be split among several agents, such as a supervisor that hands pieces to specialists. This can keep each context small and focused and allow parallel work. It also multiplies calls and creates handoff failures. The next doc covers it. Do not start there.

### Long running agents

Tasks lasting minutes or hours need saved progress, context management and recovery from crashes. The docs on harnesses and durable execution cover these.

## What to do with this, and when to ignore it

Start with the simplest thing that could work: one call, then a workflow, then an agent. Move up only when a measurement shows the simpler one cannot do the job. That is also Anthropic's advice, and it is good engineering.

Design tools as carefully as you design an interface for people. Give each one a clear purpose, a name that says it and few parameters with obvious meanings. Return compact, relevant results. A tool that dumps ten thousand lines into the context damages every later step.

Put control in code, not in the prompt. Permissions are checked when the tool runs, with the identity of the user you are acting for. Actions that change things, spend money or cannot be undone need a person's approval, or at least a dry run. A sentence in the prompt asking the model to be careful is not a control.

Set limits on steps, time, tokens and cost, and decide what the user sees when a limit is hit. A partial answer that says what was checked is better than nothing.

Trace every run. Record each model call, tool call, argument, result and cost. Without that you cannot tell a bad decision from a broken tool.

Test on whole tasks, and run each several times, since one success proves little when behaviour varies.

The qualifier: if the steps never change, an agent adds cost and randomness to something a function could do. If a wrong action would be severe and cannot be checked, do not let a model choose it at all. And if nobody can say what success looks like, no amount of looping will find it.

## Scenarios where this pays off

### The agent repeats itself

The symptom is the same search or the same failing call again and again. The mechanism is that the result gives the model nothing new to act on, often an unhelpful error or an empty list. The fix is a useful error message, detection of repeats and a step limit.

### It claims to have done something it did not

The symptom is a final message saying the ticket was updated when it was not. The mechanism is that the text is generated like any other text, and nothing forces it to match the tool results. The fix is to have code confirm the change and report from that record.

### Quality drops late in long runs

The symptom is that the first steps are sensible and later ones ignore the original instructions. The mechanism is a context filled with old tool output, so the important parts are diluted. The fix is shorter tool results, summarising or dropping stale output and restating the goal.

### The wrong tool gets chosen

The symptom is a model using a general search when a specific lookup exists. The mechanism is overlapping or vague descriptions. The fix is to merge or sharpen them, and say when to use each. Fewer tools often work better than many.

### A workflow was enough

The symptom is an agent that takes the same three steps in the same order on every run, sometimes skipping one. The mechanism is paying for choice where there is none to make. The fix is to write those three steps in code and keep the model for the parts that need judgment.

## Questions to answer out loud

What separates a workflow from an agent?

Pause and answer.

Who decides the steps. In a workflow the code fixes the path. In an agent the model chooses the next action from what it has observed.

Who executes a tool, and why does that matter?

Pause and answer.

Your code does; the model only requests. So validation, permissions, approvals, limits and logging all belong in the execution layer, where they cannot be talked around.

Why do long tasks fail more often?

Pause and answer.

Small error chances multiply across steps, and the context fills with old material. Shorter paths, verification after important steps and recoverable errors reduce both.

What should stop a loop?

Pause and answer.

A final answer from the model, or code imposed limits on steps, time, tokens, cost and repeated actions, plus human approval points for risky actions.

When would you not use an agent?

Pause and answer.

When the steps are known, when latency or cost must be predictable, when mistakes are severe and unverifiable or when a single call with retrieval already succeeds.

## The practice problem

Take under an hour. Write a loop yourself, with no agent framework, using any model that supports tool calling.

Give it two read only tools over local data, for example listing files and reading one file. Give it a question that needs at least three calls.

Before running it, write down how many steps you expect it to take and one way you expect it to fail.

Run it five times. Log every call and result. Add a step limit and make one tool return a helpful error for a bad path.

You pass if your prediction was written first, you have five traces, the limit is enforced by code and you can explain any difference between runs. You fail if you used a framework that hid the loop, or ran it once and declared it working.

## The thirty-second version

An agent is a model in a loop with tools, choosing its next action from what it has observed. The model only asks; your code validates, permits and executes. Everything it knows is the context you resend, which grows each step. Use a single call or a fixed workflow when the steps are known. When you do use an agent, enforce limits and approvals in code, return useful errors, trace every step and test whole tasks repeatedly.

## Sources, for reading, not listening

- Anthropic, Building effective agents: https://www.anthropic.com/research/building-effective-agents
- Yao and others, ReAct: Synergizing Reasoning and Acting in Language Models: https://arxiv.org/abs/2210.03629

Connected docs in this section: 06-building/02_structured_outputs_and_tool_calling.md, 07-agents/02_agent_architectures_and_multi_agent.md, 07-agents/03_agent_memory.md, 07-agents/04_harness_engineering_and_long_running_agents.md, 07-agents/09_durable_execution_for_agents.md, 09-safety/01_prompt_injection_and_agent_security.md
