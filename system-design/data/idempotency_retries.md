# Idempotency and Retries

## In one breath

When a request gets no answer, you cannot tell whether it happened. Trying again might do it twice, and not trying might mean it never happens. Idempotency is the property that doing something twice has the same effect as doing it once. With it, retrying becomes safe.

## The problem it solves

A customer taps Pay for an order. Your service calls the payment provider. Three seconds pass and the call times out. Did the money move?

There are three possible worlds. The request never arrived. Or the payment is still being processed. Or it succeeded, and only the reply was lost. From where you stand, all three look identical. If you try again and it had succeeded, the customer pays twice. If you do not, and it never arrived, the order is lost.

You meet the same shape everywhere: a Kafka consumer that reads a message again, a Temporal activity that is retried, a mobile app on a weak train connection, a user who presses the button twice, and an agent whose tool call times out.

## Building the picture

Begin with no retries. Every lost reply becomes a lost operation. Nothing is ever done twice, and some things are never done. This is called at most once.

Add a retry. Now a lost reply is followed by another attempt, so things get done. But in the world where the first attempt had succeeded, they get done twice. This is at least once.

You might want exactly once. Across a network that can drop messages, no protocol can guarantee that a message is delivered exactly once, because the sender can never be sure its confirmation arrived. What you can build is an exactly once effect: deliver at least once, and make processing safe to repeat. That sentence is the heart of this topic and a good interview answer.

So how do you make "charge five hundred rupees" safe to repeat? The client creates a unique name for this one operation, called an idempotency key, before the first attempt, and sends the same key with every retry. Note that it names the operation, not the attempt. A new tap for a new order gets a new key.

The server keeps a table of keys. When a request arrives, it tries to insert the key. If the insert works, this is the first time, so it does the work and stores the response next to the key. If the insert fails because the key is already there, it does not do the work again. It returns the stored response.

Now the subtle part. Suppose the server first looks for the key and then inserts it, as two steps. Two copies of the request arriving together can both look, both see nothing, and both charge. The database must make the decision in one step, and a unique constraint does that.

Next: what if a duplicate arrives while the first is still working? The row says "in progress." Answer with a "try again shortly" response, and do not start a second charge.

And what if the server crashes in the middle? If the key row and the business change are in the same database transaction, both vanish together and a retry starts cleanly. If the work involves an outside provider, no transaction covers it. Then you pass your key on to the provider, and on recovery you ask the provider what happened before doing anything.

Let us replay the whole flow once, slowly. A customer taps Pay for order seven. The app creates a key for "charge order seven" and saves it on the phone. It sends the request. The service inserts the key, calls the payment provider, saves the result next to the key, and replies. The reply is lost in a tunnel. The app waits, then sends the same request with the same key. The service tries to insert, finds the key marked done, and sends back the saved receipt. The customer sees one charge and one receipt. Nobody had to know whether the first reply was lost or the first request never arrived.

## The mental model

Think of the token system at a busy temple or a bank counter.

Each errand gets one numbered token. The clerk keeps a register of tokens already served, with the receipt stapled next to each. If you come back with the same token because you lost your receipt, the clerk hands you a copy. They do not serve you again. A new errand needs a new token.

The token is the idempotency key. The register is the key table. The stapled receipt is the stored response.

The picture breaks in one place. A real clerk serves one person at a time. Your server may receive the same token at two counters in the same instant, so the register itself must refuse the second entry.

The takeaway line is this. Give every intention a name, and let the database allow that name only once.

## The types, going deeper

### Naturally idempotent operations

Some actions are already safe to repeat. "Set the status to shipped" gives the same result however many times you run it. "Add one to the count" does not. Writing absolute values, inserting with "do nothing on conflict," and ignoring out of date state changes are all natural idempotency.

**When to pick it.** Whenever the domain allows. No extra tables.

**What it costs.** You must design the operation around a final state.

**How it fails.** An old message arrives late and sets the status back. Only allow forward transitions.

### Idempotency keys

```sql
INSERT INTO idempotency_keys (key, status)
VALUES (:key, 'in_progress')
ON CONFLICT (key) DO NOTHING;
```

The statement either inserts one row or inserts nothing, and the number of rows tells you whether you are first. Later you update that row with the status "done" and the response.

Store the whole response, not just a flag, because the caller needs the same answer, such as the charge identifier, and you may not be able to recompute it. Keep keys for longer than any client will keep retrying, often a day or more. Also compare a fingerprint of the request body, and reject a reused key with different content.

**When to pick it.** Any endpoint that creates something or moves money.

**What it costs.** A table, a write per request, and cleanup.

**How it fails.** Four ways. The check and insert are separate. The key is scoped per user, so a second real order is swallowed. The key is created per attempt, so it protects nothing. Or an email is sent outside the transaction and sent again after a crash.

### Keys with an outside provider

Your database transaction cannot cover a call to a payment provider. So record your intent first: save the key as "in progress" and commit. Then call the provider, passing a key of your own. Then record the outcome.

If you crash after the call, the row stays "in progress." A recovery job picks up old rows, asks the provider what happened to that key, and completes or releases them.

Do not hold a database transaction open while you wait for the provider. A slow provider would then tie up your connections and take down unrelated requests.

**When to pick it.** Any side effect outside your own database.

**What it costs.** A recovery job, and an intermediate state your product has to show.

**How it fails.** Nobody writes the recovery job, and rows stay "in progress" forever. It also depends on the provider offering keys or a way to look up a request.

### Retry rules

Retry only failures that might succeed next time, such as a connection error, a service unavailable response, or a too many requests response, and respect the server's suggested waiting time. Do not retry a request that is simply wrong.

Wait longer after each failure, which is called exponential backoff. Then add randomness, which is called jitter. Without jitter, every client that failed together comes back together.

```python
delay = random.uniform(0, min(cap, base * 2 ** attempt))
```

This picks a random wait between zero and a ceiling that doubles each time, up to a maximum.

Set a budget: a small number of attempts, or a total time limit. **How it fails.** No limit, and a dead dependency receives endless traffic.

### Retries across layers

Pause here. A client, a gateway and a service each try three times. How many attempts can reach the database? Up to twenty seven.

Amazon's guidance gives a deeper example: five layers, each trying three times, can multiply load on a struggling database by two hundred and forty three. Choose one layer to own retries. Others should pass errors up. A retry budget, where retries may only be a small share of all traffic, limits the damage further.

**What it costs.** Agreement between teams, which is harder than code.

**How it fails.** A library or service mesh retries silently and nobody knows.

### The outbox and the inbox

Publishing events has the same trap. You save the order and then publish "order placed." A crash between them loses the event. Publishing first has the opposite problem: others act on an order that was never saved.

The outbox pattern writes the order and the event into the same database transaction. A separate relay reads the event table and publishes. The relay may publish twice after a crash, and never loses one.

So the reader needs the mirror image, the inbox: record each event identifier in the same transaction as its effect, and skip identifiers already seen.

**When to pick it.** Whenever a database change must be announced.

**What it costs.** A relay to run, and a table to clean.

**How it fails.** The relay stops silently and events pile up. Alert on the age of the oldest unsent one.

### Where the guarantee ends

Kafka offers exactly once processing for pipelines that read from Kafka and write back to Kafka. The moment you write to your own database, call a provider or send an email, you are back to at least once, and your own idempotency is the protection.

For email, there is an honest gap. The provider may accept the message just before you crash, and you send it again. Duplicate email is usually better than lost email, so choose at least once and say so.

## In the real world

Stripe's engineering blog describes the same three ways a call can fail: before reaching the server, during the work, and after success but before the reply. Their interface accepts an idempotency key in a request header, and they recommend backoff with jitter for retries.

Amazon's article on timeouts and retries says they prefer to retry at a single point in the stack, and limit retries with a token bucket, so that when many calls are failing, retries slow to a fixed rate.

In a FastAPI service, this usually becomes a small shared dependency or decorator, not code copied into every endpoint. In a Temporal workflow, activities can run more than once, so each activity needs a stable key, often built from the workflow identifier and the step name.

## Questions to sit with

One. A call times out. What are the possible states, and what makes retrying safe anyway?

Answer: Never arrived, still running, or finished with the reply lost. Retrying is safe if processing is idempotent, so a duplicate either returns the stored result or changes nothing.

Two. Why use a unique constraint rather than selecting first and then inserting?

Answer: Two concurrent duplicates can both see no row and both proceed. The constraint makes the database decide once, and the loser gets a conflict it can handle.

Three. Your service is recovering after an outage and falls over again at once.

Answer: Clients and layers are retrying together. Add jitter, cap attempts, give one layer ownership of retries, and shed load with a clear wait time.

Four. An agent calls a tool that books a meeting room, and the call times out.

Answer: Do not simply call again. Give each intended booking a key that stays the same across retries, and have the tool check it. If the tool cannot, query whether the booking exists before retrying.

Five. A teammate generates a new key inside the retry loop. What happens?

Answer: Every attempt looks like a new operation, so the protection is gone. Create the key once, before the first attempt, and keep it with the order so it survives a restart.

Six. Keys expire after one hour, and a batch job retries failures the next morning.

Answer: The retry is treated as new and may charge again. Keep keys longer than the longest retry window, or have the job check the order's state first.

## Practice

**Task one, sixty minutes, break it six ways.** Build a FastAPI endpoint with Postgres where charging means inserting a row and sleeping two hundred milliseconds. Then test: a repeat after success, two concurrent repeats, a client timeout followed by a retry, a crash after charging but before marking done, a new key from the same user, and a retry after the key expired. **Pass:** you print the row count each time. The first four end with one charge, the new key gives two, and you write down what you chose for the crash and expiry cases. **Fail:** the concurrent case charges twice.

**Task two, twenty minutes.** Simulate one hundred clients failing at the same moment and plot when they retry, with and without jitter. **Pass:** the first shows spikes and the second is spread out. **Fail:** you describe it without data.

**Task three, out loud, five minutes.** Explain how to update a database and publish an event safely. **Pass:** you say you cannot make two systems atomic, and you describe outbox plus inbox. **Fail:** you say "publish after commit."

## Related docs

- [Distributed transactions](distributed_transactions.md)
- [Kafka internals](event_driven_kafka.md)
- [Backpressure and load shedding](../requests/backpressure_load_shedding.md)
- [Threads, locks and races](../../fundamentals/concurrency/threads_locks_queues.md)

## Sources

- [Designing robust APIs with idempotency, Stripe](https://stripe.com/blog/idempotency)
- [Timeouts, retries and backoff with jitter, Amazon](https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter)
