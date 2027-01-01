# Deterministic Simulation Testing, and the Toolbox for Finding Distributed-Systems Bugs

## In one breath

Distributed systems have bugs that only show up when events happen in a very unlucky order: a message arrives late, a disk write half-finishes, a machine restarts at exactly the wrong moment. These bugs are rare, so normal tests almost never hit them, and when production does hit one, you usually cannot make it happen again. Deterministic simulation testing runs your whole system inside a fake world that you fully control, where every random choice comes from one number called a seed. You can throw millions of unlucky worlds at your code quickly, and when one breaks it, you can replay that exact world as many times as you like until the bug is fixed.

## The problem it solves

Picture this. It is 3 in the morning and your on-call phone buzzes. A customer's payment was recorded twice in your ledger service. You look at the logs. Three nodes, a leader election, a network blip lasting about two seconds, a retry from the client. You spend the next two days trying to reproduce it on a staging cluster. You kill nodes, you add delays, you hammer it with traffic. It never happens again. Eventually someone writes "could not reproduce, added more logging" in the ticket, and everyone quietly hopes.

The bug is still there. It needed a specific ordering: the old leader had to accept the write, then lose its leadership, then the client's retry had to reach the new leader before the old leader's replication message did. The chance of that exact sequence on any given day is tiny. But you process millions of requests a day, so "tiny" happens every few weeks.

This is the core pain of distributed systems testing. The space of possible orderings is astronomically large. Normal tests only explore the few orderings that happen naturally on a fast, healthy test machine. And when a rare ordering does fail, the failure is not reproducible, because the things that chose the order, thread scheduling, network timing, disk timing, the clock, are outside your control.

The consequences are real. A 2014 study by Yuan and colleagues, cited by AWS, found that 92 percent of catastrophic failures in the distributed systems it examined came from mishandling non-fatal errors, exactly the kind of error path that normal tests rarely exercise. And the AWS DynamoDB DNS outage of October 2025, covered in the outages case study, was a race between two automation workers that required one of them to be unusually slow at exactly the wrong time.

Where this approach is used in practice: FoundationDB, the distributed database Apple acquired in 2015, is the classic example and essentially invented the modern form of it. TigerBeetle, a financial transactions database, runs its simulator, called the VOPR, around the clock. WarpStream, a Kafka-compatible streaming system built on object storage, tests its whole SaaS product inside Antithesis, a company whose product makes any software deterministic. Polar Signals built a mostly deterministic setup for its Go database, FrostDB. Turso built deterministic simulation into its Rust rewrite of SQLite from day one. AWS uses deterministic simulation alongside formal methods across S3, DynamoDB, Aurora and more. And the wider toolbox around it, Jepsen testing, chaos engineering, fault injection, formal methods, and property-based testing, is how serious teams find the bugs simulation alone misses.

## Building the picture

Let us build a deterministic simulation from nothing, one piece at a time.

### Start with the honest problem: where does randomness come from?

Take any distributed system, say a three-node key-value store. If you run the same test twice, why might you get different results? Walk through the sources.

The first is thread scheduling. The operating system decides which thread runs when, and it never decides the same way twice. The second is the network. Packets take slightly different times, sometimes arrive out of order, sometimes get lost. The third is the disk. A write may take one millisecond or fifty, and after a crash, a write may be fully there, not there, or half there. The fourth is time itself. Your code reads the clock, and the clock is different every run. The fifth is randomness inside the code: random timeouts in a leader election, random jitter in retries, random IDs.

Every one of these is a source of nondeterminism, a thing that can turn out differently from one run to the next. Hold these five in your head: threads, network, disk, clock, random numbers. Deterministic simulation is the art of taking control of all five.

### The naive approach: test on a real cluster and hope

The usual first attempt is an integration test. Spin up three real processes, maybe in Docker, send them some traffic, kill one, check the results. This is valuable and you should have it. But look at what it explores. On a fast developer machine, messages arrive in a millisecond, in order, almost every time. The test passes 999 times. On the thousandth run, in CI, it fails. You rerun it. It passes. Someone marks the test as flaky.

That flaky test was probably telling you about a real bug. The trouble is that you have no way to ask it what happened, because you cannot recreate the conditions. This is the gap we are going to close.

### Piece one: run everything on one thread

So far we have real processes and real threads. The first move sounds strange: run the whole cluster, all three nodes and the clients, inside one single-threaded program.

Instead of threads, each node is written as a set of tasks that run on an event loop, like Python's asyncio or JavaScript's event loop. The loop picks which task runs next. Now, thread scheduling is no longer decided by the operating system. It is decided by your loop, and your loop can make that decision in a repeatable way.

FoundationDB did exactly this. Its engineers wrote the database in Flow, an extension to C++ that gives actor-style concurrency, many lightweight tasks, running on one thread. In production, Flow runs on a real network. In simulation, the same code runs with the whole cluster inside one process. Will Wilson, one of FoundationDB's creators, described this as the first of three ingredients: single-threaded pseudo-concurrency.

### Piece two: replace the outside world with fakes you control

Now we have one thread, but the nodes still talk to a real network, a real disk, and a real clock. So the second move is to put each of these behind an interface, and swap in a simulated implementation during testing.

Picture the network interface. In production, `send(message, destination)` puts bytes on a socket. In simulation, `send` puts the message into a queue with a delivery time attached. The simulator decides that delivery time. It can also decide to drop the message, deliver it twice, or hold it back so that a later message arrives first.

The disk works the same way. A simulated disk is just memory, but the simulator decides how long each write takes, and when it simulates a crash, it decides which unfinished writes made it to "disk" and which did not. It can even corrupt bytes on purpose.

The clock becomes simulated time, a number the simulator owns. Nothing in your code is allowed to read the real clock. Time only moves forward when the simulator says so.

FoundationDB's talk describes this as replacing interfaces like the network and file interfaces with simulated versions, with tunable latency and failure rates. This is the second ingredient.

### Piece three: one seed to rule them all

We have one thread and fake versions of the network, disk and clock. Each fake needs to make choices: how long this message takes, whether this write survives. If those choices come from the real world, we are back where we started.

So the third move: every single choice comes from one pseudo-random number generator, started from one number, the seed. Seed 42 always produces the same sequence of "random" numbers, so seed 42 always produces the same message delays, the same drops, the same crash points, the same task ordering. The whole run becomes a pure function of the seed.

This is the moment the magic happens. If seed 8,217 fails, you can run seed 8,217 again tomorrow, with a debugger attached, with extra logging, and it will fail in exactly the same way at exactly the same step. A bug that happens once a month in production becomes a bug you can replay on demand. Will Wilson's third ingredient is exactly this: the system must depend only on its inputs. FoundationDB even checked this by running the same simulation twice and comparing the random number generator's state at the end. If they differ, something in the code snuck in real nondeterminism.

### Piece four: make bad luck common

So far, our simulated world is controllable and repeatable. But if we set message loss to the real-world rate of maybe one in a million, we would still rarely see interesting bugs. So the fourth move is to turn the bad luck way up.

In the simulator, you can drop five percent of messages, crash a node every few simulated seconds, partition the network into halves, make one disk ten times slower than the others, or corrupt a sector. Real hardware would take years to produce this density of trouble. The simulator produces it in seconds.

FoundationDB found that one fault pattern was especially effective, which its documentation calls swizzle-clogging: clog the network connections of a random subset of nodes one by one, then unclog them in a random order. It is particularly good at exposing rare, deep bugs.

FoundationDB went one step further with a macro called BUGGIFY, placed inside the database code itself. In testing mode, BUGGIFY makes the code do something that is still allowed by the contract but unusual, like adding a delay, or processing things in an unexpected order, at a spot where it would normally be quick. This lets the simulator reach internal states that external faults alone would rarely trigger.

### Piece five: know what "correct" means

Breaking the system is only half the job. You also need to know when it has broken. So the fifth move is to write down the rules that must always hold, called invariants, and check them constantly.

For a ledger, an invariant might be "the sum of all balances never changes, money is only moved." For a replicated log, "no two nodes ever disagree about what is at position 10 once it is committed." For a queue, "every acknowledged message is eventually delivered, and none is delivered out of order for the same producer." Some checks run after every step. Some run at the end, after the simulator heals all faults and lets the system settle.

A powerful variant is a reference model, sometimes called an oracle. You keep a tiny, obviously correct, single-machine version of the system alongside the simulation, and compare every answer the distributed system gives against it. If the distributed system ever says something the simple model would not, you have found a bug.

### Piece six: go fast, and go wide

Now the last piece that makes this practical. Because time is simulated, the simulator does not have to wait. If the next event is a timeout 30 seconds from now and nothing else is scheduled, the simulator jumps the clock straight to it. A simulated hour of cluster life can pass in seconds of real time.

TigerBeetle says its VOPR runs a whole cluster, with real code, under network, storage and process faults at about a thousand times real speed. In an earlier post, they described three seconds of simulation as roughly equal to 39 minutes of real-world testing, and one day of simulation as about two years. They run it around the clock on 1,024 cores. FoundationDB runs tens of thousands of simulations every night, and estimates about a trillion CPU-hours of simulation over its life. Each run is independent, so you can spread seeds across as many machines as you have.

### Piece seven: when a seed fails

You now have the complete loop. Pick a seed. Run the simulated world. Check invariants. If all is well, pick the next seed. If one fails, save the seed.

Debugging is now calm. Replay the seed with more logging. Replay it up to the step just before the failure. Replay it after your fix, and then run the next million seeds to make sure the fix did not break something else. A fixed bug stays fixed, because its seed becomes a regression test.

### What the picture cannot see

Step back and look at what you have built: a world where your code is the only real thing, and everything around it is a puppet. That is its great strength and its blind spot.

The simulation is only as good as the faults you imagined and the accuracy of your fakes. If your fake disk never does a partial write, you will never find partial-write bugs. If the bug lives in the real operating system, the real network card, or in a client library that the simulation does not include, the simulation will not see it. Will Wilson's talk said this plainly: the simulation assumes the operating system and hardware have no bugs, which is why FoundationDB also ran tests on real hardware with networked power switches that could cut power to machines. And a simulation checks only the invariants you wrote.

That is why deterministic simulation sits inside a wider toolbox. Property-based testing explores inputs. Fuzzing explores code paths. Fault injection and chaos engineering test the real system in real environments. Jepsen tests the real system from the outside, as a black box. Formal methods check the design itself, before any code exists. Each one sees something the others miss. The deep section below goes through them one by one.

## The mental model

Think of a flight simulator used to train airline pilots.

The cockpit in the simulator is real: the same instruments, the same controls, the same checklists. That is your **real production code**, running unchanged inside the simulation.

Everything outside the windows is fake: the sky, the weather, the runway, the other planes. That is the **simulated network, disk and clock**. The pilot cannot tell the difference, and your code should not be able to either.

The instructor at the back has a control panel. With one button they can fail an engine, with another they can add a crosswind, with another they can make a bird strike the windscreen at the worst moment of takeoff. That is **fault injection**, and the instructor's tendency to pick the worst moment is **BUGGIFY**.

The whole session follows a script that is chosen by one number. Run script 42 and the same storm hits at the same second, the same engine fails at the same altitude. That number is the **seed**. If a trainee crashes in script 42, the instructor can run script 42 again and again until the trainee handles it. That is **replay**.

A pilot in a simulator can experience, in one week, emergencies that most pilots see once in a career. That is **time compression and high fault rates**. The checklist that says "airspeed must never drop below this on approach" is an **invariant**.

But the simulator cannot tell you if the real aircraft has a cracked bolt. For that you need real test flights, which is **chaos engineering and Jepsen**, testing the real thing in the real sky. And before the aircraft was ever built, aeronautical engineers proved on paper that the wing design is sound in every condition. That is **formal methods** like TLA+ and P.

The takeaway worth remembering: **deterministic simulation turns your system's rarest, unreproducible bad luck into a numbered script you can replay on demand, and the other tools cover the parts of reality the script cannot fake.**

## The types, going deeper

Now we go through the toolbox in rising technical depth, from tools you can use this afternoon to tools that take a team months to adopt. For each one: what it is, when to pick it, what it costs, how it fails.

### Property-based testing

What it is: instead of writing one example, "adding 3 then removing 3 leaves the set unchanged," you write a property, "for any value, adding then removing leaves the set unchanged," and the tool generates hundreds of random inputs to try to break it. When it finds a failure, it shrinks the input down to the smallest example that still fails. QuickCheck in Haskell started this style. In Python, the library is Hypothesis.

The more powerful form for systems is stateful property-based testing. You describe the operations a system supports as rules, and the tool generates random sequences of operations, checking invariants after each step. When a sequence fails, Hypothesis reports a short program that reproduces it, which you can often paste straight into a test.

When to pick it: always, for any component with a clear contract. Rate limiters, caches, serialisers, state machines, idempotency layers, and parsers for config files, remember the outages case study. It is the cheapest tool in this doc.

This example checks a token-bucket rate limiter against a simple model. Hypothesis generates random sequences of time passing and requests, and the invariant is that the limiter never allows more than the bucket capacity plus refill since the start.

```python
import hypothesis.strategies as st
from hypothesis.stateful import RuleBasedStateMachine, rule, invariant

class LimiterMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.limiter = TokenBucket(capacity=10, rate_per_sec=5, now=0.0)
        self.now, self.allowed = 0.0, 0

    @rule(dt=st.floats(min_value=0, max_value=3))
    def wait(self, dt):
        self.now += dt

    @rule()
    def request(self):
        if self.limiter.allow(self.now):
            self.allowed += 1

    @invariant()
    def never_over_budget(self):
        assert self.allowed <= 10 + 5 * self.now + 1e-9

TestLimiter = LimiterMachine.TestCase
```

What it costs: time to think about properties, which is hard the first few times. Tests run slower than simple unit tests.

How it fails: weak properties ("it doesn't crash") find little. Generators that never produce the interesting inputs find nothing. Jepsen's TigerBeetle analysis found that four internal fuzzers missed a query bug because their generated data never exercised a particular join path.

AWS uses this style at scale. For S3's ShardStore storage node, it wrote the specification in Rust inside the codebase and checks the implementation with property-based testing and model checking across hundreds of millions of scenarios before each change reaches production. The specification added about 13 percent more code, compared with traditional proofs that can take up to ten times the effort of building the system.

### Fuzzing

What it is: feed a program huge numbers of generated inputs, guided by which code paths they reach, to find crashes, hangs, and wrong answers. Coverage-guided fuzzers mutate inputs that reached new code, so they dig deeper over time.

When to pick it: parsers, protocol decoders, anything that reads untrusted or generated bytes, and query engines. AWS fuzzed Aurora Limitless Database, its sharded version of Aurora, by generating SQL queries and transactions and comparing results against a non-sharded database acting as an oracle, then checking isolation afterwards using the same approach as Jepsen's Elle. CrowdStrike added fuzz testing to its content interpreter after the July 2024 outage.

What it costs: compute time and harness code. Fuzzing alone does not understand distributed timing.

How it fails: a fuzzer with no oracle only finds crashes, not wrong answers. A fuzzer that cannot reach deep states because inputs must pass checksums or handshakes first will stall on the surface.

### Fault injection

What it is: deliberately make dependencies fail, in tests or in real environments, to check that error handling actually works. Return errors from the database client, add latency to a downstream call, fill the disk, kill a process.

Netflix's Latency Monkey, described in its 2011 Simian Army post, added artificial delays to calls between services to check that callers handled slow responses, and used very long delays to simulate a service going down. AWS offers a managed Fault Injection Service, launched in early 2021, and Amazon.com ran 733 experiments with it before Prime Day 2024.

When to pick it: whenever you have retry, timeout, fallback, or circuit breaker logic. Remember the 92 percent figure. Error handling code is the least tested code you own.

What it costs: setup, and some risk when done in shared environments.

How it fails: injecting only simple, obvious faults, like "service returns 500," while the real failures are slow responses, partial results, or a dependency that answers correctly but ten seconds late.

### Chaos engineering

What it is: a discipline, not just a tool. The Principles of Chaos Engineering define it as experimenting on a system to build confidence in its ability to withstand turbulent conditions in production. An experiment has four steps: define a measurable steady state, like error rate or orders per minute; hypothesise that it will hold; introduce a real-world event, like a server crash or a network cut; and try to disprove the hypothesis by comparing against a control group. The advanced principles add: vary real-world events, run in production, automate experiments to run continuously, and minimise blast radius.

Netflix made this famous. Chaos Monkey randomly terminated production instances during business hours, with engineers watching, so that weaknesses were found and fixed and a failure at 3 in the morning would go unnoticed. Its Simian Army added others, including Chaos Gorilla, which simulated the outage of a whole Availability Zone.

When to pick it: once your system is already resilient in theory and you want proof in reality. Chaos engineering finds problems in configuration, capacity, and operational assumptions that no simulation models, such as "our autoscaler needs six minutes, not two."

What it costs: it needs good observability first, organisational trust, and careful blast-radius control.

How it fails: it is not reproducible. If a chaos experiment reveals a subtle bug, you may not be able to recreate it, which is exactly the gap deterministic simulation fills. And it cannot practically explore millions of orderings.

### Jepsen-style black-box testing

What it is: Jepsen, created by Kyle Kingsbury, tests a real distributed database from the outside. It runs a real cluster, drives it with many concurrent clients, injects faults through a component called the nemesis, such as network partitions, process crashes, process pauses, clock changes, and file corruption, and records every operation's start, end, and result as a history. Then a checker analyses that history to decide whether it is consistent with the database's promised guarantees.

The checkers are the clever part. Knossos checks linearizability, the guarantee that every operation appears to take effect at one instant between its start and end. That check is NP-complete, so it gets expensive as histories grow. Elle, by Kingsbury and Peter Alvaro, checks transaction isolation. It works best with append-only lists, because reading a list reveals its full history of writes. From that, Elle builds a graph of which transactions depended on which, and any cycle in the graph is an anomaly like a lost update or a write skew. Cycle detection runs in time proportional to the size of the graph, so Elle scales to long histories.

When to pick it: whenever you make a claim like "serializable," "exactly once," or "linearizable," and want to know if it is true on a real cluster. Many databases have hired Jepsen for an independent analysis.

What it costs: real clusters, long runs, and expertise to interpret results.

How it fails, or rather, what it teaches: Jepsen finds what the system's own testing missed. Its 2025 analysis of TigerBeetle 0.16.11, funded by TigerBeetle, found two safety issues, a multi-filter query that sometimes omitted results and a Java client debugging API that returned incorrect timestamps, plus several crashes, and availability and recovery concerns. It explained that TigerBeetle's VOPR simulation is a strong test of the cluster but had blind spots. It missed one bug because it corrupted whole sectors, which triggered checksum repair before a faulty check ran, while Jepsen's single-bit errors exposed it. And many client-side problems sat outside the cluster-level simulation entirely. That is the clearest real-world lesson in this doc: even an excellent simulator has a boundary, and bugs live on the far side of it.

### Deterministic simulation testing, built into your own code

What it is: everything we built in the "Building the picture" section. You design your system so that threads, network, disk, time, and randomness all go through interfaces you control, then you run it inside a simulator driven by a seed.

FoundationDB is the reference design: Flow for single-threaded concurrency, simulated network and files, BUGGIFY inside the code, swizzle-clogging, and a whole cluster in one process. The FoundationDB team has said it seems unlikely they could have built FoundationDB without this technology, and for roughly its first 18 months, the project ran only in simulation.

TigerBeetle's VOPR, the Viewstamped Operation Replicator, named after the WOPR computer in the film WarGames, simulates many replica clusters and clients talking through its consensus protocol, with all input and output mocked, faults in the network and storage, and checks including linearizability. TigerBeetle even compiled it to WebAssembly and made a browser game of it, where the hardest level corrupts up to 8 percent of reads and 9 percent of writes per replica.

Polar Signals showed you can retrofit a mostly deterministic version onto Go, a language that was never designed for it. Go's runtime runs goroutines on multiple threads, and the usual knob, GOMAXPROCS, does not make it single-threaded because blocked system calls do not count against it. So they compiled their database, FrostDB, to WebAssembly and ran it on the wasmtime runtime, which executes on one thread. They patched the Go runtime, with under ten lines, to take its random seed from an environment variable, and used a fake-time build tag where time only advances when all goroutines are blocked. They call it "mostly" deterministic because, occasionally, the same seed does not give the same run, for reasons they had not yet investigated. Even so, it found three data loss bugs and two data duplication bugs. They later described a Rust approach built around state machines.

In Rust, AWS has open-sourced two building blocks, according to its ACM Queue article: Shuttle, a tool that explores thread interleavings for concurrency testing and that S3's ShardStore uses, and Turmoil, a framework for simulating networked systems deterministically.

Now, the promised Python example. This is a tiny but complete deterministic simulator. It has an event queue ordered by simulated time, a network that delays, reorders, duplicates and drops messages, and three replicas that receive versioned writes from a client. Everything random comes from one seeded generator, so each seed is a replayable world. The `buggy` flag controls whether a replica applies whatever write arrives last, or only writes with a newer version.

```python
import heapq, random

class Simulator:
    """One thread, one clock, one seeded random source."""
    def __init__(self, seed):
        self.rng = random.Random(seed)   # the ONLY source of randomness
        self.now = 0.0                   # simulated time
        self.queue, self.seq = [], 0

    def schedule(self, delay, callback):
        self.seq += 1                    # stable tie-breaker
        heapq.heappush(self.queue, (self.now + delay, self.seq, callback))

    def run(self):
        while self.queue:
            self.now, _, callback = heapq.heappop(self.queue)
            callback()

class Network:
    """Delivers late, out of order, twice, or never, as the seed decides."""
    def __init__(self, sim, drop=0.05, dup=0.05, max_delay=50.0):
        self.sim, self.drop, self.dup, self.max_delay = sim, drop, dup, max_delay

    def send(self, dst, msg):
        if self.sim.rng.random() < self.drop:
            return
        copies = 2 if self.sim.rng.random() < self.dup else 1
        for _ in range(copies):
            delay = self.sim.rng.uniform(1.0, self.max_delay)
            self.sim.schedule(delay, lambda m=msg: dst.receive(m))

class Replica:
    def __init__(self, buggy):
        self.buggy, self.value, self.version = buggy, None, 0

    def receive(self, msg):
        value, version = msg
        if self.buggy or version > self.version:   # bug: last ARRIVAL wins
            self.value, self.version = value, version

def run_once(seed, buggy, writes=5):
    sim = Simulator(seed)
    net = Network(sim)
    replicas = [Replica(buggy) for _ in range(3)]
    for v in range(1, writes + 1):
        def send_write(v=v):
            for r in replicas:
                for _ in range(3):           # client retries each send 3 times
                    net.send(r, (f"v{v}", v))
        sim.schedule(v * 10.0, send_write)
    sim.run()
    finals = [(r.value, r.version) for r in replicas]
    ok = all(f == (f"v{writes}", writes) for f in finals)   # the invariant
    return ok, finals

for buggy in (True, False):
    failing = [s for s in range(1000) if not run_once(s, buggy)[0]]
    print(f"buggy={buggy}: {len(failing)} failing seeds of 1000")
```

When I ran this, the buggy version failed on 536 of the first thousand seeds. Seed 0, replayed twice, gave exactly the same broken final state both times: two replicas at version 4 and one at version 5. That is the replay property in action. Those replicas ended up on an old version because a delayed copy of write 4 arrived after write 5.

The fixed version passed all thousand seeds. Here is the lesson that makes this worth doing: when I widened the search to twenty thousand seeds, the fixed version failed on ten of them. In each, all three retries of the final write to one replica were dropped, so that replica never heard about version 5. That is a second, rarer bug: a bounded number of retries with no acknowledgement means a write can silently fail to reach a replica. It shows up about once in two thousand worlds. On a real test cluster you would almost never see it. In the simulator, it is seed 2,365, and it will fail the same way every time you run it.

When to pick this approach: when you are building the core of a distributed system, a database, a consensus layer, a queue, a workflow engine, and you control the code from the start. It pays back most when the system must be correct, like money, data durability, or coordination.

What it costs: it constrains how you write code. Every call to the clock, every random number, every thread, every socket must go through your abstractions. Third-party libraries that spawn their own threads or read the clock break determinism. Retrofitting onto an existing codebase is hard. And you must maintain the fakes, which need to be realistic enough to matter.

How it fails: hidden nondeterminism sneaks in, like iterating over a hash map whose order changes between runs, or a library reading the real clock, and seeds stop replaying. Fakes that are too kind, like a disk that never does partial writes, hide whole classes of bug. And, as Jepsen's TigerBeetle analysis showed, anything outside the simulation boundary goes untested.

A related idea you may already use: Temporal, the durable execution engine, requires workflow code to be deterministic so that it can replay a workflow's history and rebuild its state after a crash. It is a different purpose from testing, but the same discipline: no real clock, no real randomness, no uncontrolled input, all of it routed through the framework. If you have written Temporal workflows, you already know the habits deterministic simulation demands.

### Deterministic simulation through a hypervisor: Antithesis

What it is: rather than making your code deterministic, make the computer deterministic. Antithesis, founded in 2018 by a team that included Will Wilson and many others from FoundationDB, built a custom hypervisor, the layer that runs virtual machines, derived from the FreeBSD hypervisor bhyve. Everything running inside it, your services, their databases, their containers, behaves deterministically. Antithesis can then drive the whole thing into unusual states, inject faults, and replay any failure it finds. Its own description of the ingredients is: run the system in a fully virtual environment for deterministic execution and replay, feed it controlled randomness, explore the space of inputs and faults, and check behaviours and invariants.

The appeal is that you do not have to rewrite your software. WarpStream tested its entire SaaS this way. Its setup included several WarpStream Agents, several control plane nodes, Kafka clients, a key-value store, Postgres, and an S3 emulator as the object store. Producers wrote records with unique IDs and increasing sequence numbers, and consumers checked ordering and durability. Antithesis found a data race in a metrics library that had existed since WarpStream's first month, within 233 seconds, even though their existing tests with Go's race detector had run for tens of thousands of CI hours without catching it. It also found a regression in flush retry logic that could cause data loss. Six wall-clock hours simulated about 280 hours of application time.

Turso, which is rewriting SQLite in Rust, built deterministic simulation into its own code and also uses Antithesis for the parts its own simulator cannot reach. Its example is telling: Antithesis found problems in Turso's io_uring code, the Linux asynchronous input and output interface, under partial writes. Turso's own simulator could not have found this, because during simulation it replaces the real input and output loop entirely.

Antithesis raised a 105 million dollar Series A led by Jane Street in December 2025. Its announcement names Jane Street, Ethereum, which used it to test its network before The Merge, and MongoDB as users.

When to pick it: when you have an existing system in languages and libraries you cannot make deterministic yourself, or when you want to test the whole product, including the parts you did not write.

What it costs: it is a commercial service. Polar Signals tried Antithesis in preview and decided the pricing did not work for it at the time, and it went on to build its own setup. You still need to write good workloads and assertions, and external dependencies, like a cloud API, still need to be emulated or mocked.

How it fails: the same as any simulation. It checks what you assert, and it explores what your workload exercises.

### Formal methods: TLA+ and P

What it is: instead of testing code, you write a precise description of your design, a specification, and a tool called a model checker explores every possible sequence of steps, up to some size, checking that your invariants hold in all of them. Not random samples. All of them.

TLA+, created by Leslie Lamport, is the best-known language. AWS engineers started using formal specification and model checking in 2011, and their 2015 Communications of the ACM paper described using TLA+ on S3 and DynamoDB, among others. The most quoted finding: on DynamoDB's replication and fault-tolerance design, the model checker found a bug that could lead to data loss, and the shortest trace that showed it took 35 high-level steps. No human reviewer walks through 35 steps of interleaving. In another case, the model checker found in seconds a bug that had passed design reviews, code reviews, and months of testing. They reported that engineers from entry level to principal learned TLA+ and got useful results in two to three weeks, and that the core of a design should fit in a few hundred lines of specification.

P is a language AWS has developed since 2019, now open source, in which you model a system as communicating state machines, a style that feels natural to engineers who build microservices. Amazon S3 used P to model and validate the protocol changes behind its move from eventual to strong read-after-write consistency, launched in December 2020. AWS teams across S3, EBS, DynamoDB, MemoryDB, Aurora, EC2 and IoT use it. A newer companion, PObserve, checks structured logs from real test and production runs against what the P specification allows, which connects the design to the running code.

Beyond model checking, AWS also uses proof tools for small, critical components. Cedar, its authorisation policy language, has a Dafny implementation that was proven to satisfy key security properties, with differential testing checking the production Rust version against it.

When to pick it: for the design of protocols where a subtle interleaving would be catastrophic: replication, leader election, distributed locks, migrations between consistency models, and control-plane automation like the DNS Enactor in the AWS outage. It is worth doing before you write code, because a design bug found on paper costs hours, not a postmortem.

What it costs: learning a new way of thinking, and keeping the specification in sync with the code. P's PObserve and AWS's Rust-embedded ShardStore specs are both attempts to close that gap.

How it fails: it verifies the model, not the code. AWS's 2015 paper says plainly that they did not know whether the code correctly implements the verified design. It also noted that formal methods did not cover emergent performance problems like retry storms, because they knew of no feasible way to model that behaviour. Their later ACM Queue article describes using discrete-event simulation and probabilistic model checking to study exactly those emergent behaviours, including metastable failures.

### Putting the toolbox together

If you remember one thing from this section, remember that each tool sees a different layer. Formal methods check the design. Property-based testing and fuzzing check components and their inputs. Deterministic simulation checks the whole system's code under every ordering you can generate, and lets you replay. Jepsen checks the real system from outside, as a customer would see it. Fault injection and chaos engineering check the real deployment, with real configuration, capacity, and operations.

A mature team uses several. A reasonable path for a backend team like yours: start with property-based tests on every component with a contract, add fault injection on retry and fallback paths, write a small formal model or a deterministic simulation for the one protocol that scares you most, and run chaos experiments in staging, then production, once observability is solid.

## In the real world

FoundationDB runs its entire cluster in one single-threaded simulated process, injecting network, machine, and datacenter-level faults, with tens of thousands of simulations each night and an estimated trillion CPU-hours in total. Its team has said it is unlikely they could have built the database without it.

TigerBeetle runs the VOPR around the clock on 1,024 cores at about a thousand times real speed, and still commissioned an independent Jepsen analysis, which found issues outside the simulator's boundary. TigerBeetle fixed the safety issues, and Jepsen reported results consistent with strong serializability from version 0.16.26 onward.

WarpStream put its whole SaaS inside Antithesis and found a years-old data race within four minutes, plus a data-loss regression.

Polar Signals retrofitted mostly deterministic simulation onto Go using WebAssembly and found five data loss or duplication bugs in FrostDB.

Turso designed its SQLite rewrite for deterministic simulation from day one, and uses Antithesis to catch what its own simulator cannot, such as partial-write bugs in io_uring code.

AWS combines TLA+, P with PObserve, property-based testing, fuzzing against oracles, deterministic simulation with Shuttle and Turmoil, proofs in Dafny and other tools, and fault injection with its Fault Injection Service.

Netflix turned deliberate failure in production into a discipline with Chaos Monkey and the Simian Army in 2011, which grew into the wider practice of chaos engineering.

## Questions to sit with

1. Your integration test fails about once in 500 runs in CI. The team wants to mark it flaky and move on. What is the most likely explanation, and what would you do instead?
Answer: Most likely a real race or ordering bug that only appears under rare timing. Instead of ignoring it, capture as much as you can about the failing runs, and where possible put the component under a seeded, simulated scheduler or network so the failure becomes reproducible. A test that fails rarely is often the most valuable test you have.

2. You add deterministic simulation to a service, but the same seed sometimes gives different results. What are the usual causes?
Answer: Hidden nondeterminism. Common culprits are iterating over a hash map or set whose order varies, a library reading the real clock, a background thread started by a dependency, real network or disk calls that bypass your interfaces, and random numbers drawn from a global generator instead of the seeded one.

3. Your simulator runs a million seeds a night and finds nothing for months. Is your system correct?
Answer: Not necessarily. It may mean your fault rates are too gentle, your fakes are too kind, your workload does not exercise interesting paths, or your invariants are too weak. Test the tester by planting a known bug and checking that the simulator finds it. FoundationDB's talk mentions planting bugs as a way to test the simulator itself.

4. TigerBeetle runs a world-class simulator. Why did Jepsen still find bugs?
Answer: Because every simulation has a boundary. Some bugs were in clients that the cluster simulation did not include, and one was missed because the simulator corrupted whole sectors, which triggered repair before a faulty check ran, while single-bit corruption exposed it. Different tools explore different parts of reality.

5. When would you pick TLA+ or P over deterministic simulation?
Answer: When the risk is in the design of a protocol rather than in its code, and especially before you build it. A model checker explores every ordering up to a bound, rather than random samples, so it is excellent at finding deep interleaving bugs like the 35-step DynamoDB trace. Simulation is better for testing the actual code once it exists.

6. Chaos engineering runs in production. Deterministic simulation runs in a fake world. Why do you need both?
Answer: Simulation explores vast numbers of orderings and replays failures, but only for what it models. Chaos engineering tests the real deployment, including configuration, capacity, autoscaling, and operational runbooks, which no simulation captures. One finds deep code bugs, the other finds real-world assumption bugs.

7. Your LangGraph-based agent platform has a supervisor that retries tool calls and checkpoints state to Postgres. Where would a deterministic simulation find bugs?
Answer: In the interplay between retries, checkpoints, and crashes: a tool call that ran but whose result was not checkpointed before a crash, leading to a duplicate side effect on replay; two workers resuming the same thread after a lease timeout; or a retry firing after the supervisor already moved on. Simulate the model calls, the tool calls, the database, and the clock, and check invariants like "every side-effecting tool call executes at most once per logical step."

## Practice

### Practice one: extend the Python simulator (45 to 60 minutes)

Take the simulator from the deep section and add three features. First, crash and restart: a replica can crash at a random time, losing anything not marked durable, and restart later. Second, acknowledgements: the client keeps retrying a write to each replica until it gets an acknowledgement. Third, a trace: record every event with its simulated time, so a failing seed prints its full story.

Finish line: with acknowledgements in place, the fixed replica logic passes 100 thousand seeds with no failures. Running any seed twice produces byte-for-byte identical traces, which you check by hashing the trace. And when you reintroduce the "last arrival wins" bug, your test finds a failing seed and prints a trace showing the delayed old write arriving after the newer one.

### Practice two: stateful property-based test with Hypothesis (30 to 45 minutes)

Write an idempotency layer for an API: requests carry an idempotency key, the first request with a key executes, and later requests with the same key return the stored result without executing again. Write a Hypothesis `RuleBasedStateMachine` that randomly sends new requests, retries of old keys, and simulated crashes between "execute" and "store result."

Finish line: an invariant that no key ever executes more than once passes on your correct version, and when you deliberately store the result after executing rather than reserving the key first, Hypothesis finds the failing sequence and shrinks it to a handful of steps.

### Practice three: model the AWS DNS Enactor race (60 to 90 minutes)

Using TLA+ or P, or, if you want to stay in Python, a small exhaustive search over interleavings, model a planner that produces increasing plan versions, two enactors that each read the latest plan, check it is newer than the active one, and then apply it as a separate step, and a cleanup step that deletes plans much older than the one just applied. Write the invariant "the active plan always exists."

Finish line: the checker finds a counterexample trace in which the active plan is deleted. Then change "check, then apply" into one atomic conditional write, and forbid cleanup from deleting the active plan, and the checker finds no counterexample within your chosen bound. See the outages case study for the real incident.

### Practice four: design exercise (30 to 45 minutes, whiteboard)

Design the testing strategy for a new distributed job scheduler, like a small Temporal or a cron service with leader election and at-least-once execution. Requirements: jobs must never be lost; a job must not run twice concurrently; the leader can fail at any time.

A good answer must include: the invariants written in plain words; which components get property-based tests; a deterministic simulation harness with simulated clock, network, and database, and what faults it injects, including leader crashes during job dispatch and clock jumps; a formal model of the leader election and lease protocol; a Jepsen-style external test that checks the history of job executions; and chaos experiments in staging for real-world issues like slow database failover. For timed reps on system design problems more generally, Hello Interview's Guided Practice at https://www.hellointerview.com is a useful place to practise against a clock.

## Related docs

- [Outages of 2024 and 2025](../case-studies/outages_2024_2025.md)
- [Metastable failures and retry storms](metastable_failures_retry_storms.md)
- [Durable execution](durable_execution.md)
- [Control plane and data plane](control_plane_data_plane.md)
- [Distributed SQL](distributed_sql.md)
- [Consensus and coordination](../data/consensus_and_coordination.md)
- [Consistency models](../data/consistency_models.md)
- [Replication and quorums](../foundations/replication_and_quorums.md)
- [Idempotency and retries](../data/idempotency_retries.md)
- [Distributed transactions](../data/distributed_transactions.md)
- [Productionizing](../productionizing.md)

## Sources

- https://apple.github.io/foundationdb/testing.html — FoundationDB's official page on simulation and testing, including swizzle-clogging and simulation scale.
- https://pierrez.github.io/fdb-book/meet_fdb/correctness.html — A FoundationDB book chapter on its correctness approach, BUGGIFY, and the 18 months spent only in simulation.
- https://alex-ii.github.io/notes/2018/04/29/distributed_systems_with_deterministic_simulation.html — Notes on Will Wilson's talk "Testing Distributed Systems with Deterministic Simulation."
- https://docs.tigerbeetle.com/concepts/safety/ — TigerBeetle's safety page describing the VOPR at about a thousand times speed on 1,024 cores.
- https://tigerbeetle.com/blog/2023-07-11-we-put-a-distributed-database-in-the-browser — TigerBeetle's post on the VOPR, time compression, and the SimTigerBeetle game.
- https://jepsen.io/analyses/tigerbeetle-0.16.11 — Jepsen's 2025 analysis of TigerBeetle, including where the VOPR had blind spots.
- https://ar5iv.arxiv.org/html/2003.10554 — The Elle paper by Kyle Kingsbury and Peter Alvaro on inferring isolation anomalies.
- https://www.warpstream.com/blog/deterministic-simulation-testing-for-our-entire-saas — WarpStream on testing its whole SaaS with Antithesis.
- https://www.polarsignals.com/blog/posts/2024/05/28/mostly-dst-in-go — Polar Signals on mostly deterministic simulation testing in Go for FrostDB.
- https://turso.tech/blog/introducing-limbo-a-complete-rewrite-of-sqlite-in-rust — Turso's announcement of Limbo, its SQLite rewrite with built-in deterministic simulation and Antithesis.
- https://antithesis.com/resources/deterministic_simulation_testing/ — Antithesis's explainer on what deterministic simulation testing needs.
- https://newsletter.pragmaticengineer.com/p/antithesis — The Pragmatic Engineer's deep dive on Antithesis, its founders, and its deterministic hypervisor.
- https://www.newswire.ca/news-releases/jane-street-leads-antithesis-s-105m-series-a-to-make-deterministic-simulation-testing-the-new-standard-821237228.html — Antithesis's December 2025 Series A announcement.
- https://cacm.acm.org/magazines/2015/4/184701-how-amazon-web-services-uses-formal-methods/fulltext — The 2015 paper on how AWS uses formal methods and TLA+.
- https://queue.acm.org/detail.cfm?id=3712057 — "Systems Correctness Practices at Amazon Web Services" by Marc Brooker and Ankush Desai, covering P, PObserve, simulation, fuzzing, and fault injection.
- https://aws.amazon.com/blogs/storage/how-automated-reasoning-helps-us-innovate-at-s3-scale — AWS on lightweight formal methods and property-based testing for S3's ShardStore.
- https://p-org.github.io/P/casestudies — Case studies of the P language, including S3 strong consistency.
- https://techblog.netflix.com/2011/07/netflix-simian-army.html — Netflix's 2011 post introducing the Simian Army and Chaos Monkey.
- https://principlesofchaos.org/ — The Principles of Chaos Engineering.
- https://hypothesis.readthedocs.io/en/latest/stateful.html — Hypothesis documentation on stateful, rule-based property testing.
