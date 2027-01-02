# Durable execution for agents

## The short version

Durable execution means that a long piece of work survives crashes, restarts and long waits, and carries on from where it was without redoing what already happened.

The system records each completed step. After a failure, it uses that record to get back to the same place. Temporal is the best known tool built for this, and LangGraph offers a related ability through saved checkpoints.

Agents need it because they run for a long time, call unreliable services, cost money at each step and often wait for a person.

## The problem it solves, and where you meet it

An agent handles a refund. It looks up the order, asks a model to judge the request, waits for a manager to approve, issues the refund and sends an email.

It runs as a background task in a web service. On Friday the manager has not yet answered, and a deployment restarts the pod. The task is gone. On another day the process dies just after the payment provider accepted the refund and before that fact was saved. A retry issues the refund a second time.

The wrong instinct is to add a retry around the whole function. That repeats every step, including the ones with effects, and pays for the model calls again. The other instinct is a status column and a scheduled job that looks for stuck rows. It works for three states and becomes a tangle at fifteen.

The fix is to make each step recorded, to make the wait a proper durable wait that uses no running process and to give the refund call a unique key so that repeating it does nothing.

You meet this in order flows, onboarding, data pipelines, human approval and any agent that runs for more than one request.

The judgment this buys is to tell apart remembering where you were from being safe to repeat a step. A checkpoint gives you the first. Only idempotency gives you the second.

## How it works

There are two main approaches, and it is worth being able to describe both.

The first is replay from history, which Temporal uses. You write the flow as ordinary code, called a workflow. Every interaction with the outside world goes into separate functions called activities: model calls, database queries, HTTP requests. The service keeps an event history of what was scheduled and what came back.

When a worker crashes, another one runs the workflow code again from the start. Each time the code reaches an activity that already completed, it is given the recorded result and the activity is not run again. Execution races through the past and then continues for real.

This only works if the code takes the same path each time. That is the determinism rule. Workflow code must not read the clock directly, use random numbers, call a network or otherwise depend on something that could differ on the second run. If the replayed code asks for something different from what the history says, the workflow fails with a non determinism error. A model call is about as non deterministic as things get, so it belongs in an activity, where its answer is recorded once.

It also means changing code while workflows are running needs care, using worker versioning or explicit version checks, and testing by replaying old histories.

The second approach is saving state at checkpoints. LangGraph, with a checkpointer backed by a database such as Postgres, saves the graph's state as it runs, under a thread identifier. To resume, you invoke the graph again with the same identifier. It is important to use a persistent saver, since the in memory one loses everything on restart.

The subtle part is what runs again. Resuming does not continue from the exact line. In the graph style, the node that was interrupted runs again from its beginning. In the functional style, the entrypoint replays from the top, results of completed tasks are loaded from the checkpoint and plain code runs again. So side effects and anything random belong inside tasks, and even a task that started but did not finish may run a second time.

Both approaches therefore arrive at the same rule. Any step with an effect on the outside world must be safe to repeat.

### A walked example

Take the refund from the start, built with Temporal.

The workflow is short. Fetch the order, which is an activity. Ask the model whether the request meets the policy, also an activity, so its verdict is recorded. Wait for a signal from a manager, with a timeout of three days. If approved, call the payment provider in an activity. Then send the email in another.

The workflow reaches the wait. Nothing is running now; the service simply remembers. Over the weekend the workers are replaced by a new deployment.

On Monday the manager approves. A worker picks up the workflow and runs the code from the top. The order lookup is already in the history, so the recorded result is returned. The model's verdict likewise, with no second charge for the call and no chance of a different answer. The wait is satisfied by the recorded signal. Execution now continues for real, at the payment step.

The activity sends the refund with a key built from the workflow identifier. The provider processes it, and the worker dies before reporting back. The service sees no completion and schedules the activity again. It sends the same key. The provider recognises it and returns the original result without paying twice.

Every hard property in that story came from a specific mechanism. Surviving the restart came from the history. Not repaying for the model call came from putting it in an activity. Not refunding twice came from the key, and only from the key.

### The same flow as a graph

In LangGraph you would give the graph a Postgres checkpointer and use the refund request's identifier as the thread identifier. The approval step calls interrupt, which saves the state and returns control to your service. When the manager answers, you invoke the graph again with that identifier and the decision.

Remember that the interrupted node starts over from its first line. If you asked the model for its verdict and then called interrupt inside the same node, the model is asked again on resume, and might answer differently from what the manager approved. Put the verdict in an earlier node so that it is saved before the pause.

Your service also has to own some things an engine would give you: noticing runs that died midway, restarting them, expiring approvals that nobody answered and making sure two workers do not resume the same thread at once. None of it is difficult. All of it is easy to forget.

## The picture to hold in your head

Think of reading a long recipe with a pencil, ticking each step as you finish it.

The phone rings and you leave for an hour. When you return you read from the top, see the ticks and skip what is done.

The ticks are the history. Reading from the top is replay. The rule that the recipe must not change its order while you are away is determinism and versioning.

Now imagine you broke an egg into the bowl and were interrupted before ticking. Reading the ticks, you would add another. That gap between doing and recording never fully disappears. You protect against it by making the step harmless to repeat, for instance by checking the bowl first.

What the picture gets right is the gap. Where it breaks is that you can see the bowl. Software often cannot tell whether a remote service received a request, which is why the service itself needs to recognise a repeated request by its key.

## The types, from simple to deep

### Retries in code

A loop with increasing delays around one call.

Fine for a short request with a safe operation. State is lost if the process dies.

### A job queue

Work is put on a queue and a worker takes it. If the worker dies before confirming, the job is delivered again.

Choose it for independent jobs of one or a few steps, for instance with Celery or a Redis stream. The cost is that delivery is at least once, so handlers must be idempotent, and multi step flows need their own state tracking.

### A state machine in your database

A status column, transitions and a sweeper for stuck items.

Choose it for a small fixed flow where you want no new infrastructure. The cost grows with every branch, timeout and wait.

### Graph checkpoints

LangGraph with a Postgres checkpointer.

Choose it when the agent is already a graph and you need resuming, human approval through interrupts and the ability to inspect or rewind state. The cost is that something in your system still has to notice a dead run and start it again, and old checkpoints pile up unless pruned.

### A durable execution engine

Temporal and similar systems. Timers that last for months, retries with policies, signals from outside, queries of current progress and workers that can be replaced at any moment.

Choose it for long, important, multi step processes, especially involving money or people. The costs are a service to run or pay for, a programming model with real rules and a limit on history size, so very long loops must periodically start a fresh run. Large inputs such as whole conversations are better stored elsewhere and referred to by identifier.

### Both together

A common design uses the engine for the outer process and an agent framework inside an activity, or runs each model call and tool call as its own activity. The first is simpler and loses progress within the agent run if it fails. The second records every step and gives finer recovery at the price of more plumbing.

## What to do with this, and when to ignore it

List the steps of your flow and mark each one: pure, costly or effectful.

Give every effectful step an idempotency key derived from stable values such as the workflow and step, not generated fresh on each attempt. Where the other service does not accept keys, record your intent first and check with the service before repeating.

Record model outputs so that a retry does not pay again or, worse, decide differently halfway through.

Separate retryable failures, such as a timeout, from permanent ones, such as invalid input. Put a maximum on attempts and on total cost. An agent that retries a doomed step for a week is durable in the wrong way.

Treat waiting for a person as a first class state with a timeout and a defined result if nobody answers.

Where steps must be undone, write compensating actions. A refund cannot be unsent, but a reservation can be released.

Test by killing the worker in the middle of each step and seeing what happens.

The qualifier: if the whole thing finishes in a few seconds, has no side effects and the user would simply ask again, none of this is needed.

## Scenarios where this pays off

### Duplicate side effect after a restart

The symptom is two emails or two charges. The mechanism is a crash between the action and its record. The fix is an idempotency key honoured by the receiver.

### Non determinism error after a deploy

The symptom is running workflows failing right after a code change. The mechanism is that replay now produces a different sequence from the history. The fix is versioning and replay tests before release.

### Approval never resumes

The symptom is a task waiting for ever. The mechanism is in memory state, or nothing listening for the reply. The fix is persistent state, an explicit signal or resume call and a timeout.

### A node repeats work on resume

The symptom is a model call or write happening again after an interrupt. The mechanism is that the code before the interrupt sits in the same unit and reruns. The fix is to move it into its own node or task.

### History grows without bound

The symptom is a long agent loop getting slow and then hitting limits. The mechanism is every step being added to one history. The fix is to start a fresh run carrying only the needed state.

## Questions to answer out loud

Why must workflow code be deterministic?

Pause and answer.

Recovery reruns the code against the recorded history, so it must ask for the same things in the same order.

Where does a model call go in Temporal, and why?

Pause and answer.

In an activity. It is non deterministic and costly, and its result is recorded once and reused on replay.

Do checkpoints guarantee a step happens exactly once?

Pause and answer.

No. A step can complete its effect and die before being recorded. Idempotency is what prevents harm.

What is the difference between a queue and durable execution?

Pause and answer.

A queue redelivers a job. Durable execution remembers progress through many steps, with timers and waits.

When would you use LangGraph checkpoints alone?

Pause and answer.

When runs are modest, you mainly need resume and human approval and something else can restart failed runs.

## The practice problem

Under an hour. Build a three step flow that writes a line to a file, waits thirty seconds and writes another, using either Temporal's local server or LangGraph with a persistent checkpointer.

Before running, write down how many lines the file will have if you kill the process just after the first write.

Kill it there and resume. Then kill it inside the first step, after the write and before it returns, by adding a sleep.

You pass if predictions came first, both outcomes are observed and you add a check that makes the second case write only once. You fail if you only tested the happy path.

## The thirty-second version

Durable execution records completed steps so long work survives failures and waits. Temporal replays deterministic workflow code against history and keeps outside effects in activities. LangGraph resumes from saved checkpoints, rerunning the interrupted unit. Neither makes effects happen exactly once, so give every effect an idempotency key. Use a queue for simple jobs, checkpoints for resumable graphs and an engine for long important processes.

## Sources, for reading, not listening

- Temporal documentation, Workflow Definition: https://docs.temporal.io/workflow-definition
- LangGraph documentation, functional API: https://docs.langchain.com/oss/python/langgraph/functional-api
- LangGraph documentation, persistence: https://docs.langchain.com/oss/python/langgraph/durable-execution

Connected docs in this section: 07-agents/04_harness_engineering_and_long_running_agents.md, 07-agents/01_what_an_agent_is.md, 07-agents/02_agent_architectures_and_multi_agent.md
