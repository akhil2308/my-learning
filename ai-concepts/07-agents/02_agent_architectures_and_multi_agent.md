# Agent architectures and multi-agent systems

## The short version

A multi-agent system is one job split across several model-driven loops. Each loop has its own instructions, its own tools and its own running conversation, and there is a rule for who gets to act next and what each one gets told. A router sends a request to the right specialist. A supervisor hands out pieces of work and collects the answers. A swarm lets specialists pass the conversation among themselves.

People bother because one agent with forty tools and a prompt the length of a novel gets confused. It picks the wrong tool, forgets a rule buried in paragraph nine, and its context fills with things that have nothing to do with the current step. Splitting the job gives each agent a narrow brief and a clean working space.

The catch is that every split is a boundary, and every boundary is a place where information gets dropped or reworded. A multi-agent system also burns far more tokens than a single agent, because every agent re-reads its own prompt and tool list and whatever context it was handed. The whole skill of this topic is knowing when the narrow brief is worth the lost information and the bigger bill.

## The problem it solves, and where you meet it

Picture an internal assistant on your agent-building platform. Users ask it things like "why did my workflow fail last night", "roll back the deployment for the payments team", and "open a ticket for this". You start with one LangGraph agent and keep adding tools: list deployments, fetch logs, read workflow configs, edit configs, trigger rollbacks, search docs, open tickets, check quotas. By the time you have about thirty tools, it starts calling the docs search when it should fetch logs. It also forgets the rule that rollbacks need a confirmation.

The instinct is to split by job title. You build a supervisor and six specialists: a deployment agent, a logs agent, a config agent, a ticket agent, a docs agent and a quota agent. Single-domain questions get better at once. Then a user writes: "The workflow I deployed this morning for the payments team keeps failing, roll it back and open a ticket with the error." The supervisor routes to the deployment agent with the instruction "roll back the failing workflow". The words "this morning" and "payments team" are gone. The deployment agent picks the most recently failing workflow, which belongs to someone else, and rolls it back. The ticket agent then gets "open a ticket about the rollback" and writes a ticket with no error message, because it never saw the logs. Latency has tripled, and the token bill per conversation has gone up several times.

The real cause is not that any one agent is weak. Each specialist did the right thing with what it was given. The failure is that the supervisor compressed the user's message into a short instruction, and the compression threw away the facts that mattered. There is a second cause too: two agents made decisions about the same piece of work without seeing each other's reasoning. Cognition, the company behind the Devin coding agent, put this sharply in a June 2025 essay: actions carry implicit decisions, and conflicting decisions carry bad results.

The fix is to split by context, not by job title. You keep the agents that genuinely need different tools and policies, and merge the ones that need the same facts. The supervisor writes a structured brief for each delegation, not a one-line paraphrase. The brief carries the objective, the identifiers it has already resolved, the constraints and the expected output shape. Read-only work, like searching logs and docs, fans out in parallel. Write actions, like the rollback and the ticket, happen in one agent that holds the whole picture.

You meet this anywhere agents get composed. It shows up in LangGraph supervisor graphs, in the handoffs of the OpenAI Agents SDK and in customer support triage bots. It shows up in Anthropic's multi-agent research system, and in every platform that lets users wire agents together, which includes yours.

The judgment this buys you is telling apart two failures that look identical in a trace. One is "the model could not do this step". The other is "the model never received the information it needed for this step". The first calls for a better model or a better prompt. The second calls for a different architecture, and no amount of prompt tuning on the specialist will fix it.

## How it works

Start with a single agent. It is a loop: the model reads a list of messages, decides to call a tool or answer, the tool result is appended, and the loop repeats until the model answers or a limit stops it. The agent loop has its own doc in the agents folder, so here we only build on it.

A multi-agent system has several of these loops, and the first design choice is topology: which loop holds control at any moment. In a router, a classifier step looks at the request once and starts exactly one specialist. In a supervisor design, one loop stays in charge and calls the others. In a handoff design, control moves: the active agent changes, and the new agent talks directly to the user.

The second choice is the mechanism of transfer, and there are two. The first is the agent as a tool. The supervisor's model emits a tool call named something like "ask the logs agent", with an argument that is a task description. Your code runs the logs agent to completion on that description and returns its final answer as the tool result. The supervisor never stops being in charge. The second mechanism is the handoff. The active agent calls a transfer tool, and instead of returning a result, the call changes a piece of state that says which agent is active. In LangGraph this is a command object that bundles a state update with a destination node. When it targets the parent graph, control jumps out of the current agent's subgraph and into a sibling agent. The next turn of conversation runs in the new agent.

The third choice is what context crosses the boundary, and this decides whether the system works. There are three options. You can pass the full shared message history, so the new agent sees everything every agent has said. That is the default in several prebuilt LangGraph patterns. It preserves facts, but the history grows with every agent's internal chatter, and every agent pays to re-read it. You can pass a filtered history, such as only the user's messages and the last result. Or you can pass a written brief. The supervisor composes a fresh, self-contained task description, and the sub-agent starts with a clean context containing only that brief. The brief is the cheapest and cleanest option, and also the most dangerous one, because whatever the supervisor forgets to write is gone.

The fourth choice is what comes back. A sub-agent might explore with tens of thousands of tokens internally but return a condensed summary. Anthropic's context engineering guidance gives a typical size of one to two thousand tokens. The return can be free text, a structured object that matches a schema, or a write into a shared state field that the supervisor reads. Structured returns are easier to check and easier to trace.

The fifth choice is termination. Somebody has to decide the job is done. In a supervisor design, only the supervisor should be able to end the run. In a handoff design, the active agent ends the turn by answering the user. Without a clear rule, two agents can hand control back and forth until LangGraph's recursion limit stops the run.

The last piece is cost, because it follows from the mechanism. Every model call re-reads the agent's system prompt, tool definitions and context. A supervisor that calls three sub-agents pays for its own calls plus each sub-agent's full loop. Anthropic reported in June 2025 that agents use about four times the tokens of a chat interaction, and multi-agent systems about fifteen times. In their research system, a lead agent on Claude Opus four with sub-agents on Claude Sonnet four beat a single Opus four agent by about ninety percent on their internal research evaluation. On the BrowseComp benchmark, token usage alone explained about eighty percent of the variance in performance. That is the honest summary. Much of what multi-agent buys you is the ability to spend more tokens usefully in parallel, across more context windows than one agent could hold. Parallel sub-agents cut their research time by up to ninety percent on complex queries, because wall-clock time is set by the slowest branch, not the sum.

## The picture to hold in your head

Hold the phone line of a large bank's customer service centre.

When you call, a menu asks what you need and sends you to cards, loans or fraud. That is a router: one classification, one destination, no ongoing management. When the cards department picks up and you talk to them from then on, you have been handed off. The specialist owns the conversation now. When instead the first person you speak to says "let me check with the fraud team, please hold", and comes back with an answer, that person is a supervisor using a specialist as a tool. You never speak to the fraud team, and the person you started with gives you the final answer.

What crosses the boundary is the famous pain of call centres. If the transfer passes nothing, the new agent asks for your account number again. That is a handoff with no context. If the transfer passes a short note, "customer has a card problem", you have to re-explain the details. That is a lossy brief. If the new agent can read the full transcript of the call, they are fully informed, but they spend the first minutes reading. That is the shared full history and its token cost. The good call centres use a structured case note: account, issue, what has been tried, what the customer wants. That is the structured brief this doc keeps recommending.

The return path maps too. The fraud team tells your agent "the charge is legitimate, it is a recurring subscription". They do not read out their whole investigation. That is the condensed summary. Termination maps as well: the call ends when the person who owns the conversation says goodbye, not when some back-office team finishes their part.

The analogy gets right the core point, that information lost at a transfer is the main failure, and it gets right the difference between being transferred and being put on hold. It breaks in two places. First, human specialists can ask a quick clarifying question, and they share a lifetime of common sense about what "this morning" means. A sub-agent with a clean context usually cannot go back to the caller, and has only what is written in its brief. Second, a human supervisor can only put you on hold for one department at a time. A software supervisor can consult ten specialists at once, and its bill grows with each one. Keep both breaks in mind. The first is why briefs must be more explicit than any human note. The second is why parallelism is the strongest reason to go multi-agent.

## The types, from simple to deep

### The zero option: one agent with good tools

Before any architecture, there is the baseline: one agent, a well-written prompt, and a moderate set of clearly named tools. In the call centre, this is one skilled generalist who can see every system. It has no boundaries, so it loses no information at transfers. Its costs are context growth over long tasks and tool confusion as the tool list grows. Both OpenAI's orchestration guide and LangChain's multi-agent docs say to start here. They split only when a specialist meaningfully improves isolation of tools or policy, prompt clarity or trace readability. Pick this whenever the task is sequential, the tools number in the low dozens, and the facts all need to be in one head.

### Router

A router is a single classification step, either a small model or a structured-output call, that picks one or more specialist agents and starts them. There is no ongoing manager loop at the top. This is the phone menu. You pick it when requests fall into clearly separate domains with different tools and knowledge, like a billing assistant and a technical assistant behind one chat box. It is cheap: one extra call. Its weakness is that it decides once. A request that drifts from billing into a technical problem halfway through the conversation is stuck with the wrong specialist, unless you route every turn. A router can also send one query to several agents in parallel and merge the results, which suits questions spanning independent knowledge areas.

### Handoffs

In a handoff design, the active agent decides to transfer and calls a transfer tool, and the specialist takes over the conversation. This is being transferred to the cards department. The OpenAI Agents SDK makes this a first-class concept, and LangGraph implements it with handoff tools that return a command to switch the active node. You pick handoffs when a specialist should fully own a branch of work and talk directly to the user, like a refunds agent that runs its own policy and its own confirmation steps. The cost is context management on every transfer, and the risk of ping-pong between agents whose transfer descriptions overlap. Handoffs do not parallelise: only one agent is active at a time.

### Supervisor with agents as tools

The supervisor stays in charge and calls specialists as tools, each running to completion on a task description and returning a result. This is "please hold while I check with the fraud team". The OpenAI Agents SDK calls it agents as tools, and LangChain's current docs call it the subagents pattern. As of late 2026, the older prebuilt LangGraph supervisor library is described in LangChain's migration guide as no longer actively maintained. The recommended replacement is a main agent that wraps each worker agent as an ordinary tool function. You pick this when one voice should synthesise the final answer and specialists do bounded jobs. It is the shape most of your production supervisor graphs already have. The cost is that every delegation goes through the supervisor's model, which adds calls and latency, and the brief is the only channel to the worker.

### Planner and executor

Here one model call produces an explicit plan, a list of steps, before any action, and executors carry the steps out. Often there is a replanning step that revises the plan after each result. In the call centre, it is the supervisor writing a checklist for the case before anyone picks up a phone. You pick it for long tasks where the steps are knowable in advance, like a data migration across several systems, because the plan gives you something to show the user, to approve and to trace. The cost is that plans go stale. The first result often reveals that step four is wrong. A planner that cannot replan cheaply ends up executing a fiction.

### Orchestrator with parallel workers

This is the supervisor pattern with fan-out: the lead agent spawns several sub-agents at once, each with a clean context window and a narrow brief, and merges their results. Anthropic's research system is the clearest published example. A lead researcher plans, saves its plan to memory so it survives truncation, and spawns parallel search sub-agents. It merges their findings and decides whether to spawn more. A separate citation agent then attributes claims to sources before the answer goes out. In the call centre, it is a supervisor who can put you on hold with six departments at the same moment.

Anthropic found the briefs mattered enormously. Without a clear objective, output format, tool guidance and task boundaries in each brief, sub-agents duplicated each other or left gaps. Pick this for breadth-first, read-heavy work where the branches are truly independent: research, searching many log sources, auditing many repositories. It is the most expensive pattern per task. It is worth it only when the task is valuable enough to justify roughly an order of magnitude more tokens.

### Hierarchical

A hierarchy is supervisors of supervisors: a top agent delegates to team leads, which delegate to workers. In the call centre, it is a floor manager over team leads over agents. You pick it when one supervisor would need too many specialists to choose well among. The cost compounds: each level is another lossy brief and another round of calls. LangChain's migration guide suggests flattening nested supervisors into one where possible, or wrapping a middle tier as a single tool. In practice, two levels is usually the most worth building.

### Swarm

In a swarm, there is no central supervisor. Each agent can hand off directly to any peer it knows about. The system remembers which agent was last active, so the next user message goes straight back to it. In the call centre, it is specialists who transfer you among themselves without going back to reception, and who pick up again when you call back. LangGraph has a swarm library for this. You pick it for conversational products where different phases of a conversation belong to different specialists and a supervisor would only add latency. The cost is debuggability: control flow emerges from each agent's transfer decisions, so loops and dead ends are harder to predict and harder to test.

### Generator and critic

A last family pairs an agent that produces work with an agent that judges it: an evaluator that tests the output and sends it back with specific complaints. It is less about dividing labour and more about checking it, and it works because a separate judge is easier to make sceptical than a producer is to make self-critical. This pattern matters most for long-running agents. The doc on harness engineering and long-running agents in this folder covers it in depth.

### Why these fail: the evidence

A NeurIPS 2025 paper, "Why Do Multi-Agent LLM Systems Fail?", annotated more than sixteen hundred traces from seven popular multi-agent frameworks. It sorted failures into fourteen modes in three groups: system design issues, misalignment between agents, and weak task verification. Its headline finding was that multi-agent systems often show only small gains over single agents on popular benchmarks. In call-centre terms, most failures were bad org charts, bad transfers and nobody checking the work, not dim specialists.

## What to do with this, and when to ignore it

Default to one agent. Split only when you can name the specific thing the split buys: a tool set too large to choose among, a policy that must be isolated, a context that will not fit, or independent branches that can run in parallel.

When you do split, draw the boundaries around shared context, not around job titles. Two capabilities that always need the same facts belong in one agent, even if they feel like different departments. In your platform assistant, rollback and ticket creation both need the failing workflow's identity and its error. They belong together.

Parallelise reads and keep writes in one place. Harrison Chase of LangChain summarised the Cognition and Anthropic positions this way in June 2025. Read-heavy multi-agent systems are much easier to make work than write-heavy ones. Parallel reads that disagree can be reconciled, while parallel writes that disagree produce broken artefacts. Anthropic's own research system researches in parallel but has a single agent write the final report.

Write briefs as if the receiver were a capable contractor who has never heard of your company. Include the resolved identifiers, the constraints, the definition of done and the output schema. Make sub-agents return structured results, not chatty prose.

Give exactly one agent the power to end the run. Put a hop counter in graph state, and treat hitting it as a bug to trace, not a timeout to raise.

Budget tokens per architecture before you ship, and trace every delegation as its own span, with the brief as an attribute. The tracing doc in the quality folder covers the span layout.

The qualifier: if your agent is low-volume, low-value or mostly sequential, a multi-agent design is complexity you will pay for in debugging time and get nothing back. If your tool count is modest and one context window holds the task, chasing architecture is wasted effort. Spend that time on tool descriptions and evals instead. And if the task is mostly writing one coherent artefact, like a single code change, Anthropic's own write-up warns that it has fewer truly parallel parts than research.

## Scenarios where this pays off

### The recursion limit error

The symptom is a LangGraph run that dies with a recursion limit error after dozens of steps, and a trace that shows the supervisor and the config agent passing control back and forth. Underneath, the config agent's transfer description and the supervisor's routing rule overlap. The config agent decides the request is really about deployments and hands back. The supervisor decides it is about configs and hands forward. Neither has a termination condition for "I cannot do this". The fix is to give each specialist an explicit way to return a failure result instead of transferring, to keep a hop counter in state that the supervisor checks, and to make the supervisor the only node that can route to the end.

### The user asked twice for the same identifier

The symptom is user complaints that the assistant asks for the workflow ID twice in one conversation. Underneath, the first agent resolved the ID from the conversation, but the handoff passed only the last message, so the second agent never saw it. The fix is to stop relying on message history for facts that matter. Resolved entities, such as workflow ID, tenant, environment and time window, go into typed fields in graph state, and every agent's prompt is built from those fields.

### The token bill that grew with every agent added

The symptom is a cost dashboard showing that average tokens per conversation doubled when you added a fourth specialist, though that specialist is rarely used. Underneath, every agent receives the full shared message list, including every other agent's internal tool calls. Each new agent adds chatter that all the others re-read on every call. The fix is private scratch space per agent: each sub-agent works in its own message list and writes back only its condensed result. Then measure again. You should see cost scale with the agents actually invoked, not with the number of agents that exist.

### Parallel workers doing the same work

The symptom is a fan-out of three log-search sub-agents returning nearly identical findings, and an incident summary that is slow and repetitive. Underneath, each brief said "find the cause of the failure", so all three searched the same service first. The fix is the one Anthropic describes: briefs with explicit boundaries. One searches the workflow engine logs for the time window, one searches the deployment history, one searches the upstream API's error rates. Each states what not to cover.

### Two agents edit one config

The symptom is a workflow config that ends up in a state nobody asked for, with a valid structure but contradictory settings. Underneath, the supervisor delegated "increase the timeout" to one agent and "add a retry policy" to another in parallel. Each read the config, changed its part and wrote the whole thing back, and the second write erased the first. The fix is to keep all writes to one artefact in a single agent, or serialise them with optimistic concurrency, rejecting a write whose version is stale. Treat parallel writers as the architecture smell they are.

## Questions to answer out loud

What is the mechanical difference between a handoff and calling an agent as a tool?

Pause and answer.

Calling an agent as a tool runs the sub-agent to completion on a task description and returns its final output as a tool result to the caller, which stays in control and gives the final answer. A handoff changes the active-agent state, so the next turn runs in the new agent, which owns the conversation and talks to the user directly. In LangGraph, the handoff is a command that combines a state update with a jump to another node, often in the parent graph.

Why did Anthropic's research system beat a single agent by so much, and what does that tell you about where multi-agent helps?

Pause and answer.

Parallel sub-agents, each with a clean context window, let the system spend far more tokens usefully than one agent could fit in one window. On BrowseComp, token usage alone explained about eighty percent of performance variance. So multi-agent helps most when the task is breadth-first and read-heavy, with independent branches, and valuable enough to justify roughly fifteen times the tokens of a chat.

A specialist agent did the wrong thing. How do you tell whether to fix the specialist or the architecture?

Pause and answer.

Read the exact input the specialist received, its brief or message list, in the trace. If the facts needed to act correctly were present and it still acted wrongly, fix the specialist's prompt, tools or model. If the facts were missing or reworded, the specialist behaved correctly on bad input, and the fix is the brief, the state fields or the boundary.

Why are read-heavy tasks easier to split across agents than write-heavy ones?

Pause and answer.

Parallel reads that disagree produce extra information a single synthesiser can reconcile. Parallel writes each embed implicit decisions about the same artefact, such as style, structure and assumptions. When those decisions conflict, the merged artefact is inconsistent, or a later write silently overwrites an earlier one.

What does a swarm cost you that a supervisor does not?

Pause and answer.

Predictability. In a swarm, control flow emerges from each agent's own transfer decisions, and the last active agent is remembered across turns. Loops, dead ends and the path a given request takes are harder to predict, test and trace. A supervisor centralises routing in one place you can read, evaluate and cap.

## The practice problem

Build two versions of a small assistant in LangGraph against a local mock of your platform. The mock has eight tools as plain Python functions returning canned data: list deployments, get logs, get config, update config, rollback, search docs, open ticket and get quota. Version one is a single agent with all eight tools. Version two is a supervisor with two sub-agents called as tools: an investigation agent with the four read tools, and an action agent with the four write tools. The supervisor passes a written brief to each.

Write twenty test requests with known correct outcomes. Make at least eight of them span both reading and acting, like "find why the payments workflow failed this morning and roll it back". Score each run as correct or not by checking which tools were called with which arguments.

Before you run anything, write down three predictions. First, the ratio of the supervisor's average total tokens to the single agent's. Second, which version will score higher. Third, which kind of request will fail most in the supervisor version. Then run both versions on all twenty requests with the same model, and record total tokens and correctness per request from your traces.

You pass if your predicted token ratio is within fifty percent of the measured ratio, and your predicted winner on correctness is right. If either is wrong, you fail. Then read the traces of every supervisor failure and label each one as missing information in the brief or a wrong action on complete information. That labelling is the skill this doc is about.

## The thirty-second version

A multi-agent system is several agent loops plus a topology that decides who holds control and a rule for what context crosses each boundary. Calling an agent as a tool keeps the caller in charge and returns a result, while a handoff switches the active agent so the specialist owns the conversation. Most multi-agent failures are information lost at boundaries, so split around shared context, not job titles, and pass structured briefs rather than paraphrases. Multi-agent mostly buys parallel token spend across clean context windows, which pays off for breadth-first read-heavy work and costs roughly fifteen times the tokens of a chat. Parallelise reads, keep writes to one artefact in one agent, and let exactly one agent end the run. Start with one agent and split only when you can name what the split buys.

## Sources, for reading, not listening

- Anthropic, How we built our multi-agent research system, June 2025: https://www.anthropic.com/engineering/multi-agent-research-system
- Cognition, Don't Build Multi-Agents, June 2025: https://cognition.com/blog/dont-build-multi-agents
- LangChain, How and when to build multi-agent systems, June 2025: https://www.langchain.com/blog/how-and-when-to-build-multi-agent-systems
- LangChain docs, multi-agent patterns: https://docs.langchain.com/oss/python/langchain/multi-agent
- LangChain docs, LangGraph supervisor and swarm prebuilts: https://docs.langchain.com/oss/python/multi-agent-prebuilts
- LangChain docs, migrating from langgraph-supervisor: https://docs.langchain.com/oss/python/migrate/langgraph-supervisor.md
- OpenAI, Agents SDK orchestration and handoffs: https://developers.openai.com/api/docs/guides/agents/orchestration
- Anthropic, Effective context engineering for AI agents, September 2025: https://anthropic.com/engineering/effective-context-engineering-for-ai-agents
- Cemri et al., Why Do Multi-Agent LLM Systems Fail?, arXiv 2503.13657: https://arxiv.org/abs/2503.13657v3
- Related docs in this section: 07-agents/01_what_an_agent_is.md, 07-agents/04_harness_engineering_and_long_running_agents.md, 08-quality/04_observability_and_tracing.md
