# Processes, Threads & Scheduling — to Linux both are just tasks; the only question is what they share

**Level 8 · The Kernel · Session 4 · [INTERVIEW-CRITICAL]**

## In plain words

A program that's running needs two things: memory to hold its data, and a turn on a CPU to actually do work. A process is a running program with its own private memory. A thread is another line of work inside that same process, sharing the memory with its siblings. To Linux, both are really the same kind of thing, a "task," and the only difference is how much they share. A part of the kernel called the scheduler decides which task gets the CPU next, and switching from one task to another has a hidden cost. Most of the big decisions in backend concurrency, like threads versus processes versus an event loop, come down to what's shared and how often you switch.

## Why it matters: the problem

Suppose you run `uvicorn main:app --workers 4` for a FastAPI service that calls Postgres and an LLM API. Questions come up immediately. Why do four worker processes use more memory than you expected, even though they were forked from the same parent? Should the blocking database calls go in a thread pool, and how big? Your colleague says 300 threads is way too many, but the service seems healthy; who's right? And in Kubernetes, with a CPU limit of 1, why does latency spike by 75 milliseconds when CPU looks fine?

Every one of these is answered by the same few ideas: what a thread shares versus a process, what copy-on-write does, what a context switch actually costs, and how the scheduler picks the next task. This is where you'll use it: choosing worker counts for uvicorn, gunicorn or Celery, sizing thread pools, deciding when asyncio is worth it, and reading CPU metrics in containers.

## How it works

Let's follow `uvicorn main:app --workers 4`, from your keystroke to serving traffic.

**Your shell forks.** The shell calls `fork()`. The child is a byte-for-byte *logical* copy of the shell. But physically, both point at the same memory pages, all marked read-only. Only when either side writes to a page does the kernel make a private copy of that one page. This is called **copy-on-write**, or CoW, and the write that triggers it causes a page fault. So the cost of fork is microseconds, not proportional to how much memory the process has.

**The child execs.** The child calls `exec("uvicorn")`. Its address space is thrown away and replaced with the Python binary's image. Splitting fork and exec into two calls is why you can set up pipes and redirects *between* them. This pair is how every process you've ever started came to exist.

**The master forks workers.** The uvicorn master forks four workers, and each imports your app. Because of copy-on-write, the interpreter's pages start out shared. But CPython's reference counting *writes to every object's header* whenever an object is used, which dirties those pages and forces copies. This is the classic "copy-on-write doesn't help CPython much" gotcha, and it's why `gc.freeze()` exists: it moves objects out of the garbage collector's view so they're touched less.

*Pause here: each worker barely changes its imported modules. Why does its memory still grow toward a full private copy?*

Because just *using* a Python object updates its reference count, which is a write to the page holding that object. Reading your data structures in CPython dirties pages, and every dirtied page becomes a private copy.

**Workers start threads.** Each worker may start threads, for example a thread pool for blocking calls. A thread is created with `clone(CLONE_VM | CLONE_FILES | CLONE_SIGHAND ...)`. Those flags mean: share the address space, share the file-descriptor table, share the signal handlers. The new thread gets its own stack and its own `task_struct`, the kernel's record for a task. To the scheduler, it's all just tasks sitting in per-CPU runqueues.

**Scheduling.** Each task accumulates *virtual runtime*, a running total of how much CPU it has had, as it runs. The scheduler always picks the task that has had the least. When a task blocks on `epoll_wait`, it's taken off the runqueue entirely and costs nothing. When its socket becomes readable, the task is made runnable again. Because its virtual runtime fell behind while it slept, it typically gets to run soon. The kernel caps how much credit a sleeper can bank, so a task can't sleep for an hour and then hog the CPU, but the effect is still that I/O-bound tasks are *automatically favoured*, with no tuning needed.

**The switch itself.** A timer interrupt fires. The kernel saves the current task's registers and stack pointer, picks the next task, and restores its state. If both tasks are threads of the same process, the page tables stay the same. If they're in different processes, the kernel swaps the page-table base register, called `CR3` on x86. That can invalidate entries in the Translation Lookaside Buffer, or TLB, which is the CPU's cache of recent address translations. After that, the next thousands of memory accesses each risk a page-table walk, and the CPU caches are full of the previous task's data. That invisible cache and TLB repopulation is 5 to 10 times the direct cost of the switch. Modern x86 processors soften the TLB part with Process-Context Identifiers, or PCID, which tag entries per process so not everything has to be flushed, but the cache pollution remains.

**Inside a Kubernetes pod.** With `limits.cpu: "1"`, the container's cgroup gets a CFS quota of 100 milliseconds per 100-millisecond period. Four busy threads burn it in 25 milliseconds, and then **all four are frozen for the remaining 75 milliseconds**. Your p99 shows mysterious 75-millisecond cliffs while average CPU looks fine. The full story is in [linux_cgroups_k8s_limits.md](linux_cgroups_k8s_limits.md).

## The mental model

Think of a shared kitchen in a restaurant.

A process is a separate kitchen with its own pantry, counters and ingredients. A thread is another cook working in the same kitchen, using the same pantry and counters, but with their own cutting board and their own place in the recipe. The cutting board is the thread's private stack, and their place in the recipe is their registers. The kitchen's ticket rail, showing which orders are open, is like the file-descriptor table: all cooks in a kitchen see the same rail.

The scheduler is the head chef with only a few burners, which are the CPU cores. The head chef keeps track of how long each cook has had a burner, and always gives the next free burner to whoever has had the least time. That's virtual runtime. A cook who's waiting for a delivery, which is blocked on I/O, steps away from the stove entirely and doesn't need a burner. When the delivery arrives, they've had little burner time, so they get one soon.

Swapping cooks on a burner is the context switch. If the new cook is from the same kitchen, everything they need is already on the counter. If they're from a different kitchen, they need to bring their whole pantry over, and the counter is covered in the last cook's ingredients. That's the TLB and cache cost of switching processes.

Forking is opening a new kitchen that's a photocopy of the first, but where the ingredients are shared until somebody actually changes one, at which point that one jar gets duplicated. That's copy-on-write. CPython's reference counting is like a cook who puts a fingerprint on every jar they look at, and the fingerprint counts as a change.

Where the analogy breaks: real burners are switched hundreds or thousands of times a second, which no kitchen does. And a sleeping thread still holds a cutting board, its 8-megabyte virtual stack, even while it's away from the stove.

The diagram below shows two processes and the scheduler. Process A has one address space holding two threads. Each thread has its own `task_struct` and its own private stack, and both are connected to what they share: the heap, the code, the file-descriptor table and the signal handlers. Process B has its own address space with a single thread. All three threads feed into the scheduler, which has per-CPU runqueues and always picks the task with the lowest virtual runtime to run. When a timer tick fires, a task blocks on I/O, or fairness demands it, the scheduler performs a context switch: save registers, swap stacks, and for a different process, swap page tables, which can flush the TLB.

```mermaid
flowchart TD
    subgraph one_process ["Process A (one address space)"]
        T1["thread 1\n(task_struct)"] & T2["thread 2\n(task_struct)"]
        SHARED["shared: heap, code,\nFD table, signal handlers"]
        T1 & T2 --- SHARED
        S1["stack (private)"] --- T1
        S2["stack (private)"] --- T2
    end
    subgraph proc_b ["Process B (own address space)"]
        T3["thread 1"]
    end
    subgraph sched ["Scheduler (per-CPU runqueues)"]
        RQ["pick task with lowest\nvirtual runtime → run it"]
    end
    T1 & T2 & T3 --> RQ
    RQ -- "timer tick / blocks on I/O /\nhigher-vruntime fairness" --> CS["context switch:\nsave regs, swap stacks,\n(processes: swap page tables → TLB flush)"]
```

## The types, from simple to deep

**The task, Linux's one unit of execution.** Linux has a single kind of schedulable thing, the task, represented by a `task_struct`. "Process" and "thread" are both created by `clone()`, and the flags decide what's shared. Threads share the address space, the file-descriptor table and the signal handlers. Processes get their own copies. Everything else you associate with processes and threads, isolation, crash blast radius, the cost of talking to each other, follows from what's shared.

**Processes.** Reach for a process when you want isolation. A crash or a memory leak in one process doesn't corrupt another, and in Python, a separate process escapes the Global Interpreter Lock, or GIL, which otherwise prevents threads from running Python code in parallel. The cost is that sharing data needs inter-process communication, such as pipes or shared memory, and switching between processes is the more expensive kind of switch.

**Threads.** Reach for threads when you want cheap shared state, or when the work releases the GIL, such as blocking I/O or many C extensions. A thread has its own stack, by default 8 megabytes of *virtual* address space on Linux, and its own registers and kernel identity. In Python, remember that threads do not give you CPU parallelism for pure Python code because of the GIL.

**Fork, exec and copy-on-write.** `fork()` is cheap because of copy-on-write: parent and child share physical pages until one writes. Fork takes roughly 100 microseconds, even for a 4-gigabyte process, because only the page tables are copied, not the data. `exec()` then replaces the image. The "free" copy starts costing when either side writes broadly. Reference-counting and garbage-collected languages dirty pages just by *reading* object graphs, which erodes the sharing. Options like `MAP_POPULATE`, which pre-loads pages, or large dirty heaps make it worse. And forking from a process that has threads is a deadlock minefield. Only the calling thread is copied into the child, so a lock held by any other thread stays locked forever. Until `exec`, the child should only run async-signal-safe code, which is a small set of functions guaranteed not to depend on such locks.

*Pause here: your service has 300 threads and low CPU, and it's healthy. Your colleague says 300 is way too many. What's the missing distinction?*

Runnable versus blocked. Three hundred threads parked in I/O waits cost memory and kernel objects, but no scheduling pressure. Three hundred *runnable* threads on eight cores would be a context-switch and cache-thrash problem.

**Blocked versus runnable.** A blocked thread waiting on I/O costs roughly 8 megabytes of virtual stack and a kernel object, but zero CPU. Ten thousand *waiting* threads is a memory-pressure problem. Ten thousand *runnable* threads is a switching catastrophe. This distinction is why thread pools of 40 to 100 for blocking I/O are fine and boring.

**Context switches.** The direct cost is about 1 to 5 microseconds: save registers, swap stacks. The real bill is indirect: trashed CPU caches and, for cross-process switches, the TLB. Thousands of runnable threads means you pay this constantly. This is *why* event loops exist. One event-loop thread plus epoll, from [fds_sockets_epoll.md](fds_sockets_epoll.md), turns 10,000 waits into one blocked task. It's not just memory: per-connection threads that become runnable in bursts cause switch storms and cache thrash.

**The scheduler: CFS, and now EEVDF.** For years Linux used the Completely Fair Scheduler, or CFS. Since kernel 6.6 it uses Earliest Eligible Virtual Deadline First, or EEVDF, which keeps the same fairness idea and adds better latency handling. Both give each runnable task a fair share by **virtual runtime**. There are no fixed time slices and no priorities you'll usually feel in a backend service. What you *can* feel is that Kubernetes CPU limits are CFS bandwidth **throttling**, not "a slower CPU."

**CPU limits as throttling.** As in the walkthrough: a CPU limit is a quota per period, spendable across many cores at once. Parallel threads exhaust it early, and the whole container freezes until the next period. The fix is to raise or remove the limit, or to match the number of busy workers to the quota.

**Rules of thumb.** A context switch costs about 1 to 5 microseconds plus the cache fallout. A thread's default stack is 8 megabytes of virtual memory on Linux. A fork costs about 100 microseconds. A system call costs about 100 nanoseconds to 1 microsecond.

Imagine it's 2 a.m. and a batch-scoring service suddenly runs three times slower after someone "optimised" it by raising its thread pool from 8 to 200, on an 8-core box, for CPU-heavy work in a C extension that releases the GIL. Now 200 threads are all runnable at once, competing for 8 cores. The scheduler switches constantly, each switch evicts useful cache lines, and throughput drops even though CPU usage reads 100%. Cap CPU-bound workers at roughly the number of cores and it recovers.

## Opinions worth having

**Processes for isolation, threads for sharing, and be honest about which you need.** Crash containment, memory leaks and escaping the GIL point to processes. Cheap shared state and GIL-releasing work point to threads. Ten thousand concurrent waits point to neither; that's the event loop's job, covered in [fds_sockets_epoll.md](fds_sockets_epoll.md).

**Don't fear 200 blocked threads; fear 200 runnable ones.** Thread pools sized at roughly 40 to 100 for blocking I/O are fine and boring. If load means they're all *computing*, you've built a context-switch furnace. Cap workers at roughly the number of cores for CPU work.

**Set Kubernetes CPU *requests* always, and think hard before *limits*.** Requests drive scheduling and fair-share weight. Hard limits buy you predictable throttling cliffs. When this advice breaks: multi-tenant clusters where a runaway pod can starve its neighbours. Then limits are the contract.

**Rules of thumb worth memorising.** A context switch is about 1 to 5 microseconds plus cache fallout. A thread's default stack is 8 megabytes virtual on Linux. A fork is about 100 microseconds. A syscall is about 100 nanoseconds to 1 microsecond.

## Interview questions

**"Process versus thread?"**
The senior version: both are tasks created by `clone()`. A thread shares the address space, file descriptors and signal handlers; a process doesn't. Everything else, isolation, crash blast radius, the cost of communication, copy-on-write, *follows from what's shared*. Bonus point: in Python, the GIL means threads don't give you CPU parallelism.

**"What actually happens during a context switch, and why is it expensive?"**
The registers and stack are swapped, which takes microseconds. For a cross-process switch, the page tables are swapped too, which can flush the TLB. Afterwards the caches are cold. The indirect cost dominates.

**"Why does an event loop beat one thread per connection at 10,000 connections?"**
It's not memory alone. Per-connection threads that become runnable in bursts cause switch storms and cache thrash. One loop thread plus epoll turns 10,000 waits into one blocked task.

**"Your pod has a CPU limit of 1, four threads, and weird 50 to 90 millisecond latency spikes at moderate load. Diagnose."**
CFS quota throttling. The quota is exhausted early in the period, and everything freezes until it refills. Check `container_cpu_cfs_throttled_periods_total`. Fix it by raising or removing the limit, or by matching the worker count to the quota.

**"Why is fork fast even for a 4-gigabyte process, and when does that break?"**
Copy-on-write shares the pages until someone writes. It breaks when the child or the parent writes broadly, for example CPython's reference counts dirtying every page they touch, or with `MAP_POPULATE` or huge dirty heaps. And forking from a threaded process is a deadlock minefield: only async-signal-safe code until `exec`.

## Practice rep

Time box: 60 minutes, pass or fail. Work in a Linux container, using `docker run -it --rm python:3.12 bash`, and install `procps`. Write your predictions first, then measure.

1. **Context-switch cost.** Make two threads ping-pong a token through two `queue.Queue` objects for 100,000 round trips, and derive the microseconds per handoff. Then do the same with two *processes* and a `multiprocessing.Pipe`. Predict which is slower and by roughly what factor.
2. **Memory.** Start 100 sleeping threads, then 100 sleeping `multiprocessing` processes. Compare resident memory using `ps -o rss` or `smem`, and explain virtual versus resident memory for the 8-megabyte stacks.
3. **Copy-on-write.** Allocate a 500-megabyte `bytearray`, fork, and measure the child's resident memory before and after the child writes to every 4096th byte. Predict both numbers.

**Pass:** all three experiments produce recorded numbers. Your thread-versus-process handoff factor and both copy-on-write numbers were predicted within five times before running. And you can explain each result in one sentence using "runqueue," "TLB or page table," or "copy-on-write" correctly.

**Fail:** any experiment skipped, or any result you can't explain without hand-waving.

## Self-check

Five questions, answers at the bottom.

1. What, concretely, does a thread share with its siblings that a child process doesn't?
2. Why does a cross-process context switch cost more than a same-process thread switch, even though both save and restore registers?
3. Why do I/O-bound tasks get good latency under CFS without any priority tuning?
4. `fork()` returns in 80 microseconds on a 6-gigabyte Java heap. How? And what makes the "free" copy start costing?
5. Your service has 300 threads and low CPU, yet is healthy. Your colleague says "300 threads is way too many." What's the missing distinction?

---

<details><summary>Answers</summary>

1. The address space, meaning the heap, code and globals, plus the file-descriptor table and the signal handlers. Each thread owns its stack, its registers and its kernel task identity.
2. Swapping the page-table base register can invalidate the TLB, so later memory accesses pay for page-table walks, and the new process finds the CPU caches cold. Thread switches keep the same address space, so the TLB and much of the cache survive.
3. A task that sleeps accumulates no virtual runtime. When it wakes, its virtual runtime is behind everyone else's, so the scheduler runs it promptly. Fairness by virtual runtime automatically favours tasks that mostly wait.
4. Copy-on-write: the child shares all physical pages read-only. It starts costing on writes, because each write dirties a page and forces a real copy. Reference-counting and garbage-collected languages dirty pages just by *reading* object graphs, which erodes the sharing.
5. Runnable versus blocked. Three hundred threads parked in I/O waits cost memory and kernel objects, but no scheduling pressure. Three hundred *runnable* threads on eight cores would be a context-switch and cache-thrash problem.

</details>
