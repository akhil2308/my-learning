# Prefix Sums

## In one breath

Write down the running total once. After that, the sum of any stretch is one subtraction. Add a hash map of totals already seen and you can count stretches with a given sum in one pass.

## The problem it solves

A dashboard shows daily token usage for each customer and lets users drag a date range. Each drag asks for the total between two days. Looping over the range each time is fine once, but many widgets and many drags mean thousands of repeated additions.

Compute running totals once, and each answer costs one subtraction, however long the range. In Postgres, a sum used as a window function over ordered rows produces exactly this column.

The harder family of questions is "how many stretches add up to exactly some number?" Checking every stretch is slow. The running total turns it into a lookup.

## Building the picture

Take the numbers three, one, four, one and five.

Start a notebook with zero. Add three and write three. Add one and write four. Then eight, nine and fourteen. The notebook reads zero, three, four, eight, nine, fourteen.

Each entry is the total of the numbers before that point. The first entry is zero, the total of nothing.

Now, what do the second, third and fourth numbers add up to? They are one, four and one, which is six. Take the total after the fourth number, nine, and subtract the total before the second number, three. Six.

You subtracted away everything before the stretch. That is the entire idea.

The leading zero earns its place. Without it, a stretch starting at the very beginning needs a special case, because there is nothing to subtract.

The sentence that stays true is short: the entry at any position equals the total of everything before it. Build it so and every range question follows. Most mistakes are a moment of forgetting whether an entry includes the current item.

Try one more by ear. The numbers are two, two and three, so the totals are zero, two, four and seven. The last two items sum to seven minus two, which is five.

## The mental model

Think of the odometer on a road trip. At each town you note the reading. The distance between two towns is the later reading minus the earlier one. You never drive the road again to measure it. The first note is the reading when you left home.

The picture breaks in one place: an odometer only goes up, while running totals can fall if values are negative. The subtraction still works.

The takeaway line is this. Any stretch is the difference of two running totals.

## The types, going deeper

### Range sums on fixed data

**The signal.** Many questions about ranges and data that does not change.

```python
def build_prefix(nums):
    prefix = [0] * (len(nums) + 1)
    for i, x in enumerate(nums):
        prefix[i + 1] = prefix[i] + x
    return prefix

def range_sum(prefix, i, j):          # both ends included
    return prefix[j + 1] - prefix[i]

p = build_prefix([3, 1, 4, 1, 5])
assert range_sum(p, 1, 3) == 6
```

Each total is the previous one plus the current number. The answer for a range is the total just after its end minus the total at its start. The array is one longer than the input.

**What it costs.** One pass and as much extra memory as the input. For a single question, just add the range.

**How it fails.** The data changes. One update means fixing every later total. For many updates and many questions, use a Fenwick tree or a segment tree, which make both take logarithmic time.

### Counting stretches with a given sum

**The signal.** "How many subarrays sum to k?"

A stretch ending here sums to k exactly when the total now minus some earlier total equals k. Turn that around: the earlier total must be the current total minus k. So remember how many times each total has occurred, and look that one up.

```python
def subarray_sum(nums, k):
    count = running = 0
    seen = {0: 1}                      # the empty start
    for x in nums:
        running += x
        count += seen.get(running - k, 0)
        seen[running] = seen.get(running, 0) + 1
    return count

assert subarray_sum([1, 2, 3], 3) == 2
```

Walk it for one, two, three with k equal to three. The map starts with total zero seen once. After one, the total is one. We look for minus two, find nothing and record one. After two, the total is three. We look for zero and find it once: that is the stretch "one, two". After three, the total is six. We look for three and find it once: that is the stretch "three" alone. Two stretches.

Two details matter. The starting entry for zero represents the empty start. Without it, every stretch beginning at the first item is missed. And look up before recording, or a stretch can pair with itself when k is zero.

This is the same move as the classic two sum problem: have I already seen the partner I need?

It works with negative numbers, where a sliding window does not.

### Longest stretch and remainders

For the longest stretch with a given sum, store the first position where each total appeared, not a count. The earliest start gives the longest stretch, so never overwrite it. Record total zero at position minus one.

For "divisible by k," store totals by their remainder. Two totals with the same remainder bound a stretch whose sum is a multiple of k. Python's remainder is never negative for a positive k, which helps. In some other languages you must correct it.

For a balance of zeroes and ones, treat each zero as minus one. Equal numbers then means a sum of zero.

### Product of everything except one

You want, for each position, the product of all other numbers, without division. Multiply everything to the left by everything to the right.

```python
def product_except_self(nums):
    out = [1] * len(nums)
    left = 1
    for i in range(len(nums)):
        out[i] = left
        left *= nums[i]
    right = 1
    for i in range(len(nums) - 1, -1, -1):
        out[i] *= right
        right *= nums[i]
    return out

assert product_except_self([1, 2, 3, 4]) == [24, 12, 8, 6]
```

The first pass writes the product of all earlier numbers. The second, moving backwards, multiplies in the product of all later ones. In each pass you write before including the current number, which is what leaves it out. Division would break on zeroes.

### Exclusive or

The same trick works for exclusive or, because combining a value with itself cancels it. The result for a range is the running value at its end combined with the running value before its start.

### Two dimensions

For sums over rectangles, store for each cell the total of the rectangle from the top left corner to it. Any rectangle is then the big one, minus the part above, minus the part to the left, plus the corner you removed twice. A row and column of zeroes at the edges remove the special cases.

### The reverse: many updates, one read

Suppose many bookings each add seats to a range of flights, and you only need the final numbers. Do not add to every flight. Write a plus at the start of the range and a minus just after its end. One running total at the end produces the answers.

```python
def bookings(items, n):
    diff = [0] * (n + 1)
    for first, last, seats in items:
        diff[first - 1] += seats
        diff[last] -= seats
    out, running = [], 0
    for i in range(n):
        running += diff[i]
        out.append(running)
    return out

assert bookings([(1, 2, 10), (2, 3, 20)], 3) == [10, 30, 20]
```

This is called a difference array. Each update is two writes, whatever the length. Flights are counted from one, and positions from zero.

### Hearing the counting method with negatives

Take one, minus one and one, and count stretches that sum to one. Start with total zero seen once. Read one: the total is one, and we look for zero, found once, so the count is one. Record total one. Read minus one: the total is zero, and we look for minus one, which is absent. Zero has now been seen twice. Read one: the total is one, and we look for zero, seen twice, so add two. The count is three.

Check it. The stretches are the first item alone, the last item alone and all three together. A sliding window could not have found these reliably.

### Hearing the difference array

Three flights, all starting at zero seats. A booking adds ten to flights one and two: write plus ten at the start of the first and minus ten at the start of the third. A second adds twenty to flights two and three: write plus twenty at the second and minus twenty past the end. Now run the total: ten, then thirty, then twenty. Four small writes and one pass replaced every individual addition.

### Memory trade offs

A running total per day is tiny. One per second across thousands of customers is not. Choose the grain you actually query, keep fine detail briefly and roll older data into daily figures. The technique is simple, but deciding what to precompute is the real design question.

## In the real world

Usage reports often precompute daily and monthly totals so that a range is assembled from a few rows. The idea is the same, with the trade that late arriving data forces a recalculation.

Finding the peak number of active sessions uses the difference idea: add one at each start, subtract one at each end, sort by time and run the total.

## Where people get confused

"Sum equals k" with only positive numbers can also be solved by a sliding window. With negatives it cannot. Prefix sums handle both.

Off by one errors nearly all come from mixing the version with a leading zero and the version without. Choose the leading zero.

### When your code gives the wrong answer

A range sum that is off by exactly one item means the two versions of the formula got mixed. A count that misses stretches at the start means the zero entry is absent. A count that is far too high when the target is zero means you recorded the total before looking it up. A longest stretch that is too short means you overwrote the first position of a total.

Test with an empty list, a single item equal to the target, all zeroes and a list with negatives. All zeroes with a target of zero is especially revealing.

### Saying it in thirty seconds

"The sum of a stretch is the difference of two running totals. To count stretches equal to k, I keep how often each total has appeared and look up the current total minus k. One pass, linear memory, and it handles negatives."

### Before you move on

Close the page. Explain why the map starts with zero seen once. Then say what you would store to find the longest stretch instead. Last, name one report in a system you know that recomputes a range from scratch, and say whether a precomputed total would help or whether late arriving data would make it wrong.

### Spotting it in a question

Listen for "subarray," "range," "between two points" or "contiguous," together with "sum," "count" or "equal to." Then ask two things. Is the data fixed while you query it? And can values be negative? Fixed data with many queries points to a precomputed total. A target sum with negatives points to the hash map.

Also notice disguises. "Longest stretch with equal zeroes and ones" never mentions a sum, yet turning zeroes into minus ones makes it one. "Number of stretches with an odd count of ones" is a question about totals and their remainders. When a question is about a property of a whole stretch that you can add up, try a running total before anything else.

Say your plan before coding: what the running value is, what the map stores and why the starting entry is there. Those three statements are most of the solution, and an interviewer can correct you early if one is wrong.

### Before you move on

Close the page and take the numbers five, minus five and five. Say the running totals aloud, including the starting zero. Then count the stretches that sum to zero and check your count by listing them. There are two: the first pair and the second pair.

## Questions to sit with

One. Why the leading zero?

Answer: It is the total of nothing, so ranges starting at the first item need no special case.

Two. Your count is too low on some inputs.

Answer: The empty start is probably missing from the map.

Three. Why not a sliding window for sum equals k?

Answer: With negative numbers, growing or shrinking can move the sum either way, so the window cannot decide.

Four. The data updates constantly.

Answer: Use a Fenwick or segment tree, since prefix arrays need rebuilding.

Five. Longest stretch or count, what do you store?

Answer: First position for longest, number of occurrences for count.

Six. When is a difference array right?

Answer: Many range updates followed by reading the results once.

## Practice

**Task one, twenty five minutes, timed.** Subarray Sum Equals K, LeetCode five hundred and sixty, without notes. **Pass:** accepted in one pass, at most two submissions, with the zero entry in your first draft. **Fail:** nested loops, or the entry added only after a wrong answer.

**Task two, later sessions.** Product of Array Except Self, then Continuous Subarray Sum, then Contiguous Array. **Pass:** you say what the map stores before coding. **Fail:** you guess.

**Task three, thirty minutes.** Write the running total query in Postgres for daily usage. **Pass:** one query gives any range by subtraction. **Fail:** you sum the range again.

## Related docs

- [Sliding window](sliding_window.md)
- [Intervals and monotonic stack](intervals_monotonic_stack.md)
- [Search and analytics](../../system-design/data/search_and_analytics.md)

## Sources

- [Window functions tutorial, PostgreSQL documentation](https://www.postgresql.org/docs/current/tutorial-window.html)
- [Subarray Sum Equals K, LeetCode](https://leetcode.com/problems/subarray-sum-equals-k/)
- [Product of Array Except Self, LeetCode](https://leetcode.com/problems/product-of-array-except-self/)
