# Async Request Patterns: Polling, Webhooks, Server Sent Events and WebSockets

## In one breath

A normal web request expects an answer right away. Some work takes minutes, and some news starts at the server. There are four common ways to handle this. The right one depends on who is listening and who needs to talk.

## The problem it solves

A user asks for a report that takes four minutes. You keep the request open. After a minute, a proxy in the middle gives up. The user sees an error and clicks again. Now you are building two reports.

Or a payment is confirmed by a bank ten minutes after checkout. How does your server find out? Or a language model writes an answer over twenty seconds, and the user stares at a blank screen.

You meet this in video processing, document ingestion for retrieval, long agent runs, chat, notifications and payment updates.

## Building the picture

Start with the simplest honest move. Do not do the long work inside the request. Accept it, write down a job, and answer at once with "accepted," which is status 202, and an address where progress can be checked. A worker does the job later.

How does the client learn it is finished? It asks. Every few seconds it calls the status address. This is polling. It is simple, and most of the calls learn nothing.

To waste less, let the server hold the question open. "Tell me when something changes, or after thirty seconds." The answer arrives as soon as there is news. This is long polling.

Now suppose the client is another company's server. It has an address of its own. So turn it around: when the job finishes, you call them. This is a webhook.

But a browser has no address you can call. Instead, the browser opens one request and you never finish the response. You keep writing small messages into it. This is server sent events. News flows one way, from server to browser.

And if both sides need to talk at any moment, as in a game or a shared editor, you upgrade the connection into a two way channel. This is a WebSocket.

The last step in the picture appears when you have several servers. A user's open connection lives on one particular machine. The worker that finishes the job is on another. So the worker publishes a message to a shared channel, and the machine holding that user's connection picks it up and delivers it.

Follow a document upload in a retrieval system. The browser uploads a file. The server stores it, creates a job marked queued and replies with accepted and a job identifier, all within a moment. The browser opens an event stream for that job. A worker picks up the job and marks it running. As it splits the file and creates embeddings, it saves its progress and publishes "forty percent" to the shared channel. The server holding that browser's stream receives it and writes it out. At the end the job is marked succeeded.

Now suppose the user closed the laptop at forty percent. The work carries on. When they return, the browser asks for the job's status and sees succeeded. Nothing was lost, because the job record was the truth and the stream was only a convenience.

## The mental model

Think about waiting for a dosa or a document.

Polling is walking to the counter every two minutes to ask. A webhook is leaving your phone number so they call you, which only works if you have a phone that answers. Server sent events is standing near a speaker that keeps announcing progress. A WebSocket is a phone call where both of you may speak.

The picture breaks on reliability. A phone call that drops does not replay what you missed. You have to design that yourself, whichever channel you use.

The takeaway line is this. Pick by who needs to speak, and never let the channel be the only record of what happened.

## The types, going deeper

### Accept and poll

```python
@app.post("/reports", status_code=202)
async def create_report(req: ReportRequest):
    job_id = await jobs.create(req)
    await queue.enqueue(job_id)
    return {"job_id": job_id, "status_url": f"/jobs/{job_id}"}
```

The endpoint records the job, queues it and returns immediately. A separate status endpoint reads the job record.

Give states clear names, such as queued, running, succeeded and failed. Include the error reason. Accept an idempotency key, so a repeated click returns the same job. Have the client wait a little longer each time, up to a cap, and you may suggest the wait in a header.

**When to pick it.** Your first choice for long jobs. It works with any client and through any firewall.

**What it costs.** Delay up to one polling interval, and many requests that learn nothing.

**How it fails.** A worker dies and the job says "running" forever. Use a heartbeat or a timeout that marks it failed or requeues it.

### Webhooks

Treat delivery as at least once. The receiver records event identifiers and ignores repeats. Do not assume events arrive in order.

Sign every message with a shared secret, so the receiver can check it came from you. Include a timestamp in what you sign, so an old captured message cannot be replayed. The receiver must check the signature against the exact bytes received.

The receiver should save the event, answer with success quickly and process afterwards. The sender should retry with growing delays, then park failures, and offer a way to list past events so the receiver can catch up.

**When to pick it.** Your consumer is a server.

**What it costs.** A dispatcher, retries, and support for customers whose endpoints break.

**How it fails.** One slow receiver ties up your sending workers and delays everyone. Isolate receivers from each other. Also, a user supplied address can point into your own network, so validate it.

### Server sent events

```python
@app.get("/stream")
async def stream():
    async def gen():
        async for chunk in llm_tokens():
            yield f"data: {json.dumps(chunk)}\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")
```

Each message is a line starting with "data" followed by a blank line. The browser's built in event source object reconnects on its own. If you number your events, it sends back the last number it saw, and you can continue from there. That resume only works if your server keeps the events and honours the number.

**When to pick it.** One way streams: progress, notifications, dashboards and model tokens.

**What it costs.** One held connection per listener.

**How it fails.** A proxy buffers the response so nothing appears until the end, or closes it for being idle. Turn buffering off and send a small comment line now and then. The browser's built in object also cannot send custom headers, so many chat products read the stream with an ordinary fetch call.

### WebSockets

The connection starts as a web request and is upgraded. Then either side may send at any time.

**When to pick it.** When the client also streams continuously: chat with typing signals, games, shared editing, live voice.

**What it costs.** You build heartbeats, reconnection, ordering and recovery of missed messages yourself. Deployments must move connections gracefully.

**How it fails.** A connection looks open but is dead, so messages vanish. Or every client reconnects at the same moment after a restart. Use pings, and reconnect with random delays.

Do not choose WebSockets for one way updates. Server sent events is simpler.

### Holding many connections

Pause here. A worker finishes a job, and the user's connection is on a different server. What carries the news? A shared channel, such as Redis publish and subscribe, or NATS, or Kafka. Each connection server listens and delivers to the users it holds.

Redis publish and subscribe does not store messages. Anyone disconnected at that moment misses it. So keep the truth in a database or a stream, and on reconnect send what was missed, using a sequence number.

**How it fails.** Every server receives every message, and the fan out grows with the fleet. Split channels by user or room.

### Choosing

Long job and any client: accept and poll. Consumer is a server: webhook plus a way to list events. Browser needs one way updates: server sent events. Both sides stream: WebSocket. Users who have closed the app: push notifications from the phone platform.

### Where people get confused

Writing an asynchronous function in Python is not the same as an asynchronous request pattern. The first lets one process handle many waiting tasks. The client still waits for the response. The second ends the request and finishes the work later.

Running a task in the background inside your web process is also not a job queue. If the process restarts during a deployment, the task disappears without a trace. For anything that matters, put the job somewhere durable. A workflow engine such as Temporal is one way, and gives you status, retries and history.

Finally, these patterns combine. Accept and poll as the reliable base, add server sent events for a live view, and add a webhook for customers who are servers. All three read from the same job record.

### Cancelling and cleaning up

Long work needs a way to stop it. Offer a cancel request, have workers check for it between steps, and say what happens to partial results. Decide how long finished jobs and their results are kept, and tell the client, so a status address does not simply start returning "not found" one day without warning.

For language model streams, cancelling matters for money. If the reader has gone and nobody will use the answer, stop the generation, unless you promised to save it for their return.

## In the real world

Stripe's webhook documentation says live events are retried for up to three days with growing delays, that order is not guaranteed, that the same event may arrive twice, and that endpoints should return success quickly before doing heavy work. Their signature includes a timestamp, and their libraries reject messages older than five minutes by default.

## Questions to sit with

One. A report takes four minutes and the request times out at one minute. What do you change?

Answer: Return accepted with a job identifier, process in a worker and let the client check status. Do not just raise the timeout.

Two. A webhook receiver ships an order twice.

Answer: Delivery is at least once. Record event identifiers with the action in one transaction, and skip repeats.

Three. A "payment succeeded" event arrives before "payment created."

Answer: Order is not promised. Make handlers tolerate it, or fetch the current state from the source before acting.

Four. Users on a train lose the token stream halfway.

Answer: Save generated tokens under an identifier for the run. On reconnect, send from the last one received. Generation should not depend on the connection staying open.

Five. After a deployment your servers are flooded.

Answer: All clients reconnected at once. Drain connections gradually and add random delay to reconnection.

Six. An interviewer asks how to notify a million users of a live score.

Answer: Publish once to a shared channel, have many connection servers fan out to their own users, and accept that a late update can be replaced by the next.

Seven. A customer asks for webhooks, but their server was down for a whole weekend.

Answer: Retries cover short outages, not every one. Offer a way to list events since a point in time, or a replay button, and let them reconcile. A webhook should be a notification, not the only copy of the truth.

Eight. Two browser tabs are open for the same user and only one gets updates.

Answer: Your routing probably remembers one connection per user and the second replaced the first. Keep a set of connections for each user and send to all of them, removing each one when it closes.

One more to think about. A teammate says polling is old fashioned and wants WebSockets for a status that changes twice. Polling with increasing gaps is cheap, easy to debug and survives any proxy. Add a live channel only when the delay actually matters to the user.

## Practice

**Task one, forty minutes.** Build accept and poll with FastAPI and Redis. Kill the worker midway. **Pass:** the job ends as failed or is retried, and you show the status history. **Fail:** it stays "running."

**Task two, thirty minutes.** Stream numbered events and disconnect the client halfway. **Pass:** reconnecting continues from the last number with nothing lost or repeated. **Fail:** it starts over.

**Task three, thirty minutes.** Write a webhook receiver that verifies a signature and ignores duplicates. **Pass:** a tampered body is rejected and a repeat does nothing. **Fail:** either one is processed.

## Related docs

- [Connection management](connection_management.md)
- [Idempotency and retries](../data/idempotency_retries.md)
- [Kafka internals](../data/event_driven_kafka.md)

## Sources

- [Receive events in your webhook endpoint, Stripe](https://docs.stripe.com/webhooks)
