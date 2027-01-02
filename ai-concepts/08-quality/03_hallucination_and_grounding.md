# Hallucination and grounding

## The short version

A hallucination is a fluent, confident statement from a model that is false or not supported by what it was given.

Grounding is the practice of tying answers to real evidence: documents, database rows and tool results, so that claims can be checked.

You cannot remove hallucination by asking nicely. You can make it much rarer and much easier to catch, by supplying evidence, permitting the model to say it does not know and checking claims against sources.

## The problem it solves, and where you meet it

A developer asks your assistant how to set a timeout in an internal library. It answers with a parameter name that looks exactly right. The code fails. The parameter does not exist.

Another user asks about a policy. The assistant quotes a section number and a figure. The section is real; the figure belongs to a different section.

The wrong instinct is to add "do not make things up" to the prompt. The model has no separate knowledge of which parts it is making up. The other wrong instinct is to lower the temperature. That makes the same error come out more consistently.

The fix depends on the cause. In the first case the model never had the library's documentation, so give it the real documentation and let the code be compiled or run. In the second the evidence was present and misread, so ask for a quoted passage with each figure and check by code that the figure appears in it.

You meet this in any product where someone will act on the answer.

The judgment this buys is to tell apart a model that had no evidence from a model that ignored or misread the evidence it had.

## How it works

Why does it happen at all?

A language model is trained to continue text plausibly. For facts that appear often, the plausible continuation is usually true. For rare specifics, such as a birthday of a little known person, a file path or a case number, many continuations look equally plausible, and it produces one.

A 2025 paper by researchers at OpenAI and elsewhere argued that a second cause is how we score models. Most tests give a point for a right answer and nothing for "I don't know," so guessing is rewarded, as on an exam with no penalty for wrong answers. Their proposal is to score honest uncertainty better than confident error. The lesson for your own evals is direct: if your scoring treats a refusal to guess the same as a wrong answer, you are training your system design towards guessing.

Now the grounding pipeline.

First, get evidence: retrieve documents, query the database, call the tool. Second, put it in the context, clearly labelled with its source. Third, instruct the model to answer only from it, and say what to reply when it does not contain the answer. Fourth, ask for citations that point to specific passages. Fifth, check: does each cited passage exist, and does it support the claim? Sixth, decide what the user sees when the check fails.

Each step can fail alone. Wrong documents give a well cited wrong answer. A citation can be real and not support the sentence beside it. A check that only confirms the citation exists proves very little.

Notice two different standards. Faithful means the answer follows from the supplied evidence. Correct means it is true. A faithful answer from an outdated document is still wrong. You need both good sources and faithful use of them.

## The picture to hold in your head

Think of a witness who hates to say "I don't remember."

Ask about the big events and they are reliable. Ask for the exact time and a number plate, and they supply something reasonable in the same steady voice.

You do not fix this by telling them to be honest. You hand them the security footage and say, answer from this, point to the moment and tell me if it is not there. Then you check the moment they point to.

The footage is retrieval. Pointing to the moment is citation. Checking is verification.

What the picture gets right is that confidence and accuracy are separate, and that evidence plus checking beats exhortation. Where it breaks is that a witness knows when they are inventing. The model's inventions and recollections come out of the same process.

## The types, from simple to deep

### Kinds of error

It helps to name them, because the fixes differ. Invented facts about the world. Invented identifiers, such as functions, packages, links and citations. Claims not supported by the supplied document. Reasoning errors from correct facts. And false reports of actions, such as saying an email was sent when the tool failed.

The last is the most dangerous in agents, and the remedy is code that reports from the actual result.

### Give it the evidence

Retrieval, tools, or simply pasting the document. The largest single improvement when the problem is missing knowledge. The costs are the machinery and the new failure of fetching the wrong thing.

### Permit not knowing

State clearly what to do when the evidence is insufficient, and include such cases in your tests. The cost is some unnecessary refusals, which you measure too.

### Require quotes and check them

Ask for the exact supporting words, then confirm by string match that they appear in the source. Cheap and strict. It does not prove the quote supports the claim, and it fails on paraphrase unless you normalise text.

### Verify with a second pass

A separate model call, given only the claim and the passage, answers whether the passage supports it. Breaking the answer into single claims makes this far more reliable. The cost is added latency and money, and the checker can be wrong.

### Check with the world

Run the code. Look up the order number. Resolve the link. Validate against a schema or a list of real product names. Whenever a claim can be tested by code, test it. A structured output constrains the shape, not the truth: a perfectly valid object can contain an invented value.

### Sample and compare

Ask the same question several times. Answers that disagree suggest the model is guessing. Agreement does not prove truth, since a model can be consistently wrong.

### A walked example

A user asks, "how many days do I have to return an opened item?"

Retrieval brings back two passages: the returns policy for unopened items, thirty days, and a clearance page mentioning fourteen days. Neither covers opened items.

An ungrounded assistant says fourteen. It sounds specific.

The grounded one is told to answer only from the passages and to quote. It replies that the documents give thirty days for unopened items and do not state a rule for opened ones, and offers to connect a person. The checker confirms the quoted sentence appears in the first passage.

Then you look at why there was no rule. The policy page for opened items was never indexed. The model behaved well and the defect was in the data. That is the usual finding, and you only see it because the answer said what was missing.

### Designing the refusal

Saying "I don't know" is a product decision as much as a prompt line. A bare refusal teaches users to stop asking. A useful one says what was searched, what was found that is close and what to do next.

Compare "I cannot answer that" with "the returns policy covers unopened items only; I found nothing about opened ones, so please check with support." The second is honest and still moves the person forward.

Log every such reply with the question. A week of them is a list of holes in your documents, ordered by how often people fall into them. This is often the most valuable output of a grounded system, and teams frequently throw it away.

### What to show when a check fails

Decide this before it happens. For low stakes, you may show the answer with the unsupported sentence marked. For higher stakes, remove the unsupported claim, or withhold the answer and hand over to a person. Do not silently regenerate until the checker is satisfied, because you then train your pipeline to find wording that slips past the checker, and the user never learns the evidence was weak.

Remember too that streaming and checking pull against each other. If words appear on screen as they are generated, a check that runs at the end arrives after the user has read the claim. Either check sentence by sentence before releasing, or accept the delay for the answers where it matters.

## What to do with this, and when to ignore it

Rank your answers by the cost of being wrong. Apply heavy checking only where it matters: money, health, law, actions that change things.

Measure on your own data. Build cases where the answer is present, absent and contradictory. Count unsupported claims and count wrongful refusals.

Show sources in the interface, so people can verify. Link to the passage, not the whole document.

Keep sources current, and show their dates. Remove or mark superseded documents.

Keep the evidence small and relevant. Twenty loosely related passages invite the model to blend them.

For agents, never let the model's narration be the record of what happened.

Tell users what the system is for, and do not present its output as verified when it was not.

The qualifier: for brainstorming or a first draft, invention is partly the point. Grounding everything would make the tool useless. Apply it where someone will rely on the facts.

## Scenarios where this pays off

### A function that does not exist

The symptom is code that fails to compile. The mechanism is a rare library filled in from patterns. The fix is to supply its documentation and run the code in the loop.

### A real citation, wrong claim

The symptom is a source that does not say what the answer says. The mechanism is citations generated like other text. The fix is a support check per claim.

### Confident answer to an unanswerable question

The symptom is invention when the corpus is silent. The mechanism is no permitted way to say so. The fix is an explicit instruction, and abstention cases in tests.

### Right document, old version

The symptom is a faithful and outdated answer. The mechanism is stale sources. The fix is versioning and freshness filters.

### The agent claims success

The symptom is "done" with nothing done. The mechanism is a swallowed tool error. The fix is clear errors and confirmation from system state.

### The order to work in

If you inherit a system that makes things up, resist changing the model first. Collect twenty bad answers. Label each as missing evidence, wrong evidence, misread evidence, invented identifier or false report of an action. Count the labels.

The largest pile tells you where to spend the week. Missing and wrong evidence are retrieval and data work. Misreading calls for quotes and a support check. Invented identifiers call for validation in code. False reports call for fixing how tool errors return. Each is a different job, and a single instruction to be accurate does none of them.

Then keep those twenty as tests.

## Questions to answer out loud

Why do models state false specifics confidently?

Pause and answer.

They produce plausible continuations, rare details have many plausible forms and common scoring rewards guessing over abstaining.

What is the difference between faithful and correct?

Pause and answer.

Faithful means supported by the given evidence. Correct means true. Outdated evidence gives faithful but wrong answers.

Does retrieval eliminate hallucination?

Pause and answer.

No. It can fetch the wrong material, and the model can misread or ignore good material. It does make checking possible.

Do structured outputs prevent it?

Pause and answer.

No. They fix the format. The values can still be invented and need validating.

How do you measure improvement without rewarding refusal?

Pause and answer.

Track unsupported claims and wrong refusals together, on cases with and without answers.

## The practice problem

Under an hour. Take one document you know well. Write eight questions it answers and four it does not.

Before asking, write down how many of the four you expect to be invented.

Ask with no document, then with the document and no instruction about missing answers, then with the instruction and a quote requirement.

You pass if the prediction came first, all thirty-six answers are labelled by you as supported, unsupported or abstained and every quote is checked in the source. You fail if you judged by how confident they sounded.

## The thirty-second version

Hallucination is plausible text without support, strongest for rare specifics and encouraged by scoring that rewards guessing. Ground answers in retrieved evidence, allow the model to say it does not know, require quotes, verify claims and test anything testable with code. Separate faithfulness from correctness, measure both errors and wrong refusals and never take an agent's word that an action happened.

## Sources, for reading, not listening

- Kalai and others, Why Language Models Hallucinate: https://arxiv.org/abs/2509.04664

Connected docs in this section: 06-building/03_retrieval_augmented_generation.md, 08-quality/02_evaluating_agents_and_llm_as_judge.md, 08-quality/04_observability_and_tracing.md
