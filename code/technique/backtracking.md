# Backtracking

Systematic trial and error: make a choice, see where it leads, and undo it the moment it can't work.

## In one breath

Backtracking is how you'd solve a maze with a piece of chalk. You walk down a path, and at every fork you pick one way. If you hit a dead end, you walk back to the last fork and try the next way. You never give up on the whole maze; you only give up on the last choice you made. In code, you build an answer one decision at a time, and as soon as a decision can't lead anywhere good, you undo it and try the next one.

## The problem it solves

Some questions have no formula. "List every way to split this team into pairs." "Give me all the valid orderings of these steps." "Fill this Sudoku." There is nothing to compute directly; you have to explore the options.

Here's a backend version. Say you're building a feature-flag rollout tool, and a product manager asks for every combination of flags that passes a set of compatibility rules, because QA wants to test each one. The naive approach generates every combination, then filters out the bad ones. For five flags that's thirty-two combinations, which is fine. At twenty-five flags it's over thirty million, and most of them break a rule within the first two or three flags you set. **Backtracking explores every possibility, but it prunes dead branches early** instead of generating everything and filtering at the end. The moment flag A and flag B clash, you stop building every combination that starts with that pair.

You reach for it when a problem asks for all solutions, or any one valid solution, and there is no shortcut: permutations, combinations, subsets, partitions, and board puzzles like N-Queens, Sudoku and Word Search. It's also the default for constraint problems that have no greedy or dynamic programming structure. Interviewers love it because the code is short but the bugs are subtle.

## Building the picture

Underneath, backtracking is depth-first search over a "decision tree". The root is "no choices made yet". Each branch is one choice. Each path from the root down is a partial answer, and the leaves are complete answers or dead ends.

Let's follow the subsets of the list one, two, three. We start with an empty path, and an empty set is a valid subset, so we record it. Now we choose one, giving the path "one", and record it. From there we choose two, giving "one, two", record it, then choose three, giving "one, two, three", and record it. Nothing is left to add, so we return and undo the three. We're back at "one, two" with nothing more to try, so we undo the two. Now at "one", we try three instead, giving "one, three", record it, undo it, and undo the one. Back at the empty path we try two, giving "two" and then "two, three", and finally "three". That's eight subsets, and the path was the same single list the whole time, growing and shrinking.

That growing and shrinking is the whole trick. Every backtracking problem is the same skeleton with different blanks filled in. Here is the universal template:

```python
def backtrack(path, choices):
    if is_solution(path):          # 1. Base case
        results.append(path[:])    #    (copy! path gets mutated)
        return
    for choice in choices:         # 2. Iterate options at this level
        if not is_valid(choice):   # 3. Prune invalid branches
            continue
        path.append(choice)        # 4. Choose
        backtrack(path, next_choices)  # 5. Explore
        path.pop()                 # 6. Un-choose (the "backtrack")
```

Step one is the base case: if the path is a complete answer, save it. Notice the copy, `path[:]`. Because the same list keeps changing, saving the list itself would leave you with a results list full of references to one list that ends up empty. Step two loops over the options at this level. Step three skips options that can't work, and that's where pruning lives. Steps four, five and six are **choose, explore, un-choose**, and that triple is the entire technique. Step four and step six must be perfect mirrors of each other: whatever you changed going down, you restore exactly on the way back up.

*Pause here: why is the copy on the base case line so important, when everything else mutates in place?*

Because the mutation is what makes backtracking cheap. You only ever hold one path in memory, and it changes by one element per step. The copy happens only at the moments you've found a real answer. If you copied on every recursive call instead, you'd pay for a fresh list at every node of the tree, which is slower, and is exactly the time-limit bug the practice rep warns about.

## The mental model

Think of a librarian testing shelf arrangements on a single cart. They put one book on the cart, then another, then another. When an arrangement is finished and good, they take a photo of the cart: that photo is the copy you append to results. Then they take the last book off and try a different book in that slot. They never get a second cart.

Here's how the parts map. The cart is the `path` list. Putting a book on is `append`, the choose step. Carrying on with that book in place is the recursive call, the explore step. Taking the book back off is `pop`, the un-choose step. The photo is `path[:]`. And a rule like "no two red books next to each other", which lets the librarian stop before filling the cart, is pruning.

Where the analogy breaks: a real librarian would spot a bad arrangement by eye. Your code only notices what your pruning check tests for. If the check is weak, you explore the whole tree anyway, and backtracking quietly turns back into brute force.

## The types, going deeper

Before any specific problem, answer five questions. Each one fills a blank in the template.

1. What is a "choice"? It might be an element, a grid cell, or a letter.
2. When is the path a complete solution? Maybe a length is reached, or a target is hit.
3. What makes a branch invalid? Pruning is where the real speedup lives.
4. Can choices repeat? The answer decides whether you pass `start`, pass `i + 1`, or keep a `used` array.
5. Are there duplicates in the input? If so, sort first, then skip a value equal to the one before it at the same level.

### Subsets, LeetCode 78: include or skip each element

The signal is "return all subsets" or "the power set". The idea: every node of the decision tree is itself a valid answer, not just the leaves. To avoid producing the same subset twice in a different order, you only ever pick elements to the right of the last one you picked.

This code records every path it passes through, then tries each remaining element in turn:

```python
def subsets(nums):
    results = []
    def backtrack(start, path):
        results.append(path[:])          # every node is a valid subset
        for i in range(start, len(nums)):
            path.append(nums[i])
            backtrack(i + 1, path)       # i+1: no element reuse
            path.pop()
    backtrack(0, [])
    return results
```

The key line is `backtrack(i + 1, path)`. Passing `i + 1` as the new start means you never reuse an element and never look backwards, so "one, two" and "two, one" can't both appear. There's no base case check, because every path is a valid subset and the loop simply runs out on its own.

Dry run on one, two: record the empty set. Pick one, record "one". Pick two, record "one, two". Pop two, pop one. Pick two, record "two". Pop. Done: four subsets.

### Permutations, LeetCode 46: order matters, use each element once

The signal is "all orderings" or "all arrangements". Now "one, two" and "two, one" are different answers, so the start index trick doesn't work. Instead, at every level you can pick any element that isn't already on the path, and you track which ones are taken with a `used` array.

This code fills positions one at a time, skipping anything already used:

```python
def permute(nums):
    results = []
    used = [False] * len(nums)
    def backtrack(path):
        if len(path) == len(nums):
            results.append(path[:])
            return
        for i in range(len(nums)):
            if used[i]:
                continue
            used[i] = True
            path.append(nums[i])
            backtrack(path)
            path.pop()
            used[i] = False
    backtrack([])
    return results
```

Look at the mirror: `used[i] = True` and `path.append` going down, then `path.pop` and `used[i] = False` coming back up. Two pieces of state, both restored. Forget the second reset and every later branch thinks that element is still taken, so you silently return fewer permutations than exist.

Dry run on one, two, three: pick one, then two, then three, and record "one, two, three". Undo three, undo two, pick three, then two, and record "one, three, two". Back at the top, release one, pick two, and so on, for six permutations in total.

### Combination Sum, LeetCode 39: reuse allowed, prune by remaining target

The signal is "all combinations that add up to a target" where you may use a number more than once. This is the first pattern where pruning really pays: once the numbers are sorted, a number bigger than what's left means every number after it is too big as well.

This code sorts the candidates, then subtracts each chosen number from what remains:

```python
def combination_sum(candidates, target):
    results = []
    candidates.sort()                    # enables pruning
    def backtrack(start, path, remaining):
        if remaining == 0:
            results.append(path[:])
            return
        for i in range(start, len(candidates)):
            if candidates[i] > remaining:
                break                    # prune: sorted, so rest are bigger too
            path.append(candidates[i])
            backtrack(i, path, remaining - candidates[i])  # i, not i+1: reuse ok
            path.pop()
    backtrack(0, [], target)
    return results
```

Two lines carry it. First, `break` instead of `continue` when a candidate exceeds the remainder: sorting is what makes it safe to abandon the whole rest of the loop. Second, the recursive call passes `i`, not `i + 1`, so the same number can be chosen again, but you still never go back to smaller numbers, which keeps duplicate combinations out.

Dry run with candidates two, three, six and seven, and target seven. Pick two, five remains. Pick two, three remains. Pick two, one remains, and now two is bigger than one, so break. Undo, try three with three remaining, zero remains, and record "two, two, three". Further up, seven on its own hits zero and gets recorded. Every branch heading over seven was cut off immediately.

*Pause here: the input has duplicates, say one, one, two, and you want unique subsets. What's the one-line fix?*

Sort the input, then inside the loop skip a value when it equals the previous value and `i` is greater than `start`. That reads as "at this level of the tree, I've already tried a branch starting with this value". It removes duplicate branches before they're built, instead of deduplicating results afterwards.

### Grid and board puzzles: Word Search, N-Queens, Sudoku

The signal is a board plus a question like "does this word exist in the grid" or "place N queens so none attack each other". The choice is a cell, and the state you mutate is the board itself. For Word Search you mark a cell as used by overwriting it with a sentinel such as a hash character, recurse into its four neighbours looking for the next letter, then write the original letter back. That write-back is the un-choose step. N-Queens prunes by tracking which columns and diagonals are already attacked, so most placements are rejected before you ever recurse.

### Cost, and when it's the wrong tool

Backtracking is exponential by nature: order of two to the n for subsets, and order of n factorial for permutations. **Pruning reduces the constant, not the complexity class.** As a rule of thumb, if n is above roughly twenty, backtracking alone is probably the wrong tool. Two to the twenty is about a million, which is fine, but factorials explode much sooner, so permutations are already painful past ten or eleven elements. When you only need a count or a best value, not the actual list of solutions, check whether the subproblems repeat. If they do, it's a [dynamic programming](dynamic_programming.md) problem in disguise.

Imagine you ship a "generate all valid schedules" endpoint, and it works great in testing with eight items. Then a customer sends fifteen, and the request pins a Kubernetes pod's CPU until the liveness probe kills it. Nothing is broken in the code. The answer set itself is exponential. The fix isn't faster code; it's a cap on input size, stronger pruning, or a different question, such as "return the best one" instead of "return them all".

## In the real world

Think of a rota builder. It assigns one person to one shift, checks the rules and moves to the next shift. When no one fits, it returns to the previous shift and tries someone else. That is the whole method, and the quality of the result depends on how early the rules are checked. A clash spotted at the second shift removes far more work than one spotted at the last.

Imagine you ship an endpoint that lists every valid schedule. It works in testing with eight items. A customer sends fifteen, and the request holds a processor until the platform kills the pod. Nothing is broken in the code. The set of answers is itself exponential. The fix is a cap on input size, stronger pruning or a different question, such as "return the best one."

Put a deadline and a result limit on any search that users can trigger, and say what you return when either is hit.

## Questions to sit with

One. What does the restore step protect?

Answer: Sibling branches. Without it, a choice made in one branch stays in force while the next one is explored.

Two. Why copy the path when saving a result?

Answer: The same list keeps changing. Saving the list itself leaves many references to one object, usually empty by the end.

Three. In combination sum, why pass the same index again after choosing a number?

Answer: Reuse is allowed. Passing the next index would forbid using that number twice, and starting from zero would produce the same set in several orders.

Four. Does pruning improve the complexity class?

Answer: No. It can remove huge parts of the tree in practice, but the worst case stays exponential.

Five. When should you use dynamic programming instead?

Answer: When you only need a count or a best value and the same remaining state is reached by many paths.

Six. Your grid search returns false for a word that is clearly there.

Answer: Check that the cell is restored after exploring, and that the end of the word is tested by position rather than by its last letter.

## Where people get confused

Backtracking is not a special data structure. It is depth first search over a tree of decisions that you build as you go.

Recursion alone is not backtracking either. The mark of it is undoing a choice to try another.

## Practice

Timed warmup, 25 minutes, pass or fail. One problem, one timer, no notes: **LeetCode 79, Word Search, Medium, 25 minutes.**

This is choose, explore, un-choose on a grid. You mark the cell with `board[r][c] = '#'`, recurse on the four neighbours for the next character, then restore the cell. The restore line is the un-choose. Forget it and cells stay burned across sibling paths, so you'll return false on boards that clearly contain the word.

**Pass:** accepted within 25 minutes, with two submissions or fewer, using mutate-and-restore with no visited set copied per call, and a base case that checks `index == len(word)` rather than the last character.

**Fail:** the timer expires, you hit a time limit error from copying state on every recursion, or the restore line was added after a wrong answer instead of being written together with the mark line as a pair.

Rotation for the next warmup cycles: 78, then 131, then 93. This comes from the leveling system file, Level 4.

### More problems

- Subsets, number 78, Medium.
- Permutations, number 46, Medium.
- Combination Sum, number 39, Medium.
- Letter Combinations of a Phone Number, number 17, Medium.
- Word Search, number 79, Medium.
- Palindrome Partitioning, number 131, Medium.
- N-Queens, number 51, Hard.

## Related docs

- [Permutations](../Permutation.md)
- [Combinations and subsets](../combinations.md)
- [Dynamic programming](dynamic_programming.md)
- [Graph search](graphs_bfs_dfs.md)

## Sources

- [Word Search, LeetCode](https://leetcode.com/problems/word-search/)
- [Subsets, LeetCode](https://leetcode.com/problems/subsets/)
- [Combination Sum, LeetCode](https://leetcode.com/problems/combination-sum/)
