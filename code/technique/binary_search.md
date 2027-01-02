# Binary Search

## In one breath

Ask a yes or no question about the middle, throw away the half that cannot hold the answer and repeat. It works on any question whose answer switches from no to yes exactly once, not only on sorted lists.

## The problem it solves

Checking items one by one takes time that grows with the number of items. A million items can mean a million checks. Halving takes about twenty.

The less obvious use is bigger. You are sizing a pool of workers for a queue. What is the smallest number that clears the morning backlog within an hour? You have a simulator that answers yes or no for a given number. You could try one, then two, then three, up to five hundred. But if forty workers are enough, then forty one are enough too. The answers look like no, no, no, yes, yes, yes. That is a sorted sequence, even though nothing was sorted, and you can find the boundary in about nine runs.

Finding the first bad commit with git bisect works the same way.

## Building the picture

Think of a number guessing game from one to a thousand. You guess the middle, hear "higher" or "lower" and drop half. Ten guesses are enough.

Now replace "higher or lower" with any question of the form "is this one big enough?" Lay the candidates in a row. To the left the answer is no. From some point onwards it is yes. We want the first yes.

Check the middle. If it says yes, the first yes is here or to the left, so keep the middle and drop everything to its right. If it says no, the first yes is to the right, so drop the middle and everything to its left.

Keep two markers around the part still possible. When they meet, that is the answer.

The property that makes this safe has a name: the condition is monotonic. It changes once and never changes back. If it flickers, binary search will confidently return nonsense, and nothing will crash to warn you.

One sentence stays true the whole way through: if there is a first yes, it lies between the two markers, including them. At the start they cover every candidate. When the middle says yes, moving the upper marker there keeps a yes inside the range. When it says no, moving the lower marker past it discards only noes. So the sentence survives every step, and when one candidate remains, that is it. This is called an invariant, and saying it aloud is the best defence against boundary bugs.

## The mental model

Picture a long hotel corridor where every room up to some point is occupied and every room after it is vacant. You want the first vacant room.

You do not knock on every door. You knock in the middle. Vacant? The first vacant one is this door or an earlier one. Occupied? It is later, and you can forget this door and all before it.

The picture breaks because real hotels mix occupied and vacant rooms randomly. Then halving is useless.

The takeaway line is this. Find the single switch from no to yes.

## The types, going deeper

### One template to remember

Most bugs come from mixing styles: whether the loop runs while the markers are apart or until they cross, and whether you step past the middle. Learn one form, "find the first yes," and use it nearly everywhere.

```python
def first_true(lo, hi, condition):
    while lo < hi:
        mid = (lo + hi) // 2
        if condition(mid):
            hi = mid          # mid may be the answer, keep it
        else:
            lo = mid + 1      # mid is not the answer, drop it
    return lo

values = [1, 3, 5, 7, 9, 11]
assert first_true(0, len(values) - 1, lambda i: values[i] >= 7) == 3
```

Said aloud: while more than one candidate remains, look at the middle. If it passes, move the upper marker onto it. If it fails, move the lower marker just past it.

Walk through the assertion. The list is one, three, five, seven, nine, eleven, and we want the first value of at least seven. The markers are at positions zero and five. The middle is two, value five, too small, so the lower marker goes to three. The middle is now four, value nine, which passes, so the upper marker goes to four. The middle is three, value seven, which passes. Both markers are at three. Done in three steps.

Why can it not loop forever? The division rounds down, so the middle is always below the upper marker. Moving the upper marker to the middle shrinks the range, and moving the lower marker past the middle shrinks it too.

One warning. If the condition is never true, the template still returns the upper end. When the answer might not exist, check it after the loop.

### Find a value

The condition is "the value here is at least the target." That finds the first place the target could be. Then confirm it is really there.

```python
def search(nums, target):
    if not nums:
        return -1
    i = first_true(0, len(nums) - 1, lambda i: nums[i] >= target)
    return i if nums[i] == target else -1

assert search([1, 3, 5], 5) == 2 and search([1, 3, 5], 4) == -1
```

Python also has this built in, as bisect left.

### First and last of a repeated value

The first position is the first value at least the target. The last is one before the first value strictly greater. For that second search, let the upper end be one past the last position, so a target at the very end works. The template never reads that extra position, because the middle stays below the upper marker.

### Search on the answer

**The signal.** "Minimum value such that," "minimise the maximum," "maximise the minimum."

The classic: Koko has piles of bananas and a number of hours. Each hour she eats from one pile at a fixed speed. Find the slowest speed that finishes in time.

```python
import math

def min_speed(piles, hours):
    def fast_enough(speed):
        return sum(math.ceil(p / speed) for p in piles) <= hours
    return first_true(1, max(piles), fast_enough)

assert min_speed([3, 6, 7, 11], 8) == 4
```

No list is sorted here. The candidate speeds are the row, and the question is "can she finish at this speed?" The hours for one pile are the pile divided by the speed, rounded up, because a part eaten pile still costs an hour. The top speed is the largest pile, since going faster cannot help.

Walk it. Speeds run from one to eleven. Six takes six hours, which fits, so the upper marker moves to six. Three takes ten hours, too slow, so the lower moves to four. Five takes eight, which fits. Four also takes eight. The answer is four.

Say the reason aloud: eating faster never makes her later, so once a speed works, all faster ones work. If you cannot make a sentence like that, do not use binary search.

The cost is the range's logarithm times the cost of one check.

### Rotated sorted list

A sorted list has been cut and the pieces swapped, such as four, five, six, seven, zero, one, two. At any middle, at least one half is still in order. Find which, ask whether the target lies inside that half's range and keep that half if so, otherwise the other.

```python
def search_rotated(nums, target):
    lo, hi = 0, len(nums) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        if nums[mid] == target:
            return mid
        if nums[lo] <= nums[mid]:
            if nums[lo] <= target < nums[mid]:
                hi = mid - 1
            else:
                lo = mid + 1
        elif nums[mid] < target <= nums[hi]:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1

assert search_rotated([4, 5, 6, 7, 0, 1, 2], 0) == 4
```

This uses the other style, because you can stop as soon as the middle hits. Keep it as its own shape and do not mix its lines with the first template. It assumes no repeated values.

### Find a peak

You want any item larger than its neighbours. Ask at the middle, "is this larger than the next one?" If yes, a peak is here or to the left. If no, you are climbing, so a peak lies to the right. The answers need not be sorted overall. It is enough that each answer tells you a side that surely holds a peak.

### Hearing the rotated search

Take four, five, six, seven, zero, one, two and look for zero. The markers sit at the two ends and the middle holds seven. Is the left half in order? Four is not more than seven, so yes. Does zero lie between four and seven? No. So discard the left half and the middle.

Now the range holds zero, one, two, with one in the middle. The left half, zero to one, is in order. Zero is at least zero and below one, so keep the left. One item remains, it is zero and we return its position. Each step asked two things: which side is tidy, and is my target inside it.

### Why halving is so powerful

Every step removes half. Ten steps handle about a thousand candidates, twenty about a million and thirty about a billion. So even a huge range of answers needs only a few dozen checks. That is why search on the answer is affordable even when each check walks the whole input.

### Choosing the limits

The lower limit should be the smallest candidate that could possibly be right, and the upper one a value certain to work. Too narrow and you miss the answer. Too wide costs almost nothing, perhaps a few extra steps. So be generous, and avoid values that break the check, such as a speed of zero, which would divide by zero.

## In the real world

Capacity questions are the natural home: the smallest instance count that meets a latency target, or the largest batch size that does not run out of memory. Each probe may be an expensive load test, so nine probes beat five hundred.

Real measurements are noisy. If a run near the boundary can pass once and fail once, the condition is not cleanly monotonic. Repeat the probe and leave some headroom.

## Where people get confused

The input need not be sorted. The answers must switch once.

In languages with fixed size numbers, adding the two markers can overflow, so they compute the middle as the lower plus half the gap. Python numbers do not overflow.

### When your code gives the wrong answer

An endless loop means a step did not shrink the range. An answer one too high or one too low usually means the middle was dropped when it should have been kept, or the reverse. A crash on a position past the end means the upper limit and the condition disagree about what is valid. A wrong answer with no crash is often a condition that is not monotonic.

Test with one item, two items, a target smaller than everything and one larger than everything. Two items catches most loop mistakes, because that is where rounding matters.

### Saying it in thirty seconds

"The condition is false then true across the candidates. I keep the middle when it is true and drop it when false, until one candidate remains. That takes logarithmically many checks, and I verify the result if an answer might not exist."

### Before you move on

Close the page. Say the two update rules and why each shrinks the range. Then invent a search on the answer from your own work, such as the smallest connection pool that keeps waiting under a target. Name the candidates, the check and why more never makes it worse. If more can make it worse, as with too many database connections, say so, because then the method does not apply directly.

One last habit. Before running, predict the positions of the two markers after the first two steps. A wrong prediction shows exactly which rule you have not absorbed yet.

## Questions to sit with

One. What does it mean for a condition to be monotonic?

Answer: Along the ordered candidates it changes at most once, from no to yes, and never back.

Two. Your loop never ends.

Answer: You probably mixed styles, such as moving the upper marker to the middle while allowing the markers to be equal.

Three. How do you justify the upper limit when searching on the answer?

Answer: Name a value that certainly works, such as the largest pile, and a value below which nothing is possible.

Four. The target is larger than everything.

Answer: The template lands on the last position, so the equality check after it must reject it.

Five. Why find a boundary instead of an exact match?

Answer: A boundary works with repeats, missing values and search on the answer, so one form covers them all.

Six. An interviewer asks the cost of Koko.

Answer: The number of piles times the logarithm of the largest pile. Extra memory is constant.

## Practice

**Task one, twenty five minutes, timed.** Koko Eating Bananas, LeetCode eight hundred and seventy five, without notes. **Pass:** accepted with at most two submissions, using the single template, and you say why the condition is monotonic. **Fail:** time runs out, an endless loop or a rounding bug found by submitting.

**Task two, later sessions.** Search in a rotated list, then find a peak, then first and last position. **Pass:** each from memory. **Fail:** trial and error on the boundaries.

**Task three, out loud, two minutes.** Explain search on the answer with a system example. **Pass:** you name the candidates, the check and why it switches once. **Fail:** you only describe sorted lists.

## Related docs

- [Two pointers](two_pointers.md)
- [Sliding window](sliding_window.md)
- [Capacity estimation](../../system-design/resilience/capacity_estimation.md)

## Sources

- [bisect, Python documentation](https://docs.python.org/3/library/bisect.html)
- [Koko Eating Bananas, LeetCode](https://leetcode.com/problems/koko-eating-bananas/)
- [Search in Rotated Sorted Array, LeetCode](https://leetcode.com/problems/search-in-rotated-sorted-array/)
