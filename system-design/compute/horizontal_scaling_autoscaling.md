# Horizontal Scaling and Autoscaling

## In one breath

You can make one machine bigger, or you can add more machines. Autoscaling adds and removes them for you. It works well only when you measure the right thing, and it is always a little late.

## The problem it solves

Traffic is low at night and high at nine in the morning. If you buy for the peak, you pay for idle machines most of the day. If you buy for the average, the peak knocks you over.

And one machine, however large, is still one machine. When it fails, you are down.

You meet this with web services, background workers, queue consumers and model inference servers.

## Building the picture

Start with one server. It gets slow. Move to a bigger one, with more processors and memory. This is vertical scaling. Nothing in your code changes, which is a real advantage. But there is a largest machine, the price climbs steeply near the top, and it is still a single point of failure.

So add a second server beside the first. This is horizontal scaling. Now a load balancer must share requests, and neither server may keep private memory that the other needs. In exchange, one can die and you continue.

Who decides how many? At first a person watches a graph and adds servers. Then you let software do it: if servers are busy, add more, and if they are idle, remove some.

Busy measured how? Processor use is the usual default. But a service that mostly waits on a database can be drowning while its processor is nearly idle. Measure what actually runs out.

Then there is delay. The software notices, decides, schedules a new instance, downloads the program and waits for it to become ready. That takes tens of seconds, sometimes minutes. A sudden spike has already done its damage. So you keep spare room, and shed load while new capacity arrives.

Finally, the new instance is not immediately as good as the old ones. Its caches are empty and its connections unopened. Give it a little traffic first.

And adding application servers sends more work to whatever is behind them. The database does not grow by itself.

Follow a spike second by second. At noon traffic doubles. Existing pods absorb it using their spare room, and their processor use climbs from fifty to ninety percent. Within a minute or so the metrics arrive and the autoscaler asks for more pods. The scheduler places them, the image is pulled, the application starts and connects to the database, and readiness passes. Perhaps two minutes have gone. Only now does load per pod fall.

If the spare room had been only ten percent, those two minutes would have been errors. That is why the target is set well below a hundred percent. The gap between your target and full capacity is what you live on while waiting.

## The mental model

Think of billing counters in a supermarket.

One very fast cashier is vertical scaling. More counters is horizontal. A manager who opens a counter when queues grow is autoscaling. The new cashier takes a few minutes to arrive and log in, so a good manager opens it while queues are still short, and does not close it the moment one queue empties.

If all counters share one card payment machine, opening more counters only makes a longer queue for that machine.

The picture breaks a little. A shopper sees the queue. Your autoscaler sees only the numbers you chose to send it.

The takeaway line is this. Scale on the thing that fills up first, and keep headroom for the time it takes to react.

## The types, going deeper

### Vertical scaling

Give the machine more resources.

**When to pick it.** First, especially for a database. It is simple and modern machines are very large.

**What it costs.** A restart to resize in many setups, and a steep price at the top.

**How it fails.** You reach the largest size with no plan for what comes next.

### Horizontal scaling

Add copies. Stateless compute scales this way almost trivially. Data does not. Reads scale with replicas, and writes need partitioning.

**When to pick it.** Services that must survive a failure, or that outgrow one machine. A common approach is to pick an instance size with good value and then add more of that size.

**What it costs.** Load balancing, shared state and more moving parts.

**How it fails.** A hidden shared limit, such as a database or a lock, means more copies do not help.

### The three layers in Kubernetes

The horizontal pod autoscaler changes the number of pods. The vertical pod autoscaler adjusts how much processor and memory each pod asks for, and is most useful as advice on sizing. A cluster autoscaler, or a tool such as Karpenter, adds machines when pods cannot be placed.

Without the third, new pods sit pending. And do not let the horizontal and vertical ones react to the same measure, or they fight.

### The core calculation

```
desired = ceil(current_replicas * current_value / target_value)
```

Four pods running at ninety percent against a target of sixty gives four times ninety divided by sixty, which is six pods. The word "ceil" means round up.

Processor targets are a percentage of what each pod requested. If the request is set wrongly, every decision is wrong.

### Choosing the signal

Processor use suits work that computes. Requests per second for each pod follows demand directly. Number of requests in progress suits services that mostly wait. For workers, the queue length or consumer lag is the best signal, and the age of the oldest item is better still. Memory is usually a poor signal, because many programs do not give memory back.

**When to pick custom measures.** Whenever a load test shows that processor use is not what saturates. A tool such as KEDA scales on queue length and can go down to zero.

**What it costs.** A metrics pipeline that the autoscaler depends on.

**How it fails.** The metric stops arriving. Or the signal does not fall when you add pods, such as latency caused by a slow database, and the autoscaler climbs to its maximum and makes things worse.

### Speed and stability

Scale up quickly and down slowly. Kubernetes waits five minutes by default before scaling down, so a brief dip does not remove pods you need again at once. Removing and adding rapidly is called flapping, and it empties caches and resets connections.

Keep at least two replicas, preferably spread across zones. A pod disruption budget tells the cluster how many may be taken away during planned maintenance.

### Cold starts

A new instance must fetch its image, start, import libraries, open connections and perhaps load a model. Make the readiness check pass only when it can really serve. Keep images small. Some load balancers raise traffic to a new instance gradually, called slow start.

**How it fails.** Readiness passes too early, the new pod receives a full share, responds slowly and drags down the averages.

### Scheduled and predictive scaling

If traffic rises at nine every weekday, add capacity at half past eight. Do not wait for the graph. Some clouds forecast from history.

**When to pick it.** Regular daily patterns, known launches and sales.

**How it fails.** The event moves and you have paid for nothing, or arrive unprepared. Keep reactive scaling on as well.

### Scale to zero

With no work, run nothing. The first request then waits for a start.

**When to pick it.** Occasional background jobs and development environments.

**What it costs.** A slow first response.

**How it fails.** A user facing request waits many seconds.

### Cheap interruptible machines

Spot or preemptible instances are much cheaper and can be taken back at short notice. They suit stateless and retryable work.

**How it fails.** Every replica is on them and all disappear together. Keep a base on ordinary machines.

### The downstream problem

Pause here. Each pod keeps a pool of twenty database connections. The autoscaler goes from five pods to thirty. What happens to Postgres?

It is asked for six hundred connections where it had a hundred before, and refuses most of them. Autoscaling moved the failure to the database. Set a maximum replica count that the database can bear, use a connection pooler, and shed load above it.

### How much headroom

Queueing theory says waiting grows sharply as a resource approaches full use. That is why many teams target somewhere around sixty to seventy five percent. It is a starting rule of thumb, not a law. Load test to find where your own latency bends.

Also plan for losing capacity. With three zones, losing one removes a third of your pods. The remaining two thirds must carry the load without collapsing, at least until replacements start.

### Workers are a different problem

For background workers, the question is how quickly the backlog must clear. Suppose a thousand messages arrive each second and one worker handles a hundred. You need ten just to keep pace. If sixty thousand are already waiting and you want them gone in ten minutes, you need another hundred a second, which is one more worker. Calculate it; do not guess.

Scaling workers down needs care, since killing one mid task means the task runs again. Let them finish and make tasks safe to repeat.

### Watching the autoscaler itself

Graph the desired count, the actual count and the signal together. A gap between desired and actual means pods cannot start, perhaps for lack of machines. A desired count pinned at the maximum means you are out of room and should hear about it before users do.

## In the real world

The Kubernetes documentation describes the horizontal pod autoscaler as updating a deployment or stateful set to match capacity to demand, by running more pods.

Walk through a morning. At eight there are three pods, each at thirty percent. A scheduled rule raises the minimum to eight before nine. At nine traffic triples, and the pods sit near sixty percent. A campaign email adds more, and the autoscaler requests twelve. Two cannot be placed, so the cluster autoscaler adds a machine. A few minutes later they are ready. In between, the spare room absorbed the rise. At noon traffic falls, and pods are removed gradually.

## Questions to sit with

One. Latency is terrible but processor use is twenty percent, and nothing scales.

Answer: The service is waiting on something. Scale on requests in progress or queue length, but first check whether more pods would even help.

Two. Autoscaling reached its maximum and errors rose.

Answer: Probably a shared dependency is saturated, and more pods add pressure. Look at database connections and latency, then cap and shed.

Three. Why do you need spare capacity if you autoscale?

Answer: Scaling takes time. The headroom carries the increase during that time, and covers a failed instance.

Four. Your Kafka consumers lag and you have twelve partitions. You scale to thirty consumers.

Answer: Only twelve can be active in one group, and the rest sit idle. Add partitions, or make each message faster to process.

Five. Pods keep appearing and disappearing every few minutes.

Answer: The target is too tight or the signal too noisy. Lengthen the scale down window and use a smoother measure.

Six. How would you autoscale a model server on graphics processors?

Answer: Processor use tells you little. Use waiting requests or batch queue depth, and expect slow starts because models are large, so keep warm spares.

Seven. An interviewer asks when you would not autoscale.

Answer: Steady predictable load, very slow starting services, or a database. A fixed, well sized fleet can be simpler and safer.

## Where people get confused

Autoscaling is not a defence against sudden spikes. It follows trends. Spikes are handled by headroom, queues and load shedding.

It also does not fix a memory leak or a slow query. It hides them for a while and charges you for it.

And a high maximum is not safety. It is a promise to pay, and to press harder on the database.

Before turning it on, check five things: the service keeps no private state, it shuts down cleanly, its readiness check is honest, you know what saturates first, and what sits behind it can cope with the maximum.

## Practice

**Task one, forty minutes.** Load test a small service that calls a slow dependency. **Pass:** you name what saturated first, with numbers, and the signal you would scale on. **Fail:** you pick processor use without testing.

**Task two, twenty minutes.** For thirty replicas at your pool size, calculate database connections. **Pass:** you show it against the limit and state a maximum replica count. **Fail:** no number.

**Task three, thirty minutes.** In a local cluster, set an autoscaler and time the path from rising load to a ready pod. **Pass:** you record each stage. **Fail:** you assume it is instant.

## Related docs

- [Stateless design](stateless_design.md)
- [Queueing theory](../requests/queueing_theory.md)
- [Backpressure and load shedding](../requests/backpressure_load_shedding.md)
- [Capacity estimation](../resilience/capacity_estimation.md)
- [Database scaling](../database_scaling.md)

## Sources

- [Horizontal pod autoscaling, Kubernetes documentation](https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/)
