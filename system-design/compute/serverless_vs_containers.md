# Serverless, Containers and Virtual Machines

## In one breath

These are three ways to run your code, trading control for convenience. With virtual machines you manage the most. With serverless functions you manage the least. The right choice depends on the shape of the work, and most systems mix them.

## The problem it solves

You have code to run. Someone has to provide the machine, install what it needs, restart it when it crashes and add more when busy. The question is how much of that you want to do yourself.

Choose too much control and a small team spends its week patching servers and upgrading clusters. Choose too little and you hit a time limit, a slow first request or a surprising bill.

You meet this when you start any new service, and again when a design interviewer asks "where would this run?"

## Building the picture

Start with a virtual machine. It is a computer you rent. You install the operating system updates, your runtime and your application. You can do anything, and everything is your job.

Next, package your application with its dependencies into a container image. It runs the same on your laptop and in production. Now you need something to decide which machine runs each container, restart failed ones and roll out new versions. Kubernetes does that. You run less by hand, but you now run Kubernetes.

Or let the cloud run your containers. You hand over an image and say how much processor and memory it needs. There are no machines for you to manage. Services such as Cloud Run or Fargate work this way.

Go one step further and hand over only a function. "When a file is uploaded, run this." The platform starts as many copies as there are events, and none when there are none. You pay for the time it runs. This is function as a service, usually called serverless.

The price of that convenience shows up in three places. A function that has not run recently takes time to start, called a cold start. It is limited in how long it may run. And a thousand copies may each open a database connection.

Follow one uploaded photo through a function. The file lands in storage, and storage emits an event. The platform looks for a warm copy of your function and finds none. It starts one, loads your image library, which takes a second or two, and runs your handler. The thumbnail is written and the copy waits. A second upload a moment later reuses it and finishes in a fraction of the time. An hour later the copy is gone.

Now follow a hundred photos uploaded together. The platform starts many copies at once. Nothing queued behind one server, which is the benefit. But each copy that talks to your database brings its own connection, which is the risk.

## The mental model

Think about getting around a city.

Owning a car is the virtual machine: full freedom, and you handle fuel and repairs. A fleet with a dispatcher is containers with orchestration. A hired car with a driver for the day is a managed container service. Taking an auto for one trip is a function: nothing to maintain, you pay per ride, and you may wait for one to arrive.

For one trip a week the auto is clearly cheaper. For twelve trips every day, it is not.

The picture breaks on scale. No city can send you a thousand autos in ten seconds, and a function platform more or less can.

The takeaway line is this. Rent by the ride for bursts, and keep your own seat for steady traffic.

## The types, going deeper

### Virtual machines

**When to pick them.** Special hardware or kernel needs, software with licences tied to machines, very fine performance tuning, or moving an old system without changing it. Also many graphics processor workloads.

**What it costs.** Patching, hardening, scaling and on call work.

**How it fails.** Machines drift apart after manual changes, and nobody can rebuild one. Define them in code and replace rather than repair.

### Containers on Kubernetes

Your image runs in pods. The platform schedules, restarts, scales and rolls out.

**When to pick it.** Several services, long running processes, streaming connections, and a team able to run the platform.

**What it costs.** Real operational complexity: upgrades, networking, permissions and resource settings. Managed Kubernetes removes part of it, not all.

**How it fails.** Wrong resource limits kill pods for memory or slow them by throttling. A single team spends more time on the cluster than the product.

### Managed container services

You give an image and the provider runs it.

**When to pick it.** Small teams that want containers without managing nodes. Often the sensible default.

**What it costs.** A higher price per unit of compute than well packed machines of your own, and fewer settings.

**How it fails.** You need something the platform does not offer, such as a particular sidecar or long background work between requests, and must move.

### Functions

```python
def handler(event, context):
    for record in event["Records"]:
        make_thumbnail(record["s3"]["object"]["key"])
```

This runs when files arrive, and makes a thumbnail for each. There is no server loop in your code.

**When to pick them.** Glue between services, scheduled tasks, file processing and traffic that is rare or very uneven.

**What it costs.** Limits on running time, memory and payload size. At the time of writing, AWS Lambda's standard limit is thirty minutes, raised from the fifteen you will see in older material. Check the current page before quoting it. Harder local testing and some lock in.

**How it fails.** In several specific ways, described next.

### Cold starts

When no warm copy is free, the platform creates one: fetch the code, start the runtime, run your imports. This can take from a fraction of a second to several seconds, longer with large libraries. You can pay to keep some copies warm.

**How it fails.** A rarely used endpoint is slow exactly when a customer tries it. Keep dependencies small and create clients outside the handler so warm copies reuse them.

### Databases from functions

Pause here. Five hundred functions start at once and each opens a Postgres connection. What happens? The database runs out. Put a pooling proxy in between, use a database with an interface over the web, or cap how many functions may run at once.

### Events arrive more than once

Queues and event sources usually deliver at least once, and failed runs are retried. A function that charges or emails must be safe to repeat.

Watch for loops too: a function that writes to the same storage location that triggers it will call itself until someone notices the bill.

### Working out the cost

Take a function that uses half a gigabyte and runs for two hundred milliseconds. Each call costs a tiny fraction of a cent. At a few thousand calls a day, the total is close to nothing, far less than one always running server.

At a thousand calls every second, around the clock, that is about two and a half billion calls a month. Then a few containers running steadily are usually much cheaper. Do the multiplication with current prices before you argue either way.

Include people in the sum. A slightly higher compute bill can be cheaper than an engineer's week spent running a cluster.

### Matching shape to platform

A steady core web service suits containers. Event glue, timers and spiky work suit functions. A tiny team with unpredictable traffic suits managed containers or functions. Adopt Kubernetes when what it offers is worth what it demands.

Long streaming replies, such as tokens from a language model, and held open connections fit containers most naturally. Some platforms support streaming from functions, but check limits and cost, since you may pay while the function only waits.

For an agent platform, a common split is containers for the interface and long agent runs, with functions for small triggers such as "a document arrived." If runs must survive restarts for hours, that is a job for a workflow engine, not a single function.

### Concurrency limits and back pressure

A function platform will happily run very many copies, limited by an account quota. One runaway source can consume that quota and starve your other functions. Reserve a share for important functions and set a maximum for the rest. With a queue in front, the limit becomes useful: work waits in the queue instead of overwhelming what is behind it.

Failed events need a home. Configure how many times to retry and where to put the ones that still fail, called a dead letter queue, and alert on it. Without that, work can disappear quietly after the last retry.

### Observing and debugging

You cannot log in to a function's machine, and often not to a managed container either. So logs, metrics and traces are your only view. Carry one trace identifier from the request through the queue to the worker, using OpenTelemetry for example, and record cold starts separately so they do not hide inside your latency averages.

Local testing is easier if the logic is ordinary Python that you can call directly, with the platform handler only translating the event.

### Moving between them

Choices are not permanent. A container image moves from a managed service to Kubernetes with modest effort. A system built from many functions wired together by provider events is harder to move, because the wiring is the architecture. Keep that wiring in code, so you can at least see it.

A common path is to begin on a managed container service and move only when something specific hurts: cost at scale, a need for special hardware, or a need for something the platform will not run.

## In the real world

Follow one system. Users upload documents. The web application runs as containers and handles requests all day. An upload to object storage triggers a function that checks the file type and puts a job on a queue. Worker containers do the heavy parsing, because it can run for a long time and needs large libraries. A nightly function deletes expired files. Each piece runs where its shape fits.

Notice also what stays the same on every platform: keep no private state, set timeouts, shut down cleanly, and make logs, metrics and traces. Serverless simply forces some of these on you.

## Questions to sit with

One. A report takes two hours to generate. Can a function do it?

Answer: Not as one ordinary run, since function time limits are far shorter. Use a container job, or split it into steps with an orchestrator.

Two. Your function endpoint is fast in testing and slow for the first user each morning.

Answer: A cold start. Reduce what loads at start, keep some instances warm or move it to an always running service.

Three. The database refuses connections during a traffic burst.

Answer: Too many function copies, each connecting. Add a pooling proxy and cap concurrency.

Four. A manager says serverless is always cheaper.

Answer: Cheaper when idle or spiky. At steady high load, reserved machines or containers usually win. Calculate with your own numbers.

Five. How do you limit lock in?

Answer: Keep business logic in plain modules and make the platform handler a thin adapter. Data services lock you in more than the handler does.

Six. A small team of three wants Kubernetes for one service.

Answer: Ask which feature they need that a managed container service lacks. If none, the cluster is mostly extra work.

Seven. An interviewer asks where you would run a queue consumer.

Answer: Depends on the volume and duration. Steady and high goes to containers scaled on lag, occasional and short goes to functions.

## Where people get confused

Serverless does not mean there are no servers. It means they are not your concern.

A container is not a small virtual machine. It shares the host's kernel and isolates processes, which is why it starts quickly.

And these are not stages you graduate through. A large, mature system may use all of them at the same time, each for the work it fits.

## Practice

**Task one, thirty minutes.** Take one service you know and choose where to run each part. **Pass:** each choice names the property of the work that decides it. **Fail:** one platform for everything with no reason.

**Task two, twenty minutes.** Using a provider's current price page, find the traffic level where functions cost as much as an always running container. **Pass:** you show the calculation. **Fail:** you guess.

**Task three, thirty minutes.** Deploy a small function and time the first and tenth calls. **Pass:** you record both and explain the gap. **Fail:** you only read about it.

## Related docs

- [Horizontal scaling and autoscaling](horizontal_scaling_autoscaling.md)
- [Stateless design](stateless_design.md)
- [Connection management](../requests/connection_management.md)
- [Production readiness](../productionizing.md)

## Sources

- [AWS Lambda quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html)
