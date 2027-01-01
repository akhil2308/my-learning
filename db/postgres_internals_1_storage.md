# Postgres Internals 1: Storage and B-trees

**Level 10 · The Vault · Session 10 · [INTERVIEW-CRITICAL]**

*The planner doesn't ignore your index out of spite. Your index just doesn't help.*

## In plain words

A Postgres table is a pile of fixed-size pages on disk, and rows sit wherever there happened to be room. There's no order to them. An index is a separate, sorted structure that says "the row with this key lives at that spot." Using an index is a two-step trip: look up the address in the index, then go fetch the row. Postgres decides whether that trip is worth it by estimating how many rows you'll get back. When the answer is "most of the table", just reading the whole table front to back is genuinely faster, and that's what it does.

## Why it matters: the problem

You add an index on `users.active` to speed up an admin API endpoint. You deploy, run the query, and `EXPLAIN` says Seq Scan. Postgres ignored your index. The instinct is to think Postgres is broken, or to force it with `enable_seqscan = off`. The truth is that 90 percent of users are active, so the index would have made the query slower.

The flip side bites too. A FastAPI endpoint that filters on `lower(email)` doesn't use your index on `email`. A composite index on `(created_at, tenant_id)` doesn't help a multi-tenant query that filters by tenant. And an `UPDATE users SET last_seen = now()` on every request quietly writes new entries into every index on the table. **Indexes are a write tax, not free reads**, and the planner chooses by estimated cost, not by whether an index exists. Every one of these situations comes up in real backend work and in senior interviews.

## How it works

Let's follow one query from start to finish: `SELECT * FROM users WHERE email = 'bob@x.com'`, with an index called `idx_users_email`.

First, the heap. The table itself is called the heap, and it's a bag of 8-kilobyte pages. Each row, which Postgres calls a tuple, is identified by its ctid, a pair of numbers meaning page and slot. Bob might be at ctid (1, 3): page 1, slot 3. Because rows go wherever they fit, an `ORDER BY` without a matching index is always an explicit sort.

**Step one, the planner looks at statistics.** Postgres keeps per-column statistics in `pg_stats`: the number of distinct values, histograms, and lists of the most common values. `ANALYZE` refreshes them. For `email`, the statistics say it's unique, so the query should return about one row. An index scan wins by miles.

**Step two, the B-tree descent.** A B-tree index is a separate structure that maps each key to a ctid. Postgres starts at the root page, compares keys, steps down to an internal page, and then to a leaf. For millions of rows the tree is only three or four pages deep, because each 8-kilobyte page holds hundreds of keys. The upper levels are hot and stay in `shared_buffers`, Postgres's own page cache, so a lookup is typically three or four cached page reads plus one heap page. That's why point lookups take well under a millisecond and stay that way as the table grows. In big-O terms it's logarithmic, with a huge branching factor.

**Step three, the heap fetch.** The leaf entry holds bob's ctid, (1, 3). Postgres fetches heap page 1, slot 3, and checks that this row version is visible to your transaction. Visibility lives in the heap tuple's header, not in the index. That's a preview of the next session on [MVCC](postgres_internals_2_mvcc.md). Then it returns the row.

*Pause here: what changes if the query is `WHERE active = true`, and 90 percent of rows match?*

Now an index scan would mean, for each matching entry, a leaf walk plus a random heap page fetch, with most pages fetched many times in random order. A sequential scan reads every page exactly once, in order, with the operating system's readahead helping. So the planner picks the sequential scan, and it's right. **Selectivity, not existence, decides.** Selectivity just means the fraction of rows a filter keeps.

There's a middle ground too. For moderately selective filters, say 2 to 10 percent of rows, Postgres uses a bitmap scan. It scans the index, collects all the matching ctids into a bitmap ordered by page, and then visits each heap page once, in roughly sequential order. You'll learn to recognize all three shapes, sequential, index and bitmap, in [EXPLAIN output](postgres_internals_3_explain.md).

## The mental model

Think of a big public library where the books are shelved in no particular order, wherever there was space when they arrived. The heap is the shelves. Each shelf is a page, and each book's exact position, "shelf 1, slot 3", is its ctid.

The index is the card catalogue at the front desk. It's sorted alphabetically, and each card tells you a book's shelf and slot. The catalogue is arranged as a tree of drawers: a top drawer tells you which cabinet to open, the cabinet tells you which drawer, and the drawer holds the cards. That's the root, internal and leaf pages.

If you want one specific book, the catalogue is perfect: a few drawers, one walk to a shelf. If you want "every book with a blue cover" and 90 percent of the books are blue, the catalogue is useless. You'd walk back and forth across the library thousands of times. Much better to start at one end and walk every aisle once. That's the sequential scan.

The bitmap scan is when you first write down every shelf number from the catalogue, sort the list, and then walk the aisles in order, visiting each shelf once.

Where the analogy breaks: the "is this book still in circulation?" stamp is on the book, not on the card, which is why Postgres usually has to visit the shelf even when the card would answer your question. And unlike a library, Postgres doesn't throw away old editions straight away; it leaves them on the shelf for a cleaner called VACUUM.

The diagram shows a `users` heap with three unordered pages, and a B-tree index on email with a root, internal pages and leaves. The leaves are linked to each other, which is what makes ordered range scans possible. A query for bob's email descends from the root to a leaf, then follows ctid (1, 3) to page 1. A second query, for `active = true` matching 90 percent of the table, skips the index entirely, because the planner decided it's cheaper to read every page once.

```mermaid
flowchart LR
    subgraph heap ["Heap: users table (unordered 8KB pages)"]
        P0["page 0\n(42,1) alice…\n(42→ deleted)…"]
        P1["page 1\n(1,3) bob…"]
        P2["page 2\n… free space …"]
    end
    subgraph btree ["B-tree: idx_users_email"]
        ROOT["root\n[ f… | m… | t… ]"] --> I1["internal\n[ fa… | fo… ]"] & I2["internal …"]
        I1 --> L1["leaf: alice@… → (42,1)\nbob@… → (1,3)"]
        L1 <--> L2["leaf (sibling links\n= ordered range scans)"]
    end
    Q["WHERE email = 'bob@x.com'"] --> ROOT
    L1 -- "ctid (1,3)" --> P1
    Q2["WHERE active = true\n(90% of table)"] -. "planner: cheaper to\nread every page once" .-> heap
```

## The types, from simple to deep

### The three scan shapes

A **sequential scan** reads every page in order. Reach for it, or rather let the planner reach for it, when a large fraction of the table matches. An **index scan** walks the B-tree and fetches each matching row from the heap. It wins when very few rows match, roughly under 1 percent. A **bitmap scan** sits in between, at roughly 1 to 10 percent: it gathers ctids first, sorts them by page, and visits each heap page once. These thresholds are approximate; the planner computes them from costs, not fixed rules.

### Index-only scans

An index-only scan is when the index alone can answer the query, so Postgres skips the heap entirely. Two things must be true. The index has to contain every column the query needs. And the heap pages involved must be marked all-visible in the visibility map, a small side structure that VACUUM maintains, which says "every row on this page is visible to everyone." If a page isn't marked, Postgres still has to visit the heap to check visibility row by row. That's why a freshly bulk-loaded table needs a VACUUM before index-only scans shine. You can make an index cover extra columns with `INCLUDE`.

### Composite indexes and the leftmost-prefix rule

Take an index on `(tenant_id, created_at)`. The B-tree sorts entries by `tenant_id`, and then by `created_at` within each tenant. A query with `WHERE tenant_id = 7 AND created_at > X` finds one contiguous range of leaves and walks it. Perfect. But `WHERE created_at > X` on its own is a problem, because those `created_at` values are scattered across every tenant's section of the index. The index is useless for it. This is the **leftmost-prefix rule**: an index helps only for filters on a leading prefix of its columns. The practical recipe is to put equality filters first, then the one range column last.

### The five classic "index doesn't help" cases

There are five classic ways an index exists and still doesn't help. Low selectivity is the first, which we've covered. The second is a function or cast on the column. The index stores the values of `email`, so the planner can't use it for `WHERE lower(email) = ...`, unless you build a matching expression index, `ON users (lower(email))`. The third is a type mismatch, which is the same disease: `WHERE phone = 12345` against a text column forces an implicit cast. The fourth is a leading wildcard, like `LIKE '%@gmail.com'`, which has no fixed left edge to descend by. The fifth is wrong column order in a composite index, which is the leftmost-prefix rule. And a bonus sixth, the senior flourish: stale statistics, because nobody ran `ANALYZE` after a big data change.

### The write side, and HOT updates

`UPDATE users SET last_seen = now()` doesn't change the row in place. It writes a whole new version of the tuple, with a new ctid. Normally, every index on the table then gets a new entry pointing at that new version. There's one escape hatch, called a HOT update, short for Heap-Only Tuple. If none of the changed columns is indexed, and the new version fits on the same page, Postgres links the new version from the old one inside the page and leaves every index untouched. That's the argument for setting `fillfactor` below 100 on tables with lots of updates, which leaves free space on each page, and for not casually indexing columns that change often. (Since Postgres 16, changing a column that only has a BRIN index no longer blocks HOT either.)

### Beyond B-trees

B-tree is the right default, but know when you're wrong. GIN indexes are for containment queries on jsonb, arrays and full-text search. BRIN, short for Block Range Index, is for huge append-only tables queried by time range; it stores only a summary per block range, so it's tiny, brilliant and underused. Partial indexes, like one built `WHERE status = 'pending'`, index only a skewed hot subset, and they're often the single highest-leverage Postgres trick.

### Dead rows and bloat

Deleted rows don't shrink anything. `DELETE` and `UPDATE` leave dead tuples behind. VACUUM reclaims space within pages and updates the visibility map that index-only scans depend on. A table that's 80 percent dead tuples does sequential scans about five times slower than it should, because it's reading five times the pages. **Bloat is a storage-layer performance bug.** The operational side of this is in session 13.

## Opinions worth having

Index for the query, not the column. Design indexes from the shapes of your `WHERE`, `JOIN` and `ORDER BY` clauses: equality columns first, one range column last, and `INCLUDE` covering columns if you want index-only scans. An index on every column "just in case" is a write tax with no reader.

Default to B-tree, and know the exceptions: GIN for jsonb, arrays and full text, BRIN for big time-ordered append-only tables, and partial indexes for skewed hot subsets.

Where this advice breaks: analytics scans over wide tables. That's columnar territory, covered in [search and analytics](../system-design/data/search_and_analytics.md), not a job for more B-trees.

Imagine it's 2 a.m. and a dashboard query that used to take 20 milliseconds now takes 4 seconds. Nobody deployed. A big import ran yesterday and autovacuum hasn't analyzed the table yet, so the statistics still describe yesterday's data, and the planner is choosing a plan for a table that no longer exists. Run `ANALYZE` on the table before you touch the query.

## Interview questions

**Why would Postgres ignore an index?**
Lead with the mechanism: the planner costs the index path against a sequential scan using statistics. Then list the reasons: low selectivity, an expression or cast on the column, a leading wildcard, a leftmost-prefix violation, and stale statistics. Naming stale `ANALYZE` is the senior flourish.

**How does a B-tree index actually find a row?**
It descends from the root through internal pages to a leaf, which takes three or four pages for millions of rows. The leaf holds a ctid, and Postgres fetches the heap page for the tuple and checks its visibility there. Mention that leaves are linked to their siblings, which gives ordered range scans, and `ORDER BY ... LIMIT`, essentially for free.

**Index scan versus bitmap scan versus sequential scan: when does each win?**
It's about selectivity. Roughly under 1 percent of rows, an index scan. Roughly 1 to 10 percent, a bitmap scan, which visits heap pages in page order. A large fraction, a sequential scan, because one sequential pass beats scattered random reads.

**How would you index queries on tenant_id, status and created_at?**
Equality columns first, the range column last: `(tenant_id, status, created_at)`. Add a partial index if one status dominates the query load, and `INCLUDE` the payload columns if you want index-only scans. Explain the leftmost-prefix rule while you're there.

**Why do more indexes slow down writes, and what's HOT?**
Every new row version needs an entry in every index. A HOT update skips index maintenance when no indexed column changed and the new version stays on the same page. That's why you leave headroom with fillfactor and don't index columns that churn.

## Practice rep

Sixty minutes, pass or fail. Start Postgres with `docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=x postgres:16`, then seed it.

The script below creates an `events` table, fills it with two million random rows spread over 100 thousand users, three event types and 90 days, then adds indexes on `user_id` and `type` and refreshes statistics.

```sql
CREATE TABLE events (id bigserial PRIMARY KEY, user_id int, type text, body text, created_at timestamptz);
INSERT INTO events (user_id, type, body, created_at)
SELECT (random()*100000)::int, (ARRAY['click','view','purchase'])[1+(random()*2)::int],
       md5(random()::text), now() - (random()*interval '90 days')
FROM generate_series(1, 2000000);
CREATE INDEX idx_events_user ON events(user_id);
CREATE INDEX idx_events_type ON events(type);
ANALYZE events;
```

The `generate_series` call produces the two million rows. The type expression picks from the three-element array; because `(random()*2)::int` rounds rather than truncates, it yields 0, 1 or 2 with odds of a quarter, a half and a quarter, so "view" ends up as about half the rows and "click" and "purchase" about a quarter each. The final `ANALYZE` makes sure the planner has fresh statistics.

Predict the plan shape, meaning sequential, index, bitmap or index-only, **before** you run `EXPLAIN (ANALYZE, BUFFERS)` on each of these:

1. `WHERE user_id = 42`
2. `WHERE type = 'view'`, which matches about half the rows.
3. `WHERE created_at > now() - interval '1 day'`. No index exists for this yet; then create one and check again.
4. `SELECT user_id FROM events WHERE user_id BETWEEN 100 AND 200`. Why is it, or isn't it, index-only? Try again after `VACUUM events`.
5. `WHERE user_id::text = '42'`, which is the cast trap.

**Pass:** at least four of the five plan shapes predicted correctly. For each miss, one written sentence naming the mechanism, such as selectivity, the visibility map or the cast. And you fix number 5 to use the index without changing the index, by rewriting the predicate.

**Fail:** predictions written after running, or the fix for number 5 eludes you.

## Self-check

1. What is a ctid, and why does almost every index lookup end in a heap visit anyway?
2. Why is `WHERE status = 'active'`, matching 95 percent of rows, correctly served by a sequential scan?
3. There's an index on `(created_at, tenant_id)`, and the query filters `tenant_id = 7` with a `created_at` range. Is it a good index? Why or why not?
4. What has to be true for an index-only scan to actually skip the heap?
5. A wide table gets `UPDATE ... SET view_count = view_count + 1` at a thousand per second. Name two storage-layer consequences and one mitigation.

---

<details><summary>Answers</summary>

1. The physical address, page and slot, of a tuple version in the heap. Indexes store only key to ctid; the row's other columns and its MVCC visibility information live in the heap tuple. So you go there, unless the index covers the columns and the page is all-visible.
2. Cost. An index would do a random heap-page fetch per matching row, with most pages hit repeatedly and out of order. One sequential pass reads each page once, with readahead. Above a modest selectivity threshold, sequential wins arithmetically.
3. Bad for that query. Entries are ordered by `created_at` first, so tenant 7's rows are scattered across the whole index, with no contiguous range to walk. Flip it, equality column first: `(tenant_id, created_at)`.
4. The index contains every column the query needs, and the heap pages involved are marked all-visible in the visibility map; otherwise per-row heap visibility checks are still required. That's why a fresh bulk-loaded table needs a VACUUM before index-only scans shine.
5. Consequences: a new row version per increment, which means dead-tuple bloat and VACUUM pressure, and index-entry churn on every index unless HOT applies; plus extra WAL volume. Mitigations: lower the fillfactor to keep HOT viable, don't index the counter, batch the increments, or move the counter to Redis and flush it periodically.

</details>

## Related

- Next: [Postgres Internals 2: MVCC and Locking](postgres_internals_2_mvcc.md)
- [Postgres Internals 3: Reading EXPLAIN ANALYZE](postgres_internals_3_explain.md)
- [Search and analytics](../system-design/data/search_and_analytics.md)
