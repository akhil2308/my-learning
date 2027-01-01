# Distributed SQL and NewSQL: One Database, Many Machines

## In one breath

A normal relational database like Postgres lives on one main machine, and sooner or later that one machine becomes the limit. Distributed SQL databases keep the thing you love about Postgres, tables, SQL and real transactions, but spread the data across many machines that agree with each other about every change. To your application it still looks like one database. Underneath, it is a team of machines that split the work, keep copies of each other's data, and survive when some of them die.

## The problem it solves

Picture a payments company in Bengaluru. It started on a single Postgres primary with a couple of read replicas, and for three years that was perfect. Then it grows. It signs a large bank partner, it expands to Singapore and Dubai, and on the first of every month, when salaries land, millions of people pay rent, pay bills and move money within the same few hours.

Three problems arrive together. First, writes. Read replicas helped with reads, but every single write, every debit and every credit, still lands on one primary machine, and that primary is already the biggest instance the cloud sells. Second, geography. A user in Dubai pays a merchant, and the write has to travel to Mumbai and back before the app can say "paid". Third, failure. When the Mumbai region has a bad day, the whole product has a bad day, because there is exactly one place where writes can happen.

The usual next step is to shard by hand: split users across ten Postgres databases and route each query in application code. That works, and many great companies do it, as you will see in the Postgres at scale doc. But hand sharding takes things away. A transfer between two users on different shards is no longer one atomic transaction. A unique constraint can only be enforced within a shard. Moving data between shards becomes a project. And every query in the codebase has to learn where data lives.

Distributed SQL is the other answer. Instead of teaching your application about shards, you teach the database. The database splits the data, moves it around as load changes, keeps three copies of every piece, and gives you transactions that span all of it.

Where you see this in practice: Google built Spanner for its own services, and its published paper describes F1, the backend of Google's advertising system, running on it. Google Cloud sells Spanner as a service. CockroachDB, YugabyteDB and TiDB are the main open source or source-available systems in this family. Amazon launched Aurora DSQL in preview at re:Invent in December 2024 and made it generally available on May 27, 2025. On the other side of the fence are sharding layers like Vitess, which powers large MySQL fleets, and PlanetScale's newer Postgres sharding work, which keep each shard as a plain database and put a smart router in front.

## Building the picture

Let's build a distributed SQL database in your head, one piece at a time.

**Step one: a single Postgres.** Start with what you know. One machine holds every table. Writes go to the primary, which records them in the Write-Ahead Log, or WAL, and streams that log to replicas. Reads can go to replicas. The ceiling is obvious: everything that changes data funnels through one machine's CPU, memory and disk. You can buy a bigger machine, but you cannot buy an infinitely big one.

**Step two: cut the data into pieces.** So let's split the data. Imagine taking every row in the database, across all tables, and laying them out in one long sorted list by key. Table id first, then primary key. Now chop that list into chunks, each a few hundred megabytes. CockroachDB calls each chunk a range and keeps them at 512 mebibytes or smaller. TiDB's storage layer calls them Regions, 256 mebibytes by default. YugabyteDB calls them tablets. Spanner groups keys into directories that sit inside tablets. The names differ, the idea is identical: the database is a sorted map of keys, cut into contiguous slices.

Each slice can live on a different machine. When a slice grows too big, it splits in two. When a slice gets too much traffic, the system can split it by load or move it to a quieter machine. This is the first big difference from hand sharding: the pieces are small, numerous and movable, and the database moves them, not you.

**Step three: a directory of where things live.** Once data is scattered, someone has to know where each slice is. So the system keeps a small index, itself stored as data, that maps key ranges to machines. CockroachDB uses a two-level index called meta1 and meta2, and every node caches the parts it has looked up recently. TiDB keeps this map in a component called the Placement Driver, or PD. When a query for user 42 arrives, the node looks up which slice holds that key and which machine holds that slice, then sends the request there. Think of it as the address book for the cluster.

**Step four: copies that agree.** So far, if a machine dies, its slices die with it. So every slice is copied, usually three times, onto machines in different availability zones. But copies create a new question: when a write comes in, which copy is the truth, and how do the others stay in line?

This is where consensus comes in. Each slice's copies form a small group running a consensus protocol, Raft in CockroachDB, TiDB and YugabyteDB, Paxos in Spanner. One copy is the leader. A write goes to the leader, the leader sends it to the followers, and once a majority, two out of three, have written it durably, the write counts as committed. If the leader dies, the survivors elect a new one within seconds, and because a majority had every committed write, nothing committed is lost.

Notice what this means. Your database is not one consensus group, it is thousands of tiny ones, one per slice, each with its own leader. Leaders are spread across the cluster, so write load is spread across the cluster too. That is how a distributed SQL database scales writes: not by making one machine faster, but by having many leaders, each responsible for a small slice of the keyspace.

**Step five: transactions that cross slices.** Now the hard part. A money transfer debits account A and credits account B. A might live in slice 17, led by a machine in zone one. B might live in slice 902, led by a machine in zone three. Both changes must happen, or neither.

The answer is two-phase commit layered on top of consensus. In phase one, the coordinator asks each slice involved to prepare: write a provisional version of the change and lock it. Each slice makes that provisional write durable through its own consensus group. In phase two, once everyone has prepared, the coordinator flips a single commit record, and the provisional writes become real. CockroachDB calls the provisional writes write intents, and each one points to a transaction record that says pending, committed or aborted. TiDB calls phase one prewrite and picks one key as the primary, whose commit decides the whole transaction.

Classic two-phase commit has a nasty weakness: if the coordinator dies in the middle, everyone waits forever. Here that weakness mostly disappears, because the coordinator's decision and every participant's state are themselves stored in consensus groups. If a machine dies, another copy already has the record.

**Step six: time.** So far we have sliced data, replicated slices, and transactions across slices. But there is a quiet problem hiding in reads. Suppose you want to read a consistent snapshot of accounts A and B at the same moment. Each slice is on a different machine. What does "the same moment" mean across machines?

These databases use Multi-Version Concurrency Control, or MVCC, the same idea Postgres uses: each write creates a new version of a row, stamped with a timestamp, and a reader picks a timestamp and sees every version at or before it. That works beautifully on one machine with one clock. Across machines, clocks disagree. One server's clock might be a few milliseconds ahead, another's a few milliseconds behind. If you are careless, a transaction that committed after yours could get an earlier timestamp, and a reader could see effects before causes.

This is where the systems split into families, and it is the single most interesting design choice in this space:

- Spanner buys very good clocks, GPS receivers and atomic clocks in every data centre, and exposes an API called TrueTime that returns not a time but an interval guaranteed to contain the true time. Then it waits out the uncertainty before it lets anyone see a commit.
- CockroachDB and YugabyteDB run on ordinary clocks synchronised with NTP, and use hybrid logical clocks, which mix wall time with a counter. They handle clock uncertainty by sometimes restarting a read that lands in a window of doubt.
- TiDB sidesteps the problem with a central timestamp service. Every transaction asks the Placement Driver for a start timestamp and a commit timestamp, and PD hands out numbers that only ever increase.
- Aurora DSQL uses Amazon's precision time infrastructure for start times and moves all coordination to commit time with optimistic concurrency.

We will go deep on each in the types section. For now, hold the idea: distributed SQL is sliced data, plus consensus per slice, plus cross-slice commits, plus a story about time.

**Step seven: the SQL layer on top.** Everything so far is a distributed, transactional key-value store. SQL sits on top. A gateway node accepts a connection speaking the Postgres or MySQL wire protocol, parses the SQL, plans it, and turns it into key-value reads and writes against the right slices. In most of these systems every node can be a gateway, and the SQL layer is stateless, so you can put any load balancer in front. Smarter systems push work down: instead of fetching a million rows to the gateway to count them, they ask each storage node to count its own rows and send back one number each.

**Step eight: placing data on the map.** Finally, geography. Because the database controls where each slice's copies and leader live, you can tell it things like "rows for Indian customers should have their leader in Mumbai" or "this reference table should have a readable copy in every region". That turns a global database into one where most reads and writes for a given user stay close to that user. This is a huge part of the value, and a huge part of the operational thinking.

Now step back and look at the whole picture. A client connects to any gateway. The gateway parses SQL and looks up which slices it needs. Each slice is a small consensus group of three copies with a leader. Writes go to leaders and commit when a majority agrees. Transactions spanning slices use two-phase commit whose state is itself replicated. Every version carries a timestamp, and each system has its own trick to keep timestamps honest across machines. And a placement layer decides where slices and leaders live. That is a distributed SQL database.

What does it cost? Every write now waits for a network round trip to a majority of copies. If the copies are in one region across three zones, that is usually a millisecond or two. If the copies span continents, it is the speed of light between cities, often many tens of milliseconds or more. Nothing in software can beat that. Distributed SQL does not make writes faster. It makes write capacity and survival bigger, and you pay in per-write latency, in money for three or more copies, and in a new set of things that can go wrong.

## The mental model

Think of a national library network with branches in many cities.

The library's entire collection is catalogued in one long sorted list of call numbers. That list is the database's sorted keyspace. The collection is split into shelves, each holding a contiguous run of call numbers. Those shelves are ranges, Regions or tablets. When a shelf overflows, the librarians split it into two shelves, and when one section gets mobbed by students, they move some shelves to a quieter branch.

Every shelf is photocopied and kept in three branches, so a fire in one branch loses nothing. For each shelf, one branch's librarian is the head librarian for that shelf, the consensus leader. Any change to that shelf, a new page, a correction, must be recorded by the head librarian and by at least one other branch before it counts. That is the majority rule.

At the front of every branch sits a help desk. You can walk into any branch and ask for anything. The clerk, who is the SQL gateway, looks up in the central card catalogue, the meta ranges or Placement Driver, which shelves you need and where their head librarians are, and fetches the answer for you.

Sometimes you need to change two shelves at once, like moving a book from one section to another. The clerk writes "pending move" notes on both shelves, the write intents, and then stamps a single master slip "done". Once that slip is stamped, both notes become real. If anyone finds a pending note, they check the master slip to learn whether it happened.

And every change is stamped with a time. The problem is that each branch's wall clock is slightly off. Google's branches bought atomic clocks and make every clerk wait a few milliseconds before announcing a change, just to be sure. Cockroach's branches use ordinary clocks and, when a timestamp looks suspiciously close, re-check before answering. TiDB's branches phone one central clock tower for every timestamp.

Takeaway: a distributed SQL database is thousands of tiny replicated databases, one per slice of keys, stitched into one by a catalogue, a commit protocol and an honest clock.

## The types, going deeper

We will move from the most intuitive design to the most technical, then cover the sharding alternative, then the trade-offs.

### Sharding middleware: Vitess, Neki, Multigres and friends

Start here, because it is closest to what you already run. This approach does not build a new storage engine. Each shard stays a normal MySQL or Postgres database with its own primary and replicas. A proxy layer in front knows the sharding scheme and routes queries.

Vitess is the best known. It was created at YouTube in 2010 to solve MySQL scaling problems, by moving query routing out of application code into a proxy. It joined the Cloud Native Computing Foundation in 2018 and graduated in November 2019. Its shape is worth knowing for interviews. VTGate is a stateless proxy that speaks the MySQL protocol, parses your query, and routes it to the right shard or scatters it across many. Next to every MySQL instance runs a VTTablet, a sidecar that adds connection pooling, query rewriting and safety limits. A small, strongly consistent topology service, usually etcd, stores which keyspaces and shards exist, which tablets serve them, and acts as a lock manager for things like primary election. A keyspace is a logical database, and a Vindex is the function that maps a column value, say user id, to a keyspace id, which decides the shard. Resharding is an online workflow that copies data to new shards, keeps them in sync from the binlog, and switches traffic.

PlanetScale built its MySQL business on Vitess. For Postgres, it announced a new system called Neki in August 2025, described by PlanetScale as "not a fork of Vitess" but built from first principles for Postgres by the same team. In a September 2026 post, PlanetScale described Neki's architecture: applications connect to Neki routers over the normal Postgres wire protocol, routers parse and plan queries across shards and merge results, and "each shard is a full Postgres cluster with one primary and at least two replicas across 3 availability zones." You choose the shard key, resharding is an online workflow, and sidecars next to each Postgres instance handle connection pooling. At that point it was a platform preview, and PlanetScale said plainly not to run production workloads on it yet. In June 2025 Supabase announced Multigres, led by Sugu Sougoumarane, a co-creator of Vitess, as "Vitess for Postgres", Apache 2.0 licensed and early stage. And on AWS, Aurora PostgreSQL Limitless Database, generally available since October 31, 2024, follows the same router-plus-shards shape inside Aurora, with sharded tables, reference tables copied to every shard, and routers that coordinate atomic commits across shards. Citus, a Postgres extension, is an older member of the same family.

When to pick it: you already run MySQL or Postgres, your data has a natural shard key like tenant, workspace or user, most queries touch one key, and you want each shard to behave exactly like the database your team already knows how to operate.

What it costs: queries without the shard key become scatter-gather queries that hit every shard. Cross-shard transactions are weaker or slower than in a true distributed SQL engine, and globally unique constraints are hard. Your schema and queries must respect the shard key forever.

How it fails: a hot tenant overwhelms one shard and no amount of routing helps until you split that tenant. A bad query without a shard key fans out to every shard and takes down the whole fleet. The topology service, if mismanaged, becomes the thing everyone depends on.

### CockroachDB: ranges, Raft and hybrid logical clocks

CockroachDB is the most direct open implementation of the picture we built. It speaks the Postgres wire protocol, and every node is both a SQL gateway and a storage node.

Data lives in one sorted key-value map, split into ranges of 512 mebibytes or smaller. Each range is a Raft group, three replicas in the examples throughout its docs. One replica holds the range lease and is called the leaseholder. The leaseholder serves strongly consistent reads without a Raft round trip, because it knows no other replica can be accepting writes, and it proposes writes through Raft. A request that lands on the wrong replica gets an error pointing to the last known leaseholder and the gateway retries there. Ranges are found through a two-level index, meta1 and meta2, and the addressing scheme in the docs shows room for an enormous number of ranges.

Transactions use write intents, provisional values written through Raft that double as locks, and a transaction record stored in the range of the transaction's first key, with states pending, staging, committed and aborted. A feature called Parallel Commits cuts commit latency from two rounds of consensus to one: the coordinator marks the record as staging, writes intents in parallel, and can tell the client "committed" once all those writes have succeeded, because a staging record whose writes all succeeded is, by definition, implicitly committed. Cleaning up the intents happens afterwards.

The isolation default is SERIALIZABLE, the strictest level, which permits no anomalies. READ COMMITTED is also supported, with per-statement snapshots and far fewer client retries, at the cost of allowing some anomalies.

Now time. CockroachDB uses a hybrid logical clock, or HLC: each timestamp has a physical part that tracks wall time and a logical counter that orders events that share the same physical time. Nodes run on ordinary clocks synced by NTP, and the cluster is configured with a maximum allowed clock offset. In the current `cockroach start` docs, the `--max-offset` default is 500 milliseconds, and the docs say that if observed offsets exceed the limit, "servers will crash to minimize the likelihood of reading inconsistent data." The transaction layer docs add that a node which finds itself out of sync with at least half the other nodes by 80 percent of that maximum crashes immediately.

How does CockroachDB stay correct without atomic clocks? Through the uncertainty interval. When a transaction starts, it takes a timestamp from its node's clock and defines a window from that timestamp up to timestamp plus the maximum offset. If it reads a value whose timestamp falls inside that window, it cannot tell whether that write truly happened before or after it, because clocks might be skewed. So it does an uncertainty restart: it bumps its own timestamp just above the value it saw and retries the read. Under SERIALIZABLE, it first tries a cheaper read refresh, checking whether anything it already read has changed, and only restarts if that fails.

The honest consequence, which Cockroach Labs' own "Living without atomic clocks" post states clearly: CockroachDB guarantees serializability, not Spanner's stronger external consistency. For two transactions on completely disjoint keys, with no causal link between them, it is possible for the real-time order and the timestamp order to disagree, an effect called causal reverse. For almost every application this never matters, but it is exactly the kind of subtle point a strong interviewer enjoys.

Two more pieces worth knowing. The timestamp cache on each leaseholder remembers the highest timestamp at which each key was read, and a later write with a lower timestamp gets pushed forward, which is how read-write conflicts are caught. And closed timestamps are a promise from the leaseholder that no new writes will land at or below a certain time, usually a few seconds in the past, which lets follower replicas serve slightly stale reads locally. That is the basis of follower reads, very useful in multi-region setups.

When to pick it: you want Postgres-flavoured SQL with automatic sharding, serializable transactions and multi-region placement, on any cloud or your own hardware.

What it costs: every write pays consensus latency, serializable workloads with contention see retries, and Postgres compatibility is broad but not total.

How it fails: hot ranges, for example a table keyed by a sequential id where every insert hits the last range; clock skew crossing the configured maximum, which crashes nodes by design; and retry storms when contended transactions keep restarting each other.

### YugabyteDB: reuse Postgres on top, build a new engine underneath

YugabyteDB takes a different bet on compatibility. Its SQL API, called YSQL, reuses the actual query layer code of the open source PostgreSQL project, so the parser, planner and much of the feature set come from Postgres itself. Underneath, it replaces Postgres storage with DocDB, a distributed document store built on a heavily customised RocksDB.

Tables are split into tablets, which split in two when they reach a size threshold. Each tablet is replicated with Raft, with one leader handling writes and strongly consistent reads. Two kinds of server run the cluster: YB-Master keeps system metadata, coordinates schema changes and runs cluster-wide operations, while YB-TServer holds tablets and serves queries. Like CockroachDB, it uses a hybrid logical clock for timestamps.

When to pick it: you need the highest Postgres feature compatibility in a distributed engine, for example existing apps that rely on many Postgres features.

What it costs: reusing Postgres code means inheriting some assumptions that were designed for a single node, and some features behave differently or slower when data is spread out. Operating two server types is more moving parts.

How it fails: much like CockroachDB, hot tablets and cross-region latency, plus queries that are fast on single-node Postgres but turn into many remote tablet lookups when distributed.

### TiDB: a central clock and a MySQL face

TiDB speaks MySQL rather than Postgres, and it separates roles cleanly. TiDB servers are stateless SQL nodes that parse, optimise and plan queries and store nothing. TiKV is the distributed transactional key-value store underneath. It keeps data in Regions, 256 mebibytes by default, splitting above 384 and merging below 54, with typically three peers per Region forming a Raft group, and each storage node using RocksDB on local disk. The Placement Driver, or PD, with at least three nodes, holds the cluster metadata and topology and hands out timestamps. TiFlash is a columnar store that keeps analytical copies of data, so the same cluster can serve both transactional and analytical queries.

The transaction protocol is based on the transactional part of Google's Percolator system, as the TiKV transaction docs state. In TiDB's documentation of optimistic transactions, a transaction gets its start timestamp from PD, "monotonically increasing in time and globally unique", then at commit runs two-phase commit: it selects one primary key, sends prewrite requests that lock every key to all the TiKV nodes involved, gets a commit timestamp from PD, and commits the primary key. Once the primary is committed, the transaction is committed, and the remaining locks are cleaned up asynchronously. Since version 3.0.8, newly created clusters use pessimistic transactions by default, which take locks as statements run, closer to how MySQL behaves, instead of discovering conflicts only at commit.

The central timestamp service is TiDB's answer to the clock problem. If one service hands out every timestamp in strictly increasing order, there is no skew to reason about. The cost is that every transaction must talk to PD at least twice, and PD's leader becomes a critical component, which is fine within a region and painful across continents.

When to pick it: MySQL-compatible applications that have outgrown one primary, and teams who want transactional and analytical queries in one system.

What it costs: an extra hop to PD per transaction, and geographic spread is harder than in systems without a central clock.

How it fails: PD leader trouble stalls timestamp allocation, hot Regions from sequential keys, and large transactions that lock many keys.

### Google Spanner: TrueTime and external consistency

Spanner, described in Google's 2012 OSDI paper, is the system that showed this whole design was possible at global scale. The paper is worth reading once in your life.

Its structure matches our picture. A deployment is split into zones. Each zone has a zonemaster and somewhere between a hundred and several thousand spanservers. Each spanserver manages between one hundred and one thousand tablets, and each tablet has its own Paxos state machine. Paxos leaders hold time-based leases, ten seconds by default. Each leader keeps a lock table for two-phase locking and a transaction manager for transactions that span groups. Keys sharing a prefix form directories, the unit of placement and movement, and the paper expects a 50 megabyte directory to move in a few seconds while traffic continues.

Now TrueTime. Instead of asking "what time is it", Spanner asks TrueTime, whose call `TT.now()` returns an interval with an earliest and a latest bound, guaranteed to contain the true absolute time. Most time masters use GPS receivers; some use atomic clocks, which fail independently of GPS. Every machine polls several masters and rejects outliers. The half-width of the interval, called epsilon, in the paper's production measurements was a sawtooth typically between about one and seven milliseconds, about four milliseconds most of the time.

With a bounded clock, Spanner can do something remarkable. When a transaction commits, the coordinator leader picks a commit timestamp no smaller than `TT.now().latest`, and then it waits until `TT.after(s)` is true, meaning the commit timestamp is definitely in the past everywhere, before it lets anyone see the commit. This is commit wait. Its expected cost is about twice epsilon, and the paper measured it at about five milliseconds in microbenchmarks.

Here is the idea in plain pseudocode, so you can see how small the trick is.

```python
def commit(txn):
    s = truetime.now().latest          # pick a timestamp no one could consider "past" yet
    paxos_replicate(txn, commit_ts=s)   # make it durable in the participant groups
    while not truetime.after(s):        # wait out the clock uncertainty
        sleep_briefly()
    release_locks_and_reply(txn)        # only now can anyone observe the commit
```

Why bother? Because it gives external consistency: if transaction one commits before transaction two starts, in real time, then transaction one's timestamp is smaller. The paper notes this is equivalent to linearizability, and it was the first system to provide it at global scale. It also gives lock-free read-only transactions: a read picks a timestamp, and any replica that is sufficiently up to date can serve a consistent snapshot without taking locks or blocking writers.

Cross-group transactions use two-phase commit, where one participant group's leader acts as coordinator and the client drives the protocol to avoid sending data across wide-area links twice. The paper's microbenchmarks show the cost rising with fan-out: about 17 milliseconds mean with one participant, about 150 milliseconds with two hundred. That is a lesson on its own: design your keys so most transactions touch few groups.

Google Cloud Spanner today offers both its own GoogleSQL dialect and a PostgreSQL interface.

When to pick it: you need global, strongly consistent transactions with very high availability, and you are comfortable on Google Cloud and with its pricing.

What it costs: money, vendor lock-in, and the discipline of designing keys and interleaving so transactions stay local.

How it fails: mostly in the ways your schema makes it fail, hot keys from monotonically increasing primary keys and transactions that fan out across many groups.

### Amazon Aurora DSQL: optimistic concurrency and a disaggregated design

Aurora DSQL is the newest design in this list and the most different. Marc Brooker, who worked on it, wrote a series of posts explaining its internals, and they are the clearest source.

DSQL is split into independent services that scale separately: a query processor, an adjudicator, a journal and storage, with a crossbar connecting them. The query processor is a customised Postgres engine running inside a Firecracker microVM dedicated to your database. DSQL borrows Postgres's SQL engine, planner and wire protocol, but not Postgres's storage or transaction processing. Query processors never talk to each other. Storage exposes rows, not pages, and can run filters, projections and aggregations on the storage side to save round trips.

A transaction begins by picking a start time from EC2's precision time infrastructure. Every read is a snapshot read as of that start time, served from multi-version storage, usually from a replica in the same availability zone. Reads never go to a leader. Writes are simply staged locally in the query processor. Nothing is replicated until you type COMMIT. This is why an UPDATE inside a transaction feels local and fast.

At COMMIT, three things happen. The query processor picks a commit time, and the adjudicator checks whether any other transaction wrote the same keys between this transaction's start and commit times. If so, this transaction aborts. This is optimistic concurrency control, or OCC: instead of locking up front, assume no conflict and check at the end. If the adjudicator approves, the transaction is written to the journal, a component built for ordered replication across hosts, zones and regions. At that moment it is durable and cannot be rejected, and the client hears "committed". Storage replicas apply the journal in the background. Brooker notes there is no two-phase commit and no Raft or Paxos in the write path of a transaction; the heavy lifting lives inside the journal.

The isolation level is snapshot isolation, which matches Postgres's REPEATABLE READ. DSQL checks write-write conflicts at commit, not read-write conflicts, so it does not offer SERIALIZABLE. The documentation says plainly that when conflicts occur, DSQL returns a serialization error rather than making transactions wait for locks, so your application must retry.

Multi-region is where the design shines. A multi-region cluster has two full regions with endpoints and a third witness region that only holds a copy of the journal. In normal operation the journal replicates with a two-of-three quorum across the three regions, so commits pay one cross-region round trip, and both regions offer strongly consistent reads at in-region latency. If one full region is cut off, its endpoint becomes unavailable for reads and writes, and the other region, on the majority side, keeps going with strong consistency. AWS states availability targets of 99.99 percent in a single region and 99.999 percent across regions.

The constraints are the part engineers trip on, so memorise the shape of them from the current AWS docs. The isolation level is fixed at REPEATABLE READ. A transaction can modify up to 3,000 rows. DDL and DML must be in separate transactions, and a transaction can contain only one DDL statement. Connections time out after one hour. There are no temporary tables. You use `CREATE INDEX ASYNC` instead of a blocking index build, and `DELETE` instead of `TRUNCATE`. Foreign keys are now supported, and an AWS post from October 2026 explains their caveats, such as cascades that can blow past the row limit and parent-key changes that conflict with concurrent child inserts. Pricing is serverless: you pay for Distributed Processing Units, or DPUs, for request activity, plus storage per gigabyte-month.

Because DSQL is optimistic, the one piece of code every DSQL application needs is a retry loop around whole transactions. Here is the shape of it in Python with psycopg. It retries only on SQLSTATE 40001, the serialization failure code, with jittered backoff.

```python
import random, time
import psycopg

def run_txn(conn, fn, max_attempts=5):
    for attempt in range(max_attempts):
        try:
            with conn.transaction():
                return fn(conn)
        except psycopg.errors.SerializationFailure:
            # another transaction wrote the same keys; redo the whole unit of work
            time.sleep(min(0.5, 0.01 * 2 ** attempt) * random.random())
    raise RuntimeError("gave up after repeated conflicts")
```

The same loop is good practice on CockroachDB under SERIALIZABLE and on Spanner, which can also abort transactions.

When to pick it: new applications on AWS that want Postgres-flavoured SQL, zero servers to manage, active-active multi-region, and whose transactions are short and touch a modest number of rows.

What it costs: compatibility gaps, a hard cap on transaction size, and conflict retries on hot keys.

How it fails: a hot row, say a global counter every request increments, turns into a storm of aborts, because under OCC every concurrent writer to that row but one loses. Batch jobs that try to update a million rows in one transaction simply fail.

### The trade-offs, honestly

Now put all of this next to a well-run single Postgres, and be honest about what you are buying.

Latency. Every committed write waits for a majority of copies. Within one region across three zones that is a small cost, often a millisecond or two per round trip. Across regions you pay the distance between cities, and commit wait, uncertainty restarts and cross-group two-phase commit all add their own slices. A single Postgres primary with synchronous replication to one nearby standby is hard to beat on raw write latency.

Throughput and scale. This is where distributed SQL wins. Write capacity grows with the number of leaders, storage grows with the number of nodes, and there is no single machine whose size caps the business.

Availability. A single primary plus standby fails over in seconds to tens of seconds and may lose data if replication was asynchronous. A distributed SQL cluster loses a node and elects new leaders for that node's slices within seconds, without losing committed writes, and multi-region setups can survive a whole region.

Cost. Three or more copies of everything, more nodes, more network traffic, and usually a higher price per gigabyte and per query than a single Postgres. For a workload that fits on one machine, distributed SQL is pure overhead.

Compatibility. None of these systems is exactly Postgres or exactly MySQL. Extensions, some data types, some locking behaviour, temporary tables, large transactions and certain query shapes differ. Test your real queries, not a demo.

Operational complexity. You trade one set of problems, vacuum tuning, replica lag, manual sharding, for another: hot ranges, clock synchronisation, retry storms, placement rules, and a much more complex system to debug at 3 am.

Schema design changes too. Sequential primary keys are poison, because every insert lands on the last slice. Use hashed keys, UUIDs, or the database's own recommended ID scheme. Keep transactions small and touching few slices. Co-locate data that is read together, with interleaving or table groups where the system supports it.

A useful rule: if your problem is reads, use replicas and caching. If your problem is writes on a dataset with a natural shard key, consider sharding middleware that keeps each shard a plain database. If your problem is writes plus global strong consistency plus survival of regional failure, and your team is willing to learn a new system, that is where distributed SQL earns its price.

## In the real world

Google's Spanner paper describes F1, the backend of Google's advertising business, running on Spanner. It is the original proof that a globally replicated, externally consistent SQL database could carry a revenue-critical workload.

Figma is the best recent example of a team that looked hard at distributed SQL and chose not to use it, at least for now. In its post on horizontally sharding Postgres, Figma's databases team says it evaluated CockroachDB, TiDB, Spanner and Vitess. Each would have required a risky migration across data stores, and the team would have lost years of in-house expertise running RDS Postgres. With only months of runway before its largest tables hit their limits, it built its own sharding layer on Postgres instead, and listed "reassessing the in-house approach against NewSQL or managed options" as future work. That is a senior lesson: the best database on paper is not the best choice when migration risk and team skill are on the other side of the scale.

Notion made a similar call in 2021, choosing application-level sharding of Postgres over packaged tools like Citus or Vitess so it could control data distribution itself.

OpenAI, in its January 2026 post on scaling Postgres for ChatGPT, describes keeping a single unsharded Postgres primary while moving shardable, write-heavy workloads to sharded systems such as Azure Cosmos DB, and says it will keep exploring sharded Postgres or other distributed systems as demand grows.

On the vendor side, Amazon's Aurora DSQL reached general availability on May 27, 2025, after a preview announced at re:Invent 2024. AWS Aurora PostgreSQL Limitless Database, the router-plus-shards approach inside Aurora, reached general availability on October 31, 2024. PlanetScale's Neki and Supabase's Multigres show that the Vitess style of sharding is now coming to Postgres, both at early stages as of late 2026.

## Questions to sit with

Your team migrates an orders table to CockroachDB with a serial integer primary key. Inserts are much slower than expected and one node runs hot. What is happening and what do you change?
Answer: Sequential keys put every new row at the end of the keyspace, so all inserts land on one range and one leaseholder. Switch to UUIDs or hash-prefixed keys so inserts spread across many ranges, and let the database split and rebalance.

Why can Spanner offer external consistency while CockroachDB offers serializability but not external consistency, when both use timestamps?
Answer: Spanner's TrueTime gives a tight, guaranteed bound on clock error, so commit wait can make timestamp order match real-time order. CockroachDB's clocks only have a configured maximum offset, around hundreds of milliseconds, and it does not wait that out on every commit, so unrelated transactions on disjoint keys can, rarely, get timestamps in the opposite order to real time.

A product on Aurora DSQL has an API that increments a single "total orders today" row on every order. Under load, error rates jump. Why, and how do you fix it?
Answer: Under optimistic concurrency every concurrent transaction writing that row conflicts, so all but one abort at commit and retry, making things worse. Split the counter into many sharded rows and sum them on read, or move the counter to an asynchronous aggregation.

You are choosing between Vitess-style sharding and a distributed SQL database for a multi-tenant SaaS where every query includes tenant id. Which way do you lean and why?
Answer: Lean to sharding by tenant with a router, because almost every query is single-shard, each shard stays a familiar database, and cross-tenant transactions are rare. The case for distributed SQL grows if you need cross-tenant transactions, global uniqueness or multi-region active-active writes.

A transaction in a TiDB cluster spread across two distant regions is slow even though it touches one row. What is the likely hidden cost?
Answer: Every transaction must fetch start and commit timestamps from the Placement Driver leader, which lives in one region, so a client far from it pays cross-region round trips just for timestamps, in addition to Raft replication.

In a three-region Aurora DSQL setup, one full region is isolated from the others. What do users in each region see?
Answer: Users on the isolated region's endpoint lose both reads and writes for that endpoint. Users on the majority side, the other full region plus the witness, keep strongly consistent reads and writes.

Why does a distributed SQL database typically recommend keeping transactions small, beyond the obvious "less work"?
Answer: Larger transactions touch more slices, so two-phase commit involves more consensus groups and more round trips, hold locks or intents longer, and are far more likely to conflict and be retried. Spanner's paper shows commit latency rising sharply with the number of participants.

## Practice

**Design exercise, 40 minutes.** Design the ledger database for a cross-border payments app serving India, Singapore and the UAE. Requirements: a transfer debits one account and credits another atomically, balances can never go negative, users in each country should see their own payments at local latency, and the system must keep accepting payments in the two remaining countries if one region fails. A good answer must choose between distributed SQL and sharded Postgres with reasons, describe how accounts are placed so most transfers stay in one region, explain what happens to a cross-region transfer, name the isolation level and why, describe retry handling for conflicts, and state the commit latency you expect for local and cross-region transfers. Pass check: you can explain, without notes, what happens to an in-flight cross-region transfer when one region is cut off. If you want a timed rep on a similar problem, Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to try one.

**Lab, 60 minutes.** Run a three-node CockroachDB cluster locally with Docker, or use a free-tier serverless distributed SQL database. Create an `accounts` table, load a thousand accounts, and write a Python script with the retry loop above that runs two hundred concurrent random transfers. Then deliberately create contention: have every transfer touch the same account. Pass check: your script reports the number of retries in both runs, the total balance across all accounts is unchanged after both runs, and you can explain why the contended run retried so much more.

**Lab, 30 minutes.** Implement the Instagram-style or Snowflake-style 64-bit ID generator in Python and compare it with a serial key on a distributed SQL table. Insert a hundred thousand rows with each key type and look at how many ranges received writes, using `SHOW RANGES` in CockroachDB. Pass check: you can show that the serial key concentrates writes on one range and explain what that means for throughput.

**Debug this incident.** At 11 am, a CockroachDB cluster that has run fine for months has two nodes crash within a minute of each other, both logging clock offset errors. Half an hour earlier, the platform team rolled out a new base image to those nodes. Pass check: you name the likely cause, a broken or misconfigured time sync daemon in the new image letting clocks drift beyond 80 percent of the maximum offset, explain why crashing is the correct, intended behaviour, and list the three things you would check and fix before restarting the nodes.

## Related docs

- [Consensus and coordination](../data/consensus_and_coordination.md)
- [Consistency models](../data/consistency_models.md)
- [Distributed transactions](../data/distributed_transactions.md)
- [Replication and quorums](../foundations/replication_and_quorums.md)
- [ID generation](../data/id_generation.md)
- [Consistent hashing](../data/consistent_hashing.md)
- [Database scaling](../database_scaling.md)
- [Postgres at scale](postgres_at_scale.md)
- [Multi-region and disaster recovery](../resilience/multi_region_dr.md)
- [LSM trees versus B-trees](../../db/lsm_vs_btree.md)
- [Postgres internals: MVCC](../../db/postgres_internals_2_mvcc.md)
- [Postgres internals: replication](../../db/postgres_internals_4_replication.md)
- [Figma case study](../case-studies/figma.md)

## Sources

- https://www.cs.princeton.edu/courses/archive/fall15/cos518/papers/spanner.pdf — the Spanner OSDI 2012 paper: TrueTime, commit wait, Paxos groups, benchmarks.
- https://docs.cockroachlabs.com/docs/stable/architecture/transaction-layer.md — CockroachDB transaction layer: HLC, intents, parallel commits, isolation, closed timestamps.
- https://docs.cockroachlabs.com/docs/stable/architecture/distribution-layer.md — CockroachDB distribution layer: ranges, meta ranges, leaseholders.
- https://www.cockroachlabs.com/glossary/distributed-db/range-shard — CockroachDB range size.
- https://docs.cockroachlabs.com/docs/v27.1/cockroach-start — `--max-offset` default and behaviour.
- https://cockroachlabs.com/blog/living-without-atomic-clocks/ — how CockroachDB handles clock uncertainty, serializability versus external consistency.
- https://docs.yugabyte.com/preview/architecture/key-concepts/ — YugabyteDB key concepts: YSQL, DocDB, tablets, Raft, hybrid time.
- https://docs.pingcap.com/tidb/dev/tidb-architecture — TiDB architecture: TiDB server, PD, TiKV, TiFlash.
- https://docs.pingcap.com/tidb/dev/tikv-overview — TiKV Regions, sizes, Raft, RocksDB.
- https://docs.pingcap.com/tidb/dev/optimistic-transaction/ — TiDB two-phase commit and timestamps from PD.
- https://docs.pingcap.com/tidb/dev/pessimistic-transaction/ — pessimistic mode default since v3.0.8.
- https://tikv.github.io/sig-transaction/doc/tikv — TiKV transactions based on Percolator.
- https://aws.amazon.com/blogs/aws/amazon-aurora-dsql-is-now-generally-available — Aurora DSQL GA announcement, availability targets, pricing.
- https://brooker.co.za/blog/2024/12/04/inside-dsql/ — DSQL reads, query processor, storage, time.
- https://brooker.co.za/blog/2024/12/05/inside-dsql-writes/ — DSQL writes, OCC, adjudicator, journal.
- https://brooker.co.za/blog/2024/12/06/inside-dsql-cap/ — DSQL multi-region behaviour under partition.
- https://docs.aws.amazon.com/aurora-dsql/latest/userguide/working-with-postgresql-compatibility-unsupported-features.html — DSQL limitations: 3,000 rows, isolation, DDL rules, connection timeout.
- https://aws.amazon.com/blogs/database/working-with-foreign-key-constraints-in-aurora-dsql/ — foreign keys in DSQL and their caveats.
- https://aws.amazon.com/blogs/aws/amazon-aurora-postgresql-limitless-database-is-now-generally-available — Aurora Limitless Database GA and architecture.
- https://docs.cloud.google.com/spanner/docs/choose-googlesql-or-postgres — Spanner's GoogleSQL and PostgreSQL dialects.
- https://vitess.io/docs/24.0/overview/history/ — Vitess history and CNCF graduation.
- https://vitess.io/docs/faq/getting-started/topology/what-is-the-topology-service-how-does-it-work/ — Vitess topology service.
- https://planetscale.com/blog/announcing-neki — Neki announcement, not a fork of Vitess.
- https://planetscale.com/blog/introducing-neki — Neki architecture and preview status.
- https://supabase.com/blog/multigres-vitess-for-postgres — Multigres announcement.
- https://www.figma.com/blog/how-figmas-databases-team-lived-to-tell-the-scale/ — Figma's evaluation of NewSQL options and its choice to shard Postgres.
- https://notion.com/blog/sharding-postgres-at-notion — Notion's choice of application-level sharding.
- https://openai.com/index/scaling-postgresql/ — OpenAI's stance on sharding and distributed systems.
