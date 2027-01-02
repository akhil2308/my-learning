# Sliding Window

## In one breath

Look at a contiguous stretch of data, and move it along by noting only what comes in and what goes out. Both edges only move forward, so the whole pass is linear.

## The problem it solves

You have request counts per minute for a month and want the busiest hour. The obvious way adds sixty numbers for every starting minute. That is millions of additions.

Almost all are repeats. The hour starting at minute ten and the one starting at minute eleven share fifty nine minutes. So when the window moves, subtract the minute that left and add the one that arrived. Two operations instead of sixty.

You meet this in interviews about the longest or shortest piece of a string, in rate limiting, in moving averages and alerts and in stream processing.

## Building the picture

Put a left marker and a right marker on the data. Everything between them, including both, is the window.

Keep a small notebook about the window: a total, a count of each letter or a count of zeroes. The notebook must be cheap to update when one item enters or leaves.

Each step, move the right marker and record the new item. Then ask a question. In a fixed size problem: is the window too big? In a variable one: is it still valid? If not, move the left marker forward, erasing items, until the answer is yes. Then compare with the best so far.

There is often a loop inside a loop, which looks quadratic. It is not. The right marker moves n times in total. The left only moves forward and cannot pass the right, so it also moves at most n times. Total work is at most twice n.

Hold on to that: both markers only go forward.

The sentence that stays true is about the notebook: it always describes exactly what is inside the window. Every time a marker moves, update the notebook in the same breath. Most bugs in this pattern are a moment where the two disagree.

Take a tiny example. The numbers are four, two, one and five, and the window holds three. The first window totals seven. Slide once: four leaves and five arrives, so the total is eight. The busiest window is the second, found with one subtraction and one addition.

## The mental model

Picture a train window looking at a row of houses. One new house appears on one side as one disappears on the other. You do not recount the ones still in view.

For the variable version, picture a guide collecting a group along a street, with the rule that no two may wear the same colour. New people join at the front. When a clash appears, people leave from the back, oldest first, until it is gone.

The takeaway line is this. Grow from the right, shrink from the left only when you must.

## The types, going deeper

### Fixed size

**The signal.** "Of size k," "every k consecutive."

```python
def max_sum_of_k(nums, k):
    window = 0
    best = float("-inf")
    for right, value in enumerate(nums):
        window += value
        if right >= k:
            window -= nums[right - k]
        if right >= k - 1:
            best = max(best, window)
    return best

assert max_sum_of_k([1, 3, 5, 2, 8, 1, 5], 3) == 15
```

Add the newcomer, remove the item that fell out and record only once the window is full. Recording too early is the classic off by one error.

### Longest that stays valid

**The signal.** "Longest substring with," "at most k."

```python
def longest_without_repeats(s):
    last_seen = {}
    left = best = 0
    for right, ch in enumerate(s):
        if ch in last_seen:
            left = max(left, last_seen[ch] + 1)
        last_seen[ch] = right
        best = max(best, right - left + 1)
    return best

assert longest_without_repeats("abcabcbb") == 3
assert longest_without_repeats("abba") == 2
```

When a letter repeats, jump the left marker past its last position. Take the larger of the current position and the jump. Otherwise an old sighting drags the marker backwards, and the string "abba" shows that bug.

### Shortest that is valid

**The signal.** "Smallest window with," such as a sum of at least a target.

```python
def shortest_with_sum(target, nums):
    left = window = 0
    best = float("inf")
    for right, value in enumerate(nums):
        window += value
        while window >= target:
            best = min(best, right - left + 1)
            window -= nums[left]
            left += 1
    return 0 if best == float("inf") else best

assert shortest_with_sum(7, [2, 3, 1, 2, 4, 3]) == 2
```

Here you record while still valid, inside the inner loop, because each shrink may give a smaller answer. For the longest, you record after shrinking.

This needs positive numbers with a positive target. Then adding only raises the sum and removing only lowers it. With negative values that fails, and you need prefix sums with a deque.

### Counts and "exactly k"

For at most k different letters, keep a count per letter. While there are too many keys, decrease the leftmost letter's count and delete it at zero, or the number of keys lies.

Exactly k is awkward, since both growing and shrinking can break it. So count at most k, then subtract the count of at most k minus one. While counting, each valid window ending at the right marker adds as many subarrays as its length.

### Matching a target

To find anagrams, or the smallest window containing all required letters, avoid comparing whole dictionaries each step. Keep one number: how many required letters are currently satisfied. Raise it when a count reaches what is needed, and lower it when a count falls below. The window is valid when it equals the number of distinct required letters.

### The window that never shrinks

The problem: change at most k letters to get the longest run of one letter. A window is valid when its length minus the count of its most common letter is at most k.

```python
from collections import defaultdict

def character_replacement(s, k):
    counts = defaultdict(int)
    left = most = 0
    for right, ch in enumerate(s):
        counts[ch] += 1
        most = max(most, counts[ch])
        if right - left + 1 - most > k:
            counts[s[left]] -= 1
            left += 1
    return len(s) - left

assert character_replacement("AABABBA", 1) == 4
```

When invalid, the window slides one step at the same size. The highest count is never lowered. That is safe because the answer only improves when some letter reaches a new high. A stale value cannot create a longer window than was truly achieved.

### Maximum of each window

A running sum cannot tell you the next largest when the maximum leaves. Keep a double ended queue of positions whose values decrease from front to back.

```python
from collections import deque

def max_of_windows(nums, k):
    queue = deque()
    out = []
    for right, value in enumerate(nums):
        while queue and nums[queue[-1]] <= value:
            queue.pop()
        queue.append(right)
        if queue[0] <= right - k:
            queue.popleft()
        if right >= k - 1:
            out.append(nums[queue[0]])
    return out

assert max_of_windows([1, 3, -1, -3, 5, 3, 6, 7], 3) == [3, 3, 5, 5, 6, 7]
```

Smaller values at the back can never win again, so they are removed. The front is the current maximum, dropped when it leaves the window. Each position enters and leaves once. This is a monotonic deque.

Use a deque rather than a list, because removing from the front of a list shifts every item.

### Walking through the longest form

Take the letters a, b, c, a, b. The window starts empty. We add a, then b, then c, and the best length is three. Next comes another a, which we last saw at the very start. So the left marker jumps just past it, and the window is now b, c, a. Still three. Then b arrives, last seen in the second place, so the left marker jumps past that, leaving c, a, b. The answer stays three.

### Walking through the shortest form

The target is seven and the numbers are two, three, one, two, four and three. Grow until the total reaches eight, with four numbers. Record four, then drop the two, leaving six, which is too small. Add four to reach ten. Drop three, and seven remains in three numbers, so record three. Drop one and the total is six. Add three to make nine. Drop two, leaving seven in just two numbers, four and three. Record two. Nothing shorter exists, since no single number reaches seven.

### Walking through the maximum

The numbers are one, three, minus one and minus three, with a window of three. One enters the queue. Three arrives and is bigger, so one is thrown out: it can never be the maximum while three is around, and it leaves first anyway. Minus one joins behind three, because it may matter once three has gone. The first window is complete and its maximum is three. Minus three joins behind, and the maximum is still three.

## In the real world

A rate limiter allowing so many requests in the last sixty seconds is a window over time. Keep a queue of timestamps per user and discard old ones. It is exact but memory grows with traffic.

The cheaper approximation keeps two counters, for the current and previous minute, and weights the previous one by how much of it still overlaps. Constant memory and a small error.

## Where people get confused

A subarray or substring is contiguous. A subsequence may skip items, and a window will not solve it.

The rule must be one directional: if a window breaks it, a bigger one breaks it too, or the reverse for shortest. That is what lets the left marker move only forward.

### Telling it apart in an interview

Ask three questions. Is the answer a contiguous piece? Can I update what I need to know as one item enters or leaves? If the window breaks the rule, does growing it keep it broken? Three yes answers mean a window. A no to the first suggests dynamic programming. A no to the third suggests prefix sums.

Then say which form it is, fixed, longest or shortest, before writing any code. That choice tells you where the recording line goes.

### When your code gives the wrong answer

If a fixed window answer is too large, you probably forgot to remove the leaving item. If the longest answer is too small, check where you record: it must come after the shrinking. If the shortest answer is zero when one exists, you recorded after the inner loop, when the window had already stopped being valid.

A wrong count of distinct letters usually means zero entries were left in the dictionary. A window that reports repeated letters as unique usually means the left marker moved backwards. And if a solution is correct but too slow, look for a sum or a scan of the whole window inside the loop, which quietly brings back the repeated work you were avoiding.

Trace a string of five letters on paper, writing the left position, right position, notebook and best value at each step. The wrong line shows itself quickly.

### The same idea in monitoring

An alert that says "more than fifty errors in any ten minutes" is a sliding window. Compare it with a fixed bucket that resets every ten minutes. Forty errors just before the reset and forty just after give eighty in a short span, yet neither bucket crosses the limit. The sliding version catches it. The price is keeping finer grained counts, such as one per minute, and adding up the last ten.

### Saying it in thirty seconds

"I grow the window from the right and shrink from the left only when the rule breaks, keeping a summary that updates in constant time. Both edges only move forward, so it is linear."

### Before you move on

Close the page and answer aloud. Where does the recording line go for the longest window, and where for the shortest? Why is the work linear despite the inner loop? What property must the rule have for the left marker to move only forward?

Then invent one problem of your own from your work, such as the most tokens used in any five consecutive model calls. Say whether the window is fixed or variable and what goes in the notebook. Making up the question is a good test that you recognise the shape, not just the famous examples.

If the numbers in your problem could be negative, say what you would use instead, and why.

One last habit. Before running anything, predict the window after the first few steps of a small input, including what the notebook holds. If the prediction and the program disagree, one of them is wrong, and finding which is the fastest way to learn the pattern.

## Questions to sit with

One. A colleague says the nested loop is quadratic.

Answer: Count marker moves. Each inner step moves the left marker, which moves at most n times over the whole run.

Two. Why do negative numbers break the shortest sum?

Answer: Removing an item might raise the sum, so you no longer know which way to move.

Three. Why two calls for exactly k?

Answer: "At most" is one directional and fits the window. "Exactly" does not.

Four. Why may the highest count stay stale?

Answer: Only a higher count can produce a longer answer.

Five. Your limiter's memory grows for a large customer.

Answer: Switch to two bucket counters, or trim and cap the queue.

Six. Fixed or variable, from the wording?

Answer: A given size is fixed. "Longest such that" or "smallest such that" is variable.

## Practice

**Task one, twenty five minutes, timed.** Longest Repeating Character Replacement, LeetCode four hundred and twenty four, without notes. **Pass:** accepted with at most two submissions, and you explain in one sentence why not shrinking is correct. **Fail:** time runs out, three or more submissions or no explanation.

**Task two, fifteen minutes.** Write the fixed, longest and shortest forms from memory. **Pass:** the recording line is in the right place in each. **Fail:** you peek.

**Task three, forty minutes.** Build a rate limiter both ways and compare memory. **Pass:** you state the error of the cheap one. **Fail:** only one version.

## Related docs

- [Two pointers](two_pointers.md)
- [Prefix sums](prefix_sum.md)
- [Intervals and monotonic stack](intervals_monotonic_stack.md)
- [Rate limiting](../../system-design/requests/rate_limiting.md)

## Sources

- [deque, Python documentation](https://docs.python.org/3/library/collections.html#collections.deque)
- [Character replacement, LeetCode](https://leetcode.com/problems/longest-repeating-character-replacement/)
- [Sliding window maximum, LeetCode](https://leetcode.com/problems/sliding-window-maximum/)
