# Delivery pipelines and infrastructure as code

## In one breath

A delivery pipeline takes a change from your editor to production through the same automatic steps every time. Infrastructure as code means the servers, networks and permissions are described in files, reviewed like code and applied by a tool. Together they make change ordinary, repeatable and reversible.

## The problem it solves

A service works in the test environment and fails in production. After two hours, someone finds that a setting was changed by hand in production half a year ago. Nobody remembers why, and it is written nowhere.

Then a release goes wrong on a Friday. Rolling back means rebuilding the old version, which now pulls newer libraries and behaves differently again.

The wrong fix is a long document of manual steps. People skip steps, especially at night. The other wrong fix is to automate everything into one large script that nobody dares to run.

The real job is this. What you tested is exactly what you ship. The environment is described somewhere you can read. A change is visible before it happens. And going back is a normal action, not an emergency.

You meet this whenever you deploy anything, and interviewers ask about it through questions such as, how do you release safely.

## Building the picture

Start with one developer who builds on a laptop and copies files to a server. It works until there is a second developer, or a second server.

First improvement: every change is merged into a shared branch and checked automatically. Run the formatting, type checks and tests. This is continuous integration. Its value is that problems appear while the change is small.

Second: build once. The pipeline produces one artifact, such as a container image, and gives it an identity. Every environment runs that same artifact, with different configuration. If you rebuild for production, you are shipping something you never tested.

Third: deploy automatically to a test environment, then promote the same artifact onward. If a person approves the last step, that is continuous delivery. If it goes to production with no manual step, that is continuous deployment. Many people mix the two terms.

Fourth: describe the infrastructure in files. Instead of clicking to create a database, write that it should exist, with this size and these settings. A tool compares the description with reality, shows the difference and applies it after review.

Fifth: release gradually. Send a small share of traffic to the new version, watch error rates and latency, and widen only if they hold.

Where it breaks: code can be rolled back in seconds, but data cannot. If the new version renamed a column, the old version can no longer read the table. Database changes need their own careful sequence.

## The mental model

Think of a commercial kitchen with a written recipe and one batch.

The recipe is in a book, not in the chef's head. The batch is cooked once, and the same pot is tasted and then served. If you cook a second pot for the guests, your tasting told you nothing.

The takeaway line is this. Build once, describe everything, change a little at a time and keep the way back open.

## The types, going deeper

### The tools by name

For pipelines, common choices are GitHub Actions, GitLab pipelines, Jenkins, Azure Pipelines, AWS CodePipeline and Google Cloud Build.

For infrastructure, Terraform and its open fork OpenTofu work across clouds. Pulumi lets you use a general programming language. The cloud specific options are CloudFormation and CDK on Amazon, Bicep on Azure and Infrastructure Manager on Google Cloud.

For Kubernetes, Helm and Kustomize package configuration, and Argo CD or Flux apply it from a repository.

The concepts matter more than the product. Learn one well and be able to say what would differ in another.

### Declarative and imperative

An imperative script says how: create this, then attach that. Running it twice may create two things.

A declarative description says what should exist. The tool works out the steps. Running it twice changes nothing the second time. That property is idempotency again.

### State

Terraform keeps a record, called state, that maps each item in your files to a real resource. Without it, the tool would not know whether to create or update.

On one laptop, state is a local file, which is risky for a team. Keep it in a shared remote store such as Amazon S3, Azure Blob Storage or Google Cloud Storage. Use a backend that supports locking, so two runs cannot write at once. Not every backend does.

State can contain secrets in plain text, such as generated passwords. Restrict who can read it, encrypt it, and never commit it to the repository.

Split state into several parts by environment and by area. One giant state is slow, and one mistake can touch everything.

### Plan and apply

A plan shows what the tool intends to do: create, change, replace or destroy. Read it. The word replace on a database means the old one is deleted and a new one made.

Have the pipeline produce the plan on the pull request, so reviewers see the effect as well as the text. Apply the reviewed plan, from the pipeline, with permissions people do not hold on their laptops.

### Drift

Drift is the difference between the files and reality, usually from a manual change. Run a scheduled plan to detect it. Then decide: bring the change into the files, or let the tool undo it. Leaving it is the worst choice, because the next apply may revert it at a bad moment.

During an incident, a manual fix may be right. Write it into the code the same day.

### Credentials for the pipeline

A pipeline needs to change your cloud account, which makes it a valuable target. The old way is to store a long lived access key as a secret in the pipeline.

The better way is federation using OpenID Connect. The pipeline receives a signed token describing this particular run. The cloud checks it against a trust rule, for example this repository and this branch, and hands back a short lived credential. There is nothing permanent to leak or rotate.

Write the trust rule narrowly. A rule that trusts any repository, or any branch, gives your production account to far more code than you intended.

Treat build steps written by others as code you run with your permissions. Pin them to an exact version.

### Release strategies

A rolling update replaces copies a few at a time. It is cheap and common, and both versions run together for a while.

Blue and green keeps two complete environments and switches traffic from one to the other. Switching back is fast, at the price of running double for a period.

A canary sends a small share of users to the new version first and compares it with the old. It limits the damage of a bad release, and it needs good measurements to be worth anything.

A feature flag separates deploying code from turning behaviour on. You can ship dark, enable for a few users and switch off without a deployment. Remove old flags, or they become a maze.

### Database changes

Use expand and contract. Suppose you want to rename a column.

First, add the new column. The old code ignores it. Second, deploy code that writes both and still reads the old one. Third, copy the old data in small batches. Fourth, switch reads to the new column. Fifth, stop writing the old one. Last, much later, drop it.

Every step can be undone without losing data, because the old and new code can both work at each point.

### Rollback

Know how to go back before you go forward. Keep previous artifacts, record what is running where and make rollback a single action.

Some things do not roll back: a deleted resource, a destructive migration, an email already sent. For these, prepare to roll forward with a fix, and protect the resource beforehand with deletion protection and tested backups.

### What to test in the pipeline

Put the fast checks first so that failures return quickly: formatting and types, then unit tests, then integration tests with a real database in a container, then a scan of dependencies and the image.

After deployment, run a smoke test, which is a small check that the main path works. For a service that uses a language model, add a set of evaluation cases, because a prompt or model change can break behaviour while every unit test passes.

### A walked example

You open a pull request that adds a queue and a worker. The pipeline runs tests and builds the image once, tagged with the commit. It also produces a plan showing one new queue, one dead letter queue and one permission.

A reviewer notices that the permission allows every queue, and you narrow it. On merge, the pipeline applies the plan to the test environment and deploys the image. Smoke tests pass.

The same image moves to production after approval. It takes a tenth of the traffic first. You watch errors, latency and the age of the oldest message for a few minutes. Then it takes the rest. If anything looked wrong, you would shift traffic back to the previous image, and the unused queue would do no harm.

### Environments and configuration

Keep environments as alike as you can afford. The same files should describe test and production, with a small set of values that differ, such as size and count. When the environments are built from different files, a passing test tells you little.

Configuration that differs between environments belongs outside the artifact, supplied when the service starts. Check it at startup and stop with a clear message if something required is missing. A service that starts with a wrong default fails later, in a place that is much harder to trace.

Give each environment its own account, subscription or project where you can. A mistake in the test pipeline then has no permission to reach production data.

### Knowing whether delivery is healthy

Teams often track four measures, known from the DORA research. How often you deploy, how long a change takes to reach production, what share of changes cause a failure and how quickly you recover. They are useful together, because pushing for speed while ignoring failures only ships problems faster.

Treat them as signals about the system, not as targets for individual people. If a number is poor, ask what makes releasing hard: slow tests, manual approvals that nobody reads or changes that are too large.

## In the real world

Think of a team running several Python services on Kubernetes. Each repository builds its own image. A separate repository describes what runs in each environment, and an operator in the cluster keeps the cluster matching it. That approach is called GitOps. Promotion is a small change to an image tag, reviewed and recorded, and rollback is reverting that change. Cloud resources such as databases and queues live in infrastructure code with their own review.

## Questions to sit with

### Why not rebuild the image for production from the same commit?

Think before listening on.

Answer: The same source can produce a different artifact, because base images and dependencies change between builds. You would be shipping something you did not test. Build once and promote that exact image by its digest.

### The plan says a database will be replaced. What do you do?

Think before listening on.

Answer: Stop. Find which setting forces replacement. Check whether it can be changed in place or whether you need a migration with a new database and replicated data. Turn on deletion protection so that a careless apply cannot destroy it.

### Someone fixed an incident by changing a setting in the console. Then what?

Think before listening on.

Answer: That may have been correct in the moment. Afterwards, put the change into the code, run a plan and confirm it shows no difference. Otherwise the next apply can silently undo the fix and bring the incident back.

### Is a canary enough to release safely?

Think before listening on.

Answer: Only if you measure something that would reveal the failure and wait long enough to see it. A canary misses problems that appear with heavy load, rare paths or slow data damage. Combine it with tests, alerts and a practised rollback.

### Where should the secrets for a deployment live?

Think before listening on.

Answer: In a secret manager or the platform's protected store, read at run time by an identity that is allowed to, and never in the repository or the image. Prefer short lived federated credentials so there are fewer secrets to keep at all.

## Practice

First, take one small service and make the pipeline build an image once and deploy it twice with different configuration. You pass if both environments show the same digest.

Second, describe a storage bucket in Terraform with remote state, then change it by hand in the console. You pass if the next plan reports the drift and you can explain what apply would do.

Third, write the steps to rename a column with no downtime. You pass if you can stop after any step and the application still works.

## Related docs

The workload identity doc in the identity folder explains how federation works. The productionizing doc in the system design folder covers release safety from the design side.

## Sources

- Terraform, remote state: https://developer.hashicorp.com/terraform/language/state/remote
- Terraform, state locking: https://developer.hashicorp.com/terraform/language/state/locking
- GitHub Actions, OpenID Connect: https://docs.github.com/en/actions/concepts/security/openid-connect
