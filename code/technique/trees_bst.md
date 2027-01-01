# Trees and BSTs

Every tree question is "what do I need from my children?" Answer that, and the recursion writes itself.

**DSA track · Session 38 · [INTERVIEW-CRITICAL]**

## In plain words

A tree is a structure where each item, called a node, can have children, and those children can have children of their own. Almost every tree problem is solved the same way: each node asks its children for a small summary, combines those summaries with its own value, and hands one summary up to its parent. A binary search tree, or BST, is a special tree that keeps things in order: everything on a node's left is smaller than it, and everything on its right is bigger. That ordering lets you find things by walking down one path instead of searching the whole tree.

## Why it matters: the problem

Say your e-commerce backend stores product categories as a tree in Postgres: Electronics contains Phones, Phones contains Android, and so on. Product wants an endpoint that returns, for every category, the total number of products underneath it, and flags the deepest branch of the taxonomy. The naive approach re-walks the whole subtree for every category. On a tree with a hundred thousand categories, that's quadratic work, and the endpoint times out. The tree approach visits each node once: every category asks its children "how many products are under you?", adds them up with its own count, and reports upward. One pass, linear time.

You see this shape constantly in real systems. A supervisor agent in LangGraph that asks its sub-agents for results and merges them is doing exactly this. A Postgres B-tree index is a cousin of the binary search tree: it relies on the same "left is smaller, right is bigger" ordering, just with many keys per node. Nested JSON configs, DOM trees, and file systems are all trees.

## How it works

Let's watch one problem, the **diameter** of a binary tree, get built from the template. The diameter is the longest path between any two nodes, counted in edges.

Step one is the design question: **what summary does a parent need from each child?** For diameter, the longest path that passes through a given node goes down its left side as far as possible and down its right side as far as possible. So a parent needs each child's **height**, meaning the length of the longest downward chain from that child. Asking that question, not writing code, is the whole design step.

Step two: the longest path might not pass through the root at all. It might sit entirely inside one subtree. So while each node returns its height upward, it also checks "is the path through me the best so far?" and records that in a variable outside the recursion.

Here is the code. It computes heights bottom-up and records the best path on the way.

```python
def diameter(root):
    best = 0
    def height(node):
        nonlocal best
        if not node:
            return 0
        L, R = height(node.left), height(node.right)
        best = max(best, L + R)          # answer candidate AT this node
        return 1 + max(L, R)             # summary FOR my parent
    height(root)
    return best
```

The key lines: `best = max(best, L + R)` records the path that bends through this node, using both arms. `return 1 + max(L, R)` hands the parent only the longer single arm, because a parent can only extend one downward chain.

Walk it through a small tree: root 1, with children 2 and 3, and node 2 has children 4 and 5. The leaves 4, 5 and 3 each see two empty children, so they record a path of 0 and return height 1. Node 2 gets 1 from each side, records a path of 2 (from 4 up to 2 and down to 5), and returns height 2. The root gets 2 from the left and 1 from the right, records a path of 3 (from 4 up through 2 and 1, down to 3), and returns 3. The answer is 3.

*Pause here: why can't the function just return `L + R` upward and skip the separate `best` variable?*

Because a path can't fork. If node 2 reported "my best path is 2" to the root, the root might add its right side to that and claim a path that goes 4, 2, 5 and then also 1, 3. That isn't a path; it's a Y shape. The value you report up and the value you record globally are different things. This doc calls it **"return the chain, record the arch."** The chain is the single-sided height you return. The arch is the two-sided path you record.

## The mental model

Think of **a company's reporting structure at budget time**. The CEO doesn't count every employee personally. Each manager asks their direct reports for a summary, like headcount and spend, adds their own numbers, and sends one summary up to their own manager. Leaves of the tree are individual contributors who report just themselves. The recursion is the reporting chain. The summary is the return value. The combine step is the manager adding things up. The global `best` is like a finance team that watches every manager's numbers and notes the single biggest cross-team project, wherever in the company it happens. It doesn't get passed upward; it just gets recorded.

A BST adds a second idea: **ranges flowing down**. Think of a library where each shelf section has a sign saying "call numbers between X and Y". Going into the left half of a section narrows the upper limit. Going into the right half narrows the lower limit. Every book must fit inside its section's range, not just be in the right order next to its neighbor.

Where the analogy breaks: real companies have many reports per manager, and that's fine, the template just loops over children. But a real company also passes instructions down, not only summaries up. Trees do both, but in different problems: summaries flow up in post-order problems like diameter, while ranges flow down in BST validation.

The diagram shows both ideas. On the left is the template: a node asks its left child for its summary and its right child for its summary. The two answers feed into a combine step, where the node's summary is a function of left, right and itself, and it may update a global best. Then it returns its summary to its parent. On the right is a BST with ranges flowing down. The root 8 may be anything, between minus infinity and plus infinity. Its left child 3 must be below 8. Its right child 10 must be above 8. Under 3, the left child 1 must be below 3, and the right child 6 must be between 3 and 8, which it is. The note says that a 9 in that spot would fool a check that only compares parents and children, because 9 is bigger than its parent 3, but it is not below 8.

```mermaid
flowchart TD
    subgraph template ["The one template (post-order shape)"]
        N["node"] --> QL["ask left child:\nits summary"]
        N --> QR["ask right child:\nits summary"]
        QL & QR --> CMB["combine: my summary =\nf(left, right, me)\n(maybe update global best)"]
        CMB --> UP["return my summary\nto my parent"]
    end
    subgraph bst ["BST = ranges flowing down"]
        R["8 ∈ (-∞,+∞)"] --> L["3 ∈ (-∞,8)"] & RR["10 ∈ (8,+∞)"]
        L --> LL["1 ∈ (-∞,3)"] & LR["6 ∈ (3,8) ✅\n(9 here would fool a\nparent-only check ❌)"]
    end
```

## The patterns, from simple to deep

First, the four traversals, because you'll pick one as a tool for each problem. **Pre-order** visits a node before its children; use it to copy or serialize a tree. **In-order** visits left subtree, then node, then right subtree; on a BST it produces sorted order. **Post-order** visits children before the node; it's the "combine" shape of the template. **Level-order** goes row by row using a queue; that's breadth-first search, covered in [session 36](graphs_bfs_dfs.md).

### 1. Height-style summaries: depth, balance, symmetry

**The signal:** "maximum depth", "is it balanced", "is this tree symmetric", "is one tree a subtree of another".

**The idea:** the child summary is a height, or a yes-or-no answer, combined with `max` or `and`. For a balanced-tree check, the summary is the height plus a **sentinel**, a special value like minus one that means "already unbalanced below me". The sentinel propagates upward without recomputing anything.

This template returns the height, or minus one as soon as any subtree is unbalanced.

```python
def is_balanced(root):
    def h(node):
        if not node:
            return 0
        L = h(node.left)
        if L == -1:
            return -1
        R = h(node.right)
        if R == -1 or abs(L - R) > 1:
            return -1
        return 1 + max(L, R)
    return h(root) != -1
```

The key line is the early `return -1`: once one subtree fails, every ancestor passes the failure straight up. For symmetric-tree and subtree-of-another-tree problems, the summary becomes "are these identical" or "are these mirror images", combined with `and`.

### 2. Path problems: return the chain, record the arch

**The signal:** "diameter", "maximum path sum", "longest univalue path", any problem about a path that can start and end anywhere.

**The idea:** exactly the diameter code from "How it works". Return the single-sided chain upward and record the two-sided arch in a nonlocal best. The two different values, what you report up and what you record globally, are the exact structure of max path sum, longest univalue path, and most "hard" tree problems.

Maximum path sum, LeetCode 124, adds one twist: a child's chain can be negative, and a negative arm only hurts. So you **clamp negative chains to zero**, which means "don't take that arm at all". Say that line explicitly in the interview. In code, `L = max(0, gain(node.left))`, and the same for the right side.

### 3. Validating a BST: ranges, not parents

**The signal:** "is this a valid BST", or any check of the ordering property.

**The idea:** the BST rule is about **ranges, not parents**. Every node in the left subtree must be smaller than the node, and every node in the right subtree must be bigger. So each node must sit inside a range `(lo, hi)`. Going left tightens the upper bound to the node's value. Going right tightens the lower bound. Comparing each node only to its direct children is **the** classic wrong answer.

This template passes the allowed range down the tree.

```python
def is_valid_bst(root):
    def ok(node, lo, hi):
        if not node:
            return True
        if not (lo < node.val < hi):
            return False
        return ok(node.left, lo, node.val) and ok(node.right, node.val, hi)
    return ok(root, float("-inf"), float("inf"))
```

The key line is the recursive call: the left child inherits the upper bound `node.val`, and the right child inherits the lower bound `node.val`. Strict `<` on both sides means duplicates are rejected, which matches LeetCode 98.

**Dry run of the trap tree.** Root 8, left child 3, and 3's right child 9. A parent-child check says: 3 is less than 8, fine; 9 is greater than 3, fine. Valid, wrongly. The range check says: 8 must be between minus infinity and infinity, fine. 3 must be below 8, fine. 9 must be between 3 and 8, and it isn't. Invalid, correctly. Say this example out loud whenever someone asks why the naive check fails.

The alternative: an in-order walk of a valid BST must be strictly increasing, so keep the previous value and check each new one is bigger. That's the same fact that powers kth-smallest.

*Pause here: why is an in-order walk of a BST sorted?*

In-order emits the entire left subtree, then the node, then the entire right subtree. By the BST rule, everything in the left block is smaller than the node and everything in the right block is bigger. Apply the same argument inside each block, all the way down, and the whole sequence comes out sorted.

### 4. Lowest common ancestor: the celebrity problem

**The signal:** "lowest common ancestor", or "where do these two nodes' paths split". This is one of the two problems interviewers ask most, along with the path-sum family.

**The idea, for a general binary tree:** post-order again. Each call returns "I found p, or q, or their common ancestor, somewhere below me", or nothing. If both the left and right subtrees return something, this node is the split point, and therefore the answer.

```python
def lca(root, p, q):
    if not root or root is p or root is q:
        return root
    left = lca(root.left, p, q)
    right = lca(root.right, p, q)
    if left and right:
        return root          # p and q are on different sides: I'm the split
    return left or right
```

The key line is `if left and right: return root`. This visits every node in the worst case, so it's O(n). It assumes both nodes are present in the tree. If they might not be, you need to track whether each was actually found, because this code returns p even when q is missing.

**The idea, for a BST:** it's easier and different. Use the ordering to walk down. If both values are smaller than the current node, go left. If both are bigger, go right. Otherwise you are standing on the answer.

```python
def lca_bst(root, p, q):
    node = root
    while node:
        if p.val < node.val and q.val < node.val:
            node = node.left
        elif p.val > node.val and q.val > node.val:
            node = node.right
        else:
            return node
```

This is O(h), where h is the tree's height, and needs no recursion or extra state. The keys tell you where the targets live. Giving both versions without being asked is a strong signal.

### 5. Iterative in-order, BST iterator and kth smallest

**The signal:** "kth smallest in a BST", "implement a BST iterator", or a recursion depth limit you need to escape.

**The idea:** push the whole left spine onto a stack. Pop a node, visit it, then hop to its right child and push that child's left spine. Repeat. Know this cold. It's the escape from recursion limits, and BST Iterator, LeetCode 173, is exactly this with the stack held inside an object: amortized O(1) per `next` call and O(h) memory.

This template finds the kth smallest by stopping the walk early.

```python
def kth_smallest(root, k):
    stack, node = [], root
    while stack or node:
        while node:                 # push the left spine
            stack.append(node)
            node = node.left
        node = stack.pop()          # next smallest
        k -= 1
        if k == 0:
            return node.val
        node = node.right           # hop right
```

The key lines: the inner `while` pushes left children until there are none, `stack.pop()` yields the next value in sorted order, and decrementing k lets you stop early. The cost is O(h + k): h to reach the first, smallest element, then k pops.

### 6. Serialize and deserialize

**The signal:** "serialize and deserialize a binary tree", "encode a tree as a string".

**The idea:** pre-order traversal with null markers, like `"1,2,#,#,3,#,#"`. The order you emit tokens is the order you rebuild them. A queue or iterator over the tokens rebuilds the tree in one pass.

```python
def serialize(root):
    out = []
    def go(node):
        if not node:
            out.append("#")
            return
        out.append(str(node.val))
        go(node.left)
        go(node.right)
    go(root)
    return ",".join(out)

def deserialize(data):
    tokens = iter(data.split(","))
    def build():
        t = next(tokens)
        if t == "#":
            return None
        node = TreeNode(int(t))
        node.left = build()
        node.right = build()
        return node
    return build()
```

The key line is `tokens = iter(...)`: each call to `build` consumes exactly the tokens for its own subtree, so the recursion lines up with the original pre-order. Both directions are O(n).

A nice follow-up: a BST needs no null markers. Pre-order plus the range logic from pattern 3 tells you exactly where each value belongs, assuming distinct keys.

### Where this doc stops

N-ary trees use the same template, looping over children. Tries are next session's territory if the audit calls for them. Balanced-BST implementation, like red-black tree rotations, is something nobody asks you to code. Know that they exist, and that sorted containers and database B-trees ([storage doc](../../db/postgres_internals_1_storage.md)) are the production forms.

## Opinions worth having

Ban "traverse and collect everything into a list" as your first instinct. It solves many tree problems with O(n) extra space and zero insight, and interviewers read it as dodging the pattern. Use it only when the problem really is about the sequence, like turning a BST into a sorted list.

Write the recursive version first, always. It maps one-to-one onto the "child summary" design and is about three times shorter when coding live. Mention the O(h) stack cost and the iterative fallback once. Convert only if the interviewer pushes. The honest caveat is a skewed tree, where the height equals n.

For any path problem, say "return the chain, record the arch" before you code. It front-loads the only subtle decision and protects you from the classic bug: returning `L + R` up the tree, which double-counts turns.

Imagine it's 2 a.m. and the category endpoint starts throwing `RecursionError` for one customer. Their taxonomy was generated by a script that nested each new category under the previous one, so the tree is a straight chain thousands of levels deep. The fix is in self-check question 5 below; know it before it pages you.

## Interview questions

**Validate a BST.**
Use range-bounds recursion, or the strictly-increasing in-order walk. Lead with why the parent-child comparison fails, using the 8, 3, 9 counterexample. This question exists to catch the naive check.

**Diameter, or maximum path sum.**
It's the chain-versus-arch split: return the single-sided chain upward, and record the two-sided arch globally. Max path sum adds "clamp negative chains to zero"; say that line explicitly.

**Lowest common ancestor of a binary tree, and of a BST.**
For a general tree, the post-order split-point logic. For a BST, an ordered descent in O(h), with no recursion needed. Offer both. State the assumption that both nodes are present, and what changes if they might not be.

**Kth smallest in a BST.**
In-order is sorted, so use the iterative stack, decrement k on each pop, and stop early, for O(h + k). If the follow-up is "what about frequent inserts?", augment each node with its subtree size and descend by rank. Knowing that augmentation exists is the senior part.

**Serialize and deserialize a binary tree.**
Pre-order with null markers and a token queue, O(n) both ways. Follow-up: explain why a BST needs no null markers.

## Practice rep

Sixty minutes, pass or fail, timed, no notes. In order: 98 Validate BST in 15 minutes, then 543 Diameter in 10 minutes, then 236 Lowest Common Ancestor in 15 minutes, then 230 Kth Smallest in 10 minutes, then 297 Serialize and Deserialize as a bonus if time remains.

**Pass:** the first four accepted within their boxes. 98 solved with ranges, not in-order, and you can state the counterexample tree from memory. 543 contains the chain-and-arch comment. 236 accepted without consulting the pattern.

**Fail:** 98 attempted with parent-child comparisons on the first submission, or 543 returning `L + R` up the tree, the double-count bug, at any point that reaches submission.

## Self-check

1. Construct the smallest tree where "every node > left child and < right child" holds but it's not a BST.
2. In diameter and max-path-sum, why must the value returned to the parent differ from the value recorded as a candidate answer?
3. Why is in-order traversal of a BST sorted? Argue it from the invariant, not by example.
4. Two ways to find the LCA, in a BST versus a general binary tree: what property does the BST version exploit, and what's the complexity difference?
5. Your recursive solution crashes on a 10^5-node skewed tree. Why, and what are your two fixes, ranked by interview practicality?

---

<details><summary>Answers</summary>

1. Root 8, left child 3, and 3's right child 9. 3 is less than 8, fine; 9 is greater than 3, fine. But 9 sits in the root's *left subtree* while being greater than 8, violating the subtree-range invariant that parent-child checks never see.
2. A parent can only extend a *single* downward chain, because paths can't fork upward through it, so you return `1+max(L,R)`. But the best answer at this node uses *both* arms, `L+R`, the arch. Returning the arch upward would let an ancestor build a forked "path" that isn't a path.
3. Invariant: all left-subtree keys are less than the node, which is less than all right-subtree keys. In-order emits the left subtree entirely, then the node, then the right subtree. By induction each block is sorted internally, and the invariant orders the blocks. Concatenating ordered blocks in order gives a sorted sequence.
4. BST: compare values and descend one side. Both smaller than the node, go left; both bigger, go right; otherwise it's the split point. That's O(h), iterative, with no extra state. General tree: a post-order search returning found-markers, O(n), since there's no ordering to give direction. The BST version exploits keys *telling you where the targets live*.
5. Python's default recursion limit is 1000, and a skewed tree makes the height equal n, so a depth of 10^5 blows past it. Fixes: (1) `sys.setrecursionlimit(2*10**5)`. It's one line and acceptable in interviews, but mention the stack-memory caveat. (2) Rewrite it iteratively with an explicit stack. More code, but needed if the interviewer bans the limit bump or the environment can't take deep C-stack recursion.

</details>
