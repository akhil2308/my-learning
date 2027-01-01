# Horizontal Scaling & Autoscaling

## In plain words

When one machine can't keep up, you can buy a bigger machine, which is vertical scaling, or run more copies side by side, which is horizontal scaling. Bigger machines are simple but run out of road. More copies can grow almost forever, but only if any copy can do any job. Autoscaling lets the platform add and remove copies for you, and it only works if you tell it to watch the right thing.

## Why it matters: the problem

Your FastAPI service runs on Kubernetes in front of Postgres, and a customer campaign doubles traffic over an hour. You turn on the Horizontal Pod Autoscaler and tell it to watch CPU. But the service spends its time waiting on Postgres and slow LLM calls, so CPU sits at 20 percent while requests pile up, and nothing scales. When you fix the signal and it jumps from 10 pods to 40, each pod opens its own database pool and Postgres runs out of connections. You've moved the bottleneck, not removed it.

Scaling out is how almost every web backend, worker fleet and agent runtime grows, and it only works with the discipline below.

## How it works

Follow one scale-up. Traffic rises and each pod's request rate passes your target. The metrics pipeline scrapes it. The autoscaler decides it needs more replicas. The scheduler places the new pods, and if no node has room they wait until a new node is added. Each node pulls the image, the process boots and connects its pools, the readiness probe passes, and the load balancer starts sending traffic.

That chain takes **30 seconds to several minutes**. So autoscaling absorbs trends, not spikes. A slow morning rise suits it. A burst that lands in ten seconds is over before new pods are ready; spikes are handled by headroom you already have plus load shedding.

On the way down, instant scale-down turns small wobbles into removing pods and adding them back, called flapping, which wastes money and churns caches and connections. Kubernetes waits about five minutes by default before scaling down.

*Pause here: you scale from 10 to 40 pods, each with a database pool of 10. What happened to Postgres?*

You went from 100 connections to 400, and Postgres allows 100 by default. That's why the checklist asks you to redo the pool math and put PgBouncer in front.

## The mental model

Think of a restaurant kitchen. Vertical scaling is hiring one superstar chef: nothing else changes, but one person has a speed limit, costs a fortune, and if they call in sick the kitchen closes. Horizontal scaling is adding cooks at more stations. Orders must live on a shared ticket rail, not in one cook's head; that rail is your externalized state in Redis or Postgres. The person handing tickets to whichever cook is free is the load balancer. And the kitchen must survive any one cook walking out, which is "N plus one" thinking.

Autoscaling is the manager calling in cooks from home. They must watch tickets waiting on the rail, not how busy the cooks look. A called-in cook takes twenty minutes to arrive, which is startup lag, and is slow for the first few orders, which is cold start. The Vertical Pod Autoscaler is the manager giving a station a bigger counter; the Cluster Autoscaler is the landlord adding floor space when no station fits.

Where it breaks: adding cooks doesn't weaken the stove, but every pod you add opens its own database connections, so scaling out directly loads Postgres.

## The types, from simple to deep

### Vertical first is legitimate

A bigger box means no code changes and no distributed-systems tax, and a modern box with 64 cores and 512 gigabytes of memory is enormous. The limits: a hardware ceiling, prices that grow faster than linearly at the top end, the fact that redundancy needs at least two machines anyway, and resizes that often mean a restart.

### What horizontal demands

You need stateless services (see `stateless_design.md`), a load balancer, externalized state, and ideally N plus one thinking, so any single node's death is a non-event. Real systems do both: scale up to a sweet-spot instance size with the best price for performance, then scale out.

**Scaling reads is not scaling writes.** Stateless compute scales out trivially. Stateful stores need replication for reads and sharding, meaning splitting data across machines, for writes; see `../database_scaling.md`.

### The three Kubernetes layers

The **Horizontal Pod Autoscaler**, or HPA, adds and removes pod replicas. It's the workhorse. The **Vertical Pod Autoscaler**, or VPA, adjusts each pod's CPU and memory requests and limits. It's mostly a rightsizing recommendation tool; don't mix it with the HPA on the same metric or they fight. The **Cluster Autoscaler** or **Karpenter** adds and removes nodes when pods can't schedule. Without it, the HPA hits a wall at node capacity.

### Choosing the HPA signal

CPU percentage is the default and fine for CPU-bound work. It misleads for I/O-bound services, which show low CPU while drowning in slow downstream calls. Memory is usually a limit concern, not a scaling signal, because many runtimes don't return memory after a spike.

The good signals are custom or external metrics. Requests per second per pod is a direct demand signal. Queue depth, or consumer lag per worker, is the signal for async workers; KEDA, the Kubernetes Event-Driven Autoscaler, makes this easy, including scaling to zero. In-flight concurrency is what Knative uses. The rule: **scale on the resource that saturates first**, found by load testing (`../resilience/capacity_estimation.md`).

### Tuning realities

Scale up fast, scale down slow, with stabilization windows of about five minutes down. Accept that lag is inherent, so spikes belong to headroom and load shedding, not the HPA. Keep minimum replicas at two or more for high availability, with baseline headroom to survive the lag. Set **PodDisruptionBudgets**, which tell Kubernetes how many replicas must stay up during voluntary disruptions, so node drains don't take out every replica.

### Cold starts and warm-up

New capacity is slow at first: image pull, process boot, import or just-in-time compile time, empty local caches, cold connection pools, and TCP slow start, where fresh connections begin with a small sending window. Make the readiness probe pass only when the pod is genuinely ready, with its pool connected and critical caches primed. Keep images small, lazy-load what you can, and consider pre-warmed spare capacity for spiky workloads.

Imagine it's 2 a.m. and a burst hits. Five new pods come up and the load balancer sends each a full share at once. They're cold, so latency spikes, so the autoscaler adds more cold pods. That loop is why **slow start** exists: load balancers like Envoy and the AWS Application Load Balancer give new backends a gradually increasing share.

### Scale-to-zero, scheduled and predictive

Scale-to-zero, through KEDA, Knative or serverless, is perfect for sporadic workers and unacceptable for latency-sensitive APIs unless cold start fits inside your latency target, which is rare.

*Pause here: traffic jumps every weekday at 9 a.m. Why not let the HPA handle it?*

Because it reacts after the metric moves, so the first minutes of the ramp pay for the lag. Scheduled scaling beats reactive scaling for known patterns like that ramp or a month-end batch: you pre-scale before the wave. AWS predictive autoscaling automates this from history.

### Spot instances

Spot or preemptible instances are spare capacity the cloud sells cheaply but can reclaim. For stateless fleets they cut cost by roughly 60 to 90 percent. They require graceful termination handling, and you should never put all replicas on spot.

## Checklist before turning autoscaling on

- [ ] The service is stateless and drains gracefully, handling SIGTERM by finishing in-flight work.
- [ ] The readiness probe is honest, and startup is as fast as you can make it.
- [ ] You know the true bottleneck resource from load tests, and you scale on it.
- [ ] Minimum replicas is at least two, scale-down is stabilized, and PodDisruptionBudgets are set.
- [ ] Downstream can absorb it: **autoscaling your API multiplies pressure on the database**, so the pool math of pods times pool size is re-checked and PgBouncer is in place. Scaling one tier moves the bottleneck; it doesn't remove it.

## Related

- `stateless_design.md`, `../requests/queueing_theory.md` for the headroom math, and `../requests/backpressure_load_shedding.md` for spikes.
- Your Kubernetes decisions in fastapi-large-app-template: one worker per pod plus HPA.
