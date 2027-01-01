# Cell-Based Architecture

## In one breath

A cell-based architecture takes one big system and splits it into several small, complete copies of itself, called cells. Each cell serves only its own slice of customers and shares nothing with the other cells. A very thin layer in front decides which cell each request belongs to. When something goes wrong, whether a bad deploy, a poisonous request or a broken machine, it hurts only one cell's customers instead of everyone.

## The problem it solves

Picture a payments company in Bangalore on the last evening of the month. Salaries have just landed, and millions of people are paying rent, credit card bills and school fees through UPI. The whole platform runs as one giant fleet. Every app server can talk to every database shard, every queue and every cache.

At 7:40 pm, an engineer ships a small change to how retries work in the payment-status service. It looks harmless in staging. In production, one specific merchant's callback endpoint is slow, and the new retry logic hammers it. Connection pools fill up. Because every app server shares the same pools to the same database, the slowdown spreads. Within ten minutes, payments are failing for every customer, not just that one merchant's customers. One bad change plus one odd customer equals a platform-wide outage on the busiest night of the month.

The engineers did nothing unusual. They had horizontal scaling, replicas, load balancers and multiple data centres. What they did not have was a wall. Nothing stopped a problem in one corner of the system from flowing into every other corner. The technical name for "how much of the system a single failure can take down" is the blast radius, and their blast radius was one hundred percent.

Cells are the wall. Now imagine the same company split into ten cells, each serving one tenth of merchants with its own app servers, its own database, its own queues. The bad deploy goes to one cell first. That cell's customers see errors for a few minutes, the rollout stops automatically, and the other ninety percent never notice.

Where is this used? Amazon Web Services says its own service teams have built this way for more than a decade, and it publishes a whole Well-Architected whitepaper on it. Slack rebuilt its most critical services around Availability Zone cells after a 2021 incident. Roblox moved to cells of about fourteen hundred machines after a 73-hour outage in October 2021. Shopify calls its cells "pods" and has run that way since 2016. DoorDash runs services as one Kubernetes deployment per cell. We will look at each of these in the real-world section.

## Building the picture

Let's build this from nothing, one piece at a time.

Start with the simplest system you can imagine. One application, one database, some users. Every request goes to the same place. This works beautifully until it gets big. Then you do the usual things: more app servers behind a load balancer, read replicas, maybe sharding the database. You now have a large, shared fleet. Keep that picture in your head, because it is the "before" state for almost every company that adopts cells.

So far we have one big fleet where anything can talk to anything. The trouble starts when you notice that scaling out did not shrink your blast radius at all. You have three kinds of failure that still hit everyone. The first is a bad deployment: new code goes out to the fleet and breaks it. The second is a poison request or a heavy customer: one unusual input or one enormous tenant drives a shared component into trouble, and the trouble spreads through shared pools and queues. The third is an infrastructure fault: a network link, a cache cluster, or a database primary that everybody depends on. Sharding the database helped a little with the third kind, but a shard going down can still break every request that happens to touch it, as Shopify found out.

Now picture taking your entire fleet, app servers and database and cache and queues, and making a complete, smaller copy of it. Then another. Then another. Each copy is a cell. A cell is not a microservice and not a shard of one database. It is the whole workload, everything needed to serve a request from start to finish, just sized for a fraction of the traffic. Cells do not share state and do not call each other. If cell three dies, cells one, two, four and five do not even notice, because they never talked to it.

This immediately raises a question: how does a request know which cell to go to? You need something in front. This is the cell router, and the AWS whitepaper describes it with a lovely phrase, "the thinnest possible layer". Its only job is to look at some identifier in the request, say a customer ID, look up which cell owns that customer, and forward the request there. That identifier is called the partition key. The router presents one single address to the outside world, so clients do not need to know cells exist.

The partition key deserves a moment. You want a key that matches the natural grain of your service, meaning the unit of work that rarely needs to touch another unit. For Slack, that might be a workspace. For Shopify, it is a shop. For a payments company, a merchant. If you choose well, almost every request can be answered entirely inside one cell. If you choose badly, say you partition a social network by user but every feed read needs fifty other users' posts, you will be constantly reaching across cells, and cross-cell calls are exactly what the design forbids.

So far we have cells and a router. Now think about what the router needs to know. It holds a mapping from partition keys to cells. Somebody has to create that mapping, add new cells when you grow, decide where new customers go, and move customers when a cell gets crowded. That somebody is the control plane. It provisions cells, places tenants, migrates them, and publishes the mapping. The cells themselves, serving live traffic, are the data plane. This split matters because the two have very different jobs. The data plane must stay up no matter what. The control plane can be slower and can even be down for a while, as long as the data plane keeps working.

That brings in static stability. The router should not need to call the control plane on every request. Instead, it keeps the whole mapping in memory, loaded from a file that the control plane writes to somewhere durable, such as an object store. If the control plane falls over, or even if the object store has a bad hour, the router keeps routing with the map it already has. It may be a little stale, so a brand new customer might not be routable yet, but nobody who already worked stops working. The AWS whitepaper describes exactly this pattern: routes loaded into memory from an S3 bucket, so that "even if the control plane, Amazon S3 or a zone is unavailable, the router is still able to direct traffic to the cells."

Now picture how you ship code. Before cells, a deploy went to the whole fleet, maybe in batches of servers, but every batch served every customer. With cells, you deploy in waves, one cell at a time. The first cell can be a canary cell that carries synthetic traffic or low-risk customers. You bake there, watch the metrics, and then move to the next cell, then two cells, then the rest. If something breaks, the rollback touches a small slice of customers. This is probably the single biggest day-to-day win of cells, more than protection from hardware faults.

Next comes sizing. How big should a cell be? Small cells mean a failure hurts fewer customers and each cell is easy to test at its full size. Big cells mean fewer things to operate and better use of capacity. And every cell must be big enough to fit your largest customer, because a customer cannot be split across cells. We will go deeper on this below, but hold onto the three forces: fit the biggest tenant, stay small enough to test at full scale, and stay large enough to be economical.

Then growth. Cells have a fixed maximum size, so you grow by adding cells, not by making cells bigger. This is the scale-out story in cells: capacity becomes a count of identical units. But customers grow too. A merchant that was tiny last year is now huge and crowding out its neighbours in cell four. So you need cell migration: moving a customer's data and traffic from one cell to another without downtime. The AWS guidance is blunt about this: start with a migration mechanism from day one, because you will need it.

Finally, add two more layers of protection on top. The first is shuffle sharding. Instead of every customer in a cell using all the cell's workers, each customer gets a small random combination of workers. Two customers rarely share the exact same combination, so a poison customer that kills its workers damages only a sliver of anyone else's capacity. The second is zonal isolation. A cloud region has several Availability Zones, which are separate data centres with separate power and networking. You can make each cell live inside a single zone, and make every service talk only to services in its own zone. Then a sick zone is just a sick cell, and you drain it by moving traffic away at the front door. This is exactly what Slack built.

Step back and look at the whole thing. Clients hit one address. A thin router reads the partition key, checks an in-memory map, and forwards to one of many identical cells. Each cell is a full copy of the system for its slice of customers, sharing nothing with its siblings. A control plane off to the side creates cells, places and moves customers, and publishes the map, but the data path never waits on it. Deploys roll out cell by cell. Inside cells, shuffle sharding protects customers from each other, and cells may be pinned to zones so a zone failure is contained. That is a cell-based architecture.

## The mental model

Think of a large Indian railway like the Mumbai suburban network, but imagine it redesigned after one jammed signal once froze every line in the city.

In the redesign, the city is split into several completely independent lines. Each line has its own trains, its own tracks, its own signal cabins, its own power feed and its own staff. Those are the cells. A line serves only the stations on its route and never borrows a train or a track from another line. If a signal fails on the Harbour line, the Western line keeps running as if nothing happened.

At the entrance of the big interchange station, there is a single enquiry window. You tell the clerk where you live, and they point you to the right platform. That clerk is the cell router. They do one thing only, they do it from a printed chart pinned to the wall, and they do not phone head office for every passenger. Your home station is the partition key.

Head office is the control plane. It decides when to open a new line, which new neighbourhoods go on which line, and when a fast-growing suburb needs to move to a less crowded line. It prints new charts and sends them to the enquiry window. If head office shuts for a day, the clerk keeps using yesterday's chart, and everyone still gets home. That is static stability.

New timetables are tried on one line first, on a quiet Sunday. If the new timetable causes chaos, only one line suffers, and it is rolled back before the other lines ever adopt it. That is the cell-by-cell deployment. And inside each line, coaches are assigned so that two large groups rarely share the same pair of coaches, so one rowdy group can only crowd a small part of anyone else's journey. That is shuffle sharding.

The takeaway: cells trade one big shared system for many small identical ones with a thin router in front, so that any single failure is, by construction, a partial failure.

## The types, going deeper

### Cell shapes: zonal, regional and global cells

The first design choice is where a cell's boundary sits relative to the cloud's own failure boundaries.

A regional cell, sometimes called a multi-AZ cell, spans all the Availability Zones in a region. Each cell has its own load balancer, its own auto-scaling group spread over three zones, its own multi-AZ database. This is the easiest kind to build, because you reuse all the managed multi-zone services your cloud offers. The cost, as the AWS whitepaper notes, is less control over a single zone's failure, especially gray failures. A gray failure is a partial, confusing failure where some components think a thing is healthy and others think it is dead. In a regional cell, a sick zone hurts every cell a little.

A zonal cell, also called a single-AZ cell, lives entirely inside one zone. Now the zone and the cell are the same failure unit, so you can tell exactly where a problem is, and you can evacuate the zone by draining its cell. The cost is that you need a router per zone, or clients that pick the right zonal endpoint, and you need your own plan for data durability across zones: replication to another zone, and a disaster recovery mode such as warm standby or active-active. The whitepaper also warns that cells were never meant to be failover domains for dependency failures, so if you go zonal, pair it with a proper disaster recovery design.

A global cell spans regions. This is rarer and usually reserved for systems that are global by nature, where the partition is by customer and each customer lives in one region-pair.

Why care so much about zones? Mike Furr's Builders' Library article on static stability gives a neat piece of arithmetic. If a request passes through one regional service spread over three zones, and one zone is impaired, there is a two in three chance that request avoids the bad zone. If the request passes through two regional services in a chain, that drops to two thirds times two thirds, which is four ninths. With N regional services chained, it is two thirds to the power of N, which shrinks fast. But if every service talks only to others in its own zone, the chance stays at two thirds no matter how long the chain. Zonal isolation stops small zone problems from compounding through a deep call graph.

### The cell router, from simple to sophisticated

The router has three common implementations, rising in control and complexity.

The simplest is DNS-based routing. Each tenant gets its own hostname, such as merchant-4821 dot api dot example dot com, and the DNS record points to that tenant's cell. Moving a tenant means changing a DNS record. DNS data planes are extremely available, and the whitepaper notes Route 53's data plane service level agreement is one hundred percent. The cost is slow, uneven propagation because of caching and time-to-live values, and the fact that clients must use a per-tenant hostname.

The next is a managed gateway as router, such as Amazon API Gateway backed by a mapping table in a key-value store with a cache in front. You get throttling, usage plans and canaries for free. The cost is a per-request lookup dependency on the mapping store, which you must protect carefully, since it is now shared by every cell.

The most controlled is a custom router fleet with the map held in memory. The control plane writes the map to a durable object store. Each router instance loads the whole map at startup and listens for updates. Every request is routed from memory, with no remote call. This is the statically stable version, and it is what large systems tend to converge on. Its costs are a longer bootstrap, since a router must load the map before serving, and the engineering of map distribution. There is also a subtle trap: the router is the only component that holds shared state about all cells, so it is a potential single point of failure. You keep it thin, with almost no business logic, you deploy it carefully and slowly, and ideally you make the router itself cellular, with several independent router fleets.

Routers do not have to speak HTTP. If your system is event-driven, the router can be a consumer that reads a shared topic and republishes each message onto the right cell's queue. The whitepaper's example is a payments queue where the router consumes the payment-request topic and delivers each message to the correct cell.

### Mapping keys to cells: four partitioning approaches

Once you have a partition key, you need a function from key to cell. The whitepaper lays out four approaches.

Full mapping stores an explicit row for every key, saying "tenant 4821 lives in cell 7." It gives you maximum control: you can put heavy tenants on quiet cells and move any tenant anywhere. The cost is a large table, a hard read and write dependency on it, and the need for read-your-writes consistency, so that a freshly placed tenant is routable immediately.

Prefix or range mapping assigns ranges of keys, or ranges of their hashes, to cells. The table is much smaller. The cost is hot cells, because you have no control over which keys inside a range turn out to be the busy ones.

Naive modulo hashes the key and takes the result modulo the number of cells. It needs almost no state and spreads load evenly. The fatal cost is that changing the number of cells changes the answer for almost every key, so adding a cell means moving nearly every tenant.

Consistent hashing with logical buckets fixes that. You hash each key into a fixed, large number of logical buckets, tens of thousands, and then keep a small table that maps buckets to the much smaller number of physical cells. Adding a cell means reassigning some buckets to it, and only the tenants in those buckets move. The cost is possible uneven spread, with some buckets hotter than others. Improvements such as jump consistent hashing from Lamping and Veach, or multi-probe consistent hashing, reduce that unevenness.

On top of any of these, you add an override table: a short list that forces specific keys to specific cells. You use it for testing, for quarantining a misbehaving tenant, and for pinning a giant tenant onto a dedicated cell.

Here is a small Python sketch of that last design. It hashes a tenant into one of sixteen thousand three hundred and eighty four buckets, checks the override table first, and then looks up the bucket's cell. The map would be loaded from a file written by the control plane.

```python
import hashlib

N_BUCKETS = 16384

class CellRouter:
    def __init__(self, bucket_to_cell: dict[int, str], overrides: dict[str, str]):
        self.bucket_to_cell = bucket_to_cell   # loaded into memory at startup
        self.overrides = overrides             # quarantine, giants, tests

    @staticmethod
    def bucket_of(tenant_id: str) -> int:
        digest = hashlib.sha256(tenant_id.encode()).digest()
        return int.from_bytes(digest[:8], "big") % N_BUCKETS

    def cell_for(self, tenant_id: str) -> str:
        if tenant_id in self.overrides:
            return self.overrides[tenant_id]
        return self.bucket_to_cell[self.bucket_of(tenant_id)]
```

Notice what is not in there: no network call, no database query, no business rule. That is what "thinnest possible layer" looks like in code.

### Cell sizing: the three opposing forces

The whitepaper frames sizing as three forces pulling against each other. A cell must be big enough to fit your largest workload, because one tenant cannot span cells. It must be small enough to test at full scale, so that you truly know its breaking point. And it must be big enough to get economies of scale, so you are not paying for dozens of half-empty clusters.

Smaller cells give you a smaller blast radius per failure, fewer surprises from hitting scaling limits, easier full-scale testing, and less idle capacity per cell. Larger cells give you fewer things to operate and better utilisation. In practice, teams pick a cell size from load tests, expressed in concrete limits: how many requests per second, how many tenants, how many gigabytes per second of throughput one cell supports. Then they set a threshold well below that limit, because a cell running at its tested maximum has no room to absorb traffic from a drained neighbour. The whitepaper makes this point directly: just because a cell supports ten thousand transactions per second does not mean you should run it at that level.

Do the arithmetic once so it sticks. If you have ten equal cells and one fails, ten percent of customers are affected. With twenty cells, five percent. But if your largest customer alone generates eight percent of total traffic, a twenty-cell design cannot hold it in a normal-sized cell, so either cells must be bigger, or that customer gets a dedicated, larger cell through the override table.

Also calculate the cost per cell. Each cell carries a fixed overhead: its own load balancer, its own database primary and replicas, its own monitoring. Fifty tiny cells can cost noticeably more than ten big ones for the same traffic.

### Cell migration: moving a tenant without downtime

Migration is how you rebalance hot cells, move a growing tenant to a dedicated cell, and drain a cell you want to retire. It is also the riskiest operation in the whole design, because it is the one moment where a tenant's data exists in two places.

The whitepaper gives a four-phase recipe for moving state safely. First, clone the data from the current cell into the new cell as a non-authoritative copy, and keep it in sync, for example with change data capture. Second, flip the new copy to be authoritative. Third, redirect traffic from the old location to the new one. Fourth, forget the data in the old location.

The dangerous window is between the flip and the redirect. If the router still sends a write to the old cell after the new cell has become authoritative, you have split-brain: two cells both accepting writes for the same tenant. Teams handle this in one of a few ways. They briefly pause writes for that tenant during the flip, accepting a few seconds of errors or queueing. Or the old cell, once it is no longer authoritative, replies with a redirect to the new cell instead of serving the request. Or the router checks a version number on the mapping and refuses stale routes. The whitepaper mentions cross-cell redirects and running the mapping algorithm more than once during transitions as accepted techniques.

How it fails: migrations that stall halfway, leaving a tenant's data partly copied; mapping updates that reach some routers but not others; and background jobs or scheduled tasks that cached the old cell's address and keep writing there. A good migration system is idempotent, resumable and observable per tenant, and it gets exercised constantly, so it is boring by the time you need it in an emergency.

### Shuffle sharding: isolation inside a cell

Cells divide customers into groups. Shuffle sharding goes further and makes sure that, even inside a group, no two customers depend on exactly the same resources.

Colm MacCárthaigh's Builders' Library article explains it with eight workers. With ordinary sharding, you might split eight workers into four shards of two, and put each customer on one shard. A poison customer that crashes its two workers takes down everyone on that shard, a quarter of all customers. With shuffle sharding, each customer gets a random pair out of all eight workers. There are twenty-eight possible pairs. A poison customer kills its pair, but another customer shares at most one of those workers, so they keep at least half their capacity, and if clients retry on the other worker, they see no outage at all. The share of customers who lose everything drops to about one in twenty-eight, roughly three and a half percent, seven times better than the twenty-five percent from plain sharding.

The numbers get dramatic at scale. Amazon Route 53 has two thousand and forty-eight virtual name servers, and gives each customer domain a shuffle shard of four of them. That yields roughly seven hundred and thirty billion possible combinations, enough that no two customer domains share more than two name servers. An attack on one domain, even one that knocks out its four name servers, leaves every other domain with at least two healthy ones.

This short snippet checks those two numbers with Python's built-in combinations function.

```python
from math import comb
print(comb(8, 2))      # 28 possible shuffle shards of 2 from 8 workers
print(comb(2048, 4))   # about 730 billion for Route 53's setup
```

Three things make shuffle sharding work, and their absence makes it fail. Clients must be fault tolerant, meaning they retry on another worker in their shard. The assignment must be stable, so a customer's shard does not reshuffle on every deploy. And the workers must be stateless or replicated, because, as the whitepaper notes, shuffle sharding is trickier for stateful components. The whitepaper also draws a clear line: use shuffle sharding within a cell, never across cells, because cells by definition must not share resources.

### Static stability and zonal isolation in practice

Static stability means the system keeps working when a dependency is impaired, because it was prepared in advance rather than reacting at the moment of failure. Two practical rules come out of it.

The first rule is to pre-provision. Mike Furr's article describes running a stateless fleet across three zones overprovisioned by fifty percent, so that each zone runs at only about sixty-six percent of its load-tested level. If one zone disappears, the other two absorb its traffic without launching a single new server. Launching new servers requires the control plane, and the control plane is the thing most likely to be struggling during a large event. For cells, the same rule means every cell keeps headroom, and the total fleet has enough spare capacity that draining a cell or a zone does not push survivors over the edge.

The second rule is that the data plane must not depend on the control plane. EC2 hosts hold the routing information they need locally, so running instances keep working even when the EC2 control plane is impaired. For cells, the router holds its map in memory, and each cell holds its own configuration. The control plane can fail; the data plane can serve stale but correct routes. The whitepaper phrases it as a principle: control planes are designed to fail rather than give wrong answers, while data planes try their best to stay available, even on stale information.

Zonal isolation, the practice of services calling only same-zone services, also saves money. Cloud providers charge for traffic that crosses zones, on both the sending and receiving side. DoorDash found that zone-aware routing through its Envoy service mesh cut cross-zone data transfer enough that its cloud provider reportedly asked whether it was having a production incident.

### Observability, limits and how cells fail

Every dashboard and alert must be cell-aware. If you look only at global error rates, a cell with fifty percent errors out of twenty cells shows up as two and a half percent, which may not even page anyone. You need per-cell metrics, per-cell service level objectives, and the ability to trace any request to the cell it landed in. The whitepaper is explicit that the entire observability stack must be cell-aware.

Each cell also needs enforced limits. Load shedding at the cell boundary, with token buckets or gateway throttles, keeps a spike from taking a cell past its tested capacity. The control plane watches per-tenant usage share and triggers rebalancing when one tenant starts to dominate a cell.

Finally, know the failure modes that cells do not fix. A bug in the router or a bad map affects every cell at once. A shared dependency outside the cells, such as an identity provider, a global configuration service or a payments processor, is still a single blast radius. Cross-cell features, such as global search, analytics or a feature that joins two tenants, fight the design and usually need a separate, asynchronous path that reads from all cells without being on their critical path. And a deploy pipeline that moves too fast through its waves, with no bake time, turns cells back into one big fleet.

## In the real world

Amazon Web Services publishes a Well-Architected whitepaper titled "Reducing the Scope of Impact with Cell-Based Architecture". It defines a cell as a complete, independent instance of the workload, calls the router "the thinnest possible layer," lays out the four partitioning approaches and the migration phases described above, and says AWS service teams have used cell-based architecture for more than a decade. It gives the simple arithmetic example that with ten cells, a failure in one leaves ninety percent of requests unaffected. It also points to a talk on Physalia, the cell-based configuration store behind Amazon Elastic Block Store, which the NSDI 2020 paper "Millions of Tiny Databases" describes as being "extremely available for only the keys it knows each client needs."

Slack's story is the clearest zonal-cell example. On June 30th, 2021, a network link connecting one Availability Zone in us-east-1 to the others started failing intermittently, causing user-visible errors even though Slack was spread across several zones. It was a gray failure: systems inside the affected zone saw local backends as healthy and remote ones as down, while other zones saw the affected zone as down. Slack's response, described in its engineering blog, was to treat each zone as a cell. Services were "siloed" so that they only receive traffic from, and send traffic to, servers in their own zone. Then traffic could be drained at the edge. Slack moved its edge load balancers from HAProxy to Envoy, configured by its own control plane called Rotor, and set a design goal of removing as much traffic as possible from a zone within five minutes, with drains and undrains adjustable in one percent steps, and without depending on anything inside the zone being drained. Weight changes propagate in the order of seconds. The migration of the most critical user-facing services took about a year and a half.

Roblox suffered a 73-hour outage in October 2021 that started with one component in one data centre and spread. In a December 2023 post, Roblox described moving to cells, which it calls "blast walls". Each cell contains around fourteen hundred machines, is defined as infrastructure-as-code so it can be rebuilt from scratch, and has services striped across it by a new deployment tool. At the time of the post, close to thirty thousand machines were managed in cells, and at peak more than seventy percent of back-end service traffic was served from cells, with the rest of the migration planned for 2024 and possibly 2025. Roblox's stated long-term goal is ninety-nine point nine nine percent user uptime every month.

Shopify's "pods", described in a 2018 engineering post, are cells by another name. By 2015 Shopify could no longer scale by buying a bigger database, and sharding, while it helped scale, hurt resilience because a failed shard could make an action unavailable everywhere. So from 2016 it reorganised into pods: groups of shops, each with a fully isolated set of datastores. App servers, job workers and load balancers are shared, but with the strict rule that any shared resource talks to only one pod at a time. A component called Sorting Hat, living in the load balancers, matches each request to its pod and adds a header. A tool called Pod Mover can move a pod to its recovery data centre in about a minute without dropping requests or jobs. Notice that Shopify's cells isolate the data tier while sharing stateless compute, a practical, cheaper variant.

DoorDash runs each service as one Kubernetes deployment per cell, with no traffic allowed between cells, and keeps singletons and not-yet-migrated services in a "global" cell connected through internal Envoy routers. Its engineering post focuses on the money side: zone-aware routing in the mesh and moving a high-volume event ingestion service into the same cell as its clients cut cross-zone data transfer and load balancer costs sharply.

## Questions to sit with

Your company has twenty cells. One cell's error rate jumps to forty percent, but your global error-rate alert does not fire. Why, and what would you change?
Answer: Forty percent in one of twenty cells is about two percent globally, below a typical global threshold. Alert on per-cell error rates and per-cell objectives, not only global ones.

You picked user ID as the partition key for a collaboration app, and now half your requests make calls to other cells to fetch a shared document. What went wrong?
Answer: The key does not match the grain of the work. Documents belong to workspaces, so partition by workspace or organisation, so that a document and everyone editing it live in one cell.

Your router calls the control plane's database on every request to find the tenant's cell. During an incident the database slows down. What happens, and how do you fix it?
Answer: Every cell becomes slow or unreachable at once, because the router made the control plane part of the data path. Keep the map in the router's memory, loaded from a durable file and refreshed in the background, so routing is statically stable.

A single enterprise customer now generates twelve percent of your traffic, and your cells are sized for six percent each. What are your options?
Answer: Give that customer a dedicated, larger cell through the override table, migrate them there with the clone, flip, redirect, forget sequence, and enforce per-tenant quotas so no tenant can silently outgrow a shared cell again.

Someone suggests using shuffle sharding across cells, so each tenant uses workers from three different cells. Is that a good idea?
Answer: No. Cells must not share resources, and spreading a tenant over three cells means one cell's failure now touches many more tenants. Use shuffle sharding within a cell.

You drain a whole zone, and the two remaining zones immediately fall over. What did you forget?
Answer: Headroom. Under static stability, each zone must run well below its tested limit, about sixty-six percent with three zones, so survivors can absorb the drained traffic without scaling up.

A bad config push takes down all your cells at once even though you deploy code cell by cell. Where was the hole?
Answer: Config and feature flags were pushed globally instead of through the same wave-by-wave pipeline, or the router itself received the bad config. Everything that changes production, code, config, flags and router maps, must roll out cell by cell.

## Practice

Design exercise, about forty minutes. Design a cell-based architecture for a UPI-style payment service handling twenty thousand payments per second at peak, with around five hundred thousand merchants, where the top merchant is about five percent of traffic. A good answer picks merchant ID as the partition key and explains why, chooses zonal or regional cells and defends the choice, describes the router with an in-memory map and override table, sizes cells with real headroom and says how many cells and why, explains the deployment waves including a canary cell, gives a migration plan for a merchant who outgrows a cell, and names at least two dependencies that remain shared and how you would protect them. Finish line: you can explain, out loud in under three minutes, what happens to a payment when one cell's database primary fails. If you want a timed rep, Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to practise a payment system design under the clock.

Coding lab, about an hour. Implement the bucketed cell router from the deep section in Python, with a control-plane function that adds a new cell by moving a chosen set of buckets to it. Write tests that prove three things: every tenant always routes to the same cell when the map has not changed; adding a cell only moves tenants whose buckets were reassigned, and no others; and an override entry beats the bucket map. Finish line: all three tests pass, and a printed report shows, for ten thousand random tenant IDs, the percentage that moved when you added one cell to eight, which should be close to the fraction of buckets you reassigned.

Shuffle sharding lab, about thirty minutes. Simulate a cell of sixteen workers with one thousand tenants, each given a random shard of three workers. Mark one tenant as poison and kill its three workers. Count how many other tenants lost all their workers, and how many lost some. Then repeat with plain sharding into groups of four. Finish line: your numbers show that shuffle sharding leaves almost no tenant fully dead, while plain sharding kills every tenant in the poison tenant's group.

Debug this incident. You run twelve regional cells. At 9 pm, latency rises in every cell at once, though error rates stay low. Deploys are cell by cell and no deploy went out today. The router's logs show map refreshes failing every thirty seconds with timeouts. Describe what is happening and the fix. Finish line: your explanation names that the router is likely blocking or retrying synchronously on map refresh, or reloading the full map on a hot path, spreading a control-plane problem into the data plane, and your fix makes refresh asynchronous, keeps serving from the last good map, and adds an alert on map staleness.

## Related docs

- [Multi-tenancy and noisy neighbours](./multi_tenancy_noisy_neighbors.md)
- [Control plane and data plane](./control_plane_data_plane.md)
- [Metastable failures and retry storms](./metastable_failures_retry_storms.md)
- [Kubernetes at scale](./kubernetes_at_scale.md)
- [Service mesh and eBPF](./service_mesh_ebpf.md)
- [Consistent hashing](../data/consistent_hashing.md)
- [Database scaling](../database_scaling.md)
- [Multi-region disaster recovery](../resilience/multi_region_dr.md)
- [Capacity estimation](../resilience/capacity_estimation.md)
- [Rate limiting](../requests/rate_limiting.md)
- [Backpressure and load shedding](../requests/backpressure_load_shedding.md)
- [Stateless design](../compute/stateless_design.md)
- [Case study: Slack](../case-studies/slack.md)
- [Case study: Shopify](../case-studies/shopify.md)
- [Outages of 2024 and 2025](../case-studies/outages_2024_2025.md)

## Sources

- https://docs.aws.amazon.com/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/what-is-a-cell-based-architecture.html — AWS whitepaper, definition of cells, router and control plane
- https://docs.aws.amazon.com/pdfs/wellarchitected/latest/reducing-scope-of-impact-with-cell-based-architecture/reducing-scope-of-impact-with-cell-based-architecture.pdf — full AWS whitepaper: sizing, router designs, partitioning, migration, deployment, zonal versus regional cells
- https://builder.aws.com/content/3F06NpJ8YeoIGP8VHTw4n81pFn8/workload-isolation-using-shuffle-sharding — Colm MacCárthaigh, Amazon Builders' Library, shuffle sharding and Route 53 numbers
- https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones — Mike Furr, Amazon Builders' Library, static stability, overprovisioning and zonal arithmetic
- https://www.usenix.org/conference/nsdi20/presentation/brooker — "Millions of Tiny Databases", Physalia paper, NSDI 2020
- https://slack.engineering/slacks-migration-to-a-cellular-architecture/ — Slack engineering, zonal cells, siloing and drains
- https://about.roblox.com/newsroom/2023/12/making-robloxs-infrastructure-efficient-resilient — Roblox, move to cells after the October 2021 outage
- https://shopify.engineering/a-pods-architecture-to-allow-shopify-to-scale — Shopify engineering, pods architecture, Sorting Hat and Pod Mover
- https://careersatdoordash.com/blog/staying-in-the-zone-how-doordash-used-a-service-mesh-to-manage-data-transfer-reducing-hops-and-cloud-spend/ — DoorDash engineering, cells and zone-aware routing
