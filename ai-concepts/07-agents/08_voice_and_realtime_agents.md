# Voice and realtime agents

## The short version

A voice agent listens, decides and speaks, fast enough to feel like a conversation.

There are two main designs. In one, three parts are chained: speech is turned into text, a language model writes a reply and that text is turned into speech. In the other, a single model takes audio in and gives audio out.

The hard problems are not mainly about intelligence. They are about time: how quickly the reply starts, how the system knows you have finished speaking and what happens when you interrupt.

## The problem it solves, and where you meet it

You connect your good text assistant to a telephone line. Transcribe the caller, send the text to the assistant, read the answer aloud.

Callers hate it. After they stop speaking there is a long silence, so they say "hello?" and now two replies are on the way. When they pause to remember an order number, it jumps in. When they say "no, stop," it keeps reading a paragraph with bullet points to the end.

The wrong instinct is to choose a faster language model and call it solved. That helps one stage. The silence was the sum of waiting to be sure you had finished, transcribing, thinking, and producing the audio, each waiting for the previous one to complete.

The fix is to overlap the stages and to treat turn taking as a feature. Transcribe while the caller speaks. Start speaking the first sentence while the rest is still being written. Judge the end of a turn from meaning as well as silence. Stop at once when interrupted. And write replies for the ear: short, one idea at a time.

You meet this in phone support, assistants in cars, language practice, and hands free tools for people at work.

The judgment this buys is to tell apart a system that is slow to think from one that is slow to notice you have finished. Both feel like the same silence.

## How it works

Follow one turn in the chained design.

Audio arrives in small frames. A voice activity detector decides which frames contain speech. A speech to text service produces a partial transcript that keeps being revised.

Something must then decide that the turn is over. The simple method waits for a fixed stretch of silence. Short, and you cut people off. Long, and every reply is late. Better systems add a small model that looks at the words and the sound. "My account number is" is clearly unfinished, however long the pause. LiveKit's agent framework recommends such a turn detector on top of voice activity detection, with a minimum and maximum waiting time.

Then the language model streams its reply. As soon as a whole phrase is available, text to speech starts producing audio, and playback begins.

The number to watch is the time from the end of your speech to the first sound of the reply. Measure it at each stage: end of turn decision, transcript ready, first token from the model, first audio from the synthesiser, and network to the listener. The largest slice is often not the one you assumed.

Interruption is the other half. When the caller starts talking during playback, the system must stop the audio, cancel the generation still in progress and record in the conversation only what was actually heard. If the history says the agent gave all five steps but the caller heard two, the rest of the call goes wrong.

False interruptions are real: a cough, a television, the agent's own voice coming back through a speaker. Echo cancellation, a minimum speech length and resuming when no words were recognised all help.

Tool calls cause silence too. Saying "let me check that for you" before a slow lookup is a design choice that changes how the wait feels.

### A walked example

A caller wants to know where an order is.

She says, "hi, I wanted to check on my order, the number is," and stops to find the email. A simple silence timer would fire now. The turn detector sees an unfinished sentence and waits. She reads six digits.

The detector judges the turn complete. The transcript is already nearly ready, because transcription ran while she spoke. The text goes to the model, which begins its reply, "let me look that up," and that short phrase goes straight to speech. Meanwhile the model requests the order tool. The caller hears a response almost at once, and the lookup happens behind it.

The result arrives. The model says the parcel left the warehouse yesterday and starts to add the delivery window and the return policy. She cuts in: "sorry, which day?" The agent stops the audio, cancels the rest and trims its record to the sentence she actually heard. It answers only the question: tomorrow, before evening.

Then it reads back the order number's last digits before changing anything about delivery, because a misheard digit would change someone else's parcel.

Each good moment there was engineering: patience from the turn detector, no dead air from streaming and a spoken filler, a clean stop from cancellation and safety from confirmation. The intelligence needed was modest.

### Measuring before tuning

Give every turn an identifier and record a timestamp at each boundary: speech ended, turn declared, transcript final, first model token, tool started and finished, first audio produced and first audio played on the device.

Subtract neighbouring timestamps and look at each gap across many calls, both the middle value and the slow tail. Fix the largest gap first, then measure again. Typical remedies are a shorter or smarter endpoint delay, a smaller model for the first response, a shorter prompt or cached prompt prefix, parallel tool calls and services placed closer together.

Alongside speed, count how often the agent cut someone off, how often users repeated themselves, how often an interruption was false and how often the task was completed. A change that shaves delay and doubles the cut offs is a loss.

### What changes in the prompt

Tell the model that its words will be heard. Ask for one or two sentences, then a pause for the caller. Tell it to spell identifiers digit by digit, to say dates as people say them and never to read out links or long codes. Give it a sentence to use when it did not catch something, and make that better than a bare "pardon": "I got the first three digits, could you give me the rest?"

## The picture to hold in your head

Picture an interpreter on a live broadcast.

A poor one waits for the speaker to finish a whole speech, writes it down, composes a translation, then reads it. A good one starts while the sentence is still going, holds back just enough to avoid being wrong and stops the moment the speaker cuts in.

Starting early is streaming. Judging whether the speaker is done is turn detection. Stopping is interruption handling.

What the picture gets right is that overlapping work is what makes it feel live, and that starting early risks being wrong. Where it breaks is that a person reads faces and tone and knows who is being addressed. A system in a noisy room may answer the radio.

## The types, from simple to deep

### Push to talk

The user holds a button while speaking.

No turn detection problem at all. Choose it for noisy places or where accuracy beats naturalness. It is less natural and needs a hand.

### Chained pipeline

Speech to text, then the model, then text to speech.

You can read the text in the middle, filter it, log it, apply policy checks before anything is spoken and swap any part. OpenAI's guide frames this control as its main advantage. The costs are more parts, more places for delay and the loss of tone: sarcasm and hesitation vanish when speech becomes text.

### Speech to speech

One model takes audio and produces audio.

It can respond quickly and naturally and can keep some sense of how something was said. The costs are less visibility into what happens inside, fewer points to check content before it is spoken, less choice of voices and models and usually a different price shape. Transcripts provided alongside may not match exactly what the model understood.

### Hybrids

A fast speech model handles the conversation and hands harder work to a slower, stronger text agent in the background, then speaks the result.

Choose it when you need both quick turns and careful reasoning. The cost is coordination: the fast model must not promise what the slow one has not confirmed.

### Transport

Between a browser or phone app and your service, WebRTC is designed for live audio: it copes with packet loss and jitter and supports echo cancellation. A WebSocket is fine between servers on a good network. Telephone calls arrive through a telephony provider, often in low quality audio that makes recognition of names and numbers harder.

### What you give up either way

It helps to be able to say the trade in one breath. The chain gives you readable text at two points, freedom to choose each part and familiar debugging, and it asks you to manage more hops and loses how things were said. The single model gives you a shorter path and a more natural voice, and it asks you to trust a box you can see into less.

If you cannot decide, build the evaluation first: twenty recorded calls with interruptions, numbers, accents and noise. Then let both designs take the same test.

## What to do with this, and when to ignore it

Start with the chained design if you need to inspect and control content, as in support for money or health. Try speech to speech when naturalness matters most, and compare both on recordings of real users.

Set a latency target for the first sound, and trace each stage. Use the slow tail, such as the ninety-fifth percentile, not only the average. In Kubernetes, keep the services in one region close to users, and avoid cold starts on the voice path.

Write for speech. Short sentences. No lists of eight items. Confirm important values by reading them back: "that is four two seven, correct?"

Handle errors aloud. If a tool fails, say so and offer a next step, and do not stay silent.

Test with accents, background noise, pauses, interruptions and people who change their mind mid sentence.

Tell people they are talking to an automated system, and take care with recording consent and stored audio.

The qualifier: if users are happy typing, or the answer is a table or a long document, voice is the wrong interface. Do not add it because you can.

## Scenarios where this pays off

### The long silence

The symptom is users repeating themselves. The mechanism is stages running one after another. The fix is streaming each stage into the next, and measuring to find the slowest.

### Cutting people off

The symptom is replies while someone is still thinking. The mechanism is a silence timer that is too short. The fix is a turn detector that considers meaning, or a longer delay when a number or address is expected.

### It talks over you

The symptom is speech continuing after the user objects. The mechanism is that playback and generation are not cancelled, or audio already queued on the client keeps playing. The fix is to cancel everywhere and flush the buffer.

### It interrupts itself

The symptom is the agent stopping at random on speakerphone. The mechanism is its own voice entering the microphone. The fix is echo cancellation and a minimum length for an interruption.

### Confused after a barge in

The symptom is the agent referring to something the user never heard. The mechanism is history containing the full planned reply. The fix is to truncate it to what was played.

## Questions to answer out loud

What makes up the delay before a voice agent replies?

Pause and answer.

Deciding the turn ended, finishing transcription, the model's first words, the first synthesised audio and network time.

Why is a fixed silence threshold not enough?

Pause and answer.

Pauses vary. A short threshold cuts people off and a long one delays every reply. Meaning helps tell a pause from an ending.

What must happen on interruption?

Pause and answer.

Stop playback, cancel generation and synthesis, and cut the stored reply to what was heard.

When would you choose a chained pipeline?

Pause and answer.

When you need to read, filter and log the text, or choose each component separately.

Why read values back?

Pause and answer.

Recognition errors on names and numbers are common, and confirmation catches them before an action.

## The practice problem

Under an hour. Build or run any small voice loop, even push to talk with three separate services.

Before running, write down your guess for the milliseconds spent in each stage.

Log timestamps at each stage for ten turns.

You pass if the guess came first, you have ten timed turns, you name the largest stage and make one change that reduces it, measured again. You fail if you only report how it felt.

## The thirty-second version

Voice agents either chain speech to text, a model and text to speech, or use one speech to speech model. The first gives control, the second naturalness. Quality depends on time to first sound, knowing when a turn ended and handling interruptions correctly. Stream every stage, measure each one, write replies for the ear and confirm important values.

## Sources, for reading, not listening

- OpenAI documentation, voice agents: https://developers.openai.com/api/docs/guides/voice-agents
- LiveKit documentation, turn detection and interruptions: https://docs.livekit.io/agents/logic/turns/

Connected docs in this section: 07-agents/01_what_an_agent_is.md, 04-inference/06_cost_latency_and_routing.md, 03-architectures/04_multimodal_models.md
