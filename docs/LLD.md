# Low-level design

## 1. Data model

The main tables. All have `id` and `created_at`; small supporting tables are listed below the diagram.

```mermaid
erDiagram
  CAMPAIGN ||--o{ CAMPAIGN_CREATOR : has
  CREATOR ||--o{ CAMPAIGN_CREATOR : "found by"
  CREATOR ||--o{ CREATOR_SOURCE : "proved by"
  CREATOR ||--o{ CREATOR_WORK : wrote
  CREATOR ||--o{ CREATOR_SCORE : scored
  CREATOR ||--o{ PIPELINE_STAGE : moved
  CREATOR ||--o{ OUTREACH_DRAFT : "letter for"
  OUTREACH_DRAFT ||--o{ OUTREACH_EVENT : "sent as"
  CREATOR ||--o{ CONVERSATION : "talks in"
  USER ||--o{ AUDIT_LOG : did
  CREATOR {
    string name_key "indexed, for matching"
    string wikidata_id "unique"
    string openlibrary_id "unique"
    string stage "indexed"
    float fit_score "indexed"
    bool suppressed
    int merged_into_id "points to the record kept"
  }
  CREATOR_SOURCE {
    string field
    text value
    string url
  }
  PIPELINE_STAGE {
    string from_stage
    string to_stage
    bool simulated
  }
  OUTREACH_DRAFT {
    string status
    string language
    json evidence
    string generated_by "template or ai:model"
  }
```

| Supporting table | Holds |
|---|---|
| `scoring_configs` | Every version of the weights. One is active |
| `suppressions` | Opt-outs by email, catalogue id and name. Not linked to the author, so they outlive the record |
| `duplicate_pairs` | Lookalikes waiting for a person |
| `jobs` | Background work and its progress |
| `llm_calls` | Model, tokens, cost, time and error for each call |
| `community_messages`, `community_memberships` | Questions from communities |
| `engagement_tasks`, `notifications`, `reports` | Team to-dos, notices, saved reports |
| `organizations` | Workspaces. Every table above and below belongs to one, except the three that only count |
| `sessions`, `password_resets` | Who is signed in and open password links, each by a hash |
| `deliveries` | The outbox: every try to send a letter |
| `answers` | Answers kept for an hour for repeated requests |
| `rate_hits` | Shared request counts, keyed by a hash |
| `request_stats`, `error_groups` | How fast answers were, and what broke |
| `audit_logs` | Who did what, and when |

Rules the database itself guards: unique catalogue ids, one row for each author in a campaign, one row for each title of an author, one opt-out for each key, one message for each external id.

## 2. The stage of an author

```mermaid
stateDiagram-v2
  [*] --> discovered
  discovered --> researching
  researching --> qualified : Yes, I like them
  qualified --> approved : manager approves the letter
  approved --> contacted : letter sent
  contacted --> replied : reply recorded
  replied --> interested
  replied --> meeting
  interested --> meeting
  interested --> onboarding
  meeting --> onboarding
  onboarding --> onboarded
  onboarded --> active
  note right of contacted : approved, contacted and replied<br/>follow recorded events only
```

A few steps back are also allowed, and any stage can go to `rejected`. [`pipeline.move()`](../backend/app/pipeline.py) is the only function that writes `Creator.stage`. It checks the allowed moves, refuses system-only stages to people, refuses authors who opted out, and writes the event in the same transaction.

## 3. A letter

`pending → approved → sending → sent`, or `rejected`, or `failed`, or `unsure` when a person has to look.

Sending starts with a claim:

```sql
UPDATE outreach_drafts SET status = 'sending' WHERE id = :id AND status = 'approved'
```

In the same transaction the letter goes into the outbox (`deliveries`), before anything leaves the server. So a crash at any point leaves a row that says what was going on. If no row changed, someone else has it. Two clicks, two tabs or two servers can't send the same letter twice. For real email, counting today's letters and claiming happen behind one lock, so the daily limit holds too. Before the claim, `send()` checks for an opt-out, the author's stage and, for real email, a recorded address and the daily limit.

## 4. The score

Six parts, each between 0 and 1, times its weight:

| Part | Weight | Full marks when |
|---|---|---|
| Genre relevance | 25 | The main genre is one the campaign wants |
| Published writing experience | 20 | 15 or more works, one in the last 5 years |
| Serial storytelling potential | 20 | 3 or more works in series, 3 works inside 5 years, script work |
| Language and market fit | 15 | Country and language both match |
| Public professional presence | 10 | Website, encyclopedia page, public profiles |
| Data completeness | 10 | The facts needed to judge are present |

70 and above is high priority, 45 and above is medium. Saving new weights creates a new version and rescores everyone; each score keeps the version that made it.

## 5. Finding the same person twice

1. **Certain:** the same Wikidata or Open Library id, or the same import key. Records are joined. Blanks are filled, existing values are never overwritten, and all evidence is kept.
2. **Likely:** names at least 92% alike after removing accents and case, or the same website. A pair is saved for a person to decide. An index of name pieces finds the few candidates without comparing everyone ([how](PERFORMANCE.md#1-similar-names-without-comparing-everyone-pass-join)).
3. **Not the same:** two different ids in the same catalogue. Never flagged, however alike the names.

After a merge the dropped record stays as a pointer, so a later import still reaches the right author.

## 6. Language models

Everything goes through [`llm.generate()`](../backend/app/llm/provider.py):

1. No model set, or the daily cap reached: use the template.
2. Ask for JSON that matches a schema. Retry rate limits and server errors.
3. Check the reply against the schema. If it does not fit, use the template.
4. Log model, tokens, cost, time and error.
5. Return the text with `generated_by`, so the screen can say who wrote it.

Text from authors and replies is passed as data, and research claims must name the evidence row they rest on. Claims without valid evidence are dropped.

## 7. The helper bot

```mermaid
flowchart LR
  Q[Question] --> C[Clean: length, accents, Hindi letters]
  C --> I{Asks for the inside?}
  I -->|yes| N[One fixed refusal]
  I -->|no| K{Asks for a number, and is signed in?}
  K -->|yes| L[Count in their own workspace]
  K -->|no| V[Three votes: words, nearest known question, classifier]
  V --> S{Clear winner?}
  S -->|yes| A[Written answer]
  S -->|no| D[Offer up to three choices]
```

The model turns a sentence into numbers on our own server. It can't write. `python -m app.teach` learns from [help.txt](../backend/app/help.txt); run it after editing that file.

**Live numbers** ([counts.py](../backend/app/counts.py)). A question becomes a `Wish`: a thing (writers, letters, tasks…), a step, a country, a genre, a period. Each can only be a value from a fixed list, and spelling is mended toward those lists. What the lists can't express is answered with "I can't count that", and a word it does not know is admitted in the answer. The words of the question never become part of a query, except a full name, which is looked up as a bound value. The counts come from the functions behind the screens.

## 8. A request from the outside in

| Step | File | Stops |
|---|---|---|
| 1. Guard | `guard.py` | Cross-site writes (403), bodies over 5.5 MB (413), error details (500 with an id) |
| 2. Waiting line | `guard.Bulkhead` | The 201st request in line (503). Eight are served at a time |
| 3. Rate limit | `security.rate_limit` | Too many tries (429) |
| 4. Repeats | `once.py` | Work already done for this `Idempotency-Key`: the first answer is sent again |
| 5. Session | `security.current_user` | Missing, expired or switched-off accounts (401) |
| 6. Role | `security.require` | Too little permission (403) |
| 7. Input | `schemas.py` | Wrong shape or size (422) |
| 8. Service | `services/*` | Broken product rules (409) |

### Rate limit

All copies count together in PostgreSQL with one statement:

```sql
INSERT INTO rate_hits (key, slot, count) VALUES (:hash, :slot, 1)
ON CONFLICT (key, slot) DO UPDATE SET count = rate_hits.count + 1 RETURNING count
```

Reading and adding happen together, so copies can't both see the old number. The part of the last slot that is still inside the window is added (a sliding window counter), so a burst across the edge of two slots can't get twice the limit.

## 9. The web app

- **Data:** `useApi` wraps SWR. `useAct` runs a change, shows the result, and turns server messages into plain sentences.
- **Roles:** `useMe().can(role)` hides what a role can't do. `components/roles.tsx` holds each role's name, colour, face and Home.
- **The tour** (`components/guide.tsx`): four stops. Each waits until its screen has loaded, lights it up and moves a drawn hand over the real buttons. The hand only points, except for two filter buttons that change nothing but the visitor's own view. It pauses when someone touches the page, honours reduced motion, and plays once in each browser.
- **Accessibility:** axe runs on the main screens in the browser tests.
