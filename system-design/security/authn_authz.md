# Authentication and Authorisation

## In one breath

Authentication asks who you are. Authorisation asks what you may do. They fail in different ways, and doing the first while forgetting the second is behind many of the worst interface bugs.

## The problem it solves

Anyone on the internet can send your service a request. You must know who sent it, and you must stop them doing things that are not theirs to do.

A user logs in correctly, then changes the order number in the address from one hundred to one hundred and one. They see a stranger's order. Login worked perfectly. Permission was never checked.

You meet this in every application with accounts, in service to service calls, in "log in with Google," and in agents that act on a user's behalf.

## Building the picture

Start with a password. The user sends it, and you compare it with what you stored. Storing the password itself is dangerous, since a leaked database gives every account away. So store a fingerprint made by a deliberately slow function, with a random value mixed in, called a salt.

Checking the password on every request would be slow and risky. So after login, hand out something temporary. One way is a random session identifier in a cookie, with the details kept on your server. The other is a signed token that carries the details itself, which any server can verify without looking anything up.

Each has a weakness. The session needs a lookup. The token cannot easily be taken back.

Now suppose another company's app wants to read your user's calendar. The user should not give it their password. So the user logs in with the calendar provider, approves a limited permission and the app receives a token for only that. This is OAuth. When you also want to learn who the user is, you add a layer called OpenID Connect.

Finally, knowing who someone is does not say what they may touch. Every time a request names a record, check that this user may act on that record.

Follow one login and one request. The user submits email and password. The server finds the account and runs the slow password function on the input with the stored salt. It matches. The server creates a new random session identifier, stores the user identifier under it in Redis with an expiry and sets the cookie.

Later the browser asks for order one hundred and one. The cookie arrives. The server finds the session and learns this is user seven. It fetches the order where the identifier is one hundred and one and the owner is seven. Nothing comes back, because the order belongs to user nine. The reply is "not found." Authentication succeeded and authorisation did its job.

## The mental model

Think of a hotel.

At the desk you show identification. That is authentication. You receive a key card, which is the session or token. The card opens your room and the gym, not other rooms. That is authorisation.

A card that expires at checkout is a short lived token. Cancelling a lost card at the desk is revocation, which works because the door checks with the system. A paper pass with a stamp, which the guard trusts without calling anyone, cannot be cancelled until it expires.

Giving a valet a card that only opens the car park is limited delegation.

The takeaway line is this. Prove identity once, then check permission every single time.

## The types, going deeper

### Storing passwords

Use a function built for passwords: Argon2id first, scrypt if that is unavailable, bcrypt for older systems. OWASP suggests at least nineteen mebibytes of memory and two passes for Argon2id. A general fast hash such as SHA 256 is wrong here because fast helps the attacker.

Prefer long passwords to complicated rules, reject ones known to be breached and do not use security questions. Compare secrets with a constant time function, so timing does not leak information.

**How it fails.** Someone logs the request body and the passwords sit in plain text in the logs.

### Sessions

```
Set-Cookie: sid=<random>; HttpOnly; Secure; SameSite=Lax
```

This sends a cookie that scripts cannot read, that travels only over secure connections and that is withheld from most requests started by other sites.

Make the identifier long and random, issue a new one at login, and never put it in an address.

**When to pick them.** A first party web application. They are underrated.

**What they cost.** A store lookup per request, and protection against forged requests from other sites.

**How they fail.** The identifier is not renewed at login, so an attacker who planted one now shares the session. This is called session fixation.

### Signed tokens

A JSON web token has a header, claims and a signature. Claims include the subject, the expiry, the issuer and the intended audience.

Check the signature, expiry, issuer and audience on every request. Fix the accepted algorithm in your code and never let the token choose it. Otherwise an attacker may send a token with no signature, or trick a verifier into treating a public key as a shared secret.

A shared secret method is acceptable when one service both signs and verifies. With many services, sign with a private key and verify with the public one, so verifiers cannot create tokens.

The contents are encoded, not encrypted. Anyone holding the token can read it.

**When to pick them.** Many services, mobile clients and outside consumers.

**What they cost.** Revocation is hard.

**How they fail.** A token lasting thirty days is stolen and stays valid. Keep access tokens to minutes.

### Refresh and revocation

A short access token is paired with a longer refresh token that gets new ones. Replace the refresh token each time it is used. If an old one appears again, assume theft and cancel the whole chain.

To revoke sooner, keep a list of cancelled token identifiers, or store a version number on the user and reject older tokens. Both bring back a lookup.

Pause here. A user clicks "log out" and you delete the cookie in their browser. Is the token dead? No. Anyone who copied it can still use it until it expires. Logout must also end the refresh token on the server.

### OAuth and OpenID Connect

Four parties: the user, your application, the authorisation server that logs the user in and issues tokens, and the resource server that holds the data.

The flow to know is the authorisation code with proof key, known as PKCE and said "pixy." Your app makes a random secret and sends only its hash when it redirects the user to log in. The server sends the browser back with a short one time code. Your app exchanges the code, together with the original secret, for tokens. Someone who intercepted the code cannot use it, because they do not have the secret.

Also check the state value on return, which stops a forged login response. In OpenID Connect, check the nonce in the identity token to stop replay. Register exact redirect addresses. Ask for the smallest scopes.

Two older flows should not be built: the implicit flow, which returned tokens in the address, and the password flow, where your app handles the password.

An identity token tells your app who logged in. An access token is for calling an interface. Do not use one as the other.

**What it costs.** Complexity. Use an established identity provider, such as Keycloak or a managed service, not your own.

### Object level checks

```python
order = await db.get(Order, order_id)
if order is None or order.user_id != user.id:
    raise HTTPException(status_code=404)
```

This returns "not found" both for a missing order and for someone else's, so an attacker cannot learn which exist.

Better still, include the owner in the query itself, so it is hard to forget. This flaw is called broken object level authorisation, and OWASP lists it first among interface risks.

### Permission models

Role based control gives users roles that hold permissions. Check permissions in code, such as "may delete invoice," not role names. Attribute based control uses rules about the user, the item and the situation, such as a spending limit within one department. Relationship based control follows a graph, such as "editors of a folder may edit its documents." Google described this in a system called Zanzibar, and OpenFGA and SpiceDB are open implementations.

**When to pick them.** Roles for most applications, relationships once sharing and folders appear.

**How they fail.** Roles multiply until nobody knows what each grants.

### Multiple customers

Take the customer identifier from the verified token, never from the request body. Filter every query by it in one central place. Postgres row level security is a useful second barrier, though table owners and superusers bypass it by default.

### Services, keys and second factors

Internal calls need identity too: certificates on both sides, or tokens issued to the service. Being inside the private network is not proof.

Store interface keys as hashes, give them a recognisable prefix, limit their scope and support rotation. For second factors, passkeys resist fake login pages, authenticator app codes are a good baseline and text messages are the weakest.

Password reset links must be random, short lived, used once and stored hashed. Answer "if that address exists, we have sent a link." Limit attempts per account and per source, since attackers try many accounts with leaked passwords, called credential stuffing.

### Testing permissions

Permission bugs do not show up in normal use, because honest users only ask for their own things. Test with two accounts. For each endpoint that takes an identifier, try to read, change and delete the other account's record, and expect refusal. Put these in the automated tests so a new endpoint cannot quietly skip the check.

Deny by default. A new route should require an explicit decision to be open. In FastAPI, a dependency applied to a whole router is safer than remembering to add it to each function, but it only proves identity. Ownership still needs its own line.

### What to record

Log sign ins, failed attempts, password and second factor changes, and refusals, with who, what and when. A rise in refusals from one account often means someone is trying identifiers. Never log the password, session identifier or token.

Also think about recovery. Reset and support processes are often the weakest door, since a convincing story to a help desk can beat strong technology. Treat account recovery as part of authentication and design it with the same care.

## In the real world

The current OAuth security guidance, RFC 9700, requires PKCE for public clients and recommends it for others, says the implicit flow should not be used, forbids the password flow and requires public clients' refresh tokens to be rotated or bound to the sender.

For an agent acting for a user, give it the user's permissions or fewer, never a powerful shared account, and check at the tool, not in the prompt.

## Questions to sit with

One. Sessions or tokens for a single web application?

Answer: Usually sessions: simple and instantly revocable. Tokens pay off when many services must verify without a shared store.

Two. The token says the user is an administrator. Can you trust it?

Answer: Only after verifying signature, issuer, audience and expiry. Even then, the role may be stale until expiry.

Three. A user can read another's invoice.

Answer: Missing ownership check. Fix it in the query, test with two users and search the other endpoints for the same gap.

Four. What does PKCE actually protect?

Answer: A stolen authorisation code. It is useless without the secret that only the starting app holds.

Five. Where should a single page application keep tokens?

Answer: Avoid storage that scripts can read where you can. A common design keeps tokens on a backend and gives the browser a secure session cookie.

Six. An employee leaves. How fast is access removed?

Answer: As fast as the shortest of session revocation or token expiry. State that number.

Seven. Should the gateway do all permission checks?

Answer: It can verify identity. Ownership needs the data, so it belongs in the service.

## Practice

**Task one, twenty five minutes.** Draw the code flow with PKCE from memory for a web app and interface. **Pass:** you show where the secret and its hash go, what the token endpoint checks and where the refresh token lives. **Fail:** the hash and secret do nothing in your drawing.

**Task two, twenty minutes.** For each, name the flaw and fix: accepting unsigned tokens, thirty day tokens with no revocation, session identifier in the address, decoding without verifying, trusting a role in an unverified token, a reset token made by hashing the email, refresh tokens never rotated, and an order endpoint that only checks login. **Pass:** at least seven of eight, including the unsigned token and the ownership check. **Fail:** you miss either of those.

**Task three, fifteen minutes, record yourself.** "Sessions or tokens, when each?" **Pass:** you name the revocation trade and how to reduce it. **Fail:** you only say tokens scale.

## Related docs

- [Web and API attacks](web_api_attacks.md)
- [Infrastructure security](infrastructure_security.md)
- [Stateless design](../compute/stateless_design.md)
- [API gateway](../requests/api_gateway.md)

## Sources

- [RFC 9700, OAuth 2.0 security best current practice](https://www.rfc-editor.org/rfc/rfc9700.html)
- [Password storage cheat sheet, OWASP](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html)
- [OWASP API security top ten](https://api-security.owasp.org/editions/2023/en/0x11-t10/)
