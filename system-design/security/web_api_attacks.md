# Web and API Attacks and Defences

## In one breath

Most attacks work because something a stranger sent was trusted. The input becomes part of a command, a page or a request your server makes. The defence is to treat every input as hostile and to check again wherever trust changes.

## The problem it solves

Your application does what its code says, including things you never meant. A search box that accepts a piece of database language. A comment that runs a script in another reader's browser. A "fetch this link" feature that fetches your own secrets.

These are old, well understood and still common. An interviewer expects you to spot them in a snippet and name the fix, and a reviewer expects the same.

## Building the picture

Start with one idea: there is a line between things you control and things you do not. Everything crossing it is suspect. That includes form fields, addresses, headers, uploaded files, messages from queues and, now, text produced by a language model.

The first family of attacks mixes data with instructions. You build a database query by gluing in the user's text, and the text changes what the query means. The fix is to send the instruction and the data separately.

The second is the same mistake in a browser. User text is placed in a page as if it were code, and it runs in someone else's session. The fix is to encode it so that it is only ever shown.

The third abuses trust the browser gives automatically. It attaches your cookies to requests even when another website started them. So you must check that the request really came from your own pages.

The fourth abuses trust your server has. It can reach internal addresses that outsiders cannot. If it fetches any address a user gives, the user can reach them through it.

The fifth is plain forgetfulness: not checking that this user may touch this thing.

Last, there is code you did not write. Your dependencies run with your permissions.

Follow one injection. A login query is built by joining strings. Someone types, into the email box, a quote character, then "or one equals one," then a comment marker. The database receives a command that says find users where the email is empty or one equals one. That is every user. The comment marker hides the rest of your query. With a parameter, the database would have looked for a user whose email is that odd string, and found none.

Follow one forged request. You are logged in to your bank. You visit another page, which silently submits a form to the bank. Your browser attaches your cookie. Without a same site setting or a secret value, the bank cannot tell that you did not mean it.

## The mental model

Think of a bank teller taking written instructions.

The teller fills in a fixed form, and your words go only into the boxes. That is a parameterised query. A teller who reads your note aloud as an order would do whatever you wrote.

The teller checks that the account is yours, not merely that you are a customer. The teller will not walk into the vault just because you asked them to fetch "the paper in room three."

The picture breaks on scale. An attacker can try ten thousand notes a minute, so limits matter too.

The takeaway line is this. Keep data as data, and verify at every boundary.

## The types, going deeper

### Injection into databases

```python
# Unsafe: the text becomes part of the command
query = f"SELECT * FROM users WHERE email = '{email}'"

# Safe: the value travels separately
await session.execute(
    text("SELECT * FROM users WHERE email = :email"), {"email": email})
```

In the first form, an input such as a quote followed by an always true condition returns every user. In the second, whatever is typed is only a value.

Mapping libraries protect you until you build raw text. Table and column names cannot be sent as parameters, so pick them from a fixed list of allowed names.

The same mistake appears elsewhere. In document databases, an object where text was expected can change the condition, so enforce types. For system commands, pass a list of arguments and never build a shell string.

**How it fails.** One raw query in a reporting endpoint, written in a hurry.

### Cross site scripting

Attacker supplied script runs in another user's browser. It may be stored and shown to everyone, reflected from a link, or inserted by your own front end code.

Defences come in layers. Template engines and React encode output by default, and the bugs live where you switch that off. A content security policy limits which scripts may run. Cookies marked as unreadable to scripts stop the session being copied. If you must accept formatted text, clean it with a maintained library that allows only known safe tags, not with your own patterns.

**How it fails.** A markdown or model output renderer passes raw markup through.

Note that a script running in the page can still act as the user, even if it cannot read the cookie.

### Requests forged from another site

A page on another site causes the victim's browser to send a request to yours, and the cookie goes with it.

This matters for cookie based login. A token your own code places in a header is not added automatically, though it must then be stored somewhere scripts can read, which is a different risk.

Use same site cookie settings, add a secret value that the other site cannot read, never change data on a read request and check the origin header.

**How it fails.** A "delete" action implemented as a simple link.

### Broken access control

Changing an identifier to reach another person's record. Calling an administrator endpoint because only the button was hidden. And mass assignment, where the client sends extra fields and you save them all.

```python
class UserUpdateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    bio: str | None = None
```

This input model accepts only two fields and rejects anything else, such as an administrator flag. Keep input models separate from database models.

**When to check.** On every request that names something, on the server.

### Server side request forgery

Your server fetches an address the user provides. The attacker gives an internal one, such as the cloud metadata service that hands out credentials, or a database port.

Best is to allow only known destinations. If any public address must be allowed, resolve the name and refuse private and local ranges, connect to the address you checked, refuse or recheck redirects and restrict outbound traffic at the network. On AWS, require the newer metadata protocol that needs a session token.

**How it fails.** Blocking the word "localhost" and nothing else. There are many other spellings of the same machine.

This applies directly to agents with a web fetching tool.

### Unsafe deserialisation

Loading a pickle from an untrusted source runs code of the sender's choice. The unsafe loader in some YAML libraries does too. Use JSON with a schema, or the safe loader.

### Validation, paths and files

Check type, length and range at the boundary. Define what is allowed, since listing what is forbidden always misses something. Reject rather than repair.

For file names, resolve the full path and confirm it is still inside the intended folder, or better, generate the name yourself. For uploads, limit size, check the content and not only the extension, store outside the web root and serve with a safe type. Validate redirect targets, or your site becomes a tool for fake login links.

A badly written pattern can take enormous time on a crafted input. Keep patterns simple and limit input length.

### Limits and enumeration

Rate limits defend login, reset and search against guessing and scraping. Return the same message and similar timing whether or not an account exists. Alert on sustained refusals.

### Security headers and cross origin rules

One header tells browsers to use only secure connections. The content security policy limits scripts and framing. Another stops browsers guessing file types. Sensitive responses should say they must not be stored.

Cross origin rules are often misunderstood. They let a browser page on one site read responses from another. They protect users in browsers, and do nothing against a script on a server. Echoing back any origin while allowing credentials removes the protection. Keep an exact list.

### Leaking information

Give clients a plain message and a trace identifier. Keep stack traces and queries in your logs. Do not expose documentation, metrics or debug pages publicly without protection.

### Dependencies

Pin versions with a lock file, scan dependencies and images in the build, check package names for lookalikes and rebuild images to pick up patches.

Pause here. Which of these would a firewall product fix? It may block some obvious injection patterns. It cannot know that user five should not see order nine.

### Designing so mistakes are harder

Fixing bugs one at a time does not last. Make the safe way the easy way. Use a query layer that parameterises by default. Use template engines that encode by default. Give every route an explicit input and output model, so extra fields are refused on the way in and private ones do not leak on the way out. Put outbound fetching of user addresses behind one function that everybody must use.

Then check automatically. Static analysis can flag raw query strings and unsafe loaders, and tests can try another user's identifiers. Review new endpoints with four questions: who may call this, which records may they touch, what input can they control and what does an error reveal?

### When something is found

Fix the instance, then search for the same pattern elsewhere, since it is rarely alone. Check logs for signs it was used. Rotate any secret that may have been exposed. Then add the test or rule that would have caught it, and write down what happened.

## In the real world

OWASP publishes lists of the most serious risks for web applications and for interfaces. The interface list from 2023 puts broken object level authorisation first and also includes broken authentication, unrestricted resource consumption and server side request forgery.

A newer attack follows the same logic. Text in a web page or document tells a language model to ignore its instructions and leak data. Treat model input and output as untrusted, and limit what its tools can do.

## Where people get confused

Validating input is not the same as preventing injection. A valid name may still contain an apostrophe, so you still need parameters. Hiding a button is not access control. And a secure connection only protects data on the way; it says nothing about whether the request itself is harmless.

## Questions to sit with

One. Are you safe from injection because you use an ORM?

Answer: For its normal queries, yes. Raw text, sort column names and custom fragments are still open.

Two. Why does a token in a header avoid forged requests but not script attacks?

Answer: The browser does not attach it on its own. A script in your page can read it if it is stored where scripts can.

Three. A user uploads "photo.jpg" that is really a web page.

Answer: Check content, serve with the correct type and no guessing, as a download or from a separate domain.

Four. Your preview feature fetches any link.

Answer: It is a route into your network. Restrict destinations, check resolved addresses and redirects and block outbound at the network.

Five. A profile update made someone an administrator.

Answer: Mass assignment. Accept only named fields.

Six. Is allowing every origin dangerous?

Answer: For public data without credentials it is fine. With credentials, browsers refuse the wildcard, and echoing the origin to get round that is dangerous.

Seven. An interviewer asks how you would find these in a codebase.

Answer: Search for raw queries, outbound fetches of user input, unsafe loaders and endpoints taking identifiers, then test with two accounts.

## Practice

Build and attack only your own local application.

**Task one, sixty minutes.** Write one FastAPI file with five planted flaws: a raw text query, mass assignment, a missing ownership check, an endpoint that fetches any address and a login with no limit. For each, write the request that abuses it, fix it and write a test that fails before and passes after. **Pass:** all five demonstrated, fixed and tested; ownership fixed by checking the owner; fetching fixed by allowing known destinations. **Fail:** a cosmetic fix such as blocking one word.

**Task two, fifteen minutes.** Read one service you know and list every place outside input enters. **Pass:** each has a stated check. **Fail:** you forget queues or model output.

**Task three, out loud, five minutes.** Explain forged requests against script attacks. **Pass:** you say whose trust each abuses. **Fail:** you mix them.

## Related docs

- [Authentication and authorisation](authn_authz.md)
- [Infrastructure security](infrastructure_security.md)
- [Rate limiting](../requests/rate_limiting.md)
- [Production readiness](../productionizing.md)

## Sources

- [OWASP API security top ten](https://api-security.owasp.org/editions/2023/en/0x11-t10/)
