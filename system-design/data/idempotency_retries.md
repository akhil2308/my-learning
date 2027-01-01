# Idempotency & Retries — exactly-once delivery is a myth; exactly-once *effect* is a design you build

**Level 12 · The Swarm · Session 16 · [INTERVIEW-CRITICAL]**
*Consolidates threads from `distributed_transactions.md` (outbox), `../requests/backpressure_load_shedding.md` (retry storms), `event_driven_kafka.md` (delivery semantics) into the one pattern interviews actually probe.*

## In plain words

When a call over the network times out, you don't know whether it worked. If you try again, you might do the thing twice. If you don't, you might not do it at all. Idempotency means designing an operation so that doing it twice has the same effect as doing it once, which makes trying again safe. Retries are the other half: how often, how fast, and who is allowed to try again, so that your safety net doesn't turn into a flood that knocks your own servers over.

## Why it matters: the problem

The root problem is one ambiguity: **a timeout tells you nothing.** The request may have failed before it was processed, it may still be processing, or it may have finished with the reply lost on the way back. Any retry therefore risks a duplicate. Retries and duplicates are the same decision.

Make it concrete. Your FastAPI service exposes `POST /charge`, which charges a customer 500 rupees through a payment service provider, or PSP. A mobile client calls it, the network blips, and after three seconds the client gives up. If the client retries blindly and the first charge had actually gone through, the customer pays twice and you get an angry support ticket. If the client never retries, and the first request never arrived, you lose the sale.

This also matters well beyond payments. Your LangGraph agent calls a tool that creates a Jira ticket; the tool call times out and the agent's retry policy fires again, so now there are two tickets. A Kafka consumer reprocesses an event after a rebalance and sends a second welcome email. A Temporal activity retries and inserts a duplicate row. Every one of these is the same problem, and the same family of fixes applies.

Here's the guarantee you can actually get. Delivery across a network ends at **at-least-once** if you retry, or **at-most-once** if you don't. "Exactly-once delivery" across a network is impossible. **Exactly-once effect is at-least-once delivery plus idempotent processing.** That sentence is the interview answer.

## How it works

Let's walk through a payment retry, every branch of it.

**Step one: the timeout.** The client calls `POST /charge`, the network hiccups, and it times out after three seconds. There are **three possible worlds**: the request never arrived, the service is mid-charge, or the charge completed and the acknowledgement was lost. The client cannot tell them apart. That's the fundamental limit, and if an interviewer wants the name, it's the two generals problem.

**Step two: the choice.** A naive retry double-charges in world three. No retry drops revenue in world one. So you retry *with* an idempotency key. The client generates it **per logical operation, not per HTTP attempt**. For example `order-7-charge`, minted when the user clicked Pay, stable across retries, and stored on the client before the first attempt.

**Step three: the server's gate.** On the server, a key table does the work, and atomicity matters. The handler runs `INSERT INTO idempotency_keys (key, status) VALUES (:k, 'in_progress')` and **relies on the unique constraint** as the gate. Doing it as two steps, first checking whether the key exists and then inserting, is a [TOCTOU race](../../fundamentals/concurrency/threads_locks_queues.md), short for time-of-check to time-of-use: two concurrent retries both pass the check before either inserts. The constraint violation *is* the feature.

**Step four: handling a duplicate.** On a conflict, the server reads the existing row. If its status is `done`, it **replays the stored response**: the same status code and the same body. The client can't tell it was a replay, which is the point. If the status is `in_progress`, the first attempt is still running, so the server returns a "retry later" response, usually 409 Conflict, or blocks briefly. You'll sometimes see 425 Too Early suggested here, but that code was defined for replayed TLS early data, so 409 with a `Retry-After` header is the clearer choice. Either way, it never runs the business logic twice. Keys get a time-to-live, or TTL, for example 24 to 72 hours, and the response payload is stored alongside the key.

*Pause here: why store the whole response instead of just a "done" flag?*

Because the client deserves the same answer it would have got the first time, such as the charge ID it needs for its receipt. And you can't safely recompute it: the handler might be non-deterministic, or the world might have changed since. Store it, don't recompute it.

**Step five: the client's retry policy.** This decides whether all that machinery gets a workout or a beating. Retry only failures that are safe to retry: connection errors, 503 Service Unavailable, and 429 Too Many Requests when it comes with a `Retry-After` header. **Never** retry 4xx errors that mean your request itself was wrong. Use exponential backoff, where the wait is `base × 2^n`, **with full jitter**, meaning each wait is a random time between zero and that ceiling. Jitter breaks up the herd; synchronized waves of retries are a self-inflicted denial of service, as `../requests/backpressure_load_shedding.md` explains. Set a total budget, for example three attempts or ten seconds, whichever comes first. And have **one owner of retries per call chain**.

That last rule deserves a scenario. Imagine it's 2 a.m. and your payments database has a 30-second hiccup. The mobile client retries three times. The API gateway in front of your service also retries three times. The service mesh sidecar retries three times too. Each original request becomes three times three times three, which is 27 attempts. When the database recovers, it's hit with a 27-times traffic spike all at once, falls over again, and your 30-second blip becomes a 30-minute outage. Pick one layer to own retries.

## The mental model

Think of an idempotency key as **a coat-check ticket**.

- The coat is the operation, like the 500-rupee charge.
- The ticket number is the idempotency key. The client gets the ticket before handing over the coat, and keeps the same ticket no matter how many times it walks back to the counter.
- The coat-check counter's rack, where each ticket number has exactly one hook, is the `idempotency_keys` table with its unique constraint. Two people can't hang coats on the same hook.
- If you come back with ticket 7 and the coat is already hanging there, the attendant doesn't take a second coat. They just tell you, "yes, it's here, here's your receipt." That is replaying the stored response.
- If the attendant is still walking to the rack with your coat, they say "one moment, come back in a second." That is the `in_progress` state.
- Tickets older than a few days get cleared out. That's the TTL.

**Where the analogy breaks:** a coat check physically can't hang one coat twice. A server absolutely can do the work twice if the check and the record aren't atomic, which is exactly the bug the unique constraint prevents. And a coat check has no side effects outside the room, while your handler might call a PSP or send an email, which happens outside your database transaction.

The sequence diagram below shows the whole flow. In words: the client sends `POST /charge` with key `ord-7-charge` for 500 rupees. The payment service begins a transaction and inserts the key as `in_progress`, with the unique constraint acting as the atomic gate. It charges through the PSP, then updates the key to `done` with the stored response and commits. The response is lost on the way back, so the client times out. The client retries with the same key. The insert hits a conflict, the database returns the existing row with status `done` and the stored response, and the service returns 200 with the replayed result. The customer was charged once.

```mermaid
sequenceDiagram
    participant C as client (retries)
    participant S as payment service
    participant DB as Postgres
    C->>S: POST /charge {key: "ord-7-charge", ₹500}
    S->>DB: BEGIN: INSERT idempotency_keys(key,'in_progress')
    Note over S,DB: unique constraint = the atomic gate
    S->>S: charge via PSP…
    S->>DB: UPDATE key → 'done' + response; COMMIT
    S--xC: 💥 response lost (timeout)
    C->>S: retry POST /charge {key: "ord-7-charge"}
    S->>DB: INSERT … conflict!
    DB-->>S: key exists, status=done, stored response
    S-->>C: 200 (replayed result — charged once)
```

## The patterns, from simple to deep

### 1. Naturally idempotent operations

The simplest idempotency needs no bookkeeping at all: design the operation so repeating it is harmless. Reach for this first, wherever the domain allows. Absolute state writes like `SET x = 5` are idempotent; relative ones like `INCR` are not. `INSERT ... ON CONFLICT DO NOTHING` is idempotent. A state machine that ignores stale transitions, for example refusing to move an order from `shipped` back to `paid`, is idempotent. `SET status='shipped'` can run ten times and the result is the same.

### 2. Idempotency keys: the workhorse

When "just overwrite" would be wrong, because money or side effects are involved, you use idempotency keys. The client generates a unique key per logical operation, and the server atomically records the key with its result and replays that result on duplicates. As the walkthrough showed, the **atomicity of check-and-record** is the part everyone gets wrong. Use the unique constraint, model `in_progress` and `done` as states, store the response, and give keys a TTL.

Two scoping mistakes are common. A key scoped too wide, for example per user instead of per operation, drops a user's legitimate second order. A key scoped too narrow, for example per HTTP attempt, is useless because every retry looks new.

### 3. Retry policy: the budget

Retries need a budget or they become a weapon. The recipe is **exponential backoff, full jitter, a retry cap, and retrying only safe errors**, and never stacking retries at every layer, because client times gateway times service times queue multiplies the load.

*Pause here: why is jitter more important than the backoff itself when a lot of clients recover at once?*

Because backoff without jitter keeps the herd synchronized. Every client that failed at the same moment waits exactly one second, then exactly two, then exactly four, so they all return at the same instants and produce waves that re-trip the recovering service. Full jitter spreads attempts evenly across the window, turning spikes into a flat load the service can absorb.

### 4. The transactional outbox: the same idea for events

Now the async twin. Service A must "update the order AND emit `OrderPlaced`." That's two systems, the database and Kafka, with no shared transaction. Two-phase commit, or 2PC, was declined [per `distributed_transactions.md`](distributed_transactions.md), because it blocks and its coordinator is a single point of failure.

The outbox makes it *look* atomic. You write both rows in one Postgres transaction: the order update plus an insert into an `outbox` table. A relay then publishes outbox rows to Kafka and marks them sent. The relay is either a poller or logical-replication change data capture, or CDC, which is [session 13's machinery](../../db/postgres_internals_4_replication.md). If anything crashes anywhere, the unsent row is still there, so it gets republished. That's **at-least-once**: duplicates are possible, losses are not.

Compare the two naive orderings. Commit the database, then publish: a crash in between loses the event forever. Publish, then commit: a crash in between means consumers act on a transaction that never happened. Both orderings have a crash window that lies. The outbox puts the state and the event in one atomic commit and shifts the remaining burden to consumer dedupe, which is a solvable problem. The polling relay is boring and fine below roughly a thousand events per second; switch to CDC when it isn't.

### 5. The idempotent consumer: closing the loop

The consumer processes `OrderPlaced` idempotently, in one of two ways. Either it keeps a dedupe table keyed by event ID, using the same unique-constraint trick, ideally in the same transaction as its side effect. Or it uses a **naturally idempotent** operation, like `SET status='shipped'` or `INSERT ... ON CONFLICT DO NOTHING`. Database transaction plus idempotent consumer equals end-to-end exactly-once effect.

### 6. Kafka's "exactly-once" and where it stops

Kafka's exactly-once semantics, built from transactions and the idempotent producer, cover Kafka-to-Kafka topologies: read from a topic, process, write to a topic. The moment a side effect leaves Kafka, such as a database write, an email, or an HTTP call, you're back to consumer idempotency. Say that distinction precisely and interviewers relax.

### 7. What can still go wrong

Even with all of this, four failure modes remain. **Non-deterministic handlers** can replay a different response if you recompute instead of storing; store the response. **Badly scoped keys**, too wide or too narrow, as described above. **Side effects outside the transaction boundary**: if you send an email, then crash before recording the key, the retry sends the email again; move the email behind the outbox too. And a **TTL shorter than the client's maximum retry horizon**, so a late retry arrives after the key has expired and runs again.

## Opinions worth having

**Make idempotency the default for every mutating endpoint, not a payments special.** An `Idempotency-Key` header, one table, and a decorator or middleware in your FastAPI template is a day of work, and it permanently changes what retries cost you. Stripe's API is the reference design; copy it shamelessly.

**Prefer naturally idempotent designs over dedupe bookkeeping** where the domain allows: absolute state writes like `SET x = 5` rather than `INCR`, `ON CONFLICT DO NOTHING`, and state machines that ignore stale transitions. The dedupe table is for when money or side effects make "just overwrite" wrong.

**Retries are a system-wide contract, not a client setting.** Decide the single retry owner per hop, propagate deadlines and budgets with something like an `X-Request-Deadline` header, and return `Retry-After` on 429 and 503 so clients back off *your* way. Where you'd be wrong: truly fire-and-forget telemetry. Drop it, don't retry it.

**Use the outbox over "publish then commit", or "commit then publish", every time consistency matters.** Both orderings have a crash window that lies. The polling relay is boring and fine below roughly a thousand events per second; use CDC when it isn't.

## Interview questions

**"Why is exactly-once delivery impossible, and what do we do instead?"**
Because an acknowledgement can be lost, the sender can never be sure whether the receiver got the message. That's the two generals problem. So we use at-least-once delivery plus idempotent processing, which gives exactly-once *effect*. Deliver that distinction crisply; it's a screening question for senior roles.

**"Design idempotency for a payment API."**
The client mints a key per logical operation. The server gates on an insert protected by a unique constraint, tracks an `in_progress` and `done` state machine, replays the stored response on duplicates, and expires keys with a TTL. Then name the two classic bugs: the check-then-insert race, and side effects outside the transaction.

**"What's wrong with retries on every layer?"**
Multiplicative amplification, three times three times three. Synchronized waves when there's no jitter. Retrying operations that aren't idempotent. No budget. Together they produce a self-inflicted denial of service at recovery time. The prescription: one owner, backoff with full jitter, a budget, retry safe errors only, and honour `Retry-After`.

**"How do you atomically update the database and publish an event?"**
You don't; you make it *look* atomic. Write the outbox row in the same transaction, have a relay publish it, and dedupe in the consumer. Contrast with two-phase commit in one sentence: it's blocking, and the coordinator is a single point of failure.

**"Kafka says exactly-once. So is this solved?"**
Within Kafka's read-process-write loop, using transactions and the idempotent producer, yes. For any external side effect, no; consumer idempotency remains your job. Knowing where the guarantee's boundary sits is the senior tell.

## Practice rep (60 min, pass/fail)

Build `idempotency_lab.py` with FastAPI and Postgres. It exposes `POST /charge` with an `Idempotency-Key` header, where "charging" means inserting into a `charges` table plus a 200-millisecond sleep. Then write a chaos client that fires **six failure injections**:

1. A duplicate sequential request, with the same key, after success. It must replay an identical response, and the `charges` count must be 1.
2. **Concurrent** duplicates: two tasks, same key, at the same time. One processes and the other gets in-progress or a replay; the count must be 1. This is the unique-constraint test, and a check-then-insert implementation fails here.
3. A timeout mid-processing: the client gives up at 100 milliseconds, the server finishes, then the client retries. The count must be 1 and the response replayed.
4. A server crash simulation: raise an exception after charging but before marking the key done, then retry. Your design must either roll back the charge together with the key row, in the same transaction, or recover. The count must end at 1. Document which you chose.
5. The same user, but a *different* logical operation with a new key. The count must be 2; this is the scope check.
6. A retry with the key after TTL expiry, with the TTL set to 2 seconds for the test. Document the behaviour you chose and why it's defensible.

**Pass:** injections one to five produce exactly the counts above, with evidence logged; injection four's transaction-boundary decision is written in two sentences; and injection six's trade-off is articulated, covering replay window versus storage versus double-charge risk.
**Fail:** the concurrent case, injection two, double-charges, which is the whole exercise; or any "it works" claim without the row counts printed.

## Self-check (5 questions, answers at bottom)

1. A timeout occurred. Enumerate the three states the operation could be in, and what property makes retrying safe anyway.
2. Why must the idempotency check be a unique constraint rather than a SELECT followed by an INSERT?
3. What makes full jitter more important than the backoff itself in a mass-recovery scenario?
4. Walk through the crash windows of "commit the database, then publish" and "publish, then commit the database," and say what the outbox changes.
5. Your consumer's side effect is sending an email. Where does exactly-once effect actually come from, and what's the honest residual risk?

---

<details><summary>Answers</summary>

1. The request never arrived; it is in flight and still processing; or it completed and the acknowledgement was lost. Retrying is safe if and only if processing is idempotent: the duplicate either replays a stored result or hits a no-op, so all three worlds converge to one effect.
2. Two concurrent requests can both run the SELECT, see no row yet, both proceed, and both insert and process. That's the classic TOCTOU race. The unique constraint makes the database serialize the decision atomically, and the loser gets a conflict it can handle.
3. Backoff without jitter keeps the herd synchronized: every client returns at the same instants, producing waves that re-trip the recovering service. Full jitter spreads attempts uniformly, turning spikes into a flat, absorbable load.
4. Commit then publish: a crash after the commit and before the publish loses the event forever. Publish then commit: a crash after the publish and before the commit means consumers act on a transaction that never happened. With the outbox, the event and the state share one atomic commit, and the relay retries publishing, so duplicates are allowed but losses are impossible. That shifts the burden to consumer dedupe, which is solvable.
5. From a dedupe check, with the event ID recorded transactionally, *before* handing the message to the mail provider, plus the provider's own idempotency key if it offers one. The residual risk: a crash between the provider accepting the email and your record committing can still produce a duplicate email. You choose at-least-once for email because the alternative, at-most-once, silently drops it. Duplicates are annoying; losses are support tickets.

</details>
