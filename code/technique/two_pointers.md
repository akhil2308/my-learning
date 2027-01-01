# Two Pointers

Two index variables, moving with purpose, replace a nested loop that checks every pair.

## In plain words

Two pointers means keeping two positions in a list at the same time and moving them according to a simple rule. Sometimes they start at opposite ends and walk toward each other. Sometimes they both start at the front and one runs ahead of the other. Sometimes there are two lists, with one pointer in each. The point is to avoid checking every possible pair, which is slow. Instead, at each step the values under the two pointers tell you which one to move, and you never have to go back.

## Why it matters: the problem

Postgres does this every day. When it joins two large tables that are both sorted on the join key, one of its options is a **merge join**: one cursor walks each sorted input, and at every step it advances whichever side has the smaller key. No nested loop over both tables, just one pass over each. That is two pointers in production.

Here's a scenario closer to your own code. A LangGraph supervisor hands work from agent to agent, and each handoff points to the next agent in a chain. A bug makes agent C hand back to agent A, so the chain loops forever and the run only stops when it hits the recursion limit. You want to detect a loop cheaply, without storing every visited agent in a set. Two pointers moving at different speeds detect a cycle using constant memory.

And in interviews, brute-force pair checking is O(n²): it recomputes work you already know. If the array is sorted, or can be sorted without breaking the problem, the relationship between the two pointer values tells you which pointer to move, and **you never need to revisit a pair**. That brings the time down to O(n).

## How it works

Let's follow the classic example. You have the sorted array `2, 7, 11, 15` and a target of 18. Find two numbers that add up to it.

Put the left pointer on 2 and the right pointer on 15. Their sum is 17, which is too small. Which pointer should move? Moving the right one left would only make the sum smaller. So the only move that can help is to move the left pointer right. Now the pointers are on 7 and 15, and the sum is 22, too big. The only move that can help is to move the right pointer left, onto 11. Now 7 plus 11 is 18. Found it, at indices 1 and 2.

*Pause here: when the sum was 17, we threw away every pair that uses the 2. How do we know none of them could work?*

The 2 was paired with 15, the largest number available. If 2 plus the largest number is still too small, 2 plus anything smaller is even smaller. So every pair containing the 2 is ruled out in one step. That's why sorting matters: it makes each comparison eliminate a whole row of pairs at once.

## The mental model

Picture **two shoppers at opposite ends of a supermarket aisle where the products are sorted by price**, cheapest on the left and most expensive on the right. They want to buy exactly two items that together cost exactly their gift-card amount. The left shopper stands at the cheapest item and the right shopper at the most expensive one. They add their two prices. Too little? The left shopper steps right, toward pricier items. Too much? The right shopper steps left, toward cheaper ones. They meet in the middle having checked the aisle once.

Map it to the code. The shoppers are `left` and `right`. The aisle is the sorted array. The gift-card amount is `target`. Stepping is `left += 1` or `right -= 1`. Meeting in the middle is the loop condition `left < right`.

Where the analogy breaks: it only works because the aisle is sorted. In a jumbled aisle, "too little, so step right" means nothing, because the next item might be cheaper. Two pointers relies on order, or on some other rule that tells you which pointer can't possibly help.

For the fast and slow pattern, swap the shoppers for **two runners on a track**. If the track is a straight road, the fast runner simply reaches the end first. If the track is a loop, the fast runner eventually laps the slow one. Meeting means there's a loop.

## The patterns, from simple to deep

### 1. Opposite ends, converging

**The signal:** a sorted array and a pair condition, like "two numbers that sum to target". Or palindromes, reversals, and "container" problems where you pick two walls.

**The idea:** `left` starts at 0 and `right` at the end, and they move toward each other. At every step, the comparison tells you which pointer can't help any more.

This template solves Two Sum II on a sorted array.

```python
def two_sum_sorted(nums, target):
    left, right = 0, len(nums) - 1
    while left < right:
        current = nums[left] + nums[right]
        if current == target:
            return [left, right]
        elif current < target:
            left += 1   # need a bigger sum
        else:
            right -= 1  # need a smaller sum
    return []
```

The key lines are the two moves. A sum that's too small means only moving `left` can help; a sum that's too big means only moving `right` can help. (LeetCode's version of this problem, 167, wants 1-based indices, so you'd return `[left + 1, right + 1]` there.)

The dry run is the one from "How it works": 2 and 15 give 17, move left; 7 and 15 give 22, move right; 7 and 11 give 18, done.

The same logic powers two bigger problems. **3Sum**, LeetCode 15, sorts the array, fixes one element, and runs this two-pointer search on the rest, skipping duplicates as it goes, for O(n²) overall. **Container With Most Water**, LeetCode 11, always moves the shorter wall.

*Pause here: in Container With Most Water, why move the shorter wall and never the taller one?*

The water level is set by the shorter wall. If you move the taller wall inward, the width shrinks and the height can't go above the shorter wall, so the area can only get worse. Moving the shorter wall is the only move that could possibly find something better.

Palindromes are the same converging shape: compare the characters at both ends, and step both pointers inward while they match.

```python
def is_palindrome(s):
    left, right = 0, len(s) - 1
    while left < right:
        if s[left] != s[right]:
            return False
        left += 1
        right -= 1
    return True
```

The key line is the mismatch check: one difference anywhere means it isn't a palindrome. Valid Palindrome, LeetCode 125, adds skipping of non-alphanumeric characters and ignores case.

### 2. Same direction: the read pointer and the write pointer

**The signal:** "in place", "with O(1) extra space", "remove duplicates", "remove element", "move zeroes".

**The idea:** both pointers start at the beginning. The fast one reads ahead through the array. The slow one marks the end of the "result so far". Whenever the reader finds something worth keeping, the writer moves forward one slot and stores it.

This template removes duplicates from a sorted array in place.

```python
def remove_duplicates(nums):
    if not nums:
        return 0
    slow = 0  # last position of the unique region
    for fast in range(1, len(nums)):
        if nums[fast] != nums[slow]:
            slow += 1
            nums[slow] = nums[fast]
    return slow + 1
```

The key lines: `slow` marks the boundary of the result so far, and `fast` scans ahead. A new value is written at `slow + 1` only when it differs from the last kept value.

**Dry run.** Take `1, 1, 2, 3, 3`. Slow starts at index 0, holding 1. Fast at index 1 sees another 1, same as the last kept value, so skip. Fast at index 2 sees 2, which is new, so slow moves to index 1 and writes 2. Fast at index 3 sees 3, new, so slow moves to index 2 and writes 3. Fast at index 4 sees 3, a repeat, skip. The array now starts `1, 2, 3`, and we return 3, the length of the unique region.

This write-pointer and read-pointer pattern also solves Remove Element and Move Zeroes.

### 3. Fast and slow on a linked list: Floyd's cycle detection

**The signal:** a linked list, plus "cycle", "middle node", or "nth from the end".

**The idea:** the slow pointer moves one node per step and the fast pointer moves two. If the list ends, fast reaches the end first and there's no cycle. If there's a cycle, fast eventually laps slow and they land on the same node. This is **Floyd's algorithm**, sometimes called tortoise and hare.

```python
def has_cycle(head):
    slow = fast = head
    while fast and fast.next:
        slow = slow.next
        fast = fast.next.next
        if slow == fast:
            return True
    return False
```

The key lines: `fast and fast.next` guards against falling off the end, and `slow == fast` compares nodes, not values.

*Pause here: once both pointers are inside the cycle, why are they guaranteed to meet, rather than fast jumping over slow forever?*

Each step, fast gains exactly one node on slow. So the gap between them shrinks by one every step. A gap that shrinks by one must hit zero; it can't skip over it. They meet within one trip around the cycle.

The same "head start" idea finds the nth node from the end: give the fast pointer a lead of n nodes, then move both until fast hits the end. That's this doc's practice rep.

### 4. Two sequences: one pointer per input

**The signal:** two sorted arrays or strings to merge, intersect or compare. Merge Sorted Array, or checking whether one string is a subsequence of another.

**The idea:** keep one pointer in each input. At each step, compare the two current values, take the smaller one, and advance only that pointer. This is exactly the Postgres merge join from earlier.

This template merges two sorted lists into a new one.

```python
def merge_sorted(a, b):
    i = j = 0
    out = []
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            out.append(a[i]); i += 1
        else:
            out.append(b[j]); j += 1
    out.extend(a[i:])
    out.extend(b[j:])
    return out
```

The key lines: only the pointer whose value was taken moves forward, and the two `extend` calls copy whatever is left once one input runs out. Using `<=` keeps the merge stable, so equal values from `a` come first.

## When to reach for two pointers

Reach for it when the array is sorted, or sorting it doesn't break the problem. Reach for it when you need pairs or triplets satisfying a condition. Reach for it when you must modify in place with O(1) space. And reach for it when the problem mentions palindromes or reversal.

## Two pointers versus sliding window

A [sliding window](sliding_window.md) is a special case of same-direction two pointers where the region *between* the pointers is what matters. Use a sliding window when the answer is about a **contiguous subrange**. Use plain two pointers when the answer is about **the elements at the pointers themselves**.

**Complexity.** Time is O(n), because each pointer moves at most n times. Space is O(1).

Imagine it's 2 a.m. and a LangGraph run has been burning tokens for twenty minutes, passing the same task between three agents in a circle until it finally hits the recursion limit. A cheap guard is Floyd's idea: walk the handoff chain with a slow and a fast pointer before dispatching, and refuse to run a plan that contains a loop. Constant memory, linear time.

## Related LeetCode problems

Two Sum II, number 167, is medium; it was rated easy for years and was later re-rated. Valid Palindrome, 125, is easy. Remove Duplicates from Sorted Array, 26, is easy. 3Sum, 15, is medium. Container With Most Water, 11, is medium. Trapping Rain Water, 42, is hard.

Quick reference:

- Two Sum II (167) — Medium
- Valid Palindrome (125) — Easy
- Remove Duplicates from Sorted Array (26) — Easy
- 3Sum (15) — Medium
- Container With Most Water (11) — Medium
- Trapping Rain Water (42) — Hard

## Practice rep

A timed warmup: twenty-five minutes, pass or fail. One problem, one timer, no notes: **19 Remove Nth Node From End of List**, medium. This is the fast and slow pattern on a linked list, which is just two pointers with a head start. Put the fast pointer n plus one nodes ahead of the slow one, both starting from a dummy node. When fast reaches null, slow sits just before the node to delete.

**Pass:** accepted within 25 minutes, with at most two submissions, in one pass over the list (no counting the length first and then making a second pass), and with a dummy node so that deleting the head isn't a special case.

**Fail:** the timer expires, you used two passes, or you found an off-by-one by submitting instead of by tracing.

Rotation for the next warmup cycles: 15 3Sum, then 141 Linked List Cycle (easy, 15 minutes), then 11 Container With Most Water, then 206 Reverse Linked List (easy, 15 minutes). Converging-array and fast-and-slow list problems alternate on purpose: same technique, two costumes. IDs from [leveling-system.json](../../leveling-system.json), Levels 2 to 3.
