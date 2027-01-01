# Graphs 1: BFS and DFS

*Two templates cover about 80% of graph questions; the only real decision is "shortest path, or exhaustive?"*

**DSA track · Session 36 · [INTERVIEW-CRITICAL]**

## In plain words

A graph is just things and the connections between them: cities and roads, people and friendships, services and the calls between them. Almost every graph question boils down to walking from one thing to the others. There are two ways to walk. Breadth-first search, or BFS, spreads out evenly, like a ripple, visiting everything one step away, then everything two steps away, and so on. Depth-first search, or DFS, picks one path and follows it as deep as it goes before backing up and trying another. BFS is the one that finds the shortest route. DFS is the simple way to explore everything.

## Why it matters: the problem

Imagine your platform has forty microservices, and you keep a map of which service calls which. Two questions come up during an incident. First: "Redis is down. Which services are affected, directly or indirectly?" That's a reachability question: start at Redis, follow every "depends on" edge backwards, and collect everything you can reach. Any traversal works, and DFS is the least code. Second: "What's the fewest number of hops from the API gateway to the billing service?" That's a shortest-path question, and only BFS answers it correctly in an unweighted graph. Use DFS here and you'll get *a* path, often a long, winding one, and report it with confidence.

So the core rule is simple. **BFS is for shortest paths in unweighted graphs, and for anything level by level.** If the question says "minimum steps", "minimum moves", "fewest levels" or "nearest", it's BFS, no debate. **DFS is for reachability, exhaustive exploration, connected components and cycle detection.**

The hard part in interviews is rarely the traversal. Most interview "graphs" arrive disguised: as **grids**, like counting islands or rotting oranges, or as **implicit graphs**, like Word Ladder, where the words are the nodes and two words are connected if they differ by one letter. Recognizing that there's a graph at all is the hard part. The traversal itself should be muscle memory.

## How it works

Here are the two templates. Read them once, then we'll walk through the lines that matter.

```python
from collections import deque

def bfs(start, graph):
    q = deque([start])
    visited = {start}              # mark ON ENQUEUE — not on pop
    dist = 0
    while q:
        for _ in range(len(q)):    # freeze level size → level-by-level
            node = q.popleft()
            if is_target(node):
                return dist        # first hit = shortest, guaranteed
            for nxt in graph[node]:
                if nxt not in visited:
                    visited.add(nxt)   # here. not after popping.
                    q.append(nxt)
        dist += 1
    return -1

def dfs(node, graph, visited):
    visited.add(node)
    for nxt in graph[node]:
        if nxt not in visited:
            dfs(nxt, graph, visited)
```

BFS uses a queue, first in, first out. You put the start node in, and mark it visited straight away. Then, in each round, you take out every node that's currently in the queue, check whether it's the target, and put its unvisited neighbours at the back. The `dist` counter goes up by one after each round. DFS is shorter: mark the node, then recurse into each unvisited neighbour.

Let's follow BFS on a small service map. The gateway calls auth and catalog. Auth calls users. Catalog calls users and pricing. Pricing calls billing. We want the hops from gateway to billing.

Round zero: the queue holds just the gateway. It isn't billing, so we enqueue auth and catalog, marking both visited. The distance becomes one. Round one: the queue holds auth and catalog, and we freeze that count at two. Auth adds users. Catalog would add users too, but users is already marked, so it's skipped; catalog adds pricing. The distance becomes two. Round two: the queue holds users and pricing. Users adds nothing new. Pricing adds billing. The distance becomes three. Round three: we pop billing, it's the target, and we return three. **The first time BFS reaches a node is always by a shortest path**, because it handles every node at distance d before any node at distance d plus one.

Two lines in that walk deserve a closer look.

The first is **marking visited on enqueue, not on pop**. This is the number one bug. Notice how users was skipped the second time because we'd already marked it when auth enqueued it. If you mark nodes only when you pop them, then a node at distance d gets enqueued by *every* neighbour at distance d minus one before it's ever popped. On a dense grid that piles up duplicates fast. If you also forget to skip those duplicates when you pop them, each copy expands its neighbours again, and the queue can blow up exponentially. That's the time-limit error people hit on grid problems. The `visited.add` call sits right next to `append`, always.

The second is **the level loop**, `for _ in range(len(q))`. Taking a snapshot of the queue length at the start of a round separates level d from level d plus one. That's what makes "minimum steps" or "how many minutes until all oranges rot" fall out for free. Without it you still have a BFS, but no level counter.

*Pause here: why is it safe to return the moment BFS pops the target, without checking any other paths?*

Because the queue processes nodes in order of non-decreasing distance. Everything at distance two is handled before anything at distance three. So by the time the target comes out, no shorter path could still be waiting in the queue.

The complexities to say without thinking: order of V plus E time, and order of V space, where V is the number of vertices, meaning nodes, and E is the number of edges. For a grid with m rows and n columns, V is m times n, and each cell has at most four neighbours, so the edges are about four times m times n. That simplifies to order of m times n.

## The mental model

Picture dropping a stone into a still pond, versus exploring a cave with a ball of string.

BFS is the pond. The ripple reaches everything one ring out, then everything two rings out, at the same pace in every direction. The ring number when the ripple first touches a leaf floating on the water is its distance from the stone. The queue is the current ring. The level loop is "finish this ring before starting the next one." Marking visited on enqueue is the fact that water already rippled over a spot doesn't get counted again.

DFS is the cave. You tie your string at the entrance and follow one tunnel all the way to its end. At a dead end, you follow the string back to the last fork and take the next unexplored tunnel. The string is the recursion stack. Chalk marks on the walls are the visited set. It's a natural fit for "explore every tunnel", "count the separate cave systems", and "is there a loop back to where I've been on this trip?" But it's a terrible way to find the shortest route out, because the first exit you find is just the first one down the tunnel you happened to pick.

Where the analogy breaks: a real ripple spreads continuously. BFS moves in discrete hops, and every edge counts as exactly one hop. The moment edges have different lengths, like latencies between services, the ripple picture no longer holds, and you need Dijkstra's algorithm, covered below.

The diagram below shows the same picture. On the left, BFS goes from the source to level one, meaning everything at distance one, then to level two, with a note that the first time you see a node is the shortest path to it. On the right, DFS goes from the source deep, then deeper, then backtracks, with a note that it's natural for components, cycles, topological order, and "all paths". At the bottom, a decision point asks what the question wants. "Minimum steps", "nearest" or "level order" leads to BFS. "Does it exist", "count the regions" or "all configurations" leads to DFS.

```mermaid
flowchart LR
    subgraph bfs ["BFS: ripples from source"]
        S0["level 0: src"] --> S1["level 1: all dist-1"] --> S2["level 2: all dist-2"]
        NOTE1["first time you see a node\n= shortest path to it"]
    end
    subgraph dfs ["DFS: one tunnel to the end, then backtrack"]
        D0["src"] --> D1["deep…"] --> D2["deeper…"] -.backtrack.-> D1
        NOTE2["natural for: components,\ncycles, topo order, 'all paths'"]
    end
    Q{"question asks?"} -- "min steps / nearest /\nlevel order" --> bfs
    Q -- "exists? / count regions /\nall configurations" --> dfs
```

## The patterns, from simple to deep

### Plain BFS for shortest path

The signal is an unweighted graph and the words "shortest", "minimum", "fewest" or "nearest". The idea is exactly the template above: queue, visited on enqueue, level loop, and return the level the target was first seen at. The dry run is the service map from the "How it works" section. There's nothing more to it, which is the point: when the question asks for the minimum, reach for this and stop deliberating.

### Grid as a graph: Number of Islands

The signal is a two-dimensional grid with words like "connected", "region", "island" or "spread". The idea: every cell is a node, and its neighbours are the cells up, down, left and right that are inside the bounds. Number of Islands is simply "count how many times you have to launch a DFS or BFS from an unvisited land cell". Each launch "sinks" one whole island.

Write the neighbour generator first. This one yields the in-bounds cells around a position:

```python
def grid_neighbors(r, c, rows, cols):
    for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
        if 0 <= nr < rows and 0 <= nc < cols:
            yield nr, nc
```

It tries the four directions and only yields cells that are inside the grid. The bounds check lives in one place, so the traversal stays clean.

In grids, the visited set is often the grid itself. Overwriting a visited land cell with a marker, like `grid[r][c] = '#'`, saves you a separate set. Mention the trade-off out loud: it mutates the caller's input. If the input can't be mutated, use a visited set instead, at the cost of order of m times n extra space.

Dry run on a small grid: two land cells in the top-left touching each other, and one lone land cell in the bottom-right. Scanning row by row, the first land cell launches a DFS, which sinks both connected cells. The count is one. The scan skips the sunk cells, reaches the bottom-right land cell, launches again, and the count is two.

### Multi-source BFS: Rotting Oranges, walls and gates

The signal is "several things spread at the same time", or "distance to the nearest X" for every cell. The idea: instead of starting BFS from one node, **seed the queue with all the sources at distance zero**. The ripples spread from all of them together, and the level loop counts the time steps. It's one line different from plain BFS, and interviewers love it.

These two lines are the only change from the plain template:

```python
q = deque(sources)              # every source at distance 0
visited = set(sources)
```

All sources enter the queue together and are marked visited together. From there the code is identical.

Dry run on Rotting Oranges: two rotten oranges at opposite corners, with fresh oranges between them. At minute zero, both rotten ones are in the queue. After the first level, their direct neighbours rot. After the second, the next ring rots. The two fronts meet in the middle. If any fresh orange is still left when the queue empties, it was unreachable, and the answer is minus one.

### Implicit graphs and state space: Word Ladder

The signal is "minimum number of moves, steps or transformations to get from a start to a goal", where nobody hands you an edge list. Word Ladder never gives you edges; you generate neighbours as you go. The same idea covers "minimum steps to reach configuration X": the nodes are *states*, and the edges are *moves*. Lock combinations, jug pouring and sliding puzzles are all this one idea.

This generator produces every word one letter away that's in the dictionary:

```python
def word_neighbors(word, word_set):
    for i in range(len(word)):
        for ch in 'abcdefghijklmnopqrstuvwxyz':
            cand = word[:i] + ch + word[i+1:]
            if cand != word and cand in word_set:
                yield cand
```

For each position, it tries all twenty-six letters and keeps the candidates that are real words. That's twenty-six times L candidates per word, where L is the word length. Plug this into the BFS template in place of `graph[node]` and you're done.

Dry run: from "hit" to "cog" with the words hot, dot, dog, lot, log and cog. From hit, the only neighbour is hot. From hot, dot and lot. From dot, dog; from lot, log. From dog, cog. That's hit, hot, dot, dog, cog: five words, so the answer is five, counting the start word as LeetCode does.

### DFS without recursion: the explicit stack

The signal is any DFS on a large input, especially a big grid. The issue: Python's default recursion limit is about a thousand frames. A thousand by thousand grid shaped like a winding snake can easily go deeper than that and crash. You have two fixes. Either raise the limit with `sys.setrecursionlimit`, which is fine to say in an interview, or convert to an explicit stack, which is mechanical: push instead of recursing.

This version does reachability with a list used as a stack:

```python
def dfs_iterative(start, graph):
    visited = {start}
    stack = [start]
    while stack:
        node = stack.pop()
        for nxt in graph[node]:
            if nxt not in visited:
                visited.add(nxt)
                stack.append(nxt)
    return visited
```

It's the BFS template with the queue swapped for a stack: `pop` takes from the end, so the newest node is explored first, which is what makes it depth-first. For reachability and counting components, this is all you need. Its visiting order isn't identical to recursive DFS, so if you need exact recursive behaviour, like the cycle detection below, keep the recursion or track your position in each neighbour list.

### Cycle detection: three colours for directed graphs

The signal is "is there a cycle", "can all tasks be completed", or "is there a deadlock". Directed and undirected graphs need different checks, and mixing them up is a known tell of a mid-level candidate.

In an **undirected** graph, a visited neighbour that isn't the node you just came from, your parent, means a cycle.

In a **directed** graph, that's not enough, so you use three colours. White means unseen. Gray means "on the current path, still being explored". Black means "finished, all its descendants done". An edge from a gray node to another gray node is a back edge, meaning you've looped back onto your own path: that's a cycle. An edge to a black node is fine. That's a diamond shape, where two routes reach the same finished node.

This code runs DFS from every unvisited node and reports a cycle on any gray hit:

```python
WHITE, GRAY, BLACK = 0, 1, 2

def has_cycle(n, graph):
    color = [WHITE] * n
    def visit(u):
        color[u] = GRAY                  # on the current path
        for v in graph[u]:
            if color[v] == GRAY:
                return True              # back edge: cycle
            if color[v] == WHITE and visit(v):
                return True
        color[u] = BLACK                 # fully explored
        return False
    return any(color[u] == WHITE and visit(u) for u in range(n))
```

A node turns gray when you enter it and black when you leave. Hitting gray means the neighbour is still on the stack above you, so the path loops.

Dry run: a calls b, b calls c, c calls a. Enter a, gray. Enter b, gray. Enter c, gray. c's neighbour is a, which is gray: cycle. Now change it so that c calls nothing, and a also calls c directly. Enter a, then b, then c, which finishes and turns black, then b finishes. Back at a, its edge to c finds black: no cycle. That's the diamond case.

This foreshadows [topological sort](graphs_toposort_unionfind.md), where "there's a cycle" means "there's no valid order".

*Pause here: you run a deadlock detector over a wait-for graph of database transactions. Do you use the parent check or three colours?*

Three colours. "Transaction A waits for B" is a directed edge. Two transactions both waiting on a third is a harmless diamond, and the parent check would wrongly flag it. Only a gray hit, where a chain of waits loops back on itself, is a real deadlock.

### Beyond the templates: when edges have weights, and huge graphs

BFS is Dijkstra's algorithm in the special case where every edge weighs one. Once edges carry different weights, like latencies or costs, a later queue entry can be cheaper than an earlier one, so you order by total cost with a priority queue: that's Dijkstra. If the weights are only zero and one, there's a middle ground called **0-1 BFS**: use a deque, push zero-weight neighbours to the front and one-weight neighbours to the back. Know the name.

Two more variants are worth mentioning, not defaulting to. **Bidirectional BFS** runs one search from the start and one from the goal, and stops when they meet. When each node has many neighbours, like Word Ladder with a big dictionary, this cuts the work dramatically. **Iterative deepening** runs depth-limited DFS with a growing limit, which gives BFS-like shortest answers with DFS-like memory use. It's rare in interviews.

Imagine it's 2 a.m. and the "blast radius" tool your team built for incidents is timing out on the larger cluster. It's a BFS over the service dependency graph, and someone wrote `visited.add` right after `popleft`. On the old graph with forty services nobody noticed. On the new one, with heavily shared dependencies like Redis and Postgres, every shared node gets queued once per caller at every level, and the queue explodes. Moving one line, so the mark happens on enqueue, fixes it.

## Opinions worth having

**Decide BFS versus DFS from the question's noun, then stop thinking about it.** "Shortest", "minimum", "nearest" or "fewest" means BFS. "Exists", "count", "all" or "any" means DFS. For plain reachability either works: pick DFS for less code, and BFS when the depth could explode.

**Write the neighbour generator first.** In grids and implicit graphs, the function that returns a state's neighbours is where the problem actually lives. The traversal around it is boilerplate. Structuring your interview code this way also reads as senior.

**Don't reach for Dijkstra until the edges have weights.** Interviewers plant unweighted problems hoping you'll over-engineer. BFS is Dijkstra when all weights are one. With weights of only zero and one, use deque-based 0-1 BFS, and know the name.

Know where the templates bend. Bidirectional BFS helps with huge branching factors, as an optimization for Word Ladder: mention it, but don't default to it. Iterative deepening helps when memory is the constraint, which is rare in interviews.

## Interview questions

**"Number of Islands. And why is your complexity order of m times n?"**

I launch a DFS from each unvisited land cell and sink the island as I go. Every cell enters the visited state once and is finished once, and each edge between neighbours is examined at most twice, once from each side. So the total is order of m times n. The usual follow-up is "what if the grid can't be mutated?" Then I use a visited set, which costs order of m times n space.

**"Word Ladder."**

I'd say in my first sentence: this is BFS on an implicit graph. The nodes are words, and the edges connect words that differ by one letter. BFS gives the shortest transformation. Generating neighbours costs twenty-six times L per word. For the optimization, I'd precompute wildcard buckets, like "h star t", so that all words matching a pattern share a bucket and neighbours come from one lookup. Naming the implicit graph immediately is the win.

**"Rotting Oranges."**

Multi-source BFS. I seed every rotten orange at time zero, and the level loop counts the minutes. If fresh oranges remain at the end, the answer is minus one. The one-line insight: simultaneous spread means multi-source.

**"Detect a cycle in a directed graph."**

Three-colour DFS: white, gray and black, and a gray hit means a cycle. Then I'd contrast it with the undirected version, which only checks that a visited neighbour isn't my parent. Mixing the two up is a known mid-level tell, because the parent check gives false alarms on diamond shapes in directed graphs.

**"Clone Graph, or copy a list with random pointers."**

A traversal plus a hash map from old node to new node, creating each copy the first time I visit it. It works with either BFS or DFS, and the map itself is the visited set.

## Practice rep

Timed, in order, no notes, on LeetCode: **200 Number of Islands in 20 minutes, then 994 Rotting Oranges in 20 minutes, then 127 Word Ladder in 20 minutes.** That's 60 minutes, pass or fail.

**Pass:** all three accepted within their time boxes; islands and oranges accepted on the first or second submission; and you wrote the level loop and visited-on-enqueue correctly *without* debugging them, which your submission count will show.

**Fail:** any time limit error from marking visited on pop, or Word Ladder attempted without first stating, in a comment, what the nodes and edges are before coding.

## Self-check

Five questions, with answers at the bottom.

1. Why does BFS guarantee the shortest path in unweighted graphs, and where exactly does the guarantee break with weights?
2. What goes wrong, mechanically, when you mark visited on pop instead of on enqueue?
3. How do you count *levels* in BFS, and can you name two problems where the level count is the answer?
4. Directed versus undirected cycle detection: what's different, and why?
5. You're asked for the minimum moves from a start state to a goal state, given a move generator. What's the graph, and what's your first question back?

---

<details><summary>Answers</summary>

1. The queue processes nodes in non-decreasing order of distance, so a node's first discovery is via a shortest path. With weights, a "later" queue entry can represent a cheaper path, so you must order by cost instead, using a priority queue. That's Dijkstra.
2. A node reachable from k predecessors on the same level gets enqueued k times before its first pop marks it. The queue and the work balloon, and if the duplicates are also re-expanded when popped, it can grow exponentially on grids. Level counts get distorted too. Marking on enqueue makes each node enter the queue exactly once.
3. Take a snapshot of the queue length and process exactly that many pops per outer iteration, then increment the counter. Rotting Oranges, where the level is minutes; Word Ladder, where it's the transformation count; and "minimum knight moves".
4. Undirected: any visited neighbour other than your parent closes a cycle, because the parent edge is just where you came from. Directed: you need to tell "on the current path", gray, apart from "finished", black. A visited-but-black neighbour is fine, as in diamond shapes; only a gray hit means a back edge, which is a cycle.
5. The graph is the implicit state space: the nodes are states and the edges are legal moves, and BFS gives the minimum moves. The first question back: "roughly how many distinct states are there?" It bounds V, and tells you whether plain BFS fits in memory or you need bidirectional search or pruning.

</details>
