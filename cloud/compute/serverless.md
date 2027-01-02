# Serverless: functions and containers that appear on demand

## In one breath

Serverless means you give the cloud your code, and it decides how many copies to run, including none. You pay mostly for use and manage no machines. In exchange you accept limits on time and size, a delay when a fresh copy starts and far less control.

## The problem it solves

You need to resize images when users upload them. Uploads arrive in bursts, with hours of nothing.

A server that waits all day is money spent on waiting. One server is too few during a burst.

A function solves this neatly: run once per upload, as many at once as needed, and cost nothing in the quiet hours.

Then someone, encouraged, moves the whole product to functions. The database runs out of connections, because a burst created hundreds of copies and each opened its own. An agent that thinks for a long time is cut off. Users notice a pause on the first request of the morning. And a retried event charges a customer twice.

The wrong conclusion is that serverless is a toy. The right one is that it suits short, stateless, bursty work, and that you must design for repeats and for sudden concurrency.

You meet this in glue code between services, scheduled jobs, webhooks and event processing, and in the interview question, functions or containers?

## Building the picture

Start with a function and a trigger. The trigger may be an HTTP request, a file arriving, a message on a queue or a timer. The platform finds or creates an execution environment, runs your function and returns.

Where does the environment come from? If none is free, the platform must create one: fetch your code, start the runtime and run your start up code. That delay is the cold start. A warm environment is reused for later calls, so anything created outside the handler, such as a client or a connection, survives. You cannot rely on it surviving.

Now concurrency. In the classic model each environment handles one request at a time. A hundred simultaneous requests mean a hundred environments. This is wonderful for scaling and dangerous for anything with a fixed capacity behind you, such as a database. So you cap concurrency, or put a queue between.

Now failure. Events are usually delivered at least once. If your function fails, or succeeds but the acknowledgement is lost, the event comes again. So the function must be safe to repeat, typically by recording an identifier for each event and ignoring ones already handled. Events that keep failing need somewhere to go, a dead letter queue, or they retry until they are silently lost.

Finally, state. Anything that must last goes to a database or object storage. Multi step processes need an orchestrator, not a function that calls a function and waits, which pays for two while one sits idle.

A newer shape blurs the line: you give the platform a container, it runs zero or many instances and each handles many requests at once. That suits web services far better.

## The mental model

Think of taxis compared with owning a car.

A taxi costs nothing while you are not riding. Many can be called at once. You wait a few minutes for one to arrive, you cannot keep your things in it and a long journey every day would be cheaper in your own car.

The wait is the cold start. Many taxis are concurrency. Not leaving things behind is statelessness. The daily long journey is steady heavy load.

The takeaway line is this. Rent by the trip for bursts, own for the steady commute.

## The types, going deeper

### AWS Lambda

Amazon's functions. At the time of checking, a standard function can run for up to thirty minutes, with memory from one hundred and twenty-eight megabytes to about ten gigabytes. Processor power grows with memory, reaching roughly one virtual processor at one thousand seven hundred and sixty-nine megabytes, so more memory can make a function both faster and no dearer.

The default limit is a thousand concurrent executions in a region, shared by all your functions, though new accounts may have less. One noisy function can starve the rest, so reserve or cap concurrency. Payloads are limited, six megabytes each way for a direct synchronous call, so pass large things by reference to object storage.

Provisioned concurrency keeps environments ready to avoid cold starts, at a cost.

### Azure Functions

Microsoft offers several hosting plans. The current serverless one is Flex Consumption, with a default timeout of thirty minutes and no fixed maximum, optional always ready instances and private networking. The older Consumption plan is marked legacy and allows at most ten minutes. Whatever the plan, a function triggered by an HTTP request must respond within two hundred and thirty seconds.

### Google Cloud Run and functions

Cloud Run runs a container and scales it, including to zero. Its distinguishing feature is concurrency per instance: one instance can serve many requests at once, up to a thousand, with a default of eighty, or eighty per virtual processor depending on how the service was created. Google's function offering runs on the same foundation.

For a Python asyncio service that mostly waits on other services, many requests per instance is a large saving. For work that consumes the processor, set concurrency low.

### Orchestrators

For multi step work use Amazon Step Functions, Azure Durable Functions or Google Workflows, or a durable execution engine such as Temporal. They remember progress, retry steps and wait without running your code.

### Cold starts

They depend on the runtime, the package size and what your start up code does. Keep packages small, create clients lazily where possible, and avoid loading large libraries you do not use. Measure at the slow tail. If a user facing path cannot tolerate them, keep instances warm or use a service that always runs one.

### Connections and databases

Open connections outside the handler so warm environments reuse them. Cap concurrency. Put a connection pooler or the provider's database proxy in front of relational databases.

### Cost

You pay per request and for time multiplied by memory, plus extras for warm capacity. For spiky and light traffic this is very cheap. For a service busy all day, a container or machine is usually cheaper. Do the arithmetic with your own numbers before deciding.

### A walked example

Payment webhooks arrive from a provider.

The tempting design is one function that verifies, updates the database and sends a receipt. Under a burst it opens hundreds of connections, and a slow email service makes it time out, so the provider retries, and some customers get two receipts.

The better design has a small function that only verifies the signature, writes the event to a queue and replies quickly. A second function consumes the queue with a concurrency cap the database can stand. It records each event identifier in the same transaction as the update, so a repeat does nothing. Receipts go to another queue. Events that fail several times land in a dead letter queue with an alarm.

Every piece is small, and the burst is absorbed by the queue, not by the database.

### Retries, and who does them

Know who retries for each trigger. For a direct call, the caller decides. For an asynchronous call, the platform retries on your behalf. For a queue, the message returns to the queue when you do not acknowledge it. Each behaves differently, and retries stacked at several layers multiply: three layers each trying three times can become twenty-seven calls on a struggling dependency. Choose one layer to retry, add backoff and random delay and set an overall deadline.

When a function processes a batch from a queue, one bad message can cause the whole batch to be redelivered. Where the platform lets you report which items failed, do so, so that the good ones are not repeated. Make handlers safe to repeat anyway.

### Security

Each function should have its own identity with only what it needs. One shared role across all functions means a bug in the least important one can reach everything. Treat the event as untrusted input, including file names and message bodies. Keep secrets in a secret manager, and cache them in the warm environment with a sensible lifetime.

### Observability

There is no machine to log into, so what you emit is all you have. Log with the request or event identifier, record cold starts, duration, memory used and throttles, and propagate trace context through queues. Alert on the age of the oldest message, errors, throttled invocations and anything in the dead letter queue. A dead letter queue nobody watches is only a slower way of losing data.

### Local development and lock in

Testing is harder when the platform provides the triggers. Keep the business logic in plain functions that you can test without the cloud, and keep the handler thin: parse the event, call the logic, map the result. That also limits lock in. The code moves easily; the wiring of triggers, permissions and retries does not, so describe it as infrastructure code.

## In the real world

The limits in the providers' documentation shape real designs. Amazon's small synchronous payload limit is why uploads go straight to object storage with a temporary link. Azure's fixed response time for HTTP triggered functions is why long jobs return an identifier and are polled. Google's per instance concurrency is why one Cloud Run instance can replace many single request functions for an input and output heavy service.

### What changes if volume grows a hundredfold

Walk the same design forward. The receiving function is still cheap and quick. The queue absorbs more. The consumer's concurrency cap now decides how fast you drain, and that cap is set by the database, so the database is the real limit. You can batch writes, process several events in one transaction or partition the work by customer so that one busy customer does not delay the rest. Watch the age of the oldest event; when it keeps climbing, you are not keeping up, and adding functions will not help if the database is full.

At sustained high volume, compare cost again. A consumer that is busy all day is often cheaper as a long running container reading the same queue. Moving it is easy if the handler was thin, which is the reason to keep it thin.

This is also the shape of a good answer to a design question: name the limit, say what protects it, say what you monitor and say what would make you change the design.

## Questions to sit with

### The database reports too many connections after a traffic spike. Why?

Think before listening on.

Answer: Each environment holds its own connections and the platform created many. Cap concurrency, use a proxy or pooler and buffer with a queue.

### Customers were charged twice. What is missing?

Think before listening on.

Answer: Idempotency. Events and retries can repeat. Record a unique identifier with the effect and pass an idempotency key to the payment provider.

### Should a long agent run be a function?

Think before listening on.

Answer: Usually not. It waits a lot, may exceed limits and must resume after failure. Use a durable workflow or a long running worker, with functions at the edges.

### First requests in the morning are slow. Options?

Think before listening on.

Answer: Reduce start up work and package size, keep some instances warm or choose a service with a minimum instance. Decide whether the delay is worth paying to remove.

### When is Cloud Run style concurrency harmful?

Think before listening on.

Answer: When requests are processor heavy or the code is not safe to run concurrently. Then instances fight themselves, so lower the setting.

### How do you choose between a function and a container service?

Think before listening on.

Answer: Traffic shape, duration, start up sensitivity, state, connection needs and cost at expected volume. Bursty short glue suits functions. Steady web services suit containers.

### Does serverless mean no operations?

Think before listening on.

Answer: No. There are no machines to patch, but you still own permissions, retries, limits, cost, monitoring, deployment and what happens to failed events. Much of the work moves from servers to configuration, so keep that configuration in infrastructure code and review it like code.

## Practice

First, deploy a function that logs whether it was a cold start, and call it after pauses of different lengths. You pass if you can report both timings.

Second, send the same event twice to a consumer you wrote. You pass if the effect happens once.

Third, calculate monthly cost for one real endpoint both as a function and as a small always on container. You pass if you show the request rate where they cross.

## Related docs

Containers and Kubernetes in this folder. The system design doc on serverless compared with containers.

## Sources

- AWS Lambda quotas: https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html
- Microsoft, Azure Functions hosting and scale: https://learn.microsoft.com/en-us/azure/azure-functions/functions-scale
- Google Cloud Run concurrency: https://docs.cloud.google.com/run/docs/about-concurrency
