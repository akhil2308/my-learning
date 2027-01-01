# Connection Management: HTTP Versions, Keep-Alive & Pooling

## In plain words

Before two machines can exchange a single request, they have to set up a connection, and that setup costs several network round trips. Reusing a connection that's already open is almost free. So well-built services open connections rarely and reuse them constantly, through keep-alive and connection pools. Newer HTTP versions also let one connection carry many requests at once. Most "mysterious latency" and "connection refused under load" problems trace back to getting this lifecycle wrong.

## Why it matters: the problem

Your FastAPI service calls an LLM gateway over HTTPS. Someone writes `async with httpx.AsyncClient() as client:` inside the request handler, so every request opens a brand-new connection. Each one pays a TCP handshake and a TLS handshake before sending anything, and at 50 milliseconds per round trip that's 100 milliseconds of pure overhead per call. Under load, the service also burns through local ports and starts throwing "cannot assign requested address."

Meanwhile the same service scales to 20 pods, each with a database pool of 10, and Postgres refuses connections because its default limit is 100. Connections are expensive to create and cheap to reuse, and the discipline of managing them shows up in every service-to-service call, every database pool, and every load balancer config.

## How it works

Follow one new HTTPS connection. The block below shows what has to happen before your request's first byte is sent.

```
TCP handshake:        1 RTT   (SYN → SYN-ACK → ACK)
TLS 1.3 handshake:    1 RTT   (TLS 1.2: 2 RTTs)
= 2 RTTs before any data.  At 50ms RTT → 100ms of pure overhead per new connection.
```

An RTT is one round trip time. The TCP handshake, SYN, then SYN-ACK, then ACK, costs one round trip. The TLS 1.3 handshake costs one more; older TLS 1.2 costs two. So you spend two round trips before any data, which at a 50-millisecond round trip is 100 milliseconds of overhead.

Even then, the connection is slow at first. **TCP slow start** means a new connection begins with a small congestion window, the amount of data it may have in flight, and ramps up. A fresh connection is slow even after it's established.

Now the reused path. The second request on an open, warmed-up connection skips all of that and goes straight to sending. That's why **reusing connections, through keep-alive and pooling, is the single biggest cheap win** for service-to-service latency.

## The mental model

Think of phoning a busy office. A new connection is dialing the number, waiting through the menu, verifying your identity, and only then asking your question. Keep-alive is staying on the line and asking your next question straight away. A connection pool is your company keeping a few lines to that office permanently open, so any colleague can grab a free one. HTTP/2 multiplexing is one line where you can ask many questions at once and get answers in any order.

Map it: dialing is the TCP handshake, verifying identity is TLS, the line is a connection, the company's set of open lines is the pool, and the office's limit on simultaneous callers is Postgres `max_connections`.

Where it breaks: a phone line doesn't silently die while you're holding it. TCP connections do. A load balancer can close an idle one, and your side won't know until it tries to talk. That's the idle-timeout gotcha below.

## The types, from simple to deep

### HTTP/1.1

Keep-alive is the default, so a connection is reused for sequential requests. But there's **one request at a time per connection**. That's why browsers open around six parallel connections per host and why services need connection pools. It also suffers **head-of-line blocking at the HTTP level**, or HOL blocking: a slow response blocks everything queued behind it on that connection.

### HTTP/2

HTTP/2 adds **multiplexing**: many concurrent streams over one TCP connection, so HTTP-level head-of-line blocking is gone. It also adds header compression, called HPACK, and server push, which is deprecated in practice; Chrome has removed it.

Its remaining flaw is **TCP-level head-of-line blocking**. TCP delivers bytes strictly in order, so one lost packet stalls all streams on the connection. That's noticeable on lossy networks like mobile.

gRPC runs on HTTP/2, and that's where its multiplexed, streaming RPC comes from. For internal services, HTTP/2 between the gateway and services, often h2c, which is HTTP/2 in cleartext without TLS, cuts connection counts dramatically.

### HTTP/3 and QUIC

HTTP/3 runs over QUIC, which runs over UDP. QUIC reimplements reliability per stream, so a lost packet stalls only its own stream. TLS 1.3 is built into the transport, so setup takes zero to one round trip; zero applies when resuming a previous session. It also supports **connection migration**, so you can move from WiFi to cellular without reconnecting.

It wins on mobile, lossy and high-latency edges. CDNs and major browsers widely support it already, while internal service traffic mostly stays on HTTP/2.

*Pause here: HTTP/2 removed head-of-line blocking. Why did we still need HTTP/3?*

Because HTTP/2 removed it at the HTTP layer only. Underneath, TCP still delivers in order, so one lost packet stalls every stream. HTTP/3 moves reliability into per-stream QUIC, fixing the transport-level version.

### HTTP client pools

Creating a client per request means paying the handshake tax per request. Use **one shared client per process**, like this.

```python
# One AsyncClient for the app lifetime (FastAPI lifespan), not per request
client = httpx.AsyncClient(
    limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    timeout=httpx.Timeout(5.0, connect=2.0),
)
```

You create this once in FastAPI's lifespan and share it across all requests. `max_connections` caps total open connections at 100, `max_keepalive_connections` keeps up to 20 idle ones warm for reuse, and the timeout gives 5 seconds overall with 2 seconds to connect, so a dead upstream fails fast.

### Database pools: the sizing math

Here's the formula that catches people.

```
total DB connections = pool_size × workers_per_pod × pods
must be  <  Postgres max_connections (default 100!) with headroom
```

Multiply the pool size by worker processes per pod and by pods, and the total must stay under Postgres `max_connections`, which defaults to just 100, with headroom left over.

Every Postgres connection is a separate operating-system **process**, costing roughly 5 to 10 megabytes plus scheduler overhead. More connections don't mean more throughput: past roughly two to four times the number of cores, throughput drops.

At scale, use **PgBouncer** in transaction-mode pooling. It multiplexes thousands of client connections onto tens of server connections. Know the caveat: transaction mode breaks session-level state, such as session advisory locks, `SET` commands and `LISTEN`. Prepared statements used to break too; PgBouncer 1.21 and later can support them in transaction mode if you configure `max_prepared_statements`.

The symptom of pool exhaustion is requests hanging while they wait for a connection. Configure a pool timeout so they fail fast and visibly instead.

### TCP gotchas that bite in production

**TIME_WAIT exhaustion.** The side that closes a connection holds the port in a state called TIME_WAIT for about 60 seconds on Linux. A proxy opening and closing thousands of short connections a second runs out of ephemeral ports, the temporary local ports for outgoing connections, and you see "cannot assign requested address." Fix it with keep-alive and pooling, so there are fewer closes, a wider ephemeral port range, and the `tcp_tw_reuse` setting.

**Idle timeout mismatches.** Imagine it's 2 a.m. and you see random connection resets and latency spikes on quiet traffic. The cause: your load balancer kills idle connections at 60 seconds, but the client pool keeps them for 120. The client picks a connection the load balancer already closed, sends on it, and gets a reset. The rule is **client idle timeout less than server or load balancer idle timeout**, plus TCP keepalive probes.

**Nagle versus delayed ACK.** Nagle's algorithm batches small writes, delayed ACK holds back acknowledgments, and together they can add latency to small writes. The `TCP_NODELAY` option turns Nagle off. Most HTTP libraries already set it; it matters for custom protocols.

**Half-open connections.** If the peer died without sending a FIN, the closing signal, you only find out on your next write or through keepalive probes. That's another reason for aggressive client timeouts.

### WebSockets and long-lived connections at scale

Each open socket holds memory and a file descriptor on the server, so a million idle connections is a memory and file-descriptor problem before it's a CPU problem. Raise `ulimit` and tune the kernel. Load balancers must support them, meaning Layer 7 with upgrade handling, and idle timeouts need ping and pong heartbeats. Horizontal scaling adds a problem: user A on node 1 and user B on node 2 need cross-node delivery through Redis pub/sub or a message broker; see `async_request_patterns.md`.

*Pause here: 3 pods, 4 Uvicorn workers each, pool size 10. Are you safe on a default Postgres?*

No. That's 10 times 4 times 3, or 120 connections, already over the default of 100, before you leave room for migrations, admin sessions or an autoscaler adding pods.

## Practice rep (60 min, pass/fail) — Session 9 [INTERVIEW-CRITICAL]

Demonstrate the two failure modes this doc describes, with numbers.

1. **Pool exhaustion.** Build a FastAPI app that calls a slow upstream, a local endpoint doing `asyncio.sleep(2)`, through a shared `httpx.AsyncClient(limits=Limits(max_connections=5))`. Fire 50 concurrent requests, and measure p50 and p99 and where requests spend time, pool wait versus upstream. Then raise the limit to 50 and measure again. Write the two-line explanation using Little's Law: concurrency equals requests per second times latency.
2. **New-connection tax.** Send the same 50 requests with a *fresh* `AsyncClient` per request, the anti-pattern, versus the shared client, against an HTTPS endpoint. Measure the handshake overhead difference, using the `time_appconnect` thinking from `fundamentals/networking/tcp_request_walkthrough.md`.
3. **Head-of-line blocking, as a conceptual check.** In five sentences or fewer, explain which head-of-line blocking HTTP/2 fixes and which it cannot, the TCP-level kind, and what HTTP/3 changes.

**Pass:** both measurements are recorded, with the attribution of pool wait versus upstream time correct, and the head-of-line answer distinguishes stream-level from transport-level blocking.
**Fail:** any measurement is skipped, or the head-of-line answer conflates the two layers.

## Related

- `async_request_patterns.md`, `queueing_theory.md`, and `../../system-design/productionizing.md` section 7 for pool sizing.
