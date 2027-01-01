# Multi-Tenancy and Noisy Neighbours

## In one breath

Multi-tenancy means one running system serves many separate customers, called tenants, at the same time, the way one apartment building houses many families. Sharing is what makes software-as-a-service cheap, because you are not running a whole copy of the product for every customer. The price of sharing is that one loud tenant can ruin things for everyone else, and one careless bug can show one tenant's data to another. Good multi-tenant design is about getting the savings of sharing while keeping every tenant feeling like they have the place to themselves.

## The problem it solves

Picture a helpdesk software company with about eight thousand business customers, from two-person startups to a large telecom operator. It is Monday, 10 am. The telecom's IT team kicks off a bulk import of four million old support tickets through the public API. They have a script with fifty parallel workers and no backoff.

Within minutes, the shared database's CPU is pinned. The job queue that sends email notifications fills up with the telecom's import events. A bakery in Pune that uses the product opens its dashboard and waits twenty seconds. A clinic chain in Hyderabad stops getting ticket notifications, because its emails are stuck behind four million import events in the same queue. Nobody at the bakery or the clinic did anything wrong. They just happen to live in the same building as a very loud neighbour.

This is the noisy neighbour problem, and it is the defining problem of multi-tenant systems. It has a twin that is even scarier: the data leak. In the same company, a developer writes a new report query and forgets to add "where tenant ID equals" to one join. For a few hours, the bakery can see a list of the clinic's patients' ticket subjects. One missing filter, one very bad week.

The company could avoid both problems by giving every customer a separate copy of everything. But eight thousand separate databases, app clusters and queues would cost a fortune and take an army to operate, and most of those copies would sit idle. So the real question is: how do you share almost everything, while still guaranteeing that tenants cannot see each other's data and cannot hurt each other's performance?

Where is this used? Everywhere software is sold as a service. Slack workspaces, Shopify shops, Notion workspaces, Stripe accounts, Salesforce orgs, Jira sites, and every cloud provider's shared services, from Amazon DynamoDB and SQS to the Kubernetes API server and Cloudflare Workers. If you build an agent platform where many teams deploy agents onto shared infrastructure, you are building a multi-tenant system too.

## Building the picture

Let's build it up from the most obvious design.

Start with the simplest way to serve many customers: give each one their own complete copy of the product. Their own app servers, their own database, their own queue. This is called the silo model. Isolation is perfect. A noisy tenant can only hurt themselves, and a data leak between tenants is nearly impossible because their data lives in different places. Keep this picture, because everything else is a compromise away from it.

So far we have one silo per tenant. The trouble starts when you have eight thousand tenants. Each silo has a minimum size, and most small customers use a tiny fraction of it. Deploys now mean upgrading eight thousand stacks. Onboarding a new customer means provisioning infrastructure, which takes minutes or hours instead of milliseconds. Your cloud bill is dominated by idle capacity. For small customers, this model simply does not pay.

So you flip to the opposite: everyone shares everything. One app fleet, one database, one set of queues. Every table gets a tenant ID column, and every query filters on it. This is the pool model. It is cheap, it uses capacity well because quiet tenants leave room for busy ones, and onboarding is just inserting a row. Most SaaS products start here.

Now we have a pool. Two new problems arrive together. The first is isolation of data. Every single query in the codebase must remember the tenant filter, forever, across every developer who ever touches it. That is a promise humans cannot keep. The fix is to move the filter out of the application code and into the database itself. In PostgreSQL this is called Row-Level Security, or RLS. You tell the database, "on this table, a session can only see rows whose tenant ID matches the tenant this session says it belongs to." The application sets the current tenant once at the start of each transaction, and the database enforces the filter on every query, even the ones developers forgot about.

The second problem is the noisy neighbour, our telecom import. Sharing capacity means one tenant can consume all of it. The first tool is a per-tenant quota: each tenant may send, say, a hundred requests per second and run at most ten concurrent heavy operations. When the telecom's fifty workers exceed that, the extra requests get a polite "too many requests" response, and everyone else keeps their share. This is tenant-aware rate limiting, and it is usually a token bucket keyed by tenant ID.

So far we have a pool, RLS for data isolation, and quotas at the front door. The trouble now is inside. Quotas control how fast work enters, but once work is queued, a plain first-in-first-out queue still lets a tenant who enqueued four million jobs sit in front of the clinic's single email. So you make the queues and workers tenant-aware. Instead of one line, you keep one small line per tenant and let the workers take turns across lines, one job from the telecom, one from the clinic, one from the bakery, and so on. This is fair queuing. A tenant with a huge backlog only slows itself down, while a tenant with one job gets served almost immediately.

Now picture going one step further. Even with fair queuing, the telecom's jobs still run on the same worker machines as everyone else. If one of its jobs triggers a memory leak or a crash, it can take out the shared workers. Shuffle sharding helps here: give each tenant a small, random subset of workers, so that any two tenants rarely share the same full set. A poison tenant then damages only a slice of anyone else's capacity.

Next comes placement. As you grow, one database is not enough, so you spread tenants over several database servers, or shards. Now you have to decide which tenant lives where, and that decision is not permanent. The telecom grows, becomes the biggest tenant on shard three, and starts hurting the other tenants there. So you need rebalancing: moving a tenant from one shard to another without downtime. Tenant placement becomes an ongoing job, a bit like a hotel manager moving a loud wedding party to its own floor.

That leads naturally to the bridge model, a mix of silo and pool. Most tenants share pooled infrastructure. Big or sensitive tenants, the telecom, a bank, a hospital, get dedicated pieces, perhaps their own database or their own worker pool, while still sharing the web tier and the code. Often this is sold as a pricing tier: basic customers are pooled, enterprise customers pay for a silo.

Finally, money. In a pool, your cloud bill arrives as one number for the whole shared database and fleet. But you need to know what each tenant actually costs you, to price plans sensibly and spot tenants who cost more than they pay. So you instrument every request with the tenant ID, measure each tenant's share of compute, storage and queue time, and split the shared bill in those proportions. This is per-tenant cost attribution.

Step back and look at the whole picture. Tenants share a pooled fleet, with a tenant ID riding on every request. The database enforces data isolation with row-level security, or separates tenants into schemas or databases. A rate limiter at the front door gives each tenant a quota. Queues and schedulers inside take turns across tenants so no one can jump the line. Shuffle sharding limits how much any tenant can break. A placement system decides which shard each tenant lives on and moves tenants when they grow. The biggest or most sensitive tenants get dedicated pieces in a bridge model. And a metering pipeline turns all that shared usage into a cost per tenant. That is a complete multi-tenant system.

## The mental model

Think of a large apartment society in Bangalore, a few hundred flats across several towers.

Each family is a tenant. They share the building's expensive things: the lifts, the water tank, the generator, the security at the gate, the clubhouse. That sharing is the pool model, and it is why a flat in a society costs far less than building your own independent house with your own borewell and generator. An independent villa is the silo model: total privacy and control, much higher cost.

Each flat has its own locked door, and the building's design, not the families' good manners, is what stops one family walking into another's flat. That locked door is row-level security. The building enforces it, so nobody has to remember to check.

The water tank is a shared resource, and a family that runs a washing machine, two geysers and a garden hose at once can drain it for everyone. So the society sets rules: a fair share of water per flat per day, and a meter on each flat. That is the per-tenant quota. The lifts are a queue; a fair lift lets people from every floor take turns, rather than letting a family moving house occupy both lifts for the whole morning. That is fair queuing.

When one family grows into a joint family of fifteen, the association may suggest they move to a bigger flat in a quieter tower. That is tenant placement and rebalancing. Some societies also have a few premium penthouses with a private lift and their own water tank, still inside the same gated campus and sharing the security and clubhouse. That is the bridge model. And at the end of the month, the maintenance bill is split by flat size and metered usage, so the family with three cars and a garden pays more than the single student. That is per-tenant cost attribution.

The takeaway: multi-tenancy is a shared building, and good design is locked doors enforced by the building, fair shares of every shared resource, and the ability to move the loud families without disturbing anyone.

## The types, going deeper

### Silo, pool and bridge: the three tenancy models

The AWS SaaS Lens and its whitepapers give these models their common names. In the silo model, each tenant has dedicated resources. In the pool model, tenants share resources. The bridge model is, in the SaaS Lens's words, the mix of silo and pool that many solutions end up needing; its example pools the web tier while siloing business logic and storage per tenant.

You can apply these models to the whole stack or layer by layer. The SaaS Architecture Fundamentals whitepaper describes "full stack silo" and "full stack pool", and a tier-based deployment where basic-tier tenants who pay a moderate price live in the pool, and premium-tier tenants who pay more get their own stacks. It also makes an important point: even siloed tenants should run the same version and configuration of the software, with no one-off customisations, so that you still operate one product, not eight thousand slightly different ones.

When to pick which. Pick the pool by default, because it is cheapest, onboards instantly and uses capacity best. Pick a silo for tenants with regulatory or contractual isolation needs, such as data residency or a dedicated encryption key, for tenants so large they would dominate any shared resource, and for tenants who will pay for it. Pick bridge when your services have different isolation needs, for example a shared web tier, but a dedicated database for enterprise customers.

What each costs. Silo costs money and operational effort per tenant, and slows onboarding. Pool costs engineering effort on isolation and fairness, and the blast radius of any bug is every tenant. Bridge costs complexity, because your code, deployment and routing must handle both shapes, and you need a routing layer that knows which tenant lives where.

How each fails. Silos fail by sprawl: thousands of stacks drifting out of date and an upgrade process that takes weeks. Pools fail by leaks and noisy neighbours. Bridges fail when the two shapes drift apart, and a feature works for pooled tenants but breaks for siloed ones because nobody tested it there.

### Multi-tenant PostgreSQL: three ways to lay out the data

Since Postgres is where most SaaS data lives, it is worth going carefully through the three layouts. They mirror the silo, pool and bridge models at the database level.

The first layout is shared tables with a tenant ID column, the pool. Every table has a tenant ID, every index starts with it, and every query filters on it. This scales to millions of tenants and lets you run cross-tenant analytics easily. The risk is the missing filter, which is exactly what row-level security solves.

Row-level security works like this. You enable it on a table and create a policy. The policy is an expression that Postgres adds to every query on that table for the roles it applies to. A policy's USING clause decides which existing rows a command can see or touch; its WITH CHECK clause decides which new or changed rows a command is allowed to write. If you give only USING, Postgres uses the same expression for WITH CHECK, so a tenant cannot insert a row that belongs to another tenant either. If RLS is enabled and no policy exists, Postgres defaults to deny: no rows are visible at all.

The AWS Database Blog's pattern uses a session setting to carry the current tenant. The next snippet enables RLS on a tickets table, forces it to apply even to the table owner, and creates a policy comparing each row's tenant ID with a setting named app dot current tenant.

```sql
ALTER TABLE tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE tickets FORCE ROW LEVEL SECURITY;

CREATE POLICY tenant_isolation ON tickets
  USING (tenant_id = current_setting('app.current_tenant')::uuid);
```

The application then sets the tenant at the start of each transaction. The next snippet, in Python with a parameterised call, sets the value only for the current transaction, by passing true as the third argument to set config.

```python
async with conn.transaction():
    await conn.execute(
        "SELECT set_config('app.current_tenant', $1, true)", str(tenant_id)
    )
    rows = await conn.fetch("SELECT * FROM tickets WHERE status = 'open'")
```

There are four traps worth knowing cold. First, superusers and roles with the BYPASSRLS attribute always bypass row security, and table owners bypass it too unless you use FORCE ROW LEVEL SECURITY, so your application must connect as a plain role that owns nothing. Second, connection poolers. A session-level SET survives on the connection after your request ends, and the AWS blog warns that session variables may be incompatible with server-side pooling like PgBouncer. If PgBouncer is in transaction mode, the next transaction on that connection might belong to a different tenant and inherit the wrong setting. Setting the value per transaction, as in the snippet above, avoids that. Third, Postgres's own documentation notes that referential integrity checks, such as unique constraints and foreign keys, always bypass row security. That means a tenant trying to insert a duplicate value can learn that the value exists for some other tenant, a so-called covert channel. Scope unique constraints with the tenant ID, for example unique on tenant ID plus email, not on email alone. Fourth, performance: the policy is just another predicate, so every index must lead with tenant ID or queries will scan across all tenants' rows.

The second layout is schema-per-tenant. Each tenant gets its own Postgres schema, a namespace holding its own copy of every table. Isolation is stronger, because a query in one schema cannot accidentally touch another without naming it, and per-tenant backup, restore and deletion are easy. You can even customise tables per tenant. The costs arrive with scale. Every schema migration has to run once per schema, so ten thousand tenants means ten thousand migrations per release, and some will fail halfway. The database's system catalogue grows with every table in every schema. Citus, the distributed Postgres extension, says in its schema-based sharding announcement that its schema model fits roughly one to ten thousand tenants, and recommends careful thought about the sharding model if you expect more than ten thousand schemas. Schema-per-tenant suits B2B products with hundreds or a few thousand substantial tenants. It does not suit a consumer app with millions of users.

The third layout is database-per-tenant, the silo. Each tenant gets its own database, possibly its own server. This is the strongest isolation inside Postgres, easy to move and restore, and fits regulated customers or data residency. It costs the most, multiplies connections, because each database needs its own pool, and makes fleet-wide changes heavy. It is usually reserved for the enterprise tier in a bridge model.

Real systems blend these. Notion, for example, used schemas not per tenant but per logical shard: it split its data into four hundred and eighty logical shards, each a Postgres schema holding its own copies of the sharded tables, spread across thirty-two physical databases, with the workspace ID as the partition key. Many tenants share each logical shard, and logical shards can move between physical databases as load changes. Citus similarly lets you combine row-based sharding for many small tenants with distributed schemas for large ones.

### Per-tenant quotas and tenant-aware rate limits

David Yanacek's Builders' Library article on fairness in multi-tenant systems gives the goal in one line: "Fairness means that every client in a multi-tenant system is provided with a single-tenant experience." Its central argument is that plain load shedding, rejecting work when the server is overloaded, is not enough in multi-tenant systems, because a sudden overall spike is usually caused by one tenant, and shedding at random punishes innocent tenants along with the guilty one. You need quotas per tenant, so the excess from the offending tenant is rejected while others keep their performance.

The article's worked example makes it concrete. A service is scaled for ten thousand transactions per second and currently serves five thousand. Client A has a quota of one thousand. A spikes from five hundred to three thousand per second. The service admits one thousand per second for A within its quota, and rejects the other two thousand, unless spare capacity lets it admit some of them. Over-quota responses use HTTP status 429, Too Many Requests, which tells the client "you exceeded your limit," as opposed to 5xx codes, which mean "the server failed."

There are two kinds of quota. A rate quota limits requests per unit of time, usually with a token bucket: tokens refill at a steady rate up to a maximum burst size, each request spends one, and an empty bucket means rejection. A concurrency quota limits how many operations are in flight at once, which matters for expensive operations like exports, imports or large queries, where the rate alone says little about load. Stripe's well-known post on rate limiters describes exactly this split. Its request rate limiter caps each user at N requests per second with short bursts allowed, and Stripe calls it by far the most important. Its concurrent requests limiter caps in-flight requests, for example at twenty, to protect CPU-heavy endpoints. On top of those, it runs two load shedders that are not per tenant at all: a fleet usage load shedder that reserves a share of capacity, for example twenty percent, for critical methods like creating charges, and a worker utilisation load shedder that sheds test-mode traffic first, then less critical traffic, during incidents. Stripe also stresses two operational lessons: rate limiters should fail open if their own code breaks, and shedding should ramp slowly to avoid flapping.

A senior-level refinement is that not all requests cost the same. Listing one ticket and exporting a million tickets are both "one request." The fairness article suggests charging variable-cost calls as multiple requests, or debiting the bucket after the call completes, once the real cost is known. LLM platforms have the extreme version of this problem: one request with a short prompt and one with a hundred-thousand-token context differ in cost by orders of magnitude, which is why providers limit tokens per minute as well as requests per minute.

Distributed enforcement is its own design problem. If you have forty API servers, a per-tenant quota can be enforced locally by giving each server one fortieth of the quota, which is simple but wrong when a tenant's traffic is uneven across servers. It can be enforced centrally with a shared counter, often in Redis, as Stripe does, which is accurate but adds a network hop and a dependency. Or servers can share observed rates periodically. The fairness article lists these options and their trade-offs between accuracy, scalability and operational simplicity.

How quotas fail: limits set so tight that tenants are throttled while the fleet sits idle, limits set so loose they protect nothing, high-cardinality keys, such as per IP address, that blow up memory, and clients that respond to 429s by retrying immediately and making things worse. The AWS SDK, for example, stops retrying when errors are frequent, which is the behaviour you want from your own clients too.

### Fair queuing and tenant-aware scheduling

Quotas decide what enters; fair queuing decides what runs next. The idea, from network routers decades ago, is to keep a separate queue per flow, here per tenant, and serve the queues in turn.

The simplest version is round robin: take one item from each non-empty tenant queue in rotation. It ignores job size, so a tenant whose jobs take ten seconds gets more worker time than one whose jobs take ten milliseconds. Deficit round robin fixes that by giving each tenant a budget, called a quantum, of work per round. A tenant can run jobs until its budget is spent, and unspent budget carries over. Weighted fair queuing goes one step further and gives tenants different weights, so an enterprise tenant can receive twice the share of a free-tier tenant while still never starving anyone.

The next snippet is a minimal deficit round robin scheduler in Python. Each tenant has its own queue of jobs with an estimated cost; each round, a tenant's deficit grows by its weighted quantum, and it may run jobs while its deficit covers their cost.

```python
from collections import deque, defaultdict

class DRRScheduler:
    def __init__(self, quantum: float = 1.0):
        self.queues = defaultdict(deque)   # tenant -> deque of (job, cost)
        self.deficit = defaultdict(float)
        self.weight = defaultdict(lambda: 1.0)
        self.active = deque()              # tenants with pending work
        self.quantum = quantum

    def submit(self, tenant, job, cost):
        if not self.queues[tenant]:
            self.active.append(tenant)
        self.queues[tenant].append((job, cost))

    def next_batch(self):
        tenant = self.active.popleft()
        self.deficit[tenant] += self.quantum * self.weight[tenant]
        batch, q = [], self.queues[tenant]
        while q and q[0][1] <= self.deficit[tenant]:
            job, cost = q.popleft()
            self.deficit[tenant] -= cost
            batch.append(job)
        if q:
            self.active.append(tenant)     # still has work, back of the line
        else:
            self.deficit[tenant] = 0.0     # idle tenants do not hoard credit
        return tenant, batch
```

Fair queuing has now shown up as a managed feature in several places, which tells you how common the problem is. In July 2025, AWS launched Amazon SQS fair queues. You set a message group ID on each message to identify its tenant, and on a standard queue, SQS watches how in-flight messages are spread across tenants. When one tenant builds a backlog, SQS changes delivery order to favour quiet tenants' messages, so their wait times stay low while the noisy tenant's own messages wait longer, all without consumer code changes. It also publishes metrics such as the approximate number of noisy groups and the age of the oldest message in quiet groups.

The Kubernetes API server has the same problem, with controllers and users as its tenants. Its API Priority and Fairness feature, stable since Kubernetes 1.29, classifies each request with a FlowSchema into a priority level, each level with its own concurrency limit, and lets idle levels lend concurrency to busy ones. Within a level, each request belongs to a flow, identified by its FlowSchema plus a distinguisher such as the requesting user or namespace, and flows are assigned to queues using shuffle sharding, which the documentation says insulates low-intensity flows from high-intensity ones. Expensive requests, such as large lists, take more than one "seat" of concurrency, which is the same variable-cost idea as above.

LLM serving is the newest frontier. The OSDI 2024 paper "Fairness in Serving Large Language Models" points out that most major LLM services protect themselves with request rate limits, which leads to under-used hardware and poor experience when spare capacity exists. It proposes the Virtual Token Counter, a fair scheduler built on continuous batching that measures each client's service by a cost function of input and output tokens processed, proves a tight upper bound of two times on the service difference between two backlogged clients, and remains work-conserving, meaning it never leaves the hardware idle while someone is waiting. If you are building an agent platform where many teams share a model gateway, this is the shape of scheduler you eventually want.

How fair scheduling fails: cost estimates that are badly wrong, so a "cheap" job hogs a worker for minutes; too many tenants for per-tenant queues to be cheap, which is where hashing tenants into a fixed set of queues comes in; and priority inversion, where a high-weight tenant's job waits on a lock held by a low-weight tenant's job.

### Shuffle sharding for tenants

Shuffle sharding is covered in depth in the cell-based architecture doc, so here is the tenant angle. You have N workers or queues, and each tenant is assigned a fixed random subset of k of them, its hand. Colm MacCárthaigh's Builders' Library article uses eight workers with hands of two: there are twenty-eight possible pairs, and a poison tenant that kills its two workers leaves any other tenant with at least one healthy worker, as long as clients retry. Amazon Route 53 gives each customer domain four of two thousand and forty-eight virtual name servers, about seven hundred and thirty billion combinations, so no two domains share more than two.

For tenants, shuffle sharding has two uses. It limits the damage of a tenant that crashes things, as above. And it scales fair queuing: instead of one queue per tenant, which breaks down with millions of tenants, you keep a fixed number of queues and hash each tenant to a hand of a few, placing each request in the shortest queue of its hand. That is how Kubernetes API Priority and Fairness assigns flows to queues. A flooding tenant fills only its own few queues, and everyone else almost always has at least one queue it does not share with the flood.

It costs you fault-tolerant clients, because the benefit only appears if a request can retry on another member of its hand, and stable assignment, because reshuffling every tenant on every deploy would defeat the purpose.

### Tenant placement and rebalancing

Once tenants are spread across shards, cells or clusters, placement becomes a continuous bin-packing problem. Each shard has capacity in several dimensions: CPU, memory, storage, connections, input-output operations. Each tenant consumes some of each. The placement system decides where new tenants go and when existing ones must move.

Start with the simplest policy: place new tenants on the least-loaded shard. That works until tenants grow unevenly. So you add continuous monitoring of each tenant's share of each shard, and a threshold: when one tenant exceeds, say, a quarter of a shard's capacity, or a shard runs hot for a sustained period, the system plans a move. Moves use the same clone, catch up, flip and redirect sequence described in the cell doc, and the routing layer must learn the new location atomically.

Two design choices make rebalancing much easier. The first is an indirection layer of logical shards. Instead of mapping tenants straight onto physical databases, map them onto many logical shards, and map logical shards onto fewer physical servers. Notion's four hundred and eighty logical shards over thirty-two databases is a classic example, and Notion noted that four hundred and eighty was chosen because it has many divisors, so it divides evenly across forty or forty-eight hosts. Moving a whole logical shard is a routine operation. The second is automation from the platform. Citus can rebalance distributed schemas across nodes based on disk usage without downtime, giving large schemas more room and packing small ones together. DynamoDB goes further inside a single table: its adaptive capacity rebalances partitions so frequently accessed items do not sit on the same partition, and can isolate a single very hot item on its own partition, up to the partition maximum of three thousand read capacity units and one thousand write capacity units.

How placement fails: moves that are too slow, so a hot tenant hurts its neighbours for days; moves that trigger on short spikes and cause churn; a tenant that outgrows the largest shard entirely, which means it needs a dedicated silo; and moves that forget secondary state, such as caches, search indexes, or scheduled jobs, still pointing at the old location.

### Isolation beyond the database: compute and hardware

Noisy neighbours are not only a database problem. On shared machines, tenants compete for CPU, memory bandwidth, disk and network. Containers on Kubernetes use Linux cgroups to cap CPU and memory, which contains the worst behaviour but does not isolate caches or memory bandwidth. Per-tenant worker pools, or separate node pools for enterprise tenants, are the compute version of the bridge model.

Serverless platforms show the extreme end of dense multi-tenant compute. Cloudflare Workers run many customers' code inside V8 isolates within a single process, because, as its security model page explains, a process per tenant would cost far more CPU and memory. To keep this safe, the runtime sandboxes each process with Linux namespaces and seccomp, groups Workers into separate runtime instances called cordons by trust level, so Free-plan code is kept apart from higher-trust customers, moves suspicious or CPU-heavy Workers into their own processes, and blocks precise timers to blunt Spectre-style side-channel attacks. It is a good example of layering isolation mechanisms rather than trusting any single one. AWS Lambda, by contrast, isolates functions using Firecracker micro virtual machines, a heavier but stronger boundary.

### Per-tenant cost attribution

In a silo, cost attribution is easy: tag each tenant's resources or give each tenant its own cloud account, and the bill is already split. In a pool, the bill is one number, and you have to work out each tenant's share.

The AWS Partner Network post on calculating tenant costs lays out the standard approach. First, separate metering, the dimensions you bill customers on, like seats or storage, from consumption, what a tenant actually costs you to run. Then instrument every service's entry points with log events that carry the tenant ID, so you know which tenant drove which operations. For storage, track activity through a shared data-access layer and periodically measure each tenant's data footprint. Then convert usage into percentages: if a tenant drives twenty percent of a service's activity, assign it about twenty percent of that service's compute cost. Choose the metric per service, calls, CPU time or bytes, whatever best tracks cost there, and apportion compute and storage separately, since they do not always correlate. The post is explicit that the goal is data that is "good enough", an approximation of the distribution, refined over time.

In practice, you emit tenant ID as a dimension on your traces and metrics, aggregate daily into a cost table per tenant per service, and join it with revenue. With OpenTelemetry, that means a tenant attribute on every span, with care about metric cardinality, since a tenant label on a high-resolution metric across a hundred thousand tenants can be more expensive than the thing you are measuring. The payoff is large: it shows you which tenants are unprofitable, which features are expensive, and where a quota or a pricing change is needed.

## In the real world

Notion's 2021 post "Herding elephants" describes moving off a single Postgres database when vacuum began to stall and transaction ID wraparound became, in its words, an existential threat. Notion built application-level sharding with workspace ID as the partition key, four hundred and eighty logical shards as Postgres schemas, spread over thirty-two physical databases at fifteen logical shards each. The migration used double writes through an audit log, a backfill that took about three days on one very large instance, verification, and a switch-over with about five minutes of scheduled maintenance.

Citus 12, released in July 2023, added schema-based sharding to distributed Postgres. With one setting turned on, each new schema becomes a distributed schema whose tables live together on one node, so queries inside a tenant's schema run on a single node. Citus positions schema-based sharding for roughly one to ten thousand larger tenants, often B2B, and row-based sharding on a tenant ID column, with row-level security for access control, for hundreds to millions of small tenants, and lets you combine them.

Amazon's services are a long-running example of multi-tenancy at cloud scale. David Yanacek's fairness article describes per-account quotas, token buckets, layered admission control and 429 responses across AWS, and DynamoDB allocating fractions of servers to tables and adjusting them as workloads change. DynamoDB's burst capacity retains up to three hundred seconds of unused capacity for spikes, and its adaptive capacity isolates hot items. Amazon SQS fair queues, launched in July 2025, brought tenant-aware delivery ordering to standard queues with no consumer changes.

Stripe's rate limiter post describes four layers: a per-user request rate limiter, a per-user concurrent requests limiter, a fleet usage load shedder that reserves capacity for critical requests like creating charges, and a worker utilisation load shedder that sheds test-mode traffic first during incidents, all backed by Redis.

Kubernetes API Priority and Fairness, stable since version 1.29, is fair queuing with shuffle sharding built into one of the most widely run control planes in the world, protecting the API server from any one controller or user flooding it.

Cloudflare Workers shows multi-tenant compute at high density, thousands of tenants per machine in V8 isolates, with cordons separating tenants by trust level and several side-channel defences layered on top.

Shopify, covered in the cell-based architecture doc, is a useful bridge-model example: its pods give each group of shops fully isolated datastores, while app servers, job workers and load balancers are shared, with the rule that any shared resource talks to only one pod at a time.

## Questions to sit with

You have RLS enabled on every table, yet a penetration tester reads another tenant's rows. The app connects as the role that ran the migrations. What happened?
Answer: The migration role owns the tables, and table owners bypass row security unless FORCE ROW LEVEL SECURITY is set. Connect the app as a separate role that owns nothing and has no BYPASSRLS, and force RLS on the tables.

After moving PgBouncer to transaction pooling mode, a customer reports seeing tickets that are not theirs, intermittently. Why?
Answer: The tenant was being set with a session-level SET, which stays on the server connection after the transaction ends, so the next transaction from a different tenant on that connection inherited it. Set the tenant per transaction with SET LOCAL or set config with the local flag, and reject queries where the setting is missing.

Your per-tenant quota is a hundred requests per second, and small customers are happy, but your fleet runs at thirty percent utilisation while the largest customer complains about constant 429s. What would you change?
Answer: Hard quotas are wasting idle capacity. Let tenants burst above their quota when spare capacity exists, as the fairness article describes, with fair queuing deciding who gets the spare capacity, and offer higher quotas as a paid tier.

You chose schema-per-tenant two years ago. You now have forty thousand tenants, and each release's migrations take six hours and often fail halfway. What are your options?
Answer: Move small tenants into shared tables with a tenant ID and RLS, keeping schemas or dedicated databases only for large tenants, which is a bridge model. Also make migrations idempotent and resumable per schema, and run them in the background with versioned code that tolerates both schema versions.

One tenant enqueues two million background jobs at once. Other tenants' jobs now take an hour to start. Name two fixes, one quick and one structural.
Answer: Quick: cap the tenant's concurrency or enqueue rate. Structural: make the queue tenant-aware with fair queuing or deficit round robin, or use a managed option like SQS fair queues with the tenant as the message group, so one backlog cannot delay everyone else.

You run a shared LLM gateway for fifty internal teams, with a requests-per-minute limit per team. One team sends few requests with enormous contexts and starves everyone. What is the right unit of fairness?
Answer: Tokens, not requests. Measure and schedule by input and output tokens, as the Virtual Token Counter paper does, and set token-per-minute quotas alongside request limits.

Your cost dashboard says your largest tenant generates twelve percent of revenue and forty percent of database cost. What do you do with that information?
Answer: Confirm the attribution metric is right for that service, find which features drive the cost, then decide between optimising those paths, moving the tenant to a dedicated, priced silo, or renegotiating their plan. Without per-tenant attribution, you would never have seen it.

## Practice

Design exercise, about forty minutes. Design the multi-tenant architecture for a B2B helpdesk product with ten thousand tenants, where the top ten tenants produce half of all traffic, some tenants are hospitals with data-residency requirements, and the product includes an API, a dashboard and a background job system that sends emails and runs imports. A good answer chooses pool, silo or bridge per layer and justifies each, picks a Postgres layout and explains how isolation is enforced, describes per-tenant rate and concurrency quotas at the API, a fair job queue, how tenants are placed on shards and moved, how hospitals are handled, and how per-tenant cost is measured. Finish line: you can walk through exactly what happens, layer by layer, when the largest tenant starts a four-million-ticket import on a Monday morning, and explain why the bakery's dashboard stays fast. For a timed rep, Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to practise a rate limiter or multi-tenant design under the clock.

Database lab, about an hour. In a local Postgres, create a tickets table with a tenant ID, enable and force row-level security with a policy on a setting named app dot current tenant, and create an application role that owns nothing. Write a Python test with two tenants that proves four things: tenant A cannot select tenant B's rows; tenant A cannot insert a row with tenant B's ID; a session with no tenant set sees nothing or errors; and the table owner, without FORCE, would see everything, which shows why FORCE matters. Finish line: all four assertions pass and you can explain each one.

Scheduling lab, about forty-five minutes. Take the deficit round robin scheduler from the deep section. Simulate three tenants: one submits ten thousand jobs of cost one, one submits ten jobs of cost one, and one submits five jobs of cost twenty. Record, for each tenant, how many scheduling rounds pass before its last job runs, first with a plain first-in-first-out queue and then with the scheduler. Finish line: with the scheduler, the small tenant's jobs all finish within its first few turns, while with FIFO they wait behind all ten thousand, and you can explain why the cost-twenty tenant needs several rounds to build enough deficit.

Debug this incident. On a Tuesday afternoon, p99 latency for all tenants on database shard seven triples. Overall request volume is flat. Per-tenant metrics show one tenant's query count is normal, but its rows read per query jumped a hundredfold after it bulk-imported data last night. Describe what is happening and three actions, in order. Finish line: your answer identifies a noisy neighbour whose cost per request, not request count, exploded, probably from a missing index or a query plan change on its now-large data, and your actions cover immediate relief, such as a concurrency cap or statement timeout for that tenant, the real fix, such as the right index, and the structural fix, such as cost-based quotas and moving the tenant to a less crowded shard.

## Related docs

- [Cell-based architecture](./cell_based_architecture.md)
- [Control plane and data plane](./control_plane_data_plane.md)
- [Postgres at scale](./postgres_at_scale.md)
- [AI gateways and agent infrastructure](./ai_gateways_agent_infrastructure.md)
- [LLM inference at scale](./llm_inference_at_scale.md)
- [Kubernetes at scale](./kubernetes_at_scale.md)
- [Observability at scale](./observability_at_scale.md)
- [Edge compute and Durable Objects](./edge_compute_durable_objects.md)
- [Rate limiting](../requests/rate_limiting.md)
- [Backpressure and load shedding](../requests/backpressure_load_shedding.md)
- [Queueing theory](../requests/queueing_theory.md)
- [Database scaling](../database_scaling.md)
- [Consistent hashing](../data/consistent_hashing.md)
- [Authentication and authorisation](../security/authn_authz.md)
- [Case study: Shopify](../case-studies/shopify.md)
- [Case study: Stripe](../case-studies/stripe.md)
- [Postgres internals: MVCC](../../db/postgres_internals_2_mvcc.md)
- [Linux cgroups and Kubernetes limits](../../fundamentals/os/linux_cgroups_k8s_limits.md)
- [Inference cost engineering](../../ai/inference/cost_engineering.md)

## Sources

- https://docs.aws.amazon.com/wellarchitected/latest/saas-lens/bridge-model.html — AWS SaaS Lens, the bridge model and silo and pool definitions
- https://docs.aws.amazon.com/whitepapers/latest/saas-architecture-fundamentals/full-stack-silo-and-pool.html — AWS SaaS Architecture Fundamentals, full stack silo and pool, tier-based deployment
- https://builder.aws.com/content/3Eupj3d2bo4fEvlzYbICMZNhQ3B/fairness-in-multi-tenant-systems — David Yanacek, Amazon Builders' Library, fairness, quotas and admission control
- https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding — Colm MacCárthaigh, Amazon Builders' Library, shuffle sharding
- https://www.postgresql.org/docs/current//ddl-rowsecurity.html — PostgreSQL documentation, row security policies
- https://aws.amazon.com/blogs/database/multi-tenant-data-isolation-with-postgresql-row-level-security — AWS Database Blog, multi-tenant isolation with PostgreSQL RLS
- https://www.citusdata.com/blog/2023/07/18/citus-12-schema-based-sharding-for-postgres/ — Citus 12 schema-based sharding announcement
- https://notion.com/blog/sharding-postgres-at-notion — Notion engineering, sharding Postgres by workspace
- https://stripe.com/blog/rate-limiters — Stripe engineering, the four rate limiters and load shedders
- https://aws.amazon.com/tw/blogs/compute/building-resilient-multi-tenant-systems-with-amazon-sqs-fair-queues/ — AWS Compute Blog, Amazon SQS fair queues
- https://www.kubernetes.io/docs/concepts/cluster-administration/flow-control/ — Kubernetes documentation, API Priority and Fairness
- https://v1-34.docs.kubernetes.io/docs/concepts/cluster-administration/flow-control — Kubernetes documentation, queuing section on shuffle sharding of flows
- https://www.usenix.org/conference/osdi24/presentation/sheng — "Fairness in Serving Large Language Models", OSDI 2024
- https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/burst-adaptive-capacity.html — DynamoDB burst and adaptive capacity
- https://developers.cloudflare.com/workers/reference/security-model/ — Cloudflare Workers security model, isolates and cordons
- https://aws.amazon.com/blogs/apn/calculating-tenant-costs-in-saas-environments — AWS Partner Network, calculating tenant costs in SaaS
- https://shopify.engineering/a-pods-architecture-to-allow-shopify-to-scale — Shopify engineering, pods architecture
