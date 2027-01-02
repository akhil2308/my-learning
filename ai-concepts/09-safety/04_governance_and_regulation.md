# AI governance and regulation

## The short version

Governance is how an organisation decides what its AI systems may do, who is responsible and how that is checked. Regulation is what the law requires.

This doc is a snapshot as of the start of January 2027, and it will age. It is not legal advice. Its purpose is to give an engineer the map, so that you know which questions to raise and which features a system needs early.

The short message: laws differ by place, most care about what the system is used for, and nearly all of them reward teams that can say what their system did and why.

## The problem it solves, and where you meet it

Your team builds an assistant that ranks job applications. It works. A week before launch a customer in Europe asks how a rejected candidate can request a human review, and what records you keep.

You have no answer. The prompts are not versioned, decisions are not logged and nobody can reconstruct why an applicant was ranked low.

The wrong instinct is to treat this as paperwork for the legal team to write afterwards. No document can create logs you never recorded. The other wrong instinct is to assume that because you call a third party model, the duties sit with its maker. If you decide what it is used for, many duties are yours.

The fix is to ask early what the use is, who is affected and where they live, and to build the few things that are hard to add later: records, human review, disclosure and deletion.

You meet this in hiring, lending, health, education, biometrics, anything public facing and any system handling personal data.

The judgment this buys is to tell apart rules about the model from rules about the use. The same model can be harmless in one product and heavily regulated in another.

## How it works

Think in four questions.

Where are the people affected? Laws usually follow them, not your office.

What is the system used for? A drafting aid and a loan decision are treated very differently.

What is your role? Making a general model, building a product on it and using a product are different positions with different duties.

What data goes in? Personal data brings privacy law with it whether or not any AI is involved.

Then translate the answers into engineering. Disclosure becomes a notice in the interface. Human oversight becomes a review queue. Record keeping becomes traces with versions and a retention policy. Deletion rights become knowing every place a person's data went, including indexes and memory. Marking generated content becomes metadata and labels.

## The picture to hold in your head

Think of building codes.

A garden shed and a hospital are both buildings, and the rules differ enormously by use. Codes differ by city. Some things, such as fire exits, are cheap on the drawing and very expensive to add to a finished building.

Use is the shed or hospital. Jurisdiction is the city. Logs and human review are the fire exits.

What the picture gets right is risk by use, and cost of late changes. Where it breaks is pace. Building codes move slowly. These rules were still being rewritten during 2026, so any date needs checking.

## The types, from simple to deep

### The European Union

The AI Act sorts uses by risk. Some practices are banned. High risk uses, such as several in hiring, credit and education, carry obligations on risk management, documentation, logging, human oversight and accuracy. Some systems carry transparency duties, such as telling people they are talking to an AI. Providers of general purpose models have their own duties.

The timetable changed in 2026. An amending law known as the AI Omnibus was published in July of that year. It moved the obligations for the listed high risk uses to the second of December 2027, and those for AI inside already regulated products to the second of August 2028. The transparency duties still applied from August 2026, and obligations for general purpose model providers had applied since August 2025. The amendment also added a ban on systems that create non consensual intimate imagery or child sexual abuse material.

Delayed is not cancelled. A system designed this year will be running when those dates arrive.

### The United States

There is no single federal AI law. Existing law on discrimination, consumer protection and privacy still applies. States have passed their own. California has had a transparency law for the largest model developers since the start of 2026. Colorado passed a broad law in 2024, then replaced it in May 2026 with a narrower one about automated decisions, giving people notice, correction and human review, effective from January 2027. The federal administration has been pushing against state rules through an executive order and litigation, and Congress had not passed a law overriding them. Expect change.

### India

India had no dedicated AI statute as of late 2026. It published governance guidelines in 2025. Two other things matter in practice. An amendment to the information technology rules, effective around February 2026, defines synthetically generated information, requires platforms to label it and shortens the time to take down flagged content. And the data protection rules require full compliance by May 2027, with large penalties. If you handle personal data of people in India, that date belongs in your plan.

### Sector rules

Finance, health and other regulated fields have their own rules on records, model risk and accountability, which apply whether the technique is a model or a spreadsheet. These are often stricter and more immediate than anything labelled AI.

### Voluntary frameworks and standards

Frameworks such as the one from the United States standards institute, known as NIST, and the international management standard for AI, numbered forty-two thousand and one, give a structure for listing risks, assigning owners and reviewing. Customers may ask for them even where no law does.

### Inside a company

Practical governance is modest. A list of AI systems with an owner each. A rating of how much harm each could do. A review before launch for the higher ones. Approved models and data rules. Evaluation results kept with releases. A way to report incidents and to switch a feature off.

### A walked example

The ranking assistant again, done well.

At design time you note that it is used in hiring, that applicants may be in Europe and that your company decides the use. That puts it in a high risk category.

So the model does not decide. It extracts facts from each application and shows them beside the criteria, and a person ranks. Every extraction is logged with the model and prompt version. Applicants are told that software assists and how to ask for review. You test outcomes across groups where you lawfully can. Deleting an applicant removes their documents, embeddings and logs on a schedule you wrote down.

Most of that is ordinary engineering. Adding it after launch would have meant rebuilding the product.

### Questions to take into a design meeting

Ask who can be harmed, and whether they are your user at all. In hiring or lending the person affected often never touches your interface, so a thumbs down button will not hear from them.

Ask whether a person really can overrule the system. A reviewer given two hundred cases an hour and shown only the recommendation will approve it. Oversight means time, the underlying evidence and no penalty for disagreeing. Measure how often reviewers change the outcome; a figure near zero deserves a look.

Ask what you would show if challenged tomorrow. Pick one past decision and try to reconstruct it. This ten minute drill exposes missing logs faster than any checklist.

Ask what happens to the data at the model provider: whether it is retained, used for training and processed in which region. Get the answer from the contract and not from a summary.

Ask who decides to turn it off, and how long that takes on a weekend.

### How this comes up in interviews

A senior engineer is not expected to recite articles of law. You are expected to notice that a design touches hiring, health or children, to say that this changes the requirements, and to name the engineering consequences. Saying, this is a high impact use, so I would keep the model advisory, log with versions, provide appeal and check outcomes across groups, is a strong answer. Add that you would confirm the current obligations with counsel, because the dates have already moved once.

## What to do with this, and when to ignore it

At the start of a feature, write five lines: use, affected people, places, data and what happens when it is wrong. Take them to whoever handles legal or privacy.

Build the cheap things always: versioned prompts and models, decision records, a human override, an off switch and a deletion path.

Check current rules at the time of building. Do not rely on this page, or on memory, for a date.

Record why you chose a design. A written, reasoned decision helps when someone asks later.

Do not overstate what the system does. Claims in marketing are regulated too.

The qualifier: an internal tool that summarises your own team's public documentation carries little of this. Spend effort in proportion to harm.

## Scenarios where this pays off

### A deletion request

The symptom is finding a person's data in an index and in agent memory after deleting the row. The mechanism is copies without lineage. The fix is tracking sources and deleting derivatives.

### Why was I refused

The symptom is no record of the decision. The mechanism is logging only errors. The fix is decision records with inputs and versions.

### A silent model change

The symptom is behaviour shifting after a provider update. The mechanism is an unpinned model. The fix is to pin, record and evaluate before moving.

### Content without labels

The symptom is generated media published as if real. The fix is labels and provenance metadata at the point of creation.

### A feature that cannot be stopped

The symptom is a harmful behaviour and a deployment needed to halt it. The fix is a flag that turns it off.

### A minimal record to keep per system

One page is enough to begin. The name and owner. What it is used for and what it must not be used for. Who is affected and where. Which models and versions, and which data goes to them. How a person can overrule it. The latest evaluation results, including known weaknesses. How to turn it off. The date it was last reviewed.

The value is less in the page than in being unable to fill a line. An empty line is the gap to fix.

## Questions to answer out loud

Why does use matter more than model?

Pause and answer.

Harm depends on what is decided and about whom, and most rules are organised that way.

Which features are hardest to add late?

Pause and answer.

Records, human oversight, deletion across derived data and version tracking.

Does calling a vendor's model move the duties to the vendor?

Pause and answer.

Not generally. Whoever sets the use usually holds duties for it.

What changed in the European timetable in 2026?

Pause and answer.

The high risk obligations moved to December 2027 and August 2028, while transparency duties stayed at August 2026.

What date matters for personal data in India?

Pause and answer.

Full compliance with the data protection rules by May 2027.

## The practice problem

Under an hour. Take one system you have built or might build. Write the five lines about use, people, places, data and failure.

Before checking anything, write which rules you think apply.

Then open one official source for one of them and compare.

You pass if the guess came first, you name at least two engineering changes it implies and you cite what you opened. You fail if the result is only a list of law names.

## The thirty-second version

Rules depend mostly on use, place, role and data. Europe regulates by risk, with high risk duties now due from late 2027. The United States is a changing patchwork of states. India relies on data protection and information technology rules. Build records, human review, disclosure, deletion and an off switch early, and check current dates before you rely on them.

## Sources, for reading, not listening

- Future of Privacy Forum, the AI Act timeline under the AI Omnibus: https://fpf.org/blog/the-ai-act-implementation-timeline-what-changes-under-the-ai-omnibus/
- Gibson Dunn, EU AI Act Omnibus agreement: https://www.gibsondunn.com/eu-ai-act-omnibus-agreement-postponed-high-risk-deadlines-and-other-key-changes/
- Crossgov, federal preemption and state laws: https://crossgov.com/federal-ai-preemption-vs-state-laws-colorado-retreats-california-holds-and-congress-stalls/
- Analytics India Magazine, India AI policy in 2026: https://analyticsindiamag.com/ai-features/india-ai-policy-2026-what-changed-for-builders

Connected docs in this section: 08-quality/04_observability_and_tracing.md, 07-agents/03_agent_memory.md, 09-safety/01_prompt_injection_and_agent_security.md
