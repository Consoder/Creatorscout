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

Demo accounts can't change people, passwords or sessions. A visitor who changes anything else does so in a private copy.

## What is guarded, and how

| Risk | Guard |
|---|---|
| Stolen passwords | Argon2id hashes. Sign-in does equal work for unknown names, so it doesn't reveal who has an account. Two-step sign-in with a phone is available to everyone, and `MFA_REQUIRED` demands it from managers and admins |
| Forgotten passwords | A link that works once, for 30 minutes. The answer is the same whether or not the account exists. The secret part stays out of server logs |
| Stolen sessions | The cookie holds a random key and the server stores only its hash. `HttpOnly`, `SameSite=Lax`, `Secure` in production, 12 hours. Signing out, a new password or a switched-off account ends it on the server at once. Each person sees their devices and can sign them out |
| One team seeing another | Every query is limited to one workspace in a single place. One that forgets fails |
| Guessing | 10 sign-in tries a minute for each address and 8 codes in 15 minutes for each person, counted across all copies of the API |
| Another site acting for a visitor | `SameSite` cookie, and writes marked cross-site by the browser are refused |
| Injected scripts | React escapes all text. Only scripts that carry a random word made for that visit may run, and pages load from our own address only |
| SQL injection | Every query has bound parameters |
| The server fetching an inside address (SSRF) | A writer's website is checked at each redirect; private addresses are refused, and pages are cut at 600 KB |
| Huge requests | 5.5 MB for a body, 5 MB and 2,000 rows for an import file, and a cap on waiting requests |
| Leaks through errors | Visitors get a short id. Details stay in the log |
| Leaks through logs | No queries, bodies, cookies or addresses are logged. Errors are counted by kind and place, without their message. Traces leave out search words |
| Leaks through backups | Encrypted when `BACKUP_KEY` is set, which the nightly job requires |
| A forged delivery report | Its signature is checked |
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

- Styles may still be written inline (`style-src 'unsafe-inline'`), because React sets sizes and positions that way. Scripts may not.
- Changing `SECRET_KEY` also makes stored two-step secrets unreadable. Spare codes still work.
- This has been tested by its author and by automatic tools, not by an outside security reviewer.

## Reporting a problem

Please use **Security → Report a vulnerability** on GitHub, if it is enabled, rather than a public issue.
