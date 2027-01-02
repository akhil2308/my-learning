# Load Balancers

## In one breath

A load balancer sits in front of several copies of a service and decides which copy gets each request. It spreads the work, stops sending to broken copies and lets you add or remove servers without users noticing.

## The problem it solves

Your application runs on one server. It gets busy and slows down. You could buy a bigger machine, but there is a limit, and when it fails, everything fails.

So you run three copies. Now how does a user's request reach one of them? The user knows only one address. And if the second copy crashes, who stops sending people to it?

You meet load balancers in every web system: in front of your FastAPI pods, between internal services, in front of database replicas and in front of model servers.

## Building the picture

Start with one server and one address. Now put a middleman at that address and three servers behind it. The middleman receives each request and forwards it.

The simplest rule is to take turns: first, second, third, first. This is round robin.

Turns assume every request costs the same. They do not. One request takes five milliseconds and another generates a report for thirty seconds. Taking turns can pile slow ones on one server. A better rule is to send the next request to whoever has the fewest in progress. This is least connections.

Now a server dies. If the middleman keeps sending to it, one request in three fails. So it must check health. It can notice failures in real traffic, or probe each server regularly. A failed server is set aside and brought back when it recovers.

Next, memory. If the first server remembers that you logged in and the second does not, your next click looks like a stranger's. One fix is to send each user to the same server every time. The better fix is to keep that memory in a shared place, such as Redis or a signed token, so any server can serve anyone.

Then deployments. To replace a server, stop sending it new requests, wait for the current ones to finish and only then shut it down. This is connection draining.

Finally, the middleman is now the thing that can fail. So you run at least two, with a way to move traffic between them.

Follow a request with numbers. Three servers sit behind the balancer, with four, nine and two requests in progress. A new one arrives. Under least connections it goes to the third. Under round robin it would go to whichever is next, even the one with nine.

Now the third server crashes. The next request sent there fails to connect. The balancer counts the failure, and retries the request on another server if it is safe to do so. After a few failures it stops choosing the third. Ten seconds later it lets one real request try. If that works, the server is back in rotation. Users saw at most a small delay.

## The mental model

Think of the person at the front of a bank queue who says "counter three, please."

They watch which counters are free, and stop sending people to a counter whose clerk has left. When a clerk's shift ends, no new customers go there, but the current one is finished first.

If you must return to the same clerk because only they remember your case, that clerk becomes a bottleneck and their absence is your problem. Put the case file where every clerk can read it.

The picture breaks with speed. A server that fails every request instantly looks very free, and can attract more traffic.

The takeaway line is this. Spread by current load, check health, and keep the servers forgetful.

## The types, going deeper

### Layer four and layer seven

Network layers are numbered. A layer four balancer works with connections. It sees addresses and ports, not the content. It picks a server when the connection opens, and everything on that connection goes there.

A layer seven balancer understands the web request. It can route by path or header, decrypt the secure connection, retry a failed request and balance each request separately.

**When to pick layer four.** Raw speed, any protocol, database or other non web traffic.

**When to pick layer seven.** Web services and gRPC.

**What it costs.** Layer seven does more work for each request.

**How it fails.** Long lived connections behind layer four stick to one server. With gRPC, which sends many requests over one connection, new servers can sit idle.

### Hardware, software and cloud

Dedicated appliances are fast and costly, and are found in some data centres. Software such as Nginx, HAProxy and Envoy runs on ordinary machines. Cloud providers offer managed balancers.

**When to pick a managed one.** Almost always in the cloud, unless you need control it lacks.

**What it costs.** Money and some lock in.

**How it fails.** Sudden huge spikes can outrun the managed service's own scaling. Check its limits before a big event.

### Algorithms

Round robin takes turns. Weighted round robin gives stronger servers more turns. Least connections follows current load. Source address hashing sends the same client to the same server. Consistent hashing on a key sends the same key to the same server and moves few keys when servers change, which is useful for caches.

Another good choice picks two servers at random and uses the less busy one. It is cheap and avoids everyone rushing to the same idle server.

**How it fails.** Address hashing is lopsided when many users share one office address.

### Health checks

A passive check watches real requests and marks a server bad after errors. An active check sends its own probe on a schedule.

Open source Nginx does passive checks. It counts failures within a time window, sets the server aside and later tries it with real traffic. Active probing is a feature of the paid Nginx Plus, and of HAProxy, Envoy and cloud balancers.

Separate two questions. Is the process alive? Is it ready to serve? A server still loading a model is alive and not ready.

**How it fails.** A health check that tests the database fails on every server at once during a database blip, and the balancer removes them all. Keep readiness checks about the server itself, mostly.

### Sticky sessions

The balancer remembers which server a user got, often with a cookie.

**When to pick it.** As a temporary measure for software that keeps state in memory.

**What it costs.** Uneven load.

**How it fails.** The server dies and those users lose their session.

### TLS termination

The balancer can decrypt incoming secure traffic, so certificates live in one place and servers do less work. Decide whether traffic behind it must be encrypted again. It also means the server sees the balancer's address, so the real client address is passed in a header, which you should trust only from your own balancer.

### A small Nginx example

```nginx
upstream api {
    least_conn;
    server 10.0.0.10 max_fails=3 fail_timeout=10s;
    server 10.0.0.11 max_fails=3 fail_timeout=10s;
}
server {
    listen 80;
    location / {
        proxy_pass http://api;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    }
}
```

This names two servers, prefers the one with fewer connections, sets a server aside after three failures in ten seconds, and passes along the original host and client address. A real setup also configures certificates and timeouts.

### Avoiding a single point of failure

Run two or more balancers. One design has a standby that takes over a shared address. Another announces several addresses through domain name records, or announces the same address from many places so the network picks the nearest.

Across regions, global balancing uses domain name answers or network routing to send users somewhere close and healthy. Cached name records mean switching is not instant.

### In Kubernetes

A service spreads connections across ready pods. An ingress or gateway does layer seven routing from outside. A pod's readiness probe decides whether it receives traffic. Because a plain service balances connections, long lived gRPC connections often need a mesh or client side balancing.

### Retries and timeouts

A balancer that retries on another server hides single failures. Retrying a request that changes data can do it twice, and retrying during overload adds load. Retry safe requests only, with a limit.

### Capacity when a server is gone

Size for failure, not for the average. Suppose peak traffic is nine hundred requests a second and each server handles three hundred. Three servers are enough only while all are healthy. Lose one and the other two are asked for four hundred and fifty each, and they fail too, one after another. Run four. In general, make sure the fleet still copes with one server, or one whole zone, missing.

The same applies to deployments. Replacing servers one at a time removes capacity for a while, so either add a new one before removing an old one, or keep enough spare.

A newly started server may also be slow, with cold caches and unopened connections. Sending it a full share at once can knock it over. Many balancers offer a slow start that raises its share gradually.

### Where people get confused

A load balancer is not a gateway, though one product may do both. Balancing chooses a copy. A gateway also checks identity and limits.

Balancing does not fix a shared bottleneck. If every server waits on the same slow database, adding servers only adds waiting requests.

And even traffic does not mean even load. Equal request counts can hide very unequal work, so watch each server's latency and resource use, not only the count.

### What to watch

Track requests, errors and latency for each backend, the number of healthy backends, and how often requests are retried. Alert when healthy backends fall near the minimum you need at peak, not only when they reach zero. Log which backend served each request, because that turns "it is slow sometimes" into "it is slow on one machine."

### Timeouts between the layers

Every layer has its own timeouts, and they must agree. A common mistake is a balancer that keeps idle connections to a server longer than the server does. The server closes the connection, the balancer sends a request down it anyway, and users see occasional bad gateway errors. Let the side that reuses the connection give up first.

For a slow endpoint, such as a report or a streaming model reply, raise the timeout for that route only. For everything else keep it short, so a stuck server is detected quickly and its requests do not pile up.

## In the real world

The Nginx documentation lists round robin as the default, with least connections and address hashing as alternatives, and describes passive health checks controlled by a failure count and a time window.

Outages often come from the edges of these settings, such as a health check that is too strict or timeouts that do not match between layers.

## Questions to sit with

One. You added two servers and they receive almost nothing.

Answer: Existing long connections stay put under layer four balancing. Balance per request or limit connection age.

Two. One server returns errors instantly and gets most of the traffic.

Answer: Least connections sees it as idle. Health checks and removing servers with high error rates fix it.

Three. Users are logged out at random.

Answer: Sessions live in one server's memory. Move them to a shared store or a signed token.

Four. Every deployment causes a few errors.

Answer: Servers stop before requests finish, or before the balancer stops sending. Fail readiness first, wait, drain and then exit.

Five. All servers are marked unhealthy together.

Answer: The health check likely depends on something shared. Make it check the server itself, and decide what the balancer does when all look bad.

Six. An interviewer asks how you balance model inference servers.

Answer: Requests vary enormously, so turns are poor. Route by queue length or tokens in progress, and allow long timeouts and streaming.

Seven. Is domain name round robin enough?

Answer: It spreads clients roughly and knows little about health, and cached answers linger. Use it in front of real balancers, not instead of them.

## Practice

**Task one, forty minutes.** Put Nginx in front of two small services, send a thousand requests and stop one halfway. **Pass:** you record the errors and explain them with the failure settings. **Fail:** you do not count them.

**Task two, thirty minutes.** Make one service slow and compare round robin with least connections. **Pass:** you show the difference in slow percentile latency. **Fail:** you assert it without measuring.

**Task three, out loud, five minutes.** Explain layer four against layer seven, with the gRPC problem. **Pass:** you say what each can see and when connections stick. **Fail:** you only say one is faster.

## Related docs

- [API gateway](requests/api_gateway.md)
- [Connection management](requests/connection_management.md)
- [Stateless design](compute/stateless_design.md)
- [Consistent hashing](data/consistent_hashing.md)

## Sources

- [Using nginx as HTTP load balancer](https://nginx.org/en/docs/http/load_balancing.html)
