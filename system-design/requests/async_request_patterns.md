# Async Request Patterns: Polling, Webhooks, SSE, WebSockets

## In plain words

Normal HTTP is a quick question and a quick answer. That breaks in two situations. Sometimes the work takes too long to answer on the spot, like processing a video or running a long LLM job. Other times the server needs to tell the client something without being asked, like a new chat message or the next LLM token. This doc covers the four standard ways to handle that: polling, webhooks, Server-Sent Events and WebSockets, and when to pick each.

## Why it matters: the problem

Your "generate report" endpoint runs a LangGraph agent for three minutes. Hold the HTTP request open and the load balancer's idle timeout kills it at 60 seconds, the client retries, and now two agents run. Separately, your chat UI needs tokens as the model produces them, not one blob after 20 seconds. These patterns are everywhere: Stripe and GitHub webhooks, ChatGPT-style token streaming, chat and games over WebSockets, and polling behind every "your export is ready" feature.

## How it works

Follow the report through the simplest pattern, **202 plus polling**. The flow below shows the client starting the job, then checking on it.

```
POST /reports            → 202 Accepted, {"job_id": "abc", "status_url": "/jobs/abc"}
GET  /jobs/abc           → {"status": "processing", "progress": 0.4}
GET  /jobs/abc  (later)  → {"status": "done", "result_url": "/reports/xyz"}
```

The POST returns immediately with status 202, meaning Accepted, a job ID and a URL to check. The server enqueues the job on Celery, ARQ or SQS, and stores its status keyed by job ID in Redis or the database. Workers update that status as they go. The client polls the status URL, first seeing 40 percent progress, and later "done" with a link to the result.

To upgrade: a browser can open a Server-Sent Events stream for live progress, another company's server can get a webhook call when the job ends, and if the user can also steer the agent mid-run, both sides need to talk, which is a WebSocket.

## The mental model

Think of a dry cleaner. **Polling** is dropping off your suit with a ticket and calling every so often to ask "is it ready?" **Webhooks** are leaving your phone number so they call you, which only works if you have a phone that can receive calls. **Server-Sent Events** are staying on an open line while they narrate: "washing, pressing, done." **WebSockets** are an open line where you can also talk back: "actually, no starch."

The ticket is the job ID, your phone number is the registered webhook URL, and the narration is the event stream. Where it breaks: the cleaner can always find your phone line, but your servers can't easily find a user's open connection, because it's pinned to one node among many. That's the scaling section.

## The types, from simple to deep

### Pattern 1: 202 plus polling

This is the baseline for long-running work. The client polls with **backoff**, for example waiting 1 second, then 2, then capping at 5, and the server can hint with a `Retry-After` header. The pros are that it's dead simple, passes every firewall, is stateless and works for any client. The cons are that latency equals the polling interval, and most requests are wasted.

The **long polling** variant has the server hold the GET open until the status changes or a timeout of about 30 seconds, and then the client immediately asks again. You get near-real-time latency with plain HTTP, at the cost of a held connection per waiting client.

### Pattern 2: Webhooks

Webhooks are server-to-server callbacks, the model Stripe and GitHub use. The client registers a URL, and you POST to it when a job finishes or an event occurs.

Delivery is **at-least-once**, so consumers must be idempotent, meaning they dedupe on the event ID. Sign payloads with an HMAC header, a keyed hash, so receivers can verify it's really you, and receivers must check timestamps to stop replays. Retry with backoff on any non-2xx response, then send to a dead-letter queue, and offer a reconciliation API, like "list events since X," because some endpoint will always be down while you send.

Receivers should acknowledge fast: return 2xx immediately and process asynchronously, because slow receivers stall your dispatcher. And webhooks only work when the consumer has a server, so not for browsers or mobile apps.

*Pause here: your webhook dispatcher retried, and the customer's system created the same order twice. Whose bug is it?*

Both sides share it, but the contract says delivery is at-least-once. The receiver must dedupe on the event ID. Your part is sending a stable event ID and documenting that guarantee.

### Pattern 3: Server-Sent Events

Server-Sent Events, or SSE, are a single long-lived HTTP response that streams `data:` frames from server to browser, one way. The browser has a native API, `EventSource`, with **automatic reconnection and Last-Event-ID resume** built in, so after a drop it tells the server the last event it saw.

SSE is the right tool for one-way streams: notifications, live dashboards, progress updates, and **LLM token streaming**, which is what ChatGPT-style UIs use. Because it's plain HTTP, it works through proxies and load balancers and is trivially load-balanced. You do have to disable response buffering, for example with the `X-Accel-Buffering: no` header for Nginx. It's text-only and one-directional, so client-to-server messages still go over normal POSTs.

Here's an SSE endpoint in FastAPI that streams LLM tokens.

```python
# FastAPI SSE
@app.get("/stream")
async def stream():
    async def gen():
        async for chunk in llm_tokens():
            yield f"data: {json.dumps(chunk)}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")
```

The inner generator loops over tokens as the model produces them. Each yield writes one SSE frame: the word `data:`, the JSON chunk, and a blank line that ends the event. `StreamingResponse` with the `text/event-stream` media type keeps the response open and flushes each frame as it's yielded.

### Pattern 4: WebSockets

A WebSocket is a persistent TCP connection upgraded from HTTP, where both sides can send at any time. It's the right tool when the **client also streams**: chat, multiplayer games, collaborative editing, live trading UIs.

The costs are real. Connections are stateful, which the next section covers. You need heartbeats, ping and pong frames, to detect dead connections. You must build your own reconnection and missed-message recovery, because nothing is built in, so you design the resume semantics. And you need care with load balancers and idle timeouts.

**Don't reach for WebSockets when SSE suffices.** Sending one-way updates over WebSockets is paying for bidirectional complexity for nothing.

### Scaling stateful connections

SSE and WebSockets share this problem. Connections pin users to specific nodes, so a message for user B must reach the node holding B's connection. The flow below shows the standard fix.

```
API/worker → publish("user:B", msg) → Redis Pub/Sub / Kafka →
   every gateway node subscribed → the node holding B's socket delivers
```

Any API server or worker publishes the message to a channel for user B, on Redis Pub/Sub or Kafka. Every gateway node subscribes, and only the node actually holding B's socket delivers it.

That **pub/sub backplane**, using Redis pub/sub or NATS, is the standard answer, and you shard channels as fan-out grows. If you need targeted routing instead of broadcast, keep a presence registry of which user is on which node in Redis. On deploy, drain connections: notify clients, let them reconnect elsewhere, and resume through Last-Event-ID or sequence numbers. Managed escape hatches include Pusher, Ably, AWS API Gateway WebSockets, and Socket.IO with its Redis adapter.

Imagine it's 2 a.m. and you deploy the chat gateway. Ten thousand WebSockets drop at once, every client reconnects in the same second, and messages sent during the gap are lost because nobody designed resume.

*Pause here: you stream LLM tokens over SSE and users report the text arrives in one big chunk at the end. Where do you look?*

At buffering in the middle. A proxy like Nginx is buffering the response, so disable it with `X-Accel-Buffering: no` or the proxy setting.

### Choosing

Long job and any client: polling. Long job and a server consumer: webhook plus reconciliation API. One-way stream to a browser: SSE. True two-way realtime: WebSocket. Massive broadcast like sports scores: SSE or WebSockets behind pub/sub, or push notifications.

Quick reference:

| Situation | Pattern |
|---|---|
| Long job, any client, simplest | 202 + polling |
| Long job, consumer is a server | Webhook (+ reconciliation API) |
| Server→browser one-way stream (LLM tokens, notifications) | **SSE** |
| True bidirectional realtime (chat, games, collab) | WebSocket |
| Massive fan-out broadcast (sports scores) | SSE/WS behind pub/sub, or push notifications |

## Related

- `connection_management.md` for long-lived connection mechanics, `../data/event_driven_kafka.md` for the backbone behind these, and the README WebSocket links.
