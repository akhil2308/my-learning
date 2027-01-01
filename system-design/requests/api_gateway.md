# API Gateway & Reverse Proxy Patterns

## In plain words

A reverse proxy is a server that sits in front of your real servers and passes requests on to them. An API gateway is a reverse proxy with extra smarts for APIs, like checking who the caller is and how often they're calling. It becomes the single front door to all your services. The point is to solve shared concerns once, at the door, instead of making every service solve them again.

## Why it matters: the problem

You have eight microservices: orders, users, agents, billing and so on. Without a gateway, each one validates JWTs, rate-limits, sets CORS headers, logs requests, and terminates TLS, the encryption layer of HTTPS. Eight teams write that code eight slightly different ways. One forgets the rate limit. Another logs in a different format, so tracing breaks. A security fix has to ship eight times.

A gateway is the one place to solve these cross-cutting concerns. Practically every production API, from AWS API Gateway in front of Lambdas to Envoy or Kong in front of a Kubernetes cluster, has one.

## How it works

Follow one request to `/api/orders/42`. It arrives at the gateway over HTTPS. The gateway terminates TLS, decrypting once at the edge. It strips any client-supplied identity headers, then validates the JWT. It checks the caller's rate limit. It matches the route, path `/api/orders/*` goes to orders-svc, and maybe sends 5 percent of traffic to version 2 as a canary. It injects a request ID header and starts a trace. It forwards the request with a timeout and a retry policy. When the response comes back, it compresses it, records an access log line and RED metrics, which are Rate, Errors and Duration, and returns it.

The orders service receives a request with a trusted, verified identity header. It never touched a JWT library. But it still does authorization: whether user 7 may see order 42 is a check only the orders service can make.

## The mental model

Think of the front desk of an office building. Every visitor comes through the lobby. The desk checks ID once, hands out a visitor badge, logs who came in, turns away people who've visited too often today, and tells you which floor to go to. The offices upstairs trust the badge and don't re-check ID.

Map it: the lobby is the gateway, checking ID is authentication, the badge is the trusted identity header, the visitor log is access logs and tracing, the turn-away is rate limiting, and the directions are routing. The office still decides whether you may open a particular filing cabinet, which is authorization.

Where it breaks: a front desk doesn't start rewriting your documents. If yours does, it has become the bottleneck for every office's work. That's the "smart pipes" failure below.

## The types, from simple to deep

### Reverse proxy, load balancer, API gateway

A **reverse proxy**, such as Nginx, Envoy or HAProxy, forwards requests, terminates TLS, buffers, caches and compresses. It's generic. A **load balancer** is a reverse proxy whose main job is spreading requests across replicas (see `load balancer.md`). It comes as Layer 4, which only sees TCP connections, or Layer 7, which understands HTTP. An **API gateway**, such as Kong, Envoy with a control plane, AWS API Gateway or Apache APISIX, adds authentication and authorization, rate limiting, routing rules, transformations, API keys and analytics. In practice these blur. Nginx with enough Lua scripting is a gateway.

### What belongs in the gateway

These are the cross-cutting concerns.

1. TLS termination: decrypt once at the edge, and re-encrypt internal traffic with mutual TLS, or mTLS, through a mesh if required.
2. Authentication: validate the JWT or API key once and pass the verified identity to services as trusted headers. Services still do authorization, because object-level checks can't live at the gateway.
3. Rate limiting and quotas, since the gateway is the natural chokepoint.
4. Routing by path, host or header, for example `/api/orders/*` to orders-svc, including canary splits like 5 percent to version 2.
5. Resilience defaults: timeouts, retries and circuit breaking per upstream. Envoy excels here.
6. Request and response shaping: compression, size caps, header injection, especially a request ID, and CORS.
7. Observability: access logs, RED metrics and trace initiation, done uniformly.

**What does not belong is business logic.** A gateway that transforms payloads per endpoint and enforces business rules has become a monolith in a trench coat. This is the "smart pipes" anti-pattern. Keep the gateway dumb-ish and the endpoints smart.

*Pause here: if the gateway already checked the JWT, why does the orders service still need to check anything?*

Because the gateway knows who you are, not what you own. Only the orders service knows whether order 42 belongs to you.

### Backend-for-Frontend

Backend-for-Frontend, or BFF, means one gateway or aggregation layer per client type, for example a mobile BFF and a web BFF. Each one aggregates and shapes service calls for its client's exact needs; mobile wants small payloads and fewer round trips. It solves the "one-size-fits-none general API" problem, at the cost of another layer to own.

### Gateway aggregation

The client makes one call, and the gateway fans out to several services and merges the results. That cuts client round trips, which is huge on mobile and high-latency links. But the aggregate is only as fast as its slowest branch, so set per-branch timeouts and degrade gracefully when one branch fails.

*Pause here: your home screen aggregates orders, recommendations and notifications, and recommendations slows to 3 seconds. What should the user see?*

The orders and notifications, on time, with the recommendations panel empty or cached. A per-branch timeout returns a partial result instead of making the whole screen wait for its slowest part.

### Service mesh versus gateway

They're not competitors. The gateway handles **north-south** traffic, from the edge into the cluster. Mesh sidecars, like Istio or Linkerd, handle **east-west** traffic, service to service, with mTLS, retries and traffic shifting. Big systems use both. Small systems need neither a mesh nor the pain.

### Operational notes

The gateway is a **single point of failure by design**, so run it replicated behind DNS or a Layer 4 load balancer, scale it horizontally, which is easy because it's stateless, and monitor it harder than anything else.

Added latency is real but small, roughly one millisecond per hop. Fan-out amplification matters more than the hop itself.

Keep configuration as code: routing rules in git, deployed through CI. A hand-edited gateway config is an outage generator.

And practise **header hygiene**. Imagine a client simply sends `X-User-Id: 1` with their request. If the gateway passes it through untouched and services trust that header, the client is now user 1, maybe an admin. This is a classic vulnerability. Strip client-supplied headers like that at the edge before injecting your own.

## Related

- `load balancer.md`, `rate_limiting.md`, `../security/authn_authz.md` for service-to-service auth
