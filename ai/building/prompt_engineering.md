# Prompt Engineering as Engineering

Prompts are code. This is the engineering discipline around them, not a list of tips.

---

## In plain words

A prompt is the instructions and context you send a model, and it decides how your feature behaves, just like code. Like code, it breaks when its "dependencies" change, here meaning a new model version. So prompts deserve version control, tests, review, and one job each. The craft is writing clear instructions; the engineering is knowing, with evidence, that a change helped.

## Why it matters: the problem

Picture a FastAPI service summarizing customer calls, its prompt an f-string inside a route handler. Every incident adds a line: "don't mention pricing," "always include the next step," "never use bullet points," later "use bullets for action items." Changes ship after one manual try. Then the team switches to a new model version, and summaries start inventing next steps. Nobody can say which of the forty rules caused it: no eval set, no record of which model wrote which summary, and rules that contradict each other. That's the gap between prompt *engineering* and prompt *vibing*.

## How it works

Let's follow one prompt change done properly.

You want summaries to include concrete numbers. You run the current prompt against your eval set, fifty golden calls plus regression cases from past failures, and record a score. You edit the prompt file in git: "Summarize in 3 bullets for a technical audience; include concrete numbers; omit marketing language." You add one hard example, with numbers buried in small talk, and a failure rule: if there's no clear next step, say so. Evals rise on numbers with no regressions, the diff goes through review, and every request logs prompt version, model version and sampling settings, so next month's drift is traceable.

## The mental model

Think of a prompt as a brief for a very capable contractor who has never visited your company and takes everything literally.

The instructions are the brief. Few-shot examples are photos of finished work. Delimited sections are the labeled folders you hand over. The eval set is the inspection checklist before you pay. A model upgrade is a new contractor with the same brief, so you re-inspect.

Where it breaks: a human contractor asks clarifying questions and remembers last week. The model does neither unless you build it in; whatever you didn't write down, it guesses.

## The types, from simple to deep

### What reliably works: the durable core

**Be explicit and specific.** Models don't infer unstated requirements. "Summarize" becomes "Summarize in 3 bullets for a technical audience; include concrete numbers; omit marketing language." Most "the model is dumb" bugs are underspecified prompts.

**Structure the prompt.** Delimit sections. XML tags work well, such as `<instructions>`, `<context>`, `<examples>` and `<output_format>`. Separate the role and rules, in the system message, from the task, in the user message, from the data, clearly fenced. Structure also enables a good layout for prompt caching, with stable parts first (see `../inference/cost_engineering.md`).

**Few-shot examples are specification by demonstration.** They're often stronger than descriptions, especially for format and edge-case behavior. Curate two to five diverse examples, *including a hard or edge case*. Keep the format 100 percent consistent, because the model imitates format as much as content. For classification, balance the classes, since models pick up label priors, meaning how often each label appears, from the examples.

**Give it room to think.** For non-trivial reasoning, let the model produce its analysis *before* the answer, or use a reasoning model (see `../emerging/reasoning_test_time_compute.md`). Forcing the answer first removes the scratchpad, because each token can only build on the tokens before it (see `../foundations/transformers_attention.md`).

**Positive instructions beat negative ones.** "Respond in formal English" works better than "don't be casual." On long prompts, put critical instructions early AND restate the task at the end, because models attend less to the middle of a long context, the "lost in the middle" effect (see `../foundations/context_windows.md`).

**Define the failure behavior.** Say what to do when the answer isn't in the context, for example "say INSUFFICIENT_DATA." Unspecified failure modes become hallucinations (see `../quality/hallucination_grounding.md`).

*Pause here: in the call-summary story, which of these would have stopped the invented next steps?*

Defining the failure behavior. With "if no next step was agreed, write 'none agreed'," the model has a legitimate answer instead of an invention.

### Prompts are code: the practices

**Version control.** Keep prompts in git, as files or templates, not inline f-strings scattered through the code. Review changes like code. Make template variables explicit and validate them.

**Test.** Every prompt that sees real traffic gets an eval set: golden examples plus regression cases from production failures. A prompt change ships when the evals pass, not when one manual try looks good (see `../quality/evals.md`).

**Pin and record.** Log the model, its version and the sampling parameters with every request (see `../foundations/sampling_decoding.md`). Treat a model upgrade as a migration: run the eval suite against the new model before switching.

**One prompt, one job.** Mega-prompts that do five things degrade unpredictably and can't be tested in isolation. Decompose them into a pipeline or graph of focused prompts. That's half of why agent architectures exist (see `agent_architectures.md`).

**A/B test in production** for consequential prompts. Offline evals are necessary but not sufficient.

### Failure modes to recognize

**Instruction dilution.** Put forty rules in a system prompt and the later or middle ones get silently ignored. Prioritize ruthlessly, and move policy into validation code where you can, because deterministic beats instructed.

**Example overfitting.** The model copies an example's *content* into its answers. Make examples obviously schematic and distinct from real data.

**Prompt drift.** Teams patch a prompt for each incident until it becomes contradictory sediment. Refactor prompts like code, and delete rules whose evals still pass without them.

Imagine the week after a model upgrade, a stakeholder forwards three bad outputs. Without evals, the only move is a forty-first rule, which deepens the drift. With evals, you delete rules one at a time and see which earn their place.

**Cross-model portability is limited.** A tuned prompt is tuned *to a model*. Document the intent, with comments, so re-tuning for a new model is re-derivation, not archaeology.

**Prompts leak.** Treat any prompt text that reaches users as attack surface, and assume it will be extracted (see `../llm_agent_security.md`).

### Meta-prompting and automated optimization

Use a strong model to draft, critique or compress prompts, for example: "rewrite this prompt to be unambiguous; list underspecified cases." Automated prompt optimization, in the style of DSPy or GEPA, evolves prompts against an eval metric, and it's maturing fast.

*Pause here: what does automated optimization need before it can do anything?*

A good eval set. It optimizes against a metric, so without one it has nothing to climb. That's the deeper point: **the eval is the asset; the prompt is derived.**

## Practice rep (55 min, pass/fail)

Fifty-five minutes, pass or fail. You need Python and an API key. You will rebuild the call-summary story from this doc the engineering way: an eval first, then a prompt change judged by evidence, then a cleanup of rule sediment. Keep each prompt version as its own file, and write predictions in `prompt_lab.md` before each run.

1. **Eval harness first, 20 minutes.** Write ten short fake call transcripts. Bury concrete numbers in small talk in most of them, like "we'll need 40 seats by March", and make two of them end with no next step agreed. Write checks in code, not by eye: every expected number appears in the summary, the summary has at most three bullets, and for the two calls with no next step it says "none agreed" instead of inventing one. Prompt version one is just "Summarize this call." Log the prompt version, the model name and version, and the temperature with every request. Predict the score out of ten for each check, then run it.
2. **Change with evidence, 20 minutes.** Write version two: the explicit spec from this doc, "Summarize in 3 bullets for a technical audience; include concrete numbers; omit marketing language", with XML tags separating instructions, examples and the transcript, one hard example with numbers buried in small talk, and the failure rule "if no next step was agreed, write none agreed". Predict which checks improve, then run it twice.
3. **Delete the sediment, 15 minutes.** Add ten incident-style rules to version two, including a contradicting pair like "never use bullet points" and "use bullets for action items". Run it and record the score. Then delete rules one at a time, rerunning each time, and keep only the rules whose removal makes a check drop.

**Pass:** predictions written first and every score comes from code. Version two beats version one on the numbers check and scores two out of two on the no-next-step calls, in both runs. Part 3 ends with fewer rules than it started with and a score at least as good as plain version two. Every logged request carries prompt version, model and sampling settings.

**Fail:** any prediction skipped, any score judged by reading outputs instead of by the checks, or a part 3 "fix" that adds a new rule instead of deleting old ones.

## Self-check (5 questions, answers at bottom)

1. In the call-summary story, summaries started inventing next steps. Which practice would have prevented it, and why?
2. Why should few-shot examples keep a perfectly consistent format and include a hard case, and what is example overfitting?
3. A system prompt has grown to forty rules and the middle ones are ignored. What is this called, and what do you do about it?
4. How should you treat switching to a new model version?
5. What does "the eval is the asset; the prompt is derived" mean in practice?

---

<details><summary>Answers</summary>

1. Defining the failure behavior. Unspecified failure modes become hallucinations. With "if no next step was agreed, write none agreed", the model has a legitimate answer instead of an invention.
2. The model imitates format as much as content, so an inconsistent format gives inconsistent outputs, and a hard case shows it what to do at the edge. Example overfitting is when the model copies an example's content into real answers, so examples should be obviously schematic and distinct from real data.
3. Instruction dilution. Prioritize ruthlessly, move policy into validation code where you can, because deterministic beats instructed, and delete rules whose evals still pass without them.
4. As a migration. A tuned prompt is tuned to a model, so run the eval suite against the new model before switching, and keep logging the model, version and sampling parameters with every request so drift is traceable.
5. Prompts change with every model, but a good eval set of golden and regression cases keeps its value and tells you whether any prompt is good. Automated optimizers like DSPy or GEPA can only climb against an eval metric, so without the eval there is nothing to optimize.

</details>

## Related

- `../quality/evals.md` (the other half of this discipline), `structured_outputs.md`, `../emerging/context_engineering.md` (this doc's agent-era successor)
