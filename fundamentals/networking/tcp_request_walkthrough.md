# TCP Request Walkthrough — narrate every hop from `httpx.get()` to first byte, or you don't actually know networking

**Level 9 · The Wire · Session 8 · [INTERVIEW-CRITICAL]**

## In plain words

When your code calls another service over HTTPS, it feels like one step. It is actually a short relay race. First your machine looks up the address for the name. Then it sets up a reliable connection with the other side. Then the two sides agree on a secret so nobody can read the traffic. Only after all that does your actual request travel, and the answer come back. Each leg of the race takes time and fails in its own recognisable way, and knowing the legs by heart is what lets you debug "the network is slow" instead of shrugging.

## Why it matters: the problem

Picture your FastAPI service running in a Kubernetes pod in Mumbai. For each user request it calls a payments API hosted in the United States East region. Your handler itself runs in five milliseconds, yet the endpoint takes over half a second. The dashboards say CPU is fine and the database is fine. Someone says "it's the network," and the conversation stops there.

It shouldn't stop there. A brand-new HTTPS connection from Mumbai to the US East region costs a name lookup, one round trip to set up the connection, and one more round trip to set up encryption, before a single byte of your request leaves. A round trip on that route is about 190 milliseconds. So you can lose close to 400 milliseconds before the payments service even hears from you. If you reuse an already open connection, all of that disappears.

This exact walkthrough is the canonical senior interview question, "what happens when you call an API?" It is also the runbook you use in production: name lookup, connection setup, encryption setup, request bytes, kernel buffers, and close. Each stage has a latency cost and a distinct failure signature. It shows up everywhere you make outbound calls: an LLM provider from a LangGraph agent, a webhook, a service-to-service hop inside your cluster.

## How it works

Let's follow one line of code, `await client.get("https://api.example.com/v1/users/42")`, from start to finish.

**Stage 1 is the name lookup, the Domain Name System, or DNS.** Your machine has a small client called the stub resolver. It checks caches first: one inside your process, then the operating system's cache, such as systemd-resolved. If nothing is cached, it asks the recursive resolver listed in `/etc/resolv.conf`. Inside Kubernetes, that is CoreDNS. On a cold lookup, the recursive resolver walks the chain: the root servers, then the `.com` servers, then the server that is authoritative for example.com. It caches the answer for as long as the record's time-to-live allows. A cached lookup costs roughly zero to one millisecond. A cold one can take 20 to 120 milliseconds. You get back an IP address. If the name has both an IPv4 record and an IPv6 record, a technique called happy eyeballs may race the two and use whichever connects first.

Kubernetes adds a real production tax here. Pods default to a setting called `ndots:5`. It means any name with fewer than five dots is first tried with the cluster's search suffixes attached. So `api.example.com` is first looked up as `api.example.com.default.svc.cluster.local.` and a few similar variants, all of which fail, before the real name is tried. That is up to four or five wasted lookups each time, and often double that because the IPv4 and IPv6 records are asked for separately. The fixes are to use fully qualified names with a trailing dot, or to tune `ndots` down.

*Pause here: you call an external API from a pod and see an extra 100 milliseconds only on some requests. Which stage do you suspect first?*

DNS. The intermittent pattern fits cache misses, and inside Kubernetes the search-suffix amplification multiplies every miss. We'll come back to this in the interview questions.

**Stage 2 is the TCP handshake.** Your code calls `connect()`. The kernel picks a temporary local port, called an ephemeral port, and sends a SYN packet, which means "I'd like to talk." The combination of your IP, your port, the server's IP, and port 443 is called the 4-tuple, and that 4-tuple *is* the connection's identity. The server's kernel puts the half-open connection in its SYN queue, answers with SYN-ACK, which means "sure, I hear you," and when your ACK arrives, moves the connection to its accept queue. The details of those queues are in [fds_sockets_epoll.md](../os/fds_sockets_epoll.md). This costs one round trip, and nothing at the application level has happened yet. Mumbai to US East is about 190 milliseconds round trip, so the handshake alone can dwarf your handler time. That is the entire case for connection pooling and for deploying close to your callers.

**Stage 3 is the encryption handshake, Transport Layer Security, or TLS, version 1.3.** Your client sends a ClientHello listing the ciphers it supports and the hostname it wants, a field called Server Name Indication, or SNI. SNI is how one load balancer can serve certificates for many different sites. It also means the hostname travels unencrypted, unless both sides support Encrypted Client Hello, or ECH. The server replies with ServerHello, its certificate and its key share. Both sides derive the session keys and send Finished. That is one round trip. Your client verifies the certificate chain up to a trusted root certificate authority and checks that the hostname matches. The details, plus mutual TLS, are in `system-design/security/infrastructure_security.md` section 2. There is also a 0-RTT resumption mode that sends data in the very first flight, but it can be replayed by an attacker, so treat it as a "know it, name it" feature. The older TLS 1.2 needed two round trips here instead of one.

**Stage 4 is the request bytes.** httpx serialises the headers and body and calls `write()`. Here is the part most people miss: `write()` returns as soon as the bytes are copied into the kernel's send buffer. **Returning from write does not mean delivered.** It means "copied into the send buffer." The kernel then cuts the data into segments of about 1460 bytes each, a size called the Maximum Segment Size, or MSS. Two windows decide how fast those segments go out. The receiver's advertised window is **flow control**: don't drown the peer. The congestion window is **congestion control**: don't drown the network path. The congestion window starts small, a phase called slow start, grows with each acknowledgement, and collapses when packets are lost. Lost segments are retransmitted, triggered either by duplicate acknowledgements or by a timeout. TCP's reliability is retransmission plus ordering, and you pay for it in latency variance. One lost segment holds up everything behind it, which is called head-of-line blocking at the TCP layer. That is the hinge of the HTTP/2 versus HTTP/3 debate in `connection_management.md`.

**Stage 5 is everything in between.** Between you and the server sit middleboxes. On your side there's network address translation, or NAT, along with its connection-tracking table, conntrack. NAT rewrites the 4-tuple and keeps a state entry for each connection. On their side there's a layer 4 or layer 7 load balancer, covered in `system-design/load balancer.md`. Every stateful box has an **idle timeout**, and this produces a classic production bug. A pooled connection sits idle for 350 seconds. The NAT forgot about it at 300 seconds. Your next request sends bytes into a black hole and hangs until the client timeout. The fix is TCP keepalives, or setting the pool's maximum idle time below the smallest middlebox timeout.

**Stage 6 is the response.** The server writes. Bytes land in *your* receive buffer. epoll marks the socket's file descriptor as readable, and the event loop resumes your coroutine, which is covered in [asyncio_event_loop.md](../concurrency/asyncio_event_loop.md). httpx parses the status line and headers, then reads the body according to either `Content-Length` or chunked framing.

**Stage 7 is reuse or close.** With HTTP keep-alive, the connection goes back to the pool, and the next request skips stages 1 to 3 entirely. That saves roughly two round trips plus the DNS lookup. When a connection really closes, each side sends a FIN and acknowledges the other's. Whoever closes first holds the connection in a state called TIME_WAIT for about 60 seconds on Linux. That is why a common argument says servers rather than clients should usually initiate the close, and why port exhaustion bites aggressive clients that open and close many connections to the same destination.

*Pause here: write() returned success, but the other side never got the data. How is that possible?*

Because write only copied the bytes into your kernel's send buffer. The peer or the network could have died before delivery. Or a middlebox silently forgot the idle connection, so your segments went nowhere until the retransmission timer gave up.

## The mental model

Think of sending a registered parcel to a business in another city.

First you look up the business's street address in a directory. That's DNS, and if you looked it up yesterday you still have it on a sticky note, which is the cache. Then you phone them to say "I'm about to send you parcels, are you open?" and wait for them to say yes. That's the TCP handshake, and it costs one full phone round trip. Next you both agree on a lockbox combination so nobody at the sorting office can peek inside. That's TLS. Then you drop your parcel at your local post office counter. The moment the clerk takes it, you walk away, but it hasn't arrived anywhere. That's `write()` returning when the bytes hit the send buffer. The post office sends parcels at a pace the recipient's mailroom can handle, which is flow control, and at a pace the roads can handle, which is congestion control. Sorting offices along the way keep a log of open deliveries and throw out entries that go quiet for too long. Those are NAT and load balancer idle timeouts. When you're done, you can keep the phone line open for next time, which is keep-alive pooling, so the next parcel skips the directory, the phone call and the lockbox setup.

The analogy breaks in two places. Real TCP sends many small segments and the receiver reassembles them in order, so one lost piece delays everything after it, whereas parcels arrive independently. And the "phone call" isn't a separate channel: the handshake messages travel the same roads as the data.

The diagram below is a sequence diagram with five participants: your service running httpx, your kernel, the DNS resolver chain, the network path with NAT and load balancers, and the server at api.example.com on port 443. Reading top to bottom: your app resolves the name and gets back an IP with a 300-second time-to-live. Your app calls connect, and the kernel exchanges SYN, SYN-ACK and ACK with the server, costing one round trip. The app and server do the TLS 1.3 exchange, one more round trip. The app writes the request, which returns once it's copied into the send buffer, and the kernel sends segments paced by the congestion and receiver windows. The response bytes land in the receive buffer, epoll reports the socket readable, and read drains the buffer. Finally the connection goes back to the pool so that next time, stages 1 to 5 are skipped.

```mermaid
sequenceDiagram
    participant App as your service (httpx)
    participant OS as kernel (your side)
    participant DNS as resolver chain
    participant Net as network path (NAT, LB)
    participant Srv as api.example.com:443
    App->>DNS: 1. resolve api.example.com (cache → recursive → authoritative)
    DNS-->>App: 93.184.216.34 (TTL 300)
    App->>OS: 2. connect()
    OS->>Srv: SYN
    Srv-->>OS: SYN-ACK
    OS->>Srv: ACK — 1 RTT, connection ESTABLISHED
    App->>Srv: 3. TLS 1.3: ClientHello → ServerHello+cert → Finished (1 RTT)
    App->>OS: 4. write(HTTP request) — returns when copied to send buffer
    OS->>Srv: segments, paced by cwnd (congestion) & rwnd (receiver)
    Srv-->>OS: 5. response bytes → recv buffer → epoll says readable
    OS-->>App: read() drains buffer
    App->>Srv: 6. keep-alive: connection back to pool (skip 1–5 next time)
```

## The types, from simple to deep

The "types" here are the failure signatures and the levers that control each stage. We'll go from the ones you can see with a single command to the ones that need a packet capture.

**Connection refused.** This is the simplest and the friendliest failure. It means a reset packet, called an RST, came back. The host is reachable and the network path is fine, but nothing is listening on that port. In practice: the service is down, crashed, or you have the wrong port. It is quick, because the answer comes back in one round trip.

**Timeout on connect.** This means your SYN vanished and nothing came back at all. Something dropped it silently: a firewall, a cloud security group, a wrong IP address, or a dead host. This is a network or configuration problem, not an application problem, and it usually belongs to a different team than "connection refused" does.

**Timeout mid-request.** The connection was set up, but the response didn't arrive in time. Either the upstream is genuinely slow, or you are suffering "death by half-open connection": the idle-timeout black hole from stage 5, where a middlebox forgot your pooled connection and your bytes went nowhere.

**Slow first byte.** If DNS, connect and TLS were all quick but the first byte of the response took ages, the slow part is the server's application, not the network.

**The round-trip arithmetic.** This is the lever that prices every architecture decision. A new HTTPS connection costs the DNS lookup plus one round trip for TCP plus one round trip for TLS 1.3, so a bit over two round trips. A pooled connection costs zero extra. Cross-region round trips are about 150 to 250 milliseconds. Within the same availability zone they're about half a millisecond to two milliseconds. For a cold TLS 1.2 connection, count three round trips before the request data goes out. For QUIC, it's one combined round trip. With 0-RTT resumption, data rides in the very first flight.

**Flow control and congestion control.** Now the deeper mechanics. The sender may only have as much unacknowledged data in flight as the smaller of two windows. The receive window, or rwnd, is advertised by the receiver and protects the *peer's* buffer. The congestion window, or cwnd, is the sender's own estimate and protects the *network path*. Throughput is roughly the window size divided by the round-trip time. Two consequences follow. Long, high-bandwidth, high-latency links, sometimes called long fat pipes, need big windows to fill them. And short bursts of traffic never leave slow start, so a small API call on a fresh connection never reaches full speed. After slow start, TCP moves into a gentler phase called congestion avoidance, and loss shrinks the window again.

**Middlebox state and port exhaustion.** Each stateful box keeps a table entry per 4-tuple. That table has a size limit and an idle timeout. Too many connections exhaust it. Long-idle connections get evicted from it silently. On the client side, if you open and close many short connections to one destination, each closed connection sits in TIME_WAIT for about 60 seconds, holding its ephemeral port, and you can run out of ports.

**DNS amplification inside Kubernetes.** As we saw, `ndots:5` makes each lookup of an external name try several cluster search suffixes first. Add cold CoreDNS caches, or races in the conntrack table for DNS traffic over UDP, and you get 100 to 300 milliseconds of unexplained latency on some outbound calls. The fixes are fully qualified names with a trailing dot, `ndots:1`, or NodeLocal DNSCache, which runs a caching resolver on each node.

**Where the model shifts: HTTP/3 and QUIC.** QUIC folds the transport and TLS handshakes into one, running over UDP, and removes TCP-level head-of-line blocking because each stream is delivered independently. The *stages* still exist; the round-trip count shrinks. Details are in `connection_management.md`.

Imagine it's 2 a.m. and a chunk of calls to a partner API hang for exactly 30 seconds, your client timeout, then succeed on retry. Traffic overnight is light, so pooled connections sit idle for minutes. You check: the NAT gateway idle timeout is 300 seconds, and your pool keeps idle connections forever. Every hang is the first request on a connection that the NAT already forgot. Set the pool's maximum idle lifetime below 300 seconds, turn on TCP keepalive probes, and add a single retry for stale connections as the safety net.

## Opinions worth having

**Memorise the round-trip arithmetic, because it prices every architecture decision.** A new HTTPS connection is DNS plus one round trip for TCP plus one for TLS, so a bit over two round trips. A pooled connection adds nothing. Cross-region is about 150 to 250 milliseconds per round trip, same zone is about half a millisecond to two. A chatty service calling across regions loses to one batched call by arithmetic, not by opinion.

**Blame the layers in order, with tools.** Check DNS with `dig` and look at resolution time. Check connect with `nc -vz host 443`, which tells refused apart from timeout. Check TLS with `openssl s_client -connect`. Check HTTP with `curl -w` and its timing breakdown. Refused means the service or port is down. A connect timeout means a firewall or routing problem. A slow first byte means the app, not the network. This triage script is both an interview answer and a runbook.

**Set TCP keepalive and pool idle limits explicitly** on anything long-lived that crosses a NAT or a load balancer. The silent idle-drop bug recurs at every company, and pre-empting it in a design review is cheap senior credibility.

**Know where the model shifts.** HTTP/3 over QUIC folds transport and TLS into one handshake over UDP and kills TCP-level head-of-line blocking. The stages survive; the round-trip count shrinks. The details are already in `connection_management.md`.

## Interview questions

**"Walk me through what happens when your service calls an external API."**
Walk the seven stages in order: DNS, the TCP handshake, the TLS handshake, the request bytes and kernel buffers, the middleboxes, the response, and reuse or close. Give the round-trip count and one failure mode for each. The differentiator is talking about the kernel buffers and the two windows. Most candidates jump straight from DNS to "and then HTTP happens."

**"Connection refused versus connection timeout: what's the difference, and what does each tell you?"**
Refused means a reset came back. The host is reachable, but the port is closed, so the service is down or you have the wrong port. Timeout means the SYN vanished: a firewall or security group dropped it, the IP is wrong, or the host is dead. That's a network or configuration problem. They lead to different pages and different teams.

**"Why is the first request to a host slow and the rest fast?"**
The first one pays for a cold DNS lookup, the TCP handshake and the TLS handshake, roughly two round trips plus resolution. After that, keep-alive pooling spreads that cost across every later request. Mention TLS session resumption and preconnecting as the optimisations.

**"How does TCP decide how fast to send?"**
It sends no more than the smaller of the receiver's window and the congestion window. The congestion window grows in slow start, then more gently in congestion avoidance, and shrinks on loss. The consequence is that throughput is proportional to window size divided by round-trip time. Long fat pipes need big windows, and short bursts never leave slow start.

**"Your Kubernetes service shows 100 to 300 milliseconds of unexplained latency on outbound calls, but only sometimes."**
Suspect DNS: cold CoreDNS lookups plus the `ndots` search-suffix amplification, or conntrack races. Gather evidence from DNS resolution-time metrics. Fix it with fully qualified names and a trailing dot, `ndots:1`, or NodeLocal DNSCache. This one is extremely real and extremely senior.

## Practice rep

Time box: 60 minutes, pass or fail. Work in a Linux container. The `nicolaka/netshoot` image has everything you need: `tcpdump`, `dig`, `curl` and `openssl`.

1. Start a capture with `tcpdump -w /tmp/cap.pcap host example.com &`, then run `curl -v https://example.com`, forcing a fresh connection with no pool. Stop the capture.
2. Read it back with `tcpdump -r /tmp/cap.pcap -nn` and **annotate every packet group** in a text file: the DNS query and response, the SYN, SYN-ACK and ACK, the ClientHello and ServerHello, the application data records, and the FIN sequence. Match each to the stage number in the mermaid diagram.
3. Run `curl -w '%{time_namelookup} %{time_connect} %{time_appconnect} %{time_starttransfer}\n' -o /dev/null -s https://example.com` twice, once cold and once warm-ish. Map each timing gap to a stage and check that they agree with the packet capture.
4. Reproduce the failure signatures. Run `curl` against a closed port on a reachable host, which gives refused, and against a dropping firewall or an unroutable IP such as `10.255.255.1`, which gives a timeout. Save both error outputs.

**Pass:** every packet group in the capture is annotated with the correct stage. The four `curl -w` deltas are correctly attributed: namelookup is DNS, connect minus namelookup is the TCP round trip, appconnect minus connect is TLS, and starttransfer minus appconnect is server think time. And you've written the refused-versus-timeout distinction in one sentence each.

**Fail:** any packet group you can't name, or any timing attributed to the wrong stage.

## Self-check

Five questions, answers at the bottom.

1. Count the round trips before the first byte of HTTP request data leaves your machine, for a cold HTTPS connection with TLS 1.3.
2. What uniquely identifies a TCP connection, and why does NAT care?
3. `write()` returned successfully but the client never received the data. Name two legitimate ways this happens.
4. What are the *two* windows limiting the TCP send rate, and whom does each protect?
5. Requests through your connection pool occasionally hang for exactly your client timeout after about five minutes of idle. What's the diagnosis and the fix?

---

<details><summary>Answers</summary>

1. About two, plus DNS if it's cold: one round trip for the TCP handshake and one for TLS 1.3. For comparison, TLS 1.2 needs three in total, QUIC needs one combined, and resumed 0-RTT sends data in the first flight.
2. The 4-tuple: source IP, source port, destination IP, destination port. NAT rewrites the source pair and must keep a state entry per connection to route the replies back. That's why NAT and conntrack table timeouts and exhaustion break long-lived or very numerous connections.
3. First, `write` only copies into the kernel send buffer, so the peer or the network can die before delivery. Second, a stateful middlebox such as a NAT or load balancer silently expired the idle connection, so segments went nowhere until the retransmission timeout. Also valid: the receiver crashed before its application read the data.
4. The receiver's advertised window, which is flow control and protects the *peer's* buffer, and the congestion window, which is congestion control and protects the *network path*. The effective rate is roughly the smaller of the two, divided by the round-trip time.
5. A middlebox idle timeout, typically a NAT or load balancer at around 300 seconds, is dropping pooled connections without sending a reset. The first reuse sends into a black hole and waits for the client timeout. Fix it by setting the pool's idle lifetime below the middlebox timeout, enabling TCP keepalive probes, or both, with a retry-once-on-stale-connection as the safety net.

</details>
