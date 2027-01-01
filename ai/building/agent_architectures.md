# Agent Architectures

How much of your program's control flow should the model decide? The honest answer is: as little as gets the job done.

---

## In plain words

An agent is a language model with tools, running in a loop, where the model's own answers decide what happens next. A normal program follows the path you wrote; an agent picks its path as it goes. Choosing an architecture means deciding how many of those decisions you hand to the model and how many you keep in plain code. Each one you hand over buys flexibility and costs reliability.

## Why it matters: the problem

Picture a support-ticket flow behind a FastAPI endpoint: pull the customer from Postgres, draft a reply, check it against policy. A team builds it as one big LangGraph agent with ten tools and says "handle the ticket." The demo is brilliant. In production, tickets go sideways: wrong customer looked up, policy check skipped, the same tool called five times in a row.

The problem is arithmetic. **Every step the model decides is a step that can go wrong, and those risks multiply.** If each step works 95 percent of the time, a ten-step task succeeds only about 60 percent of the time, because 0.95 multiplied by itself ten times is roughly 0.6.

So the guiding rule for this whole topic is: **use the least agency that solves the problem.** Every step of model-decided control flow is a reliability tax.

*Pause here: if 95 percent per step gives you 60 percent per task, what are your three ways to raise the task number?*

You can take fewer steps, which usually means better tools rather than more steps. You can make each step more reliable, with validation and retries. Or you can make failures recoverable, with checkpoints and replanning. This arithmetic should drive architecture more than any pattern's elegance.

## How it works

Let's follow one task through a basic tool-loop agent: "Refund order 4512 if it arrived damaged."

The model reads the request and its tool list, and asks to call `get_order`. Your code runs it against Postgres and puts the result back into the conversation. The model sees a damage report and asks to call `issue_refund`. Your code checks the action is allowed, maybe pauses for human approval, runs it, and returns the result. The model writes a final answer, and the loop stops.

Around that loop you owned three things: an iteration cap, a path for tool errors to flow back so the model can react, and a clear rule for when the task is done. Without them, you have an infinite loop with a credit card.

As a fixed workflow, the same task is: code fetches the order, one model call classifies "damaged or not," code refunds if yes. One decision belongs to the model, and every step is testable on its own.

## The mental model

Think of a restaurant kitchen.

A **fixed workflow** is a set menu: the recipe card fixes the order. A **router** is the host who picks your section; after that it runs to script. A **tool-loop agent** is a chef cooking to order, tasting after each step. A **planner** writes the full prep list first, then works through it. A **multi-agent supervisor** is a head chef calling orders to stations, each with its own tools and counter space, seeing finished plates rather than every pan.

The recipe card is your graph, tasting is the model reading tool results, counter space is each agent's context window, and the ticket to a station is the handoff message.

Where it breaks: a real station chef remembers what the head chef meant last week. A worker agent knows only what's on its ticket, which is why handoffs matter so much.

The spectrum below runs left to right, from fixed pipelines, deterministic and testable, through routers, tool loops and planners, to multi-agent systems, the most flexible and where errors compound most.

```
Workflow (fixed pipeline)  →  Router  →  Tool-loop agent (ReAct)  →  Planner  →  Multi-agent
   deterministic, testable  ────────────────────────────────→   flexible, compounding error
```

## The types, from simple to deep

### Workflow, or chain

Model calls wired into a fixed directed acyclic graph, or DAG, meaning a flow chart with no loops: extract, transform, draft, check. It isn't really an agent, and it's often the right answer: predictable, cheap, and evaluable step by step.

### Router

One model call classifies the request, and ordinary code dispatches it to the right handler. The model gets exactly one decision.

### ReAct-style tool loop

ReAct stands for "reason and act." Think, call a tool, observe, repeat until done. This is the workhorse, and it needs the three guards from the refund example: iteration caps, tool-error feedback into context, and termination criteria.

### Plan-then-execute

A planner writes a step list and an executor runs it, optionally replanning on failure. Better for long tasks, because the plan anchors against drift. Worse when early steps invalidate the plan.

### Reflection, or critic

Generate, critique, revise. The critic can be the same model, a second model, or tests. It's a cheap quality win wherever a verifier exists; code plus tests is the ideal case.

### Multi-agent: supervisor and workers

One orchestrator breaks the task down and routes pieces to specialist workers. Each worker has its own prompt, its own tools and, crucially, **its own context window**.

When it earns its complexity, it does so for four reasons. First, context isolation: workers don't drown in each other's transcripts, and the supervisor sees distilled results rather than raw noise (see `../emerging/context_engineering.md`). Second, least-privilege tools per worker, so the worker that reads email can't also delete records (see `../llm_agent_security.md`). Third, focused prompts: a specialist with ten rules beats a generalist with fifty, because of instruction dilution, where rules buried in a long prompt quietly get ignored. Fourth, per-node model routing, so narrow workers can run on small, cheap models (see `../inference/cost_engineering.md`).

The costs, learned the hard way in the SupervisorNode debugging history, are just as real.

Handoffs are lossy. The supervisor's task description to a worker, and the worker's summary back, are both compression steps. **Under-specified handoffs are the number one multi-agent bug.** The fix is to pass structured state, meaning schemas, across the edges of the graph, not free prose.

Debugging spans agents. Without per-node tracing that shares one task or trace ID (see `../quality/llm_observability.md`), every failure becomes archaeology.

Supervisors can loop, re-delegating a failing subtask forever. You need a retry budget per worker and an escalation path to a human.

And peer-to-peer swarms, where agents talk to each other with no supervisor, demo well and debug terribly. Prefer hierarchy.

*Pause here: a worker returns "Done, looks fine." Why is that a bad handoff?*

The supervisor can't check anything in it. A schema with status, records changed and errors can be validated and acted on. Prose can only be trusted.

### State management: the LangGraph lessons

**The graph state is an API.** Define its schema on purpose: what is shared across nodes and what is private to one node. Use reducers, which are the functions that merge concurrent writes to the same key. And don't let every node dump prose into one shared `messages` list.

Scope internal chatter. A worker's internal tool loop should not persist into the durable conversation state. Your checkpointer context-leakage bug, where internal node messages survived across turns, is the canonical instance. Write to the checkpointer deliberately, curating what persists, and treat everything else as scratch.

Imagine it's 2 a.m. and a user says the assistant keeps answering yesterday's question. You find a worker's internal "let me search again" messages from the last turn sitting in thread state. The model is reading its own old scratch notes as conversation. That's an unscoped state schema.

Checkpointing is agent durability. Persisting state per thread gives you resume after a crash, human-in-the-loop interrupts, and time-travel debugging, where you replay from an earlier checkpoint. It's the same thinking as `../../system-design/data/distributed_transactions.md`: idempotent nodes and replayable steps.

For memory that lasts beyond a single thread, see `agent_memory.md`.

### Design checklist

- [ ] Could a workflow or router do this? Start there, and add agency only on demonstrated need.
- [ ] Per-step success is measured, and iteration and recursion caps are set.
- [ ] Tool results are truncated or structured before they enter state.
- [ ] Handoffs are schemas, and state scope, shared versus scratch, is explicit.
- [ ] Consequential actions have human-in-the-loop gates, and checkpoints enable resume.
- [ ] Evals run at the task level AND the step level (see `../quality/evals.md`).

## Practice rep (60 min, pass/fail) — Session 32 [INTERVIEW-CRITICAL]

**Narrate your supervisor-orchestration design versus the alternatives: 10 minutes, recorded, twice.** The cold prompt is: "Walk me through a multi-agent system you built and why it's shaped that way."

Your answer must contain five things. Open with the guarantee first: the system is durable, auditable and budget-bounded (see `../../system-design/designs/ai_system_design_stories.md`). Explain why supervisor and worker beat both a single ReAct loop and a fixed pipeline, naming what each alternative would have cost you. Cover the state and checkpointing decision. Explain how worker output is treated as untrusted input. And tell ONE scar: a decision that bit you, plus your new default. That maps to a slot in `../../interview/star_story_bank.md`.

**Pass:** both recordings are 11 minutes or under; the alternatives are named with concrete costs, not "it's more flexible"; the untrusted-worker-output point is present; and there is exactly one scar with a changed default.

**Fail:** more than 90 seconds of project biography before you reach a decision, or "supervisor because it's best practice" with no comparison to alternatives.

## Related

- `tool_use.md`, `agent_memory.md`, `../emerging/context_engineering.md`, `../llm_agent_security.md`
