# CDN & Edge Computing

Physics is the one latency you can't optimize away. CDNs fight it by moving your content, and more and more your code, close to your users.

## In plain words

A Content Delivery Network, or CDN, is a big network of servers spread across the world that keeps copies of your files near the people who ask for them. Instead of every user in Chennai reaching all the way to your server in Virginia, they get the file from a server in their own region. Your own server, which we call the origin, only answers when the nearby copy is missing or out of date. Edge computing takes the same idea one step further: you run small pieces of your code on those nearby servers too.

## Why it matters: the problem

Light in fibre is fast, but the planet is big. A round trip between India and the US East coast takes roughly 200 milliseconds or more, no matter how fast your code is. Your FastAPI handler can answer in 5 milliseconds and the user still waits a fifth of a second, plus extra round trips just to set up the connection.

Picture a product catalogue page that loads a JavaScript bundle, a stylesheet, twenty images and a listings API call. Served from one origin on another continent, every one of those pays the ocean tax, and during a big sale all that traffic lands on your origin at once.

A CDN fixes both problems. It moves content to hundreds of **points of presence**, or PoPs, which are small data centres near users. For most consumer apps, the CDN ends up serving the majority of bytes, and your origin serves only the small slice that is truly dynamic. You meet this everywhere: static assets for web apps, images, software downloads, and above all video streaming.

## How it works

Let's follow one request for `app.3f9a2c.js` from a user in Bangalore.

First, the request has to find the nearest PoP. Through DNS, or through a trick called anycast, it gets routed there. **Anycast** means many PoPs announce the same IP address, and the internet's routing protocol, the Border Gateway Protocol or BGP, naturally delivers each user to the closest one. That is the "closest server" magic.

At the PoP, the edge server checks its cache. On a **hit**, the file is already there and fresh, so it is served in roughly 10 to 30 milliseconds. The request never touches your origin at all.

On a **miss**, the edge has to fetch the file from your origin. Often it doesn't go straight there. It goes through an **origin shield**, a chosen mid-tier cache between all the edges and your origin. If fifty edge PoPs all miss on the same file at the same moment, the shield collapses those fifty misses into roughly one origin fetch. This is the same defence against a cache stampede you see in `../caching.md`, just at a different tier. The edge then stores the file according to your caching rules and serves it.

Here is that flow as a small sketch.

```
User → DNS/anycast routes to nearest PoP → edge cache
  HIT  → served in ~10–30ms (never touches you)
  MISS → edge fetches from origin (possibly via a shield/regional tier), caches per policy, serves
```

The first line is routing to the nearest PoP, the second is the fast path, and the third is the miss path through the shield.

Even for requests that can't be cached at all, the CDN still helps. The user's TCP and TLS handshakes finish at the nearby edge, which is cheap because it's close. The edge then talks to your origin over warm, tuned, long-haul connections that are already open. This is called dynamic acceleration.

*Pause here: if the CDN serves a cached file, how does it know when that copy is stale?*

It doesn't guess. You tell it, through response headers, and that contract is the heart of the whole topic.

## The mental model

Think of a big publishing house with one central warehouse, and bookshops in every neighbourhood.

The central warehouse is your origin. The neighbourhood bookshops are the PoPs. When a reader asks for a popular book, the local shop usually has it on the shelf, which is a cache hit. When it doesn't, the shop orders it. But instead of every shop calling the central warehouse, they all order from a regional depot, and that regional depot is the origin shield. The label on each book saying "sell until this date, then check for a new edition" is the Cache-Control header. A new edition with a new ISBN is a fingerprinted URL: nobody confuses it with the old one, so old copies left on shelves don't matter.

Edge compute is the clerk doing small jobs on the spot, like checking a membership card, without phoning head office.

Where the analogy breaks: a real bookshop can't accidentally hand you someone else's diary. A CDN can, if you label a private response wrongly. That is the classic CDN incident, coming up below.

## The types, from simple to deep

### Cache-Control: the contract you write

The simplest lever is the Cache-Control header. It tells browsers and CDNs how long they may keep a response, and who may keep it. Here are the three settings you'll use most.

```
Cache-Control: public, max-age=31536000, immutable      # fingerprinted assets
Cache-Control: public, max-age=0, s-maxage=300,
               stale-while-revalidate=600               # HTML/API edge caching
Cache-Control: private, no-store                        # per-user/sensitive
```

The first line is for fingerprinted assets: anyone may cache it for a year, and it will never change. The second is for HTML or API responses: browsers must not reuse it, but the CDN may keep it for 300 seconds, and may keep serving it stale for another 600 seconds while it refreshes. The third is for per-user or sensitive data: nobody shared may store it.

A few directives are worth knowing by name. `s-maxage` is the time to live, or TTL, for shared caches like a CDN, separate from the browser's `max-age`. That lets you cache hard at the edge and keep browser caching short. **`stale-while-revalidate`** means serve the stale copy instantly and refresh it in the background. For most content it is the best trade between latency and freshness. Its cousin `stale-if-error` says a stale copy beats a 500 error while your origin is down, which is free resilience. Finally, `ETag` and `Last-Modified` enable revalidation: the cache asks "is this still fresh?", and the origin can answer `304 Not Modified`. That costs a round trip but no bytes.

### The fingerprinting pattern

This is how you solve invalidation without purging. Your build tool emits a file like `app.3f9a2c.js`, where the middle part is a hash of the content. Change the content and you get a new URL, so the old cached entries simply become irrelevant. Assets get a one-year max-age with `immutable`. The small HTML page that references them gets a short TTL, so it picks up the new names quickly. **Versioned URLs beat purging.** Purge APIs, including tag-based purge, are your fallback for emergencies, not the strategy.

### Cache keys and Vary

The cache key is what the CDN uses to decide whether two requests are "the same". By default it's roughly the URL. The `Vary` header adds request headers to that key. `Vary: Accept-Encoding` is fine, because there are only a few encodings. `Vary: Cookie` gives you a hit rate of zero, because every user's cookie is different. Also normalise or strip query parameters that don't change the response, such as `utm_*` tracking tags, or every marketing link becomes its own miss.

Now the classic CDN incident. Imagine it's 2 a.m. after a deploy, and support tickets start arriving: users are seeing someone else's name and order history. Someone cached a response that varied by user but forgot to mark it `private`. The CDN stored the first user's page and served it to everyone after. The rule that prevents this: **any authenticated response defaults to `private, no-store` until proven safe.**

### Caching dynamic content

One step deeper, you can cache API responses at the edge too. Endpoints that are public, read-heavy and tolerant of staleness, like product listings or feeds, can use an `s-maxage` of 30 to 300 seconds plus stale-while-revalidate, and that can offload most of their read traffic. Per-user responses, don't. You could key the cache by the auth token, but it's rarely worth it.

For pages that are mostly shared with a small personal part, use partial caching. Edge Side Includes, or ESI, lets you cache the page shell for a long time and fetch the personalised fragment separately. In practice this is often just client-side JavaScript making one small API call.

### Edge compute

Edge compute means running your own code at the PoP. The main platforms are Cloudflare Workers, which use V8 isolates and so start in close to zero milliseconds, Lambda@Edge, and Fastly Compute.

Good jobs for the edge are small and data-light. A/B test bucketing and routing. Verifying auth tokens, so a bad JSON Web Token, or JWT, is rejected before it crosses an ocean. Redirects, URL rewrites and header changes. Geo-personalising cached content. And edge-rendered framework features like Next.js middleware.

*Pause here: why not move your whole API to the edge?*

Because of the constraints. Edge runtimes have tight CPU, memory and time budgets, and more importantly, **your data isn't there**. An edge function in Singapore that calls your Postgres in Mumbai re-pays exactly the latency it was meant to save. Edge key-value stores exist, but they are eventually consistent; see `consistency_models.md`. So keep edge logic light on data.

### Operational notes

The deepest layer is running a CDN safely in production.

Protect the origin. Accept traffic only from the CDN's IP ranges, or require a signed header that only the CDN adds. Otherwise attackers go around the CDN and skip its DDoS absorption, its Web Application Firewall or WAF, and its rate limiting. The CDN is a security layer too; see `../security/infrastructure_security.md`.

For private media, like paid videos, use **signed URLs or signed cookies**. The content stays cacheable at the CDN, yet access is controlled and expires.

Watch your **cache hit ratio** per content type. A sudden drop usually means one of two things: a deploy bug that changed keys or headers, or an attack that busts the cache with random query parameters.

And video is the textbook CDN workload. Streaming formats like HLS and DASH chop video into small segment files, which are perfect for caching at the edge.

## Related
- `../caching.md` (same theory, different tier), `../requests/connection_management.md` (why edge TLS termination wins), `../resilience/multi_region_dr.md`
