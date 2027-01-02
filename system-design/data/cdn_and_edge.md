# Content Delivery Networks and Edge Computing

## In one breath

Data takes time to travel, and faster code cannot shorten the distance. A content delivery network keeps copies near users, so most requests never travel to your servers. Edge computing goes further and runs a little code there too.

## The problem it solves

Your servers are on the east coast of the United States. Your user is in Bangalore. A single round trip takes somewhere around two hundred milliseconds, and opening a secure connection needs more than one. A page with many files makes the delay obvious.

Then your product is mentioned somewhere popular. The same image is requested a million times, and your server sends it a million times.

You meet this with websites, application downloads, video, public interfaces that are read heavily and protection against floods of traffic.

## Building the picture

Start with every user fetching from your one server, called the origin.

Put a cache in a city near the user. The first person there asks for a picture. The cache does not have it, fetches it from the origin and keeps it. The next person gets it from nearby. A provider with hundreds of such locations is a content delivery network, and each location is a point of presence.

How does a user reach the nearest one? Commonly many locations announce the same network address, and internet routing carries each user to a close one. This is called anycast. Some providers use the domain name system to answer with a nearby address instead.

Now, how long may the cache keep something? You tell it, with headers on the response. An hour, a year, never.

That raises the next problem. You fix a bug in your script, but caches hold the old one for a year. The clean answer is to change the address. Include a fingerprint of the content in the file name. New content means a new name, and the old copy no longer matters.

Next, danger. A page containing one user's details gets cached and served to another. So anything personal must be marked as not to be shared.

Even things you never cache benefit. The user's secure connection ends nearby, and the location reaches your origin over a connection it already holds open.

Follow one picture with numbers. A user in Bangalore asks for it. The nearby location does not have it and fetches it from your origin across the world, so this first user waits perhaps half a second. The location keeps it. The next user in the city gets it in a few tens of milliseconds, and your server does no work. If a million people in that city view it while it stays cached, your origin may have served it only a handful of times.

A user in London is served by a different location, which makes its own first fetch unless a shield tier already holds the picture.

## The mental model

Think of a newspaper printed centrally and sold at local stalls.

Readers buy from the stall on their corner. The stall gets one bundle from the press, not one copy per reader. A stall that sells out, or has yesterday's paper, fetches again. A dated edition is never confused with an old one, because the date is on it.

Your bank statement is not sold at the stall.

The picture breaks in one way. A stall is stocked in advance, and a cache usually fills only when the first person asks.

The takeaway line is this. Cache what is the same for everyone, name it by its version and never share what is personal.

## The types, going deeper

### The request path

A hit is served from the location. A miss goes back to the origin. Many providers add a middle tier, called an origin shield, so that misses from many locations collapse into one request to you.

**When to pick a shield.** Global traffic and an origin that is sensitive to load.

**What it costs.** One more hop on a miss.

**How it fails.** A popular item expires everywhere together and the origin receives a burst. The shield, and combining simultaneous requests, soften it.

### Telling caches what to do

```
Cache-Control: public, max-age=31536000, immutable
Cache-Control: public, max-age=0, s-maxage=300, stale-while-revalidate=600
Cache-Control: private, no-store
```

The first is for fingerprinted files: any cache may keep it for a year. The second tells browsers to check each time, lets shared caches keep it five minutes, and then serve the old copy for up to ten more while fetching a fresh one. The third forbids keeping it.

The setting max age applies to all caches. The setting s maxage overrides it for shared ones. The words can mislead: "no cache" allows storing but requires checking before reuse, and "no store" forbids storing.

Serving a stale copy while refreshing gives fast responses and reasonable freshness. A related setting allows serving a stale copy if the origin returns errors, which is cheap resilience where your provider supports it.

### Revalidation

The origin can attach a version label to a response, called an entity tag. Later the cache asks, "I have version this. Still good?" If so, the origin replies with status 304 and no body.

**What it costs.** A round trip, but very little data.

**How it fails.** Different servers produce different labels for the same file, so every check misses.

### Invalidation

Fingerprinted names are the strategy. Cache the assets for a year and the small page that refers to them only briefly. Purging, which tells the network to forget something, is for emergencies.

**How it fails.** A deployment removes old files while pages in some browsers still ask for them. Keep previous versions for a while.

### Cache keys

The key decides what counts as the same request, and is roughly the address. Marketing parameters on a link make every link a separate miss, so ignore the ones that do not change the content.

The Vary header splits the cache by a request header. Varying on encoding is normal. Varying on cookies makes almost every request unique, and the hit rate collapses.

**How it fails.** Two ways. The key is too wide, so nothing hits. Or it is too narrow, ignoring something that changes the response, such as language or login, and people get the wrong version.

### The dangerous mistake

A response that differs per user is cached publicly. Now users see each other's names or orders. Treat every authenticated response as private until you have proved otherwise, and be careful with rules at the network that override your headers. A request for an address made to look like a static file has tricked caches into storing private pages.

### Caching dynamic content

Public, read heavy data that may be slightly old, such as a product list, can be cached for tens of seconds. Even one second helps under heavy load. For personalised pages, cache the shared shell and fetch the personal part separately.

Pause here. A popular public endpoint receives ten thousand requests a second and you cache it for ten seconds. How many reach the origin? With a shield that combines requests, roughly one every ten seconds. Without one, each location fetches its own, so perhaps hundreds.

### Private files and video

A signed link or cookie lets the network serve a private file only to those holding it, until it expires. Video is cut into short segments that cache very well, with the player choosing a quality level to suit the connection.

**How it fails.** A signed link is shared and works for anyone until it expires. Keep lifetimes short.

### Edge computing

Small functions run at the locations. Good uses are rejecting a bad token before it crosses an ocean, redirects, adjusting headers, choosing a variant for an experiment and tailoring by country.

**When to pick it.** Logic that needs only the request and a little configuration.

**What it costs.** Tight limits on time and memory, and another place where behaviour lives.

**How it fails.** The function calls your database far away, possibly several times, which is slower than running at the origin. Data near the edge is often only eventually consistent, so do not use it where stale answers matter.

### Protecting the origin

If attackers can reach your server directly, they bypass the network's filtering and rate limits. Allow traffic only from the provider, or require a secret header or a private tunnel.

### What it costs and what it saves

A delivery network charges for data sent and requests served. It usually lowers your own bandwidth and compute bills, and protects you in a sudden rush. But large downloads can make it a major cost item, so watch which files dominate. Compressing text and using modern image formats reduce both time and money.

Some responses are cached by default based on file type, and rules differ between providers. Do not assume. Send explicit headers, then check the response headers your provider adds to see whether it was a hit or a miss.

### Rolling back

With fingerprinted names, going back to an older release is simple: publish the old page, which refers to the old files, still present. With fixed names and purging, rollback means purging again and hoping browsers notice. This is another reason to prefer new names over overwriting.

### Several regions

A delivery network is not the same as running your application in several regions. It moves copies of responses near users, but writes and uncached reads still go to one origin. If those must be fast everywhere, you need multiple regions and a plan for their data, which is a much harder problem.

Errors can be cached too. A brief failure that returns "not found" may be remembered and served for minutes. Give error responses a very short lifetime, and check what your provider does by default.

## In the real world

The Mozilla developer guide on caching separates private caches, such as a browser, from shared ones, such as a proxy or delivery network. It recommends changing the address when content changes and caching such files for a year, and it advises marking personalised responses as private.

Follow one page load. A user opens your shop. The page itself is fetched from the origin, through the nearby location. The script, styles and pictures have fingerprinted names and come from the local cache. The product list was cached a few seconds ago, so it comes from there too. Only the cart, which is personal, travels the whole way.

## Questions to sit with

One. You deployed a fix but users still run the old script.

Answer: The file name did not change and the old copy is still cached. Purge now, then adopt fingerprinted names.

Two. A user reports seeing someone else's account.

Answer: Treat it as a security incident. Purge, mark those responses private and no store, and find the rule or header that allowed shared caching.

Three. The hit rate dropped from ninety percent to forty after a release.

Answer: Check what changed in headers and keys: a new cookie, a Vary header or unique query parameters. Also consider someone deliberately adding random parameters.

Four. Is a delivery network useless for an interface that cannot be cached?

Answer: No. Connections end nearby, the long haul reuses connections, and the network can filter attacks.

Five. An edge function made your site slower.

Answer: It probably calls a distant service before responding. Keep edge logic free of remote calls, or move it back.

Six. Prices must be correct at checkout but product pages are cached.

Answer: Slight staleness on the listing is acceptable. Check the price again at checkout from the source, and say so.

Seven. The origin falls over each time a big item expires.

Answer: Use a shield, serve stale while refreshing and combine simultaneous misses.

## Where people get confused

A delivery network is not only for images. It can cache interface responses and absorb attacks.

Purging is not instant everywhere, and it cannot remove a copy already sitting in a user's browser. That is why a long browser lifetime on a fixed address is risky.

And a cache hit ratio alone can mislead. Look at how much data and how many expensive requests still reach the origin.

## Practice

**Task one, twenty minutes.** Open the developer tools on a site you use and read the cache headers of five files. **Pass:** you say for each who may keep it and for how long. **Fail:** you cannot explain one.

**Task two, thirty minutes.** Write headers for a fingerprinted script, a home page, a product list and an account page. **Pass:** the account page can never be shared. **Fail:** one header for all.

**Task three, out loud, five minutes.** Explain why versioned addresses beat purging. **Pass:** you mention browser caches and rollback. **Fail:** you say only that it is easier.

## Related docs

- [Caching](../caching.md)
- [Connection management](../requests/connection_management.md)
- [Infrastructure security](../security/infrastructure_security.md)
- [Multi region and disaster recovery](../resilience/multi_region_dr.md)
- [Consistency models](consistency_models.md)

## Sources

- [HTTP caching, Mozilla developer documentation](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Caching)
