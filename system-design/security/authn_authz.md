# Authentication and Authorization

*Who are you, and what are you allowed to touch? Two different questions, two different ways to get breached.*

## In plain words

Every request to your API raises two separate questions. "Who is this?" is authentication, or AuthN. "Is this person allowed to do this particular thing?" is authorization, or AuthZ. In an office, your badge at the front door proves who you are, but it doesn't let you into the finance room. Most real API breaches happen because a team built the front door carefully and forgot the inside doors.

## Why it matters: the problem

Picture a FastAPI service for an online store. Login works, passwords are hashed, every endpoint needs a valid token. Then a customer sees `/orders/12345` in the URL, changes it to `12346`, and gets a stranger's name, address and purchases. Nobody broke the authentication. The API knew exactly who the customer was. It never asked whether they owned order 12346.

That bug is Broken Object Level Authorization, or BOLA, also called Insecure Direct Object Reference, or IDOR. It is number one on the OWASP API Security Top 10, the list from the Open Worldwide Application Security Project that most security teams work from.

The opposite failure happens too. Imagine it's 2 a.m. and an employee's laptop has been stolen with a live login token on it. You disable the account, but the token is a JSON Web Token valid for 30 days, and the server never checks it against anything. The thief keeps working for a month. That's a revocation problem nobody designed for.

You meet all of this in everyday backend work: login endpoints, "Sign in with Google", the tokens your agent platform passes between services, customer API keys, and the tenant checks that keep one customer's data away from another's.

## How it works

Let's follow one user, Priya, from signing up to reading her own order.

**Signing up.** Your server never stores her password. It runs it through a deliberately slow hash such as Argon2id, mixed with a random salt, and stores only the result. At login it hashes what she typed the same way and compares.

**Getting a credential.** So she doesn't type her password on every click, the server gives her browser something to carry. With a session, that's a random, meaningless ID in a cookie, pointing at a record in Redis. With a token, it's a signed JSON Web Token, or JWT, saying "this is user 42, valid for 15 minutes".

**Making a request.** Her browser sends `GET /orders/12345` with the cookie or token. The API checks it and now knows this is Priya. Authentication is done.

**The inside door.** The API loads order 12345 and asks whether it belongs to Priya. If yes, return it. If not, return 404, as if it doesn't exist. That's authorization, for this specific object, on every request.

**Expiry.** Her short-lived token runs out and her app swaps a longer-lived refresh token for a new one. If she logs out or is locked out, the server needs a way to make the old credentials stop working.

If she clicks "Sign in with Google" instead, the first two steps happen at Google, through OAuth 2.0 with OpenID Connect on top. Your app never sees her Google password; it gets a code, trades it for tokens, and everything after that is the same.

*Pause here: which of those steps would stop the order-12346 attack?*

Only the inside door. Everything before it succeeds for the attacker, because the attacker really is a logged-in customer. That's why "add auth middleware" is never the fix for BOLA.

## The mental model

Think of a hotel. The front desk checking your passport is **authentication**. The key card is your **credential**; swiping it doesn't re-check your passport, it proves the desk already did.

A **session** is a plain card with a number. Each door phones the front desk to ask whose card it is. Report it stolen, the desk deletes the record, and it's dead instantly. A **JWT** is a card with your name, room and checkout date printed on it under a tamper-proof seal. Any door checks the seal without phoning anyone, which is fast and works across every building in the chain. But a stolen one keeps working until the printed checkout date.

The card opening room 512 and not 513 is **authorization**. BOLA is a hotel where every card opens every room, because the locks only check "is this a real hotel card?"

**OAuth** is a valet ticket: the valet can park your car without getting your house keys, which is a token with limited scopes. **OpenID Connect** adds a note from the front desk confirming your name.

Where the analogy breaks: a physical lock can't be fooled by a card that claims "I'm the manager". Software can. If your server trusts what a token says about itself, including which algorithm to verify it with, the attacker writes their own card. And nobody tries a million hotel cards a second, which is what brute force and credential stuffing do.

## The types, from simple to deep

### Password handling, the table stakes

Store passwords so a stolen database doesn't hand over every user's password. Ordinary hashes like MD5 and SHA-256 are designed to be fast, exactly wrong here, because a fast hash lets an attacker try billions of guesses a second on a graphics card. Use a slow, salted, memory-hard key derivation function, or KDF. Memory-hard means each guess also needs a lot of memory, which makes graphics-card attacks expensive. The choices are **Argon2id**, the current best, bcrypt, fine and battle-tested, and scrypt.

Salting is automatic in all three. A salt is a random value stored with each hash. It makes precomputed rainbow tables useless, and makes identical passwords hash differently.

In Python the original advice was `passlib` with an `argon2` or `bcrypt` context. Update: passlib is no longer maintained and breaks with newer `bcrypt` releases, so for new code use `argon2-cffi` directly or `pwdlib`, which FastAPI's docs now use.

A policy that actually helps: length of 12 or more over complexity rules; a check against breached-password lists, for example the Have I Been Pwned k-anonymity API, where only the first five characters of the hash leave your server; rate limits on login; and no "security questions".

Compare any secret with a timing-safe function, `secrets.compare_digest`. A plain string `==` stops at the first wrong character, so careful timing leaks the length and prefix of the secret.

### Session-based authentication, with cookies

The classic model: the server stores the session state, and the client holds only an opaque session ID in a cookie. Here's the flow.

```
Login → server creates session in Redis → Set-Cookie: session_id=<random>
Request → cookie sent automatically → server looks up session → identity
```

The first line is login, the second every request after it. The cookie means nothing on its own; the meaning lives in Redis.

Set every cookie flag. `HttpOnly` stops JavaScript reading the cookie, which kills token theft through Cross-Site Scripting, or XSS. `Secure` sends it over HTTPS only. `SameSite=Lax` or `Strict` withholds it from most cross-site requests, the main defense against Cross-Site Request Forgery, or CSRF. And scope `Path` and `Domain` tightly.

The session ID should be long and random, from `secrets.token_urlsafe(32)`, and regenerated on login. Otherwise an attacker can plant a known ID before login and share the session afterwards, which is called session fixation.

Pros: instant revocation, since you delete the Redis record, a small cookie, and a mature model. Cons: server-side state with a Redis lookup per request, and exposure to CSRF, because browsers send cookies automatically. The [web and API attacks doc](web_api_attacks.md) covers CSRF.

### Token-based authentication, with JWTs

The server signs a self-contained token, and any service holding the public key or shared secret can verify it **without a database lookup**. Reach for it when many services verify the same user, or for mobile and third-party clients.

A JWT has three dot-separated parts: a header naming the algorithm, a payload of claims, and a signature.

```
Header (alg) . Payload (claims: sub, exp, iat, aud, iss, roles) . Signature
```

The claims are `sub`, the user ID; `exp`, the expiry; `iat`, issued-at; `aud`, the audience service; `iss`, the issuer; and often roles. Seven rules keep JWTs safe.

**One, short-lived access tokens**, 5 to 15 minutes, with refresh tokens to get new ones, so a stolen token has a small window.

**Two, validate everything on every request:** signature, `exp`, `iss` and `aud`. A token minted for service A must not work on service B.

**Three, pin the algorithm on the server**, for example `algorithms=["RS256"]`, and never trust the token's `alg` header. The classic attacks come from letting the token choose its own verification. With `alg: none`, the attacker drops the signature and a naive library accepts it. With RS256-to-HS256 confusion, the attacker switches the header to HS256 and the library uses your public key, which anyone can download, as the shared secret.

**Four, HS256 or RS256.** HS256 uses one shared secret to sign and verify, fine for a monolith. Once multiple services verify tokens, use RS256 or EdDSA: a private key signs, a public key verifies, so verifiers can't mint tokens.

**Five, JWTs are encoded, not encrypted.** Anyone can base64-decode the payload, so no secrets or personal data in claims.

**Six, have a revocation story.** A JWT is valid until expiry by design. Mitigations: short expiry, the primary one; a Redis denylist of revoked token IDs, the `jti` claim, checked per request; or a `token_version` on the user row that you bump to invalidate all their tokens.

**Seven, refresh token hygiene.** Keep refresh tokens in an `HttpOnly` cookie or secure storage, **rotate on every use**, and detect reuse: if an already-rotated token comes back, it was stolen, so revoke the whole token family.

*Pause here: with a stateless JWT, what does logout do if you only delete the client's copy?*

Nothing on the server. The token stays valid until `exp`. Real logout needs a denylist entry, a version bump, or revoking the refresh token so the short access token dies soon after.

### Sessions versus JWTs, the honest comparison

Revocation is instant for sessions and hard for JWTs, which need a denylist. Per-request cost is a store lookup for sessions and a CPU-only signature check for JWTs. Across many services, sessions need a shared store while JWTs verify anywhere. And a session ID is opaque, while JWT claims are readable by the client.

Rule of thumb: **for a monolith or first-party web app, sessions are underrated.** For multiple services, mobile clients or third-party APIs, use JWTs. The common hybrid is short JWTs plus refresh-token rotation with server-side state.

Quick reference:

| | Sessions | JWT |
|---|---|---|
| Revocation | instant | hard (needs denylist) |
| Per-request cost | store lookup | signature verify (CPU only) |
| Multi-service | shared session store | verify anywhere ✓ |
| Payload | opaque | claims readable by client |

### OAuth 2.0 and OpenID Connect, delegated access

OAuth 2.0 is **delegated authorization**: "let app X access my Google Drive" without giving it my password. OpenID Connect, or OIDC, is a layer on top for **authentication**, "log in with Google", and adds the `id_token`.

The roles: the Resource Owner is the user, the Client is your app, the Authorization Server is the identity provider such as Google, Auth0 or Keycloak, and the Resource Server is the API.

The flow that matters is **Authorization Code with PKCE**, Proof Key for Code Exchange, pronounced "pixie".

```
1. App redirects user → auth server (with code_challenge = hash of a random verifier)
2. User logs in & consents at the auth server (app NEVER sees the password)
3. Auth server redirects back with a one-time authorization code
4. App exchanges code + code_verifier → access token (+ id_token, refresh token)
```

In words: the app invents a random code verifier, keeps it, and sends only its hash, the code challenge, with the redirect. The user logs in and consents at the authorization server. The server redirects back with a one-time code. The app sends the code plus the verifier to the token endpoint, which hashes the verifier, checks it matches the challenge, and only then issues tokens.

PKCE binds step one to step four, so an intercepted code is useless without the verifier, which never travelled over the redirect. It was designed for mobile apps, which can't keep a client secret, and is now recommended for all clients.

Recognize but never build two deprecated flows: Implicit, which put the token in the URL fragment where it leaked, and Resource Owner Password, where the app handles the password, defeating the point. OAuth 2.1 drops both.

Request the minimum scopes, for example `drive.readonly`. Validate the `state` parameter, against CSRF on the callback, and the `nonce` in the id token, against replay. And don't build your own identity provider: use Keycloak self-hosted, or Auth0, Cognito or Firebase Auth managed, integrated via OIDC.

### Authorization models, the part everyone under-builds

Authentication without authorization checks is BOLA. **The iron rule: every request that touches a resource must verify that the authenticated principal, the user or service making the call, is allowed to touch that specific resource.** Object-level, not just endpoint-level. Here's the wrong and right version in FastAPI.

```python
# WRONG — authenticated ≠ authorized
@app.get("/orders/{order_id}")
async def get_order(order_id: int, user=Depends(current_user)):
    return await db.get(Order, order_id)

# RIGHT — ownership check on the object
@app.get("/orders/{order_id}")
async def get_order(order_id: int, user=Depends(current_user)):
    order = await db.get(Order, order_id)
    if order is None or order.user_id != user.id:
        raise HTTPException(404)   # 404, not 403 — don't confirm existence
    return order
```

The wrong version knows only that someone is logged in and returns any order. The right one compares `order.user_id` with `user.id`, and returns 404 for both "missing" and "not yours", because 403 would confirm the order exists.

How you express "allowed" comes in increasing power.

**Role-Based Access Control, or RBAC**: user to roles to permissions. It covers most apps. Keep roles few, and check permissions in code, such as `can_delete_invoice`, not role names; roles change, permissions are stable.

**Attribute-Based Access Control, or ABAC**: rules over attributes of user, resource and context, such as "managers can approve expenses under ₹50,000 in their own department". Flexible, but harder to audit.

**Relationship-Based Access Control, or ReBAC**: permissions from a relationship graph, such as "editors of the parent folder can edit this doc". This is Google's Zanzibar model; OpenFGA and SpiceDB are open-source implementations. It's the right tool once sharing and hierarchies appear.

**Multi-tenancy** is authorization's highest-stakes case. Filter every query by `tenant_id`, enforced centrally, with Postgres Row-Level Security as a strong second layer. And take the tenant ID from the token, never from the request body.

*Pause here: your agent platform starts a run from a body of `{"tenant_id": "acme", "agent_id": "..."}`. What's wrong?*

The caller picks their own tenant, so anyone can run acme's agents. The tenant must come from the verified token, and the agent must be checked as belonging to it.

### Service-to-service authentication and authorization

Internal calls need identity too: mutual TLS, or mTLS, usually via SPIFFE identities from a service mesh, or OAuth client-credentials tokens. "It's inside the VPC" is not an auth model; it's how lateral movement turns one compromised box into many.

### Extras that come up

**API keys** are fine for low-ceremony server-to-server use. Treat them like passwords: hash at rest, add an identifying prefix such as `sk_live_...`, support rotation, and give each key its own scopes and rate limits.

**Multi-factor authentication, or MFA.** Time-based one-time passwords, TOTP, from an authenticator app are the baseline. SMS is phishable and open to SIM swaps, but better than nothing. TOTP can also be phished by a fake page relaying codes in real time. WebAuthn and passkeys are the gold standard, because they're bound to the real site's domain and so resist phishing.

**Account flows are attack surface.** Reset tokens are single-use, short-lived and hashed in the database. Email changes are confirmed at both addresses. Send login notifications, and keep responses enumeration-safe: "if that email exists, we sent a link".

**Brute force.** Rate limit per account and per IP, use exponential lockout, add a CAPTCHA at thresholds, and watch for **credential stuffing**: leaked passwords tried across many accounts, a few attempts each. Per-account limits miss it; per-IP limits and breach lists catch it.

## Checklist

- [ ] Argon2id/bcrypt for passwords, breached-password check
- [ ] Access tokens ≤ 15 min, refresh rotation with reuse detection
- [ ] JWT: pinned algorithm, aud/iss/exp validated, no PII in claims, revocation story
- [ ] Cookies: HttpOnly + Secure + SameSite
- [ ] Object-level authz check on EVERY resource access (the BOLA rule)
- [ ] Tenant ID from token, enforced in every query
- [ ] OAuth: Authorization Code + PKCE only; state + nonce validated
- [ ] Service-to-service auth exists (mTLS or client credentials)
- [ ] Rate limiting on login/reset endpoints; enumeration-safe messages

## Practice rep

Session 28, interview-critical, 60 minutes, pass or fail. This doc carried two versions of the rep; do either.

### Version A

First, 25 minutes. Whiteboard OAuth2 Authorization Code with PKCE for a single-page app and API, blind, every arrow labelled: who redirects whom, where the code verifier and challenge live, what the token endpoint checks, and where the refresh token is stored and rotated. Photograph it and diff it against the OAuth section, marking every missing or wrong arrow.

Second, 20 minutes. For each bug, write the vulnerability and fix in two sentences or fewer.

- (a) A JWT validated with `algorithms=["HS256","none"]`.
- (b) An access token in localStorage on a page open to XSS.
- (c) `GET /api/orders/{id}` checking only "is authenticated".
- (d) Refresh tokens that never rotate.
- (e) Logout that only deletes the client cookie for a stateless JWT.
- (f) Password reset tokens that don't expire on use.

Third, 15 minutes. Record a 90-second answer to "sessions versus JWT, when each?", covering the revocation trade-off and the hybrid of short JWTs plus refresh rotation with server-side state.

**Pass:** two or fewer diffs on the PKCE diagram; all six bugs named with the correct fix class, with (c) identified as BOLA or IDOR needing an object-level check; and the recording lands the revocation asymmetry.
**Fail:** PKCE drawn without the verifier and challenge pair doing anything, or (c) answered as "add auth middleware" without the ownership check.

### Version B

First, 20 minutes. Whiteboard the same flow blind: the client calls `/authorize` with the code challenge, the user consents, a redirect returns the code, the client calls `/token` with the code verifier, and tokens come back. Annotate what PKCE defends against, authorization-code interception on public clients, and why the verifier can't be faked.

Second, 25 minutes. Name the vulnerability and fix for each in one line.

- (a) A JWT verified with `algorithms=["HS256","none"]`.
- (b) An access token lifetime of 30 days with no revocation.
- (c) A session ID in the URL query string.
- (d) `verify=False`, or a signature only decoded, never checked.
- (e) A role claim trusted from a client-sent JWT the server didn't issue.
- (f) A password reset token equal to `md5(email)`.
- (g) A refresh token not rotated on use.

Third, 15 minutes. Write a four-sentence "sessions versus JWT, when each" answer, including the JWT revocation problem and the standard mitigation: short lifetime, plus refresh, plus denylist.

**Pass:** PKCE flow correct with the interception threat named; at least six of seven bugs identified and fixed; the answer names the revocation gap.
**Fail:** missing the `alg: none` or unverified-signature bug. Those are disqualifying in a real interview.

## Related

- [Web and API attacks and defenses](web_api_attacks.md) covers CSRF, XSS and broken access control from the attacker's side.
- [Infrastructure security, cryptography and secrets](infrastructure_security.md) covers TLS, mTLS and where keys and secrets live.
