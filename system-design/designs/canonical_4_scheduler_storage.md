# Design Four: A Job Scheduler and Object Storage

## In one breath

A job scheduler is about never losing work and coping with workers that crash or freeze. Object storage is about keeping a small, careful record of what exists, separate from a huge pile of bytes. In both, state the promise first and then the mechanism.

## The problem it solves

"Send this reminder at nine." "Retry this webhook in five minutes." "Rebuild the search index every night." Each must happen even if machines restart, and ideally only once.

And users upload files, from small photos to videos of several gigabytes. Those files must survive disks dying, and a half finished upload must never appear as a file.

You meet scheduling in Temporal workflows, cron jobs and task queues. You meet object storage in every system that stores documents, models or backups.

## Building the picture

Start with the scheduler as one table. Each row has the work, the time it is due and a status. A program looks for due rows and runs them.

Save the row before telling the caller it is accepted. Otherwise a crash loses work you promised.

One program is not enough, so run several. Now two may grab the same job. So a worker claims it by marking it taken, with an expiry time, in one database step. The expiry is called a lease. If the worker dies, the lease runs out and someone else takes the job.

That means a job can run twice. The first worker may have done the work and died before saying so. So jobs must be safe to repeat.

There is a nastier case. A worker freezes for ninety seconds, its lease expires, another takes over, then the first wakes and carries on. Now two are working. Give each claim an increasing attempt number and have every important write check it. The old one is refused. That number is a fencing token.

Now storage. Cut a file into pieces. Give each piece a name computed from its contents, called a hash. Store pieces on many machines. Then, in a small database, record that this file, at this version, is made of these pieces in this order.

Write that record last. Until it exists, the file does not exist. If the upload dies halfway, the pieces are orphans that get cleaned up later. That one ordering gives you all or nothing uploads.

Follow a job. A service asks to send a reminder at nine. The row is committed, and only then does the service get its answer. At nine, a poller claims the row, marking it leased until one minute past nine and counting this as attempt one. The worker sends the reminder and marks the job done. If it had died halfway, the lease would have expired and another worker would have made attempt two.

Follow a file. A client asks to upload a video. The service returns the list of pieces it does not yet have. The client uploads them directly to the storage machines, retrying any that fail. When all are present, the service writes one record naming them in order. From that instant, and not before, anyone can download the video.

## The mental model

Think of a kitchen order rail and a library.

Each order slip is pinned before the customer is told it is accepted. A cook takes a slip and clips their name to it. If they vanish, after a while another takes it. If the first returns with an old clip, the dish is not accepted.

The library keeps a thin catalogue and vast shelves. A book is not in the library until the catalogue card is filed, however many pages are sitting on a trolley.

The picture breaks on the dish. Food already served cannot be checked afterwards, and so side effects on outside systems need their own protection.

The takeaway line is this. Keep the part that must be exactly right small, and let everything else be simple and repeatable.

## The types, going deeper

### Scheduler requirements

Ask about one off and repeating jobs, volume, how late is acceptable and whether jobs have priorities. Then say it plainly: you cannot promise exactly once execution when machines can crash. You promise at least once, with handlers that are safe to repeat.

### The claim

```sql
UPDATE jobs SET status = 'leased', attempts = attempts + 1,
       lease_until = now() + interval '60 seconds'
WHERE id IN (
  SELECT id FROM jobs
  WHERE status = 'pending' AND run_at <= now()
  ORDER BY run_at LIMIT 100
  FOR UPDATE SKIP LOCKED)
RETURNING *;
```

This claims up to a hundred due jobs. Skip locked means a rival ignores rows someone else is claiming, without waiting, so each gets a different batch.

A separate sweep returns expired leases to pending. Long jobs renew their lease while working.

**When to pick Postgres.** As the first version. You can create a job in the same transaction as your business change, and you already run it. It comfortably handles thousands of claims a second, though you should measure yours.

**What it costs.** Constant updates create dead rows that need vacuuming.

**How it fails.** Finished jobs pile up and the due index slows. Move them to a history table or partition by date.

### Repeating jobs

Store the next run time. When one run is created, calculate and save the following one in the same transaction, with a unique constraint on job and time. Then two schedulers cannot create the same run.

Decide what happens after downtime: run every missed occurrence, or only the latest.

### Bad jobs and fairness

Give each kind of work its own queue and workers, so a flood of webhook retries cannot delay billing. Retry with growing, randomised delays. After several failures move the job to a dead letter queue and alert a person.

The key measure is schedule lag: how long after the due time the job actually started.

**How it fails.** One queue's slow jobs occupy all shared workers. Lag per queue shows it at once.

### Scaling further

Past what one database can claim, split jobs across several databases or keep due times in Redis sorted sets. The idea of claim, lease and fence stays the same. For timing to the second, have pollers load jobs due in the next few seconds and hold them in memory.

### Storage requirements and the split

Operations are put, get, delete and list by name, with versions. The record service is small and must be consistent. The byte service is huge and simple.

Clients can upload pieces straight to the byte service using short lived permission links, so large files never pass through your application servers.

**When to pick content based names.** They give three things together: identical pieces are stored once, corruption is detected by hashing again, and a stored piece never changes.

**What it costs.** Reference tracking before anything can be deleted.

**How it fails.** The cleanup deletes a piece that a new upload is about to use. Only delete after a grace period, and recheck references.

### Keeping data safe

Three full copies on separate machines or zones cost three times the space. Erasure coding cuts data into parts and adds extra computed parts. With eight data parts and four extra, any eight of the twelve rebuild the piece, so four may be lost, at one and a half times the space.

Pause here. For a hundred petabytes, that is three hundred against a hundred and fifty. What did the saving cost? Reads may need several machines, rebuilding after a failure moves a lot of data, and the processor does more work. So copy hot and small data, and erasure code large and cold data.

A background job rereads stored pieces to find silent damage. A repair queue handles the pieces with the fewest surviving parts first.

**How it fails.** Copies placed in one rack are all lost together.

### Syncing files

A sync product adds client side cutting and hashing. Change a little in a large file and only the changed pieces are sent. Each device remembers a position in a log of changes. With fixed size pieces, inserting bytes near the start shifts every later piece, which is why some systems cut by content.

### How to say it in the room

For the scheduler, open with the four promises: do not lose jobs, do not run two copies with effect, notice lateness, and do not let one bad job starve the others. Then show the part of the design that earns each one.

For storage, open with the split: "A small consistent service knows what exists. A large simple one holds bytes." Then walk a put and a get through both. Name the failure at each arrow before you are asked.

In both, point at the boundary where things must be exactly right. In the scheduler it is the claim row. In storage it is the file record. Everything outside may be retried, duplicated or a little late.

### Where people get confused

A lease and a lock sound alike. A lease expires by itself, which is what saves you when the holder dies, and is also why a frozen holder can still act.

Durability and availability differ. Durability means the data is not lost. Availability means you can read it right now. Twelve parts spread over machines may be perfectly safe while a network fault stops you reading them.

And replication is not backup. A mistaken delete is copied faithfully to every replica. Versions, delayed deletion and separate backups protect against that.

### Cancelling jobs and deleting objects

Cancelling a pending job is a simple status change with a condition, so it succeeds only if nobody has claimed it. Cancelling a running job is a request: the worker must check for it at safe points. Tell the caller which happened.

Deleting an object should be quick for the user and slow underneath. Write a delete marker in the record service, so reads stop finding it at once. Remove the pieces later, after checking that no other file refers to them. With versions, an ordinary delete only hides the latest one, and a separate rule removes old versions after a set time.

## In the real world

Amazon S3 states that it provides strong read after write consistency: after a successful write or delete, later reads and listings reflect it.

Workflow engines such as Temporal package the scheduling problem: durable timers, retries and history. In an interview, explain the mechanism first, then say you would use such a tool.

## Questions to sit with

One. Why is a lease not enough against a frozen worker?

Answer: The frozen worker does not know its lease ended. Only a check at the place being written, using the attempt number or an idempotency key, stops it.

Two. The job sends an email through an outside provider. Does fencing help?

Answer: Not by itself, since the provider does not check your number. Pass a key that stays the same across attempts, such as the job identifier, so a repeat is recognised.

Three. Notice the tension there.

Answer: A fencing token changes with each attempt, to reject old workers. An idempotency key must stay the same across attempts, to remove duplicates. Use each for its own purpose.

Four. Lag climbs while workers sit mostly idle.

Answer: Claiming is the bottleneck, or workers are waiting on a slow dependency. Compare the rate of claims with the number of jobs waiting.

Five. A client uploads five hundred pieces and crashes.

Answer: No record was written, so no reader can see them. A later cleanup removes unreferenced pieces. A retry skips pieces the server already has.

Six. Billions of tiny files make the system slow.

Answer: The records and disk lookups dominate. Pack many small objects into large ones and keep an index into them.

Seven. A job must run at exactly nine o'clock.

Answer: Ask how exact. Load it a little early and wait in memory, and state the tolerance you can meet. No distributed system promises the exact instant.

## Practice

**Task one, thirty five minutes, record yourself.** Design the scheduler, then face a ninety second freeze, a billing queue behind two million retries and a dead scheduler just before nine. **Pass:** you answer with parts already drawn. **Fail:** you claim exactly once execution.

**Task two, forty minutes.** Run the claim query with two workers in Postgres, and kill one mid job. **Pass:** you show no job claimed twice at once, and the killed one retried. **Fail:** you cannot show it.

**Task three, fifteen minutes, out loud.** Explain the upload path and why the record is written last. **Pass:** you give the storage figures for copies and erasure coding. **Fail:** you never mention a half finished upload.

## Related docs

- [Idempotency and retries](../data/idempotency_retries.md)
- [Consensus and coordination](../data/consensus_and_coordination.md)
- [Queueing theory](../requests/queueing_theory.md)
- [Multi region and disaster recovery](../resilience/multi_region_dr.md)
- [System design challenge simulator](../System%20Design%20Challenge%20Simulator.md)

## Sources

- [Amazon S3 strong consistency](https://aws.amazon.com/s3/consistency/)
