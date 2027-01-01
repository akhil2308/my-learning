# Multi-Region Architecture & Disaster Recovery

*Multi-AZ handles a datacenter failure. Multi-region handles a whole region failing. The hard part is never compute; it's the data.*

## In plain words

Running in several availability zones protects you when one datacenter goes dark. Running in several regions, say Mumbai and Singapore, protects you when an entire cloud region has a bad day, which is rare but does happen somewhere roughly once a year. There's a second, separate reason to go multi-region: putting servers near users far away so the app feels fast for them. Those two goals lead to different designs. And in both, copying your servers is the easy part. Keeping your data correct across regions is the hard part.

## Why it matters: the problem

Say your agent platform runs in one AWS region, with Postgres, Redis, Kafka and a Kubernetes cluster all in multiple zones. One afternoon the whole region has a control-plane outage. Every zone is technically up, but nothing can be scheduled and the managed database is unreachable. Your status page says "degraded" for six hours.

Afterwards leadership says, "we need multi-region." Before anyone draws a diagram, someone has to answer two business questions. How much data are we allowed to lose? How long are we allowed to be down? A recommendation widget and a billing ledger give very different answers, and the cost difference between "hours" and "zero" is enormous.

That's where this shows up in practice: disaster recovery plans, compliance requirements, serving users across continents, keeping data inside a country for data-sovereignty laws, and the dreaded "can we fail over?" question in every architecture review.

## How it works

Let's walk through a warm-standby failover, the most common sane setup, from normal day to disaster and back.

**Normal day.** The primary region, Mumbai, serves all traffic. Postgres in Mumbai streams its changes **asynchronously** to a replica in Singapore. Async means Mumbai doesn't wait for Singapore before confirming a write. A scaled-down copy of the app runs in Singapore, ready but idle.

**Why async?** Physics. A round trip between regions takes 60 to 200 milliseconds. Synchronous replication would add that to *every single write*. So Singapore is always a little behind, by the replication lag, often a second or less.

**Disaster.** Mumbai goes down. Health checks fail, and an on-call human approves failover.

**Failover, step by step.** First, shift traffic: DNS health checks such as Route 53 move users to Singapore, or an anycast service such as Global Accelerator avoids waiting on DNS caches. Second, promote the Singapore replica to be the new primary. Third, reconfigure apps to write there. Fourth, and easy to forget, **fence the old primary**, meaning make sure the Mumbai database can't accept writes when it comes back. Otherwise you have two primaries taking different writes, which is split brain across regions; see `../data/consensus_and_coordination.md`.

**The cost.** Any writes Mumbai confirmed in the last second before it died, which hadn't reached Singapore yet, are gone. **That replication-lag window is your real RPO.**

**Recovery.** When Mumbai is healthy again, you don't just flip back. Failback is a reverse migration: resync Mumbai from Singapore, then plan a controlled switch, with its own tested runbook.

*Pause here: why is automatic failover not obviously better than a human pressing the button?*

Because automation can be fooled. A network partition can make a healthy primary look dead. If the system fails over automatically, the "dead" primary may still be taking writes, and you get split brain or flapping back and forth. Human-approved failover is slower, but it's most organizations' honest choice.

## The mental model

Think of multi-region as **a restaurant chain deciding how to survive one branch burning down**.

- Backup and restore is keeping a copy of the recipe book and the customer ledger in a safe across town. If the branch burns, you can rebuild, but it takes days, and you lose whatever was written since the last copy.
- Pilot light is a second kitchen across town with the gas connected and the ingredients delivered daily, but no staff and the ovens off. You can open in about an hour.
- Warm standby is a second branch that's open with a skeleton crew, getting a copy of the order book every few seconds. If the main branch burns, you send all customers there and call in more staff.
- Active-active is several fully staffed branches all taking orders at once.
- The order book is your database. The question "can two branches both take a reservation for table 5 at 8 p.m.?" is the multi-writer conflict problem.
- The forgotten stuff, like the coat-check tickets, the loyalty card machine and the delivery partner contracts, is the auxiliary state: Redis, Kafka, secrets, quotas.

**Where the analogy breaks:** a restaurant's order book copy arriving "a few seconds late" feels harmless. In a database, those few seconds are real customer writes that vanish on failover. Also, a second branch with a skeleton crew can usually hire more staff in a crisis; in the cloud, the standby region may not have the capacity quota to scale up when everyone else is failing over too.

## The design, layer by layer

### 1. First, decide RTO and RPO

Do this before any architecture. The **Recovery Point Objective**, or RPO, is how much data you may lose. An RPO of an hour means hourly backups are enough. An RPO near zero means synchronous replication.

The **Recovery Time Objective**, or RTO, is how long recovery may take. An RTO of 24 hours means you can restore from backup. An RTO of minutes means warm standby. An RTO near zero means active-active.

Cost grows *exponentially* as both approach zero. These are **business** numbers. Get them stated per system tier, because payments is not the recommendation engine, and then buy exactly that much architecture.

### 2. The four DR tiers

Here are the four disaster recovery tiers, from cheapest to most expensive.

```
1. Backup & Restore        RTO: hours–days   RPO: hours    $
2. Pilot Light             RTO: ~1h          RPO: minutes  $$      (data replicated cross-region; compute templates ready, off)
3. Warm Standby            RTO: minutes      RPO: seconds+ $$$     (scaled-down full copy always running)
4. Active-Active           RTO: ~0           RPO: ~0*      $$$$    (all regions serve traffic)
```

Backup and restore recovers in hours to days and loses hours of data, and it's cheap. Pilot light replicates data across regions and keeps compute templates ready but switched off; it recovers in about an hour and loses minutes. Warm standby keeps a scaled-down full copy always running; it recovers in minutes and loses seconds or a bit more. Active-active has every region serving traffic, with recovery time and data loss near zero, and it's the most expensive. The asterisk on its RPO is there because "near zero" depends on the write model, covered below.

**Tier one is mandatory whatever tier you choose.** It's also your recovery from ransomware, corruption and fat-fingered mistakes, because replication faithfully replicates your `DELETE FROM users` to every region. Keep backups cross-region and cross-account, and test restoring them; see `../../system-design/productionizing.md` section 7.

### 3. Active-passive (warm standby): the common sane choice

The primary region serves everything, and the standby receives **asynchronously** replicated data. The async part is forced by physics, as the walkthrough showed: synchronous replication across a 60 to 200 millisecond round trip would add that to every write. The consequence is that **failover loses the replication-lag window**, seconds of writes, and that's your real RPO.

**Failover is the hard part, not the standby.** You need a traffic shift, through Route 53 health checks or through anycast with Global Accelerator to dodge DNS TTL caching. You need to promote the replica, reconfigure apps, and **fence the old primary** so it stops accepting writes when it returns. And you need to decide between automatic failover, which risks flapping and false positives that cause split brain, and human-approved failover, which has a slower RTO and is most organizations' honest choice.

**A failover you haven't rehearsed doesn't exist.** Game-day it quarterly. Failback, returning after recovery, needs its own tested plan, because it's a reverse migration, not a switch.

### 4. Active-active: mostly about the write model

In active-active, every region serves users, which is the latency win: users hit the nearest region. Reads are easy: replicate data everywhere and read locally. **Writes are the fork in the road**, and there are three options.

**Single-writer is the recommended default.** Every region reads locally, but all writes route to one home region. Consistency stays simple. The costs are write latency for far-away users, and failover means promoting another region.

**Partitioned writers, or geo-homing.** Each record has a home region, for example the user's country of residence, which also fits data-sovereignty rules like India's Digital Personal Data Protection Act, or DPDP. Writes go to the home region, and reads are local. Operations that span partitions become distributed transactions; see `../data/distributed_transactions.md`.

**Multi-writer.** Any region accepts any write, so **conflicts become a feature of your life**: two regions concurrently update the same row. You need conflict resolution, using conflict-free replicated data types (CRDTs), last-writer-wins (LWW), or custom merge logic; see `../data/consistency_models.md`. Or you use a database that runs consensus on every write, like Spanner or CockroachDB, and pay cross-region latency on writes. That's PACELC in the flesh: even when there's no partition, you trade latency against consistency. Choose multi-writer only with a real requirement.

*Pause here: a user in Mumbai and a user in Virginia both edit the same agent's config at the same moment in a multi-writer setup with last-writer-wins. What happens?*

One edit silently disappears. Whichever write carries the later timestamp wins, and the other user's change is lost without an error. That's acceptable for some data, like a "last seen" field, and unacceptable for others, like a balance.

The managed shortcuts each pick one of these models. DynamoDB Global Tables and Cosmos DB are multi-writer with LWW-style conflict handling by default, so read the fine print; DynamoDB has also added a multi-region strong consistency mode for global tables, which trades write latency for consistency. Aurora Global Database is single-writer, with lag typically around a second and fast promotion. CockroachDB and Spanner are consistent, priced in latency.

### 5. The auxiliary state everyone forgets

The database gets all the attention, and then failover dies on something else. **Redis**, holding sessions or queues: do you replicate it, or accept losing it? **Kafka**: MirrorMaker or cluster linking copies topics, but consumer offsets don't translate one-to-one between clusters. Object storage: S3 cross-region replication is easy, so turn it on. Secrets and config. DNS TTLs. And **quota and capacity in the standby region**: a standby that can't scale up during a real event is decoration.

Here's how that goes wrong. Imagine it's 2 a.m. and you've just failed over to Singapore after a regional outage. The database promoted cleanly. But your Kubernetes autoscaler can't add nodes because your account's GPU and vCPU quota in Singapore was sized for the skeleton crew, and half the region's customers are failing over at the same time. Your consumers restart from the wrong Kafka offsets and reprocess an hour of events. And every user is logged out because sessions lived in an unreplicated Redis. The database was fine; everything around it wasn't.

So inventory *every* stateful dependency, and give each its own RPO and RTO answer.

### 6. Sequencing advice

Go in this order. Multi-AZ first, which is nearly free and always worth it. Then tier-one backups across regions, which are cheap and mandatory. Then warm standby, when the business RTO demands it. Then active-active *reads*, for latency. And active-active *writes* only under duress.

Each step multiplies your operational surface. Most companies claiming active-active actually run a well-rehearsed warm standby. That's not an insult; it's the correct trade.

## Related

- `../data/consistency_models.md` (the write-model trade is PACELC)
- `../data/consensus_and_coordination.md` (fencing, split brain)
- `../data/cdn_and_edge.md` (latency for static and read paths without multi-region)
- `capacity_estimation.md`
