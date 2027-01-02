# Multimodal models

## The short version

A multimodal model is a model that takes in, and sometimes produces, more than one kind of data: text, images, audio, video, or a mix. When you paste a screenshot into a chat and ask what is wrong with the layout, or talk to a voice assistant that answers in a natural voice, a multimodal model is doing the work.

The surprising part is how little of the model is new. Most multimodal systems are an ordinary language model with a translator bolted onto the front. The translator turns a picture or a sound clip into a sequence of vectors that look, to the language model, like extra words. After that, the language model does what it always does: it reads a sequence and predicts what comes next.

Why anyone bothers: a huge share of real work is not text. Invoices arrive as scans, bugs arrive as screenshots, meetings arrive as audio, and agents that operate computers see the screen as pixels. Knowing how pictures and sound become tokens tells you what these models can actually see, why they miss small details, and why one image can cost as much as a page of prose.

## The problem it solves, and where you meet it

Picture this. Your platform team ships an agent that reads supplier invoices. Users upload a photo or a screenshot of the invoice, and the agent extracts the line items, quantities and totals into a structured record. On clean, large invoices it is excellent. On dense ones, the kind with forty line items in small print, it starts getting digits wrong. A quantity of eighteen becomes thirteen. A total is off by one character. Worse, the errors are confident, and the extracted record looks perfectly plausible.

The wrong instinct is to treat this as a reasoning problem. You try a bigger model, you add a chain of thought step that asks the model to check its arithmetic, you write a longer prompt explaining invoice conventions. Some of it helps slightly. None of it fixes the digits.

The real cause is upstream of the model's reasoning. Every provider resizes images before the model sees them, and every vision encoder cuts the image into small square patches, each of which becomes one vector. Take Anthropic's documented scheme as a concrete example. As of late 2026, Claude processes images in squares of twenty-eight by twenty-eight pixels, one token per square, and on its standard tier it shrinks any image so the long edge is at most one thousand five hundred and sixty-eight pixels and the total stays within about one thousand five hundred and sixty-eight tokens. A phone photo of an invoice at four thousand pixels on the long edge gets shrunk by more than half on each side. Print that was twelve pixels tall becomes five pixels tall. A whole digit now sits inside a fraction of one patch. The model is not misreading a clear digit. It is guessing from a smudge, and language models guess fluently.

The fix is to control what the model receives. Crop to the region that matters, or split a tall page into overlapping tiles and send each at a resolution where the print survives. For documents that have a text layer, such as most generated PDFs, extract the text directly and send the image only for layout. Use a model tier with a higher resolution cap when detail matters; Anthropic's newer models, as of late 2026, accept a long edge of up to about two thousand five hundred and seventy-six pixels, at up to roughly three times the token cost. Then measure: count the tokens each image actually costs, and build an eval of dense invoices with known answers.

Where you meet this: document extraction, screenshot understanding in support tools, chart and dashboard reading, computer-use and browser agents that act from screenshots, multimodal RAG over scanned pages, meeting transcription and voice agents, and video summarization. You also meet it on model cards and pricing pages, which talk about image tokens, tiles, frames per second and tokens per second of audio.

The judgment this buys: telling apart a model that cannot reason about what it sees from a model that never received the detail in the first place. From the output, the two look identical: a confident wrong answer. One is fixed with a better model or a better prompt. The other is fixed only by changing the pixels or samples you send.

## How it works

The language model side is covered in 01-foundations/05_transformers_and_attention.md, so here the focus is on how non-text data gets into, and out of, that machinery. Images come first, because audio and video reuse the same idea.

Step one, cut the image into patches. The image is resized to a size the encoder accepts, then cut into a grid of small squares, typically fourteen or sixteen pixels on a side. Each square is a patch. The pixel values in one patch, three colour channels for every pixel, are flattened into one long list of numbers and multiplied by a learned matrix, which turns the patch into one vector, the same way a token identifier is turned into an embedding. This design is called a vision transformer, or ViT. The consequence you observe: the patch is the smallest unit the model gets. Anything much smaller than a patch, such as a thin digit or a one-pixel line, survives only as a slight change in that patch's vector.

Step two, let the patches talk to each other. The patch vectors, tagged with their position in the grid, go through a stack of transformer layers, the vision encoder. Here attention runs between patches, so the patch showing the top half of a letter can combine with the patch showing the bottom half, and a patch of sky can learn that it sits above a patch of water. The output is still one vector per patch, but each vector now describes its square in the context of the whole image.

Step three, teach the encoder to speak in concepts. A vision encoder is useful to a language model only if its vectors carry meaning, not just colours and edges. The standard way to get that is contrastive training, popularized by OpenAI's CLIP in 2021. CLIP was trained on about four hundred million image and caption pairs collected from the internet. An image encoder and a text encoder each produce one vector per input, and training pulls matching image and caption vectors together while pushing mismatched pairs apart. After training, the image of a dog and the sentence a photo of a dog land near each other in the same space. Most multimodal language models start from an encoder pretrained this way, or from a descendant of it.

Step four, compress. A high-resolution image can produce thousands of patch vectors, and every one of them will occupy a place in the language model's context. So most systems shrink the count. Alibaba's Qwen two VL, described in a 2024 paper, uses fourteen-pixel patches and then merges each two by two block of neighbouring patch vectors into one with a small network. A two hundred and twenty-four pixel square image gives sixteen by sixteen, which is two hundred and fifty-six patches, and after merging about sixty-four tokens. Other designs use a small set of learned query vectors that attend over all the patches and summarize them into a fixed number of outputs.

Step five, project into the language model's space. The encoder's vectors have their own width and their own meaning. A small learned network, called the projector or connector, maps each one into a vector the same width as the language model's word embeddings. These are the image tokens. They are not words from the vocabulary; no word sits at those coordinates. They are simply vectors placed in the sequence where the image appeared, usually wrapped in special start-of-image and end-of-image markers.

Step six, tell the model where each token sits. Text needs one position number per token. An image needs two, row and column, and video needs three, with time. Qwen two VL split its rotary position encoding into three parts, time, height and width. Text tokens get the same number in all three parts, so they behave like ordinary text. Image tokens share a time number and get their row and column. Video frames advance the time number. Rotary position encoding has its own doc at 01-foundations/06_positions_and_context_length.md.

Step seven, let the language model read everything together. From here on the language model does not know or care which tokens came from pixels. Its attention layers compare every text token with every image token, so a question like what is the total in the bottom right can pull information from the patches in that corner. The consequence: image tokens cost what text tokens cost. They take context space, they take prefill compute, and they take KV cache memory, and they are billed as input tokens.

Step eight, train in stages. The common recipe keeps the pretrained vision encoder and the pretrained language model, and first trains only the projector on simple image and caption pairs, so the two sides learn to line up. Then it unfreezes more of the model and trains on instruction data: questions about images, charts, documents and screenshots, with good answers. LLaVA one point five, a well-known open research model from 2023, did the first stage on about five hundred and fifty-eight thousand image and caption pairs and the second on about six hundred and sixty-five thousand instruction examples, in about a day on a single server with eight A one hundred cards. It used a three hundred and thirty-six pixel encoder with fourteen-pixel patches, so every image became twenty-four by twenty-four, which is five hundred and seventy-six tokens, regardless of content.

Audio follows the same pattern with a different first step. A waveform is turned into a spectrogram, which is a picture of sound: time runs along one axis, pitch bands run along the other, and brightness is loudness. Usually the pitch bands are spaced the way human hearing spaces them, which is called a mel spectrogram. An audio encoder then cuts this picture into short time slices and processes them like patches. OpenAI's Whisper, released in 2022 and trained on about six hundred and eighty thousand hours of labelled audio, works on thirty-second chunks this way. The Qwen three Omni report from 2025 describes an audio encoder that downsamples to twelve point five tokens per second, so each audio token covers about eighty milliseconds. Google's Gemini documentation, as of late 2026, counts audio at a flat thirty-two tokens per second.

Video is images plus time. The model samples frames at a fixed rate, often one or two frames per second, encodes each frame like an image, and often merges neighbouring frames to save tokens. Qwen two VL sampled at two frames per second and merged each pair of consecutive frames. The consequence: a model that samples one frame per second simply does not see an event that lasts half a second.

Output is the mirror image. By default a multimodal model still only writes text. To produce an image or speech, the model either emits discrete codes that a separate decoder turns into pixels or sound, or it hands its internal state to a separate generator. Both routes appear in the types below.

## The picture to hold in your head

Think of a newsroom with one brilliant chief editor who only reads typed dispatches in the house shorthand.

The editor is the language model. Everything they know, they know through reading dispatches in order and deciding what to write next. They cannot look at a photograph. So when a photo arrives, it goes first to a photo desk.

The photo desk lays a grid over the photo, which is cutting into patches. Then a team of analysts, one per square, writes a dense note about their square, and the analysts confer with each other so the note for the corner square knows it is part of a signature, not a random squiggle. That conferring is the vision encoder's attention. The analysts were trained for years by matching photos to captions, which is contrastive pretraining, so their notes are about things, not about colours.

Because the editor's reading time is precious, a senior analyst merges each block of four neighbouring notes into one, which is compression. A translator then rewrites each merged note into the house shorthand, which is the projector. The shorthand notes are stapled into the stream of dispatches exactly where the photo was, with a marker for where each note sits on the grid, which is the position encoding. The editor reads them with everything else and never sees the photo itself.

Audio works the same way through a sound desk that first turns the tape into a printed spectrogram, and video through a desk that pulls one still per second and handles each still like a photo.

What the picture gets right: the editor is unchanged, the quality ceiling is set by what the photo desk writes down, detail smaller than a grid square is at the analysts' mercy, and every note the editor reads costs the same reading time as a dispatch. Where it breaks: the notes are not sentences in any language, they are vectors no human could read, and in the newer designs below, the editor is trained from the start to read photos directly, so the desk and the editor blur into one.

## The types, from simple to deep

### Cascades: a stenographer and a narrator around a text model

What it is. The oldest and still very common design is not a multimodal model at all. It is a pipeline of single-purpose models around a text model. Optical character recognition, or OCR, turns a document image into text. Speech recognition turns audio into a transcript. The text model reasons over the text. A text-to-speech model reads the answer aloud.

The mechanism. Each stage converts its input to text, so the language model sees only words. OpenAI described its pre-2024 voice mode exactly this way: one model transcribed, the text model answered, and a third model spoke. Its average latency was about two point eight seconds with GPT three point five and about five point four seconds with GPT four, and the text model could not observe tone, several speakers or background noise, and could not laugh or sing.

In the picture, the newsroom has no photo desk. A stenographer types up what the tape says and a narrator reads out the editor's reply. Whatever the stenographer does not type, the editor never learns.

When you would pick it: more often than fashion suggests. Cascades are debuggable, because every stage has an inspectable text output. Each stage can be swapped, priced and evaluated separately, and OCR on clean documents is cheap and very accurate. The cost is information loss at every handoff, latency that adds up stage by stage, and errors that compound, because a misheard word becomes a confident wrong fact downstream.

### Contrastive dual encoders: meaning coordinates for pictures

What it is. CLIP, and successors such as Google's SigLIP, which replaced CLIP's training loss with a simpler per-pair version, are two encoders trained side by side, one for images and one for text, so that both land in one shared vector space. They do not generate anything. They produce one vector per image and one per piece of text.

The mechanism. Given a batch of matching pairs, training scores every image against every caption and rewards high similarity for the true pairs and low similarity for the rest. The result is an embedding model for two modalities at once, so the usual vector tools apply: cosine similarity, nearest neighbour search, clustering. Embeddings have their own doc at 01-foundations/04_embeddings_and_vector_space.md.

In the picture, these are the photo desk's analysts on their own, without the editor. They can tell you which caption best matches a photo, but they cannot write an article.

When you would pick it: image search, deduplication, zero-shot classification by comparing an image with the sentences a photo of an invoice and a photo of a receipt, and the retrieval step of multimodal RAG. The cost is that one vector per image throws away layout and fine detail, so these encoders are poor at reading text inside images or counting objects.

### Adapter models: a vision encoder wired into a language model

What it is. This is the design the how-it-works section walked through, and it is what most open multimodal models use. LLaVA is the textbook example: a pretrained CLIP encoder, a small projector, and a pretrained language model, with the image tokens placed directly in the input sequence. This is often called late fusion, because the modalities are encoded separately and only meet inside the language model.

The mechanism. The projector is the only brand-new part. LLaVA's first version used a single linear layer, and LLaVA one point five switched to a two-layer network and reported better results. Because both big components are pretrained, the whole thing is cheap to build, as the one-day training run above shows.

In the picture, this is the full newsroom: photo desk, senior analyst, translator, editor.

When you would pick it: it is the default for self-hosted vision. You get a strong language model with usable vision for modest cost, and you can fine-tune the projector or use LoRA on the language model for your own documents, which 02-training/04_fine_tuning_and_lora.md covers. The cost is that a fixed-resolution encoder is a bottleneck. Every image becomes the same number of tokens at the same resolution, so a dense invoice and a photo of a cat get identical treatment, and the invoice loses.

### Cross-attention fusion: the editor glances at the photo file

What it is. Instead of placing image tokens in the sequence, some designs keep the image features to one side and add extra cross-attention layers inside the language model that look at them. DeepMind's Flamingo, from 2022, did this, with a resampler that condensed each image into sixty-four vectors and new gated cross-attention layers between the frozen language model's layers. Meta's Llama three point two vision models in 2024 also used cross-attention adapter layers.

The mechanism. In ordinary self-attention, queries, keys and values all come from the same sequence. In cross-attention, the queries come from the text tokens and the keys and values come from the image features. The gate starts at zero, so at the start of training the language model behaves exactly like the original text model, and the gate opens as training teaches it to use the image.

In the picture, the analysts' notes are not stapled into the dispatch stream. They sit in a folder on the editor's desk, and on certain floors of the building the editor is allowed to glance into the folder.

When you would pick it: when you must keep a text model's behaviour intact, because the original weights are frozen and the gate makes image use additive, and when you want images to cost little context. The cost is that it is more invasive to build, it does not plug into serving engines as cleanly as tokens in the sequence, and the field has largely moved to the simpler in-sequence approach.

### Dynamic resolution and tiling: spend tokens where the detail is

What it is. The fix for the fixed-resolution bottleneck is to let the image's real size decide the token count. There are two broad routes. Tiling cuts a large image into fixed-size tiles, encodes each tile, and usually adds a small thumbnail of the whole image for global context. Native dynamic resolution feeds the encoder patches from the image at close to its real size, so the grid simply gets bigger.

The mechanism. Gemini's documentation, as of late 2026, describes tiling: an image with both sides at or under three hundred and eighty-four pixels costs two hundred and fifty-eight tokens, and larger images are cut into tiles of seven hundred and sixty-eight pixels, each costing two hundred and fifty-eight tokens. Qwen two VL went the native route, removing the encoder's fixed position table in favour of two-dimensional rotary positions so any grid size works, then merging two by two. Anthropic's scheme is the simplest to reason about: tokens are the width divided by twenty-eight, rounded up, times the height divided by twenty-eight, rounded up, so a one thousand by one thousand pixel image costs thirty-six times thirty-six, which is one thousand two hundred and ninety-six tokens.

In the picture, the photo desk now lays a grid whose squares are a fixed physical size, so a poster-sized photo gets many more analysts than a postage stamp. The editor's reading load grows with the photo.

When you would pick it: whenever the content is dense, such as documents, screenshots, charts and maps. The cost is straightforward. Tokens scale with area, so doubling both sides roughly quadruples the cost and the prefill time, and the provider's cap still silently downsizes anything bigger. This is why the invoice fix was cropping and tiling on your side: you decide which regions deserve the detail.

### Video and audio understanding: keeping time straight

What it is. Models that understand video or audio add time as a first-class position and make hard choices about sampling.

The mechanism. Frames are sampled at a fixed rate and neighbouring frames may be merged; audio is turned into a spectrogram and downsampled to a fixed token rate. The subtle part is keeping the two aligned when both are present. The Qwen three Omni report describes a time-aligned rotary position scheme in which audio gets a new time number every eighty milliseconds and video frames get timestamps on the same eighty-millisecond clock, so a spoken word and the frame where the speaker's lips move share a time position.

The numbers add up fast. At Gemini's documented default of about two hundred and sixty-three tokens per second of video, one minute is roughly sixteen thousand tokens, and one hour is close to a million.

In the picture, the video desk hands the editor one still per second and a transcript strip, both stamped with the same clock.

When you would pick it: meeting and call analysis, surveillance-style event search, tutorial summarization. The cost is tokens, and blindness between samples. Fast events, such as a quick error dialog that flashes for a quarter of a second in a screen recording, fall between frames.

### Native early fusion: one model trained on everything from the start

What it is. Instead of bolting a pretrained encoder onto a pretrained text model, an early-fusion model is trained from scratch on interleaved text and non-text data, so the same transformer learns all modalities together. Meta's Chameleon, published in 2024, is the clearest open example. Google described its Gemini models, starting in December 2023, as natively multimodal, and OpenAI said in May 2024 that GPT four o processes all its text, vision and audio inputs and outputs with the same neural network.

The mechanism. Chameleon turned images into discrete tokens with a learned image tokenizer: a network that maps each region of an image to the nearest entry in a fixed codebook, the way a text tokenizer maps a chunk of characters to a vocabulary entry. Each five hundred and twelve pixel image became one thousand and twenty-four tokens drawn from a codebook of eight thousand one hundred and ninety-two entries. Those tokens share the vocabulary with text, so the model can read and write images with the same next-token prediction. The Chameleon authors reported that training became unstable above about eight billion parameters and a trillion tokens, which they traced to the different modalities competing inside the softmax function. Normalizing queries and keys inside attention, called QK-norm, was part of their fix, and they noted their image tokenizer reconstructed text-heavy images poorly.

In the picture, the editor was trained from the first day of their career to read photos in the original. There is no photo desk. The shorthand simply includes words for image regions.

When you would pick it: you do not pick it as an engineer; you pick a provider whose flagship was trained this way. The benefit is that cross-modal reasoning is learned deeply rather than patched on. The cost is enormous training expense, stability problems, and, for discrete image tokens, a lossy codebook that caps fine detail. Many native models are believed to still use continuous encoders for input and reserve discrete codes for output, but providers rarely publish this, so treat any claim about a closed model's internals as unconfirmed.

### Any-to-any and speech-to-speech: generating in every modality

What it is. The newest designs take in any mix of modalities and also produce speech or images directly, in real time.

The mechanism, in two examples. Kyutai's Moshi, from 2024, is a speech-to-speech model built on a seven billion parameter text model. Its audio codec, Mimi, compresses twenty-four kilohertz speech into twelve point five frames per second, each frame made of eight codebook entries, the first of which is trained to carry linguistic content. Moshi models its own voice and the user's voice as two parallel token streams, along with a stream of text tokens aligned to its own speech, which its authors call an inner monologue. Because there are no explicit turns, it can listen while speaking and handle interruptions. Its paper reports about one hundred and sixty milliseconds of theoretical latency and about two hundred in practice.

Qwen three Omni, from 2025, splits the job into a Thinker and a Talker, both mixture of experts models. The Thinker reads text, images, audio and video and writes text. The Talker, a much smaller model, conditions on the Thinker's multimodal features and predicts audio codec tokens, and a light convolutional network turns those codes into a waveform as they stream. The report gives a theoretical first-packet latency of about two hundred and thirty-four milliseconds for audio in a cold start, rising sharply with concurrent streams, and claims no loss on text and vision benchmarks compared with same-sized single-modality models. Mixture of experts has its own doc at 03-architectures/01_mixture_of_experts.md.

For images, generation usually goes either through discrete image tokens, as in Chameleon, or through a diffusion decoder that the language model steers. Diffusion has its own doc at 03-architectures/04_diffusion_models.md, and voice agent design, with turn taking and latency budgets, is in 07-agents/08_voice_and_realtime_agents.md.

In the picture, the newsroom now has a voice actor and an illustrator on staff who take the editor's notes directly, rather than waiting for a finished typed article. The voice actor starts speaking while the editor is still writing.

When you would pick it: live voice agents where latency under about half a second and natural prosody matter, and products that need to hear tone or respond to interruptions. The cost is that these systems are harder to evaluate and to control. You lose the inspectable transcript at each hop that made cascades easy to debug, tool calling from a speech model is less mature than from a text model, and the latency you measure under load can be several times the cold-start figure in a paper.

## What to do with this, and when to ignore it

The defaults. For documents with a text layer, extract the text and do not send an image at all. For scans, screenshots and charts, send images, but always compute their token cost from the provider's formula and always control resolution yourself: crop to the relevant region, tile tall pages with some overlap, and never rely on the provider's silent downscale. For production extraction, prefer a hybrid: OCR for the characters, where it is cheap and precise, and a vision model for layout, structure and judgment about what each number means.

For voice, start with a cascade unless latency or prosody is the product. A cascade gives you transcripts to log and evaluate, which matters for an observability-minded platform, and it lets you use your best text model for tool calling. Move to a speech-to-speech model when you have measured that turn latency or lost tone is what users complain about.

For video, decide the sampling rate from the shortest event you must catch, not from a default, and compute the token bill before you build.

The trade-off to hold is always resolution and sampling rate against tokens. More pixels, more frames and more audio all buy detail, and all of it is paid as prefill compute, context space and money.

When to ignore this. If your inputs are plain text, none of it matters. If you only use images for coarse tasks, such as is this a receipt or a selfie, the smallest resolution works and none of the detail tuning pays back. And do not chase the architecture of closed models: you cannot see how a provider's flagship fuses modalities, so evaluate behaviour on your data instead of reasoning from guesses about internals.

## Scenarios where this pays off

Scenario one. Your browser agent clicks the wrong button about one time in ten on a busy admin dashboard, always near small icons. Underneath, a full-screen screenshot is downsized to the provider's cap, so each icon shrinks to a patch or two and neighbouring icons blur together, and the model's coordinate guesses are based on that shrunken image. The fix is to send screenshots at a size the provider does not resize, crop to the active panel, or use the page's accessibility tree instead of pixels where you can, which 07-agents/07_computer_use_and_browser_agents.md covers.

Scenario two. A multimodal RAG pipeline over scanned contracts retrieves the right page but answers a clause question wrongly. Underneath, the retrieval embedding was one vector per page from a contrastive encoder, which is fine for finding the page, and then the whole page was sent at low resolution for answering, so the small print was lost. The fix is to keep the page-level retrieval, then crop or tile the retrieved page at high resolution for the answering step. Late-interaction retrieval over page images, which keeps one vector per patch, is covered in 06-building/05_advanced_rag_agentic_and_graph.md.

Scenario three. Your voice support agent feels sluggish, and users talk over it. Underneath, a cascade adds the speech recognizer's wait for end of speech, the text model's time to first token, and the speech synthesizer's time to first audio, one after another, and the text model never hears that the user interrupted. The fix is to stream every stage and start synthesis on the first sentence, and if that is still too slow, move the conversational front end to a speech-to-speech model while keeping a text model behind it for tool calls.

Scenario four. A pilot that summarizes recorded customer calls with video costs ten times the estimate. Underneath, video is billed per second at hundreds of tokens, while the calls are mostly talking heads where the visual track adds nothing. The fix is to send audio only at tens of tokens per second, and extract a handful of frames only where the transcript mentions a screen share.

Scenario five. A chart-reading feature reports that a line trends upward when the chart shows a dip in the last month. Underneath, the last month is a few pixels wide at the image's downsized resolution, and the language model's prior that business charts go up filled the gap. The fix is to pass the chart's underlying data when you have it, and otherwise to crop the region of interest and ask for specific values with coordinates, then check those against the rendered image in your eval.

## Questions to answer out loud

An image of one thousand by one thousand pixels costs about one thousand three hundred tokens on one provider. Where does that number come from, and what happens if you double both sides?

Pause and answer.

The provider cuts the image into twenty-eight pixel squares and makes one token per square, so it is thirty-six squares across times thirty-six down. Doubling both sides quadruples the number of squares, so roughly four times the tokens, until the provider's size cap kicks in and silently shrinks the image back down, at which point detail is lost instead of tokens gained.

What does the projector in an adapter model actually do, and why is it the only part trained from scratch?

Pause and answer.

It maps each vision encoder output vector into a vector of the language model's embedding width, so image features can sit in the sequence like word embeddings. It is trained from scratch because both the encoder and the language model are already pretrained; only the mapping between their two spaces is new, which is why the first training stage can be short.

Why can a contrastive encoder like CLIP find the right scanned page but fail to read a figure on it?

Pause and answer.

Because it compresses the whole image into one vector trained to match a caption, which keeps the overall topic and discards layout and small text. Reading a figure needs per-patch detail at sufficient resolution, which only a model that keeps many patch tokens and attends over them can use.

Why is a cascade voice pipeline slower than a speech-to-speech model, even if each component is fast?

Pause and answer.

Because the stages run one after another: the recognizer waits for the end of speech, the text model needs its time to first token, and the synthesizer needs its own start-up before audio plays, so the delays add. A speech-to-speech model predicts audio codec tokens directly, in streams that overlap listening and speaking, so there are no handoffs to wait on.

What did early fusion in Chameleon change compared with an adapter model, and what did it cost?

Pause and answer.

Images became discrete tokens from a learned codebook, sharing a vocabulary and one transformer with text, trained together from scratch, so the model can both read and write images with next-token prediction. It cost training stability, needing fixes such as normalizing queries and keys in attention, it needed full-scale pretraining, and its codebook reconstructed text-heavy images poorly.

## The practice problem

Goal: verify that you can predict how many tokens an image becomes before sending it, and see how resolution policy changes the count.

Use the Hugging Face Transformers library on your laptop. You only need the image processor for a Qwen two VL or Qwen two point five VL model, not the model weights, and it runs on CPU in seconds. First read the processor's configuration and write down three values: the patch size, the merge size, and the minimum and maximum pixel limits. Then, before running anything, write down your predicted number of image tokens for three images: a five hundred by five hundred pixel image, a one thousand nine hundred and twenty by one thousand and eighty pixel screenshot, and a four thousand by three thousand pixel photo. Your rule is to round each side to a multiple of the patch size times the merge size, scale down if the area exceeds the maximum pixels, then divide each side by the patch size, multiply, and divide by the merge size squared.

Then run the processor on three blank images of those sizes and read the image grid it returns, which gives the number of patches in time, height and width. Convert that to tokens by dividing by the merge size squared.

Pass: all three predictions are within five percent of the measured token count, and you can say for each image whether it was resized, and by what factor on each side. Fail: any prediction is off by more than five percent, you wrote a prediction after running the processor, or you cannot explain a mismatch with a specific mechanism such as rounding to the multiple, the maximum pixel cap, or the minimum pixel floor.

## The thirty-second version

A vision encoder cuts an image into small square patches, turns each into a vector, and lets the patches attend to each other, so each vector describes its square in context. A small projector maps those vectors into the language model's embedding space, where they sit in the sequence like extra words and cost context, prefill compute and money like words. Detail smaller than a patch, and detail lost when the provider downsizes the image to its cap, never reaches the model, which then guesses fluently. Audio becomes a spectrogram sliced into time steps, and video becomes sampled frames on a shared clock, so both are billed per second and anything between samples is invisible. Early-fusion models train one transformer on all modalities from scratch, sometimes with discrete image tokens, trading training cost and stability for deeper cross-modal reasoning. Speech-to-speech models predict audio codec tokens directly, in parallel streams, which removes the handoff latency of a transcribe, think and speak cascade.

## Sources, for reading, not listening

- https://platform.claude.com/docs/en/build-with-claude/vision
- https://ai.google.dev/gemini-api/docs/generate-content/tokens.md.txt
- https://arxiv.org/abs/2103.00020
- https://arxiv.org/html/2310.03744v2
- https://arxiv.org/html/2409.12191v1
- https://arxiv.org/html/2405.09818v1
- https://openai.com/index/whisper/
- https://openai.com/index/hello-gpt-4o/
- https://arxiv.org/html/2410.00037v1
- https://huggingface.co/kyutai/mimi
- https://arxiv.org/html/2509.17765v1
