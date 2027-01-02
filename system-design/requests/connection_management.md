# Connection Management: HTTP Versions, Keep Alive and Pooling

## In one breath

Opening a network connection costs time before any real work starts. Reusing it costs almost nothing. Many strange production problems, such as random slowness or "cannot connect" errors under load, come from connections being opened, held or closed badly.

## The problem it solves

Your service calls another and each call takes a hundred and fifty milliseconds. The other team says they answer in ten. Where did the rest go?

Often, into setting up a new connection for every call. Or into waiting for a free database connection that never shows up in your query timings. Or a request is sent down a connection that a load balancer silently closed a minute ago.

You meet this whenever services call services, whenever an application talks to Postgres, and whenever clients hold streams open.

## Building the picture

A connection begins with a short exchange to agree that both sides are there. This is the TCP handshake, and it takes one round trip. Securing it takes another round trip with TLS version 1.3, or two with version 1.2.

So with fifty milliseconds between the two machines, a new secure connection spends a hundred milliseconds before your request even leaves.

There is a second cost. A new connection starts cautiously, sending only a little data until it learns how much the network can take. This is called slow start. A fresh connection is slower even after it opens.

So keep it open and use it again. That is called keep alive.

Now your service has many requests at once. With the older HTTP version 1.1, one connection handles one request at a time. So you keep several open ones ready and lend them out. That set is a connection pool.

A pool has a size. If all are in use, the next request waits for one. That wait is invisible unless you measure it.

Databases make this sharper. Each Postgres connection is a separate process on the database machine. Ten copies of your service, each with four worker processes and a pool of twenty, can open eight hundred connections. Postgres allows one hundred by default.

Finally, connections die quietly. Something in the middle drops an idle one, and neither end is told. The next use fails. So the side that reuses connections should give up on idle ones before the other side does.

Follow one call with numbers. Your service and the payment service are fifty milliseconds apart, there and back. The other side needs ten milliseconds of work. With a new secure connection you pay fifty for the TCP handshake, fifty for TLS, then fifty to send the request and receive the answer, plus ten of work. That is a hundred and sixty milliseconds, of which only ten were the work.

With a connection already open, you pay fifty for the request and reply, plus ten. Sixty milliseconds. Nothing in either service's code changed. The difference is entirely whether you kept the connection. This is also why the server's own timing says ten while the caller sees far more.

## The mental model

Think of phone calls to a supplier.

Dialling, waiting and saying hello takes time. If you will ask ten questions, stay on the line. An office with five phone lines can hold five conversations, and the sixth person waits for a free line.

Hanging up and redialling for each question is the new connection per request mistake. A line that went dead while you were silent is the idle timeout problem.

The picture breaks with newer protocols, where one line can carry many conversations at once.

The takeaway line is this. Reuse connections, size the pool on purpose, and measure the wait for it.

## The types, going deeper

### HTTP version 1.1

Connections are kept open by default, but each carries one request at a time. Browsers open around six per site. A slow response blocks whatever is queued behind it on that connection. This is called head of line blocking.

**When to pick it.** It works everywhere and is easy to debug.

**What it costs.** Many connections to get concurrency.

**How it fails.** A pool too small for your traffic makes requests queue.

### HTTP version 2

Many requests share one connection as separate streams, which is called multiplexing. Headers are compressed. The gRPC system is built on it.

It removes blocking between requests at the web level, but not underneath. All streams ride on one TCP connection, which delivers bytes in order. One lost packet stalls them all until it is resent.

**When to pick it.** Service to service traffic and gRPC.

**What it costs.** One long lived connection can stick to one backend. A load balancer that only sees connections will send all of that client's requests to the same server. You need balancing that understands requests.

**How it fails.** After you scale out, new servers sit idle because existing connections never move. Limit connection age so clients reconnect.

### HTTP version 3

This runs over a protocol called QUIC, built on UDP. Each stream recovers from loss on its own, so one lost packet stalls only its own stream. Security is built in, so setup takes one round trip, and can take none when reconnecting, though data sent that way can be replayed and should be safe to repeat. A connection can also survive a switch from wifi to mobile data.

**When to pick it.** Mobile users and lossy, distant networks. Content delivery networks offer it readily.

**What it costs.** Some networks block UDP, so clients fall back, and tooling is younger.

### Client pools

```python
client = httpx.AsyncClient(
    limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    timeout=httpx.Timeout(5.0, connect=2.0),
)
```

Create one client when the application starts and share it. In FastAPI, the lifespan handler is the place. Creating a client for every request pays the full handshake every time.

The second number limits how many idle connections are kept. The timeout also covers waiting for a free connection from the pool.

**How it fails.** A response is never read or closed, the connection is never returned, and the pool drains slowly.

### Database pools

Multiply pool size by worker processes per pod by number of pods. Keep the total safely under what the database allows, leaving room for administration and for deployments, when old and new pods run together.

More connections do not mean more throughput. Beyond a small multiple of the processor core count, extra active queries compete and total work falls.

Little's law helps: connections needed equals queries per second multiplied by seconds per query. Five hundred queries a second, each taking ten milliseconds, need about five busy connections on average. Add headroom for spikes.

Pause here. You hold a database connection while calling a model that takes eight seconds. How many requests per second can a pool of twenty serve? About two and a half. Release the connection before slow outside calls.

Set a timeout for getting a connection, so exhaustion fails visibly instead of hanging.

### PgBouncer

This is a small proxy that shares few real database connections among many clients. In transaction mode a server connection is yours only for one transaction.

**When to pick it.** Many application processes or serverless functions.

**What it costs.** Features tied to a session stop working, such as session level advisory locks, the listen command and session settings. Prepared statements at the protocol level can work in this mode, but only when PgBouncer is configured for it.

**How it fails.** A setting made by one request appears to vanish, or leaks to another.

### Problems at the network layer

The side that closes a connection first keeps its port reserved for a while, in a state called time wait. Opening and closing thousands a second can use up all ports, giving "cannot assign requested address." Reuse connections.

Make your client's idle timeout shorter than the server's or load balancer's, or you will send on dead connections.

A peer that crashes sends no goodbye, leaving a half open connection. Timeouts and periodic probes find it.

Small writes can be delayed when two efficiency features interact, known as Nagle's algorithm and delayed acknowledgement. Most web libraries already turn the first one off.

### Long lived connections

Every open stream or WebSocket uses memory and a file descriptor. Many idle connections hit those limits long before the processor is busy. Load balancers need upgrade support and longer idle timeouts, and you need periodic pings.

### Where people get confused

Keep alive in HTTP and keep alive probes in TCP are different things. The first means reuse this connection for more requests. The second is the operating system occasionally checking that the other side still exists.

A pool is not only a cache of connections. It is also a limit on concurrency. When you set the size, you decide how many calls can hit the other side at once, which protects it.

And a bigger pool is not a fix for a slow query. It moves the queue from your application into the database, where it is harder to see and does more damage.

### What to measure

Record how long requests wait for a connection, how many connections are in use and how often new ones are created. A rising creation rate means something is closing them. A rising wait with a fast database means the pool is too small or connections are held too long.

Put these next to request latency on the same dashboard. In a trace, give the wait for a connection its own span, so a slow request shows at a glance whether it was waiting or working.

## In the real world

PgBouncer's feature list spells out what transaction pooling gives up, including session level advisory locks and the listen command, and says to use it only when the application avoids them.

A common production surprise is a deployment that briefly doubles the number of pods, and with them the number of database connections.

## Questions to sit with

One. A call takes a hundred and fifty milliseconds but the server reports ten. Where do you look?

Answer: New connection setup, waiting in the client pool and network time. Log connect time and pool wait separately.

Two. Errors appear after quiet periods, and the first request fails.

Answer: An idle connection was closed by something in the middle. Shorten the client's idle timeout and retry safe requests once.

Three. You add servers behind gRPC and they stay idle.

Answer: Existing long connections stay where they are. Balance at the request level or set a maximum connection age.

Four. "Too many connections" appears during every deployment.

Answer: Old and new pods overlap. Size for the peak, lower pool sizes or add PgBouncer.

Five. Database processor use is low but requests wait for connections.

Answer: Connections are held while doing something else, such as calling an outside service inside a transaction. Move that call out.

Six. An interviewer asks what HTTP version 2 fixes and what it does not.

Answer: It removes request level blocking by multiplexing. Loss still stalls every stream because TCP is ordered. Version 3 fixes that with independent streams over QUIC.

Seven. A serverless function connects to Postgres and the database runs out of connections during a spike.

Answer: Each instance opens its own, and the platform can start hundreds. Put a pooler such as PgBouncer in between, keep each instance's pool tiny, and cap how many instances may run.

Eight. A background worker keeps one connection open for days and starts failing each morning.

Answer: Something closes it overnight while it is idle. Check the connection before using it, set a maximum age so the pool replaces it, and handle one reconnect cleanly.

One more to think about. How do you choose between a short and a long connection timeout? Keep the connect timeout short, because a healthy network connects quickly and a long wait only hides a dead host. Give the read timeout enough for the real work, based on measured slow percentiles.

## Practice

**Task one, sixty minutes, pool exhaustion.** Call a local upstream that sleeps two seconds through a shared client limited to five connections. Fire fifty requests at once and measure median and ninety ninth percentile, separating pool wait from upstream time. Raise the limit to fifty and repeat. **Pass:** both runs recorded, with a two line explanation using Little's law. **Fail:** you cannot say how much was waiting.

**Task two, thirty minutes, the new connection tax.** Send fifty requests to a secure endpoint with a fresh client each time, then with one shared client. **Pass:** you measure and explain the difference. **Fail:** you skip the measurement.

**Task three, five sentences.** Explain which head of line blocking HTTP version 2 fixes, which it cannot, and what version 3 changes. **Pass:** you separate the stream level from the transport level. **Fail:** you mix them.

## Related docs

- [Async request patterns](async_request_patterns.md)
- [Queueing theory](queueing_theory.md)
- [Production readiness](../productionizing.md)
- [TCP request walkthrough](../../fundamentals/networking/tcp_request_walkthrough.md)

## Sources

- [PgBouncer features](https://www.pgbouncer.org/features.html)
