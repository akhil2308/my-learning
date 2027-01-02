# Generating Identifiers at Scale

## In one breath

An identifier must be unique, and that sounds easy until many machines create them at once. The choices differ in size, whether they sort by time, whether they can be guessed and how much coordination they need.

## The problem it solves

A database column that counts upward is lovely. The first order is one, the next is two. Then you split the data across four databases, and each one starts counting at one. Order number seven now means four different orders.

Or a phone app creates a record while offline and needs an identifier before it ever reaches your server. Or a competitor places two orders a week apart, reads the two numbers and learns how many you sold.

You meet this in database keys, message identifiers for removing duplicates, trace identifiers, file names and public links.

## Building the picture

Start with one database and a counter. It is small, ordered and correct.

Add a second database. The counters collide. You could give one odd numbers and the other even, but adding a third breaks the scheme.

You could ask one central service for every number. Now it is a bottleneck, and if it stops, nothing can be created.

So let each machine invent identifiers without asking. The simplest way is a very large random number. With enough random bits, two will not match in practice. This is a version four universally unique identifier, or UUID.

It works, but it has a cost. A database index is kept in sorted order. Random values land anywhere in it, so the database keeps touching and splitting pages all over the index. Large tables slow down.

So put the time at the front and randomness after it. New identifiers now sort near each other and are added at one end of the index. That is version seven.

If you want something shorter, pack a time, a machine number and a small counter into sixty four bits. That is the Snowflake design. It is compact, but each machine must now be given a unique number, and its clock must behave.

Follow the collision that motivates all this. You have one orders table and split it into two databases. A customer in the first creates an order and gets number five hundred. A customer in the second creates one and also gets five hundred. The warehouse service receives both events, sees a repeat of five hundred and ignores the second, treating it as a duplicate. A customer never receives their parcel.

With identifiers created without coordination, the two orders differ from the start, and nothing downstream has to know which database they came from.

## The mental model

Think of numbering receipts across many shops.

One shared receipt book is accurate, and every shop must walk over to it. Giving each shop a block of numbers works without walking. Random ticket numbers from a huge range need no plan, but filing them in order means inserting into the middle of the cabinet each time. Writing the date and time first, then a random tail, means new receipts always go at the back.

The picture breaks on clocks. Shops can roughly agree on the date. Machines can jump backwards by a few milliseconds, which matters at their speed.

The takeaway line is this. Put time first for the database, and randomness after for independence.

## The types, going deeper

### What to ask before choosing

Is it unique across all machines and regions? Can it be created without a network call? Should it sort by creation time? How many bytes? Will outsiders see it, and may they guess the next one?

### Counting sequences

Postgres sequences, often declared as big serial or identity columns.

**When to pick it.** One primary database and identifiers used only inside your system. It is still a perfectly good choice.

**What it costs.** A trip to the database before you know the value.

**How it fails.** Gaps appear after rolled back transactions, which surprises people who wanted no gaps. And a thirty two bit column runs out at about two billion, so use sixty four.

### Handing out blocks

A central table gives each application server a range of numbers, which it uses from memory.

**When to pick it.** You want small integers and many writers, as in a URL shortener.

**What it costs.** Numbers are only roughly in time order, and unused ones are lost on restart.

**How it fails.** The central record is restored from an old backup and hands out a range again.

### Random identifiers

Version four has one hundred and twenty two random bits.

**When to pick it.** Small tables, tokens and places where creation time should not show.

**What it costs.** Sixteen bytes in every key and every reference to it, and poor index locality.

**How it fails.** Insert speed falls once the index no longer fits in memory.

### Time ordered identifiers

Version seven begins with forty eight bits of time in milliseconds, then version and variant bits, then seventy four bits that are usually random.

```sql
CREATE TABLE orders (
    id uuid PRIMARY KEY DEFAULT uuidv7()
);
```

This lets the database create the identifier. The function is built into Postgres version eighteen. Earlier versions need an extension or generation in the application.

**When to pick it.** A good default for new systems. Any machine can create one, and it fits the ordinary identifier column.

**What it costs.** Anyone holding the identifier can read when it was made.

**How it fails.** People treat the order as exact. Two machines with slightly different clocks, or two identifiers in the same millisecond, may not sort in the true order unless the generator adds a counter.

A close relative called ULID has forty eight bits of time and eighty of randomness, written as twenty six readable characters that sort correctly as text.

### Snowflake

One unused sign bit, forty one bits of milliseconds, ten bits of machine number and twelve bits of sequence. That allows a little over a thousand machines, each making four thousand and ninety six per millisecond.

**When to pick it.** Very large tables where eight bytes matter, and you can run the coordination.

**What it costs.** Something must assign machine numbers, such as a lease in a coordination service or a stable pod number.

**How it fails.** Two machines receive the same number. Or a clock moves backwards and repeats a millisecond. The generator should remember the last time used, and wait or refuse instead of going back.

Pause here. Why does a Kubernetes deployment make machine numbers awkward? Its pods have random names and come and go. A stateful set gives numbered pods, which is one easy answer.

Also note that sixty four bit integers can lose precision in JavaScript, so send them as text.

### Short random codes

For links, invite codes and coupons. A library such as NanoID produces short strings safe for web addresses. Shorter means more chance of collision, roughly following the birthday effect: trouble appears near the square root of the number of possible values, much sooner than intuition suggests. Keep a unique constraint and retry on a clash.

### Using two identifiers

Give a row a small ordered key for joins inside the database, and a separate random public identifier for the outside world. Performance and privacy stop competing.

**What it costs.** One more column and index.

**How it fails.** The internal one leaks into a response or a log shown to customers.

### Identifiers are not security

An unguessable identifier slows an attacker. It does not replace checking that this user may see this record. Without that check, anyone who obtains an identifier can read the data.

### Deduplication keys

For events and messages, create the identifier once, when the thing first happens, and reuse it on every retry. A new identifier on each attempt makes duplicates look new. Where the same input must always give the same identifier, derive it from the input, which is what version five does.

### How likely is a collision

For random version four identifiers, you would need to create something like billions of them every second for many years before a collision became likely. In practice a collision means a broken random source, such as copied virtual machines starting with the same seed, not bad luck.

Short codes are different. With six characters from sixty two choices there are about fifty six billion values, yet a clash between some pair becomes likely after only a few hundred thousand. Each new code still has a tiny chance of hitting an existing one, which the unique constraint catches.

### Size adds up

A sixteen byte key instead of eight sounds trivial. It is stored again in every index that includes it and in every table that refers to it. With hundreds of millions of rows and several references, that is many gigabytes, and less of your index fits in memory. Store identifiers in the database's native identifier type, not as text, which is more than twice as large.

### Changing your mind later

The identifier format leaks into many places: web addresses, other systems, exports and customer support tickets. Treat it as opaque text at your boundaries so you can change how it is made without breaking anyone. Avoid code that parses it or assumes its length.

### Identifiers and pagination

Time ordered identifiers are handy for paging: ask for rows with an identifier lower than the last one you saw, newest first. It is fast because it follows the index. Remember that a row created on a slightly slow clock, or committed late, can appear behind your cursor and be skipped. If missing a row matters, as in a payment export, page by a sequence assigned at commit, or overlap each page a little and remove repeats.

## In the real world

The standard for these identifiers, known as RFC 9562, explains that random version four values scatter through a database index, and that time ordered versions keep new entries together. It says the performance difference can be an order of magnitude or more.

Follow one order. The application creates a version seven identifier before writing. It uses it in the database row, in the event it publishes and in its logs. If publishing is retried, the consumer sees the same identifier and ignores the repeat. One value gave ordering, deduplication and an easy way to trace the journey.

## Questions to sit with

One. Inserts slowed as a table keyed by random identifiers grew. Why?

Answer: Each insert lands in a random part of the index, so pages must be read from disk and split. Time ordered keys append at one end.

Two. Can you sort events by version seven identifier to get the exact order?

Answer: Only roughly. Clocks differ between machines. Use a sequence from one owner when exact order matters.

Three. A Snowflake service produced duplicates at midnight.

Answer: Suspect a clock stepping backwards or two instances sharing a machine number.

Four. Your order address ends in a small number. What is the risk?

Answer: Others can count your orders and try neighbouring ones. Expose a random identifier, and still check ownership.

Five. An offline mobile app must create records.

Answer: Generate the identifier on the device with a UUID, and let the server treat a repeat as the same record.

Six. An interviewer asks you to pick for a new multi region service.

Answer: Version seven, unless storage is extremely tight. No coordination, reasonable index locality, and it fits a standard column.

Seven. Why not move an existing large table from version four to version seven overnight?

Answer: Changing primary keys means rewriting every reference. Often you only change new rows, which already helps inserts.

## Where people get confused

Sortable by time is not the same as strictly increasing. Do not build a cursor or a ledger on the assumption that no later row can have a smaller identifier.

Unique is a probability with random identifiers, not a proof. The probability is tiny, and a unique constraint costs little.

And do not store meaning inside an identifier, such as the customer type or region. Meanings change, and identifiers should not. Keep those in columns.

## Practice

**Task one, forty minutes.** Insert a few million rows into Postgres with random keys and then with time ordered keys. **Pass:** you record insert time and index size for both. **Fail:** you quote a blog.

**Task two, thirty minutes.** Write a small Snowflake generator and test it with the clock set back. **Pass:** it never repeats a value. **Fail:** you assume clocks only go forward.

**Task three, out loud, five minutes.** Compare sequence, version four, version seven and Snowflake. **Pass:** size, ordering, coordination and privacy for each. **Fail:** you name only one difference.

## Related docs

- [Database scaling](../database_scaling.md)
- [Consensus and coordination](consensus_and_coordination.md)
- [Idempotency and retries](idempotency_retries.md)
- [Web and API attacks](../security/web_api_attacks.md)

## Sources

- [RFC 9562, Universally Unique Identifiers](https://www.rfc-editor.org/rfc/rfc9562.html)
