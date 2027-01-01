# Canonical Design 3: Chat + Presence

**Level 13 · The Arena · Session 25 · [INTERVIEW-CRITICAL]**

*The design is a state problem wearing a websocket costume.*

## In plain words

A chat system lets people send messages that show up on the other person's screen within a moment, in the right order, without getting lost or doubled. Presence is the little "online" dot next to someone's name. To make chat feel instant, every user's app keeps a connection open to one of your servers, so the server can push messages down to them without waiting to be asked. That one fact, a long-lived connection pinned to a particular machine, is what makes this design interesting. Most of the work is deciding where the truth lives, so that machines can die without anyone losing a message.

## Why it matters: the problem

Imagine you're building a support chat inside your product: customers talk to agents, some of them human and some LangGraph agents, through a FastAPI websocket endpoint running on Kubernetes. On day one it's a single pod and everything works. Then you scale to ten pods behind a load balancer. Anita is connected to pod 1. Bala is connected to pod 7. Anita sends a message. Pod 1 has the message but no socket for Bala. How does it find him?

Now Kubernetes rolls a deployment and kills pod 7. Bala's phone drops off for six seconds and reconnects to pod 3. Did he miss the two messages Anita sent during that gap? Did his app's automatic retry just post the same message twice? Does Anita see her replies before her questions? And when 200,000 phones lose a pod at once and all reconnect within the same second, does your load balancer survive?

Then presence. A commuter on a train goes in and out of tunnels and flips between online and offline twenty times an hour. If every flip is broadcast to all 500 of their contacts, that one person generates 10,000 presence updates an hour. Multiply that by your user base and presence, the "cheap" feature, becomes your biggest load.

This is the shape of WhatsApp, Slack, in-app support chat, multiplayer game lobbies, and live collaboration tools. In the interview, chat breaks into three honest sub-problems. **One: stateful connections at scale**, because websockets pin users to boxes, which raises routing and failover questions. **Two: message ordering and delivery guarantees**, solved with a per-conversation sequence, at-least-once delivery, and client-side dedup. **Three: fan-out to offline devices**, which you hand off to the notification pipeline from [session 24](canonical_2_feed_notifications.md).

## How it works

Let's follow one message, from Anita to Bala, through every layer.

**Connections.** Anita's app holds a websocket to gateway 1. The load balancer picked that gateway, using layer-4 balancing or least-connections; see [load balancer.md](../load%20balancer.md). The connection itself *is* state now, which is the exception clause in [stateless_design.md](../compute/stateless_design.md). When the socket opened, gateway 1 wrote `route:anita → g1` into a **connection registry** in Redis, with a short expiry that it keeps refreshing.

**Send.** Anita types a message. Her app attaches a **client_msg_id**, a UUID minted on her device. That ID is the idempotency key: if her flaky mobile connection times out and the app resends, the server will recognise it's the same message. It's [the usual contract](../data/idempotency_retries.md). The message goes up her socket to gateway 1 and on to the chat service.

**Order and persist.** The conversation's messages need one authoritative order, so the chat service assigns the next sequence number for this conversation, say 42, and persists the message to the message store. Only *then* does it ack Anita, and her app shows one tick, "sent". **Durability before ack.**

**Route.** The chat service asks the registry "where is Bala?" The answer is gateway 2. It pushes the message over gateway 2's channel, which is either a per-gateway queue or a Redis pub/sub channel. Gateway 2 writes it to Bala's socket. Bala's device acknowledges receipt, and that acknowledgement flows back as a small status message, which turns Anita's tick into two ticks, "delivered".

**Offline and reconnect.** Suppose instead Bala's socket was gone: the registry had no entry, or the entry had expired. The chat service hands the message to the notification pipeline, which sends a push notification, and moves on. The message is safe in the store. When Bala reconnects, maybe to gateway 5, his app sends a cursor per conversation: "for conversation X, I have everything up to sequence 41." The server backfills everything after 41 from the store, and the client dedupes using client_msg_id and sequence number. If the client ever sees a gap, say 43 and then 45, it re-fetches the missing range.

That's the whole delivery story, honestly told: **at-least-once delivery, plus client dedup, plus sequence gaps that trigger a re-fetch.** Gateway 1 dying is the same flow. Sockets drop, clients reconnect through the load balancer, stale registry entries expire, and nothing is lost, because *the store owns messages, not the gateway*.

## The mental model

Think of an old hotel with a telephone switchboard.

The **switchboard operators are the gateways**. Each operator holds a bank of open lines to guests' rooms, which are the websockets. An operator doesn't remember conversations; they just hold lines. The **directory board** on the wall says which operator holds which guest's line, like "room 412 is on operator 2's board". That's the connection registry. Next to it sits the **ledger clerk**, the chat service, who writes every message into a big ledger, one page per conversation, and numbers each entry on that page in order. The ledger is the message store, and the per-page numbering is the per-conversation sequence. The clerk only tells the sender "got it" after the ink is on the page.

If a guest is out, the clerk slips a card under their door, which is the push notification. When the guest comes back, they say, "On the Anita page, I've read up to entry 41." The clerk reads them 42 onwards. If an operator faints at their desk, the guests just pick up again, get a different operator, and say their page numbers, and nothing is lost because everything is in the ledger.

**Presence** is a little "in room" lamp beside each name on the board. It stays lit only while the guest taps a button every 20 or 30 seconds. Stop tapping and it goes dark by itself, so a guest who leaves without saying goodbye still shows as out.

Where the analogy breaks: a real operator holds a dozen lines, while a gateway holds a hundred thousand or more. And a real hotel's lamp is exact, while yours is allowed to be wrong for ten seconds, which is precisely what makes it cheap.

The diagram shows that model. Anita's phone holds a websocket to gateway 1, which holds sockets. Bala's phone holds one to gateway 2. Gateway 1 writes to the connection registry in Redis, mapping each user to a gateway with a 60-second expiry. Gateway 1 also passes the message to the chat service, which assigns a sequence number per conversation and persists it to the store. The chat service publishes to per-gateway queues or a pub/sub channel, which reaches gateway 2, which pushes to Bala. If Bala is offline, the chat service hands off to the notification pipeline from session 24. On reconnect, Bala asks for conversation X since sequence 41. In a separate box, presence: heartbeats every 20 seconds set a Redis key per user that expires in 30 seconds, and debounced, batched changes fan out to subscribed friends.

```mermaid
flowchart LR
    A["Anita's phone"] -- ws --> G1["gateway 1\n(holds sockets)"]
    B["Bala's phone"] -- ws --> G2["gateway 2"]
    G1 --> REG["connection registry (Redis):\nuser → gateway, TTL 60s"]
    G1 --> CS["chat service:\nassign seq per convo,\npersist to store"]
    CS --> MQ["per-gateway queues /\npub-sub channel"]
    MQ --> G2 -- push --> B
    CS -- "Bala offline?" --> NOTIF["notification pipeline\n(session 24)"]
    B -- "reconnect: give me\nconvo X since seq 41" --> CS
    subgraph presence ["Presence (separate, cheaper system)"]
        HB["heartbeats every 20s"] --> PR["Redis: presence:user\nEXPIRE 30s"]
        PR -- "debounced changes,\nbatched fan-out" --> SUBS["subscribed friends"]
    end
```

## The design, layer by layer

### Layer 1: connections and capacity

The gateways do one job: hold sockets. Say the capacity math out loud. A tuned gateway holds roughly 100,000 to a million mostly idle sockets. That's possible because of epoll, the Linux mechanism that lets one thread watch a huge number of connections and only wake up for the ones with data; [this is literally why event loops exist](../../fundamentals/os/fds_sockets_epoll.md). So 50 million concurrent users means roughly 50 to 500 gateway boxes. The ceiling is memory for the per-connection buffers, not CPU.

### Layer 2: routing, registry or pub/sub

This is the load-bearing decision, so pick one and defend it.

The **connection registry** maps each user to the gateway that holds their socket, so any server can route to whoever holds the socket. It's one Redis lookup per message, and it's ideal when most traffic is one-to-one.

The alternative is **pub/sub per conversation**: each gateway subscribes to the conversations its connected users belong to, and a message is published to the conversation's channel. Routing is simpler, because there's no lookup, but there's more subscription churn as users connect and disconnect. The registry wins for workloads heavy on one-to-one chat, and pub/sub wins for workloads heavy on huge groups.

### Layer 3: ordering and the message store

**Global ordering is a lie you don't need.** Order *per conversation*, using a per-conversation sequence with a single owner, and let clients render by sequence number and then sent time.

The cheapest correct mechanism is to make all writes for one conversation flow through one owner. That's either a Kafka partition keyed by conversation ID, or a per-conversation sequence in the message store itself. A good fit for the store is Cassandra with a clustering key of conversation ID and sequence, which gives an append-heavy write pattern that suits a log-structured merge tree, or LSM; messages are the canonical LSM workload ([lsm_vs_btree.md](../../db/lsm_vs_btree.md)).

*Pause here: if you only order within a conversation, could two users ever see things in an order that looks wrong?*

Within one conversation, no, and that's the only place users can notice. The visible bug is a reply showing up before its question, and the per-conversation sequence fixes exactly that. Across conversations, "this message in chat A came before that one in chat B" has no meaning a user can observe. Enforcing it would need coordination across partitions, essentially a consensus tax, for a property nobody can see.

### Layer 4: delivery guarantees and delivery states

The guarantee has four parts. Persist before ack. Push at least once. Clients dedupe by client_msg_id. Gaps in the sequence trigger a backfill.

*Pause here: why not ack Anita first and persist right after? It would feel faster.*

Because the ack is a durability promise. If you ack and then crash before persisting, Anita believes her message was sent and it's gone. That's silent loss, the worst failure class there is. The client_msg_id then makes her retries safe: on a timeout her app resends, the server spots the duplicate, and the log still holds one copy. At-least-once from the client, exactly-once effect in the log.

Delivery states, meaning sent, delivered and read, are **just more messages**. They're tiny, very high volume, and batched. One tick, "sent", originates at the server when it has persisted the message. Two ticks, "delivered", originate at the recipient's device when it acknowledges receipt, flowing back through their gateway. Blue ticks, "read", originate in the recipient's app when they open the conversation. Each is a small status message riding the same pipe, with the same ordering and the same at-least-once plus dedup. Batch them aggressively, because there are about three of them for every message and they matter about one percent as much.

### Layer 5: group chat, the escalation to pre-empt

Group chat is the same design with per-member cursors, and the 10,000-member group is what forces the cursor model.

For small groups, up to around 200 members, just loop the routing step once per member. That's fine.

For large groups of 10,000 or more, stop pushing the full message to every member. Write it once to the group's log. Keep a **per-member read cursor**. Push a lightweight "new message in group G" ping, and let clients pull the delta. Write amplification collapses from one write per member to work proportional only to the members who are online and active. This is fan-out on write turning into fan-out on read again, [session 24's lesson](canonical_2_feed_notifications.md) wearing different clothes. Read receipts in big groups become aggregate counts, never per-member ticks.

### Layer 6: multi-device

Phone plus laptop is not an edge case. The registry maps a user to a *set* of connections, not one. Delivery states move to per-device cursors, and "read anywhere means read everywhere" is merged on the server. Mention it before they do: it's a one-sentence addition if you designed for it, and a redesign if you didn't.

### Layer 7: presence, the separate system

Presence is a **TTL heartbeat system, not an events system**. Every client heartbeats every 20 to 30 seconds, and each heartbeat runs `SETEX presence:bala 30 online`, which sets the key with a 30-second time-to-live, or TTL. Online means the key exists. Offline means the TTL lapsed. There's no logout event to send, so it's crash-safe by construction.

The trap is **fan-out on flap**. The subway commuter flapping 20 times an hour, times 500 contacts, is 10,000 notifications an hour *for one user*. All three fixes apply together. **Debounce**: a state change must hold for some seconds before you broadcast it. **Batch**: send presence deltas every 10 seconds or so, not per event. **Pull on open**: fetch the presence of your visible contact list when you open the app, and give live subscriptions only to conversations you're actively looking at.

### Layer 8: failure handling

Imagine it's 2 a.m. and a gateway with 200,000 connections is killed for running out of memory. Every one of those phones notices within seconds and reconnects through the load balancer. If they all retry immediately, you've built a self-inflicted denial of service: the reconnect *stampede* is the real risk, not message loss. So clients reconnect with jittered exponential backoff, following the [retry doctrine](../data/idempotency_retries.md), and the load balancer applies connection-rate limiting. Meanwhile the registry entries pointing at the dead gateway expire on their own, and each reconnecting client backfills from its cursors. The net cost is zero lost messages and a few seconds of latency.

## Opinions worth having

**The store owns messages; gateways own nothing.** Every hard failure question, whether node death, reconnect or multi-device, melts away if gateways are dumb socket-holders and the truth lives in the log and the cursors. Design gateways to be killable mid-conversation, and say so proactively.

**Choose per-conversation ordering and refuse global ordering out loud.** "Two unrelated conversations don't need a mutual order" kills a whole class of accidental consensus complexity. If the interviewer pushes for cross-conversation ordering, that's a feature negotiation, not a systems requirement.

**Presence is an eventually consistent gossip product, not a correctness product.** Ten seconds of staleness is invisible. The systems that melt are the ones that treated presence as real-time truth. Budget presence at a tenth of the rigor of messaging, and spend the savings on delivery cursors.

**Multi-device is not an edge case.** The registry maps a user to a set of connections, delivery states live in per-device cursors, and "read anywhere is read everywhere" is merged server-side. Mention it before they do.

**Name what's out of scope, deliberately.** End-to-end encryption changes the server's role into a blind relay with per-device key fan-out, which makes server-side search and backfill hard. Federation, Matrix-style, turns ordering into a genuinely distributed problem.

## Interview questions

**"How do you scale websockets horizontally?"**
Sockets pin state to boxes, so you need a connection registry, or per-conversation pub/sub, for routing. Use a least-connections load balancer, treat gateways as disposable socket-holders, and make reconnect-with-cursor the universal recovery. For capacity, say a hundred thousand or more idle connections per box, bound by memory.

**"How do you guarantee delivery and order?"**
A per-conversation sequence assigned by a single owner, such as a partition. Durable before ack. At-least-once push. Client dedup by client_msg_id. Gap detection triggers backfill. And global order is explicitly not needed; say why.

**"What happens when a gateway dies with 200,000 connections?"**
Clients reconnect through the load balancer with jittered backoff, or you DDoS yourself. Registry TTLs expire the stale routes. Cursors backfill missed messages from the store. The loss is zero messages and a few seconds of latency. The reconnect stampede is the real risk, so rate-limit new connections at the load balancer.

**"Design presence for 50 million users."**
A heartbeat plus a TTL key is the state. Debounce, batch and pull-on-open are the fan-out controls. Use the flapping-commuter arithmetic as the motivating example. Presence is allowed to lie for ten seconds.

**"How does the one-to-one design change for 25,000-member groups?"**
Write once to the group log, keep per-member cursors, and ping-and-pull instead of pushing per member. Receipts become aggregates. It's the fan-out-on-write to fan-out-on-read transition; bonus points for naming the threshold reasoning from session 24.

## Practice rep

Sixty minutes, pass or fail.

1. **Thirty-five minutes, recorded: full chat design** against [`System Design Challenge Simulator.md`](../System%20Design%20Challenge%20Simulator.md), demanding these escalations: a gateway crash mid-send; a user on two devices; a group growing from 50 to 50,000 members; and "why is Anita seeing messages out of order?"
2. **Fifteen minutes: presence mini-design** from a cold start. It must include the heartbeat and TTL mechanism, the flap arithmetic, and all three fan-out controls.
3. **Ten minutes: self-grade** against this checklist. Was durability-before-ack stated? Is client_msg_id dedup present? Is reconnect cursor-based, not "resend everything"? Was global ordering explicitly rejected? Was the group-chat cursor pivot articulated with a threshold?

**Pass:** all four escalations answered without redesigning on the fly, because the design already contained the answer, and a self-grade of at least 4 out of 5.
**Fail:** any answer that required inventing new architecture mid-escalation, which means the core design was incomplete, or presence designed as per-event fan-out.

## Self-check

Five questions, answers at the bottom.

1. Why must the server persist a message before acking "sent," and what does the client_msg_id add on top?
2. Your registry says Bala is on g2, but g2 just crashed. Trace the message's path to Bala's eyeballs.
3. Why is a per-conversation sequence sufficient — construct the case where users would notice its absence, and the case where global ordering would matter (and doesn't exist).
4. Compute the presence fan-out load: 5M online users, average 300 contacts, 4 state flaps/user/hour, naive per-event broadcast. Then apply the three controls and re-estimate.
5. WhatsApp-style ✓/✓✓/blue-✓ — where does each transition originate, and why are these just messages?

---

<details><summary>Answers</summary>

1. The ack is a durability promise. Acking and then persisting leaves a crash window where the sender believes a lost message was sent, which is silent loss, the worst failure class. The client_msg_id makes the sender's retry safe: the server dedupes, so "timeout, then resend" can't double-post. That's at-least-once from the client and exactly-once effect in the log.
2. The send consults the registry, gets g2, and the push fails with connection refused or a timeout, so the server treats Bala as offline: the persisted message stands, because the store owns it, and a push notification fires. Bala's client reconnects to a new gateway, say g5, the registry updates, and cursor backfill pulls every sequence number after his last-seen one from the store. The crash cost Bala seconds of latency, not data.
3. Users only perceive order *within* a conversation; a reply appearing before its question is the visible bug, and the per-conversation sequence fixes exactly that. Across conversations, "a message in chat A versus one in chat B" has no order a user can meaningfully observe. Imposing one would need cross-partition coordination, a consensus tax, for a property nobody can see.
4. Naive: 5 million times 4 times 300 is 6 billion presence events an hour, about 1.7 million a second, which is dead on arrival. Debounce, which kills flaps shorter than about 30 seconds, divides by roughly 4. Batching into 10-second windows turns events into digests, dividing by roughly 5 to 10 more. Pull-on-open, broadcasting only to contacts who have the app in the foreground with you visible, commonly divides by 10 or more. That lands in the thousands to tens of thousands a second. Showing the journey from about 1.7 million a second down to about 10,000 a second *is* the answer.
5. One tick, sent: the server persisted the message, so it originates at the server. Two ticks, delivered: the recipient's device acknowledged receipt, so it originates at the device and flows back through their gateway. Blue, read: the recipient opened the conversation, so it originates in the app. Each is a tiny status message on the same pipe, with the same ordering and the same at-least-once plus dedup, batched aggressively because they're about three times the message volume at about one percent of the importance.

</details>
