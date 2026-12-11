# jobs-analyzer-api

[![CI](https://github.com/natanbtaques/jobs-analyzer-api/actions/workflows/ci.yml/badge.svg)](https://github.com/natanbtaques/jobs-analyzer-api/actions/workflows/ci.yml)

The analysis service of my job scraper. It receives job postings, scores them against my profile, asks an LLM
for a short analysis of the best ones, and stores everything in PostgreSQL behind a REST API.

The scoring and AI logic were first written in TypeScript inside the scraper
(`jobs-scraper-ai`, Vercel functions). This project rewrites that logic in Python as a
separate service. The TypeScript scraper collects jobs and sends them here, and a Next.js dashboard
(`jobs-dashboard`) reads the results.

## Live demo

- Interactive docs (Swagger UI): https://071q89nuq0.execute-api.us-east-2.amazonaws.com/docs
- Health check: https://071q89nuq0.execute-api.us-east-2.amazonaws.com/health
- Base URL: `https://071q89nuq0.execute-api.us-east-2.amazonaws.com` (no route at `/`; FastAPI handles routing, start at `/docs`)

`/health` and `/docs` are public. Every `/api` endpoint needs the `X-API-Key` header (use **Authorize** in `/docs`).

## Architecture

```mermaid
flowchart LR
    LI[LinkedIn via Apify] --> TS[jobs-scraper-ai<br/>TypeScript scraper]
    TS -- "POST /api/analyze/batch" --> API[jobs-analyzer-api<br/>FastAPI]
    API --> SC[core/scoring<br/>keyword tiers, bonuses, penalties]
    API --> AI[core/ai<br/>OpenRouter → Gemini, top N only]
    API --> DB[(PostgreSQL)]
    UI[jobs-dashboard<br/>Next.js] -- "GET /api/jobs, /api/stats<br/>PATCH /api/jobs/:id" --> API
```

| Layer | Path | Responsibility |
|---|---|---|
| HTTP | `app/api/` | Routes, Pydantic schemas, API key and DB session dependencies |
| Domain | `app/core/` | Pure scoring (`scoring/`), AI client with provider fallback (`ai.py`), pipeline (`analyzer.py`), dedup |
| Storage | `app/db/` | SQLAlchemy 2.0 async models, repository |
| Schema | `migrations/` | Alembic migrations |
| Lambda | `app/lambda_handler.py` | Mangum adapter, ready for AWS Lambda |

### How a job is analyzed

1. **Dedup.** Jobs are matched by the source's job id (`external_id`), then by URL (LinkedIn tracking
   parameters are ignored), then by title + company. A job that is already stored is returned as is
   (`duplicate: true`), with no re-scoring and no AI call.
2. **Market.** The location decides `brazil` or `international`, using the same city list as the scraper.
3. **Score.** Keyword tiers (title and description weights), then bonuses and penalties: remote/hybrid/onsite,
   seniority by market, gig platforms, work authorization, abroad eligibility, off-stack and off-role titles,
   candidate requirements, foreign location. Jobs below `MIN_SCORE` (30) are stored with `qualified: false` and a
   `rejection_reason`. Every response includes a `breakdown` of the keywords and rules that built the score.
4. **AI.** Within a batch the best 20 Brazil and 20 international jobs are kept, and the top 5 overall get an
   AI analysis (company, role, fit, flags), using free models only, as the scraper does: OpenRouter
   `meta/muse-ember-1.1:free` first, then Gemini `gemini-3.5-flash-lite` (up to 2 attempts) when OpenRouter
   fails or hits its daily cap. The answering model is saved in `ai_analysis.model`. Without `OPENROUTER_API_KEY`
   and `GEMINI_API_KEY` this step is skipped.

### Porting notes

The scoring was ported rule by rule and checked against the original. `tests/test_scoring_parity.py`
compares the Python output with the real TypeScript `scoreJob` on 32 sample jobs × 2 markets: same score,
track and keywords. To regenerate the expected values (needs the scraper folder next to this one):

```bash
../jobs-scraper-ai/node_modules/.bin/tsx scripts/export_ts_scores.ts
```

Things that were not 1:1:

- **Regex semantics.** JavaScript `\b` is ASCII-only (`á` is not a word character), JS `\s` includes NBSP, and
  `$` means end of input. `app/core/jsregex.py` compiles the original JS patterns with JS semantics. Quirks
  are kept on purpose: for example `bogotá\b` never matches before a comma in JS, and it doesn't here either.
- **Variable-length lookbehind** in the years-of-experience rule is not supported by Python's `re`, so the
  [`regex`](https://pypi.org/project/regex/) package is used.
- **`Math.round`** rounds .5 up, while Python's `round` rounds half to even. The port uses `floor(x + 0.5)`.

## Endpoints

Every `/api` endpoint requires the `X-API-Key` header. Interactive docs: `http://127.0.0.1:8000/docs`.

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | no | API, database and AI status (503 when the DB is down) |
| POST | `/api/analyze` | key | Analyze one job. 201 when new, 200 when it was already stored |
| POST | `/api/analyze/batch` | key | Analyze 1–100 jobs. AI runs only on the top 5 |
| GET | `/api/jobs` | key | List analyzed jobs, by score or newest first |
| GET | `/api/jobs/{id}` | key | Get one job (404 when the id is unknown) |
| PATCH | `/api/jobs/{id}` | key | Update the status: `new`, `applied` or `ignored` |
| GET | `/api/stats` | key | Counts for the dashboard: totals, status, market, rejection reasons, jobs per week |

### Analyze one job

```bash
curl -X POST http://127.0.0.1:8000/api/analyze \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{
    "title": "Desenvolvedor Front-end Pleno (React)",
    "company": "Acme",
    "location": "São Paulo, SP, Brazil",
    "description": "100% remoto. React, TypeScript, Next.js e Jest.",
    "salary": "R$ 8.000",
    "url": "https://www.linkedin.com/jobs/view/123"
  }'
```

```jsonc
{
  "id": "6f1c…",
  "duplicate": false,
  "market": "brazil",
  "score": 199,
  "qualified": true,
  "rejection_reason": null,
  "track": "fullstack",
  "frontend_score": 69,
  "backend_score": 10,
  "breakdown": {
    "keywords": [{ "keyword": "Next.js", "location": "description", "weight": 10, "track": "frontend" }, "…"],
    "adjustments": [
      { "rule": "work_modality", "points": 60, "reason": "remote" },
      { "rule": "seniority", "points": 60, "reason": "pleno/mid-level" }
    ]
  },
  "ai_analysis": { "company": "…", "role": "…", "fit": "…", "flags": "…", "model": "meta/muse-ember-1.1:free" },
  "status": "new",
  "…": "title, company, location, url, salary, description, created_at, updated_at"
}
```

Field limits: `title` ≤ 300 and `company` ≤ 200 (both required), `location` ≤ 200, `salary` ≤ 200, `url` http(s)
≤ 2048, `description` ≤ 20,000 (scored and stored truncated to 5,000), `posted_at` ≤ 50.
`external_id` is the job id at the source (letters, digits, `_` and `-`, ≤ 100) and is used first for dedup.

The contract is strict: unknown fields, invalid values and empty strings in `url` return 422. Omit a field
(or send `null`) when the value is unknown.

### Analyze a batch (used by the scraper)

```bash
curl -X POST http://127.0.0.1:8000/api/analyze/batch \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" \
  -d '{"jobs": [{"title": "Junior React Developer", "company": "Nearshore Inc", "location": "Latin America",
                 "description": "Remote, LATAM. React and TypeScript."}]}'
```

Returns `{"results": [...same shape as above...], "summary": {"received", "new", "duplicates", "qualified", "ai_analyzed"}}`.
`results` keeps the order of the request.

### List jobs

```bash
curl -H "X-API-Key: $API_KEY" \
  "http://127.0.0.1:8000/api/jobs?market=brazil&min_score=100&status=new&limit=20&offset=0"
```

Query params: `market` (`brazil` | `international`), `min_score`, `status`, `include_rejected` (default
`false`), `sort` (`score`, the default, or `recent`), `limit` (1–100, default 50), `offset`.
Returns `{"total", "limit", "offset", "items"}`.

### Get one job

```bash
curl -H "X-API-Key: $API_KEY" http://127.0.0.1:8000/api/jobs/<id>
```

### Stats

```bash
curl -H "X-API-Key: $API_KEY" "http://127.0.0.1:8000/api/stats?weeks=8"
```

```json
{
  "total": 42,
  "qualified": 30,
  "ai_analyzed": 12,
  "by_status": {"new": 25, "applied": 4, "ignored": 1},
  "by_market": {"brazil": 28, "international": 2},
  "rejected_by_reason": {"no_keywords": 5, "below_min_score": 7},
  "per_week": [{"week": "2026-12-07", "received": 42, "qualified": 30}]
}
```

`by_status` and `by_market` count qualified jobs only. `per_week` lists the last `weeks` weeks (1–52, default 8)
that have jobs, oldest first; a week starts on Monday (UTC).

### Update status

```bash
curl -X PATCH http://127.0.0.1:8000/api/jobs/<id> \
  -H "X-API-Key: $API_KEY" -H "Content-Type: application/json" -d '{"status": "applied"}'
```

## Running locally

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Docker.

```bash
cp .env.example .env          # fill in the values (see below)
uv sync
docker compose up -d --wait db
uv run alembic upgrade head
uv run uvicorn app.main:create_app --factory --reload
```

On **Windows**, add `--loop asyncio:SelectorEventLoop` to the uvicorn command: psycopg's async mode does not
work with the default Proactor event loop.

The compose file also creates a `jobs_analyzer_test` database for the tests.

### Quality checks

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest            # API tests need the DB container and TEST_DATABASE_URL; they are skipped otherwise
```

## Environment variables

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | yes | SQLAlchemy URL with the psycopg driver, e.g. `postgresql+psycopg://user:pass@127.0.0.1:5432/jobs_analyzer` |
| `API_KEY` | yes | Shared secret for the `X-API-Key` header (16+ chars). The app does not start without it |
| `OPENROUTER_API_KEY` | no | First AI provider (free model). Without it and `GEMINI_API_KEY`, jobs are only scored |
| `GEMINI_API_KEY` | no | Google AI Studio key, the fallback AI provider (free tier, no billing account) |
| `CORS_ORIGINS` | no | Comma-separated allowed origins, e.g. `http://localhost:5173`. Empty disables CORS |
| `DATABASE_SSLMODE` | no | libpq `sslmode` forced on every connection (`require` on Lambda). Unset: the URL decides |
| `DATABASE_NULL_POOL` | no | `true` opens one connection per request instead of pooling (used on Lambda) |
| `TEST_DATABASE_URL` | tests | Database used (and truncated) by pytest |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | compose | Credentials for the Postgres container |
| `POSTGRES_PORT` | no | Host port for the container (default 5432) |

Use `127.0.0.1` rather than `localhost` in the URLs: compose binds IPv4 only, and `localhost` may try IPv6 first.
Tunables (AI model, token limit, timeout, concurrency, top N, per-market limits) live in `app/config.py` and can
also be overridden by env vars of the same name (e.g. `OPENROUTER_MODEL`). `DATABASE_URL` may start with `postgres://`,
`postgresql://` or `postgresql+psycopg://`: the first two are switched to the psycopg driver.

## Deploy (AWS Lambda + Neon)

The API runs as one Lambda function (Python 3.12, arm64) behind an API Gateway HTTP API, defined in
[template.yaml](template.yaml). The database is [Neon](https://neon.tech) serverless Postgres.

How it is tuned for Lambda:

- **Database:** the function connects through Neon's **pooled** URL with `NullPool` (one short connection per
  request, pooled by Neon instead of a stale in-process pool), `sslmode=require`, and psycopg's prepared
  statements turned off, which PgBouncer in transaction mode does not support.
- **Time limit:** API Gateway cuts requests at 30 s. AI calls run concurrently (at most `AI_CONCURRENCY=5`), and
  each job gets one deadline of `AI_TIMEOUT_MS=20000` for the whole chain: OpenRouter (12 s), then Gemini (8 s
  per attempt, 2 attempts). The scraper's chain can take 42 s, so the API cuts it shorter. With the default top 5
  that is one round, about 20 s at worst. A job whose AI runs out of time is still stored with its score and
  `ai_analysis: null`. Every 5 extra in `AI_TOP_N` adds a round of up to 20 s, which would go over the limit.
- **Secrets:** they are CloudFormation parameters with `NoEcho`, passed on the command line at deploy time.
  [samconfig.toml](samconfig.toml) holds no secrets. Note that Lambda env vars are visible in the AWS console to
  anyone with access to the function; SSM Parameter Store or Secrets Manager would be the next step.

Requirements: AWS CLI and SAM CLI, Docker (the build runs in the arm64 Lambda image), and a Neon project.
The stack is deployed in `us-east-2` (set in `samconfig.toml`), because the AWS account only allows that region.
The Neon database stays in AWS `us-east-1`, so each query crosses regions (Ohio to Virginia, roughly 10-15 ms per
round trip). That is fine at this scale; moving Neon to `us-east-2` would remove it.

From the Neon dashboard copy two connection strings: the **pooled** one (host contains `-pooler`) for the app, and the **direct** one for migrations.

### First deploy

```bash
# 1. Create the tables, using the direct (non-pooled) URL
read -rsp "Neon direct DATABASE_URL: " DATABASE_URL; echo; export DATABASE_URL
./scripts/migrate.sh
unset DATABASE_URL

# 2. Build: stage app/ + locked dependencies in build/lambda, then build in the arm64 container
./scripts/build_lambda.sh
sam build

# 3. Deploy, typing the secrets instead of saving them anywhere
read -rsp "Neon pooled DATABASE_URL: " DATABASE_URL; echo
read -rsp "API_KEY: " API_KEY; echo
read -rsp "OPENROUTER_API_KEY: " OPENROUTER_API_KEY; echo
read -rsp "GEMINI_API_KEY: " GEMINI_API_KEY; echo
sam deploy --parameter-overrides \
  "DatabaseUrl=$DATABASE_URL" \
  "ApiKey=$API_KEY" \
  "OpenRouterApiKey=$OPENROUTER_API_KEY" \
  "GeminiApiKey=$GEMINI_API_KEY" \
  "CorsOrigins=http://localhost:5173"
unset DATABASE_URL API_KEY OPENROUTER_API_KEY GEMINI_API_KEY
```

SAM rejects an empty value (`OpenRouterApiKey=`), so to deploy without one of the AI keys, leave its line out;
the parameter then defaults to empty. Values with `?`, `&`, `=` or commas (Neon URLs, several CORS origins) are
fine inside the double quotes.

`sam deploy` shows the change set and asks for confirmation. The `ApiUrl` output is the base URL: check
`<ApiUrl>/health`, then open `<ApiUrl>/docs`.

### Later deploys

```bash
./scripts/build_lambda.sh && sam build
sam deploy
```

Parameters left out of `--parameter-overrides` keep their current values in the stack, so a code-only deploy needs
no secrets. To change one, pass only that one, e.g. `sam deploy --parameter-overrides "ApiKey=$API_KEY"`. When a
change adds a file under `migrations/versions/`, run `./scripts/migrate.sh` with the direct URL **before**
deploying the code that needs it.

## Security

- Input validated with Pydantic: max lengths, http(s)-only URLs, unknown fields rejected, batches capped at 100.
- `X-API-Key` required on every `/api` endpoint, reads included (job statuses show where I applied), compared
  in constant time.
- API Gateway throttles the whole API to 10 requests/s (burst 20), which caps Lambda costs and AI usage and
  slows down API key guessing. The limit is shared by all clients, not per IP.
- CI runs `uv audit` on every push and pull request, and weekly, to flag dependencies with known vulnerabilities.
- CORS restricted to `CORS_ORIGINS`, with only the methods and headers the API uses.
- Secrets come only from env vars. Logs never include secrets, request bodies or AI output, and SQL errors
  hide bound parameters. Unhandled errors return a generic 500.
- SQL goes through the SQLAlchemy ORM with bound parameters.

## Next steps

- **Dashboard (`jobs-dashboard`):** a Next.js app on Vercel that lists and filters jobs, shows the score
  breakdown and AI analysis, and marks jobs as applied or ignored. It calls this API from the server, so the
  API key never reaches the browser.
- **Secrets in SSM Parameter Store or Secrets Manager** instead of Lambda env vars, and migrations run from CI.
