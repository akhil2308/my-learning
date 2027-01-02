# Transformers and attention

## The short version

A transformer is the machine inside every large language model you use. It reads a sequence of tokens and, for each position, works out what the next token should be. Its central trick is called attention: every token gets to look back at the tokens before it, decide which of them matter right now, and pull in information from those ones.

Before transformers, language models read text one word at a time, passing a single summary forward like a game of telephone, and long-range details faded. A transformer lets any token look directly at any earlier token in one step, and it does this for all positions at once, which suits graphics cards very well. That combination of direct long-range lookup and massive parallelism is why the design, published by Google researchers in 2017 in a paper called Attention Is All You Need, took over the field.

The model is a tall stack of identical blocks. Each block does two things: a round of attention, where tokens share information with each other, and a round of private thinking for each token, done by a small neural network. Each token carries a running notebook through the stack, and each block adds notes to it. At the top, the notebook of the last token is turned into a guess about the next token.

If you hold one thing from this doc, hold this: attention moves information between positions, the per-token network transforms information within a position, and the running notebook is where everything is kept.

## The problem it solves, and where you meet it

Picture this. Your supervisor agent passes a sub-agent a tool result: a JSON blob of about forty customer records, each with a name, an account status and a renewal date. The user asks, "When does Priya's account renew?" The answer comes back with a renewal date, confidently formatted, and it is the date from the record directly below Priya's.

The wrong instinct is to treat this as a reasoning failure and reach for a bigger model or a chain-of-thought prompt. Sometimes that helps, but it misses what happened. To answer, the model had to do a lookup inside its own context: find the token span that says Priya, then find the renewal date that belongs to the same record, then copy it. That lookup is done by attention heads that match a query against keys. In a JSON blob where forty records have identical structure, the key for "renewal date in record twelve" and the key for "renewal date in record thirteen" look almost the same. The match is soft, so attention spreads weight across both, and the copy step picks up the wrong neighbour.

The fix follows from the mechanism. Make the records easier to tell apart by key: put the customer name on the same line as each field, or flatten the blob to one line per customer, so the date token sits right beside the name it belongs to. Fewer near-identical records in context helps too, which is a retrieval decision, not a model decision. You usually see accuracy recover without changing models at all.

This shows up everywhere you build. It is why long tool outputs confuse agents, why repeated templates in a prompt cause the model to copy from the wrong section, why the first and last parts of a prompt get more weight than the middle, why prefill latency grows faster than prompt length, and why prefix caching works at all.

The judgment this buys you is telling apart two failures that look identical in a trace: the model did not know something, versus the model knew it but its attention could not find or separate it in context. The first needs a better model or retrieval. The second needs a better layout.

## How it works

Start with what enters the model. Text has already been cut into tokens, which has its own doc on tokenization in the foundations folder. Each token is turned into a vector, a list of a few thousand numbers, by looking it up in a learned table. That idea of tokens as points in a space has its own doc on embeddings. For a mid-sized open model such as Llama three with eight billion parameters, each vector has four thousand and ninety-six numbers.

That vector is the start of the token's running notebook, which researchers call the residual stream. The word residual comes from how blocks use it: a block never replaces the notebook, it reads from it, computes something, and adds the result back on. Every block writes into the same shared space, and later blocks can read what earlier blocks wrote.

Now the first half of a block: attention. Every token's notebook is turned into three new vectors by three learned weight matrices. The query says what this token is looking for. The key says what this token offers to others who are looking. The value is what this token will hand over if someone attends to it. These are not three different things stored in the token; they are three different learned views of the same notebook.

For one token, the model compares its query with the key of every earlier token by taking a dot product, which is a single number measuring how aligned two vectors are. A high number means a good match. Those numbers are divided by the square root of the key length, because without that the scores grow with vector size and the next step becomes too peaky to train.

The scores then go through the softmax function, which turns any list of numbers into positive weights that sum to one, with bigger scores getting exponentially bigger weights. These are the attention weights. The token's attention output is the weighted average of the value vectors of the tokens it looked at. If one earlier token gets a weight of nine tenths, the output is mostly that token's value. If the weights are spread, the output is a blur.

There is one rule about who may look at whom. In a language model that generates text, a token may only attend to itself and to tokens before it. This is called the causal mask: before the softmax, scores for future positions are set to minus infinity, so they get zero weight. The reason is training. The model is trained to predict every next token in a passage at once, in parallel, and if position ten could see position eleven, it would just copy the answer.

Attention is not done once per block but many times in parallel, in what is called multi-head attention. The notebook is split across, say, thirty-two heads, each with its own smaller query, key and value matrices. One head might learn to look at the previous token, another at the matching opening bracket, another at the subject of the sentence. Their outputs are joined back together, passed through one more learned matrix, and added to the notebook. In Llama three with eight billion parameters there are thirty-two query heads per block, and they share eight sets of keys and values, a memory-saving design called grouped-query attention that has its own doc on efficient attention in the architectures folder.

Now the second half of a block: the feed-forward network, also called the MLP, short for multi-layer perceptron. This is applied to each token separately, with no communication between positions. It expands the notebook to a wider hidden size, applies a non-linear function, and shrinks it back. In Llama three eight billion, four thousand and ninety-six numbers expand to fourteen thousand three hundred and thirty-six and come back down. Most modern models use a gated variant called SwiGLU, where one projection decides how much of another projection to let through. Research from 2021 found that these layers behave like a key-value memory: the first projection detects a pattern, and the second writes out an associated piece of information. A lot of what the model knows as facts appears to live here.

Before each half, the notebook is normalized, rescaled so its size stays in a sane range. Modern models use a variant called RMS normalization and apply it before each sub-layer rather than after, which keeps very deep stacks trainable.

Stack this block many times. Llama three eight billion has thirty-two blocks; frontier models have many more. After the last block, the final notebook of each position is multiplied by an output matrix that produces one score for every token in the vocabulary, about one hundred and twenty-eight thousand of them for Llama three. Those scores are called logits, and turning them into an actual chosen token is its own doc on sampling and decoding.

One more fact: attention by itself has no sense of order. If you shuffled the earlier tokens, the dot products would be the same. Position has to be injected separately, which has its own doc on positions and context length.

Three consequences you can observe. First, attention compares every token with every earlier token, so processing a prompt of length n costs work that grows with n squared; doubling a long prompt roughly quadruples the attention part of the work. Second, because of the causal mask, the computation for the first thousand tokens of a prompt does not depend on anything after them, so it can be saved and reused, which is what prefix caching and the key value cache rely on; the KV cache has its own doc in the inference folder. Third, every token gets the same fixed number of blocks of computation, no matter how hard the next token is, which is one reason letting a model write out intermediate steps helps on hard problems.

## The picture to hold in your head

Picture a tall office building where the tokens are people, seated in a long row in the order they appeared. Each person carries a personal notebook. The building has one floor per block, and everyone rides up together, floor by floor.

On each floor there are two rooms. The first is a meeting room. Each person walks in holding a question card, which is their query. Pinned to their shirt is a name badge describing what they know, which is their key. Under their arm is a folder of notes they are willing to hand over, which is their value. Each person reads the badges of everyone seated to their left, and only to their left, which is the causal mask. They score how well each badge answers their question, turn those scores into shares of attention that add up to one, which is the softmax, and then take a blend of everyone's folders in those shares. They write a summary of that blend into their notebook, without erasing anything.

Multi-head attention is each person carrying several question cards at once, one per concern. One card asks who spoke just before me. Another asks which bracket did I open. Another asks who is the subject of this sentence. Each card gets its own blend, and all the answers are written in.

The second room is a private desk. Each person sits alone, reads their notebook, consults the memory in their own head, and adds a note. Nobody talks to anybody at the desk. That is the feed-forward network, and the memory is where much of the model's stored knowledge sits.

The notebook is the residual stream. Each floor adds to it and nothing on a floor overwrites it, so a note written on floor three can be read on floor thirty.

On the top floor, the last person in the row reads their notebook and announces their best guess for who should sit down next. That announcement is the logits.

The analogy gets several things right. It captures that attention is about moving information between people and the desk is about thinking alone. It captures that the left-only rule is what lets the whole row ride up together during training. It captures why near-identical badges cause wrong blends, which was the Priya bug.

Where it breaks. Real people choose what to ask, but here the question card, badge and folder are all produced mechanically from the notebook by fixed learned matrices; nobody decides anything. Real notebooks have unlimited pages, but the residual stream is a fixed-size vector, so notes from different floors share the same space and can interfere, a phenomenon interpretability researchers call superposition, which has its own doc on interpretability in the safety folder. And people in a meeting take turns, while here all the scoring happens at once as one matrix multiplication.

## The types, from simple to deep

### Single-head scaled dot-product attention

This is the atom: one set of query, key and value matrices, a dot product, a division by the square root of the key size, a softmax, and a weighted sum of values. In the building, it is one person with one question card.

You would never use a single head in a real language model, but every variant below is built from this. The cost is that one head can only express one pattern of looking at a time. If it has to track both the previous word and the sentence subject, its weights get pulled between two jobs, and the blend becomes mush.

### Multi-head attention

The full version from 2017. The notebook is split into several slices, each head gets its own query, key and value projections over its slice, and outputs are joined. In the building, each person carries a stack of question cards.

The mechanism buys specialization at no extra cost: total computation is about the same as one big head, because each head works on a smaller slice. Interpretability work since 2021 has found heads with crisp jobs, like previous-token heads and induction heads, which find an earlier occurrence of the current token and copy whatever came right after it. Anthropic's 2022 work on induction heads argued these heads are a major part of how in-context learning works. When your agent repeats a pattern from a few-shot example, an induction-style head is very likely doing the copying.

The cost shows up at inference time: every head stores its own keys and values for every past token, so memory grows with heads times layers times context length. That pressure led to the next variants.

### Multi-query and grouped-query attention

In multi-query attention, all heads keep their own question cards but share a single badge and folder per person. Grouped-query attention is the middle ground: heads are split into groups, and each group shares one set of keys and values. Llama three eight billion uses thirty-two query heads sharing eight key-value sets, so it stores a quarter of the keys and values a full multi-head design would.

In the building, people still ask many different questions, but each person pins on fewer badges. You pick this because keys and values are what fill the memory of a serving GPU, and a smaller cache means bigger batches and longer contexts. The cost is a small loss of expressiveness that most labs judge worth it. These designs, plus later ones like multi-head latent attention, have their own doc on efficient attention and hybrid models.

### Causal, bidirectional and encoder-decoder transformers

The original 2017 transformer had two halves: an encoder, where every token could see every other token in both directions, and a decoder, which used the causal mask and also attended to the encoder's output through cross-attention. That design was built for translation.

Encoder-only models like BERT drop the mask entirely: everyone in the row can read everyone's badge. That is excellent for understanding a fixed piece of text, which is why many embedding and reranking models are built this way, but it cannot generate text left to right. Decoder-only models, the GPT family, Llama and, as far as is publicly known, nearly every chat model, keep only the causal half.

You would pick an encoder when you need a representation of a whole passage, such as embeddings for retrieval or a classifier. You pick a decoder-only model for generation. Decoder-only won for language models because one simple training objective, predict the next token, scales to enormous data without labels, and because the causal structure makes caching and reuse straightforward.

### The feed-forward network and its gated variants

The original block used a plain two-layer network with a ReLU in the middle, a function that zeroes out negatives. Most modern models use SwiGLU, proposed in a 2020 paper on gated linear unit variants: two parallel projections, one passed through a smooth activation and used to gate the other element by element. In the building, the private desk now has a filter that decides which memories to let through.

This half of the block holds most of a dense model's parameters; in Llama three eight billion it is roughly four fifths of each block. That matters because it is the obvious place to make sparse. Mixture of experts replaces one big feed-forward network with many smaller ones and routes each token to a few of them; in the building, the floor has many specialist desks and each person is sent to a couple. That has its own doc on mixture of experts in the architectures folder.

### The residual stream as the communication channel

The deepest way to see a transformer, popularised by Anthropic's 2021 mathematical framework for transformer circuits, is to stop thinking of layers as a pipeline and think of the residual stream as a shared bus. Every attention head and every feed-forward network reads a linear projection of the bus and writes a linear projection back. Nothing is passed only from layer to layer; anything written early can be read by anything later.

In the building, the notebook stops being a personal diary and becomes the only medium anyone has. A head on floor two can write a note saying "my previous token was Priya," and a head on floor nine can use that note as part of its key, which is exactly how an induction head is assembled from two heads in different layers.

You pick this view when debugging, steering or interpreting models. It explains why you can sometimes remove a whole middle layer with little damage, why probes trained on the residual stream can read out concepts, and why steering vectors added to it can change behaviour. The cost is that the bus has fixed width, so features crowd and overlap, which is why reading the bus needs tools like sparse autoencoders; those have their own doc on interpretability.

### Long sequences and the quadratic wall

Plain attention compares each of n tokens with up to n earlier tokens, so both compute and the size of the score matrix grow with n squared. At a few thousand tokens that is nothing. At hundreds of thousands it dominates the bill. The building analogy maps cleanly: if the row doubles, every person reads twice as many badges, and there are twice as many people, so the meeting takes four times as long.

There are three families of response, and each has its own doc. FlashAttention computes exactly the same result but in tiles that stay in fast on-chip memory, so the score matrix is never written out in full; the arithmetic is still quadratic, but the memory traffic is not. Sliding window and sparse attention let each token read only a subset of badges, trading reach for cost. State space models and hybrid designs replace some attention layers with a running summary that costs the same per token no matter how long the row is, accepting a lossier memory in exchange. All three are covered in the doc on efficient attention and hybrid models.

## What to do with this, and when to ignore it

The default view to carry into your work is simple. Your prompt is a row of people, and the model can only answer from what one person can find by matching their question against everyone else's badges. Design context so the right badge is unique and close to the thing it labels. Put identifiers next to the values they identify. Avoid long stretches of near-identical structure. Keep instructions that must apply everywhere short and distinctive. When an agent copies the wrong field, suspect attention before you suspect intelligence.

Second default: respect the causal structure. Anything stable belongs at the start of the prompt and anything per-request belongs at the end, because the computation for a prefix does not depend on what follows it, and every serving stack exploits that with prefix caching. A timestamp at the top of your system prompt silently throws that reuse away.

Third default: remember the fixed depth. Each generated token gets the same number of blocks. A task that needs more serial steps than the stack has, like multi-digit arithmetic or tracking state across many hops, will fail when done in one token and succeed when the model writes intermediate tokens, because every written token becomes a new person in the row that later tokens can read. That is the mechanical reason chain of thought works, and it has its own doc on reasoning models.

When to ignore this. You do not need head-level detail to build a RAG pipeline or a LangGraph supervisor. If a failure reproduces across model families and prompt layouts, it is more likely a retrieval or specification problem than an attention problem, and staring at attention maps is wasted time. Attention weights are also not explanations: a head can attend strongly to a token whose value contributes almost nothing, so do not ship "the model attended to this sentence" as a citation feature. And do not try to reason about frontier model internals from the 2017 diagram; the core mechanism is the same, but grouped queries, mixture of experts, hybrid layers and long-context tricks change the costs a lot.

## Scenarios where this pays off

### The wrong record gets copied

Symptom: an agent quotes a value that exists in the tool result but belongs to the adjacent item, and it does so confidently. The mechanism is soft matching between a query and many near-identical keys, which spreads attention weight across neighbouring records and blends their values. The fix is layout: one line per entity with the identifier repeated beside each field, fewer near-duplicate records in context, or a deterministic code path that selects the record before the model ever sees it.

### Prefill latency climbs faster than prompt size

Symptom: your observability dashboard shows time to first token roughly doubling when a sub-agent's context grows from fifty thousand to seventy thousand tokens, even though the prompt only grew by forty percent. Underneath, the attention part of prefill grows with the square of length, so it starts to dominate once prompts are long. The fix is to cut context, not to tune the server: summarise old turns, isolate sub-agents so each sees only its slice, and keep stable prefixes cacheable so the expensive part is computed once.

### Prompt caching stops hitting

Symptom: your provider's cache hit rate drops to near zero after a harmless-looking change to the system prompt. The mechanism is the causal mask: the cached keys and values for a prefix are only valid if every token before them is identical, so inserting a dynamic value near the top invalidates everything after it. The fix is to move dynamic content, like the current date, the user's name or retrieved documents, below the stable instructions and tool definitions.

### The model cannot count letters or reverse a string

Symptom: a cheap classifier step fails on tasks like counting characters in a product code. Two mechanisms stack. Tokens hide characters, which the tokenization doc covers, and each output token gets a fixed number of blocks, so the model cannot loop. The fix is to give the model a tool for exact string work, or let it write out intermediate tokens, or do it in Python before the model sees it.

### An instruction at the top of a huge prompt gets ignored

Symptom: a formatting rule stated once at the start of a ninety-thousand-token context is followed for short inputs and dropped for long ones. The softmax has to divide attention among every earlier token, so as context grows each token's share shrinks and a single distant instruction competes with far more distractors. The fix is to restate critical rules near the end, right before the generation point, and to shorten context; the doc on positions and context length covers why the middle and the far past are especially weak.

## Questions to answer out loud

What is the difference between what attention does and what the feed-forward network does?

Pause and answer.

Attention moves information between positions: each token's query is matched against earlier tokens' keys, and the resulting softmax weights blend those tokens' values into its own residual stream. The feed-forward network works on each position alone, with no communication, expanding and contracting the vector through a non-linearity, and it behaves like a learned key-value memory where much factual knowledge sits.

Why does a language model need a causal mask, and what does it buy at serving time?

Pause and answer.

During training, the model predicts every next token in a passage in parallel, so each position must be blocked from seeing later positions or it would copy the answer; the mask sets future scores to minus infinity before the softmax. At serving time, it means the computation for any prefix is independent of what comes after, so keys and values for a prefix can be cached and reused across requests and across generated tokens.

Why are attention scores divided by the square root of the key size?

Pause and answer.

A dot product of two random vectors grows with their length, so without scaling, larger heads produce larger scores, and the softmax becomes nearly one-hot. A one-hot softmax has tiny gradients for all but one position, which makes training unstable and slow. Dividing by the square root of the key size keeps score variance roughly constant regardless of head size.

What is the residual stream, and why does it matter for interpretability?

Pause and answer.

It is the running vector for each position that every block reads from and adds to, rather than replaces. Because every head and every feed-forward network reads and writes linear projections of the same vector, information written in an early layer can be used directly by a much later one, which is how multi-layer circuits like induction heads form. Its fixed width forces many features to share dimensions, which is why tools like sparse autoencoders are needed to pull them apart.

Why does doubling a long prompt more than double the prefill time?

Pause and answer.

Each of n tokens computes a score against up to n earlier tokens, so attention work grows with n squared; doubling length makes each token compare against twice as many keys, and there are twice as many tokens, so the attention part roughly quadruples. The feed-forward part grows only linearly, so the effect is strongest once prompts are long enough that attention dominates.

## The practice problem

Goal: see an induction head with your own eyes and confirm the attention mechanism predicts behaviour.

Setup: on your laptop, load the small GPT two model from Hugging Face with the transformers library, with the option that returns attention weights turned on. Generate a sequence of fifty random token IDs from the vocabulary, then build an input that is that sequence repeated twice, one hundred tokens in all. Random tokens matter, because the model cannot have memorised them, so the only way to predict the second copy is to look back at the first.

Before running anything, write down three predictions in a text file. First, the average per-token cross-entropy loss on the first copy. Second, the average loss on the second copy. Third, the layer number where you expect to find a head that, on the second copy, puts most of its attention on the token that came right after the previous occurrence of the current token.

Then measure. Compute per-token loss from the model's logits and average it over each copy. For every head in every layer, for each position in the second copy, read the attention weight on the position exactly forty-nine tokens back, which is the token that followed the previous occurrence of the current one, and average that across the second copy.

Pass criteria. You pass only if all three hold. The measured loss on the second copy is less than half the loss on the first copy. You found at least one head whose average attention to that offset is above one half. Your written prediction of the ratio between the two losses is within a factor of two of the measured ratio. If any one of those fails, you fail, and the write-up must say which prediction was wrong and which mechanism you misjudged.

## The thirty-second version

A transformer is a stack of identical blocks, and each token carries a fixed-width vector, the residual stream, that every block reads from and adds to. In the attention half, each token's query is dot-producted with earlier tokens' keys, scaled, softmaxed into weights, and used to blend their values. A causal mask stops tokens from seeing the future, which is what makes parallel training and prefix caching possible. Multi-head attention runs many small attention patterns in parallel, and grouped-query attention shares keys and values across heads to shrink memory. The feed-forward half works on each token alone and acts like a learned memory, holding most of the parameters. Attention cost grows with the square of context length, and every token gets the same fixed depth, which is why long prompts are slow and why writing intermediate steps helps.

## Sources, for reading, not listening

- https://arxiv.org/abs/1706.03762
- https://huggingface.co/mrzidd/trtllm-llama-3-8B-fp16/raw/main/config.json
- https://sebastianraschka.com/llm-architecture-gallery/models/llama-3-8b.md
- https://transformer-circuits.pub/2021/framework/
- https://transformer-circuits.pub/2022/in-context-learning-and-induction-heads/
- https://arxiv.org/abs/2012.14913v2
- https://arxiv.org/abs/2002.05202
