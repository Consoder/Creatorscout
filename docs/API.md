# API

Every address starts with `/api`. Made from the code by `python -m tests.routes`. Running locally, try them at http://localhost:8000/api/docs.

*Role* is the lowest one allowed. Errors are `{"detail": "…"}` in plain words.

## People and sign-in

| | Address | Role | |
|---|---|---|---|
| GET | `/auth/demo` | anyone |  |
| POST | `/auth/demo` | anyone | Anyone who can change things gets a private copy of the demo, and keeps it while trying the other roles. |
| POST | `/auth/login` | anyone |  |
| POST | `/auth/logout` | anyone | Ends the session on the server too, so a copied cookie is worthless afterwards. |
| POST | `/auth/forgot` | anyone | Always the same answer, just as fast, so it doesn't tell a stranger who has an account. |
| POST | `/auth/reset` | anyone |  |
| POST | `/auth/password` | viewer | Other devices are signed out. |
| GET | `/auth/sessions` | viewer | Where this account is signed in. |
| DELETE | `/auth/sessions` | viewer | Signs out every other device. |
| DELETE | `/auth/sessions/{sid}` | viewer |  |
| POST | `/auth/two-step/start` | viewer | A key and a picture for an authenticator app. Nothing changes until a code from the app is confirmed. |
| POST | `/auth/two-step/confirm` | viewer | Turns it on, signs out other devices, and returns the spare codes once. |
| POST | `/auth/two-step/off` | viewer |  |
| POST | `/auth/demo/reset` | viewer | Throws away the visitor's copy of the demo and starts a fresh one in the same role. |
| GET | `/auth/me` | viewer |  |
| GET | `/users` | viewer |  |
| POST | `/users` | admin |  |
| PATCH | `/users/{uid}` | admin |  |
| POST | `/users/{uid}/reset-link` | admin | For someone who can't get email: an admin hands them the link. It is shown once and works once. |
| POST | `/users/{uid}/two-step/off` | admin | For someone who lost both the phone and the spare codes. They are signed out everywhere. |

## Writers

| | Address | Role | |
|---|---|---|---|
| GET | `/creators` | viewer |  |
| GET | `/creators/{cid}` | viewer |  |
| PATCH | `/creators/{cid}` | member | Corrections by a person, always with the source they checked. |
| POST | `/creators/{cid}/contact` | member | A person checked the address. Real letters only go to addresses confirmed here. |
| POST | `/creators/{cid}/stage` | member |  |
| POST | `/creators/{cid}/suppress` | member |  |
| POST | `/creators/enrich` | member |  |
| POST | `/creators/{cid}/translate` | viewer |  |
| GET | `/pipeline` | viewer |  |
| GET | `/duplicates` | viewer |  |
| POST | `/duplicates/{pid}/merge` | manager |  |
| POST | `/duplicates/{pid}/distinct` | member |  |

## Campaigns and jobs

| | Address | Role | |
|---|---|---|---|
| GET | `/campaigns` | viewer |  |
| POST | `/campaigns` | member |  |
| GET | `/campaigns/{cid}` | viewer |  |
| PUT | `/campaigns/{cid}` | member |  |
| POST | `/campaigns/{cid}/archive` | manager |  |
| POST | `/campaigns/{cid}/discover` | member |  |
| POST | `/campaigns/{cid}/enrich` | member |  |
| POST | `/campaigns/{cid}/import` | member |  |
| GET | `/jobs` | manager | The newest jobs in one state. Failed ones used up their tries and wait for a person. |
| POST | `/jobs/{jid}/retry` | member |  |
| GET | `/jobs/{jid}` | viewer |  |
| GET | `/sources` | viewer |  |

## Letters and replies

| | Address | Role | |
|---|---|---|---|
| GET | `/outreach/status` | viewer |  |
| GET | `/drafts` | viewer |  |
| POST | `/drafts` | member |  |
| PUT | `/drafts/{did}` | member |  |
| POST | `/drafts/{did}/approve` | manager |  |
| POST | `/drafts/{did}/reject` | manager |  |
| POST | `/drafts/{did}/send` | manager |  |
| POST | `/drafts/{did}/settle` | manager | For a letter that may or may not have gone out: a person looked, and says which. |
| POST | `/mail/reports` | anyone | Delivery reports from the mail service, proved by their signature. |
| POST | `/conversations/messages/{mid}/translate` | member |  |
| POST | `/drafts/{did}/translate` | member | English for a letter that has none, or whose English is from before the last edit. |
| GET | `/conversations` | viewer | The newest message of each conversation, newest first. |
| GET | `/conversations/{cid}` | viewer |  |
| POST | `/conversations/reply` | member |  |
| POST | `/conversations/messages/{mid}/category` | member |  |

## Communities

| | Address | Role | |
|---|---|---|---|
| GET | `/community/messages` | viewer |  |
| POST | `/community/import` | member |  |
| POST | `/community/ingest` | anyone | For the Discord bot. It belongs to the first team on this server. |
| POST | `/community/messages/{mid}/respond` | member |  |
| POST | `/community/messages/{mid}/resolve` | member |  |
| POST | `/community/memberships` | member |  |
| GET | `/community/engagement` | viewer |  |

## Home, numbers and settings

| | Address | Role | |
|---|---|---|---|
| GET | `/meta` | viewer |  |
| GET | `/home` | viewer | The four numbers on Home, counted in the database instead of sending every letter to be counted in the browser. |
| GET | `/analytics/overview` | viewer |  |
| GET | `/analytics/evaluation` | viewer | Did writers with a higher score really do better? Counted from real decisions and letters only. |
| GET | `/analytics/details` | viewer |  |
| GET | `/reports` | viewer |  |
| POST | `/reports` | member |  |
| POST | `/automation/run` | manager | Runs the daily automations now: follow-ups, unanswered alerts, retention and reports. |
| GET | `/tasks` | viewer |  |
| POST | `/tasks` | member |  |
| PATCH | `/tasks/{tid}` | member |  |
| GET | `/notifications` | viewer |  |
| POST | `/notifications/read` | member |  |
| GET | `/scoring` | viewer |  |
| PUT | `/scoring` | admin | Saves a new version and rescores. Old scores keep the version they were made with. |
| GET | `/integrations` | viewer |  |
| GET | `/audit` | manager |  |
| GET | `/status` | manager | Is anything stuck? Background jobs and letters of this workspace, by state. |
| GET | `/speed` | admin | How fast the whole site answered in the last day: the middle, the slowest 5% and the slowest 1%. |

## Helper

| | Address | Role | |
|---|---|---|---|
| POST | `/ask` | anyone | Open to everyone. Someone who is signed in also gets live numbers, from their own workspace only. Nothing about |
