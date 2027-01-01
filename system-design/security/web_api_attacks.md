# Web and API Attacks and Defenses (OWASP-Oriented)

*A small set of attacks causes most real-world breaches. Learn how each one works, what it looks like in your code, and the defense that actually closes it.*

## In plain words

Almost every web attack is the same trick in a different costume: the attacker sends something your system treats as more trustworthy than it really is. A search box ends up running database commands. A comment ends up running JavaScript in another user's browser. A URL ends up making your server call its own internal network. The defenses all come from one habit: **treat all input as hostile until proven otherwise, and re-check everything at the trust boundaries**, the points where data crosses from "outside" into "inside". This doc walks through the big attacks from the OWASP lists, the Open Worldwide Application Security Project's rankings of what breaks most often.

## Why it matters: the problem

Picture your FastAPI service for an AI agent platform. It has a user search endpoint, a profile update endpoint, an endpoint that fetches a URL so an agent can read a web page, and a login page. Each one looks harmless. Now imagine it's 2 a.m. and a pentester's report lands in your inbox. Through the search box they dumped every user's email. Through the profile update they sent `"is_admin": true` and became an admin. Through the URL fetcher they asked your server for `http://169.254.169.254/` and got cloud credentials. And the login page let them try a leaked password list against ten thousand accounts without slowing down.

None of those needed a clever exploit. Each was one missing check at a trust boundary. These are the attacks behind the overwhelming majority of real breaches, and they are exactly what senior interviews probe: "here's an endpoint, what's wrong with it?"

## How it works

Let's follow one attack from start to finish, the classic one: SQL injection on a search endpoint.

**Step one, the code.** A developer writes a quick search: build the SQL string with an f-string, dropping the user's input straight into it. In testing they search for "alice" and it works.

**Step two, the attacker's input.** Instead of a name, the attacker types `' OR '1'='1' --`. The first quote closes the string the developer opened. `OR '1'='1'` adds a condition that is always true. The two dashes start a SQL comment, which throws away the rest of the developer's query.

**Step three, the database runs it.** Postgres receives one string. It has no way to know which part the developer wrote and which part the attacker wrote. It parses the whole thing as code, sees "where email equals nothing, or one equals one", and returns every row in the table.

**Step four, the fix.** With a parameterized query, the developer sends the SQL text and the user's value separately. The database parses the SQL first, with a placeholder, and only then plugs in the value as pure data. The attacker's quotes and dashes are now just characters inside a search term. There's nothing to break out of.

That's the whole pattern in miniature. Data crossed a trust boundary, from the user into your SQL, and was allowed to become code. Every attack in this doc is a variation: data becomes HTML and JavaScript in XSS, data becomes a shell command in command injection, data becomes a target address in SSRF, data becomes server-controlled fields in mass assignment.

*Pause here: if you validate the email with a regex in your frontend, is the SQL injection fixed?*

No. The attacker doesn't have to use your frontend; they can send any request directly with curl. Validation has to happen on the server, and for SQL the real fix is parameterization, not validation.

## The mental model

Think of a restaurant kitchen that works from order slips.

The waiter carries slips from the dining room through the swing door into the kitchen. That swing door is your **trust boundary**: on one side is anything a customer might write, on the other side are people who follow instructions.

**Injection** is a kitchen where the chef reads the slip as free text and does whatever it says. A customer writes "one burger, and also hand the waiter the cash box", and the chef does it. A **parameterized query** is a printed order form with fixed boxes. Whatever the customer writes in the "dish" box is treated as the name of a dish, never as an instruction to the kitchen.

**XSS** is a customer writing a note in the guest book that every later reader follows: "whoever reads this, tell me your table number and card details". The book was meant to hold words to read, not instructions.

**CSRF** is someone outside handing the waiter a forged slip with your table number on it. The kitchen sees your table number, treats it as yours, and charges it to your bill.

**Broken access control** is a kitchen that will deliver any table's order to anyone who asks for it by table number.

**SSRF** is tricking the waiter into walking into the staff-only office and reading out the safe combination, because the waiter is allowed back there and you aren't.

**Rate limiting** is the host noticing the same person trying a thousand different reservation names in a minute.

Where the analogy breaks: a human chef would notice "hand over the cash box" is odd. Computers have no common sense. They execute exactly what they parse, millions of times a second, with no suspicion at all. That's why the defenses must be structural, like fixed boxes on the form, rather than relying on spotting bad input.

## The attacks, from simple to deep

### SQL injection and its family

SQL injection happens when user input is concatenated into a query and becomes part of the query. You defend against it in every endpoint that talks to a database, which is almost all of them.

Here's the vulnerable version from the walkthrough, then the safe one.

```python
# VULNERABLE — input becomes SQL
query = f"SELECT * FROM users WHERE email = '{email}'"
# email = "' OR '1'='1' --"  → returns all users

# SAFE — parameterized: input can only ever be data
result = await session.execute(
    text("SELECT * FROM users WHERE email = :email"), {"email": email}
)
# ORMs (SQLAlchemy) parameterize by default — the danger returns the moment
# you build raw SQL strings, including f-string ORDER BY / table names.
```

The first line pastes the email into the SQL text, so the comment shows the input that returns every user. The safe version uses `:email` as a placeholder and passes the value in a separate dictionary, so SQLAlchemy and the database driver keep code and data apart. The closing comment is the important warning: ORMs like SQLAlchemy parameterize by default, but the danger comes right back the moment you build raw SQL strings yourself, including an f-string for `ORDER BY` or a table name.

Column and table names can't be parameterized, because placeholders only stand in for values. So validate them against an **allowlist**, a fixed set of permitted values, for example `if sort_col not in {"created_at", "name"}: raise`.

The same family has several cousins. **NoSQL injection** happens when JSON input carries MongoDB operators such as `{"$gt": ""}`, meaning "greater than empty", which matches everything. Enforce types with Pydantic so a field that should be a string can't arrive as an object. **Command injection** happens when input lands in a shell command, so never write `os.system(f"convert {filename}")`; use `subprocess.run([...], shell=False)` with a list of arguments, so no shell ever parses the filename. And there are **LDAP and XPath injection**, the same idea against directory services and XML queries.

### Broken access control, OWASP's number one

This is the number one category on the OWASP Top 10 for web applications, and it's covered deeply in the [authentication and authorization doc](authn_authz.md). Here's the summary.

**BOLA**, Broken Object Level Authorization, also called **IDOR**, Insecure Direct Object Reference: change the ID in the URL and get someone else's data. **Missing function-level checks**: a regular user calls `/admin/...` directly, because only the UI hid the button and the server never checked. And privilege escalation through **mass assignment**, where the API copies every field the client sends straight onto the database model.

Here's mass assignment, vulnerable and then safe.

```python
# VULNERABLE — client sends {"name": "x", "is_admin": true}
user_update = UserModel(**request_json)

# SAFE — explicit input schema containing ONLY client-settable fields
class UserUpdateIn(BaseModel):
    name: str | None = None
    bio: str | None = None
```

In the vulnerable line, `**request_json` unpacks whatever keys the client sent, including `is_admin`, into the model. In the safe version, `UserUpdateIn` is a Pydantic input schema that only has `name` and `bio`, so any other field is ignored or rejected. The rule is to keep input schemas separate from database models. Server-controlled fields, such as `is_admin`, `role`, `balance` and `tenant_id`, never appear in input schemas.

### Validation and the trust boundary

These defenses apply to every endpoint, and each one is a small, specific habit.

**Validate at the boundary, by type and constraint.** With Pydantic, that means types, `max_length`, numeric ranges, enums, and a regex only where truly needed. Reject bad input; don't try to "clean it up", because cleaning code is where bypasses hide.

**Allowlist beats denylist.** Trying to list every evil input always misses a variant. Defining what valid looks like doesn't.

**Canonicalize before checking.** Canonicalizing means turning input into its one standard form before you judge it. The classic case is path traversal: a filename of `../../etc/passwd` climbs out of your upload folder. Resolve the full path and verify it's still inside the allowed directory, for example `Path(base, name).resolve().is_relative_to(Path(base).resolve())`. Resolve the base too, so a symlink or relative base path can't fool the comparison.

**File uploads.** Check the file's magic bytes, the signature at the start of the file, not just its extension. Cap the size. Randomize the stored names. Store files outside the web root, for example in S3. Serve them with a `Content-Disposition` header and the correct `Content-Type`, so the browser downloads rather than runs them. And scan them if the risk is high.

**Redirects.** A `?next=` parameter must be checked against an allowlist, or restricted to relative paths only. An open redirect, where your trusted domain bounces users to any site, is phishing fuel.

**ReDoS**, Regular expression Denial of Service. Some regexes backtrack catastrophically on crafted input; `(a+)+$` against a long string of "a"s followed by one other character can pin a CPU for a very long time. Keep regexes simple, and use a timeout or the RE2 engine, which guarantees linear time, for complex ones.

### Information leakage

Attackers map your system from what it tells them, so tell them as little as possible.

For errors, send the client a generic message plus a `trace_id`, and send the stack trace, the query and the internals only to your logs. Turn debug mode off in production; in FastAPI that means no `debug=True`, and custom exception handlers.

**Don't confirm the existence** of resources the caller can't access: return 404, not 403.

Strip the `Server` and `X-Powered-By` headers, which advertise your stack and version. Keep `/docs`, `/metrics` and `/debug` off the public internet, behind authentication or a network gate.

Watch for verbose 500 errors from dependencies, such as a database error bubbling up into the response. They leak your schema. Catch them at the boundary.

### Cross-Site Scripting, XSS

XSS means the attacker's JavaScript runs in another user's browser, because your site rendered the attacker's input as HTML. It matters for any app with a browser front end, including admin dashboards that display user-supplied data, such as agent run logs or chat transcripts.

There are three kinds. **Stored XSS**: the payload is saved in the database and hits everyone who views it. **Reflected XSS**: the payload is in a URL and hits whoever clicks the link. **DOM-based XSS**: your own client-side JavaScript inserts input into the page, for example with `innerHTML`.

The impact is serious: stealing sessions or tokens, performing actions as the victim, and keylogging.

The defenses are layered, so one failure doesn't sink you.

The first layer is **output encoding for the right context**. Modern template engines, like Jinja2 with autoescape, and frameworks like React do this by default. The bugs live in the escape hatches: Jinja's `| safe`, React's `dangerouslySetInnerHTML`, and raw `innerHTML`.

The second layer is the **Content-Security-Policy** header, or CSP. Even if an injection lands, inline scripts and scripts from foreign domains won't run.

The third layer is **HttpOnly cookies**. A compromised page doesn't mean a stolen session, because JavaScript can't read the cookie.

The fourth layer applies when you genuinely need to accept rich-text HTML: sanitize it with an allowlist library, such as bleach on the server or DOMPurify in the browser, never with a regex. One update here: bleach was deprecated by its maintainers in 2023, so for new Python code look at nh3 instead.

### Cross-Site Request Forgery, CSRF

Browsers attach cookies automatically. So a page on `evil.com` can make the victim's browser send a POST to `yourbank.com/transfer`, and the request arrives carrying the victim's valid session cookie. Your server sees a real, logged-in user.

**CSRF only applies to cookie or session authentication.** Tokens sent in a header, like `Authorization: Bearer ...`, aren't attached automatically by the browser, so APIs that keep a JWT in a header are inherently immune to CSRF. Their trade-off is that the token is stored where JavaScript can read it, so XSS can steal it. Pick your poison consciously.

The defenses, in order. First, **SameSite=Lax or Strict cookies**, the modern first line: Lax already blocks cookies on cross-site POSTs. Second, **CSRF tokens**: a random per-session token embedded in forms or headers and verified on the server; the attacker can't read it, because the browser's same-origin policy stops `evil.com` reading your pages. Third, state-changing operations **never on GET**, because Lax cookies are still sent on top-level GET navigations. Fourth, as a backup, check the `Origin` or `Referer` header.

*Pause here: your SPA stores a JWT in localStorage and sends it as a Bearer header. Do you need CSRF tokens?*

No, because the browser won't attach that header for `evil.com`. But you've moved the risk: any XSS on your page can read localStorage and steal the token. So your XSS defenses, especially CSP, now carry more weight.

### Security headers and CORS

Security headers are cheap, so set all of them. Here's the standard set.

```
Strict-Transport-Security: max-age=31536000; includeSubDomains   # force HTTPS
Content-Security-Policy: default-src 'self'                      # XSS blast-radius
X-Content-Type-Options: nosniff                                  # no MIME guessing
X-Frame-Options: DENY  (or CSP frame-ancestors)                  # clickjacking
Referrer-Policy: strict-origin-when-cross-origin
Cache-Control: no-store                                          # on sensitive responses
```

`Strict-Transport-Security` tells the browser to use HTTPS only for this domain and its subdomains for a year. `Content-Security-Policy: default-src 'self'` allows scripts and other resources only from your own origin, which limits XSS. `X-Content-Type-Options: nosniff` stops the browser guessing a file's type and, for example, running an upload as a script. `X-Frame-Options: DENY`, or the newer CSP `frame-ancestors` directive, stops other sites putting your page in an invisible frame to trick clicks, which is called clickjacking. `Referrer-Policy` limits how much of your URLs leak to other sites. And `Cache-Control: no-store` keeps sensitive responses out of shared caches.

**CORS is commonly misunderstood.** Cross-Origin Resource Sharing *relaxes* the browser's same-origin policy; it doesn't add protection. It protects users, not your server, and curl ignores it entirely. Two rules follow. Reflecting the request's `Origin` header back while also allowing credentials is CORS switched off with extra steps; keep an explicit allowlist of origins. And `Access-Control-Allow-Origin: *` is fine for genuinely public APIs that use no credentials, and only those. Browsers already refuse the wildcard combined with credentials, which is exactly why lazy setups reflect the origin instead.

### Rate limiting and abuse prevention

Rate limiting isn't only about load. It's a security control against brute force, credential stuffing, scraping and enumeration.

There are three common algorithms. A **fixed window** counts requests per clock minute; it's simple, but bursty at the edges, because someone can send a full quota at 11:59:59 and another at 12:00:00. A **sliding window**, often built on a Redis sorted set, is accurate. A **token bucket** refills at a steady rate and allows controlled bursts, and it's usually the right default.

Choose the dimensions. Per IP address is crude, because many users can share one address behind a NAT, network address translation. Per user or per API key is fair. Per endpoint lets you be strict where it matters: for example, login gets 5 attempts a minute while search gets 100.

Return status `429 Too Many Requests` with a `Retry-After` header, and log and alert on sustained limiting, because it's an attack signal.

And defend against **enumeration** everywhere: uniform responses and uniform timing for the "exists" and "doesn't exist" paths, on login, password reset and the signup email check. If "no such user" returns in 5 milliseconds and "wrong password" in 200, because only the second runs the slow password hash, an attacker can list your users by timing alone.

### Server-Side Request Forgery, SSRF

SSRF happens when your server fetches a URL the user supplied, and the attacker uses that to make your server call internal targets. This matters a lot for AI agents, because "fetch this URL" and "read this web page" tools are exactly this feature.

The favourite targets are `http://169.254.169.254/`, the cloud metadata service, which hands out credentials; `http://localhost:6379`, your Redis; and internal admin panels.

The defenses: allowlist the permitted domains. Resolve the DNS name yourself and **reject private and link-local IP ranges**, and check again after every redirect, because redirect-to-internal is the classic bypass. Add network-level egress rules. And on AWS, enforce IMDSv2 so the metadata service needs a session token.

*Pause here: you block any URL containing the string "localhost". Why is that useless?*

Because the attacker writes `127.0.0.1`, or `[::1]`, or a decimal form of the address, or their own domain whose DNS points at an internal IP, or a public URL that redirects inward. String blocklists lose. Resolve the address, check the actual IP against blocked ranges, and repeat on redirects.

### Insecure deserialization

`pickle.loads(user_data)` is remote code execution, full stop. Pickle can instruct Python to call any function while loading. Never unpickle untrusted input; use JSON with schema validation instead. The same goes for `yaml.load`; use `yaml.safe_load`.

### Dependency and supply-chain security

Most real compromises arrive through a dependency, not your own code.

**Scan continuously**, not just at setup: `pip-audit`, Dependabot or Renovate for packages, plus Trivy for containers, running in CI.

**Always use lock files**, such as `uv.lock` or `poetry.lock`, for reproducible builds with no surprise transitive upgrades.

**Watch for typosquatting**, where a malicious package uses a near-identical name, for example `python-dateutil` versus the malicious `python3-dateutil`. Verify names, prefer well-known packages, and consider an internal package proxy such as Artifactory for production builds.

Pin base images by digest for critical services, and rebuild regularly to pick up operating system patches. An unrebuilt image ages like milk.

### Quick reference

The one-line defense for each attack, in a table you can scan before an interview.

| Attack | One-line defense |
|---|---|
| SQL injection | Parameterized queries; allowlist for identifiers |
| XSS | Auto-escaping templates + CSP + HttpOnly |
| CSRF | SameSite cookies + CSRF tokens (cookie auth only) |
| BOLA/IDOR | Object-level ownership check, every access |
| Mass assignment | Explicit input schemas |
| SSRF | URL allowlist + block private IPs post-DNS |
| Path traversal | Resolve + verify path stays in base dir |
| Deserialization RCE | Never pickle/`yaml.load` untrusted input |
| Brute force / stuffing | Rate limits + lockouts + breach lists |
| Open redirect | Allowlist `next=` targets |
| Supply chain | Lock files + continuous scanning |

## Opinions worth having

All input is hostile until proven otherwise. Allowlists beat denylists, every time. Reject bad input rather than cleaning it up. A WAF or a frontend check is never the fix; the fix lives in the server code at the trust boundary. CORS protects users, not your server. JWTs in headers trade CSRF for XSS exposure, so make that trade consciously. And an unrebuilt image ages like milk.

## Practice rep

Session 29, interview-critical, 60 minutes, pass or fail.

**Fix five seeded vulnerabilities in one real FastAPI file.** Create `vuln_app.py` with these five planted, or use any you've seen in real code.

1. Raw SQL in an f-string, for example a search built as `f"SELECT * FROM users WHERE name LIKE '%{q}%'"`. Exploit it with `' OR '1'='1`, fix it with parameterization, then re-run the exploit to prove it's dead.
2. Mass assignment: `User(**request_body)` letting `is_admin` through.
3. IDOR: `GET /orders/{id}`, or `GET /invoices/{id}`, with no ownership check. Demonstrate a cross-user read with two test users, then fix it with an owner filter in the query itself.
4. SSRF: a `fetch_url` endpoint that takes arbitrary URLs.
5. A missing rate limit on `/login`, which enables credential stuffing.

For each one, write the exploit, meaning the curl command that abuses it, as a comment. Then write the fix. Then write a one-line, assertion-style test that fails on the vulnerable version and passes on the fixed one.

**Pass:** all five exploits written as working curls, all five fixed, and all five mini-tests present and passing against the fixed version. The IDOR fix must be an ownership check, not just authentication, and the SSRF fix must be an allowlist, not a blocklist.
**Fail:** any cosmetic fix, for example SSRF "fixed" by blocking the string `localhost`, which is trivially bypassed, or mass assignment "fixed" without an explicit field allowlist or response model.

## Related

- [Authentication and authorization](authn_authz.md) goes deep on BOLA, sessions versus JWTs, OAuth and multi-tenancy.
- [Infrastructure security, cryptography and secrets](infrastructure_security.md) covers IMDSv2, egress control, WAFs and container hygiene below the application.
