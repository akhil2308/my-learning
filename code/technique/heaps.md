# Heaps and Priority Queues

## In one breath

A heap keeps the smallest item, or the largest, instantly available while items come and go. It does not keep everything sorted, and that is why it is cheap.

## The problem it solves

A scheduler has thousands of jobs and always needs the most urgent one. New jobs arrive constantly. Sorting the whole list after each arrival is wasteful, and scanning it for the smallest each time is slow.

Or you have a stream of millions of latency readings and want the ten slowest. Storing and sorting them all is unnecessary when only ten matter.

You meet heaps in timers, job queues, shortest path algorithms, merging sorted files and "top ten" questions.

## Building the picture

Picture a family tree where every parent is smaller than or equal to its children. The smallest item must then be at the top. Nothing is said about brothers and sisters, or about cousins. This looser rule is the saving.

To add an item, put it at the next free spot at the bottom and let it rise while it is smaller than its parent.

To remove the top, move the last item to the top and let it sink, swapping with the smaller child, until the rule holds.

Both travel one path between top and bottom. Because the tree is filled level by level, it is short: about twenty levels for a million items.

And no links are needed. Store the tree in a list, level by level. The children of the item at position i sit at twice i plus one and twice i plus two.

So looking at the top is instant. Adding and removing take logarithmic time. Turning an unordered list into a heap takes linear time, which is better than adding one at a time.

The sentence that stays true is that no child is smaller than its parent. Every operation may break it at one spot for a moment and then repairs it along one path. Because only one path is touched, the work stays small even when the heap is large.

Try it by ear. The heap holds one, three and two. Add zero at the bottom, below three. It is smaller than its parent, so they swap. It is smaller than one, so swap again. Zero is now on top, and only two swaps happened.

## The mental model

Think of an emergency room. Patients arrive in any order. The desk does not keep a perfect ranking of everyone. It only needs to know who is most urgent now. When that person goes in, the desk works out who is next.

The picture breaks in that a patient's condition can change while waiting. A plain heap cannot reorder an item in the middle.

The takeaway line is this. Only the extreme must be in place.

## The types, going deeper

### The tools in Python

```python
import heapq

nums = [5, 1, 8, 3]
heapq.heapify(nums)
heapq.heappush(nums, 2)
assert heapq.heappop(nums) == 1
assert nums[0] == 2
```

This turns a list into a heap, adds a value and removes the smallest. The first element is always the smallest, so you can look without removing.

Python's heap module gives a smallest first heap. The usual way to get largest first with numbers is to store them negated and negate again on the way out. Recent Python versions also add dedicated largest first functions, but do not rely on them everywhere.

To attach priorities, push pairs of priority and item. Pairs compare by the first part, then the second. If two priorities tie and the items cannot be compared, you get an error. Add a running counter in the middle, which also keeps equal priorities in arrival order.

### Keep the best k

**The signal.** "K largest," "top k," "k closest."

```python
def kth_largest(nums, k):
    heap = nums[:k]
    heapq.heapify(heap)
    for x in nums[k:]:
        if x > heap[0]:
            heapq.heapreplace(heap, x)
    return heap[0]

assert kth_largest([3, 2, 1, 5, 6, 4], 2) == 5
```

Notice the twist: for the k largest, use a smallest first heap of size k. Its top is the weakest of the current winners, the bar a newcomer must beat. A newcomer that beats it replaces it in one operation.

Walk it with k equal to two. Start with three and two; the top is two. One does not beat two. Five does, so two leaves, and the winners are three and five. Six beats three, leaving five and six. Four does not beat five. The top, five, is the second largest.

The time is the number of items times the logarithm of k, and memory is only k. This works on a stream that never fits in memory.

For most frequent items, count first, then keep the best k counts. For closest points, compare squared distances, since a square root does not change the order.

### Merge many sorted lists

Put the first item of each list into the heap. Take the smallest, output it and push the next item from the same list.

```python
def merge_k(lists):
    heap = [(lst[0], i, 0) for i, lst in enumerate(lists) if lst]
    heapq.heapify(heap)
    out = []
    while heap:
        value, which, pos = heapq.heappop(heap)
        out.append(value)
        if pos + 1 < len(lists[which]):
            heapq.heappush(heap, (lists[which][pos + 1], which, pos + 1))
    return out

assert merge_k([[1, 4], [2, 5], [3]]) == [1, 2, 3, 4, 5]
```

The heap holds at most one candidate per list, so each step costs the logarithm of the number of lists. The smallest overall is always among the front items. Merging sorted files during compaction in log structured databases follows the same idea.

The standard library has a merge function that does this lazily.

### Two heaps for a running median

Keep the smaller half in a largest first heap and the larger half in a smallest first heap. Keep their sizes within one of each other. The median is then at the top of the bigger one, or midway between the two tops.

To add a number, push it to one side, move that side's extreme across and then rebalance if the sizes drift. That keeps every small item below every large item.

For one, then five, then two: after one, the median is one. After five, it is three, midway. After two, it is two.

### Rooms and schedules

To find how many meeting rooms are needed, sort meetings by start and keep a heap of end times. If the earliest ending room is free when a meeting starts, reuse it. Otherwise add a room. The largest size reached is the answer.

### Changing priorities and removal

A heap cannot efficiently find an item in the middle. The common trick is lazy deletion: push a new entry, and when you pop one that is out of date, throw it away. Shortest path code does this. The heap grows with stale entries, so watch its size.

### Choosing between tools

If you need everything in order once, sort. If you need the top few, especially from a stream, use a heap. If you need just the kth item once and everything fits in memory, quickselect is linear on average, though it can be quadratic in unlucky cases.

### Hearing a removal

The top is zero and the items below are one, two and three. Remove zero. Take the last item, three, and put it at the top. Its children are one and two. Swap it with the smaller child, one. Now three sits where one was, with nothing below it, so stop. The top is one, which is correct.

Always choose the smaller child. Picking the larger one would put a bigger value above a smaller one and break the rule.

### Hearing the merge

Three lists: one and four, two and five, and three alone. The heap starts with one, two and three. Take one and push four. Take two and push five. Take three, and its list is finished. Take four, then five. The output is one to five, and the heap never held more than three items.

### Fairness in priority queues

A strict priority queue can starve the unimportant. If urgent jobs keep arriving, a low priority one may wait forever. Common fixes are raising an item's priority as it ages, or reserving a share of workers for each level. Mention this when a design question uses a priority queue, because it shows you have run one.

## In the real world

Delayed jobs are often kept ordered by the time they are due, and the worker looks only at the earliest. Redis offers sorted sets that serve a similar purpose across processes, with ordering by score.

Python's asyncio event loop keeps its timers in a heap.

An in memory heap disappears when the process restarts. A durable scheduler keeps the schedule in a database and uses a heap only as a cache.

## Where people get confused

A heap is not sorted. Printing it shows an order that looks nearly random beyond the first item.

The heap data structure has nothing to do with the memory area also called the heap.

And removing items until empty does give sorted order, which is heap sort.

### When your code gives the wrong answer

If the largest comes out where you wanted the smallest, check the negation, and remember to undo it on the way out. If top k returns the k smallest, you used the wrong kind of heap or the wrong comparison. If results change order between equal priorities, add a counter. If the heap keeps growing, you are pushing without ever trimming or discarding stale entries.

Never change an item inside the list directly. That silently breaks the rule, and later removals return the wrong thing.

### Saying it in thirty seconds

"I need repeated access to the extreme of a changing set, so I use a heap: constant time to look, logarithmic to add or remove. For top k I keep a heap of size k whose top is the bar to beat."

### Before you move on

Close the page. Say why the largest k items need a smallest first heap. Then state the cost of each operation and why building from a list is cheaper than pushing one at a time. Finally, describe how you would schedule retries with delays so that the soonest is always found first.

### Spotting it in a question

Listen for "top," "largest," "closest," "soonest," "next to run" or "merge several sorted." Then ask whether the collection changes while you query it. If it is fixed and you need one answer, sorting or selecting may be simpler. If items keep arriving and you keep asking for the extreme, a heap is the natural fit.

Two more signals. A limit such as "using little memory" with a stream points to a heap of fixed size. And "process events in time order, where processing creates new events" points to a heap ordered by time, which is how simulations work.

Say your plan before coding: which kind of heap, what goes in it, how big it may grow and what the top means. For top k, the top is the weakest winner. For merging, it is the smallest front item. For scheduling, it is the next thing due. If you cannot say what the top means, you are not ready to write the code.

Finally, name the limit of your choice. A heap in memory is lost on restart and is not shared between processes, so a real job system needs a durable store behind it.

### Before you move on

Close the page and take a heap holding two, four and three. Say aloud what happens when you add one, and then when you remove the top. Adding puts one below four, swaps them, then swaps with two, so one ends on top. Removing it brings the last item up and lets it sink past the smaller child, leaving two on top. If you can narrate that, you understand the mechanism and not only the library call.

## Questions to sit with

One. Why a smallest first heap for the largest items?

Answer: You need quick access to the weakest winner, so you know whom to replace.

Two. Why is building a heap linear?

Answer: Most items are near the bottom and have little distance to sink.

Three. Your pushes fail when priorities tie.

Answer: Python compares the next element. Add a counter before the item.

Four. Top ten from a billion readings.

Answer: A heap of ten, one pass, constant memory.

Five. How do you cancel a scheduled job?

Answer: Mark it cancelled and skip it when it surfaces.

Six. An interviewer asks heap or sort for k equal to nearly n.

Answer: Sorting is simpler and about as fast.

## Practice

**Task one, twenty five minutes, timed.** K Closest Points to Origin, LeetCode nine hundred and seventy three, without notes. **Pass:** accepted with at most two submissions, a heap never larger than k, no square root, and you state the cost against sorting. **Fail:** you sort everything, or find a negation bug by submitting.

**Task two, later sessions.** Task Scheduler, then Kth Largest in a Stream, then Top K Frequent, then Median from a Data Stream. **Pass:** you name the pattern first. **Fail:** trial and error.

**Task three, forty minutes.** Build a small delayed job runner with cancellation. **Pass:** cancelled jobs never run and stale entries are handled. **Fail:** you rebuild the heap on every cancel.

## Related docs

- [Intervals and monotonic stack](intervals_monotonic_stack.md)
- [Graph search](graphs_bfs_dfs.md)
- [Asynchronous request patterns](../../system-design/requests/async_request_patterns.md)

## Sources

- [heapq, Python documentation](https://docs.python.org/3/library/heapq.html)
- [K Closest Points to Origin, LeetCode](https://leetcode.com/problems/k-closest-points-to-origin/)
- [Find Median from Data Stream, LeetCode](https://leetcode.com/problems/find-median-from-data-stream/)
