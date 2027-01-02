# Human access: single sign-on, Entra ID and temporary power

## In one breath

People should sign in once, with one company account, and reach every system from there. That account should be protected by more than a password. And powerful permissions should be borrowed for a short time when needed, not held all day.

## The problem it solves

A company grows. Each new tool gets its own accounts. The cloud has users, the code host has users, the monitoring system has users.

An engineer leaves. Someone removes her email. Three months later an auditor finds she still has an administrator account in the cloud, with the same password she used elsewhere.

Meanwhile every senior engineer holds permanent production administrator rights, because once at night someone needed them. Any one of their laptops is now enough to destroy production.

The wrong fix is a spreadsheet of who has what, reviewed each quarter. It is out of date the day after. The other wrong fix is to remove all access and make people raise a ticket for everything, which teaches them to keep side doors.

The fix has three parts. One directory that every system trusts, so that removing a person there removes them everywhere. Sign in conditions that look at more than the password. And elevation on request, with a time limit and a record.

You meet this on your first day at a company, every time a console asks for a second factor and in every security review.

## Building the picture

Start with accounts inside each system. It works for three people and fails at thirty, because joining and leaving must be repeated in every place, and something is always missed.

Add a central directory. The people and groups live there once. This directory is called an identity provider.

Now other systems must trust it. That is single sign on. When you open an application, it sends your browser to the identity provider. You prove who you are there. The provider sends back a signed statement about you, which the application checks. The application never sees your password. The two common formats are the older one, Security Assertion Markup Language, and the newer one, OpenID Connect.

That breaks in one way: a single stolen password now opens everything. So add conditions. Require a second factor. Require a managed device for sensitive applications. Block sign ins that look risky.

It breaks in another way: accounts still have to exist in the application. So add provisioning, where the directory creates, updates and disables accounts in the applications automatically, often using a standard called SCIM, the System for Cross domain Identity Management. Single sign on controls the door. Provisioning controls whether the room still has your desk in it. Disabling only the sign in can leave behind sessions and access tokens that still work for a while.

It breaks in a third way: everyone who might ever need power holds it always. So make people eligible rather than active. To use a powerful role they activate it, give a reason, perhaps get approval, and lose it after a few hours.

## The mental model

Think of a hotel.

Reception checks your passport once and gives you a key card. The card opens your room and the gym. It stops working at checkout.

The passport check is signing in at the identity provider. The card is your session. Checkout is offboarding. The master key, which opens every room, stays locked at the desk, and a staff member signs it out for one job and returns it. That is just in time elevation.

The takeaway line is this. One front desk, short lived cards and no one carries the master key home.

## The types, going deeper

### Microsoft Entra ID

Entra ID is Microsoft's cloud directory, formerly called Azure Active Directory. It holds users, groups, applications and workload identities, and it is the identity provider for Microsoft 365, Azure and many third party applications.

Keep two kinds of roles separate in your head. Directory roles, such as user administrator, control the directory itself. Azure resource roles control virtual machines, storage and the rest. Being powerful in one does not automatically give power in the other, although a global administrator can grant themselves access to subscriptions, which should be rare and watched.

### Conditional Access

This is Entra's rule engine for sign ins. It looks at signals: who the user is, which application, where the network address is, what state the device is in and, with the higher licence tier, how risky the sign in appears. It then decides to block, or to allow with requirements such as a second factor or a compliant device.

It acts after the first factor, the password or equivalent, so it is not your defence against floods of login attempts. It needs the first premium licence tier, and the risk based rules need the second.

Pick it to express rules such as, administrators must use phishing resistant sign in from a managed device. It costs licences and care. It fails when a badly written rule locks out everyone, which is why you keep two emergency accounts outside the usual rules, with strong credentials, watched closely and tested.

### Stronger sign in

Not all second factors are equal. Codes by text message can be intercepted or the number taken over. Approval prompts can be accepted by a tired person. Hardware security keys and passkeys resist phishing, because they only work with the genuine site. Use them for administrators first.

### Privileged Identity Management

Entra's tool for temporary elevation. A role assignment can be active, meaning the person has it all the time, or eligible, meaning they can switch it on when needed. Activation can require a second factor, a written reason and approval from someone else, and it expires. It covers directory roles, Azure resource roles and group membership, and it needs additional licensing.

Pick it for any role that could cause serious damage. The cost is friction at the worst moment, so rehearse activation before an incident, and make sure approvers are reachable at night.

### Amazon and Google equivalents

On Amazon, the service called IAM Identity Center connects your directory, which can be Entra ID or another, to many accounts. You define permission sets and assign groups to them per account. Users receive temporary credentials, both in the console and on the command line.

On Google Cloud, people are identities in Cloud Identity or Google Workspace, or they come from an outside provider through workforce identity federation. Temporary elevation is provided by Privileged Access Manager.

The shape is the same on all three: a directory, groups, a mapping of groups to roles at a scope and a way to borrow more.

### Groups and reviews

Grant to groups, never to individuals. Name groups by job and scope, such as payments developers in production, read only. Have an owner for each. Review membership regularly, and remember that whoever can add members to a privileged group effectively holds its privilege.

### A walked example

A new backend engineer joins a team that uses Entra ID with Amazon and Azure.

Human resources creates her record. Provisioning creates the Entra account and adds her to the payments developers group. Because Identity Center is linked, she sees the development account with developer permissions and the production account with read only. Nobody raised a ticket for the cloud.

She signs in with a security key from her company laptop. Conditional Access checks the device and allows it.

Two months later she is on call and must restart a production service. She activates the on call role, writes the incident number and gets approval from a colleague. The role lasts four hours. Every action is logged under her own name.

When she leaves, her account is disabled in one place and her sessions are revoked. You then check the things single sign on does not cover: personal access tokens in the code host, keys on her machine, shared passwords she knew and any local accounts on old systems. That list is where real offboarding failures live.

### Sessions, tokens and what revocation really does

Signing in creates a session and, for programs and command line tools, tokens. Disabling an account stops new sign ins. It does not always end what already exists. An access token that was issued a few minutes ago may keep working until it expires, and a refresh token may need to be explicitly revoked. Temporary cloud credentials obtained earlier live out their lifetime too.

So offboarding in a hurry, for example after a suspected compromise, has its own steps: disable the account, revoke its sessions, remove or block the roles it could assume, rotate anything it could have read and then watch the audit log. Choose session lifetimes with this in mind. Long sessions are convenient and slow to revoke. Short ones ask people to sign in more often. Give administrators short ones.

### Command line and developer access

Developers do most damage with keys on disk. The better path is a command line sign in that opens the browser, goes through the same directory and second factor and stores only temporary credentials. Amazon's command line supports signing in through Identity Center. Azure's and Google Cloud's tools sign in through the browser in the same spirit. For scripts that run without a person, use a workload identity, never a person's login.

### How to explain single sign on in an interview

Walk the request. The user opens the application. The application does not know them, so it redirects the browser to the identity provider with a request. The provider authenticates them, applying its conditions. It redirects back with a signed assertion or a code that is exchanged for a token. The application verifies the signature, the intended audience and the expiry, then creates its own session and maps groups to permissions. Say where each check happens and what breaks if it is skipped: without the audience check, a token meant for another application would be accepted.

## In the real world

In 2024, Mandiant reported that attackers had taken data from many customers of the Snowflake data platform using stolen usernames and passwords. The affected accounts did not have multi factor authentication enabled and had no network allow lists. Some passwords had been exposed years earlier and never changed. A second factor, or central sign in that enforced one, would have removed the easy path. About a hundred and sixty-five organisations were notified as potentially exposed.

Microsoft's own documentation describes the elevation model used in Privileged Identity Management, where an eligible person has no access until activation, and the access given is the same as a permanent assignment. The only difference is time.

## Questions to sit with

### A leaver's account was disabled, yet their script still reaches the cloud. How?

Think before listening on.

Answer: The script uses a credential that does not depend on the directory sign in, such as a long lived access key, a service account key or a personal access token. Find it in the audit log, revoke it and move the job to a workload identity owned by the team.

### Conditional Access now blocks every administrator. What saves you?

Think before listening on.

Answer: An emergency access account excluded from that policy, with a strong credential stored safely. Sign in, fix the rule, then review how it passed. Test new rules in report only mode first.

### Why not give the on call engineer permanent administrator rights?

Think before listening on.

Answer: Standing power is available to any attacker who takes the laptop or session, and to any mistake on a quiet afternoon. Activation limits the window and records the reason. The cost is a minute of delay, which you plan for.

### What is the difference between single sign on and provisioning?

Think before listening on.

Answer: Single sign on lets the application trust the directory at login. Provisioning creates, changes and removes the account inside the application. You want both.

### A global administrator cannot see your virtual machines. Why?

Think before listening on.

Answer: Directory roles and Azure resource roles are separate systems. They need an Azure role assignment at the right scope. Elevating through the global administrator switch is possible, and should be an audited exception.

### A contractor needs access for two weeks. How do you do it?

Think before listening on.

Answer: Invite them as a guest or create a separate account in the directory, put them in a narrow group with an end date, require a second factor and avoid local cloud users. The expiry must be automatic, not a reminder in someone's head.

## Practice

First, list every way you personally can reach one production system, including tokens and keys. You pass if each entry has an owner, a lifetime and a way to revoke it.

Second, in a test tenant or account, create a group, grant it a read only role and add a user. You pass if access appears and disappears purely through group membership.

Third, write the offboarding checklist for your team, including everything single sign on misses. You pass if a colleague can follow it without asking you anything.

## Related docs

Identity foundations and workload identity in this folder. The system design doc on authentication and authorization covers the protocols at application level.

## Sources

- Microsoft, Conditional Access overview: https://learn.microsoft.com/en-us/entra/identity/conditional-access/overview
- Microsoft, Privileged Identity Management: https://learn.microsoft.com/en-us/entra/id-governance/privileged-identity-management/pim-configure
- Microsoft, Azure roles and Entra roles: https://learn.microsoft.com/azure/role-based-access-control/rbac-and-directory-admin-roles
- Google Cloud, Privileged Access Manager: https://docs.cloud.google.com/iam/docs/pam-overview
- Mandiant on UNC5537: https://cloud.google.com/blog/topics/threat-intelligence/unc5537-snowflake-data-theft-extortion
