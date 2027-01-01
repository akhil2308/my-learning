# The asyncio Event Loop — epoll with a scheduler on top; every failure mode is "someone didn't yield"

**Level 11 · The Race · Session 6 · [INTERVIEW-CRITICAL]**
*Prereq: [fds_sockets_epoll.md](../os/fds_sockets_epoll.md) — this doc assumes you know what `epoll_wait` is.*

## In plain words

The asyncio event loop is one thread that juggles many jobs by never waiting on any single one of them. Each job runs until it has to wait for something slow, like a network reply. At that point it politely steps aside, and the loop runs whichever other job is ready. When the reply arrives, the loop picks the first job back up exactly where it left off. The whole trick only works if every job steps aside when it should. One job that refuses to step aside freezes all the others.

## Why it matters: the problem

Picture a FastAPI service that calls an LLM provider and a Postgres database for every request. Most of each request's life is spent waiting: waiting for the model to stream tokens, waiting for the query to come back. If you gave every request its own thread, a few thousand concurrent requests would mean a few thousand threads, each with its own memory and scheduling cost. The event loop lets one thread keep thousands of those waits in flight at once, because a waiting request costs almost nothing.

Now the failure. Imagine it's 2 a.m. and your p99 latency on a perfectly simple health endpoint triples, while CPU sits at a modest 30 percent. Nothing has crashed. No errors in the logs. What happened is that someone added a synchronous `requests.get` call, or a big `json.loads` on a 50 megabyte payload, inside an `async def` handler. For the whole duration of that call, the loop could not run anything else. Every other request on that worker, the health checks, the websocket pings, the heartbeats, simply waited. This is the number one asyncio failure in production, and it is invisible unless you know its shape.

You meet the event loop everywhere in modern Python backends. Uvicorn runs FastAPI on it, asyncpg talks to Postgres through it, httpx's async client and `redis.asyncio` use it, and LangGraph's async graph execution runs its nodes on it.

## How it works

The loop itself is surprisingly small. Each turn of the loop does three things. First, it runs every callback sitting on its ready queue. Second, it looks at its timer heap, a sorted structure of pending timeouts and sleeps, and works out when the next one is due. Third, it calls `epoll_wait`, the operating system call that sleeps until a socket is ready or that deadline arrives. Then it repeats.

A coroutine is a function that can pause and resume. And `await` on real input or output is the only place a coroutine hands control back to the loop. That is the heart of **cooperative scheduling**: nobody can force a coroutine to pause. It has to choose to.

Let's follow one line from start to finish. Inside a FastAPI handler you write `results = await asyncio.gather(fetch(a), fetch(b))`.

Step one. Calling `fetch(a)` does not run anything. It returns a coroutine object, which is a paused function that has not even started. If you forget to `await` it, nothing ever runs, and Python warns you that the "coroutine was never awaited". Then `gather` wraps both coroutines into Tasks. A Task is a scheduling unit: a coroutine plus a callback registered on the loop's ready queue.

Step two. The loop runs task A's callback. The coroutine executes until `await client.get(...)` reaches a socket read that would block. The httpx and asyncio machinery has set that socket to non-blocking mode. It registers the socket's file descriptor with the loop's selector, which on Linux is an `epoll_ctl ADD` call, and attaches "resume task A" as the callback. Then the coroutine suspends, which under the hood is a `yield` that travels all the way up the call stack. The cost is roughly that of a function call. No new thread, and no system call beyond the epoll registration.

Step three. The loop runs task B the same way. Now both requests are in flight, both tasks are suspended, and the ready queue is empty.

Step four. The loop computes the nearest timer deadline from the heap, and parks in `epoll_wait`. This is the only place a healthy loop ever blocks. While it waits there, the thread is off the operating system's run queue, using no CPU.

Step five. Response bytes for B arrive first. The kernel buffers them, `epoll_wait` returns with B's file descriptor, and the loop schedules "resume task B". The coroutine continues from the exact `await` expression where it paused, parses the response and finishes. Its result is stored, and `gather` counts one of its two tasks as done.

Step six. The same happens for A. Now `gather` is complete, so the handler's own task goes back on the ready queue, and the line after your `await` runs. Two network waits overlapped on one thread. That, and only that, is the win.

*Pause here: did `async` make either request faster?*

No. Each request took exactly as long as before. What changed is that their waiting overlapped. `async` on its own makes nothing faster and nothing concurrent. Concurrency comes from creating multiple tasks, with `gather` or a `TaskGroup`, so that their waits can overlap.

Step seven is the failure mode. Replace one `await` with `time.sleep(0.2)`, or with heavy CPU parsing. The coroutine never suspends, so step four never happens. Every other task, including heartbeats, other requests and websocket pings, waits the full 200 milliseconds. Multiply that by your concurrency and the p99 detonates while the CPU graph looks calm. Nothing crashes; everything is just late. That is the worst kind of failure, because nothing alerts on it.

Step eight is detection. In debug mode the loop timestamps every callback. Anything that runs longer than `loop.slow_callback_duration`, which defaults to 100 milliseconds, gets logged as `Executing <Task ...> took 0.213 seconds`. In production, `py-spy dump` shows you what the loop thread is doing right now. If it is stuck inside your JSON parse instead of sitting in `epoll_wait`, you have your diagnosis instantly.

Step nine is the fix ladder, best option first. Use a truly async library if one exists. Otherwise wrap the blocking call in `asyncio.to_thread`. For CPU work you can't move, chunk it and call `await asyncio.sleep(0)` every so often, which is crude but honest. And for heavy work, the best move is to take it out of the request path entirely, onto a worker queue.

## The mental model

Think of a single waiter in a busy restaurant. The waiter takes table one's order, hands it to the kitchen, and immediately moves to table two instead of standing at the kitchen door. When a dish comes up, the kitchen rings a bell, and the waiter carries it to the right table. One waiter can serve twenty tables, because most of a table's time is spent waiting for food.

Here is how the pieces map. The waiter is the event loop thread. Each table is a task. Placing an order and walking away is `await` on a network call. The kitchen bell is `epoll_wait` returning a ready file descriptor. The waiter's notepad of "check on table five in ten minutes" is the timer heap. And the list of tables that need attention right now is the ready queue.

Now the failure in the same picture. One table asks the waiter to stand there and fold two hundred napkins. While the waiter folds, nobody else gets served, the bell rings unanswered, and every table's evening gets worse. That is a blocking call inside a coroutine. The fix, `asyncio.to_thread`, is like calling over a helper from the back to fold the napkins, so the waiter can keep moving.

Where the analogy breaks: a real waiter would notice the problem and walk away from the napkins. The event loop cannot. There is no preemption, no supervisor that interrupts a coroutine that has run too long. The loop trusts every task completely.

The diagram below shows one iteration of the loop on its single thread. Read it as a cycle: run every callback on the ready queue, check the timer heap for the next deadline, wait in `epoll_wait` with that deadline as the timeout, and when a file descriptor becomes ready or a timer fires, mark the waiting tasks as ready and go round again. Beside the loop are three tasks. Task A is suspended waiting for socket 5 to become readable, and epoll wakes it. Task B is suspended on a one-second sleep, and the timer heap wakes it. Task C is running `json.loads` on 50 megabytes with no `await`, so it holds the loop and nobody else runs. No await means no yield.

```mermaid
flowchart TD
    subgraph loop ["One iteration of the loop (one thread)"]
        READY["run every callback\non the ready queue"] --> TIMERS["check timer heap:\nnext deadline?"]
        TIMERS --> EPOLL["epoll_wait(timeout =\nnext deadline)"]
        EPOLL -- "fd ready / timer due" --> WAKE["mark waiting tasks\nready (schedule callbacks)"]
        WAKE --> READY
    end
    subgraph tasks ["Tasks (coroutines wrapped for scheduling)"]
        T1["task A: await sock.read()\n→ suspended on fd 5"]
        T2["task B: await sleep(1)\n→ suspended on timer"]
        T3["task C: json.loads(50MB)\n→ 🔥 holds the loop, nobody runs"]
    end
    EPOLL -. "fd 5 readable" .-> T1
    TIMERS -. "1s elapsed" .-> T2
    T3 == "no await = no yield" ==> READY
```

## The types, from simple to deep

### Plain sequential await

The simplest form is `a = await fetch(a)` followed by `b = await fetch(b)`. You reach for it when the second step genuinely depends on the first. It gives you no concurrency inside this request: the second fetch doesn't start until the first finishes. The loop can still serve other requests while you wait, but your own two waits do not overlap. This is the most common reason someone "async-ified" a service and saw no change in throughput.

### gather and TaskGroup: overlapping waits

When you have several independent waits, wrap them as tasks so they run together. `asyncio.gather(...)` takes coroutines, turns them into tasks, and returns all their results. `asyncio.TaskGroup`, added in Python 3.11, does the same with a stricter contract, which we'll get to shortly. Either way, the total time becomes roughly the slowest wait instead of the sum of all of them.

*Pause here: what happens if you `gather` over a list of ten thousand URLs?*

You open ten thousand outbound calls at once. Your dependency rate-limits you or falls over, you retry, and you've built a self-inflicted retry storm. So **cap your concurrency at creation time**. Put an `asyncio.Semaphore(n)` around the outbound call inside a `TaskGroup`, so at most n calls are in flight.

### create_task: fire and forget, with footguns

`asyncio.create_task(do_thing())` schedules a coroutine and returns immediately without waiting. You'd reach for it for background work that shouldn't hold up the response. It has two sharp edges. First, the event loop keeps only a weak reference to tasks, meaning a reference that doesn't keep the object alive. If your code doesn't hold a reference either, the task can be garbage-collected in the middle of running. Second, if the task raises, the exception goes nowhere until teardown, when you get a log line saying "exception was never retrieved". Correct use needs a kept reference, for example in a set, plus a done-callback that removes it and logs errors. Most code has neither.

### Structured concurrency with TaskGroup

Structured concurrency means tasks live inside a clearly scoped block and cannot outlive it. That is what `TaskGroup` gives you. If one task in the group fails, the group cancels its siblings and re-raises the error when the block exits. No orphans, no swallowed exceptions. Prefer `TaskGroup` over bare `create_task` whenever the work belongs to a request or another clear scope.

### Escape hatches for blocking work

When you must call something blocking, such as an old SDK or a synchronous database driver, move it off the loop. `await asyncio.to_thread(fn)`, or the older `await loop.run_in_executor(None, fn)`, runs the function in a thread pool while the loop keeps spinning. The blocking call parks a pool thread instead of the loop. Pure-Python CPU work in that pool still competes for the Global Interpreter Lock, or GIL, so truly heavy CPU work belongs in a process pool or a worker queue.

### How async database drivers work on one thread

Libraries like asyncpg use non-blocking sockets plus a state machine that knows the database's wire protocol. They send the query, suspend on the socket's file descriptor, and resume when it is readable. One thread can have many queries in flight. But the connection pool size still caps how many queries really run at the database at once, which is where pgbouncer comes in ([db/postgres_internals_4_replication.md](../../db/postgres_internals_4_replication.md)).

### The debug kit

These are the tools to know cold. Setting the environment variable `PYTHONASYNCIODEBUG=1` turns on debug mode. `loop.slow_callback_duration` sets the threshold for the "took too long" log, with a default of 100 milliseconds. `py-spy dump` shows where every thread is stuck right now, on a live process, without restarting it. And the "coroutine was never awaited" warning means you created a coroutine and never ran it.

## Opinions worth having

**The event loop is a service-level agreement you sign, not a speedup you receive.** You promise that every callback finishes in single-digit milliseconds. In return, the loop promises to multiplex thousands of connections. Break your half and the whole worker degrades. This framing is the right one-liner for an interview.

**`asyncio.to_thread` is not defeat.** A service that is 95 percent async with three legacy blocking calls wrapped in threads is production-correct. Purism, as in "let's rewrite the SDK to be async", is how deadlines die.

**Cap concurrency where you create tasks.** Use a `TaskGroup` plus `asyncio.Semaphore(n)` around outbound calls. An unbounded `gather` is a retry storm aimed at your own dependencies.

**Prefer structured concurrency over bare `create_task`.** Orphaned tasks swallow exceptions and leak. `TaskGroup` cancels siblings on failure and re-raises. Bare `create_task` needs a kept reference and a done-callback, and most code has neither.

**Know where async is the wrong tool.** CPU-bound services. Request concurrency under about 50 with blocking libraries, where a thread pool with plain `def` handlers is simpler. And any team that won't police blocking calls, because the discipline cost is real ([python_performance_model.md](../machine/python_performance_model.md)).

## Interview questions

**"How does asyncio work under the hood?"**
Coroutines suspend at `await`. The loop is a ready queue, a timer heap and an `epoll_wait` call, turning in a cycle. Tie it to epoll explicitly and say "the loop blocks in exactly one place". That sentence is the senior tell.

**"What happens if a coroutine blocks the loop, and how do you find it in production?"**
Everything on that worker stalls. You see a p99 cliff while CPU stays modest. You find it with `py-spy dump`, where the loop thread is not in `epoll_wait`, and with the debug-mode slow-callback logs. You fix it with an async library, with `to_thread`, or by offloading the work.

**"What's the difference between await, gather and create_task?"**
Sequential `await` gives no concurrency. `gather` or a `TaskGroup` overlaps the waits. `create_task` is fire-and-forget with footguns: swallowed exceptions, and garbage collection of tasks nobody references. Recommend `TaskGroup` and say why: it cancels siblings and re-raises.

**"How do async database connections work if there's only one thread?"**
Non-blocking sockets plus protocol state machines, as in asyncpg. Send the query, suspend on the file descriptor, resume when it's ready. One thread, many in-flight queries. But the pool size still caps real concurrency at the database, which ties into pgbouncer ([db/postgres_internals_4_replication.md](../../db/postgres_internals_4_replication.md)).

**"When would you NOT use asyncio?"**
CPU-bound work, low concurrency, blocking-only dependencies, or mixed teams without loop discipline. Saying "async is for overlapping many waits, and we didn't have many waits" is a strong senior answer.

## Practice rep

Time box: 60 minutes, pass or fail.

Build `loop_forensics.py`: a minimal aiohttp or FastAPI app with three endpoints. `/healthy` does `await asyncio.sleep(0.05)`. `/blocking` does `time.sleep(0.5)`, deliberately. `/fixed` does the same sleep through `asyncio.to_thread`.

1. Load `/healthy` with 20 concurrent requests, using an asyncio client script or `hey`, and record the p50 and p99 baseline.
2. While that load runs, hit `/blocking` three times. Record what happens to the p99 of `/healthy`. Capture a `py-spy dump` during the stall that shows the loop inside `time.sleep`.
3. Enable debug mode with `PYTHONASYNCIODEBUG=1` and capture the `Executing ... took 0.5 seconds` log line.
4. Repeat step 2 against `/fixed`, and show that the p99 of `/healthy` is unaffected.

**Pass:** all four artifacts are in the file's docstring. That means the baseline numbers, the poisoned p99, which must show roughly 500 milliseconds of contamination, the py-spy and debug-log evidence, and the fixed run. Plus a three-sentence incident-report paragraph you could paste in Slack.

**Fail:** any artifact is missing, or the incident paragraph doesn't explain why unrelated requests slowed down.

## Self-check

Five questions, answers at the bottom.

1. Name the only place a healthy event loop blocks, and what it's waiting on.
2. Why does one 200 millisecond CPU callback hurt the p99 of unrelated endpoints?
3. What's wrong with `asyncio.create_task(do_thing())` as fire-and-forget, with no reference kept?
4. A developer "async-ified" a service and throughput didn't change. Give the two most likely reasons.
5. Your async service's p99 spikes but CPU is at 30 percent. What's your first diagnostic command, and what distinguishes the two likely verdicts?

---

<details><summary>Answers</summary>

1. In `epoll_wait`, through the selector, waiting for a file descriptor to become ready or for the next timer deadline. Everything else must be non-blocking.
2. Because scheduling is cooperative. While that callback runs, the loop can't dispatch anything, so every suspended task's resumption is delayed by the full 200 milliseconds, whatever endpoint it belongs to.
3. The task can be garbage-collected mid-flight, because the loop holds only a weak reference to it. And its exceptions vanish until teardown logs "exception was never retrieved". Use a `TaskGroup`, or keep a reference plus a done-callback.
4. First, the waits never overlapped: the code still awaits sequentially instead of using `gather` or a `TaskGroup`. Second, a blocking call inside the chain means it was never really async. Or the bottleneck was CPU or a downstream service all along.
5. Run `py-spy dump` on the worker. If the loop thread is parked in `epoll_wait`, the slowness is downstream, in the database or an upstream API. If the loop thread is inside your own Python frame, such as a parse, a sleep or a sync client, it's a blocked-loop bug. Fix it with an async library or `to_thread`.

</details>
