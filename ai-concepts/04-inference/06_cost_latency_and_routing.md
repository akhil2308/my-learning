# Cost, latency and routing

## The short version

Every call to a language model has a price and a wait. The price is counted in tokens, the small chunks of text a model reads and writes. You pay one rate for every token you send in and a higher rate for every token the model writes back. The wait has two parts: how long before the first word appears, and how fast the rest of the words follow.

Most of the money and most of the waiting in a real product is not decided by which model you picked. It is decided by how you call it: how much text you resend on every call, whether the provider can reuse work it already did, whether a request needs an answer now or could wait until tonight, and whether a hard model is answering questions an easy model could handle.

This doc is about those levers. Prompt caching lets the provider skip rereading text it has seen before. Batch processing trades speed for a large discount. Routing sends each request to the cheapest model that can handle it. Semantic caching skips the model entirely when the same question was answered before. Latency budgets tell you where the time goes, so you can spend effort where it actually shortens the wait.

## The problem it solves, and where you meet it

Picture this. Your platform hosts a customer support agent built on LangGraph. It has a system prompt of about eight thousand tokens, covering policies, tone and twelve tool definitions. A typical conversation runs fifteen turns, and on each turn the agent calls two or three tools. At the end of the month, finance forwards you the bill. It is roughly four times what the pilot predicted, and someone has already suggested moving to a cheaper model.

The instinct is to compare price sheets. You find a model whose input price is half the current one, run a quick eval, see the quality drop a little, and start arguing about whether half the cost is worth a slightly worse agent.

Stop before that. Open your traces and look at the usage numbers on each call, specifically the input tokens, the output tokens, and the cached input tokens. Two things jump out. First, input tokens outnumber output tokens by about forty to one. Every model call in the loop resends the whole conversation so far: the eight thousand token system prompt, every earlier message, and every earlier tool result. A fifteen turn conversation with three model calls per turn is forty-five calls, each one resending a history that keeps growing. Second, the cached tokens field is zero on almost every call. Somebody added the current date and time to the top of the system prompt last quarter, so the exact text of the prompt changes every second, and the provider can never reuse anything.

The fix has nothing to do with the model. You move the timestamp to the end of the prompt, keep the tool definitions and policies byte for byte stable at the front, and mark a cache point after them. Cached tokens jump to most of every request. Because a cache read costs about one tenth of a normal input token on the major providers as of late 2026, the input bill drops by well over half. Time to first token falls too, because the provider is not recomputing the same eight thousand tokens on every call. Then you look at the background jobs that summarize closed tickets overnight, move them to the batch interface at half price, and route the easy first-turn greetings to a small model. The bill ends up below the pilot estimate, and you never touched the main model.

You meet this everywhere a model runs in a loop or at volume. Agent loops on your platform resend history on every step. RAG pipelines stuff the same retrieved documents into many calls. Evaluation runs send thousands of near-identical prompts. Voice agents live or die on the first few hundred milliseconds. Multi-tenant platforms, like the one you work on, have to attribute cost per customer and per agent, which means you need the token breakdown in your traces anyway.

The judgment this buys is telling apart two situations that look identical on an invoice: an expensive model, and an expensive way of calling a model. The first is fixed by switching models. The second is fixed by changing the shape of your requests, and switching models will not touch it.

## How it works

Start with what a token costs and why. When a request arrives, the provider runs it in two phases, which have their own doc, 04-inference/01_prefill_decode_and_the_kv_cache.md. In the first phase, called prefill, the model reads your whole input in one parallel pass and builds an internal record of it, called the key value cache, or KV cache. In the second phase, called decode, it writes the answer one token at a time, and each new token needs a full pass through the model's weights. Prefill uses the graphics processor efficiently, because thousands of tokens are processed together. Decode uses it poorly, because each step moves all the model's weights through memory to produce a single token per conversation. The doc 04-inference/05_gpus_for_ai_engineers.md explains why that makes decode limited by memory bandwidth rather than arithmetic.

That difference is why output tokens are priced higher than input tokens. As of late 2026, many major models charge about five times as much per output token as per input token, and the spread across the market runs from roughly two times to roughly eight times. Reasoning models add another wrinkle: the hidden thinking tokens they write before answering are billed as output, so a short visible answer can carry a long invisible bill. The doc 05-reasoning/01_reasoning_models_and_test_time_compute.md covers thinking budgets.

Next, why input usually dominates anyway. The model is stateless between calls. It does not remember the previous turn, so your code sends the full history every time. Suppose an agent starts with a ten thousand token prefix and each step adds two thousand tokens of tool calls and results. On step one it reads ten thousand tokens, on step two twelve thousand, on step three fourteen thousand, and so on. Over twenty steps that adds up to roughly five hundred eighty thousand input tokens, while the outputs might total ten thousand. Even at five times the price per token, output is a rounding error. The total input grows with the square of the number of steps, because each step pays again for every step before it. This is the single most important fact about agent cost.

Now prompt caching. When the provider finishes prefill on your request, it has the KV cache for every token in your input. If the next request begins with exactly the same tokens, the provider can keep that cache around and skip recomputing it. That is all prompt caching is: storing the KV cache for a prefix and reusing it when a later request starts with the identical prefix. The match has to be exact from the very first token up to the cache point, because each token's cached state depends on every token before it. Change one character near the top and every token after it has a different history, so its cached state is useless.

Providers expose this in two styles. One style is automatic: OpenAI caches prefixes above a minimum length, around one thousand tokens, without you doing anything, and routes requests by a hash of their opening tokens so that similar prefixes land on the same machine. The other style is explicit: Anthropic lets you place up to four cache markers in a request, and the prefix up to each marker is stored. In both cases, writing the cache can cost a small premium, about one and a quarter times the normal input price for a five minute lifetime on Anthropic and about two times for a one hour lifetime, while reading it costs about a tenth of the normal price, and less on some newer models. Each read refreshes the lifetime. Anthropic builds the prefix in a fixed order, tools first, then the system prompt, then messages, so changing a tool definition throws away everything, changing the system prompt throws away the system prompt and messages, and changing the latest message throws away only what follows. These numbers are a late 2026 snapshot and change often, so check the pricing pages before you build a spreadsheet on them.

The consequence you observe is a field in the usage block of every response, called cached tokens or cache read tokens. When it is large, you are paying a tenth for most of your input and your time to first token drops, because prefill only has to process the new tail. When it is zero, something at the front of your prompt is changing.

Then batch processing. Providers have spare capacity at some hours and not at others. A batch interface lets you upload a file of many requests and accept results within a window, twenty-four hours on both OpenAI and Anthropic. In exchange you pay about half the normal price for input and output, and on Anthropic the batch discount stacks with the cache discount. The provider fills idle slots with your work. You observe results arriving anywhere from minutes to the end of the window, never instantly.

Then routing. Models differ in price by roughly two orders of magnitude for the same request. A router is a small decision step in front of the models that looks at each request and picks which model should answer it. A cascade is a variant that tries a cheap model first, checks the answer, and only calls the expensive model when the check fails. The FrugalGPT paper from 2023 reported matching the best model of the time at a fraction of the cost on its benchmarks using a learned cascade, and RouteLLM from 2024 trained routers on human preference data and reported cutting cost by more than half in some settings without losing quality. Treat those as proof the idea works rather than numbers you will reproduce; your savings depend on how many of your requests are actually easy.

Then semantic caching. Prompt caching reuses work inside the model. Semantic caching skips the model entirely. You embed each incoming question as a vector, compare it with the vectors of questions you answered before, and if one is close enough, you return the stored answer. The doc 01-foundations/04_embeddings_and_vector_space.md explains embeddings and similarity. The risk is the threshold. Research on semantic caches in 2025 showed that the similarity scores of correct hits and wrong hits overlap heavily, so no single cutoff cleanly separates "same question, different words" from "different question, similar words." A low cutoff returns wrong answers. A high cutoff rarely hits.

Finally, latency. The wait a user feels is the sum of several parts. There is network time and queueing at the provider. There is time to first token, which is mostly prefill and grows with input length unless the prefix is cached. There is generation time, which is the number of output tokens divided by the decode speed. In an agent, there are tool round trips between model calls, plus your own code. A latency budget is simply writing those numbers down for a target, such as one second to first audio in a voice agent, and seeing which part is eating it.

## The picture to hold in your head

Think of a law firm that bills by the hour, and you are the client.

The firm charges for two kinds of work. Reading your documents is billed at a modest rate, because a clerk can skim a stack of pages quickly and many pages can be read in one sitting. Drafting the reply is billed at about five times the rate, because a partner writes it one sentence at a time and cannot speed that up by writing several sentences at once. That is input tokens and output tokens, and that is prefill and decode.

The firm has no memory between meetings. Every time you come in with a follow-up question, you must hand over the entire file again: the engagement letter, every earlier memo, every reply. The firm reads the whole file and bills you for it, every visit. By the twentieth visit, the reading charges dwarf the drafting charges. That is why an agent's input bill grows with the square of its steps.

Prompt caching is the clerk keeping a photocopy of the first part of your file on a shelf. If you walk in with a file whose first pages are exactly the same, in exactly the same order, the clerk pulls the copy off the shelf and bills you a tenth of the reading rate for those pages. But the clerk is strict. If page two has changed, even a date at the top, then the clerk has to reread page two and every page after it, because the firm's notes on page three refer back to page two. And the shelf is cleared if nobody asks for that file for a few minutes, unless you paid extra to keep it for an hour. This is why stable content goes first and anything that changes goes last.

Batch processing is the firm's overnight rate. Drop off a box of routine contracts on Friday evening, accept that you will hear back by Saturday evening, and pay half. The firm fills its quiet hours with your box.

Routing is the intake desk. A receptionist reads each request and sends a change-of-address form to a junior associate and a merger negotiation to a senior partner. A cascade is the junior associate drafting first and handing anything they are unsure about up to the partner, who redoes it.

Semantic caching is the binder of past answers at the front desk. When someone asks "what are your office hours," the receptionist reads the answer from the binder without bothering anyone. The danger is a question that sounds like a binder entry but is not: "what are your office hours on public holidays" gets the ordinary hours read back.

The latency budget is how long the client sits in the waiting room: the walk in, the queue at reception, the clerk reading the file, the partner drafting, and every time the partner sends someone downstairs to fetch a record.

Here is what the picture gets right: the asymmetry between reading and writing, the full resend of the file, the strict ordering rule for reuse, the discount for flexible deadlines, and the risk of the front desk binder. Here is where it breaks. A clerk's reading time grows in a straight line with pages, but a model's prefill has a part that grows faster than that, because every token attends to every earlier token. A real clerk would notice that only the date changed and reuse the rest; the cache cannot, because the stored state of every later token genuinely depends on that date. And no real firm lets you see, line by line, which pages were billed at the shelf rate. The provider does, in the usage block, and that visibility is the most useful part.

## The types, from simple to deep

### Writing less

The simplest lever is the size of the request and the answer. Output tokens cost the most and also take the most time, because each one is a separate decode step. Asking for a short answer, a fixed structure, or a capped length cuts both cost and latency in direct proportion. On the input side, trimming tool results before they enter history matters more than trimming the system prompt, because tool results are resent on every later step. In the law firm picture, this is sending fewer pages and asking for a one-paragraph reply instead of a memo. It costs you nothing but attention, which is why it comes first. The doc 06-building/01_prompting_and_context_engineering.md covers how to keep context lean.

### Prompt caching

This is the highest-return change in most agent systems. The mechanism is the shelf of photocopies: stable prefix first, changing content last, and a cache point where stable ends. Pick it whenever the same prefix is sent more than a couple of times within the cache lifetime, which describes almost every agent loop and every system prompt. The costs are subtle. Writing the cache costs a premium, so a prefix used only once is slightly more expensive. Anything that rewrites earlier history, such as summarizing old turns or removing a tool, invalidates the cache from that point on, so your context management and your caching have to be designed together. Caches live on particular machines and are not shared across organizations or regions. And there is a minimum length, so a short prompt will not be cached at all, silently. The way you know it works is the cached token count in the usage data, and you should put that number on your dashboards. The doc 04-inference/02_serving_at_scale.md explains the server-side version of this idea, called prefix caching, which self-hosted engines like vLLM and SGLang use.

### Batch and flexible tiers

The overnight rate. Use the batch interface for anything a human is not waiting on: evaluation runs, nightly summaries, backfills, classification of a data dump, synthetic data generation. On both major providers it is about half price with a twenty-four hour window, and requests do not count against your normal rate limits. Some providers have offered in-between tiers too. As of late 2026 OpenAI documents a flex tier billed at batch rates for synchronous calls that may be slower or refused when capacity is short, though OpenAI says that tier is winding down, and a fast tier that costs more per token for lower latency. The cost of batch is not money but architecture: you need a job that submits, polls, and handles partial failures, which on a Temporal-based platform is a natural fit for a durable workflow. The doc 07-agents/09_durable_execution_for_agents.md covers that pattern.

### Static routing

The intake desk with fixed rules. You decide, in code, that certain request types always go to certain models. Classification, extraction from short text, and greeting turns go to a small model. Multi-step reasoning and code generation go to a large one. This is cheap to build, easy to debug, and often captures most of the savings, because in many products the easy requests vastly outnumber the hard ones. Its cost is that the rules are only as good as your understanding of the traffic, and they rot as the product changes. In LangGraph terms, it is a conditional edge that picks a model by node or by request type.

### Learned routing

The intake desk with a trained receptionist. A small classifier, sometimes an embedding model with a lightweight head, reads the request and predicts whether the cheap model's answer will be good enough. RouteLLM trained such routers on human preference comparisons between a strong and a weak model and found they generalized even when the model pair was swapped. Pick this when your traffic is diverse and you have labeled data or can generate it with a judge model. The cost is a new model to train, evaluate and monitor, and a new failure mode: the router itself can be wrong, and its errors are invisible unless you sample routed requests and score them. The doc 08-quality/01_evals_and_benchmarks.md covers how to build the evaluation set this needs.

### Cascades

The junior drafts and escalates when unsure. The mechanism is to call the cheap model, score its answer with some check, and only call the expensive model if the score is low. The check might be a verifier model, a confidence signal, a schema validation, or, best of all, a hard test such as running the generated code. FrugalGPT showed the idea works at large savings on benchmark tasks. Pick cascades when you have a reliable, cheap check. Their cost is latency on the escalated requests, which now pay for two model calls in series, and the check itself. A cascade with a bad check is worse than no cascade: it either escalates everything, paying twice, or escalates nothing, shipping weak answers.

### Semantic caching

The binder at the front desk. Embed the question, search past questions, return the stored answer above a similarity threshold. Pick it for high-volume, low-variety traffic with answers that do not depend on the user or the moment, such as public FAQ questions. Avoid it for anything personalized, time-sensitive, or where two similar sentences can need different answers, which describes most agent traffic. The cost is correctness: published work in 2025 on verified semantic caching showed that fixed thresholds let the error rate creep up as traffic grows, and proposed learning a separate threshold for each cached entry with an error bound set by the user. If you build one, scope the cache key to the tenant and the context, log every hit, and sample hits for review. Note the contrast with the shelf of photocopies: prompt caching can never return a wrong answer, because the model still runs; semantic caching can, because it does not.

### Latency budgets and the levers for each part

The waiting room, measured. Write down the target and the parts. For time to first token, the levers are a cached prefix, shorter uncached input, a region close to your servers, and a provider tier with less queueing. For generation time, the levers are fewer output tokens, a smaller or faster model, and server techniques such as speculative decoding, which has its own doc, 04-inference/03_speculative_decoding.md. For agent round trips, the levers are parallel tool calls, which the doc 06-building/02_structured_outputs_and_tool_calling.md explains, fewer model calls per task, and moving deterministic steps out of the model into code. Streaming does not shorten total time, but it changes what the user feels, because they see the first words at time to first token instead of at the end. For voice, the budget is tight enough that it has its own doc, 07-agents/08_voice_and_realtime_agents.md. The cost of this work is instrumentation: you need spans for each part, which the doc 08-quality/04_observability_and_tracing.md covers.

## What to do with this, and when to ignore it

The defaults are short. Log input, output and cached tokens on every call, per tenant and per agent, before you optimize anything. Put stable content first and changing content last in every prompt, and treat a change to the system prompt or tool list as something that costs money. Turn on caching and watch the cached share; in a healthy agent loop it should be most of the input. Move anything no human is waiting on to batch. Then, and only then, look at routing, starting with static rules for obvious easy traffic.

Think in cost per completed task, not cost per token. A cheaper model that takes three times as many agent steps to finish, or fails and retries, costs more. A model that writes a long hidden chain of reasoning can cost more than a pricier model that answers directly. The only honest comparison is the same task set, run end to end, with the bill and the success rate side by side.

Be suspicious of semantic caching in agent products. The savings look large in a demo and the failures are silent in production.

Now the qualifier. If your product makes a few thousand calls a day, the entire bill may be smaller than one engineer-day, and none of this is worth more than turning on caching and moving on. If your traffic is dominated by one-shot requests with unique long inputs, such as analyzing a different contract each time, caching will barely help, and the lever is input size and model choice. If you self-host, the price sheet does not exist, and the same ideas reappear as utilization questions in the serving docs. And if quality is still the bottleneck, optimizing cost first is premature: a cheap agent that fails is not cheap.

## Scenarios where this pays off

The first scenario: the cached token count on your support agent's traces drops from most of the input to almost nothing overnight, and both cost and time to first token jump. Underneath, someone shipped a change that inserts the user's name or a request ID into the system prompt, or reorders the tool list on each request because it is built from an unordered set. Every request now has a unique prefix. The fix is to sort tool definitions deterministically, move per-request data after the last cache point, and add an alert on the cached share.

The second scenario: a long-running coding agent on your platform gets slower and more expensive with every step, and the cost of one session is far above what the per-call price suggests. Underneath, input grows with the square of the steps, because every tool output is resent forever. The fix is to cap or truncate tool outputs before they enter history, clear stale tool results, and compact older turns into a summary, while placing the compaction boundary so that the cached prefix survives. The doc 07-agents/04_harness_engineering_and_long_running_agents.md covers compaction in agents.

The third scenario: the nightly evaluation run of your agent builder costs as much as a day of production traffic. Underneath, it uses the synchronous interface at full price, even though nobody reads the results until morning. The fix is to submit it as a batch job inside a durable workflow that polls for results, which halves the cost and also stops it competing with production traffic for rate limits.

The fourth scenario: after you add a router that sends easy requests to a small model, the overall satisfaction score dips slightly and nobody can find why. Underneath, the router misclassifies a slice of requests that look short but need reasoning, such as one-line questions about refunds with conditions. The fix is to sample routed traffic, score it with a judge against the large model's answer, find the misrouted slice, and either retrain the router or add a rule for that slice.

The fifth scenario: your voice agent feels sluggish even though the model streams quickly. Underneath, time to first token is dominated by a long uncached system prompt plus a retrieval call that runs before the model starts. The fix is to cache the system prompt, start retrieval in parallel with speech recognition, and measure each span against a written budget.

## Questions to answer out loud

Why does an agent's input bill usually exceed its output bill, even though output tokens cost several times more?

Pause and answer.

Because the model is stateless, every call resends the whole history, so the input on step n includes everything from steps one through n minus one. Summed over the session, total input grows with the square of the number of steps, while output grows only in a straight line. Past a handful of steps, the repeated input overwhelms the price difference.

Why does changing one character near the top of a prompt destroy the cache for everything after it?

Pause and answer.

The cache stores the key value state of each token, and that state is computed by attending to every earlier token. If an early token changes, every later token's state changes too, so none of the stored states are valid. Matching must therefore be an exact prefix match, which is why stable content goes first.

When does a cascade cost more than just calling the large model?

Pause and answer.

When the check escalates a large share of requests, because those requests pay for the cheap call, the check, and the expensive call in series, adding both cost and latency. It also loses when the check is unreliable, either escalating easy cases or passing weak answers.

What can go wrong with semantic caching that cannot go wrong with prompt caching?

Pause and answer.

Semantic caching returns a stored answer without running the model, so if the similarity threshold matches a question that only looks similar, the user gets a wrong answer. Prompt caching only reuses the model's internal state for an identical prefix and still runs the model on the new tail, so it changes cost and latency but never the answer.

Which part of latency does streaming change, and which does it not?

Pause and answer.

Streaming changes perceived latency, because the user sees tokens from the moment of the first token instead of after the last. It does not change time to first token, which is driven by queueing and prefill, and it does not change total generation time, which is output length divided by decode speed.

## The practice problem

Measure the effect of prompt caching on cost and time to first token.

Take any agent or chat script you have that uses a hosted model with caching support. Build a system prompt of at least five thousand tokens, for example a long policy document plus several tool definitions. Write a loop that sends ten requests in a row with that system prompt and a short changing user message. Run it twice: once with the current timestamp inserted at the very top of the system prompt, and once with the timestamp moved to the end of the user message and, if your provider needs it, a cache marker after the system prompt.

Before you run anything, write down two predictions: the fraction of input tokens you expect to be read from cache in the second run, and how much you expect the median time to first token to drop, as a rough percentage.

Then run both versions and record, from the usage data, the input tokens, cached input tokens and output tokens for each call, and measure time to first token with streaming. Compute the input cost of each run using your provider's published prices.

You pass if the second run shows cached tokens covering at least eighty percent of input on every call after the first, and its total input cost is less than half of the first run's. You fail if the cached share is below eighty percent on any call after the first, even once; in that case, find what in your prefix is changing, fix it, and run again. Separately, compare your written predictions with the measured numbers and write one sentence on why you were off.

## The thirty-second version

Output tokens cost several times more than input tokens because decode writes one token per full pass through the model, while prefill reads many tokens in one pass. Agents still spend most of their money on input, because every call resends the whole history, so total input grows with the square of the steps. Prompt caching stores the model's key value state for an exact prefix and bills reuse at about a tenth, so stable content goes first and anything that changes goes last. Batch interfaces halve the price in exchange for a delivery window of up to a day. Routing and cascades send easy requests to cheap models, and they only pay off when the router or the check is accurate. Latency is queueing, plus prefill until the first token, plus output length divided by decode speed, plus tool round trips, and each part has its own lever.

## Sources, for reading, not listening

- https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- https://platform.claude.com/docs/about-claude/pricing
- https://developers.openai.com/api/docs/guides/prompt-caching.md
- https://developers.openai.com/api/docs/guides/batch
- https://developers.openai.com/api/docs/guides/flex-processing.md
- https://developers.openai.com/api/docs/guides/priority-processing
- https://arxiv.org/abs/2305.05176
- https://arxiv.org/abs/2406.18665v4
- https://arxiv.org/html/2502.03771v5
- https://hackernoon.com/three-numbers-decide-your-llm-bill-and-none-of-them-is-the-input-price
