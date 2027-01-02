# Capacity Estimation and Back-of-Envelope Math

## In one breath

Capacity estimation means sizing a system with rough numbers before you build it. You guess how many people will use it and what they will do, turn that into load, and compare the load with what one machine can handle. The aim is not to be exact. The aim is to catch designs that are wrong by ten times or more, and to give a reason for every box you draw.

## The problem it solves

You propose a simple design for a new feature: a FastAPI service in front of one Postgres database. Two weeks after launch it is falling over. Someone finally does the math, and the feature gets forty thousand read requests a second at peak. A well tuned Postgres server handles somewhere around five thousand to twenty thousand simple queries a second. A two minute estimate on the first day would have said "you need a cache and read replicas."

Here is a smaller, sneakier version. At two in the morning your API starts refusing database connections, just after it scaled up automatically. It went from five copies to ten, and each copy keeps a pool of twenty connections. That is two hundred connections. Postgres usually allows one hundred by default. No code changed. A multiplication that nobody did simply came due.

You use this skill in system design interviews, in design documents, when deciding whether you need Redis at all, when sizing a Kubernetes deployment, and when budgeting graphics processors for a product built on a large language model.

## Building the picture

Start with one user and one action. A person opens your app and it makes one request. Nobody needs math for that.

Now have two hundred million people use it every day. The shorthand is daily active users. Say each one writes two short posts a day. That is four hundred million writes a day.

A day is a useless unit for a server, which thinks in seconds. There are eighty six thousand four hundred seconds in a day. In your head, round that to one hundred thousand. Four hundred million divided by one hundred thousand is four thousand writes a second.

That is an average, and nobody's traffic is average. People wake up, eat lunch and watch cricket at the same times. So multiply by a peak factor. Two to five is a common range for consumer apps. Pick three if you have no better information, and say that you picked it. Now you have twelve thousand writes a second at peak.

Writes are only half the story. For a social feed, people read far more than they write, say a hundred times more. That gives four hundred thousand reads a second on average and over a million at peak. Suddenly the shape of the design is visible. This is a read problem.

Next, ask what you must keep. Each post is about three hundred bytes of text and details. Four hundred million posts times three hundred bytes is one hundred and twenty gigabytes a day. Over a year that is about forty four terabytes, and over five years about two hundred and twenty.

Now add pictures. Say one post in ten carries an image of about two hundred kilobytes. That is forty million images a day, about eight terabytes a day, and about fifteen petabytes over five years. The images are sixty times bigger than all the text. Whatever you do for text, images need their own home.

Then ask what has to move. Four hundred thousand reads a second, at about one kilobyte each, is about four hundred megabytes a second. Add images and it becomes many gigabytes a second, which is why a content delivery network, a set of servers close to users that hold copies of files, stops being optional.

Finally, and this is the step people skip, say what the numbers force. Reads need heavy caching. Two hundred and twenty terabytes of post data will not sit comfortably on one database, so it must be split across several, which is called sharding. Images go to object storage behind the delivery network from day one. An estimate that ends in a number is half done. It has to end in a decision.

Those are the five steps: users to actions, actions to requests a second, storage, bandwidth, and a check against what real machines can do.

## The mental model

Think of planning a restaurant before you open it.

The number of guests a day is your daily active users. Dishes per guest is actions per user. The dinner rush is your peak factor, and you staff for the rush, not the daily average. People who only read the menu are your readers, and menus are cheap to photocopy, which is what a cache does. The freezer is storage, and you plan it around the biggest items, which here are the images. What one cook can do in an hour is the throughput of one server. And you do not book every table every night, so that one surprise party does not ruin the evening. That is headroom.

The picture breaks in one important place. In a kitchen, walking to the store room takes a bit longer than reaching to the shelf. In computers, the difference between reaching into memory and reaching across an ocean is about a million times.

The takeaway line is this. State your guesses, do the arithmetic, and finish with "therefore."

## The types, going deeper

### Conversion shortcuts

These are the mental tricks you use every time.

A day is about one hundred thousand seconds. One million requests a day is about twelve a second. Peak is two to five times the average. A thousand kilobytes is about a megabyte, and the same step repeats up to gigabytes, terabytes and petabytes.

**When to pick them.** Always, in the first pass.

**What they cost.** Rounding the day up to one hundred thousand seconds makes your rates about fourteen percent too low. At this level that does not matter.

**How it fails.** Units. Mixing bits with bytes is a factor of eight, and network links are usually sold in bits. Say the unit aloud every time.

### Throughput anchors

These are rough figures for one server of each common component. They depend heavily on hardware, query shape and tuning, so treat them as starting guesses and measure your own.

A large, well tuned Postgres server handles about five to twenty thousand simple queries a second. One Redis process handles about a hundred thousand operations a second or more. A Kafka broker moves hundreds of megabytes a second. A single FastAPI process pod doing light work serves about one to five thousand requests a second. A fast solid state drive reads a few gigabytes a second in order, and does over a hundred thousand small random operations a second.

**When to pick them.** In step five, to decide how many boxes.

**What they cost.** They are the least reliable numbers in this document.

**How it fails.** An endpoint that calls a language model is not "light work." Its limit is the model, not the web framework.

### The latency ladder

This tells you how long basic actions take. It is the reason behind nearly every caching argument. These are orders of magnitude.

The processor's closest cache answers in about a nanosecond. Main memory takes about a hundred nanoseconds. Reading a whole megabyte from memory takes tens of microseconds. A small random read from a solid state drive takes somewhere around twenty to a hundred and fifty microseconds. A round trip inside one data centre building is about half a millisecond. Between two buildings in the same region it is a millisecond or two. Across one continent it is tens of milliseconds. From India to the east coast of the United States and back is around two hundred milliseconds. A seek on a spinning disk is about ten milliseconds.

The ratios are the lesson. Memory is hundreds of times faster than a solid state drive. And a value found in memory instead of across the world saves you about a factor of a million.

**When to pick it.** When you have a latency budget. Add up the slow steps and see whether they fit.

**What it costs.** Memorising about five numbers.

**How it fails.** Counting one round trip when the code makes twenty in a row. Twenty queries at half a millisecond of network each is ten milliseconds before the database has done anything.

### Sizing servers and connections

Little's Law says the number of requests in progress equals the request rate multiplied by how long each takes.

Suppose you expect five thousand requests a second, each taking one hundred milliseconds. That is five hundred requests in progress at any moment. If one pod handles about a hundred at once, five pods would be completely full. Run eight to ten, because waiting time climbs sharply as you approach full.

Pause here. You now have ten pods, each with a database pool of twenty. What did you just break? Ten times twenty is two hundred connections, against a usual Postgres default of one hundred. You need smaller pools, or a connection pooler such as PgBouncer in the middle. Always do this multiplication.

**When to pick it.** Every time you choose a number of pods, workers or connections.

**What it costs.** Headroom means paying for capacity that looks idle.

**How it fails.** You size for average latency. When a dependency slows down, each request stays longer, the number in progress balloons, and the pool runs out.

### Sizing a cache

A common first move is to cache the most popular fifth of your data. With five hundred million items of one kilobyte each, the total is five hundred gigabytes, so the popular fifth is about one hundred gigabytes. That is a few Redis servers, or one very large one.

**When to pick it.** When reads far outnumber writes and some items are much more popular than others.

**What it costs.** Memory, plus the work of keeping copies fresh.

**How it fails.** The "fifth" is a guess. If users mostly read their own old data, nothing is popular, and the cache rarely helps. Always compare the size of the data people actually touch with the memory you have.

### Sizing graphics processors for a language model

This is the most advanced version, and the same method works with tokens in place of bytes. A token is a small piece of text, often part of a word.

A model server does two kinds of work. Prefill is reading the whole input before answering. Decode is writing the answer one token at a time.

Assume an internal agent product with two million requests a day. Each sends two thousand input tokens and gets three hundred back. Peak is three times average. That is about twenty requests a second on average and about sixty at peak.

Use a rough anchor, which you must measure for your own setup. One server with eight high end processors, running a model of about seventy billion parameters, reads about thirty thousand input tokens a second and writes about ten thousand output tokens a second.

The arithmetic looks like this.

```
requests: 2,000,000 per day is about 20 per second, about 60 at peak
decode:   60 * 300  = 18,000 tokens per second  -> about 2 servers
prefill:  60 * 2000 = 120,000 tokens per second -> about 4 servers
```

Writing the answers needs about two servers. Reading the inputs needs about four. So reading is the limit, even though it is faster per token, because there is so much more of it. With headroom, you would start with about six.

The strongest lever after that is prefix caching, where the server reuses its work for the part of the input it has already seen. Agents resend the same history on every turn. If seventy percent of input tokens are reused, the reading work falls to about thirty six thousand tokens a second. Then writing becomes the limit, and you need closer to three servers in total. Plan with the uncached number, and reduce once you have measured the reuse.

Two more terms decide which limit matters to users. Time to first token is how long before the answer starts, and it is driven by reading and queueing. Time per output token is how fast the words then stream, and it is driven by writing and by how many requests are batched together. Set a target for each, say under two seconds for the first token and under fifty milliseconds for each one after. Bigger batches raise total throughput but slow each stream. So the figure to watch is goodput, the throughput that still meets both targets.

**When to pick it.** Whenever you host your own model.

**What it costs.** These machines are expensive, so a wrong guess is too.

**How it fails.** You size on output tokens alone, provision two servers, and users wait many seconds for the first word at peak.

## In the real world

Google's Site Reliability Workbook has a chapter on what it calls non abstract large system design. It walks through designing a dashboard that shows how often each advertisement is clicked. The starting guesses are five hundred thousand search queries a second and ten thousand ad clicks a second, with each query log entry rounded up to two kilobytes. That gives about eighty six terabytes of query logs a day, which they round to about one hundred. The design is then improved in rounds, asking whether it is possible, whether it is feasible, whether it survives failures, and whether it can be done better.

Notice the habit. They round generously, write down each assumption, and let the numbers change the design.

## Questions to sit with

One. An interviewer says your app has ten million daily users who each load a page twenty times a day. What is the request rate, and does one server do it?

Answer: That is two hundred million requests a day, about two thousand a second on average, and about six thousand at peak with a factor of three. For light work a handful of pods handles it. The real question is what each page does to the database. Five queries each would be thirty thousand queries a second at peak, which calls for caching or replicas.

Two. Your estimate says fifty terabytes of new data a day. What do you say next?

Answer: One ordinary database is out of the question, so say what the data is. If it is files, it belongs in object storage. If it is events, it needs a partitioned log and a retention limit. Then ask how long it must be kept, because thirty days and five years are very different systems.

Three. You scale from ten pods to forty before a big sale, and the database starts refusing connections. Why, and what do you change?

Answer: Forty pods times the pool size exceeds the connection limit. Shrink each pool so the total fits, or add a pooler such as PgBouncer. Raising the database limit alone costs memory on the database and can make it slower.

Four. A colleague's estimate took twenty minutes and has results to four decimal places. What is wrong with it?

Answer: The inputs are guesses that could be off by two times or more, so the decimals mean nothing. Round to one digit, spend the saved time on the assumption that changes the design the most, and say which one that is.

Five. Your agent product's requests grow longer over a conversation. Which of your estimates goes wrong first?

Answer: Input tokens. Every turn resends the history, so reading work grows even if the number of requests does not. Estimate with the average length of a late turn, not the first, and check how much prefix caching actually saves.

Six. Your estimate shows the design fits on one machine with lots of room. Should you still shard?

Answer: No. Sharding adds real cost in code and operations. Say that one machine fits, name the number at which it would stop fitting, and keep the key you would shard by in mind.

## Practice

For the first three tasks, give yourself five minutes each, speak out loud, and record it. State assumptions before doing any arithmetic.

**Task one, photo uploads.** Five hundred million daily users, ten percent upload one photo a day, two megabytes each. Find uploads a second, storage a year, and upload bandwidth at a peak factor of five. **Pass:** about five to six hundred uploads a second, about one hundred terabytes a day, about thirty five petabytes a year, about five or six gigabytes a second at peak, and an ending that says what this forces. **Fail:** a number with no conclusion.

**Task two, a rate limiter.** Fifty thousand requests a second, one counter per user key in Redis, ten million active keys at about one hundred bytes each. Find operations a second, memory, and how many Redis servers. **Pass:** about one gigabyte of memory, one server's worth of throughput, and a second for safety. **Fail:** you shard into many servers without a reason.

**Task three, chat messages.** Two billion messages a day. Find messages a second, average and peak, and how many connection servers you need if each holds five hundred thousand idle connections. **Pass:** about twenty three thousand a second on average, and you notice that the question does not give you the number of connected users, so you state your own assumption. **Fail:** you invent a server count without that assumption.

**Task four, check yourself, fifteen minutes.** Take one service you run. Estimate its peak requests a second and connections from memory, then look at the real dashboards. **Pass:** you write down both and explain any gap of more than two times. **Fail:** you look at the dashboard first.

## Related docs

- [Queueing theory](../requests/queueing_theory.md)
- [Database scaling](../database_scaling.md)
- [CDN and edge](../data/cdn_and_edge.md)
- [Serving and throughput for language models](../../ai/inference/serving_throughput.md)
- [Design challenge simulator](../System%20Design%20Challenge%20Simulator.md)

## Sources

- [Non-Abstract Large System Design, Google SRE Workbook](https://sre.google/workbook/non-abstract-design/)
- [Latency numbers every programmer should know](https://gist.github.com/jboner/2841832)
- [PostgreSQL connection settings](https://www.postgresql.org/docs/current/runtime-config-connection.html)
