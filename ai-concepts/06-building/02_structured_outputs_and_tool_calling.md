# Structured outputs and tool calling

## The short version

A language model writes text, one small piece at a time. Your code, on the other hand, wants data: a Python object with the right fields, a route name from a fixed list, a function to call with arguments of the right types. Structured outputs are the techniques that make a model's answer come out in an exact, machine-readable shape. Tool calling is the specific case where that shape is a request to run one of your functions, so the model can look things up and take actions instead of only talking.

People bother because this is the seam where a model meets ordinary software. Almost every production failure at that seam looks the same from outside: the code expected one shape and got another. A stray sentence before the data, a missing field, a word that is almost the right category name. Each of these turns into a crashed request, a retry that costs money, or worse, a silently wrong action.

The key idea is that there are two very different ways to get structure. You can ask for it, in the prompt, and hope. Or you can enforce it, by stopping the model from ever writing a piece of text that would break the shape. Modern APIs offer the second, and knowing exactly what it guarantees, and what it does not, is most of the skill.

## The problem it solves, and where you meet it

Picture the supervisor in one of your LangGraph multi-agent systems, served behind a FastAPI endpoint. On each turn, the supervisor node asks the model to decide which specialist should handle the request: the deploy agent, the logs agent, the billing agent, or finish. The prompt says to respond with JSON containing a route field and an arguments object, and a Pydantic model parses the reply.

In testing it is fine. In production, about one request in fifty crashes the graph. Some crashes are JSON parse errors. Some are Pydantic validation errors. And a few requests do not crash at all but vanish into a dead end, because the model returned a route called billing agent with a space and a suffix, which matches no edge in your graph, so the conditional edge falls through to its default.

The wrong instinct is to harden the prompt and wrap it in retries. You add a line in capital letters saying respond only with JSON. You add a regular expression that strips Markdown code fences. You add a retry loop that tries up to three times. The crash rate drops, but your ninety-ninth percentile latency doubles because some requests now make three model calls, costs go up, and occasionally the retry picks a different route from the first attempt, which confuses the traces.

So you pull a week of failures from your traces and sort them. There are three distinct causes. First, the model sometimes opens with a friendly sentence like here is the routing decision, then the JSON, so the parser chokes on the first character. Second, your schema included a free-text reasoning field before the route, and on long conversations that reasoning grew until it hit the max tokens limit, so the JSON was cut off mid-string. Third, the route field was declared as a plain string, so nothing stopped the model from writing a plausible near-miss instead of one of the four exact names.

All three have the same root cause. The format was requested, not enforced. At every step of generation the model was free to choose any token in its vocabulary, and most of the time it chose well, but nothing made the bad choices impossible.

The fix has four parts. Turn on the provider's schema-enforced output mode, or define the routing decision as a strict tool, so the decoder can only produce text that fits your schema. Declare the route as an enum of exactly the valid node names, so a near-miss is impossible to write. Keep the reasoning field, if you want it, short and bounded, and check the stop reason before parsing so a truncated response is handled as truncation rather than as bad JSON. And keep the Pydantic validation, because it still catches the things a schema cannot express, like an argument that is well-formed but refers to a service that does not exist.

You meet this everywhere a model feeds code. Routers and supervisors in multi-agent systems. Extraction pipelines that turn emails, tickets or PDFs into database rows. Classifiers. Agents that call tools, which is every agent. Evaluation judges that return a score. Any FastAPI endpoint whose response model is filled by a language model.

The judgment this buys you is the ability to tell two failures apart that look identical from outside. One is a syntactic failure: the output does not have the right shape, so it will not parse or validate. The other is a semantic failure: the output has exactly the right shape, but the values are wrong, like a well-formed tool call with an invented identifier. Both surface as bad output. Enforced structure eliminates the first almost entirely and does nothing at all about the second.

## How it works

Start with tool calling, because structured output grew out of it.

First, you describe each tool to the API: a name, a plain-language description, and a JSON Schema for its arguments. The provider does not hand this to the model as a separate channel. It serialises the definitions into the prompt itself, in a format the model saw during training, usually near the start alongside the system prompt. So every tool definition costs input tokens on every call, and the description is literally prompt text that the model reads. That is why tool design is a form of prompting.

Second, the model has been post-trained to emit tool calls in a special format. When it decides a tool is needed, it writes a marker, the tool name and a JSON object of arguments, then stops. Post-training is covered in the post-training doc in the training part. The key consequence is that a tool call is just generated text in a trained format. The model can get the name wrong or the arguments malformed in exactly the ways it can get any text wrong.

Third, the provider's API parses that text into a structured block in the response, typically with an identifier, the tool name and the parsed arguments, and sets a stop reason saying the model wants a tool used.

Fourth, your code runs the tool. The model never executes anything. It only asks. Your code checks permissions, calls the real function, and sends the result back in the next request as a tool result that carries the same identifier, so the model can match results to calls.

Fifth, the model reads the result and either calls another tool or answers. That cycle of call, execute, return, continue is the agent loop, which has its own doc, the what an agent is doc in the agents part.

Now structured output. The question is how to make generated text fit a shape with certainty rather than probability.

Sixth, recall how generation works. At each step the model produces a score, called a logit, for every token in its vocabulary, typically well over a hundred thousand tokens. Those scores become probabilities and one token is sampled. The sampling and decoding doc in the foundations part covers this.

Seventh, constrained decoding inserts one step before sampling. Your schema is compiled into a grammar, a set of rules for which strings are valid. As generation proceeds, a tracker keeps the current position in that grammar: for example, inside an object, right after a key, so the next thing must be a colon. Before each token is sampled, every token that would make the output invalid has its logit set to negative infinity, which makes its probability exactly zero. The model then samples only among valid tokens. It is not that the model is asked nicely to follow the schema. Invalid continuations are removed from the menu.

Eighth, this is harder than it sounds because tokens are not characters. A single token might be a quote mark followed by a comma and part of a word, and whether it is valid depends on exactly where you are in the grammar. Checking every vocabulary entry at every step would be far too slow. So engines precompute. For patterns expressible as regular expressions, the 2023 Outlines paper by Willard and Louf showed you can build a finite state machine and, for each state, precompute the set of allowed tokens, turning the check into a lookup. Nested JSON needs a more powerful grammar with a stack, because braces can nest arbitrarily deep. The XGrammar engine, published in late 2024, splits the vocabulary into tokens whose validity can be decided ahead of time and a smaller set that must be checked at runtime, and overlaps that work with the GPU's computation, reporting near-zero overhead in end-to-end serving.

Ninth, compilation has a cost you can observe. When OpenAI launched its schema-enforced structured outputs in August 2024, it warned that the first request with a new schema is slower while the schema is processed, under ten seconds for typical schemas and up to a minute for complex ones, with no added delay afterwards because the compiled grammar is cached. Anthropic's documentation likewise says it compiles a schema before the model runs, which can add latency for large schemas, and caches the compiled schema. So the first request after a deploy that changes a schema is slower, and a schema that changes on every request never benefits from the cache.

Tenth, know the guarantee's edges. Constrained decoding guarantees the output is a valid prefix of the grammar at every step. If generation stops early, because of the max tokens limit or a refusal, the output is a valid prefix, not a complete document, and it will not parse. Providers surface this through the stop reason, which is why you check it before parsing. And nothing in the grammar knows whether a value is true. A field declared as a string will hold a string, not necessarily the right one.

Eleventh, generation is left to right, so field order in the schema is order of thought. If your schema puts the final answer before the reasoning, the model commits to the answer first and then writes reasoning to justify it. Put a short reasoning or evidence field first when you want the answer to depend on it.

## The picture to hold in your head

Think of a busy restaurant kitchen where the head chef never leaves the pass.

The head chef is the model. She decides what needs to happen but never cooks anything herself. Everything she wants done, she writes on an order ticket and hands to a runner. The runner is your code. He carries the ticket to the right station, the station cooks, and the runner brings the plate back to the pass for her to inspect. That round trip is a tool call: the chef writes a request, your code executes it, the result comes back.

The stations, grill, fryer, pastry, and what each one can make, are listed on a board by the pass. That board is the tool definitions. The chef can only choose from what is written there, and she knows each station only by how the board describes it. A board that says station three, misc, gets you strange orders. Because the board hangs in the chef's line of sight all service, a huge board with a hundred stations is also a huge distraction, which is why the number and wording of tool definitions matters.

Now the tickets. In the simplest kitchen, the ticket is a blank slip and the chef is told to write clearly. Usually she does, but sometimes she scribbles a note to the runner above the order, or runs out of room halfway through, or writes sea bass grill when the grill station only knows the dish as grilled bass. That is prompted JSON: usually right, no guarantee.

A better kitchen uses a pre-printed ticket pad. Every ticket has labelled boxes: table number, dish, quantity, modifications. For the dish there is no blank line at all, just tick boxes with the exact names of the dishes on the menu. It is physically impossible to write a dish that does not exist. That is schema-constrained decoding: the enum becomes tick boxes, the required fields become boxes that must be filled, and the chef's pen simply cannot make a mark outside them.

But notice what the printed pad does not do. The chef can tick the right box for the wrong table. She can order the salmon when the guest asked for the steak. The ticket is perfectly well-formed and completely wrong. That is the semantic failure that structure cannot catch, and it is why the station still checks the order makes sense before cooking, which is your Pydantic validation and permission checks.

And if the chef is interrupted mid-ticket, the runner gets a half-filled pad. The boxes that are filled are valid, but the ticket is incomplete. That is truncation at max tokens: a valid prefix, not a valid order.

What the analogy gets right is the division of labour, since the model only ever requests and your code always executes, and the difference between a pad that allows mistakes and a pad that makes them impossible.

Where it breaks is in how the pad constrains. A real chef with a tick-box pad still thinks freely and then ticks. A model under constrained decoding has its very next word restricted, so if the model had been about to write a sentence of explanation, it is forced straight into a brace. On most tasks this does no harm, but it is a real intervention on the generation itself, not just a form to fill afterwards. Hold onto that when we get to the debate about whether structure hurts reasoning.

## The types, from simple to deep

### Prompted formats with validation and retry

The simplest approach is to describe the format in the prompt, often with an example, then parse the reply, validate it with something like Pydantic, and on failure send the validation error back to the model and ask it to fix its output. Libraries such as Instructor popularised this loop for Python.

In the kitchen picture, this is the blank slip and a runner who sends back illegible tickets. Pick it when your provider or model has no enforced mode, such as some smaller self-hosted models, or when you need a format that is not JSON. It costs retries, which add latency and money in the tail, and it never reaches certainty. Its real strength is that the retry carries the validator's message, so it can also fix semantic rules that a schema cannot express.

### JSON mode

JSON mode guarantees the output is syntactically valid JSON, but not that it matches any particular schema. OpenAI introduced it in November 2023 alongside GPT four Turbo. It removes the preamble and the stray-fence problems, but keys can still be missing, misnamed or of the wrong type.

In the kitchen picture, this is a pad that forces neat handwriting inside the ticket border but has no labelled boxes. Pick it only when schema enforcement is unavailable. As of late 2026, most major APIs offer full schema enforcement, which makes plain JSON mode largely a legacy option.

### Schema-constrained structured outputs

This is the mode where you supply a JSON Schema and the decoder enforces it. OpenAI launched it in August 2024, reporting that on its evaluation of complex schemas the newly launched model with structured outputs scored one hundred percent, against under forty percent for an older model relying on prompting alone. Anthropic added structured outputs for Claude in beta in November 2025, and by late 2026 the documentation lists it as stable, with both a JSON output format for the final answer and strict mode on tool definitions. Open-source serving engines such as vLLM and SGLang offer the same through grammar engines like XGrammar and Outlines, which the serving at scale doc in the inference part touches on.

There are practical edges. Providers support a subset of JSON Schema, so features like some string length limits or exotic keywords may not be enforced and must be checked in your code. Strict modes usually require every property to be listed and extra properties to be forbidden. Schemas have complexity limits. Changing the schema can invalidate your prompt cache, because it changes what is sent, a mechanism the prompting and context engineering doc in this building part explains. And the first request with a new schema pays the compilation cost.

In the kitchen picture, this is the pre-printed pad with tick boxes. Pick it as your default for any output that code parses. It costs a little first-call latency and some schema design discipline.

### The debate about structure and reasoning

A 2024 paper by Tam and colleagues, titled Let Me Speak Freely, reported that forcing models into formats like JSON significantly hurt reasoning performance, and that stricter formats hurt more. It was widely cited as a reason to avoid structured outputs.

The picture is more nuanced. The team behind Outlines published a rebuttal arguing the study used different, weaker prompts for the structured runs, sometimes without even telling the model to produce JSON or giving it the schema. With matched prompts, their structured runs scored the same or slightly better on the paper's math and letter tasks. An independent replication by Dylan Castillo in December 2024 found the honest answer is that it depends: with an open-weight Llama model, structured was as good or better on most tasks tested, but with one small OpenAI model, unstructured output beat every structured method on one logic task even after prompt fixes.

The mechanism to remember is field order and space to think. If the schema gives the model room to reason before the answer, as a reasoning field placed first, or if the model uses a separate thinking phase that is not constrained, much of the supposed penalty disappears. Anthropic's documentation notes its schema applies only to the final output, not to thinking. The reasoning models doc in the reasoning part covers thinking phases.

In the kitchen picture, this is letting the chef jot notes on a scrap pad before she fills the ticket. Pick a reasoning-first field order, or a thinking model, when the task needs multi-step judgment. It costs output tokens.

### Tool calling basics

Function calling arrived in OpenAI's API in June 2023, and every major provider now supports it. You pass tool definitions, the model returns tool calls, your code executes them and returns results.

A control worth knowing is tool choice. Set to auto, the model decides whether to call a tool. Set to require a tool, or a specific tool, it must call one, which is a neat way to get structured output from APIs that support tools but not response schemas: define a single tool whose arguments are the shape you want, and force it. Set to none, tools are visible but cannot be called.

In LangGraph, you bind tools to the chat model, the model node emits messages containing tool calls, a prebuilt tool node executes them and appends tool messages, and a conditional edge loops back to the model until it stops calling tools. LangChain's with structured output helper does the forced single-tool trick or uses the provider's native schema mode, depending on the method you choose.

In the kitchen picture, this is the basic ticket and runner cycle, and tool choice is the expeditor saying you must send a ticket now, or no tickets this round. Pick forced tool choice for routing decisions and extraction. It costs nothing extra.

### Tool design

Once the mechanics work, the quality of an agent depends heavily on the tools themselves. Anthropic's September 2025 guide on writing tools for agents distils lessons that are worth treating as defaults.

Do not wrap every API endpoint one to one. Build fewer tools that match whole tasks: a search contacts tool is better than a list contacts tool that returns everything and leaves the model to scan it. Namespace related tools with shared prefixes by service and resource, so the model can tell them apart. Return meaningful fields, like names, rather than opaque identifiers like UUIDs, because the guide reports that natural-language identifiers reduced hallucinated identifiers and improved precision. Offer a response format option, concise or detailed: in their example, the concise response used about a third of the tokens, seventy-two against two hundred and six. Paginate, filter and truncate by default; the guide notes Claude Code capped tool responses at twenty-five thousand tokens by default at the time. Write error messages that tell the model what to do next, not a bare status code or a stack trace. And write descriptions as if for a capable new colleague, with unambiguous parameter names like user identifier rather than user.

Strict mode belongs here too. With strict tool definitions, the arguments the model writes are guaranteed to match the schema, which removes a class of runtime errors in your tool node. It does not stop the model passing a wrong but well-typed value.

In the kitchen picture, this is designing the stations and the board: clear names, sensible grouping, stations that send back a useful note like out of salmon, sea bass is available, rather than just refusing. Pick these principles for every tool. They cost design time and, above all, evaluation, since the guide's core advice is to measure tool changes on realistic multi-step tasks.

### Parallel tool calls

A single model response can contain several tool calls at once. OpenAI added this in November 2023, and other providers followed. When the model needs the pod status, the recent deploys and the error rate, it can ask for all three in one turn, your code runs them concurrently, and the model sees all three results together. That saves whole model round trips, which are usually the slowest part of an agent loop.

The catch is independence. Parallel calls are safe when the calls do not depend on each other and do not have conflicting side effects. If one call creates a resource and another uses it, or two calls write to the same record, running them concurrently is a race. LangGraph's tool node runs the calls in one message concurrently, so your tools must be safe to run at the same time, or you must disable parallel calls for that agent. Anthropic's API has a setting to disable parallel tool use, and OpenAI's strict structured outputs were, at launch, not compatible with parallel function calls, so check your provider's current rules.

In the kitchen picture, this is the chef writing three tickets at once for three different stations. Pick it for read-only fan-out, like gathering diagnostics. It costs care with side effects and idempotency, which the durable execution doc in the agents part covers for retried actions.

### Scaling to many tools

The newest layer deals with agents that have dozens or hundreds of tools, common once you connect several Model Context Protocol, or MCP, servers. The protocol itself has its own doc, the protocols and skills doc in the agents part.

The problem is that every definition is prompt text. Anthropic reported in November 2025 that a setup of five MCP servers with fifty-eight tools consumed about fifty-five thousand tokens before the conversation even began. They introduced three mechanisms. A tool search tool lets you mark most tools as deferred, so the model initially sees only a search tool and a few core tools, and searches for the rest when needed, at which point their full definitions are loaded. In their example this cut upfront tool tokens by about eighty-five percent and improved tool selection accuracy in their internal evaluations. Programmatic tool calling lets the model write a short Python script that calls several tools inside a sandbox, so large intermediate results are processed there and only the final output enters the context; they reported a thirty-seven percent reduction in tokens on complex research tasks. And tool use examples let you attach sample calls to a definition, to teach conventions a schema cannot express, such as which optional parameters go together; they reported accuracy on complex parameter handling rising from seventy-two to ninety percent in internal testing. These are vendor figures, so treat them as direction, not guarantees.

The general principle works with any provider. Load a small, relevant set of tools per phase or per sub-agent, and let the model retrieve the rest. In LangGraph terms, give each specialist sub-agent only its own tools rather than binding everything to the supervisor. Be aware of the cache trade-off from the prompting and context engineering doc: swapping tool definitions in and out changes the start of the prompt, which invalidates the cache, and deferred loading is designed to add definitions without rewriting what came before.

In the kitchen picture, this is replacing a wall of a hundred station cards with a binder and an index, and letting the chef write a prep list that the sous-chef runs, sending back only the finished plate. Pick these when your tool count passes a few dozen or tool results are large. They cost an extra search step and, for programmatic calling, a sandbox you must trust.

## What to do with this, and when to ignore it

Here is the default to reach for. Any output that code parses should use the provider's schema-enforced mode or a strict tool, never prompt-only JSON. Declare every closed set of values as an enum. Put a short reasoning field first when the decision needs judgment. Check the stop reason before parsing, and treat truncation and refusal as their own cases. Keep Pydantic validation after parsing for the rules a schema cannot express, and return its errors to the model in a retry only for those semantic cases. Design tools around tasks, with clear names, meaningful fields, concise responses and helpful errors. Use parallel calls for read-only fan-out and disable them where side effects interact. Give each sub-agent only the tools it needs.

The main trade-offs are strictness against flexibility, since a tight schema is reliable but can box the model in on open-ended tasks, first-call compile latency against per-call reliability, and tool count against selection accuracy.

Now the qualifiers, where chasing structure is wasted effort.

If the output goes to a human, not to code, do not force it into JSON. A support answer, a summary or an explanation is better as prose. Forcing structure there adds no reliability and may cost quality.

If you are using a provider with enforced structured output, stop writing code that strips fences and repairs broken JSON. That entire category of defensive code belongs to the prompted-format era. Keep the semantic validation; delete the syntax repair.

If your failures are semantic, wrong values in the right shape, no amount of schema tightening will help. The fix is better context, better tool descriptions, returning meaningful identifiers from tools so the model does not invent them, or a verification step. The hallucination and grounding doc in the quality part covers verification.

And do not treat a strict schema as a security boundary. It guarantees the shape of a tool call, not that the call is safe. A perfectly valid call to a delete tool, triggered by instructions hidden in a retrieved document, is still dangerous. Permissions and approval gates belong in your tool code, as the prompt injection and agent security doc in the safety part explains.

## Scenarios where this pays off

### Intermittent parse errors in a FastAPI endpoint

The symptom is a small, steady rate of server errors on an endpoint whose response model is filled by a model, with stack traces pointing at the JSON decoder. The mechanism is prompt-only formatting, where nothing stops the model adding a sentence before the JSON or wrapping it in a code fence. The fix is to switch to the provider's schema-enforced mode, pass your Pydantic model as the schema, and delete the regular expressions that strip fences.

### Valid JSON that is cut off

The symptom is errors that say the JSON ended unexpectedly, concentrated on long inputs, even after enabling structured outputs. The mechanism is the max tokens limit. Constrained decoding keeps every step valid, but a response stopped midway is only a valid prefix. A free-text field, or an array that grows with input size, is usually the culprit. The fix is to check the stop reason before parsing, raise the limit or bound the growing field, and split large extractions into batches.

### A well-formed tool call with an invented identifier

The symptom is a tool returning not found for a deployment identifier that looks real but does not exist, in a perfectly valid tool call. The mechanism is that the schema only demands a string, and the model, having seen the deployment's name but never its identifier, produced a plausible one. The fix is at the tool design level: accept the deployment's name and resolve it in your code, or make the listing tool return identifiers alongside names, and return an error that tells the model to call the search tool first.

### Parallel calls corrupting state

The symptom is flaky behaviour only when the agent does several things at once, like two updates to the same incident record where one overwrites the other. The mechanism is that the model emitted two calls in one turn, your tool node ran them concurrently, and the tools were not safe to run together. The fix is to disable parallel calls for agents with write tools, or make writes idempotent with a compare-and-set on a version column in PostgreSQL, or merge related writes into one tool.

### The supervisor slowed down after connecting more MCP servers

The symptom is higher latency and cost on every turn, and more wrong-tool choices, right after adding a batch of tools. The mechanism is that every definition is prompt text read on every call: tens of thousands of extra tokens, and more similar options to confuse. The fix is to split tools across specialist sub-agents, defer rarely used tools behind a search step where your provider supports it, and measure tool selection accuracy on a fixed set of tasks before and after.

## Questions to answer out loud

How does constrained decoding guarantee that output matches a schema?

Pause and answer.

The schema is compiled into a grammar, and a tracker follows the current grammar state during generation. Before each token is sampled, every token that would make the output invalid from that state has its logit set to negative infinity, so its probability is zero. The model can only sample valid continuations, so every prefix it produces is valid.

Why can output from a strict schema mode still fail to parse?

Pause and answer.

Because the guarantee is that every prefix is valid, not that generation finishes. If the response stops early, from the max tokens limit or a refusal, you get a valid but incomplete prefix that will not parse. That is why you check the stop reason before parsing.

Why does field order in a schema matter?

Pause and answer.

Because the model generates left to right and cannot revise earlier tokens. If the answer field comes before the reasoning field, the answer is committed before any reasoning exists, and the reasoning becomes a justification. Putting a short reasoning field first lets the answer depend on it.

Why do tool definitions cost tokens and affect quality on every call?

Pause and answer.

Because the provider serialises tool names, descriptions and schemas into the prompt itself. They are read on every call as input tokens, and they compete for the model's attention like any other context. More and more similar definitions mean more cost and more chances to pick the wrong tool.

What does strict tool calling protect against, and what does it not?

Pause and answer.

It protects against syntactic failures, meaning wrong tool names, missing required arguments or wrong types, because the decoder cannot produce them. It does not protect against semantic failures, like a valid but invented identifier or a call the user never intended, so your tool code still validates values and enforces permissions.

## The practice problem

Build a small routing classifier of the kind your supervisor uses. Write sixty short user requests, each labelled by hand with the correct route out of five: deploy, logs, billing, docs and finish. Include at least fifteen that are ambiguous or phrased indirectly.

Run three configurations with the same model at temperature zero. The first asks for JSON in the prompt and parses with Pydantic, no retries. The second uses the provider's schema-enforced mode with the route as a plain string field. The third uses the schema-enforced mode with the route as an enum of the five names and a short reasoning field placed before it.

Before running anything, write down two predictions for each configuration: the number of outputs out of sixty that fail to parse or validate, and the number that parse but pick the wrong route.

Then run all one hundred and eighty calls and record both numbers for each configuration.

You pass if the measured parse and validation failure count for the third configuration is zero, and your predicted ranking of the three configurations by wrong-route count, from fewest to most, matches the measured ranking. Ties in the measured counts count as matching either order. You fail if the third configuration has any parse or validation failure, or your ranking is wrong. If the third configuration fails to parse even once, find out why: check the stop reason, because a zero failure rate is the guarantee you are testing. If your ranking is wrong, write one paragraph naming the mechanism you misjudged, for example that the reasoning field helped less than expected on clear cases or that the enum mattered more than the reasoning. Expect about forty-five minutes.

## The thirty-second version

A tool call is just text in a trained format that the API parses, and your code, never the model, runs the tool and returns the result. Tool definitions are serialised into the prompt, so every one costs tokens and attention on every call. Constrained decoding compiles a schema into a grammar and masks every invalid token to zero probability before sampling, so every prefix is valid. That guarantee covers shape, not truth, and a response cut off by the token limit is a valid prefix that still will not parse. Generation is left to right, so a reasoning field placed before the answer lets the answer depend on it. Good tools are few, clearly named, return meaningful identifiers and concise results, and parallel calls are only safe when the calls are independent.

## Sources, for reading, not listening

- OpenAI, Introducing Structured Outputs in the API, August 6, 2024: https://openai.com/index/introducing-structured-outputs-in-the-api/
- OpenAI, Function calling and other API updates, June 2023: https://openai.com/index/function-calling-and-other-api-updates
- OpenAI, New models and developer products announced at DevDay, November 6, 2023: https://openai.com/index/new-models-and-developer-products-announced-at-devday/
- Claude docs, Structured outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs.md
- Anthropic, Writing effective tools for AI agents, September 11, 2025: https://anthropic.com/engineering/writing-tools-for-agents
- Anthropic, Introducing advanced tool use on the Claude Developer Platform, November 24, 2025: https://anthropic.com/engineering/advanced-tool-use
- Willard and Louf, Efficient Guided Generation for Large Language Models, 2023: https://arxiv.org/abs/2307.09702
- Dong et al., XGrammar: Flexible and Efficient Structured Generation Engine for Large Language Models, 2024: https://arxiv.org/abs/2411.15100
- Tam et al., Let Me Speak Freely? A Study on the Impact of Format Restrictions on Performance of Large Language Models, 2024: https://arxiv.org/abs/2408.02442
- dottxt, Say What You Mean: A Response to Let Me Speak Freely: https://blog.dottxt.ai/say-what-you-mean.html
- Dylan Castillo, Structured outputs can hurt the performance of LLMs, December 2024: https://dylancastillo.co/posts/say-what-you-mean-sometimes.html

Connected docs in this section: 01-foundations/07_sampling_and_decoding.md, 02-training/02_post_training_sft_rlhf_dpo.md, 04-inference/02_serving_at_scale.md, 05-reasoning/01_reasoning_models_and_test_time_compute.md, 06-building/01_prompting_and_context_engineering.md, 07-agents/01_what_an_agent_is.md, 07-agents/05_protocols_mcp_a2a_and_skills.md, 07-agents/09_durable_execution_for_agents.md, 08-quality/03_hallucination_and_grounding.md, 09-safety/01_prompt_injection_and_agent_security.md
