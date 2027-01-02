# My Learning

## [Open the listening site](https://akhil2308.github.io/my-learning/)

Every doc in this repo as a web page, made for Edge Read Aloud: open a topic, pick a doc and press play. Code and diagrams are hidden until you ask for them.

Jump to a topic: [AI concepts](https://akhil2308.github.io/my-learning/#ai-concepts) · [System design](https://akhil2308.github.io/my-learning/#system-design) · [Cloud](https://akhil2308.github.io/my-learning/#cloud) · [Coding](https://akhil2308.github.io/my-learning/#code) · [Databases](https://akhil2308.github.io/my-learning/#db) · [Fundamentals](https://akhil2308.github.io/my-learning/#fundamentals) · [AI engineering](https://akhil2308.github.io/my-learning/#ai) · [Interview](https://akhil2308.github.io/my-learning/#interview) · [Python](https://akhil2308.github.io/my-learning/#python)

Personal learning vault: DSA practice, system design, backend engineering, and AI/LLM engineering. Organized as a curriculum, not just a pile of notes.

---

## Repository Map

```
├── ai-concepts/                  # How modern AI works, foundations to safety
├── ai/                           # AI engineering deep dives
├── system-design/                # System design curriculum, including security/
├── cloud/                        # AWS, Azure and GCP compared
├── code/                         # DSA technique guides
├── db/                           # Database internals
├── fundamentals/                 # OS, concurrency, networking, machine
├── interview/                    # Interview preparation
├── python/                       # Python tooling notes
├── leveling-system.json          # 6-level gamified LeetCode curriculum
└── leveling-system-solutions/    # Solved problems
```

---

## DSA — `code/` + `leveling-system.json`

Techniques (each with the core template, key insights, and mapped LeetCode problems):

| Doc | Covers |
|---|---|
| [sliding_window](code/technique/sliding_window.md) | Fixed & variable windows |
| [two_pointers](code/technique/two_pointers.md) | Converging, fast/slow, two sequences |
| [prefix_sum](code/technique/prefix_sum.md) | Range queries, prefix + hashmap pattern |
| [binary_search](code/technique/binary_search.md) | The one template, search-on-answer |
| [backtracking](code/technique/backtracking.md) | Choose/explore/un-choose, pruning |
| [heaps](code/technique/heaps.md) | Top-K, k-way merge, two heaps |
| [dynamic_programming](code/technique/dynamic_programming.md) | Memo vs tabulation, the 5 core patterns |
| [Permutation](code/Permutation.md) / [combinations](code/combinations.md) | Enumeration foundations |

Practice flow: pick the current level in `leveling-system.json` → solve → keep both versions in `leveling-system-solutions/`.

---

## System Design — `system-design/`

### Reading order (the load-bearing five first)

1. [queueing_theory](system-design/requests/queueing_theory.md) — Little's Law, the utilization hockey stick (*the why behind everything*)
2. [capacity_estimation](system-design/resilience/capacity_estimation.md) — latency ladder, back-of-envelope method
3. [consistency_models](system-design/data/consistency_models.md) — CAP/PACELC done properly
4. [consistent_hashing](system-design/data/consistent_hashing.md) — rings, virtual nodes
5. [event_driven_kafka](system-design/data/event_driven_kafka.md) — partitions, consumer groups, delivery semantics

Then everything else hangs off those.

### Foundations
- [What_is_a_Protocol](system-design/What_is_a_Protocol.md) · [load balancer](system-design/load%20balancer.md) · [Messaging models: RabbitMQ/Kafka/ActiveMQ](system-design/Messaging_Models_and_Comparison_RabbitMQ_Kafka_ActiveMQ.md)
- [caching](system-design/caching.md) — write strategies, stampede/penetration/hot-key
- [database_scaling](system-design/database_scaling.md) — the ladder: replicas → partitioning → sharding
- [productionizing](system-design/productionizing.md) — the 13-dimension production-readiness checklist

### `requests/` — request management at scale
- [rate_limiting](system-design/requests/rate_limiting.md) — algorithms + distributed enforcement
- [api_gateway](system-design/requests/api_gateway.md) — gateway responsibilities, BFF, mesh vs gateway
- [backpressure_load_shedding](system-design/requests/backpressure_load_shedding.md) — bounded queues, shedding, adaptive concurrency
- [connection_management](system-design/requests/connection_management.md) — HTTP/1.1→3, pooling math, TCP gotchas
- [async_request_patterns](system-design/requests/async_request_patterns.md) — polling vs webhooks vs SSE vs WebSockets
- [queueing_theory](system-design/requests/queueing_theory.md)

### `compute/` — scaling compute
- [stateless_design](system-design/compute/stateless_design.md) — where every kind of state goes
- [horizontal_scaling_autoscaling](system-design/compute/horizontal_scaling_autoscaling.md) — HPA signals, cold starts
- [serverless_vs_containers](system-design/compute/serverless_vs_containers.md) — the trade-off matrix

### `data/` — distributed data & coordination
- [consistency_models](system-design/data/consistency_models.md) · [consistent_hashing](system-design/data/consistent_hashing.md)
- [consensus_and_coordination](system-design/data/consensus_and_coordination.md) — Raft, distributed locks, fencing tokens
- [distributed_transactions](system-design/data/distributed_transactions.md) — 2PC vs sagas, the outbox pattern
- [event_driven_kafka](system-design/data/event_driven_kafka.md) — Kafka internals, event sourcing, CQRS
- [cdn_and_edge](system-design/data/cdn_and_edge.md) — cache-control, edge compute
- [id_generation](system-design/data/id_generation.md) — UUIDv7, Snowflake, why auto-increment breaks
- [search_and_analytics](system-design/data/search_and_analytics.md) — inverted indexes, OLTP vs OLAP, columnar

### `resilience/`
- [multi_region_dr](system-design/resilience/multi_region_dr.md) — RTO/RPO tiers, active-passive vs active-active
- [capacity_estimation](system-design/resilience/capacity_estimation.md)

### Practice
- [System Design Challenge Simulator](system-design/System%20Design%20Challenge%20Simulator.md) — LLM prompt that runs progressive design interviews with escalating failure scenarios. **Use it against the docs above.**
- [my problem](system-design/my%20problem.md) — the original gap analysis this curriculum answers

---

## Security — `system-design/security/`

- [authn_authz](system-design/security/authn_authz.md) — password hashing, sessions vs JWT, OAuth2/OIDC+PKCE, RBAC→ABAC→ReBAC, the BOLA rule
- [web_api_attacks](system-design/security/web_api_attacks.md) — injection family, XSS, CSRF, SSRF, mass assignment, supply chain (attack→defense table)
- [infrastructure_security](system-design/security/infrastructure_security.md) — practical crypto map, TLS/mTLS, secrets lifecycle, network/container/K8s/cloud hardening

---

## AI / LLM Engineering — `ai/`

- [rag-guide](ai/rag-guide.md) — advanced RAG architecture
- [llm-fine-tuning](ai/llm-fine-tuning.md) — fine-tuning pipeline
- [AWQ & GPTQ](ai/AWQ%20&%20GPTQ.md) — quantization

Agents, inference and serving, evals and agent security are covered in `ai-concepts/`, starting with the [glossary](ai-concepts/10-landscape/02_glossary.md) or [what an agent is](ai-concepts/07-agents/01_what_an_agent_is.md).

---

## Python — `python/`
- [ruff-guide](python/ruff-guide)

---

## External Resources

### Redis
- https://www.dragonflydb.io/guides/redis-best-practices
- https://medium.com/@sunny_81705/redis-master-slave-architecture-e730403cb495
- https://medium.com/@chaewonkong/redis-sentinel-vs-redis-cluster-a-comparative-overview-8c2561d3168f

### Database
- https://estuary.dev/blog/database-sharding/

### Rate Limiting
- https://medium.com/fluxninjahq/why-adaptive-rate-limiting-is-a-game-changer-79f130e6ec71

### WebSocket
- https://ably.com/topic/websockets
- https://www.designgurus.io/answers/detail/how-to-understand-websockets-and-real-time-communication-for-interviews
- https://medium.com/nerd-for-tech/scaling-websockets-horizontally-a-simple-guide-for-beginners-bf8b06c042f7

#### Conflict Resolution & Synchronization
- Operational Transformations (OT) and Conflict-Free Replicated Data Types (CRDTs) — see [consistency_models](system-design/data/consistency_models.md) for the CRDT context

&nbsp;

## AWS Deployment Environment Summary for Backend Engineers

This document summarizes key AWS services and concepts relevant for backend deployments, particularly microservices architectures.

**Core AWS Services for Backend Deployment:**

*   **EC2 (Elastic Compute Cloud): Virtual Servers**
    *   **What it is:** Rentable virtual servers in the cloud.
    *   **Backend Relevance:** Foundation for running applications, provides flexibility and control. Can be used directly or as worker nodes for container orchestration.
    *   **Key Concepts:** Instance Types (optimized for different workloads), AMIs (pre-configured OS images), Security Groups (virtual firewalls), Auto Scaling (dynamic scaling of instances).

*   **ECS & EKS (Elastic Container Service & Kubernetes Service): Container Orchestration**
    *   **What they are:** Services for running and managing Docker containers. EKS is managed Kubernetes.
    *   **Backend Relevance:**  Essential for deploying and scaling microservices using containers. Kubernetes (EKS) is industry standard for orchestration.
    *   **Key Concepts:** Docker (containerization), Kubernetes core concepts (Pods, Deployments, Services, Namespaces), EKS Clusters (managed Kubernetes), Fargate (serverless compute for containers).

*   **S3 (Simple Storage Service): Object Storage**
    *   **What it is:** Scalable, durable, and cost-effective object storage for files and data.
    *   **Backend Relevance:** Storing static assets, backups, data lake foundation.
    *   **Key Concepts:** Buckets (storage containers), Objects (files), Storage Classes (different tiers for cost optimization based on access frequency), Versioning, Access Control (IAM policies).

*   **RDS (Relational Database Service): Managed Relational Databases**
    *   **What it is:** Managed relational databases (Postgres, MySQL, etc.).
    *   **Backend Relevance:** Persistent data storage for applications. Postgres is specifically mentioned in the job description. Reduces operational overhead of database management.
    *   **Key Concepts:** Database Engines (Postgres focus), Instance Classes, Storage Types, Backups & Recovery, Multi-AZ Deployments (High Availability), Security (Security Groups, Encryption).

*   **SQS (Simple Queue Service): Message Queue**
    *   **What it is:** Fully managed message queuing service for asynchronous task processing and decoupling services.
    *   **Backend Relevance:** Implementing asynchronous tasks (background jobs), improving application responsiveness, decoupling microservices.
    *   **Key Concepts:** Queues, Messages, Producers & Consumers, Standard vs. FIFO Queues, Visibility Timeout, Dead-Letter Queues.

*   **VPC (Virtual Private Cloud): Virtual Networking**
    *   **What it is:**  Allows creation of isolated private networks within AWS for security and control.
    *   **Backend Relevance:**  Isolating backend infrastructure, network segmentation (public vs. private subnets), security.
    *   **Key Concepts:** Subnets (public and private), Route Tables, Internet Gateways, NAT Gateways, Security Groups, Network ACLs.

*   **IAM (Identity and Access Management): Security and Permissions**
    *   **What it is:** Service for managing access to AWS resources securely.
    *   **Backend Relevance:**  Implementing principle of least privilege, securing AWS infrastructure, service-to-service authentication.
    *   **Key Concepts:** Users, Groups, Roles (for granting permissions to services), Policies (JSON documents defining permissions).

**Basic Microservices Architecture on AWS with EKS (Example):**

```
Internet <-> Ingress Controller (API Gateway) [Public Subnet] -> EKS Worker Nodes (Microservices as Pods/Containers) [Private Subnet] <-> RDS Postgres (Database) [Private Subnet], SQS (Message Queue) [Private Subnet], S3 (Object Storage)
                                                                                                  ^
                                                                                                  |
                                                                             Monitoring & Logging Services
                                                                             (CloudWatch, Prometheus, Grafana, ELK - Hybrid Deployment)
```

*   **Ingress Controller (API Gateway):**  Entry point in a Public Subnet for external traffic.
*   **EKS Worker Nodes (Microservices):** Core application logic running as containers in Pods within Private Subnets.
*   **RDS Postgres, SQS, S3:** Backend services in Private Subnets for data persistence, asynchronous tasks, and object storage.
*   **Monitoring & Logging:**  Hybrid deployment, with collection agents inside EKS and backend storage/visualization often outside or in a dedicated monitoring infrastructure.

**Key Architectural Considerations for AWS Deployments (Interview Focus):**

*   **Scalability:** Design for horizontal scaling using Auto Scaling, EKS scaling, load balancing.
*   **Reliability & High Availability:** Multi-AZ deployments, fault tolerance.
*   **Security:** VPCs, Subnets, Security Groups, IAM, Encryption.
*   **Performance:** Instance type selection, database optimization, caching.
*   **Cost Optimization:** Right-sizing resources, storage class selection, reserved instances.
*   **Monitoring & Observability:** Comprehensive monitoring and logging for application and infrastructure health.

**Monitoring & Logging Stacks (Common Examples):**

*   **Metrics:** Exporters (in EKS) + Prometheus (backend) + Grafana (visualization)
*   **Logs:** Fluentd/Fluent Bit (in EKS) + Loki (backend) + Grafana (visualization)  OR  CloudWatch Logs (AWS Managed) OR ELK Stack (Elasticsearch, Logstash, Kibana - often outside EKS for production).
