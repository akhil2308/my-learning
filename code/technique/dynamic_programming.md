# Dynamic Programming

Recursion that refuses to solve the same small problem twice.

## In one breath

Some problems break into smaller versions of themselves, and those smaller versions keep coming up again and again. Dynamic programming, or DP, is the habit of writing each small answer down the first time you work it out, so the next time you need it you just look it up. That's it. The name sounds grand, but the idea is a notebook of answers you've already worked out. The hard part is never the notebook; it's deciding what each page of the notebook should mean.

## The problem it solves

Here's a backend version. You're writing a capacity planner for a Kubernetes cluster. Node types come in sizes of, say, four, eight and sixteen CPUs, and you need the fewest nodes that add up to exactly a target, like two hundred CPUs. The natural first attempt is recursion: "the fewest nodes for two hundred is one plus the best of the fewest for one ninety-six, one ninety-two, and one eighty-four". It's correct, and it's painfully slow, because the same sub-question, like "fewest nodes for one sixty", gets asked through thousands of different routes. The recursion tree keeps re-answering identical questions.

**DP is recursion plus never solving the same subproblem twice.** If a brute-force recursion keeps re-answering identical questions, you either cache the answers, which is called memoization, or you build them from the bottom up in a table, which is called tabulation. Either way, the exponential tree collapses into a table you fill once.

DP applies when a problem has two properties. First, **overlapping subproblems**: the recursion tree revisits the same states. Second, **optimal substructure**: the best answer is built from the best answers to smaller inputs. In practice it shows up in diffing tools, which use edit distance; in spell checkers; in route and cost planning; in sequence alignment; and in a huge share of "minimum cost" or "number of ways" interview questions.

## Building the picture

Let's use the simplest example there is: Climbing Stairs, LeetCode 70. You can climb one or two steps at a time. How many distinct ways are there to reach step n?

Think about your very last move. You either arrived from step n minus one, with a single step, or from step n minus two, with a double step. So the ways to reach n are the ways to reach n minus one plus the ways to reach n minus two. With one step there's one way, and with two steps there are two ways: one plus one, or a single two.

Now watch the waste in plain recursion. To get the answer for step five, you ask for four and three. Four asks for three and two. So "three" is computed twice already, and as n grows, the repeats multiply until the work roughly doubles with every extra step. Writing each answer down kills the repeats.

Here are both styles side by side. The first is the plain recursion with a cache added on top; the second builds upwards with two rolling variables:

```python
# Top-down: brute force recursion + @cache. Easiest to derive.
from functools import cache

@cache
def climb(n):
    if n <= 2:
        return n
    return climb(n - 1) + climb(n - 2)

# Bottom-up + space optimized: two rolling variables.
def climb(n):
    a, b = 1, 2
    for _ in range(3, n + 1):
        a, b = b, a + b
    return b if n > 1 else a
```

In the top-down version, the `@cache` decorator from the `functools` module stores every result by its argument, so each step number is computed once. In the bottom-up version, `a` and `b` hold the answers for the two previous steps. Each loop iteration slides them forward: the new `b` is their sum. For step five, you go from one and two, to two and three, to three and five, to five and eight. The answer is eight. The final line handles n equal to one, where the loop never runs.

The practical tip: **when you're stuck, write the plain recursion first, confirm it's correct, then put `@cache` on it.** Convert to bottom-up only if you need to.

That gives a five-step recipe you can run on any DP problem.

1. Define the state. What does `dp[i]`, or `dp[i][j]`, mean in plain English? This is about eighty percent of the work.
2. Write the recurrence. How does `dp[i]` depend on smaller states?
3. Set the base cases. What are the trivially known answers?
4. Choose the order. Memoize top-down, which is easy and natural, or tabulate bottom-up, which is faster and enables space optimization.
5. Optimize space. If `dp[i]` only needs the previous one or two entries, keep two variables instead of a whole array.

*Pause here: in Climbing Stairs, what does one entry of the table actually mean, in one sentence?*

"The number of distinct ways to stand on step i." If you can't say a sentence like that for your table, you're not ready to write the recurrence yet. That sentence is step one of the recipe, and it's the step people skip.

## The mental model

Think of a restaurant kitchen during service. Lots of dishes share the same base components: a tomato sauce, a stock, a dough. A bad kitchen makes the sauce from scratch every time an order needs it. A good kitchen does prep work: it makes each base once, labels it, and puts it in a container on the shelf. When an order comes in, the cook assembles it from what's already on the shelf.

Here's how it maps. A dish is the problem you were asked. A base component is a subproblem. The labelled container is a table entry, and the label is your state definition. "This dish is sauce plus pasta plus cheese" is the recurrence. The things you never have to cook, like salt and water, are the base cases. Top-down memoization is the cook who makes a sauce the first time an order needs it, then keeps it for the next order. Bottom-up tabulation is the morning prep shift that makes every base in order before service begins.

Where the analogy breaks: a kitchen only preps what's on the menu. Bottom-up DP often fills in every entry of the table, including ones the final answer never needed. Top-down only computes what's actually reached, which is one reason it's sometimes the better choice.

## The types, going deeper

Most DP problems are variations on five core patterns. Learn these, and new problems start looking familiar.

### Linear DP: House Robber, LeetCode 198

The signal is a single row of items where you choose some, under a rule about neighbours, to maximize a total. In House Robber, you can't rob two adjacent houses. The state: `dp[i]` is the maximum money using houses zero through i. At each house you have two choices: skip it and keep the best so far, or rob it and add its money to the best from two houses back.

This code keeps only the two numbers it needs, rolling them forward:

```python
def rob(nums):
    prev, curr = 0, 0
    for x in nums:
        prev, curr = curr, max(curr, prev + x)  # skip house i, or rob it
    return curr
```

`curr` is the best total up to the previous house, and `prev` is the best up to the house before that. The max chooses between skipping the current house, which keeps `curr`, and robbing it, which gives `prev` plus its money.

Dry run on houses worth two, seven, nine, three and one. After the house worth two, the best is two. After seven, the best is seven. After nine, it's the larger of seven, or two plus nine, so eleven. After three, it's the larger of eleven, or seven plus three, so it stays eleven. After one, it's the larger of eleven, or eleven plus one, so twelve. The answer is twelve.

### Unbounded knapsack: Coin Change, LeetCode 322

The signal is "build up an amount from items you can reuse as often as you like", asking for the fewest items or the number of ways. That's the Kubernetes node problem from earlier. The state: `dp[a]` is the fewest coins to make amount a.

This code fills the table from zero upwards, trying every coin as the last coin:

```python
def coin_change(coins, amount):
    dp = [float('inf')] * (amount + 1)
    dp[0] = 0
    for a in range(1, amount + 1):
        for c in coins:
            if c <= a:
                dp[a] = min(dp[a], dp[a - c] + 1)
    return dp[amount] if dp[amount] != float('inf') else -1
```

Every entry starts at infinity, meaning "not reachable yet", and amount zero needs zero coins. For each amount, the recurrence says: if the last coin was c, the total is one plus the best for the amount minus c. If the final entry is still infinity, the amount can't be made, so return minus one.

Dry run with coins one, two and five. Amount one needs one coin, and amount two needs one coin. Amount three is two plus one, so two coins, and amount four is two plus two, also two coins. Amount five is a single five-coin. Amount six is five plus one, two coins. Continue to eleven and you get five plus five plus one: three coins.

### Two-sequence DP: Longest Common Subsequence, LeetCode 1143

The signal is two strings or two sequences, and a question about how they line up. The state: `dp[i][j]` is the length of the longest common subsequence of the first i characters of the first string and the first j characters of the second. A subsequence keeps the order but may skip characters.

This code fills a grid one row at a time:

```python
def lcs(s1, s2):
    m, n = len(s1), len(s2)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if s1[i-1] == s2[j-1]:
                dp[i][j] = dp[i-1][j-1] + 1
            else:
                dp[i][j] = max(dp[i-1][j], dp[i][j-1])
    return dp[m][n]
```

The grid has an extra row and column of zeros, standing for "an empty prefix", which is the base case. If the current characters match, you extend the best answer from the diagonal by one. If they don't, you take the better of dropping a character from either string. For "abcde" and "ace", the matches on a, c and e give three.

Edit Distance, LeetCode 72, is this same grid with different transitions: insert, delete and replace, each costing one. It's also, roughly, the idea behind line-based diff tools.

### Grid DP: Unique Paths, LeetCode 62

The signal is a grid where you move only right or down and count paths or minimize a cost. The recurrence: the ways to reach a cell are the ways to reach the cell above plus the ways to reach the cell to the left.

This code fills the grid with that sum, starting from a top row and left column of ones:

```python
def unique_paths(m, n):
    dp = [[1] * n for _ in range(m)]
    for i in range(1, m):
        for j in range(1, n):
            dp[i][j] = dp[i-1][j] + dp[i][j-1]
    return dp[m-1][n-1]
```

The first row and first column are all ones, because there's only one way to walk along an edge. For a three by three grid, the bottom-right cell ends up at six.

### Subsequence DP: Longest Increasing Subsequence, LeetCode 300

The signal is a single sequence and "longest" or "longest increasing". The state: `dp[i]` is the length of the longest increasing subsequence that ends exactly at index i. Insisting that it ends at i is what makes the recurrence possible: you look back at every earlier, smaller element and extend its best by one. That costs order of n squared.

This code is the straightforward order n squared version:

```python
def length_of_lis(nums):
    dp = [1] * len(nums)
    for i in range(len(nums)):
        for j in range(i):
            if nums[j] < nums[i]:
                dp[i] = max(dp[i], dp[j] + 1)
    return max(dp, default=0)
```

Every element on its own is a subsequence of length one. For each i, the inner loop checks every earlier smaller value and extends it.

There's a faster order n log n version, based on the patience sorting idea. You keep a list of the smallest possible "tail" value for an increasing subsequence of each length, and binary search where each new number fits:

```python
from bisect import bisect_left

def length_of_lis_fast(nums):
    tails = []
    for x in nums:
        i = bisect_left(tails, x)
        if i == len(tails):
            tails.append(x)
        else:
            tails[i] = x
    return len(tails)
```

`bisect_left` finds the first tail that's at least x. If x is bigger than every tail, it extends the longest subsequence. Otherwise it replaces that tail with a smaller value, which leaves more room to grow later. The length of `tails` is the answer, although the list itself is not necessarily a real subsequence.

*Pause here: Coin Change and Climbing Stairs look different. Why are they really the same shape?*

Both say "the answer for this amount depends on the answers for this amount minus each allowed step". In Climbing Stairs, the steps are one and two, and you add the counts. In Coin Change, the steps are the coin values, and you take the minimum. Once you see "the last move" as the choice, a whole family of problems collapses into one.

### Spotting it, and telling it apart

The phrases that should make you think of DP are: "count the number of ways to", "the minimum or maximum cost, path, or length to reach", and decision questions like "can you partition, form, or reach". The deeper signal is that there are choices at each step, brute force is exponential, and the inputs go up to roughly a few thousand, which is small enough for a table.

DP sits between two neighbours. **Greedy** is when the locally best choice is provably safe for the whole problem, so you don't need a table at all. **DP** is when you must consider several choices, but the subproblems repeat, so you cache them. **Backtracking** is when you need to list the actual solutions, and the subproblems don't collapse into each other. See [backtracking](backtracking.md) for that side.

## In the real world

Text comparison tools find what changed between two files using the same family of tables as the longest common subsequence. Planners that choose a cheapest mix of machine sizes are coin change in disguise.

Imagine such a planner works in testing for targets of a few hundred processors, then someone asks for ten thousand. The memoised recursion goes ten thousand calls deep, passes Python's limit of about a thousand and fails. A bottom up table has no call stack, so it handles the same input. That is the main practical reason to convert.

## Questions to sit with

One. What two properties make a problem suit dynamic programming?

Answer: The same smaller problems recur, and the best answer is built from best answers to smaller ones.

Two. Why does greedy fail for some coin sets?

Answer: With coins one, three and four and a target of six, taking four first gives three coins, while two threes are better.

Three. Top down or bottom up?

Answer: Top down is easy to write from the recurrence and computes only what is needed. Bottom up avoids deep recursion and often allows less memory.

Four. How do you find the state?

Answer: Ask what you must know about the past to make the next decision, and keep only that.

Five. When can you shrink the table?

Answer: When each row depends only on the previous one or two, keep just those.

Six. The interviewer wants the actual choices, not just the best value.

Answer: Record which option won at each state, then walk back from the end.

## Where people get confused

Memoisation is not a different idea from the table. Both store answers to subproblems.

And a recurrence that you cannot say in one English sentence is usually not ready to be coded.

## Practice

Timed warmup, 25 minutes, pass or fail. One problem, one timer, no notes: **LeetCode 322, Coin Change, Medium, 25 minutes.**

This is unbounded knapsack, bottom-up: the entry for an amount is the minimum, over all coins, of the entry for that amount minus the coin, plus one. The entry for zero is zero, everything else starts at infinity, and the answer is the entry for the target, or minus one. State the recurrence in English before typing: "the fewest coins for amount a is one plus the best over each choice of last coin."

**Pass:** accepted within 25 minutes, with two submissions or fewer, the recurrence written as a comment before the loop, and an order of amount times coins tabulation, with no naive recursion hitting the time limit.

**Fail:** the timer expires, you write a memoized recursion that blows the stack at an amount of ten to the fourth, and you should know why tabulation dodges that, or the minus one case gets patched in after a wrong answer.

Rotation for the next warmup cycles: 198, then 300, then 416, then 139. This comes from the leveling system file, Level 5.

### More problems

- Climbing Stairs, number 70, Easy.
- House Robber, number 198, Medium.
- Coin Change, number 322, Medium.
- Longest Increasing Subsequence, number 300, Medium.
- Longest Common Subsequence, number 1143, Medium.
- Edit Distance, number 72, Medium.
- Partition Equal Subset Sum, number 416, Medium.

## Related docs

- [Backtracking](backtracking.md)
- [Prefix sums](prefix_sum.md)
- [Capacity estimation](../../system-design/resilience/capacity_estimation.md)

## Sources

- [Coin Change, LeetCode](https://leetcode.com/problems/coin-change/)
- [Longest Common Subsequence, LeetCode](https://leetcode.com/problems/longest-common-subsequence/)
- [functools cache, Python documentation](https://docs.python.org/3/library/functools.html#functools.cache)
