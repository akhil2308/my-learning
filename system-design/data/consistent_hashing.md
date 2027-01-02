# Consistent Hashing

## In one breath

When data is spread over several machines, you need a rule that says which machine holds which item. The obvious rule reshuffles nearly everything when you add or remove a machine. Consistent hashing is a smarter rule that moves only a small share. Everything else stays where it was.

## The problem it solves

You have four Redis cache servers in front of Postgres. Your code picks a server by hashing the key, which means turning it into a big scrambled number, and then taking the remainder after dividing by four. It spreads keys evenly and works for months.

Traffic grows, so you add a fifth server during the evening peak. Now the code takes the remainder after dividing by five. About eighty percent of keys suddenly point to a different server. Four lookups in five miss the cache, and every miss goes to Postgres. The database that was relaxed a minute ago is now swamped. You added capacity and caused an outage.

The same rule in a database is even worse, because the data does not just get fetched again. Most of it has to be copied across the network.

Consistent hashing cuts the movement from nearly everything to roughly one key in N, where N is the number of machines. You meet it in distributed caches, in databases such as Cassandra, in load balancers that try to send the same user to the same server, and in chat systems that must find which machine holds a particular room.

## Building the picture

Begin with the simple rule and see exactly why it breaks. With four servers, a key whose hash is ten goes to server two, because ten divided by four leaves two. With five servers, ten leaves zero, so it moves. The trouble is that the number of servers is part of the calculation for every single key.

So remove the count from the calculation. Imagine all possible hash values laid along a line, from zero to some very large number. Then bend the line into a circle, so the largest value sits next to zero. This is called the ring.

Hash each server's name, and place the server at that point on the ring. Now hash a key and place it too. The rule is: walk clockwise from the key until you meet a server. That server owns the key.

Say three servers, named A, B and C, sit around the ring in that order. A key that lands just after A belongs to B. A key just after B belongs to C. A key just after C walks past zero and arrives at A.

Add a fourth server, D, between A and B. Only the keys between A and D change owner, moving from B to D. Every other key walks clockwise and meets the same server as before. Remove a server instead, and only its keys move, on to the next server round the ring.

That solves the reshuffle. It creates two new problems.

The first is unfairness. Three random points on a circle rarely cut it into equal thirds. One server may own half the ring and another a tenth.

The second is what happens on failure. When a server dies, all of its keys land on one neighbour. That neighbour now carries double, may fall over, and passes an even bigger load to the next.

Both have the same fix. Give each real server many points on the ring, perhaps a hundred or more, by hashing its name with a number after it. These are called virtual nodes. With hundreds of small arcs each, the shares even out. And a dead server's arcs are followed by many different neighbours, so its load is shared among all of them.

## The mental model

Picture a large round dining table with waiters standing around the edge.

The rim of the table is the ring. Each waiter's standing spot is a server. Each plate is a key, served by the first waiter clockwise from it. A new waiter who squeezes in takes only the plates just behind their spot. A waiter who leaves hands plates to the next one along. Virtual nodes are like each waiter standing in many spots at once, so the plates are shared fairly, and a departing waiter's plates go to many colleagues.

The picture breaks in one way that matters. Plates are all about as much work. Keys are not. One famous key can receive more requests than a thousand ordinary ones together, and no seating plan fixes that.

The takeaway line is this. Make the owner depend on position, not on how many owners there are.

## The types, going deeper

### The ring with virtual nodes

This is the classic form. You keep a sorted list of all the virtual node positions. To find an owner, you hash the key and search that list for the next position, which is a binary search.

```python
import bisect, hashlib

class HashRing:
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

The constructor creates one hundred and fifty points for each server and sorts them. The lookup finds the first point after the key's hash, and wraps to the start when it runs off the end. The hash here is used for spreading, not for security.

**When to pick it.** Client side sharding of caches, and any place where servers come and go by name.

**What it costs.** Memory for the list, which grows with servers times virtual nodes, and a little care so every client builds the identical ring.

**How it fails.** Two clients with different server lists send the same key to different places. Caches then miss, and stores can end up with two copies that disagree. Membership must be agreed somewhere.

A bigger machine can simply be given more virtual nodes, so it takes a bigger share.

### Replication around the ring

To keep several copies, store each key on its owner and then carry on clockwise until you have found the required number of different physical machines. Skip points that belong to a machine you already have. That ordered list is called the preference list.

**When to pick it.** Data stores, where losing a machine must not lose data.

**What it costs.** More storage, and repair work after failures.

**How it fails.** If copies are not forced onto separate racks or zones, one power cut can take all of them.

### Rendezvous hashing

There is no ring. For each key, you calculate a score for every server by hashing the key together with the server's name. The highest score wins. Remove a server, and only the keys it had won move to their second choice.

**When to pick it.** A small number of targets, perhaps up to a few dozen.

**What it costs.** Every lookup checks every server.

**How it fails.** It gets slow when there are many servers.

### Fixed slots

This is not strictly consistent hashing, but it solves the same problem, and it is what Redis Cluster does. The key space is divided into sixteen thousand three hundred and eighty four slots. A key's slot comes from a checksum of the key, and never changes. What changes is which server holds which slot. Rebalancing means moving slots.

A client that asks the wrong server gets a reply saying the slot has moved, with the right address. You can also force related keys into one slot by putting a shared part of the name in curly braces, which is called a hash tag. That lets one command touch several of them.

**When to pick it.** When you want to control and observe each move.

**What it costs.** A table mapping slots to servers that everyone must keep up to date.

**How it fails.** Putting one huge tenant behind a single hash tag sends all of its keys to one server.

### Jump consistent hash

A very short function, published by two engineers at Google, that needs no stored table and spreads keys very evenly. The catch is that servers are numbered from zero upwards, and you can only add or remove at the end of the numbering.

**When to pick it.** Numbered storage shards, where something else handles replacing a failed machine.

**What it costs.** No freedom to remove an arbitrary server.

**How it fails.** Using it for a cache fleet where any node may disappear, which its authors say it is poorly suited to.

### Bounded loads

This is the advanced variant. Each server gets a ceiling, a little above the average load. A key that would land on a full server walks on to the next one with room.

**When to pick it.** Load balancing live requests, where you want cache friendliness without any server being crushed.

**What it costs.** The balancer must track current load, and a few keys move when load shifts.

**How it fails.** Setting the ceiling very close to the average causes constant movement, which destroys cache hits.

### Ranges instead of hashes

The other family splits keys by range, such as names from A to F, with a directory recording who holds which range. It allows scanning neighbouring keys in order, and splitting a busy range on purpose.

**When to pick it.** When queries ask for ranges, such as all orders between two dates. Hashing scatters neighbours, so such a query would have to ask every server.

**What it costs.** A directory service that must stay available.

**How it fails.** Keys that only increase, such as timestamps, all pile onto the last range.

Two places you may meet these by name. Load balancers such as Envoy offer a ring hash policy and one called Maglev, so that the same key keeps reaching the same warm server. Databases and sharding layers such as HBase, TiKV and Vitess use explicit ranges or mappings, which lets an operator split a hot shard on purpose.

### The hot key

Pause here. Your ring is perfectly even, and one server is still melting. Why? Consistent hashing balances the number of keys, not the traffic per key. For a very popular item, you can keep copies under several slightly different names and read from a random one, or hold it in a small cache in the application itself. Both make updating it harder.

## In the real world

Amazon's Dynamo paper uses a ring with virtual nodes and preference lists, and lists the reasons: a failed node's load spreads across the rest, and a bigger machine can take more positions.

Redis Cluster uses its fixed sixteen thousand three hundred and eighty four slots.

Google researchers described consistent hashing with bounded loads. Their article reports that it was used in Google Cloud's publish and subscribe service, and that Vimeo used an implementation in the HAProxy load balancer, cutting the bandwidth used by its caches by a factor of almost eight.

Discord uses consistent hashing to decide which machine holds which chat community. Their engineering blog adds a useful lesson. The slow part was not the idea but where the ring lived. When many users reconnected at once, the single process that answered ring lookups could not keep up. They moved the ring into a form every process could read directly.

## Questions to sit with

One. You go from four cache servers to five using the ring. Roughly what share of keys move, and what does the database see?

Answer: About one fifth move, all to the new server. Those miss once and fall through to the database, so database load rises by roughly a fifth of the cache traffic until they are filled. That is survivable, but still worth doing outside peak hours.

Two. A cache node dies and, a minute later, its neighbour dies too, then the next. What is going wrong?

Answer: The ring probably has too few points per server, so each failure dumps its whole load on one neighbour. Add virtual nodes, keep spare capacity on each server, and shed load before the database takes the whole miss storm.

Three. A teammate suggests consistent hashing to spread orders, and the main report reads all orders for one day.

Answer: Hashing on the order number scatters one day across all servers, so the report must query every one. Partition by something the query uses, such as date ranges or the customer, and watch for the newest range becoming hot.

Four. Two application servers disagree about which cache holds a user's session. How could this happen?

Answer: Their server lists differ, perhaps because one has not yet heard about a new or removed node, or they use different hash functions or virtual node counts. Make one source of truth for membership and use the same library everywhere.

Five. One celebrity's profile receives a third of all reads. Would more virtual nodes help?

Answer: No. That is one key, so it lives in one place however the ring is cut. Copy it under several names, or cache it in each application process for a few seconds, and decide how stale it is allowed to be.

Six. In Redis Cluster, a command that reads two keys for the same user fails with a cross slot error. Why, and what is the fix?

Answer: The two keys hash to different slots. Put the user identifier in curly braces in both names, so only that part is hashed and they share a slot. Do not use one tag for too many keys.

## Practice

**Task one, thirty minutes, measure the reshuffle.** Write code that assigns one hundred thousand keys to four servers, then to five, using the remainder rule and then the ring above. Predict both percentages first. **Pass:** you show roughly eighty percent moved with the remainder rule and roughly twenty with the ring. **Fail:** you never wrote a prediction.

**Task two, twenty minutes, see why virtual nodes matter.** Run the ring with one, ten, and one hundred and fifty virtual nodes. Print each server's share, then remove one and print who inherited its keys. **Pass:** the spread visibly tightens, and with many virtual nodes the orphaned keys go to several servers. **Fail:** you only print totals.

**Task three, design rep, out loud, five minutes.** Design the routing for a fleet of agent session servers where each conversation should stick to one server. **Pass:** you say what happens to live conversations when a server joins or dies, where session state is kept, and how you would handle one very busy tenant. **Fail:** you say "consistent hashing" and stop.

## Related docs

- [Database scaling](../database_scaling.md)
- [Caching](../caching.md)
- [Event driven systems and Kafka](event_driven_kafka.md)

## Sources

- [Dynamo paper, Amazon](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)
- [Redis Cluster specification](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)
- [Consistent hashing with bounded loads, Google Research](https://research.google/blog/consistent-hashing-with-bounded-loads/?m=1)
- [Jump consistent hash, Lamping and Veach](https://www.arxiv.org/abs/1406.2294?context=cs)
- [How Discord scaled Elixir](https://discord.com/blog/how-discord-scaled-elixir-to-5-000-000-concurrent-users)
