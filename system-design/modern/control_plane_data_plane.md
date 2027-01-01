# Control Plane and Data Plane: Keeping the World Running While You Change It

## In one breath

Every large system has two jobs. One part does the actual work for users, like serving a web page or forwarding a payment. The other part decides how that work should be done, and tells every machine about changes. The first part is the data plane, the second is the control plane. Keeping them separate lets the working part keep running even when the deciding part breaks, and the biggest lesson of the last few years is that the deciding part, by pushing a bad change everywhere at once, is how most of the world's largest outages begin.

## The problem it solves

Picture a Thursday morning. A team at a big cloud provider inserts a small policy record into a database. It is a routine change. The record happens to have a few fields left blank. That database copies itself to every region on Earth within seconds, because that is what it was designed to do. Every server that checks API requests reads the new record, walks into a code path that was never tested with blank fields, and crashes. It restarts, reads the record again, and crashes again. Within minutes, APIs across the whole cloud are returning errors. Thousands of companies that run on that cloud go down with it.

This is not a made-up story. It is close to what Google Cloud described in its incident report for June 12, 2025. A new quota-checking feature in a system called Service Control had been rolled out region by region two weeks earlier, carefully. But the code path that later failed was never exercised during that rollout. The data that triggered it, a policy change with blank fields, was not rolled out carefully at all. It replicated globally within seconds. The code had no error handling for that case, and it was not protected by a feature flag.

Notice the shape of the problem. The code that serves requests was fine for two weeks. The thing that broke the world was a change travelling through the system that manages configuration. That system, the control plane, had the power to touch every machine at once, and it used it.

You see this split everywhere once you look for it:

- In Amazon Web Services, the API that launches a virtual machine is the control plane. The running virtual machine, moving packets and reading disks, is the data plane.
- In Kubernetes, the API server, etcd and the controllers are the control plane. Your pods running on nodes, and the networking that routes to them, are the data plane.
- In a service mesh like Istio, the central component that computes routing rules is the control plane. The Envoy proxies sitting next to each service, handling every request, are the data plane.
- In a Content Delivery Network, or CDN, like Cloudflare, the systems that generate and distribute rules and config files are the control plane. The proxies in hundreds of cities that answer requests are the data plane.
- In your own agent platform, the builder UI, the deployment pipeline and the registry of agent definitions form a control plane. The running agents answering user messages are the data plane.

## Building the picture

### Step one: one server, nothing to separate

Start with the simplest possible system. One server runs your app. Its settings live in a file on the same machine. When you want to change a setting, you edit the file and restart. There is no control plane and no data plane. There is just the app.

This works until you have a second server. Now you have to edit two files. Then ten. Then a thousand, spread over many regions.

### Step two: someone builds the "management side"

So you build a small service with a database that holds the desired settings, an admin screen for humans, and a way to send those settings out to every server. Suddenly your system has two distinct parts.

The part that answers users on every request is the data plane. It is hot, high volume, and latency sensitive. A CDN proxy might handle millions of requests per second across the fleet.

The part that holds the desired state and pushes it out is the control plane. It handles far fewer operations, maybe a few changes a minute. But each operation is more complex. It writes to databases, runs workflows, talks to many dependencies, and has to coordinate across the whole fleet.

A useful way to hear it: the control plane decides what should be true, and the data plane does the work, using whatever it was last told. Networking people have used these words for decades. A router's routing protocol, which figures out where packets should go, is its control plane. The chip that actually forwards each packet at line speed is its data plane.

AWS describes the same idea in its Builders' Library. For EC2, the control plane is everything involved in launching an instance: choosing a host, allocating a network interface, preparing disks, generating credentials, installing security group rules. The data plane is the day-to-day work: routing packets according to route tables, reading and writing disk volumes. AWS notes that the data plane is much simpler, runs at far higher volume, and matters more to customers minute by minute, so it is designed for higher availability than the control plane.

### Step three: the first trap, calling the control plane on every request

So far we have two parts. The trouble starts when the data plane leans on the control plane while serving a request.

Imagine your proxy, on every request, asks the admin service "what are the rules for this customer?" It feels clean. The rules are always fresh. But now every request depends on the admin service, its database and everything behind it. The admin service is the more complex, less available half. You have quietly made your whole product only as available as your weakest component.

The fix is to push the rules down ahead of time. The control plane computes the config, and each data plane machine keeps a local copy in memory or on disk. On every request, the data plane reads its local copy. It never calls the control plane on the hot path. If the control plane falls over, the data plane keeps serving with the last copy it received.

This property has a name: static stability. AWS defines it as a design where "the overall system keeps working even when a dependency becomes impaired." The key phrase in their article is to "be ready for impairments before they happen." You don't react to the failure. You arranged things so that nothing needs to happen when the failure comes.

You saw static stability work during the AWS outage in us-east-1 on October 19 and 20, 2025. The system that manages EC2's physical hosts lost its ability to check state, because it depended on DynamoDB, which was unreachable. New instance launches failed for hours. But AWS's summary says plainly that running instances were unaffected. The data plane kept going. Only the ability to change things was broken.

### Step four: static stability is also about capacity

Static stability is not only about config. It is also about capacity.

Say you run a web fleet across three Availability Zones. If one zone fails, the usual instinct is "autoscaling will launch more servers in the other two." But launching servers is a control plane action. And a zone failure is exactly the kind of event that stresses control planes, because everyone is trying to launch at the same time.

AWS's answer is to pre-provision. With three zones, they run enough capacity that any two zones can carry the full load. That means overprovisioning by about 50 percent, with each zone running at roughly 66 percent of its tested load. When a zone dies, the other two absorb its traffic without launching anything. No control plane call is needed during the emergency. It costs more money every day, and that is the price of not depending on the control plane on the worst day.

### Step five: the second trap, the control plane becomes the most dangerous thing you own

So far we have a data plane that runs from local copies and a control plane that pushes those copies out. The data plane is now protected from the control plane being down.

But look at what we have built. The control plane can now change every machine in the fleet. If it pushes something bad, every data plane machine loads it. We protected the data plane from the control plane being absent, but not from the control plane being wrong.

This is the heart of the matter. Google's Site Reliability Engineering book says that roughly 70 percent of outages are due to changes in a live system. And among changes, configuration is the sneakiest. Code deploys usually go through code review, tests, staged rollouts and canaries. Config changes often don't, because they feel small and because people want them to take effect fast. A config push is a code deploy in disguise. It changes the behaviour of running software just as surely as new code does.

When a single change reaches every machine at once, with no waves, no canary and no waiting, we call that a global push. It is the anti-pattern behind a string of famous outages:

- Google Cloud, June 2025: a policy record replicated globally within seconds and crashed Service Control everywhere.
- Cloudflare, November 18, 2025: a file of features for the Bot Management system was regenerated every five minutes and pushed to the whole network. A database permissions change made the file come out with duplicate rows, roughly doubling its size. The proxy had a hard limit of 200 features, while only about 60 were normally used. The oversized file broke that limit, and the Rust proxy code hit an unhandled error and panicked. Cloudflare called it its worst outage since 2019.
- CrowdStrike, July 19, 2024: a content update for the Falcon sensor, called Channel File 291, was released to Windows hosts at 04:09 UTC and reverted at 05:27 UTC. The sensor expected 20 input fields and the update provided 21, which caused an out-of-bounds memory read and a system crash. Microsoft estimated that 8.5 million Windows devices were affected, which it said was less than one percent of all Windows machines. CrowdStrike's own review describes the update as configuration data, not code.

Three different companies, three different systems. In each, code that had been running fine met a new piece of data, and that data reached everyone at once.

### Step six: the first defence, validate config like untrusted input

The most obvious fix is to check the config before it goes out. Check the schema. Check that required fields are present. Check sizes and counts against the limits the consumer can handle.

But there is a subtler lesson. Validation on the sending side is not enough, because validators have bugs too. CrowdStrike's preliminary report says a bug in its Content Validator let the problematic content pass. Microsoft's Azure Front Door had a protection layer meant to block bad config, and in the October 9, 2025 incident a manual cleanup bypassed it.

So the receiving side must also defend itself. Cloudflare's main remediation after November 18 was to harden the ingestion of Cloudflare-generated configuration files in the same way they would for user-generated input. Think about that. Your own control plane's output is treated as if a stranger wrote it. If the data plane gets a config it cannot parse, or one that breaks its limits, it should log loudly, refuse the new config, and keep running on the last known good one. It should never crash. Cloudflare later wrote this into an engineering rule: do not use `.unwrap()` outside of tests and build scripts. An `unwrap` is exactly "assume this can't fail, and crash if it does."

### Step seven: the second defence, roll config out in stages

Validation catches what you thought to check. Staged rollout catches what you didn't.

Instead of pushing to everyone, you push to a tiny slice first, called the canary. You watch health signals: crash rate, error rate, latency. You wait a while, called the bake time, because some problems take time to show. If the canary stays healthy, you widen to a larger wave, then larger, until you reach everyone. If any wave looks unhealthy, the system rolls back automatically, without waiting for a human.

Facebook described this in its 2015 paper on configuration management. Each config change had a canary spec with phases. Phase one tested on 20 servers. Phase two tested a whole cluster of thousands of servers. Each phase had health metrics and pass or fail rules. Their feature-flag system, called Gatekeeper, rolled features out in stages such as 1 percent, then 10 percent, then 100 percent of employees, then a slice of users in one region, and then the world.

After its 2025 outages, Cloudflare wrote that it would "treat configuration the same way that we treat code." Its plan required controlled rollouts for any configuration change that propagates to the network, using a system called Health Mediated Deployment, where each service defines its success and failure metrics and a failed step triggers automatic rollback. By May 2026 it reported that most internal config changes roll out progressively through a new system called Snapstone, with health checks and automated rollback.

### Step eight: the third defence, flags off by default, and a big red button

Even with stages, you want a way to turn a new behaviour off instantly, without a deploy.

That is what a feature flag does. The new code ships dark, switched off. You switch it on gradually. If it misbehaves, you switch it off. Google's remediation list after June 2025 included requiring feature flags on all critical binary changes, disabled by default. If the new quota-check path had been behind a flag, turning the flag off would have been the fix.

Instead, Google used what it called a red button, a kill switch that disabled the policy serving path. The red-button rollout was ready in about 25 minutes and completed within about 40 minutes. That is fast for a global incident, but the crash was global within a couple of minutes.

Kill switches have their own trap. They are code paths too, and they are rarely exercised. On December 5, 2025, Cloudflare used its killswitch on a rule type it had never used it on before, a rule with an "execute" action. The skip worked, but later code assumed the skipped rule's data still existed, and the older proxy hit a Lua error and returned HTTP 500 errors. About 28 percent of Cloudflare's HTTP traffic was affected for about 25 minutes. Worse, that change went through Cloudflare's global configuration system, which the postmortem says "does not perform gradual rollouts, but rather propagates changes within seconds." A safety tool, travelling on the global push path, caused the outage.

### Step nine: the tension between fast and safe

Now you can feel a real tension. Some config genuinely needs to move fast. A security company pushing protection against a new attack, or a CDN blocking a new exploit, can't wait three days for waves to bake. CrowdStrike's channel files and Cloudflare's rule updates exist precisely because threats move in minutes.

The answer is not "no fast lane." The answer is a fast lane that is still staged, just compressed. Minutes per wave instead of hours. Start with the lowest-risk cohort, for example free customers before paying ones, which Cloudflare now does for its Workers runtime. Health-gate every step automatically, so no human needs to be watching. And make sure the data plane fails safe if a bad config does slip through.

Speed and safety trade off openly. Microsoft reported that after its October 2025 incidents, Azure Front Door's config propagation time went up to about 45 minutes, against a historical 5 to 10 minutes, while it built new protections. Customers felt that slowdown. It was the price of safety until better tooling arrived.

### Step ten: the recovery path must not depend on the broken thing

So far we have talked about stopping bad changes. Now think about the moment one gets through anyway. You need to push a fix. That fix travels through the control plane. What if the control plane, or the tools you use to reach it, are also down?

This is the circular dependency problem. Cloudflare found that during its November outage, its own bot-check widget Turnstile was down, and the dashboard login page used Turnstile, so many customers couldn't log in to make changes. Its plan afterwards was to "remove any circular dependencies" and build break-glass access. By 2026 it reported backup authorization paths for 18 key services. In Facebook's October 4, 2021 outage, a command during routine maintenance disconnected the global backbone. An audit tool that should have blocked the command had a bug. The outage also took down internal tools, so engineers had to go on site to data centers, where security measures slowed them down further.

Recovery itself can also cause a second outage. When Google's Service Control tasks restarted in the large us-central1 region, they all hit the underlying Spanner database at once, a "herd effect" that overloaded it. Google's report says Service Control lacked randomized exponential backoff. That is a metastable-failure story, and it has its own doc.

### Step eleven: the last subtle trap, when "last known good" goes bad

We said the data plane should fall back to its last known good config. But who decides what "good" means? Usually, a config becomes the last known good once its rollout completes successfully.

Azure Front Door's October 29, 2025 outage broke exactly this. Config changes across two versions of the control plane produced incompatible metadata. The resulting crash happened asynchronously, after loading, so the health checks all passed during the staged rollout. The rollout completed. The bad metadata became the last known good snapshot. Then a latent bug in asynchronous cleanup caused crashes across the fleet. Reloading configuration took about four and a half hours.

Microsoft's fixes are instructive. One is decoupling: if the main process crashes, worker processes keep serving traffic on the last known good config. Another it calls a Food Taster: a separate, isolated process that loads and exercises new config first, before the main process touches it, like a royal food taster. And cleanup operations must now go through the same guarded stages as everything else.

### The full picture

Now hold the whole thing in your head. The data plane does the work and never calls the control plane on the hot path. It keeps local copies of config and enough spare capacity that it needs nothing from the control plane during a failure. That is static stability. The control plane decides and distributes. Every change it sends, code or config, goes through validation, then staged waves with bake time and health gates, with automatic rollback. New behaviour hides behind flags that are off by default. The data plane treats incoming config as untrusted, refuses bad input and keeps the last known good version, tested in a separate process first. There is a fast lane for urgent changes, but it is still staged. And the path to push a fix does not depend on the thing that broke.

## The mental model

Think of a restaurant chain with 500 outlets across India.

The head office is the control plane. It decides the menu, the recipes and the prices, and sends them out. The outlet kitchens are the data plane. They cook every order, all day, at high volume.

Static stability is a kitchen that keeps a printed recipe binder. If the head office phone lines go dead, the kitchens keep cooking from the binder. They don't call head office for every dosa. Spare capacity is each city having enough kitchens that if one shuts for a day, the others can absorb its orders without hiring in a panic.

The global push is head office faxing a new recipe to all 500 outlets at 11 in the morning, with a typo that says 500 grams of salt instead of 5. Every outlet ruins lunch at the same moment.

A staged rollout is trying the new recipe in two outlets first, for a full day, tasting every plate. That day is the bake time. Then one city, then a region, then the whole country.

Consumer-side validation is a head chef who reads the new recipe, sees 500 grams of salt, refuses it, and keeps cooking from the old binder page while calling head office.

The Food Taster is a trainee who cooks the new recipe in a side kitchen before the main line ever sees it.

The kill switch is head office's one-line message: "Go back to the old recipe." And break glass is making sure that message can still reach the outlets when head office's main phone system is the thing that failed.

Last known good poisoning is a recipe that tastes fine on day one but spoils overnight. It passed the tasting and got filed in the binder as the approved version. Now the backup is the bad recipe.

The takeaway: the thing that runs the world should never need the thing that changes the world, and the thing that changes the world should never change all of it at once.

## The types, going deeper

### How config reaches the data plane: push, poll and watch

There are three common ways to move config from control plane to data plane.

With push, the control plane sends the new config to every machine. It is fast, and it is the easiest way to accidentally do a global push. Cloudflare's Quicksilver is a config store that reaches most servers within seconds, as Cloudflare describes it. That speed is a feature for emergencies and a risk for every ordinary change.

With poll, each data plane machine asks for config every so often, say every 30 seconds. It is simple and gives you natural spreading over time, but only by luck, not by design. It also creates load on the control plane that grows with fleet size, and if all machines poll on the same schedule, they hit the control plane together. Add jitter to poll intervals.

With watch, machines open a long-lived stream and the control plane sends changes as they happen. Kubernetes controllers use watches on the API server. Envoy proxies use a family of streaming APIs called xDS. Watch is efficient and fresh, but a mass reconnect after a control plane restart can be a thundering herd.

Whichever you choose, the rollout policy should live above the transport. Don't let "the transport is instant" become "the rollout is instant."

### What the data plane does when it can't reach the control plane

When the data plane can't get fresh config, it has three choices.

Fail static, sometimes called fail stale, means keep using the last config you had. This is the default you want for most things. Routing rules, feature configs and rate limits from five minutes ago are almost always fine. Cloudflare now describes falling back to last known good as "fail stale" where possible. The risk is staleness that lasts forever without anyone noticing. So export a metric for config age on every machine, and alert when it grows.

Fail open means allow the request anyway. Google's first remediation after June 2025 was to make Service Control fail open, so that a failing check still lets API requests through. That is right for a quota check, because briefly over-serving quota is better than refusing all traffic. Cloudflare took the same line for Bot Management: a module failure should let traffic pass with a reasonable classification instead of dropping it.

Fail closed means refuse the request. This is right for security checks where letting a request through is worse than an outage, such as a revoked credential or a blocked payment. But fail closed turns control plane trouble into data plane downtime, so use it only where it truly matters.

The senior move is to decide this per check, write it down, and test it. Don't let it be decided by whichever exception happens to be thrown.

### Validation, layer by layer

Think of config validation as several fences, each catching different things.

The first fence is schema and type checks at authoring time. Fields present, types correct, values in ranges.

The second fence is semantic checks. Does this rule reference a customer that exists? Does this route point to a live backend? Does the feature count stay under the consumer's hard limit? Cloudflare's feature file would have been caught by a check that the count stays under 200.

The third fence is the consumer itself. Parse defensively. Enforce limits gracefully. If a config is bad, reject it, log it, raise an alert, and keep the old one. Never crash the serving process because of config.

The fourth fence is a sandboxed trial load, the Food Taster idea. A separate process, or a shadow instance, loads the new config and runs sample traffic through it before the real process adopts it. This catches bugs that only show up when the config is actually used, including asynchronous ones.

The fifth fence is fuzzing and fault injection. CrowdStrike's planned changes included fuzzing, stress testing and fault injection for content updates. Microsoft mentioned cross-version validation and fuzz testing.

Here is a small Python sketch of the consumer-side fence. It loads a new config, validates it, and falls back to the last known good on any problem, so the serving process never dies because of bad config.

```python
import json, logging, time

MAX_FEATURES = 200

class ConfigHolder:
    def __init__(self, initial: dict):
        self.current = initial          # last known good
        self.loaded_at = time.time()

    def try_update(self, raw: bytes) -> bool:
        try:
            cfg = json.loads(raw)
            features = cfg["features"]
            if not isinstance(features, list):
                raise ValueError("features must be a list")
            if len(features) > MAX_FEATURES:
                raise ValueError(f"{len(features)} features exceeds {MAX_FEATURES}")
            if len({f["name"] for f in features}) != len(features):
                raise ValueError("duplicate feature names")
        except Exception as e:
            logging.error("rejected config, keeping last known good: %s", e)
            return False                 # alert on this metric
        self.current, self.loaded_at = cfg, time.time()
        return True

    def age_seconds(self) -> float:
        return time.time() - self.loaded_at   # alert if this grows too large
```

Notice the two metrics this gives you: how many configs were rejected, and how old the current config is. Both should page someone.

### Progressive rollout: waves, bake time, health gates, rollback

A progressive rollout has four parts.

Waves are the slices. A typical shape for a global service is: one canary cell or a handful of hosts, then one Availability Zone, then one small region, then a larger region, then the rest in growing steps. If you use cell-based architecture, cells are natural waves, because a bad change is contained to one cell.

Bake time is how long you wait at each wave. It needs to be longer than the time a problem takes to show. A crash on load shows in seconds. A memory leak might take hours. An asynchronous cleanup bug, like Azure's, might show only after a while. Early waves usually bake longer than later ones, because that is where you learn the most per unit of risk.

Health gates are the automatic checks between waves. Crash rate, error rate, latency percentiles, CPU and memory, plus business signals like successful checkouts. Compare the canary to a control group rather than to a fixed threshold, so normal daily swings don't fool you.

Here is a gap that Google's incident exposed: a canary only proves something if it exercises the new code path. The quota-check code rolled out region by region for two weeks and passed, because the triggering data never reached it during that time. So a good gate also asks "did the new path actually run?" Emit a counter when the new code runs, and make the rollout wait until the counter is well above zero.

Automatic rollback is the last part. If a gate fails, the system reverts without waiting for a human. Humans are slow at 3 in the morning.

Here is a minimal rollout controller sketch. It walks through waves, waits the bake time, checks gates, and rolls back everything it touched if any gate fails.

```python
WAVES = [
    ("canary-cell", 0.001, 30 * 60),   # name, fraction, bake seconds
    ("one-az",      0.02,  60 * 60),
    ("one-region",  0.10,  60 * 60),
    ("half",        0.50,  30 * 60),
    ("all",         1.00,  0),
]

def rollout(change, fleet, health):
    done = []
    for name, fraction, bake in WAVES:
        targets = fleet.select(fraction, exclude=done)
        fleet.apply(change, targets)
        done += targets
        sleep(bake)
        if not health.ok(targets, baseline=fleet.others(done)):
            fleet.revert(change, done)
            raise RolloutFailed(name)
        if not health.new_path_exercised(targets, change):
            fleet.revert(change, done)
            raise RolloutFailed(f"{name}: new code path never ran")
```

The cost of all this is time. A careful global rollout can take days. That is why teams are tempted to skip it for "just config," and why every postmortem in this doc ends with "config will now be rolled out like code."

### Feature flags and kill switches

A feature flag is a config value that turns a code path on or off at runtime. Used well, it separates deploying code from releasing behaviour. You deploy with the flag off, then turn it on in stages.

Three cautions for a senior engineer.

First, the flag system is itself a global config system. Flipping a flag for "100 percent of users" is a global push. Apply the same staging to flag changes that you apply to config.

Second, flags pile up. Every flag doubles the number of possible states. Old flags that nobody dares remove become hidden landmines. Give each flag an owner and an expiry date.

Third, kill switches must be tested. A kill switch used for the first time during an incident is an untested code path running on every machine. Cloudflare's December 5 incident is the example. Exercise kill switches regularly, in game days or in production on a small slice.

### Static stability math for capacity

If you have N zones and want to survive losing one with no control plane action, the remaining N minus 1 zones must carry the full load. So each zone must be able to carry one over N minus 1 of the load, while normally carrying one over N.

With three zones, each normally carries one third but must be able to carry one half. One half divided by one third is 1.5, which is the 50 percent overprovisioning AWS describes, with each zone at about 66 percent of its capacity. With four zones, each must carry a third while normally carrying a quarter, so you overprovision by about 33 percent. With two zones, you need 100 percent extra. More zones make static stability cheaper, which is one reason large services spread wide.

The same reasoning applies to anything the data plane needs during failure: connection pools, cached credentials, certificates with enough validity left, DNS answers with sensible time-to-live values. Ask of each one: if the control plane were gone for six hours, would this still work?

### The global push anti-pattern and how to design the fast lane

Here is how to recognise a global push in a design review. Someone says "it's just a config change." The transport is described as "instant." The change is generated automatically on a timer, like Cloudflare's five-minute feature file, so no human looks at each one. Or the change is "data," like a policy record or a content file, so it is exempt from the code deploy process.

When you really do need speed, design the fast lane on purpose.

- Keep the same waves, but compress the bake times to minutes.
- Start with the lowest-risk cohort, such as internal traffic or free customers.
- Gate automatically on crash rate, which shows up fastest.
- Make sure the consumer rejects bad input and stays on last known good.
- Keep a tested kill switch that can disable the whole new feature, not just the last change.

This gives you most of the speed and contains most of the blast.

### Designing the recovery path

Finally, design for the day the bad change gets through.

Keep break-glass access that does not depend on your normal login, your normal network path or your normal tools. Cloudflare built backup authorization paths for 18 key services and ran an engineering-wide drill with more than 200 people in April 2026.

Remove circular dependencies. Your status page should not run on the infrastructure it reports on. Your dashboard login should not depend on the service that is down.

Plan restarts so they don't stampede. When thousands of tasks restart at once, they all rebuild caches and open connections together. Use randomized exponential backoff, throttle task creation, and ramp traffic back slowly. Google had to throttle task creation and route traffic to multi-regional databases to recover us-central1. Facebook, after its 2021 outage, brought services back gradually because reversing a large drop in power use suddenly could put "everything from electrical systems to caches at risk."

## In the real world

**Google Cloud, June 12, 2025.** Errors began at 10:51 Pacific time. A new Service Control feature for additional quota policy checks had been released on May 29, rolled out region by region, but the failing code path was never exercised. On June 12, a policy change with unintended blank fields was inserted into the regional Spanner tables Service Control reads, and it replicated globally within seconds. The binary hit a null pointer and crash-looped in every region. SRE began triage within 2 minutes, identified the root cause within 10 minutes, and completed the red-button rollout within about 40 minutes. The large us-central1 region recovered more slowly because restarting tasks overloaded Spanner in a herd effect without randomized exponential backoff. Google's remediation list includes making Service Control fail open, propagating globally replicated data incrementally with time to validate, requiring feature flags disabled by default on critical binary changes, and auditing all systems for randomized exponential backoff.

**Cloudflare, November 18, 2025.** A database access-control change deployed at 11:05 UTC made a metadata query return duplicate rows. The Bot Management feature file, regenerated every five minutes, roughly doubled in size and exceeded the proxy's limit of 200 features. The Rust proxy panicked on an unhandled error. Because only some database nodes had the change, the network flipped between good and bad files for a while, which made engineers first suspect a large attack. Main impact was resolved at 14:30 UTC and all services by 17:06 UTC. Follow-ups included hardening ingestion of Cloudflare-generated config files like user input, and adding more global kill switches.

**Cloudflare, December 5, 2025.** While raising a buffer limit from 128 kilobytes to 1 megabyte to protect customers from a React Server Components vulnerability, Cloudflare used its global configuration system, which propagates in seconds, to disable an internal testing tool. The killswitch had never been applied to that rule type. The older FL1 proxy hit a Lua error and returned HTTP 500 errors for about 28 percent of HTTP traffic for about 25 minutes. The newer FL2 proxy, written in Rust, did not have the bug.

**Cloudflare's Code Orange: Fail Small, completed May 2026.** Most internal config changes now roll out progressively with health monitoring through a system called Snapstone. Systems fall back to last known good config where possible, and otherwise each failure case is set deliberately to fail open or fail closed. Workers runtime changes start with free-customer traffic. They wrote an internal engineering code, including a rule against `.unwrap()` outside tests, enforced with AI code review.

**CrowdStrike, July 19, 2024.** A Rapid Response Content update for Windows hosts, Channel File 291, was released at 04:09 UTC and reverted at 05:27 UTC. The sensor expected 20 input fields and the update provided 21, causing an out-of-bounds read and a crash. A bug in the Content Validator let one of two template instances pass. Microsoft estimated about 8.5 million Windows devices were affected. CrowdStrike's fixes included staged deployment rings, customer control over when content deploys, bounds checks in the content interpreter, and new validator checks.

**Azure Front Door, October 2025.** On October 9, a manual cleanup of stuck tenant metadata bypassed the config protection layer and triggered a latent data plane bug at some edge sites, with impact mainly in Europe and Africa. On October 29, config changes across two control plane versions produced incompatible metadata. The failure was asynchronous, so health checks passed during a staged rollout, and the bad metadata became the last known good snapshot. Reloading configuration took about four and a half hours. Fixes include decoupling worker processes so they keep serving on last known good when the master crashes, a Food Taster process that validates config in isolation first, and guarding cleanup operations like any other change. Config changes were frozen from October 29 to November 5, 2025.

**AWS us-east-1, October 19 and 20, 2025.** A latent race condition between two automation components that manage DynamoDB's DNS records left the regional endpoint with an empty record, and the automation could not repair it. DynamoDB errors ran from 11:48 PM to 2:40 AM Pacific time. Downstream, EC2 launches failed for hours because the system that manages physical hosts depended on DynamoDB. Running instances were unaffected, which is static stability doing its job. AWS disabled the DNS automation worldwide until the race is fixed and protections are added. This incident is also a textbook metastable failure, covered in the companion doc.

**Facebook, October 4, 2021.** A command issued during routine maintenance, meant to assess backbone capacity, disconnected the global backbone. An audit tool that should have stopped it had a bug. Facebook's DNS servers are designed to withdraw their internet route announcements when they can't reach the data centers, so they became unreachable even though they were running. Internal tools also broke, engineers had to go on site, and services were brought back gradually to avoid power and cache surges.

**Facebook's Configerator, 2015.** Facebook's configuration was updated thousands of times per day by thousands of engineers. Every change passed automated validators, code review, integration tests and a staged canary: 20 servers, then a cluster of thousands. Canary testing took about 10 minutes, and distribution to servers after commit took only seconds. This is the model: fast transport, careful rollout.

## Questions to sit with

Your team's feature-flag service lets anyone flip a flag to 100 percent of users instantly. Is that a control plane problem?

Answer: Yes. A flag flip is a config change that alters running behaviour on every machine, so a 100 percent flip is a global push. Add staged percentages with automatic health gates, and make "instant to 100 percent" a break-glass action that is logged and rare.

Your API gateway checks every request against an authorization service. That service goes down. Should the gateway fail open or fail closed?

Answer: It depends on what the check protects. For authentication and authorization, usually fail closed, but reduce the dependency by caching signed tokens or recent decisions locally, so a short outage of the auth service doesn't become an outage of everything. For a quota or analytics check, fail open.

A canary region has run the new config for 24 hours with zero errors. Is it safe to go global?

Answer: Not yet. First check that the new code path actually ran in the canary. Google's quota-check code ran for two weeks without the triggering data ever reaching it. Look for a counter showing the new path executed, and consider whether the canary's traffic looks like the rest of the world's.

Your data plane rejects a bad config and keeps the last known good. Three days later nobody has noticed. What went wrong?

Answer: Nothing alerted on it. Rejected configs and config age must be metrics with alerts. Otherwise fail static silently turns into a fleet running old rules, and the next real change fails to apply without anyone knowing.

Why did Cloudflare's November 18 outage flicker on and off before it got worse?

Answer: The feature file was regenerated every five minutes, and only some database nodes had the permissions change. When generation ran on an updated node, a bad file went out. Otherwise, a good one went out. Eventually all nodes produced the bad file and the failure became steady.

A security team says they can't wait for staged rollout, because threats move in minutes. How do you answer?

Answer: Give them a fast lane that is still staged. Compress waves to minutes, start with the lowest-risk cohort, gate automatically on crash rate, and make sure consumers reject bad content and keep running. You keep most of the speed while no longer risking the whole fleet on one push.

Your Kubernetes API server is down for 20 minutes. What keeps working and what doesn't?

Answer: Running pods keep running and existing Services keep routing, because the kubelet and kube-proxy work from state they already have. What breaks is change: new deploys, scaling, rescheduling failed pods, and anything that needs the API, such as a controller reacting to events. This is static stability in Kubernetes.

## Practice

**Design exercise, 40 minutes: a global config delivery system.** Design the system that delivers rule and config updates to 10 thousand proxy servers in 200 cities. Requirements: normal changes reach everyone within one hour, urgent security changes within 10 minutes, no single change may affect more than 1 percent of traffic before an automatic health check passes, and proxies must keep serving if the config system is down for a day. A good answer includes a local last-known-good copy on each proxy, consumer-side validation that rejects bad config without crashing, defined waves and bake times for both the normal and the fast lane, health gates that compare canary to control and confirm the new path ran, automatic rollback, config-age and rejection metrics with alerts, a tested kill switch, and break-glass access that does not depend on the config system. You pass if you can explain what happens, minute by minute, when a config that crashes the parser is submitted to the fast lane. For a timed rep, Hello Interview's Guided Practice at https://www.hellointerview.com is a good place to practise infrastructure design questions under time pressure.

**Coding lab, 60 minutes: a safe config loader.** In Python, build a config holder like the sketch above, with a maximum feature count, duplicate detection and a last-known-good fallback. Write tests with pytest. You pass when: a valid config is adopted; a config with 201 features is rejected and the old one stays in use; a config with duplicate names is rejected; malformed JSON is rejected; the rejection counter increments each time; and no test can make the holder raise an exception to the caller.

**Coding lab, 60 minutes: a rollout controller.** Build a small simulator with 1,000 fake hosts and a rollout controller with at least four waves. Inject a bad change that raises the error rate on any host that gets it. You pass when the controller stops after the first wave and rolls back, and the total number of hosts that ever ran the bad change is under 1 percent. Then inject a bad change whose new code path is never triggered in the canary, and show that your "new path exercised" check blocks promotion.

**Debug this incident.** At 14:02, error rates jump to 40 percent in every region at once. Deploy logs show no code deploys in the last 24 hours. At 14:07, errors drop to 5 percent, then jump to 40 percent again at 14:12. Write down, in order, what you would check and why. A good answer notices that "all regions at once" points to a globally distributed change such as config, data or a flag rather than capacity. It notices that the roughly five-minute flicker points to a periodically generated artefact, like Cloudflare's feature file. It lists checking recent config, flag and data changes, comparing good and bad versions of generated files, stopping the generator, pushing a known-good file, and then asking why the consumer crashed instead of keeping the last known good.

## Related docs

- [Metastable failures and retry storms](metastable_failures_retry_storms.md)
- [Cell-based architecture](cell_based_architecture.md)
- [Multi-tenancy and noisy neighbours](multi_tenancy_noisy_neighbors.md)
- [Kubernetes at scale](kubernetes_at_scale.md)
- [Service mesh and eBPF](service_mesh_ebpf.md)
- [Observability at scale](observability_at_scale.md)
- [Edge compute and Durable Objects](edge_compute_durable_objects.md)
- [Outages of 2024 and 2025, case studies](../case-studies/outages_2024_2025.md)
- [Productionizing](../productionizing.md)
- [Multi-region and disaster recovery](../resilience/multi_region_dr.md)
- [Backpressure and load shedding](../requests/backpressure_load_shedding.md)
- [Consensus and coordination](../data/consensus_and_coordination.md)
- [DNS and service discovery](../foundations/dns_and_service_discovery.md)

## Sources

- https://status.cloud.google.com/incidents/ow5i3PPK96RduMcb1SsW : Google Cloud's official incident report for the June 12, 2025 Service Control outage.
- https://blog.cloudflare.com/18-november-2025-outage/ : Cloudflare's postmortem for the November 18, 2025 Bot Management feature-file outage.
- https://blog.cloudflare.com/5-december-2025-outage/ : Cloudflare's postmortem for the December 5, 2025 killswitch and global config outage.
- https://blog.cloudflare.com/fail-small-resilience-plan/ : Cloudflare's Code Orange plan, treating config like code, Health Mediated Deployment.
- https://blog.cloudflare.com/code-orange-fail-small-complete/ : Cloudflare's May 2026 report on completing Code Orange, Snapstone, fail stale, break glass.
- https://www.crowdstrike.com/blog/falcon-content-update-preliminary-post-incident-report/ : CrowdStrike's preliminary post-incident report, timings and Content Validator bug.
- https://crowdstrike.com/wp-content/uploads/2024/08/Executive-Summary_Root-Cause-Analysis_Channel-File-291.pdf : CrowdStrike's root cause analysis executive summary, 20 versus 21 input fields.
- https://www.crowdstrike.com/en-us/blog/channel-file-291-rca-available/ : CrowdStrike's note announcing the root cause analysis.
- https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/ : Microsoft's post estimating 8.5 million affected Windows devices, less than one percent of all Windows machines.
- https://techcommunity.microsoft.com/blog/azurenetworkingblog/-/4479416 : Microsoft's Azure Front Door resiliency post on the October 9 and 29, 2025 incidents, last known good, Food Taster.
- https://www.infoq.com/news/2025/11/azure-afd-control-plane-failure : InfoQ summary of the Azure Front Door October 2025 outage timeline.
- https://aws.amazon.com/message/101925/ : AWS's official summary of the October 19 and 20, 2025 us-east-1 outage.
- https://builder.aws.com/content/3K9SiqiJ369TGkkGzqPM95BuYWI/static-stability-using-availability-zones : AWS Builders' Library article on static stability and control versus data planes.
- https://sre.google/sre-book/introduction/ : Google SRE book introduction, roughly 70 percent of outages come from changes.
- https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/ : Facebook's explanation of the October 4, 2021 backbone outage.
- https://blog.acolyer.org/2015/10/16/holistic-configuration-management-at-facebook/ : Summary of Facebook's 2015 Configerator and Gatekeeper paper.
