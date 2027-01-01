# Distributed Transactions: 2PC, Sagas & the Outbox Pattern

Inside one Postgres, multi-step changes are atomic for free. Split the data across services and that guarantee evaporates.

## In plain words

A transaction is a group of changes that either all happen or none happen. A single database gives you that for free. But when the changes are spread across different services or databases, nobody is in charge of the whole group, so it can half-happen: the payment goes through but the order is never created. Distributed transactions are the set of techniques for keeping such multi-step operations correct. There are three main ones, plus one design move that avoids the problem altogether.

## Why it matters: the problem

Take a checkout flow split into three services, each with its own Postgres: orders, inventory and payments. One business action, "place an order", now needs three things to happen: reserve inventory, charge payment, and create the order.

Inside one database you'd wrap all three in `BEGIN` and `COMMIT`, and ACID would guarantee all or nothing. ACID stands for Atomicity, Consistency, Isolation and Durability. Across three services there's no shared transaction. Imagine it's 2 a.m. and the payments pod gets killed by Kubernetes right after charging the card, before it tells anyone. The customer has been charged, inventory is reserved, and no order exists. Support finds out in the morning from an angry email.

This shows up in microservices, in sharded databases, and any time you write to a database and publish to a broker like Kafka in the same request. That last case is so common it has its own name, the dual-write problem, and we'll get to it.

**Option zero, which you should use more:** draw your service boundaries so that operations which must be atomic live in one database. Many "we need distributed transactions" problems are really boundary mistakes.

## How it works

The modern answer for microservices is a **saga**, so let's walk the checkout through as one.

A saga breaks the big business transaction into a sequence of **local** transactions, one per service, each fully ACID inside its own database. If step k fails, you run **compensating transactions** to undo steps 1 through k minus 1.

Here's the flow when payment fails.

```
create order → reserve inventory → charge payment ✗
                     ↓ compensate
cancel order ← release inventory ←
```

The top line is the forward path: create the order, reserve inventory, then try to charge payment, which fails. The bottom line runs backwards: release the inventory, then cancel the order.

Step by step: the order service creates the order in a `PENDING` state and commits locally. The inventory service reserves stock and commits locally. The payment service tries to charge the card and the card is declined. Now the saga runs compensations in reverse: inventory releases the stock, and the order is marked cancelled. No step ever needed a lock in another service's database.

*Pause here: between "inventory reserved" and "payment charged", can another request see this order?*

Yes. That's the price of sagas: there's no isolation. We'll come back to why that's fine if you design for it.

The other piece is how each step reliably tells the next one it's done. That's the job of the outbox pattern, covered below. Sagas and the outbox almost always travel together.

## The mental model

Think of planning a trip with three separate bookings: a flight, a hotel and a car rental, each with a different company.

No single company can book all three atomically. So you book them one at a time, each a local transaction with its own company. If the car rental falls through after you've booked the flight and hotel, you cancel the hotel and cancel the flight. Those cancellations are your compensating transactions. A travel agent who holds your itinerary and makes each call in order is an orchestrator. Three companies that each notify the next when they're done, with no one holding the full plan, is choreography.

The old alternative, two-phase commit, is like asking all three companies to hold the booking, wait until everyone says "yes, we can", and only then confirm all at once. If the person coordinating disappears mid-way, all three companies are stuck holding seats and rooms indefinitely.

Where the analogy breaks: cancelling a flight often costs a fee, and some things can't be cancelled at all. That's actually true of sagas too, and it's one of the hard lessons. Compensation isn't rollback. It's new business logic.

## The types, from simple to deep

### Two-phase commit

Two-phase commit, or 2PC, is the classic approach. A coordinator makes N databases commit atomically, in two phases.

```
Phase 1 (prepare): coordinator → all: "can you commit?"  each locks + votes
Phase 2 (commit):  all yes → "commit!"   any no → "abort!"
```

In phase one, the coordinator asks every participant "can you commit?", and each one takes its locks and votes. In phase two, if everyone voted yes, the coordinator says commit; if anyone voted no, it says abort.

The industry moved away from it for microservices for three reasons. First, it's **blocking**: between prepare and commit, participants hold their locks, and if the coordinator dies at that moment, they hold them until it comes back. These are called in-doubt transactions. Second, your availability becomes the product of every participant's availability, and your latency is roughly the slowest participant times two round trips. Third, it needs XA support everywhere, where XA is the standard interface for distributed transactions, and message brokers and HTTP services generally don't have it.

2PC still has legitimate homes today. One is inside distributed databases: Spanner and CockroachDB run 2PC over shards that are themselves replicated by consensus, which fixes the coordinator-failure problem. The other is legacy enterprise stacks built on XA. Between microservices, use sagas.

### Sagas with choreography

In a **choreographed** saga, each service reacts to the previous service's event. `OrderCreated` is published, inventory acts and publishes `InventoryReserved`, payment acts on that, and so on.

You reach for this when the flow is short and low-stakes. There's no central coordinator, and the services stay loosely coupled. The downside is that the flow exists nowhere explicitly. Beyond roughly 3 or 4 steps it becomes untraceable, and cyclic event dependencies creep in.

### Sagas with orchestration

In an **orchestrated** saga, a coordinator, either a dedicated service or a workflow engine like **Temporal** or AWS Step Functions, commands each step and tracks the state explicitly.

The flow is visible in one place. Timeouts, retries and compensation logic are centralised. And the state is queryable, so you can answer "where is order 123 stuck?". The orchestrator itself must be reliable, but workflow engines persist their state, which is their whole job. **Default to orchestration for anything with 3 or more steps, or anything involving money.**

### Saga truths people learn the hard way

First, **there's no isolation**: the I in ACID is gone. Intermediate states are visible, so another request can see the order while payment is pending. Design those states explicitly, like `PENDING_PAYMENT`, rather than pretending the whole thing is atomic.

Second, **compensations are business logic, not rollbacks.** You can't un-send an email, and you can't always reverse a card capture instantly. Compensation may be "refund", "apologise", or "flag for ops". Some steps can't be compensated at all, so put them last. That last, point-of-no-return step is called the **pivot** step.

Third, **every step and every compensation must be idempotent and retried**, because sagas run on infrastructure that delivers at least once. Idempotent means running it twice has the same effect as running it once.

### The dual-write problem and the outbox pattern

This is the bug underneath most event-driven data loss.

```python
await db.commit(order)          # succeeds
await kafka.send(order_event)   # crash here → DB updated, event lost forever
```

The first line commits the order to the database. The second publishes the event to Kafka. If the process crashes between them, the database is updated and the event is lost forever. Swapping the two lines doesn't help either; then you can publish an event for an order that never got saved. Two systems with no shared transaction can't be updated atomically, whatever the order.

*Pause here: if you can't make two systems atomic, how can you make this safe?*

Make it one system. Write the event into the same database, in the same transaction.

That's the **transactional outbox**. You insert the event into an `outbox` table in the same transaction as the state change, and a separate relay publishes it later.

```sql
BEGIN;
  INSERT INTO orders (...);
  INSERT INTO outbox (event_type, payload, created_at) VALUES ('OrderCreated', {...});
COMMIT;   -- atomic: both or neither
```

The order row and the outbox row commit together, so either both exist or neither does. The event can no longer be lost.

For the relay you have two options. A **poller** runs `SELECT ... FOR UPDATE SKIP LOCKED` on the outbox, publishes the rows, and marks them done; `SKIP LOCKED` lets several pollers share the work without blocking each other. It's simple and fine for most systems. Or use **Change Data Capture**, or CDC: a tool like Debezium tails the database's write-ahead log, the WAL, and publishes the events. That gives lower latency and no polling load, at the cost of more moving parts.

Either way, delivery becomes **at least once**, so consumers must deduplicate on the event ID. That's idempotency again. The outbox is the mandatory companion to any saga or event architecture; it's how each local step reliably announces itself.

The **inbox pattern** is the mirror image on the consumer side: you record processed event IDs in the same transaction as the effects of processing them.

### Choosing between them

Putting it together, here is how to decide. If the steps can live in one database, move them there; that's option zero. For a workflow across services with only a few steps and low stakes, a choreographed saga with an outbox is enough. For a workflow involving money, many steps, or a long-running process, use an orchestrated saga on Temporal or Step Functions, with an outbox. For a write across shards inside one distributed database, let the database's own 2PC handle it, as Spanner and CockroachDB do, transparently to you. And any time you update a database and publish an event, anywhere, use the outbox. Always.

Quick reference:

| Situation | Answer |
|---|---|
| Steps can live in one DB | **Move them there** (option zero) |
| Multi-service workflow, ≤ a few steps, low stakes | Choreographed saga + outbox |
| Multi-service workflow, money/complex/long-running | **Orchestrated saga** (Temporal/Step Functions) + outbox |
| Multi-shard write inside one distributed DB | The DB's own 2PC (Spanner/Cockroach) — transparent to you |
| "DB update + publish event" anywhere | **Outbox**, always |

## Related
- `event_driven_kafka.md`, `consensus_and_coordination.md`, `consistency_models.md` (visible intermediate states = a consistency model choice), `../../system-design/productionizing.md` §8

## Practice Rep (60 min, pass/fail) — Session 19 [INTERVIEW-CRITICAL]

**Convert a 3-service flow to saga plus outbox, on a whiteboard, with compensation.** The flow is: place order, charge payment, reserve inventory, confirm.

1. Twenty-five minutes. Draw the orchestrated saga: the state machine's states, the outbox events for each step (using the mechanics in `../data/idempotency_retries.md`), and the graded part, **compensation paths for a failure at every step**. That means payment fails; inventory fails *after* the charge; and the confirmation service is down. Mark which compensations are retryable and which are terminal.
2. Fifteen minutes. Annotate the anomaly window: name the intermediate state a user can observe, which is charged but not reserved, how long it lasts, and the product mitigation, which is a visible pending status rather than silence.
3. Fifteen minutes. Write the "why not 2PC" paragraph: blocking on coordinator failure, locks held across services, and availability coupling. Then name the one case where you'd still accept it: a single distributed database doing it transparently.

**Pass:** every failure point has a drawn compensation or an explicit "park for a human" path; the charged-but-not-reserved window is named with its mitigation; the 2PC paragraph gives the blocking argument precisely.

**Fail:** a saga where compensation is hand-waved, like "we refund somehow", or where no observable intermediate state is acknowledged. That means the whole trade is being ignored.
