# Stateless Design & Session Externalization

## In plain words

A service is stateless when any copy of it can handle any request, because nothing about a user lives inside one particular copy's memory or disk. The state doesn't vanish. It moves to systems built to hold it, like Redis, S3 or the database. That one property is what lets you add copies, remove copies, deploy and recover from crashes without users noticing.

## Why it matters: the problem

Your FastAPI app keeps logged-in sessions in a Python dictionary, and you run four pods. User X logged in through pod 3, so X's session exists only there. Now the load balancer must send X to pod 3 forever, which is called **sticky sessions**. When pod 3 dies or you deploy, X is logged out mid-checkout. The autoscaler can't safely remove pod 3, and new pods don't help X. Load skews too, because long-lived sticky users pile onto the old pods.

Statelessness turns "which pod?" from a correctness question into a pure load-balancing question. It's the enabling property behind horizontal scaling, rolling deploys, autoscaling and self-healing.

## How it works

Follow the same user with sessions moved to Redis. X logs in. The app creates a random session ID, stores X's session data in Redis under that ID with a time-to-live, and puts only the ID in a cookie. X's next request lands on pod 1. Pod 1 reads the cookie, fetches the session from Redis in under a millisecond, and serves the request. The next request lands on pod 4, which does exactly the same. Then you delete pod 3 during a deploy. X notices nothing, because pod 3 never held anything X needed.

That gives you **the test**: run `kubectl delete pod` on any single pod at random, at any time. If any user notices beyond a possibly retried request, you have hidden state.

## The mental model

Think of a bank with many tellers. In a bad bank, each teller keeps customers' balances in a personal notebook, so you must always queue for the same teller, and if they go home sick your money is unreachable. In a good bank, balances live in the central ledger, and any teller can look you up.

Map it: tellers are pods, the personal notebook is in-process memory, always queuing for the same teller is sticky sessions, the central ledger is Redis or the database, and your account number is the session ID in the cookie. The bank still has state, a lot of it, but it's concentrated in one place engineered to keep it safe.

Where it breaks: a teller's half-finished transaction is state too. If a teller walks off mid-transaction, someone has to finish it. In software, that's in-flight requests, and it's why graceful shutdown matters.

## The types, from simple to deep

### Sticky sessions, and why they're a trap

Sticky sessions mean the load balancer pins a client to one backend, using a cookie or a hash of the client's IP address. They're legitimate as a **transitional crutch** for legacy apps with in-memory sessions, and they're inherent to WebSockets, because an open connection is sticky by nature. As an architecture they give you uneven load, painful deploys, and data loss on failure. Externalize instead.

### Where each kind of state goes

A session dictionary in memory belongs in **Redis**, as a session store with a time-to-live, or in a signed cookie or a JSON Web Token, or JWT, that carries claims on the client side. Uploaded files on local disk belong in **object storage like S3**; local disk is a scratchpad that is wiped when a pod is rescheduled. An in-memory cache used as the source of truth belongs in Redis or Memcached; in-process caching is fine only as a best-effort layer over shared truth.

Locks made with `threading.Lock` assume there is only one process; across replicas you need **distributed locks**, using Redis or Postgres advisory locks (see `../data/consensus_and_coordination.md`). Per-process rate-limit counters become Redis counters (`../requests/rate_limiting.md`). A scheduled job that "runs on the one instance" becomes a job behind a distributed lock, or a Kubernetes CronJob. WebSocket connections are inherently stateful, so they need a pub/sub backplane (`../requests/async_request_patterns.md`). And business data goes in the database, obviously. The point is that nothing else becomes an accidental database.

Quick reference:

| In-process state (bad) | External home (good) |
|---|---|
| Session dict in memory | **Redis** (session store, TTL) or signed cookie/JWT (client-side claims) |
| Uploaded files on local disk | **Object storage (S3)** — local disk is a scratchpad, wiped on reschedule |
| In-memory cache as source of truth | Redis/Memcached (in-process caching is fine ONLY as a best-effort layer over shared truth) |
| Locks via `threading.Lock` across "the" process | **Distributed locks** (Redis/Postgres advisory) — see `../data/consensus_and_coordination.md` |
| Rate-limit counters per process | Redis counters (`../requests/rate_limiting.md`) |
| Scheduled job "runs on the one instance" | Distributed-locked job or K8s CronJob |
| WebSocket connections | Inherently stateful → pub/sub backplane (`../requests/async_request_patterns.md`) |
| Business data | The database, obviously — the point is nothing *else* becomes an accidental database |

*Pause here: your app rate-limits each user to 100 requests a minute with an in-memory counter, and you run five pods. What's the real limit?*

Up to 500, because each pod counts separately and the load balancer spreads the user across all five. That's exactly why counters move to Redis.

### Session strategy one: server-side sessions in Redis

The cookie holds only a random session ID, and all the data lives in Redis with a time-to-live. You get instant revocation, since deleting the key logs the user out, a small cookie, and data that never leaves your infrastructure. The cost is a Redis lookup per request, which is sub-millisecond and cache-friendly, and Redis becomes critical-path, so you run it highly available.

### Session strategy two: client-side state

With JWTs or signed cookies, the claims live in the token itself and the server just verifies the signature, so there's no lookup at all. Servers become perfectly stateless. The trade is that revocation is hard, because a valid token stays valid until it expires, and tokens get large. The full comparison is in `../security/authn_authz.md`, sections 2 and 3.

The common hybrid is a JWT for identity claims plus Redis for heavier session data and revocation lists.

### Subtle statefulness: the ones that sneak in

**Local caches that matter.** A cold pod is a slow pod, so you need readiness and warm-up handling (`horizontal_scaling_autoscaling.md`). Never let correctness depend on a local cache.

**In-flight requests are state.** Graceful shutdown, meaning draining in-flight work when the pod receives SIGTERM, is what makes "kill any pod" true.

**Module-level singletons** that accumulate data, like a metrics dictionary or a dedupe set, are memory leaks and also correctness bugs across replicas, because each replica sees only its own slice.

**Leader-ish behavior**, where one instance runs the nightly job, should be made explicit with leases or locks, not by "we only run one replica."

**Temp files** are fine within a request. Anything needed across requests goes to S3.

Imagine it's 2 a.m. and you scale your agent workers from one replica to three. A dedupe set in module memory was quietly stopping duplicate webhook processing. Now each replica has its own set, and customers get charged three times. That's hidden state surfacing the moment you scale.

*Pause here: is a database a violation of stateless design?*

No. Databases, brokers and stateful stream processors are legitimately stateful, and they get the heavyweight machinery: replication, consensus, Kubernetes StatefulSets and persistent volumes. The principle is really this: **push state down into the few systems engineered for it, and keep the wide compute layer stateless.**

## Related

- `horizontal_scaling_autoscaling.md`, `../security/authn_authz.md`, `../data/consensus_and_coordination.md`
