# What Is a Protocol?

## In one breath

A protocol is a set of rules two programs agree on before they talk. It says what a message looks like, who speaks when and what to do when something goes wrong. Almost everything you build sits on a few of them, stacked in layers.

## The problem it solves

You write a service in Python, and a teammate writes a client in Go. The machines differ, the languages differ and the authors have never met. Yet the client calls your endpoint and understands the reply. That works only because both follow the same written rules.

Now a new mobile release sends the day first, while your service expects the year first. Nothing is down. The network is fine and the servers are fine. Every request fails anyway, because two sides stopped agreeing. A small agreement between your own services is a protocol too.

You meet protocols in every web call, database connection, message queue and email.

## Building the picture

Begin with two programs that can send bytes to each other. Bytes alone mean nothing. The receiver cannot tell where one message ends and the next starts. So the first rule is framing: a way to mark boundaries, such as stating the length up front.

Next, agree on meaning. Which part is the request, which is the name of the thing wanted, which is the data?

Then agree on order. Does one side speak first? May many requests be in flight at once?

Then agree on failure. How is "not found" said? What if the reply never comes? Without agreed errors, every client has to guess.

Finally, notice that one rule book cannot sensibly do everything. Finding a machine, delivering bytes reliably and describing a web page are separate problems. So protocols are stacked, and each layer uses the one below.

Make framing concrete. Suppose you send two messages, "pay ten" and "pay five," one after the other down a connection. The receiver might read "pay ten pay f" in one go and "ive" in the next. Without a rule, it cannot know where the first ends. Two common rules solve this. Put a marker between messages, such as a new line, and make sure the marker cannot appear inside one. Or send the length first, then exactly that many bytes. The web protocol uses a blank line to end the headers, and then usually states the length of the body.

Notice that the receiver must also refuse nonsense. If the stated length is absurdly large, it should close the connection rather than reserve all its memory.

## The mental model

Think of sending a parcel.

What is inside is your data. The label with the address says where it goes. The courier company's rules about size, packing and proof of delivery are the protocol. A parcel returned as undeliverable is an error reply.

Now look closer. You write a letter, put it in an envelope, the courier puts the envelope in a sack and the sack goes on a truck. Each step wraps the one before and reads only its own label. The truck driver never reads your letter. That wrapping is how network layers work.

The picture breaks in one place. A courier takes days and a network exchanges many messages in a second, often both ways.

The takeaway line is this. A protocol is an agreement about form, order and failure.

## The types, going deeper

### The layers

From the top: the application layer holds the protocols your code uses, such as HTTP. The transport layer holds TCP and UDP, which move data between programs. The network layer holds IP, which addresses machines and routes packets between networks. The bottom layers move signals over cable, fibre or radio.

Interviewers sometimes mention a seven layer model called OSI. Daily work mostly uses the simpler stack above. The common shorthand "layer four" means transport, and "layer seven" means application.

Pause here. A load balancer routes by the path in the address. Which layer is it reading? Layer seven, because only there do paths exist.

### What a good protocol gives you

Three properties are worth naming. It is standardised, so everyone follows the same written rules and not one vendor's habits. It is interoperable, so a browser from one company can talk to a server built by another. And it is layered, so each part can be improved without rewriting the rest. Your application did not change when networks moved from cables to wireless, because the layers below took care of it.

### TCP and UDP

TCP sets up a connection first, then delivers a stream of bytes in order, resending what is lost. It also slows down when the network is congested.

UDP sends separate packets with no promise of arrival or order.

**When to pick which.** TCP for correctness, such as web and database traffic. UDP where fresh matters more than complete, such as live audio, or where the application builds its own reliability.

**What TCP costs.** A round trip to set up, and one lost piece holds back everything behind it.

**How it fails.** TCP delivers a stream, not messages. One send may arrive as two reads. Code that assumes otherwise works on a laptop and breaks in production.

### HTTP

HTTP is a request and a response.

```
GET /orders/42 HTTP/1.1
Host: shop.example

HTTP/1.1 200 OK
Content-Type: application/json

{"id": 42, "status": "shipped"}
```

The first block asks for order forty two. The second says it succeeded, states that the body is JSON and then gives the body.

The method says what you want to do. The path says to what. Headers carry extra facts. The status code says how it went. The protocol does not remember you between requests, which is called being stateless.

Version 1.1 usually reuses a connection for one request at a time. Version 2 carries many requests at once on one connection. Version 3 runs over QUIC, which is built on UDP and includes encryption, so one lost packet stalls only its own request. "HTTP runs on TCP" is true for the first two only.

### Security underneath

HTTPS is HTTP inside TLS, which encrypts the traffic, detects tampering and lets you check who the server is. It protects the journey. It does not make the request harmless.

### Other protocols you already use

Email uses SMTP to pass messages between servers and IMAP to let a person read a mailbox. Two jobs, two conversations. DNS turns names into addresses. Your database and cache clients speak their own protocols over TCP. Brokers often speak AMQP. Services may use gRPC, which sends compact binary messages over HTTP version 2. A WebSocket starts as an HTTP request and then stays open so both sides can send at any time.

### Designing your own

Your interface is a protocol you invented. Decide the formats, the error shape, the version and what may change. Adding an optional field is usually safe. Renaming or removing one breaks clients. Ignore unknown fields when that is safe, so old and new can live together. Where money or identity is involved, being strict is safer than being forgiving.

### Text and binary

Some protocols send readable text, which is easy to inspect and debug with simple tools. Others send compact binary data, which is smaller and faster to read but needs tooling to inspect. Often the choice follows who talks: readable formats for public interfaces, binary ones for busy traffic between your own services.

**What binary costs.** Both sides usually need a shared description of the messages. That description is also helpful, since it makes breaking changes visible.

### Handshakes and keeping alive

Many protocols begin with a handshake, where both sides say what they support and agree on a version. This is how new and old software meet. Long lived connections also need a heartbeat, a small periodic message, because a connection can be dead while both ends believe it is open. Network devices in the middle often drop idle connections silently.

**How it fails.** A database connection sits unused overnight, is dropped by a firewall and the first request in the morning hangs. Time limits, heartbeats and recycling old connections fix it.

## In the real world

Follow one page load. You type a name. DNS finds the address. Your browser opens a TCP connection, which takes an exchange of greetings. TLS agrees keys and checks the certificate. Then HTTP asks for the page, and the server answers with a status and the content. The browser finds that the page needs styles and images, and asks for those too, often over the same connection.

Each step can fail in its own way. Name not found, connection refused, certificate invalid, status five hundred. Knowing which layer spoke tells you where to look.

Open standards are published so that unrelated builders can interoperate. HTTP, TCP and QUIC are all described in public documents called RFCs.

### Debugging by layer

When something fails, walk up from the bottom. Can the name be resolved? Can you open a connection to the port? Does the secure handshake succeed? What status and body does the application return? Each answer removes a layer from suspicion.

"Connection refused" means a machine answered and nothing was listening, or something actively rejected you. A timeout often means packets are being silently dropped, by a firewall for example. Those point to very different fixes.

Suppose your new service cannot reach the cache. The name resolves, but the connection times out. You have learnt that the problem is not your cache commands or passwords, since you never got that far. Look at network rules first.

### Versions that live together

You cannot upgrade every client at once, especially apps on phones. So a protocol that will live long needs a way to change. One way is a version number, in the address or a header. Another is to agree during the handshake which features both support. The gentlest is to only add things, and to have readers skip what they do not recognise.

Before removing anything, measure who still uses it. Announce a date, watch the traffic fall and only then switch it off. A protocol is a promise, and breaking it hurts people you may never hear from.

## Where people get confused

JSON is a data format, not a protocol. It says how to write values, not who speaks when.

An interface such as REST is a style of using HTTP, not a separate protocol.

A successful status only means the protocol exchange worked. The body may still report a business failure, which is why choosing status codes honestly matters.

It is also easy to blame the wrong layer. A slow page may be slow name lookup, a distant server or a slow query. Measure each part before you change anything.

## Questions to sit with

One. Why should errors be part of a protocol?

Answer: So the other side can react without guessing. An agreed code for "not found" lets every client handle it the same way.

Two. Your program reads from a socket and sometimes gets half a message.

Answer: TCP is a byte stream. Frame your messages and keep reading until one is complete.

Three. Why two protocols for email?

Answer: Moving mail between servers and browsing a mailbox are different jobs with different needs.

Four. A request timed out. Did the server do the work?

Answer: You cannot tell. The request or only the reply may have been lost. Make retries safe with an idempotency key.

Five. Why move HTTP to UDP?

Answer: To avoid one lost packet stalling every request, and to set up connections faster. QUIC supplies the reliability itself.

Six. Is a gRPC call free of network problems because it looks like a function call?

Answer: No. It can be slow, fail or succeed without you hearing. Set a deadline.

Seven. You must add a field to a message used by old apps.

Answer: Add it as optional, make sure old clients ignore it and do not require it until they are gone.

## Practice

**Task one, twenty minutes.** Run a verbose request with curl against a public site and label the name lookup, connection, TLS and HTTP parts. **Pass:** each is labelled with what could fail there. **Fail:** you paste the output only.

**Task two, forty minutes.** Write a tiny server and client over a raw TCP socket with your own framing. **Pass:** it survives a message split into pieces. **Fail:** it assumes one read is one message.

**Task three, out loud, three minutes.** Explain what happens after typing an address. **Pass:** you name the layers in order. **Fail:** you jump from typing to the page.

## Related docs

- [Messaging models and brokers](Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md)
- [Connection management](requests/connection_management.md)
- [Asynchronous request patterns](requests/async_request_patterns.md)
- [API gateway](requests/api_gateway.md)

## Sources

- [RFC 9114, HTTP version three](https://www.rfc-editor.org/rfc/rfc9114.html)
