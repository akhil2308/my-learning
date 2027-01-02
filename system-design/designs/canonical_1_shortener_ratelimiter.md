# Design One: A URL Shortener and a Distributed Rate Limiter

## In one breath

These two are common opening interview designs. The interviewer already knows the answers, so they are watching how you think. Say what is needed, estimate the size, draw the simplest design, then say what breaks first.

## The problem it solves

A shortener turns a long web address into a tiny one, and sends anyone who opens the tiny one to the original. A rate limiter decides, before every request, whether this caller has had too much.

Both look small. That is why they are popular. Nothing hides a weak process. A candidate who jumps to boxes, lists five databases and picks none, and never mentions failure has shown exactly what the interviewer wanted to find out.

You meet the same ideas at work: generating identifiers without collisions, caching a heavily read value, and sharing a counter between many servers.

## Building the picture

Start with the shortener. Someone sends a long address. You give it a short code and save the pair. Later someone opens the code, you look it up and redirect them.

How big is this? Suppose a hundred million new links a month. A month is about two and a half million seconds, so that is roughly forty writes a second. That is tiny. If each link is opened a hundred times, reads are about four thousand a second. That is moderate. A record of about five hundred bytes gives fifty gigabytes a month, or around six hundred gigabytes a year.

Now you know the shape. Writing is easy, reading dominates, and one primary database with read replicas can hold it for years. You can say out loud that you will not split the database yet, and why.

Next, the code. If you take six characters from letters in both cases and digits, there are sixty two choices per character, about fifty six billion codes. At a hundred million a month that lasts decades.

How do you pick a code nobody has used? Keep a counter and write the number using those sixty two characters, which is called base sixty two. Asking a central counter for every link would make it a bottleneck, so each server takes a block of a million numbers at once and uses them locally. No two servers can produce the same code.

Then reads. Popular links are opened far more than the rest, so put them in Redis. A miss goes to the database and fills the cache.

Now the limiter. It sits in front of every request, so it must answer in a millisecond or two. Each caller gets a bucket of tokens that refills steadily. A request takes one token. If the bucket is empty, refuse.

With many servers, the bucket must be shared, so it lives in Redis. Reading the count, deciding and writing back as three steps lets two servers both spend the last token. So the whole thing runs as one small script inside Redis.

Follow one link from start to finish. A user submits a long address. The server takes the next number from its block, say five million and seven, writes it in base sixty two as a few characters, and saves the code with the address in Postgres. Later a stranger opens the short link. The server checks Redis, misses, reads the row by its key, stores it in Redis with an expiry and answers with a redirect. The next thousand visitors are served from Redis and never touch the database.

Now follow one limited request. A caller with an empty bucket sends a request. The gateway runs the script in Redis, which adds the tokens earned since last time, finds less than one and says no. The gateway replies with the refusal status and how long to wait. The service behind it never hears about the request.

## The mental model

Think of a cloakroom and a turnstile.

The cloakroom hands you a small numbered tag for a large coat. To avoid two clerks giving the same number, each clerk takes a roll of numbers in advance. That is the shortener.

The turnstile lets you through while your card has credit, and the credit tops up slowly. All turnstiles read the same card balance. That is the limiter.

The picture breaks at popularity. A cloakroom never has a million people asking about the same coat, and a short link can.

The takeaway line is this. Estimate first, because the numbers tell you how little you need to build.

## The types, going deeper

### Requirements to ask first

For the shortener: can users choose their own alias, do links expire, do we need click counts, and how fast must redirects be? For the limiter: what is limited, by what key, with what burst, and what should happen if the limiter itself is down?

**When to ask them.** In the first two or three minutes.

**What it costs.** A little time you will get back.

**How it fails.** You design custom analytics that nobody asked for and run out of time before failures.

### Choosing how to make codes

Hashing the long address gives the same code for the same address, but different addresses can collide when you cut the hash short. Random codes with a retry on collision are simple and fine while the space is mostly empty. A counter with ranges never collides and needs almost no coordination.

Pick the counter and state its weakness: codes are guessable in order. If guessing matters, scramble the number with a secret, reversible mapping, or use random codes. Also say that a short link should never be the only thing protecting private content.

**What it costs.** A server that dies loses its unused numbers. That is harmless, because gaps do not matter.

**How it fails.** Two servers are given the same range because the counter was reset from an old backup.

### The redirect itself

A permanent redirect, status 301, may be remembered by browsers, so later clicks skip your server. A temporary redirect, status 302, keeps them coming to you.

**When to pick which.** Choose temporary if you want click counts or the ability to change or disable a link. Choose permanent to shed load.

Count clicks by sending an event to a queue and adding them up later. Never update a counter in the database during the redirect.

### Reading at scale

The path is cache, then a lookup by primary key, then fill the cache with an expiry. Also remember that a code does not exist, for a short while, or attackers requesting random codes will reach your database every time.

Pause here. One link goes viral. Can you split that key across servers? No. Splitting helps when you have many keys. For one very hot key you make copies: a cache inside each server, and a content delivery network near users. And when it expires, let only one request rebuild it while the others wait.

**How it fails.** The popular entry expires and thousands of requests hit the database together, called a stampede.

### The limiter's algorithm and state

Token bucket allows bursts and holds an average rate, using two numbers per key. A fixed window allows a double burst at the boundary. A log of timestamps is exact but memory hungry. Say token bucket, give one reason, and move on.

```python
tokens = min(capacity, tokens + (now - last) * rate)
allowed = tokens >= 1
if allowed:
    tokens -= 1
```

These lines refill and spend the bucket. In production they run inside a Redis script so nothing can interleave, and the key gets an expiry so idle callers cost nothing.

**What it costs.** One network round trip on every request.

**How it fails.** Server clocks disagree and refill unevenly, so take the time from Redis.

### Scaling and failing the limiter

Each caller's bucket is independent, so you can spread keys over several Redis servers easily. A single abusive caller makes one hot key. A rough local limit in each server can reject the obvious flood before it reaches Redis.

If Redis is unreachable, decide in advance. For ordinary product traffic, let requests through, use a rough local limit and raise an alarm. For login and one time codes, refuse, because unlimited attempts are the incident. Answer refusals with status 429 and a suggested wait.

### Failure modes to volunteer

For the shortener: if the cache dies, the database takes four thousand simple lookups a second, which it can survive, and you know that because you estimated. If the primary database fails, existing links still redirect from cache and replicas, and creating new links pauses until a new primary is chosen.

For the limiter: a slow Redis is worse than a dead one, because every request waits. Give the call a very short timeout.

### Extensions the interviewer may add

For custom aliases, rely on a unique constraint so the first writer wins, and keep aliases out of the space your counter produces. For expiry, store the time on the row, check it when reading, and clean up later in small batches. For abuse, check new addresses against a blocklist, since shorteners are used to hide harmful links.

### How to say it in the room

Spend about two minutes on requirements, two on numbers, then draw. For each decision, use one sentence for the choice, one for the reason and one for the weakness. For example: "I will use a counter with ranges, because it cannot collide. The codes are guessable, which I would accept unless links must be private." Rejected options get one sentence each.

Say your conclusion from the estimate before you move on: "This fits one primary with replicas, so I will not split it yet." That sentence is what licenses the simple design.

Then raise the failures yourself, before you are asked. A viral link, a dead cache and a hot caller are the three to name. It turns a round of questions into a conversation you are leading.

### Where people get confused

A rate limiter that is slightly wrong is usually fine. A shortener that gives one code to two addresses is not. Know which part of each design must be exact.

And a cache is not a second database. If it is emptied, the design must still give correct answers, only slower. Check that by asking what happens on a cold start, when every request misses at once. The answer is a warm up, a limit on concurrent rebuilds, or enough database capacity to carry it.

## In the real world

Stripe describes limiting request rates with token buckets stored in Redis, alongside a limit on concurrent requests, and letting requests through if the limiting code itself fails.

Where these designs get harder is when the question is deliberately vague, such as "limit our platform." Then the questions you ask are most of the interview.

## Questions to sit with

One. Why hand out ranges of numbers and not ask the counter each time?

Answer: One round trip per million links and not one per link, so the counter is no longer a bottleneck or a constant dependency. The price is gaps when a server dies.

Two. Where exactly is the race in a simple Redis limiter?

Answer: Between reading the token count and writing it. Two servers read one token and both spend it. A script runs as a single step.

Three. Should codes be hard to guess?

Answer: It depends on the promise. If links may point to private pages, yes, use random or scrambled codes, and still require access control at the destination.

Four. The marketing team wants to change where a link points.

Answer: Use temporary redirects, update the row and remove the cached entry. Links already cached permanently in browsers cannot be recalled.

Five. A million requests a minute arrive for codes that do not exist.

Answer: Cache the "not found" result briefly and rate limit the caller. A compact set of existing codes, such as a Bloom filter, can also reject many without a lookup.

Six. The limiter must now work in three regions.

Answer: A global counter adds a long round trip to every request. Give each region a share of the limit and accept slight over admission, unless the limit is about money.

Seven. The interviewer says traffic is ten times your estimate.

Answer: Reads are now forty thousand a second, so lean on the content delivery network and more cache. Writes of four hundred a second still fit one primary.

## Practice

**Task one, twenty five minutes, record yourself.** Design rate limiting for a public API from a blank page. **Pass:** numbers before boxes, one choice per decision with its weakness, the atomic update explained and a stated policy for a dead Redis. **Fail:** you list options without choosing.

**Task two, fifteen minutes.** Answer the seven questions above out loud without reading, then add click analytics to the shortener. **Pass:** at least five clean answers and analytics kept off the redirect path. **Fail:** you count inside the request.

**Task three, thirty minutes.** Write the shortener's create and redirect endpoints with range allocation. **Pass:** two copies run together and never produce the same code. **Fail:** you cannot show it.

## Related docs

- [Rate limiting](../requests/rate_limiting.md)
- [Caching](../caching.md)
- [Capacity estimation](../resilience/capacity_estimation.md)
- [Identifier generation](../data/id_generation.md)
- [System design challenge simulator](../System%20Design%20Challenge%20Simulator.md)

## Sources

- [Scaling your API with rate limiters, Stripe](https://stripe.com/blog/rate-limiters)
