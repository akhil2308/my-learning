# Protocols: MCP, A2A and agent skills

## The short version

Agents need to connect to things, and everyone connecting everything in their own way does not scale.

Three open formats address three different connections. The Model Context Protocol, called MCP, connects an agent application to tools and data. The Agent to Agent protocol, called A2A, lets one independent agent ask another to do work. Agent Skills are folders of written instructions that teach an agent how to do a task.

Said shortly: MCP gives an agent things it can do, skills give it knowledge of how to do things well and A2A gives it colleagues to delegate to.

## The problem it solves, and where you meet it

Your company has an internal deployment system. The platform team writes a function so that the chat assistant can query it. Then the coding agent team writes their own version. Then the incident bot team writes a third. The deployment system changes and three integrations break in three different ways.

The wrong instinct is to build one large internal library that every agent must import. It ties everyone to one language and framework, and it does not help the products you did not write.

The fix is a protocol. The platform team runs one MCP server that describes its tools in a standard way. Any compatible application can connect, list the tools and call them. One owner, one place for permissions and logging.

Then a second question arrives. The team discovers that tools alone are not enough: every agent can query deployments, but none knows the local rollback procedure. That is not a new tool. It is instructions, and it fits a skill.

And a third: a supplier has their own support agent and you want yours to hand it a case and hear back later. You do not get access to its tools or its prompts. You give it a task. That is what A2A is for.

You meet these in coding assistants, enterprise assistants and any platform team asked to make a system usable by agents.

The judgment this buys is to tell apart a missing capability from missing know how, and both from work that belongs to another agent entirely.

## How it works

Take MCP first.

There are three roles. The host is the application the person uses. Inside it is a client that speaks the protocol. The server is a program that exposes capabilities.

A server mainly offers three things. Tools are actions the model may request. Resources are data that can be read and placed in context. Prompts are reusable templates a user can pick.

The flow is simple. The client asks the server for its tools and gets names, descriptions and input schemas. The host puts these in front of the model. The model asks for a call. The client sends it to the server, which runs it and returns a result. The model never talks to the server directly.

Servers run in two ways. A local server is a process on the same machine, speaking over standard input and output. A remote server is reached over HTTP.

The specification released in July of 2026 made an important change: the core became stateless. Each request now carries its own protocol version and client details, the initial handshake and the session identifier header were removed, and any request can go to any instance behind an ordinary load balancer. If a server needs to remember something between calls, it hands back an explicit identifier that is passed in the next call. For anyone who runs services behind Kubernetes, this is a large simplification.

The same release deprecated the old server sent events transport and some rarely used features, moved long running tasks into an extension and tightened authorization.

A2A works differently. An agent publishes a description called an agent card, saying who it is, what it can do and how to reach and authenticate to it. Another agent reads the card and sends it work. The work is tracked as a task with a life cycle, so it can take a long time, ask for more information and return results. The two agents do not share memory or internals.

Skills are the simplest of the three. A skill is a folder with a file called SKILL dot md, holding a name, a description and instructions, optionally with scripts and reference files. The agent loads them in stages. At the start it sees only each skill's name and description. When a task matches, it reads the full instructions. It opens extra files or runs scripts only if needed. This staged loading is called progressive disclosure.

### A walked example

A developer types, "why did last night's deploy of the billing service fail, and what do we do about it?"

The host has two MCP servers connected, one for deployments and one for logs, and one skill called roll back a service. At the start the model sees the tool descriptions and, for the skill, only its name and one line of description.

The model asks for the recent deployments of billing. The client sends that request to the deployment server, which checks that this developer may see billing and returns three short records. The model then asks the log server for errors from the failed one. It finds that a database migration timed out.

Now the question is what to do. The task matches the skill's description, so the full instructions are read into context. They say: if a migration failed partway, do not roll back the code before checking the migration state. The model asks the deployment server for that state and then proposes a plan, waiting for the developer to approve before anything changes.

Finally, suppose the database is run by another team that has its own agent. The developer's assistant sends that agent a task over A2A, asking it to confirm whether the migration can be safely rerun. That agent may take an hour, may ask a question back and returns an answer. The developer's assistant never sees its prompts or its credentials.

One question, three mechanisms, each doing a different job: tools to look and act, a skill to follow local practice and delegation to a separately owned agent.

### Building a server people will use

Start from the five questions users actually ask, not from your list of endpoints. Give each tool one job and a name made of the words a user would use. Describe when to use it and, just as usefully, when not to.

Keep inputs few and forgiving. If a service name is wrong, answer with the valid names. Keep outputs small: the ten most recent records with the fields that matter, plus a way to ask for more.

Separate reading from changing, so that a client can allow the first freely and require approval for the second. Give anything that changes state a dry run that reports what would happen.

Then test it with a model, not only with unit tests. Ask real questions and watch which tool is chosen and with what arguments. Most of your fixes will be to words, not to code.

Log the user, the tool, the arguments and the outcome of every call. When someone asks who restarted that service, you want the answer.

## The picture to hold in your head

Think of a new employee.

The systems they are given logins for are MCP servers. The binder of procedures on the shelf is skills; they know the titles on the spines and open a binder only when the job calls for it. The outside firm they email with a request, and who replies in a few days, is an agent over A2A.

What the picture gets right is the difference between doing, knowing how and delegating. Where it breaks is trust. A new employee understands that text inside a supplier's email is not an order from their manager. A model can be fooled by exactly that. Tool descriptions, skill files and replies from other agents all enter the context and can carry instructions.

## The types, from simple to deep

### Plain function calling

You define functions inside your own application and the model requests them. No protocol.

Choose it when one application uses its own tools. It is the fewest moving parts. The cost appears only when a second consumer wants the same tools.

### A local MCP server

A small process started by the host, often giving access to files or a developer tool on your own machine.

Choose it for personal and developer use. The cost is that it runs with your permissions. Installing one is installing software, so treat it that way.

### A remote MCP server

A service over HTTP shared by many users.

Choose it when a team owns a capability that many agents need. Now it is an ordinary production service: authentication, per user authorization, rate limits, logging, versioning. Authorization builds on the OAuth family of standards. Check on every call that this particular user may do this particular thing. The stateless core makes scaling it much like scaling any other web service.

### Skills

Instructions and supporting files, versioned like code.

Choose them for procedures, house style and domain knowledge: how we write a postmortem, how we roll back. They cost little until used. The risk is that a skill can include scripts, so review skills from outside as you would review a dependency. A vague description means the skill is never picked or picked at the wrong time.

### Code execution with tools

When there are very many tools, listing them all fills the context. An alternative is to let the agent write code that calls them and to load definitions only as needed.

Choose it at large scale or when results are huge and should be filtered before the model sees them. The cost is that you now run model written code and need a proper sandbox.

### A2A

Delegation between agents that are separately built and owned.

The Linux Foundation, which now hosts the project, announced in April of 2026 that a first stable version, one point zero, was available, with signed agent cards for verifying identity and more than one hundred and fifty supporting organisations.

Choose it when the other side is a different team or company, the work takes a while and you should not see their internals. Inside one codebase, a function call or your own graph is simpler. LangGraph subgraphs do not need a network protocol to talk to each other.

## What to do with this, and when to ignore it

Start with function calling. Move a tool behind MCP when a second application needs it, or when you want to use an application you did not write.

Design a server around tasks, not around your database tables. A handful of well named tools that match what someone wants to do works better than dozens of thin wrappers over endpoints. Return little and return it clearly.

Write a skill when you notice you are repeating the same instructions.

Treat all third party servers and skills as untrusted. Pin versions. Read the descriptions, since they are instructions to your model. A server whose descriptions change after you approved it is a known trick. Give each connection the least access that works and require approval for actions that change things.

Never pass a user's token straight through to another system just because you have it. Each service should receive a credential meant for it.

Follow the deprecation dates if you run servers built against older versions.

The qualifier: protocols solve connection problems, not quality problems. A badly described tool is still badly described over MCP. And if you have one application and three tools, adding a protocol is ceremony.

## Scenarios where this pays off

### The agent never uses the right tool

The symptom is that a connected tool sits unused. The mechanism is that the model chooses from descriptions alone. The fix is to rewrite the description in terms of the user's intent, with an example of when to use it.

### Context is full before work starts

The symptom is slow, costly first turns with several servers connected. The mechanism is that every tool definition is loaded. The fix is to connect fewer, merge tools, or load definitions on demand.

### Remote server fails behind a load balancer

The symptom is errors that appear only with more than one instance, on an older server. The mechanism is session state held in one process. The fix is explicit handles and shared storage, or moving to the stateless revision.

### A document makes the agent act

The symptom is an unexpected tool call after reading outside content. The mechanism is prompt injection combined with a powerful tool. The fix is to limit what can be done after untrusted content is read and to require human approval.

### Everyone has tools but nobody follows the process

The symptom is correct calls in the wrong order. The mechanism is missing procedure, not missing capability. The fix is a skill.

## Questions to answer out loud

What is the difference between MCP and A2A?

Pause and answer.

MCP connects an agent application to tools and data that it controls step by step. A2A delegates a whole task to another agent whose internals are hidden.

What is the difference between a tool and a skill?

Pause and answer.

A tool is an action the code performs. A skill is written guidance, possibly with scripts, on how to carry out a task.

Why does a stateless core matter?

Pause and answer.

Any instance can serve any request, so ordinary load balancing and scaling work without sticky sessions or shared session storage.

What is progressive disclosure?

Pause and answer.

Only names and descriptions are loaded at first, then full instructions when relevant, then extra files when needed, which saves context.

What are the main risks of a third party server?

Pause and answer.

Instructions hidden in descriptions or results, overly broad permissions, changes after approval and, for local servers, code running with your access.

## The practice problem

Under an hour. Write a tiny MCP server with the official Python kit that exposes one read only tool over a local file, and connect it to any client you use.

Before starting, write down the exact question you will ask and whether you expect the model to pick the tool.

Ask five differently worded questions. Then weaken the description to one vague word and ask them again.

You pass if the prediction came first, you recorded tool selection for all ten attempts and you can explain the difference. You fail if you only tested by naming the tool in your question.

## The thirty-second version

MCP is a standard way to offer tools and data to agent applications, and its 2026 revision made the core stateless. Skills are folders of instructions loaded only when relevant. A2A lets separate agents delegate tasks using published agent cards. Use plain function calls until sharing forces a protocol. Treat anything third party as untrusted input with real permissions attached.

## Sources, for reading, not listening

- Model Context Protocol blog, the 2026-07-28 specification: https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent Skills overview: https://agentskills.io/home
- Linux Foundation, A2A first year announcement, April 2026: https://www.linuxfoundation.org/press/a2a-protocol-surpasses-150-organizations-lands-in-major-cloud-platforms-and-sees-enterprise-production-use-in-first-year

Connected docs in this section: 06-building/02_structured_outputs_and_tool_calling.md, 07-agents/02_agent_architectures_and_multi_agent.md, 09-safety/01_prompt_injection_and_agent_security.md
