# Content plan: make the whole library listenable

For the model doing the work. Read `listening/FORMAT.md` first. Tick boxes in this file as part of each pull request, so a new session can resume from here.

## Rules
1. One branch and one pull request per batch, cut from the latest `main`. Never push to `main`. The owner merges.
2. A doc is done only when `python3 listening/check.py --full <file>` passes. Never edit the checker or the workflow to get a pass. If a rule looks wrong, say so in the pull request.
3. Read every WARN line and fix the ones a listener would trip on.
4. Check every number, date, product claim and company story against a page you actually open. Cut what you cannot confirm. Only opened pages go in Sources.
5. Keep file paths. Keep every technical point and useful snippet from the version on `main`, including its practice rep.
6. This repo and site are public. Add no employer names, internal project names or personal details.
7. The pull request body lists each doc, its word count, and anything you could not verify.
8. After a batch, stop if the `docs` workflow is red, and fix that first.

## Definition of done for one doc
- [ ] `--full` passes
- [ ] Nothing technical from `main` was lost (compare the two side by side)
- [ ] Reading only the prose, with code hidden, still makes sense
- [ ] Links in Related docs resolve

## Phase 1: ship what is already written (30 docs)
Branch `ai-concepts-section` holds 30 docs that pass the sound rules. Bring in only those docs:

`git checkout origin/ai-concepts-section -- 'ai-concepts/0*'`

These follow their own section order (`ai-concepts/STYLE.md` on that branch), so run them without `--full`. Do not restructure them. Fix Related or link errors, then open the pull request.
- [x] Phase 1 merged

## Phase 2: system design from saved drafts (32 docs)
Drafts are on `docs/listen-rewrite-dsa-sysdesign-drafts`. Start each doc from `git show origin/docs/listen-rewrite-dsa-sysdesign-drafts:"<path>"`, compare with `main`, then restructure to the format. The drafts use older headings and mostly lack "Questions to sit with" and "Sources", so this is real work.

- [x] A (read first): `system-design/requests/queueing_theory.md`, `system-design/resilience/capacity_estimation.md`, `system-design/data/consistency_models.md`, `system-design/data/consistent_hashing.md`, `system-design/data/event_driven_kafka.md`
- [ ] B: `system-design/caching.md`, `system-design/database_scaling.md`, `system-design/data/idempotency_retries.md`, `system-design/data/distributed_transactions.md`, `system-design/data/consensus_and_coordination.md`
- [ ] C: `system-design/requests/rate_limiting.md`, `system-design/requests/api_gateway.md`, `system-design/requests/async_request_patterns.md`, `system-design/requests/backpressure_load_shedding.md`, `system-design/requests/connection_management.md`
- [ ] D: `system-design/designs/canonical_1_shortener_ratelimiter.md`, `system-design/designs/canonical_2_feed_notifications.md`, `system-design/designs/canonical_3_chat_presence.md`, `system-design/designs/canonical_4_scheduler_storage.md`, `system-design/load balancer.md`
- [ ] E: `system-design/compute/stateless_design.md`, `system-design/compute/horizontal_scaling_autoscaling.md`, `system-design/compute/serverless_vs_containers.md`, `system-design/data/cdn_and_edge.md`, `system-design/data/id_generation.md`
- [ ] F: `system-design/data/search_and_analytics.md`, `system-design/security/authn_authz.md`, `system-design/security/web_api_attacks.md`, `system-design/security/infrastructure_security.md`, `system-design/productionizing.md`
- [ ] G: `system-design/What_is_a_Protocol.md`, `system-design/Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md`

## Phase 3: modern system design (12 docs)
`git checkout origin/feat/system-design-listen-and-modern -- system-design/modern system-design/case-studies`
They are long and close. Fix sound errors first, then the structure. Check the outage case study dates and causes against the companies' own incident reports.
- [ ] Batches of four, three pull requests

## Phase 4: coding (about 12 docs)
- [ ] Ten drafts in `code/technique/` on the drafts branch. For `sliding_window.md`, use the longer version on `coding-docs-expansion`.
- [ ] `code/Permutation.md` and `code/combinations.md`
Code stays in fences. The prose must explain the idea, the invariant and the walk-through of one input without relying on the code.

## Phase 5: finish AI concepts (19 docs)
The list and one-line scope of each is in `ai-concepts/PLAN.txt` on `ai-concepts-section`. Write the ones in that list with no file yet, following `ai-concepts/STYLE.md` from that branch. Four or five per pull request.
- [ ] Rest of 06 building and 07 agents
- [ ] 08 quality and 09 safety
- [ ] 10 landscape (dated snapshot, search for current facts)

## Phase 6: cloud (1 draft, 11 to write)
Draft on `feat/cloud-platforms`: `cloud/identity/identity_foundations.md`. Each doc compares AWS, Azure and GCP in one place.
- [ ] identity: foundations, workload identity, human access with Entra ID and single sign-on
- [ ] compute: virtual machines and autoscaling, containers and Kubernetes, serverless
- [ ] data: object storage, managed databases, queues and streams
- [ ] network: virtual networks and load balancing
- [ ] devops: delivery pipelines and infrastructure as code, observability and cost

## Phase 7: polish the 45 rewritten docs
Do not rewrite them. Fix only what `check.py` reports without `--full`: mostly diagram blocks (delete them where the prose already says the same thing), stray symbols, and units written as "ms" or "GB". List failures with `python3 listening/check.py --summary`.
- [x] fundamentals
- [x] db
- [x] ai and python

## Not planned
`interview/`, `README.md`, `CURRICULUM.md`, `GAP-MAP.md` and `system-design/my problem.md` are working notes, not lessons. Leave them unless the owner asks.
