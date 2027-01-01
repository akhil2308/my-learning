# Prefix Sums

Pay once for a running total, and every range question after that is a single subtraction.

## In plain words

A prefix sum is just a running total. You walk through a list of numbers once and write down, at every position, the total so far. After that, if someone asks "what do the numbers between position 3 and position 7 add up to?", you don't add them up again. You take the running total at 7 and subtract the running total just before 3. It's the same trick as working out how far you drove between two towns by subtracting two odometer readings.

## Why it matters: the problem

Say you own an analytics endpoint in a FastAPI service. A Postgres table holds one row per day with that day's revenue, or that day's LLM token usage for a tenant. The dashboard lets users drag a date range, and each drag fires a request: "total between day i and day j". The naive endpoint loops over the range each time. That's fine for one request. But a dashboard with a few hundred widgets, each re-querying on every drag, turns into thousands of loops over long ranges, and the p99 latency climbs.

The fix is to compute the running total once, in O(n), and answer every range query in O(1), constant time, with one subtraction. Postgres users already do this without the name: `SUM(revenue) OVER (ORDER BY day)` is a window function that produces exactly a prefix sum column.

The same idea, paired with a hash map, answers a harder family of questions: "how many stretches of the log add up to exactly k?" That's where most medium-level interview problems live.

## How it works

Let's follow one example. The numbers are `3, 1, 4, 1, 5`.

We build a prefix array with one extra zero at the front. Start at 0. Add 3, total 3. Add 1, total 4. Add 4, total 8. Add 1, total 9. Add 5, total 14. So the prefix array is `0, 3, 4, 8, 9, 14`. Position i in the prefix array holds the sum of the first i numbers.

Now someone asks for the sum of the numbers at indices 1 through 3, which are 1, 4 and 1, so the true answer is 6. We take the prefix value just after the range ends, at position 4, which is 9. We subtract the prefix value at the start of the range, position 1, which is 3. Nine minus three is six. One subtraction, however long the range.

In textbook form, with an inclusive prefix array where `prefix[i]` holds the sum up to and including index i, the formula reads:

```
sum(i..j) = prefix[j] - prefix[i-1]
```

That version needs a special case when i is 0, because `prefix[-1]` doesn't exist. The leading zero removes it. With the leading zero, the formula becomes `prefix[j+1] - prefix[i]`, with no special case.

Here is the example in code.

```python
nums   = [3, 1, 4, 1, 5]
prefix = [0, 3, 4, 8, 9, 14]   # one extra leading 0 avoids edge cases

# sum of nums[1..3] (1 + 4 + 1 = 6):
# prefix[4] - prefix[1] = 9 - 3 = 6
```

And this function builds the prefix array in one pass.

```python
def build_prefix(nums):
    prefix = [0] * (len(nums) + 1)
    for i, x in enumerate(nums):
        prefix[i + 1] = prefix[i] + x
    return prefix
```

The key line is `prefix[i + 1] = prefix[i] + x`: each running total is the previous total plus the current number. The array is one longer than the input because of the leading zero.

*Pause here: the prefix array costs O(n) memory. When is that not worth it?*

When you only ask one range question. Building the array is itself a full pass, so for a single query you might as well just add up the range. Prefix sums pay off when there are many queries over data that doesn't change.

## The mental model

Think of **a car's odometer on a road trip**. At every town you pass, you note the odometer reading in a notebook. That notebook is the prefix array. The distance between town 3 and town 7 is the reading at town 7 minus the reading at town 3. You never re-drive the road to measure it. The leading zero is the reading when you left home. The hash map trick below is like asking, at each town, "did I ever pass a town whose reading was exactly 100 kilometres less than now?" If yes, the stretch since then was exactly 100 kilometres.

Where the analogy breaks: an odometer only goes up. Prefix sums can go down, because array values can be negative. That turns out to be a strength. A sliding window needs the sum to grow as the window grows, so negative numbers break it. Prefix sums don't care about the sign at all, which is exactly why the hash map pattern solves problems where a sliding window can't.

## The patterns, from simple to deep

### 1. Static range sums

**The signal:** "sum of a subarray or range", many range queries, data that doesn't change. Range Sum Query Immutable, LeetCode 303, is the textbook case.

**The idea:** build the prefix array once in O(n) time and O(n) space, then answer each query in O(1) with `prefix[j+1] - prefix[i]`. The `build_prefix` function above is the whole template.

### 2. Prefix sum plus hash map: the killer pattern

**The signal:** "count the subarrays whose sum equals k", or "divisible by k", or "the longest subarray with sum k". Subarray Sum Equals K, LeetCode 560, is the standard.

**The idea:** most medium-level prefix sum problems combine the running sum with a hash map of the sums seen so far. At each position, the question becomes: "how many subarrays ending right here add up to k?" A subarray from some earlier point to here sums to k exactly when the running total now, minus the running total back then, equals k. Rearranged, that means the earlier total was `running - k`. So we keep a count of every running total we have seen, and look up `running - k` in constant time instead of rescanning the past.

This function counts subarrays summing to k in a single pass.

```python
def subarray_sum(nums, k):
    count = 0
    running = 0
    seen = {0: 1}  # empty prefix
    for x in nums:
        running += x
        # if (running - k) was seen before, a subarray summing to k ends here
        count += seen.get(running - k, 0)
        seen[running] = seen.get(running, 0) + 1
    return count
```

The key lines: `seen = {0: 1}` records the empty prefix, the total before any element. `count += seen.get(running - k, 0)` adds one for every earlier point where a valid subarray could have started. The order matters: we look up first, then record the current total, so a subarray never pairs with itself.

**The key insight:** `running - previous_prefix = k` rearranges to `previous_prefix = running - k`. You are looking up the past in O(1) instead of rescanning it. This is structurally identical to how the hash map in Two Sum works: "have I already seen the partner I need?"

**Dry run.** Take `nums = 1, 2, 3` and k of 3. The map starts as zero seen once. After the first number, running is 1. We look for 1 minus 3, which is minus 2. Not there. Record 1. After the second number, running is 3. We look for 3 minus 3, which is 0. It's there once, so the count is 1; that's the subarray `1, 2`. Record 3. After the third number, running is 6. We look for 6 minus 3, which is 3. It's there once, so the count is 2; that's the subarray `3` on its own. The answer is 2.

*Pause here: what breaks if you start with an empty map instead of zero seen once?*

Every subarray that starts at index 0 vanishes. In the dry run, the `1, 2` subarray needed the lookup of 0 to succeed. Without the seed you'd return 1 instead of 2.

For "divisible by k" problems, like Continuous Subarray Sum, LeetCode 523, and Subarray Sums Divisible by K, LeetCode 974, the same pattern keys the map by the running total modulo k. Two prefixes with the same remainder bound a stretch whose sum is a multiple of k. Python's `%` returns a non-negative result for a positive k, so negative numbers don't need special handling there.

Imagine it's 2 a.m. and a billing reconciliation job reports fewer "exact-budget" usage windows than finance counted by hand. Every missing window starts on the first day of the month. That's the missing `{0: 1}` seed, shipped to production.

### 3. Prefix product

**The signal:** a product over ranges, or "everything except me". Product of Array Except Self, LeetCode 238, is the standard.

**The idea:** the answer at position i is the product of everything before i times the product of everything after i. Build a running product from the left and a running product from the right. Division isn't needed, which matters because the problem forbids it and zeros would break it anyway.

This version uses the output array for the left products, then sweeps right to left with a single running variable.

```python
def product_except_self(nums):
    n = len(nums)
    ans = [1] * n
    left = 1
    for i in range(n):
        ans[i] = left          # product of everything before i
        left *= nums[i]
    right = 1
    for i in range(n - 1, -1, -1):
        ans[i] *= right        # times product of everything after i
        right *= nums[i]
    return ans
```

The key lines: in each loop, the answer is written before the current number is folded into the running product, which is what makes it "except self".

### 4. Prefix XOR

**The signal:** XOR of a range, or counting subarrays with a given XOR.

**The idea:** the same trick works because XOR is invertible. **XOR**, short for "exclusive or", undoes itself: anything XORed with itself is zero. So `xor(i..j) = prefix[j] ^ prefix[i-1]`, with the same leading-zero convention removing the special case. The hash map pattern carries over too: look up `running ^ k` instead of `running - k`.

### 5. Two-dimensional prefix sums

**The signal:** sums over rectangles in a matrix, many times. For example, "total requests in this region of a latency heatmap".

**The idea:** `P[r][c]` holds the sum of the rectangle from the top-left corner down to row r and column c. The sum of any rectangle from row r1 to r2 and column c1 to c2 is the big rectangle, minus the strip above it, minus the strip to its left, plus the top-left corner that got subtracted twice. This is called **inclusion-exclusion**.

```
sum(region) = P[r2][c2] - P[r1-1][c2] - P[r2][c1-1] + P[r1-1][c1-1]
```

With a padding row and column of zeros, the minus-one indices never go out of bounds, the same way the leading zero works in one dimension. Building P is O(rows times columns), and each query is O(1).

### 6. Difference array: the inverse

**The signal:** many range updates, then one read at the end. "Car Pooling" and "Corporate Flight Bookings" are the classic examples.

**The idea:** instead of adding a value to every position in a range, write plus the value at the range's start and minus the value just after its end. That's O(1) per update. After all updates, one prefix-sum pass over this difference array materializes the real values. A prefix sum turns "changes" into "totals", so a difference array is the prefix sum run backwards.

This version applies bookings to flights numbered 1 to n.

```python
def corp_flight_bookings(bookings, n):
    diff = [0] * (n + 1)
    for first, last, seats in bookings:
        diff[first - 1] += seats      # range starts here
        diff[last] -= seats           # and stops after here
    out, running = [], 0
    for i in range(n):
        running += diff[i]            # one prefix pass materializes it
        out.append(running)
    return out
```

The key lines are the two `diff` writes per booking, and the final loop, which is just a prefix sum.

## When to reach for prefix sums

Reach for this technique when the problem mentions the sum, product or XOR of a subarray or range. Reach for it when you must count subarrays whose sum equals k or is divisible by k. Reach for it when there are many range queries on data that doesn't change. And reach for the difference array when there are many range updates that are read once at the end.

**Complexity.** Building takes O(n) time and O(n) space. Each range query takes O(1).

## Related LeetCode problems

Range Sum Query Immutable, number 303, is easy. Product of Array Except Self, 238, is medium. Subarray Sum Equals K, 560, is medium. Continuous Subarray Sum, 523, is medium. Product of the Last K Numbers, 1352, is medium.

Quick reference:

- Range Sum Query - Immutable (303) — Easy
- Product of Array Except Self (238) — Medium
- Subarray Sum Equals K (560) — Medium
- Continuous Subarray Sum (523) — Medium
- Product of the Last K Numbers (1352) — Medium

## Practice rep

A timed warmup: twenty-five minutes, pass or fail. One problem, one timer, no notes: **560 Subarray Sum Equals K**, medium.

This is the prefix sum interview problem, because it fuses the technique with a hash map. The count of subarrays is, for each running sum s, how many earlier prefixes equal `s - k`. The load-bearing line is seeding `{0: 1}`. Miss it and every subarray starting at index 0 vanishes.

**Pass:** accepted within 25 minutes, with at most two submissions, an O(n) single pass, and the `{0: 1}` seed in your first draft, not patched in after a wrong answer.

**Fail:** the timer expires, you used O(n²) nested loops, or the seed was debugged in rather than reasoned in.

Rotation for the next warmup cycles: 238, then 523, then 525. From [leveling-system.json](../../leveling-system.json), Levels 1 to 2.
