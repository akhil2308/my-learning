# Serverless vs Containers vs VMs

## In plain words

There are three main ways to run your code in the cloud. You can rent a whole virtual machine and manage everything on it. You can package your app as a container and let a platform like Kubernetes run it. Or you can hand over just a function and let the cloud run it only when something happens. Each step along that line gives you less control and less operational work. The right choice depends on the workload, and most real systems mix all three.

## Why it matters: the problem

Your agent platform has a core API with steady traffic that streams LLM tokens, plus a feature that makes a thumbnail whenever a user uploads a file. Put the thumbnail job on always-on Kubernetes pods and you pay for idle capacity most of the day. Put the core API on Lambda and you hit cold starts, time limits, awkward streaming, a bill that outgrows reserved containers, and a thousand function copies each opening a Postgres connection. Picking the model per workload is a core design decision, and the common answer is containers for the core API and functions for glue and spiky jobs.

## How it works

Follow the thumbnail feature through each model. On a virtual machine you install packages, run a worker, patch the machine and scale it yourself. On Kubernetes you ship an image and Kubernetes keeps pods alive and scales them, but someone runs Kubernetes. On a managed container platform like Cloud Run you hand over the same image with no nodes to manage. On Function-as-a-Service, or FaaS, like AWS Lambda, you upload just the handler: an S3 upload triggers a copy, it runs, and you're billed per millisecond. No uploads, no bill.

The spectrum below lines these up from most control and most operations work on the left to least on the right.

```
More control / more ops                          Less control / less ops
VMs (EC2)  →  Containers on K8s (EKS)  →  Managed containers (Fargate, Cloud Run)  →  FaaS (Lambda)
```

In words: EC2 machines, then Kubernetes on EKS, then Fargate or Cloud Run, then Lambda.

## The mental model

Think of feeding guests. A virtual machine is owning a kitchen: you fix the plumbing yourself, but can cook anything. Kubernetes is running a big shared commercial kitchen: efficient and densely packed, but someone manages the building. A managed container platform is renting a staffed kitchen by the hour. FaaS is a caterer you call per event, paid per plate.

The plumbing is the OS and nodes, the recipe is your image or function, the caterer's drive over is cold start, their fixed leaving time is the execution limit, and the per-plate bill is per-invocation pricing. For a few events a month the caterer is a bargain; feeding a thousand people daily, owning the kitchen is cheaper.

Where it breaks: caterers don't overwhelm your pantry, but a thousand function copies each opening a database connection really do overwhelm Postgres.

## The types, from simple to deep

### Virtual machines

A virtual machine, like EC2 or bare metal, gives you full OS control. You patch, harden, scale and babysit. Choose it for special kernels, GPUs or licensing, extreme performance tuning, or lifting and shifting legacy apps. It's increasingly a niche default.

### Containers on Kubernetes

Your app and its dependencies ship as an image, and Kubernetes handles scheduling, self-healing, scaling and rollouts. The pros are portability, dense packing of many workloads on few machines, a rich ecosystem of autoscalers, service meshes and operators, long-running processes, and any runtime. The con is that **Kubernetes operational complexity is real**: upgrades, networking and RBAC, which is Role-Based Access Control. It's a platform you run, and it's worth it at team and multi-service scale.

### Managed container platforms

Fargate, Cloud Run and App Runner give you containers without node management. This is **the pragmatic middle**: container flexibility with near-serverless operations, and Cloud Run even scales to zero. It costs more per compute-hour than self-managed nodes and has fewer knobs.

### Function-as-a-Service

With Lambda or Cloud Functions you upload a function, and the platform runs it per event, scales from zero to thousands automatically, and bills per millisecond of invocation. The pros are zero idle cost, zero server operations, instant elasticity, and a natural fit for event glue: S3 upload to thumbnail, queue to handler, or cron.

The constraints matter more. **Cold starts** range from milliseconds to seconds and are worse with heavy runtimes and large packages; provisioned concurrency keeps copies warm, for money. Attaching a function to a private network, a VPC, used to add seconds too, but AWS largely removed that penalty in 2019. There are **time limits**, 15 minutes on Lambda, plus payload and memory caps. There are no long-lived connections: WebSockets need API Gateway's separate machinery, and response streaming is possible but limited. Local debugging has friction and each cloud locks you in; keep business logic framework-free behind thin handler adapters.

*Pause here: why would a thousand Lambdas hurt Postgres when a thousand web requests to one container don't?*

Because the container shares one small connection pool across all its requests, while each function copy is its own process with its own connection. This **connection-pool hostility** means thousands of concurrent functions melt Postgres, so you need RDS Proxy, the Data API, or HTTP-native databases.

Last, the **cost inversion at sustained load**. Per-millisecond pricing is a bargain at low or spiky volume and more expensive than reserved containers at steady high volume. Do the math at your traffic.

*Pause here: when does a function beat a container on cost?*

When traffic is low or spiky, so the container would sit idle most of the time. You pay for a container whether or not it's busy, and for a function only while it runs.

Imagine your function-based API goes viral: traffic is now steady and high, and the monthly bill passes what a small cluster would cost. That's the moment to move the core path to containers.

### Comparing them

Operations burden falls from VMs to FaaS. Only FaaS has real cold starts and only FaaS can't do long-running work. Scale-to-zero is native on FaaS and Cloud Run only. At steady high load, dense Kubernetes is cheapest and FaaS worst; at spiky or rare load, the reverse.

Quick reference:

| Dimension | VMs | K8s containers | Managed containers | FaaS |
|---|---|---|---|---|
| Ops burden | highest | high (platform) | low | lowest |
| Cold start | none | none (warm pods) | ~none / small | real |
| Scale-to-zero | no | not natively | Cloud Run: yes | yes |
| Long-running / streaming | ✓ | ✓ | ✓ | ✗ (limited response streaming) |
| Cost @ steady high load | good | best (dense) | ok | worst |
| Cost @ spiky/rare load | poor | poor | good | **best** |
| Startup constraint fit | any | any | any | short, event-shaped |

## Opinions worth having

For a steady-traffic core API, use containers: Kubernetes if you have platform muscle, Fargate or Cloud Run if not. For event glue, cron and spiky or rare workloads, use FaaS. For unpredictable startup and a tiny team, use managed containers or FaaS, and adopt Kubernetes when its ecosystem pays for its complexity, not before. And whatever the model, **the disciplines don't change**: statelessness, observability, timeouts and graceful shutdown apply everywhere. Serverless just enforces some of them by force.

## Related

- `horizontal_scaling_autoscaling.md` for scale-to-zero and cold starts, `stateless_design.md` because FaaS mandates it, and `../../system-design/productionizing.md`.
