# Signals, cgroups & K8s Limits — your pod's "resources" are a bandwidth quota and a kill threshold, nothing like a smaller machine

**Level 8 · The Kernel · Session P2**

## In plain words

A container is not a small virtual machine. It's a group of ordinary processes running on the same Linux kernel as everything else on the node, with two kinds of fences around them. One fence controls what they can *see*. The other controls how much CPU and memory they can *use*. When you write a CPU limit in a Kubernetes pod spec, you aren't getting a slower processor; you're getting a time allowance that refills every tenth of a second. When you write a memory limit, you aren't getting a smaller machine that slows down when full; you're setting the line where the kernel kills you. And when Kubernetes stops your pod, it does it by sending signals, which only work if your process is set up to hear them.

## Why it matters: the problem

Here's a scene that plays out at a lot of companies. You run a FastAPI service with four uvicorn workers in a pod with `limits.cpu: "1"`. The CPU dashboard shows 60% average use, comfortably under the limit. Yet the p99 latency has strange 75-millisecond cliffs, and nobody can find a slow query or a slow upstream. The cause is the CPU limit itself: the pod burns through its time allowance early in each tenth of a second, and then every thread is frozen until it refills.

A second scene: every deploy loses a handful of requests. Clients see connection resets right as new pods roll out. The app has graceful shutdown code, but it never runs, because the shutdown signal never reaches it.

Both of these come from not knowing what a pod's "resources" actually are. They show up in practice whenever you size uvicorn or Celery workers, set requests and limits, write a Dockerfile entrypoint, or debug an exit code 137.

## How it works

Let's follow a FastAPI pod with `limits.cpu: "1"` and four uvicorn workers through a load spike and then a deploy, seen from the kernel's side.

**Startup accounting.** Kubernetes uses a Linux feature called control groups, or cgroups, version 2. When the pod starts, the kubelet, which is the Kubernetes agent on each node, creates a cgroup under `/sys/fs/cgroup/kubepods.slice/...` and writes three files. `cpu.weight` comes from your CPU request. `cpu.max` comes from your CPU limit, written as `100000 100000`, which means a quota of 100,000 microseconds of CPU time per period of 100,000 microseconds. `memory.max` comes from your memory limit. Your four workers are just tasks charged to this cgroup. The normal scheduler from [processes_threads_scheduling.md](processes_threads_scheduling.md) still runs them; the cgroup just adds a meter at the group level.

**The spike.** All four workers go CPU-busy at once, say serialising big JSON responses, on a 16-core node. Linux happily runs them on four cores *in parallel*. Four cores times 25 milliseconds is 100 milliseconds of CPU time, so the whole 100-millisecond quota is gone after only 25 milliseconds of wall-clock time. The part of the scheduler that enforces quotas, the Completely Fair Scheduler bandwidth controller, or CFS bandwidth controller, then takes the whole cgroup off the CPU. **Every thread, including ones in the middle of a request, freezes for 75 milliseconds.** The kernel records this in `cpu.stat`, incrementing `nr_throttled` and adding to `throttled_usec`. The average CPU graph reads "60%, healthy," while p99 grows 75-millisecond cliffs. This is the single most-missed production diagnosis in container land.

*Pause here: average CPU use is well below the limit. How can the pod be throttled at all?*

Because throttling is judged per 100-millisecond period, not on average. Bursts inside a period spend the quota, even if the rest of the second is quiet. You can be throttled in 30% of periods while average use sits far below the limit. The metric that tells the truth is the ratio of throttled periods to total periods: `container_cpu_cfs_throttled_periods_total / container_cpu_cfs_periods_total`.

**The deploy.** To stop a pod, the kubelet sends the signal SIGTERM, meaning "please terminate," to **process ID 1 in the container only**. There are two traps here. First, the kernel gives PID 1 special treatment: it has no default signal handlers, so an unhandled SIGTERM is simply ignored. If your entrypoint is a shell script that runs your server without `exec`, the shell is PID 1, the signal hits the shell, and it dies there. Your server never hears it. Second, your server must *stop accepting* new work but *finish what's in flight*. uvicorn and gunicorn handle SIGTERM gracefully, but only if the signal reaches them. The fix is to use `exec` in entrypoint scripts so your server replaces the shell as PID 1, or to run a tiny init process such as `tini` as PID 1 to forward signals.

**The endpoint race.** When a pod is deleted, Kubernetes also removes it from the Service's endpoints, *at the same time*, not before. For a few hundred milliseconds, traffic still arrives at a pod that is already shutting down. The boring, correct fix is a `preStop` hook that sleeps for 3 to 10 seconds, so the endpoint update propagates everywhere before the server stops accepting.

**The deadline.** After 30 seconds, or whatever `terminationGracePeriodSeconds` says, the kubelet sends SIGKILL to everything still alive in the cgroup. SIGKILL can't be caught. Requests still in flight vanish mid-byte. If your graceful drain genuinely needs 60 seconds, for example for long-poll connections or big uploads, you must *say so* in the pod spec. The default doesn't care.

## The mental model

Think of a shared office building with a prepaid electricity meter per tenant.

The building is the node, and the building's wiring is the single shared kernel. Each tenant is a container. Tenants can't see into each other's offices, which is what namespaces do. Each tenant has a prepaid meter that gets topped up with a fixed number of units every few minutes; that's the CPU quota and its period. A tenant can plug in as many machines as they like at once, which is like running threads on many cores. But if they plug in four machines, they burn through the top-up four times as fast, and when the units run out, *all* the lights in that office go off until the next top-up. That's throttling. The CPU request is different: it's like a priority share when the building's supply is tight, so tenants who reserved more get a bigger slice. When the building has plenty of spare power, the share doesn't matter at all.

Memory is the office's floor space. You can stack boxes up to the line on the floor, which is `memory.max`. When you hit it, building management first throws out anything clearly disposable, like old newspapers, which is reclaiming cache. If you're still over the line, they don't ask you to slow down. They evict the biggest box-hoarder in your office on the spot. That's the out-of-memory kill.

Closing time is the shutdown signal. Security knocks on the door of the person listed as the office's main contact, which is PID 1, and says "please wrap up, you have 30 minutes." If that person is a receptionist who doesn't pass the message on, which is a shell without `exec`, nobody packs up, and after 30 minutes security clears the room by force.

Where the analogy breaks: a real meter would let you spend slowly over the whole period. The CPU quota is the same, but the point is that bursty parallel work spends it in a few milliseconds. And memory "eviction" isn't the polite Kubernetes eviction you may have read about; this is the kernel killing a process instantly.

The diagram below has three panels. The first is the Kubernetes pod spec. Requests of 500 millicores of CPU and 1 GiB of memory feed two things: the scheduler, which only uses them for bookkeeping to find a node with room, and the cgroup's `cpu.weight`, which sets shares under contention. Limits of 1 CPU and 1 GiB of memory feed `cpu.max`, set to `100000 100000`, and `memory.max`, set to 1 GiB. The second panel is the host kernel, every 100-millisecond period. If the cgroup has used less than its quota, its threads run on any cores. If the quota is spent, it's throttled: all tasks frozen until the period refills, visible in `cpu.stat` as `nr_throttled`. Separately, breaching `memory.max` leads to reclaim and then a cgroup out-of-memory kill. The third panel is pod termination: SIGTERM goes to PID 1, then a 30-second grace period to finish requests and close connections, then SIGKILL, which can't be caught.

```mermaid
flowchart TD
    subgraph k8s ["K8s pod spec"]
        REQ["requests: cpu 500m, mem 1Gi"] --> SCHED["scheduler: find a node\nwith room (bookkeeping only)"]
        REQ --> W["cgroup cpu.weight\n(shares under contention)"]
        LIM["limits: cpu 1, mem 1Gi"] --> QUOTA["cpu.max = '100000 100000'\n(quota µs / period µs)"]
        LIM --> MMAX["memory.max = 1Gi"]
    end
    subgraph kernel ["Host kernel, every 100 ms period"]
        QUOTA --> RUN{"cgroup used < quota?"}
        RUN -- yes --> GO["threads run on any cores"]
        RUN -- "quota spent" --> THR["THROTTLED: all tasks frozen\nuntil period refills\n(cpu.stat: nr_throttled)"]
        MMAX --> OOM["breach → reclaim → cgroup OOM kill"]
    end
    subgraph life ["Pod termination"]
        TERM["SIGTERM to PID 1"] --> GRACE["grace period (30 s):\nfinish requests, close conns"] --> KILL["SIGKILL — not catchable"]
    end
```

## The types, from simple to deep

**Containers are processes, not virtual machines.** A container is ordinary processes wearing namespaces, which limit what they can *see*, and cgroups version 2, which limit what they can *use*. There is no guest kernel. When you run `kubectl exec`, you're dropped into a process tree on the shared host kernel.

**CPU requests.** A request does two things. The scheduler uses it to pick a node with enough unreserved room, which is pure bookkeeping. And it becomes the cgroup's `cpu.weight`, a proportional share that only matters under contention, meaning when there are more runnable tasks than cores on the node. On an idle node, weight does nothing and you can use the whole machine.

**CPU limits.** `limits.cpu: "1"` does **not** mean "one CPU's worth of speed." It means a CFS **bandwidth quota**: 100 milliseconds of CPU time per 100-millisecond period, spendable across *any number of cores*. Eight busy threads burn it in 12.5 milliseconds, and then everything freezes for 87.5 milliseconds. That freeze is your p99. With `limits.cpu: "2"` on a 16-core node and eight busy threads, the eight threads run in parallel on eight cores and spend the 200-millisecond quota in 25 milliseconds; the cgroup is frozen for the remaining 75 milliseconds, every period. Wall-clock: 25 milliseconds on, 75 off.

**Compressible versus incompressible resources.** This is the key idea behind treating CPU and memory completely differently. CPU is compressible: delaying a task costs time, not state, so the kernel can enforce a limit by throttling. Memory is incompressible: you can't take back pages a process depends on without its cooperation. So past the reclaimable cache, the only enforcement is killing the process.

**Memory limits.** `limits.memory` is a kill threshold, not a slowdown. When the cgroup breaches `memory.max` and reclaim fails, the kernel sends SIGKILL, and the container exits with code 137. The mechanics are in [virtual_memory_oom.md](virtual_memory_oom.md).

**Quality of Service classes.** Kubernetes groups pods into three classes based on requests and limits. Guaranteed means requests equal limits for every container. Burstable means some requests are set but don't match limits. BestEffort means nothing is set. When a node runs low on memory, eviction order follows these classes, with BestEffort going first.

*Pause here: should you set requests and limits the same way for CPU and for memory?*

No. For CPU, set requests, and usually skip limits, because CPU is compressible and weight already handles fairness. For memory, set requests equal to limits, because memory is incompressible and overcommitting it leads to eviction or kills.

**Signals and the PID 1 contract.** Pod shutdown is a **signal contract**: SIGTERM, then `terminationGracePeriodSeconds` with a default of 30 seconds, then SIGKILL. If PID 1 in your container ignores SIGTERM, which is the default for PID 1, every deploy is a hard kill. The fixes are `exec` in the entrypoint script, or `tini` or `dumb-init` as the entrypoint.

**Exit codes.** When a process dies from a signal, its exit code is 128 plus the signal number. Exit 143 is 128 plus 15, SIGTERM: the process ended because of the polite shutdown signal, which usually means a normal stop. Exit 137 is 128 plus 9, SIGKILL. SIGKILL has two common senders. One is the cgroup out-of-memory killer; check for `OOMKilled: true` in `kubectl describe pod`. The other is the kubelet's grace-period deadline. A slow-draining app that overruns the grace period exits 137 on every rollout with zero memory pressure. A server that catches SIGTERM, drains and exits cleanly may also exit with 0.

**The endpoint-removal race.** Covered in the walkthrough: endpoint removal and SIGTERM happen concurrently, so a `preStop` sleep of 3 to 10 seconds is the fix.

**Sizing workers inside a quota.** If you must keep a CPU limit, size the number of workers to the quota, not to the node's core count. Roughly, uvicorn workers should be at most the CPU limit rounded up. Four workers under a one-CPU limit is a throttling machine.

Imagine it's 2 a.m. and your pager says a pod restarted with exit code 137. You open the memory graph and it's flat, nowhere near the limit. You check `kubectl describe pod`: no `OOMKilled`. Then you notice the restart lines up exactly with a deploy. The app holds long-poll connections that take up to 45 seconds to drain, and the grace period is the default 30. The kubelet's SIGKILL is the 137. Raise `terminationGracePeriodSeconds`, add a `preStop` sleep, and the restarts stop.

## Opinions worth having

**Set CPU requests, and skip CPU limits for latency-sensitive services.** Requests give you proportional fairness under contention through `cpu.weight`, and burst headroom when the node is idle. Limits buy you throttling cliffs, to protect against a problem, the noisy neighbour, that weight already handles. When this breaks: strict multi-tenancy or chargeback environments where the ceiling *is* the contract. Then set the limit and size workers to fit inside it, so workers roughly match the quota, not the node's cores.

**Memory: requests equal limits, always.** This is argued in [virtual_memory_oom.md](virtual_memory_oom.md): incompressible resources get Guaranteed Quality of Service.

**Every container gets a real PID 1 story.** Use `exec` for your process in the entrypoint, or use `tini`. If you can't say what handles SIGTERM in your container, the answer is "nothing," and every rollout is data-loss roulette.

**Rules of thumb.** The default grace period is 30 seconds. Exit 137 is SIGKILL, from either an out-of-memory kill or grace-period expiry; check `OOMKilled` to tell them apart. Exit 143 is a clean SIGTERM exit. A throttled-period ratio above 5% deserves a ticket. uvicorn workers should be at most the CPU limit rounded up.

## Interview questions

**"CPU limit 2, average utilisation 40%, p99 spikes. Why?"**
CFS quota throttling. Bursts inside each 100-millisecond period exhaust the quota, and all threads freeze until it refills. Prove it with `nr_throttled` and `throttled_usec`, or with the Prometheus throttled-periods ratio. Fix it by removing the limit, raising it, or capping concurrency so it fits the quota.

**"What's actually inside a Kubernetes CPU or memory limit?"**
Cgroup version 2 files. `cpu.max` is the quota-per-period bandwidth. `cpu.weight` comes from the request and is a proportional share under contention. `memory.max` is the reclaim-then-kill threshold. Requests drive scheduling; limits enforce.

**"Requests versus limits: when would you set them differently per resource?"**
For CPU, set requests, and usually not limits, because CPU is compressible and weight handles fairness. For memory, set requests equal to limits, because memory is incompressible and you want to avoid overcommit followed by eviction. Name the Quality of Service classes, Guaranteed, Burstable and BestEffort, and say that eviction order follows them.

**"Your app loses requests on every deploy. Walk through the shutdown path."**
First, does SIGTERM even reach the server as PID 1? Use `exec` or tini. Second, the graceful drain races endpoint removal; add a `preStop` sleep. Third, compare the grace period to the real drain time. Fourth, SIGKILL arrives at the deadline. Four distinct failure points, each with a one-line fix.

**"The container exits 137, but the memory graphs look fine. What else is 137?"**
SIGKILL has two common senders: the cgroup out-of-memory killer, where you'll see `OOMKilled: true`, and the kubelet's grace-period expiry during shutdown. A slow-draining app that overruns the grace period exits 137 on every rollout with zero memory pressure.

## Practice rep

Time box: 60 minutes, pass or fail. Use Docker on any Linux host, or on a Mac through Docker Desktop; the cgroup files are visible inside the container at `/sys/fs/cgroup`. Write your predictions first.

1. **See the knobs, 10 minutes.** Run `docker run -it --rm --cpus=1 -m 256m python:3.12 bash`. Then `cat /sys/fs/cgroup/cpu.max`, `memory.max` and `cpu.stat`. Map each value back to the flags you passed.
2. **Cause throttling, 25 minutes.** Inside the container, run a four-way busy loop, using `multiprocessing` with four processes spinning for 30 seconds. Predict the wall-time slowdown factor compared with an unlimited run, then compare `cpu.stat`'s `nr_throttled` and `throttled_usec` before and after. Re-run with one process, and predict whether throttling still happens.
3. **Signal contract, 25 minutes.** Write a 15-line Python server that traps SIGTERM, logs "draining," sleeps 5 seconds, and exits 0. Run it three ways: as `CMD ["python", "server.py"]`, behind a shell script that doesn't use exec, and behind `sh -c "exec python server.py"`. Run `docker stop` on each, which gives a 10-second grace period. Record the exit codes and whether "draining" was printed.

**Pass:** throttling is reproduced, with `nr_throttled` above zero and the slowdown within two times your prediction. The three shutdown runs produce the expected split: the exec paths drain and exit 0 or 143, the non-exec shell doesn't drain and exits 137. And you can say why in one sentence each.

**Fail:** you skipped any prediction, or you can't explain the non-exec 137 using the words "PID 1."

## Self-check

Five questions, answers at the bottom.

1. `limits.cpu: "2"` on a 16-core node with eight busy threads: describe one 100-millisecond period in the life of this cgroup.
2. Which cgroup file does `requests.cpu` map to, and when does it have any effect at all?
3. Why is memory handled with a kill and CPU with a freeze? What property of the resource forces this?
4. Your entrypoint is `#!/bin/sh\npython server.py`. What happens on `kubectl delete pod`, exactly, and what two one-line fixes exist?
5. What's the difference between exit codes 137 and 143, and what are the *two* common causes of 137?

---

<details><summary>Answers</summary>

1. The eight threads run in parallel on eight cores and spend the 200-millisecond quota in 25 milliseconds. The bandwidth controller freezes the entire cgroup for the remaining 75 milliseconds, and this repeats every period. Wall-clock: 25 milliseconds on, 75 off.
2. `cpu.weight`. It only has an effect under CPU contention on the node, where it sets the proportional share when runnable tasks outnumber cores. On an idle node it does nothing, and you can use the whole machine.
3. CPU is compressible: delaying a task loses time, not state. Memory is not: you can't give back pages a process depends on without its cooperation, so once the reclaimable cache is gone, the only enforcement left is killing the process.
4. SIGTERM goes to `sh` as PID 1, which has no handler and, as PID 1, ignores it. Nothing drains. After 30 seconds, SIGKILL wipes out the whole tree, and you get exit 137 on every deploy. The fixes are `exec python server.py` in the script, or `tini` or `dumb-init` as the entrypoint.
5. 143 is 128 plus 15: the process ended because of SIGTERM, the graceful path. 137 is 128 plus 9, SIGKILL, caused either by the cgroup out-of-memory killer, shown as `OOMKilled: true`, or by the kubelet's grace-period deadline on a pod that didn't drain in time.

</details>
