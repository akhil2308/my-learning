# Agent Skills: Progressive-Disclosure Instructions

How to give an agent a large library of know-how without paying for all of it on every call.

---

## In plain words

An agent often needs to know many procedures: how your team deploys, how to write a migration, how to fill a report template. Paste them all into the system prompt and every call carries every instruction. A skill is a small folder with a name, a one-line description and the full procedure. The agent sees only names and descriptions up front, and opens a procedure only when a task matches. **Skills are context engineering applied to instructions** (see `../emerging/context_engineering.md`): the same budget mindset, pointed at "how to do things" instead of "what is true."

## Why it matters: the problem

Picture an internal platform agent on Kubernetes. Over six months, people add rules to its system prompt: rolling back a deployment, rotating a Redis password, writing a Postgres migration, formatting an incident report. It grows to thirty sections. Every call re-bills all thirty, and the one rule that matters for *this* task sits buried under twenty-nine that don't, so it quietly gets skipped.

With skills, the agent carries thirty short descriptions and, when someone asks for a rollback, loads just that procedure at full detail. Coding agents and assistant products use this to ship large procedure libraries without bloating every request.

## How it works

Let's follow one request: "Roll back the payments service to yesterday's release."

The agent's context starts with skill names and descriptions. One reads "rollback: how to roll back a Kubernetes deployment safely," a few tens of tokens. The request matches, so the agent loads that skill's `SKILL.md` body: check the current release, confirm with a human, run the rollback, verify health checks. The procedure says to run `validate.py` on the target release, so the agent runs the script instead of reasoning through validation in English. A linked reference file, say the services whose migrations must be reversed, is read only if this rollback needs it. The rest of the library never enters the context.

## The mental model

Think of a big reference library.

The catalogue cards, each with a title and a one-line summary, are always in front of you: level one. When a card matches, you pull the book: level two, the `SKILL.md` body. Footnotes point to appendices you fetch only if the chapter sends you there: level three, the resources and scripts. A librarian handing you a calculator instead of explaining long division is the script.

Where it breaks: a human judges which card fits well. The agent picks only from the description's wording, and if two blur together, it may pull the wrong book or none.

## The types, from simple to deep

### What a skill is

A skill is a directory: `SKILL.md`, whose frontmatter holds a name and one-line description and whose body holds the procedure, plus optional resources such as reference docs, templates and executable scripts.

### Progressive disclosure, in three levels

The diagram shows cost by level. Level one is always in context, at roughly tens of tokens per skill. Level two loads on trigger, at roughly hundreds to low thousands of tokens. Level three is unbounded in size but never in context unless the procedure fetches it.

```
L1  name + description     always in context      ~tens of tokens each
L2  SKILL.md body          loaded on trigger      ~hundreds–low thousands
L3  linked resources       read only if the       unbounded — never in
    / scripts              procedure needs them   context unless fetched
```

You pay for depth only when it's used. Fifty skills at level one cost less than one verbose system-prompt section. It's the same selection economics as tool count in `tool_use.md`: show the model a few things, each cheap, and put the detail behind a fetch.

*Pause here: why not just make level two the system prompt and skip level one?*

Fifty level-two bodies would be tens of thousands of tokens on every call, with attention degrading as the prompt grows. Level one is the index that lets you load only what you need.

### Deterministic steps become scripts, not prose

A skill that says "run `validate.py`" beats one that describes the validation in English, which the model re-interprets each time. That's the *model decides, code computes* boundary from `tool_use.md`, applied to instructions.

### When skills beat the alternatives

**Versus prompt stuffing.** Putting everything in the system prompt means it's re-sent and re-billed on every call, it dilutes attention, and it buries the rule that matters for this task under thirty that don't. Skills load the relevant one or two procedures at full fidelity, instead of thirty at degraded attention.

**Versus fine-tuning.** Procedures change weekly, and model weights resist change. A skill is a markdown edit: versionable, diffable, reviewable, live immediately, and it works across model swaps. Fine-tune for style or format at high volume (see `../training/lora_peft.md`). Write a skill for "how we do deployments here."

**Versus tools.** A tool is a capability: fetch, change or compute something. A skill is knowledge about a procedure: which tools to use, in what order, with what checks. Skills routinely orchestrate tools; they don't replace them.

### The honest limit

The model has to *choose* to load the right skill, and it chooses from the description alone. That's the same coin-flip routing failure you get with ambiguous tool descriptions in `tool_use.md`. Descriptions carry the behavior here too.

Imagine a "deploy-hotfix" skill whose description overlaps with "deploy." At 2 a.m., mid-incident, the agent loads the normal deploy procedure, which waits for a full test run, and the hotfix sits queued for forty minutes. Only one line's wording was broken. Say when to use a skill and when not to.

*Pause here: how do skills relate to agent memory?*

Skills are curated, *shared* memory: written and reviewed by people, the same for every agent. Memory in `agent_memory.md` is learned, *per-agent* state.

## Related

- `../emerging/context_engineering.md` (the discipline this instantiates: just-in-time loading, technique 1), `tool_use.md` (the selection tax, descriptions as behavior), `../inference/cost_engineering.md` (why level-one-only visibility wins), `agent_memory.md` (skills are curated *shared* memory; memory is learned *per-agent* state)
