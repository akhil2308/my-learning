# Infrastructure Security, Cryptography and Secrets

## In one breath

Below your application sit networks, containers, cloud accounts and keys. You do not need to invent cryptography, and you never should. You need to choose the standard tool, keep secrets short lived and limit what any one broken piece can reach.

## The problem it solves

Your code can be perfect and you can still lose everything. A password committed to a repository. A database open to the internet. A container running with full rights. A cloud key that never expires, copied from a laptop.

The aim is not to be unbreakable. It is to make breaking in hard, limit the damage when it happens and notice quickly.

## Building the picture

Start with data in transit. Anyone on the path could read or change it. So encrypt the connection and check that the server really is who it says, using a certificate.

Data at rest comes next. A stolen disk or backup should be useless. Encrypt it, and keep the key somewhere else.

Now the keys and passwords your service needs. Putting them in code spreads them everywhere the code goes. So keep them in a secrets store, hand them over at run time and replace them regularly. Better still, give the running service an identity that the cloud recognises, so there is no stored password at all.

Then the network. Only the front door should face the internet. The database should accept connections only from the application. Services should also be limited in where they can call out.

Then assume one piece is taken over anyway. What can it reach? Give every service, person and container only the rights it needs.

Finally, if you do not record what happens, you will not know it happened.

Follow one secret through its life. The application needs a database password. It is created by the secrets manager, never typed by a person. When the pod starts, its workload identity proves who it is, and it receives the password at run time. The value is not in the image or the repository. A month later a new password is created, both work for a short overlap, the application picks up the new one and the old is removed. Every read was recorded, so you know exactly which services used it.

Compare a password written in a file and copied between laptops. Nobody knows who has it, so nobody dares change it.

## The mental model

Think of a building.

The outer door is the load balancer. Inside, rooms have their own locks. Staff keys open only what their job needs and are returned when they leave. Valuables are in a safe whose key is not taped to it. Cameras record, and someone actually looks.

A castle with one strong wall and nothing inside is the opposite. Once over the wall, the intruder has everything.

The picture breaks in that software keys can be copied without anyone noticing anything missing.

The takeaway line is this. Assume something will be broken into, and make sure it opens as little as possible.

## The types, going deeper

### Choosing cryptography

There are four jobs. To encrypt with one shared key, use AES with a 256 bit key in GCM mode, or ChaCha20 Poly1305. Both also detect tampering, which is called authenticated encryption. For public and private key pairs, use RSA of at least 2048 bits with modern padding, or the curve methods Ed25519 for signatures and X25519 for agreeing keys. For fingerprints of data, use SHA 256 or newer. For passwords, use a slow function such as Argon2id.

A keyed fingerprint, called HMAC, proves a message came from someone holding the key, and is what signs webhooks.

Avoid the old choices: DES, RC4, MD5, SHA 1 and the electronic codebook mode, which leaves patterns visible.

Never reuse a random starting value, called a nonce, with the same key in GCM. It breaks the protection badly. Use a secure random source such as Python's secrets module, never the ordinary random module. Use a maintained library's high level functions.

**How it fails.** Correct algorithm, key stored beside the data.

### Envelope encryption

Each item is encrypted with its own data key. That key is encrypted by a master key held in a key management service that never releases it. The encrypted data key is stored with the item.

**When to pick it.** Encrypting large amounts of data in the cloud.

**What it costs.** Calls to the key service, and their limits.

**How it fails.** The master key is deleted, and the data is gone for good.

### Secure connections

TLS gives secrecy, tamper detection and proof of the server's identity. In version 1.3 both sides agree a fresh shared key, the server proves itself with a certificate signed by a trusted authority, and the rest uses fast shared key encryption.

Because the keys are fresh each time, stealing the server's private key later does not decrypt recorded traffic. This is forward secrecy.

Use version 1.2 at least, automate certificate renewal and redirect plain traffic. Requiring certificates on both sides, called mutual TLS, identifies services to each other, and a service mesh can automate it.

**How it fails.** A certificate expires on a weekend. Or someone sets verify to false to get past an error, and that stays forever. Fix the trust configuration instead.

### Secrets

A secret has a life: created, stored, handed out, used, replaced and cancelled.

Never put one in version control. If one lands there, treat it as stolen and replace it; rewriting history is not enough. Scan commits with a tool such as gitleaks.

A local environment file, ignored by git, is fine for development. Platform variables are the next step. Note that Kubernetes secrets are only encoded by default, so restrict access and enable encryption at rest. A secrets manager adds access control, audit and rotation. Some can create short lived database passwords on demand.

Make replacing a secret routine by accepting the old and new for a while. Keep secrets out of logs, error reports and traces.

**When to pick workload identity.** Whenever the cloud offers it. The running service receives temporary credentials tied to its role.

**How it fails.** Nobody dares to rotate a key because they do not know who uses it.

### Network design

Only the load balancer sits in a public subnet. Application and data sit in private ones. Let the database admit only the application's security group, not the whole network.

Limit outbound traffic too. It is the difference between an attacker running code and an attacker sending your database away.

Do not open remote login ports to the internet. Use a session service or a guarded jump host, with logging.

Floods are absorbed at the network edge. A web application firewall catches some common patterns, and is an extra layer, not a replacement for correct code.

Zero trust means every call is authenticated and authorised, wherever it comes from. Otherwise one taken over machine can move through the rest, called lateral movement.

### Containers and Kubernetes

Use small base images and build in stages so tools do not ship. Scan and rebuild regularly. Never place secrets in images or build arguments, since they remain in layers.

```yaml
securityContext:
  runAsNonRoot: true
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities: { drop: ["ALL"] }
```

This stops the container running as root, gaining rights, writing to its own files or using special kernel powers.

Give service accounts minimal permissions, and do not mount their tokens unless needed. Network policies should deny by default and allow specific paths, and note that they work only if your network plugin enforces them. Set resource limits.

**How it fails.** A pod with a broad service account token is compromised and can read every secret in the cluster.

### Cloud accounts

Start from no permissions and add what is needed, naming specific resources. People sign in through single sign on with a second factor and take temporary roles. Avoid long lived access keys.

Protect the root account with a second factor and do not use it daily. Record all account activity and send the records to a separate, locked account, because attackers delete logs. Keep production in a separate account from testing. That boundary limits damage better than any rule inside one account.

Require the token based version of the instance metadata service, so that a forged server request cannot easily steal credentials.

### Data protection

Turn on encryption at rest. It protects stolen disks and snapshots, not a compromised application that holds database credentials. For the most sensitive fields, encrypt in the application as well.

Know where personal data lives. Collect less, delete on schedule and be able to erase on request, as laws such as Europe's GDPR and India's data protection act require in various cases. Check details with someone qualified. Backups are data too, and need the same care. Test restoring them.

### Detection and response

Log sign ins, refusals, administrator actions and permission changes, in a place that is hard to alter. Alert on unusual behaviour: a burst of refusals, activity at odd hours or a sudden rise in outbound data.

Before an incident, decide who leads, how to replace every credential quickly, how to preserve evidence and who tells whom. Rehearse it.

Pause here. A key leaked an hour ago. What is first? Disable it, then find what it did, then replace it everywhere and close the way it leaked.

### Where to start on a small system

A small team cannot do everything, so take the steps with the most effect first. Turn on a second factor for every human account. Remove secrets from repositories and rotate them. Make sure the database and storage are not public. Keep images and dependencies updated. Turn on audit logging. Check that backups can be restored. Network policies, dynamic credentials and image signing can come later.

### Supply chain

What you run includes base images, libraries and build actions written by others. Pin them to exact versions or digests, limit what the build system can access and protect it like production, since it can publish anything. A signature on your images lets the cluster refuse ones your pipeline did not build.

### Reasoning about risk

For each component ask three questions. Who can reach it? What can it do if taken over? How would we know? This simple habit, sometimes done formally as threat modelling, finds more than a long checklist copied without thought. Write the answers down and revisit them when the design changes.

## In the real world

Follow one attack through the layers. A flaw in an image tool lets an attacker run code in one container. It is not running as root and cannot write to its files. The network policy stops it reaching other services. Outbound rules stop it calling home. Its cloud role can read one bucket only. An alert fires on the refused connections. The flaw was real, and the damage was small.

## Questions to sit with

One. Is data safe because the database is encrypted at rest?

Answer: Only against stolen storage. A stolen password or a hole in the application still reads it.

Two. A password was committed and removed in the next commit.

Answer: It is still in history and may have been copied. Rotate it.

Three. Why limit outbound traffic?

Answer: It stops stolen data leaving and stops downloading further tools.

Four. Kubernetes secrets, are they encrypted?

Answer: Encoded by default. Encryption at rest and access rules must be set up.

Five. A developer disabled certificate checks for an internal call.

Answer: Anyone able to intercept can now pose as the server. Add the internal authority to the trust store.

Six. How do you rotate a signing key without logging everyone out?

Answer: Publish the new key, sign with it, accept both until old tokens expire, then remove the old.

Seven. An interviewer asks where you would start in a neglected account.

Answer: Second factors, removing long lived keys, closing public access, turning on audit logs and finding secrets in repositories.

## Practice

**Task one, thirty minutes.** Scan the history of a project you own with a secret scanner. **Pass:** each finding is rotated or explained. **Fail:** deleted only.

**Task two, thirty minutes.** Apply the security settings above to one local deployment. **Pass:** it runs, and you note what broke and why. **Fail:** you remove the settings to make it work.

**Task three, fifteen minutes.** Draw what an attacker in one of your containers could reach. **Pass:** network, cloud role and secrets, with one change for each. **Fail:** you assume they cannot get in.

## Related docs

- [Authentication and authorisation](authn_authz.md)
- [Web and API attacks](web_api_attacks.md)
- [Production readiness](../productionizing.md)
- [Content delivery and edge](../data/cdn_and_edge.md)

## Sources

- [Password storage cheat sheet, OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
