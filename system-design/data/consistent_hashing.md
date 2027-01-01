# Consistent Hashing

How do many nodes share millions of keys, so that adding or removing a node moves as few keys as possible?

## In plain words

When you spread data across several servers, you need a rule that says which server owns which key. The obvious rule, a hash of the key modulo the number of servers, works fine until the number of servers changes. Then almost every key suddenly belongs to a different server. Consistent hashing is a smarter rule: when a server joins or leaves, only a small, fair share of keys move, and everything else stays put. It's the backbone of how Cassandra and DynamoDB split data, how Redis-style caches are sharded, and how CDNs route requests.

## Why it matters: the problem

Imagine a fleet of four Redis cache nodes in front of your Postgres. Your client picks a node with `hash(key) % 4`. Traffic grows, so you add a fifth node.

```
hash(key) % 4  →  add a 5th node  →  hash(key) % 5
```

This shows the rule changing from modulo 4 to modulo 5 when the fifth node arrives. And roughly 80 percent of keys now map to a different node. Imagine it's peak hour when you do this. Four out of five cache lookups suddenly miss, every one of those misses falls through to Postgres, and the database that was cruising at 20 percent CPU is now pinned and timing out. For a cache fleet, that's a near-total miss storm. For a data store, it's a massive rebalancing, with most of your data copied over the network.

Consistent hashing cuts the movement from nearly all keys to roughly one key in N, where N is the number of nodes.

## How it works

The trick is to stop thinking of the hash range as a line and bend it into a circle.

Step one: take the whole hash space, from 0 up to 2 to the power 32 minus 1, and imagine it bent into a **ring**.

Step two: hash each **node** onto the ring, using something like `hash(node_id)`. Each node now sits at a point on the circle.

Step three: hash each **key** onto the ring too. A key belongs to the **first node you meet going clockwise** from it.

Here is a small ring with three nodes and three keys.

```
        node A
      /        \
  key3          key1
     |            |     key1 → B (next clockwise)
  node C        node B  key2 → C
      \        /        key3 → A
        key2
```

Read it clockwise from the top. From node A you go down the right side, past key1, to node B, so key1 belongs to B. Continuing round the bottom, you pass key2 and reach node C, so key2 belongs to C. Up the left side you pass key3 and arrive back at node A, so key3 belongs to A.

Now add a node D between A and B. Only the keys in the arc from A up to D move, and they move from B to D. Everything else is untouched. Remove a node instead, and its keys simply slide to the next node clockwise. Either way, roughly K over N keys move, where K is the number of keys, instead of nearly all K.

*Pause here: with only one point per node on the ring, what goes wrong when a node dies?*

Its entire load lands on one neighbour, the next node clockwise, which might then fall over too. That's why plain consistent hashing needs the fix in the next section.

## The mental model

Think of a big round restaurant table with waiters standing at fixed spots around its edge.

The rim of the table is the hash ring. Each waiter's spot is a node's position. Each dish on the table is a key, served by the first waiter clockwise from where it sits. When a new waiter squeezes in, they only take over the dishes between the previous waiter and themselves; nobody else's dishes change hands. When a waiter goes on break, the next waiter clockwise picks up their dishes.

Virtual nodes are like each waiter standing at many spots at once, so everyone gets a fair spread of dishes, and a departing waiter's dishes are shared among many colleagues instead of dumped on one.

Where the analogy breaks: dishes don't vary much in how hard they are to serve. Real keys do. One "celebrity" key can get a million requests a second, and no seating arrangement fixes that. We'll cover that hot-key problem at the end.

## The types, from simple to deep

### Virtual nodes: the fix that makes it practical

With one point per node, the arcs between nodes are wildly uneven, because placement is random, and a removed node dumps its whole load onto one neighbour. The fix is to give each physical node **100 to 1,000 virtual nodes**, or vnodes. You hash `nodeA#0`, `nodeA#1`, and so on, and scatter all those points around the ring.

Three good things follow. Load evens out statistically. A dead node's keys **spread across many successors**, not just one. And you get heterogeneous capacity for free: a bigger machine simply gets more vnodes, and so a proportionally bigger share.

Here's a compact Python implementation of a ring with virtual nodes.

```python
import hashlib, bisect

class ConsistentHashRing:
    def __init__(self, nodes, vnodes=150):
        self.ring = sorted(
            (self._hash(f"{n}#{i}"), n)
            for n in nodes for i in range(vnodes)
        )
        self.keys = [h for h, _ in self.ring]

    def _hash(self, s):
        return int(hashlib.md5(s.encode()).hexdigest(), 16)

    def get_node(self, key):
        idx = bisect.bisect(self.keys, self._hash(key)) % len(self.ring)
        return self.ring[idx][1]
```

In the constructor, every node gets 150 virtual points by hashing names like `nodeA#0` up to `nodeA#149`, and all the points are sorted into one list of hash and node pairs. `self.keys` keeps just the sorted hash values, so we can binary-search them. The `_hash` method turns a string into a big integer using MD5, which is fine here because we need spread, not security. In `get_node`, `bisect.bisect` finds the first ring point with a hash greater than the key's hash, which is exactly "the next node clockwise". The modulo by the ring length wraps around from the end of the list back to the start, closing the circle.

### Replication on the ring

To replicate, store each key on its owner **plus the next R minus 1 distinct physical nodes** clockwise, where R is the replication factor. That ordered list of nodes is called the **preference list**. You skip vnodes that belong to a physical node already on the list, so your replicas land on different machines. This is exactly how Dynamo and Cassandra replicate: one ring gives you both placement and replica sets.

### Alternatives worth knowing

**Rendezvous hashing**, also called highest random weight or HRW hashing, works without a ring. For each key, you score every node with `hash(key, node)` and pick the highest score. It has the same minimal-movement property, with no ring or vnode bookkeeping. It's great when N is small, like picking one of about 20 caches.

**Jump consistent hash**, from Google, is tiny, fast and perfectly balanced. The catch is that nodes are numbered 0 to N minus 1, and you can only add or remove them at the end. It shines when a directory service assigns shard numbers.

**Range-based partitioning with a coordinator**, used by HBase, TiKV and Vitess, maps explicit key ranges to shards. That enables range scans, and it lets you split a hot shard deliberately, rather than at hash-random points. See `../database_scaling.md`.

*Pause here: if you need to scan all orders between two dates, which of these would you pick?*

Range-based partitioning. Hashing scatters neighbouring keys all over the cluster, so a range scan would have to ask every node.

### Where you'll meet it

In distributed caches, it's client-side sharding across memcached or Redis nodes. Redis Cluster itself uses a variant with a fixed 16,384 hash slots, which is the same idea, precomputed. In Dynamo-style stores like Cassandra, DynamoDB and Riak, it's the ring plus vnodes plus preference-list replication. In load balancers and CDNs, Envoy's ring-hash and Maglev load-balancing policies use it for cache-affinity routing, so the same key keeps hitting the same warm backend.

Finally, the **hot-key caveat**. Consistent hashing balances keys, not load. One celebrity key still overwhelms its owner, however even the ring is. The fixes are key salting, where you split the key into `key#1` through `key#k` and spread those copies, or a front cache in front of the owner; see the hot-key section in `../caching.md`.

## Related
- `../database_scaling.md` (sharding strategies), `../caching.md`, `event_driven_kafka.md` (Kafka chose fixed partitions instead — compare!)
