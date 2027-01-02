# Intervals and the Monotonic Stack

## In one breath

For time ranges, sort first and then sweep once. For "what is the next bigger one," keep a stack of items still waiting and remove each as soon as it gets its answer. Both go through things in order and forget what can no longer matter.

## The problem it solves

A booking service stores a room, a start and an end for every booking. Product asks three things. What are the busy blocks for each room? Which few bookings should we cancel to remove all clashes? How many rooms do we need at the busiest moment?

Comparing every booking with every other takes time proportional to the square of their number. With fifty thousand bookings, that is over a billion comparisons.

The stack family looks different. For each temperature reading, how long until a warmer one? Looking forward from every reading is again quadratic.

## Building the picture

Take meetings from one to three, two to six, eight to ten and nine to twelve, already sorted by start.

Hold the first. The next starts at two, before three ends, so they overlap. Stretch the held block to six. The next starts at eight, after six: a gap. Write down one to six and hold eight to ten. The next starts at nine, before ten, so stretch to twelve. Write that down too.

Because they were sorted by start, anything overlapping the held block comes next in line. We never looked back.

Now temperatures: seventy three, seventy four, seventy five, seventy one, sixty nine, seventy two, seventy six. Walk along, keeping a pile of days still waiting for a warmer one. Each new day first dismisses every waiting day colder than itself, then joins the pile. The pile is always warmest at the bottom and coldest on top, so the newcomer only ever needs to look at the top.

Each method has a sentence that stays true. While merging, everything already written down can never overlap anything still to come. While using the stack, every item in it is still waiting, and they are in order. State the sentence and the code writes itself.

Picture why the stack stays ordered. If a small value sat under a larger one, then anything big enough to free the small one would have to pass the larger one first. So the newcomer removes all it beats before joining, and order is kept.

## The mental model

For intervals, picture a receptionist merging appointment slips. Sort them by start. Hold one block. Each new slip either stretches it or begins after it ends, in which case the block goes in the diary.

For the stack, picture people in a line, each waiting for someone taller to arrive. A newcomer looks at the last person. If taller, that person has their answer and leaves. The newcomer keeps going until facing someone at least as tall, then joins.

The picture breaks in that only people arriving later count. Someone taller who came earlier does not.

The takeaway line is this. Choose the order, then never look back.

## The types, going deeper

### Merging: sort by start

**The signal.** "Merge," "combine," "union of ranges."

```python
def merge(intervals):
    intervals = sorted(intervals)
    out = [list(intervals[0])]
    for start, end in intervals[1:]:
        if start <= out[-1][1]:
            out[-1][1] = max(out[-1][1], end)
        else:
            out.append([start, end])
    return out

assert merge([(1, 10), (2, 3), (4, 5)]) == [[1, 10]]
```

If the next one starts at or before the held end, stretch to the larger end. Otherwise start a new block. It assumes at least one interval.

The word "larger" is essential. With one to ten, then two to three, simply taking the new end shrinks the block to three. Then four to five looks separate, and the answer is wrong.

Sorting costs the most, and the sweep is linear. To insert one interval into an already merged list, you can skip the sort.

### Fewest removals: sort by end

**The signal.** "Remove the fewest," "most that do not overlap."

```python
def removals(intervals):
    kept, last_end = 0, float("-inf")
    for start, end in sorted(intervals, key=lambda x: x[1]):
        if start >= last_end:
            kept += 1
            last_end = end
    return len(intervals) - kept

assert removals([(1, 100), (2, 3), (4, 5)]) == 1
```

Take whichever finishes first, skip all that clash with it and repeat. Here touching ranges do not count as overlapping.

Why by end? The one that finishes first leaves the most room. Take any best solution and swap its first choice for ours: ours ends no later, so everything else still fits. This is called an exchange argument.

And why not by start? With one to a hundred, two to three and four to five, sorting by start takes the long one and blocks both others. Keep that example ready.

### How many at once: sweep the timeline

**The signal.** "Meeting rooms," "peak concurrent," "capacity."

You do not need to know which ones clash, only how many run together. Turn each range into two events: plus one at the start and minus one at the end. Sort by time and keep a running total. Its peak is the answer.

```python
def rooms(intervals):
    events = []
    for start, end in intervals:
        events += [(start, 1), (end, -1)]
    current = best = 0
    for _, change in sorted(events):
        current += change
        best = max(best, current)
    return best

assert rooms([(0, 30), (5, 10), (15, 20)]) == 2
assert rooms([(1, 5), (5, 9)]) == 1
```

At the same instant, the ending sorts before the starting, because minus one is smaller than one. So a meeting ending at five frees the room for one starting at five. If rooms need cleaning time, add it to the end.

A heap of end times gives the same count, and lets you say which room each meeting gets.

### Next greater element

**The signal.** "Next warmer," "next smaller," "how long until."

```python
def days_until_warmer(temps):
    answer = [0] * len(temps)
    waiting = []
    for i, t in enumerate(temps):
        while waiting and t > temps[waiting[-1]]:
            j = waiting.pop()
            answer[j] = i - j
        waiting.append(i)
    return answer

assert days_until_warmer([73, 74, 75, 71, 69, 72, 76]) == [1, 1, 4, 2, 1, 1, 0]
```

The stack holds positions, not values, so we can measure the gap. A newcomer removes every colder day and gives each its answer. Whoever is left at the end never found one, so zero stays.

Follow the sixth day, seventy two. It removes sixty nine and seventy one, then meets seventy five and stops. Nothing below can be colder than seventy five, so there is no need to look.

There is a loop inside a loop, yet it is linear: each position is added once and removed at most once. This is amortised analysis.

Since equal values do not remove each other, the stack never increases from bottom to top. For next smaller, flip the comparison. For the previous greater one, read the top after removing and before adding.

### Largest rectangle in a histogram

For each bar, the widest rectangle of its height stretches until a shorter bar on each side. Keep a stack of rising heights. When a shorter bar arrives, it is the right limit of the bars it removes. The new top of the stack is the left limit.

```python
def largest_rectangle(heights):
    stack, best = [], 0
    for i, h in enumerate(heights + [0]):
        while stack and h < heights[stack[-1]]:
            k = stack.pop()
            left = stack[-1] if stack else -1
            best = max(best, heights[k] * (i - left - 1))
        stack.append(i)
    return best

assert largest_rectangle([2, 1, 5, 6, 2, 3]) == 10
```

The extra zero at the end forces every remaining bar out. The width is the right limit minus the left limit minus one, since neither limit belongs to the rectangle. An empty stack means the rectangle reaches the left edge.

In the example the best is height five across the bars of five and six.

### Hearing the meeting room count

Meetings run from zero to thirty, five to ten and fifteen to twenty. In time order the events are: one starts, then at five another starts, so two are running. At ten one ends, leaving one. At fifteen one starts, back to two. At twenty one ends, and at thirty the last. The peak was two, so two rooms are enough.

### Hearing the histogram

The bars are two, one, five, six, two and three. Push the bar of two. Then one arrives, shorter, so two is removed: it spans one bar, area two. Push one, five and six. Then two arrives. Six is removed, spanning one bar, area six. Five is removed, spanning the two bars of five and six, area ten. Push two and then three. Finally the zero arrives and clears the rest: three with width one, two with width four, area eight, and one across all six, area six. The best is ten.

### Insert and intersect

Two close relatives appear often. To insert a range into a sorted, non overlapping list, copy all that end before it starts, absorb all that touch it by taking the smallest start and largest end and copy the rest. To intersect two lists, walk both with one pointer each. The overlap runs from the later start to the earlier end, if that is not backwards. Then advance whichever ends first.

## In the real world

Calendar free and busy views are merging. Capacity planning, such as peak pods needed, is the sweep. Alert analysis such as "when was latency next worse than this" is the stack.

In a database, overlaps can be prevented at the source. Postgres range types with an exclusion constraint can refuse double bookings, which beats detecting them later.

## Where people get confused

Whether touching ranges overlap is a business rule, not a fact. Say your choice and encode it in the comparison.

Not every array question wants a stack. The signal is "nearest or next, relative to each item."

### When your code gives the wrong answer

Merged blocks that are too short mean the larger end was not taken. Too few meetings kept means you sorted by start. Too many rooms means the tie order is wrong. Temperatures answered with values and not distances means you stored temperatures in the stack. A histogram that misses the last bars means the closing zero is missing.

Test with touching ranges, one range inside another, equal values and a list that only rises. A rising list is where a missing closing step shows.

### Saying it in thirty seconds

"For ranges I choose the sort that matches the question: start to merge, end to select and events to count. For nearest larger or smaller, I keep a stack of unanswered positions, each entering and leaving once."

### Before you move on

Close the page. For each of the three range questions, say the sort key and the reason. Then explain why a loop inside a loop can still be linear. Finally, decide whether a booking ending at noon clashes with one starting at noon in a system you know, and say who should make that decision.

### Spotting it in a question

For ranges, listen for "start and end," "schedule," "booking" or "overlap." Then decide which of the three questions is being asked: combine them, choose among them or count how many at once. That decision picks the sort.

For the stack, listen for "next," "previous," "first greater," "how far until" or "span." A hidden form asks how far a value's influence reaches before something smaller or larger stops it. The histogram is one example, and "sum of minimums of all subarrays" is another.

Say your plan before coding. For ranges, name the sort key, the tie rule and what you carry while sweeping. For the stack, say what it holds, which order it keeps and what a removal means. If you can say "a removal means this item has found its answer," the code is a few lines.

One design note for real systems: if bookings arrive one at a time, sorting everything on each request is wasteful. Keep them in an index ordered by start, or let the database enforce that they cannot overlap, and use the sweep for reports.

### Before you move on

Close the page and take the values three, one and two, asking for the next greater of each. Say each step aloud. Three waits. One waits on top of it. Two arrives, frees one and stops at three. The answers are that three has none, one has two and two has none. If you can narrate that without the code, you have the pattern.

Then say what you would change to ask for the next smaller value instead.

## Questions to sit with

One. Why sort before merging?

Answer: It puts overlapping ranges next to each other, so one pass suffices.

Two. Which sort for choosing the most meetings?

Answer: By end, because finishing early leaves the most room.

Three. The room count is too high.

Answer: Starts are being processed before ends at equal times.

Four. Why is the stack method linear?

Answer: Each item enters once and leaves once at most.

Five. Why store positions?

Answer: Answers are often distances or widths, and values can be read from positions.

Six. In the histogram, what are the two limits?

Answer: The first shorter bar on each side. The rectangle lies strictly between them.

## Practice

**Task one, sixty minutes, timed, no notes.** Merge Intervals in twelve minutes, Non Overlapping Intervals in twelve, Meeting Rooms Two in twelve, Daily Temperatures in ten and Largest Rectangle in fourteen. If the meeting rooms problem is locked, practise "minimum platforms." **Pass:** four of five, including the rectangle. **Fail:** sorting by start for selection, or any quadratic solution.

**Task two, out loud, three minutes.** Give the counterexample and exchange argument. **Pass:** both from memory. **Fail:** you only say "it is greedy."

**Task three, twenty minutes.** Trace the histogram example on paper. **Pass:** every removal, width and area is right. **Fail:** you guess a width.

## Related docs

- [Sliding window](sliding_window.md)
- [Heaps](heaps.md)
- [Prefix sums](prefix_sum.md)

## Sources

- [Range types, PostgreSQL documentation](https://www.postgresql.org/docs/current/rangetypes.html)
- [Merge Intervals, LeetCode](https://leetcode.com/problems/merge-intervals/)
- [Largest Rectangle in Histogram, LeetCode](https://leetcode.com/problems/largest-rectangle-in-histogram/)
