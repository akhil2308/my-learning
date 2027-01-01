# Threads, Locks & Races — shared mutable state is the bug; queues are how adults share

**Level 11 · The Race · Session 7 · [INTERVIEW-CRITICAL]**

## In plain words

When two threads change the same piece of data at the same time, one of the changes can silently disappear. That is a race condition. It happens because "change a value" is really three small steps: read it, work out the new value, write it back. If two threads interleave those steps, both read the old value, and the second write wipes out the first. You can fix this by putting a lock around the steps, but the better fix is to stop sharing the data in the first place, and send messages through a queue to one owner instead.

## Why it matters: the problem

Imagine a payments-style endpoint in a sync FastAPI or Flask app. A user has a balance of 100. Two withdrawal requests arrive at almost the same moment, one for 60 and one for 30. Your handler checks the balance and, if there's enough, subtracts the amount. Both requests check, both see 100, both pass. One writes 40, the other writes 70. The final balance is 70, after paying out 90. No exception, no log line, no crash. **The failure is silent and the books are wrong.** This is why races are found by accountants, not by pytest.

Races are probabilistic. They pass tests for months, then fire under production load. If code can interleave, at scale it will. And the same disease shows up at every layer you work in: Python threads sharing a dict, two pods racing on a Postgres row, two LangGraph workers updating the same Redis key. The three fixes in this doc reappear at each of those layers, which is what makes this worth learning properly.

## How it works

Let's walk the payments race end to end.

The setup is a Flask or FastAPI sync app with a thread pool of 40. The handler logic is: `balance = get(uid)`, then `if balance >= amt: set(uid, balance - amt)`, against a shared dict. A database without row locking has exactly the same disease, with a bigger blast radius.

Two withdrawal requests for the same user land on two threads. Both run `get(uid)` and both see 100. Then a thread switch happens between the read and the write. That switch can come from the operating system or from the interpreter handing over the Global Interpreter Lock, or GIL. The key point is that nothing guarantees your read and your write happen together.

Both threads pass the `if`. Thread A writes 40. Thread B writes 70. The final balance is 70, and 90 has gone out the door.

*Pause here: why did the tests never catch this?*

Because the window is microseconds wide. Under test concurrency of about two requests, the bad interleaving might happen once in 100,000 runs. Under Black Friday load it happens every minute. Probabilistic bugs demand **structural** fixes, not "we ran it ten times and it was fine".

Now the fixes.

Fix one is locking. You wrap the check and the write in `with user_locks[uid]:`, which makes check-then-act atomic, meaning nobody else can get in between. Then the costs arrive. Every request for that user now runs one at a time, which is called contention. And if two code paths take two locks in opposite orders, they will eventually deadlock: thread A holds lock X and wants lock Y, thread B holds Y and wants X, and both wait forever. Locking needs discipline: one global lock order, the smallest possible critical section, and never calling unknown code, like callbacks or I/O, while holding a lock.

Fix two is to stop sharing. One **owner thread** consumes a `commands` queue, a `queue.Queue`. Handlers don't touch the balance; they `put(("withdraw", uid, amt, reply_q))` and wait on their reply queue. All mutation happens on a single thread, so races are impossible by construction, and there are no locks in your code at all. The queue's own internal lock is somebody else's tested problem.

Fix two has a bonus. Make it a bounded queue, `Queue(maxsize=1000)`, and producers block, or fail fast with `put_nowait`, when the consumer falls behind. Overload shows up as visible latency at the edge, instead of memory quietly growing in the middle. That's backpressure for free. It's the same argument as `system-design/requests/backpressure_load_shedding.md`, one process down.

Finally, in real systems the shared state usually lives in the database, and the same three fixes reappear wearing production clothes. Locking becomes `SELECT ... FOR UPDATE`. "Don't share the read" becomes one atomic statement: `UPDATE ... SET balance = balance - amt WHERE balance >= amt`. And the single owner becomes a per-user Kafka partition, where one consumer handles all of a user's events in order. Recognising that these are the same idea is the senior skill.

## The mental model

Think of a shared whiteboard in an office, with a number written on it: the team's petty-cash balance. Two people walk up at the same time. Each reads "100", walks back to their desk to do the subtraction, and walks back to write the result. Whoever writes last wins, and the other person's withdrawal is lost from the record.

Map it across. The whiteboard is shared memory, like a dict or a database row. Each person is a thread. The walk back to the desk is the gap between the read bytecode and the write bytecode, where a thread switch can happen.

The lock is a marker pen that only one person can hold. You can only write while holding it, and you keep it from the moment you read until the moment you write. It works, but people queue for the pen, and if two people each grab one of two pens and wait for the other's, nobody ever moves. That's deadlock.

The queue is a better office design: only the finance person may touch the whiteboard. Everyone else drops a request slip in their tray. The finance person processes slips one at a time, so the number is always right. And if the tray is a fixed size, people can see when it's full and stop piling on. That's the bounded queue and its backpressure.

Where the analogy breaks: people walking to a desk are slow and visible. Threads switch in microseconds, invisibly, at points you can't see in your source code, and only sometimes. That rarity is what makes races so dangerous.

The diagram below shows the lost update as a sequence. A counter starts at 100, and two threads each try `counter += 1`, so we expect 102. Thread 1 loads 100. A switch happens between bytecodes. Thread 2 loads 100, then stores 101. Thread 1 then stores its own 101, wiping out thread 2's update. The notes at the bottom list the fixes, best first: a queue, where one owner mutates and others send messages, and then a lock, which makes `counter += 1` an atomic critical section.

```mermaid
sequenceDiagram
    participant T1 as thread 1
    participant M as counter = 100
    participant T2 as thread 2
    Note over T1,T2: counter += 1, twice concurrently — expected 102
    T1->>M: LOAD → 100
    Note over T1: GIL switch between opcodes!
    T2->>M: LOAD → 100
    T2->>M: STORE 101
    T1->>M: STORE 101 ❌ (t2's update lost)
    Note over T1,T2: Fixes, best first:
    Note over T1,T2: 1) queue: one owner mutates, others send messages
    Note over T1,T2: 2) lock: with lock: counter += 1 (atomic critical section)
```

## The types, from simple to deep

The fix hierarchy has three levels, in this order: don't share, share immutably, and lock. Locks come last because they bring deadlock, contention and forgotten-lock bugs. Then there are a few deeper topics: what counts as atomic, how deadlocks form, and timeouts.

### Level one: don't share, use a queue

This is message passing. One thread owns the state, and everyone else talks to it through a `queue.Queue`. A `queue.Queue` is a thread-safe, blocking, optionally bounded pipe. You reach for it any time several threads need to change the same thing, or when you have producers making work and consumers doing it. A producer-consumer setup with a bounded queue gives you concurrency and backpressure in one primitive. In its simple form it can't deadlock.

A cheaper variant of "don't share", when you only need a total at the end: let each thread count privately, and merge the results once at the end. No coordination at all during the work.

### Level two: share immutably

If the data never changes after it's created, there's nothing to corrupt. Threads can read a frozen config, a tuple, or a `frozenset` freely. When you need a change, build a new object and swap the reference. You'd reach for this for configuration, lookup tables and caches that are rebuilt rather than edited.

### Level three: lock

A lock, `threading.Lock`, lets only one thread at a time run a section of code, called a critical section. You reach for it for tiny, hot, well-understood critical sections where restructuring isn't practical. The rules:

- Always use the `with` statement, because an exception raised between a bare `acquire` and `release` leaves the lock held forever, and the next thread that wants it hangs permanently.
- Document one lock order in a comment, and acquire locks in that order everywhere.
- Never do I/O or call unknown code while holding a lock.
- Prefer one coarse lock until contention measurably hurts, because fine-grained locking is where deadlocks breed.

### What "atomic" really means in Python

Atomic means "happens as one indivisible step that no other thread can see half-done". Here's the trap: **atomic-looking is not atomic.** In CPython, `dict[k] = v` is thread-safe, because it's a single bytecode backed by one C-level operation. But `dict[k] += 1` is not, and neither is check-then-insert, or any read-then-write. `counter += 1` compiles to several bytecodes: load the counter, load the constant one, add, store. The GIL can hand off between any of them ([cpython_internals.md](../machine/cpython_internals.md) explains why). The GIL protects the interpreter's own internals, not your application's invariants. When in doubt, look at the bytecode with `dis`, or better, just don't share.

*Pause here: if the GIL only lets one thread run at a time, why isn't `counter += 1` safe?*

Because "one at a time" is per bytecode, not per line of Python. Two threads can each run the load step before either runs the store step. Atomicity ends at bytecode boundaries.

A nuance worth knowing for the practice rep. In CPython 3.10 and later, the interpreter only checks whether to switch threads at certain points, such as the jump back to the top of a loop or a function call. So a bare loop of `counter += 1` often happens not to lose updates on a modern version. That's an implementation detail, not a guarantee. Add a function call or a `sleep(0)` inside the loop and the losses come back. And on the free-threaded build, where there is no GIL, threads truly run at the same time and anything can interleave.

### Deadlock: how it forms and how you kill it

A deadlock is a cycle of threads, each holding something and waiting for something another one holds. The textbook says four conditions, called the Coffman conditions, must all hold: mutual exclusion, meaning only one holder at a time; hold and wait, meaning you keep what you have while waiting for more; no preemption, meaning nobody can take a lock away from you; and circular wait, meaning the waits form a loop.

In practice you kill deadlock in three ways. A single global lock order breaks the cycle, because if everyone takes X before Y, nobody can hold Y while waiting for X. Timeouts break the infinite wait. And one coarse lock avoids multiple locks entirely. The same theory scales up to Postgres row locks ([db/postgres_internals_2_mvcc.md](../../db/postgres_internals_2_mvcc.md)), where the database detects the cycle and kills one victim transaction, and to distributed locks (`system-design/data/consensus_and_coordination.md`).

### Lock timeouts as a safety net

`lock.acquire(timeout=5)`, followed by logging and failing if it returns false, turns "the system froze at 3 a.m." into "one error was logged". Purists sneer at this; on-call engineers sleep. It's the same philosophy as lock leases in distributed systems, where a lock expires if its holder disappears.

### Where "don't share" breaks

Some state is genuinely hot and shared at high frequency, like counters or caches touched on every request. Funnelling that through one owner can become the bottleneck. Then you want a lock-striped structure, which splits the data into shards with one lock each, or an atomic structure. In Python, honestly, you usually want that state in Redis anyway, where commands like `INCR` are atomic on the server.

## Opinions worth having

**Default to queues.** A producer-consumer setup with a bounded `queue.Queue` covers about 90 percent of legitimate thread communication. In the simple form it can't deadlock, and it gives backpressure for free. Locks are for tiny, hot, well-understood critical sections.

**If you must lock, follow the rules.** One lock order, documented in a comment. Always the `with` statement. No I/O under the lock. And one coarse lock until contention measurably hurts.

**Lock timeouts are a legitimate crutch.** `acquire(timeout=5)` plus a log plus a failure turns a frozen system into one error. Purists sneer; on-call engineers sleep.

**Atomic-looking is not atomic.** `dict[k] = v` is safe in CPython. `dict[k] += 1`, check-then-insert, and any read-then-write are not. When in doubt, `dis` it, or don't share.

**Know where "don't share" breaks.** For genuinely hot shared counters or caches, use a lock-striped or atomic structure, and in Python, probably Redis.

## Interview questions

**"What's a race condition? Give a concrete example."**
A lost update caused by a read-modify-write interleaving. Tell the balance story with the exact interleaving: both threads read 100, both pass the check, the last writer wins. Bonus point: say "the GIL doesn't help, because atomicity ends at bytecode boundaries".

**"How do you fix it?"**
Give the hierarchy: eliminate sharing with a queue and a single owner, then immutable data, then a lock. Leading with "restructure so there's nothing to lock" is the senior answer. Leading with `Lock()` is the mid-level one.

**"What's a deadlock and how do you prevent it?"**
A cycle of hold-and-wait. If pressed, name the four Coffman conditions. The practical kills: a global lock order breaks the cycle, timeouts break the infinite wait, and one coarse lock avoids multiple locks entirely.

**"Why is a bounded queue better than an unbounded one?"**
An unbounded queue converts overload into hidden memory growth and unbounded latency. A bounded queue surfaces it as backpressure, at the producer, where something can react. A good line: "queues don't add capacity, they buy time", and cross-reference queueing theory.

**"How does this thinking map to your database?"**
The same three fixes. `FOR UPDATE` row locks, with the same deadlock rules, where the database detects the cycle and kills one victim. Atomic single-statement updates. Or serialising by key through partitioned consumers. Interviewers love this cross-layer map.

## Practice rep

Time box: 60 minutes, pass or fail. Write `race_lab.py` with three phases.

1. **Cause it.** A shared `counter`, two threads, each doing `counter += 1` 500,000 times. Run it five times and record the results. It should lose updates. If it doesn't, add a `sleep(0)` inside the loop to widen the window, and note why that works. On Python 3.10 or later, expect to need it, for the reason in the "atomic" section above.
2. **Fix it twice.** First with a `threading.Lock`. Then by restructuring: each thread counts privately and you merge at the end, or you push increments through a `queue.Queue` to a single consumer. Verify both give exactly 1,000,000, five runs each.
3. **Deadlock on demand.** Two locks, two threads acquiring them in opposite orders, with tiny sleeps to force it. Demonstrate the hang. Then fix it with ordering, and separately with `acquire(timeout=1)` plus a logged failure.

**Pass:** phase one demonstrably loses updates, with recorded numbers. Both fixes are exact, five out of five. The deadlock reliably reproduces, and then provably can't happen under the ordering fix, with one comment explaining why ordering kills the cycle. All observations are written as comments in the file.

**Fail:** you couldn't reproduce the race or the deadlock, or your ordering explanation doesn't mention the wait cycle.

## Self-check

Five questions, answers at the bottom.

1. The GIL means only one thread runs at a time. Why doesn't that make `counter += 1` safe?
2. Rank the three race fixes and justify the ordering.
3. What two rules prevent essentially all deadlocks in application code?
4. Why does a bounded queue between web handlers and a slow worker improve behaviour under overload, not just correctness?
5. Your service runs `SELECT balance` and then `UPDATE balance = :new` in app code. What's the bug, and what are two fixes at the SQL layer?

---

<details><summary>Answers</summary>

1. `counter += 1` is several bytecodes: a load, a load of the constant, an add, and a store. The GIL can switch threads between them, so two threads can both load the same stale value. The GIL guarantees interpreter integrity, not application atomicity.
2. Don't share, using a single owner and messages, so races are impossible by construction. Then share immutably, so there's nothing to corrupt. Then lock, which works but imports deadlock, contention and human error. Prefer structural impossibility over runtime discipline.
3. A single documented lock-acquisition order, because no cycle means no deadlock. And never holding a lock across I/O or unknown code. Timeouts are the safety net.
4. When the worker lags, `put()` blocks or fails at the producer. Latency and errors appear at the edge, where callers can shed load, retry or degrade, instead of the process ballooning in memory and dying later. Overload becomes a signal instead of a crash.
5. It's a check-then-act race across two statements: concurrent requests read the same balance, leading to a lost update or a double spend. Fix it with `SELECT ... FOR UPDATE` inside the transaction, which is a pessimistic lock. Or with a single atomic conditional statement, `UPDATE ... SET balance = balance - :amt WHERE id = :uid AND balance >= :amt`, and check the rows-affected count. Optimistic versioning also works.

</details>
