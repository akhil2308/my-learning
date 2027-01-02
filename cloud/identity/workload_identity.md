# Workload identity: how code proves who it is without secrets

## In one breath

Your code needs to call cloud services, and the old way was to hand it a password that never expires. The better way is to let the platform the code runs on vouch for it. The cloud checks that voucher and gives back a credential that dies within hours. There is then nothing long lived to steal or to rotate.

## The problem it solves

You deploy a FastAPI service to Kubernetes. It reads files from object storage. To make it work quickly, someone creates an access key, puts it in a Kubernetes secret and moves on.

A year later that key is still there. It is also in a developer's local environment file, in a pipeline variable and in an old container image. Nobody knows which copies exist. When a laptop is lost, you cannot rotate the key without finding every copy, so you hope.

The wrong fix is to move the key into a better secret store. That helps, but the key still works from anywhere in the world for whoever holds it, and the service now needs a credential to open the store. You have moved the problem one step.

The question underneath is this. What does the platform already know about this code that nobody can fake? Kubernetes knows which service account a pod runs under. A pipeline system knows which repository and branch a job came from. A cloud knows which virtual machine is asking. If the cloud will trust those statements, you need no stored secret at all.

You meet this in every pod that reads from storage, every deployment pipeline, every scheduled job and every agent that calls a tool. It is also a favourite interview question: how does your service authenticate without keys?

## Building the picture

Start with the crudest version. The code holds a key. It signs or sends requests with it. The weakness is that the key is the identity. Copy the key and you are the service.

Add the first idea: the machine has an identity. When you create a virtual machine, you attach a role to it. A small service that only that machine can reach, called the metadata endpoint, hands out temporary credentials for that role. Your software development kit looks there automatically. No key is written anywhere.

That breaks on Kubernetes. One machine runs many pods. If the machine holds the role, every pod on it can do everything any of them needs. Your harmless logging agent can now read customer files.

So add the second idea: identity per pod. Kubernetes already gives each pod a service account, and it can issue a signed token saying, this is service account orders reader, in namespace shop, and here is when this statement expires. The token is signed by the cluster, and anyone with the cluster's public keys can check the signature.

Now the third idea: exchange. You tell the cloud, in advance, I trust tokens from this cluster, and when the token says this exact service account, you may treat it as this cloud identity. At run time the code presents the Kubernetes token to the cloud's token service, which checks the signature, checks the conditions and returns a short lived cloud credential. This is called workload identity federation.

Notice the three parts of every such setup. Who issues the statement. Which statements are accepted. What the accepted caller may do. Most mistakes are in the middle one.

The same three parts serve a pipeline. GitHub issues a token for each job, carrying claims such as the repository and the environment. The cloud accepts it only if the claims match. The credential lasts for that job.

## The mental model

Think of a visitor arriving at a secure office.

The old way is a master key that anyone who finds it can use. The new way is that the visitor shows an identity card issued by their own employer. Reception has a list: we accept cards from this employer, for people with this job title. Reception checks the card is genuine, then prints a day pass that opens only certain doors.

The employer is the token issuer, your cluster or pipeline. The list at reception is the trust condition. The day pass is the short lived credential. The doors are the permissions.

The takeaway line is this. Trust the issuer, but only for the exact subject you expect.

## The types, going deeper

### Machine identity from the metadata endpoint

The cloud attaches an identity to a virtual machine or a serverless function. On Amazon it is an instance profile carrying a role, or a function's execution role. On Azure it is a managed identity. On Google Cloud it is a service account attached to the resource.

Pick it whenever one machine or function does one job. It costs nothing and needs almost no setup. It fails when several unrelated programs share the machine, and when an attacker can make your application fetch an address of their choosing, which can expose the metadata endpoint. Keep the hardened version of the endpoint switched on, and never let user input decide which address your server calls.

### Amazon: EKS Pod Identity and the older role for service accounts

Amazon's Elastic Kubernetes Service has two mechanisms.

The older one, called IAM roles for service accounts, registers each cluster as an identity provider, and each role's trust policy names that cluster's issuer.

The newer one, EKS Pod Identity, runs an agent on each node. You create an association between a role and a service account in a namespace. The role trusts one fixed Amazon service name, so the same role works across clusters without editing its trust policy.

Its limits are worth knowing. It needs the agent. Associations take a few seconds to take effect. At the time of checking it was not supported on the Fargate serverless option or on Windows nodes. A cluster allows up to five thousand associations.

Pick Pod Identity for ordinary Linux nodes on Amazon's managed Kubernetes. Use the older method where Pod Identity is not supported.

### Azure: workload identity on AKS

On Azure Kubernetes Service, the cluster is the token issuer. You create a managed identity, then add a federated identity credential to it naming the cluster's issuer, the service account and the namespace. The library reads the projected token from a file and exchanges it with Microsoft Entra ID.

Two practical points. The token file is refreshed in place, so read it again on each exchange and do not cache the contents. And one managed identity accepts at most twenty federated credentials, which matters when many clusters share an identity.

### Google Cloud: Workload Identity Federation for GKE

On Google Kubernetes Engine you enable the feature on the cluster. A metadata server on each node intercepts the usual metadata address, gets a Kubernetes token for the pod and exchanges it for a short lived Google token. You can grant permissions directly to the Kubernetes service account in an ordinary allow policy.

There is a trap here that is easy to miss. Identities are named by project, namespace and service account, not by cluster. Two clusters in one project with the same namespace and service account name are the same identity to Google Cloud. A test cluster can then hold production access. Use separate projects or distinct names.

Also, the metadata server needs a few seconds on a new pod, so retry the first call.

### Pipelines and other external workloads

For a pipeline, a server in your own building or another cloud, you register the external issuer and write conditions on the claims.

The classic mistake is a condition that is too wide: any repository in the organisation, or any branch. Then someone who can open a pull request or create a branch may obtain production credentials. Tie production to a specific repository and a protected environment.

In code, you usually do nothing special. The provider's library finds the credential itself. This short Python sketch shows the idea on Amazon: it creates a client with no keys and asks who it is.

```python
import boto3

sts = boto3.client("sts")
print(sts.get_caller_identity()["Arn"])
```

If the name printed is the node's role and not the pod's role, the pod identity is not working and the library has silently fallen back. That one check finds most problems.

### A walked example

An orders service in the namespace shop needs to read one bucket.

You create a service account called orders reader. You create a cloud identity with permission to read objects in that one bucket, and nothing else. You link the two, by an association on Amazon, a federated credential on Azure or an allow policy binding on Google Cloud. You set the service account on the deployment and restart the pods, since identity is usually picked up at start.

The pod starts. The library looks for credentials and finds the platform's token. It exchanges it and receives a credential lasting about an hour, or a few hours depending on the mechanism. It reads the file. Before expiry the library fetches a new one. Your code contains a bucket name and no secret.

Now delete the key that used to do this job. Until you do, you have added a good path and kept the bad one.

### Debugging in order

When it fails, check from the inside outwards. Is there a platform token or metadata endpoint at all? Who does the cloud say you are? Does the trust condition match the token's actual issuer, subject and audience, character for character? Is the permission granted at the right scope? And has a recent change had time to take effect, since several of these are eventually consistent by a few seconds or more. Most failures are a namespace typed wrongly, a pod that was not restarted or a library too old to know the credential source.

## In the real world

GitHub documents this pattern for its Actions pipelines. Each job can request a signed token carrying claims about the repository, the branch or environment and who triggered it. The cloud provider checks those claims against its trust conditions and returns a token valid only for that job. GitHub notes that repositories created after the middle of July 2026 use a subject format that includes permanent owner and repository identifiers, so a renamed or recreated repository is not mistaken for the old one. If you write conditions on the subject, check which format your repository uses.

The cost of the old way is visible in the 2024 thefts from customers of the Snowflake data platform. Mandiant found that the attackers simply used stolen passwords, some years old, on accounts without a second factor. Those were user accounts and not workloads, but the lesson carries: a secret that lives for years will eventually be somewhere you did not intend.

## Questions to sit with

### Your pod gets access denied, and the log shows the node's role. Why?

Think before listening on.

Answer: The pod is not using its own identity and the library fell back to the machine's. Check that the pod runs under the intended service account, that the link between service account and cloud identity exists in the right cluster and namespace, that the agent or feature is enabled and that the pod was restarted after the change. Also check that the library version is recent enough to know the newer credential source.

### Someone proposes putting the access key in a secret manager. Is that enough?

Think before listening on.

Answer: It is better than a file, and it gives rotation and audit. The key is still long lived and usable from anywhere. The service also needs some identity to read the secret, and if it has one, it can usually use that identity to call the target directly. Keep secret managers for things that cannot federate, such as a third party's interface key.

### Staging pods can read production data on Google Cloud. What happened?

Think before listening on.

Answer: Most likely both clusters sit in one project and use the same namespace and service account name, which makes them one identity. Split the projects or rename, then check the audit log for what staging actually accessed.

### What condition would you put on a pipeline that deploys to production?

Think before listening on.

Answer: The exact repository, plus a protected environment or branch that requires review, and the expected audience. Never a wildcard over the organisation. Give that identity only deployment permissions.

### If a short lived token is stolen, are you safe?

Think before listening on.

Answer: Safer, not safe. It works until it expires and can do everything its identity can. Limit permissions, add conditions such as source network where possible and alert on unusual use.

### Your agent calls tools for different users. Is one workload identity enough?

Think before listening on.

Answer: The workload identity says which service is calling. It does not say on whose behalf. Check the user's permission in your own code for each action, or obtain a credential narrowed to that user where the platform supports it. Otherwise any user can borrow the agent's full power.

## Practice

First, on any Kubernetes cluster, print the decoded claims of a projected service account token in a test pod. Never paste a real one into a website. You pass if you can name the issuer, subject, audience and expiry.

Second, set up one pod identity on a managed cluster or, if you have none, a pipeline identity for a test repository. You pass if the who am I call shows the intended identity and no key exists anywhere.

Third, widen the trust condition on purpose, prove from a second branch or namespace that it now gets access, then tighten it. You pass if you observed both the success and the refusal.

## Related docs

Identity foundations in this folder explains principals, policies and federation. Human access covers people rather than code. The system design doc on authentication and authorization covers tokens.

## Sources

- Amazon EKS Pod Identity: https://docs.aws.amazon.com/eks/latest/userguide/pod-identities.html
- Microsoft, workload identity on Azure Kubernetes Service: https://learn.microsoft.com/en-us/azure/aks/workload-identity-overview
- Google Cloud, Workload Identity Federation for GKE: https://docs.cloud.google.com/kubernetes-engine/docs/concepts/workload-identity
- GitHub Actions and OpenID Connect: https://docs.github.com/en/actions/concepts/security/openid-connect
- Mandiant on UNC5537: https://cloud.google.com/blog/topics/threat-intelligence/unc5537-snowflake-data-theft-extortion
