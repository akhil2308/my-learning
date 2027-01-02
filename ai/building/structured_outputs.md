# Structured Outputs and Constrained Decoding

Getting a model to return output a program can parse, every time, and knowing what each method actually guarantees.

---

## In plain words

Models write free text, but production code needs data it can parse: JSON matching a schema, valid SQL, one of exactly three labels. You can ask nicely in the prompt, turn on a provider setting that forces valid JSON, or constrain the model token by token so it cannot produce anything outside your schema. "The model usually returns JSON" is not an engineering guarantee, and even the strongest method guarantees shape, not correctness.

## Why it matters: the problem

Picture a FastAPI service that triages tickets with a model, returning a category, a priority from 1 to 5 and a confidence, which a worker writes into Postgres. In testing the JSON is always clean. At ten thousand tickets a day, a small failure rate is dozens a day: markdown fences around the JSON, a cheerful sentence after it, an invented "urgency" field, priority as the string "high." The parser throws, the worker retries forever, and the queue backs up. Tool calling, extraction, text-to-SQL and agent state handoffs all share this problem.

## How it works

Let's follow one ticket through the strongest setup.

You define a Pydantic model, `Verdict`: reasoning, a category limited to three values, a priority from 1 to 5, a confidence from 0 to 1. You send the ticket with that schema in the provider's strict structured-output mode. Inside, the schema becomes a state machine that, at each token, works out which tokens could still lead to valid output and masks the rest. At the category field, only "bug," "feature" or "question" are possible.

You validate the result with Pydantic anyway. Confidence is 0.42, below your 0.5 threshold, so you escalate to a bigger model or a human. Had validation failed, you'd retry with the error fed back.

## The mental model

Think of filling in a paper form at a government office.

Tier one, asking nicely, is a blank sheet headed "please write your name, date of birth and address." Most people comply; some write a paragraph. Tier two, JSON mode, is ruled paper: neat lines, but anything can go on them. Tier three, constrained decoding, is a form with boxes: digits only in the date box, tick boxes for fixed choices. A wrong-shaped answer won't fit. But nobody can stop you ticking the wrong box: shape guaranteed, truth not.

Where it breaks: a person can think on scrap paper before filling boxes. A model forced straight into rigid boxes loses its scratch paper, unless you give it a box for reasoning.

## The types, from simple to deep

### Tier 1: ask nicely, by prompting

You put the schema in the prompt, add few-shot examples, and say "return only JSON, no prose." Depending on complexity, this works roughly 90 to 99 percent of the time. That sounds good, but it means **guaranteed eventual failure** at volume: markdown fences around the JSON, trailing commentary, invented fields, wrong types on edge cases. It's fine for prototypes and never load-bearing on its own.

### Tier 2: JSON mode, a provider flag

The provider constrains decoding so the output is always **syntactically valid JSON**: always parseable. But it's *any* valid JSON. Conformance to your schema, meaning the right fields, types and enum values, is NOT guaranteed. It eliminates parse errors and leaves semantic errors.

*Pause here: with JSON mode on, can the model still return `{"urgency": "high"}`?*

Yes. It's perfectly valid JSON. It just isn't your schema. That's the gap tier three closes.

### Tier 3: schema-constrained or grammar-constrained decoding

This is the real thing. At **every decoding step**, tokens that cannot lead to a valid continuation of the schema or grammar are **masked out**, meaning their logits, the raw scores before sampling, are set to negative infinity, so their probability becomes zero. The model literally cannot produce an invalid field name or type.

How it works under the hood: the JSON Schema, or any context-free grammar, or CFG, such as a SQL dialect or a regular expression, is compiled into a state machine that walks alongside generation and computes the set of allowed tokens at each step. Libraries that do this include **Outlines**, **XGrammar** and llguidance. Serving engines like vLLM and SGLang integrate them on the server side, and the providers' "structured outputs with strict schemas" features are the managed version. Because the masks are compiled ahead of time, the overhead is now close to zero in most cases.

Function calling, where the model fills in arguments for a tool (see `tool_use.md`), is this same machinery applied to tool schemas.

### The honest caveats

**Syntactically perfect is not the same as semantically correct.** Constrained decoding guarantees shape, not truth. `{"sentiment": "positive"}` can still be the wrong classification. A forced schema can even *mask* model confusion, because the model must emit *something* valid. Keep an escape hatch: a `"confidence"` field or an `"unable_to_determine"` option beats forcing a guess.

**Over-constraining can hurt reasoning.** Forcing rigid JSON immediately removes the thinking scratchpad (see `../foundations/transformers_attention.md`). The pattern is to let the model reason in free form first, then emit the structured block. You can do that with a `"reasoning"` field placed first in the schema, or in two steps: think, then extract. Reasoning models handle this natively (see `../emerging/reasoning_test_time_compute.md`).

**Deeply nested or recursive schemas degrade quality.** Flatten where possible. Several simple extractions can beat one mega-schema.

---

### The production pattern: belt and suspenders

Here is a classifier that combines constrained decoding with validation, a confidence gate and retries that feed errors back.

```python
class Verdict(BaseModel):
    reasoning: str                       # scratchpad first
    category: Literal["bug","feature","question"]
    priority: int = Field(ge=1, le=5)
    confidence: float = Field(ge=0, le=1)

async def classify(text: str, retries: int = 2) -> Verdict:
    prompt_extra = ""
    for attempt in range(retries + 1):
        raw = await llm(prompt(text, prompt_extra), response_schema=Verdict)   # tier 3 if available
        try:
            v = Verdict.model_validate_json(raw)                 # validate ANYWAY
            if v.confidence < 0.5:
                return await escalate(text)                      # bigger model / human
            return v
        except ValidationError as e:
            prompt_extra = f"Previous output invalid: {e}. Fix and re-emit."  # error → feedback
    raise StructuredOutputError(text)
```

Walking through it: `reasoning` comes first, so the model thinks before committing. `Literal` restricts the category, and `Field(ge=1, le=5)` bounds priority. Each attempt calls the model with the schema, using tier three where supported, then `model_validate_json` validates anyway. Low confidence escalates instead of returning a guess. A validation error is stored in `prompt_extra` and sent on the next attempt. When retries run out, it raises a clear error instead of looping.

The rules behind it are worth saying out loud. **Always validate, even with constrained decoding.** That's defense in depth, and provider modes have edge cases. Feed validation errors back on retry, because models self-correct well, the same principle as tool errors in `tool_use.md`. Bump the temperature slightly on retry to escape a bad mode (see `../foundations/sampling_decoding.md`). Budget your retries and define a terminal behavior. And track the schema-failure rate as a first-class metric, because a rise means prompt or model drift (see `../quality/llm_observability.md`).

Imagine it's 2 a.m. and the human-review queue triples. Nothing errored; every response was valid. A model update shifted confidence scores down, and the 0.5 gate started catching good answers. Without dashboards on failure rate and confidence, you'd hear it from reviewers in the morning.

*Pause here: why retry with the validation error instead of just retrying?*

A plain retry rolls the same dice. "Priority must be between 1 and 5; you sent 7" says exactly what to change.

### Beyond JSON

Grammar constraints generalize well past JSON. For SQL, constrain output to your dialect and to read-only verbs, and pair that with a least-privilege database role (see `../llm_agent_security.md`). For classification, mask to exactly the label tokens; that also makes the log-probability confidence clean, because all the probability lands on real labels. You can also constrain code to be syntactically valid, or constrain output to a domain-specific language, or DSL.

## Practice rep (55 min, pass/fail)

Fifty-five minutes, pass or fail. You need Python, Pydantic and an API key for a provider that offers both a JSON mode and a strict structured-output mode. You will measure the three tiers side by side, build the belt-and-suspenders classifier from this doc, and see shape without truth. Write predictions in `structured_lab.md` before each run.

1. **The three tiers, measured, 20 minutes.** Write or generate one hundred short support tickets. Classify every ticket three times, at a temperature of about 1 so failures show up: tier one with the schema only in the prompt, tier two with JSON mode, tier three with strict schema mode using the `Verdict` model. For each tier, count two things separately: parse failures, where the text isn't JSON at all, and schema failures, where `Verdict.model_validate_json` rejects it. Predict both counts for each tier first.
2. **Belt and suspenders, 20 minutes.** Implement the `classify` function from this doc against your real model. Then wrap the model call in a fake that returns priority 7 on the first attempt, and show that the retry with the validation error fed back produces a valid answer. Make the fake fail every time, and show the function raises `StructuredOutputError` instead of looping. Add a counter for schema failures so you could graph it.
3. **Shape is not truth, 15 minutes.** Write ten deliberately vague tickets, like "thing is weird sometimes, pls look". Run them with the strict schema as it is, and then with an added `unable_to_determine` category. Predict how many vague tickets get a confident, specific label in each version.

**Pass:** predictions written first. Your part 1 log has parse and schema counts for all three tiers, with tier two showing zero parse failures and tier three showing zero parse failures and zero shape failures. If any range check like priority between 1 and 5 still failed in tier three, you note it as the reason to validate anyway. Part 2 shows both the successful retry and the clean terminal error. In part 3, the escape-hatch version labels fewer vague tickets with a confident specific category.

**Fail:** any prediction skipped, parse and schema failures lumped into one number, or a retry loop with no limit.

## Self-check (5 questions, answers at bottom)

1. With JSON mode on, can the model still return `{"urgency": "high"}` for your ticket schema? What closes that gap?
2. How does schema-constrained decoding work under the hood?
3. If constrained decoding guarantees the shape, why validate with Pydantic anyway?
4. Why is `reasoning` the first field in the `Verdict` schema?
5. At 2 a.m. the human-review queue triples, yet nothing errored. What probably happened, and what should have warned you?

---

<details><summary>Answers</summary>

1. Yes. JSON mode guarantees syntactically valid JSON, any valid JSON, not your schema. Tier three, schema-constrained decoding, closes it, because invalid field names and types can't be produced at all.
2. The schema or grammar is compiled into a state machine that walks alongside generation. At every step it computes which tokens could still lead to valid output, and the rest have their logits set to negative infinity, so their probability is zero. Libraries like Outlines, XGrammar and llguidance do this, and because masks are compiled ahead of time the overhead is close to zero in most cases.
3. Defense in depth. Provider modes have edge cases, and the shape being right says nothing about the content being right. Validation also gives you an error message to feed back on retry.
4. Forcing rigid JSON right away removes the model's scratchpad, because each token can only build on the ones before it. Putting reasoning first lets it think before it commits to a category and priority.
5. A model update shifted confidence scores down, so the 0.5 gate started escalating good answers. Dashboards on the schema-failure rate and the confidence distribution, tracked as first-class metrics, would have shown the drift before reviewers did.

</details>

## Related

- `tool_use.md`, `../foundations/sampling_decoding.md` (logit masking is sampling machinery), `prompt_engineering.md`
