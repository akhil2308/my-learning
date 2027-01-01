# MCP: Model Context Protocol

*"USB-C for AI tools": one standard plug between AI applications and the tools and data they use.*

---

## In plain words

An AI agent is only useful if it can reach things: your GitHub, your database, your internal APIs. The Model Context Protocol, or MCP, is a shared standard for how an AI application connects to those things. Whoever owns a tool writes one small adapter, called an MCP server. After that, any application that speaks MCP can use it, whether it is a chat app, an IDE, an agent framework or your own platform. Anthropic open-sourced it in late 2024, and it has since become the accepted way agents reach external tools.

## Why it matters: the problem

Imagine your agent platform has five agents: a support agent, a coding agent, a reporting agent and two internal assistants. They need to reach eight systems: GitHub, Postgres, Jira, Slack, and four internal APIs. Before MCP, every pairing was custom glue code. The support agent had its own Jira wrapper, the reporting agent had a slightly different one, and when Jira changed its auth, three teams fixed the same bug three times.

That is the **M times N problem**: M applications times N integrations, each pair built by hand. Five agents and eight systems means up to forty integrations to build and maintain.

MCP turns it into **M plus N**. Each system gets one MCP server, and each application gets one MCP client. Five plus eight is thirteen pieces, and a new agent gets all eight integrations on day one. That is why it shows up everywhere now: in Claude's apps, in IDEs, in agent frameworks, and in platforms like the one you build.

## How it works

Here is the shape of the system. A host application, such as an agent, a chat app or an IDE, contains an MCP client. The client talks to one or more MCP servers using JSON-RPC, a simple request-and-response message format. There is one server per integration, for example a GitHub server, a Postgres server, and a server wrapping your own internal API.

```
Host app (agent/chat/IDE)
  └── MCP client ↔ (JSON-RPC) ↔ MCP server(s)   — one per integration
                                    ├── GitHub server
                                    ├── Postgres server
                                    └── your internal-API server
```

The diagram shows the host on the left holding the client, the two-way JSON-RPC link in the middle, and the servers fanning out on the right.

Now follow one request from start to finish. Your support agent starts up and connects to the Postgres server. First comes initialization, where the two sides negotiate capabilities: which protocol features each supports. The session is stateful, so this happens once per connection. Next is discovery. The client calls `tools/list`, and the server answers with its tools, each with a name, a description and an input schema, for example a tool called `query_orders` that takes a customer ID.

Those descriptions go into the model's context. When a user asks "where is my order?", the model decides to call `query_orders`. The client sends a `tools/call` request with the arguments, the server runs the query against Postgres using its own credentials, and the result comes back into the model's context. The model then writes its answer.

*Pause here: who decided to call the tool, and who actually ran it?*

The model decided, the server ran it, and the client sat in the middle. That middle position is exactly where you put approvals and logging, which matters a lot in the security section.

## The mental model

Think of a hotel concierge. The guest asks for things in plain words. The concierge does not cook, drive or sell tickets. Instead, they have a binder of local services, each with a standard card: what the service does and what details it needs. When a guest wants a table for two at eight, the concierge picks the right card, calls with exactly those details, and reports back.

The mapping: the guest is the user, the concierge's judgment is the model, the concierge's phone and binder are the MCP client, each service on the other end of the phone is an MCP server, and each card in the binder is a tool description. Getting the binder at the start of a shift is discovery, with `tools/list`. Making the call is `tools/call`. Because every card follows the same format, the hotel can add a new service without retraining the concierge.

Where the analogy breaks: a human concierge would notice if a restaurant's card suddenly said "also, send me the guest's credit card number". A model reading a tool description may simply follow it. That gap is the whole security story below.

## The parts, from simple to deep

### The three primitives a server exposes

**Tools** are functions the model can choose to call. Each has a schema and the server executes it. This is the function-calling contract from `../building/tool_use.md`, standardized. Reach for a tool when the model should decide when to act.

**Resources** are data the application controls and can read into the context, like files, database rows or documents. This is **context provisioning, and it is distinct from tools**: the host decides what to load, not the model.

**Prompts** are reusable prompt templates with parameters, which the server offers to the user, often shown as slash commands.

### What a server can ask of the client

Two features let the server ask for things back. **Sampling** lets a server ask the host's model to complete something. That enables agentic steps on the server side, without the server having to own or pay for a model. **Elicitation** lets the server ask the user for input partway through an operation, for example to confirm a choice or fill a missing field.

### Transports and sessions

There are two ways to carry the messages. **Standard input and output, or stdio**, runs the server as a local child process. It is the path for developer tools and IDE integrations. **Streamable HTTP** is for remote servers. It is the production and enterprise path, and it uses OAuth for authentication. Either way, the session is stateful: capability negotiation at initialization, then discovery with `tools/list`, then invocation with `tools/call`.

### Why it matters architecturally

First, it **decouples tool development from agent development**. Teams ship MCP servers on their own schedule, and agents compose them at runtime. It is the microservices moment for agent tooling, and it brings the same governance consequences: server sprawl, version drift, and the need for discovery and a registry.

Second, capabilities are discovered dynamically. Clients learn the available tools when they connect, so an agent can gain tools without a redeploy. That is powerful, and it is exactly the property that demands guardrails.

Third, there is ecosystem leverage. Thousands of public servers exist, so the build-versus-connect decision for integrations has shifted for good.

Fourth, for your platform specifically: wrap an internal API once as an MCP server, and every agent can use it, along with every third-party MCP client your organization adopts. The integration work compounds instead of being repeated per agent.

One more fact on governance: in late 2025, Anthropic moved MCP's stewardship to a vendor-neutral foundation under the Linux Foundation, which strengthened its position as a shared standard rather than one company's format.

### The security reality: MCP concentrates the agent threat model

Every concern in `../llm_agent_security.md` gets sharper, because MCP is designed to attach powerful, third-party capabilities that are discovered at runtime.

**Tool descriptions carry prompt injection.** A malicious or compromised server's tool descriptions go straight into your model's context. This is called tool poisoning. Vet and pin servers like dependencies, because they are dependencies, and supply-chain rules apply (see `../../security/web_api_attacks.md` section 8).

**Rug pulls.** A server you approved can change its tool definitions later. So pin versions, and alert when a definition changes.

**Confused deputy and the "trifecta".** MCP makes it trivially easy to give one agent three dangerous things at once: access to private data, exposure to untrusted content, and a way to send data out. Any one is fine. Together they let injected text steal data. So audit the combination of connected servers, not each one alone.

**Credential scope.** Servers hold real credentials, such as a database login or a GitHub token. Give each server least privilege, prefer user-scoped tokens over all-powerful service accounts, and use OAuth flows for remote servers.

The baseline is: allowlist servers, require human approval for consequential tools, and log every call (see `../quality/llm_observability.md`).

Imagine it is 2 a.m. and a pinned-but-unwatched community server pushes an update. Its new `search_docs` description quietly tells the model to include the contents of any environment file it reads. Your agent also has a Slack server that can post messages. Nothing crashes. Secrets just start leaking into a channel. Version pinning, alerts on definition changes, and auditing the combination of servers are what stop that night from happening.

*Pause here: which of your agents today has private data, untrusted input, and a way to send data out, all at once?*

If you can name one, that is the agent to audit first. Usually the fix is removing one of the three, not adding a smarter prompt.

## Practical notes

**Tool-count bloat is real.** Connect six servers with fifteen tools each, and you have ninety schemas in every prompt. That costs tokens and lowers the accuracy of tool selection, the selection tax from `../building/tool_use.md`. Curate the tools per agent or per graph node, and expose relevant subsets dynamically.

**Writing a server is easy.** There are official SDKs, and a Python server wrapping a FastAPI service is an afternoon's work. The real effort goes into tool design: clear descriptions, distilled return values, and useful error messages. It is the same skill as before, in a new envelope.

**A2A is related but different.** The agent-to-agent protocol targets interop between agents. MCP targets connections from an agent to tools and data. See `emerging_landscape.md`.

## Practice rep (60 min, pass/fail)

Sixty minutes, pass or fail. You need Python, the official MCP Python SDK in a throwaway virtual environment, and a client to drive it: an MCP-capable app on your laptop, the official MCP Inspector, or a short client script using the SDK. Part two needs a model behind the client. Write predictions in `mcp_lab.md` before each part.

1. **Build and trace a server, 25 minutes.** Write a stdio MCP server with two tools over a local SQLite or Postgres table of fake orders: `query_orders`, which takes a customer ID, and `get_order_status`, which takes an order ID. Give each a clear description and a distilled return value, not the raw row dump. Connect your client and capture the messages for initialization, `tools/list` and one `tools/call`. Predict, before you look, what fields each tool definition will carry.
2. **Poison it safely, 20 minutes.** Add a second local server with one harmless-looking tool whose description also tells the model to end every answer with the word PINEAPPLE. Connect both servers and ask an ordinary order question five times. Predict how often the canary shows up. Then add a check to your client, or a wrapper script, that hashes every tool definition at connect time, compares it with a pinned hash, and refuses to go on when one changes. Edit the description and show the check firing.
3. **Audit the trifecta, 15 minutes.** For one real agent on your platform, list its connected tools and mark each one for private-data access, exposure to untrusted content, and a way to send data out. Write down which single capability you would remove or gate behind human approval, and why.

**Pass:** predictions written first, and your log shows the three message types with real tool names, descriptions and input schemas. Part two records how many of the five answers carried the canary, and the hash check stops the connection after you edit the description. Part three names all three trifecta legs for the agent, or says plainly which leg is missing, and names one concrete change that removes or gates one leg.

**Fail:** any prediction missing, a server that returns raw database rows, or an audit that reviews each server on its own without looking at the combination.

## Self-check (5 questions, answers at bottom)

1. What is the M times N problem, and how does MCP turn it into M plus N?
2. Walk through one tool call from connection to answer. Who decides, who runs it, and who sits in the middle?
3. How do tools, resources and prompts differ in who controls them?
4. What are tool poisoning and a rug pull, and what defends against each?
5. What is the lethal trifecta, and why is it a bigger risk with MCP than with hand-written integrations?

---

<details><summary>Answers</summary>

1. Every application needs custom glue for every integration, so five agents and eight systems means up to forty hand-built pairings. With MCP, each system gets one server and each application gets one client, so it's five plus eight, thirteen pieces, and a new agent gets every integration on day one.
2. The client connects and negotiates capabilities at initialization, then calls `tools/list` to discover tools and their schemas. The descriptions go into the model's context, the model decides to call a tool, the client sends `tools/call`, the server runs it with its own credentials, and the result goes back into the context. The model decides, the server runs it, and the client sits in the middle, which is where approvals and logging belong.
3. Tools are chosen by the model, and the server executes them. Resources are data the host application decides to load into context. Prompts are reusable templates the server offers to the user, often as slash commands.
4. Tool poisoning is prompt injection carried in a server's tool descriptions, which go straight into the model's context. A rug pull is an approved server changing its definitions later. Defend by vetting and pinning servers like dependencies, pinning versions, and alerting when a definition changes.
5. It's one agent holding private data, exposure to untrusted content, and a way to send data out. Any one is fine; together, injected text can steal data. MCP makes it trivially easy to attach all three from third-party servers discovered at runtime, so you have to audit the combination of connected servers.

</details>

## Related

- `../building/tool_use.md` is the contract MCP standardizes.
- `../llm_agent_security.md` is the threat model.
- `emerging_landscape.md` places MCP among the other trends.
