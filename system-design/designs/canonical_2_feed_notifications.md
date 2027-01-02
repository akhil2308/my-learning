# Design Two: A News Feed and a Notification System

## In one breath

Both are the same question. One thing happens and many people care. Do you do the work when it happens, or when each person looks? The usual answer is both, split by how many people are involved.

## The problem it solves

You open an app and expect the latest posts from everyone you follow, in under a second. Behind that screen might be two hundred accounts. Meanwhile one famous account posts, and ten million people should be able to see it.

Notifications have the same shape with an added danger. Send too few and people miss things. Send too many, or the same one twice, and they switch you off.

You meet this pattern in activity feeds, dashboards that gather from many services, order updates and any event that many parts of a system must react to.

## Building the picture

Begin with the simplest feed. When a user opens the app, fetch recent posts from everyone they follow, merge them by time and show the top. This is fan out on read. Fan out means one thing turning into many. Writing is cheap. Reading is expensive, two hundred lookups per screen, on the most frequent action in the product.

Flip it. When someone posts, immediately add the post's identifier into a ready made list for each follower. Opening the app is now one lookup. This is fan out on write.

Now the famous account. Ten million followers means ten million list insertions for one post. Queues back up, and followers see it minutes late.

So combine them. Ordinary accounts push on write. Very large accounts do not push at all. When you open your feed, the system takes your ready made list and pulls recent posts from the few large accounts you follow, then merges. This is the hybrid.

Where should the line be? Reason it out. Suppose your workers can do fifty thousand list insertions a second and you want a post visible within thirty seconds. That is one and a half million insertions per post, if nothing else is posting. Since many posts arrive at once and share that budget, the practical line is far lower, perhaps tens of thousands of followers. Show the arithmetic; do not just say a number.

Now notifications. An event arrives, such as a reply. Before sending anything, ask: does this person want it, on which channel, have they already been told, and have they had too many today? Then write the message and hand it to a worker for push, email or text message. Each channel has its own queue, so a slow email provider does not delay text messages.

Follow one ordinary post. Priya, who has three hundred followers, posts a photo. The post is saved and an event goes out. A worker reads the three hundred follower identifiers and adds the post to their lists. When Bala opens the app, his list already contains it.

Now a star with ten million followers posts. The post is saved, and no lists are touched. When Bala, who follows the star, opens the app, the system reads his list, also reads the star's few latest posts from a cache, merges the two by time and shows the result.

Then the like. Bala likes Priya's photo. An event goes to the notification service. Priya allows push alerts. Nothing like it was sent in the last hour, so it waits a short while. Six more likes arrive, and one alert goes out naming Bala and six others.

## The mental model

Think of newspapers and notice boards.

Delivering a newspaper to every subscriber's door is push: more work for the sender, instant for the reader. A notice board is pull: posted once, and readers walk over. A village paper delivers to every door. An announcement for a whole city goes on a board.

The notification side is like a good personal assistant, who collects small messages, drops repeats, holds the minor ones until a convenient time and interrupts only for what is urgent.

The picture breaks with ranking. A newspaper is the same for everyone, and your feed is sorted for you.

The takeaway line is this. Do the work where the multiplication is smallest.

## The types, going deeper

### Feed requirements and numbers

Take ten million daily users, one post each per day and ten feed loads each. That is a little over a hundred posts a second and about twelve hundred feed loads a second, with peaks several times higher. Ask whether the order is by time or ranked, and how fresh it must be.

Say your consistency choice out loud. Your own post should appear to you at once. Others may see it a few seconds later.

### The write path

The post is saved in the database, which is the truth. An event goes onto Kafka. Workers read it, look up followers and add the post identifier to each follower's list in Redis, trimming it to a few hundred entries.

Saving the post and publishing the event must not drift apart, so use an outbox: write both in one transaction and publish afterwards. Workers may see an event twice, so adding the same post again must do nothing, for example by using a sorted set keyed by post identifier.

**When to pick push.** Accounts with modest followings.

**What it costs.** Memory and write work, some of it for users who never open the app. Many systems skip pushing to long inactive users.

**How it fails.** Workers fall behind and feeds go stale. Watch consumer lag and the age of the oldest event.

### The read path

Read your list of identifiers, fetch the posts in one batch from a cache, merge in the large accounts, rank lightly and return a page. For the next page, use a cursor, meaning "older than this post," not a page number. With page numbers, new posts shift everything and the reader sees repeats.

Pause here. Your cached list is lost. Is that a disaster? No. It is derived data. Build it again by pulling from followed accounts, which is the same code the large accounts already use. Your normal path doubles as your recovery path.

**How it fails.** Many users rebuild at once after a cache restart and overload the database. Limit concurrent rebuilds.

### Where hybrid is the wrong answer

A small network with bounded follower counts can simply push. A feed chosen mostly by an algorithm, not by who you follow, is a ranking problem, and fan out is a small part of it. Recognise which question was asked.

### The notification pipeline

Services publish events about what happened. The notification service alone decides what message that becomes. The order service should know nothing about device tokens.

Partition the event stream by user, so one user's events arrive in order and reach the same worker.

### Filtering and grouping

Check preferences and quiet hours. Drop duplicates by event identifier, and also by meaning, such as one alert per comment thread per hour. Cap messages per user per channel with a token bucket. Group small social events over a short window, so the user gets "Priya and six others liked your post."

Urgent transactional messages, such as a one time code or a fraud alert, skip grouping and quiet hours. Say this split early.

**What it costs.** State per user, and a delay for grouped messages.

**How it fails.** The grouping worker crashes and the held events vanish, so keep the window in a durable store.

### Delivery

Each channel has its own queue and workers. Retry with growing delays. Remove device tokens and addresses that the provider says are dead. Record what was sent.

A worker can crash after the provider accepted a message and before you recorded it. Use the provider's deduplication feature if it has one. Otherwise choose: a possible duplicate, or a possible loss. For a login code, a second copy is a small annoyance and a missing one locks the user out, but paid text messages also cost money. State the choice and why.

### Overload and blasts

A campaign to every user must be fed in slowly, in batches, in a lower priority queue. During a provider outage, drop or delay marketing first and never let it sit in front of security messages.

### How to say it in the room

Name both costs before you name the answer: "Pull makes every read do two hundred lookups. Push makes one famous post do ten million writes. So I split by follower count." Then give the arithmetic for the line, and say you would tune it from measured lag.

For notifications, say early that transactional and engagement messages differ in urgency, in how much loss is acceptable and in whether they may be grouped. Give them separate queues.

Also say what you would measure: time from post to appearing in a follower's feed, the slow percentile of feed loads, queue lag for each channel and the share of messages dropped as duplicates or over the cap. A design with a stated freshness target sounds like something you have run.

### Where people get confused

Ranking and fan out are different problems. Fan out decides which posts are candidates. Ranking decides their order. Do not solve both at once unless asked.

Delivered is not seen. A provider accepting a push message does not mean a phone showed it. Record the states you can actually observe, and do not promise more to the product team.

A queue is not a guarantee by itself. Without deduplication at the consumer, a restart repeats messages, and without a dead letter queue, one bad event can block the ones behind it in the same partition.

### Delivery tracking and preferences

Keep a small record for each notification: who, what, which channel, its state and when. It prevents repeats, answers "why did I get this?" and shows whether a channel is failing. Decide how long to keep it, because it grows with every message.

Preferences change rarely and are read for every message, so cache them. But when a user switches a channel off, they expect it to stop at once, so clear the cached entry when they change it. Also check the preference again just before sending a message that has been held for grouping, since it may have changed while waiting.

## In the real world

An account of Twitter's timeline design describes inserting each tweet identifier into followers' lists held in Redis, capped at about eight hundred entries, and rebuilding a lost list from permanent storage. It reports that very popular accounts could mean tens of millions of insertions, and that the answer was to stop fanning those out and merge them at read time.

## Questions to sit with

One. A celebrity posts during a major match. What is under strain?

Answer: Not the fan out, since they are on the pull path. The strain is reading that one post millions of times. Copy it into several caches and let one request refill it.

Two. Fan out workers are twenty minutes behind.

Answer: Check whether arrivals rose or processing slowed. Add consumers if there are spare partitions, and temporarily raise the share handled by pull.

Three. A user reports a missing post from a friend.

Answer: Check it exists in the database, then whether the event was published and processed, then the follower list used at that time, and finally ranking or trimming.

Four. A user unfollows someone and still sees their posts.

Answer: The identifiers are already in the list. Filter at read time against current follows, and clean the list in the background.

Five. Users receive the same alert three times.

Answer: Redelivery without a deduplication check. Record a key made of event, user and channel before sending, with a unique constraint.

Six. A product manager wants an alert each time anyone views a post.

Answer: That is a hundred times more events than the pipeline was built for, and users would mute it. Offer a live counter in the app and a daily summary.

Seven. Which of the feed cache and the send record may be lost?

Answer: The feed cache, because it can be rebuilt. The send record describes things that already happened, and losing it causes repeat messages.

## Practice

**Task one, thirty five minutes, record yourself.** Design the feed, then answer three surprises: a celebrity post, lagging workers and a missing post. **Pass:** you derive the follower threshold with arithmetic. **Fail:** "use hybrid because big companies do."

**Task two, fifteen minutes.** Draw the notification stages from memory. **Pass:** preferences, deduplication, rate cap and grouping are separate, and urgent messages bypass grouping. **Fail:** one box labelled "notification service."

**Task three, thirty minutes.** Build a tiny push feed with Redis sorted sets and deliver the same event twice. **Pass:** the feed shows the post once. **Fail:** it appears twice.

## Related docs

- [Kafka internals](../data/event_driven_kafka.md)
- [Idempotency and retries](../data/idempotency_retries.md)
- [Consistency models](../data/consistency_models.md)
- [Design one: shortener and rate limiter](canonical_1_shortener_ratelimiter.md)
- [System design challenge simulator](../System%20Design%20Challenge%20Simulator.md)

## Sources

- [The architecture Twitter uses to deal with 150 million active users, High Scalability](https://highscalability.com/the-architecture-twitter-uses-to-deal-with-150m-active-users/)
