# Productionizing an Application: The Complete Checklist

Getting from "it works on my machine" to "it runs reliably for strangers at 3 a.m." is a longer journey than building the feature itself.

## In plain words

Productionizing means taking code that works and making it safe to run for real users, all day, every day, when you're not watching. It covers how the app gets its settings, how you see what it's doing, how it survives failures, how it keeps attackers out, how you ship new versions without breaking things, and how you find out when something's wrong. None of it is the feature. All of it is the difference between a demo and a product. You don't need to master every piece, but you do need to know every category exists.

## Why it matters: the problem

Picture a FastAPI service that runs a LangGraph agent. On your laptop it's perfect. You deploy it, and over the first month, this happens.

On day two, the database password turns out to be hardcoded, and someone pushes it to a public fork. On day five, the LLM provider gets slow, your service has no timeouts, every worker ends up waiting on that provider, and the whole API stops responding, including the health page. On day nine, a deploy drops a few hundred in-flight requests because the app doesn't handle shutdown. On day fifteen, a customer is charged twice because their phone retried a payment request. On day twenty, someone asks "when did errors start?", and nobody can answer, because the logs are plain text on a pod that's already been replaced.

Each of those is a section of this doc. They're all common, all preventable, and almost none of them show up in local testing. That's why this checklist is where senior engineers earn their keep, and why interviewers ask "how would you take this to production?"

## How it works

Let's follow one request through a production-ready version of that service, and notice how many sections of the checklist it touches.

**Startup.** Before the pod takes any traffic, a Kubernetes Job has already run the database migrations. The app reads its settings from environment variables and validates them; if the LLM API key is missing, it crashes immediately with a clear message instead of failing on the first request. Only when it can reach Postgres and Redis does its readiness check pass, and only then does the load balancer start sending it traffic.

**The request arrives.** At the edge, the gateway gives the request a unique request ID. The rate limiter checks this user hasn't exceeded their quota. The app authenticates the token, then checks that this user is allowed to touch this specific agent. Pydantic validates the body.

**The work.** The handler reads from Postgres through a connection pool, with a timeout on the query. It calls the LLM with a timeout and a limited retry with backoff. Because a full agent run takes thirty seconds, it doesn't do it inline: it writes the job and an event to the database in one transaction, returns `202 Accepted` with a status URL, and a background worker picks the job up.

**While all that happens**, every log line is structured JSON carrying the request ID. Metrics record the request rate, errors and latency. A distributed trace shows time spent in Postgres, Redis and the LLM call. If an exception escapes, Sentry records it, tagged with the release.

**Later that day**, a new version rolls out. The old pod gets a shutdown signal, stops taking new requests, finishes the ones in flight, closes its pools and exits. If the error rate climbs after the deploy, an alert pages someone, who follows the runbook and rolls back with one command.

*Pause here: in that walkthrough, which single missing piece would have taken the whole service down when the LLM got slow?*

The timeout on the LLM call. Without it, every worker waits forever, the pool is exhausted, and even healthy endpoints stop responding. That's why "timeouts on everything" ranks so high in the priority list at the end.

## The mental model

Think of the difference between cooking dinner for friends at home and running a restaurant.

At home, the recipe lives in your head, you taste as you go, and if you burn something you order pizza. A restaurant needs written recipes that any cook can follow, which is **configuration** kept outside your head. It needs thermometers in every fridge, which is **metrics**, and a ticket system that tracks every order, which is **logs and traces**. It needs a plan for when a supplier doesn't deliver, which is **resilience**. It needs locks on the stockroom and the till, which is **security**. It needs a printed menu customers can rely on, which is the **API contract**. It needs stock rotation and a record of what's in the freezer, which is **data discipline**. It needs prep cooks who handle slow jobs in the back so the line keeps moving, which is **background work**. It needs a test run before opening night, which is **load testing**, and a head chef who checks each plate before it leaves the kitchen, which is **CI**. And it needs a fire alarm that wakes someone up, plus a written procedure for what to do, which is **alerting and runbooks**.

Where the analogy breaks: when a restaurant fails, everyone sees the smoke. Software usually fails silently, at 3 a.m., while you sleep. And restaurant customers are mostly friendly, while some of your "customers" are scripts actively trying to break in. That's why so much of production readiness is about seeing and defending.

## The checklist, layer by layer

The sections run roughly in the order of a request's life and then the app's operational life. Treat this as a checklist and a map. Each section is a rabbit hole of its own, but knowing the categories is what separates a demo from a product.

### 1. Configuration and secrets

In plain words: settings live outside the code, and secrets never live in git.

The 12-Factor App approach says every environment-specific value, like database URLs, API keys and feature flags, comes from **environment variables**, never hardcoded and never committed. In FastAPI, Pydantic's `BaseSettings` reads and types them for you.

**One build, many environments.** The same Docker image runs in dev, staging and prod, and only the config differs. If you rebuild for each environment, you're testing a different artifact from the one you ship.

For secrets, environment variables are the minimum. The better option is a secrets manager, like AWS Secrets Manager, HashiCorp Vault, or Kubernetes Secrets with the external-secrets-operator, with rotation. Never log secrets, and scrub them from error reports.

Feature flags decouple deploying from releasing. You ship code dark, turn it on gradually, and have a kill switch when things break.

Finally, validate config at startup. Fail fast with a clear error if a required variable is missing, not twenty minutes later on the first request that needs it.

### 2. Observability: the big three, plus one

In plain words: you can't fix what you can't see. This is the single biggest gap between hobby code and production code.

**Logging.** Use **structured logs**, meaning JSON that machines can parse and query, for example `{"level": "error", "trace_id": "...", "user_id": "...", "msg": "..."}`. Generate a correlation ID, also called a request ID, at the edge, and pass it through every log line and every downstream call; without it, debugging a flow across services is archaeology. Use log levels correctly: DEBUG is off in prod, INFO is for state changes, WARNING is for anomalies you handled, and ERROR is for things a human needs to look at. Don't log every request at INFO, because that's what access logs and metrics are for. Never log passwords, tokens, full card numbers, or more personally identifiable information, or PII, than necessary, which the European Union's General Data Protection Regulation, or GDPR, cares about. And centralize: the app writes to standard output, a collector like Fluent Bit ships the logs, and a backend like Loki, the ELK stack or CloudWatch stores them. SSH-ing into boxes and grepping doesn't scale past one server.

**Metrics.** For every service, use the **RED method**: Rate, meaning requests per second; Errors, meaning the error rate; and Duration, meaning latency histograms. For latency, track percentiles: p50, the median; p95; and especially p99, the latency the slowest one percent of requests see. Never track only the average, because averages hide the pain. For resources like CPU, memory, disk and connection pools, use the **USE method**: Utilization, Saturation and Errors. Also track business metrics like signups, orders and payments, which are often the first signal that something technical broke. The usual stack is Prometheus and Grafana, or OpenTelemetry metrics sent to any backend.

**Tracing.** Distributed tracing with OpenTelemetry follows one request across services and shows where the time went. It's essential once you have more than one service or any asynchronous hop. Auto-instrument FastAPI, SQLAlchemy, Redis and httpx with OpenTelemetry's instrumentation libraries, and export to Jaeger, Tempo or a vendor.

**Error tracking.** Sentry, or something like it, groups exceptions with stack traces, tags them by release, and alerts. Logs tell you that *something* happened. Sentry tells you *what, how often, and since which deploy*.

### 3. Health, lifecycle and deployability

In plain words: the platform needs to know when your app is alive, when it's ready, and how to stop it politely.

There are two kinds of health endpoint. `/health/live` is **liveness**: "is the process running?" If it fails, Kubernetes restarts the pod. `/health/ready` is **readiness**: "can I serve traffic?" It checks database and cache connectivity, and if it fails, the pod is taken out of the load balancer but not restarted.

*Pause here: what goes wrong if you put the database check in the liveness probe instead?*

When the database has a blip, every pod's liveness check fails, so Kubernetes restarts every pod at once. They come back, the database is still down, and they're restarted again. You've turned a database outage into a restart loop across the whole service. Confusing the two probes is exactly how that happens.

**Graceful shutdown.** When the app receives the termination signal, SIGTERM, it stops accepting new requests, finishes the ones in flight within a deadline, closes database pools, and then exits. Otherwise every deploy drops requests.

**Startup order.** Run migrations *before* the app starts, using a Kubernetes Job or an init container. Validate config. Warm critical caches if you need to.

**Zero-downtime deploys** use rolling updates, the Kubernetes default, or blue-green or canary releases. They need three things working: readiness probes, graceful shutdown, and **backwards-compatible changes**, covered under migrations in section 7.

**Statelessness.** Keep no session data, uploads or locks on local disk or in memory. State lives in the database, Redis or object storage. This is what makes horizontal scaling and rolling deploys possible at all.

### 4. Reliability and resilience patterns

In plain words: everything fails, so production code assumes it will.

**Timeouts on everything.** Every database query, HTTP call, Redis operation and queue publish. A missing timeout means one slow dependency exhausts your worker pool and takes the whole service down. This is the number one unforced error.

**Retries, but carefully.** Only retry operations that are **idempotent**, meaning safe to repeat, and only on **transient** errors, like timeouts and 503s, never on 400s. Use **exponential backoff with jitter**: wait longer after each failure, with a random wobble, because synchronized retries are a self-inflicted denial-of-service attack. And cap retries with a retry budget, because retries multiply load exactly when the system is weakest.

**Circuit breakers.** After a set number of consecutive failures to a dependency, stop calling it for a cooldown period, fail fast instead, and probe now and then to see if it's back. That prevents one failure cascading into many.

**Idempotency keys.** For any mutating endpoint a client might retry, and payments above all, accept an `Idempotency-Key` header and deduplicate on the server. "Charged twice" is the kind of bug that has people updating their resumes.

**Graceful degradation.** Decide what happens when each dependency is down. If the recommendations service is dead, show defaults rather than a 500. If the cache is down, be slower, not broken.

**Bulkheads.** Isolate resource pools, with separate connection pools or thread pools per dependency, so one failing dependency can't starve the others. The name comes from the walls between compartments in a ship.

**Backpressure and load shedding.** Use bounded queues, and return `429 Too Many Requests` when overloaded. Rejecting some traffic beats collapsing under all of it.

**Dead letter queues, or DLQs.** Messages that keep failing go to a separate queue for inspection, instead of poisoning the main queue with endless retries.

### 5. Security

In plain words: know who's calling, check what they're allowed to do every time, and assume every input is hostile.

**Authentication versus authorization.** Authentication, or AuthN, proves identity, with JWTs, OAuth2 or sessions. Authorization, or AuthZ, checks *every* action on the server: "is user X allowed to touch resource Y?" The missing check is called Broken Object Level Authorization, or BOLA, also known as Insecure Direct Object Reference, or IDOR, and it's number one on the OWASP API Security Top 10.

**JWT hygiene.** A JSON Web Token, or JWT, should be a short-lived access token paired with a refresh token. Validate the signature, *and* the expiry, *and* the audience, and have a plan for revoking tokens.

**Validate input at the boundary.** Use Pydantic models with strict types, length limits and enum constraints. Validate, don't sanitize: reject bad input rather than trying to clean it.

**The classic injuries.** SQL injection: use parameterized queries or the ORM, never f-strings into SQL. Cross-Site Scripting, or XSS: escape output. Cross-Site Request Forgery, or CSRF: use tokens with cookie-based auth. Server-Side Request Forgery, or SSRF: never fetch a URL a user gave you without an allowlist.

**Rate limiting** per user or per IP, at the gateway or in Redis with a sliding window. It protects against abuse, brute force, and accidental retry storms from your own clients.

**Transport security.** TLS everywhere; HTTP Strict Transport Security, or HSTS; cookies marked secure and httponly; and sane Cross-Origin Resource Sharing, or CORS, settings, which means never `*` together with credentials.

**Security headers.** Content Security Policy, or CSP; X-Content-Type-Options; and X-Frame-Options. One update: X-Frame-Options is now considered legacy, and CSP's `frame-ancestors` directive does the same job, though many sites still send both for older browsers.

**Dependency scanning** with `pip-audit`, Dependabot or Trivy in CI. Most breaches come through known vulnerabilities, published as CVEs, in your dependencies, not through novel attacks.

**Least privilege.** The app's database user can't drop tables. The pod's cloud role can only touch its own bucket. Nothing runs as root in containers.

**Audit logging.** Record who did what, and when, for sensitive operations. Keep it immutable and separate from app logs.

### 6. API design and contracts

In plain words: an API is a promise, and changing a promise is expensive.

Decide your **versioning strategy**, like `/v1/`, *before* the first external consumer exists, because you can't add it gracefully later.

Use a **consistent error shape**, for example `{"error": {"code": "...", "message": "...", "trace_id": "..."}}`, and never leak stack traces or internal details to clients.

Use **correct status codes**: 400, 401, 403, 404, 409, 422, 429, 500 and 503 all mean different things, and clients, including their retry logic, behave based on them. In brief: 400 is a bad request, 401 is not authenticated, 403 is authenticated but not allowed, 404 is not found, 409 is a conflict, 422 is a validation failure, 429 is too many requests, 500 is a server bug, and 503 is temporarily unavailable.

Put **pagination on every list endpoint** from day one. Cursor-based pagination beats offset-based for large or changing datasets. An unbounded list is a time bomb.

**Documentation** comes from the OpenAPI spec, which FastAPI generates for free; keep it accurate with response models and examples. And have a **deprecation policy** that tells consumers an endpoint is going away, through headers, a changelog and a timeline.

### 7. Data layer discipline

In plain words: the database outlives every version of your code, so treat changes to it with the most care.

**Migrations as code**, with Alembic: versioned, reviewed, and run automatically in the deploy pipeline. *Never* hand-run SQL in prod.

**Backwards-compatible migrations** make zero-downtime deploys possible, because during a rollout the old code runs against the new schema. The pattern is called **expand, migrate, contract**. Add a nullable column. Deploy code that writes to both the old and new columns. Backfill the old rows. Deploy code that reads from the new column. Then drop the old one. Never rename or drop in one step.

*Pause here: why can't you just rename a column in one migration?*

Because during a rolling deploy, old pods are still running and still querying the old column name. The moment the rename lands, every old pod starts failing until it's replaced.

**Connection pooling** must be sized on purpose: pool size times workers times pods has to stay below the database's `max_connections`, with headroom. With SQLAlchemy, count `max_overflow` as part of each pool too. Add PgBouncer when the pod count grows.

**Backups that are tested.** An untested backup is a hope, not a backup. Automate restore drills. Know your **Recovery Point Objective, or RPO**, which is how much data you can afford to lose, and your **Recovery Time Objective, or RTO**, which is how long recovery may take.

**N+1 queries** are the classic ORM performance killer: one query for a list, then one more query per item. Eager-load with `selectinload`, and watch query counts in your traces.

**Indexes** belong on every column in the WHERE, JOIN or ORDER BY of a hot query, and `EXPLAIN ANALYZE` is your friend. But every index taxes writes, so don't index on speculation.

Decide **soft deletes versus hard deletes** for each entity, with GDPR erasure requirements in mind. And set a **data retention policy**, because logs, events and audit tables grow forever otherwise. Partitioning by date makes dropping old data trivial.

### 8. Async and background work

In plain words: slow work goes to the back of the kitchen, so the front stays fast.

**Never do slow work in the request path.** Emails, PDFs, video processing and third-party syncs go on a queue, using Celery, ARQ or an SQS consumer, and the endpoint returns `202 Accepted` with a way to check status.

**At-least-once delivery is the default**, so consumers must be **idempotent**: processing the same message twice must be safe.

**The outbox pattern** solves the dual-write problem, which is how to update the database and publish an event without one succeeding while the other fails. You write the event into an outbox table in the same transaction as the data, and a separate relay publishes it.

**Scheduled jobs** need distributed locking, with a Redis lock or a Kubernetes CronJob with a concurrency policy, so two replicas don't both run the nightly job.

**Monitor queue depth and consumer lag.** A silently growing queue is an outage in progress.

### 9. Performance and scaling

In plain words: find your limits on purpose, before your users find them for you.

**Load test before launch**, with k6 or Locust. Find the breaking point deliberately, in staging, rather than by surprise in prod. Test realistic scenarios, not just one endpoint.

**Know your numbers**: expected requests per second, the p99 latency target, payload sizes. "Fast" isn't a requirement; "p99 under 300 milliseconds at 500 requests per second" is.

**Be ready to scale horizontally**: stateless services, from section 3, plus the Horizontal Pod Autoscaler, or HPA, driven by CPU, memory or custom metrics like queue depth or request rate.

**Caching** is covered in `caching.md`, but measure before caching; premature caching adds invalidation bugs for no win.

Use a **CDN for static assets**, compress responses with gzip or Brotli, and reuse connections for outbound calls with HTTP keep-alive.

**Profile before optimizing**: py-spy for CPU, tracing for time spent waiting on input and output. Optimizing the wrong thing is the most common kind of performance work.

### 10. CI/CD and release engineering

In plain words: every change goes through the same automatic checks, and every release can be undone.

**Continuous Integration, or CI, on every commit**: lint with ruff, type-check with mypy, run tests, run a security scan, build the image. A green pipeline means a deployable artifact.

**The testing pyramid**: many fast unit tests, fewer integration tests against real Postgres and Redis using testcontainers, and a handful of end-to-end smoke tests. Test the failure paths too. What your service does when the database is down is *behavior you shipped*, whether you tested it or not.

**Immutable, tagged images.** Deploy `myapp:sha-abc123`, never `:latest`. You must know exactly what's running and be able to redeploy it.

**Rollback in one command, rehearsed.** The deploy isn't done when the pipeline is green; it's done when you know you can undo it.

**Small, frequent deploys** beat big-bang releases: a smaller blast radius, and easier bisection when something breaks.

**Post-deploy verification**: automated smoke tests, plus watching error rate and latency dashboards for the first few minutes, or automated canary analysis.

### 11. Alerting and incident response

In plain words: wake people up only for things users can feel, and give them a written plan when you do.

**Alert on symptoms, not causes.** Page on "error rate above 2 percent" and "p99 above one second", which is user pain, not on "CPU above 80 percent", which may be perfectly fine. Cause-based signals belong on dashboards, not pagers.

*Pause here: CPU is at 95 percent, but error rate and latency are normal. Should someone be woken up?*

No. Users aren't hurting, so it's a dashboard item for the morning. If CPU actually starts hurting users, the symptom alerts on errors and latency will fire.

**Every alert must be actionable.** An alert nobody acts on trains people to ignore alerts, and alert fatigue is how real incidents get missed.

**Service Level Objectives and error budgets.** An SLO is a target reliability, for example a 99.9 percent success rate. The error budget is the remaining 0.1 percent, and you alert on how fast you're burning it. This turns "is it reliable enough?" into a number.

**Runbooks.** For each alert, a doc that says what it means, how to diagnose it, and how to mitigate it. The 3 a.m. version of you is much less sharp than the 2 p.m. version.

**Blameless postmortems** for real incidents: a timeline, the root causes and the action items. The goal is a system that can't fail the same way twice.

Imagine it's 3 a.m. and your phone goes off: "p99 above one second for ten minutes." You open the runbook, which tells you to check the trace dashboard. Traces show every slow request waiting on the LLM provider. The runbook says to flip the feature flag that switches to the fallback model. Latency recovers, and you go back to sleep. That's sections 2, 4, 11 and 1 working together.

### 12. Containerization and runtime hygiene

In plain words: small, locked-down containers, with clear resource budgets.

**Small, secure images**: multi-stage builds, slim base images, a non-root user, a `.dockerignore`, and pinned dependency versions using lock files.

**Resource requests and limits** on every pod. Without requests, scheduling is a lottery. Without limits, one leaky service runs out of memory, which the kernel calls OOM, and takes its neighbors down with it.

**The right worker model.** On Kubernetes, one worker process per pod plus the HPA scales more cleanly than many workers per pod, because the scheduler can see each unit and you scale in finer steps.

**Log to standard output and standard error.** The platform collects; the app never manages log files.

**Time in UTC everywhere**, and convert to a time zone only for display.

### 13. The often-forgotten

In plain words: the things nobody asks about until they become a problem.

**Cost awareness.** Tag resources, set billing alerts, and right-size instances. Unbounded log retention and forgotten dev environments are classic money leaks.

**Compliance and privacy.** What personal data do you store, where, why and for how long, and can you delete it on request, as GDPR and India's Digital Personal Data Protection Act, or DPDP, require? Answer *before* launch.

**Documentation**: an architecture overview, Architecture Decision Records, or ADRs, that say *why* you chose X, an onboarding guide, and runbooks. Someone who didn't write the system must be able to operate it.

**Dependency ownership.** For every third-party API you call, know its rate limits, its SLA, how it fails, and your fallback.

**An inventory of single points of failure.** Walk the architecture and ask, for each component, "what if this exact box, service or availability zone dies?" Run anything stateful across multiple availability zones.

**Chaos-lite.** You don't need Netflix's Chaos Monkey, but killing a pod in staging and watching what happens is free and eye-opening.

## Opinions worth having: the priority order

Not everything above is day-one work. If you're starting from zero, here's a sane order.

1. Config from the environment, and secrets out of git. It takes about an hour and prevents catastrophe.
2. Structured logging plus error tracking with Sentry, because you're blind without them.
3. Health checks plus graceful shutdown, which make deploys safe.
4. Timeouts on all input and output, which prevents the most common cascading failure.
5. Migrations in the pipeline, plus tested backups, which protect the data.
6. Metrics, dashboards, and two or three symptom alerts, on error rate and latency.
7. CI with tests, plus a one-command rollback.
8. Rate limiting, input validation, and authorization checks on every endpoint.
9. Tracing, once you have more than one service or debugging gets hard.
10. Everything else, driven by real incidents and real load.

**The meta-principle:** production readiness isn't a feature you add. It's the assumption that *every* component will fail, *every* deploy might be bad, and *every* input might be hostile, baked into every layer. The checklist above is just that assumption, written out.
