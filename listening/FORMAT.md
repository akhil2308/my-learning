# Doc format

Every doc is written to be listened to. `python3 listening/check.py --full FILE` enforces the parts a script can check.

## How a doc teaches
- Problem first. Tie every idea to a real situation where things break without it.
- Start with the simplest version, then add one problem or one piece per paragraph.
- No detail before there is a frame to hang it on.

## Sections, as `##` headings with exactly these names, in this order
Title is the single `#` line.

1. **In one breath** : 2 to 5 plain sentences, no jargon, no numbers.
2. **The problem it solves** : a concrete story, then where it is used.
3. **Building the picture** : simplest version, show where it breaks, add the fix, repeat.
4. **The mental model** : one everyday analogy, each part mapped to the system, one takeaway line.
5. **The types, going deeper** : most intuitive to most technical. For each: what it is, when to pick it, what it costs, how it fails. Numbers and internals go here.
6. **In the real world** : real companies, only claims checked against a source you read.
7. **Questions to sit with** : 4 to 8 scenarios, each followed by a paragraph starting "Answer:".
8. **Practice** : 2 to 4 hands-on tasks with a clear pass or fail check.
9. **Related docs**
10. **Sources** : only URLs actually read.

## Writing rules
- Conversational prose. Bullets only for short parallel lists.
- Everyday analogies, Indian examples welcome (UPI, IRCTC Tatkal, Swiggy).
- Spell out acronyms the first time. Explain a term before using it.
- Short sentences. No tables and no diagrams.
- No arrows or math symbols in prose. Write numbers and units as words.
- Code is allowed in fences under part 5 or 8. The site hides it while listening, so the prose around it must say what it does without "as shown below".
- Usually 2,500 to 5,000 words. Don't pad.

## When rewriting an old doc
Keep the file path and every real technical point, number and useful snippet. Fix what is wrong. The new version is deeper, never shorter on substance.
