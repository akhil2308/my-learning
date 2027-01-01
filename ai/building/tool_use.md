# Tool Use and Function Calling: How It Actually Works

"Function calling," demystified: the model never runs anything. It asks, and your code does.

---

## In plain words

When a model "uses a tool," it doesn't run anything. It writes a structured request, like "call `get_weather` with the city Mumbai." Your program decides whether to allow it, runs the real function, and sends the result back as a new message. The model then asks for another tool or answers. Tool use is a conversation protocol plus a loop you own, and most of the engineering is your half.

## Why it matters: the problem

Picture a stock-research assistant on LangGraph with twenty vaguely described tools. One returns a 40 kilobyte JSON dump of financials; another returns `500 Internal Error` when its upstream is slow. The model picks `get_price` when it needed `get_history`, because descriptions overlap. The giant JSON buries the user's question. The flaky tool gets called again and again with the same arguments. And twenty schemas ride along on every call, costing thousands of tokens.

None of that is the model being bad at tools. It's schema and executor design, and every agent and every Model Context Protocol, or MCP, integration runs on this loop.

## How it works

Let's follow one request: "What's the price of Infosys right now?"

First, your code sends the conversation plus tool schemas: each tool's name, description and parameters in JSON Schema. Second, the model replies with text or tool calls; here, a call to `get_price` with JSON arguments. It decides by generating special tokens it was trained to produce: learned behavior, not magic. Third, your code validates the arguments, calls the market-data API, and appends a short tool-result message, like "Price: ₹425.30 as of 14:02 IST." Fourth, the model reads the result and continues, here with the final answer.

Under the hood, the tool schemas are rendered *into the prompt*. They consume tokens; twenty verbose tools can be thousands of tokens on every call (see `../inference/cost_engineering.md`). The model was fine-tuned to emit call syntax when appropriate. There is no hidden layer: it's constrained generation (see `structured_outputs.md`) plus your executor.

The same loop, as four numbered steps:

```
1. Request:  messages + tool schemas (name, description, JSON Schema params)
2. Model:    returns either text OR tool_call(s) {name, arguments-as-JSON}
             (a decision made by generating special tokens — trained behavior)
3. You:      validate args → execute → append a tool-result message
4. Repeat:   model sees result, continues — more calls or a final answer
```

## The mental model

Think of a manager in a meeting room and a team of assistants outside.

The manager, the model, can't leave the room. They write requests on slips: "Get me Infosys's price." The assistants, your executor, check each slip, do the work, and slide back a short note. The menu on the wall describing what assistants can do is your tool schemas. A clear menu gets the right request; a short labeled note gets used; a bare "error" gets the same slip again.

Where it breaks: a human manager gets suspicious of a strange note. The model treats every note as true, and notes can carry instructions from whoever controls the data, so slips and notes get checked like untrusted input.

## The types, from simple to deep

### Schema design is prompt engineering

The model chooses and fills in tools based ONLY on their names, descriptions and parameter schemas. So most tool-use failures are really schema failures.

**Descriptions carry the behavior.** Say when to use the tool and when NOT to: "Use for real-time prices; NOT for historical data, use `get_history`." Include units, formats and one example value. Ambiguous, overlapping tools lead to coin-flip routing.

**Few, powerful, orthogonal tools beat many granular ones.** Orthogonal here means they don't overlap. Selection accuracy degrades as tool count and similarity go up. If two tools are always called together, merge them. If you truly need dozens of tools, retrieve and expose only a relevant subset per request.

**Use enums and tight types over free strings.** Every constraint you encode eliminates a whole class of hallucinated arguments.

*Pause here: why is "Price: ₹425.30 as of 14:02 IST" a better tool result than the raw API response?*

Because the model has to read it. A 40 kilobyte JSON dump poisons the context (see `../foundations/context_windows.md`), costs tokens and buries the one number that matters.

**Design return values for the model, not for machines.** Return the distilled, labeled result, plus an ID the model can use to fetch more detail. Tool output design is the highest return-on-investment and least-practiced skill in this whole area.

**Errors are prompts too.** Return actionable errors the model can react to, such as "date must be YYYY-MM-DD; you sent 12/05/2026." The model self-corrects shockingly well given a good error, and loops hopelessly on `500 Internal Error`.

### The executor you must build: the engineering half

**Validate arguments like user input.** Parse them against the schema with Pydantic, bound the values, and authorize *per argument*, because the model can be influenced by an attacker (see `../llm_agent_security.md` section 3). Never `eval` anything.

**Wrap it for reliability.** Add timeouts, retries with backoff on transient tool failures, and circuit breakers on flaky downstream services. Retry the *tool*, not the language model. Your standard resilience stack (see `../../system-design/productionizing.md` section 4) applies word for word; the model loop just sits on top.

**Run parallel calls concurrently.** Models can emit several independent calls in one turn. Execute them concurrently, for example with `asyncio.gather`, and return all the results together. That's a big latency win for fan-out lookups. Calls that depend on each other stay sequential, and the model handles this well if the descriptions make the dependencies clear.

**Make mutating tools idempotent.** The loop retries, providers redeliver, and the model repeats itself. It's the same discipline as `../../system-design/data/distributed_transactions.md`: put idempotency keys on anything that writes. And add confirmation gates on consequential actions (see `agent_architectures.md`).

Imagine `issue_refund` times out after the payment API actually succeeded, and your wrapper retries. Without an idempotency key, the customer is refunded twice; with one, the retry just returns the first result.

**Add loop guards.** Cap the number of tool calls per task. Detect repeated identical calls, the classic stuck pattern, and then inject a nudge or abort.

**Log every call:** the name, arguments, result size, latency and error. Per-tool success rate is your best single metric for agent health (see `../quality/llm_observability.md`).

### Choosing what becomes a tool

Deterministic logic stays in code. Don't ask the model to add numbers; give it a calculator, or better, don't involve the model at all. Tools are for **capabilities the model lacks**: fresh data, private data, side effects and precise computation. The boundary discipline is: *the model decides and composes; code computes and enforces.*

*Pause here: should "convert this amount from dollars to rupees" be a tool or plain code?*

If it's always needed at a fixed point in the flow, plain code. Make it a tool only when the model must decide whether and when to convert.

**MCP**, the Model Context Protocol, standardizes exactly this tool interface across providers (see `../emerging/mcp.md`).

## Related

- `structured_outputs.md` (how the call is constrained when it's generated), `agent_architectures.md` (the loop's owner), `../llm_agent_security.md`, `../emerging/mcp.md`
