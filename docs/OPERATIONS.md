# Running it in production

## The live setup

One Vercel project serves both parts from one address ([vercel.json](../vercel.json)): `/api/*` goes to FastAPI and the rest to Next.js. Data lives in Neon PostgreSQL. Jobs run after the response (`TASK_MODE=request`).

## Settings that matter

All are explained in [backend/.env.example](../backend/.env.example).

| Setting | Production value |
|---|---|
| `ENVIRONMENT` | `production`: secure cookies, strong secret required, API docs off |
| `SECRET_KEY` | 32 or more random characters |
| `DATABASE_URL` | The pooled address |
| `TASK_MODE` | `request` on serverless, `celery` with workers, `thread` on one server |
| `EMAIL_MODE` | `simulated` until you really mean to write to people. `resend` also prevents doubles and reports deliveries |
| `PUBLIC_URL` | The address people open. Password links point there |
| `MFA_REQUIRED` | `true` once every manager and admin has a phone set up |
| `CACHE_URL`, `METRICS_TOKEN`, `OTEL_EXPORTER_OTLP_ENDPOINT` | Optional: cache, metrics page, tracing |

## Releasing

1. CI is green.
2. Run `alembic upgrade head` against the **direct** database address, before the new code goes out.
3. `VERCEL_SCOPE=your-team node scripts/deploy.mjs https://your-site` deploys, looks at four pages, and runs `vercel rollback` if one is broken.
4. Sign in as each role.

**The move to workspaces and sessions** (everything after `d52e8a13bc06`) is special: the old code can read the new tables but can't add rows to them, so deploy right after migrating. Everyone has to sign in once more.

**Going back by hand:** `vercel rollback`. This returns the code, not the database. Code from before workspaces can't save on the new database; to go back that far, also run `alembic downgrade d52e8a13bc06`, which drops sessions, outbox rows and every workspace but the first.

## Watching it

Every request writes one line:

```json
{"id": "9f2c…", "method": "GET", "path": "/api/home", "status": 200, "ms": 41}
```

| Look for | It means |
|---|---|
| `status` 500 | A bug. The same `id` has the full error. It starts with the code shown to the visitor |
| `status` 503 | The waiting line is full. Add copies |
| `status` 429 | Someone is trying too often |
| Rising `ms` | Run the benchmark in [PERFORMANCE.md](PERFORMANCE.md) |
| Failed jobs | Settings, Integrations shows the reason and a **Try again** button |

`python -m app.watch` prints speed, errors, and stuck jobs and letters in a terminal. `GET /api/metrics` with `Authorization: Bearer $METRICS_TOKEN` gives the same to Prometheus. With `OTEL_EXPORTER_OTLP_ENDPOINT` set, each request, job and outside call is traced.

## When something is wrong

| Problem | Do |
|---|---|
| A letter under **To check** | The mail service never said whether it took it. Look in its list of sent mail and press Yes or No in Outreach. It is never resent by itself |
| A public catalogue refuses requests | Wait. The job names the source, and running it again is safe |
| Someone lost their phone | A spare code, or an admin turns off two-step sign-in for them: `POST /api/users/{id}/two-step/off` |
| Someone can't get the password email | An admin makes a link: `POST /api/users/{id}/reset-link` |
| The secret leaked | Change `SECRET_KEY` and empty the `sessions` table. Two-step secrets become unreadable, so people use a spare code or an admin turns it off |
| Bad data after an import | Merge or reject. Every change is in the history |

## Backups

```bash
cd backend
python -m app.backup make backups/             # one file, and a list of what must be in it
python -m app.backup drill backups/x.dump      # restores it into a spare database, compares every table, drops it
python -m app.backup restore backups/x.dump postgresql://…/a_new_empty_database
```

They need `pg_dump` and `pg_restore` of the database's version or newer; `PG_TOOLS="docker exec -i container"` can stand in front. With `BACKUP_KEY` set, files are encrypted. `restore` refuses a database that is not empty.

**Every night:** [backup.yml](../.github/workflows/backup.yml) does the first two steps and keeps the file for 30 days. It does nothing until the repository has the secrets `BACKUP_DATABASE_URL` (direct address) and `BACKUP_KEY`. Keep that key somewhere else too: nothing opens the backups without it. This workflow has not run against the live database yet.
