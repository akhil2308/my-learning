# Binary Search

Halve the search space with every question, and find any boundary in a handful of steps.

## In plain words

Binary search is the "guess my number" game played well. Someone thinks of a number between one and a thousand, and you always guess the middle. Each answer of "higher" or "lower" throws away half of what's left, so you find the number in about ten guesses instead of up to a thousand. In code, it works on anything where you can ask a yes or no question about the middle and know which half to throw away. The surprising part is that this goes far beyond sorted arrays.

## Why it matters: the problem

Going through items one by one costs time that grows with the size of the input, written order of n. Binary search costs order of log n, because each comparison eliminates half the candidates. For a million items, that's the difference between a million checks and about twenty.

Here's a version from backend work. You're sizing a worker pool for a queue consumer. The question is: what's the smallest number of workers that drains the morning backlog within one hour? You have a simulator that, given a worker count, tells you yes or no. You could try one worker, then two, then three, up to five hundred. Or you can notice something: if forty workers is enough, then forty-one is also enough, and so is every number above it. The answers look like no, no, no, then yes, yes, yes. That's a sorted list of answers, even though nothing is actually sorted, and binary search finds the boundary between them in about nine simulator runs.

That's **the big unlock: binary search is not about sorted arrays, it's about monotonic conditions**. "Monotonic" means the condition only flips once: it's false for a while, then true from some point onwards, and never flips back. If you can write a function `condition(x)` that is false, false, false, then true, true, true across the search space, you can binary search for the boundary. Git bisect works exactly this way, finding the first bad commit. So does finding the right batch size before an out-of-memory error.

## How it works

Most binary search bugs come from juggling small details: whether the loop runs while `left <= right` or `left < right`, and whether you move to `mid + 1` or `mid - 1`. The fix is to memorize one template, "find the first true", and use it for nearly everything.

This function returns the smallest x in the range where the condition is true:

```python
def binary_search(lo, hi, condition):
    """Returns the smallest x in [lo, hi] where condition(x) is True."""
    while lo < hi:
        mid = (lo + hi) // 2
        if condition(mid):
            hi = mid        # mid might be the answer, keep it
        else:
            lo = mid + 1    # mid is definitely not the answer
    return lo
```

Here's the reasoning in words. If the condition is true at `mid`, then `mid` might be the first true, so we keep it by setting `hi` to `mid`. If the condition is false at `mid`, then `mid` and everything to its left are out, so `lo` jumps to `mid + 1`. When `lo` and `hi` meet, that's the boundary.

Let's dry run it on the sorted list one, three, five, seven, nine, eleven, looking for the first index where the value is at least seven. Indexes run from zero to five. First, `lo` is zero and `hi` is five, so `mid` is two, value five. Five is not at least seven, so `lo` becomes three. Next, `mid` is four, value nine, which is at least seven, so `hi` becomes four. Next, `mid` is three, value seven, which is at least seven, so `hi` becomes three. Now `lo` and `hi` are both three, and the loop ends. Index three, value seven. Three steps for six items.

*Pause here: why can't this loop ever run forever?*

Because `mid` is always strictly less than `hi`. Floor division rounds down, so while `lo` is less than `hi`, the middle lands below `hi`. That means setting `hi` to `mid` always shrinks the range, and setting `lo` to `mid + 1` always shrinks it too. The range gets smaller on every pass, so it must end. Mixing in a `lo <= hi` loop or a `hi = mid - 1` line from a different template is how people create infinite loops.

One more property to keep in mind. If the condition is never true anywhere in the range, the template still returns `hi`. So **you always need a "not found" check after the loop** when the answer might not exist.

## The mental model

Picture a long hotel corridor where the rooms switch from "occupied" to "vacant" at some point, and you want the first vacant room. You don't knock on every door. You walk to the middle and knock. If it's vacant, the first vacant room is here or somewhere to your left, so you forget the right side. If it's occupied, the first vacant room is somewhere to your right, so you forget this door and everything left of it.

Here's how it maps. The corridor is the search space from `lo` to `hi`. Knocking is calling `condition(mid)`. "Vacant" is true, and when you get it, you keep the door in play, which is `hi = mid`. "Occupied" is false, and you drop that door too, which is `lo = mid + 1`. The single switch from occupied to vacant is the monotonic property. When the part of the corridor you haven't ruled out is one door wide, you're standing at the answer.

Where the analogy breaks: in a real hotel, occupied and vacant rooms are mixed up randomly. Binary search needs them to switch over exactly once. If your condition can flip back and forth, binary search will confidently give you a wrong answer, and nothing will crash to warn you.

## The patterns, from simple to deep

### Classic: find a target in a sorted array, LeetCode 704

The signal is a sorted input and "find this value" or "return its index". The idea: the condition "value at i is at least the target" is false for everything left of the target and true from the target onwards. That's monotonic, so the template finds the first position that could be the target, and then you check whether it really is.

This wraps the template with that condition, then confirms the match:

```python
def search(nums, target):
    lo = binary_search(0, len(nums) - 1, lambda i: nums[i] >= target)
    return lo if nums[lo] == target else -1
```

The last line is the "not found" check. If the target is missing, `lo` lands where the target would be inserted, and the value there won't match, so we return minus one. One edge case: on an empty list, `nums[lo]` would crash, so guard for an empty input first.

### First and last position, LeetCode 34

The signal is "find the starting and ending position" of a value that may repeat. It's the same template with two conditions. The first position is the smallest i where the value is at least the target. The last position is the smallest i where the value is strictly greater than the target, minus one.

There's one subtle point for the second search. If no value is greater than the target, for example when the target is the last element, you want the answer to be "one past the end", so search over the range zero to `len(nums)` rather than zero to `len(nums) - 1`. That's safe, because `mid` is always below `hi`, so the template never actually reads the index one past the end.

### Binary search on the answer: Koko Eating Bananas, LeetCode 875

The signal is "find the minimum x such that something works", or "minimize the maximum", or "maximize the minimum". The problem: Koko has piles of bananas and `h` hours. Find the minimum eating speed `k`, in bananas per hour, that finishes all piles in time. Each hour she eats from one pile only.

The array isn't sorted. **The answer space is monotonic**: if speed `k` works, every speed above `k` also works. So you binary search over candidate speeds, and your condition is "can she finish at this speed?"

This code defines that check and searches speeds from one up to the largest pile:

```python
import math

def min_eating_speed(piles, h):
    def can_finish(k):
        return sum(math.ceil(p / k) for p in piles) <= h

    lo, hi = 1, max(piles)
    while lo < hi:
        mid = (lo + hi) // 2
        if can_finish(mid):
            hi = mid
        else:
            lo = mid + 1
    return lo
```

`can_finish` adds up the hours for each pile, which is the pile size divided by the speed, rounded up, because a partly eaten pile still takes a whole hour. The upper bound is the largest pile, since at that speed every pile takes exactly one hour, and going faster can't help. The loop is the same template written inline.

Dry run with piles three, six, seven, eleven and eight hours. The range is one to eleven. Speed six: the hours are one, one, two and two, so six in total, which fits, so `hi` becomes six. Speed three: the hours are one, two, three and four, ten in total, too slow, so `lo` becomes four. Speed five: one, two, two and three, which is eight, fits, so `hi` becomes five. Speed four: one, two, two and three, which is also eight, fits, so `hi` becomes four. Now `lo` and `hi` are both four. The answer is four.

"Minimize the maximum" and "maximize the minimum" problems are almost always this pattern: Split Array Largest Sum, Capacity to Ship Packages Within D Days, and so on.

*Pause here: how do you prove to an interviewer that the condition is monotonic?*

Say it in one sentence of real-world logic: "eating faster never makes her finish later, so once a speed works, every faster speed works too." If you can't make a sentence like that, you don't have a monotonic condition, and binary search is the wrong tool.

### Rotated sorted array, LeetCode 33

The signal is "a sorted array rotated at an unknown pivot", such as four, five, six, seven, zero, one, two. The idea: at every `mid`, at least one half is properly sorted. Check which half is sorted, check whether the target lies inside that half's range, and throw away the other half accordingly.

This is the one place where an exact-match loop is clearer than the first-true template, because you can stop as soon as `mid` hits the target:

```python
def search_rotated(nums, target):
    lo, hi = 0, len(nums) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if nums[mid] == target:
            return mid
        if nums[lo] <= nums[mid]:            # left half is sorted
            if nums[lo] <= target < nums[mid]:
                hi = mid - 1
            else:
                lo = mid + 1
        else:                                # right half is sorted
            if nums[mid] < target <= nums[hi]:
                lo = mid + 1
            else:
                hi = mid - 1
    return -1
```

The comparison of the value at `lo` against the value at `mid` tells you whether the left half is in order. If it is, and the target sits between them, search left; otherwise search right. The mirror logic handles a sorted right half. Treat this as its own memorized shape, and don't mix its `lo <= hi` style with the first-true template.

### Peak finding, LeetCode 162

The signal is "find any peak element", meaning one larger than its neighbours. The condition can be local, "the value at i is greater than the value at i plus one", and it still works, because it's monotonic enough: if you're on a downward slope, a peak exists at or to your left. You can call the template directly as `binary_search(0, len(nums) - 1, lambda i: nums[i] > nums[i + 1])`. The index `i + 1` never runs off the end, again because `mid` stays below `hi`.

### The hard end: Median of Two Sorted Arrays, LeetCode 4

This is binary search on a partition point rather than a value: you search for where to cut the shorter array so that the left halves of both arrays together hold exactly half the elements, all no bigger than the right halves. Save it until the Medium problems feel automatic.

## Pitfalls and cost

The common pitfalls are three. First, off-by-one errors in the boundaries, and the cure is to use the single template above every time. Second, computing the middle as `(lo + hi) // 2` can overflow in languages with fixed-size integers, like Java or C plus plus, so there you write `lo + (hi - lo) / 2`; Python's integers don't overflow, so it doesn't matter in Python. Third, forgetting the "not found" check after the loop.

On cost: time is order of log n for a plain search. For search on the answer, it's order of n times log of the answer range, because each of the log-many steps runs a check that walks the whole input. Space is constant.

Imagine it's a quiet Sunday and a capacity-planning script you wrote has been running for an hour, when it normally finishes in seconds. The cause is a loop that mixed `lo <= hi` with `hi = mid`. When `lo` and `hi` became equal and the condition was true, `mid` equalled `hi`, nothing moved, and it spun forever. One template, used every time, makes that class of bug go away.

## Practice rep

Timed warmup, 25 minutes, pass or fail. One problem, one timer, no notes: **LeetCode 875, Koko Eating Bananas, Medium, 25 minutes.** This is search on the answer, the variant interviews actually test. The array you're searching is imaginary: candidate speeds from one to the largest pile, with a monotonic feasibility check that the hours at a given speed are at most `h`.

**Pass:** accepted within 25 minutes, with two submissions or fewer, using the one template from this doc, meaning `lo < hi` and `hi = mid` when feasible, and you can say out loud what makes the predicate monotonic.

**Fail:** the timer expires, you get an infinite loop from mixing templates, or the rounded-up division is hand-rolled wrong. Use either `-(-p // speed)` or `math.ceil`; pick one and know it.

Rotation for the next warmup cycles: 33, then 162, then 34, then 4. Number 4 is Hard, so allow 35 minutes, and only once the Mediums are clean.

## Related LeetCode problems

- Binary Search, number 704, Easy.
- Find First and Last Position of Element in Sorted Array, number 34, Medium.
- Search in Rotated Sorted Array, number 33, Medium.
- Koko Eating Bananas, number 875, Medium.
- Find Peak Element, number 162, Medium.
- Median of Two Sorted Arrays, number 4, Hard.
- Split Array Largest Sum, number 410, Hard.
