# Generating Permutations by Swapping

## In one breath

A permutation is one ordering of a set of items. To list them all, choose which item goes first, then solve the same problem for the rest. Swapping does the choosing, and swapping back restores the list so the next choice starts clean.

## The problem it solves

You have the letters A, B and C and want every order they can be written in. With three letters you can do it by hand: six orders. With eight there are over forty thousand, and hand listing is hopeless.

You need a method that produces every order exactly once, without repeats and without gaps. The same shape appears when trying every visiting order for a few delivery stops, every order of a few test steps or every arrangement in a puzzle.

## Building the picture

Think of three empty positions in a row.

For the first position there are three choices. Whatever you choose, two items remain for the second position, and then one for the third. Three times two times one is six. In general the count is the factorial of the number of items.

Now draw those choices as a tree. The top has three branches, one for each first letter. Each of those has two branches, and each of those has one. Every path from top to bottom is one ordering. Generating permutations means walking this whole tree.

How do we keep track of what is still unused? One neat way is to use the list itself. Everything to the left of a marker is already fixed. Everything from the marker onwards is still available. To choose an item for the marked position, swap it into that position. Then move the marker one step and repeat.

When we return from that branch, we must undo the swap. Otherwise the next choice starts from a disturbed list, and we get repeats and gaps. Undoing a choice is called backtracking.

There is one sentence that stays true throughout, and it is worth saying aloud. When the method starts working on a position, everything before that position is fixed, and everything from there on is a pool of unused items. This is called an invariant. If you can state it, you can rebuild the code.

Check it against the steps. Swapping an item from the pool into the marked position keeps the sentence true for the next position. Swapping it back returns the pool to how it was. The base case is simply the moment when the pool is empty.

## The mental model

Picture seating friends in a row of chairs for a photo.

You decide who takes the first chair, then arrange everyone else in the remaining chairs. After taking that photo, you send the person in the first chair back to their old spot and seat someone else there.

The rule that matters is returning everyone to where they were before trying the next person. Skip it and you lose track of who has already had a turn.

The picture breaks in that a computer does this far faster than people can, but the number of photos still explodes.

The takeaway line is this. Choose, explore, undo.

## The types, going deeper

### The swapping method

```python
def permute(items, index, result):
    if index == len(items):
        result.append("".join(items))
        return
    for i in range(index, len(items)):
        items[index], items[i] = items[i], items[index]   # choose
        permute(items, index + 1, result)                 # explore
        items[index], items[i] = items[i], items[index]   # undo

result = []
permute(list("ABC"), 0, result)
assert result == ["ABC", "ACB", "BAC", "BCA", "CBA", "CAB"]
```

The index says which position we are filling. The loop tries every remaining item there. When the index reaches the end, every position is filled, so we save a copy.

The copy matters. The list keeps changing, so saving the list itself would leave you with many references to one object, all showing its final state. Joining into a string makes a fresh value.

**What it costs.** There are factorial many results, and each takes time proportional to its length to copy. The recursion goes only as deep as the number of items.

### Walking through three letters

Start with A B C and index zero.

At position zero we first swap A with itself. At position one we swap B with itself, and position two has only C, so we record ABC. Back at position one, we swap B and C, giving A C B, and record it. Then we swap them back.

Return to position zero. Undo the trivial swap, then swap A with B, giving B A C. The same process records BAC and then BCA. Swap back to A B C.

Finally swap A with C, giving C B A. That records CBA and then CAB. Swap back, and the list is exactly as it began.

Notice the order of results. CBA comes before CAB, so swapping does not produce dictionary order. If you need sorted output, sort at the end.

### Repeated letters

With the letters A, A and B, the method produces each ordering twice, because it treats the two A items as different. The fix is to remember, at each position, which values have already been tried there.

```python
def permute_unique(items, index, result):
    if index == len(items):
        result.append("".join(items))
        return
    tried = set()
    for i in range(index, len(items)):
        if items[i] in tried:
            continue
        tried.add(items[i])
        items[index], items[i] = items[i], items[index]
        permute_unique(items, index + 1, result)
        items[index], items[i] = items[i], items[index]

result = []
permute_unique(list("AAB"), 0, result)
assert result == ["AAB", "ABA", "BAA"]
```

The set is created fresh for every position, so it only blocks repeats among siblings in the tree. Removing duplicates after generating also works, but does all the wasted work first.

### The used flags method

Another way keeps the original list unchanged and marks which items are taken. You build a path, add an unused item, recurse, then remove it and clear the mark. If you first sort the input and loop in order, the results come out in dictionary order.

**When to pick which.** Swapping needs no extra marks. Used flags are easier to adapt when there are rules, such as one item must not follow another, or when order matters.

### The library

Python's itertools module has a permutations function. It yields results one at a time, so you do not hold them all in memory. It treats items as different by position, so repeated letters give repeated results. In real code, use it. Write your own when you need to cut branches early.

Pause here. How many calls reach the saving step for four distinct letters? Twenty four, one for each ordering.

### Hearing the method without the code

Imagine writing it on a whiteboard while talking. The function takes the list, the position we are filling and a place to collect answers. First it asks whether the position has gone past the end. If so, every place is filled, so it copies the current list into the answers and returns.

Otherwise it loops over every spot from the current position to the end. For each one it does three things in order. It brings that item into the current position. It calls itself for the next position. Then it puts the item back.

Notice that the loop starts at the current position, not at the next one. That first turn swaps an item with itself, which means "keep this item here." Start one later and you lose every ordering where an item stays put.

### How recursion remembers

Each call waits while the calls below it finish. It remembers its own position and loop counter. These waiting calls form a stack. When the call below returns, the one above continues exactly where it paused, and its very next action is the undo.

So for three letters, at most four calls are waiting at once: one for each position and one that saves. The tree is wide, but the stack is shallow.

### A version that does not copy strings around

In Python you can write the method as a generator, which hands out one ordering at a time and pauses. This is useful when you want the first ordering that passes a test. You stop as soon as you find it, without building the rest. The catch is the same as before: hand out a copy, because the list will change when the generator resumes.

## In the real world

Suppose you must visit eight places and want the shortest round. Fixing the start leaves a little over five thousand orders, which a program checks instantly. With fifteen places it is tens of billions, and trying them all is no longer sensible. You would use dynamic programming or a good approximate method instead.

That is the practical lesson. Permutations are fine for tiny inputs. A problem with about ten items or fewer is a hint that trying every order is acceptable.

The other lever is pruning. If a partial order already breaks a rule or is already longer than your best answer, stop there. A whole subtree disappears.

## Where people get confused

Permutations are orders. Combinations are selections where order does not matter. Choosing two of A, B and C gives three combinations, but six ordered pairs.

Forgetting the second swap is the classic bug. Saving the list without copying is the other.

### Telling it apart in an interview

The wording gives it away. "All arrangements," "all orderings" or "every possible order" point here. "All groups" or "choose some of" point to subsets. "How many ways" may need only a formula or dynamic programming, and listing them would waste time.

Say the size out loud before coding. "Ten items is about three and a half million orderings, which is acceptable. Twenty is not." That one sentence shows you thought about cost first.

### When your code gives the wrong answer

Each bug has its own signature, so learn to read the output. If every saved ordering is identical to the starting one, you saved the list itself and not a copy. If you get too few results, or the same one twice, you probably forgot the second swap. If you only see orderings where the first item never stays first, your loop starts one step too late.

If the program runs forever or crashes with a recursion error, check that the recursive call moves to the next position. Passing the loop counter plus one, instead of the current position plus one, is a very common slip. It gives fewer results than expected and looks almost right, which makes it hard to spot.

The fastest way to find any of these is to trace two letters by hand. Two letters should give two orderings, and you can follow every step in a minute. Print the position and the list on entering each call, indented by depth, and the tree appears on your screen.

### Saying it in thirty seconds

Here is a compact answer to rehearse. "I fill positions from left to right. For each position I try every item not yet used, by swapping it in, recursing and swapping back. There are factorial many results, each costing linear time to copy. With repeated values I skip any value already tried at that position."

### Before you move on

Close the page and say the three steps for one level of the tree: bring an item into the position, arrange everything after it and put the item back. Then say why the third step exists. If you can do both without looking, you own the pattern. If the third step is fuzzy, trace two letters once more, because every backtracking problem rests on that same step.

## Questions to sit with

One. Why swap back?

Answer: So every branch at this level starts from the same arrangement. Without it, some items get tried twice and others never.

Two. What is the time cost?

Answer: The number of items times their factorial, since there are factorial many results and each is copied.

Three. Why is extra memory for recursion small when the output is huge?

Answer: Only one path of the tree is active at a time. Depth equals the number of items. The results are what take the space.

Four. The input has repeated letters.

Answer: Skip values already tried at the current position.

Five. An interviewer wants the next ordering in dictionary order, not all of them.

Answer: Scan from the right for the first item smaller than its neighbour, swap it with the smallest larger item to its right and reverse the tail. That is linear time.

Six. When should you not generate permutations at all?

Answer: When the input is large, or when you only need a count or a best value that can be computed without listing every order.

## Practice

**Task one, fifteen minutes.** Draw the tree for three letters by hand, marking each swap and undo. **Pass:** six leaves and the list restored at the end. **Fail:** you copy the order from this page.

**Task two, twenty minutes.** Write the swapping method from memory on a blank file. **Pass:** it returns twenty four results for four letters with no repeats. **Fail:** you look before finishing.

**Task three, twenty five minutes.** Solve Permutations Two on LeetCode. **Pass:** accepted, and you can explain where duplicates are skipped. **Fail:** you remove duplicates only at the end.

## Related docs

- [Combinations and subsets](combinations.md)
- [Backtracking](technique/backtracking.md)
- [Dynamic programming](technique/dynamic_programming.md)

## Sources

- [itertools, Python documentation](https://docs.python.org/3/library/itertools.html)
- [Permutations, LeetCode](https://leetcode.com/problems/permutations/)
- [Permutations Two, LeetCode](https://leetcode.com/problems/permutations-ii/)
