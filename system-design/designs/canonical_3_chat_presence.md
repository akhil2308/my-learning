# Design Three: Chat and Presence

## In one breath

Chat is a problem about state. Each user holds an open connection to one particular server, messages must arrive in order and not get lost, and offline users must catch up later. Presence, the green dot, is a separate and much looser system.

## The problem it solves

Anita sends "are you coming?" and Bala should see it within a second. Then Bala's train enters a tunnel. The server that held his connection restarts. He opens his laptop as well. Through all of this, no message may vanish and none may appear twice or out of order.

At the same time, every friend's screen wants to know who is online.

You meet these ideas in chat, live dashboards, collaborative editing, agent interfaces that stream progress and any product with live updates.

## Building the picture

Start with one server. Both phones keep a connection open to it, using WebSockets, which let either side send at any time. Anita sends a message, the server saves it and writes it to Bala's connection.

Saving comes first. Only after it is safely stored do you tell Anita "sent." If you confirm first and crash, she believes a lost message was delivered.

Her phone has a weak signal and may send the same message again. So the phone creates an identifier for each message before sending, and the server ignores repeats.

Now add many servers. Anita is connected to the first and Bala to the second. The first server has to find Bala. Keep a directory: this user is on that server, refreshed every so often so stale entries disappear. Look him up and forward the message.

Order matters next. Two people type at once. Give every message in a conversation a sequence number, assigned in one place for that conversation. Everyone displays by that number.

Now Bala is offline. The message is already stored. Send a push notification. When he returns, perhaps to a different server, his phone says, "in this conversation I have everything up to forty one." The server sends what follows. That one move also covers server crashes, tunnels and new devices.

Finally presence. Each phone says "still here" every twenty seconds or so. The server keeps a key that expires after thirty. If the key exists, the user is online. A crashed phone goes offline by itself, with no goodbye needed.

Follow one message all the way. Anita types and presses send. Her phone makes an identifier and sends it over her open connection. Her connection server passes it to the chat service, which assigns the next number in this conversation, forty two, and saves it. Anita now sees one tick. The service looks Bala up in the directory, finds his server and hands the message over. That server writes it to his socket. His phone replies that it has it, and Anita sees two ticks. He opens the chat, and the ticks turn blue.

Now suppose Bala was offline. Everything up to saving is the same. The lookup finds nothing, so a push notification goes out. When he reconnects, his phone says it has up to forty one, and receives forty two.

## The mental model

Think of a post office with counters.

Each resident waits at one counter, and a board shows who is at which. Every letter is first entered in a ledger with a running number for that correspondence, and only then handed over. If someone was away, they say the last number they received, and the clerk hands over the rest.

The counters hold nothing. Close one and residents move to another, and the ledger still has everything.

The picture breaks with presence. A board of who is in the building is always a little out of date, and that is fine.

The takeaway line is this. The store owns the messages, and the connection servers own nothing.

## The types, going deeper

### Connections at scale

A connection server mostly holds idle connections, so memory is the limit long before the processor. A tuned machine can hold hundreds of thousands. State your figure as an assumption and say you would measure it. A load balancer spreads new connections, ideally to the server with the fewest.

**When to pick WebSockets.** Both sides send often, as in chat.

**What it costs.** Heartbeats, reconnection and careful deployments.

**How it fails.** A server dies and hundreds of thousands of phones reconnect at once. Make clients wait a random time, and limit the rate of new connections.

### Routing between servers

A directory maps each user to a server. With several devices it maps to a set of connections. The alternative is publish and subscribe by conversation, where each server listens for the conversations its users belong to.

**When to pick which.** The directory suits mostly one to one chat. Subscriptions suit large rooms.

**What it costs.** The directory needs refreshing. Subscriptions change constantly as people connect.

**How it fails.** A stale entry points to a dead server. Treat a failed delivery as offline; the store still has the message.

### Order and delivery

A single owner per conversation assigns the sequence, for example one Kafka partition chosen by conversation identifier, or an atomic counter for that conversation.

Do not promise one order across all conversations. Nobody can observe it, and providing it would force every message through one point. Say that you are rejecting it on purpose.

The delivery promise is this: stored before confirmed, sent at least once, duplicates removed by identifier, and gaps in the sequence trigger a fetch.

```python
saved = await store.append(convo_id, client_msg_id, body)
await socket.send_json({"ack": client_msg_id, "seq": saved.seq})
await router.deliver(convo_id, saved)
```

The append gives back the existing record if this identifier was already saved. Only then is the sender told, and then others are sent the message.

**How it fails.** The sequence owner moves to another server and hands out a number twice. Make the store reject a repeated number within a conversation.

### Message storage

Messages are mostly appended and read as "the latest in this conversation." Group them by conversation and sort by sequence. Very busy conversations grow without limit, so split each by time window as well.

**When to pick a wide column store such as Cassandra.** Very high write volume and huge history.

**What it costs.** You design tables around the queries you know.

**How it fails.** One enormous partition slows every read of that room. Start with Postgres if the scale allows.

### Delivery marks and groups

Sent comes from the server after saving. Delivered comes from the recipient's device. Read comes from the app when the conversation is opened. Each is a small message on the same path, and they can be batched.

Pause here. A group has fifty thousand members. Do you push each message to each one? No. Write it once to the group's log, keep a read position per member, and send online members a small "something new" signal so they fetch it. Show read counts, not a tick for every person.

**How it fails.** Per member receipts in a large group create far more traffic than the messages.

### Presence

Naive presence tells every contact about every change. A commuter's signal drops twenty times an hour. With five hundred contacts, that one person causes ten thousand updates.

Work the total. Five million online users, three hundred contacts and four changes an hour is six billion updates an hour, over one and a half million a second.

Three controls bring it down. Wait a few seconds before announcing a change, so flickers cancel out. Send changes in batches every ten seconds. And send them only to people currently looking, fetching the rest when a screen opens.

**What it costs.** The green dot can be wrong for several seconds.

**How it fails.** A server restart marks everyone offline and back again, causing a wave. The waiting period absorbs it.

### Several devices and what is out of scope

Each device keeps its own received position, and reading on one marks it read on all. Say this early. End to end encryption means the server relays what it cannot read, which makes search and history much harder. Name it as out of scope unless asked.

### How to say it in the room

Split the problem into three at the start: holding connections, ordering and delivering messages, and reaching offline users. Then say presence is a fourth, looser system. That outline alone shows you know where the difficulty is.

Estimate connections and messages separately. Ten million users online at a few hundred thousand per server needs tens of servers. A billion messages a day is around twelve thousand a second on average, with higher peaks. Connections size the gateway fleet, and messages size the store.

State the guarantee before the boxes: "Saved before confirmed, at least once delivery, duplicates removed by identifier, order within a conversation only."

### Where people get confused

A WebSocket does not guarantee delivery. The connection can look open while the phone is gone. Only an acknowledgement from the other side tells you it arrived.

Device clocks cannot order messages, since they can be minutes apart. Show the device time if you like, and order by the server's number.

And push notifications are not a delivery channel you can rely on. The phone may delay or drop them. Treat them as a nudge to open the app and fetch.

### Offline history and unread counts

A user who has been away for a week should not receive everything at once. Send the latest page of each conversation and fetch older messages as they scroll. To show unread counts, keep the last read number for each user and conversation, and subtract it from the latest number. Then no separate counter has to be updated for every message.

Attachments do not travel through the chat path. The phone uploads the photo to object storage and sends a message holding only its reference. That keeps connection servers light.

Also decide how long messages are kept, and what deletion means. "Delete for everyone" is a new event that devices apply to what they already hold, and an offline device applies it when it next syncs.

### Abuse and limits

Cap how fast one account can send, and how large a message or group can be, so one script cannot flood a room. Check membership on the server for every send and every history request. A conversation identifier from the client proves nothing about who may read it.

## In the real world

Discord's engineering blog describes storing messages in Cassandra, partitioned by channel and a time window of about ten days, and ordered by message identifiers that are sortable by time. They added the window because partitioning by channel alone let partitions grow without bound.

## Questions to sit with

One. Why save before confirming "sent"?

Answer: A confirmation is a promise that the message will not be lost. Confirm first and a crash loses it silently. The client identifier then makes a retry harmless.

Two. The directory says Bala is on a server that has just crashed.

Answer: Delivery fails, so treat him as offline and send a push. He reconnects elsewhere and asks for everything after his last number.

Three. Anita sees a reply above its question.

Answer: Ordering used device clocks or arrival time. Order by the conversation's sequence number.

Four. A deployment restarts all connection servers together.

Answer: A reconnection flood. Roll a few at a time, ask clients to move gradually and add random delay.

Five. A user's message shows "sending" for a minute, then appears twice.

Answer: Each retry had a new identifier. Create it once on the device and reuse it.

Six. The interviewer wants one global order across chats.

Answer: Ask what user behaviour needs it. It would funnel all writes through one sequencer for something nobody can see.

Seven. How would you show "typing"?

Answer: Send it live to people viewing the conversation, never store it, and let it expire after a few seconds.

## Practice

**Task one, thirty five minutes, record yourself.** Design chat, then face: a server crash during a send, a second device, a group growing from fifty to fifty thousand and messages out of order. **Pass:** your design already answers them. **Fail:** you invent new parts for each.

**Task two, fifteen minutes.** Design presence from nothing. **Pass:** expiry keys, the flicker arithmetic and all three controls. **Fail:** every change is broadcast.

**Task three, forty minutes.** Build two FastAPI instances with Redis between them, and reconnect with a last sequence number. **Pass:** you stop one instance and nothing is lost or repeated. **Fail:** messages disappear.

## Related docs

- [Async request patterns](../requests/async_request_patterns.md)
- [Load balancer](../load%20balancer.md)
- [Idempotency and retries](../data/idempotency_retries.md)
- [Design two: feed and notifications](canonical_2_feed_notifications.md)
- [System design challenge simulator](../System%20Design%20Challenge%20Simulator.md)

## Sources

- [How Discord stores billions of messages](https://discord.com/blog/how-discord-stores-billions-of-messages)
