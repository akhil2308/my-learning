# Containers and Kubernetes in the cloud

## In one breath

A container packs your program with everything it needs, so it runs the same way everywhere. Kubernetes runs many containers across many machines and keeps them in the state you asked for. The three big clouds each run Kubernetes for you, which removes some of the work and leaves a surprising amount with you.

## The problem it solves

Your service works on your laptop and fails on the server, because the server has an older library. You fix that by building a container image. Now you have twelve services, three copies of each, on several machines.

Someone has to decide which copy runs where, restart the ones that crash, stop sending traffic to the ones that are not ready and roll out new versions without an outage. A folder of shell scripts does this until the night a machine dies.

The wrong fix is to move to Kubernetes and assume reliability arrives with it. You then get pods killed for memory with no obvious message, deployments that drop requests on every release and a service that restarts itself for ever because a database was slow.

The fix is to understand the few promises Kubernetes makes, and the few it expects from you in return.

You meet this in most backend jobs, and in the interview question, what happens when you deploy a new version?

## Building the picture

Start with one container. An image is a frozen filesystem plus a command. A container is a running process from that image, isolated from others but sharing the machine's kernel. It starts in moments and is not a virtual machine.

Now you need it to stay running. In Kubernetes the unit is a pod, which holds one container or a few that belong together. You rarely create pods directly. You create a deployment that says, I want three copies of this image. A controller compares what you asked for with what exists and fixes the difference, over and over. That loop is the heart of the system.

Pods come and go and their addresses change, so you need a stable name in front of them. That is a service. It sends traffic to whichever pods are currently ready.

Which machine gets a pod? The scheduler decides, using what you declare the pod needs. Those declarations are requests. Separately you set limits, which are the most it may use. This is where people are caught. A processor limit slows the container down when it is reached; it is not killed. A memory limit is different: a container that goes past it can have its process killed by the kernel, and Kubernetes restarts it. You see the reason OOM killed, meaning out of memory, and exit code one hundred and thirty-seven.

How does Kubernetes know a pod is healthy? You tell it, with probes. A readiness probe failing removes the pod from traffic but leaves it running. A liveness probe failing restarts the container. A startup probe holds off the others while a slow application boots.

Finally, releases and shutdowns. When a pod is deleted, Kubernetes sends a termination signal, waits for a grace period of thirty seconds by default and then kills whatever is left. Removing the pod from traffic happens alongside, not strictly before. So a pod can receive a request after being told to stop. A short delay before shutting down, and finishing requests in progress, closes that gap.

## The mental model

Think of a restaurant chain with a manager who reads from a card.

The card says three cooks on every shift. If one goes home sick, the manager calls another. The cooks are pods, the card is the deployment and the manager is the controller. The serving counter, which customers use without knowing which cook made the food, is the service. A cook who is not yet ready gets no orders, which is readiness. A cook who has fainted is replaced, which is liveness.

The takeaway line is this. You declare what should be true, and the system keeps making it true, including when what you declared was wrong.

## The types, going deeper

### Managed Kubernetes on the three clouds

Amazon's is the Elastic Kubernetes Service, EKS. Microsoft's is Azure Kubernetes Service, AKS. Google's is Google Kubernetes Engine, GKE.

In all three the provider runs the control plane, the part that stores the desired state and makes decisions. By default you still look after the worker machines, their size and upgrades, and everything you deploy.

Each also offers a more managed mode. Amazon has EKS Auto Mode, which takes over provisioning and patching nodes. Google has Autopilot, where you mostly declare pods. Azure offers an automatic variant as well. Pick more management when your team is small. The price is less control over the machines and some restrictions.

### Container services without Kubernetes

If you have a few services and no need for Kubernetes features, there are simpler options: Amazon's Elastic Container Service, Azure Container Apps and Google Cloud Run. You give them an image and they run it. Pick these first when you can. You give up the wide ecosystem and some control, and gain far less to operate.

### Requests and limits, properly

Requests drive placement and reserve capacity. Set them from observed use. Too low and pods crowd a machine and fight. Too high and you pay for idle machines.

Set a memory limit close to what the process truly needs, with headroom for spikes. For processor limits, be careful: throttling shows up as mysterious slowness while average use looks low. Many teams set processor requests and leave the limit off for latency sensitive services, then watch the effect on neighbours.

Python needs thought here. A process with several worker processes multiplies memory. Decide workers per pod and pods per node together.

### Probes that do not hurt

A liveness probe should answer only, is this process stuck beyond recovery? Do not check the database in it. If the database slows, every pod fails liveness, all restart together and you have turned a slowdown into an outage.

A readiness probe may reflect whether this pod can serve now. Even there, be cautious with shared dependencies, since all pods failing readiness at once leaves no one to answer.

For an asyncio service, a blocked event loop makes the probe itself time out. That restart is then a symptom of blocking code.

### Scaling

Two levels scale separately. The horizontal pod autoscaler changes the number of pods from a metric. A node autoscaler adds machines when pods have nowhere to go. A new node takes minutes, so keep spare room if traffic rises quickly.

### Releases

A rolling update replaces pods a few at a time. Control how many may be unavailable and how many extra may be created. Add a disruption budget so that node upgrades do not remove too many at once. Spread replicas across zones.

### Networking, storage and identity

Traffic from outside usually arrives through an ingress or a gateway backed by a cloud load balancer. Keep databases outside the cluster in a managed service unless you have a good reason and the skill. Give each workload its own identity, as the workload identity doc describes, and restrict which pods may talk to which with network policies.

### A walked example

Your FastAPI service drops a handful of requests on every release.

You watch a deployment. The old pod receives the termination signal and exits at once, while the load balancer is still sending it traffic for a second or two. Some in flight requests are cut.

You add a short pause before shutdown, make the server stop accepting new connections and finish current ones, and set a grace period longer than your slowest normal request. You set readiness so that a new pod receives traffic only after its connection pools are open. You release again under load and count errors: none.

Then you notice one more thing. A long running agent request takes ninety seconds, and your grace period is thirty. No setting makes that comfortable. The right answer is to move long work to a queue or a durable workflow, so that a pod can be replaced without losing it.

### Debugging in order

When a service on Kubernetes misbehaves, go from the outside in. Is the deployment asking for what you think, and did the latest rollout finish? What state are the pods in: pending means they cannot be placed, image pull errors mean the node cannot fetch the image, a crash loop means the process starts and dies. Read the pod's events before its logs, since placement and probe failures are only in the events. For a crashed container, ask for the previous container's logs, not the new one's. If pods are healthy and traffic still fails, check that the service selects them, that they are ready and that a network policy is not blocking.

Saying that sequence aloud is a strong interview answer, because it shows you know which layer owns which failure.

### Images that behave

Build small images with only what runs. Use a multi stage build so that compilers do not ship. Pin versions, so that the same source gives the same image. Run as a user without root rights. Never bake secrets into a layer, since deleting the file in a later step does not remove it from the earlier one. Scan images, and rebuild them regularly to pick up patched base layers.

Start up time is a feature. A large image delays every scale out and every recovery, because a new node must pull it first.

### Configuration and secrets

Keep configuration outside the image, in config maps and secrets or in the cloud's secret manager. A Kubernetes secret is only encoded by default, not magically protected: control who can read it and encrypt the store. Remember that a changed value does not reach a process that read it into an environment variable at start, so a restart is needed.

## In the real world

The Kubernetes documentation spells out the termination flow that causes the dropped requests above: the grace period starts, the stop signal is sent and the pod's endpoints are marked not ready alongside, with a forced kill when time runs out. Teams meet it on their first busy release. The same documentation is clear that processor limits throttle while memory limits lead to processes being killed, which explains two of the most common production puzzles.

Here is how to tell that story in an interview. Say what you saw, errors only during releases. Say what you checked, the order of the termination signal and the removal from traffic. Say what you changed and why each change was needed. Then say what you did not solve, the long requests, and where they should go. That last part is what separates someone who has run a system from someone who has read about one.

## Questions to sit with

### A pod restarts every few hours with exit code one hundred and thirty-seven. What do you do?

Think before listening on.

Answer: Check the last state for an out of memory reason. Look at memory over time. A steady climb suggests a leak or an unbounded cache; spikes suggest large requests or too much concurrency. Fix the cause, then set the limit with honest headroom.

### Latency is bad but processor use looks low. What might be happening?

Think before listening on.

Answer: Throttling against a processor limit, which happens within short intervals and hides in averages. Check the throttling metric. Also consider a blocked event loop or a slow dependency.

### All pods restarted when the database slowed. Why?

Think before listening on.

Answer: The liveness probe checked the database. Make liveness check only the process, and handle a slow database with timeouts and shedding.

### When would you not use Kubernetes?

Think before listening on.

Answer: A few stateless services, a small team and no need for its features. A managed container service runs the image with far less to operate.

### Pods are stuck pending. Where do you look?

Think before listening on.

Answer: The pod's events. Usually no node has room for the requests, or a zone, label or taint rule cannot be satisfied, or the node autoscaler has reached its maximum.

### What happens, step by step, when you deploy a new image?

Think before listening on.

Answer: The deployment creates a new set of pods, the scheduler places them, nodes pull the image, containers start, readiness passes, the service starts sending traffic, then old pods are signalled to stop, drain within the grace period and are removed.

## Practice

First, run a small local cluster, deploy a service with a memory limit and allocate past it. You pass if you find the reason and exit code yourself.

Second, send steady load during a rolling update. You pass if you can show zero failed requests, after first showing some.

Third, make the liveness probe depend on a fake dependency, slow it and watch. You pass if you can explain the restarts and then fix the probe.

## Related docs

The workload identity doc in the identity folder, the virtual machines and autoscaling doc in this folder and the serverless doc beside it.

## Sources

- Kubernetes, pod termination: https://kubernetes.io/docs/concepts/workloads/pods/pod-termination/
- Kubernetes, probes: https://kubernetes.io/docs/concepts/workloads/pods/probes/
- Kubernetes, resource management for containers: https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/
- Amazon, what is EKS: https://docs.aws.amazon.com/eks/latest/userguide/what-is-eks.html
