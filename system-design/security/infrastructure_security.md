# Infrastructure Security, Cryptography and Secrets

*Your code can be perfect and you can still be breached through the network, the container, the cloud account or a key left in the wrong place.*

## In plain words

Your application code sits on top of a lot of machinery: networks, containers, cloud accounts, encryption keys and passwords for databases. Each of those has its own ways to fail, and attackers are happy to come in through any of them. This doc is about that layer below the code. You don't need to be a cryptographer. You need to know which encryption tools to pick, where to keep secrets, how to wall off your network, and how to notice when someone gets in. The one rule to carry everywhere: **never implement crypto primitives yourself**; use well-known libraries and choose correctly among them.

## Why it matters: the problem

Imagine it's 2 a.m. and your AWS bill alert fires: someone is running hundreds of GPU instances in a region you've never used. You dig in and find the cause. Eight months ago a developer committed an `.env` file to a "temporary" branch of your agent platform's repo. It held a long-lived AWS access key with broad permissions. The branch was deleted, but the key stayed in git history, a bot scraped it, and nobody had rotated it. Your FastAPI code had no bug at all.

Here's a second one. Your LangGraph agent has a "fetch this URL" tool. A user asks it to fetch `http://169.254.169.254/`, which is the cloud metadata service. Your pod is running on an EKS node with the old metadata service settings, so the response contains temporary cloud credentials for the node's role. A small application bug just became a cloud-account takeover, because the infrastructure layer didn't contain it.

This layer matters wherever you deploy: the TLS on your API, the Kubernetes Secrets holding your Postgres password, the security groups around your database, the Dockerfile for your services, the IAM roles your pods use, and the audit logs you'll need on the worst day of the year.

## How it works

Let's follow one request through all the layers, from a user's browser to a row in Postgres and back, and see which defense sits at each step.

**Step one, the connection.** The user's browser opens an HTTPS connection to your API. Transport Layer Security, or TLS, kicks in. The server proves its identity with a certificate, the two sides agree on fresh session keys, and from then on everything is encrypted and tamper-evident.

**Step two, the front door of the network.** The connection lands on a load balancer, which is the only thing in a public subnet. Your application pods and your database live in private subnets with no route in from the internet. A content delivery network and a web application firewall in front of the load balancer soak up floods and filter obvious attack patterns.

**Step three, the container.** The load balancer forwards the request to a pod running your FastAPI service. The container runs as a non-root user, with a read-only filesystem and no extra Linux privileges, from a small image that was scanned for known vulnerabilities in CI.

**Step four, getting the database password.** The service needs to talk to Postgres. It doesn't have a password baked into its image or its git repo. Instead, the pod has a workload identity, a cloud role tied to that specific service, and it uses that identity to ask a secrets manager such as Vault for a database credential. With Vault's dynamic secrets, that credential was created a minute ago and expires soon.

**Step five, the call to the database.** The pod connects to Postgres over the private network. The database's firewall rule admits only the app's security group. Inside the cluster, the call is authenticated with mutual TLS, so even an internal caller has to prove who it is.

**Step six, the data at rest.** The row is stored on a disk encrypted with a key from the cloud's Key Management Service, or KMS. The most sensitive columns, say government ID numbers, are also encrypted by the application itself.

**Step seven, the record.** The login, the authorization decision and any admin action are written to audit logs that ship to a separate, locked-down account, where an attacker who breaks in can't quietly delete them.

*Pause here: in the 2 a.m. key-leak story, which of these seven steps would have prevented the damage?*

Step four. If workloads use workload identity and short-lived credentials, there is no long-lived key to commit in the first place. A secret scanner in CI would have caught the commit, and step seven would at least have told you within minutes instead of weeks.

## The mental model

Think of a bank branch.

The armoured van that carries cash between branches is **TLS**: it hides what's inside and proves it really came from the bank. The van also checks the branch's identity papers before handing anything over; that's certificate validation. When both the van driver and the branch check each other's papers, that's **mutual TLS**.

The building's layout is **network segmentation**. The public lobby is the public subnet, where only the counter, your load balancer, sits. The back office is the private app subnet. The vault room is the private data subnet, and only back-office staff have a door into it. **Zero trust** means every internal door also needs a badge swipe, so someone who sneaks into the back office still can't wander into the vault.

The vault itself is the **secrets manager**. Staff don't carry the vault combination around in their pocket; they sign it out, use it, and return it. **Dynamic secrets** are day passes that stop working at closing time. **Envelope encryption** is how the vault handles thousands of safety deposit boxes: each box has its own key, and all those box keys are locked inside one master box whose key never leaves head office, which is the KMS.

Each employee's limited set of keys is **least privilege IAM**: the teller can open the cash drawer, not the vault. The cleaner, who is your container, works without a master key and can't rewire the alarm, which is running as non-root with dropped capabilities.

The cameras, sign-in sheets and the copy of the tapes kept offsite are **audit logging**. The fire drill everyone has practised is the **incident response plan**.

Where the analogy breaks: stealing a physical key leaves a gap on the hook; copying a digital secret leaves the original exactly where it was. You often have no idea a secret has leaked. That's why rotation and short lifetimes matter so much more in software than in a bank, and why you assume any secret that touched an unsafe place is already copied.

## The layers, from simple to deep

### Cryptography, the practical map

You need to choose correctly among four jobs. Each has one or two right answers today.

**Symmetric encryption** uses the same key to encrypt and decrypt. Reach for it whenever you're encrypting data you'll read back yourself. Use **AES-256-GCM** or ChaCha20-Poly1305. Both are AEAD, which stands for Authenticated Encryption with Associated Data: they encrypt and check integrity in one step, so tampering is detected. Never use AES in ECB mode, which encrypts identical blocks to identical ciphertext. That's the famous "penguin picture" failure, where an encrypted image of a penguin still shows the penguin. Also avoid CBC mode without a MAC, a message authentication code, and the old ciphers DES, 3DES and RC4.

**Asymmetric encryption** uses a key pair: a public key anyone can have and a private key you keep. You reach for it for signatures and for agreeing on keys with a stranger. Use RSA with 2048-bit keys or larger, with the OAEP padding for encryption and PSS for signatures. Or use elliptic curves, which are smaller and faster: **Ed25519** for signatures and X25519 for key exchange. Avoid RSA with the old PKCS#1 v1.5 padding for encryption, and 1024-bit keys.

**Hashing** turns data into a fixed fingerprint for integrity checks. Use **SHA-256**, SHA-3, or BLAKE2 or BLAKE3. Never MD5 or SHA-1, because finding collisions, two inputs with the same hash, is practical for both.

**Password hashing** is the odd one out, because it's deliberately slow. Use **Argon2id**, bcrypt or scrypt. Never a fast hash, not even salted SHA-256. The [authentication and authorization doc](authn_authz.md) explains why.

A few supporting ideas round this out.

HMAC, a hash-based message authentication code, is a keyed hash. It proves a message came from someone holding the key and wasn't changed. You see it in webhook signatures and JWT HS256. Verify it with a constant-time comparison so timing doesn't leak the answer.

Nonces and initialization vectors, the "number used once" that goes into each encryption, **must never repeat under the same key**. With AES-GCM, reusing a nonce is catastrophic: it can reveal plaintext and let attackers forge messages. Random 96-bit nonces or counters are fine, and library defaults handle this. Don't get creative.

For randomness, use Python's `secrets` module, never `random`, for anything security-related: tokens, IDs and nonces. The `random` module is predictable by design.

**Envelope encryption** is how clouds encrypt at scale. Each object is encrypted with its own data key. That data key is itself encrypted by a master key that lives in a KMS or a Hardware Security Module, an HSM, and never leaves it. You store the encrypted data key next to the data. To read the object, you ask KMS to decrypt the small data key, then decrypt the data locally. This enables key rotation and auditing without re-encrypting everything.

In Python, use the `cryptography` package, or its `Fernet` recipe for simple symmetric needs. Composing primitives yourself is how vulnerabilities are born.

Quick reference:

| Job | Use | Never |
|---|---|---|
| **Symmetric encryption** (same key both ways) | **AES-256-GCM** or ChaCha20-Poly1305 (both are AEAD: encrypt + integrity together) | AES-ECB (identical blocks → identical ciphertext — the "penguin picture" failure), CBC without a MAC, DES/3DES/RC4 |
| **Asymmetric** (public/private keypair) | RSA-2048+ (OAEP for encryption, PSS for signatures), or elliptic curves: **Ed25519** (signatures), X25519 (key exchange) — smaller, faster | RSA with PKCS#1v1.5 encryption, 1024-bit keys |
| **Hashing** (integrity/fingerprint) | **SHA-256** / SHA-3, BLAKE2/3 | MD5, SHA-1 (collisions are practical) |
| **Password hashing** (deliberately slow) | **Argon2id**, bcrypt, scrypt | Any fast hash, even salted SHA-256 |

### TLS, what's actually happening

TLS gives you three things. **Confidentiality**, meaning encryption. **Integrity**, meaning tampering is detected. And **authentication**, meaning the certificate proves the server is who it claims to be.

Here's the TLS 1.3 handshake in one breath. The client says hello and includes its half of a key exchange. The server replies with its hello, its certificate and its own half. Both sides then derive the same session keys using ECDHE, Elliptic Curve Diffie-Hellman Ephemeral, and switch to fast symmetric encryption, usually AES-GCM, for the actual data. The point to remember is that asymmetric crypto only bootstraps the session; the bulk of the traffic is symmetric. One recent change: major browsers and CDNs now commonly use a hybrid post-quantum key exchange, X25519 combined with ML-KEM, in this same step.

Certificates form a chain of trust. Your server's certificate is signed by an intermediate certificate authority, or CA, which is signed by a root CA that lives in the operating system's or browser's trust store. Validation means checking the signature chain, the expiry date and that the hostname matches. That's what stops a man-in-the-middle, someone who sits between client and server pretending to each to be the other.

**Forward secrecy** comes from using fresh, throwaway key-exchange keys for every connection. It means a future theft of the server's private key cannot decrypt traffic someone recorded in the past. It's standard in TLS 1.3.

Operationally: require TLS 1.2 at minimum and prefer 1.3. Automate certificates with Let's Encrypt or cert-manager in Kubernetes, because manual certificate renewal is an outage waiting for a calendar reminder. This is becoming mandatory anyway: the industry has agreed to shrink the maximum public certificate lifetime in steps, down to 47 days by 2029. Send the HSTS header, HTTP Strict Transport Security, so browsers always use HTTPS, and redirect port 80 to 443.

**Mutual TLS** means both sides present certificates. It's the standard for service-to-service identity. Service meshes like Istio and Linkerd automate certificate issuing and rotation, using SPIFFE identities, a standard naming scheme for workloads.

And **don't disable verification**. Every `verify=False` "temporary fix" is a permanent man-in-the-middle hole. Fix the CA bundle instead.

### Secrets management

A secret has a lifecycle: **generate, store, distribute, use, rotate, revoke.** Most setups only think about "store".

**Never put secrets in git.** Not in code, not in `docker-compose.yml`, not in a `.env` committed "just for dev". A secret that touched git history is compromised. Rotate it. Rewriting history is cosmetic; assume it was already scraped. Run pre-commit and CI scanners like gitleaks or trufflehog to catch them early.

There's a hierarchy you climb as you grow.

The first rung is `.env` files that are gitignored, for local development only.

The second rung is platform environment variables, such as Kubernetes Secrets or ECS task secrets. That's fine, with one big caveat: Kubernetes Secrets are only base64-encoded, which is not encryption. They're only encrypted if encryption at rest for etcd, the cluster's database, is turned on, and some managed services now turn it on by default. Either way, restrict who can read them with RBAC.

The third rung is a **secrets manager**, such as Vault, AWS Secrets Manager or GCP Secret Manager. Secrets there are encrypted, audited, access-controlled and rotatable. You sync them into Kubernetes with the external-secrets-operator.

The fourth rung is **dynamic secrets**, Vault's killer feature. Instead of one shared database password, Vault mints short-lived database credentials for each service on demand. A leaked credential expires in minutes.

**Rotation must be a non-event.** Support two valid keys at once, the old and the new, so you can rotate without downtime. If rotating a secret is scary, that fear is itself the finding.

**Workload identity beats static keys.** In the cloud, prefer IAM roles bound to the workload over long-lived access keys in environment variables. On EKS that's IAM Roles for Service Accounts, IRSA, or the newer EKS Pod Identity; on GKE it's Workload Identity. The credential is the identity, so there's nothing to leak.

Finally, **scrub secrets from logs, error reporters and tracebacks**. Configure the scrubbing rules in Sentry and OpenTelemetry; don't assume they're on.

*Pause here: you rotate a Postgres password, and for thirty seconds every pod fails to connect. What would have made that a non-event?*

Supporting two valid credentials at once. Create the new one, roll it out to the pods, confirm they're using it, and only then retire the old one. Dynamic secrets sidestep the problem entirely, because each pod already has its own short-lived credential.

### Network security architecture

**Segmentation** is the basic layout. The public subnet holds only the load balancer or ingress. The app and data tiers sit in private subnets with no inbound route from the internet. The database's security group admits only the app's security group: not `0.0.0.0/0`, which means the whole internet, and not even "the VPC's whole address range".

**Egress control** is underrated. Restrict what your services can call out to. It's the difference between "the attacker got remote code execution" and "the attacker got remote code execution and copied the database to their own server".

The **zero trust** mindset says the network perimeter is not the security boundary. Every service authenticates every caller, with mTLS or tokens, and every request is authorized. Being "inside the VPC" grants nothing. This is what limits the blast radius after the inevitable first compromise, because lateral movement, hopping from box to box, is how one compromised machine becomes a total breach.

For admin access, open **no SSH ports to the internet**. Use AWS Systems Manager Session Manager, or a bastion host with MFA, and log every session.

DDoS, Distributed Denial of Service, is handled in layers. A CDN at the edge, such as CloudFront or Cloudflare, absorbs volume. AWS Shield handles network-level floods, and a web application firewall handles application-level, or layer 7, patterns. Your own rate limiting sits behind that. The rough split: you handle layer 7 abuse, and the platform handles the sheer volume.

A **web application firewall**, or WAF, with managed rulesets for SQL injection and XSS patterns is a cheap outer filter. It's a supplement to correct code, never a substitute.

### Container and Kubernetes security

**Image hygiene** comes first. Start from a minimal base image, slim or distroless. Use multi-stage builds so build tools don't ship. Pin critical images by digest, which is the exact content hash, not a tag that can move. Scan images in CI with Trivy or Grype. And rebuild regularly, because patches only apply to rebuilt images.

**Run as non-root.** Set `USER app` in the Dockerfile, mount the root filesystem read-only, and drop Linux capabilities. Here's the Kubernetes security context that does that.

```yaml
securityContext:
  runAsNonRoot: true
  allowPrivilegeEscalation: false
  capabilities: { drop: ["ALL"] }
```

`runAsNonRoot` makes Kubernetes refuse to start the container as root. `allowPrivilegeEscalation: false` stops a process from gaining more privileges than its parent, for example through a setuid binary. Dropping `ALL` capabilities removes the fine-grained root powers, like changing network settings or loading kernel modules. Add `readOnlyRootFilesystem: true` alongside these, as mentioned above.

**No secrets in images or build arguments.** They persist in image layers, and anyone who can pull the image can dig them out. Inject secrets only at runtime.

Kubernetes specifics: give service accounts least-privilege RBAC, and set `automountServiceAccountToken: false` unless the pod genuinely talks to the Kubernetes API. Use NetworkPolicies with default-deny between namespaces and explicit allows. Apply the Pod Security Standards restricted profile. And set resource limits, so a compromised pod can't starve the whole node.

**Registry trust:** pull from your own registry, and sign images with cosign if supply-chain attacks matter to you.

### Cloud account security, IAM

Identity and Access Management, or IAM, is where cloud accounts are won or lost.

**Least privilege as a practice:** start from zero and add permissions as errors demand them, not from `AdministratorAccess` minus vibes. Scope permissions to specific resources and ARNs, Amazon Resource Names, not `Resource: "*"`.

**Roles over users.** Humans assume roles through single sign-on with MFA. Workloads get roles through workload identity. Long-lived access keys are the thing that leaks.

The **root account** gets MFA, has its credentials locked away, is never used for daily work, and raises an alert on any use.

**Audit everything.** Turn CloudTrail on and ship its logs to a separate, locked-down account, because attackers delete logs first. Alert on IAM changes, newly created access keys, and anyone disabling logging.

**The metadata service** at `169.254.169.254` is why Server-Side Request Forgery, or SSRF, is a cloud-account-takeover tool: any process that can make your server fetch a URL can ask it for the instance's credentials. Enforce IMDSv2, version two of the Instance Metadata Service, which requires a session token obtained by a separate request first, on all EC2 instances and EKS nodes. That's the fix for the second scenario at the top of this doc.

A **multi-account strategy** puts production, staging and development in separate cloud accounts. That's the blast-radius boundary that actually holds.

### Data protection and compliance basics

**Encryption at rest:** turn it on everywhere it's a checkbox, such as RDS, S3 and EBS, backed by KMS. Be clear about what it protects against: stolen disks and snapshots. It does not protect against a compromised app that holds valid database credentials, because the database decrypts happily for that app. For the crown jewels, such as government IDs and tokens, add application-layer, field-level encryption.

**Data classification:** know which tables and fields hold personal, financial or regulated data. You can't protect what you haven't inventoried.

**Minimization and retention:** don't collect what you don't need, delete on a schedule, and support erasure requests under laws like the EU's GDPR and India's **Digital Personal Data Protection Act, the DPDP Act**. "Keep everything forever" is a liability, not an asset.

**Backups are data too.** Encrypt them, control access to them, and include them in your erasure planning.

### Detection and response, assume breach

**You can't detect what you don't log.** Log authentication events, authorization failures, admin actions and IAM changes, and keep those logs retained, tamper-resistant and time-synchronized.

**Alert on behaviour, not just errors.** Examples: a login from a new country, a spike in 403 responses, which often means someone is probing for BOLA, admin activity at odd hours, and unusual volumes of outbound traffic.

**Write the incident response plan before the incident.** Decide who's on point, how to rotate every credential fast (you scripted that, right?), how to preserve evidence, and who communicates what. The middle of a breach is the worst time to design the process.

**Practise.** Run tabletop exercises, and try leaking a canary token, a fake credential that alerts you when used, to see whether anything notices.

*Pause here: an attacker gets a shell in one pod. List three things from this doc that limit how far they get.*

A few good answers: the container runs as non-root with dropped capabilities and a read-only filesystem, so it's hard to escalate; NetworkPolicies and zero-trust authentication stop it calling other services freely; egress control stops it sending data out; IMDSv2 stops it lifting node credentials; and least-privilege workload identity means its cloud role can only touch what that one service needs.

## Opinions worth having

Never implement crypto primitives; your job is to choose, and the choices are few. Manual certificate renewal is an outage waiting for a calendar. If rotating a secret is scary, that's the finding. Workload identity beats any static key, because there's nothing to leak. Egress control is the most underrated network control. A WAF supplements correct code and never substitutes for it. Separate cloud accounts are the blast-radius boundary that actually holds. And "keep everything forever" is a liability, not an asset.

## Checklist

- [ ] AEAD ciphers only (AES-GCM/ChaCha20-Poly1305); `secrets` module for randomness; no hand-rolled crypto
- [ ] TLS 1.2+ everywhere, certs auto-renewed, HSTS; no `verify=False` anywhere in the codebase
- [ ] Secrets: gitleaks in pre-commit/CI, secrets manager (not raw env) for prod, rotation is a non-event, workload identity over static keys
- [ ] Network: private subnets for app+data, security groups reference groups not CIDRs, egress restricted, no public SSH
- [ ] Containers: non-root, read-only fs, dropped caps, scanned images, no secrets in layers
- [ ] K8s: RBAC least-privilege, NetworkPolicies default-deny, restricted PSS
- [ ] Cloud: MFA + SSO for humans, no long-lived keys, IMDSv2 enforced, CloudTrail to a separate account
- [ ] Data: encryption at rest on, PII inventoried, retention + DPDP/GDPR erasure supported
- [ ] Detection: auth/authz/admin events logged and alerted; IR plan written and rehearsed

## Related

- [Authentication and authorization](authn_authz.md) covers passwords, sessions, JWTs, OAuth and the object-level authorization rule.
- [Web and API attacks and defenses](web_api_attacks.md) covers SSRF, injection and supply-chain attacks from the application side.
