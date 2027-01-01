# Identity Foundations: the one model every cloud shares

*Every cloud answers the same question on every single request: who is asking, what do they want to do, to which thing, and is that allowed right now.*

## In plain words

Every time anything touches a cloud, whether that is you clicking a button in a web console, your laptop running a command, or a pod in Kubernetes reading a file from storage, the cloud stops and asks two questions. First, who are you, really? Second, are you allowed to do this particular thing?

That is all cloud identity is. The rest is detail about how each cloud asks those two questions, where it writes down the answers, and how it avoids handing out keys that never expire.

The three big clouds, Amazon Web Services, Microsoft Azure and Google Cloud, use different words for the same ideas. Amazon has IAM roles and policies. Microsoft has Entra ID and role assignments. Google has service accounts and allow policies. Once you hold the shared model in your head, the different words stop being scary. You just ask, "Okay, which piece of the model is this?"

This doc builds that shared model. The deep dives on each cloud come after it: [AWS IAM](aws_iam.md), [Microsoft Entra ID and Azure RBAC](entra_id_and_azure_rbac.md), [Google Cloud IAM](gcp_iam.md), and [workload identity federation](workload_identity_federation.md) for how code gets credentials without secrets.

## The problem it solves

Picture this. You have built a FastAPI service with a LangGraph agent inside it. The agent needs to read documents from object storage, write conversation state to PostgreSQL, cache things in Redis, and call a hosted model API. Your team has ten engineers. Two of them are on-call and need to restart things in production at three in the morning. One is an intern who should only ever see the staging environment. There is a GitHub Actions pipeline that deploys the service. And there is a data scientist in another team who wants read-only access to one bucket of evaluation results.

The lazy way to do this is to create one powerful set of credentials, an access key and a secret, put it in an environment variable, share it on Slack, and let everyone and everything use it. It works on day one. Here is how it goes wrong.

Somebody commits the `.env` file to a public repository. Within minutes, automated scanners that crawl GitHub for cloud keys find it. By the morning, someone is running cryptocurrency miners on a few hundred of the biggest GPU machines your account can launch, and the bill is in the tens of thousands of dollars. You want to know who leaked it, but every action in the audit log just says "the shared key did it". You want to rotate the key, but that breaks the pipeline, the service, and all ten laptops at once. And the intern, it turns out, had been able to delete the production database the whole time.

Every piece of cloud identity exists to prevent one part of that story.

- Separate identities for each person and each workload, so the audit log says who did what.
- Permissions scoped to exactly what each identity needs, so the intern cannot touch production and the agent cannot launch GPU machines.
- Short-lived credentials instead of permanent keys, so a leak is worth very little after an hour.
- One central place where people log in, so when someone leaves the company, you disable them once and they lose everything.

Where does this show up in real work? Constantly. Every "AccessDenied" error you debug. Every time a pod cannot read a secret. Every time someone asks you in an interview, "How would your service on Kubernetes authenticate to the cloud without storing keys?" Every time a security review asks why a CI pipeline has administrator rights. Identity is the part of the cloud you touch the most and think about the least, until it breaks.

## How it works

Let us walk through what actually happens when your agent asks the cloud to read a file from a storage bucket. The details differ between clouds, but the shape is always the same.

**Step one: the caller proves who it is.** This is authentication, sometimes shortened to "authN". The caller presents a credential. For a human, it might be a password plus a code from an authenticator app, checked by an identity provider. For your pod, it is usually a short-lived token that the platform handed it. For an old-fashioned script, it might be a long-lived access key. The cloud checks the credential and turns it into a principal, which is just the cloud's word for "an identity that can be given permissions". Now the cloud knows: this request comes from the role called agent-service, or from the user called akhil at your company.

**Step two: the cloud builds a picture of the request.** It collects everything relevant. Who is the principal? What action is being attempted, for example "read object"? Which resource, for example the file `eval-results/run-42.json` in a particular bucket? And what is the context: the time, the source network address, whether multi-factor authentication was used, what tags are on the principal and on the resource?

**Step three: the cloud finds every policy that applies.** A policy is a written rule that says some principal may, or may not, do some actions on some resources. Policies can be attached in several places: to the principal, to the resource, to a folder or account that contains the resource, or to the whole organization. The cloud gathers all the ones relevant to this request.

**Step four: the cloud evaluates them and decides.** This is authorization, sometimes shortened to "authZ". The rules are remarkably similar across clouds. By default, everything is denied. Something has to explicitly allow the action. And if anything explicitly denies it, that deny wins over every allow. Some clouds add guardrails on top, such as "nobody in this organization may ever do this, no matter what their own policy says".

**Step five: the cloud logs it.** Whether the answer was yes or no, the request is written to an audit log. Amazon calls this AWS CloudTrail, Azure calls it the Activity Log and the Entra sign-in and audit logs, Google calls it Cloud Audit Logs. This is how you later answer "who deleted that?" and how you debug "why was this denied?"

Notice what is separate here. Authentication happens once, at the start, and produces a token or a session. Authorization happens on every single request, using that identity plus the policies. The existing repo doc on [authentication and authorization](../../system-design/security/authn_authz.md) covers the application-level version of this split with JSON Web Tokens and OAuth. The cloud version is the same idea, run at enormous scale.

## The mental model

Think of a large corporate office building with a security desk, key cards and many floors.

**The front desk is the identity provider.** When you arrive, a guard checks your face against your employee badge and maybe asks for a code. That is authentication. In the cloud, this is Microsoft Entra ID, AWS IAM Identity Center, Google's Cloud Identity, or your company's Okta.

**The key card is the token.** Once the front desk trusts you, it gives you a key card. The card does not contain your password. It just says "this is Akhil, valid until six in the evening". If you lose it at lunch, it only works for a few more hours. That is a short-lived token. A long-lived access key is like a metal key to the building that never expires and works for anyone who picks it up.

**The access list on each door is the policy.** Each door has a reader that checks your card against a list. Some lists are attached to the person: "Akhil may enter all labs on floor three". Some lists are attached to the door itself: "The server room door admits the on-call team and the facilities contractor". The building checks both.

**The floors and wings are the scope.** Access granted to "all of floor three" automatically covers every room on floor three. That is inheritance. Grant at a high level and it flows down.

**The fire marshal's rules are the organization guardrails.** Even if your card says you can go anywhere, the fire marshal can declare "nobody enters the basement during an inspection". That rule beats every card. That is an explicit deny, or an organization-wide policy like an AWS Service Control Policy.

**Job titles are roles.** Instead of writing "Akhil, Priya and Sam may enter the lab" on every door, you write "Lab Engineers may enter the lab" and then hand out the Lab Engineer badge. A role is a named bundle of permissions you can hand to people or machines.

**The delivery robot is a workload identity.** The building also has robots that carry packages between floors. They do not have faces or passwords. They are issued their own cards, tied to the robot, that the building can verify. That is your pod or your Lambda function getting a workload identity.

**The visitor badge from a partner company is federation.** A consultant from another firm arrives with their own company's badge. Your front desk trusts that firm's badge office, so it accepts their word about who the consultant is, and issues a local visitor card with limited rights. That is federation and single sign-on.

Where does the analogy break? A real building checks your card once per door. The cloud checks on every single request, thousands of times a second, and it evaluates far more conditions than a door reader ever could: time of day, network, device health, tags. Also, in a building, a person is usually a person. In the cloud, most identities are not humans at all. They are services, pipelines and agents, and in a healthy setup, machine identities outnumber humans by a wide margin.

## The pieces, in detail

We will start with the simplest ideas and work up to the subtle ones.

### Authentication versus authorization

Authentication answers "who are you?" Authorization answers "what may you do?" They fail in different ways, so it pays to name them separately when you debug.

If you get an error saying your token is expired, your signature does not match, or the credentials could not be found, that is an authentication failure. The cloud does not even know who you are yet. If you get an error saying access is denied, not authorized, or permission is missing, that is an authorization failure. The cloud knows exactly who you are and has decided no.

That distinction alone halves debugging time. When a pod gets an error, ask first: is the cloud seeing the identity I expect at all? Only then ask: does that identity have the right permission?

Every cloud has a "who am I" command for exactly this. On AWS it is `aws sts get-caller-identity`. On Azure it is `az account show`, together with looking at the signed-in principal. On Google Cloud it is `gcloud auth list` and `gcloud config list`. Run it first, always.

### Principals: who can be given permissions

A principal is anything the cloud can authenticate and give permissions to. They come in a few flavours.

**Human users.** A person with a login. On AWS, humans ideally sign in through AWS IAM Identity Center and receive temporary roles. AWS still has a thing called an IAM user, which is a long-lived identity living inside one account, but modern guidance is to avoid IAM users for humans. On Azure, humans are users in Microsoft Entra ID, the directory formerly called Azure Active Directory. On Google Cloud, humans are Google accounts, usually managed through Cloud Identity or Google Workspace, or federated from another provider through Workforce Identity Federation.

**Groups.** A collection of users, so you grant permissions once to the group rather than to each person. All three clouds support this. On Azure and Google Cloud, groups are first-class principals in authorization policies. On AWS, IAM groups exist inside a single account and can hold IAM users only. In practice, AWS teams manage groups in IAM Identity Center or in their external identity provider instead.

**Workload identities.** An identity for code, not a person. This is the one that matters most to you as a backend engineer. On AWS, workloads use IAM roles: an EC2 machine, a Lambda function, or an EKS pod assumes a role and gets temporary credentials. On Azure, workloads use managed identities, which are a special kind of service principal in Entra ID that Azure creates and rotates for you, or service principals tied to app registrations. On Google Cloud, workloads use service accounts. A service account is unusual because it is both a principal, something that can act, and a resource, something other principals can be granted permission to act as.

**Service principals of the cloud itself.** Sometimes the cloud's own services need to act in your account. AWS represents these as service principals like `lambda.amazonaws.com` that can be trusted to assume roles. Google has Google-managed service agents. Azure has first-party enterprise applications and resource provider identities.

**AI agents, as a new category.** Agents are workloads, but they behave a little like humans: they act on someone's behalf and make choices. Microsoft has introduced Microsoft Entra Agent ID, which gives AI agents purpose-built identities with blueprints, governance and Conditional Access. The other clouds currently treat agents as ordinary workloads with roles or service accounts. For your LangGraph agents, the safe default on every cloud is: one workload identity per agent or per service, scoped as narrowly as you can.

### Credentials: what the caller presents

A credential is the proof a caller presents. The main kinds, from worst to best for most uses:

**Passwords.** Only for humans, and only together with multi-factor authentication. On their own, they are guessable and phishable.

**Long-lived access keys and secrets.** A pair of strings, like an AWS access key ID and secret access key, a Google service account JSON key file, or an Azure service principal client secret. They work forever until someone rotates them. They are the single biggest cause of cloud breaches, because they get committed to Git, baked into Docker images, pasted into notebooks and left on laptops. Google has gone as far as blocking service account key creation by default for organizations created on or after May 3, 2024, through an organization policy constraint.

**Certificates.** A private key plus a certificate signed by a trusted authority. Stronger than a shared secret because the private key never leaves the machine, but still long-lived and still painful to rotate. Azure service principals accept certificates. AWS IAM Roles Anywhere lets on-premises machines exchange a certificate for temporary AWS credentials.

**Short-lived tokens.** A token that the cloud or an identity provider mints for a specific identity, valid for minutes or hours. AWS Security Token Service issues temporary credentials that last from fifteen minutes up to twelve hours. Azure and Google issue OAuth 2.0 access tokens that usually last around an hour. If a short-lived token leaks, the damage window is small, and nobody has to rotate anything.

The direction of travel on all three clouds is identical: get rid of long-lived secrets and use short-lived tokens obtained by proving who you are some other way. That "other way" is usually a token from a trusted platform, like Kubernetes, GitHub Actions or the cloud's own metadata service. The [workload identity federation doc](workload_identity_federation.md) is all about this.

### Permissions, roles and policies

These three words get used loosely, and each cloud uses them slightly differently. Here is the clean version.

A **permission** is one specific action on one kind of thing. Reading an object in storage. Starting a virtual machine. Listing secrets. AWS writes them like `s3:GetObject`. Azure writes them like `Microsoft.Storage/storageAccounts/blobServices/containers/blobs/read`. Google writes them like `storage.objects.get`.

A **role** is a named bundle of permissions. Here is where the clouds differ, and you should hold this difference carefully.

On Azure and Google Cloud, a role is just a list of permissions with a name, like Storage Blob Data Reader or Storage Object Viewer. It does nothing until you assign it to a principal at a scope.

On AWS, a role is an identity. It is a principal that someone or something can temporarily become, by assuming it. It has a trust policy saying who may assume it, and permission policies saying what it can do once assumed. AWS's equivalent of an Azure or Google "role definition" is closer to a managed policy, which is a reusable document of permissions.

A **policy** is the written rule that ties it together. Again the clouds differ in shape. On AWS, a policy is a JSON document with statements that say "allow or deny these actions on these resources under these conditions". You attach it to a principal or to a resource. On Azure, the equivalent unit is a role assignment: this principal, this role definition, at this scope. On Google Cloud, the unit is an allow policy attached to a resource, containing bindings that say "this role is granted to these principals".

Keep a simple sentence in your head: **AWS writes rules about actions; Azure and Google hand out job titles at a place.** That is a simplification, but it is the right first instinct.

### Scope and inheritance

Scope is the "where" of a permission. Every cloud organizes resources in a tree, and permissions granted high up the tree flow down to everything beneath them. The full tree is covered in [resource hierarchy and governance](../foundations/resource_hierarchy_and_governance.md). Here is the identity view.

On Azure, the tree goes management groups, then subscriptions, then resource groups, then individual resources. Assign Contributor at a subscription and the person can manage every resource group in it. Assign Reader at one resource group and they can only see that group. Azure permissions are additive, so the effective permissions are the sum of all role assignments that apply.

On Google Cloud, the tree goes organization, then folders, then projects, then resources. An allow policy on a folder applies to every project inside it. Grant someone Viewer on the organization and they can view everything.

On AWS, the tree is AWS Organizations, then organizational units, then accounts. But here is the big difference: IAM permissions inside an account do not inherit down the organization tree. The tree carries guardrails, Service Control Policies and Resource Control Policies, which limit the maximum permissions. Actual grants live inside each account, on roles and on resources. The account itself is the hard boundary. By default, nothing in account A can touch anything in account B unless both sides agree.

That makes inheritance a double-edged sword. It is convenient: one grant at the top covers a hundred projects. It is also dangerous: one careless grant at the top leaks into a hundred projects. When you review access on Azure or Google Cloud, always ask "what is granted above this, that I cannot see from here?"

### Allow, deny, and the default

Every cloud starts from the same place: if nothing allows a request, it is denied. This is called implicit deny, or default deny. Then allows are added. Then, in some cases, explicit denies are layered on top.

How the clouds handle explicit deny is worth knowing precisely.

On AWS, explicit deny is everywhere. Any policy, an identity policy, a resource policy, a Service Control Policy, a Resource Control Policy, a permissions boundary, can contain a Deny statement. An explicit deny anywhere beats every allow everywhere.

On Azure, role definitions only grant. They have a `NotActions` field, but that only subtracts from what the role itself grants, it does not deny anything granted by another role. Real blocking comes from deny assignments, which you mostly cannot create directly. They are created by Azure features such as deployment stacks and managed applications. Separately, Azure Policy can block the creation or configuration of resources, which is a different kind of control, about what resources may look like rather than who may act.

On Google Cloud, IAM deny policies exist and are attached to an organization, folder or project. They block specific permissions for specific principals, and they are checked before allow policies. Google also has Principal Access Boundary policies, which limit which resources a principal is even eligible to access, wherever it gets its grants from.

The universal lesson: allows are how you give access, and denies and guardrails are how a central security team guarantees that nothing below them can give away too much.

### Federation and single sign-on

Federation means one system trusts another system's statement about who someone is. Single sign-on, or SSO, is the user-facing result: you log in once, at your company's identity provider, and every application, including the cloud consoles, accepts that login.

Without federation, every cloud account has its own users and passwords. People leave the company and their cloud logins live on for months. With federation, there is one source of truth. Disable Akhil in the company directory, and his access to all three clouds disappears.

Two standards carry almost all of this.

**Security Assertion Markup Language 2.0, or SAML.** An older, XML-based standard, very common in enterprises. The identity provider signs an XML document, an assertion, that says "this is akhil at example dot com, member of the platform-engineers group". The browser carries it to the cloud, which verifies the signature and logs the user in. AWS can accept SAML directly into IAM, or through IAM Identity Center. Entra ID speaks SAML both as an identity provider and as a receiver. Google Cloud accepts SAML through Cloud Identity or Workforce Identity Federation.

**OpenID Connect, or OIDC.** A modern, JSON-based identity layer on top of OAuth 2.0. The identity provider issues an ID token, a signed JSON Web Token, that contains claims about the user or workload. OIDC is the backbone of workload federation. When GitHub Actions authenticates to AWS, it presents an OIDC token that says "I am a workflow in repository acme slash agent-service, running on the main branch". AWS is configured to trust GitHub's OIDC issuer, checks the signature and the claims, and hands back temporary credentials. Kubernetes service account tokens are also OIDC tokens, which is how pods federate into clouds.

The trust setup always has the same three parts. You register the external issuer, by its URL and signing keys. You map claims from its tokens, such as subject, audience, groups or repository, to something on the cloud side. And you write conditions so that only the exact tokens you expect are accepted. Forgetting the conditions is the classic federation mistake: trusting "any GitHub workflow" instead of "this repository on this branch".

### OAuth 2.0 tokens as the glue

OAuth 2.0 is a framework for getting access tokens. It is not, on its own, about identity, it is about delegated access. In the cloud, it is the glue between authentication and the actual APIs.

On Azure and Google Cloud, almost every API call carries an OAuth 2.0 bearer access token in the Authorization header. Your code, or the software development kit it uses, gets that token from Entra ID or Google's token endpoint, then attaches it to every request to Azure Resource Manager, Azure Storage, Google Cloud Storage and so on. The token has an audience, which says which API it is for, and an expiry.

AWS is the odd one out here. AWS APIs do not use bearer tokens. Instead, every request is signed with Signature Version 4, using the temporary access key and secret your session got from the Security Token Service. The signature proves you hold the secret without sending it. OAuth and OIDC still matter on AWS, but at the edge: they are how you get the temporary credentials in the first place, through calls like `AssumeRoleWithWebIdentity`.

There is one more pattern worth knowing: token exchange. You hold one token, from Kubernetes or GitHub, and you exchange it for another token, the cloud's own. Google calls this the Security Token Service as well, and it implements the OAuth 2.0 token exchange standard. Azure does this through federated identity credentials on an app registration or managed identity. AWS does it through `AssumeRoleWithWebIdentity`. Same idea, three names.

For the basics of JSON Web Tokens, refresh tokens, and why you validate audience and issuer, see [authentication and authorization](../../system-design/security/authn_authz.md).

### Least privilege and just-in-time access

Least privilege means each identity has exactly the permissions it needs and no more. Everyone agrees with it. Almost nobody achieves it on the first try, because figuring out the exact permissions is tedious and broad permissions make the errors go away.

A practical approach that works on every cloud:

Start with a reasonable, slightly broad role during development, in a sandbox account or project. Let the workload run through its real paths. Then use the cloud's analysis tools to see what it actually used, and tighten. AWS IAM Access Analyzer can generate a policy from CloudTrail activity and report unused permissions. Google's IAM Recommender, part of Policy Intelligence, suggests removing unused roles. Azure has access reviews in Microsoft Entra ID Governance, and Microsoft Defender for Cloud includes cloud infrastructure entitlement management, which flags unused and excessive permissions. Microsoft Entra Permissions Management, the older standalone product for this, has been retired in favour of Defender for Cloud. Then lock the tightened version into infrastructure as code.

Just-in-time access is the human version. Instead of giving the on-call engineer permanent production admin, you give them the right to request it. When they need it, they activate it for a few hours, often with a justification and sometimes an approval. When the time runs out, the access disappears. Azure's built-in tool is Microsoft Entra Privileged Identity Management, or PIM. Google Cloud has Privileged Access Manager. On AWS, IAM Identity Center has no native approval flow for elevation, so teams use temporary elevated access tooling built on top of it, or third-party products.

The payoff is huge. Most of the time, nobody has standing admin rights, so a stolen laptop or a phished session gets very little.

### Break-glass accounts

What happens if your identity provider goes down, or someone misconfigures single sign-on and locks everyone out? You need an emergency way in. That is a break-glass account.

A break-glass account is a highly privileged identity that does not depend on the normal login path. It has a very strong credential, usually a hardware security key, stored physically and split between people. It is never used day to day. Any use of it triggers an alert. It is tested on a schedule so you know it still works.

On AWS, the account root user historically played this role in each account, and many organizations now remove root credentials from member accounts entirely, using centralized root access management, keeping only the management account's root locked away. On Azure, Microsoft recommends two cloud-only emergency access accounts in Entra ID, excluded from most Conditional Access policies but protected with phishing-resistant authentication. On Google Cloud, you keep a small number of super administrator accounts in Cloud Identity, protected with security keys and not used for daily work.

### How the three clouds compare, conceptually

This is the most important section of the doc. If you remember only one thing, remember this.

**AWS: policies attached to principals and to resources, inside accounts.** On AWS, IAM is the identity system and the authorization system in one, and it lives inside each account. You create roles. You attach JSON permission policies to them, which say what actions they can do on which resource names. Many resources, such as S3 buckets, KMS keys and SQS queues, can also have their own resource-based policies that say who may touch them. Every request is evaluated against all of these together, plus organization guardrails. Human sign-in is usually handled by a separate layer, IAM Identity Center, which creates roles in each account for you. Mental picture: rules written in JSON, pinned both to people and to things.

**Azure: the directory is separate from resource authorization.** Azure splits identity into two systems. Microsoft Entra ID is the directory. It holds users, groups, app registrations, service principals and managed identities, and it handles authentication, single sign-on and Conditional Access for Azure, Microsoft 365 and thousands of other apps. It has its own roles, such as Global Administrator and User Administrator, which govern the directory itself. Azure role-based access control, or Azure RBAC, is the authorization system for Azure resources, enforced by Azure Resource Manager. You create role assignments that link a principal from Entra ID to a role definition at a scope. Crucially, a Global Administrator in Entra ID has no access to Azure resources by default. Mental picture: one office issues the badges, a different office decides which rooms you can enter.

**Google Cloud: allow policies attached to resources in a hierarchy.** On Google Cloud, every resource, from the organization down to an individual bucket, can carry one allow policy. That policy is a list of bindings: this role, granted to these principals, optionally with a condition. Permissions inherit down the hierarchy, so a binding on a folder applies to all its projects. Identity for humans comes from Cloud Identity, Google Workspace or Workforce Identity Federation. Identity for workloads is service accounts. Deny policies and Principal Access Boundary policies sit on top as guardrails. Mental picture: every door, every floor, every building has a guest list, and guest lists inherit downward.

A few practical consequences flow from these designs.

On AWS, the question "what can this role do?" is easy to answer, you read its policies. The question "who can access this bucket?" is harder, because you have to look at every role in every account plus the bucket policy. IAM Access Analyzer exists largely to answer that second question.

On Google Cloud, the question "who can access this bucket?" is easier, you read the policy on the bucket and on its ancestors. The question "what can this service account do across the whole organization?" is harder. Policy Analyzer exists to answer that.

On Azure, both questions go through role assignments, which you can list by principal or by scope. The extra wrinkle is that you must also understand the Entra ID side: who can create app registrations, add credentials to service principals or change group memberships, because those people can indirectly give themselves Azure access.

## Scenarios to think through

### Your FastAPI pod gets "access denied" reading from storage. Where do you start?

First, split authentication from authorization. Find out which identity the cloud actually sees. Run the cloud's "who am I" command from inside the pod, or check the audit log entry for the denied call, which records the principal. Very often the surprise is right there: the pod is not using its workload identity at all, it has fallen back to the node's identity, or to no identity, because the service account annotation is wrong or the pod was not restarted after the change.

If the identity is correct, move to authorization. Check the permission the call needs against what the identity has, at the right scope. Then check for anything that denies: on AWS, a Service Control Policy, a bucket policy with a deny, or a KMS key policy that does not allow the role; on Google Cloud, a deny policy or a Principal Access Boundary; on Azure, the classic mistake of granting a control-plane role like Contributor when the call needs a data-plane role like Storage Blob Data Reader.

### An interviewer asks: "How does your service authenticate to the cloud without secrets?"

A good answer describes the chain. The platform the code runs on already has a trusted identity for it: Kubernetes issues a signed service account token to the pod, GitHub Actions issues an OIDC token to the workflow, and the cloud's own compute services expose credentials through a metadata endpoint. The cloud is configured to trust that issuer and to map a specific subject, such as one Kubernetes service account in one namespace, to one cloud identity. The software development kit exchanges the platform token for a short-lived cloud credential automatically, and refreshes it before expiry. Nothing long-lived is stored. Name the products: EKS Pod Identity or IAM Roles for Service Accounts on AWS, Microsoft Entra Workload ID on AKS, Workload Identity Federation for GKE on Google Cloud. Then mention the conditions that prevent other workloads from impersonating yours.

### A developer's personal access key was pushed to a public GitHub repository. What do you do?

Treat it as compromised within minutes, because scanners find these almost instantly. Disable or delete the key immediately. Do not just rotate it and wait. Then look at the audit log for everything that key did since it was created, especially new identities, new keys, new compute, and changes to logging. Attackers often create their own backdoor credentials, so a single key leak can become a persistent foothold. Check billing for unusual spend. Afterwards, fix the cause: move that developer to single sign-on with short-lived credentials, so there is no long-lived key to leak next time, and add secret scanning to the repository.

### Your team of ten needs access to dev, staging and production across five accounts or subscriptions. How do you set it up?

Do not create users in each account. Connect your company identity provider once. Create groups that reflect job functions: developers, on-call, read-only auditors. Map each group to a role at each environment's scope: developers get broad rights in dev, narrower in staging and read-only in production; on-call gets production write access only through just-in-time activation. On AWS, that is IAM Identity Center with permission sets assigned to groups per account. On Azure, that is Entra ID groups with Azure RBAC role assignments at subscription or resource group scope, plus Privileged Identity Management for the on-call elevation. On Google Cloud, that is groups in Cloud Identity with allow policy bindings on folders per environment, plus Privileged Access Manager for elevation. Joiners, movers and leavers are then handled entirely by group membership.

### Someone is a Global Administrator in Entra ID but cannot see any virtual machines. Is that a bug?

No. That is the directory versus resources split. Entra ID roles govern the directory, and Azure RBAC governs Azure resources. They do not overlap by default. A Global Administrator can, however, elevate their own access with a switch that grants them User Access Administrator on all subscriptions in the tenant, which lets them grant themselves or others access. This is a powerful escape hatch, intended for recovery, and should be audited whenever it is used.

### Your LangGraph agent uses tools that act on cloud resources. How do you keep it from doing too much?

Give the agent its own workload identity, separate from the API service that hosts it if you can, and scope it to exactly the tools it has: read these buckets, write this one table, call this one model endpoint. Put guardrails above it that block destructive actions such as deleting databases or changing identity settings, so that even a prompt injection that convinces the agent to try cannot succeed. Where an agent acts on behalf of a specific user, consider passing the user's identity through, so the cloud can authorize the action as that user rather than as an all-powerful agent. Log everything the agent's identity does, and alert on actions it has never done before.

## Quick reference

This is a lookup table to skim when you need a name, not something to listen to.

| Concept | AWS | Azure | Google Cloud |
|---|---|---|---|
| Directory and human sign-in | AWS IAM Identity Center, or external provider via SAML | Microsoft Entra ID | Cloud Identity or Google Workspace, Workforce Identity Federation |
| Authorization system for resources | AWS IAM policies | Azure RBAC, enforced by Azure Resource Manager | Google Cloud IAM allow policies |
| Human principal | Identity Center user, federated session, or IAM user | Entra ID user | Google account or federated workforce identity |
| Group | Identity Center group, IAM group within one account | Entra ID group | Google group |
| Workload identity | IAM role | Managed identity or service principal | Service account |
| Bundle of permissions | Managed policy, permission set | Role definition | Role, predefined or custom |
| The grant itself | Policy attached to role or resource | Role assignment at a scope | Binding in an allow policy on a resource |
| Resource-attached rule | Resource-based policy, such as an S3 bucket policy | Not used for most resources; access goes through role assignments | Allow policy on the resource |
| Explicit deny | Deny statement in any policy | Deny assignment, mostly created by Azure features | IAM deny policy |
| Organization guardrails | Service Control Policies, Resource Control Policies | Azure Policy, deny assignments | Organization Policy, deny policies, Principal Access Boundary |
| Temporary credentials | AWS Security Token Service | Entra ID OAuth 2.0 tokens | Google OAuth 2.0 tokens, Security Token Service |
| Just-in-time elevation | Temporary elevated access tooling on Identity Center, or third-party | Entra Privileged Identity Management | Privileged Access Manager |
| Unused permission analysis | IAM Access Analyzer | Entra access reviews, Defender for Cloud entitlement management | IAM Recommender, Policy Intelligence |
| Audit log | AWS CloudTrail | Activity Log, Entra sign-in and audit logs | Cloud Audit Logs |
| Who am I | `aws sts get-caller-identity` | `az account show` | `gcloud auth list` |

## Sources

- Policy evaluation logic, AWS IAM User Guide: https://docs.aws.amazon.com/IAM/latest/UserGuide/AccessPolicyLanguage_EvaluationLogic.html
- How AWS enforcement code logic evaluates requests: https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_policies_evaluation-logic_policy-eval-denyallow.html
- Compare AWS STS credentials: https://docs.aws.amazon.com/IAM/latest/UserGuide/id_credentials_sts-comparison.html
- Centrally manage root access in AWS IAM: https://aws.amazon.com/about-aws/whats-new/2024/11/manage-root-access-aws-identity-access-management
- IAM Access Analyzer findings: https://docs.aws.amazon.com/IAM/latest/UserGuide/access-analyzer-findings.html
- What is Azure role-based access control: https://learn.microsoft.com/azure/role-based-access-control/overview
- Azure roles, Microsoft Entra roles, and classic subscription administrator roles: https://learn.microsoft.com/azure/role-based-access-control/rbac-and-directory-admin-roles
- What is Microsoft Entra Agent ID: https://learn.microsoft.com/en-us/entra/agent-id/what-is-microsoft-entra-agent-id
- Google Cloud IAM policy types: https://docs.cloud.google.com/iam/docs/policy-types
- Google Cloud security baseline constraints for new organizations: https://docs.cloud.google.com/organization-policy/manage-baseline-constraints
- Google Cloud Privileged Access Manager overview: https://docs.cloud.google.com/iam/docs/pam-overview
- Permissions management in Microsoft Defender for Cloud: https://learn.microsoft.com/en-us/azure/defender-for-cloud/permissions-management
