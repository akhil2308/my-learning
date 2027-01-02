# Object storage

## In one breath

Object storage keeps whole files, called objects, each under a name, in a container called a bucket. It holds practically any amount, is very durable and is reached over the network by simple requests. It is not a normal disk, and treating it like one causes most of the trouble.

## The problem it solves

Users upload documents to your service. You save them on the server's disk. It works with one server.

Then you add a second, and half the downloads fail, because the file is on the other machine. The disk fills. A machine is replaced and its files go with it.

The wrong fix is a shared network disk mounted everywhere, which works for a while and becomes a bottleneck and a single thing to break. The other wrong fix is to store files in the relational database, which makes it large, slow to back up and expensive.

Object storage is the fix: a separate service built to hold files, which every server and every user can reach.

Then the next failures arrive. A bucket is left public and private documents are found by a stranger. A lifecycle bill grows because old versions pile up for ever. An application tries to append to a log file and cannot.

You meet this in uploads, backups, data lakes, model files, document stores for retrieval systems and static websites.

## Building the picture

Start with the idea. A bucket has a name. Inside it, each object has a key, which is just a string, and a body, plus some metadata. You put an object, get it, list keys that begin with a prefix and delete it.

The slashes in a key look like folders. They are not. The storage is flat, and a folder is a shared prefix. Renaming a folder means copying every object and deleting the old ones.

You also do not edit an object in place. To change one byte you write a new object. Updates to one key are atomic: a reader sees the old one or the new one, never half of each.

What about reading right after writing? On Amazon's storage today, a successful write or delete is visible to the next read. If two writers write the same key at once, the later one wins, silently. Where that matters, use conditional writes or version checks, or keep the record of truth in a database.

Now large files. One request carrying a very large file fails often and restarts from nothing. So upload in parts, in parallel, and retry only the failed part.

Now access. Your server should not be a pipe for every byte. It checks the user's permission and hands back a temporary signed address for exactly one object and one action. The client uploads or downloads directly. This saves your bandwidth and memory.

Finally, time. Old data is read rarely. Rules can move it to cheaper tiers or delete it automatically.

## The mental model

Think of a cloakroom.

You hand over a coat and get a ticket. The ticket is the key. The attendant can keep thousands of coats, returns exactly what the ticket names and will not sew on a button for you: take the coat, change it, hand it back. A friend with a signed note can collect one coat, today only.

The signed note is a temporary signed address.

The takeaway line is this. Store and fetch whole things by name; keep anything you need to search or edit somewhere else.

## The types, going deeper

### The three services

Amazon's is the Simple Storage Service, S3. Microsoft's is Azure Blob Storage, where objects are blobs, grouped into containers inside a storage account. Google's is Cloud Storage, with buckets and objects.

They are close in concept. Differences worth remembering: Azure has distinct blob kinds, including append blobs for log like writing, and access can be granted by role or by signed tokens called shared access signatures. Google and Amazon use signed addresses.

### Limits and speed

Amazon documents single uploads of up to five gigabytes, and multipart uploads for objects up to fifty terabytes. Check current limits before designing around them.

For request rates, Amazon documents at least three thousand five hundred writes and eleven thousand reads per second for each partitioned prefix. It scales higher over time, and may answer with a slow down error while doing so. Spread very hot workloads over several prefixes and retry with backoff.

Latency is tens of milliseconds for the first byte in ordinary classes, far slower than a local disk. Many tiny objects mean many round trips. Batch small records into larger files.

### Storage classes

All three offer tiers, from frequently accessed to archive. Amazon has, among others, standard, infrequent access, single zone, several archive classes and an automatic tiering class. Colder tiers cost less to keep and more to read, and some take time to retrieve or charge for a minimum period. Moving millions of tiny objects between tiers can cost more than it saves.

### Durability is not backup

The service replicates your data so that hardware failure does not lose it. It does not protect you from your own delete, a bug that overwrites or a stolen credential. For that, turn on versioning, consider object lock for records that must not change and replicate to another account or region if the data matters.

Versioning has a price: every version is stored and billed. Add a rule that expires old versions.

### Access and security

Keep public access blocked unless a bucket truly serves the public, and then put a content delivery network in front. Grant by identity and least privilege. Keep signed addresses short lived, limited to one object and one method, and generate the key yourself so a user cannot overwrite another's file. Check type and size after upload, and scan untrusted files.

Data is encrypted at rest by default on the major providers; you may choose to manage the keys yourself, which adds control and another thing that can lock you out.

### Events

A new object can trigger a function or put a message on a queue. Events can repeat or arrive out of order, so handlers must tolerate both. Beware a function that writes back into the same bucket that triggers it, which loops and bills.

### Cost

You pay for storage, requests, retrieval from cold tiers and data leaving the region or the provider. The last is often the surprise.

### A walked example

Users upload documents for a retrieval system.

The browser asks your API to upload. The API checks the user, creates a key that includes the tenant and a random identifier and returns a signed address valid for a few minutes. The browser uploads straight to storage.

The new object puts a message on a queue. A worker reads it, checks size and type, extracts text, creates embeddings and writes rows to Postgres with the object's key. If the message arrives twice, the worker sees the key already processed and stops.

Download goes the same way: permission check, then a short lived address. Deletion removes the database rows, the embeddings and the object, including old versions, so that a forgotten document cannot be retrieved.

This short Python sketch shows the signed upload step on Amazon. It asks for an address that allows one upload of one key for five minutes.

```python
import boto3

s3 = boto3.client("s3")
url = s3.generate_presigned_url(
    "put_object",
    Params={"Bucket": "docs-bucket", "Key": "tenant-42/3f9a.pdf"},
    ExpiresIn=300,
)
```

### Listing is not querying

Listing returns keys under a prefix, a page at a time. It cannot answer "all files over ten megabytes belonging to this customer, uploaded last week." Teams discover this when they try to build a screen on top of a listing. Keep the searchable facts, such as owner, size, type, status and time, in a database row next to the object's key, and write that row as part of the upload flow.

That raises a consistency question, because the database and the storage are two systems. Pick an order that fails safely. For uploads, record a pending row, upload, then mark it ready. A sweeper removes pending rows and orphaned objects that never completed. For deletion, mark the row deleted first so that it disappears from the product, then delete the object and retry until it succeeds.

### Key design

Put what you filter and permission on at the front of the key, such as the tenant, so that access rules and lifecycle rules can target a prefix. Add something unique to avoid overwrites. Do not put personal data in key names, since keys appear in logs and addresses. Date based prefixes make analytics and expiry easy.

### Serving to the public

For public assets, put a content delivery network in front and keep the bucket private, allowing only the network to read. Use names that change when the content changes, such as a hash in the file name, so that you can cache for a long time and never need to purge. Set content type correctly, and think before serving user uploaded files from your own web domain, since an uploaded page could run as your site. A separate domain avoids that.

## In the real world

Amazon's documentation states strong read after write consistency for writes and deletes, and last writer wins for concurrent writes to one key. Older designs and older blog posts work around eventual consistency that Amazon no longer has, while the overwrite race is still real. The same documentation notes that changes to bucket configuration are eventually consistent and suggests waiting fifteen minutes after first enabling versioning.

### What can go wrong in that flow

Check each join. The client gets an address and never uploads: the pending row is swept away. The client uploads something huge or of the wrong type: the signed request or the worker rejects it and deletes the object. The event is delayed: the screen shows processing, and an alert fires if files stay pending too long. The worker crashes halfway through creating embeddings: on retry it replaces the rows for that object and does not add duplicates. The user deletes the file while it is being processed: the worker checks the deleted mark before writing.

None of these is exotic. Each one happens in the first month of real use, and listing them is what turns a demo into a design. In an interview, volunteer two of them before you are asked.

### How would you delete everything belonging to one customer?

Know every place their data went. With the tenant at the front of each key you can target a prefix, but you must also remove old versions, copies in replicas and backups according to your policy, database rows, search indexes, embeddings and caches. Record what was deleted and when, and test the process before a customer asks for it.

### Why not keep uploaded files in the database?

You can for small ones, but large files make backups, replication and restores slow and costly. Usually the file goes to object storage, and the database keeps its key, size, checksum, owner and status.

### Who should be able to delete the backups?

Not the same identity that writes the live data. Use a separate account or role, with versioning or a lock where your provider offers it, so one stolen credential cannot destroy both.

## Questions to sit with

### Two workers write the same key. What happens?

Think before listening on.

Answer: One silently replaces the other. Use unique keys, conditional writes or a database record that decides the winner.

### Your API runs out of memory on large uploads. What do you change?

Think before listening on.

Answer: Stop passing the bytes through the API. Issue signed addresses and let clients upload directly, in parts for large files.

### Storage costs doubled with no new users. Where do you look?

Think before listening on.

Answer: Old versions, incomplete multipart uploads, logs with no expiry and data leaving the region. Add lifecycle rules and check the cost breakdown by category.

### Is very high durability the same as a backup?

Think before listening on.

Answer: No. It covers loss by the provider's hardware, not deletion or corruption by you. Use versioning, locks and a separate copy.

### A signed address leaked. How bad is it?

Think before listening on.

Answer: Whoever holds it can do that one action on that one object until it expires. Short lifetimes limit the damage. Revoking earlier usually means removing the signer's permission.

### Would you store chat messages as one object each?

Think before listening on.

Answer: No. Many tiny objects are slow to list and costly. Keep them in a database and archive batches to storage.

## Practice

First, build the signed upload flow with any provider or a local emulator. You pass if the bytes never pass through your server.

Second, delete an object with versioning on and restore it. You pass if you can name the version you restored.

Third, write a lifecycle rule for old versions and abandoned uploads. You pass if you can say what it will delete and when.

## Related docs

The serverless doc in the compute folder, identity foundations in the identity folder and the managed databases doc beside this one.

## Sources

- Amazon S3 overview and consistency model: https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html
- Amazon S3, performance guidance: https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html
- Amazon S3, uploading objects and size limits: https://docs.aws.amazon.com/AmazonS3/latest/userguide/upload-objects.html
