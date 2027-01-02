# Finding and fixing bottlenecks

The demo has 240 writers. To find out what would break first, `backend/tests/bench.py` builds a made-up library of **20,000 writers, 100,000 books and 62,000 events** and times every list and every count. Each change below started from a measurement.

Measured on one 4-core laptop that also ran PostgreSQL in Docker, so read the ratios and not the absolute times. Repeat runs vary by roughly 50%; small differences mean nothing.

These times were taken before workspaces, the outbox and sessions were added, and have not been taken again since. The tests that count queries do run on every push.

## Before and after

| What | Before | After | What fixed it |
|---|---:|---:|---|
| Numbers: details | 7,435 ms | 691 ms | One pass in SQL, then sums of a small cube |
| Overview | 3,334 ms | 187 ms | Histogram and running total |
| Board | 957 ms | 88 ms | Top 40 of each stage, read from an index |
| Replies list | 557 ms, 2,441 KB | 200 ms, 191 KB | A limit of 300 |
| Scoring 300 writers | 4,938 ms, 1,800 queries | 771 ms, 148 queries | Loading in sets |
| Search in names and titles | 155 ms | 57 ms | Trigram indexes, one for each way in |
| Saving one new writer | 106 ms | 54 ms | Pass-Join index for similar names |
| Campaigns | 18 queries | 4 queries | One grouped query |
| Home screen | 4 calls, every open letter and reply | 1 call, under 1 KB | Counting in the database |
| 80 people at once | 28 of 98 requests failed, median 31 s | 0 of 231 failed, median 4.1 s | A waiting line matched to the connections |

Pages that were already quick, such as the first page of writers, did not change.

## 1. Similar names without comparing everyone: Pass-Join

**Problem.** Every new writer was compared with every saved writer. Importing *n* writers costs *n²* comparisons, so twice the library means four times the work.

**Idea.** Two names count as similar at 92% or more, which means that for given lengths at most *k* letters may be added or removed. Cut a name into *k + 1* pieces. Each change can spoil only one piece, so at least one piece survives whole in any true match. That is the pigeonhole principle, and it makes the search exact: nothing can be missed.

```
margarethe lindqvist  →  "20:0:mar" "20:1:gar" "20:2:eth" ...   stored, GIN index
margarete lindqvist   →  asks the index only for pieces a match must contain
```

A surviving piece can't have moved far either. If it moved *s* places and the lengths differ by *d*, then |s| + |d − s| ≤ k. Adding that bound cut the lookups for a 23-letter name from 174 to 55. That mattered more than expected: with 174, PostgreSQL judged the index not worth it and read the whole table.

**Proof by test.** [`test_similar.py`](../backend/tests/test_similar.py) makes 40,000 random pairs, more than 10,000 of them true matches, and requires every match to be found. Among 2,000 random names, fewer than 2% are ever compared. Code: [`similar.py`](../backend/app/similar.py).

## 2. The funnel: histogram and suffix sum

**Problem.** Opening Home loaded every writer and every event into Python.

**Now.** The database finds the furthest stage of each writer and returns only how many writers share each one: a few dozen rows at most, whatever the library size. "Reached at least this stage" is a running total from the far end, so all ten stages come from one walk. Simulated progress uses a difference array: add one where a simulated stretch ends, subtract one where the real part ends, then the same running total.

The country, genre and source tables work alike: one pass builds a small cube, and the three tables are sums of it. Medians use `percentile_cont`, and time between steps uses a window function.

**Check.** The answers of the old and new code were compared field by field on both libraries. One average differed by 0.1: floating-point rounding, now replaced by exact decimals.

## 3. Search that can use an index

`name LIKE … OR id IN (titles LIKE …)` spans two tables, and no index can serve an OR like that. Three separate searches joined by `UNION` can each use a trigram index. Three letters or more are needed for it to help.

## 4. A busy minute used to lock the server

**Problem.** With 80 people, requests hung for 30 seconds and then failed. Each request held a database connection while waiting for a worker thread, and every worker thread was waiting for a connection.

**Now.** A *bulkhead* ([`guard.py`](../backend/app/guard.py)) admits 8 requests at a time, no more than the pool can serve. The rest wait in a line that costs almost nothing. When 200 are waiting, the next one gets a quick "busy, try again" (503 with `Retry-After`), so the server can recover.

What remains is processor time: one Python process served 24 to 29 requests a second on the large library. More processes or more copies raise that.

## 5. Races found by pressing at the same moment

[`test_together.py`](../backend/tests/test_together.py) starts callers together on separate connections.

| Race | Answer |
|---|---|
| Two clicks send one letter twice | Already safe: one atomic `UPDATE … WHERE status = 'approved'` |
| A job is delivered twice | Already safe: the same kind of claim |
| Two clicks start the same job twice | Look and add are one step, behind a PostgreSQL advisory lock |
| Many senders pass the daily email limit | Lock, and count sent letters and letters on their way in **one** statement. The first fix used two statements, and the test caught a letter slipping between them |
| A burst across two minutes gets twice the limit | A sliding window counter: the part of the last minute still in the window counts too |

## 6. A bug the clock uncovered

Scores include "a book in the last five years". When 2026 became 2027 during this work, four saved scores were out of date and nothing would have refreshed them. The daily job now rescores everyone, 1,000 at a time.

## 7. Saved numbers that are never old

With `CACHE_URL` set, the three heavy number pages are kept in Redis for a minute. Each workspace has a version number that is part of every key. Saving anything raises it, so the next look finds nothing under the new number and counts afresh. Without Redis, or when it is down, the numbers are worked out as before.

## 8. Knowing how fast it is

Each server sorts its answer times into buckets that are 25% wider one after the other, and adds them to a shared table every 15 seconds. That gives p50, p95 and p99 for each route at most one bucket off, however many servers there are. Admins see them in Settings; `/api/metrics` offers them to Prometheus.

## Keeping it fast

[`test_scale.py`](../backend/tests/test_scale.py) opens eleven pages with 3 writers and again with 15, and fails if the number of queries grows.

```bash
cd backend
python -m tests.bench build 20000     # a separate database; about ten minutes
python -m tests.bench run out.json    # about a minute
```

## Known and left alone

- Far pages of a list use `OFFSET`, which slows with depth. People filter rather than open page 300.
- Filtering by genre reads the whole table: about 60 ms at 20,000 writers.
- The live demo runs on a free plan that sleeps. The first visit after a quiet spell waits for it to wake, and no algorithm here changes that.
