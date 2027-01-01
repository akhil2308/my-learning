# Postgres Internals 3: Reading EXPLAIN ANALYZE

**Level 10 · The Vault · Session 12 · [INTERVIEW-CRITICAL]**
*Prereq: [postgres_internals_1_storage.md](postgres_internals_1_storage.md) — scan types and statistics.*

*The plan is a tree of guesses. Your job is finding where the guess went wrong.*

## In plain words

Before Postgres runs a query, it makes a plan: which tables to read first, how, and how to join them. It chooses that plan based on guesses about how many rows each step will produce. `EXPLAIN` shows you the plan and the guesses. `EXPLAIN ANALYZE` actually runs the query and shows the real numbers next to the guesses. Almost every slow-query mystery comes down to one place in that plan where the guess and reality were wildly different. Find that place, and you usually know the fix.

## Why it matters: the problem

Your FastAPI endpoint that lists recent orders for Indian customers was fine for months. Today it takes eight seconds. Nobody deployed anything. The tempting move is to add an index and hope. Sometimes that works by luck. Often it doesn't, or it fixes the wrong thing and creates a write tax you now carry forever.

What usually happened is that the planner believed the filter would return 200 users, so it chose a strategy that's brilliant for 200 rows. In reality it returned 190 thousand, and that strategy collapsed. Reading `EXPLAIN ANALYZE` properly is how you see that in two minutes instead of two days. It's also one of the most reliable senior interview questions: "walk me through debugging a slow query." **Narrating an order of investigation is what makes it a senior answer.**

## How it works

Let's follow the plan in the diagram below: users filtered by country, hash-joined to their orders, then sorted, then limited to 20.

**Step one, planning.** For each table, the planner estimates how selective each filter is, using `pg_stats`: histograms, most-common-value lists, and the number of distinct values. Then it costs every viable path. That means the scan choice for each table, the join order, and the join algorithm. It keeps the cheapest tree. Costs are abstract units built from settings like `seq_page_cost`, which defaults to 1, and `random_page_cost`, which defaults to 4. That 4 is a spinning-disk-era default; on SSDs it's commonly lowered to about 1.1. If these knobs are miscalibrated, you get systematically wrong plans.

**Step two, running it for real.** `EXPLAIN (ANALYZE, BUFFERS)` executes the query and annotates every node with something like `actual time=first..last rows=N loops=M`. The first time is when the node produced its first row, the second is when it produced its last. And here's the trap: **those numbers are per loop. Multiply them by `loops`.** A node that says `actual time=0.05 rows=1 loops=80000` looks tiny, but it's 80 thousand index probes, roughly 4 seconds, hiding in plain sight.

**Step three, the first audit pass: find the lie.** Read the plan from the innermost nodes outward, bottom up, because each node feeds rows to its parent. At every node, compare the estimated `rows=` with the actual `rows=`. The mismatch is almost always at a leaf, where a filter's selectivity was guessed, and everything above it inherits the wrong strategy. In our example, the sequential scan on users with `country = 'IN'` estimated 200 rows and got 190 thousand. That's a thousand times off.

*Pause here: why would the planner guess 200 when the real answer is 190 thousand?*

The classic causes are stale statistics because `ANALYZE` hasn't run since the data changed; correlated columns, like city and country, where the planner multiplies their selectivities as if they were independent and underestimates; skewed values that fall outside the most-common-values list; and expressions it can't estimate, like `lower(email)`. Correlated columns have their own fix, `CREATE STATISTICS`, which teaches the planner about the relationship.

**Step four, the second audit pass: find the money.** `ANALYZE` shows where wall-clock time actually went. To get a node's own time, subtract its children's time from its total. The slow node and the lying node are often different. Fix the lie, the strategy above it flips, and the slow node evaporates.

**Step five, the join choice.** The planner expected 200 users, so it thought a nested loop over an index on orders would be perfect: for each of 200 users, probe the index. In reality there were 190 thousand users, so 190 thousand index probes. Disaster. With correct statistics, it would have chosen a hash join: build a hash table of the users, scan orders once, and look each order up in the hash. **A bad row estimate flipping the join strategy** explains a large share of "the query is suddenly slow" incidents. The other big share is a plan flip after autovacuum ran `ANALYZE`, or after data crossed a selectivity threshold.

**Step six, sorts and memory.** A sort node tells you how it sorted. `Sort Method: quicksort Memory: 2MB` is fine. `Sort Method: top-N heapsort` is great, because it means a `LIMIT` let Postgres keep only the best few rows. `external merge Disk: 240MB` means the sort spilled to disk. You can raise `work_mem`, or feed the sort from an index that already provides the order. But do the multiplication before raising `work_mem` globally: it applies per sort node, per connection, so 200 connections each running a 64-megabyte sort means you just sold your RAM.

**Step seven, buffers tell on caching.** `shared hit` counts pages found in Postgres's cache, and `read` counts pages fetched from disk or the operating system. A query showing `shared hit=48000 read=52000`, the one that's fast at 9 a.m. and slow at 3 a.m., is fast only when someone else already paid for the disk reads. **Judge queries by buffers touched, not milliseconds observed.**

**Step eight, production.** In production you don't get `EXPLAIN` for free on every query. Two tools fill the gap. `auto_explain` logs the plan of any statement slower than a threshold you set. `pg_stat_statements` aggregates by query shape, so you can see which shape burns the most total time. Optimize by `total_exec_time`, not by the single slowest anecdote.

## The mental model

Think of a restaurant kitchen preparing a big catering order, where the head chef writes the plan before anyone starts cooking. The plan is based on the front-of-house estimate: "about 20 guests." The chef decides to plate everything by hand, one dish at a time, which is perfect for 20. Then 2,000 people walk in. Plating by hand is now a catastrophe, and every station downstream, sauces, desserts, delivery, inherits the chaos. The cooks weren't slow. The plan was made for a party that didn't exist.

Here's the mapping. The front-of-house estimate is the planner's row estimate from statistics. The head chef's plan is the plan tree. Plating by hand is the nested loop; setting up an assembly line is the hash join. The headcount at the door is the actual row count. The pantry is `shared_buffers`: ingredients already on the counter are buffer hits, and trips to the cold store are buffer reads. Reading the post-mortem from the first station upward, comparing the estimate with the real headcount at each one, is reading the plan bottom up.

Where the analogy breaks: a real chef would notice the crowd and switch strategies mid-service. Postgres's planner doesn't; once a plan starts, it runs to the end. That's exactly why the estimate matters so much.

The diagram is read from bottom to top. At the bottom, an index scan on `orders_user_idx` estimated 120 rows and got 118, a good guess, with 480 buffer hits. Beside it, a sequential scan on `users` filtered on `country = 'IN'` estimated 200 rows and got 190 thousand, a thousand times off. Both feed a hash join on user ID, which feeds a sort, which feeds a limit of 20. The note on the side makes the key point: a mis-estimate at a leaf leads to the wrong join strategy above it, and everything upstream inherits the damage.

```mermaid
flowchart BT
    subgraph plan ["EXPLAIN output = execution tree (read bottom-up)"]
        IDX["Index Scan on orders_user_idx\nest rows=120 / actual rows=118 ✅\nBuffers: hit=480"]
        SEQ["Seq Scan on users\nFilter: country='IN'\nest rows=200 / actual rows=190k ❌ 1000× off"]
        HJ["Hash Join\nusers.id = orders.user_id"]
        SORT["Sort (top-N heapsort ✅ /\nexternal merge ❌ = spilled)"]
        LIM["Limit 20"]
    end
    IDX --> HJ
    SEQ --> HJ
    HJ --> SORT --> LIM
    NOTE["mis-estimate at the leaf\n→ wrong join strategy above it\n→ everything upstream inherits the damage"]
    SEQ -.- NOTE
```

## The types, from simple to deep

### The three joins

The three join algorithms aren't alternatives so much as answers to different workloads.

A **Nested Loop** is the simplest: for each row on the outer side, look up matches on the inner side. It's the right choice when the outer side is small and the inner side has an index. A nested loop fed 500 thousand outer rows is the classic catastrophe.

A **Hash Join** builds an in-memory hash table from one side, then streams the other side through it. Reach for it with equality joins when one side fits in memory, meaning in `work_mem`. If it doesn't fit, it splits the work into batches on disk, which works but is slower.

A **Merge Join** walks two inputs that are both sorted on the join key, like zipping two sorted lists together. It's the choice when both sides are already sorted, for example from indexes, or when both are large.

The differentiator in an interview: the planner chooses among these by row estimates, so most join disasters are really estimate disasters.

### The red flags, in order

When you scan a plan, look for these, in this order. One, a row estimate off by much more than ten times. Two, a sequential scan under a filter that discards almost everything. Three, `Sort Method: external merge`, which means it spilled to disk, so raise `work_mem` or add an index. Four, a nested loop with a huge `loops=` count. Five, `Rows Removed by Filter` in the millions.

That last one deserves a moment. `Rows Removed by Filter: 4,900,000` means the scan produced five million rows to keep a handful. The predicate isn't reaching the scan efficiently. Either an index is missing or unusable, because of an expression, a leftmost-prefix problem or a type cast, or the filter should be pushed into a more selective index.

### The reading order as a discipline

The order matters more than any single trick. First, estimated versus actual rows, leaves up. Second, time multiplied by loops. Third, buffers. Only fourth, think about indexes or rewrites. Engineers who skip straight to "add an index" constantly fix the wrong node.

### LIMIT changes the plan

`LIMIT` isn't decoration; it changes the plan. It makes the planner bet on "start fast" paths, like walking an index in order or using a nested loop, because it expects to stop early. The infamous case is `ORDER BY created_at LIMIT 20` on a filtered query. The planner may walk the `created_at` index from newest to oldest, hoping to find 20 matching rows quickly, and end up scanning millions because matching rows are rare. If a query is fast without `LIMIT` and slow with it, this is why.

### Statistics fixes

The fixes for a lying planner, from simplest to most involved: run `ANALYZE` on the table; add extended statistics with `CREATE STATISTICS` for correlated columns; and set `random_page_cost` to something sane for SSDs. Half of query tuning is making the planner's view of the world true.

## Opinions worth having

Fix statistics before touching the query. `ANALYZE` the table, add extended statistics for correlated columns, and keep `random_page_cost` sensible for SSDs. Rewriting SQL to trick a lying planner is technical debt with a fuse.

The reading order is a discipline, not a suggestion: estimates versus actuals leaf up, then time times loops, then buffers, then indexes and rewrites.

Be humble about the planner. It's right far more often than you are. If it refuses your index, first assume its cost model knows something, about selectivity, correlation or table bloat. Verify with statistics. Don't reach for `enable_seqscan=off` outside a debugging session.

Imagine it's 2 a.m. and the orders endpoint's p99 has tripled since midnight. No deploy. You run `EXPLAIN (ANALYZE, BUFFERS)` and see a nested loop with `loops=190000`, under a users scan that estimated 200 rows. Autovacuum ran `ANALYZE` at 11:50 p.m. on a sample that happened to miss the new customers. Run `ANALYZE` again, or raise the statistics target on that column, and the plan flips back to a hash join.

## Interview questions

**Walk me through debugging a slow query.**
Give the discipline as an ordered list. Run `EXPLAIN (ANALYZE, BUFFERS)`. Compare estimated and actual rows from the leaves up. Multiply time by loops. Look at buffers. Then act: `ANALYZE` or extended statistics, index shape, `work_mem`, or a rewrite. Narrating the order is what makes it senior.

**Nested loop versus hash join versus merge join?**
Nested loop for a small outer side and an indexed inner side. Hash join for equality joins where one side fits in `work_mem`. Merge join when both sides are already sorted, or both are huge. Then the differentiator: the planner picks by row estimates, so most join disasters are estimate disasters.

**The query was fast yesterday and slow today, with no deploy. What happened?**
A plan flip. Statistics changed because autovacuum ran `ANALYZE`, data crossed a selectivity threshold, the cache went cold, or a parameter value hit a skewed key. Check the `pg_stat_statements` timeline and compare the current plan with what you expected.

**What does BUFFERS tell you that timing doesn't?**
Deterministic work done, meaning pages touched, versus circumstantial speed, which depends on cache state. Two runs with the same buffers but fifty times different timing are about caching, not the query.

**What is `Rows Removed by Filter: 4,900,000` telling you?**
The scan produced five million rows to keep a handful, so the predicate isn't reaching the scan efficiently. Look for a missing or unusable index, because of an expression, the leftmost prefix, or a type cast, or a filter that should be pushed into a more selective index.

## Practice rep

Sixty minutes, pass or fail. Continue on the session 10 `events` table of two million rows, and seed the crime scene.

The script creates a `users` table of 100 thousand rows where about 90 percent are in India and 10 percent in the US, with random sign-up dates over the past year, then refreshes statistics on both tables.

```sql
CREATE TABLE users (id serial PRIMARY KEY, country text, created_at timestamptz);
INSERT INTO users (country, created_at)
SELECT CASE WHEN random() < 0.9 THEN 'IN' ELSE 'US' END,
       now() - random()*interval '365 days' FROM generate_series(1,100000);
ANALYZE users; ANALYZE events;
```

The `CASE WHEN random() < 0.9` line creates the deliberate skew between the two countries, and the two `ANALYZE` calls make sure the planner starts with accurate statistics, so any bad estimate you find is a real lesson rather than staleness.

There are three queries. For each one, predict the plan, run `EXPLAIN (ANALYZE, BUFFERS)`, then make it fast.

1. `SELECT * FROM events e JOIN users u ON u.id = e.user_id WHERE u.country='US' AND e.created_at > now()-interval '7 days';` Find the join strategy and whose estimate drives it.
2. `SELECT user_id, count(*) FROM events WHERE type='purchase' GROUP BY user_id ORDER BY count(*) DESC LIMIT 10;` Find the sort and scan cost, and try a partial index `ON events(user_id) WHERE type='purchase'`.
3. The trap: `SELECT * FROM events ORDER BY created_at DESC LIMIT 5;` versus the same query with `WHERE type='purchase' AND user_id < 100` added. Explain the plan flip that `LIMIT` causes.

**Pass:** all three end under **50 milliseconds** on a warm cache with the plan you intended, verified by node types. For each, you can write one sentence on what the planner believed versus what was true. And you correctly read `loops=` aloud on at least one nested-loop node, giving total probes and total time.

**Fail:** any query fixed by cargo-culting an index you can't justify from the plan output, or any gap between estimate and actual that you noticed but can't explain.

## Self-check

1. In what order do you read a plan, and what's the first pair of numbers you compare?
2. An index scan node says `actual time=0.08..0.09 rows=2 loops=150000`. How much work is this really?
3. Why can a bad row estimate at a leaf ruin the entire plan above it?
4. `Sort Method: external merge Disk: 512MB`. What are two distinct classes of fix?
5. Why is `pg_stat_statements`, which shows total time by query shape, a better tuning compass than your slowest single query?

---

<details><summary>Answers</summary>

1. Bottom up, from the innermost or leaf nodes. The first comparison is estimated `rows=` against actual `rows=` at each node; the mismatch locates the planner's wrong belief.
2. 150 thousand probes at about 2 rows each, so roughly 300 thousand rows, and about 12 to 13 seconds of node time, which is 0.085 milliseconds times 150 thousand. Per-loop numbers must be multiplied by `loops`.
3. The join algorithm and join order are chosen from cardinality estimates, meaning row counts. A thousand-times underestimate makes the planner pick "few rows" strategies like nested loops, which collapse when the real row count arrives. Errors compound multiplicatively up the tree.
4. First, give the sort more memory with `work_mem`, scoped to the session or query if possible. Second, eliminate the sort: an index that provides the needed order, or pre-aggregation. Also honourable: sort fewer rows by filtering earlier.
5. Aggregate impact. A 40-millisecond query running 500 times a second costs far more than a 9-second nightly report. `total_exec_time` ranks by what actually burns the database, and it catches plan regressions statistically instead of anecdotally.

</details>

## Related

- Previous: [Postgres Internals 2: MVCC and Locking](postgres_internals_2_mvcc.md)
- Next: [Postgres Internals 4: WAL, Replication and Pooling](postgres_internals_4_replication.md)
