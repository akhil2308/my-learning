# Canonical Design 1: URL Shortener + Distributed Rate Limiter

**Level 13 · The Arena · Session 23 · [INTERVIEW-CRITICAL]**
*Format note for all Arena docs: two worked designs per session. Read = 30 min; rep = re-derive one against `../System Design Challenge Simulator.md` in 25 min.*

*The two openers. You win them on trade-off talk, not on features.*

## In plain words

A URL shortener takes a long web address and hands you back a tiny code, like `aB3xK9`. When someone clicks the short link, the service looks the code up and sends their browser on to the real address. A rate limiter is the bouncer at the door of an API. It counts how often each caller knocks, and once a caller has had their share, it turns them away politely and tells them when to come back. Both are small, famous systems, and that is exactly why interviewers open with them. Nobody is checking whether you know the answer. They are watching how you get to it.

## Why it matters: the problem

Start with the shortener. Say your company's marketing team puts one short link into a push notification that goes to five million users. Within a minute, that single code is being clicked tens of thousands of times a second. If every click becomes a Postgres query, the database is doing pointless repeated work for one row. Worse, if that row sits in a cache and the cache entry expires at the wrong moment, hundreds of requests miss together and all rush to the database at once. That rush is called a **cache stampede**, and it is the classic way a "trivial" shortener falls over.

Now the rate limiter. You run a public FastAPI service behind eight gateway pods on Kubernetes, and you promise each customer 100 requests a second. One customer ships a buggy script that retries in a tight loop. If each pod keeps its own count, that customer actually gets 800 requests a second, eight pods times 100, and your Postgres connection pool drains for everyone else. If instead all pods share one counter in Redis but update it carelessly, two pods can read the same count at the same instant and both say yes. Either way, the limit you promised is not the limit you enforce.

These two show up everywhere in practice. Shorteners sit behind links in SMS messages, emails and QR codes. Rate limiters sit in front of nearly every public API, including the LLM providers you call yourself, which answer with HTTP status 429, "Too Many Requests", when you go over quota.

In an interview, both are **screening designs**. The interviewer knows every answer, so they grade your process: requirements, then numbers, then a simple design, then a scaling story, then failure modes. The senior habit is to volunteer the trade-offs before you're asked.

## How it works

### The shortener: one link, from creation to click

Creation first. A client sends `POST /shorten` with a long URL. The app instance that receives it already holds a block of unused numeric IDs, handed to it earlier by a central counter. It takes the next number from that block, converts it into a short string of letters and digits, and writes one row into Postgres: the code as the primary key, the long URL as the value. That's the whole write path, and it needs no coordination with any other instance.

Now the click. A browser requests `GET /aB3xK9`. The request may first meet a CDN, a content delivery network that caches responses at the edge, close to users. If the edge doesn't have it, the request goes through a load balancer to any one of several identical, stateless service instances. That instance asks Redis for the code. Redis holds only the hot subset of codes, because roughly 20 percent of the keys serve 90 percent of the hits. On a hit, the service answers with a redirect straight away. On a miss, it does a primary-key lookup in Postgres, writes the result back into Redis with an expiry time, and then redirects. In the normal case the slowest part of the whole request is one Redis round trip, so your 99th-percentile latency, or p99, is set by that one hop.

### The rate limiter: one request through the gate

A request arrives at the API gateway. Before it goes anywhere useful, a middleware step runs a small script inside Redis against that caller's bucket, a key like `bucket:{apikey}`. The script works out how many tokens the caller has right now, takes one if there's one to take, and answers allow or deny, all as a single atomic step. On allow, the request continues to the upstream service. On deny, the gateway returns 429 with a `Retry-After` header saying how many seconds to wait. And if Redis can't be reached at all, the gateway falls back to a rough local count and lets traffic through, while raising an alarm. That fallback is a policy you choose ahead of time, and we'll come back to it.

## The mental model

Think of the front desk of a busy club, with a coat check on one side and a bouncer on the other.

The **coat check is the shortener**. You hand over your long, bulky coat, which is the long URL, and you get a small numbered ticket, which is the short code. The attendant doesn't invent ticket numbers on the spot. They tear them off a pre-printed roll, which is the counter range each app instance holds. Coats that get collected all night hang on a rail right behind the counter, which is the Redis cache. Everything else is in the back room on big racks, which is Postgres. If the rail doesn't have your coat, the attendant walks to the back room. Slower, but it still works.

The **bouncer is the rate limiter**. Each regular has a jar of tokens at the door. Every time they walk in, the bouncer takes one token out. A tap drips new tokens into every jar at a steady rate, and each jar only holds so many, so you can save up a small burst but never a mountain. No tokens, no entry, and the bouncer tells you how long until the tap drips you another one. With eight doors, the bouncers share one set of jars in a back office, which is Redis. To stop two bouncers grabbing the same last token, only one bouncer is allowed into the office at a time, which is the atomic Lua script.

Where the analogy breaks: a real coat check gives the coat back once, but a short code is redeemed millions of times, and anyone holding the ticket number can use it. And a real bouncer can see your face; the rate limiter only sees an API key or an IP address, so its idea of "who" is whatever key you choose.

The diagram below shows both systems side by side. On the left is the shortener. A `GET` for a code flows through an optional CDN, then a load balancer, then a stateless service, which checks Redis holding code-to-URL for the hot 20 percent, and on a miss falls back to Postgres, where the code is the primary key. Separately, a `POST /shorten` goes to the key generator, which uses counter ranges and base62, and writes to Postgres. On the right is the rate limiter. Each request enters gateway middleware, which runs a Lua token bucket per key in Redis as one atomic check-and-decrement. Allow goes on to the upstream service; deny returns 429 with Retry-After. A dotted line shows the escape hatch: if Redis is down, fail open with a local fallback, straight to upstream.

```mermaid
flowchart LR
    subgraph shortener ["URL shortener (read-heavy)"]
        U["GET /aB3xK9"] --> CDN["CDN/edge?"] --> LB1["LB"] --> S1["stateless svc"]
        S1 --> RC["Redis: code→URL\n(hot 20%)"]
        RC -- miss --> PG["Postgres:\ncode PK → url"]
        W["POST /shorten"] --> KG["key gen:\ncounter-range + base62"]
        KG --> PG
    end
    subgraph limiter ["Rate limiter (latency-critical)"]
        R["request"] --> GW["gateway middleware"]
        GW --> LUA["Redis Lua:\ntoken bucket per key\n(atomic check+decrement)"]
        LUA -- "allow" --> UP["upstream"]
        LUA -- "deny" --> R429["429 + Retry-After"]
        GW -. "Redis down?\nfail-open + local fallback" .-> UP
    end
```

## The design, layer by layer

Each design has a small number of decisions that actually matter. For the shortener it's exactly two: **how keys are generated**, and **read-path caching**, because this is a redirect machine with about a hundred reads for every write. Everything else is garnish. For the rate limiter it's three: **the algorithm** (token bucket, and say why), **where the state lives** (Redis, made atomic with Lua), and **the distributed accuracy trade**, meaning per-node versus central versus synchronized counting. Pick approximate-but-fast and defend it.

### Design A: URL shortener (walk this order out loud)

**Layer 1: requirements, about two minutes.** The functional list is short: shorten a URL, redirect, and optionally support an expiry time and custom aliases. The interesting requirement hides in the redirect itself. HTTP status 301 means "moved permanently", and browsers cache it, often indefinitely. Status 302 means "found, temporarily here". If analytics matter, pick 302 and say why: with 301 the browser stops asking you, so you never see repeat hits. Then the non-functional requirements: 100 million new URLs a month, a read-to-write ratio of about 100 to 1, p99 redirect latency under 50 milliseconds, and redirects must keep working when the database is having trouble.

**Layer 2: the estimate, about two minutes.** A month is about 2.6 million seconds. So writes are 100 million divided by 2.6 million, roughly **40 writes a second**, which is trivial. Reads are a hundred times that, roughly **4,000 a second** on average, with peaks five to ten times higher. For storage, 100 million rows a month at about 500 bytes each is roughly 50 gigabytes a month, so around 600 gigabytes a year. That fits one Postgres primary with replicas, partitioned by time later if you like, with no sharding drama. Say it out loud: "this fits one primary plus replicas; I won't shard preemptively." That sentence is a conclusion you earned from the numbers, which is the whole point of the [capacity method](../resilience/capacity_estimation.md). Have one more number loaded: six characters of base62, meaning the 62 symbols a to z, A to Z and 0 to 9, gives 62 to the sixth power, about **56 billion** possible codes.

**Layer 3: key generation, the decision the interview hinges on.** There are three options, and you should pick one, not tour them.

The first option is to hash the long URL, for example with MD5, and keep six characters. Short hashes collide, so you need collision handling, and you also have to answer a product question: should the same URL always get the same code?

The second option is a random six-character code, with a retry if it's already taken. That's fine while the keyspace is mostly empty. As it fills, collisions and retries become more common.

The third option, and my pick, is **a counter plus base62**. A ticket server, or simply a database sequence, hands each app instance a **range** of IDs, say a million at a time. The instance burns through that range locally. There's no coordination per request, collisions are impossible by construction, and codes only get longer when the counter does. The weakness to volunteer is that sequential codes are enumerable: someone can walk through them. You can fix that by applying a secret per-ID permutation before encoding, or you can simply accept it, because scanning short links is rarely a real threat. Saying *that* is the senior move. This is essentially Snowflake-lite; see [id_generation.md](../data/id_generation.md).

*Pause here: why is grabbing a range of a million IDs better than asking a central counter for every single new link?*

Because you pay one network round trip per million IDs instead of one per request. After the range is allocated, minting a new code happens at memory speed inside the instance. If the instance dies with half its range unused, those numbers are simply skipped forever, and gaps don't matter to anyone.

**Layer 4: the read path and the hot key.** The path is `GET /aB3xK9`, then Redis for `code→url`, then on a miss a Postgres primary-key lookup, then backfill the cache with a time-to-live, or TTL. The p99 is dominated by that one Redis hop. A viral link is the danger case, and it's two problems at once: a **hot key**, meaning one key receiving a huge share of traffic, and a **stampede** risk when it expires. The fix for the stampede is singleflight, also called lock-on-miss: when the key is missing, only one request rebuilds it while the others wait for that result. That's [caching.md's stampede kit](../caching.md). A truly viral code belongs in the CDN or edge cache with a short TTL. A 302 served straight from the edge is the endgame, because the request never reaches you at all.

*Pause here: you can shard the database by code. Why doesn't sharding help with one viral link?*

Because sharding splits many keys across machines, and this is one key. However many shards you have, that one code lives on one of them. What absorbs a hot read is replication, copying the same value outward into more cache tiers, not partitioning.

**Layer 5: failure modes, volunteered.** If Redis goes down, the database absorbs about 4,000 primary-key point lookups a second. That's survivable, and you *know* it's survivable because you did the estimate. If an app instance holding a range dies, its unissued IDs are lost forever, which is harmless; gaps don't matter, so say so. If the Postgres primary fails, redirects keep working from cache and replicas, since they're reads, while creating new links degrades. That's graceful, acceptable, and you've stated it.

**Layer 6: the extensions they'll poke at.** For analytics, never count synchronously on the redirect path; emit an event to Kafka and aggregate offline. For custom aliases, a unique constraint does the job, with first write wins. For expiry, store a TTL column, delete lazily when an expired code is read, and run a batch sweeper in the background. Never run a synchronous scan for expired rows.

### Design B: distributed rate limiter

**Layer 1: requirements.** Limits per API key and per IP address, for example 100 requests a second sustained, with some burst allowed. The crucial requirement is that the check sits **on the request path of every single call**. So the limiter's own latency budget is tiny: one to two milliseconds at most. It should limit smoothly, without the burst problem at window edges we'll meet in a moment, and it must work across many gateway nodes.

**Layer 2: the algorithm. Pick, don't survey.** Choose the **token bucket**. Each key has a bucket. The refill rate equals the sustained limit, and the bucket's capacity equals the burst you allow. It needs constant memory per key, just two numbers, and it handles bursts naturally. Then spend one sentence on each alternative and move on. The sliding-window log keeps a timestamp per request, so it's exact, but its memory grows with traffic. The fixed window, meaning "count requests per calendar second or minute", has a flaw at the boundary: a client can send a full allowance at the end of one window and another full allowance at the start of the next, which is double the limit in a short span. The algorithms are covered in [rate_limiting.md](../requests/rate_limiting.md).

**Layer 3: where the state lives. This is the real question.** You have three choices. Per-node, in-memory counters are the fastest, but with N gateway nodes each allowing 100 a second, the real limit is N times 100. That's only acceptable if a consistent-hash router sends each key to the same node every time. A central Redis is accurate, at the cost of one extra network hop, and the bucket update **must be atomic**. If gateways read the count, compute, and write it back as separate steps, that read-modify-write across many gateways is a [textbook race](../../fundamentals/concurrency/threads_locks_queues.md). The third choice, nodes keeping local counts and periodically syncing them, sits in between and is mostly useful as a fallback, which we'll get to.

*Pause here: two gateways handle requests for the same key at the same instant, and the bucket has exactly one token left. What goes wrong with a plain GET, then SET?*

Both gateways read "one token". Both decide to allow. Both write back zero. Two requests got through on one token. The fix is to run the whole refill, check and decrement inside Redis as a **Lua script**. Redis executes commands on a single thread, so a script runs from start to finish with nothing interleaved. The single thread is the lock; see [redis_internals.md](../../db/redis_internals.md). My pick is Redis plus Lua, because accuracy across nodes is usually the whole point of a *distributed* limiter.

**Layer 4: the Lua bucket, narrated.** Each key, `bucket:{apikey}`, stores two fields: how many tokens are left and when it was last refilled. The script computes the time elapsed since the last refill, adds elapsed time times the refill rate in new tokens, caps the total at the capacity, and then, if at least one token is available, takes one and allows the request. Otherwise it denies, and the same math tells you how long until the next token arrives, which becomes your `Retry-After`. A TTL on the key gives you cleanup of idle callers for free. Here is one way to write it.

```lua
-- KEYS[1] = "bucket:{apikey}"; ARGV[1] = capacity (burst); ARGV[2] = refill rate (tokens/sec)
local capacity = tonumber(ARGV[1])
local rate     = tonumber(ARGV[2])
local t        = redis.call('TIME')                     -- Redis's own clock, not the gateway's
local now      = tonumber(t[1]) + tonumber(t[2]) / 1e6

local state  = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(state[1]) or capacity
local last   = tonumber(state[2]) or now

tokens = math.min(capacity, tokens + math.max(0, now - last) * rate)   -- refill

local allowed, retry_after = 0, 0
if tokens >= 1 then
  tokens  = tokens - 1                                   -- take one token
  allowed = 1
else
  retry_after = (1 - tokens) / rate                      -- seconds until one token exists
end

redis.call('HSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', KEYS[1], math.ceil(capacity / rate) * 2)   -- idle keys clean themselves up
return {allowed, tostring(retry_after)}
```

The script reads the two stored fields, defaulting to a full bucket for a new caller. The refill line adds tokens for the time that passed, never beyond capacity. If a token is there, it's taken and the request is allowed; if not, the missing fraction of a token divided by the rate gives the wait in seconds. Two details are worth saying out loud. It reads the time from Redis itself, so gateways with slightly different clocks can't disagree about refills. And it returns the wait as a string, because Redis would otherwise truncate a Lua decimal number to an integer. The `EXPIRE` line is the free idle cleanup.

**Layer 5: scale and hot keys.** One Redis instance handles roughly 100,000 operations a second, so at around 100,000 decisions a second it saturates, and you shard buckets by a hash of the key. Each key's state lives whole on exactly one shard, so no decision ever needs two shards to agree, which is why this shards so easily. The awkward case is one abusive key hammering its one shard: the hot key again. The answer is a local **pre-filter**: each gateway keeps an approximate bucket per key and only consults Redis when a key is getting close to its limit. For well-behaved keys that cuts about 90 percent of the Redis traffic.

**Layer 6: failure policy. Always volunteer it.** If Redis is unreachable, **fail open** for product APIs: allow the request, log it, and fire an alarm, because availability matters more than perfect limiting there. Fail closed only for abuse-critical edges, such as login and one-time-password, or OTP, endpoints. During the outage, degrade to per-node local buckets, because approximate limiting beats none. And always return `429` with `Retry-After`, so well-behaved clients back off properly; that's the [idempotency_retries.md](../data/idempotency_retries.md) contract.

Imagine it's 2 a.m. and Redis has a failover that takes forty seconds. If you never decided a policy, your middleware probably throws on the connection error and returns a 500 or a 429 for every request in the building. For forty seconds your entire API is down, because the thing that protects it hiccupped. With a stated fail-open policy and local buckets, the same forty seconds looks like a slightly loose limit and one alert in the channel. That difference is why you choose the policy in advance.

Both designs end the same senior way: "here's what breaks first, and what I'd measure." For the shortener, that's a cache stampede on a viral link. For the limiter, it's the hot key from a single abusive API key.

## Opinions worth having

**Open every design with numbers, or drown.** The two-minute estimate, 40 writes a second and about 50 gigabytes a month, is what licenses every simplification after it. "This fits one Postgres" is a *conclusion*, not a guess. Skipping estimation is the number one mid-level tell.

**Pick one option and defend it.** Spend at most one sentence on each rejected alternative. "We could use A, B, or C" with no verdict reads as junior. A verdict with its weakness stated, like "counter plus base62; yes, it's enumerable; here's why I don't care", reads as senior.

**Name the failure mode before the interviewer does.** Stampede, hot key, the Redis-down policy. Doing this turns the follow-up gauntlet into a conversation you're leading.

**Know when this format breaks.** In staff-plus interviews the prompt is often deliberately vague, like "design rate limiting *for our platform*". Then interrogating the requirements *is* the interview. Spend ten minutes there, not two.

## Interview questions

**"301 or 302 for the redirect?"**
Use 302 if you want analytics or the ability to change where a link points, because browsers cache a 301 permanently and you never see repeat hits. Use 301 if your goal is to shed traffic. State the trade, then pick based on the requirements.

**"How do you avoid key collisions at scale?"**
Don't have them. Pre-allocate counter ranges to each instance and encode with base62. There's no coordination per request and no birthday-paradox math. Random codes with retry are acceptable, and hashing needs collision handling, so know why you didn't pick either.

**"Fixed window, sliding window, or token bucket?"**
A fixed window allows up to twice the limit in a burst at the boundary. A sliding log is exact but uses memory proportional to requests. A token bucket uses constant memory, allows bursts by design, and is the industry default. Then add: "the accuracy question matters less than where the state lives."

**"Your rate limiter's Redis dies. What happens?"**
A stated policy: for product traffic, fail open with a local approximate fallback and an alert; for auth and OTP, fail closed. "I choose availability over enforcement for most endpoints, and I choose it *in advance*."

**"How does the shortener handle a link going viral?"**
It's a hot key. Serve the 302 from the edge or CDN with a short TTL, use singleflight on a cache miss, and point out that one key can't be sharded. Replication through cache tiers absorbs hot reads, not partitioning.

## Practice rep

Sixty minutes, pass or fail. Two timed rounds against [`System Design Challenge Simulator.md`](../System%20Design%20Challenge%20Simulator.md), or against a wall with a voice recorder, then a self-grade.

1. **Twenty-five minutes: re-derive the rate limiter** from a cold prompt, "design rate limiting for a public API". Cover requirements in three minutes or less, then the estimate, the architecture, the Lua atomicity point, the sharding story, and the failure policy. Record it.
2. **Fifteen minutes: shortener lightning round.** Answer, out loud and without opening this doc, the five interview questions above plus "how would you add analytics?"
3. **Ten minutes: self-grade** the recording against this checklist. Were numbers stated before the architecture? Was there one verdict per decision, with a named weakness? Were failure modes volunteered without prompting? Was the 429 with Retry-After contract mentioned?

**Pass:** the 25-minute recording covers all six segments, with numbers coming before architecture, and the self-grade finds at least 3 of the 4 checklist items; in the lightning round you answer at least 5 of 6 without notes.
**Fail:** architecture before estimation, any decision presented as an unranked list of options, or failure modes that only appeared because the checklist reminded you.

## Self-check

Five questions, answers at the bottom.

1. Why is a ticket-server range allocation better than a per-request global counter?
2. Where exactly is the race condition in a naive Redis rate limiter, and what makes Lua the fix?
3. A shortener code is enumerable (sequential base62). Construct the actual threat, then argue whether it matters.
4. Why does the rate limiter shard trivially while the viral short link can't be sharded at all?
5. What's your Redis-down policy for the limiter and why does it differ by endpoint class?

---

<details><summary>Answers</summary>

1. One network round trip per *million* IDs instead of one per request. Instances allocate a range with a single atomic increment of a million, then mint codes locally at memory speed. The coordination cost amortizes to roughly zero, and if an instance dies it just leaves a harmless gap.
2. Reading the tokens, computing, then setting the tokens is a read-modify-write spread across concurrent gateways: two readers see the same token count and both allow. Lua runs the whole refill, check and decrement inside single-threaded Redis, so the event loop serializes it and it's atomic by construction.
3. The threat is crawling codes to discover private URLs. It only matters if short links are treated as secrets, and they shouldn't be; never put auth-bearing URLs behind them. If the product genuinely promises unguessable links, mitigate with a keyed permutation of the counter or with random keys. Saying "the mitigation is cheap, but the threat model is usually empty" is the senior answer.
4. Limiter state is per key and self-contained: hash keys across shards and every decision touches exactly one shard. The viral link is *one* key with massive read demand, and partitioning can't split a single key, so you replicate it outward, from Redis to the CDN edge. Partition for many keys; replicate for hot ones.
5. Fail open with a local approximate fallback for product APIs, because a minute of unenforced limits is cheaper than a minute of every request getting a 429. Fail closed for endpoints that attract abuse, such as login, OTP and signup, where unlimited traffic is itself the incident. The difference between endpoint classes comes from how unequal the cost of the two errors is.

</details>
