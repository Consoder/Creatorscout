# High-level design

What the system must do, the parts it is made of, and why they are arranged this way. For tables, state machines and algorithms see the [low-level design](LLD.md).

## 1. What it must do

**Functions**

1. Find living fiction authors in public catalogues by country, language and genre.
2. Merge records that are the same person, and ask a human when it is not certain.
3. Score each author against a campaign and explain the score.
4. Draft a letter in the author's language, and send it only after a manager approves.
5. Record replies, sort them, and suggest the next step.
6. Respect opt-outs for good.
7. Show where authors drop out, from stored events.

**Qualities, in order of importance**

| Quality | Target | How it is met |
|---|---|---|
| Nobody is contacted by accident | Never | Approval rule in the service layer, atomic claim, simulated mode by default |
| Every fact can be traced | All of them | `creator_sources` stores field, value and URL for each fact |
| Works without AI | Fully | Every model call has a written fallback |
| Works without paid services | Yes | Free catalogues, free models, free hosting plans |
| Simple to use | A first-time visitor finishes a job alone | Four jobs, one question on each screen, a tour that plays itself |

**Left out on purpose:** automatic sending, scraping sites that don't allow it, guessing private contact details.

## 2. The parts

```mermaid
flowchart TB
  B[Browser]
  subgraph Vercel
    E[Edge: TLS and routing]
    W[web service: Next.js]
    A[api service: FastAPI]
  end
  N[(Neon PostgreSQL)]
  X[Public catalogues]
  M[Language model, optional]
  B --> E
  E -->|everything else| W
  E -->|/api/*| A
  A --> N
  A --> X
  A -.-> M
```

| Part | Job | Keeps state? |
|---|---|---|
| **web** | Pages and interaction. Holds no secrets and never talks to the database | No |
| **api** | Every rule, every permission, every write | No, so copies can be added freely. A test runs two side by side |
| **PostgreSQL** | The only source of truth, including jobs and shared rate limits | Yes |
| **Helper model** | A file shipped with the API. Questions never leave the server | No |

Inside the API, calls go one way:

```
guard → router → service → model (database)
                    ↘ discovery / llm (outside world)
```

A router never holds a product rule, and a service never knows about HTTP. That is why the tests can exercise the rules without a web server.

## 3. Following one author through the system

```mermaid
sequenceDiagram
  actor Me as Member
  actor Ma as Manager
  participant API
  participant Job as Job runner
  participant Cat as Catalogues
  participant DB as PostgreSQL
  Me->>API: Find science fiction in France
  API->>DB: save a job
  API-->>Me: 202, job id
  API->>Job: run
  Job->>Cat: search, one request at a time
  Job->>DB: authors, works, one source row for each fact
  Job->>DB: score with the active weights
  Me->>API: Yes, I like this writer
  API->>DB: stage becomes qualified
  Job->>DB: save a draft letter
  Ma->>API: Yes, it is good
  API->>DB: draft approved
  Ma->>API: Send
  API->>DB: claim: approved to sending, for one caller only
  API->>DB: sent (simulated), stage becomes contacted
```

## 4. One job runner, three ways to run

Finding and researching authors takes longer than a web request should. Every such task is a row in `jobs`, so progress is visible and nothing is lost silently. `TASK_MODE` decides who runs it:

| Mode | Runs in | Good for |
|---|---|---|
| `thread` | A thread in the API process | A laptop or one server |
| `celery` | Workers, through Redis | Several servers and heavy use |
| `request` | The same request, after its answer has been sent | Serverless hosts that stop the process between requests |

A job is claimed with one atomic update, so a message delivered twice does no harm. The one who claims it holds a lease and renews it while working. If the process dies, the lease runs out and another takes over, and a late finisher can't overwrite the new result. Errors that may pass are tried again with growing waits; after the last try the job waits for a person in Settings.

## 5. When something fails

| Failure | What the user sees | What happens |
|---|---|---|
| A catalogue is down | Results from the others, with the failed one named | 3 tries with growing waits. After 5 failures in a row nobody asks it for 30 seconds (a circuit breaker) |
| The browser loses the connection | Nothing | It sends the request again with the same `Idempotency-Key`, and the work is done once |
| The mail service does not answer | "Did this letter arrive?" | The letter is not sent again until a person has looked |
| The cache is down | Nothing | Numbers are worked out again |
| A new release is broken | The old version returns | `scripts/deploy.mjs` looks at the site and rolls back |
| The language model fails or its daily cap is reached | A template letter, labelled as a template | The call is logged with its error |
| One author breaks research | The rest finish | That author is marked failed, with the reason |
| The API restarts during a job | The job goes on a little later | Its lease runs out and it is picked up again |
| A bug | A calm message with a short id | The full error is in the log under that id |
| The database is down | `/api/health` fails | A monitor can raise an alarm |

## 6. Growing

The demo holds 240 writers. The same code was measured with 20,000 writers and 100,000 books, and the slow parts were rebuilt: [what was slow and which algorithm fixed it](PERFORMANCE.md).

What would come next:

| When | First limit | Change |
|---|---|---|
| Many people at once | One Python process: 24 to 29 requests a second on the large library | More processes or copies. The API keeps no state, so nothing else changes |
| Hundreds of thousands of writers | The funnel still reads every event | A summary table kept up to date with each stage change |
| Many searches at once | The gaps kept for public catalogues | `TASK_MODE=celery` with one queue for each source |
| Very deep lists | `OFFSET` | Continue from the last row seen |

## 7. Choices, and what they cost

| Chosen | Instead of | Because | Price paid |
|---|---|---|---|
| One API | Microservices | One small team, and rules that share transactions | Parts can't be scaled separately |
| PostgreSQL for shared rate limits and locks | Redis | One thing fewer to run on a free host | One short write for each limited request |
| Arithmetic score | A learned model | It can be explained and argued with, and there is no honest training data | Weights are chosen by a person |
| Written bot answers and fixed counts | A chat model | It can't leak, invent or be talked round | It knows only what was written, and counts only what it was taught to count |
| Sessions in the database | Signed tokens | They can be ended at once | One more look in the database for each request |
| Simulated sending by default | Real email | A demo must never write to a real person | The email path has not been used live |
