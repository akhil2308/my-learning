# What Is a Protocol?

## In plain words

A protocol is a set of rules that two computers agree on before they talk. It says what a message should look like, whose turn it is to speak, and what to do when something goes wrong. Think of it as a shared language plus good manners. Without one, a browser and a server would just be throwing bytes at each other with no way to make sense of them.

## Why it matters: the problem

Say you write a FastAPI service and your teammate writes a client in Go. You've never met, you use different languages, and your code runs on different machines. Yet the client can call your endpoint and understand the reply on the first try. That only works because both sides follow the same rules: HTTP for the request and response, TCP to deliver the bytes reliably, and JSON for the body.

Now picture what happens when one side breaks the rules. Imagine it's 2 a.m. and a new mobile release starts sending dates as `31/12/2026` while your API expects `2026-12-31`. Every request fails validation. Nothing is "down", the network is fine, the servers are fine, but the two sides no longer agree on the format. That's a protocol problem, even if it's only a small agreement between your two services.

Protocols are everywhere you work: HTTP and HTTPS for every API, TCP under your Postgres and Redis connections, SMTP for email, gRPC between microservices, and AMQP between your app and a message broker.

## How it works

Let's follow one request: you type a website address and the homepage appears.

First, your browser, the **client**, builds a request that follows HTTP's rules. It's a structured message that says, in effect, "send me the homepage", with a method like `GET`, a path, and some headers.

Second, the request travels to the **server**. HTTP doesn't move bytes itself. It hands the message to a lower layer, TCP, which makes sure every piece arrives in order, and TCP rides on IP, which finds the route across the network.

Third, the server reads the request. Because it follows the same HTTP rules, it knows exactly where the method, path and headers are.

Fourth, the server replies with the requested data: the HTML, the CSS, the images. HTTP defines how that response is shaped too, including a status code such as 200 for success or 404 for "not found".

Here's that exchange as a simple text diagram. The client is on the left, the server on the right, and the arrows show the request going over and the data coming back, both shaped by HTTP.

```
Client (Browser)                      Server
      |                                 |
      |--- [Request for Homepage] --->  |   <-- HTTP Protocol Defines This
      |                                 |
      |<-- [Send Homepage Data] ------  |
      |                                 |
```

The top arrow is the request, and the bottom arrow is the response. The note on the right is the key point: the protocol is what defines both arrows.

*Pause here: the 404 status code is part of HTTP. Why bother defining error cases in the protocol at all?*

Because the other side needs to react without guessing. If "not found" is always 404, every client in the world can handle it the same way. Defining errors is as much a part of a protocol as defining success.

## The mental model

Start with a phone call. For a conversation to make sense, both people must speak the same language, like English or Spanish. They must take turns, so nobody talks over the other. And they follow basic social rules, like saying hello at the start and goodbye at the end.

A protocol gives computers the same three things. The **language** is the format of the data, for example JSON, XML or raw binary. The **rules** say how to start, continue and end a conversation. And the **errors** part says what happens when something goes wrong.

Now a second, more detailed analogy: sending a package. You are the sender, and your friend is the receiver. To send a gift, you follow some rules. You put it in an envelope or box, you write the correct address on it, and you hand it to a postal service. The postal service makes sure it's delivered properly, and if the address is wrong, it may send the package back to you.

Mapping it back: the **package** is the data. The **address** is the destination. The **postal service's rules**, like size limits and the delivery process, are the protocol. The returned package is an error response.

Where the analogy breaks: the post office is one organization doing everything, but in computer networks, several protocols stack on top of each other, each doing one job. HTTP is like the letter's format, TCP is like the courier who checks every page arrived, and IP is like the road network. We'll get to that layering next.

## The types, from simple to deep

### Application protocols: what the conversation is about

These are the protocols your code touches directly. You pick one based on what kind of conversation you're having.

**HTTP, the Hypertext Transfer Protocol, for web browsing and APIs.** When you visit a website, your browser sends a request to the web server, like "send me the homepage", and the server responds with the requested data, like HTML, CSS and images. HTTP's rules define how that request and response happen. Every REST API you've built in FastAPI is HTTP underneath.

**SMTP and IMAP for email.** Email uses two protocols for two jobs. When you send an email, your email client sends it to a server using SMTP, the Simple Mail Transfer Protocol, and SMTP servers pass it along until it reaches the recipient's email server. Then IMAP, the Internet Message Access Protocol, lets the recipient read that email on their device. Note that a service like Gmail plays both roles: its web app is the client, and Google runs the SMTP and IMAP servers behind it.

*Pause here: why does email need two different protocols instead of one?*

Because sending and reading are different conversations. SMTP is about pushing a message from server to server toward its destination. IMAP is about a person browsing, searching and syncing a mailbox that already exists. Splitting them keeps each protocol simple.

### The three properties every good protocol has

**Standardized.** Everyone using the protocol follows the same written rules. That's why HTTP has public specifications rather than a vendor's private manual.

**Interoperable.** Different systems, like a browser and a server built by different companies, can talk because they share the protocol. Your Go client and your Python server are the everyday proof.

**Layered.** Protocols usually work in layers. HTTP works over TCP and IP, which work over the physical network. Each layer trusts the one below to do its job and offers a simpler service to the one above.

### Layers, in a bit more depth

Here's the stack from top to bottom. At the top, the **application layer** holds HTTP, SMTP and IMAP; this is the "what are we saying" layer. Below it, the **transport layer** holds TCP, the Transmission Control Protocol, which guarantees bytes arrive complete and in order, and UDP, the User Datagram Protocol, which is faster but makes no such promise. Below that, the **network layer** holds IP, the Internet Protocol, which addresses machines and routes packets between them. At the bottom, the **physical and link layers** move actual signals over cables, fiber or Wi-Fi.

One update to the classic picture: the newest version of HTTP, HTTP/3, doesn't run over TCP. It runs over QUIC, which is built on UDP and adds its own reliability and encryption. So "HTTP runs over TCP" is true for HTTP/1.1 and HTTP/2, but not for HTTP/3. The layering idea still holds; only the transport underneath changed.
