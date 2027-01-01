# CPU & Memory Model — the CPU is fast and RAM is far away; every performance mystery is a cache story

**Level 7 · The Interpreter · Session P3**

## In plain words

Your CPU can do work far faster than it can fetch data from main memory. So it keeps small, very fast stashes of recently used data right next to itself, called caches. When the data you need is already in a cache, your code flies. When it isn't, the CPU just waits. Most "why is this code slow" mysteries come down to which of those two happened, and that depends far more on how your data is laid out in memory than on how clever your algorithm is.

## Why it matters: the problem

Say you have a feature pipeline for an AI service that pulls ten million embedding scores out of Postgres into a Python list and sums or filters them. It takes seconds. A colleague converts the same data to a NumPy array and the same operation takes a few milliseconds. "Because NumPy is C" is the usual explanation, and it's only part of the story. The bigger part is that the Python list scatters its numbers all over memory, so the CPU spends most of its time waiting for data to arrive. NumPy keeps them packed side by side, so the data streams in faster than the CPU can use it.

The same physics explains why a linked list is slower than an array of the same size, why summing a matrix by columns can be several times slower than by rows, and why two threads updating two completely separate counters can run slower than one thread. You'll meet this in interviews as "explain the cache hierarchy", and in production as Python memory bloat, slow data processing, and multi-threaded code in C extensions that doesn't scale.

## How it works

First, the numbers that make everything else make sense. A modern core executes an instruction in about a third of a nanosecond. A fetch from main memory, also called DRAM, takes about 100 nanoseconds. That's roughly 300 times worse. The cache hierarchy exists to hide that gap. The level 1 cache, or L1, answers in about 1 nanosecond. L2 takes about 4. L3 takes about 15. And it only works if your access pattern cooperates.

Second, memory moves in **64-byte cache lines**, not single bytes. Touch one byte and you get its 63 neighbours for free. So sequential access is effectively prefetched, while chasing pointers pays the full price on every hop.

Now let's follow one example at the byte level: `sum(my_list)` over 10 million Python ints, versus `np.sum` over the same values.

Start with the Python list's layout. `my_list` is one contiguous C array, but it's an array of pointers. Each element points at an int box, a `PyObject` of about 28 bytes, allocated on the heap whenever that number happened to be created. Neighbouring slots in the list are not neighbours in memory.

Per element, the interpreter has to do a lot. Loading the pointer itself is cheap, because the pointer array is sequential and the prefetcher handles it. Then it has to dereference that pointer, which is a load from an address the CPU couldn't predict. If that object isn't in cache, that's about a 100 nanosecond stall, full stop, with the CPU's out-of-order machinery drained of useful work. Then it reads the object's type pointer, another load that depends on the previous one. It finds the type's add function, called `nb_add`, extracts the value, and boxes the running total into a new object, which is a heap write. The additions themselves are noise. The misses are the bill.

Reference counting makes it worse. Every time the interpreter touches an object it calls `Py_INCREF` and `Py_DECREF`, which write to the object's header. So every cache line it visits becomes dirty and must eventually be written back to memory. Reading data that looks read-only still generates memory write traffic. It's the same effect that breaks copy-on-write after `fork`, covered in [cpython_internals.md](cpython_internals.md).

Now NumPy's version. Ten million `int64` values are one contiguous 80 megabyte block. The loop is compiled machine code doing sequential cache-line loads. The hardware **prefetcher** notices the regular stride and issues loads about ten lines ahead, so the data arrives before it's needed. On top of that, SIMD instructions, which stands for Single Instruction, Multiple Data, process 4 to 8 values per instruction. The effective cost per element is about 0.1 to 0.3 nanoseconds, versus about 5 to 30 nanoseconds for the Python list. That 20 to 100 times gap comes from layout, prefetch and SIMD, in that order.

*Pause here: if NumPy's loop were written in C but kept Python's layout, pointers to scattered boxes, would it still be fast?*

No. It would still miss cache on nearly every element. C with Python's layout would crawl. Layout comes before language.

## The mental model

Think of a chef in a kitchen. The chef's hands are the registers. The cutting board right in front of them is L1: tiny, but instant. The shelf behind them is L2. The pantry down the hall is L3, shared with the other chefs. And the warehouse across town is main memory: it holds everything, but every trip takes ages.

Now the cache line. When the chef sends someone to the warehouse, they never bring back one onion. They bring back a whole crate, the crate the onion was packed in. If the recipe needs the next onion, it's already here. That's a 64-byte cache line, and that's why sequential access is cheap.

The prefetcher is a smart assistant who notices "the chef has been using crates 1, 2, 3, 4 in order" and starts fetching crates 5, 6 and 7 before anyone asks. Pointer chasing is a recipe written as a treasure hunt: each ingredient's location is written on a note inside the previous ingredient's box. The assistant can't fetch ahead, because nobody knows where to go next until the current box arrives. Every step is a full trip across town.

A Python list is that treasure hunt: a list of notes saying where each number lives. A NumPy array is the numbers themselves, packed in crates in order.

Where the analogy breaks: a real kitchen might reorganise itself over time. The CPU doesn't move your objects closer together; their placement is fixed by when and where they were allocated. And real crates don't get "dirty" from being looked at, while reference counting means Python marks every box it even glances at as modified.

The diagram below shows one core on the left, with registers at about 0.3 nanoseconds, L1 at 32 to 64 kilobytes and about 1 nanosecond, and L2 at 512 kilobytes to 2 megabytes and about 4 nanoseconds. Outside the core sits L3, 8 to 64 megabytes, shared, at about 15 nanoseconds, and then DRAM, gigabytes in size at about 100 nanoseconds, marked as the wall. Below that are two access patterns. A sequential scan lets the prefetcher stream lines ahead, so you get close to L1 speed even on data the size of RAM. A pointer chase, like a linked list or a graph of `PyObject`s, can't know the next address until the current load finishes, so it pays about 100 nanoseconds per element.

```mermaid
flowchart LR
    subgraph core ["One core"]
        R["registers\n~0.3 ns"] --> L1["L1: 32–64 KB\n~1 ns"]
        L1 --> L2["L2: 512 KB–2 MB\n~4 ns"]
    end
    L2 --> L3["L3: 8–64 MB, shared\n~15 ns"]
    L3 --> RAM["DRAM: GBs\n~100 ns  ← the wall"]
    subgraph patterns ["What your code does to this"]
        SEQ["sequential scan:\nprefetcher streams lines ahead\n→ ~L1 speed on RAM-sized data"]
        PTR["pointer chase (linked list,\nPyObject graph):\nnext address unknown until load\n→ ~100 ns per element"]
    end
    SEQ -.wins.-> L1
    PTR -.loses.-> RAM
```

## The types, from simple to deep

### Sequential access versus pointer chasing

This is the core distinction. Sequential access means walking through memory in order, like an array. Pointer chasing means each step's address comes from the data you just loaded, like a linked list. Reach for arrays whenever you can. An array scan uses every byte of every line and the prefetcher streams it. A linked list makes each `node.next` a dependent load, meaning it can't start until the previous load finishes, at an unpredictable address. That costs about 100 nanoseconds each, and prefetching is impossible because the next address doesn't exist until the current load returns.

### Stack versus heap

People say "the stack is fast and the heap is slow" as if it's about lifetime. **It's really an access-pattern distinction.** The stack is a hot, contiguous region that the program reuses constantly. Every C function call just bumps the stack pointer register, called `rsp`, and the same few kilobytes of stack get reused so often that they never leave L1. So stack allocation is a pointer bump into always-warm cache.

The heap is scattered allocations found through pointers. Heap allocation costs some allocator bookkeeping, but `malloc` itself is only about 20 nanoseconds. The bigger cost is the future misses that come from scattered placement. That second cost dominates, and it's paid later, at use time, spread across the program, so profilers blame the wrong line.

### Python's layout: everything is a heap story

In Python, every object is a heap-allocated box reached through a pointer. A `list` of ints is an array of pointers to scattered `PyObject`s, so you pay one potential cache miss per element. That's why NumPy's speed is **layout first**: contiguous raw machine values, before the fact that it's C. The practical rules are to use NumPy or Arrow columns for bulk data, and to avoid building million-element lists of tiny objects. If you must, use `__slots__`, or a dataclass that holds arrays rather than a list of dataclasses.

### Traversal order and stride

Stride is the distance in memory between consecutive things you access. Here's the classic case. A 2-D NumPy array is stored row by row by default, which is called C order or row-major. Summing it row by row streams through memory. Summing it column by column jumps 8 times the number of columns in bytes per step. That uses 8 of every 64 bytes fetched and defeats the prefetcher, so it's 5 to 10 times slower for identical arithmetic. Same data, same big-O, different physics. The fix is to traverse in storage order, or to transpose once if column access dominates. A Fortran-order array, made with `np.asfortranarray`, is stored column by column, so the fast and slow directions flip.

*Pause here: a teammate says "row-wise and column-wise sums are both O(n), so they must cost the same". What's missing?*

Big-O counts operations, not cache misses. Both do the same number of additions. One uses every byte it fetches; the other throws away seven eighths of every line.

### False sharing

This is the subtle one, and a favourite senior-signal interview question. Two threads write to two different variables that happen to sit on the same 64-byte cache line. Logically they never touch each other's data. Physically, a core needs exclusive ownership of a line to write it, under the cache coherence protocol called MESI, which is named after its four line states: Modified, Exclusive, Shared and Invalid. So every write by one core invalidates the other core's copy, and the line ping-pongs between them. The result is a silent 10 to 100 times slowdown with zero logical contention.

Imagine you've parallelised a counter-heavy loop in a C extension across eight threads, and it runs slower than on one thread. No locks are involved. Perf counters show heavy cross-core cache traffic. That's false sharing. The symptom is multithreaded scaling collapsing without lock contention. You fix it by padding each counter to its own 64-byte line, or by accumulating in per-thread locals and merging at the end. It's mostly a concern for C extensions and threaded runtimes, but you should know it exists.

### Rules of thumb worth memorising

A cache line is 64 bytes. L1 is about 1 nanosecond, L2 about 4, L3 about 15, and RAM about 100. A sequential RAM scan runs at roughly 10 to 30 gigabytes per second. In Python, an int carries about 28 bytes of object overhead, and each dict entry costs roughly 50 to 100 bytes.

Quick reference:

| Level | Typical size | Latency |
|---|---|---|
| Registers | a few dozen values | ~0.3 ns |
| L1 | 32–64 KB per core | ~1 ns |
| L2 | 512 KB–2 MB per core | ~4 ns |
| L3 | 8–64 MB, shared | ~15 ns |
| DRAM | GBs | ~100 ns |

## Opinions worth having

**Optimise memory layout before algorithms once big-O ties.** An O(n) pointer chase loses to an O(n log n) scan over contiguous data at realistic sizes. The ranking is arrays of primitives, then arrays of boxed objects, then linked anything. In Python this cashes out as NumPy or Arrow columns for bulk data, and not building million-element lists of tiny objects, using `__slots__` or a dataclass-of-arrays if you must.

**In pure Python, don't micro-optimise for cache; change the representation.** Interpreter overhead, roughly 30 to 100 nanoseconds per operation, swamps a single cache miss, so rearranging loops won't save you. The winning move is always to get the loop out of Python ([python_performance_model.md](python_performance_model.md)). Then layout decides how fast the compiled path runs.

**Know false sharing exists, and fix it by padding or per-thread accumulation.** Per-thread counters in one array or struct that share a 64-byte line mean cores ping-ponging line ownership. It's mostly a C-extension or threaded-runtime concern, but it's a favourite senior-signal question.

**Memorise a handful of numbers.** Cache line 64 bytes. L1 about 1 nanosecond, L2 about 4, L3 about 15, RAM about 100. Sequential RAM scan about 10 to 30 gigabytes per second. Python object overhead about 28 bytes for an int, about 50 to 100 bytes per dict entry.

## Interview questions

**"Why is iterating a linked list so much slower than an array of the same n?"**
The array is sequential lines plus prefetch, so most touches cost about L1 speed. In the list, each `node.next` is a dependent load at an unpredictable address, about 100 nanoseconds each. And prefetching is impossible, because the next address doesn't exist until the current load returns.

**"Why is NumPy 100 times faster than a Python loop, beyond 'it's C'?"**
Layout. NumPy has contiguous unboxed values: one cache line holds eight int64s, it's prefetchable, and it's SIMD-able. Python has an array of pointers to scattered boxes, with a miss and a refcount write per element. C doing NumPy's job with Python's layout would still crawl.

**"A row-major matrix's column-wise sum is 8 times slower, with the same big-O. Explain."**
The stride defeats spatial locality. You get 8 useful bytes per 64-byte line and the prefetcher can't help. Row-wise uses all 64 bytes and streams. The fix is to traverse in storage order, or transpose once if column access dominates.

**"What's false sharing, and how do you spot and fix it?"**
Independent variables on one cache line, written by different cores, force exclusive-ownership ping-pong under MESI. The symptom is multithreaded scaling collapsing with no lock contention, and perf counters showing remote-cache traffic. The fix is padding to 64 bytes, or accumulating per thread and merging.

**"Why is stack allocation 'free' compared to heap?"**
It's a pointer bump with no bookkeeping. And, the part most answers miss, the top of the stack is permanently resident in L1, while heap objects land cold and scattered. So the heap's real cost is future misses, not the `malloc` call.

## Practice rep

Time box: 60 minutes, pass or fail. This is pure measurement on your local machine, and you write your predictions down first.

1. **Layout gap, 20 minutes.** Sum 10 million values three ways: a Python list of ints, an `array.array('q')` passed to `sum()`, and `np.sum` on an int64 array. Predict the ratios, then time each with `time.perf_counter`, best of five. Explain each gap in one sentence naming the mechanism: boxing and misses, unboxed but still interpreted, and contiguous plus SIMD.
2. **Stride cliff, 20 minutes.** Create `a = np.zeros((8192, 8192))`. Time `a.sum(axis=1)` versus `a.sum(axis=0)`, then the same on `np.asfortranarray(a)`. Predict which one flips and why.
3. **Pointer chase, 20 minutes.** Build a chain of one million nodes two ways: nodes linked in the order they were allocated, versus the same nodes linked in `random.shuffle`d order. Time a full traversal of each. Same objects, same count; only placement versus order differs. Predict the slowdown factor.

**Pass:** every prediction gets the direction right, meaning which one is faster, before you run it. The measured gap between the list and NumPy is at least 20 times. The stride and shuffle effects are reproduced, and each is explained in one sentence that correctly uses "cache line", "prefetch" or "dependent load".

**Fail:** any prediction skipped, or an explanation that says "C is fast" without naming a memory mechanism.

## Self-check

Five questions, answers at the bottom.

1. Rank and give a rough cost for: register, L1, L2, L3, DRAM. Where's the cliff that dominates real workloads?
2. Why does the hardware prefetcher help an array scan but not a linked-list traversal?
3. For a Python `list` of 10 million ints, describe the actual memory layout and where the cache misses come from during `sum()`.
4. Two threads increment two different counters, and scaling is worse than one thread. Diagnose it and give two fixes.
5. Why do "stack fast, heap slow" claims survive even though `malloc` itself is only about 20 nanoseconds?

---

<details><summary>Answers</summary>

1. About 0.3, 1, 4, 15 and 100 nanoseconds. The step from L3 to DRAM is the wall. Everything above it is single-digit nanoseconds; missing all the way to DRAM is an order-of-magnitude event.
2. Prefetchers predict address patterns, meaning fixed strides. An array scan has one. A linked list's next address is data, unknown until the current load completes, so every hop is a full-latency dependent load.
3. A contiguous array of pointers, which is itself prefetch-friendly, pointing at roughly 28-byte `PyObject` boxes scattered across the heap. The dereference for each element misses cache for any list bigger than L3, and on top of that, refcount updates dirty every line touched.
4. False sharing. The counters share a 64-byte line, so each write invalidates the other core's copy: MESI ping-pong. Fix it by padding each counter onto its own line, or by keeping per-thread locals and merging at the end.
5. Because the cost isn't the allocation call, it's locality. The stack's few kilobytes are contiguous and permanently in L1. Heap objects are cold and scattered, so their price is paid as misses at every later use, spread across the profile where nobody blames the allocation.

</details>
