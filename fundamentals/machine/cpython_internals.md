# CPython Internals — Python never runs your code; a C program runs a bytecode VM, and the GIL exists to protect its refcounts

**Level 7 · The Interpreter · Session 1 · [INTERVIEW-CRITICAL]**

## In plain words

When you run a Python file, your code isn't executed directly. First it's translated into a simpler list of instructions called bytecode. Then a large program written in C, which is CPython, reads those instructions one at a time and carries them out. Every value you create lives in memory as an object that keeps a count of how many things point at it, and it's thrown away the moment that count reaches zero. To keep those counts from getting corrupted, CPython has one big lock, the Global Interpreter Lock, or GIL, that lets only one thread run Python code at a time.

## Why it matters: the problem

Most Python performance and concurrency confusion traces back to not knowing this layer. Here are three situations you will meet.

Your team adds threads to a CPU-heavy feature extraction step in a FastAPI service and it gets no faster, maybe slower. Meanwhile a scraper that calls 50 URLs with threads gets a fivefold speedup. Same language, same threads. The difference is whether the threads are waiting on the network or burning CPU in Python bytecode.

Or a Celery-style worker processes a huge batch, and afterwards its memory, as reported by Kubernetes, stays at 2 gigabytes. Someone files a memory-leak ticket. It probably isn't a leak.

Or two threads increment a shared counter and lose updates, and someone says "but the GIL should prevent that". It doesn't.

Each of these has a one-sentence answer once you know how CPython actually runs code, and interviewers ask about all three.

## How it works

Let's walk through `c = a + b`, where `a` and `b` are ints.

Step one happens at compile time, which in practice is import time, and only once. The function body becomes a code object full of bytecode, and the result is cached on disk as a `.pyc` file. `dis.dis()` shows you the truth. This snippet shows roughly what `dis.dis(f)` prints for that one line.

```text
LOAD_FAST   a
LOAD_FAST   b
BINARY_OP   +
STORE_FAST  c
```

Those are four instructions: push `a`, push `b`, add the top two, and store the result in `c`. On Python 3.13 and later you may see the two loads fused into a single `LOAD_FAST_LOAD_FAST` instruction, but the idea is the same.

Step two is `LOAD_FAST a`. It pushes a pointer to the `PyObject` onto the virtual machine's value stack, and classically it increments that object's reference count. Nothing is copied. Python variables are names bound to objects, not boxes holding values.

Step three is `BINARY_OP +`. The evaluation loop, a giant C `switch` statement in a file called `ceval.c`, calls `PyNumber_Add`, which dispatches through the type's add slot, called `nb_add`. A new int object is allocated with a refcount of 1. The exception is small ints: the values from minus 5 to 256 are pre-made singletons that everyone shares. That's why `is` on small ints seems to "work" and then betrays you on bigger numbers.

Step four is `STORE_FAST c`. It binds the name `c`, and decrements the refcount of whatever `c` pointed to before. If that count hits zero, the old object is freed right now, synchronously. Its `__del__` method runs at this moment, not "sometime later".

*Pause here: so what is the "garbage collector" for, if objects are freed the instant their count hits zero?*

Only for reference cycles. If `a.ref = b` and `b.ref = a`, and then you `del a, b`, each object still has one reference from the other. Their counts never reach zero. A separate cycle collector exists just to find and free those.

Step five is thread switching. While a thread runs bytecode, it holds the GIL. Every 5 milliseconds, the value returned by `sys.getswitchinterval()`, the holder is asked to release it so another thread can run. And on a **blocking system call**, like a socket read, a file read or `time.sleep`, CPython releases the GIL before making the call. That one fact is the entire reason threaded I/O works in Python.

Step six is cycles. With `a.ref = b; b.ref = a; del a, b`, refcounts never hit zero. The generational garbage collector tracks container objects, the ones that can hold references, in three generations. When generation 0's surplus of allocations over deallocations crosses a threshold of about 700, it sweeps the young objects and promotes the survivors to an older generation. Full generation-2 sweeps are the expensive, rare ones.

Step seven is memory and the operating system. Small objects come from pymalloc, CPython's allocator, which carves big chunks called arenas into pools. A freed object returns its memory to the pool, not necessarily to the operating system. So the process's resident memory, its RSS, staying high after a big job is normal, not a leak.

## The mental model

Picture a large office with one rule book and one stamp.

Your source code is a letter written in a foreign language. The compiler is a translator who rewrites it once into a short list of numbered instructions, the bytecode, and files the translation in a cabinet, the `.pyc`, so it never has to translate again. CPython is a clerk who reads those instructions one line at a time and carries each one out. That's the eval loop.

Every object is a folder in the filing room, and on its cover is a tally of how many people currently have it checked out. That's the refcount. When the last person returns it and the tally hits zero, the folder goes straight into the shredder, immediately. Occasionally two folders reference only each other, sitting in a corner where nobody else will ever ask for them. A janitor does rounds now and then to find those abandoned pairs. That's the cycle collector. The janitor checks the newest folders most often, because most folders are thrown away soon after they're made.

The GIL is the single office stamp. Any clerk who wants to update a tally needs the stamp, so tallies never get corrupted. Only one clerk can hold it at a time. But when a clerk goes to wait at the post office, which is a blocking I/O call, they leave the stamp on the desk for someone else.

Where the analogy breaks: the stamp protects the tallies, not your work. Two clerks can still each read a number from the same document, add one, and write it back, losing an update, because the stamp changes hands between their steps. And the shredded folders' shelf space mostly stays with the office, rather than going back to the landlord, which is the RSS point.

The diagram below has two parts. On the left is compilation, done once and cached: the source file becomes an abstract syntax tree, or AST, which becomes bytecode in a `.pyc`. On the right is the CPython virtual machine, which is just a C program. Bytecode feeds the eval loop, which fetches, decodes and executes one opcode at a time. The GIL is attached to the eval loop: you must hold it to run bytecode, and it's released on blocking I/O. The loop creates objects on the heap, each with a refcount. When a refcount hits zero, the object is freed immediately. When objects form a cycle, the generational GC, with its sweeps of generations 0, 1 and 2, cleans them up instead.

```mermaid
flowchart LR
    subgraph compile ["Compile (once, cached)"]
        SRC["app.py source"] --> AST["AST"] --> BC["bytecode (.pyc)"]
    end
    subgraph vm ["CPython VM (a C program)"]
        BC --> EVAL["ceval loop:\nfetch → decode → execute opcode"]
        GIL["GIL 🔒"] -. "must hold to run bytecode\nreleased on blocking I/O" .- EVAL
        EVAL --> OBJ["PyObjects on heap\neach with refcount"]
        OBJ -- "refcount hits 0" --> FREE["freed immediately"]
        OBJ -- "cycles (a↔b)" --> GC["generational GC\n(gen 0/1/2 sweeps)"]
    end
```

## The layers, from simple to deep

### Bytecode and the eval loop

Your `.py` file is compiled to bytecode, which is cached as `.pyc`, and a giant C `switch` loop in `ceval.c` interprets it one opcode at a time. You reach for this knowledge whenever you need to know what's really one step and what's several: `dis.dis()` shows you. This is how you prove that `x += 1` is several operations, not one.

### Reference counting

Every value is a heap-allocated `PyObject` with a reference count. Memory is freed the instant the count hits zero. This is the primary memory mechanism, and it's immediate and deterministic. Lean on it for cleanup, but **don't rely on `__del__` for correctness**. PyPy and free-threaded builds don't free as promptly, so use context managers, the `with` statement, for files, connections and locks.

### The cycle collector

This handles the one case refcounting can't: reference cycles. It's generational, built on the **generational hypothesis**, which says most objects die young. New containers start in generation 0, which is swept often and cheaply. Survivors are promoted to generations 1 and 2, which are swept progressively more rarely. The threshold for a generation 0 collection is about 700 net allocations. Recent Python versions have been reworking the collector to be incremental, which changes these details, so check the docs for your version before quoting exact thresholds.

*Pause here: should you just turn the GC off for speed?*

Not reflexively. Instagram's famous `gc.disable()` story is real, but their workload was fork-heavy and suffered from copy-on-write pages being broken by GC activity. Measure first. Where that advice does break: long-running processes with heavy object churn can see pause spikes from generation-2 sweeps. The surgical tool there is `gc.freeze()` after warmup, which moves everything that exists so far out of the collector's view.

### The allocator: pymalloc and arenas

Small objects come from pymalloc arenas and pools. Freed memory goes back to the pool, and is only returned to the operating system when a whole arena empties. So RSS is not the same as live objects. Imagine a Kubernetes worker sitting at 2 gigabytes RSS after a big batch while `len(gc.get_objects())` is small. That's probably not a leak. The allocator is holding freed memory in pools. Confirm with `tracemalloc` and object counts, not with RSS. Free-threaded builds use a different allocator, mimalloc, but the same lesson applies.

### The GIL: what it does protect

The GIL makes refcount updates thread-safe cheaply: only one thread executes bytecode at a time per process. Without it, two threads incrementing the same refcount at once could corrupt it, and objects would be freed while still in use. **It is not a lock on your data.**

### The GIL: what it doesn't protect

`x += 1` is not thread-safe. It's a load, an add and a store, and the GIL can hand off between those opcodes. Same for `d[k] += 1`: it's a read-modify-write across several opcodes. `dis` it to prove it. The GIL protects the interpreter, not your invariants. You still need locks or queues ([threads_locks_queues.md](../concurrency/threads_locks_queues.md)), or a design with a single writer.

### Why threads still work for I/O

CPython releases the GIL on blocking syscalls. Well-behaved C extensions, like NumPy and psycopg, also release it during heavy work. So threads overlap their waiting, and NumPy-heavy threads can use several cores. **Use threads for I/O without guilt.** "Python threads are useless" is wrong; they're useless for pure-Python CPU work. For that, reach for `multiprocessing` or `concurrent.futures.ProcessPoolExecutor`, or a GIL-releasing library like NumPy or Polars, covered in [python_performance_model.md](python_performance_model.md).

### Free-threading: PEP 703

Python 3.13 shipped an optional free-threaded build, from Python Enhancement Proposal 703, built with the `--disable-gil` configure flag. It was experimental in 3.13. In 3.14 it became officially supported, but it's still an opt-in separate build and not the default as of 2026. To make refcounts safe without the GIL, it uses biased reference counting, where the thread that owns an object updates its count cheaply and other threads use slower atomic operations, plus per-object locks on containers. It costs some single-thread performance, and C extensions must opt in. The interview answer: "the GIL is being removed, gradually and opt-in. It's a migration, not a switch."

## Opinions worth having

**Use threads for I/O without guilt.** They're useless only for pure-Python CPU work. For CPU, use processes or a GIL-releasing library ([python_performance_model.md](python_performance_model.md)).

**`x += 1` is not thread-safe.** It's load, add, store, and the GIL can hand off between opcodes. The GIL protects the interpreter, not your invariants. You still need locks or queues ([threads_locks_queues.md](../concurrency/threads_locks_queues.md)).

**Trust refcounting for cleanup, not `__del__` for correctness.** PyPy and free-threaded builds don't free promptly. Use context managers for resources.

**Don't disable the GC reflexively.** The Instagram `gc.disable()` story is real, but their workload was fork-heavy copy-on-write. Measure first. Where this advice breaks: long-running processes with heavy object churn can see generation-2 pause spikes, and `gc.freeze()` after warmup is the surgical tool.

## Interview questions

**"Why doesn't threading speed up CPU-bound Python?"**
There's one GIL per process, so only one thread runs bytecode at a time. It's released on blocking I/O and inside GIL-releasing C extensions, which is why threads help I/O and NumPy-heavy code but not pure-Python loops. The escape hatches are processes, C extensions, and now free-threaded builds.

**"How does Python manage memory?"**
Refcounting is the primary mechanism, with immediate, deterministic frees. A generational cycle collector handles the one case refcounting can't. Pymalloc arenas sit underneath. The senior add-on: arenas mean RSS is not the same as live objects.

**"What does the GIL actually protect?"**
Interpreter internals, chiefly refcount updates, because non-atomic increments would corrupt under races. It does not make compound operations on your data atomic.

**"Is `d[k] += 1` thread-safe?"**
No. It's a read-modify-write across multiple opcodes, and you can `dis` it to prove it. Fix it with a lock, or design it away with a queue and a single writer.

**"What changed with PEP 703 and free-threading?"**
There's been an optional `--disable-gil` build since 3.13, officially supported since 3.14 but still not the default. It uses biased refcounting and per-object locks, carries a single-thread performance tax, and extensions must opt in. It's a migration, not a switch.

## Practice rep

Time box: 60 minutes, pass or fail. Predict, then verify, in a Linux container or local virtual environment. Create `rep_cpython.py`, and **write your predictions as comments before running anything**.

1. Run `dis.dis` on a three-line function, `def f(a, b): c = a + b; return c * 2`. Predict the opcode sequence first.
2. Predict the output of `sys.getrefcount(x)` for a fresh list, for the same list after `y = x`, and for the int `5`.
3. Predict whether `a is b` for `a, b = 256, 256` and for `a, b = 257, 257`, written as separate script lines, not in the REPL.
4. Build a cycle, `del` both names, and prove the objects survive until `gc.collect()`. Use a `weakref` callback as the witness.
5. Benchmark `sum(range(50_000_000))` split across 1 thread, versus 4 threads, versus 4 processes. Predict the ranking and the rough ratios first.

**Pass:** all five predictions are written before execution. At least four are correct, and for any miss you can write one sentence explaining why the real behaviour differs. The benchmark explanation must use the words "GIL", "bytecode" and "syscall" correctly.

**Fail:** you ran anything before predicting, or you can't explain a miss.

## Self-check

Five questions, answers at the bottom.

1. When exactly is a Python object's memory released, and what's the one case that mechanism can't handle?
2. Your threaded scraper gets a fivefold speedup despite the GIL. Why?
3. Why can `x += 1` lose updates under threads even though the GIL exists?
4. A worker's RSS stays at 2 gigabytes after processing a huge batch, but `len(gc.get_objects())` is small. Is it a leak?
5. What does the generational hypothesis claim, and how does CPython's GC exploit it?

---

<details><summary>Answers</summary>

1. The instant its refcount hits zero, deterministically and synchronously. Reference cycles never hit zero, and that's what the generational cycle collector exists for.
2. Blocking socket reads release the GIL, so the threads overlap their waiting. The GIL only serialises bytecode execution.
3. It compiles to a load, an add and a store: multiple opcodes. The GIL can switch threads between them, so two threads can both load the same old value.
4. Probably not. Pymalloc arenas and the allocator hold freed memory in pools, and RSS doesn't shrink back to baseline. Confirm with `tracemalloc` and object counts, not RSS.
5. It claims most objects die young. New containers start in generation 0, which is swept often and cheaply. Survivors are promoted to generations 1 and 2, which are swept progressively more rarely.

</details>
