# Sliding Window

Stop recomputing every subarray from scratch: slide a window forward, add what enters, remove what leaves.

## In plain words

Many problems ask about a stretch of consecutive items: the best five days in a row, the shortest run of numbers that reaches a target, the longest piece of text with no repeated letter. The slow way is to look at every possible stretch separately. The sliding window way is to look at one stretch, then nudge it forward by one item. Instead of recalculating everything, you add the item that just came in and remove the item that just fell out. Sometimes the window keeps a fixed size, and sometimes it stretches and shrinks as it goes.

## Why it matters: the problem

Think about the rate limiter in front of one of your FastAPI services, backed by Redis. The rule is "at most 100 requests per user in any 60-second span". The naive check, on every request, counts all of that user's requests in the last 60 seconds from scratch. Under load, that is a lot of repeated counting for answers that barely changed since the previous request. A sliding window keeps a running count: requests entering the span add one, requests aging out subtract one.

Or think of a LangGraph agent trimming conversation history to fit a context budget. You want the longest run of recent messages whose token counts fit under the limit. Checking every possible run is quadratic. A window that grows from the newest messages and shrinks when it overflows does it in one pass.

That's the core of it: if you are repeatedly solving for every subrange, like every subarray or substring, recalculating each one is slow. **The sliding window reuses the previous window's work.** It turns O(n·k) or O(n²) into O(n).

## How it works

Let's follow the simplest example. Find the maximum sum of any three consecutive numbers in `1, 3, 5, 2, 8, 1, 5`. The answer will be 15, from `5, 2, 8`.

Start with the first three numbers, `1, 3, 5`. Their sum is 9. Now slide the window one step to the right. The 1 falls out the left side and the 2 comes in on the right. The new sum is 9 minus 1 plus 2, which is 10. Slide again: the 3 leaves and the 8 arrives, so 10 minus 3 plus 8 is 15. Slide again: the 5 leaves and the 1 arrives, so 15 minus 5 plus 1 is 11. One last slide: the 2 leaves and the 5 arrives, so 11 minus 2 plus 5 is 14. The largest sum we saw was 15.

Each slide cost one addition and one subtraction, no matter how wide the window is. Here's the same thing as a picture of each window:

```
Window 1: [1, 3, 5] => Sum = 9
Window 2: [3, 5, 2] => Sum = 10
Window 3: [5, 2, 8] => Sum = 15
Window 4: [2, 8, 1] => Sum = 11
Window 5: [8, 1, 5] => Sum = 14
```

Every sliding window solution follows the same four steps. First, define what the window is: a contiguous stretch of the array or string. Second, start small, usually at the beginning. Third, expand or slide it, shrinking it when the problem's condition demands. Fourth, reuse the previous calculation instead of starting over. **The state you carry along**, a sum, a set, or a map of counts, is what makes the reuse possible.

## The mental model

Picture **a caterpillar crawling along a branch**. Its head is the right pointer and its tail is the left pointer. Whatever is under its body is the current window. Its belly holds a summary of what it has eaten, like a running total or a tally of letters. When the head moves forward, a new leaf goes into the belly. When the tail moves forward, a leaf comes back out. A fixed-size window is a caterpillar that never changes length: head and tail always move together. A variable-size window is a caterpillar that stretches its head forward until something is true, then pulls its tail in until it isn't.

The analogy holds up well in one important way: the caterpillar never crawls backwards, and neither does the window. Each pointer moves across the array at most once, so the total work is linear.

Where it breaks: a caterpillar doesn't need a rule to decide when to pull its tail in. The algorithm does, and that rule only works if **growing the window always pushes the condition in one direction**. A sum of non-negative numbers only grows as the window grows. Add negative numbers and that stops being true, so the shrinking rule can make the wrong call. That is the moment to switch to [prefix sums](prefix_sum.md).

## The patterns, from simple to deep

### 1. Fixed-size window

**The signal:** the problem gives you a size. "Every subarray of length k", "the best k consecutive days", "an anagram of this pattern", which is a window the length of the pattern.

**The idea:** compute the first window, then slide: add the entering element, subtract the leaving one, update the best. Every window costs O(1).

This template finds the maximum sum of any k consecutive elements.

```python
def max_sum_k(nums, k):
    window = sum(nums[:k])
    best = window
    for i in range(k, len(nums)):
        window += nums[i] - nums[i - k]   # add the new one, drop the old one
        best = max(best, window)
    return best
```

The key line is `window += nums[i] - nums[i - k]`. The element at `i` enters, and the element exactly k positions back leaves.

The dry run is the one from "How it works": windows of 9, 10, 15, 11 and 14, and the answer is 15.

### 2. Variable-size window: the shortest valid stretch

**The signal:** "the smallest subarray with sum at least s", "the minimum window that contains all of these characters". Minimum Size Subarray Sum, LeetCode 209, is the standard.

**The idea:** grow the window with the right pointer until it becomes valid. Then, while it stays valid, record its length and shrink it from the left, trying to find something shorter. When it stops being valid, go back to growing.

This template finds the length of the shortest subarray whose sum is at least the target.

```python
def min_sub_array_len(target, nums):
    left, total, best = 0, 0, float("inf")
    for right, x in enumerate(nums):
        total += x                         # grow from the right
        while total >= target:             # valid: try to shrink
            best = min(best, right - left + 1)
            total -= nums[left]
            left += 1
    return 0 if best == float("inf") else best
```

The key lines: the `for` loop moves the head, and the inner `while` moves the tail only while the window is still valid. The length is recorded before each shrink, because the window is valid at that moment.

**Dry run.** The numbers are `2, 3, 1, 2, 4, 3` and the target is 7. The answer will be 2, from `4, 3`. Start empty. Add 2, sum 2, too small. Add 3, sum 5, still too small. Add 1, sum 6, still too small. Add 2, sum 8. Valid, so record length 4. Shrink: drop the 2, sum 6, no longer valid. Add 4, sum 10. Valid, record length 4 again. Shrink: drop the 3, sum 7, still valid, record length 3. Shrink: drop the 1, sum 6, not valid. Add 3, sum 9. Valid, record length 3. Shrink: drop the 2, sum 7, still valid, record length 2. Shrink: drop the 4, sum 3, not valid. We have reached the end. The shortest valid window was `4, 3`, length 2.

```
Expand: [2] => Sum = 2
Expand: [2, 3] => Sum = 5
Expand: [2, 3, 1] => Sum = 6
Expand: [2, 3, 1, 2] => Sum = 8 (valid, length 4)
Shrink: [3, 1, 2] => Sum = 6
Expand: [3, 1, 2, 4] => Sum = 10 (valid, length 4)
Shrink: [1, 2, 4] => Sum = 7 (valid, length 3)
Shrink: [2, 4] => Sum = 6
Expand: [2, 4, 3] => Sum = 9 (valid, length 3)
Shrink: [4, 3] => Sum = 7 (valid, length 2)
Shrink: [3] => Sum = 3
```

Output: the smallest subarray is `[4, 3]`, size 2.

*Pause here: there's a while loop inside a for loop. Why is this still O(n)?*

Because `left` only ever moves forward, and it can't pass `right`. Across the whole run, the left pointer moves at most n times in total, not n times per step. So the work is at most 2n moves.

### 3. Variable-size window: the longest valid stretch

**The signal:** "the longest substring without repeating characters", "the longest subarray with at most k distinct values", "the longest run with at most k zeros flipped". Longest Substring Without Repeating Characters, LeetCode 3, is the standard.

**The idea:** this is the mirror image of the previous pattern. Grow the window to the right. When it becomes invalid, shrink from the left until it's valid again. Record the length while it's valid. A set or a map of counts holds the state.

This template finds the longest substring with no repeated characters.

```python
def length_of_longest_substring(s):
    seen = set()
    left = best = 0
    for right, ch in enumerate(s):
        while ch in seen:              # invalid: shrink until ch is gone
            seen.remove(s[left])
            left += 1
        seen.add(ch)
        best = max(best, right - left + 1)
    return best
```

The key lines: the `while ch in seen` loop drops characters from the left until the new character is no longer a duplicate. Then the window is valid again and its length is a candidate.

**Dry run.** The input is `"abcabcbb"`, and the answer is 3, from `"abc"`. Add a, then b, then c: the window `"abc"` is valid, length 3. The next character is another a, a duplicate. Shrink from the left, dropping the first a, and the window becomes `"bca"`, valid again, still length 3. Repeat for the remaining characters, and nothing longer than 3 ever appears.

```
Expand: "a" => Valid
Expand: "ab" => Valid
Expand: "abc" => Valid
Expand: "abca" => Invalid (duplicate 'a')
Shrink: "bca" => Valid
```

Output: the longest substring is `"abc"`, length 3.

*Pause here: notice the difference from the previous pattern. When do you record the answer?*

For "shortest valid", you record inside the shrinking loop, while the window is still valid. For "longest valid", you shrink until valid first, then record after. Mixing those two up is the most common bug in this family.

### 4. Sliding window maximum: the monotonic deque

**The signal:** "the maximum, or minimum, of every window of size k". Sliding Window Maximum, LeetCode 239, is the standard.

**The idea:** a running sum can't tell you the maximum, because when the maximum leaves the window you don't know what the next one is. So keep a **deque**, a double-ended queue you can push and pop at both ends, holding indices whose values decrease from front to back. When a new element arrives, pop smaller elements off the back, because they can never be the maximum again while the newcomer is in the window. Pop the front if it has slid out of the window. The front is always the current maximum. This is the same "evict anything that can never matter again" idea as the monotonic stack in [intervals and monotonic stack](intervals_monotonic_stack.md).

```python
from collections import deque

def max_sliding_window(nums, k):
    dq, out = deque(), []
    for i, x in enumerate(nums):
        while dq and nums[dq[-1]] <= x:   # smaller ones can never win now
            dq.pop()
        dq.append(i)
        if dq[0] <= i - k:                # front slid out of the window
            dq.popleft()
        if i >= k - 1:
            out.append(nums[dq[0]])
    return out
```

The key lines: the `while` loop evicts dominated elements from the back, and the `popleft` removes the front once it is outside the window. Each index enters and leaves the deque at most once, so the whole thing is O(n).

## Key insights

Three ideas carry every sliding window problem. First, **reuse results**: never recompute a window from scratch; update only the part that changed. Second, **manipulate the window deliberately**: decide whether the size is fixed or variable, and for variable windows, whether you're looking for the shortest valid or the longest valid stretch. Third, **pick the right state**: a running number for sums, a set for uniqueness, a map of counts for "at most k distinct" or anagram problems, a deque for maximums.

Imagine it's 2 a.m. and a client got 200 requests through your "100 per minute" rate limiter in about a second. The limiter used fixed, calendar-aligned windows: 100 requests at 11:59:59 counted toward one minute, and 100 more at 12:00:00 counted toward the next. A true sliding window, counting the last 60 seconds from each request, would have rejected the second burst. That boundary burst is the practical reason sliding windows exist in production rate limiters.

## Practice rep

A timed warmup: twenty-five minutes, pass or fail. One problem, one timer, no notes: **424 Longest Repeating Character Replacement**, medium.

The trap this rep exists to catch: the window never needs to shrink below its best size. The check `if window_len - max_freq > k` slides the window forward by one; it doesn't shrink it. If you wrote a while-loop shrink and it still passed, you don't understand why it passed, and that counts as a fail.

**Pass:** accepted on LeetCode within 25 minutes, with at most two submissions, and you can state in one sentence why the non-shrinking window is still correct.

**Fail:** the timer expires, you needed three or more submissions, or you can't explain the max_freq trick without re-reading the editorial.

Rotation for the next warmup cycles, same rules: 3, then 567, then 209, then 1004. All from [leveling-system.json](../../leveling-system.json), Level 2.
