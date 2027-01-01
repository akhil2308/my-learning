# Sync Engines and Local-First Apps

## In one breath

A sync engine is the machinery that keeps a copy of your app's data right inside the user's browser or phone, and quietly keeps that copy in step with the server and with everyone else's copies. The app reads and writes the local copy, so every click feels instant, and the engine takes care of sending changes up, pulling other people's changes down, and sorting out what happens when two people change the same thing. Local-first is the wider idea that the data on your device is a real, first-class copy, not just a cache of the cloud, so the app keeps working even when the network does not. People want it because apps built this way feel fast, work offline, and make real-time collaboration almost free.

## The problem it solves

Picture an engineering team in Bangalore using a normal web issue tracker. You click on an issue. A spinner appears while the browser asks the server for it. You change the status from "In progress" to "Done." Another spinner while the request goes to the server, the server writes to Postgres, and the response comes back. Someone else on your team has the same board open. They do not see your change until they refresh, or until a polling timer fires thirty seconds later. Now you get into a lift with bad signal. Every click shows an error toast. Each single action costs a round trip of perhaps 100 to 300 milliseconds from India to a server in the United States, and a product that makes you wait 200 milliseconds on every click feels heavy, no matter how well it is designed.

Now think about what the team did to make it feel better. They added optimistic updates by hand: change the UI first, send the request, and roll back if it fails. They added a WebSocket to push changes to other viewers. They added a Redux or React Query cache. Each feature gets its own version of this dance, each written slightly differently, with bugs where a rollback leaves the UI in a weird state, or two tabs disagree, or a late response overwrites a newer change.

A sync engine turns that scattered, per-feature effort into one layer. You write to a local store. The UI updates in the same frame. The engine persists the change, sends it to the server, receives everyone else's changes, and reconciles. Features stop needing their own networking code.

Where it is used in practice: Figma built a multiplayer system so many people can edit one design file at the same time, and later a separate real-time data service called LiveGraph for comments and other file data. Linear, the issue tracker, is famous for being built on its own sync engine, and calls itself local-first: each client keeps its own database. Notion shipped an offline mode in August 2025 that moves offline pages onto a Conflict-free Replicated Data Type, or CRDT, data model. Google Docs has used operational transformation for collaborative editing since well before any of these. And a new generation of tools packages this for everyone else: Zero from Rocicorp, ElectricSQL, PowerSync and Convex, alongside CRDT libraries like Yjs and Automerge.

## Building the picture

Let us build a sync engine from nothing, one problem at a time.

### Step one: the classic request-response app

Start with what you know. The browser holds nothing of importance. Every read is a request to an API, and every write is a request that waits for the server to say yes before the UI changes. The server and its database are the only truth.

This is simple and correct. The trouble is latency. Every interaction pays a network round trip, and the user watches spinners. It also breaks completely offline.

### Step two: optimistic updates

The first fix is to stop waiting. When the user marks an issue "Done," change the UI immediately, then send the request in the background. If the server rejects it, undo the change and show an error. This is an optimistic update: you optimistically assume success.

This makes the app feel fast. But notice what you now have. The client has its own idea of the state that can be ahead of the server. You have two versions of the truth, a confirmed one and a predicted one. Managing the gap between them is the whole game from here on.

### Step three: a client-side store

If you do optimistic updates everywhere, you need somewhere to keep the client's version of the data. So you build a client-side store: a normalized set of objects in memory, like a tiny database, keyed by id. Issues, projects, users, comments, each stored once. Every part of the UI reads from this store and re-renders when the objects it reads change.

Now reads become instant too. Open an issue you have seen before, and it is already in the store. No spinner.

Then you make the store persistent, saving it to IndexedDB in the browser or SQLite on a phone. Now when the user reloads the app, it starts with data already on screen, and fetches only what changed since last time. Your app has quietly become a database replica.

### Step four: who is the boss? Server authority

With copies on every device, someone must decide what the final truth is. The most common answer, and the one Figma and Linear both chose, is server authority. The server holds the authoritative copy. Clients are allowed to predict and show their own changes immediately, but the server decides the official order of all changes and whether each one is allowed. If the server rejects a change, say because you lost permission to edit that project, the client must roll its prediction back.

The alternative is fully peer-to-peer, where no one is the boss and copies must merge on their own. That is the world of CRDTs, which we will get to. For most business apps, a central server that decides is simpler and gives you a natural place for permissions and validation.

### Step five: send operations, not whole objects

So far, how does a change travel? The naive way is to send the whole object: "here is issue 42, with all its fields." But if two people edit different fields of issue 42 at the same time, one person's whole-object write will overwrite the other's field. So sync engines send small operations instead: "set issue 42's status to Done," "set issue 42's assignee to Priya." Each operation is a tiny, named change.

Now you can keep a queue of pending operations on the client: changes you have made locally but the server has not yet confirmed. Because the queue is saved to disk, changes made offline survive a reload and go up when the network returns.

### Step six: an ordered log on the server

On the server side, every accepted operation is given a position in one ordered sequence, a log. Each entry gets an increasing number, a sync id. Think of it as a ticket number at a bank counter. Clients remember the last number they have seen. When a client reconnects after being away, it simply says, "I have everything up to 18,204,551, send me what came after." The server sends the missing entries, often called a delta. This is the same idea as database replication, where a replica tracks its position in the primary's write-ahead log.

Linear describes exactly this in a 2026 engineering post. When a client reconnects, it sends a checkpoint with the id of the last change it applied, and delta sync returns only the changes after that point, as entries in an ordered log that clients replay locally.

### Step seven: reconciling predictions with the truth

Now the subtle bit. Your client has the confirmed state, up to sync id N, plus a queue of pending local operations, shown optimistically on top. A new batch of confirmed operations arrives from the server, some from other people and maybe one of your own now confirmed.

The clean way to handle this is what multiplayer game programmers call server reconciliation. Take the confirmed state. Apply the new confirmed operations from the server. Then re-apply your still-pending local operations on top. It is like a git rebase: the server's history is the main branch, and your unconfirmed changes are replayed on top of the latest main. Replicache, one of the early general-purpose sync engines, describes its conflict handling in exactly these terms, pointing to client-side prediction in multiplayer games.

A simpler variant, used by Figma for its design properties, is this: if the server sends a change to a property that you have an unacknowledged local change to, ignore the server's value for now, because your own change is the most recent one you know about and will overwrite it anyway once confirmed. This avoids the flicker of your edit jumping back and forth.

### Step eight: what happens when two people change the same thing?

We have been skating past the hardest question. Two people set the same issue's title at the same moment. What wins?

The simplest answer is last-writer-wins, or LWW. Whoever's change the server orders last wins, and the other is overwritten. With a central server, "last" just means "later in the server's log." Figma uses exactly this, at the level of individual properties. Changing different properties never conflicts. Changing the same property on the same object means the last value the server receives wins.

For most fields in most apps, like a status, an assignee, a color, or a position, LWW is fine. Users rarely edit the same field at the same instant, and when they do, one of them just sees the other's choice.

But LWW is terrible for text. If two people type into the same paragraph at once and the paragraph is one property, one person's typing vanishes. For collaborative text you need a way to merge character-level edits. That is where operational transformation, OT, and CRDTs come in, which we will cover in depth below.

### Step nine: you cannot download everything

The early version of this idea, used by Linear when it was small, is to download the whole workspace to the client at startup. That works for a startup with a few thousand issues. It does not work for a company with millions of issues, years of history and strict permissions. So the next piece is partial replication: each client holds only the subset of data it needs and is allowed to see.

How you pick the subset is where modern tools differ most. You can define groups by permission, such as "everything in teams I belong to." You can define rules on the server, such as "sync rows where the owner is the current user." Or you can let the client's own queries decide, so whatever the UI asks for gets synced and kept live. And you can lazily load large or rarely needed data, like old archived issues or long comment threads, only when someone opens them.

Partial replication brings its own headaches. If you have only part of the data, a local query might return an incomplete answer, and the engine must know whether a local result is complete or still needs the server. Permissions can change: if you are removed from a team, the engine must delete that team's data from your device.

### Step ten: pushing changes in real time

The last piece is delivery. The client keeps a long-lived connection to the server, usually a WebSocket, sometimes long-polling or Server-Sent Events. When a new operation lands in the server's log, the server pushes it to every connected client whose subset includes that object. On the server, this means answering a hard question fast: "for this changed row, which of the 50 thousand connected clients care?" That fan-out problem is where sync engines meet serious backend engineering, as Figma's and Linear's write-ups show.

### The full picture

So now you hold the whole thing. The client keeps a persistent local store, a normalized mini-database, holding the subset of data it needs. The UI reads only from that store, so everything is instant. Writes are small operations, applied to the local store at once and added to a persistent pending queue. The queue drains to the server, which is the authority: it validates each operation, assigns it a place in an ordered log, and pushes it out to every client that cares. Clients track their position in that log and, on reconnect, fetch only the changes after it. When confirmed changes arrive, the client rebases its pending operations on top. Conflicts on simple fields use last-writer-wins, and collaborative text uses OT or a CRDT. Everything else in this doc is detail hung on that frame.

## The mental model

Think of a large family's shared notebook of household expenses, with a copy for every member.

Each family member carries their own photocopy of the notebook. That is the local store. When you buy groceries, you write the expense in your own copy immediately in pencil. That is the optimistic update. You do not wait to phone anyone. You also jot it on a sticky note of "things to tell Amma." That is the pending operation queue.

Amma keeps the master notebook in ink. She is the server, the authority. When you call her, she reads your sticky notes and writes each entry into the master book in the order she hears them, numbering each line. That numbered master book is the server's log. If she disagrees with one of your entries, say you were not allowed to spend from the festival fund, she tells you and you erase your pencil entry. That is the server rejecting an operation and the client rolling back.

When you have been away at college for a week, you do not photocopy the entire master book again. You tell Amma, "I have everything up to line 412," and she reads you only lines 413 onwards. That is delta sync. After copying those in ink, you re-write your own still-unreported pencil entries at the bottom. That is rebasing pending changes.

If you and your brother both changed the amount for the same electricity bill, whoever Amma heard last wins. That is last-writer-wins. But if you are both writing a shared shopping list line by line, Amma needs a smarter way to merge both of your additions without losing anyone's items. That is where OT and CRDTs come in. And a cousin who only handles school fees carries a copy of just the school pages. That is partial replication.

The takeaway worth remembering: a sync engine gives every user a personal copy to write on instantly, and a single authority that numbers every change so all the copies can catch up.

## The types, going deeper

Now we go deeper, from the most intuitive approach to the most technical. First the conflict-resolution strategies, then the engines you can use today.

### Conflict strategy one: last-writer-wins registers

What it is: each field is a register that holds one value. When two writes conflict, the one with the later order wins. With a central server, order is simply the server's log order. Without a central server, each write carries a timestamp, and you need timestamps that are comparable across machines. Wall clocks drift, so systems use a Lamport clock, which is a counter that each machine bumps and passes along so causally later events always get bigger numbers, or a Hybrid Logical Clock, which mixes wall time with a logical counter so timestamps stay close to real time while respecting causality. Ties are broken by a replica id so every copy picks the same winner.

When to pick it: most fields in business apps. Status, assignee, due date, color, toggles.

What it costs: almost nothing. One timestamp per field.

How it fails: silent lost updates. If two people edit the same field, one edit disappears with no warning. Granularity matters enormously. LWW on a whole object loses far more than LWW per property, which is why Figma chose property-level LWW. Applied to a text paragraph, it drops someone's typing.

### Conflict strategy two: ordering with fractional indexes

A special case deserves its own section because it shows up in every list-based app: the order of items. Kanban columns, layers in a design, items in a to-do list. If you store order as positions 1, 2, 3, then inserting between 1 and 2 means renumbering everything after it, and two people reordering at once conflict badly.

Figma's answer is fractional indexing. Each item's position is a fraction between 0 and 1. To insert between two items, use the average of their positions: between 0.5 and 0.75, put 0.625. Moving an item changes only its own position, one property, so it is a simple LWW write. Figma uses arbitrary-precision fractions rather than 64-bit floating-point numbers, so repeated inserts never run out of precision. If two people insert at the exact same position, the server gives the second a unique position so no two items ever share one.

The known weakness is interleaving. If two people each insert several items into the same gap at the same time, their items can end up mixed together. Figma says this is acceptable for design layers, where users can fix the order, but it would be unacceptable in a text editor, where interleaved characters produce nonsense. Also notice one more Figma detail: they store an object's parent link and its position as one property, so a move between parents updates both together.

### Conflict strategy three: operational transformation

What it is: a technique for collaborative text where each edit is an operation like "insert 'x' at position 5," and when two operations happen concurrently, one is transformed against the other so both apply correctly.

Google described its protocol in a 2010 post on the new Google Docs. The server keeps a revision log, the complete history of processed changes. Each client tracks the last revision it received, its unsent changes, and at most one sent-but-unacknowledged change. In their example, Luiz types "Hello" into an empty document, which becomes revision 1. Then Luiz types " world" at position 6 while John, who has not yet seen "Hello," types "!" at position 1. When John's client receives "Hello," it transforms his pending "!" by shifting it 5 places. When the server receives John's change, it has already committed " world" as revision 2, so it transforms John's change again, shifting it by 6, and stores it as revision 3. Everyone ends up with "Hello world!"

When to pick it: centralized, real-time text editing where the server can order everything. It is mature and efficient for long documents.

What it costs: it is notoriously hard to implement correctly. The number of transform cases grows with the number of operation types, and getting every combination right for rich text is a large, subtle engineering effort. Figma's engineering blog puts it bluntly: OT is powerful but complicated, and since Figma is not a text editor it could get away with something simpler.

How it fails: bugs in transform functions cause documents to diverge between users, which is the worst possible failure for a collaboration tool. OT also generally relies on a central server to order operations, so it is not a fit for true peer-to-peer or long offline periods.

### Conflict strategy four: CRDTs

What it is: a Conflict-free Replicated Data Type is a data structure designed so that any two copies, after receiving the same set of changes in any order, end up in the same state automatically. No central server is needed to resolve conflicts, and no transform functions. Merging is built into the data type itself.

There are two flavors. State-based CRDTs ship the whole state and merge with a function that is commutative, associative and idempotent, meaning the order of merging does not matter and merging the same thing twice is harmless. Operation-based CRDTs ship individual operations, and require the operations to commute and be delivered reliably. In practice, modern libraries ship compact deltas of operations.

Some simple CRDTs make the idea concrete. A grow-only counter keeps one count per replica, and the total is the sum; merging takes the maximum per replica. An observed-remove set tags each added element with a unique id, so a concurrent add and remove of the same item resolves predictably: the add wins because the remove only removed the tags it had seen. The LWW register from strategy one is itself a CRDT.

The hard one is text, a sequence CRDT. The trick is to stop identifying characters by position, which shifts as people type, and instead give every character a permanent unique id, typically the replica id plus a counter. An insert says "put this character after the character with id X." Concurrent inserts after the same character need a deterministic tie-break so every copy orders them the same way. Algorithms like RGA and YATA are different recipes for that tie-break that avoid interleaving. Deleted characters usually stay behind as invisible markers called tombstones, so later operations that refer to them still make sense.

Yjs is the most widely used CRDT library on the web. Its docs describe shared types such as maps, arrays and text that can be edited concurrently and merge automatically. Its README says it implements a modified version of the YATA algorithm. It is network agnostic: providers plug it into a WebSocket server (y-websocket), peer-to-peer WebRTC, or persistence like y-indexeddb in the browser, and providers also carry "awareness" information such as who is online and where their cursor is. It has bindings for editors like ProseMirror, Tiptap, Monaco, Quill and CodeMirror. Its README lists adopters including Linear, Evernote, GitBook and JupyterLab, which is a nice hint that even a company with its own sync engine reaches for a CRDT when it comes to rich text.

Automerge is the other major library, from the same research world as the local-first essay. It records every change as a JSON-like document history. Its historical weakness was memory: Automerge 2 kept history compressed on disk but expanded it in memory. Automerge 3.0, released in July 2025, keeps the compressed columnar representation at runtime too, and the team reports memory cuts of over ten times. Their own striking example: pasting Moby Dick into a document used 700 megabytes in Automerge 2 and 1.3 megabytes in Automerge 3.

When to pick CRDTs: collaborative rich text, offline-heavy apps where edits must merge after long disconnections, and peer-to-peer or edge-replicated designs where no single server orders everything.

What they cost: metadata. Every character carries an id, and tombstones accumulate, so a document's internal size can be much larger than its visible text, although modern libraries compress this heavily. History can grow without bound unless you compact it. And CRDTs guarantee convergence, not intent: they will always produce the same result everywhere, but that result may not be what either user meant. Two people concurrently fixing the same typo differently can produce a word containing both fixes.

How they fail: permissions and validation are awkward, because the design assumes any replica can apply any change. If a client should not be allowed to change a field, something central still has to reject it. Schema migrations are hard when old clients keep producing old-shaped operations. And partial replication is hard, because a CRDT document is usually synced as a whole. This is why many business apps use a server-authoritative engine for their records and reserve CRDTs for the text fields inside them.

### A quick way to choose a conflict strategy

For records with fields, use server-ordered operations with property-level last-writer-wins. For ordering in lists, use fractional indexes. For collaborative rich text, use a CRDT like Yjs, or OT if you already have a central server and the expertise. For apps that must merge after days offline or without any server, use CRDTs throughout.

### Engine approach one: the hand-built, server-authoritative sync engine, Figma and Linear

What it is: a custom engine tightly fitted to one product's data model, with the server as authority and LWW-style rules.

Figma's multiplayer design is the clearest public example. A Figma document is a tree of objects, much like the HTML DOM: a root, pages, and nested objects, each with an id and a set of properties. Clients connect over WebSockets to a server cluster, and each multiplayer document gets its own server process that every editor of that document connects to. On open or reconnect, a client downloads a fresh copy of the document, then syncs changes over the socket. Figma explicitly says it is not using true CRDTs: because the server is the central authority, it can drop the decentralized machinery. Changes are property-level LWW. Local edits apply immediately, and incoming server changes that conflict with unacknowledged local edits are discarded to avoid flicker.

Figma's write-up also shows how messy trees are. Each child stores a link to its parent, so moving an object keeps its identity. Concurrent reparenting can create a cycle, where A becomes a child of B and B a child of A. The server rejects cycles, but a client may briefly see one; in that moment the objects vanish from the tree until the server's rejection arrives and they land in the right place. And undo in multiplayer is its own puzzle. Figma's guiding rule is that if you undo a lot, copy something, and redo back to the present, the document should not change.

Linear built its engine for a different shape of data: a graph of records like issues, projects, cycles and comments, with permissions. An independent engineer published a detailed reverse-engineering study of Linear's sync engine, which Linear's co-founder and CTO Tuomas Artman publicly praised as more complete than Linear's internal documentation. Treat it as a well-regarded outside description, not Linear's official spec. According to that study, models like Issue and Team are classes whose properties are made observable with MobX, so React components re-render when values change. Loaded models live in an object pool keyed by id. Each workspace gets its own IndexedDB database with a table per model and a table of cached transactions. Changes are packaged as transactions, such as create, update, delete and archive, cached in IndexedDB, batched, and sent to the server as GraphQL mutations. A monotonically increasing sync id orders changes, and on connecting over a WebSocket the client compares its last sync id with the server's and requests the missing delta packets. Bootstrapping comes in flavors: a full bootstrap when the client has nothing, a partial bootstrap that loads subsets by sync group, and a local bootstrap that loads from IndexedDB and then catches up. Sync groups, made of user, team and role ids, control which data and updates each client receives. Relations can load lazily on access. If the server rejects a transaction, the client rolls it back.

When to pick this approach: when you are building a product where the feel of instant interaction is the core of the product, you have a strong team, and your data model is stable enough to invest in. Most teams should not do this anymore; the tools below exist.

What it costs: years of engineering. Both Figma and Linear have had to re-architect parts of their sync infrastructure as they grew.

How it fails: at scale, the server-side fan-out and the reconnect path become the pain points, as the real-world section shows.

### Engine approach two: read-path sync from Postgres, ElectricSQL

What it is: Electric is a sync service that sits next to your Postgres, reads its changes through logical replication, and streams subsets of tables, called shapes, to clients over plain HTTP.

How it works: a client asks for a shape, defined by a table and optional filters, with `offset=-1`, meaning "give me everything from the start." Electric queries Postgres and returns the rows as insert operations, paginated through an `electric-offset` response header. When the client receives an "up-to-date" control message, it is caught up. From then on, the client makes live requests with its `offset` and the shape's `handle`, and the server holds the connection open until new changes arrive, a long-poll, or streams them over Server-Sent Events. If something happens that makes the client's copy invalid, a `must-refetch` message tells it to discard and resync.

The clever bit is that this is ordinary HTTP with `cache-control` and `etag` headers. The initial sync of a popular shape can be served from a CDN. Live requests can use a CDN's request collapsing, so a thousand clients waiting on the same shape at the same offset are served by one upstream request. Electric's docs say this is how it avoids holding a connection open per client.

What it does not do: writes. Electric's HTTP API is read-path only. You send writes through your own API, into Postgres, and they come back out to everyone through the shape stream. You handle optimistic updates on the client yourself, or use a client library that layers them on.

When to pick it: you have an existing Postgres app, want real-time reads with minimal change, and are happy to keep your existing write API and business logic.

How it fails: you own the gap between the optimistic state and the synced state. And shapes that are too broad send too much data; shapes that are too narrow multiply the number of streams.

### Engine approach three: Postgres to SQLite on the device, PowerSync

What it is: PowerSync is a service that replicates data from a source database into per-client SQLite databases on devices, with a write path that goes through your own backend. Its docs list Postgres, MongoDB, MySQL, SQL Server and Convex as sources.

How it works: you define sync streams, which are queries that say which data each client receives. The service partitions the data into buckets, one per unique value of a stream's filter, such as one bucket per user. Buckets store their latest state plus a history of operations, so a client can fetch only the changes it missed. Clients keep the data in SQLite and query it with ordinary SQL, fully offline.

Writes apply to local SQLite immediately and go into a persistent, blocking first-in-first-out upload queue. The SDK calls an `uploadData()` function you write, which sends each change to your backend API, where your own business logic and authorization run. Here is a thoughtful design choice: while local changes are waiting in the upload queue, the client does not advance to a new server checkpoint. A checkpoint is a point-in-time server state containing only fully committed transactions, and the client only switches to one after it has all of its data. The result, in PowerSync's words, is that the client never has to resolve conflicts locally, and never shows a half-applied state. The cost is that a stuck upload also holds back fresh data from arriving. PowerSync describes its guarantee as causal+ consistency.

When to pick it: mobile apps and offline-heavy field apps, like inspections, logistics or sales visits, where users must keep working for hours without a signal, and where SQL on the device is natural.

How it fails: a mutation the backend keeps rejecting blocks the queue, so you need a clear policy for dropping or quarantining bad writes.

### Engine approach four: query-driven sync, Replicache and Zero

What it is: Rocicorp built Replicache, a client-side sync framework for any backend, and then Zero, a full sync engine for Postgres. Replicache is now in maintenance mode: Rocicorp has open-sourced it, stopped charging for it, says it will keep supporting it without adding features, and recommends existing users migrate to Zero. Zero reached version 1.0 in June 2026, after nearly two years of development and more than 50 releases.

How Zero works: a service called zero-cache keeps a read-only replica of your Postgres database, fed by logical replication. The client library keeps a local, normalized store. You write queries in your app code in a language called ZQL, and, instead of fixed sync rules, whatever your queries ask for is what gets synced. Zero's docs call this a query-driven sync engine. Queries run against the local store first, so matching data renders in the next frame, while authoritative results sync from the server in the background.

Writes go through mutators, which are functions you define. When a mutator is called, it first runs on the client against the local store, so open queries update instantly. Zero then sends a record of the mutation, its name and arguments, to your server's push endpoint, where the server-side version of the mutator runs inside a Postgres transaction. If it throws, the whole transaction rolls back. The resulting database changes flow through replication to zero-cache, which works out which active queries changed and sends the changed rows to each client, along with which mutations were applied. The client then rolls back the local effects of its now-applied pending mutations and applies the server's rows. Notice that the client and server versions of a mutator do not have to compute the same thing. The server can add validation or side effects, and the server's result always wins. That is server reconciliation in its purest form.

When to pick it: web apps on Postgres that want Linear-style instant feel, with reads and writes both handled, without building your own engine.

What it costs and how it fails: at 1.0, InfoQ's coverage noted outside criticisms, including Postgres-only support, views not being synced, some column types such as arrays not supported, a client bundle around 232 kilobytes gzipped, and server-side rendering still on the roadmap. Query-driven sync also means a careless query can pull a lot of data to the client, so you need to think about what each screen asks for.

### Engine approach five: the reactive backend, Convex

What it is: Convex is a backend platform where the database, server functions and sync are one system. It is not local-first in the offline sense; it is a server-authoritative reactive database, but it solves the same "keep every client's view live and consistent" problem from the server side.

How it works: Convex stores data in an append-only log, where every write gets a timestamp and each timestamp defines a snapshot of the database. Queries are JavaScript functions that run in a sandboxed V8 runtime and must be deterministic, meaning their result depends only on their arguments and database reads. As a query runs, Convex records its read set, the exact index ranges it scanned. The sync worker keeps each subscribed query's read set, and the subscription manager walks new log entries to find writes that overlap any read set. When one does, it re-runs that query and pushes the new result over the client's WebSocket. So clients never poll and never miss an update.

Mutations use optimistic concurrency control. A mutation buffers its writes and takes no locks. At commit, the committer, which is the sole writer to the log, checks whether anything written since the mutation began overlaps what the mutation read. If so, the mutation aborts and is retried at a newer timestamp. Convex says this gives serializable transactions. Because mutations may be retried, they cannot have external side effects, which is why `fetch` is not available inside them.

When to pick it: new apps where you want real-time everywhere and are happy to adopt a whole backend platform.

How it fails: you are tied to the platform's model. Also, a query with a wide read set gets re-run on many writes, so query design affects cost.

### Engine approach six: CRDT-first, local-first apps

What it is: the purest form of local-first, where the device's copy is primary and the server, if any, is just another peer or a relay. This is the world described in Ink & Switch's 2019 essay "Local-first software: you own your data, in spite of the cloud," by Martin Kleppmann, Adam Wiggins, Peter van Hardenberg and Mark McGranaghan. The essay sets out seven ideals: no spinners, your work is not trapped on one device, the network is optional, seamless collaboration with colleagues, the long now (your data outlives the company), security and privacy by default, and you retain ultimate ownership and control.

How it works: documents are CRDTs, built with Automerge or Yjs, stored on the device, and synced through any channel: a relay server, peer-to-peer, or even a file on a USB stick.

When to pick it: personal tools, note-taking, creative software, and anything where data ownership and offline use matter more than central control.

How it fails: everything that is easy with a central authority becomes hard. Access control, unique constraints like "usernames must be unique," server-side validation, search across many users' data, and schema evolution all need extra design.

### Numbers and design checks that matter

A few rules of thumb help in design discussions. Local reads should render in one frame, about 16 milliseconds, which is the whole point. Bootstrapping is the expensive moment: a cold start that downloads too much data makes the first load slower than a normal app, so partial replication and lazy loading are not optional at scale. The reconnect path is the second expensive moment: a laptop offline for a few hours may be hundreds of thousands of changes behind in a busy workspace, as Linear's numbers below show, so the delta query must be efficient and you need a fallback to a fresh snapshot when the gap is too large. Pending queues must be persistent and idempotent: give every client operation a unique id, so if the client resends after a dropped connection, the server can recognize and skip duplicates. And permission changes must cause data removal on the client, not just stop future updates.

## In the real world

Figma built its multiplayer system as a centralized, CRDT-inspired design with property-level last-writer-wins, a process per document, and fractional indexing for ordering, and published the reasoning in detail. Separately, Figma built LiveGraph for non-document data like comments and FigJam voting. Its later "LiveGraph 100x" write-up explains why the original design, which tailed Postgres's replication stream and needed updates in a global order, broke down as Figma sharded its databases: every server and shard increased fan-out, caches were fragmented, and every deploy caused a thundering herd on the database. They rebuilt it in Go as three services: an edge that expands client views into queries, a read-through cache sharded by query hash, and an invalidator, sharded like the databases, that tails the replication stream and is the only part that knows the database topology. The key insight was that most data is read at initial load and most updates invalidate only a few queries, so an invalidation-based cache no longer needed an ordered stream. They found their roughly 700 query shapes could all be normalized, with only 11 "hard" ones, such as time-range filters, needing special cache keys.

Linear published a post in August 2026 on rebuilding its delta sync read path. Linear describes itself as local-first, with each client keeping its own database, and reconnecting clients asking for changes after their last checkpoint. The old read path served those deltas from a second Postgres table with array-overlap checks for access and subscriptions. As workspaces grew, Postgres spent more and more CPU discarding irrelevant rows, and tail latency became volatile, and more replicas did not help. Linear holds more than 20 terabytes of sync actions, some large workspaces produce close to a million sync actions a day, and a client offline for a few hours can be hundreds of thousands of actions behind. They built posting lists, a sorted list of matching action ids per sync group and subscription, in turbopuffer, fed by change data capture from a Postgres publication with about one second of lag at the median. A reconnect now unions the relevant posting lists, intersects them with the id range, and fetches full payloads from Postgres only for the actions the client will actually receive. Postgres serves the very recent head of the log to cover replication lag, results are deduplicated by id, and they ran both paths in shadow mode, comparing returned ids, before switching. Their conclusion: storing a change log and serving it are different problems.

Notion shipped offline mode in August 2025 and explained how in December 2025. Notion already cached records in SQLite, but only as a best-effort cache. Offline mode needed guarantees, so they track offline pages in an `offline_page` table and the reasons each page is offline, such as a manual toggle, automatic download or inheritance from a parent, in an `offline_action` table; a page leaves the offline set only when its last reason is removed. Pages are migrated to a new CRDT-based data model when they are marked available offline, and the server pushes updates on a per-page channel, with clients tracking a last-downloaded timestamp per page to fetch only changed pages after reconnecting. Rich-text conflict resolution was named as one of the main challenges.

Google's 2010 post on the new Google Docs remains one of the clearest short explanations of OT with a central revision log, and is worth reading alongside Figma's explanation of why it chose not to use OT.

## Questions to sit with

Two users edit the title of the same Linear-style issue while one of them is on a flight for three hours. When the flight lands, what does each user see, and is that acceptable?

Answer: With server-ordered last-writer-wins, the offline user's edit reaches the server last and overwrites the other user's title, even though it was written hours earlier. For a title that is usually acceptable, but you might store a client timestamp and warn, or keep an edit history so the overwritten value can be recovered. For a long description, you would want a CRDT so both edits merge.

Why did Figma choose not to use true CRDTs, when CRDTs are designed for exactly this problem?

Answer: Because Figma has a central server that orders every change, it does not need the decentralized machinery that CRDTs exist to provide. With a central authority, property-level LWW plus fractional indexing is far simpler, and design documents rarely need character-level merges of the same property.

Your sync engine's cold start takes 12 seconds for large customers. What do you look at first?

Answer: How much data is downloaded at bootstrap. Move to partial bootstrap by sync group or query, lazily load large or archived collections, load from the local database first and catch up with a delta, and consider serving the initial snapshot from a CDN-cacheable endpoint.

A user is removed from a private team. Ten minutes later, they can still search that team's issues in the app. What went wrong?

Answer: The engine stopped sending new updates for that team but did not remove the data already replicated to the device. Permission changes must trigger deletion of the affected sync group's data from the local store, and the server must enforce access on every read path too.

A client resends its pending queue after a flaky network, and your server creates duplicate comments. What is the fix?

Answer: Give every client operation a unique id generated on the client, record applied ids on the server in the same transaction as the write, and skip any operation whose id has already been applied. The same idempotency discipline as in durable execution.

In PowerSync, a single malformed local change keeps failing on the backend, and the user complains that they stopped seeing anyone else's updates. Why?

Answer: PowerSync's client will not advance to a new server checkpoint while mutations are pending in its upload queue, so one stuck mutation holds back fresh data. You need a policy in `uploadData` and the backend to reject and drop or quarantine permanently invalid changes.

When would you choose Convex-style server reactivity over a true local-first engine?

Answer: When offline work is not a requirement but live, consistent data everywhere is. Server reactivity gives serializable transactions and automatic live queries with no client-side reconciliation to reason about. You give up instant local writes while offline and the ability to work with no network.

## Practice

Design exercise, 45 minutes. Design the sync layer for a collaborative Kanban board for 100 thousand teams, where the largest team has 50 thousand cards and 2 thousand members. Requirements: instant local interaction, offline edits for up to a day, real-time updates for other viewers, card descriptions editable by several people at once, and per-board permissions. A good answer includes a persistent client store with partial replication per board, operations with client-generated ids in a persistent pending queue, a server-ordered log with sync ids and delta sync on reconnect, property-level last-writer-wins for fields, fractional indexes for card order, a CRDT such as Yjs for descriptions, a fan-out design for pushing changes to connected clients of each board, a fallback to a snapshot when a client is too far behind, and data removal when permissions change. Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to do a timed rep on a related collaborative-editing problem.

Coding lab. In Python, implement a tiny sync engine simulation with one server and two clients in memory. The server keeps an ordered log of operations of the form "set field F of object O to value V." Each client keeps a confirmed state, a pending queue, and a last-seen sync id, and rebases its pending operations after applying server deltas. Finish line: a test where both clients edit different fields of the same object while "offline," then sync, and both end with both edits; a second test where they edit the same field, and both end with the value the server ordered last; and a third test where a client resends its queue twice and the server applies each operation exactly once.

CRDT lab. Using the `pycrdt` Python bindings for Yjs, or Yjs in Node, create two documents, make concurrent text inserts at the same position in each while disconnected, then exchange updates. Finish line: both documents end with identical text regardless of the order in which updates are applied, and you can explain in one sentence why the characters did not interleave.

Debug this incident. After a deploy, users of your sync-engine-based app report that their edits "jump back" for a second and then reappear. Finish line: write down the likely cause and the fix. A good answer identifies that the client is applying server updates for a property while it has an unacknowledged local change to that same property, showing the old server value until its own change is confirmed, and fixes it by rebasing pending operations on top of incoming server state, or by ignoring incoming values for properties with pending local changes, as Figma does.

## Related docs

- [Consistency models](../data/consistency_models.md)
- [Replication and quorums](../foundations/replication_and_quorums.md)
- [Change data capture and stream processing](cdc_and_stream_processing.md)
- [Idempotency and retries](../data/idempotency_retries.md)
- [Connection management](../requests/connection_management.md)
- [Caching](../caching.md)
- [Postgres at scale](postgres_at_scale.md)
- [Postgres internals: replication](../../db/postgres_internals_4_replication.md)
- [Edge compute and Durable Objects](edge_compute_durable_objects.md)
- [Canonical design 3: chat and presence](../designs/canonical_3_chat_presence.md)
- [Case study: Figma](../case-studies/figma.md)
- [Durable execution and workflow engines](durable_execution.md)

## Sources

- https://www.figma.com/blog/how-figmas-multiplayer-technology-works/ — Figma's explanation of its multiplayer design.
- https://www.figma.com/blog/realtime-editing-of-ordered-sequences/ — Figma on fractional indexing versus OT.
- https://www.figma.com/blog/livegraph-real-time-data-at-scale/ — Figma's LiveGraph 100x rebuild.
- https://linear.app/blog/rebuilding-delta-sync-read-path — Linear on rebuilding its delta sync read path, August 2026.
- https://linear.app/blog/scaling-the-linear-sync-engine — Linear's post introducing the talk on scaling its sync engine, June 2023.
- https://github.com/wzhudev/reverse-linear-sync-engine — third-party reverse-engineering study of Linear's sync engine.
- https://notion.com/blog/how-we-made-notion-available-offline — Notion on building offline mode, December 2025.
- https://drive.googleblog.com/2010/09/whats-different-about-new-google-docs.html — Google on OT and the revision log in Google Docs, 2010.
- https://inkandswitch.com/essay/local-first/local-first.pdf — Ink & Switch essay on local-first software and its seven ideals.
- https://martin.kleppmann.com/2019/10/23/local-first-at-onward.html — authors and venue of the local-first paper.
- https://docs.yjs.dev/ — Yjs documentation.
- https://github.com/yjs/yjs/ — Yjs README, YATA, providers and adopters.
- https://automerge.org/blog/automerge-3/ — Automerge 3.0 release notes, July 2025.
- https://replicache.dev/ — Replicache status and approach.
- https://zero.rocicorp.dev/docs/introduction — Zero overview.
- https://zero.rocicorp.dev/docs/mutators — Zero mutators and reconciliation.
- https://infoq.com/news/2026/06/zero-version-1 — InfoQ coverage of Zero 1.0, June 2026.
- https://electric.ax/docs/sync/api/http — Electric HTTP shape API.
- https://docs.powersync.com/sync/overview — PowerSync sync streams and buckets.
- https://docs.powersync.com/llms-full.txt — PowerSync architecture, upload queue, checkpoints and consistency.
- https://stack.convex.dev/how-convex-works — how Convex works, read sets and OCC.
