# Distributed Transactions: Two Phase Commit, Sagas and the Outbox

## In one breath

Inside one database, several changes can succeed or fail together for free. Once the data is spread across services, that promise is gone, and an order can be half done. There are a few ways to cope. The best one is often to avoid spreading the data in the first place.

## The problem it solves

A customer places an order. You must reserve the item, take the payment and create the order. Three services, three databases.

The item is reserved. The payment fails. Now stock is held for an order that will never exist. Or the payment succeeds and the order service is down, so someone has paid for nothing.

Inside one Postgres database this never happens, because a transaction either applies all its changes or none. You meet the broken version whenever a workflow crosses services: checkout, travel booking, account setup, or deploying an agent that needs a database record, a secret and a running container.

## Building the picture

Start with one database. Begin a transaction, reserve, charge, create, commit. If anything fails, roll back. Done.

Now split the three into separate services. Each can still run a local transaction, but nothing ties them together.

The first idea is to appoint a coordinator. It asks everyone, "Can you commit?" Each does the work, holds its locks, and answers yes or no. If all say yes, the coordinator says "commit." Otherwise it says "abort." This is two phase commit.

It works, until the coordinator dies after the questions and before the verdict. The participants have promised to commit if told, so they cannot decide alone. They sit holding locks. Every other request needing those rows waits.

The second idea gives up on doing it all at once. Each service commits its own step immediately. If a later step fails, you run new actions that undo the earlier ones: release the stock, cancel the order. This chain of local steps with undo actions is called a saga.

Notice what changed. For a while, the world really is half done, and other people can see it. Someone looking just after the reservation sees the item as taken. You have traded a guarantee for availability, and you must design what people see in between.

One gap remains. Each step saves to its database and then tells the next service. If it crashes between the two, the chain silently stops. The outbox pattern fixes that by saving the message in the same transaction as the change, and publishing it afterwards.

Now walk one failure through the saga. The order is saved as "pending." Stock is reserved. The payment is declined. The coordinator runs the undo actions in reverse order: release the stock, then mark the order cancelled. At the end the system is consistent again, although for a second or two it was not.

Walk a nastier one. The payment call times out. You do not know whether money moved, so you must not jump straight to undoing. Ask the provider, or retry with the same idempotency key until you get a definite answer. Only then decide to go forward or backward. Treating a timeout as a failure is how customers end up charged for cancelled orders.

So a saga step has three outcomes, not two: succeeded, failed, and unknown. Good designs say what happens in the third.

## The mental model

Think of booking a wedding.

You book the hall, then the caterer, then the band. There is no single moment when all three are confirmed together. If the band cannot make it, you do not rewind time. You cancel the caterer, and perhaps lose the advance. Those cancellations are the undo actions. Someone coordinating by phone, with a checklist, is an orchestrator. Vendors who call each other as each one confirms are choreography.

The picture breaks here. A wedding planner remembers where they were after lunch. A software coordinator that forgets after a crash is useless, so it must write every step down.

The takeaway line is this. You cannot undo across services; you can only apologise with another action.

## The types, going deeper

### Keep it in one database

Draw service boundaries so that things which must change together live together. Many requests for distributed transactions are really boundary mistakes.

**When to pick it.** First, every time.

**What it costs.** Less independence between teams.

**How it fails.** The one database becomes everyone's dumping ground.

### Two phase commit

The first phase collects promises. The second announces the decision.

**When to pick it.** Rarely in your own services. It lives on inside distributed databases such as Spanner and CockroachDB, where each participant is itself replicated by consensus, so the coordinator's failure does not strand everyone. You also see it in older enterprise systems.

**What it costs.** Two round trips, locks held throughout, and availability that depends on every participant being up.

**How it fails.** The coordinator dies at the worst moment and transactions are left in doubt. Also, many systems you call, such as a payment provider's web interface, cannot take part at all.

### Sagas by choreography

Each service reacts to the previous one's event. The order service announces "order created," the stock service reserves and announces, and so on.

**When to pick it.** Two or three simple steps.

**What it costs.** No single place shows the flow.

**How it fails.** Beyond a few steps nobody can say where an order is stuck, and services start listening to each other in circles.

### Sagas by orchestration

One coordinator tells each service what to do and records progress. A workflow engine such as Temporal or AWS Step Functions is built for this. The state is saved, so after a crash it continues where it stopped.

```python
try:
    await reserve_stock(order)
    await charge_payment(order)
    await confirm_order(order)
except StepFailed:
    await refund_if_charged(order)
    await release_stock(order)
    await cancel_order(order)
```

This shows the shape: forward steps, then undo actions when one fails. In a real workflow engine each call is a retried activity, and each undo must be safe to run even if its step never happened.

**When to pick it.** Three or more steps, money, or anything long running.

**What it costs.** An orchestrator to run, and care that it does not swallow all the business logic.

**How it fails.** A compensation itself fails. It must be retried, and after enough tries parked for a person, with an alert.

### Going backward or forward

Not every failure should be undone. Before the pivot step, you compensate, which is called backward recovery. After it, you keep retrying until the remaining steps succeed, which is called forward recovery. If the customer has paid and the confirmation service is down, do not refund. Retry the confirmation until the service returns.

**When to pick which.** Undo when the business rule says no, such as a declined card or no stock. Retry when the failure is temporary, such as a timeout or an unavailable service.

**What it costs.** Every step must be classified in advance.

**How it fails.** A temporary blip triggers a wave of refunds, or a permanent refusal is retried forever.

### Living with no isolation

Sagas give up the I in the classic database guarantees, which stands for isolation. So name the in between states openly, such as "payment pending." Do not show a pending order as confirmed. Where two sagas could fight over one item, mark it as held, or recheck before each step.

Undo actions are business decisions, not rollbacks. You cannot unsend an email. Put steps that cannot be undone last. The point after which you only go forward is sometimes called the pivot step.

Every step and every undo must be idempotent, because they will be retried.

**How it fails.** Two requests both see the last seat as available because the hold was never recorded.

### The outbox and the inbox

```sql
BEGIN;
  INSERT INTO orders (...);
  INSERT INTO outbox (event_type, payload) VALUES ('OrderCreated', ...);
COMMIT;
```

Both rows are saved or neither is. A relay then publishes unsent rows. It can poll the table, skipping rows another worker has locked, or read the database's change log with a tool such as Debezium. Delivery is at least once, so consumers keep an inbox of processed identifiers.

**When to pick it.** Any time a state change must be announced.

**What it costs.** Extra moving parts and a short delay.

**How it fails.** The relay falls behind. Watch the age of the oldest unsent row.

### Choosing

If the steps can live in one database, move them there. For a short, low stakes flow, use choreography with an outbox. For money or long flows, use an orchestrator with an outbox. Inside a distributed database, let the database handle it.

### What to store and watch

Give every saga an identifier, and keep its current step, its history and its deadline. Support staff should be able to answer "where is order one two three?" in one lookup. Carry the same identifier through logs and traces, so one OpenTelemetry trace shows the whole journey.

Alert on sagas older than their deadline, and on compensations that keep failing. A saga that silently stops is the most common real failure, and nothing crashes to tell you.

Also plan for change. Sagas that started under last week's code may still be running when you deploy new steps, so new code must be able to finish old ones. Workflow engines call this versioning.

### Why order matters

Two sagas can interfere. Suppose one cancels an order while another is still shipping it, or a late event arrives after the order has already been cancelled. Protect each change with a rule about the current state: ship only if the order is still marked paid. In SQL that is an update with a condition on the status, followed by a check of how many rows changed. Zero rows means someone else moved first, and this step must stop.

This check is sometimes called a semantic lock, or a countermeasure. The names matter less than the habit: never assume the world is the same as it was one step ago.

**When to pick it.** Whenever two flows can touch the same record.

**What it costs.** Explicit states and a little more code.

**How it fails.** A record stays held because the saga that marked it died, so every hold needs a timeout.

### Testing a saga

The happy path proves very little. Force each step to fail, force each step to time out and then succeed late, and kill the coordinator between steps. After every run, check the same rule: no money is taken without either an order or a refund, and no stock is held for a cancelled order. A check like this, run on a schedule against real data, is called reconciliation, and it catches the cases your design missed.

## In the real world

Temporal's blog describes a saga as two things: compensating actions that undo earlier steps after a failure, and saved progress so the work can resume after a crash. The engine tracks progress and retries for you, so the part left to write is mostly the compensations.

## Questions to sit with

One. Payment succeeds and stock reservation then fails. What happens, and what does the customer see?

Answer: The orchestrator refunds and cancels. Until then the customer sees "processing," not "confirmed." If the refund fails, it is retried and then escalated. Better still, reserve before charging, since releasing stock is cheaper than refunding.

Two. Where would you put "send the confirmation email"?

Answer: Last, after every step that might fail, because it cannot be undone.

Three. A teammate wants two phase commit across your service and a payment provider.

Answer: The provider will not hold locks and wait for your verdict. Use a saga with an idempotency key, and reconcile afterwards.

Four. Orders occasionally stay in "pending" forever. Where do you look?

Answer: A lost event or a stuck step. Check the outbox for unpublished rows, consumers for dead letters, and add a timeout on the pending state that triggers a check.

Five. The undo for "release stock" runs, but the reserve call had timed out and later succeeded.

Answer: The stock is now held with nobody to release it. Key both calls by the order, have the release record that this order is cancelled, and make a late reserve refuse.

Six. An interviewer asks why you do not simply share one database between services.

Answer: Sometimes you should. The cost is that services can no longer change or deploy their data independently. Say which matters more for this flow.

## Practice

**Task one, twenty five minutes, on paper.** Design an orchestrated saga for place order, charge, reserve stock and confirm. Draw every state and what happens if each step fails. **Pass:** every failure has an undo or an explicit "park for a person." **Fail:** "we refund somehow."

**Task two, thirty minutes.** Write an outbox table and a relay for one event. Kill the relay between publishing and marking the row as sent. **Pass:** you show the duplicate and show the consumer ignoring it. **Fail:** you never crash it.

**Task three, out loud, five minutes.** Explain why not two phase commit, and the one case where you accept it. **Pass:** you mention blocking, locks held, availability, and distributed databases. **Fail:** you say only "it is slow."

## Related docs

- [Idempotency and retries](idempotency_retries.md)
- [Kafka internals](event_driven_kafka.md)
- [Consensus and coordination](consensus_and_coordination.md)
- [Consistency models](consistency_models.md)
- [Production readiness](../productionizing.md)

## Sources

- [Saga pattern made easy, Temporal](https://temporal.io/blog/saga-pattern-made-easy)
