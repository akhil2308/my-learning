# LLM Fine-Tuning Process

From raw examples to a trained adapter: what happens to your data on the way into the model.

## In plain words

Fine-tuning means taking a model that already exists and training it a little more on your own examples, so it picks up a behavior you want. You show it many small conversations of the form "when the user says this, the assistant says that". Before the model can learn from them, the conversations have to be cleaned up, put in a fixed format, turned into numbers, and grouped into batches that fit on the GPU. And instead of retraining the whole model, which is expensive, you usually train a small add-on called an adapter.

## Why it matters: the problem

Say your team wants a small, cheap model that answers internal coding questions in a consistent style, so you can serve it yourself instead of paying per token for a big hosted model. You grab an open model, write a quick script that dumps your question-and-answer pairs into it as plain text, and start training.

Several things go wrong. If you picked a base model, it doesn't answer questions at all, it just continues the text. If you skipped the model's chat template, the model never learns where the user stops and the assistant starts, so at serving time it rambles on and writes the user's next turn too. Your first batch crashes with a GPU out-of-memory error, often shortened to OOM. And when you try to update every weight of a seven-billion-parameter model, you find you'd need several large GPUs.

Each of those is a step in the pipeline below. Fine-tuning is used to teach a consistent output format or tone, to specialize a model for a domain, or to distill a big model's behavior into a smaller one you can host.

## How it works

Let's follow one training example all the way through.

You start with a dataset of conversations and split off a held-out slice for checking progress. Then you put each example into the standard chat format, a JSON list of messages where each one says who is speaking. This one has a system message setting the role, a user question, and the assistant's answer.

```json
[
  {
    "role": "system",
    "content": "You are a helpful coding assistant."
  },
  {
    "role": "user",
    "content": "How do I print in Python?"
  },
  {
    "role": "assistant",
    "content": "You use the print() function."
  }
]
```

Each object has a `role`, which is system, user or assistant, and the `content` that role said.

Then the tokenizer takes over. First it applies the model's **chat template**, which wraps each message in the special marker tokens that this particular model was trained with. After that, it converts the whole string into a list of integers, the numeric tokens the model can do math on.

Now the example joins a batch with a few others, padded with dummy tokens so every row is the same length. The batch goes to the GPU, the model predicts each next token, the error is measured, and only the small adapter weights get updated. Repeat over the whole training set, check against the held-out set, and you have a fine-tuned model.

## The mental model

Think of training a new hire at a restaurant who already knows how to cook. The base model is a cook who has read every cookbook ever printed, but has never worked a service. Ask them "one pasta, please" and they might reply with the next line of a recipe. The instruct model is a cook who has already done general restaurant training and knows how to take an order. Fine-tuning is teaching them your restaurant's specific dishes.

Map the rest across. Your training conversations, in the standard chat format, are example tickets with the finished plates. The chat template is your ticket format, marking which part is the customer's order and which is the kitchen's response. The tokenizer turns each ticket into the kitchen system's codes. A batch is a tray of tickets handled together, and padding is filling the empty slots on the tray so every tray is the same shape. LoRA is giving the cook a small notebook of house adjustments instead of re-teaching them to cook from scratch.

Where the analogy breaks: a cook understands what a dish is. The model only ever sees numbers, and it learns your format purely from patterns in them. That is exactly why getting the template and the padding right matters so much more than it would for a person.

## The types, from simple to deep

### Base model versus instruct model

A **base model** is a very powerful autocomplete, trained on raw internet text. If you ask it "What is the capital of France?", it might reply "and what is the capital of Germany?", because it thinks it is completing a list of questions.

An **instruct model** is a base model that has already been fine-tuned to follow instructions. It understands how to chat and answer questions. For most fine-tuning projects you start from an instruct model, so you are only teaching the specific behavior you need, not how to hold a conversation.

### The tokenizer

The model understands numbers, not words. The tokenizer is the translator that converts your text into the model's specific format and then into numbers. Every model family has its own, so always use the one that ships with your model. See [tokenization](foundations/tokenization.md) for how the splitting works.

### Data preparation: download and split

Download your dataset, then split it. The training set, usually 80 to 90 percent, teaches the model. The testing or validation set, usually 10 to 20 percent, checks whether it is actually learning. Strictly, a validation set is checked during training and a test set is touched once at the end; small projects often use one slice for both.

*Pause here: your training loss keeps falling, but the loss on the held-out set starts going up. What's happening?*

The model is overfitting. It is memorizing the training examples instead of learning the pattern. That signal only exists because you held data back, which is the whole reason for the split.

### Applying the chat template

Before converting to numbers, the tokenizer applies the **chat template**. It adds the special marker tokens that a specific model needs to separate the user from the assistant. For example, `<|im_start|>` is from the ChatML format used by models like Qwen, while `<s>` and `[INST]` belong to Llama 2 and Mistral style templates. Llama 3 uses its own header tokens again. The point is that each family is different, so you let the tokenizer apply its own template rather than writing the markers by hand.

Once the template is applied, the text becomes **numeric tokens**, integers the model can process mathematically. Get the template wrong and the model trains on boundaries it will never see at serving time.

Imagine it's the night before a demo and your fine-tuned model writes a great answer, then keeps going and writes "User:" followed by a made-up next question. That is almost always a template problem: the end-of-turn marker never appeared correctly in training, so the model never learned to stop.

### Batching

You cannot feed the whole dataset to the GPU at once, or it runs out of memory. The solution is **batches**, small groups of examples processed together.

### Padding

A batch must be a perfect rectangle, a matrix where every sequence has **the same length**. Real data has different lengths. The solution is to add dummy tokens, called padding, to the shorter sequences until they match the longest one in the batch. An attention mask travels alongside the batch and tells the model which positions are real and which are padding, so the padding is ignored.

This sketch shows two rows of a batch. The first has three padding tokens added on the left so it lines up with the second, which is already full length.

```text
[PAD] [PAD] [PAD] [Hello] [World]  <-- Left Padding
[I] [am] [learning] [AI] [today]   <-- Full Length
```

You'll often hear that padding goes on the left, so the meaningful data sits at the end, which is better for the model when generating responses. That's right for generation, with one refinement.

*Pause here: why would it matter which side the padding is on, if the attention mask hides it anyway?*

It matters most when generating. A decoder model produces the next token right after the last position in the row. If the padding were on the right, the model would be asked to continue from a pad token. Left padding puts every row's real text flush against the end, so **left padding is the standard for batched generation and inference**. During training, with a correct attention mask, either side works, and many training setups use right padding. In training you also set the label for padding positions to be ignored, commonly the value -100 in Hugging Face code, so the loss isn't computed on them.

### LoRA: Low-Rank Adaptation

Full fine-tuning updates every weight in the model. That is extremely expensive and slow, because you must hold the weights, their gradients and the optimizer state for billions of parameters.

**LoRA freezes the main model weights and trains only tiny adapter layers.** More precisely, next to selected weight matrices, usually the attention projections, it adds two small matrices whose product forms a low-rank update. The rank, often something like 8 to 64, controls how small they are. Only those small matrices are trained. After training you can keep the adapter as a separate small file, or merge it back into the base weights so serving costs nothing extra.

The benefit is a drastic cut in memory, because gradients and optimizer state exist only for the adapter. That makes it possible to fine-tune large models on much more modest hardware. For the very largest models on a single consumer GPU, LoRA is usually combined with a quantized base model, a technique called QLoRA, which loads the frozen weights in 4-bit to save even more memory. See [LoRA and PEFT](training/lora_peft.md) for the deeper treatment.

## Related

- [LoRA and PEFT](training/lora_peft.md)
- [Training pipeline](training/training_pipeline.md)
- [Tokenization](foundations/tokenization.md)
