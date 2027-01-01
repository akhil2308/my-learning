# Intervals and Monotonic Stack

Sort-then-sweep, and the stack that throws away losers: two patterns that masquerade as twenty problems.

**DSA track · Session 39 · [INTERVIEW-CRITICAL]**

## In plain words

Two families of problems keep showing up in interviews, and each one has a single trick behind it. The first family is about time ranges, like meetings, bookings or shifts. The trick is to line them up in order first, and then walk through them once, comparing each one only with the one you are currently holding. The second family asks, for every item in a list, "who is the next item bigger than me?" The trick there is a stack that keeps only the items still waiting for an answer, and throws out each item the moment it gets one. Both tricks rest on the same habit: go through things in order, and forget anything that can never matter again.

## Why it matters: the problem

Picture a booking service you own, a FastAPI app on top of Postgres. Each row in a `bookings` table has a room, a start time and an end time. Product asks three questions. Can you collapse each room's bookings into busy blocks for the calendar view? If we must cancel the fewest bookings to remove all double-booking, which ones go? And how many rooms do we actually need at the busiest moment of the day?

The naive answer to all three is to compare every booking with every other booking. That is quadratic. With fifty thousand bookings a day, that is over a billion comparisons per report, and the endpoint times out. The fix in all three cases is the same: sort once, then sweep once. **Choosing what to sort by is the whole solution.**

The monotonic stack shows up somewhere else. Say you have a time series of latency readings from OpenTelemetry, and for each reading you want "how many seconds until latency was worse than this?" Or you have an array of bar heights and want the largest rectangle under them. Brute force checks every later element for every element, again quadratic. A monotonic stack answers it in one pass.

In real systems you meet these patterns in calendar free-busy merging, in capacity planning for Kubernetes node pools ("how many pods run at peak?"), and in stock-span style analytics.

## How it works

Let's follow one small example through each pattern.

**Intervals.** Take the meetings `[1,3]`, `[2,6]`, `[8,10]` and `[9,12]`. Sort them by start time; here they are already sorted. Hold the first one, `[1,3]`, as "current". The next one starts at 2, and 2 is not after current's end of 3, so they overlap. Extend current's end to the larger of the two ends, which is 6. Current is now `[1,6]`. The next one starts at 8, which is after 6, so there is a gap. Emit `[1,6]` and make `[8,10]` the new current. Then `[9,12]` starts at 9, before 10, so it overlaps, and current becomes `[8,12]`. At the end, emit it. The answer is `[1,6]` and `[8,12]`. Sorting made every possible overlap sit right next to its partner, so we never had to look further than one neighbor.

**Monotonic stack.** Take the daily temperatures `73, 74, 75, 71, 69, 72, 76`. For each day we want how many days until a warmer one. Walk left to right with a stack of day indices that are still waiting for their answer. Day 0 at 73 goes on the stack. Day 1 at 74 is warmer than day 0, so day 0 pops, and its answer is one day. Day 1 goes on. Day 2 at 75 pops day 1, answer one day, and goes on. Day 3 at 71 is colder, so it just waits on top. Day 4 at 69 waits on top of that. Day 5 at 72 pops day 4 (answer one day) and day 3 (answer two days), but not day 2 at 75, so it goes on. Day 6 at 76 pops day 5 (answer one day) and day 2 (answer four days). Day 6 is left waiting forever, so its answer stays zero.

*Pause here: why did day 5 stop popping when it reached day 2, without checking anything underneath?*

Because the stack is ordered. Everything below the top is at least as warm as the top. If a newcomer can't beat the top, it can't beat anything underneath either, so we stop.

## The mental model

For intervals, think of **a receptionist with a paper diary**, merging everyone's appointments into busy blocks. First they sort the slips of paper by start time. Then they hold one block in their hand. Each new slip either touches the block in their hand, so they stretch the block, or it starts after the block ends, so they write the block into the diary and pick up the new slip. The slip in hand is `cur`. Writing into the diary is "emit". Stretching is `cur.end = max(cur.end, next.end)`. Where the analogy breaks: a real receptionist might flip back to earlier pages. The algorithm never does, and that is exactly why it is fast.

For the monotonic stack, think of **a line of people where each one is waiting for someone taller to show up**. When a new person arrives, they look at the person at the back of the line. If the newcomer is taller, that person has found their answer and leaves. The newcomer keeps sending people away until they meet someone at least as tall, and then they join the back of the line and wait too. The line is the stack. Leaving is a pop. The moment someone leaves is the moment they learn their answer. The analogy breaks in one place: in a real crowd, a taller person could be anywhere. In the algorithm only arrivals count, because "next" means "later in the array".

The diagram shows both. On the left is the intervals flow: sort by start, take the first as current, then for each next interval ask "does next start at or before current's end?" If yes, they overlap and current's end becomes the larger of the two ends. If no, there is a gap, so emit current and make next the new current. On the right is the monotonic stack: it holds indices whose values go down from bottom to top. A new element arrives and asks "am I bigger than the top?" If yes, the top pops, its "next greater" is the new element, and the question repeats. If no, the new element is pushed and waits.

```mermaid
flowchart TD
    subgraph intervals ["Intervals: sort + sweep"]
        I1["sort by start"] --> I2["cur = first"]
        I2 --> I3{"next.start <= cur.end?"}
        I3 -- "yes: overlap" --> I4["merge: cur.end =\nmax(cur.end, next.end)"]
        I3 -- "no: gap" --> I5["emit cur; cur = next"]
    end
    subgraph mstack ["Monotonic stack: arrivals defeat waiters"]
        S1["stack holds indices,\nvalues decreasing bottom to top"]
        NEW["new element arrives"] --> POP{"new > stack top?"}
        POP -- "yes: pop —\ntop's 'next greater' = new" --> POP
        POP -- "no" --> PUSH["push new; it waits"]
    end
```

## The patterns, from simple to deep

There are three interval patterns and two stack patterns. The interval ones differ only in what you sort by and what you track during the sweep.

### 1. Merge intervals: sort by start

**The signal:** the problem says combine, collapse, merge or "return the union" of ranges. Insert Interval is the same thing with one extra interval.

**The idea:** sort by start, so any overlap is between neighbors. Hold a current interval. If the next one starts at or before current's end, extend current's end to the larger of the two ends. Otherwise, emit current and move on. The sort costs O(n log n) and the sweep is O(n). Sorting is what turns "compare all pairs", which is O(n²), into "compare neighbors".

This template sorts, then sweeps once, writing merged blocks into `out`.

```python
def merge(intervals):
    intervals.sort(key=lambda x: x[0])
    out = [intervals[0][:]]
    for start, end in intervals[1:]:
        cur = out[-1]
        if start <= cur[1]:               # overlap (touching counts here)
            cur[1] = max(cur[1], end)     # the max is the whole bug-guard
        else:
            out.append([start, end])
    return out
```

The key lines: `start <= cur[1]` is the overlap test, and the `<=` means touching intervals like `[1,2]` and `[2,3]` merge. The `max` is critical. Without it, a short interval inside a long one shrinks the long one.

**Dry run with the classic bug.** Take `[1,10]`, `[2,3]`, `[4,5]`. Current is `[1,10]`. Next is `[2,3]`, which overlaps. With the `max`, current stays `[1,10]`; then `[4,5]` overlaps too, and the answer is just `[1,10]`. If you forget the `max` and write `cur.end = next.end`, current shrinks to `[1,3]`, then `[4,5]` looks like a gap, and you return `[1,3]` and `[4,5]`. Wrong.

### 2. Fewest removals, or most non-overlapping: sort by end

**The signal:** the problem says choose, select, remove the fewest, or the maximum number of non-overlapping intervals. LeetCode 435, Non-overlapping Intervals, is the standard.

**The idea:** this is now a selection problem, and the greedy rule changes. Sort by **end**. Take the first interval, skip everything that overlaps it, then take the next one that doesn't. Removals equal the total count minus what you kept.

Why sort by end? Say this out loud in the interview, because it is what they are testing. The interval that ends earliest leaves the most room for everything after it. Any optimal answer can swap its first pick for yours without losing anything, because yours ends no later. That is called an **exchange argument**: you show that swapping the optimal solution's choice for your greedy choice never makes it worse. One sentence is enough; nobody wants a formal proof.

This template sorts by end and counts how many intervals it can keep.

```python
def erase_overlap_intervals(intervals):
    intervals.sort(key=lambda x: x[1])
    kept, last_end = 0, float("-inf")
    for start, end in intervals:
        if start >= last_end:      # no overlap with the last kept one
            kept += 1
            last_end = end
    return len(intervals) - kept
```

The key line is `start >= last_end`. Here touching intervals, like `[1,2]` and `[2,3]`, count as non-overlapping, which is LeetCode 435's rule.

*Pause here: why not sort by start, like merging?*

Take `[1,100]`, `[2,3]`, `[4,5]`. Sorting by start, greedy takes `[1,100]` first, which blocks both others, so it keeps one. Sorting by end, it takes `[2,3]`, then `[4,5]`, and keeps two. The long early-starting interval is a trap that start-sort walks right into. Have this counterexample ready; interviewers probe it specifically.

### 3. How many at once: the sweep line

**The signal:** "minimum number of meeting rooms", "minimum platforms", "maximum concurrent sessions", "peak capacity". LeetCode 253, Meeting Rooms II, is the standard.

**The idea:** you don't need to know which meetings conflict, only how many run at the same time at the peak. Split each interval into two events: a start, worth plus one, and an end, worth minus one. Sort the events by time. Walk through them keeping a running sum. The largest running sum is the answer. This is called a **sweep line**, because you imagine a vertical line sweeping across a timeline, counting what it crosses.

The tie rule matters. When an end and a start happen at the same moment, process the end first. A meeting ending at 10 and one starting at 10 can share a room.

This template builds the events and keeps the peak.

```python
def min_rooms_events(intervals):
    events = []
    for s, e in intervals:
        events.append((s, 1))
        events.append((e, -1))
    events.sort()                  # (10, -1) sorts before (10, 1): ends first
    cur = best = 0
    for _, delta in events:
        cur += delta
        best = max(best, cur)
    return best
```

The trick inside `events.sort()` is that tuples compare by time first and then by the delta, and minus one sorts before plus one, so ends come first at ties for free.

There is an equivalent heap form. A **min-heap** is a structure that always hands you its smallest item quickly. Sort meetings by start. Keep a heap of end times, one per room in use. For each meeting, if the earliest-ending room is already free, meaning `heap[0] <= start`, pop it. Then push this meeting's end. The answer is the largest the heap ever got.

```python
import heapq

def min_rooms_heap(intervals):
    intervals.sort(key=lambda x: x[0])
    heap, best = [], 0
    for s, e in intervals:
        if heap and heap[0] <= s:      # a room freed up in time
            heapq.heappop(heap)
        heapq.heappush(heap, e)
        best = max(best, len(heap))
    return best
```

Both versions are O(n log n). The heap version generalizes: if the follow-up is "tell me which room each meeting gets", keep `(end, room_id)` pairs in the heap.

**Recognition guide.** "Combine or collapse" means the merge sweep. "Choose or remove the fewest" means the end-sort greedy. "How many at once" or "capacity" means the sweep-line counter. Calendar and booking problems are these three wearing product clothes.

### 4. Next greater element: the monotonic stack

**The signal:** "next greater", "next smaller", "daily temperatures", "how far until", "stock span", or anything asking for the nearest element relative to each position.

**The idea:** walk left to right holding a stack of indices whose answers are still pending. A **monotonic stack** is a stack whose values stay in sorted order from bottom to top. Here, temperatures go down as you move up the stack, so the coldest pending day is on top. When a warmer day arrives, it pops every colder index. The pop is the moment that index learns its answer, which is `i - popped` days.

This template solves Daily Temperatures, LeetCode 739.

```python
def daily_temperatures(temps):
    ans = [0] * len(temps)
    stack = []                                   # indices still waiting
    for i, t in enumerate(temps):
        while stack and t > temps[stack[-1]]:
            j = stack.pop()
            ans[j] = i - j                       # j just met its answer
        stack.append(i)
    return ans
```

The key lines: the `while` pops everyone the newcomer beats, and `ans[j] = i - j` records the answer at the moment of the pop. Because the comparison is a strict "greater than", equal temperatures don't pop each other, so strictly speaking the stack is non-increasing rather than strictly decreasing.

*Pause here: there's a while loop inside a for loop. Why isn't this O(n²)?*

Charge each pop to the element being popped, not to the current day. Every index is pushed exactly once, so it can be popped at most once. Across the whole run there are at most n pops and n pushes, so at most 2n operations. That is O(n). The reasoning is called **amortized analysis**: some single steps are expensive, but the total over the whole run is bounded. Say this argument out loud; it is what the question is really testing.

**Why the stack stays decreasing.** If the stack ever held a smaller value underneath a larger one, the smaller one would be stuck. Any future arrival that could beat it would have to beat the larger one above it first. It is dominated, dead weight. So the order of the stack really means "everything in here still has a future". Once you see that, the direction flips are mechanical. For "next smaller", use an increasing stack. For "previous greater, to the left", read the answer at push time, from whatever is on top after popping, instead of at pop time.

### 5. Largest Rectangle in Histogram: the boss problem

**The signal:** largest rectangle, maximal area under bars, or the matrix version, maximal rectangle of ones. LeetCode 84 is the standard, and the most-asked hard stack problem.

**The idea:** for each bar, the biggest rectangle that uses its full height stretches left and right until it hits the first shorter bar on each side. That is two "nearest smaller" questions per bar, and one increasing stack answers both. When bar `i` pops bar `k`, bar `i` is the first shorter bar to the right of `k`. The new top of the stack is the nearest shorter bar to the left. So the width is `i - top - 1`, and the area is `h[k]` times that width. A zero-height sentinel bar at the end flushes everything still on the stack.

This template adds the sentinel, then computes each rectangle at pop time.

```python
def largest_rectangle(heights):
    heights = heights + [0]                      # sentinel flushes the stack
    stack, best = [], 0
    for i, h in enumerate(heights):
        while stack and h < heights[stack[-1]]:
            k = stack.pop()
            left = stack[-1] if stack else -1    # empty stack: wall at -1
            width = i - left - 1
            best = max(best, heights[k] * width)
        stack.append(i)
    return best
```

The key lines: `left = stack[-1] if stack else -1` handles the case where `k` was the shortest bar so far, so its rectangle reaches all the way to the left edge. `width = i - left - 1` is the boundary arithmetic where live coding usually collapses.

**Dry run.** Heights `2, 1, 5, 6, 2, 3`. Index 0, height 2, is pushed. Index 1, height 1, pops index 0: the stack is now empty, so left is minus one, the width is 1, and the area is 2. Push index 1. Indices 2 and 3, heights 5 and 6, are pushed. Index 4, height 2, pops index 3: left is 2, width 1, area 6. It pops index 2: left is 1, width 2, area 10. Push index 4. Index 5, height 3, is pushed. The sentinel at index 6 pops index 5 (width 1, area 3), then index 4 (left is 1, width 4, area 8), then index 1 (empty stack, width 6, area 6). The best is 10: height 5 across bars 2 and 3.

This one problem, really understood, unlocks maximal rectangle in a matrix (run the histogram on each row) and about half of the "hard" stack questions.

### The shared skeleton

Both patterns sweep a sorted or streaming order and **evict anything that can no longer influence a future answer**. For intervals, that means the intervals swallowed by the current block. For the stack, it means the dominated entries. The same eviction discipline is the deque trick in [sliding-window](sliding_window.md). One idea, three costumes.

## Opinions worth having

For intervals, announce your sort key and the reason before you write code. Start-sort for merging, because it makes overlaps adjacent. End-sort for selection, because of the greedy exchange. Event-sort for capacity. Choosing the sort is the solution; the sweep is just typing.

Never brute-force "next greater" in an interview, even if n is small. The monotonic stack is the point of the question. The opposite mistake matters too: don't force a stack onto problems that are really prefix sums or windows. The trigger is "nearest or next, relative to each position", not just "it's an array question".

Learn Largest Rectangle to fluency, not familiarity. It is the most-asked hard-tier stack problem, and its boundary arithmetic, `i - top - 1`, is exactly where live coding falls apart. Drill the pop handler until it is reflex.

Tie handling is where interval solutions silently diverge. Decide out loud whether `[1,2]` and `[2,3]` overlap. For bookings, usually not. For merging points, usually yes. Then encode it in the comparison, `<` versus `<=`, and in the ends-before-starts event order. Stating the tie rule without being asked reads senior.

Imagine it's 2 a.m. and the capacity report says the office needs 40 meeting rooms when it has 30, yet nobody felt a shortage that day. The cause is almost always the tie rule: starts processed before ends at the same timestamp, so every back-to-back meeting counts as a clash. One comparison flips the answer.

## Interview questions

**Merge Intervals. And why sort first?**
Sorting makes overlaps adjacent, so one linear sweep with a max-extend is enough. Without sorting you'd compare all pairs. It's O(n log n) overall, and you emit merged blocks as you go.

**Minimum meeting rooms.**
Use the event sweep or the heap of end times; both find peak concurrency. State the ends-before-starts tie rule. If the follow-up is "return each meeting's room", switch to a heap of `(end, room_id)` pairs. Know that pivot.

**Erase overlapping intervals, or the maximum non-overlapping set.**
Sort by end and greedily keep the earliest-ending interval, backed by the one-sentence exchange argument. Interviewers specifically ask "why not sort by start?", so have the `[1,100]`, `[2,3]`, `[4,5]` counterexample ready.

**Daily Temperatures. Can you beat O(n²)?**
Yes, with a monotonic decreasing stack of pending indices. Each element is pushed and popped at most once, so it's O(n) amortized. Narrate each pop as "this index just met its answer".

**Largest Rectangle in Histogram.**
Nearest smaller on both sides, found with an increasing stack, with the area computed at pop time and a sentinel to flush the stack. If asked to extend it, the matrix version runs the histogram on each row.

## Practice rep

Sixty minutes, pass or fail, timed, no notes. Five problems in order: 56 Merge Intervals in 12 minutes, then 435 Non-overlapping Intervals in 12 minutes, then 253 Meeting Rooms II in 12 minutes, then 739 Daily Temperatures in 10 minutes, then 84 Largest Rectangle in 14 minutes. If 253 is premium-locked, use GeeksforGeeks' "minimum platforms", which is the same problem.

**Pass:** at least four of the five accepted within their boxes, and one of them must be 84. 435 solved with end-sort, with the "why" written as a comment. 739's complexity argued as O(n) amortized in a comment. The tie rule stated in 253.

**Fail:** 435 attempted by fumbling with start-sort, 84 abandoned at the width arithmetic, or any nested-loop O(n²) solution submitted where the pattern applies.

## Self-check

1. Merging `[1,10],[2,3],[4,5]`: where exactly does the missing-`max` bug bite, and what wrong output does it produce?
2. Give the counterexample showing start-sort greedy fails for max-non-overlapping selection, and the exchange argument for why end-sort works.
3. In Meeting Rooms II, why must end-events sort before start-events at equal times, and what product decision would flip that?
4. Argue informally that the monotonic stack solution to Daily Temperatures is O(n) despite the while-loop inside the for-loop.
5. In Largest Rectangle, when bar `i` pops index `k`, derive the width formula `i - stack[-1] - 1`. What do the two boundaries mean?

---

<details><summary>Answers</summary>

1. After merging `[2,3]` into `[1,10]`, the naive `cur.end = next.end` sets the end to 3. Then `[4,5]` looks non-overlapping and gets emitted separately, so the output is `[1,3],[4,5]` instead of `[1,10]`. Using `max(cur.end, next.end)` keeps the enclosing interval's reach.
2. `[1,100],[2,3],[4,5]`: start-sort greedy takes `[1,100]` and kills both others, keeping 1. End-sort takes `[2,3]`, then `[4,5]`, keeping 2. Exchange argument: in any optimal solution, replace its earliest-ending pick with the globally earliest-ending interval. It ends no later, so everything after it still fits. So earliest-end-first is never worse.
3. A meeting ending at 10 and another starting at 10 can share a room, so processing the minus-one first keeps the peak count honest. If the product needs turnover time, like cleaning or a buffer, starts would be processed first (or ends get the buffer added), which raises the count. The tie rule encodes a business rule.
4. Charge each while-iteration, which is a pop, to the element being popped, not to `i`. Every element is pushed exactly once and so popped at most once, so total pops are at most n across the entire run. The for-loop does n pushes. Total operations are at most 2n, so it is O(n) amortized.
5. Popping `k` means bar `i` is the **first bar shorter than h[k] to its right**, an exclusive right boundary. The new stack top is the **nearest index with height less than h[k] on the left**, an exclusive left boundary: the stack is increasing, so whatever remains below `k` is shorter. Bars strictly between the two are all at least h[k], so the rectangle of height h[k] spans the open range `(stack[-1], i)` and its width is `i - stack[-1] - 1`. If the stack is empty after the pop, treat the left boundary as -1, so the width is just `i`.

</details>

## Related

- [Sliding window](sliding_window.md): the monotonic deque is the same eviction idea applied to a moving window.
