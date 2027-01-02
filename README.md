# CreatorScout

**Find fiction writers, check who they are, write to them politely, and keep every reply in one place.**

[**Open the live demo**](https://creatorscout-ai.vercel.app) · [System design (HLD)](docs/HLD.md) · [Low-level design (LLD)](docs/LLD.md) · [Performance](docs/PERFORMANCE.md) · [Security](SECURITY.md) · [Running it in production](docs/OPERATIONS.md) · [API](docs/API.md)

![The landing page](docs/images/landing.png)

No account is needed. Press **Sign in**, pick one of four roles, and a short tour plays by itself. Each page has an **i** that says why it is there, and the book in the corner answers questions such as "how many writers are approved?".

---

## What problem does it solve?

Apps that publish stories need people who write them. Finding those people by hand means opening hundreds of web pages, copying names into a spreadsheet, guessing who is a good match, writing the same letter again and again, and losing track of who answered.

CreatorScout turns that into four jobs:

| | Job | What happens |
|---|---|---|
| 1 | **Find** | Pick a story type and a country. It searches public catalogues (Wikidata, Open Library) for living authors. |
| 2 | **Choose** | One writer at a time, best match first. Say yes or skip. |
| 3 | **Send** | The letter is already written, in the writer's language, about their own book. A manager reads it and says yes. |
| 4 | **Read** | See who answered and what they want. Write back. |

![The tour playing on the Choose screen](docs/images/tour.png)

## Four roles, four different Homes

| Role | Sees first | May do |
|---|---|---|
| Guest | All four jobs, to look at | Read everything except contact details |
| Member | Find and Choose | Research writers and prepare letters |
| Manager | Send and Read | Also approve and send letters, merge duplicates, read the history |
| Admin | Scoring, People, Numbers, History | Also change scoring and people |

The screen only *shows* the difference. The server *enforces* it on every request ([how](SECURITY.md#who-may-do-what)).

![Home for a manager](docs/images/home-manager.png)

![On a phone: landing page, a member's Home, an admin's Home, and the tour](docs/images/phone.png)

## What is real and what is made up

- Author records and books come from real public catalogues, and every fact keeps the link it came from.
- **Real authors are only researched. None has ever been contacted.**
- Every sent letter and every reply in the demo belongs to an invented author and is marked *Fictional* or *Simulated*.
- No number on any screen is typed in by hand. Each is counted from stored events.

## Tech stack

| Layer | Used | Why |
|---|---|---|
| Web | Next.js 16, React 19, TypeScript, Astryx components, SWR | Server-rendered landing page, typed client, small cached requests |
| API | Python 3.13, FastAPI, Pydantic | Typed input checking on every endpoint |
| Data | PostgreSQL 16+, SQLAlchemy 2, Alembic | Constraints and atomic updates do the work that application locks would otherwise do |
| Jobs | One job runner with three modes: thread, Celery + Redis, or after the response | The same code runs on a laptop, on servers and on serverless |
| Language models | OpenRouter **free models only**, or Anthropic, or none | Optional. Templates and rules take over, so the product works without any model |
| Helper bot | multilingual-e5-small (ONNX) and a small classifier, on our own server | Understands English and Hinglish, costs nothing, and can only say answers a person wrote, or count what is on the screen |
| Tests | pytest, Vitest, Playwright, axe | Rules, whole flows and accessibility |
| Hosting | Vercel (two services behind one address), Neon PostgreSQL | One address, so the sign-in cookie stays first-party |

## The system in one picture

```mermaid
flowchart LR
  U[Visitor's browser] -->|HTTPS| E[Vercel edge]
  E -->|pages| W[Next.js web]
  E -->|/api| G[Guard: id, log, size, same-site]
  subgraph API [FastAPI service]
    G --> R[Routers: role check, input check, rate limit]
    R --> S[Services: rules of the product]
    S --> J[Job runner]
    R --> H[Helper bot, runs locally]
  end
  S --> DB[(PostgreSQL)]
  J --> DB
  J --> C[Wikidata, Open Library, Google Books]
  J -.optional.-> L[Free language model]
```

The full story is in [docs/HLD.md](docs/HLD.md).

## Decisions worth a look

- **The score is arithmetic, not AI.** Six weighted parts add up to 100, and each says why. The same author always gets the same number. ([scoring.py](backend/app/scoring.py))
- **A person approves every letter.** `sent` can only follow `approved`, and only a manager can approve. The database claims a letter before it goes out, so two clicks can't send it twice. ([outreach.py](backend/app/services/outreach.py))
- **Each team is alone.** Every row belongs to a workspace, and a query that forgets to say which one fails instead of showing another team's data. Whoever changes something in the demo gets a private copy. ([db.py](backend/app/db.py), [workspace.py](backend/app/workspace.py))
- **A crash loses no letter and doubles none.** Letters go through an outbox. When it is unclear whether one left, a person is asked instead of a second one being sent. ([post.py](backend/app/services/post.py))
- **"Stop writing to me" is permanent.** Opt-outs live in their own table and survive deletion and re-import.
- **It says how sure it is.** Each fact is marked sure, quite sure, not sure or not known, with the reason. The score is checked against real outcomes, and says so when there are too few. ([confidence.py](backend/app/confidence.py), [evaluation.py](backend/app/services/evaluation.py))
- **The stage can't be faked.** One module changes a writer's stage, every change is a stored event, and *contacted* or *replied* can't be set by hand. ([pipeline.py](backend/app/pipeline.py))
- **The bot can't leak.** It says only answers that a person wrote, or a number it counted. To count, it turns a question into choices from fixed lists. It has no code for passwords, settings, addresses or the text of letters, and it reads only the workspace of the person who is signed in. ([helper.py](backend/app/helper.py), [counts.py](backend/app/counts.py))

## Speed, measured

The slow parts were found by timing a made-up library of 20,000 writers and 100,000 books.

| | Before | After | How |
|---|---:|---:|---|
| Numbers screen | 7.4 s | 0.7 s | One pass in SQL and a small cube |
| Overview | 3.3 s | 0.2 s | Histogram with a running total |
| Scoring 300 writers | 1,800 queries | 148 queries | Loading in sets |
| Finding lookalike names | Compares everyone | Compares under 2% | Pass-Join, an exact search on name pieces |
| 80 people at once | 28 failures | 0 failures | A waiting line sized to the database |

The algorithms, the proofs by test and the limits are in [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

Kept cheap by design: free catalogues with polite gaps, free models only with a daily cap, and a template whenever a model fails.

## Run it on your computer

You need Python 3.13, Node 22 and Docker.

```bash
git clone https://github.com/Consoder/Creatorscout.git
cd Creatorscout
docker compose up -d db redis

# API
cd backend
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements-more.txt
cp .env.example .env
python -m app.teach fetch            # about 135 MB, for the helper bot; optional
alembic upgrade head
python -m app.seed                   # demo data
uvicorn app.main:app --port 8000

# Web, in a second terminal
cd frontend
npm ci
npm run dev                          # http://localhost:3000
```

Every setting is explained in [backend/.env.example](backend/.env.example). Nothing in it is required to start.

## Tests

```bash
cd backend  && pytest                # 290 tests, on databases of their own
cd frontend && npm test              # 20 unit tests
cd frontend && npm run e2e           # 77 browser tests, with accessibility checks
```

The helper bot is measured on questions it was never taught: of 224, it answers 84% correctly straight away and reaches the right answer in 96% once its "do you mean…" choices are counted. GitHub Actions runs the same tests on every push.

## Where things are

```
backend/app
  guard.py        the outermost layer: request id, log line, size limit, same-site check
  security.py     roles, rate limits, audit log
  accounts.py     sessions, password links, two-step codes
  db.py           keeps workspaces apart, time limits
  once.py         a repeated request is done once
  breaker.py      leaves a service that is down alone
  cache.py        optional Redis cache
  watch.py        speed and errors
  trace.py        OpenTelemetry
  backup.py       make, test and restore backups
  routers/        HTTP only: check the role, check the input, call a service
  services/       the rules of the product
  discovery/      one file for each public source
  llm/            every model call goes through one function
  pipeline.py     the only code that may change a writer's stage
  scoring.py      the score
  helper.py       the bot, with its answers in help.txt
  counts.py       the bot's live numbers
frontend
  app/            one folder for each screen
  components/     shared parts, such as the tour (guide.tsx) and the bot (ask.tsx)
  e2e/            browser tests
scripts/          deploy, look, and go back if it is broken
docs/             HLD, LLD, performance, operations, API, pilot plan
```

## What has been checked, and how

Everything in this table has a test that runs on every push, unless it says otherwise.

| Claim | How it is checked |
|---|---|
| Teams can't see each other | Every list is read before and after another team moves in, and every address with an id is tried from outside |
| A letter is sent once | Eight clicks at the same moment; a server stopped at each step |
| Two servers act as one | Two real API processes on one database share sessions, limits and repeated requests |
| The bot tells no secrets | Attack questions, alone and glued to real ones, asked by a signed-in admin. No writes reach the database |
| The bot's numbers are the screen's numbers | Each is compared with the Analytics page and with the list its link opens |
| Backups can be restored | Each test run makes one, restores it into a spare database and compares every table |
| A broken release goes back by itself | The deploy script runs against a pretend host, not yet against the live one |
| Pages are usable by everyone | axe, keyboard checks, phone and laptop sizes |
| Pages don't jump while loading | Layout shift is measured on twelve pages, on both sizes, and must stay under 0.1 |

## Known limits

- **Not used for real yet:** sending through SMTP or Resend, delivery reports, the Discord bot, Google Books, and the Celery worker. Their code is tested against stand-ins only.
- **Needs switching on:** the Redis cache, OpenTelemetry, the metrics address, and the nightly backup, which waits for two repository secrets.
- No outside reviewer has tested the security, and no real team has used this yet. [The plan for a first pilot](docs/PILOT.md) says what would be measured.
- On Vercel the daily clean-up is started by hand from Settings.
- Without a language model key, letters come from templates and translating new text is off.
- A load balancer has not been tried. Two servers side by side have.

This is an independent portfolio project by [Consoder](https://github.com/Consoder). It is not connected with any company or any author it lists.
