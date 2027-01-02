# Two Pointers

## In one breath

Keep two positions in the data and move them by a rule, so that each step rules out many possibilities at once. It often turns checking every pair into a single pass.

## The problem it solves

You have a list of prices and want two that add to exactly eighteen. The obvious way checks every pair. For a thousand items that is about half a million pairs, and for a million items it is about half a trillion.

Most of that work is wasted. If the list is sorted, one comparison can tell you that a whole group of pairs cannot work.

Databases do this too. A merge join walks two inputs sorted on the join key, advancing whichever side is behind.

## Building the picture

Take the sorted list two, seven, eleven, fifteen and a target of eighteen.

Put one pointer on the smallest and one on the largest. Their sum is seventeen, too small. Which should move? Moving the large one left only shrinks the sum. So move the small one right.

Now seven plus fifteen is twenty two, too big. Only moving the large one left can help. Seven plus eleven is eighteen. Done.

Why was it safe to drop the two? It had been tried with the largest value and was still too small, so with anything smaller it would be smaller still. Every pair containing two disappeared in one step.

That is the whole secret. Each move must be justified: you have to be able to say why nothing you discard could be the answer.

Notice the sentence that stays true while we work: if an answer exists, it lies between the two pointers, including them. At the start that covers everything. Each move discards only values proven useless, so the sentence stays true. When the pointers meet with nothing found, no answer exists.

This is called an invariant. In an interview, stating it is what separates understanding from a memorised template.

## The mental model

Two shoppers stand at opposite ends of an aisle sorted by price. Together they must spend exactly the value of a gift card. Too little, and the one at the cheap end steps towards dearer items. Too much, and the one at the dear end steps towards cheaper ones.

This works only because the aisle is sorted. In a jumbled aisle, "step right" tells you nothing.

For the other family, picture two runners. One runs twice as fast. On a straight road the fast one simply reaches the end. On a circular track the fast one eventually comes round and meets the slow one.

The takeaway line is this. Move the pointer that can no longer help.

## The types, going deeper

There are four shapes. Learn to recognise each from the wording.

### Opposite ends

**The signal.** A sorted list and a condition on a pair, or a palindrome or a reversal.

```python
def two_sum_sorted(nums, target):
    left, right = 0, len(nums) - 1
    while left < right:
        total = nums[left] + nums[right]
        if total == target:
            return [left, right]
        if total < target:
            left += 1      # need a bigger sum
        else:
            right -= 1     # need a smaller sum
    return []

assert two_sum_sorted([2, 7, 11, 15], 18) == [1, 2]
```

The loop stops when the pointers meet, so one item is never used twice. The LeetCode version of this problem wants positions counted from one, so add one to each.

Three Sum builds on it. Sort, fix one item, then run this search on the rest for the negative of that item, skipping repeated values. That takes time proportional to the square of the length.

Container With Most Water asks for two walls holding the most water. Always move the shorter wall. The water level is set by it, so moving the taller wall only reduces the width and cannot raise the level.

### Reader and writer

**The signal.** "In place," "constant extra space," "remove duplicates," "move zeroes."

Both start at the front. One reads ahead. The other marks the end of the cleaned part.

```python
def remove_duplicates(nums):
    if not nums:
        return 0
    slow = 0
    for fast in range(1, len(nums)):
        if nums[fast] != nums[slow]:
            slow += 1
            nums[slow] = nums[fast]
    return slow + 1

data = [1, 1, 2, 3, 3]
assert remove_duplicates(data) == 3 and data[:3] == [1, 2, 3]
```

Everything up to the slow pointer is the answer so far. A new value is written only when it differs from the last one kept. This relies on equal values being next to each other, so the list must be sorted or grouped.

Walk it once. The second one is a repeat, so skip it. Two is new, so write it in the second place. Three is new, so write it in the third. The last three is a repeat. The answer length is three.

### Fast and slow on a linked list

**The signal.** A linked list with "cycle," "middle" or "from the end."

```python
def has_cycle(head):
    slow = fast = head
    while fast and fast.next:
        slow = slow.next
        fast = fast.next.next
        if slow is fast:
            return True
    return False
```

The slow pointer moves one node and the fast one two. Compare the nodes themselves, not their values. This is Floyd's cycle detection.

Why must they meet inside a loop? Each step the fast one gains exactly one node, so the gap shrinks by one and cannot jump past zero.

The same idea finds the middle: when the fast pointer ends, the slow one is halfway. For the node that is n from the end, give one pointer a head start of n and move both together.

### One pointer in each of two lists

**The signal.** Merge, intersect or compare two sorted inputs, or test whether one string appears in order inside another.

```python
def merge_sorted(a, b):
    i = j = 0
    out = []
    while i < len(a) and j < len(b):
        if a[i] <= b[j]:
            out.append(a[i])
            i += 1
        else:
            out.append(b[j])
            j += 1
    out.extend(a[i:])
    out.extend(b[j:])
    return out

assert merge_sorted([1, 4], [2, 3, 9]) == [1, 2, 3, 4, 9]
```

Only the pointer whose value was taken advances. The final two lines copy whatever is left. Taking from the first list on a tie keeps equal items in a stable order.

### Cost and limits

Time is linear, because each pointer only moves forward or inward. Extra space is constant for the first three shapes, while merging needs room for the output. If you must sort first, sorting dominates.

Sorting also destroys original positions. If the question asks for positions in an unsorted list, a hash map is usually simpler.

### Compared with a sliding window

A sliding window is a special case where both pointers move the same way and what lies between them matters. Use a window for a contiguous stretch. Use plain two pointers when the answer concerns the items at the pointers.

### Two more walkthroughs by ear

Take the palindrome check on the word "level." Compare the first and last letters, both l, and step inwards. Compare e with e and step inwards again. Now both pointers sit on v and the loop ends. Every pair matched, so it is a palindrome. One mismatch anywhere would have ended it at once. Real versions often skip spaces and punctuation and ignore capital letters.

Now merge one and four with two, three and nine. Compare one with two and take one. Compare four with two and take two. Compare four with three and take three. Compare four with nine and take four. The first list is now empty, so copy the nine. The result is one, two, three, four, nine.

### Moving zeroes

A close cousin of duplicate removal: push all zeroes to the end while keeping the order of the rest. The reader scans every item. Each time it finds something that is not zero, it swaps that item into the writer's place and moves the writer on. With zero, one, zero and three, the one moves to the front, then the three moves second, and the zeroes are left at the back.

The invariant here is that everything before the writer is non zero and in its original order.

### Trapping rain water

This hard problem asks how much water sits between bars of different heights. Keep a pointer at each end and remember the tallest bar seen from each side. Work on whichever side currently has the lower tallest bar. That side's water level is already decided, because something at least as tall exists on the other side. Add the gap between that level and the current bar, then move inwards. It uses the same reasoning as the two walls: act where the limit is known.

## In the real world

Merging sorted log files from two servers by timestamp is the fourth shape. Because each file is already sorted, you read one line from each and write the earlier, without loading either fully.

A chain of handoffs between agents can loop. If each step has exactly one next step, fast and slow pointers detect that in constant memory. If a step can branch, you need a graph search with a visited set.

## Where people get confused

Two indexes in a loop is not automatically this technique. The mark of it is that no pointer ever needs to go back.

Sortedness is not always required. The linked list shapes do not need it.

### Choosing between this and a hash map

For finding a pair with a given sum, a hash map works on unsorted data in one pass, using extra memory. Two pointers needs sorted data but no extra memory. If the data already arrives sorted, use pointers. If it is unsorted and you must report original positions, use the map.

Say that comparison aloud before writing code. It shows you chose the tool and did not merely remember it.

### When your code gives the wrong answer

An endless loop almost always means some branch moves neither pointer. Check that every path through the loop changes at least one of them. An answer that uses the same item twice means the loop condition allows the pointers to be equal. Missing an answer at the edge means the loop stops one step early.

In the reader and writer form, returning the writer's position instead of that position plus one gives a length that is one short. In the linked list form, testing values and not nodes reports loops that do not exist whenever two nodes hold the same number.

Test four tiny inputs: empty, one item, two items and all items equal. Most mistakes show up in one of them within a minute.

### Why the total work is small

Count movements, not comparisons of pairs. In the opposite ends form, each step moves one pointer closer to the other, so there can be no more steps than there are items. In the reader and writer form, the reader passes each item once and the writer never overtakes it. In the two list form, each step consumes one item from one list, so the work is the sum of both lengths.

That counting argument is worth practising, because it is the same one that explains the sliding window.

### Saying it in thirty seconds

"The list is sorted, so I start at both ends. If the sum is too small, the left value cannot pair with anything, so I move it. If too big, I move the right one. Each step discards a value for good, so it is one pass with constant memory."

### Before you move on

Close the page and name the four shapes: opposite ends, reader and writer, fast and slow and one pointer per list. For each, give one problem and the reason a pointer may move. If any reason sounds like "that is what the template does," go back to it. The reason is the part that transfers to a problem you have never seen.

One last habit. Before running anything, predict where both pointers will be after the first three steps. If the prediction is wrong, you have found a gap in your picture of the rule, and that is far more useful to know now than during an interview.

## Questions to sit with

One. Why is it safe to discard the smallest value when the sum is too small?

Answer: It was already paired with the largest. Every other partner is smaller, so none can reach the target.

Two. Why move the shorter wall?

Answer: The shorter wall limits height. Moving the taller one loses width with no possible gain.

Three. Can you use opposite ends on an unsorted list?

Answer: Not for pair sums. Sort first, or use a hash map.

Four. Your cycle code crashes on a short list.

Answer: Check that the fast node and its next both exist before moving two steps.

Five. Three Sum returns repeated triples.

Answer: After fixing or matching a value, skip over equal neighbours.

Six. An interviewer asks when you would not use it.

Answer: When there is no order or rule that justifies discarding candidates.

## Practice

**Task one, twenty five minutes, timed.** Remove the nth node from the end of a linked list, LeetCode nineteen, without notes. Use a dummy node and let one pointer lead. **Pass:** accepted in time, at most two submissions and one pass over the list. **Fail:** time runs out, you count the length first or you find an off by one error only by submitting.

**Task two, later sessions.** Three Sum, then Linked List Cycle, then Container With Most Water, then Reverse Linked List. **Pass:** for each, you say why a move is safe. **Fail:** you move pointers by trial.

**Task three, out loud, two minutes.** Justify the pair sum moves. **Pass:** you explain what is discarded. **Fail:** you only recite the code.

## Related docs

- [Sliding window](sliding_window.md)
- [Binary search](binary_search.md)
- [Trees](trees_bst.md)

## Sources

- [Two Sum Two, LeetCode](https://leetcode.com/problems/two-sum-ii-input-array-is-sorted/)
- [Remove nth node from end, LeetCode](https://leetcode.com/problems/remove-nth-node-from-end-of-list/)
- [Container With Most Water, LeetCode](https://leetcode.com/problems/container-with-most-water/)
