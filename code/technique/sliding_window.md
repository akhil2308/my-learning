# Sliding Window

## In plain words

A sliding window is a way of looking at a stretch of consecutive items in a list or a string, and then moving that stretch along one step at a time instead of starting over.

Think of it as a frame you lay over part of the data. You look at what is inside the frame, you nudge the frame to the right, and you only pay attention to what just came in and what just fell out. Everything in the middle you already know about.

That is the whole idea. The rest of this doc is about when to use it, why it is so much faster than the obvious approach, and the handful of shapes it comes in.

---

## The problem it solves

Here is a concrete problem. You run an API, and you have a list of request counts, one number per minute, for the last day. Your manager asks: what was the busiest stretch of five consecutive minutes?

The obvious way is to try every starting minute, add up the five numbers after it, and keep the biggest total. For each start you do five additions. That is fine for five minutes. Now the question becomes the busiest hour, so sixty minutes, across a month of data. For every one of roughly forty three thousand starting points you add up sixty numbers. You are doing millions of additions, and almost all of them are repeats.

Look at why they repeat. The window that starts at minute ten and the window that starts at minute eleven share fifty nine of their sixty minutes. You added those fifty nine numbers once already. Adding them again is pure waste.

Sliding window removes that waste. When the frame moves from minute ten to minute eleven, you take the old total, subtract minute ten, which just fell out, and add minute seventy, which just came in. Two operations instead of sixty. The whole month now costs about forty three thousand steps instead of millions.

Where you meet this for real:

- **Interviews:** any question about the longest, shortest, or best contiguous subarray or substring. "Longest substring without repeating characters" is the famous one.
- **Rate limiting:** a sliding-window rate limiter counts requests in the last sixty seconds, and that count moves with time. See [rate_limiting](../../system-design/requests/rate_limiting.md).
- **Monitoring:** moving averages on dashboards, the p99 latency "over the last five minutes," alert rules like "more than fifty errors in any ten-minute window."
- **Streaming:** windowed aggregations in Kafka Streams or Flink are this exact idea, run continuously.
- **Networking:** TCP's sliding window decides how much unacknowledged data can be in flight.

---

## How it works

Let us build the picture one piece at a time.

**Piece one: two markers.** Picture the array laid out in a row. Put a left marker and a right marker on it. Everything from the left marker to the right marker, inclusive, is your window. At the start both markers sit at the beginning.

**Piece two: a running summary.** Next to the window, keep a small notebook with whatever you need to know about the items inside. For the busiest-hour problem it is just one number, the total. For other problems it might be a count of each character, or the number of zeros you have seen. The notebook is the key. It must be something you can update cheaply when one item enters or leaves.

**Piece three: the right marker moves forward.** Each step, push the right marker one place to the right. A new item enters the window. You write it into the notebook: add it to the total, bump its character count, whatever the summary needs.

**Piece four: the left marker catches up when needed.** Now ask a question about the window. In a fixed-size problem the question is "is the window bigger than k?" If yes, the leftmost item leaves: you move the left marker forward and erase that item from the notebook. In a variable-size problem the question is "is the window still valid?" For example, does it still have no repeated characters? If it broke the rule, you move the left marker forward, erasing items one by one, until the window is valid again.

**Piece five: record the answer.** After the window is in a good state, compare it with the best you have seen. The best might be the largest total, the longest length, or the shortest length.

**Piece six: why this is fast.** Here is the part that makes it click. The right marker only ever moves forward, n times in total. The left marker also only ever moves forward, and it can never pass the right marker, so it moves at most n times in total as well. Even though there is sometimes a small loop inside the big loop, the total number of marker moves over the whole run is at most two n. That is why sliding window is linear time, O of n, even when the code looks like a loop inside a loop.

That last point is the one people forget, so hold on to it: **both markers only go forward.** Nothing ever goes backwards. That is what you are buying.

---

## The mental model

Imagine a train window. You sit on a train and look out at a long row of houses. At any moment you see, say, five houses through the window. As the train moves, one new house slides in on the right and one old house slides out on the left. You do not re-read every house each time. You just notice the one that arrived and forget the one that left.

Now the variable version. Imagine you are a tour guide walking a group down a street, and the rule is "the group must never contain two people wearing the same color shirt." You keep inviting the next person on the street to join from the front. The moment someone joins wearing a color that is already in the group, people drop off the back of the group, oldest first, until the clash is gone. The group stretches and shrinks, but it always moves forward down the street.

**The one sentence to remember:** grow the window from the right, shrink it from the left only when you must, and keep a summary you can update in constant time.

---

## Types and variants

We go from the simplest version to the trickiest. Each one adds one new idea to the picture you already have.

### 1. Fixed-size window

**What it is.** The window always holds exactly k items. Every step, one comes in and one goes out.

**When to reach for it.** The problem says "of size k," "every k consecutive," "in any window of length k."

**Walkthrough.** Take the numbers one, three, five, two, eight, one, five, and k equal to three. The first window is one, three, five, with a sum of nine. Slide: one leaves, two arrives, the sum becomes nine minus one plus two, which is ten. Slide: three leaves, eight arrives, ten minus three plus eight is fifteen. Slide: five leaves, one arrives, fifteen minus five plus one is eleven. Slide: two leaves, five arrives, eleven minus two plus five is fourteen. The best was fifteen, from the window five, two, eight.

**The template.** Read it as: add the incoming item, and once the window is longer than k, remove the outgoing item, then record.

```python
def max_sum_of_k(nums: list[int], k: int) -> int:
    window_sum = 0
    best = float("-inf")
    for right, value in enumerate(nums):
        window_sum += value                 # item enters on the right
        if right >= k:
            window_sum -= nums[right - k]   # item leaves on the left
        if right >= k - 1:                  # window is full, so it counts
            best = max(best, window_sum)
    return best

assert max_sum_of_k([1, 3, 5, 2, 8, 1, 5], 3) == 15
```

**Cost.** O of n time, O of one extra space.

**Gotcha.** The window only "counts" once it is full. Recording an answer before you have k items is the classic off-by-one.

### 2. Variable-size window, looking for the longest

**What it is.** The window grows whenever it can, and shrinks only when it has broken a rule. You want the longest window that obeys the rule.

**When to reach for it.** "Longest substring with…", "longest subarray where…", "at most k distinct," "at most k zeros you may flip."

**Walkthrough.** Longest substring without repeating characters, on the string a b c a b c b b. The notebook is the set of letters in the window. Add a, then b, then c: the window is a b c, length three, the best so far. The next letter is a, and a is already in the window, so the rule breaks. Drop letters from the left until it is fixed: drop the first a. Now the window is b c a, still length three. Next comes b, which clashes, so drop b from the left, giving c a b. And so on. The answer is three.

**The template.** Notice the shape: expand with a for loop, shrink with a while loop, record after the shrink.

```python
def longest_without_repeats(s: str) -> int:
    seen = set()
    left = 0
    best = 0
    for right, ch in enumerate(s):
        while ch in seen:            # window is broken, so shrink until it is valid
            seen.remove(s[left])
            left += 1
        seen.add(ch)                 # now it is safe to include the new char
        best = max(best, right - left + 1)
    return best

assert longest_without_repeats("abcabcbb") == 3
assert longest_without_repeats("bbbbb") == 1
assert longest_without_repeats("") == 0
```

**A faster jump.** Instead of dropping letters one by one, you can remember the last index where each letter appeared and jump the left marker straight past it. The rule is: left becomes the larger of its current value and last-seen plus one. The "larger of" matters, because an old sighting from before the window must not drag left backwards.

```python
def longest_without_repeats_jump(s: str) -> int:
    last_seen = {}
    left = best = 0
    for right, ch in enumerate(s):
        if ch in last_seen:
            left = max(left, last_seen[ch] + 1)   # never move left backwards
        last_seen[ch] = right
        best = max(best, right - left + 1)
    return best

assert longest_without_repeats_jump("abba") == 2
```

The string a b b a is the test that catches the bug. Without the "larger of," the final a would pull left back to index one, and you would report three.

**Cost.** O of n time. Space is the size of the alphabet, or O of the number of distinct characters.

### 3. Variable-size window, looking for the shortest

**What it is.** The mirror image of the previous one. Now you want the smallest window that satisfies a condition, such as "the sum is at least target."

**The twist in the picture.** For the longest, you shrink when the window is broken, and record afterwards. For the shortest, you shrink while the window is still good, recording at each step, because every shrink is a smaller valid answer. Same markers, same forward motion. The record line just moves inside the while loop.

**Walkthrough.** Numbers two, three, one, two, four, three, and a target of seven. Grow: two, then five, then six, then eight. Eight is at least seven, so record a length of four, and try shrinking. Drop the two, the sum is six, which is no longer good, so stop. Grow by four: the sum is ten, good, record a length of four. Shrink by dropping three: the sum is seven, still good, record a length of three. Shrink by dropping one: the sum is six, stop. Grow by three: the sum is nine, good, record three. Shrink by dropping two: the sum is seven, good, record two. Shrink by dropping four: three, stop. The answer is two, from the window four, three.

```python
def min_len_with_sum_at_least(target: int, nums: list[int]) -> int:
    left = 0
    window_sum = 0
    best = float("inf")
    for right, value in enumerate(nums):
        window_sum += value
        while window_sum >= target:      # still valid, so record and try smaller
            best = min(best, right - left + 1)
            window_sum -= nums[left]
            left += 1
    return 0 if best == float("inf") else best

assert min_len_with_sum_at_least(7, [2, 3, 1, 2, 4, 3]) == 2
assert min_len_with_sum_at_least(100, [1, 2, 3]) == 0
```

**Important limit.** This works because all the numbers are positive. Adding an item can only raise the sum, and removing one can only lower it. That one-directional behavior is what tells you, without doubt, which marker to move. If the array can contain negative numbers, the picture breaks: shrinking might make the sum go up. Then you need [prefix sums](prefix_sum.md) with a hash map, or a monotonic deque. This is the single most common way people misuse the pattern.

### 4. Window with counts: "at most k" and "exactly k"

**What it is.** The notebook is now a frequency map, a dictionary from item to count, and the rule is about how many distinct items are in the window.

**Longest substring with at most k distinct characters.** Grow, add the character to the counts, and while the number of keys in the counts is more than k, shrink: decrement the leftmost character, and delete its key when it hits zero. Deleting the key is how "distinct" stays honest.

```python
from collections import defaultdict

def longest_at_most_k_distinct(s: str, k: int) -> int:
    counts = defaultdict(int)
    left = best = 0
    for right, ch in enumerate(s):
        counts[ch] += 1
        while len(counts) > k:
            out = s[left]
            counts[out] -= 1
            if counts[out] == 0:
                del counts[out]          # forget it entirely, or len() lies
            left += 1
        best = max(best, right - left + 1)
    return best

assert longest_at_most_k_distinct("eceba", 2) == 3
```

**The "exactly k" trick.** Windows with exactly k distinct values are awkward to count directly, because growing can break the rule and shrinking can also break it. So use subtraction: the number of subarrays with exactly k equals the number with at most k, minus the number with at most k minus one. Each "at most" count is a normal sliding window, where every valid window ending at right contributes right minus left plus one subarrays.

```python
def count_at_most_k_distinct(nums: list[int], k: int) -> int:
    counts = defaultdict(int)
    left = total = 0
    for right, x in enumerate(nums):
        counts[x] += 1
        while len(counts) > k:
            counts[nums[left]] -= 1
            if counts[nums[left]] == 0:
                del counts[nums[left]]
            left += 1
        total += right - left + 1        # every subarray ending here is valid
    return total

def count_exactly_k_distinct(nums: list[int], k: int) -> int:
    return count_at_most_k_distinct(nums, k) - count_at_most_k_distinct(nums, k - 1)

assert count_exactly_k_distinct([1, 2, 1, 2, 3], 2) == 7
```

Why does "right minus left plus one" count subarrays? If the window from left to right is valid, then every shorter window that also ends at right, starting at left, left plus one, and so on up to right, is valid too. There are right minus left plus one of them.

### 5. Matching a pattern: anagrams and minimum window substring

**What it is.** The notebook compares the window to a target. Either it must contain a certain multiset of characters, as in "find all anagrams of p in s," or it must cover all the required characters, as in minimum window substring.

**The new idea: a "matched" counter.** Comparing two whole dictionaries every step is slow-ish and messy. Instead keep one number: how many required characters are currently satisfied. When a character enters and its count reaches what is needed, add one to matched. When one leaves and drops below what is needed, take one away. The window is good exactly when matched equals the number of distinct required characters.

Minimum window substring is the hardest classic in this family. It is the shortest-window shape from type three, with the matched counter as its notebook.

```python
from collections import Counter

def min_window(s: str, t: str) -> str:
    need = Counter(t)
    have = defaultdict(int)
    required = len(need)
    matched = 0
    left = 0
    best_len, best_start = float("inf"), 0
    for right, ch in enumerate(s):
        have[ch] += 1
        if ch in need and have[ch] == need[ch]:
            matched += 1
        while matched == required:               # valid, so record and try smaller
            if right - left + 1 < best_len:
                best_len, best_start = right - left + 1, left
            out = s[left]
            have[out] -= 1
            if out in need and have[out] < need[out]:
                matched -= 1
            left += 1
    return "" if best_len == float("inf") else s[best_start:best_start + best_len]

assert min_window("ADOBECODEBANC", "ABC") == "BANC"
assert min_window("a", "aa") == ""
```

Notice the comparison uses "equals" when going up and "less than" when going down. That is what makes each character flip matched exactly once in each direction.

### 6. The window that never shrinks below its best

**What it is.** A subtle optimization, best shown by "longest repeating character replacement": in a string of capital letters, you may change up to k letters; how long a run of one letter can you make?

A window is valid if its length minus the count of its most common letter is at most k, because you change everything that is not the majority letter. The surprising part: when the window becomes invalid, you only move left forward by one, so the window slides at its current size instead of shrinking. And you never lower the stored max frequency, even when that letter leaves.

Why is that allowed? You only care about finding a longer window than the best so far. A window can only beat the best if some letter reaches a higher frequency than before. A stale, too-high max frequency can never make you report a length that was not truly achieved at some point. It just stops you from wasting time shrinking. This is the thinking the Practice Rep below is designed to test.

```python
def character_replacement(s: str, k: int) -> int:
    counts = defaultdict(int)
    left = max_freq = 0
    for right, ch in enumerate(s):
        counts[ch] += 1
        max_freq = max(max_freq, counts[ch])
        if (right - left + 1) - max_freq > k:   # invalid, so slide, do not shrink
            counts[s[left]] -= 1
            left += 1
    return len(s) - left                        # final window size is the best size

assert character_replacement("AABABBA", 1) == 4
```

### 7. Sliding window maximum with a monotonic deque

**What it is.** For each window of size k, report the maximum. A running sum cannot do this, because when the maximum leaves the window you have no cheap way to know the next largest.

**The new idea: keep only the candidates.** Keep a double-ended queue of indices whose values are in decreasing order. When a new value arrives, pop from the back every value smaller than it. Those smaller values are now useless forever, because the new one is both bigger and will stay in the window longer. Then the front of the deque is always the current maximum. If the front index has fallen out of the window, pop it from the front.

The picture is a queue of people waiting for a prize based on height. When a tall person joins the back, every shorter person standing in front of them gives up and leaves, because they can never win while the tall person is around, and the tall person will outlast them. The tallest at the front wins, until it is their turn to leave the window.

```python
from collections import deque

def max_sliding_window(nums: list[int], k: int) -> list[int]:
    dq = deque()                         # indices, values decreasing front to back
    out = []
    for right, value in enumerate(nums):
        while dq and nums[dq[-1]] <= value:
            dq.pop()                     # smaller values can never be the max again
        dq.append(right)
        if dq[0] <= right - k:
            dq.popleft()                 # front fell out of the window
        if right >= k - 1:
            out.append(nums[dq[0]])
    return out

assert max_sliding_window([1, 3, -1, -3, 5, 3, 6, 7], 3) == [3, 3, 5, 5, 6, 7]
```

Each index is pushed once and popped at most once, so this is still O of n overall. The same deque trick handles "shortest subarray with sum at least k" when negative numbers are allowed, which is where type three gave up. See [intervals and monotonic stack](intervals_monotonic_stack.md) for the stack version of this idea.

### 8. Beyond arrays: time-based windows in systems

In a backend system the window is usually defined by time, not by count: "requests in the last sixty seconds." The two markers become two timestamps, and the notebook is often a queue of event times. On every new event you pop events older than now minus sixty seconds from the front, and push the new one on the back. The queue length is your count.

That exact approach costs memory per event, which is why production rate limiters often use the "sliding window counter" approximation: keep a count for the current minute and the previous minute, and weight the previous one by how much of it still overlaps the window. It is the same mental model, traded for constant memory. The [rate limiting](../../system-design/requests/rate_limiting.md) doc goes through it.

---

## How to recognize it

Reach for a sliding window when most of these are true:

- The answer is about a **contiguous** piece: a subarray or substring, not a subsequence. If you are allowed to skip elements, this is not your pattern, and it is probably dynamic programming.
- The question says **longest, shortest, maximum, minimum, or count** of such pieces.
- There is a **rule you can check incrementally**: a sum, a count of distinct items, a count of a bad item, a frequency match.
- The rule is **monotonic**. If a window breaks the rule, any bigger window containing it also breaks it, or for the shortest version, if a window satisfies it, any bigger one does too. This is the property that lets the left marker only move forward.

Signals that it is something else: negative numbers with a sum condition points to prefix sums; "subsequence" points to dynamic programming; "pairs that sum to something" in sorted data points to [two pointers](two_pointers.md) moving towards each other, not a window.

---

## Common mistakes and traps

- **Recording before the window is full** in the fixed-size version.
- **Recording in the wrong place.** For the longest, record after the while loop. For the shortest, record inside it.
- **Forgetting to delete zero-count keys**, so the number of distinct items is wrong.
- **Using it with negative numbers** on a sum condition. The left marker no longer knows which way to go.
- **Letting the left marker move backwards** with the last-seen jump. Always take the larger of the current left and the jump.
- **Rebuilding the summary from scratch** each step, for example calling sum on the window slice. That quietly turns O of n back into O of n times k.
- **Confusing it with two pointers.** Both use two indices. In a sliding window both move the same direction and the stretch between them matters. In converging two pointers they start at opposite ends and walk towards each other.

---

## Questions to ask yourself

Try answering these out loud before reading the answers at the bottom.

1. The window code has a while loop inside a for loop. A colleague says it is O of n squared. How do you convince them it is linear?
2. You are asked for the shortest subarray with sum at least k, and the array has negative numbers. Why does the basic shrinking window fail, and what do you reach for?
3. Scenario: your team's rate limiter keeps a list of every request timestamp per user, and memory is growing on a large tenant. How is that a sliding window, and what would you change?
4. Why does "number of subarrays with exactly k distinct" use two "at most" calls instead of one window?
5. In longest repeating character replacement, why is it fine that max frequency never goes down?
6. When would you choose a fixed window versus a variable one, from the wording of the problem alone?

---

## Practice problems

Grouped from warm-up to stretch. The ones also in [leveling-system.json](../../leveling-system.json) are marked.

**Warm-up**

- [643. Maximum Average Subarray I](https://leetcode.com/problems/maximum-average-subarray-i/) — Easy — the purest fixed window.
- [121. Best Time to Buy and Sell Stock](https://leetcode.com/problems/best-time-to-buy-and-sell-stock/) — Easy — a window whose left edge is "the cheapest day so far."
- [1456. Maximum Number of Vowels in a Substring of Given Length](https://leetcode.com/problems/maximum-number-of-vowels-in-a-substring-of-given-length/) — Medium — fixed window with a count.

**Core**

- [3. Longest Substring Without Repeating Characters](https://leetcode.com/problems/longest-substring-without-repeating-characters/) — Medium — the classic longest-window. In leveling-system.json.
- [209. Minimum Size Subarray Sum](https://leetcode.com/problems/minimum-size-subarray-sum/) — Medium — the classic shortest-window.
- [424. Longest Repeating Character Replacement](https://leetcode.com/problems/longest-repeating-character-replacement/) — Medium — the never-shrinking window.
- [567. Permutation in String](https://leetcode.com/problems/permutation-in-string/) — Medium — fixed window plus a frequency match.
- [438. Find All Anagrams in a String](https://leetcode.com/problems/find-all-anagrams-in-a-string/) — Medium — same, report every position.
- [1004. Max Consecutive Ones III](https://leetcode.com/problems/max-consecutive-ones-iii/) — Medium — "at most k bad items" window.
- [904. Fruit Into Baskets](https://leetcode.com/problems/fruit-into-baskets/) — Medium — at most two distinct, in disguise.
- [1208. Get Equal Substrings Within Budget](https://leetcode.com/problems/get-equal-substrings-within-budget/) — Medium — window on a cost sum.

**Stretch**

- [76. Minimum Window Substring](https://leetcode.com/problems/minimum-window-substring/) — Hard — the matched-counter technique. In leveling-system.json.
- [239. Sliding Window Maximum](https://leetcode.com/problems/sliding-window-maximum/) — Hard — the monotonic deque.
- [992. Subarrays with K Different Integers](https://leetcode.com/problems/subarrays-with-k-different-integers/) — Hard — exactly k as two "at most" windows.
- [862. Shortest Subarray with Sum at Least K](https://leetcode.com/problems/shortest-subarray-with-sum-at-least-k/) — Hard — negatives allowed, so prefix sums plus a deque.
- [30. Substring with Concatenation of All Words](https://leetcode.com/problems/substring-with-concatenation-of-all-words/) — Hard — windows that step by a word length.

---

## Hands-on practice tasks

1. **Write the three templates from memory.** Fixed size, longest, and shortest, each in under five minutes, on a blank file. Then compare them with this doc and note where the record line sits in each.
2. **Explain the linear-time argument out loud** in under a minute, as if to an interviewer, using the phrase "both markers only move forward."
3. **Build a tiny rate limiter.** Write a class with a method allow of user id and timestamp, which returns true if the user made fewer than N requests in the last W seconds. Use a deque per user. Then write a second version with the two-bucket sliding window counter, and compare memory use with a quick script that sends a million requests.
4. **Break it on purpose.** Run the shortest-window template on two, minus one, two with a target of three, and watch it give the wrong answer. Write one sentence on why, then solve it correctly with prefix sums.
5. **Moving average on real data.** Take any log file or CSV you have with timestamps, and compute a five-minute moving count of lines using a fixed window. Check it against a slow version that re-sums every window.

---

## Practice Rep (25 min, pass/fail) — Timed Warmup

One problem, one timer, no notes: **424 Longest Repeating Character Replacement (Medium, 25 min)**.

The trap this rep exists to catch: the window never needs to shrink below its best size — `if window_len - max_freq > k` slides (doesn't shrink) the window. If you wrote a while-loop shrink and it still passed, you don't understand *why* it passed — that's a fail.

**Pass:** accepted on LeetCode within 25 min, ≤2 submissions, and you can state in one sentence why the non-shrinking window is still correct.
**Fail:** timer expires, 3+ submissions, or you can't explain the max_freq trick without re-reading the editorial.

Rotation (next warmup cycles, same rules): 3 → 567 → 209 → 1004. All from [leveling-system.json](../../leveling-system.json) Level 2.

---

## Answers to the questions

1. Count marker moves, not loops. The right marker moves n times. The left marker only moves forward and cannot pass the right one, so across the whole run it moves at most n times. Every iteration of the inner while loop moves the left marker once, so the inner loop runs at most n times in total, not n times per outer step. Total work is at most two n.
2. With negatives, adding an item can lower the sum and removing one can raise it, so a window that is too small might become valid by shrinking, and the "only move forward" logic loses its footing. Use prefix sums, and keep a monotonic deque of prefix indices with increasing prefix values, which is problem 862.
3. The list of timestamps per user is a time-based window with an exact queue. Memory grows with request volume. Switch to the sliding window counter: two counts per user, the current and previous fixed buckets, weighted by overlap. Constant memory per user, small approximation error. Or keep exactness but cap and trim the queue on each request.
4. "Exactly k" is not monotonic: growing a window can push it from k to k plus one, and shrinking can push it from k to k minus one, so there is no single rule telling the left marker when to move. "At most k" is monotonic, so it fits the pattern, and exactly k is the difference of two of those counts.
5. You only update the answer when a window is longer than any before. That requires a letter frequency higher than the stored max. A stale high value just keeps the window at its old best size, which you have already recorded, so it cannot create a false answer.
6. If the problem names the size, for example "of length k," it is fixed. If the size is what you are optimizing, "longest such that" or "smallest such that," it is variable.
