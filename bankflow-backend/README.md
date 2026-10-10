# BankFlow AI: Backend

FastAPI backend for the BankFlow AI frontend (`bankflow-ai-frontend-phase1`). It implements the contract in the
frontend README (auth, error envelope, pagination, snake_case JSON, decimal-string money, WebSocket events,
close code `4401`) and the endpoints that Phases 2-6 of the frontend need.

## Run it

```bash
cd bankflow-backend
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # Windows: copy .env.example .env
uvicorn app.main:app --reload --port 8000
```

- API docs (Swagger): http://localhost:8000/docs
- Demo logins (created on first start): `admin@bankflow.demo`, `operator@bankflow.demo`, `viewer@bankflow.demo`,
  password `bankflow123` (set by `BANKFLOW_DEMO_PASSWORD`).
- Generate 5 realistic test files (clean, dirty, Excel, wrong schema, corrupt):
  `python scripts/make_sample_files.py sample_data` (already generated in `sample_data/`).
- Tests: `pytest -q` (44 tests, about 5 s, uses a temporary database).

### Connect the frontend
In `frontend/.env` set `VITE_DEMO_MODE=false`, then restart `npm run dev`. `VITE_API_BASE_URL=http://localhost:8000`
and `VITE_WS_URL=ws://localhost:8000/ws` already match this backend.

## Endpoints (all under `/api`, Bearer token unless noted)

| Method & path | Role | Purpose |
|---|---|---|
| `POST /auth/login` (public) | any | `{email,password}` returns `{access_token,token_type,expires_in,user}` |
| `GET /auth/me` | any | current user |
| `POST /batches` | admin, operator | multipart, repeated field **`files`** (1-5 files: csv/json/xlsx/xls) |
| `GET /batches`, `GET /batches/{id}` | any | batches with their files |
| `GET /files` | any | filters: `status` (comma list), `batch_id`, `search`; `sort` (e.g. `-uploaded_at`); `page`, `page_size` |
| `GET /files/{id}` + `/jobs` `/logs` `/transactions` `/errors` `/anomalies` `/prediction` | any | file detail data |
| `POST /files/{id}/retry` | admin, operator | retry a failed file (not quarantined) |
| `GET /validation/errors`, `GET /validation/errors/export` | any / any | report and CSV export |
| `GET /corrections`, `POST /corrections/{id}/approve` (optional `{"value"}` to edit), `POST /corrections/{id}/reject` | any / admin, operator | Resolution Centre |
| `GET /anomalies`, `PATCH /anomalies/{id}` | any / admin, operator | AI Insights and review |
| `GET /dashboard/summary` | any | `DashboardSummary` |
| `GET /analytics/throughput?days=7`, `/analytics/durations`, `/analytics/errors` | any | chart data |
| `GET /ai/models` | any | `ModelStatus[]` |
| `GET /audit-logs` | admin, operator | audit trail |
| `GET /settings`, `PUT /settings` | any / admin | system settings |
| `GET /health` (public) | | liveness and queue depth |
| `WS /ws?token=<jwt>` | any | live events; invalid token closes with `4401` |

Permissions are enforced server-side and mirror `frontend/src/utils/permissions.ts` (`app/core/permissions.py`).

## How processing works

Upload validates (extension, content sniff, 1 GB cap, empty, exact duplicates in batch, max 5 files), stores the
file under a UUID name, records a duration prediction, then queues each file. A pool of `BANKFLOW_WORKER_CONCURRENCY`
workers processes files **concurrently**:

`parsing` > `schema_validation` > `record_validation` > `anomaly_detection` > `loading` > `finalizing`

Each stage broadcasts `file.progress`. Outcomes: `completed`, `completed_with_warnings` (rejected rows or anomalies),
`failed` (unreadable file; retryable only for unexpected errors), `quarantined` (missing columns, empty, or every row
invalid).

Expected columns (aliases accepted, e.g. `txn_id`, `ccy`): `transaction_id, account_number, amount, currency,
transaction_timestamp, transaction_type`.

**Corrections.** Fixable problems get a suggestion with a confidence score and method: `format_normalization`
(case, separators, ISO timestamps), `reference_lookup` (`$` to `USD`), `fuzzy_match` (`debbit` to `debit`).
Approving re-validates the whole row, so an approval cannot make bad data valid, and updates the file's counts.

**AI/ML (scikit-learn), with deliberately honest labelling**
- Anomalies: Isolation Forest fitted per file (files under 30 valid rows use a robust z-score). A row is reported only
  if the forest flags it *and* it is a real statistical outlier, so clean files produce no alerts. Duplicate
  submissions are caught by a rule.
- Duration: a size-based heuristic until 10 files have completed (`is_fallback: true`), then a linear regression.
  `/ai/models` reports metrics measured on the training data (not held-out), and says so.
- Failure prediction: **not implemented**; reported as `unavailable` rather than faked.

## Security notes
- Passwords are hashed with bcrypt; JWT access tokens expire (default 60 min); failed logins are throttled and audited.
- Full account numbers are never returned: all responses mask them (`XXXXXX7890`). Original values stay in the
  stored raw record and uploaded file, so treat the database and `storage/` as sensitive.
- Money is a decimal string end to end. CSV export neutralises spreadsheet-formula injection.
- Uploaded filenames are never used on disk. Errors never leak internals.
- The WebSocket token travels in the query string because the frontend contract requires it; make sure your proxy
  does not log query strings.
- In production (`BANKFLOW_ENVIRONMENT=production`) the app refuses to start with the default secret or demo users.

## Before going to production
1. Use PostgreSQL (`BANKFLOW_DATABASE_URL=postgresql+asyncpg://...`, `pip install asyncpg`) and replace `create_all`
   with Alembic migrations.
2. The worker pool and login throttle are in-process. With several API replicas, move processing to Celery/Arq/RQ
   (`process_file(file_id)` in `app/services/processing.py` is queue-agnostic) and the WebSocket hub and throttle to
   Redis. Move uploads to object storage.
3. Set a real `BANKFLOW_SECRET_KEY`, restrict `BANKFLOW_CORS_ORIGINS`, terminate TLS, consider httpOnly-cookie auth.
4. Set `BANKFLOW_STAGE_DELAY_SECONDS=0`. The default `.env.example` value only slows stages so progress is visible in demos.

## Layout
```
app/
  main.py            app, CORS, lifespan (workers start/stop)
  models.py schemas.py deps.py seed.py
  core/              config, db, security, permissions, error envelope
  api/               auth, batches, files, review (validation/corrections/anomalies), insights, ws
  services/          processing (pipeline + workers), validation, parsing, ml, corrections, realtime, audit
scripts/make_sample_files.py    tests/
```
