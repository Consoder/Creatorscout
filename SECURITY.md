# Security

## Who may do what

Checked on the server for every request, in one place ([`security.py`](backend/app/security.py)). Hiding a button is never the protection.

| | Guest | Member | Manager | Admin |
|---|:-:|:-:|:-:|:-:|
| Look at writers, letters, numbers | ✓ | ✓ | ✓ | ✓ |
| See contact details | – | ✓ | ✓ | ✓ |
| Search for writers, prepare letters, record replies and opt-outs | – | ✓ | ✓ | ✓ |
| Approve and send letters, merge duplicates, read the history | – | – | ✓ | ✓ |
| Change scoring and people | – | – | – | ✓ |

The demo's shared accounts can't change people, so one visitor can't lock out another.

## What is guarded, and how

| Risk | Guard |
|---|---|
| Stolen passwords | Argon2 hashes. Sign-in does equal work for unknown names, so it doesn't reveal who has an account |
| Stolen sessions | Signed cookie: `HttpOnly`, `SameSite=Lax`, `Secure` in production, 12 hours. Switched-off accounts stop at once |
| Guessing | 10 sign-in tries a minute, counted across all copies of the API |
| Another site acting for a visitor | `SameSite` cookie, and writes marked cross-site by the browser are refused |
| Injected scripts | React escapes all text. The content security policy loads from our own address only, plus book covers |
| SQL injection | Every query has bound parameters |
| The server fetching an inside address (SSRF) | A writer's website is checked at each redirect; private addresses are refused, and pages are cut at 600 KB |
| Huge requests | 5.5 MB for a body, 5 MB and 2,000 rows for an import file, and a cap on waiting requests |
| Leaks through errors | Visitors get a short id. Details stay in the log |
| Leaks through logs | No queries, bodies, cookies or addresses are logged |
| Text that tries to command the model | Outside text is passed as data, answers must fit a schema, and a person approves every letter |
| The bot giving away secrets | It picks written answers, or counts a few fixed things in the asker's own workspace. Questions are never run, stored or repeated. Signed-out visitors get no numbers |
| A weak secret | Production refuses to start with the development secret or one under 32 characters |

API docs are switched off in production.

## Personal data

- Only public, professional facts are stored, each with its source.
- Contact details of writers we never wrote to are deleted after 180 days without progress.
- An opt-out removes the writer from all outreach and survives deletion.
- The public demo holds no real contact details.

## Known gaps

- `script-src` allows inline scripts, because Next.js puts small ones in the page.
- There is no password reset and no second factor.
- Signing out clears the cookie; a copied token works until it expires.
- This has been tested by its author, not by an outside security reviewer.

## Reporting a problem

Please use **Security → Report a vulnerability** on GitHub, if it is enabled, rather than a public issue.
