# Python Performance Model — name the bottleneck first; picking the concurrency tool is a lookup table, not an art

**Level 7 · The Interpreter · Session 2 · [INTERVIEW-CRITICAL]**

## In plain words

When Python code is slow, it's slow for one of two reasons. Either it's waiting on something outside, like a network call or a disk, or it's busy computing. Those two problems need completely different fixes. Python gives you three tools, asyncio, threads and processes, and each one only helps with one kind of slowness. So the real skill isn't knowing the tools. It's measuring first, naming which kind of slow you have, and then the right tool is almost a lookup.

## Why it matters: the problem

Picture a FastAPI service that fronts an internal LLM gateway. Someone writes an endpoint as `async def`, because async sounds fast, and inside it calls `requests.get()` to fetch a document before sending it to the model. Under light traffic it's fine. Then traffic grows, and p99 latency jumps from 50 milliseconds to several seconds across every endpoint on that worker, even ones that never call `requests`. CPU looks unremarkable. The team's first instinct is to add replicas in Kubernetes, which costs money and barely helps.

The opposite mistake is just as common. A team has a CPU-heavy step, parsing a 50 megabyte JSON or scoring results in pure Python, and they wrap it in threads or asyncio and see nothing improve.

Both come from choosing a tool before naming the bottleneck. This framework shows up constantly in senior interviews, usually as "asyncio versus threads versus multiprocessing, when?" and "our async service has terrible p99, debug it."

## How it works

Two questions decide everything. **First: is it I/O-bound or CPU-bound?** I/O-bound means the time goes to waiting on the network or disk. CPU-bound means the time goes to computing. **Second: does the hot code hold the Global Interpreter Lock, or GIL?** Pure-Python code holds it the whole time. Many C libraries release it while they work. Answer those two and the tool picks itself.

Let's trace one FastAPI worker under load, with an endpoint written as `async def` but calling the blocking `requests.get()`.

Request A arrives, and the event loop runs your coroutine. It hits `requests.get()`, which is a **blocking socket read that never yields to the loop**. The loop is now a spectator. It can't schedule anything else.

Requests B through Z arrive. Uvicorn's loop can't run their handlers, so they queue. p99 explodes from 50 milliseconds to seconds. One bad call froze the whole worker. The loop-side mechanics are in [asyncio_event_loop.md](../concurrency/asyncio_event_loop.md).

Now write the same endpoint as a plain sync `def`. Starlette, the framework under FastAPI, runs sync endpoints in a **thread pool**, with 40 threads by default. Each blocking call parks one thread, and the GIL is released during the system call, so 40 requests proceed concurrently. Not glamorous, but correct.

Now write it as `async def` with `httpx.AsyncClient`. The read becomes an `await`, so the coroutine suspends and the loop runs other handlers. When epoll reports the socket is ready, the coroutine resumes. That's thousands of concurrent waits on one thread.

*Pause here: which of those three versions is wrong, and which two are right?*

Only the first is wrong: async on the outside, blocking on the inside. The sync `def` version and the fully async version are both correct. They just scale differently: the thread pool caps out around its thread count, while the async version can hold thousands of waits.

Now the CPU-bound case. Say the handler parses a 50 megabyte JSON. Asyncio does nothing for this. The parse holds the GIL and the loop for its full duration. A `ProcessPoolExecutor` moves it to another process, which has its own GIL and can use its own core, at the cost of pickling the payload across, which means serialising it to bytes and back. If the work were NumPy or Polars instead, the C code would release the GIL, and a plain thread pool would be enough, with no pickling tax.

The step that comes before all of this is profiling. `py-spy dump --pid <worker>` shows where every thread is stuck right now. `py-spy top` samples the live process with no code changes. For scripts, use `cProfile` with `snakeviz` to visualise the result. **Profile before choosing.** The bottleneck in your head is wrong more often than not. The rule: no concurrency decision without a flame graph or a top-functions table in hand.

## The mental model

Think of a restaurant kitchen, and how you'd speed it up.

If dishes are slow because cooks are standing around waiting for the oven, the delivery van or the supplier to call back, that's I/O-bound. You don't need more cooks. You need cooks who start the next dish while waiting. One very organised cook who never stands idle is asyncio. A team of a few cooks who each wait on their own oven is a thread pool.

If dishes are slow because there's a mountain of chopping to do, that's CPU-bound. A cook who juggles tasks doesn't help; the chopping still has to happen. You need more pairs of hands working at the same time, which is processes. Or a food processor, which is NumPy: a machine that does the chopping far faster than any cook.

The GIL is the rule that only one cook may use the kitchen's one knife at a time. Cooks waiting on ovens don't need the knife, so a team of waiting cooks works fine. But a team of chopping cooks just queues for the knife. The food processor brings its own blades, which is why threads running NumPy can work in parallel. Processes are separate kitchens, each with its own knife, but you pay to carry ingredients between kitchens, which is pickling.

Where the analogy breaks: in a real kitchen, one cook freezing in place doesn't stop the others. In asyncio there's only one cook, so a single blocking call stops the whole kitchen.

The diagram below is the decision tree. Start from slow code that you have profiled, not guessed. First question: where does the time go? If it's waiting on network or disk, ask how many concurrent operations you have. Hundreds or more points to asyncio, which needs async libraries end to end. Dozens, or a library that's blocking-only, points to threads with a `ThreadPoolExecutor`. If the time goes to burning CPU, ask whether the hot loop is pure Python. If yes, use processes with a `ProcessPoolExecutor`. If it's NumPy, Polars, crypto or compression, threads are fine, because the C code released the GIL. And if it must stay fast on a single node, rewrite the hot loop in NumPy, Cython or a Rust extension.

```mermaid
flowchart TD
    START["Slow code (profiled, not guessed)"] --> Q1{"Where does time go?"}
    Q1 -- "waiting on network/disk" --> Q2{"How many concurrent\noperations?"}
    Q2 -- "hundreds+" --> A["asyncio\n(needs async libs end-to-end)"]
    Q2 -- "dozens, or lib is\nblocking-only" --> B["threads\n(ThreadPoolExecutor)"]
    Q1 -- "burning CPU" --> Q3{"Is the hot loop\npure Python?"}
    Q3 -- "yes" --> C["processes\n(ProcessPoolExecutor)"]
    Q3 -- "no — numpy/polars/\ncrypto/compression" --> D["threads are fine —\nC code released the GIL"]
    Q3 -- "and it must stay\nsingle-node fast" --> E["rewrite hot loop:\nnumpy / Cython / Rust ext"]
```

## The types, from simple to deep

### Profiling: the step before any tool

You reach for a profiler before anything else. `py-spy top --pid` on a live process shows which functions are hot right now, and `py-spy dump` shows where each thread is stuck. Both attach to a running process without code changes or a restart. For scripts, `cProfile` gives you a function-level breakdown, and `snakeviz` draws it.

### Concurrency versus parallelism

These two words are easy to blur. **Concurrency** is structure: many things in progress at once, possibly on one core. Asyncio is concurrency. **Parallelism** is simultaneous execution, which needs multiple cores. Processes give you that. Asyncio gives you ten thousand concurrent waits on one core, and zero extra compute. Threads in Python always give you concurrency, but parallelism only while the GIL is released.

### Threads: the underrated default for modest I/O

You reach for threads when you're I/O-bound with dozens of concurrent operations, or when your library is blocking-only. Examples are sync SQLAlchemy, boto3, or an old vendor SDK. For "call 30 slow APIs" or GIL-releasing numeric work, a `ThreadPoolExecutor` is about five lines and correct. In FastAPI, plain `def` endpoints already run in a thread pool, which makes them the honest choice whenever the call chain has any blocking dependency.

### Asyncio: for hundreds or thousands of waits

You reach for asyncio when concurrency runs into the hundreds or more, or you need websockets or streaming. The catch is that it needs async libraries end to end: asyncpg or async SQLAlchemy for Postgres, httpx for HTTP, and `redis.asyncio` for Redis. One blocking call inside `async def` freezes every request on that worker.

### Processes: for pure-Python CPU work

You reach for processes when the hot loop is pure Python and genuinely CPU-bound. A `ProcessPoolExecutor` gives each worker its own interpreter and its own GIL, so you get real parallelism. **But processes are a tax, not a triumph.** You pay to pickle arguments and results, there's no shared memory by default, there's startup cost, and forking with open database connections is a landmine. Copy-on-write also breaks down, because refcount writes touch every object you read, which dirties its memory page and forces a copy.

*Pause here: your process pool version is three times slower than serial for many tiny tasks. Why?*

Because the per-task pickling, inter-process communication and scheduling overhead is bigger than the work itself. Batch the work into chunks big enough to amortise the tax, or stay serial.

### GIL-releasing libraries: threads become parallel

NumPy, Polars, and most crypto and compression libraries do their heavy work in C and release the GIL while they do. That means a thread pool running NumPy matrix multiplications can use four cores with four threads, with no pickling. A pure-Python loop holds the GIL for every bytecode, so the same threads get no parallelism. This is the senior signal in the "when do I use threads" answer.

### Rewriting the hot loop

When it has to stay fast on a single node, move the hot loop out of Python: vectorise with NumPy, or write it in Cython or a Rust extension. **The best optimisation is usually not concurrency at all.** A better query, a cache, or NumPy-ifying a loop gives you 10 to 100 times, which beats "4 cores means 4 times" every time.

### What's on the horizon

Sub-interpreters, from Python Enhancement Proposal 734, and free-threaded builds are eroding the rule "CPU-bound means processes". Python 3.14 added sub-interpreters to the standard library and made the free-threaded build officially supported, though still opt-in. Watch them, but don't build production advice on them yet in 2026.

Quick reference:

| Situation | Tool |
|---|---|
| I/O-bound, hundreds+ of concurrent waits | asyncio |
| I/O-bound, dozens, or blocking-only library | threads |
| CPU-bound, pure Python | processes |
| CPU-bound, numpy / polars / C extension | threads (GIL released) |

## Opinions worth having

**Default FastAPI stance: `async def` only when the whole call chain is async.** That means asyncpg or async SQLAlchemy, httpx, and `redis.asyncio`. One stray blocking call in an async context is worse than an all-sync service. Sync degrades linearly; a blocked loop degrades catastrophically.

**Threads are underrated in Python.** For "call 30 slow APIs" or GIL-releasing numeric work, `ThreadPoolExecutor` is five lines and correct. Reach for asyncio when concurrency is in the hundreds or more, or you need websockets or streaming.

**Processes are a tax, not a triumph.** Pickling costs, no shared memory by default, and fork-safety landmines with open connections. Pay it only for pure-Python CPU work you can't push into a library.

**The best optimisation is usually not concurrency.** It's a better query, a cache, or NumPy-ifying a loop. Ten to 100 times beats "4 cores equals 4 times" every time.

**Know where this breaks.** Sub-interpreters and free-threaded builds are eroding "CPU means processes". Watch, but don't build production advice on them in 2026.

## Interview questions

**"asyncio versus threads versus multiprocessing: when?"**
Give the two-question framework: is it I/O or CPU, and is the GIL held or released? Then give the table. The senior signal is mentioning GIL-releasing C extensions as the reason threads work for NumPy-heavy loads.

**"Your async FastAPI service has terrible p99 under load. Debug it."**
Suspect a blocked loop. Run `py-spy dump` on the worker and look for sync database or HTTP calls inside `async def`. Confirm with `loop.slow_callback_duration` in debug mode. Fix it with an async driver, or move the endpoint to `def`, or use `run_in_executor`.

**"Why is multiprocessing sometimes slower?"**
Pickling and inter-process communication overhead dominates small tasks. There's startup cost. And copy-on-write breaks under refcount writes, because touching an object dirties its page. Batch the work into chunks that amortise the tax.

**"How would you make this CPU-heavy endpoint scale?"**
Give the ladder: profile, then fix the algorithm, then vectorise or use a library, then offload to a worker queue, because you shouldn't do 30 seconds of CPU inside a request at all, and only then scale horizontally. Naming the queue offload before "more cores" is the senior answer.

**"Concurrency versus parallelism?"**
Concurrency is structure: many pending things, possibly on one core, like asyncio. Parallelism is simultaneous execution, which needs multiple cores, like processes. Threads in Python give concurrency always, and parallelism only while the GIL is released.

## Practice rep

Time box: 60 minutes, pass or fail. You get three workloads. Implement each three ways, with 4 threads, with 4 processes, and with asyncio where it applies, and measure wall time.

1. **CPU:** `sum(i*i for i in range(20_000_000))`, split into 4 chunks.
2. **I/O:** fetch `https://httpbin.org/delay/1` 20 times. Or use a local asyncio server with `sleep(1)` to dodge flaky networks.
3. **Numeric:** a NumPy matrix multiplication of two 2000 by 2000 arrays, 8 times.

Before running, write a predicted ranking for each workload. Record the results in a three-by-three table in the script's docstring.

**Pass:** all 9 measurements are recorded. At least one workload shows a fivefold or better improvement over its worst strategy. Your one-line "why" per row correctly uses GIL-held, versus GIL-released, versus event-loop reasoning. And at least 7 of your 9 predictions are directionally right.

**Fail:** any cell is empty, or a "why" that doesn't survive [cpython_internals.md](cpython_internals.md).

## Self-check

Five questions, answers at the bottom.

1. A teammate adds `async` to every function "for speed". What actually improved?
2. Why do threads give real parallelism for a NumPy matrix multiplication but not for a pure-Python loop?
3. Your `ProcessPoolExecutor` version is three times slower than serial for many tiny tasks. Why?
4. When is a sync `def` FastAPI endpoint the better engineering choice than `async def`?
5. What tool tells you where a live, misbehaving production worker is spending its time, without redeploying?

---

<details><summary>Answers</summary>

1. Likely nothing, and possibly it got worse. `async` without awaiting truly async I/O adds overhead and the risk of blocking the loop. Speed comes from overlapping waits or adding cores, not from the keyword.
2. NumPy's C kernels release the GIL for the duration of the computation, so 4 threads use 4 cores. A pure-Python loop holds the GIL for every bytecode instruction.
3. Per-task pickling, inter-process communication and scheduling overhead exceed the work itself. Fix it by chunking tasks, or stay serial.
4. When the call chain has any blocking dependency, like sync SQLAlchemy, boto3 or an old SDK. The thread pool absorbs the blocking safely, whereas one blocking call in `async def` stalls every request on the worker.
5. `py-spy`, with `top` or `dump`. It's a sampling profiler that attaches to a running process ID, with no code change and no restart.

</details>
