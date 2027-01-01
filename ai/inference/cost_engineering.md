# LLM Cost Engineering

*LLM cost is a design property, not a billing surprise.*

---

## In plain words

Every call to a language model is billed by the token, for what you send and for what it writes back. In a simple chatbot that is easy to reason about. In an agent that loops through many steps, the bill grows in ways that surprise people, because each step re-sends everything that came before. Cost engineering is the set of habits that keep that bill sane. The levers, roughly in order of typical impact, are: send fewer tokens, cache what you do send, route easy work to cheaper models, and batch what isn't urgent. This doc is the checklist version of the cost work you already do on agent platforms.

## Why it matters: the problem

Picture a support agent on your platform built with LangGraph. In testing it costs a few cents per conversation, and nobody worries. Then it launches. Real users have long conversations, the agent calls a CRM tool that returns big JSON payloads, and a supervisor node routes every single step through the frontier model. At the end of the month, the LLM line item is ten times the forecast, and nobody can say which feature caused it.

Two things went wrong. Nobody measured cost per feature, so the biggest drivers were invisible. And the design had cost built into it: huge tool outputs, re-sent every step, on the most expensive model, for steps that a small model could have done.

This applies anywhere you call models at volume: agent platforms, RAG pipelines, support bots, nightly enrichment jobs and eval suites.

## How it works

Start with the anatomy of a bill.

```
request_cost = input_tokens × input_price + output_tokens × output_price (3–5× input)
agent_task_cost = Σ over steps — transcripts GROW: step N re-sends steps 1..N−1
conversation cost grows ~quadratically with turns (stateless APIs re-bill history)
```

The first line says a single request costs its input tokens times the input price, plus its output tokens times the output price. Output tokens are priced higher, commonly three to five times the input price, and some current models go as high as about eight times. The second line says an agent task's cost is the sum over all its steps, and the transcript grows, because step N re-sends everything from steps one through N minus one. The third line follows from that: since the APIs are stateless and re-bill the history every time, **a conversation's cost grows roughly with the square of the number of turns**.

Let's make that concrete with illustrative round prices: three dollars per million input tokens and fifteen dollars per million output tokens. Say an agent task has ten steps. The first prompt is three thousand tokens, mostly system prompt and tool schemas, and each step adds fifteen hundred tokens of tool results and messages. The prompts grow from three thousand tokens to sixteen and a half thousand. Add them up and the task sends about ninety-seven and a half thousand input tokens, while writing only about three thousand output tokens. That is roughly twenty-nine cents of input and four and a half cents of output. The input side dominates, and it is mostly old content being re-sent.

Now turn on prompt caching, which we'll cover below. Every step's prompt is the previous step's prompt plus a bit, so about eighty-one thousand of those input tokens are a repeated prefix, billed at about a tenth of the price. The input cost drops from about twenty-nine cents to about seven, a cut of roughly three quarters, before any cache-write surcharge. Nothing about the agent's behavior changed.

*Pause here: in that example, would cutting the output tokens in half have helped much?*

Barely. Output was four and a half cents out of about thirty-four. The re-sent input was the real cost, which is why the first levers all target input.

Before optimizing anything, **instrument per-request tokens and cost with attribution**: by user, feature, agent and graph node (see `../quality/llm_observability.md`). The top three cost drivers are usually a surprise.

## The mental model

Think of your household electricity bill. You can use less, by turning off lights you are not using. You can reuse, the way a hot-water tank heats water once and serves several showers. You can use a cheaper appliance for simple jobs, like a kettle instead of the oven to boil water. You can run the washing machine at night when power is cheaper. You can install solar panels, which only pay off if you use a lot of power, consistently. And you have a circuit breaker so one faulty appliance cannot burn the house down.

The mapping is direct. Turning off lights is sending fewer tokens. The hot-water tank is caching. The kettle is routing to a smaller model. Night-time washing is the batch API. Solar panels are self-hosting. And the circuit breaker is your budget guardrails.

Where the analogy breaks: a kilowatt-hour is a kilowatt-hour, no matter which appliance uses it. A cheaper model is not just cheaper, it can also be worse at the task. So with models, you always measure quality alongside cost.

## The levers, from simple to deep

### Lever 1: send fewer tokens

This is the simplest lever and often the biggest.

**Trim the transcript.** Compact or summarize old turns. And cap tool outputs. Tool outputs are the number one source of agent bloat: a full JSON API dump enters the context and gets re-sent on every later step. Truncate it or extract what matters at the tool boundary.

**Put the prompt on a diet.** Few-shot examples must earn their tokens or get cut. Audit long schemas and system prompts every quarter, because they are re-sent on every single call.

**Keep retrieval disciplined.** Keep the number of retrieved chunks tight. Reranking and then sending less beats sending everything (see `../rag-guide.md`).

**Cap the output.** Size `max_tokens` to the task, ask the model to be concise, and where volume is high, use structured outputs with short keys.

### Lever 1.5: semantic caching, which skips the model entirely

This is a different beast from prompt caching. A semantic cache stores the **full response**, keyed by how similar the meaning of the request is, measured with embeddings. So "what's your refund policy" and "how do refunds work" hit the same cache entry. It lives in your gateway, with no provider involvement. LiteLLM, Portkey and Kong AI Gateway all ship it as a configuration option.

Repetitive, question-shaped workloads, like support bots and FAQ-style internal tools, can see hit rates of roughly twenty to forty percent. Those requests cost almost nothing and return in milliseconds.

But **the similarity threshold is a correctness dial, not a performance knob**. Too loose, and you return a confident, wrong cached answer to a subtly different question, which is worse than paying full price. Too tight, and you get no hits. Start strict, tune against your eval set (see `../quality/evals.md`), and scope cache keys per tenant so one customer's answer can never leak to another.

It is the wrong tool for agent loops, because every step's context is unique. That is the next lever's job.

### Lever 2: prompt caching, the biggest single win for agents

Here the provider keeps the KV cache of a request's **prefix**. The KV cache is the model's internal working memory of the tokens it has already processed, explained in `inference_internals.md`. When a later request shares that exact prefix, the cached part is billed at roughly a tenth of the normal input price, and the first token arrives faster, because that part does not need to be processed again. Time to first token is called TTFT. Some providers also charge a premium when the cache is first written, so caching pays off once a prefix is reused, not on the first call.

**Lay out the prompt for it.** Put stable content first: the system prompt, tool schemas, reference documents and few-shot examples. Put volatile content last. A single dynamic value early in the prompt, like a timestamp, destroys every cache hit after it.

Agent loops are the perfect customer, because step N's prompt is step N minus one's prompt plus a bit. That is near-total prefix reuse, as the worked example showed.

**Mind the time-to-live.** Caches typically expire after a few minutes, and some providers offer longer options of around an hour at a higher write price. Bursty workflows benefit; sporadic ones don't. Measure the cache-hit rate, and treat a drop as a regression.

*Pause here: a teammate adds "Current time: 14:02:31" to the first line of the system prompt. What happens?*

Every request now has a different first line, so no prefix ever matches, and the cache-hit rate falls to zero. Move the timestamp to the end, or round it, and the hits come back.

### Lever 3: model routing and cascades

Most workloads are a mix of easy and hard requests, and the price spread between small and frontier models is roughly ten to a hundred times.

**Static routing** means classifying tasks at design time. Extraction, classification and formatting go to a small model. Multi-step reasoning goes to a big model. In a graph, this is a per-node choice. Your supervisor's workers don't all need the frontier model, and the router or supervisor itself can often be small too.

**A cascade** tries the cheap model first, validates the result, and escalates only the failures. Validation can be a schema check, a judge model, or a confidence signal from token log-probabilities (see `../foundations/sampling_decoding.md`). This works only when validation is reliable. Beware failures that look plausible and pass silently.

**Distill the stable path.** For a high-volume, well-understood task, fine-tune a small model on the big model's outputs (see `../training/training_pipeline.md`). That classically gives a ten-times or greater cut in unit cost, once volume justifies the effort.

Track **cost per successful task, not cost per request**. A cheap model that needs two times the retries and succeeds less often can lose.

### Lever 4: batch and off-peak

Providers offer batch APIs at about a fifty percent discount, with results within hours, typically up to a day. Use them for anything asynchronous: evals, backfills, embedding jobs and nightly enrichment. Design pipelines to separate interactive work from batchable work early, because retrofitting is harder.

### Lever 5: utilization, if you self-host

When you own the GPUs, cost becomes a utilization game. The tools are continuous batching, prefix caching, quantized weights, and the right-sized model per task (see `serving_throughput.md` and `../AWQ & GPTQ.md`). **Unless you can keep utilization high and sustained, APIs usually win.** It is the same math as `../../system-design/compute/serverless_vs_containers.md`: you pay for idle hardware, the API provider doesn't charge you for idle.

## Guardrails: denial-of-wallet is real

Denial-of-wallet is when a bug or an attacker makes you spend money instead of crashing your service. The guardrails are simple and you want all of them. Set token budgets per user and per API key. Cap agent recursion depth and the number of tool calls. Set `max_tokens` everywhere. Alert on cost anomalies. Add rate limits (see `../../system-design/requests/rate_limiting.md`). For the security angle, see `../llm_agent_security.md` section 6.

Imagine it is 2 a.m. and an agent gets stuck retrying a failing tool, re-sending a growing transcript each time. No error is thrown, because every call succeeds. The first thing that moves is dollars per hour. That is why a cost-anomaly alert, plus a cap on tool calls per task, catches a runaway loop before anything else does.

## Practice rep (60 min, pass/fail)

Sixty minutes, pass or fail. You need Python and an API key for a provider that supports prompt caching and reports cached tokens in its usage data. Write predictions in `cost_lab.md` before each part.

1. **Rebuild the bill, 15 minutes.** Write a function that takes a starting prompt size, the tokens added per step, the number of steps, output tokens per step, and input, output and cached-input prices, and returns the cost of one agent task with and without prefix caching. Feed it the doc's worked example: three thousand tokens to start, fifteen hundred added per step, ten steps, three hundred output tokens a step, and three and fifteen dollars per million. Predict the two totals first, then check them against the doc's numbers. Then run it for thirty steps and say how the ratio changes.
2. **Watch the cache hit, and break it, 25 minutes.** Send a real request with a stable prefix long enough for your provider to cache, such as a system prompt plus tool schemas, then send three follow-ups that share the prefix and add a short new message each time. Log input, cached and output tokens from the usage data, and time to first token. Then put a live timestamp on the first line of the system prompt and repeat. Predict the cached-token counts for both runs first.
3. **Fit a circuit breaker, 20 minutes.** Write a small agent loop, in LangGraph or plain Python, with a fake tool that always fails, so the agent keeps retrying. Add a cap on tool calls per task and a token budget per task that stops the loop and logs why. Run it once without the guardrails, stopping it yourself after a few calls, and once with them.

**Pass:** your calculator matches the doc's figures, about twenty-nine cents of input without caching and about seven with it, within a cent, and you state that input dominates. Part two shows cached tokens on the follow-ups in the stable run and none, or nearly none, once the timestamp is on the first line, with the numbers logged. Part three stops on its own, and the log line says which limit tripped and the tokens spent.

**Fail:** any prediction missing, a calculator that ignores the re-sent history and bills only each step's new tokens, or a guardrail that only limits time and has no cap on tool calls or tokens.

## Self-check (5 questions, answers at bottom)

1. Why does an agent task's input cost usually dwarf its output cost, even though output tokens are priced higher?
2. What exactly does prompt caching reuse, and what single mistake kills the hit rate?
3. How is a semantic cache different from prompt caching, and why is its similarity threshold a correctness dial?
4. When does a cascade from a cheap model to an expensive one save money, and what metric tells you?
5. What is denial-of-wallet, and which guardrails stop it?

---

<details><summary>Answers</summary>

1. Because the APIs are stateless, so every step re-sends the whole growing transcript. In the worked example, ten steps sent about ninety-seven and a half thousand input tokens and wrote only about three thousand output tokens. The re-sent history is the real cost.
2. It reuses the provider's KV cache for an exact matching prefix of the prompt, billed at roughly a tenth of the input price, with a faster first token. Any dynamic value early in the prompt, like a timestamp on the first line, means no prefix ever matches. Put stable content first and volatile content last.
3. A semantic cache stores the full response in your gateway, keyed by meaning through embeddings, so a hit skips the model entirely. Too loose a threshold returns a confident wrong answer to a subtly different question, which is worse than paying. Start strict, tune it on your eval set, and scope the keys per tenant.
4. When most requests are easy and the validation that decides whether to escalate is reliable. Track cost per successful task, not cost per request, because a cheap model that needs more retries and succeeds less often can lose.
5. It's when a bug or an attacker makes you spend money instead of crashing your service, like an agent retrying a failing tool with a growing transcript. The guardrails: token budgets per user and per key, caps on recursion depth and tool calls, `max_tokens` everywhere, rate limits, and a cost-anomaly alert.

</details>

## Related

- `inference_internals.md` explains why output costs more than input.
- `serving_throughput.md` covers self-hosted serving.
- `../foundations/context_windows.md` covers compaction.
- `../quality/llm_observability.md` covers cost attribution.
