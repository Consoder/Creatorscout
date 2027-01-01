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
| `EMAIL_MODE` | `simulated` until you really mean to write to people |

## Releasing

1. CI is green.
2. Run `alembic upgrade head` against the **direct** database address, before the new code goes out. Migrations so far only add things, so the old code keeps working meanwhile.
3. `vercel deploy --prod`
4. Check `/api/health`, sign in as each role, and look for `"status": 500` in the log.

**Going back:** `vercel rollback`. The database can stay as it is.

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
| Failed rows in `jobs` | The reason is in `error`, and managers get a notice |

## When something is wrong

| Problem | Do |
|---|---|
| A letter stuck on `sending` | The server stopped halfway. Check the mail provider first, then set it to `sent` or `approved` by hand. It is never resent by itself, because it may have gone out |
| A public catalogue refuses requests | Wait. The job names the source, and running it again is safe |
| The secret leaked | Change `SECRET_KEY` and deploy. Everyone is signed out |
| Bad data after an import | Merge or reject. Every change is in the history |

## Backups

Neon keeps a short restore history on the free plan. For anything that matters, schedule `pg_dump` and practise restoring it.
