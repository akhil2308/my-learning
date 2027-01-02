# What a large language model is

## The short version

A large language model is a program that has learned to do one thing very well. It looks at a piece of text and guesses what small piece of text should come next. That is the whole job at the lowest level. When you chat with one, it guesses the next piece, adds that piece to the text, and guesses again, hundreds or thousands of times a second.

The surprising part is how much has to be inside a system for that guess to be good. To continue a court ruling, a Python traceback or a chess game well, the model has to have picked up grammar, facts, styles of argument and habits of reasoning. Nobody typed those in. They got squeezed into the model as a side effect of practising the guessing game on an enormous amount of text.

So the model is not a database you query, and it is not a person who remembers you. It is a very large, frozen bundle of numbers, learned once, that turns the text you show it into a guess about what comes next. Almost every behaviour you will meet in production, good and bad, follows from that one sentence.

## The problem it solves, and where you meet it

Picture a ticket landing on your desk. A customer on your agent platform runs a support agent built with LangGraph. Their end user gave the agent a refund amount early in a conversation. Twenty minutes later the agent asked for the amount again, and then confidently quoted a clause from the company's refund policy that does not exist. The product manager asks whether the model is broken. Someone on the call suggests fine-tuning the model on this customer's conversations so that it remembers them better.

That suggestion is the wrong instinct, and it is a very common one. It assumes the memory lives inside the model, so the fix must go inside the model too.

You open the trace in your OpenTelemetry backend and look at the exact request that went to the model on the bad turn. The refund amount is not in it. The conversation had crossed a length threshold, your memory node had summarised the older turns, and the summary dropped the number. The model never saw it. It could not forget something it was never shown. The invented clause has a second cause. The system prompt said to answer using the company policy, but on that turn the retrieval step timed out, and the graph carried on with an empty policy section. The model did exactly what it always does. It produced the most plausible continuation of a support agent quoting a policy, and a plausible policy clause is a made-up one when no real one is on the page.

The fix lives entirely outside the model. Keep hard facts like amounts and order numbers in structured graph state, not only in summarised prose, and put them into every prompt explicitly. Make a retrieval failure a branch of its own, where the agent says it cannot find the policy, rather than a silent empty string. Add a trace attribute listing which facts were present in the prompt, so the next investigation takes one minute. Fine-tuning would have done nothing for the memory bug, and it might have made the fabrication more fluent.

You meet this in every chat product, every agent loop, every retrieval-augmented generation pipeline, or RAG pipeline, and every evaluation you run. The judgment this doc buys is the ability to tell apart two situations that look identical from the outside. One is that the model does not know something. The other is that the model was not shown something. A second, related pair is a problem in the weights versus a problem in the prompt your code assembled. In production, the second of each pair is far more common.

## How it works

Start with what goes in. Your text is first cut into tokens, which are chunks of text, often a word or part of a word, each with an identifying number. A model never sees letters or words directly, only this sequence of token numbers. How that cutting works, and why it matters for cost and for odd failures, has its own doc, 01-foundations/03_tokenization.md.

Next, each token number is swapped for a list of a few thousand numbers, pulled from a big lookup table inside the model. That list is the token's embedding, a position in a space where related tokens sit near each other. Embeddings have their own doc, 01-foundations/04_embeddings_and_vector_space.md.

Then those lists flow up through a stack of layers, often dozens of them. Each layer does two kinds of work. First it lets every position look back at earlier positions and pull in information from them, which is how the word "it" can pick up what "it" refers to. That step is called attention. Then it transforms each position's numbers on their own, through a small network inside the layer. After the last layer, the model takes the numbers at the final position and turns them into one score for every token in its vocabulary, which might be a hundred thousand or more entries. Those scores are called logits. A function called softmax turns them into probabilities that add up to one. The transformer block and attention have their own doc, 01-foundations/05_transformers_and_attention.md.

Now the model has a probability for every possible next token. Something has to choose one. The simplest choice is to take the most likely token every time, which is called greedy decoding. More often the system samples, picking randomly but in proportion to the probabilities, with a setting called temperature that sharpens or flattens them. Sampling has its own doc, 01-foundations/07_sampling_and_decoding.md.

The chosen token is appended to the input, and the whole thing runs again to get the token after that. This loop is called autoregressive generation, meaning each output feeds back in as input. Three consequences follow, and you will observe all three. Output arrives one token at a time, which is why streaming exists and why speed is quoted in tokens per second. A long answer takes roughly proportionally longer than a short one. And the model commits to every token as it goes. It cannot go back and edit an earlier word, so an early wrong turn tends to get defended rather than corrected. Inference engines avoid recomputing the whole prefix on every step with a key value cache, or KV cache, which has its own doc, 04-inference/01_prefill_decode_and_the_kv_cache.md.

Every operation in that stack uses fixed numbers called parameters, or weights. A model described as having seventy billion parameters has seventy billion of these numbers. Stored at sixteen bits each, which is two bytes, that is about one hundred and forty gigabytes just to hold them in memory. The weights are the model. The code that runs them is small and fairly generic. When people say a model was released, they usually mean a file of weights.

Where do the weights come from? Training. They start as random numbers. The training process shows the model real text and, at every position, asks it to predict the next token. It measures how much probability the model gave to the token that actually came next. That measurement is called the loss, and low probability on the real token means high loss. Then every weight is nudged a tiny amount in the direction that would have made the real token more likely. This repeats over trillions of tokens. Meta said its Llama three models were pretrained on over fifteen trillion tokens of text. How that nudging works is the subject of 01-foundations/02_how_neural_networks_learn.md, and the pretraining process itself has its own doc, 02-training/01_pretraining.md.

Training and inference are two completely different activities, and keeping them apart clears up most confusion. Training changes the weights. It costs enormous compute, runs for weeks on thousands of graphics processors, and happens rarely. Inference uses the weights and never changes them. Nothing you send in a request alters the model. So the model does not learn from your conversation, and it knows nothing that happened after its training data was collected, a date called its knowledge cutoff. Any memory a product seems to have is text that the application stored somewhere and pasted back into the next prompt.

That leads to the context window, the maximum number of tokens the model can take in one request. The context window is the model's only working space. Each call to a model API is independent. When a chat feels continuous, it is because your application resends the whole conversation history, or a summary of it, every single time. Positions and context length have their own doc, 01-foundations/06_positions_and_context_length.md.

A model fresh out of pretraining is called a base model, and it is a document continuer, not an assistant. Give it a question and it may answer, or it may continue with five more questions, because on the internet a question is often followed by more questions in a list. A second stage called post-training teaches it the shape of a conversation and the behaviour of a helpful assistant, using curated examples and human or automated feedback. When you send a list of messages with roles to a chat API, the server flattens them into one token sequence, with special marker tokens showing where the system prompt, the user turn and the assistant turn begin and end. That flattening is called the chat template. The model still only predicts the next token. It has just been trained so that the next token after the assistant marker is the start of a good reply. Post-training has its own doc, 02-training/02_post_training_sft_rlhf_dpo.md.

Finally, why does it seem to know things? Because predicting text well forces compression. To give high probability to the true next token across trillions of examples, the cheapest strategy is to capture regularities: that Paris goes with France, that a function opened must be closed, that an argument with a premise usually reaches a conclusion. A fact that appears many times in the training text ends up stored, spread across many weights. A fact seen once, or never, is stored weakly or not at all. But the model still produces a fluent guess, because producing a plausible continuation is the only thing it does. That is the key to hallucination. It is not a separate fault mode that switches on. It is the same mechanism running on an input where the plausible continuation happens not to be the true one. Hallucination has its own doc, 08-quality/03_hallucination_and_grounding.md.

There is real evidence that the computation behind each guess is more structured than a lookup. In 2025 Anthropic published interpretability work on its Claude three point five Haiku model. It found that when writing a rhyming couplet, the model picks the rhyme word before writing the line that leads to it. Asked for the capital of the state containing Dallas, it internally represents Texas first and then reaches Austin, and swapping the Texas representation for California changes the answer to Sacramento. It also found that declining to answer is a default, which a "known entity" feature switches off when the model recognises a name, and that misfires of this feature produce confident fabrication. Interpretability has its own doc, 09-safety/03_interpretability.md.

## The picture to hold in your head

Hold the suggestion strip on your phone keyboard. You type a few words, and the strip above the keys offers three likely next words. That strip is a tiny language model, and its contract is exactly the same as the big one.

Map the steps onto it. The three suggestions are the probability distribution, shown as its top three entries instead of all hundred thousand. Tapping the middle suggestion over and over is autoregressive generation, and you have probably done it for fun and watched a grammatical, confident, meaningless sentence appear. That sentence is a hallucination in miniature: fluent, shaped like something real, and not about anything. The keyboard learned its suggestions from a pile of text before you ever typed, which is training. You typing today is inference. The strip only looks at what is in the text box, which is the context window. If you clear the box, the context is gone. Post-training is like a keyboard that has been taught, instead of finishing your sentence, to finish it in the voice of a polite assistant replying to you.

Here is what the picture gets right. The interface really is that narrow. Text in, a distribution over next pieces out, one piece at a time, no editing backwards. And the strip has no idea whether the sentence it is helping you write is true.

Here is where it breaks, and it breaks in two important places. First, a phone keyboard is mostly counting which words followed which in recent text, and it only looks a few words back. A large language model looks at the whole context window and, behind each guess, builds internal representations of concepts, references and plans, as the interpretability results above show. So "it is just autocomplete" is true about the output mechanism and false about the computation behind it. Second, your phone keyboard quietly adapts to your typing over time. A large language model does not. Its weights are frozen at inference, and anything that looks like adaptation is text your application put back in the box. Keep the strip for the interface and the frozen weights, and drop it when you think about what happens inside one guess.

## The types, from simple to deep

### Base models and assistant models

The simplest split is between the two stages you already met. A base model is the output of pretraining alone. It continues documents. An assistant model, often called an instruct or chat model, is a base model after post-training. It follows the chat template and behaves like a helper.

In keyboard terms, the base model is the plain strip that finishes whatever you started. The assistant model is the strip that has been trained to write a reply.

You pick a base model when you want raw continuation: generating text in the exact style of a corpus, scoring how likely a piece of text is, or as the starting point for your own fine-tuning. You pick an assistant model for almost everything else. The cost of the wrong choice is confusing behaviour. A base model behind a chat interface will ramble, switch speakers, or answer a question with more questions, and people will conclude the model is weak when it is simply the wrong stage. Fine-tuning choices have their own doc, 02-training/04_fine_tuning_and_lora.md.

### Small models and large models

Models range from well under one billion parameters, small enough for a phone, to frontier systems whose exact sizes are often not published. Size changes three things you can measure. A larger model stores more facts, because there are more weights to hold them, so it hallucinates less on long-tail knowledge. It usually follows complicated instructions better. And it costs more per token and responds more slowly, because every generated token has to read every active weight from memory.

You pick a small model for high-volume, narrow tasks with a clear right answer, like classifying an intent, extracting a field or routing a request, especially when you can measure its accuracy on your own data. You pick a large model for open-ended reasoning, ambiguous instructions and work where a mistake is expensive. The cost of going small is a quality cliff that may only show on the rare hard cases, so you need an evaluation set that contains them. How small models are made from big ones has its own doc, 02-training/05_distillation_and_small_models.md, and how size relates to quality has its own doc, 01-foundations/08_scaling_laws.md.

### Open-weight models and API models

Some labs publish the weight file, so anyone can download and run the model. These are open-weight models. Others only offer the model behind a paid web API, so you send text and get text back without ever seeing the weights.

The keyboard picture still fits. With an open-weight model, you own a copy of the keyboard and its learned table. With an API model, you are typing into someone else's keyboard over the network.

Open weights give you control: your data never leaves your servers, you can fine-tune freely, you can pin an exact version forever, and at high steady volume you may pay less per token. The cost is that you now run an inference service, with graphics processors, batching, memory planning and on-call duty, which is a real system with its own docs in the inference folder, starting with 04-inference/02_serving_at_scale.md. API models give you the strongest frontier quality with no infrastructure, at the cost of per-token pricing, rate limits, the provider's data policies, and models that can be updated or retired under you. Which families sit where, as of late 2026, is in 10-landscape/01_the_ai_landscape_late_2026.md.

### Reasoning models

A reasoning model is trained to produce a long stretch of intermediate thinking tokens before its final answer. The core machinery is unchanged. It is still predicting one token at a time. What changed is training: reinforcement learning on problems with checkable answers, such as maths with known results or code with tests, rewards the model when the thinking leads to a correct answer, so it learns to spend tokens on working things out, checking, and backtracking.

In keyboard terms, this is a strip that has learned to scribble a long draft in a hidden box before it writes the message you see. It still cannot edit earlier tokens, but by writing its working out loud, it gets to revisit and revise its approach in later tokens. That partly fixes the "no going back" consequence from the mechanism section.

You pick a reasoning model for multi-step problems, debugging, planning and hard analysis. The costs are latency, because thinking tokens take time before the first useful word, and money, because thinking tokens are usually billed. On simple lookups or formatting tasks, the extra thinking buys nothing and can even hurt. These models have their own doc, 05-reasoning/01_reasoning_models_and_test_time_compute.md, and their training has its own doc, 02-training/03_reinforcement_learning_with_verifiable_rewards.md.

### Dense models and mixture of experts

So far every weight is used for every token. That is a dense model. A mixture of experts model, or MoE model, splits the small network inside each layer into many separate experts, plus a router that picks only a few experts for each token. So a model can have a very large total parameter count, which gives it lots of room to store knowledge, while each token only touches a fraction of the weights, which keeps the compute per token low.

This is where the keyboard picture stops helping, because a phone keyboard has no internal routing worth talking about. Think instead of a hospital where every patient sees only the two or three specialists the triage nurse sends them to, while the hospital as a whole employs hundreds.

You meet this distinction when reading model announcements, which quote a total parameter count and an active parameter count, and when planning hardware. The catch is memory. All the experts must sit in graphics processor memory even though each token only uses a few, so a mixture of experts model is cheap in compute per token but expensive in memory. It has its own doc, 03-architectures/01_mixture_of_experts.md.

### Multimodal models

A multimodal model takes in more than text, such as images, audio or video, and sometimes produces them too. The mechanism keeps the same backbone. An image is cut into patches, each patch is turned by an encoder into a list of numbers in the same kind of space as token embeddings, and those lists are fed into the layer stack alongside the text tokens. From the stack's point of view, a picture is just more positions in the sequence.

The keyboard analogy stretches only a little here. Imagine the text box also accepting a pasted photo, which the keyboard converts into a few hundred invisible pseudo-words before suggesting what to type next.

You pick a multimodal model when the input really is visual or spoken: screenshots for a browser agent, scanned invoices, a voice call. The cost is tokens. A single image can consume hundreds or thousands of token positions, which affects price, latency and how much else fits in the context window. Multimodal models have their own doc, 03-architectures/03_multimodal_models.md.

### Beyond one token at a time

Everything above is autoregressive: left to right, one token per step. A newer family, text diffusion models, generates differently. It starts with a whole block of placeholder or noisy tokens and refines all of them together over several passes, rather than committing to them strictly in order. The appeal is speed, since many tokens can be settled in parallel, and the ability to revise any position during generation. As of late 2026, autoregressive transformers still dominate production use, and diffusion language models are a smaller, actively researched family.

This is the one type where the keyboard picture genuinely fails, because there is no strip proposing the next word. It is closer to a crossword where you pencil in rough guesses everywhere and then firm them up together. Diffusion models have their own doc, 03-architectures/04_diffusion_models.md.

## What to do with this, and when to ignore it

The default mental model to carry into every design decision is this: the model is a stateless function from a prompt to a probability distribution over the next token, wrapped in a loop. Everything about memory, knowledge freshness, tool results and user identity is your application's job to put in the prompt.

So, when an output is wrong, inspect the exact prompt that produced it before you blame the model. Log the fully assembled prompt, including retrieved documents and summarised history, on every call in your tracing. Put the facts the model needs directly in the context, and treat any confident claim that is not grounded in something you supplied as a guess, however fluent. Default to a strong assistant model through an API for new work, measure, and only then move to smaller or self-hosted models where the numbers justify it. Treat fine-tuning as a tool for changing behaviour and style, not for teaching the model your conversation history or fresh facts. Retrieval does that job better, as 06-building/03_retrieval_augmented_generation.md explains.

Now the qualifier. You do not need to understand attention mathematics to ship most features. The prompt-in, distribution-out contract and the stateless loop explain the large majority of production bugs. Arguments about whether the model "really understands" do not change a single engineering decision. What matters is its measured behaviour on your evaluation set, which has its own doc, 08-quality/01_evals_and_benchmarks.md. Parameter-count trivia and leaderboard positions change every few months and are mostly noise for your work. Learn the mechanism once, and then spend your time on prompts, evaluations and traces.

## Scenarios where this pays off

The first scenario starts with an agent that calls the same search tool three times in a row with the same arguments. Your first thought is that the model is looping because it is dumb. The mechanism underneath is usually the context. The tool result was long, your harness truncated it to fit the window, and the truncated version lost the part that answered the question, or the result was never appended as a tool message at all. From the model's point of view, it has not yet seen an answer, so calling the tool again is the plausible next step. The fix is to check what tool output actually reached the prompt, summarise long results instead of cutting them blindly, and give the agent a record of calls already made.

The second scenario starts with a bug report saying the same prompt gives different answers in production and on your laptop. The mechanism is sampling. Production runs at a temperature above zero, so each run draws a different path through the distribution, and one early different token sends the whole continuation somewhere else. Even at temperature zero, batched inference on graphics processors can produce tiny numeric differences that flip a near-tie. The fix is to set sampling parameters explicitly per use case, use structured outputs where you need stable formats, and evaluate over several runs rather than one. Determinism has its own treatment in 01-foundations/07_sampling_and_decoding.md.

The third scenario starts with a coding agent that confidently calls a library function that does not exist. The mechanism is plausible continuation. The made-up name fits the naming pattern of the real library, so it scores high, and nothing in the prompt contradicted it. The fix is grounding and verification: put the real documentation or type signatures in context, and make the agent run the code or the type checker so that reality, not plausibility, gets the last word.

The fourth scenario starts with a latency dashboard showing that response time grows almost in a straight line with answer length. The mechanism is autoregressive generation. Every output token is one more full pass through the model. The fix is to ask for shorter outputs, to use structured output so the model does not pad, to stream so the user sees progress, and to move long generations off the request path. The inference folder explains the time-to-first-token and tokens-per-second split behind this.

The fifth scenario starts with a user asking about a framework release from last month and getting a confident answer about the previous version. The mechanism is frozen weights and the knowledge cutoff. The model's knowledge stopped when its training data was collected, and it has no internal signal that the world moved on. The fix is a search or retrieval tool for anything time-sensitive, plus a system prompt line telling the model the current date.

## Questions to answer out loud

What does a large language model actually output on each step, and how does that become a paragraph?

Pause and answer.

On each step it outputs one score for every token in its vocabulary, turned by softmax into a probability distribution. A decoding rule, greedy or sampling with a temperature, picks one token. That token is appended to the input and the model runs again. Repeating this loop, called autoregressive generation, produces the paragraph one token at a time, with no ability to edit earlier tokens.

Why does chatting with a model feel like it remembers you, when the weights never change at inference?

Pause and answer.

Because the application resends the conversation history, or a summary of it, inside every request. Each API call is independent, and the context window is the model's only working space. Memory is stored text that your code chooses to paste back in, which is why a lossy summary can make the model appear to forget.

What is the difference between training and inference, in terms of what changes?

Pause and answer.

Training changes the weights: it measures the loss on the real next token and nudges every weight to make that token more likely, over trillions of tokens, at huge compute cost. Inference only reads the weights to compute a next-token distribution. Nothing in a request alters them, which is why a model has a knowledge cutoff and does not learn from conversations.

Why does a model hallucinate, in mechanism terms?

Pause and answer.

It always produces the most plausible continuation given its weights and the prompt. When the true fact was rare or absent in training, and the prompt does not supply it, the plausible continuation and the true one diverge, and the model emits the plausible one with the same fluency. Interpretability work also shows a default of declining that a known-entity signal can switch off by mistake, producing confident fabrication.

What does a base model do with a question, and what changes after post-training?

Pause and answer.

A base model continues the document, so a question may be followed by an answer, or by more questions, or by a forum signature, depending on what usually followed similar text in training. Post-training on conversation examples and feedback teaches it the chat template, so the most likely tokens after the assistant marker become a helpful reply. The underlying next-token mechanism is identical.

## The practice problem

Your goal is to see the next-token distribution with your own eyes, and to see the difference between a base model and an assistant model. Use the Hugging Face transformers library on your laptop with a small open model that has both a base and an instruct version, such as the half-billion-parameter Qwen two point five base model and its instruct twin. Both run on a laptop processor in seconds per answer.

Before running anything, write down three predictions in a text file. First, for the prompt "The capital of France is", write the single most likely next token you expect the base model to give, and whether its probability will be above or below one half. Second, for the question "What is a hash map?" sent to the base model as raw text with no chat template, write in one sentence what kind of continuation you expect: a direct answer, more questions, or something else. Third, for the same question sent to the instruct model through its chat template, write the kind of continuation you expect.

Then run all three. For the first prompt, print the top five next tokens and their probabilities from the softmax of the final position's logits, without sampling. For the second and third, generate with greedy decoding and a limit of about sixty new tokens.

You pass if all three predictions match: the top token is the one you named, it lands on the side of one half that you named, and both continuation kinds match what you wrote. You fail if any one of the three does not match. A fail is useful. Write one sentence on which mechanism you misjudged, then run the second prompt once more with a single change of your choice, written down in advance, and check whether the outcome moves the way you expected.

## The thirty-second version

A large language model turns a sequence of tokens into a probability for every possible next token, picks one, appends it, and repeats. Its behaviour comes from billions of fixed numbers called weights, learned in training by nudging them to make the real next token more likely across trillions of tokens. At inference the weights never change, so the model learns nothing from your requests and knows nothing after its cutoff. The context window is its only working space, and every bit of memory a product shows is text the application pasted back in. Post-training turns a document continuer into an assistant by teaching it a chat template. Hallucination is the same plausible-continuation mechanism running where the plausible answer and the true answer differ.

## Sources, for reading, not listening

- Attention Is All You Need, the original transformer paper: https://arxiv.org/abs/1706.03762
- Meta, Introducing Meta Llama 3, for the fifteen trillion token figure: https://ai.meta.com/blog/meta-llama-3/
- Anthropic, Tracing the thoughts of a large language model: https://www.anthropic.com/research/tracing-thoughts-language-model
