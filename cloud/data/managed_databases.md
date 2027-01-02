# Managed databases

## In one breath

A managed database is one the cloud installs, patches, backs up and fails over for you. You still design the schema, write the queries, size it, protect it and prove that you can recover. Knowing exactly where their job ends and yours begins is the point.

## The problem it solves

Your team runs Postgres on a virtual machine that someone set up a year ago. Backups go to the same disk. Nobody has restored one. The disk fills on a Sunday.

The wrong fix is to move to a managed service and stop thinking about it. The same slow query is still slow. The application still opens too many connections. And on the day of a failover, the service was up again in about a minute but the application held dead connections for ten.

The fix is to use the managed service for what it does well and to own the rest on purpose: high availability you understand, recovery you have rehearsed and an application that reconnects.

You meet this in every product with data, and in interview questions about failover, replicas and recovery.

## Building the picture

Start with one database server with a disk. If the machine fails, you are down until it is repaired or restored.

Add backups. Providers take a daily copy and keep the log of changes, so you can restore to a chosen moment. This is point in time recovery. It protects against bad deletes, which no replica will, because a replica copies the delete faithfully.

Notice that restoring takes time, often long for a large database, and usually creates a new server that your application must be pointed at.

So add a standby in another zone for availability. Changes are sent to it synchronously: a commit is not reported as done until the standby has it too. If the primary fails, the standby takes over under the same address. No committed data is lost in that case. The price is a little extra latency on writes, and a standby that in the basic form serves no reads. You pay for a machine that waits.

Now reads. If reads dominate, add read replicas, which copy asynchronously. They are cheaper to scale and they lag. A user who saves something and immediately reads from a replica may not see it. Send reads that must be current to the primary.

Now the application. During a failover every open connection breaks. The application must detect this, discard the connections, reconnect and retry what is safe to retry. It must not retry a write blindly when it cannot know whether it committed.

Finally, connections themselves. Postgres gives each connection its own process. Many application copies with generous pools exhaust it. A pooler in between shares a few real connections among many clients.

## The mental model

Think of renting a serviced office.

The landlord keeps the power on, fixes the lift and has a spare generator. You still arrange your own files, lock your cabinets and remember what is where. The generator is the standby. The off site copies of documents are backups. Photocopies in other rooms, which may be a page behind, are read replicas.

The takeaway line is this. A standby keeps you running, a backup lets you go back and neither does the other's job.

## The types, going deeper

### Managed relational services

Amazon offers the Relational Database Service, RDS, and Aurora, its own engine compatible with Postgres and MySQL with storage shared across zones. Microsoft offers Azure Database for PostgreSQL and Azure SQL. Google offers Cloud SQL, AlloyDB for heavier Postgres work and Spanner for horizontally scaled relational data.

Pick the plain managed Postgres first. Move to the provider's own engine when you need its scale or recovery features and accept that it ties you closer to them.

### High availability on each

On Amazon, a Multi AZ instance deployment has one standby that serves no reads. A Multi AZ cluster deployment has two standbys that can serve reads. Know which one you bought.

On Azure, zone redundant high availability keeps a standby in another zone that serves no traffic, commits wait for it and failover typically takes sixty to one hundred and twenty seconds.

On Google Cloud SQL, a regional instance writes synchronously to two zones, and Google says to expect about sixty seconds of unavailability during a failover.

These are typical figures from the documentation, not promises for your workload. Test it.

### Non relational services

Amazon DynamoDB, Azure Cosmos DB and Google's Firestore and Bigtable are key value or document or wide column stores that scale by partitioning. Choose them when your access patterns are known and simple and scale is large. The cost is that you design around the keys, ad hoc questions are hard, and a popular key becomes a hot partition no matter how much total capacity you bought. Several offer a choice between strong and eventual consistency.

### Caches

Each cloud has managed Redis compatible caching. A cache is not a database of record. Plan for it being empty.

### Recovery objectives

Two numbers frame every discussion. The recovery point objective is how much data you may lose, measured as time. The recovery time objective is how long you may be down. A nightly backup means a point objective of up to a day. Point in time recovery brings it to minutes. A synchronous standby brings it to zero for machine and zone failure. A regional disaster needs a copy in another region, which is asynchronous, so some loss is possible.

Say the numbers, then buy the design that meets them.

### Security

Put the database in a private network with no public address. Use short lived identity based sign in where the service supports it, or keep passwords in a secret manager and rotate them. Require encrypted connections. Give the application a role that cannot drop tables.

### Maintenance

The provider patches on a schedule, which may restart or fail over the database. Choose the window. Major version upgrades are your project, and need testing.

### A walked example

Your service uses Postgres for conversation state, with eight pods each holding twenty connections.

That is one hundred and sixty connections, and it doubles during a release while old and new pods overlap. You add a pooler and cut what reaches the database to a few dozen.

You enable zone redundant high availability and then force a failover in staging. The database returns in about a minute. Your service does not: the pool hands out dead connections. You add a connection check before use, a maximum connection age and a sensible connect timeout. You force it again and errors last only as long as the failover.

Then you rehearse the other failure. Someone deletes rows by mistake. The standby has already copied the deletion. You restore to a moment before it, into a new server, copy the missing rows back and note how long the whole exercise took. That number is your real recovery time.

### Sizing and performance

Managed does not mean tuned. Watch processor, memory, storage used, input and output operations, connections and the slowest queries. Most providers offer a query insight tool; use it before buying a bigger machine, because one missing index can look like a capacity problem. Check storage growth and whether it expands automatically, since a full disk stops writes, and automatic growth can usually not be shrunk back easily. Burstable small instances are fine for development and can collapse in production when their credit runs out.

### Schema changes without outages

Apply changes in steps that both the old and new code tolerate. Add a column as nullable, write to it, backfill in small batches, then start reading it and only later add the constraint. Create indexes in the mode that does not block writes. A single careless alteration on a large table can lock it for minutes, and high availability does not help, since the lock is replicated too.

### Cost

You pay for the instance, for the standby, for each replica, for storage and backups and sometimes for input and output and data transfer. High availability roughly doubles the instance part. Development environments left running are a common waste, so stop or downsize them.

### Moving in

Migrating an existing database usually means taking a copy, then streaming changes until the two are close, then switching during a short pause. Rehearse it, compare row counts and checks, and decide in advance how you would go back if the new one misbehaves, because once writes land there, going back means moving them too.

## In the real world

The providers' documentation makes the boundary plain. Amazon's describes a standby that does not serve reads in the instance deployment. Azure's notes that in progress requests may be terminated during failover, so applications must retry. Google's says existing connections close and clients reconnect to the same address. All three hand the reconnection problem to you.

### How to answer the design question

When asked how you would make a database highly available, do not start with product names. Start with the two numbers: how much data may we lose and how long may we be down. Then go through the failures one at a time. A machine fails: the synchronous standby takes over. A zone fails: the same, because the standby is elsewhere. Someone deletes data: point in time restore, since replicas copied the delete. A whole region fails: a copy in another region, promoted by a decision someone is authorised to make, losing whatever had not been copied.

Then close with the application. Connections will break, writes in flight will be uncertain, so operations need idempotency and reconnection needs backoff. And say how you would prove all of it, with a scheduled failover and a scheduled restore. Anyone can draw a standby. Fewer people can say when they last tested one.

### How would you move a busy database to a managed service with little downtime?

Create the target, copy a snapshot, then replicate changes continuously until the lag is near zero. Check row counts and key queries. Stop writes briefly, let the last changes arrive, point the application at the new database and resume. Keep the old one unchanged for a while, and know that going back after new writes needs those writes moved too. Rehearse the whole sequence first, and time it.

### A new service exhausts the database connections. What do you do?

First stop the damage by lowering that service's pool size or instance count. Then add up the worst case: instances multiplied by pool size, across every service, compared with the database's limit. Put a connection pooler in front if many short lived clients are normal, set timeouts on idle and long running work, and alert well before the limit is reached, not at it.

### Is a backup enough to say your data is safe?

Not until you have restored it. A restore shows whether the copy is complete, how long it takes, and whether you still have the keys and settings needed to use it. Schedule a restore drill and write down the measured time.

Whatever the provider manages, the schema, the queries and the indexes remain yours. A slow query stays slow on a managed service, and a bigger instance only hides it for a while. Look at the slowest statements regularly, and test schema changes against a copy with realistic data.

## Questions to sit with

### A replica is set up for availability. Is that enough?

Think before listening on.

Answer: An asynchronous replica can lose recent writes on promotion, and promotion may be manual. For zone failure without loss you want a synchronous standby with automatic failover.

### Users do not see their own updates. Why?

Think before listening on.

Answer: Reads go to a lagging replica. Route that user's reads to the primary for a while, or for those queries always.

### The database recovered in a minute but the service was down for ten. Why?

Think before listening on.

Answer: Stale pooled connections, cached addresses, long timeouts or retries piling up. Validate connections, set timeouts, back off with jitter and test failover.

### An engineer ran an update with no condition. What now?

Think before listening on.

Answer: Stop writes to that table if you can, restore to just before into a separate server, then copy back the affected data, handling writes made since.

### The database is at its connection limit with low processor use. What do you do?

Think before listening on.

Answer: Add a pooler, reduce pool sizes, find idle transactions holding connections and check that pods times pool size fits, including during releases.

### Would you choose DynamoDB for an admin tool with many filters?

Think before listening on.

Answer: No. Varied ad hoc queries suit a relational database. Key value stores reward known access patterns.

## Practice

First, restore a managed or local Postgres to a point in time. You pass if a row deleted after that point is back and you recorded how long it took.

Second, restart the primary under load. You pass if your service recovers without being restarted itself.

Third, write your recovery point and time objectives for one system and what delivers each. You pass if each number has a tested mechanism behind it.

## Related docs

Object storage beside this doc, the containers doc in the compute folder and the system design docs on database scaling and consistency models.

## Sources

- Amazon RDS, Multi-AZ deployments: https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/Concepts.MultiAZ.html
- Microsoft, reliability in Azure Database for PostgreSQL: https://learn.microsoft.com/en-us/azure/reliability/reliability-postgresql-flexible-server
- Google Cloud SQL for PostgreSQL, high availability: https://docs.cloud.google.com/sql/docs/postgres/high-availability
