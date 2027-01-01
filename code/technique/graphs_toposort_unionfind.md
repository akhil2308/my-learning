# Graphs 2: Topological Sort and Union-Find

*"Dependency order" and "same group?" are solved problems; recognize them and type.*

**DSA track · Session 37 · [INTERVIEW-CRITICAL]**

## In plain words

This doc covers two small tools that answer two very common questions. The first question is "in what order can I do these things, if some must happen before others?" Getting dressed is the classic example: socks before shoes, shirt before jacket. Topological sort gives you a valid order, and it tells you when no order exists because the rules go round in a circle. The second question is "are these two things in the same group, and if not, can I join their groups?" Union-Find keeps track of groups that keep merging, and answers "same group?" almost instantly. Both are short to code. The real skill is noticing that a problem is secretly one of them.

## Why it matters: the problem

You've met topological sort if you've ever run database migrations. Say your service has twelve Alembic migrations, and some depend on others: the one that adds a foreign key needs the table it points to. Run them in the wrong order and the deploy fails halfway, leaving the schema in a broken state. You need an order where every dependency comes first, and if two migrations each claim to depend on the other, you need to know that before you touch the database. Build systems, package managers, Terraform plans, and DAG schedulers like Airflow or a Temporal workflow all solve exactly this. In interviews the trigger words are "prerequisites", "build order", "dependency", and "must come before".

Union-Find, also called a disjoint set union or DSU, shows up when connections *arrive over time*. Imagine an identity service merging user accounts. Every time two accounts are found to share an email or a phone number, they belong to the same person. Requests keep arriving: "are account A and account B the same human?" Re-running a full graph traversal for every question would be far too slow. Union-Find answers "are these connected?" and "merge these groups" in effectively constant time each. Its interview triggers are connected components that grow, accounts to merge, a redundant connection, or islands appearing over time.

The decision rule between the tools is short. Choose DFS or BFS when the graph is static and you just traverse it. Choose DSU when edges *arrive* and you answer connectivity questions between arrivals. Choose topological sort when the edges mean *order*, not just connection.

## How it works

### Topological sort with Kahn's algorithm

A topological sort is a straight-line ordering of a directed acyclic graph, or DAG, meaning a graph with one-way edges and no cycles, where every edge points forward in the order. The standard template is Kahn's algorithm, which is a BFS driven by in-degrees. A node's **in-degree** is the number of edges coming into it, which here means its number of unmet prerequisites.

This function builds the graph, then repeatedly takes nodes that have nothing left blocking them:

```python
from collections import deque, defaultdict

def topo_order(n, edges):                  # edges: (a, b) = a before b
    adj, indeg = defaultdict(list), [0] * n
    for a, b in edges:
        adj[a].append(b)
        indeg[b] += 1
    q = deque(i for i in range(n) if indeg[i] == 0)
    order = []
    while q:
        node = q.popleft()
        order.append(node)
        for nxt in adj[node]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:            # last prerequisite done
                q.append(nxt)
    return order if len(order) == n else []   # short = cycle
```

First it builds an adjacency list and counts each node's in-degree. The queue starts with every node whose in-degree is zero: the things you can start right now. Each time you pop a node, it's "done", so you append it to the order and decrement each dependent's in-degree. A dependent that hits zero has just had its last blocker cleared, so it joins the queue. At the end, if the order holds all n nodes, it's a valid schedule. If it's short, there was a cycle.

Let's walk through four migrations. Migration zero creates the users table. Migration one creates orders, which needs users. Migration two adds an index on users. Migration three adds a foreign key from orders to users, so it needs both zero and one. The edges are zero before one, zero before two, zero before three, and one before three. The in-degrees are zero for migration zero, one each for migrations one and two, and two for migration three.

The queue starts with just migration zero. Pop it, and the order is zero. Decrement its dependents: one drops to zero, two drops to zero, and three drops to one. One and two join the queue. Pop one: the order is zero, one, and three drops to zero and joins the queue. Pop two: the order is zero, one, two. Pop three: the order is zero, one, two, three. Four nodes out of four, so it's a valid order.

*Pause here: what happens if migration one also claimed to need migration three?*

Then one and three each wait on the other. Neither ever reaches in-degree zero, so neither ever enters the queue. The order comes out as zero, two, and stops there: two out of four. **The cycle test is free.** Nodes inside a cycle never reach in-degree zero, so they never get enqueued, and the order comes up short. Course Schedule I is *just this check*, returning true or false. The three-colour DFS from [session 36](graphs_bfs_dfs.md) also works, but Kahn's is less error-prone live.

### Union-Find

Union-Find keeps a forest: each group is a tree, and the **root** of the tree is the group's identity. Every node stores a pointer to its parent, and a root points to itself. `find` walks up to the root. `union` finds both roots and, if they differ, hangs one tree under the other.

This class stores parents and group sizes, with the two optimizations built in:

```python
class DSU:
    def __init__(self, n):
        self.parent = list(range(n))
        self.size = [1] * n
    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]  # path halving
            x = self.parent[x]
        return x
    def union(self, a, b):                 # returns False if already joined
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self.size[ra] < self.size[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.size[ra] += self.size[rb]
        return True
```

At the start every node is its own parent, a group of size one. In `find`, the line inside the loop re-points each node to its grandparent as it walks up. That's **path halving**, one form of path compression: it flattens the tree as a side effect of asking the question. In `union`, if both roots are the same, the two are already joined, so it returns false. Otherwise it swaps so that `ra` is the larger group, hangs the smaller root under it, and adds the sizes. That's **union by size**.

A tiny walk-through with five accounts, numbered zero to four. Union zero with one: they're different roots, so one goes under zero, and the group size is two. Union two with three: three goes under two. Union one with three: find one gives root zero, find three gives root two, and both groups have size two, so two goes under zero. Now find three walks from three to two to zero, and the root is zero: same group as one. Union zero with three now returns false, because they're already joined. Account four is still on its own.

## The mental model

For topological sort, think of a restaurant kitchen in the morning. Every dish has prep steps that must be done first: you can't make the sauce until the onions are chopped, and you can't plate until the sauce is done. On the pass there's a "ready" rail of tickets for steps whose prerequisites are all finished. A cook takes a ticket, does the step, then crosses that step off the other tickets that were waiting on it. Any ticket with nothing left crossed-out goes onto the ready rail.

The mapping: the ready rail is the queue. The number of unfinished prerequisites written on a ticket is its in-degree. Crossing off is decrementing. Moving a ticket onto the rail when its count hits zero is `if indeg[nxt] == 0: q.append(nxt)`. And if two tickets each say "wait for the other", neither ever reaches the rail, so at closing time some tickets were never cooked. That's the cycle report.

For Union-Find, think of company ownership. Every company has a parent company, and the ultimate owner at the top, the one that owns itself, is the group's identity. To check whether two shops belong to the same conglomerate, you follow each one's chain of owners to the top and compare. A merger means the smaller conglomerate's top company becomes owned by the larger one's top company, and that's union by size, which keeps chains short. Path halving is like each company, while you're tracing the chain, updating its records to point straight at its grandparent, so the next lookup is quicker.

Where the analogies break: a real kitchen can cook several tickets at once, and Kahn's algorithm does capture that, because each "generation" of the queue is a batch that could run in parallel. But company mergers can be undone by selling a subsidiary. A DSU can't un-union. Once groups merge, they stay merged.

The diagram below shows both tools. On the left, Kahn's algorithm: nodes with in-degree zero go into the queue; you pop one, append it to the order, and decrement its neighbours' in-degrees; a neighbour that hits zero is enqueued; finally, a check asks whether the processed count equals V, the number of nodes. If yes, it's a valid order. If no, there's a cycle, because some nodes never reached in-degree zero. On the right, Union-Find as a forest of groups: nodes one and seven point to root three, which is the group's id, and node five is its own root. A dotted arrow shows union of seven and five attaching the smaller root under the larger, and a note says find walks to the root and compresses the path on the way.

```mermaid
flowchart LR
    subgraph topo ["Kahn's: peel nodes with no remaining prerequisites"]
        A["in-degree 0 nodes → queue"] --> B["pop, append to order,\ndecrement neighbors' in-degree"]
        B --> C["neighbor hits 0 → enqueue"]
        C --> D{"processed == V?"}
        D -- yes --> E["valid order"]
        D -- no --> F["cycle — some nodes never\nreached in-degree 0"]
    end
    subgraph dsu ["Union-Find: forest of groups"]
        N1["1"] --> R1["root 3 = group id"]
        N2["7"] --> R1
        N5["5"] --> R2["root 5"]
        U["union(7,5): attach smaller\nroot under larger"] -.-> R1
        FP["find(x): walk to root,\ncompress path on the way"]
    end
```

## The patterns, from simple to deep

### Plain topological order: Course Schedule I and II

The signal is a list of pairs like "to take course b, you must first take course a", and either "can you finish them all?" or "give me an order". The idea is Kahn's exactly as written above. Course Schedule I asks whether all n courses got ordered. Course Schedule II asks for the order itself. It's the same code with a different return value, which is why the practice rep gives you only ten minutes for the second one.

### Order within the order: lexical order, uniqueness, and semesters

These are the one-line pivots interviewers use to test whether you memorized the template or understood it.

If they ask for **the lexically smallest valid schedule**, swap the deque for a min-heap, so that among all the ready nodes you always take the smallest. These lines replace the queue setup and the pop:

```python
import heapq

heap = [i for i in range(n) if indeg[i] == 0]
heapq.heapify(heap)
while heap:
    node = heapq.heappop(heap)
    # ... same body, with heapq.heappush(heap, nxt) instead of q.append
```

The heap always hands back the smallest ready node, and everything else is unchanged.

If they ask **"can the order be uniquely determined?"**, check that the queue never holds two or more nodes at once. Two nodes ready at the same moment can go in either order, so there are at least two valid schedules.

If they ask for **the minimum number of semesters**, or which courses can run in parallel, use the BFS level loop from session 36: process the queue one generation at a time and count the generations. Each generation is a semester.

### Union-Find basics and why the optimizations matter

The signal is grouping or connectivity with edges arriving one by one. Here's why both optimizations matter. Without them, a bad sequence of unions can build a tree shaped like a linked list, and then `find` costs order of n, the length of the chain. That's the classic "why is my DSU getting a time limit error". With either optimization on its own, the cost drops to about order of log n. With **both path compression and union by size or rank**, the amortized cost per operation is order of alpha of n. Alpha is the **inverse Ackermann function**, which grows so slowly that it's below five for any input you could ever store. "Amortized" means averaged over a long sequence of operations: one call might be slower, but the total stays tiny. Say "inverse Ackermann" once, smile, and move on.

### When union returns false: redundant edges and counting components

The signal is "find the edge that creates a cycle", "the redundant connection", or "how many groups are there after all these links". `union` returning false is a feature, not an error. It means "this edge connects nodes that are already connected". In Redundant Connection, that's the answer edge. In cycle detection as you build a graph, that's the edge that closes the cycle. In a social graph, it's "these two were already friends".

Counting is just as cheap. Every union that returns true merges two groups into one, so the number of components is n minus the number of successful unions. That solves Number of Provinces, and islands appearing over time.

Dry run on Redundant Connection with edges one to two, one to three, and two to three. Union one and two: true. Union one and three: true. Union two and three: find two and find three both give root one, so it returns false. The answer is the edge from two to three.

### Modeling: you declare what a node is

This is the actual skill. The graph is rarely handed to you; you *declare* what a node is. It's the same muscle as implicit-graph BFS.

In **Accounts Merge**, the nodes are email addresses. For each account, you union all of its emails to its first email, used as an anchor. When you're done, each root is one real person, so you group emails by root, sort them, and attach the account name. That's identity resolution, exactly like the account-merging service from earlier.

In **Most Stones Removed with Same Row or Column**, you union by shared row or column, treating rows and columns as virtual nodes. Every stone links its row node to its column node, and the answer is the number of stones minus the number of resulting groups.

*Pause here: in Accounts Merge, why union every email to the account's first email, rather than to each other in pairs?*

Because it's enough. Linking each email to one anchor connects them all with the fewest unions, and if another account shares any one of those emails, union links the two whole groups together through it.

### When each tool loses

A DSU can't *un*-union. There are offline tricks that process events in reverse, but they're out of interview scope. It also only answers connectivity. It can't give you paths or distances; that's BFS's job. Topological sort needs a DAG by definition, so feeding it an undirected graph is a category error that interviewers watch for.

Imagine it's 2 a.m. and the deploy pipeline is stuck: the migration runner printed nothing and exited without an error. The cause is a topological sort that returned an empty list, because two new migrations each declared the other as a dependency. The code checked `if order:` and silently treated empty as "nothing to run". The lesson: when Kahn's comes up short, report *which* nodes never reached zero. Those are exactly the members of the cycle, and printing them turns a silent failure into a one-line fix.

## Opinions worth having

**Memorize both templates cold. This is explicitly a typing-speed topic.** Each one is about fifteen lines. The interview minutes should go to modeling: what's a node, what's an edge, and does the direction of an edge mean order? They shouldn't go to re-deriving path compression under pressure.

**Prefer Kahn's over DFS-based topological sort in interviews.** It's iterative, so there's no recursion-limit landmine. The cycle check falls out of one length comparison. And its level structure answers the follow-ups, like "which courses can be taken in parallel?", where each queue generation is a semester.

**Reach for DSU only when connectivity is dynamic.** For a static graph with one query, BFS or DFS is simpler and just as fast. The DSU tell is edges arriving in a stream with questions in between.

Real-world echoes are worth dropping in interviews. Topological sort is build systems, migration ordering and DAG schedulers, which is literally how your [job-scheduler DAG workflows](../../system-design/designs/canonical_4_scheduler_storage.md) think. DSU is network partition detection, deduplication and entity resolution, since Accounts Merge *is* identity resolution, and Kruskal's algorithm for minimum spanning trees.

## Interview questions

**"Course Schedule I and II."**

I model each prerequisite as an edge and run Kahn's. For part one, the answer is whether all n courses got ordered. For part two, it's the order itself. If they follow up with "what's the minimum number of semesters?", I count the queue generations, using the level structure.

**"Redundant Connection."**

I process the edges through a DSU, and the first `union` that returns false is the answer. Why: that edge's endpoints were already connected, so adding it closes a cycle.

**"Accounts Merge."**

I union the emails within each account, linking each email to the account's first email as an anchor. Then I group the emails by root and sort each group. The senior part is declaring, without being prompted, that emails are the nodes.

**"Number of connected components, or provinces. Which tool would you use?"**

With a static adjacency matrix, either works, and I'd say DFS is enough. But if edges streamed in over time, I'd switch to DSU. Showing the *decision*, not just a solution, is the point.

**"Why is Union-Find nearly constant time?"**

Path compression flattens the trees on every find, and union by size bounds their depth. Combined, the amortized cost is the inverse Ackermann function of n, which is below five for any conceivable n. That's a two-sentence answer; don't derive it.

## Practice rep

Timed, no notes: **207 Course Schedule in 15 minutes, then 210 Course Schedule II in 10 minutes, reusing your code, then 684 Redundant Connection in 15 minutes, then 721 Accounts Merge in 20 minutes.** That's 60 minutes, pass or fail.

**Pass:** all four accepted within their boxes; 210 completed inside 10 minutes *because* the code from 207 was reused, and that reuse is the skill being tested; the DSU written with both optimizations from memory; and a one-line comment in 721 declaring the node model before the code.

**Fail:** a DSU written without path compression or without union by size, or 721 coding started before the comment declaring nodes and edges existed.

## Self-check

Five questions, with answers at the bottom.

1. Why does Kahn's algorithm detect cycles without any explicit cycle-checking code?
2. "Return any valid build order" versus "is the build order unique?": what changes in the algorithm?
3. What specific workload makes DSU beat repeated BFS by a huge margin, and what's the complexity comparison?
4. In Accounts Merge, what are the nodes, what are the edges, and what does a DSU root represent?
5. Your DSU solution hits the time limit on an adversarial test full of long chains. Name the missing line or lines, and the resulting complexity with and without them.

---

<details><summary>Answers</summary>

1. Nodes in a cycle each wait on another member of the cycle, so none of them ever reaches in-degree zero and none is ever enqueued. The output order comes up short, with fewer than n nodes. Absence from the schedule *is* the cycle report.
2. For any order, standard Kahn's. For uniqueness, check that the queue never contains more than one node at any pop: two nodes ready at the same time means two interchangeable orders. For the lexically smallest variant, use a min-heap instead of a deque.
3. Edges arriving incrementally with connectivity queries in between, like "after adding this cable, are A and B connected?" With DSU, each operation costs about alpha of n, so the total is roughly E times alpha of n. Re-running BFS for each query costs V plus E each time, so Q queries cost Q times V plus E. For a hundred thousand queries, that's roughly the difference between instant and minutes.
4. The nodes are email addresses. The edges mean "appear in the same account", built by unioning each account's emails to its first email. A root is one real person's identity. The final answer is the emails grouped by root, sorted, with the account name attached.
5. Path compression in `find`, and union by size in `union`. Without them, unions can build a tree shaped like a linked list, so find degrades to order of n and the total is roughly order of n squared. With both, it's amortized alpha of n per operation, which is effectively linear overall.

</details>
