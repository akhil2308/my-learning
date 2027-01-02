# Generating Subsets with Bits

## In one breath

A subset is any selection from a set, including nothing and everything. Each item is either in or out, which is exactly what one binary digit can say. So counting from zero upwards in binary lists every subset.

## The problem it solves

You have the letters a, b and c and want every possible selection. The order inside a selection does not matter, so "ab" and "ba" are the same.

The same need appears when trying every group of optional features, every way to pick items within a budget or every set of flags in a test.

This is often loosely called "all combinations." Strictly, a combination means a selection of a fixed size, and the collection of all selections of every size is called the power set.

## Building the picture

Stand in front of three switches, one for each letter. A switch that is on means the letter is included.

How many different settings are there? Each switch has two positions, so two times two times two, which is eight. With n switches it is two to the power n.

Now notice that the settings of three switches are exactly the three digit binary numbers, from zero zero zero up to one one one. So we do not need clever logic to find them all. We count from zero to seven, and read each number as a set of switches.

To read a number, we ask about one digit at a time: is digit zero on, is digit one on and so on. The computer answers that with a bit mask, which is a number with a single digit switched on. Combining the number with the mask keeps only that digit.

One detail trips people up. Digit zero is the rightmost one. In our code, digit zero stands for the first letter, a.

The sentence that stays true is this. Each number from zero up to the last one describes exactly one subset, and each subset is described by exactly one number. Nothing can be missed, because we count without gaps. Nothing can repeat by position, because no two numbers have the same digits.

That one to one match is why the method is so reliable. There is no undo step and nothing to remember between numbers.

## The mental model

Think of ordering a pizza with three optional toppings. A tick or a blank next to each topping describes one pizza. Every possible pattern of ticks is every possible pizza.

The picture breaks when toppings can be doubled, because then a tick is not enough and you need more than two states per item.

The takeaway line is this. One item, one yes or no, one bit.

## The types, going deeper

### The bit mask method

```python
def subsets(s):
    n = len(s)
    found = set()
    for mask in range(1 << n):           # 0 up to 2 to the n, minus 1
        chosen = ""
        for j in range(n):
            if mask & (1 << j):          # is digit j switched on?
                chosen += s[j]
        found.add(chosen)
    return sorted(found, key=lambda x: (len(x), x))

assert subsets("abc") == ["", "a", "b", "c", "ab", "ac", "bc", "abc"]
```

The outer loop visits every number. Shifting one left by n places gives two to the power n. The inner loop checks each digit and takes the matching letter.

The set removes repeated strings, and the final sort orders them by length and then alphabetically. So the function returns a sorted list, not the set.

### Walking through three letters

Mask zero, written zero zero zero, chooses nothing. Mask one, zero zero one, has only the rightmost digit on, which is digit zero, so it chooses a. Mask two, zero one zero, chooses b. Mask three, zero one one, chooses a and b.

Mask four chooses c. Mask five chooses a and c. Mask six chooses b and c. Mask seven chooses all three.

Reading the binary number left to right and matching it to a, b and c gives the wrong answer. Match from the right.

### Repeated letters

With "aab", the two a items are separate switches, so "a" appears from two different masks. The set removes that repeat. Order is preserved from the input, so sort the input first if letters may be scattered. Otherwise "aba" could yield both "ab" and "ba".

**What it costs.** Time is proportional to n times two to the n. Twenty items give about a million subsets, which is fine. Forty give about a trillion, which is not.

### The recursive method

At each item, decide to skip it or take it.

```python
def subsets_recursive(items, index=0, path=()):
    if index == len(items):
        return [path]
    without = subsets_recursive(items, index + 1, path)
    with_it = subsets_recursive(items, index + 1, path + (items[index],))
    return without + with_it

assert len(subsets_recursive("abc")) == 8
```

Each call branches in two, and the leaves are the subsets.

**When to pick which.** Bits are short and have no recursion. Recursion is better when you want to stop early, for instance when a running total already exceeds the budget.

### Only a fixed size

If you need selections of exactly two items, do not generate all and filter. Use the combinations function from Python's itertools, or a recursion that only picks items after the last one chosen. Like the other itertools functions, it treats items as different by position.

### Useful bit habits

To test an item, combine the mask with its bit. To add it, use the "or" operation. To remove or flip it, use the exclusive or, or combine with the inverted bit. The number of chosen items is the number of ones in the mask.

Pause here. Which mask picks only the third letter of four? The one whose digit two is on, which is the number four.

### Hearing the method without the code

The function takes a string and finds its length. It makes an empty set to collect results. Then it counts from zero up to two to the power of the length, stopping just before it.

For each count it starts with an empty selection. It then looks at each position in the string in turn. For position zero it asks whether the lowest digit of the count is on. For position one it asks about the next digit, and so on. Whenever the answer is yes, it adds the letter at that position.

When all positions have been checked, the selection goes into the set. After the counting ends, it sorts the selections, shortest first, and returns them.

### Why the masks work

Shifting the number one to the left by a few places produces a number with a single one in that place. One shifted by zero is one. Shifted by one it is two, and shifted by two it is four. Combining any count with such a mask using the "and" operation gives zero if that digit is off and something other than zero if it is on. Python treats zero as false, so the test reads naturally.

### Walking through the recursive method

With a, b and c, the first call decides about a. One branch goes on without it, the other takes it. Each of those decides about b, giving four paths. Each of those decides about c, giving eight endpoints. Each endpoint holds the letters taken on the way down.

The skip branch is explored first, so the empty selection comes out first and the full one last. Compare that with the counting method: both visit eight selections, in different orders.

### Stopping early

Suppose each item has a price and you may spend at most a hundred. In the recursive method, once the running total passes a hundred, you return immediately. Every selection that contains those items would also be too expensive, so the whole branch can go. This relies on prices never being negative. The counting method has no branches to cut, so it checks every number anyway.

## In the real world

Suppose a warehouse has fifteen optional packages and you want the most valuable load under a weight limit. There are about thirty three thousand selections. Try them all and keep the best. No cleverness needed.

With a hundred packages that approach is impossible, and you turn to dynamic programming, which reuses work across selections that reach the same weight.

Masks also serve as compact memory. A single integer can record which of up to a few dozen tasks are done, and can be used as a dictionary key. This is the basis of dynamic programming over subsets.

## Where people get confused

Subsets ignore order. Permutations care about order. For three items there are eight subsets and six full orderings.

The empty selection counts. Forgetting it, or being surprised by it, is common. If a question says non empty, start the loop at one.

### Telling it apart in an interview

Listen for "all subsets," "any group of" or "pick some of these." Then ask two things. Does order matter? If it does, you are in permutations. Can an item be used more than once? If it can, a single bit per item is not enough, and you need a recursion that may stay on the same item.

Say the size before you code. Twenty items means about a million selections. Thirty means about a billion. Those two numbers let you judge a constraint at a glance.

### When your code gives the wrong answer

If you are missing the full selection, your counting stopped one short: the range must go up to two to the power of n, not including it, so the last number is all ones. If you get only single letters, you probably compared the count with the position instead of testing a bit. If the selections look mirrored, you read the binary digits from the wrong end.

Another slip is using the plus operator or a power symbol carelessly with shifts. A shift happens after addition in Python, so put brackets around it when you mix them. And if two selections that should be equal both appear, such as "ab" and "ba", the input had repeated letters that were not next to each other.

Test with the empty string too. It has exactly one subset, which is the empty one. A function that returns nothing there has a bug in its understanding, even if it passes other cases.

### Splitting a large problem in half

When the list is about forty items, there is a clever middle path. List all subset totals for the first half, and separately for the second half. Each list has about a million entries. Sort one, and for every total in the other, search for the best partner. This is called meet in the middle. It turns a trillion checks into tens of millions.

### Saying it in thirty seconds

"Each item is in or out, so there are two to the n subsets. I can count through all masks and read each bit, or recurse with a skip branch and a take branch. The cost is n times two to the n. Recursion lets me prune."

### Before you move on

Close the page and answer three things aloud. How many subsets do four items have? Which mask selects the first and third items? What makes the method complete, so that no selection is missed? The answers are sixteen, the number five, and the fact that counting visits every pattern of bits exactly once.

If the middle one took a while, practise reading masks from the right. Write five as zero one zero one, then point at each digit and name the item it stands for. A minute of that removes the most common mistake with this method.

Finally, say how you would change the function to return only selections of two items, and why filtering all of them is wasteful when the list is long.

## Questions to sit with

One. Why are there two to the n subsets?

Answer: Each item has two independent choices, and independent choices multiply.

Two. Which letter does the rightmost binary digit stand for here?

Answer: The first one, because digit j selects the letter at position j.

Three. Why might the function still produce "ab" and "ba"?

Answer: If equal letters are apart in the input, the same letters can be picked in different order. Sort the input first.

Four. When is recursion better than masks?

Answer: When you can abandon a branch early and skip all the subsets under it.

Five. How would you list all subsets of one particular mask?

Answer: Start with the mask, repeatedly subtract one and combine with the mask, until zero, then include zero.

Six. An interviewer says the list has thirty items. Do you enumerate?

Answer: About a billion selections is too slow in Python. Look for dynamic programming, or split the list in halves and combine them.

## Practice

**Task one, ten minutes.** Write all eight masks for three letters and the subset for each, without running code. **Pass:** all eight correct. **Fail:** you read the digits from the left.

**Task two, twenty minutes.** Write both methods from memory. **Pass:** they agree for "abcd". **Fail:** one misses the empty set.

**Task three, twenty five minutes.** Solve Subsets Two on LeetCode. **Pass:** accepted and you can say how duplicates are avoided. **Fail:** you cannot explain it.

## Related docs

- [Permutations](Permutation.md)
- [Backtracking](technique/backtracking.md)
- [Dynamic programming](technique/dynamic_programming.md)

## Sources

- [itertools, Python documentation](https://docs.python.org/3/library/itertools.html)
- [Subsets, LeetCode](https://leetcode.com/problems/subsets/)
- [Subsets Two, LeetCode](https://leetcode.com/problems/subsets-ii/)
