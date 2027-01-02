# Stateless Design and Session Externalisation

## In one breath

A service is stateless when any copy of it can handle any request. Nothing about a user is remembered only inside one process. The state does not disappear. You move it to systems that are built to keep it.

## The problem it solves

You run three copies of a web application. A user logs in, and the first copy remembers that in its memory. The next click lands on the second copy, which has never heard of them. They see the login page again.

So you make the load balancer always send that user to the first copy. It works until you deploy. The first copy restarts, and every user it was holding is logged out, some of them halfway through paying.

Statelessness removes the question "which server?" from correctness. It becomes only a question of spreading load. Deployments, autoscaling and recovery from crashes all become easier once that is true.

You meet it whenever you run more than one replica, which in Kubernetes is nearly always.

## Building the picture

Start with one process holding everything in variables: who is logged in, what is in the cart, an uploaded file on its disk. With one copy this is fine.

Add a second copy. Anything kept in memory now exists in only one place. So move the login session into Redis. The browser holds a random identifier in a cookie, and whichever copy receives the request looks up that identifier.

Next, the uploaded file. It was saved on the first copy's disk. Put it in object storage instead, and keep only its address in the database. The local disk becomes a scratch pad that may be wiped at any time.

Then the scheduled task. "Send the nightly report" lived inside the application, and with three copies it sends three reports. Give it to one external scheduler, or make the copies compete for a lock.

Then counters. A limit of a hundred requests per user, counted in memory, becomes three hundred with three copies. Count in Redis.

Now test it. Delete any one copy, at any moment. If a user notices more than perhaps one retried request, something is still hiding inside a process.

One kind of state remains even then: the request being processed right now. So a copy that is told to stop should finish what it has and accept nothing new. That is graceful shutdown.

Follow a checkout across two copies. The user adds a book to the cart. Copy one writes it to Redis under the session identifier. The user adds a pen, and copy two reads the same cart and adds to it. Then copy one is replaced during a deployment. The user pays, and a brand new copy three handles it. It reads the cart, creates the order in Postgres and uses an idempotency key so that a retry cannot create a second order. The user never knew that three different processes served them.

## The mental model

Think of a bank where any teller can serve you.

Your account is in the central system, not in a teller's head. You join whichever queue is shortest. A teller can go to lunch and nobody loses money.

Now imagine a teller who keeps your half finished form in their drawer. You must queue for that person. When they leave, your form leaves with them.

The picture breaks for a phone call. Once you are talking to one person, you stay with them until it ends. An open connection is like that, and it needs its own handling.

The takeaway line is this. Keep the many copies forgetful, and push memory into the few systems built for it.

## The types, going deeper

### Server side sessions

The cookie holds only a random identifier. The session lives in Redis with an expiry.

```python
sid = request.cookies.get("sid")
session = await redis.get(f"session:{sid}") if sid else None
if session is None:
    raise HTTPException(status_code=401)
```

These lines read the identifier from the cookie, look the session up in the shared store and refuse the request if there is none.

**When to pick it.** When you need to log someone out immediately, or the session holds more than a few fields.

**What it costs.** A lookup on every request, and a store that must stay up.

**How it fails.** Redis evicts sessions because memory is full, and users are logged out at random. Keep sessions apart from disposable cache data, and check the eviction policy.

### Tokens held by the client

The server gives the client a signed token containing claims, such as the user identifier and expiry. Any copy can verify the signature without looking anything up. A JSON web token is the common form.

**When to pick it.** Service to service calls, and short lived identity that many services must check.

**What it costs.** You cannot easily take a token back before it expires, and large tokens travel with every request.

**How it fails.** Long expiry plus a stolen token means long access. Or the server accepts a token without properly checking the signature and expected algorithm. Also remember that signed is not secret: anyone holding the token can read its contents.

Many systems combine the two: a short lived token for identity, with Redis holding a list of revoked ones and any heavier session data.

### Sticky sessions

The balancer pins a client to one server by cookie or address.

**When to pick it.** As a temporary support for an old application that keeps sessions in memory.

**What it costs.** Uneven load, since long lived users gather on old servers, and new servers stay quiet.

**How it fails.** The pinned server dies and the session dies with it.

### Files and local disk

Uploads go to object storage, often directly from the browser using a short lived upload link, so your service never carries the bytes. Temporary files are fine inside one request. Anything needed by a later request must be somewhere shared.

**How it fails.** It works in development with one copy, and in production the second copy cannot find the file.

### Local caches

Keeping a copy of reference data in memory is fine if it is only a speed up over a shared truth. The answer must still be correct when the cache is empty or old.

**What it costs.** Copies may disagree for a while.

**How it fails.** A permission or price is cached for an hour, one copy is refreshed and another is not, and users see it change back and forth.

### Background work and "the one instance"

A task that must run once needs a scheduler such as a Kubernetes cron job or a workflow engine, or a lock in Redis or Postgres. Saying "we only run one replica" is not a design. During a rolling deployment there are briefly two.

A task started inside the web process after sending the response is also state. Restart the process and it is gone. Put work that matters on a durable queue.

### Connections that stay open

A WebSocket or an event stream belongs to one copy for its lifetime. You cannot remove that. What you can do is keep the durable facts elsewhere, publish messages through a shared channel so the right copy delivers them, and let clients reconnect to any copy and resume from a saved position.

### Graceful shutdown

When Kubernetes stops a pod it sends a termination signal, waits a set time and then kills it. During that time the pod should stop receiving new requests and finish current ones. Removing it from the load balancer is not instant, so a short pause before closing helps.

**How it fails.** The application exits at once and in flight requests fail on every deployment.

### Where state belongs

Databases, message brokers and some stream processors are stateful on purpose. They get replication, careful failover and persistent disks. The aim is not a system without state. It is a small number of places that hold it well.

For an agent service this means the conversation and the graph's progress live in a database through a checkpointer, not in a Python dictionary. Then any replica can continue the run, and a restart does not lose it.

### Two requests at once

Moving state outside creates a new problem: two copies may change the same item together. If both read a cart, add an item and write it back, one addition is lost. Use an atomic operation in the store, or a version number that makes the second write fail and retry. Inside one process a lock might have hidden this. Across processes only the shared store can decide.

### The price of moving state out

Every lookup is now a network call. It is usually fast, but it adds up if a request makes twenty of them. Fetch what you need together. Set a short timeout, and decide what the application does when the store is slow.

You have also concentrated risk. The copies are disposable, but the session store and database are not. Give them replication, backups and monitoring in proportion to how much now rests on them.

### Configuration is state too

If a setting is changed by hand on one running copy, the copies now differ and a restart silently undoes the change. Keep configuration in the environment or a configuration store, apply it to every copy, and make changes through deployment.

The same applies to a file someone installed by hand inside a running container. If it is not in the image, it does not exist after the next restart.

## In the real world

The twelve factor application guidelines say processes should be stateless and share nothing, with lasting data in a backing service. They call sticky sessions a violation that should never be relied on, and suggest a store with expiry, such as Redis, for session data.

Follow one request to see it working. A user uploads a photo. The first copy gives the browser an upload link, and the file goes straight to object storage. The browser then tells the application it is done, and that call lands on the third copy. It reads the session from Redis, writes a row in Postgres and queues a resize job. A worker on another machine does the resizing. No step depends on which copy handled the step before.

## Questions to sit with

One. Users are logged out on every deployment.

Answer: Sessions are in process memory. Move them to a shared store or a signed token, and then remove sticky routing.

Two. Your nightly email goes out three times.

Answer: The schedule runs inside each copy. Use one external scheduler and make sending safe to repeat.

Three. A security team wants instant logout, and you use tokens with a one day life.

Answer: Shorten the token life and use refresh tokens, or keep a revocation list checked on each request. Say that this gives back some of the lookup you avoided.

Four. An interviewer asks whether a stateless service can have a cache.

Answer: Yes, if losing it changes only speed and not correctness.

Five. Your agent keeps conversation history in a dictionary and you want two replicas.

Answer: Move the history and run state to a database or Redis keyed by conversation, and guard against two replicas working on the same conversation at once.

Six. Redis, which holds all sessions, fails. What happens?

Answer: Nobody can be authenticated, so it is now a critical component. It needs replication and failover, and you should know whether users must log in again afterwards.

Seven. A pod is killed while charging a card.

Answer: Graceful shutdown helps for planned stops, but not for crashes. The operation itself needs an idempotency key so a retry on another copy is safe.

## Where people get confused

Stateless does not mean there is no data. It means the process is replaceable.

A connection pool is state too, but it is only a convenience. Losing it costs a reconnect and nothing else.

And a token does not make a system stateless if every request still looks up the user and their permissions. That may be perfectly sensible. Just describe it honestly.

A last check is to ask what a new copy needs before it can serve. If the answer is only configuration and connections, you are in good shape. If it is "it must copy data from an existing one," there is state hiding.

## Practice

**Task one, thirty minutes.** Run two copies of a small FastAPI application with login sessions in memory, behind Nginx. Watch logins break, then move sessions to Redis. **Pass:** you can kill either copy and stay logged in. **Fail:** you test with one copy only.

**Task two, twenty minutes.** List everything one of your services keeps in memory or on disk. **Pass:** each item is marked safe to lose or given a new home. **Fail:** you answer "nothing" without reading the code.

**Task three, thirty minutes.** Send a slow request and stop the process during it. **Pass:** the request completes and new ones are refused. **Fail:** the caller gets an error.

## Related docs

- [Horizontal scaling and autoscaling](horizontal_scaling_autoscaling.md)
- [Authentication and authorisation](../security/authn_authz.md)
- [Consensus and coordination](../data/consensus_and_coordination.md)
- [Async request patterns](../requests/async_request_patterns.md)

## Sources

- [The twelve factor app: processes](https://12factor.net/processes)
