# How every doc in this section is written

This is the house style for the `ai-concepts/` section. It merges two things Akhil asked for: the listen-document prompt from August 2026 and the structure he gave on December 31, 2026. Use it for every new doc here, and for any later rewrite of the older `ai/` docs.

## Who the reader is

Akhil is a senior backend and AI engineer in Bangalore. He works with Python, FastAPI, LangGraph, PostgreSQL, Redis, Kubernetes, OpenTelemetry and Temporal, and builds production multi-agent systems, RAG pipelines and AI observability tooling on an agent-building platform. He listens to these docs through text-to-speech on a commute, and also reads them.

Write at senior level. Do not simplify the engineering. Simplify only the reading. He learns problem-first: knowledge sticks when it is tied to a real problem he could hit. He wants simple, conversational explanations with everyday examples before jargon, and he does not want to be hit with critical information he does not yet understand. When a concrete named walkthrough is clearer than a metaphor, use the walkthrough: he has rejected analogies that do not map cleanly.

## The order of every doc

Every doc follows this arc, in this order. Headers are short, because they are read aloud.

1. **The short version.** Two to four short paragraphs in plain words. What this thing is, in one sentence a smart non-specialist would follow, and why anyone bothers with it. No jargon that has not been explained. This is the part that stops him being dumped with critical information he does not understand.
2. **The problem it solves, and where you meet it.** One extended, specific scenario he could plausibly be in, told as a story: what he would try, what the wrong instinct would be, what the real cause was, and what the fix looks like. Then name where this shows up in real systems. End by naming the judgment this knowledge buys: the two things it lets him tell apart that otherwise look identical.
3. **How it works.** The plain mechanism, step by step, in dependency order. Explain everything and assume no step is obvious. Say what actually happens, why it works that way, and what consequence he would observe.
4. **The picture to hold in your head.** One anchor analogy or mental model, physical and everyday, the same quality bar as "an API is a waiter taking your order to the kitchen." Map each step from part three onto it explicitly. Say what the analogy gets right, and where it breaks. Carry it through the rest of the doc. If a later mechanism does not map cleanly, say so rather than forcing it.
5. **The types, from simple to deep.** The different kinds, variants or techniques, one section each, ordered so the technical depth rises gradually. Start with the simplest and most common, end with the most advanced or newest. For each: what it is, the mechanism, when you would pick it, and what it costs. Tie each back to the anchor picture where it fits.
6. **What to do with this, and when to ignore it.** The opinionated part: the defaults he should reach for, the trade-offs, and the qualifier, meaning the cases where this knowledge does not apply and chasing it is wasted effort.
7. **Scenarios where this pays off.** Four or five, tied to the systems he builds. Each one starts with the symptom he would actually observe first, then the mechanism underneath, then the fix.
8. **Questions to answer out loud.** Five. Ask the question, write "Pause and answer." on its own line, then give the answer. The answer names mechanisms, not adjectives.
9. **The practice problem.** One hands-on exercise under an hour on a laptop, measurable, with a binary pass or fail. Prediction before measurement is a hard rule: he writes the prediction down before running anything. State the pass and fail criteria plainly, with no softening.
10. **The thirty-second version.** Five or six sentences, each one a mechanism he could say from memory.
11. **Sources.** A short list of links, under the header "Sources, for reading, not listening". This is the one place links and symbols are allowed.

## Text-to-speech rules, which are hard rules

- No code blocks, no tables, no mermaid or other diagrams, no ASCII art.
- No symbols that read badly aloud: no tildes, arrows, the letter x or an asterisk for multiplication, greater-than or less-than signs, ampersands, slashes between words, or plus signs. Write "about", "becomes", "times", "at least", "and", "or".
- No inline backticks. Speak the code: "the chat completions endpoint", "a Python list", "the softmax function". Never write a function signature.
- Spell out numbers and units as words: "about one hundred milliseconds", "sixty-four bytes", "seventy billion parameters". Years can stay as digits, like 2026.
- Spell out acronyms the first time, then the short form is fine: "key value cache, or KV cache". Write acronyms so they read well: "RAG", "LoRA".
- Prose, not bullets. Use a list only where the content is a genuine enumeration, and keep each item a full sentence.
- No parenthetical asides. Fold them into the sentence or cut them, because parentheses vanish in audio.
- No filler such as "in this section we will" or "as discussed earlier". Every paragraph earns its place.

## Accuracy rules

- Every number, date, product name or benchmark claim must be something you are confident is true. Check anything dated or recent with a web search and list the source. If unsure, say "roughly" or leave the number out. Never invent a figure to fill the shape.
- Mark what changes fast. When something is a 2026 snapshot, say so in the sentence, like "as of late 2026".
- Prefer durable mechanisms over product news. Products are examples, not the subject.
- Where another doc in this section covers a connected idea, name it in one sentence and say it has its own doc. Do not re-teach it.

## Failure modes

- Explaining with an adjective instead of a mechanism. "It is faster because it is optimized" is the exact failure this style exists to prevent.
- An analogy introduced in part four and abandoned by part five.
- Bullets stretched into slightly longer bullets and called prose.
- Jargon in part one.
- Softened pass and fail criteria.
- Cutting technical content to save words. Cut framing and repetition instead.

## Length

Roughly 3,000 to 4,500 words per doc. Big topics can run longer. Depth beats brevity here.
