# Virtual machines and autoscaling

## In one breath

A virtual machine is a computer you rent, which exists as software on someone else's hardware. Autoscaling means the cloud adds more of them when you are busy and removes them when you are quiet. The difficulty is that a new machine takes time to become useful, and traffic does not wait.

## The problem it solves

Your service runs on two machines. On most days they are idle. On the day of a sale, traffic rises sharply in a few minutes, response times climb and requests fail.

The wrong fix is to buy for the peak and run twenty machines all year. You pay for eighteen idle ones. The other wrong fix is to turn on autoscaling with a rule such as, add a machine when the processor is above eighty percent, and believe the job is done. On the next sale the new machines arrive after the queue has already collapsed, because each needs five minutes to install software and warm up. Or your service was waiting on a slow database, the processor never rose and nothing scaled at all.

The real job has three parts: pick a signal that actually reflects load, make new machines ready quickly and keep enough spare capacity to cover the time it takes.

You meet this under every cloud service, including the nodes that run your Kubernetes cluster, and in the interview question, what happens when traffic grows tenfold?

## Building the picture

Start with one machine. You choose its size, meaning processors and memory, an operating system image and a disk. It works until it fails or fills up.

Add a second machine and a load balancer in front, which spreads requests and stops sending to a machine that fails its health check. Now you can lose one. But this only works if the machines are interchangeable. Anything stored only on one machine, such as uploaded files or sessions, must move to a database, a cache or object storage.

Next, make machines reproducible. Write a template that says which image, size, network and identity to use and what to run at start. Now creating the tenth machine is the same action as the first. Nobody repairs a sick machine by hand; it is replaced.

Then group them. The group has a minimum, a maximum and a desired number. If one dies, the group makes another. This alone, with no scaling rule, is already valuable.

Finally, let something change the desired number. It watches a signal and compares it with a target. Average processor use is the usual first choice. Requests per machine or the length of a queue are often better.

Here is where the simple version breaks. Suppose a new machine needs four minutes. Whatever arrives in those four minutes must be absorbed by the machines you already have. So your target must leave headroom. A target of ninety percent leaves none. A target of fifty percent lets load rise substantially while help is on the way.

It also breaks in the other direction. If you remove machines the moment load dips, you add them again a minute later. This see sawing is called flapping. So removal is made slower and more cautious than addition.

## The mental model

Think of a restaurant on a festival evening.

Tables are capacity. Waiters are machines. The manager watching the queue is the autoscaler. A waiter called in from home takes time to arrive and change, which is the start up delay. So the manager calls before the room is full, and does not send people home at the first quiet minute.

If the kitchen is slow, more waiters do not help. That is scaling the web tier when the database is the limit.

The takeaway line is this. Scale on the thing that queues, and leave room for the time it takes help to arrive.

## The types, going deeper

### The three clouds' names

On Amazon the machines are EC2 instances, the template is a launch template and the group is an Auto Scaling group. On Azure they are virtual machines, grouped in a virtual machine scale set. On Google Cloud they are Compute Engine instances, described by an instance template and grouped in a managed instance group.

All three can spread a group across availability zones, which are separate data centre locations within a region. Do this. It is cheap insurance against the loss of one zone.

### Machine families

Machines come in shapes: general purpose, heavy on processor, heavy on memory, and with graphics processors. Measure what your service actually runs out of before choosing. Small burstable machines are cheap because they offer full speed only for limited periods, and they can surprise you under sustained load. Some families use Arm processors and may cost less for the same work if your software builds for them.

### Health checks and replacement

The group should replace a machine that fails its check. Decide what healthy means. A check that only says the process is up will keep a broken machine in service. A check that also tests the shared database will mark every machine sick when the database stumbles, and the group will replace all of them, making the outage worse. Check the machine's own ability to serve, and watch shared dependencies separately.

### Target tracking

You give a metric and a target, and the platform works out how many machines are needed. Amazon's version creates and manages the alarms itself. It is deliberately more gradual when scaling in, to protect availability. A newly launched instance is not counted in the group's metrics until its warm up time has passed, so set that to the time your application really needs.

### Step and rule based scaling

You write rules: above this, add two; below that, remove one. Azure's autoscale works with rules of this kind. Microsoft's guidance warns about flapping when the two thresholds are too close or when scale out and scale in use different metrics, and the service will skip a scale in that it predicts would immediately cause a scale out.

### Google's autoscaler

Two settings are worth knowing by name. The initialization period tells the autoscaler how long a new machine takes to start, so that it ignores that machine's early readings when deciding to add more; the default is sixty seconds. The stabilization period applies to removal: it keeps enough capacity for the peak seen in that window, ten minutes by default. With several signals, it takes whichever asks for the most machines.

### Schedules and prediction

If you know the rush begins at nine, scale before nine. Scheduled scaling is unglamorous and very effective. Predictive scaling forecasts from history, which helps with daily cycles and not with surprises.

### Spot capacity

All three clouds sell spare capacity cheaply and can take it back. Amazon's spot instances normally give a two minute notice. Azure gives thirty seconds. Google's spot machines let you choose a notice of zero or one hundred and twenty seconds when you create them, with zero as the default, followed by a best effort shutdown period of up to thirty seconds.

Use spot for work that can be repeated: batch jobs, workers pulling from a queue, extra capacity above a reliable base. Do not put your only database there.

### Making scale out fast

Bake software into the image rather than installing at start. Keep container images small. Load what you can before declaring readiness, and do not declare it early. Some clouds also let you keep stopped or pre initialised machines ready to start.

### Scaling down safely

Before a machine is removed, the load balancer should stop sending new requests and let current ones finish, which is called connection draining. Your application should handle the termination signal, stop taking jobs and hand unfinished work back to the queue.

### A walked example

A service handles five hundred requests a second on five machines, so one hundred each. Load tests show a machine stays fast up to about one hundred and sixty.

You set the target at one hundred requests per machine per second. The headroom is sixty percent. New machines take two minutes. You ask, how fast can traffic rise in two minutes? If history says it can double, headroom of sixty percent is not enough, so either lower the target, start faster or add a scheduled increase before the known rush.

You set a minimum of three, across three zones, and a maximum of thirty. The maximum protects your bill and your database. Thirty machines each holding twenty database connections is six hundred connections. If the database allows three hundred, autoscaling will cause the outage. A connection pooler, or a lower maximum, fixes it.

Then you load test the whole thing and watch how long the group takes to catch up.

### Deploying new code to a group

Autoscaling changes how you release. Do not log in and update machines. Build a new image, make a new version of the template and replace machines a few at a time, waiting for each batch to pass health checks before continuing. All three clouds offer a managed way to roll a group forward. Keep the previous template version so that going back is the same operation in reverse.

Watch for the mixed period. While old and new machines serve together, database changes and message formats must work for both. Change the schema first in a way the old code tolerates, release the code, then remove what is no longer used.

### Virtual machines, containers or serverless

Choose a virtual machine when you need control of the operating system, special hardware, long running processes or software that does not containerise well. The price is patching, images and capacity planning. Containers on Kubernetes pack many services onto fewer machines, and the machines underneath still need scaling. Serverless removes the machines from your view and charges by use, with limits on duration and some delay when starting cold. The other docs in this folder go into those two.

### Where the money goes

You pay for machines while they run, whether or not they work, plus disks, network traffic leaving the region and public addresses in some cases. Stopped machines can still cost you for disks. Commitments, such as agreeing to use a certain amount for one or three years, lower the price for the steady base. A common shape is committed capacity for the floor, on demand machines for the daily rise and spot for work that can be repeated.

## In the real world

The warnings in the providers' own documentation describe the failures teams meet. Microsoft documents flapping, where a scale in immediately triggers a scale out, and builds a check to skip such actions. Amazon's documentation describes scaling in more gradually than out, and blocking scale in while new instances are still warming. Google keeps capacity for recent peaks before removing machines. All three have concluded the same thing: adding should be quick and removing should be careful.

## Questions to sit with

### Response times are terrible but processor use is low, and nothing scales. Why?

Think before listening on.

Answer: The work is waiting on something else, such as a database, another service or a fixed pool of connections or threads. Scaling on processor cannot see it. Find where requests queue. Scale on that, or fix the dependency, since more machines may make it worse.

### The group keeps adding and removing machines. What do you change?

Think before listening on.

Answer: Widen the gap between the conditions for adding and removing, lengthen the stabilization or warm up time, use one metric for both directions and check that start up load on new machines is not being read as demand.

### A spike arrives in one minute and machines take five. What are your options?

Think before listening on.

Answer: Autoscaling alone cannot meet it. Keep more headroom, schedule capacity ahead, make start up faster, put a queue in front of work that can wait and shed or limit low priority requests.

### Every instance was replaced during a database blip. What was wrong?

Think before listening on.

Answer: The health check included the database. All machines failed together and the group replaced good machines. Separate the machine's health from dependency health.

### Can you run your whole web tier on spot instances?

Think before listening on.

Answer: It is risky, because many can be reclaimed together. Keep a reliable base for the minimum load, use several machine types and zones for spot capacity and handle the notice.

### Workers consume a queue. What signal do you scale on?

Think before listening on.

Answer: Backlog per worker, or the age of the oldest message, which reflects the delay users feel. Processor use is a poor guide for workers that mostly wait.

## Practice

First, create a group of one to three small machines with a target tracking or equivalent rule, then generate load. You pass if you record the time from load rising to the new machine serving traffic.

Second, terminate a machine by hand. You pass if the group replaces it and no request fails after the load balancer notices.

Third, calculate the maximum database connections your own service could open at maximum scale. You pass if you have the number and the database limit side by side.

## Related docs

The workload identity doc in the identity folder explains the identity attached to a machine. The system design docs on load balancing and scaling cover the design side.

## Sources

- Amazon EC2 Auto Scaling, target tracking: https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-scaling-target-tracking.html
- Amazon EC2, spot interruption notices: https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html
- Microsoft, Azure Spot Virtual Machines: https://learn.microsoft.com/en-us/azure/virtual-machines/spot-vms
- Microsoft, autoscale flapping: https://learn.microsoft.com/en-us/azure/azure-monitor/autoscale/autoscale-flapping
- Google Cloud, Spot VMs: https://docs.cloud.google.com/compute/docs/instances/spot
- Google Cloud, autoscaling groups of instances: https://docs.cloud.google.com/compute/docs/autoscaler
