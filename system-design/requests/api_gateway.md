# API Gateway and Reverse Proxy Patterns

## In one breath

A reverse proxy stands in front of your servers and passes requests to them. An API gateway is a reverse proxy that also handles identity, limits and routing. It is the front door, where you solve shared problems once. The danger is that the front door slowly becomes the whole house.

## The problem it solves

You have one service. It checks who the caller is, writes logs and limits abuse. Then you have twelve services. Each one now has its own copy of those checks, written slightly differently. One forgets to check expiry on login tokens. Another logs passwords by mistake.

Meanwhile your mobile app makes nine calls to draw one screen, each over a slow network. And moving one feature to a new service means shipping a new app, because the app knows the addresses of your services.

You want one address for clients, and one place for the rules that every request needs.

## Building the picture

Start with a client talking directly to a service. Put a proxy in between. The client talks to the proxy, and the proxy talks to the service. Now the service can move, and the client does not notice.

Add a second copy of the service. The proxy shares requests between them. That job is load balancing.

Add a second service. The proxy looks at the path. Order requests go to the order service, user requests to the user service. That is routing.

Now notice that every request passes through one point. That makes it the natural place to decrypt the secure connection, to check the token, to apply a rate limit, to stamp a request identifier and to record timing. A proxy doing these things is what people call an API gateway.

Be careful with identity. The gateway can check that the token is real and say who the caller is. It usually cannot know whether this caller may see order number five hundred. Only the order service knows who owns that order. So the gateway does authentication, and the services still do authorisation.

There is a catch in how the gateway passes identity on. Suppose it adds a header naming the user. What if a client sends that header themselves? The gateway must remove any such header arriving from outside before adding its own. And services must only accept requests that really came through the gateway.

Finally, the front door is now a single thing everything depends on. Run several copies, keep them stateless, and change their configuration carefully.

Follow one request from a phone. It asks for order five hundred. The gateway ends the encrypted connection and reads the token. The signature and expiry are good, so it learns the caller is user seven. It checks that user seven has not exceeded the rate limit. It removes any user header the phone sent and adds its own. It creates a request identifier and starts a trace. The path begins with orders, so it forwards to the order service with a five second timeout.

The order service looks up order five hundred and sees it belongs to user nine. It refuses. The gateway did its job, and the refusal still had to happen in the service, because only the service knows who owns what. The gateway records the status and the time taken, and returns the answer.

## The mental model

Think of the security desk and reception at an office tower.

Reception checks your identity card once, gives you a visitor badge and points you to the right floor. Individual offices do not repeat the identity check. But the accounts office still decides whether you may see a particular file.

Reception does not do the accounting. If it starts approving invoices, everything queues at the desk and only reception understands how the company works.

The takeaway line is this. Check identity and traffic at the door, and keep business decisions inside.

## The types, going deeper

### Proxy, load balancer, gateway

A reverse proxy forwards requests, and may also decrypt, buffer, cache and compress. Nginx, Envoy and HAProxy are common. A load balancer is a proxy whose main job is spreading load, either by looking only at network connections, called layer four, or by reading the web request, called layer seven. A gateway adds API management: identity, keys, quotas and transformations. Kong and cloud API gateways are examples.

These overlap heavily. Name the jobs you need, not the product label.

### What belongs at the edge

Decrypting the connection, which is called TLS termination, belongs there. So do token or key checks, rate limits, routing, and sending a small share of traffic to a new version, which is called a canary release. So do limits on body size, cross origin browser rules, access logs, metrics and the start of a trace.

Timeouts for each backend belong there too. Be careful with retries, since the client and services may retry as well, and attempts multiply.

**What does not belong.** Business rules. A gateway that rewrites payloads for each endpoint and decides discounts becomes a second application that every team must edit. The old advice is smart endpoints and dumb pipes.

```nginx
location /api/orders/ {
    proxy_set_header X-User-Id "";
    auth_request /_auth;
    proxy_read_timeout 5s;
    proxy_pass http://orders;
}
```

This clears a user header sent by the client, asks a separate check to approve the request, sets a timeout and forwards it. A real setup then fills that header from the result of the check.

**When to pick a gateway.** Several services, or outside consumers who need keys and quotas.

**What it costs.** Another critical system to run and upgrade.

**How it fails.** One bad configuration change takes down every service at once.

### Backend for frontend

A mobile screen needs little data in few calls. A web dashboard needs a lot. One general API fits neither well. So build one backend per client type, each shaping responses for its own screen, usually owned by the team that builds that screen. This is the backend for frontend pattern.

**When to pick it.** Clients with clearly different needs, and many services behind them.

**What it costs.** More services to run, and some repeated code.

**How it fails.** Business logic drifts into each one, and web and mobile start to behave differently.

### Gateway aggregation

The client makes one call. The gateway or backend calls several services and joins the results.

Pause here. Three branches take fifty, sixty and nine hundred milliseconds. How long does the client wait? Nine hundred, if they run together. The slowest branch sets the speed. So give each branch its own timeout, and return the page without the optional part, such as recommendations, if it is late.

**When to pick it.** When the client's network is slow and round trips are the main cost.

**What it costs.** The aggregator must understand how to merge and what to skip.

**How it fails.** One slow optional service makes the whole screen slow.

### Gateway and service mesh

Traffic from outside into your system is called north to south. Traffic between your own services is called east to west. A gateway handles the first. A service mesh, such as Istio or Linkerd, places a small proxy beside each service to handle the second, adding encryption on both sides, retries and traffic shifting.

**When to pick a mesh.** Many services and a real need for uniform security and visibility.

**What it costs.** Extra latency, memory and a lot of operational knowledge.

**How it fails.** Small teams spend more time debugging the mesh than their product. Many do not need one.

### Running it safely

The gateway must be replicated behind a network load balancer, and health checked. Keep configuration in version control, review it and roll it out gradually. Watch its error rate and latency separately from the services, so you can tell where a failure started.

Streaming needs care. Response buffering can hold back a token stream from a language model until the end. Long connections need longer idle timeouts than ordinary requests.

Each extra hop adds a little delay, often around a millisecond inside one data centre. The slow authentication call you added usually matters far more than the hop.

### Identity between the gateway and services

Services must not trust a user header just because it arrived. Either restrict the network so only the gateway can reach them, or have the gateway send a signed token that each service verifies, or encrypt and authenticate both sides of every internal connection.

**How it fails.** An internal service is exposed by mistake, and anyone can claim to be any user.

### Where people get confused

A gateway is not a security boundary by itself. It is one layer. If services trust anything that reaches them, then one exposed port or one compromised machine removes all of your protection.

Central does not mean it must be one giant configuration. Let each team own the routes for its service, with shared rules for identity and limits set by a platform team. Otherwise the gateway becomes a queue of change requests.

And a gateway is not required on day one. With a single application, a small proxy for encryption and routing is enough. Add a gateway when you notice the same checks being rewritten in several places, or when outsiders need keys.

### Rolling out a change

Use the gateway's routing to release safely. Send five percent of traffic to the new version, compare errors and latency with the old one, and increase only if they match. Keep the ability to send everything back in one step.

Also plan for errors the gateway itself produces. A timeout at the gateway does not mean the service stopped working on the request. It may still finish and change data, which is why retried writes need idempotency keys.

## In the real world

Sam Newman's description of backends for frontends recommends them when mobile or third party clients have distinct needs, especially with many services behind them and separate user interface teams. He notes that a web only product may not need one.

A common starting point for a small system is simply one proxy doing decryption, routing and basic limits, with everything else inside the application.

## Questions to sit with

One. The gateway checks the token. Why do services still need permission checks?

Answer: The gateway knows who you are, not what you own. Without an ownership check in the service, a valid user can read another user's order by changing the identifier.

Two. A teammate wants to add discount logic to the gateway because it sees every request.

Answer: That couples business changes to the most shared component. Put it in the pricing or order service and let the gateway only route.

Three. Every service returns errors at the same second.

Answer: Suspect the shared parts first: the gateway's configuration, its certificate, its identity check or the network in front of it.

Four. Your chat endpoint streams fine locally but arrives all at once in production.

Answer: A proxy is buffering the response. Turn buffering off for that route and check idle timeouts.

Five. The mobile home screen takes three seconds on a weak network.

Answer: It is likely making many calls one after another. Aggregate them in a mobile backend, run branches together, and degrade optional ones.

Six. An interviewer asks whether the gateway is a single point of failure.

Answer: Logically it is one door, so run several stateless copies across zones behind a load balancer, and roll out configuration gradually so one mistake cannot reach all at once.

Seven. A new service needs a longer timeout than the others, because it builds large exports.

Answer: Set it for that route only, never for the whole gateway, or every stuck request elsewhere will be held longer too. Better still, turn the export into a job that returns at once and is checked later.

Eight. Your gateway retries failed requests, and customers report duplicate orders.

Answer: It is retrying requests that change data, after a timeout where the first attempt may have succeeded. Retry only safe reads at the edge, and require an idempotency key for anything that creates or charges.

One more to think about. Outside partners and your own web app use the same gateway. What differs? Partners usually get keys, quotas, versioned routes and slower change. Your own app gets user login and faster change. Keep their rules separate so a limit or a release for one cannot break the other.

## Practice

**Task one, forty minutes.** Run Nginx in front of two small FastAPI services. Route by path and strip a client supplied user header. **Pass:** you send a forged header and show the service never receives it. **Fail:** the forged value arrives.

**Task two, thirty minutes.** Write an aggregating endpoint that calls three services with individual timeouts, one of them deliberately slow. **Pass:** the response returns within your budget and marks the missing part. **Fail:** the slow one delays everything.

**Task three, out loud, five minutes.** List what belongs in a gateway and what does not. **Pass:** you separate authentication from authorisation and mention configuration risk. **Fail:** you put business rules at the edge.

## Related docs

- [Load balancer](../load%20balancer.md)
- [Rate limiting](rate_limiting.md)
- [Authentication and authorisation](../security/authn_authz.md)
- [Connection management](connection_management.md)

## Sources

- [Backends For Frontends, Sam Newman](https://samnewman.io/patterns/architectural/bff/)
