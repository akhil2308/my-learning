# Durable Execution and Workflow Engines

## In one breath

Durable execution is a way of running a long, multi-step piece of code so that it cannot forget where it was. If the machine running it crashes halfway, another machine picks it up and carries on from the exact step where it stopped, as if nothing happened. You write ordinary-looking code, and the engine quietly saves a record of every step so the work survives crashes, deploys and long waits. People want it because real business processes, like a food order, a loan approval, or an AI agent doing research, take many steps and a long time, and the world is full of crashes.

## The problem it solves

Picture a Swiggy-style order at 8 pm on a Friday. One order is really a little story with many chapters. Charge the customer through UPI. Tell the restaurant. Wait for the restaurant to accept, which may take two minutes. Find a delivery partner. Wait for pickup. Wait for delivery, which may take forty minutes. Then pay the restaurant and the rider, and send a receipt.

Now imagine you write that as one normal function in a FastAPI service. It calls the payment service, then the restaurant service, then sits in a loop waiting. Forty minutes into that function, Kubernetes decides to reschedule the pod because of a node upgrade. The process dies. The money has been taken. The restaurant has cooked the food. And the only record of "where we were" lived in the memory of a process that no longer exists. Nobody pays the rider. The customer gets no receipt. Your on-call engineer gets a very long night.

So teams do the usual thing. They split the story into pieces glued together by queues, cron jobs and a status column in Postgres. "Order status equals PAYMENT_DONE, so the next worker picks it up." This works, but look at what you have built. A hand-rolled state machine spread across five services, a retry policy written differently in each, timers implemented as a cron job that scans a table every minute, and no single place where you can read what one order actually went through. Every new step means touching the queue wiring, the status enum, the cron scanner and the dead-letter handling. This is the quiet tax durable execution removes.

The same story shows up everywhere: money transfers that must finish or cleanly undo, subscription billing that runs every month for years, infrastructure provisioning that waits for a cluster to come up, document processing pipelines, and, very much in 2025 and 2026, AI agents that call a model, call a tool, wait for a human to approve, and loop for an hour.

Where it is used in practice: Uber built Cadence for exactly this and open-sourced it in 2017, with Uber Eats order workflows as one of its showcase examples. Temporal, founded by the engineers who built Cadence, is the best-known engine today. AWS has had Step Functions for years, and in December 2025 added durable functions to Lambda itself. Microsoft has Azure Durable Functions. Newer players like Restate, DBOS and Inngest attack the same problem with different designs. And agent frameworks like LangGraph ship checkpointing so an agent graph can resume after a failure.

## Building the picture

Let us build this up from nothing, one piece at a time.

### Step one: just a function

Start with the simplest version. A function that does the steps in order.

```python
def place_order(order):
    charge(order)
    notify_restaurant(order)
    wait_until_accepted(order)
    rider = assign_rider(order)
    wait_until_delivered(order)
    pay_out(order, rider)
```

This is lovely to read. The business logic is right there, top to bottom. The trouble is that all of its progress lives in the process's memory: which line we are on, local variables like `rider`, and the fact that we are waiting. Kill the process and all of that is gone.

### Step two: save progress after each step

The obvious fix is to write down progress. After each step, save "step 3 is done, and here is its result" into a database. When the process restarts, it reads the database and skips what is done.

This is the seed of durable execution, and notice what shape it has. It is a log. A list of facts in order: "payment charged, id 123", "restaurant notified", "accepted at 8:04". If you have read about the Write-Ahead Log, or WAL, in a database, it is the same idea. Write the fact down durably first, and you can always rebuild the current state by reading the facts back.

### Step three: replay instead of hand-written resume logic

Now the clever part. Writing "if step 3 is done, skip to step 4" by hand for every function is tedious and error-prone. So engines do something neater. When a crashed function is resumed, they simply run the function again from the very first line. But every time the code reaches a step that already has a recorded result in the log, the engine does not actually do the step. It hands back the saved result instantly. So `charge(order)` does not charge again; it returns the payment id from the log. The code races through the finished steps in microseconds and arrives at the first step without a recorded result. That is exactly where it was when it died. From there, it runs for real.

This is called replay. The function's position and its local variables are not saved directly. They are rebuilt by re-running the code against the recorded history. This is why it feels like magic: your local variable `rider` comes back, because replay recomputes it from the recorded result of `assign_rider`.

### Step four: the price of replay is determinism

So far we have a log and a replay. The trouble starts when the code is not the same on the second run. Suppose your function says "if the current time is after 9 pm, offer a late-night discount." On the first run it was 8:59. During replay after a crash, it is 9:01. The code now takes a different branch and asks for a step the log has never heard of. The log and the code disagree about what happened.

So there is a rule. The orchestrating code must be deterministic. Given the same history, it must make the same decisions in the same order. Anything that can differ between runs, like reading the clock, generating a random number, making a network call, or reading a file, must either go through the engine, which records its result, or be pushed out into a separate step. That rule is the main thing that feels strange when you first use these systems.

### Step five: split the world into workflows and activities

That rule naturally splits your code into two kinds.

The first kind is the orchestration: the decision-making, "do this, then that, if this failed do the other." It must be deterministic and is replayed. Temporal calls it a workflow. Azure calls it an orchestrator. Lambda, Inngest and Restate tend to call the whole thing a durable function or handler.

The second kind is the real work that touches the outside world: calling the payment API, sending an email, calling an LLM. This can be as non-deterministic as you like, because its result is recorded once and never recomputed during replay. Temporal calls this an activity. Others call it a step.

A good picture is a film director and the actors. The director's script must be the same every take. The actors, the activities, do the messy, unpredictable real work, and the engine keeps the footage.

### Step six: retries come for free

Once every activity is a recorded unit, retrying it becomes the engine's job. The payment API times out? The engine retries that one activity with exponential backoff, following a policy you set once, while the workflow simply waits. No hand-written retry loops in every service.

But notice a subtle point. If an activity's machine dies after calling the payment API but before the result is recorded, the engine cannot know whether the call happened. It will retry. So activities run at least once, not exactly once. Your activities must be idempotent, meaning safe to run twice, usually by passing an idempotency key to the downstream system. Durable execution gives you exactly-once workflow progress, built on at-least-once activities plus idempotency. Keep that sentence in your head; interviewers love it.

### Step seven: timers and waiting for days

Now picture "wait 40 minutes for delivery" or "send a reminder in 7 days." In a normal program, sleep holds a thread and dies with the process. In a durable engine, a sleep becomes a recorded fact: "a timer was started, firing at 8:45." The engine stores the timer durably, and the workflow's process can go away entirely. When the timer fires, the engine schedules the workflow to continue, replays it to the sleep line, and moves on. So a workflow can wait for a year while using no CPU and no memory. This is what makes monthly billing or a 30-day free trial easy to write as a simple loop.

### Step eight: signals, the outside world talking in

Some waits are not for time but for an event: "wait until the restaurant accepts," "wait until a human approves the agent's plan." The engine lets outside code send a message to a running workflow. Temporal calls these signals (fire-and-forget messages), queries (read the workflow's state without changing it), and updates (a message that gets a response). When a signal arrives, it is recorded in the history like everything else, so replay sees it at the same point.

### Step nine: undoing things, the saga

So far our story always moves forward. But suppose we charged the customer, the restaurant accepted, and then no rider can be found for 30 minutes. We must refund the payment and tell the restaurant to cancel. There is no database transaction spanning UPI, the restaurant system and the rider system. So we use a saga: a sequence of steps where each step has a matching compensation, an action that semantically undoes it. If step four fails, run the compensations for steps three, two and one, in reverse order.

Sagas are painful to build by hand because the compensation logic must itself survive crashes. Inside a durable workflow, it is just a try-except block with a list of undo actions, and the engine guarantees the undo actions run even if machines die midway.

### Step ten: changing code while workflows are running

Now the last hard problem. You have ten thousand orders in flight, some waiting on 40-minute timers. You deploy new code that adds a fraud check between payment and restaurant notification. When an old order wakes up and replays on the new code, the new code asks for a fraud check step that the old history never recorded. The log and the code disagree again. This is a non-determinism error, and it is the number one source of production pain with these systems.

Engines solve it with versioning. Either you put a branch in the code ("if this workflow started before the change, take the old path"), which the engine records as a marker in history, or you keep old workers running old code for old workflows and route new workflows to new workers. We will go deep on both below.

### The full picture

So now you hold the whole thing. You write orchestration code that reads like a normal function. The engine keeps an append-only history of every step's result, every timer and every incoming signal. Real work runs in activities that are retried and must be idempotent. When anything crashes, a worker replays the orchestration code against the history to rebuild its state and carries on. Waits are durable timers, so a workflow can sleep for months. Failures that need undoing use compensations in a saga. And code changes are handled by versioning so old histories still replay. Everything else in this doc is detail hung on that frame.

## The mental model

Think of a careful hospital nurse handing over a patient at shift change.

The patient's chart is the event history. Every medicine given, every test result, every doctor's instruction is written in the chart, in order, with a time. The treatment plan, "give antibiotic, wait six hours, check fever, if still high call the doctor," is the workflow code. The actual actions, drawing blood or giving an injection, are activities. They touch the real world, and you would never repeat one just because a new nurse arrived. The alarm set for "check again in six hours" is a durable timer. A phone call from the lab saying results are ready is a signal.

When the night nurse arrives, the day nurse might be gone. It does not matter. The night nurse reads the chart from the top, reconstructs in their head exactly where the treatment plan stands, and does the next thing. They do not re-inject the antibiotic that the chart says was given. That reading of the chart is replay. If the plan on the wall changed between shifts, the nurse must know which version of the plan this patient started on, or they will get confused. That is versioning. And if something goes wrong and a procedure must be reversed, the chart tells them exactly what to undo. That is the saga.

The takeaway worth remembering: durable execution means the chart, not the nurse, holds the truth, so any nurse can continue the work at any moment.

## The types, going deeper

Now we add numbers, internals and trade-offs. We start with the most intuitive approach and end with the internals of Temporal, then durable execution for AI agents.

### Type one: the hand-rolled state machine

What it is: a status column in your database, a queue, workers that move rows from one status to the next, and a cron scanner for timeouts. This is what most teams have before they adopt an engine.

When to pick it: a process with three or four steps, no long waits, and a team that already owns the database and queue. A transactional outbox (write the state change and an "event to publish" row in one database transaction, then a relay publishes it) makes it reliable.

What it costs: every new step touches several places. Retry policies drift between services. Timers are a polling scan. Debugging one stuck order means reading logs across five services.

How it fails: the classic bug is the dual write. You update the status row and then publish to the queue, and the process dies between the two. Now the database says "paid" but nobody was told. The outbox pattern fixes this, and, as we will see, Temporal's history service uses exactly that pattern internally.

### Type two: declarative state machines, AWS Step Functions

What it is: you describe the workflow as a graph of states in JSON, using the Amazon States Language. Each state is a task, a choice, a wait, a parallel branch or a map over items. AWS runs the graph for you.

Step Functions has two workflow types, and the difference is a great interview point. Standard workflows can run for up to one year, give exactly-once workflow execution (a task is not re-run unless you configure retry), and keep execution history retrievable for 90 days after completion. They are priced per state transition. Express workflows run for at most five minutes. Asynchronous Express is at-least-once, so a whole execution could run more than once, and Synchronous Express is at-most-once. They are priced by number of executions, duration and memory, and suit high-volume, idempotent event processing. The type cannot be changed after you create the state machine.

When to pick it: you are all-in on AWS, your flow is mostly gluing AWS services together, and you like seeing the graph in the console.

What it costs: logic lives in JSON rather than your language, so complex branching, loops and error handling get verbose. Unit testing is harder than testing normal code. Per-transition pricing gets expensive for chatty workflows.

How it fails: teams outgrow the graph. A workflow with thirty states, nested retries and dynamic loops becomes hard to read and review. You also cannot easily reuse the logic outside AWS.

### Type three: durable functions with checkpoint and replay, Lambda, Inngest, Azure

What it is: code-first durable execution where your normal function is wrapped, and each step's result is checkpointed by a managed service.

AWS Lambda durable functions, announced at re:Invent in December 2025, are the newest big example. You wrap units of work in `context.step()`, pause with `context.wait()`, and wait for an external system with `context.waitForCallback()`, which suits human-in-the-loop approval. On failure or resume, Lambda re-invokes your function and replays it from the start, "skipping over completed durable operations," in AWS's words. A single invocation is still capped at 15 minutes, but the whole durable execution can be set to last up to one year. AWS says you pay compute for every invocation including replays, but an on-demand function pays no duration charges while suspended in a wait. Launch support was Python and Node.js; a Java SDK went generally available in April 2026 and a .NET SDK in July 2026.

Inngest works over plain HTTP. Inngest's service calls your endpoint with the event. The SDK runs your function until it reaches a step with no saved result, runs it, sends the result back to Inngest, and stops. Each step's ID is hashed into a key, so on the next call the SDK finds the saved result and skips that step. This is memoization. In the standard mode each step is a separate HTTP request to your app; Inngest's docs say the TypeScript SDK v4 defaults to a checkpointing mode that runs steps back to back in one request, falling back to one-request-per-step on retries or parallel steps. Inngest makes a point of saying it does not need Temporal-style strict determinism in the whole function; the rule is simply that anything non-deterministic, like a database or API call, belongs inside `step.run()`, because code outside a step may run again on every replay.

Azure Durable Functions, built on Microsoft's Durable Task Framework, uses orchestrator functions that replay from history. Its documentation lists the rules very clearly, and they are worth memorizing because they apply to every replay-based engine. Do not read the clock directly, use `context.CurrentUtcDateTime`. Do not create random GUIDs, use `context.NewGuid()` or make them in an activity. Do not do I/O, network calls or bindings in the orchestrator, move them to activities. Do not start your own threads or timers like `Task.Delay` or `setTimeout`, use the framework's `context.CreateTimer()`. Do not read environment variables or static variables, because they can change between replays. Azure's docs note that the framework may throw a `NonDeterministicOrchestrationException` on some violations, "but you shouldn't depend on it."

When to pick these: you want durability without running a workflow cluster, your team already lives on that platform, and your workflows are moderately complex.

What they cost: you are tied to the platform. Replay recharges compute on long histories. Limits on invocation time and history size shape your design.

How they fail: the same determinism bugs as any replay engine. Plus a failure mode specific to serverless: if a replay is slow because the history is long, every resume pays that cost again.

### Type four: the database is the engine, DBOS

What it is: DBOS Transact is an open-source library, not a separate server, that stores workflow checkpoints directly in your Postgres. You annotate functions as workflows and steps. After each step, the library writes the step's output to a table in Postgres. On restart, a workflow "looks up its latest checkpoint and resumes from its last completed step," as DBOS puts it.

Two tricks are worth knowing. First, when a step only does database work in the same Postgres, DBOS can run the step and its checkpoint in a single transaction, so the step runs exactly once: either both commit or both roll back. That is a real exactly-once, not at-least-once, but only for database steps. Second, DBOS implements queues with Postgres's `SELECT ... FOR UPDATE SKIP LOCKED`, so many workers can grab pending workflows without blocking each other. DBOS claims this scales to tens of thousands of workflows per second across thousands of workers; treat that as the vendor's number.

When to pick it: you already run Postgres, want no new infrastructure, and your workloads are within what one Postgres cluster can carry. For a FastAPI and Postgres shop this is very attractive.

What it costs: your database now also carries workflow load. Very high fan-out or very long histories put pressure on it.

How it fails: Postgres becomes the single bottleneck. Connection counts, table bloat from many small checkpoint rows, and vacuum pressure become your workflow engine's problems.

### Type five: the log is the engine, Restate

What it is: Restate is a server that sits in front of your services, more like a reverse proxy with a durable log inside. Requests go to Restate, which persists them and then pushes them to your service over a long-lived bidirectional connection. Your handler code records durable actions, such as steps, state updates, timers and promises, in a per-invocation journal. On retry, Restate sends the journal so far to the new attempt, which replays through it.

Internally, Restate's write-up describes an embedded replicated log called Bifrost, with partition processors that tail the log and keep their state in an embedded RocksDB that can be rebuilt from the log, with snapshots to object storage. They put it nicely: think of Bifrost as the transaction WAL and the processor as the query engine and table storage. Committing a step is one append to the log, which is one quorum round trip. Work is partitioned by hashing keys like a workflow id or a "virtual object" id, which is Restate's keyed, single-writer stateful entity. Leader changes use monotonically increasing epochs to avoid split-brain. For Restate 1.2 they reported about 3 milliseconds median per step under low load on their benchmark. Treat that as the vendor's benchmark.

When to pick it: low-latency durable request handling, for example durable RPC between microservices, and stateful keyed entities. Because services are pushed to, they can be stateless and run on serverless platforms.

What it costs: a newer ecosystem, fewer battle stories at huge scale than Temporal.

How it fails: like any log-based system, a slow partition leader or a hot key concentrates load on one partition.

### Type six: Temporal, the full engine

What it is: an open-source workflow engine with a server cluster and SDKs in many languages. Workflows are code in your language; activities are normal functions. It came out of a long lineage. Maxim Fateev worked on Amazon's Simple Workflow Service, or SWF. Samar Abbas built the Durable Task Framework at Microsoft, which became the base of Azure Durable Functions. They reunited at Uber to build Cadence, which Uber open-sourced in 2017, and then founded Temporal, which grew out of Cadence. So when you learn Temporal, you are learning the ideas behind most of this field.

When to pick it: complex, long-running, business-critical workflows, many languages, high scale, and a team that can run a cluster or pay for Temporal Cloud.

What it costs: a cluster with its own database (Cassandra, MySQL or PostgreSQL are supported; SQLite only for development), a learning curve around determinism and versioning, and history size limits that shape your design.

How it fails: non-determinism errors after deploys, worker fleets that are too small so tasks pile up, and workflows whose history grows without bound.

Because you build a Temporal-based workflow engine at work, let us go inside it.

### Temporal internals, part one: the four services

A Temporal cluster has four server roles.

The Frontend service is the front door. Clients and workers only ever talk to it. It handles rate limiting, authorization, validation, and routes each call to the right internal service.

The History service is the heart. It owns the state of each workflow execution: the event history, a summary called mutable state, and internal queues for timers and transfers. If anything needs rebuilding, it rebuilds from the event history.

The Matching service owns the task queues your workers poll. It hands tasks to workers.

The internal Worker service runs Temporal's own system workflows, such as archival, replication and cleanup. It is not your application's workers.

And below them sits the persistence layer, the database.

### Temporal internals, part two: history shards and mutable state

A cluster might hold hundreds of millions of workflow executions. The history service splits them into a fixed number of history shards. Each workflow id hashes to one shard, and each history service instance owns some shards. Owning a shard means being responsible for the full lifecycle of every workflow in it: appending events, managing its timers, and pushing its tasks to matching. On Cassandra, a shard maps one to one to a partition of the executions table.

The number of shards, set by `numHistoryShards`, is fixed when the service first starts; Temporal's configuration reference says you cannot change it after the first run. That is worth knowing if you self-host. Too few shards and each one becomes a hot spot; the shard is a unit of serialization.

For each workflow, history keeps two things. The event history is an append-only list of events like WorkflowExecutionStarted, ActivityTaskScheduled, ActivityTaskCompleted, TimerStarted, TimerFired, SignalReceived. It is the source of truth, event-sourced. Mutable state is a compact summary of the current situation: which activities are in flight, which timers are pending, which child workflows exist. It is persisted, and cached in memory, because rebuilding it from all events on every request would be slow. Mutable state records which event it reflects, so the two stay consistent.

### Temporal internals, part three: how a workflow actually moves

Let us trace our order workflow.

A client calls StartWorkflowExecution. Frontend routes it to the history shard that owns this workflow id. History writes the first events, WorkflowExecutionStarted and WorkflowTaskScheduled, and creates a transfer task, all in one database transaction.

A transfer task is a piece of work that is ready to run immediately, such as "put a workflow task into the matching service." A timer task is work that becomes ready at a stored time, such as "fire this user timer at 8:45" or "this activity's timeout has passed." Each shard has its own transfer queue and timer queue, processed by a per-shard queue processor that periodically checkpoints how far it has got.

Here is the beautiful part. Writing the state change and the task together in one transaction, then having a processor reliably deliver the task, is the transactional outbox pattern. The Temporal team names it that in their own internals docs. The dual-write bug from type one cannot happen, because the event and the "go tell matching" task commit together.

The transfer processor calls matching, which puts a workflow task on the task queue. A worker polling that queue gets the task, along with the history. The worker runs your workflow code. It reaches `execute_activity(charge)` and cannot go further, because that result does not exist yet. So the worker replies to the server with a list of commands, in this case ScheduleActivityTask. A command is the workflow's request; an event is the server's record that it happened. History turns each command into events, ActivityTaskScheduled here, updates mutable state, and creates a transfer task for the activity. Matching dispatches the activity task to an activity worker. The worker calls the payment API and reports completion. History appends ActivityTaskCompleted and schedules a new workflow task. A worker picks it up, replays to the activity call, gets the recorded result, continues to the next line, and so on.

Timers follow the same route. When your code calls `sleep(40 minutes)`, the worker sends a StartTimer command, history writes TimerStarted and a timer task for the fire time. When it fires, history appends TimerFired and WorkflowTaskScheduled and the workflow continues. One detail: activity retry timers call matching directly and do not add events to the history, which keeps retries from bloating it.

### Temporal internals, part four: matching, sync match and partitions

Workers long-poll. They call PollWorkflowTaskQueue or PollActivityTaskQueue, and matching holds the request open until a task arrives or the poll times out.

When a task arrives and a poller is already waiting, matching hands it over directly. This is sync match. No database write for the task is needed, so it is fast. When no poller is waiting, the task is written to the queue's backlog in the database and delivered later. This is async match. A healthy system has a high sync match rate; a falling sync match rate and a growing backlog mean your workers cannot keep up, and the fix is usually more workers or more worker slots, not a bigger server.

A single task queue can be a bottleneck, so matching splits each queue into partitions, four by default according to the server's architecture docs, each owned by one matching instance. If a task lands on a partition with no pollers, it can be forwarded to a parent partition, and idle pollers can be forwarded upward too, so tasks and workers find each other.

Task queues are also your routing tool. You can put GPU-heavy activities on a `gpu-tasks` queue served only by GPU workers, or give each tenant its own queue for isolation.

### Temporal internals, part five: sticky execution

Replaying a long history on every workflow task would be slow. So by default Temporal uses sticky execution. The first workflow task goes to the normal queue, and any worker can take it. The worker that takes it keeps the workflow's state in an in-memory cache, and also starts polling a sticky queue that is unique to that worker. Later workflow tasks for that workflow go to the sticky queue, so the same worker handles them and can continue straight from its cached state. No replay, only the new events are sent.

If that worker does not pick up the task from its sticky queue within a timeout, five seconds by default, the server disables stickiness for that workflow and puts the task back on the normal queue. Another worker then takes it, gets the full history, and replays from the start. The same happens if a workflow task fails: the worker evicts that workflow from its cache and the task returns to the normal queue.

So replay happens in two situations: a cache miss (worker restarted, cache evicted, sticky timeout) and recovery. This is why a non-determinism bug often appears only after a deploy or a worker restart. Before that, the workflows were running from cache and never replayed.

### Temporal internals, part six: limits that shape your design

Temporal's docs give hard limits on an execution's event history: 51,200 events or 50 megabytes, with warnings from 10,240 events or 10 megabytes. By default, a single execution can also have at most 2,000 incomplete activities, 2,000 incomplete child workflows, 2,000 pending signals and 2,000 pending cancellation requests.

What does that mean for design? A workflow that loops forever, like a subscription that bills monthly for ten years, or an agent conversation that goes on for thousands of turns, will eventually hit the history limit. The answer is Continue-As-New: the workflow completes its current run and atomically starts a fresh run with the same workflow id, passing its current state as input. The new run starts with an empty history. It is like starting a new notebook and writing a summary of the old one on the first page.

Also, do not pass large payloads through history. Every activity input and output is stored in the history. Passing a 2 megabyte PDF or a long LLM conversation in every activity result will bloat it. Store big blobs in object storage and pass a reference.

And for fan-out: if you need to process a million items, do not start a million activities from one workflow. Use child workflows in batches, or a pattern that processes pages and calls Continue-As-New between them.

### Temporal internals, part seven: versioning in practice

Two approaches exist, and you should know both.

Patching puts the version decision in the code. In the Go SDK this is `workflow.GetVersion`; Python and TypeScript have `patched`. The first time a workflow passes the call, the SDK records a marker in the history with the version. On replay, the same version comes back, so old executions take the old path and new executions take the new path. This Go snippet shows a change ID called Step1 going through two changes; old executions get the default version and the original activity:

```go
v := workflow.GetVersion(ctx, "Step1", workflow.DefaultVersion, 2)
if v == workflow.DefaultVersion {
    err = workflow.ExecuteActivity(ctx, ActivityA, data).Get(ctx, &result1)
} else if v == 1 {
    err = workflow.ExecuteActivity(ctx, ActivityC, data).Get(ctx, &result1)
} else {
    err = workflow.ExecuteActivity(ctx, ActivityD, data).Get(ctx, &result1)
}
```

Once no running executions use an old branch, you can delete it. Temporal adds a search attribute, `TemporalChangeVersion`, so you can query which executions still use which versions. The cost of patching is that code collects branches, and forgetting to patch is easy.

Worker Versioning moves the decision out of the code and into deployment. Each deploy of your workers is a new Worker Deployment Version. You choose a versioning behavior per workflow type. Pinned means a workflow stays on the version where it started for its whole life, so old workers keep running for old workflows until they drain. Auto-upgrade means the workflow moves to the newest version when it becomes current, so you still need patching for those. Temporal announced Worker Versioning as generally available across all SDKs on March 30, 2026, along with a public preview of Upgrade on Continue-as-New, where a pinned workflow notices a new version and moves to it at its next Continue-As-New boundary. That pattern fits long-lived entity workflows and AI agents that sleep for a long time.

The guard rail for both is replay testing. Download real histories from production, replay them against your new code in CI using the SDK's replayer, and fail the build if any history no longer replays. If you take one habit from this doc into your work, take that one. The Go SDK does a runtime check for added, removed or reordered calls like `ExecuteActivity` and `Sleep`, but Temporal's docs are explicit that this check is not thorough: it does not compare activity arguments or timer durations. Replay tests catch what the runtime check misses.

### Temporal internals, part eight: determinism in Python specifically

The Temporal Python SDK runs workflow code in a sandbox that restricts non-deterministic calls and re-imports modules per workflow run, which can surprise you. Inside a workflow, use `workflow.now()` instead of `datetime.now()`, `workflow.random()` instead of `random`, `workflow.uuid4()` instead of `uuid.uuid4()`, and `asyncio.sleep` or `workflow.sleep`, which the SDK turns into durable timers. Never call an HTTP client, a database, or an LLM directly inside the workflow. Iterating over a set, whose order is not guaranteed across processes, is a classic hidden bug; use lists or sorted keys.

### Sagas and compensation in code

Here is a compact Python sketch of a saga inside a Temporal-style workflow. It keeps a list of undo actions, and if anything fails it runs them in reverse.

```python
@workflow.defn
class OrderSaga:
    @workflow.run
    async def run(self, order: Order) -> str:
        compensations = []
        try:
            payment_id = await workflow.execute_activity(
                charge, order, start_to_close_timeout=timedelta(seconds=30))
            compensations.append((refund, payment_id))

            await workflow.execute_activity(
                notify_restaurant, order, start_to_close_timeout=timedelta(seconds=30))
            compensations.append((cancel_restaurant, order.id))

            rider = await workflow.execute_activity(
                assign_rider, order, start_to_close_timeout=timedelta(minutes=30))
            return rider
        except Exception:
            for undo, arg in reversed(compensations):
                await workflow.execute_activity(
                    undo, arg, start_to_close_timeout=timedelta(seconds=30))
            raise
```

Three things make it correct. Compensations are only added after their step succeeds. The compensations are themselves activities, so they retry and survive crashes. And they must be idempotent too: refunding twice would be its own incident. Also note a design subtlety. Some steps cannot be undone, like sending an SMS. Put those at the end, after the point of no return, or accept that the compensation is a follow-up message rather than a true undo.

### Durable execution for AI agents

This is where the field has moved fastest, and it connects directly to your LangGraph work.

An agent loop is a workflow in disguise. Call the model, get a tool request, call the tool, feed the result back, repeat, maybe pause for a human to approve. Each model call is slow and costs money. Each tool call touches the outside world. Runs last minutes or hours. Without durability, a pod restart at turn 37 means either losing the run or starting over and paying for 37 model calls again, and possibly repeating side effects like sending an email.

The mapping is natural. The agent's control loop is the workflow: deterministic decisions about what to do next given the history. Every model call is an activity, because its output is non-deterministic and must be recorded, so replay returns the recorded answer rather than asking the model again. Every tool call is an activity, with its own retry policy and idempotency key. Human approval is a signal or an update. A long wait for a human is a durable timer with a timeout. And long conversations use Continue-As-New, carrying a summarised state forward.

Temporal launched an integration with the OpenAI Agents SDK in public preview on July 30, 2025, and says the Python integration became generally available on March 23, 2026. It supplies a runner so that agent invocations run through Temporal activities while the orchestration runs as a workflow.

LangGraph takes a lighter route: checkpointing rather than replay. A LangGraph graph runs in super-steps, and a checkpointer, for example `PostgresSaver`, saves the graph's state at super-step boundaries against a `thread_id`. You choose a durability mode per run. With "exit," state is only saved when the graph finishes, so a crash mid-run loses progress. With "async," the checkpoint is written while the next step runs, with a small risk of losing it if the process crashes. With "sync," the checkpoint is written before the next step starts, the most durable and the slowest. If one node fails within a super-step, LangGraph keeps the pending writes of the nodes that succeeded in that super-step, so they are not re-run on resume. But understand the granularity: resume is at the node level. If a node made three API calls and crashed after the second, the whole node runs again, including the first two calls. So side effects inside a node must be idempotent, or you split them into separate nodes or tasks. LangGraph's docs also note that when you replay from a checkpoint, nodes after the checkpoint re-execute, including any LLM calls and API requests.

That contrast is a good interview answer. LangGraph checkpointing gives you state persistence and resume at graph-node granularity inside one process model. A durable execution engine gives you step-level recording, engine-managed retries and timers, workers that can be anywhere, and cross-service orchestration. Many production teams combine them: LangGraph for the agent's reasoning graph, running inside a Temporal activity or workflow for the long-running, multi-service parts. Be careful, though: wrapping an entire hour-long agent run in a single activity gives you retries but not step-level resume, because the activity's internal progress is invisible to the engine.

Two agent-specific pitfalls. First, history bloat: each model call's full prompt and response stored in history grows fast. Keep large context in an external store and pass references, and use Continue-As-New. Second, cost on retry: a retry policy that happily retries a 60-second, expensive model call ten times can burn budget. Set maximum attempts and non-retryable error types, such as a context-length error that will never succeed.

### Choosing, in one paragraph

If you are on AWS, gluing AWS services, and like a visual graph, use Step Functions. If you want code-first durability with no cluster on AWS, look at Lambda durable functions. If you have Postgres and want a library, DBOS. If you want event-driven steps over HTTP with a managed service, Inngest. If you want low-latency durable RPC and keyed state, Restate. If you have complex, long-lived, business-critical workflows across many services and languages, Temporal. And if you only need an agent graph to resume after a crash, LangGraph checkpointing may be enough.

## In the real world

Uber built Cadence and open-sourced it in 2017. Its public overview describes an architecture of a frontend, a history service that owns shards, a matching service that dispatches tasks, and a Cassandra back end, and shows an Uber Eats order workflow of eight steps coordinated by Cadence, alongside sign-up flows, order fulfilment and machine learning pipelines. Reading that overview next to Temporal's architecture docs makes the family resemblance obvious.

Temporal's own internals docs describe the history service using the transactional outbox pattern to guarantee that every transfer task eventually becomes a workflow or activity task in matching. That is a nice example of a classic pattern used at the heart of infrastructure.

AWS moved durable execution into its core compute product in December 2025 with Lambda durable functions, with waits of up to a year, replay that skips completed operations, and no duration charges while suspended for on-demand functions. It then added Java and .NET SDKs during 2026. That a serverless compute platform adopted checkpoint and replay is a strong signal that the idea has become mainstream.

Temporal's integration with the OpenAI Agents SDK, previewed in July 2025 and generally available for Python in March 2026, is a concrete sign that durable execution is becoming the default runtime story for production agents.

Supabase published a post announcing a DBOS integration so its users can run durable workflows on their own Postgres, with DBOS recording each workflow's status, inputs and completed step outputs in a separate system database. It is a good sign that the "the database is the engine" approach is spreading.

## Questions to sit with

You deploy a new version of your workflow code on Tuesday. Nothing breaks. On Thursday, a node is drained and suddenly hundreds of workflows fail with non-determinism errors. Why the delay?

Answer: Sticky execution. Until Thursday, workflows were running from cached state on the old workers, or on new workers that had never needed to replay old histories. When the node drained, workers restarted, caches were lost, and workflows replayed full histories against the new code, which no longer matched. Replay tests in CI would have caught it on Tuesday.

Your payment activity's worker crashes right after the payment provider returns success but before the result is reported. What happens, and what protects you?

Answer: The activity times out and is retried, so the charge API is called again. You are protected only if the activity passes an idempotency key, such as the workflow id plus the step name, so the provider recognises the duplicate and returns the original result. Durable execution guarantees workflow progress, not exactly-once side effects.

Your Temporal task queue's backlog keeps growing at peak hours, and the sync match rate has dropped. The server CPU looks fine. What do you change?

Answer: The workers are the bottleneck, not the server. Add worker replicas or increase concurrent task slots, check that activities are not blocking the worker's event loop, and consider splitting slow activities onto their own task queue so they do not starve fast ones.

An agent workflow has been running for three days, handling a long conversation, and starts failing with history size warnings. What is your fix, and what do you carry across?

Answer: Use Continue-As-New at a safe point, such as between turns, and carry only a compact state: a summary of the conversation, references to stored documents, and pending approvals. Move large prompts and responses out of the history into object storage.

Someone proposes wrapping the entire LangGraph agent run inside one Temporal activity, "so it is durable." What do you say?

Answer: It gives retries of the whole run, not resume from the middle. A crash at turn 30 reruns from turn 1, repeating model spend and side effects. Better to make each model call and tool call its own activity, or keep LangGraph's checkpointer with sync durability and idempotent nodes.

Why does Temporal write a transfer task in the same transaction as the history events, rather than calling the matching service directly after the commit?

Answer: To avoid the dual-write problem. If it committed events and then crashed before calling matching, the workflow would be stuck forever. Writing the task with the events means a queue processor will always, eventually, deliver it. It is the transactional outbox pattern.

Your workflow must wait for a restaurant to accept, but give up after 10 minutes and refund. How do you write it?

Answer: Wait on a condition that is set by an accept signal, with a 10 minute timeout. If the timeout fires first, run the saga's compensations, refund the payment and notify the customer. Both the timer and the signal are recorded in history, so this is correct across crashes.

## Practice

Design exercise, 45 minutes. Design a subscription billing system for a streaming service with 20 million subscribers, built on a durable execution engine. Requirements: each subscriber is billed monthly, failed payments retry three times over a week with notifications, users can cancel or change plan at any time, and the system must survive a full region restart without double-charging. A good answer includes one long-lived workflow per subscription using durable timers and Continue-As-New each billing cycle, signals for cancel and plan change, idempotency keys on every charge, a saga or explicit state for dunning, a plan for deploying code changes to 20 million running workflows using Worker Versioning, and a back-of-envelope estimate of workflow tasks per second on the first of the month. You could do a timed rep on a related problem through Hello Interview's Guided Practice at https://www.hellointerview.com.

Coding lab. Build a toy durable execution engine in Python in about 150 lines. A `run_workflow(fn, workflow_id)` function stores a list of step results in SQLite. A `step(name, callable)` helper returns the stored result if the step already ran, and otherwise runs it and stores it. Finish line: write a test that runs a three-step workflow, kills it with an exception injected after step two, reruns it, and asserts that step one and step two ran exactly once and step three ran once. Then add a test that proves that reading `time.time()` outside a step breaks determinism.

Temporal lab. Using the Temporal Python SDK and a local dev server, write the order saga from this doc. Finish line: start a workflow, kill the worker process during the `assign_rider` activity, start a new worker, and show in the Temporal UI that the workflow completed without charging twice. Then change the workflow code without patching, run the replayer against the saved history, and confirm it fails; add `workflow.patched` and confirm it passes.

Debug this incident. At 9 pm, your LangGraph-based research agent starts sending duplicate Slack messages to customers. It runs with a Postgres checkpointer. Pods were rolled at 8:55 pm. Finish line: write down the chain of causes and a fix. A good answer notices that the Slack send lived in the same node as the LLM call, that the node was interrupted after the send but before its checkpoint write, that resume re-ran the whole node, and fixes it by moving the send into its own node or task with an idempotency key, and by using sync durability for that graph.

## Related docs

- [Idempotency and retries](../data/idempotency_retries.md)
- [Distributed transactions](../data/distributed_transactions.md)
- [Event-driven systems with Kafka](../data/event_driven_kafka.md)
- [Async request patterns](../requests/async_request_patterns.md)
- [Canonical design 4: job scheduler and storage](../designs/canonical_4_scheduler_storage.md)
- [Canonical design 5: payments ledger](../designs/canonical_5_payments_ledger.md)
- [Metastable failures and retry storms](metastable_failures_retry_storms.md)
- [Deterministic simulation testing](deterministic_simulation_testing.md)
- [AI gateways and agent infrastructure](ai_gateways_agent_infrastructure.md)
- [Agent architectures](../../ai/building/agent_architectures.md)
- [Case study: Uber](../case-studies/uber.md)

## Sources

- https://docs.temporal.io/encyclopedia/architecture/temporal-architecture — Temporal docs on frontend, history, matching, worker services and persistence.
- https://github.com/temporalio/temporal/blob/v1.23.1/docs/history-service.md — Temporal server internals: shards, mutable state, transfer and timer queues, transactional outbox.
- https://www.mintlify.com/temporalio/temporal/architecture/matching-service — generated documentation of the Temporal server repo covering sync and async match, partitions and forwarding.
- https://docs.temporal.io/sticky-execution — Temporal docs on sticky execution and the five second sticky timeout.
- https://cdn.jsdelivr.net/npm/@temporalio/core-bridge@1.16.0/sdk-core/arch_docs/sticky_queues.md — Temporal SDK core notes on sticky and non-sticky queues.
- https://docs.temporal.io/workflow-execution/limits — Temporal event history and pending-operation limits.
- https://docs.temporal.io/develop/go/workflows/versioning — Temporal Go SDK patching with GetVersion and non-determinism checks.
- https://temporal.io/blog/ga-worker-versioning-public-preview-upgrade-on-continue-as-new — Worker Versioning GA and Upgrade on Continue-as-New, March 2026.
- https://temporal.io/blog/announcing-openai-agents-sdk-integration — Temporal and OpenAI Agents SDK integration, preview July 2025, GA March 2026.
- https://temporal.io/blog/building-resilient-workflows-from-azure-to-cadence-to-temporal — lineage from SWF to Durable Task Framework to Cadence to Temporal.
- https://www.uber.com/blog/open-source-orchestration-tool-cadence-overview — Uber's overview of Cadence, open-sourced 2017.
- https://aws.amazon.com/blogs/compute/building-fault-tolerant-long-running-application-with-aws-lambda-durable-functions — AWS blog on Lambda durable functions.
- https://aws.amazon.com/about-aws/whats-new/2025/12/lambda-durable-multi-step-applications-ai-workflows — launch announcement, December 2025.
- https://aws.amazon.com/about-aws/whats-new/2026/04/lambda-durable-execution-java-ga/ — Java SDK GA.
- https://aws.amazon.com/about-aws/whats-new/2026/07/lambdadf-dotnet/ — .NET SDK GA.
- https://docs.aws.amazon.com/step-functions/latest/dg/choosing-workflow-type.html — Step Functions Standard versus Express.
- https://learn.microsoft.com/azure/azure-functions/durable/durable-functions-code-constraints — Azure Durable Functions orchestrator code constraints.
- https://www.inngest.com/docs/learn/how-functions-are-executed — how Inngest executes durable functions.
- https://restate.dev/blog/the-anatomy-of-a-durable-execution-stack-from-first-principles/ — Restate's architecture write-up.
- https://www.dbos.dev/blog/why-postgres-durable-execution — DBOS on durable workflows in Postgres.
- https://supabase.com/blog/durable-workflows-in-postgres-dbos — Supabase post on running DBOS.
- https://docs.temporal.io/references/configuration.md — Temporal configuration reference, numHistoryShards.
- https://docs.temporal.io/develop/python/best-practices/python-sdk-sandbox — Temporal Python SDK sandbox.
- https://python.temporal.io/temporalio.workflow._context.html — Python SDK API reference for workflow.now, random, uuid4 and sleep.
- https://docs.langchain.com/oss/python/langgraph/checkpointers — LangGraph checkpointers, durability modes and pending writes.
