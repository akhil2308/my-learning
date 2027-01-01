# Load Balancers

## In plain words

A load balancer sits in front of a group of servers and decides which one handles each incoming request. Instead of every visitor hitting one machine, the traffic gets spread out, so no single server gets overwhelmed. It also keeps an eye on the servers and stops sending work to any that are sick. To the outside world it looks like one address; behind it there can be two servers or two hundred.

## Why it matters: the problem

Imagine you run a popular restaurant. On a busy night, lots of customers come in, and you have several chefs in the kitchen. If every order went to the same chef, that chef would be swamped, customers would wait forever, and the other chefs would stand around. Worse, if that one chef got sick, the whole restaurant would stop serving.

Now the real version. You deploy a FastAPI app on Kubernetes with three pods. Without something spreading the traffic, clients would need to know each pod's address, a pod restart would break everyone pointed at it, and one pod could be pinned at 100 percent CPU while the others idle. A load balancer fixes all three: one stable address, even spreading, and automatic routing around failures.

You use load balancers constantly, sometimes without noticing: a cloud load balancer in front of your cluster, an Ingress controller like Nginx inside it, and a Kubernetes Service spreading traffic across pods. They matter most for high-traffic websites, for applications with many users like online games and e-commerce, and anywhere you need **high availability**, which means staying up even when a server fails.

## How it works

Let's follow one request to a site running on three web servers at `192.168.1.10`, `192.168.1.11` and `192.168.1.12`, with Nginx in front as the load balancer.

First, a visitor types `your_website.com`. DNS points that name at the load balancer, not at any one web server.

Second, the request arrives at Nginx. Nginx has a list of backend servers, and a rule for picking one. The default rule is round robin: take turns.

Third, Nginx forwards the request to the chosen server, say `192.168.1.10`, adding headers that tell the server who the original client was, since otherwise the server would only see Nginx's address.

Fourth, the server responds to Nginx, and Nginx passes the response back to the visitor. The visitor never knows which server did the work.

Fifth, the next request goes to `192.168.1.11`, the one after that to `192.168.1.12`, and the fourth cycles back to `192.168.1.10`.

Meanwhile, the load balancer keeps checking that each server is healthy. If `192.168.1.11` stops responding, it gets skipped until it recovers, and visitors see no errors.

*Pause here: the backend servers now see every request coming from Nginx's IP address. Why is that a problem, and how is it solved?*

Your app logs, rate limiters and fraud checks all want the real client IP. The load balancer solves it by adding headers such as `X-Real-IP` and `X-Forwarded-For` with the original address, which you'll see in the Nginx config below.

## The mental model

Stay with the restaurant. The **customers** are incoming requests. The **chefs** are your servers. The **host at the front**, who decides which chef takes each new order, is the load balancer. The host's **seating rule**, whether "take turns" or "give it to whoever's least busy", is the load balancing algorithm. The **manager who walks the kitchen** checking that each chef is still cooking is the health check. Having **the same waiter always serve a given table** is session persistence. And a **chain of restaurants in different cities**, with a central system sending each diner to the nearest branch, is global server load balancing.

Where the analogy breaks: a restaurant host sees every order in full, but some load balancers, the Layer 4 kind, never look inside the request at all; they only see the address and port. And unlike chefs, servers can be added or removed in seconds.

## The types, from simple to deep

### Hardware, software and cloud load balancers

**Hardware load balancers** are dedicated, powerful appliances, like a kitchen manager with a fancy dedicated system. They're built only for load balancing, and are usually very fast and reliable, but expensive. You mostly meet them in large data centers and older enterprises.

**Software load balancers** are programs running on ordinary servers, like a well-organized head chef with a tablet. They're more flexible and often cheaper. Nginx is the classic example, along with HAProxy and Envoy.

**Cloud load balancers** are managed services from cloud providers, like hiring a professional catering service to manage the orders. They're easy to scale and manage inside the cloud. Think of the AWS Application and Network Load Balancers, or a Kubernetes Service of type LoadBalancer, which asks the cloud for one.

### Layer 4 versus Layer 7

These names come from the layers of network communication, and they describe how much of the request the load balancer understands.

A **Layer 4** load balancer works at the transport layer. It's like a basic traffic cop who only looks at the address, meaning the IP address, and the door number, meaning the port. It routes based on that alone. It's fast, but it doesn't understand what's inside the request.

A **Layer 7** load balancer works at the application layer, so it understands the actual request, like knowing which dish the customer ordered. It can route on content: send requests for images to one group of servers and requests for dynamic pages to another, or route `/api` and `/admin` differently. That's smarter balancing. Nginx can act as a Layer 7 load balancer, and it can also do Layer 4 with its `stream` module.

*Pause here: you want to send `/v2/agents` traffic to a new set of pods during a migration. Which layer do you need?*

Layer 7, because the decision depends on the URL path, which a Layer 4 balancer never reads.

### Load balancing algorithms

These are the rules the load balancer uses to decide which server gets the next request, from simplest to smartest.

**Round robin** takes turns. The first request goes to server one, the second to server two, the third to server three, and then it cycles back. It's simple, but it ignores how busy each server actually is.

**Weighted round robin** is like giving more experienced chefs, or ones with better equipment, more orders. You give each server a weight, and higher-weight servers get proportionally more requests. Reach for it when your servers aren't all the same size.

**Least connections** sends each request to the server with the fewest active connections right now, like seating a new customer with the chef handling the fewest orders. It balances better when requests vary a lot in how long they take, for example a mix of quick reads and long streaming LLM responses.

**IP hash** uses the client's IP address to pick a server, so the same client keeps landing on the same server, like always having the same waiter serve a particular table. It's a simple way to keep a user's session on one server. One caveat: when many users share one IP, like an office behind a single gateway, they all land on the same server, which can skew the load.

### Health checks

A good load balancer doesn't send requests blindly. It keeps checking whether each server is healthy and responding correctly. If one isn't, it stops sending traffic there until the server recovers, so users don't see errors. There are two styles. **Active** health checks probe each server on a schedule, for example calling a `/health` endpoint every few seconds. **Passive** health checks watch real traffic and mark a server as down after a number of failed requests.

Imagine it's 2 a.m. and one of three servers has a full disk. It accepts connections but returns 500 errors on every request. A health check that only tests "is the port open?" says it's fine, so a third of your users get errors. That's why a good health endpoint actually exercises the app, for example by touching its database connection, rather than just answering on the port.

### Advanced topics

**Session persistence, also called sticky sessions.** Sometimes a user's requests must keep going to the same server during a session, like remembering which chef started a particular customer's order. Load balancers can do this with IP hash or with a cookie. The better long-term fix is a stateless app that keeps sessions in Redis or a database, so any server can serve anyone.

**SSL termination**, which today really means Transport Layer Security, or TLS, termination. The load balancer handles the encryption and decryption of HTTPS connections, so the backend servers don't have to. That offloads work from them and centralizes certificate management in one place.

**Global Server Load Balancing, or GSLB.** This spreads traffic across servers in different geographic regions, usually through DNS that answers with the nearest healthy region. It makes things faster for users close to a region, and it gives you disaster recovery if a whole region goes down.

### Benefits, summed up

Load balancing improves **performance**, because spreading load leads to faster responses. It improves **reliability**, because if one server fails, the application stays reachable through the others. It improves **scalability**, because you can add servers to handle more traffic without disrupting service. And all of that adds up to a better **user experience**.

### Example: a simple round robin load balancer with Nginx

Back to our three web servers at `192.168.1.10`, `192.168.1.11` and `192.168.1.12`. Here's how to set up Nginx to balance across them.

Step one, **install Nginx** on the machine that will be your load balancer. The install process depends on your operating system.

Step two, **find the config file**. It's usually at `/etc/nginx/nginx.conf` or `/etc/nginx/conf.d/default.conf`.

Step three, **add an `upstream` block** inside the `http` block. This config defines a named group of backend servers called `backend_servers`.

```nginx
http {
    upstream backend_servers {
        server 192.168.1.10;
        server 192.168.1.11;
        server 192.168.1.12;
    }

    # ... your other server configurations ...
}
```

Each `server` line inside `upstream` is one backend. With no algorithm named, Nginx uses **round robin** by default: the first request goes to `192.168.1.10`, the second to `192.168.1.11`, the third to `192.168.1.12`, and the fourth cycles back to `192.168.1.10`.

Step four, **add a `server` block that uses the group**. This config listens for incoming requests on a port, usually 80 for HTTP or 443 for HTTPS, and forwards them to `backend_servers`.

```nginx
http {
    upstream backend_servers {
        server 192.168.1.10;
        server 192.168.1.11;
        server 192.168.1.12;
    }

    server {
        listen 80;
        server_name your_website.com; # Replace with your actual domain name

        location / {
            proxy_pass http://backend_servers;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        }
    }
}
```

Line by line: `listen 80;` tells Nginx to listen for HTTP requests on port 80. `server_name your_website.com;` says which domain this block handles. `location / { ... }` defines how to handle requests to the root path and everything under it. `proxy_pass http://backend_servers;` is **the key line**: it forwards requests to the `backend_servers` group, and Nginx handles the round robin for you. The three `proxy_set_header` lines pass along details of the original request: the `Host` header the client asked for, the client's real IP, and the chain of forwarding addresses.

Step five, **save and reload Nginx**. The usual command is `sudo systemctl restart nginx` or `sudo service nginx restart`. Two small improvements: run `sudo nginx -t` first to check the config for mistakes, and prefer `sudo systemctl reload nginx`, which applies the new config without dropping connections in flight.

Now, when someone visits `your_website.com`, the request goes to the Nginx load balancer first, and Nginx forwards it to one of the three backends in round robin order.

*Pause here: how would you switch this to least connections, and give the first server double the traffic?*

Add `least_conn;` as the first line inside the `upstream` block, and change the first line to `server 192.168.1.10 weight=2;`. Nginx also has `ip_hash;` for the IP hash algorithm.

This is a very basic example. Nginx has many more features you configure inside the `upstream` block, like other algorithms, health checks and session persistence. One accuracy note on health checks: open-source Nginx only does passive checks, using the `max_fails` and `fail_timeout` settings on each `server` line, so a backend is skipped for a while after enough failed requests. Active health checks, which probe a health endpoint on a schedule, are a feature of the paid NGINX Plus, or of other load balancers like HAProxy and Envoy.
