# Virtual Memory & OOM — your process was never using the memory it thinks it has, until suddenly the kernel disagrees

**Level 8 · The Kernel · Session P1**

## In plain words

Every program on a Linux machine believes it has a huge, private, tidy stretch of memory all to itself. That belief is an illusion the kernel keeps up for it. Real memory is handed out in small chunks, and only at the moment the program actually writes to a spot, not when it asks for it. So a program can be promised far more memory than the machine has, and most of the time nobody notices. The trouble starts when too many of those promises get cashed in at once. Then the kernel has no memory to give, and instead of returning an error, it picks a process and kills it on the spot. In a container, that kill happens when your container hits its own limit, even if the machine around it has plenty to spare.

## Why it matters: the problem

Picture a FastAPI service in a Kubernetes pod with a 1 GiB memory limit. A request loads a big document into memory, and the pod simply disappears: no stack trace, no `MemoryError`, nothing in your logs. Kubernetes shows the container restarted with exit code 137 and the reason `OOMKilled`. You check the node, and it has 50 GB free. How can you run out of memory on a machine with 50 GB free?

A second scene: for about thirty seconds before the crash, the same service got mysteriously slow, and then it died. The slowdown and the death are the same story.

A third: a dashboard says a uvicorn worker is "using 8 GB," and someone files an urgent ticket. It has only *reserved* 8 GB of address space, most of it never touched.

All three come from how virtual memory works and when the out-of-memory killer, or OOM killer, steps in. You need this to size pod memory limits, read memory dashboards, debug an exit 137, chase unexplained latency, or fit a Java or Python runtime inside a container.

## How it works

Let's follow one line of Python, `data = bytearray(2 * 2**30)`, which asks for 2 GB, in a pod with `limits.memory: "1Gi"`.

**Step one: the request is just a promise.** Python's allocator, on top of glibc, the standard C library, asks the kernel for 2 GB with a system call named `mmap`. The kernel hands over no memory. It writes down a note saying "this process may use addresses from here to here." That note is a virtual memory area, or VMA, roughly 200 bytes of bookkeeping. No physical memory, or RAM, is used yet. The process's virtual size, or VSZ, jumps by 2 GB, while its resident set size, or RSS, the memory actually in RAM, barely moves. Under the default setting, `vm.overcommit_memory=0`, the kernel says yes to almost anything. Strictly, it only refuses a single request bigger than the whole node's RAM plus swap; your container's limit plays no part in that check.

**Step two: writing makes it real.** `bytearray` zero-fills its buffer, so CPython writes to every page. A page is the unit memory comes in, usually 4 KB. Each first write to a page traps into the kernel. That trap is a page fault, here the cheap kind, a minor fault. The kernel grabs a free physical page, zeroes it, maps it in, and **charges it to the pod's cgroup memory counter**. A cgroup, short for control group, is the kernel feature that groups a container's processes and meters what they use. RSS climbs write by write. It's the same mechanism as copy-on-write after a fork, covered in [processes_threads_scheduling.md](processes_threads_scheduling.md): copy-on-write faults are minor faults too.

**Step three: the limit, and the slow part.** At roughly 1 GB charged, the cgroup hits its ceiling, the file `memory.max`. The kernel doesn't kill yet. It first tries reclaim inside the cgroup: drop clean page cache, which is file data it can re-read later; write dirty, changed file pages back to disk; and push anonymous pages, your program's own data with no file behind it, to swap if the cgroup allows any. Your process sees no error. It just sees each allocation get slower, because this work, called direct reclaim, runs inside the allocation path. **This is the weird latency right before death.**

*Pause here: why doesn't the kernel just return an error to Python, so the app can handle it?*

Because the allocation call already succeeded in step one. Python is now just writing to memory it was promised. No function call is left that could return an error, so the only thing the kernel can do is stop the process.

**Step four: the kill.** Reclaim can't free enough, so the cgroup's OOM killer runs. It scores the tasks in the cgroup, mostly by memory held, and sends the winner SIGKILL. SIGKILL can't be caught: no cleanup, no `finally` block, no last log line. The container runtime reports exit 137, which is 128 plus 9, SIGKILL's number. The kubelet, the Kubernetes agent on the node, shows `OOMKilled` and restarts the container per the restart policy. Your logs are empty because your app never got a say.

**Step five: the exception that never came.** Python never saw `MemoryError`. That only fires when the allocation call itself fails, which is rare under overcommit. **You don't get exceptions from overcommit; you get killed.**

**Step six: the read side has its own cliff.** Touch a page that was swapped out, or a memory-mapped file page not yet in cache, and you take a major fault: the thread blocks for a disk round trip. `ps -o min_flt,maj_flt` counts minor and major faults. Comparing `container_memory_working_set_bytes` with `container_memory_usage_bytes` shows how much usage is hard-to-free memory versus mostly cache. The kubelet's eviction decisions use the **working set**, which is usage minus inactive file cache, not raw usage.

## The mental model

Think of a big hotel with a very optimistic booking desk.

Each guest is a process, and their keycard lists room numbers, which are virtual addresses. Every card says rooms 1 to a million, and every guest thinks those rooms are theirs alone. The actual building, physical RAM, is much smaller. The front-desk ledger that maps a guest's room number to a real room is the page table. The clerk's pocket notebook of the last few lookups, so they needn't open the big ledger every time, is the Translation Lookaside Buffer, or TLB.

Booking a block of rooms just writes "reserved" in the ledger; that's `mmap` creating a VMA, and a guest's total reservations are their VSZ. A room is prepared only when the guest first walks in and drops their bags: the first write and its minor fault. Rooms actually occupied are RSS. Fetching something from the off-site warehouse by van is a major fault from swap or disk.

The hotel overbooks on purpose, because most guests never use all their rooms; that's overcommit. When everyone shows up at once, the manager can't refuse a guest already in the hallway whose booking was accepted long ago. So one guest gets thrown out, bags and all. That's the OOM killer.

Now lease one floor to a company, capped at 100 rooms. The floor is a cgroup and the cap is `memory.max`. When they need room 101, the floor manager first clears rooms holding only old newspapers, which is dropping page cache, and everyone waits while that happens. If that's not enough, someone on *that floor* is evicted, even if the rest of the hotel is empty. That's why your pod dies on a node with 50 GB free.

Where the analogy breaks: hotel guests get time to pack, and SIGKILL gives none. And a van trip is a mild delay, while a major fault is roughly a thousand times slower than a minor one.

The diagram below traces one memory access. The process touches an address and the TLB is checked. A hit finds the physical page in nanoseconds. On a miss, the page table entry is checked; if valid, the TLB is filled and the access finishes in tens of nanoseconds. If not valid, the processor traps to the kernel with a page fault, which has three outcomes. A minor fault, where the page is in RAM or can be made instantly, such as a copy-on-write copy or first-touch allocation, costs about a microsecond. A major fault, reading from disk or swap, costs milliseconds, the thousand-times cliff. Or the kernel can't back the page at all, because no memory is left. For the host as a whole, the OOM killer then scores all processes and SIGKILLs the worst. For a cgroup at `memory.max`, the kernel first reclaims page cache, and if still over, kills inside the cgroup, giving exit 137.

```mermaid
flowchart TD
    A["process touches address 0x7f3a..."] --> TLB{"TLB hit?"}
    TLB -- yes --> RAM["physical page → done (~ns)"]
    TLB -- no --> PT{"page table entry valid?"}
    PT -- yes --> FILL["fill TLB → done (~10s of ns)"]
    PT -- no --> PF["page fault (trap to kernel)"]
    PF --> MINOR["minor: page in RAM, map it\n(CoW copy, first-touch alloc) ~1 µs"]
    PF --> MAJOR["major: read from disk/swap\n~ms — the 1000× cliff"]
    PF --> NONE["can't back it: no memory left"]
    NONE --> GLOBAL["host: OOM killer scores all procs\n→ SIGKILL the worst"]
    NONE --> CG["cgroup at memory.max:\nreclaim page cache → still over?\n→ kill inside cgroup → exit 137"]
```

## The types, from simple to deep

**The virtual address space and pages.** Every process sees a private, flat range of addresses, a lie the kernel maintains on every single access. Real memory comes in pages of 4 KB. Larger "huge pages" exist, but 4 KB is the default and the number to remember.

**Page tables and the TLB.** The page table is each process's map from virtual pages to physical pages. Walking it on every access would be slow, so the processor caches recent translations in the TLB. A hit costs nanoseconds, a miss with a valid entry costs tens of nanoseconds, and a miss with no valid entry is a page fault.

**Demand paging.** Memory becomes real on first *write*, not at `malloc` time. That's why a fresh allocation leaves RSS flat and zero-filling it makes RSS climb.

**VSZ, RSS and working set.** Mixing these three up causes most memory confusion. **VSZ is a promise, RSS is reality.** VSZ, the virtual size, is all mapped address space, including thread stacks, allocator arenas and mapped files never read. RSS, the resident set size, is the pages actually in RAM; it counts shared libraries in full for every process that uses them, so adding RSS across processes overcounts. Working set is what the kernel and kubelet treat as "can't cheaply reclaim," roughly usage minus inactive file cache. The kubelet evicts based on it, and it's the best predictor of a cgroup OOM kill, because it approximates what's left after reclaim.

**Overcommit.** `malloc` and `mmap` create address space, not memory, so the failure moves from allocation time to access time, where the OOM killer, not an error code, handles it. The knob is `vm.overcommit_memory`. Mode 0, the default, is a heuristic: it refuses only a single request bigger than total RAM plus swap, so many requests can add up to far more than the machine has. On an 8 GB box with no swap, for example, two separate 6 GB allocations both succeed. Mode 1 always says yes. Mode 2 is strict accounting against a commit limit, which turns kills back into allocation errors but breaks software that reserves generously.

*Pause here: a container has a 1 GiB limit, but the node has 64 GB. Will a 4 GB `malloc` inside the container fail?*

No. The overcommit check looks at the whole machine, not the cgroup's limit. The allocation succeeds, and the container only finds out when it writes past 1 GiB, in the form of a kill.

**Page faults, minor and major.** A page fault is not an error; it's how memory normally gets mapped. A minor fault means the page is in RAM, or can be made instantly, but isn't mapped for this process yet, like first-touch allocation or copy-on-write. It costs about 1 microsecond. A major fault means the content has to come from disk or swap, so the thread blocks for roughly 0.1 to 10 milliseconds, depending on fast SSD or spinning disk. That thousand-times cliff shows up as mystery latency with no slow code to blame.

**The page cache counts against your cgroup.** File data your container reads or writes stays in RAM as page cache, charged to your cgroup. It's reclaimable, but reclaim pressure means latency first and a kill second. "My app only uses 300 MB, so why is the container at 1.9 GB?" is usually cache, and usually fine.

**Reclaim and pressure.** Near `memory.max`, the kernel drops clean cache, writes back dirty pages, and swaps out anonymous memory if allowed. When that runs synchronously inside an allocation, it's direct reclaim, and your latency pays. Linux reports it as Pressure Stall Information, or PSI, in the file `memory.pressure`: the share of time tasks stalled waiting on memory.

**The OOM killer, host versus cgroup.** When the whole machine runs out, the global OOM killer scores every process, mostly by memory held and adjusted by each process's `oom_score_adj`, and SIGKILLs the worst. In containers, OOM is **cgroup-local**: exceed `memory.max` and the kernel kills the biggest task inside that cgroup only. On Kubernetes 1.28 and later with cgroup version 2, the kubelet also turns on `memory.oom.group`, so every process in the container is killed together. Either way you see exit 137 and `OOMKilled` in `kubectl describe`, while the node may have 50 GB free.

**Runtime caps.** The Java Virtual Machine, or JVM, and Python only raise their own out-of-memory error when their own allocation call fails or a heap cap, like the JVM's `-Xmx`, is hit. Under overcommit the kernel kill usually arrives first, unless that cap sits *below* the cgroup limit. So set `-Xmx` or allocator caps to about 75 to 80% of `memory.max`, which turns a silent kill into an error you can log.

**Swap in containers.** Kubernetes runs with swap off by default. Newer versions can allow limited swap for some pods, but only when the node is set up for it, so assume there's none. Anonymous memory then can't be reclaimed at all.

Imagine it's 2 a.m. and a pod is in a restart loop with exit 137. Memory usage sits at 1.9 GB against a 2 GB limit, so the on-call engineer assumes a leak. But the working set is flat at 400 MB, so the usage is mostly page cache. Then they notice the restarts line up with a nightly batch request that builds a 1.8 GB response in memory. The working set shoots to the limit within seconds, too fast for a one-minute dashboard to show. It's a spike, not a leak: stream the response or raise the limit for that workload.

## Opinions worth having

**Set Kubernetes memory requests equal to limits.** Memory is not compressible. A CPU-throttled pod is slow; a pod over its memory limit is dead. Setting them equal gives the pod the Guaranteed Quality of Service class, which keeps it from being first against the wall when the node is under pressure. The CPU side of this is in [linux_cgroups_k8s_limits.md](linux_cgroups_k8s_limits.md). When this breaks: batch jobs with a known spike, where you deliberately gamble on burst headroom.

**Watch the working set, alert on it, and ignore VSZ entirely.** Dashboards built on VSZ produce false alarms, like "uvicorn uses 8 GB!" when it's really thread stacks and allocator arenas, all virtual. RSS or working set trending toward the limit is the only signal that predicts a 137.

**Drop your swap intuitions in containers: there usually is none.** With swap off, "it'll just get slow" never happens; you go from reclaim stall straight to kill. Size limits for the real peak, not the average.

**Rules of thumb.** A page is 4 KB. A minor fault costs about 1 microsecond. A major fault costs about 0.1 to 10 milliseconds. A bare Python interpreter starts at roughly 10 MB of RSS, and a Python process with a few imports typically sits around 15 to 30 MB before your code does anything. Exit 137 means SIGKILL, which in a memory context almost always means OOM.

## Interview questions

**"Your pod keeps restarting with exit code 137. Walk me through diagnosis."**
137 is 128 plus 9, so the process got SIGKILL. First check `kubectl describe pod` for `OOMKilled`. Then look at the working set trend against `memory.max`. Tell apart three patterns. A leak is a steady climb that never comes down. A spike lines up with load. And cache mistaken for usage shows high usage but a healthy working set. Each gets its own fix: for a leak, profile; for a spike, raise the limit or shed load; for cache, nothing is wrong.

**"Why did `malloc` succeed for more memory than the machine has?"**
Overcommit. `malloc` and `mmap` create address space, not memory, and pages only become real on first write. The default heuristic only refuses a single request larger than RAM plus swap, so many requests can add up to more than the machine has. The failure moved from allocation time to access time, where the OOM killer, not an error code, deals with it.

**"RSS versus VSZ versus working set?"**
VSZ is the mapped address space, the promises. RSS is the resident pages; it includes shared libraries and counts them in full for every process. Working set is what the kernel and kubelet treat as "can't cheaply reclaim," usage minus inactive cache. The kubelet's eviction decisions use it, and it's the best predictor of a cgroup OOM kill.

**"App latency degrades for about 30 seconds, then the pod dies. What happened?"**
Direct reclaim. The cgroup was at its limit, and every allocation path was doing synchronous cache eviction and writeback before the OOM kill finally fired. The degradation *is* the memory pressure warning, and `memory.pressure`, the PSI file, shows it explicitly.

**"Does the JVM's or Python's `MemoryError` fire before the OOM killer?"**
Usually not. The runtime only raises an error if its own allocation call fails or it hits its own heap cap, like `-Xmx`. With overcommit, the kernel kill arrives first, unless the runtime's cap is set *below* the cgroup limit. That's exactly why you set `-Xmx` or arena caps to about 75 to 80% of `memory.max`.

## Practice rep

Time box: 60 minutes, pass or fail. Use a memory-limited container: `docker run -it --rm -m 512m python:3.12 bash`, then install `procps` so you have `ps`. One tip: if the host has swap, Docker by default lets the container use extra swap equal to its memory limit, so add `--memory-swap=512m` to get the no-swap behaviour that Kubernetes gives you. Write your predictions down first.

1. **Demand paging.** Allocate `bytearray(300 * 2**20)` but don't write anything past construction. Separately, use `mmap` to map 300 MB of anonymous memory and touch nothing. Record VSZ and RSS for both with `ps -o vsz,rss,min_flt`. Predict all four numbers first.
2. **Fault accounting.** Write one byte every 4096 bytes across the mapped region. Predict the change in minor faults and the change in RSS, then measure.
3. **Die on purpose.** Allocate and write in a loop toward 600 MB inside the 512 MB container. Record whether Python raises `MemoryError` or gets killed. Capture the exit code from the shell with `echo $?`, and the kernel's view with `dmesg | tail` on the host, or with `docker inspect`, looking for `OOMKilled: true`.

**Pass:** all predictions are within two times of the real numbers before you run them. The kill experiment produces exit 137 and `OOMKilled: true`. You can narrate steps one to four of the walkthrough above from your own numbers. And you can say why no Python exception fired.

**Fail:** you skipped any prediction, or you can't explain the gap between VSZ and RSS without using the words "page" and "first write."

## Self-check

Five questions, answers at the bottom.

1. Why does RSS climb during a zero-fill of a fresh allocation, but not during the allocation call itself?
2. Minor versus major page fault: what's the mechanism and the rough cost of each?
3. The node has 40 GB free. Your pod was OOMKilled anyway. Explain.
4. Why does the kubelet use "working set" instead of raw memory usage for eviction decisions?
5. What sequence of kernel behaviours does a process go through in the last 30 seconds before a cgroup OOM kill, and how would you observe it?

---

<details><summary>Answers</summary>

1. The allocation only creates a VMA, which is address-space bookkeeping. Zero-filling writes each page, and each first write triggers a minor fault that makes a physical page real. That's what RSS counts.
2. Minor: the page is in RAM, or trivially available, but not mapped for this process. The kernel fixes the page table, about 1 microsecond. Major: the content has to come from disk or swap, so the thread blocks for the input and output, about 0.1 to 10 milliseconds.
3. OOM is evaluated per cgroup. The pod exceeded its own `memory.max`, so the kernel killed inside the cgroup. Free memory on the node is irrelevant to a cgroup limit breach.
4. Raw usage includes page cache the kernel could drop instantly. Evicting or killing based on it would punish healthy pods doing file input and output. Working set subtracts inactive file cache, approximating the memory that reclaim can't cheaply recover.
5. Direct reclaim in the allocation path, so latency degrades and PSI `memory.pressure` rises. Cache gets dropped, anonymous pages get swapped out if that's allowed, and then the highest-scoring task gets SIGKILL. Observe it through PSI, `min_flt` and `maj_flt`, working set against limit graphs, and then the `dmesg` oom-kill report.

</details>
