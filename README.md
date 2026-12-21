# Common FastAPI Backend

FastAPI + SQLModel (async) + PostgreSQL backend. It currently ships a sample **Heroes** CRUD API that demonstrates the project's conventions: layered architecture, optimistic locking, structured JSON logging, request tracing and Alembic migrations.

## Requirements

- Python 3.14+
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL (the connection string uses the `asyncpg` driver)

## Quick start

```bash
# 1. Install dependencies
uv sync

# 2. Configure the environment
cp .env.example .env   # or create .env by hand, see "Configuration"

# 3. Create / upgrade the database schema
uv run alembic upgrade head

# 4. Run the API (docs at http://localhost:8000/docs)
uv run fastapi dev main.py          # development, auto-reload
uv run fastapi run main.py          # production-style
```

Health check: `GET /healthz`.

## Configuration

Settings are read from environment variables, or from a `.env` file in the project root (environment variables win).

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | *(required)* | e.g. `postgresql+asyncpg://user:password@localhost:5433/chatbot`. The app refuses to start without it. |
| `APP_NAME` | `Chatbot App` | Application name used in logs. |
| `ENV` | `dev` | `dev` or `prod`. Controls the default log level. |
| `LOG_LEVEL` | `INFO` in dev, `WARNING` in prod | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. Overrides the default when set. |
| `DB_POOL_SIZE` | `10` | Connections kept ready in the pool. |
| `DB_MAX_OVERFLOW` | `20` | Extra connections allowed under high load. |
| `DB_ECHO` | `false` | Log every SQL statement. |

Example `.env`:

```dotenv
DATABASE_URL=postgresql+asyncpg://admin:secret@localhost:5433/chatbot
ENV=dev
```

## Database migrations (Alembic)

The schema is managed exclusively by Alembic; the app does **not** create tables on startup. Run migrations before starting the app, in every environment.

```bash
uv run alembic upgrade head                           # apply all migrations
uv run alembic revision --autogenerate -m "message"   # create a migration from model changes
uv run alembic check                                  # fail if models and migrations differ
uv run alembic downgrade -1                           # roll back one migration
```

Already have a `hero` table created before Alembic was introduced? Mark it as being at the baseline, then upgrade:

```bash
uv run alembic stamp 0001
uv run alembic upgrade head
```

> Migration `0002` adds a unique index on `hero.name` and fails if duplicate names already exist. Remove the duplicates first.

## API

Base path: `/heroes`. Interactive docs: `/docs`.

| Method | Path | Description | Success | Errors |
|---|---|---|---|---|
| `POST` | `/heroes/` | Create a hero | 201 | 409 duplicate name, 422 invalid body |
| `GET` | `/heroes/` | List heroes (`page`, `page_size` ≤ 100, `name` filter) | 200 | 422 |
| `GET` | `/heroes/{hero_id}` | Get one hero | 200 | 404 |
| `PUT` | `/heroes/{hero_id}` | Update a hero (requires `version`) | 200 | 404, 409 duplicate name or stale version, 422 |
| `PUT` | `/heroes/{hero_id}/locked` | Pessimistic update (row lock, no `version`; `?nowait=true`) | 200 | 404, 409 duplicate name or locked (`nowait`), 422 |
| `POST` | `/heroes/{hero_id}/age/increment` | Atomic `age = age + by` (never below 0) | 200 | 404, 409 would go below 0, 422 |
| `DELETE` | `/heroes/{hero_id}` | Delete a hero | 204 | 404 |

`secret_name` is write-only: it is accepted on create/update but never returned.

### Optimistic locking

Every hero has a `version`. Send back the version you last read when updating. If someone else changed the hero in the meantime the API returns `409` and you must re-read before retrying. Concurrent updates with the same version are guaranteed to produce exactly one winner.

```bash
# create
curl -s -X POST localhost:8000/heroes/ -H 'Content-Type: application/json' \
  -d '{"name":"Spider","age":20,"secret_name":"Peter"}'
# -> {"id":1,"name":"Spider","age":20,"version":0}

# update (send the version you read)
curl -s -X PUT localhost:8000/heroes/1 -H 'Content-Type: application/json' \
  -d '{"name":"Spider","age":21,"secret_name":"Peter","version":0}'
# -> {"id":1,"name":"Spider","age":21,"version":1}

# list with filter and pagination
curl -s 'localhost:8000/heroes/?name=spi&page=1&page_size=20'
```

### Choosing an update strategy

`BaseRepository` ships three ways to modify a row safely under concurrency. Pick per use case:

| Strategy | Repository method | Behaviour under conflict | Use when |
|---|---|---|---|
| **Optimistic** | `optimistic_update(id, data, expected_version=v)` | One writer wins, the others get `409` and must re-read | Conflicts are rare; clients can retry (typical CRUD edits from a UI) |
| **Pessimistic** | `pessimistic_update(id, data, nowait=False)` | Writers queue on a `SELECT ... FOR UPDATE` lock and are all applied in turn; `nowait=True` fails fast with `409` | Conflicts are frequent, or the new value needs read-then-decide logic that one SQL statement cannot express |
| **Atomic** | `atomic_update(id, {"col": expr}, where=[...])`, `increment(id, "col", by, min_value=, max_value=)` | The database computes the new value in one statement, so no update is ever lost; a failed guard returns `409` | Counters, balances, stock: `stock = stock - 1 WHERE stock >= 1` |

Notes:

- All three bump `version` (when the model has the column), so optimistic clients still detect changes made through the other strategies.
- Locks are held until the request's transaction ends (one commit per request), so keep work inside a locked section short. For custom read-modify-write logic, call `get(id, for_update=True)` and then `update(obj, data)`.
- `atomic_update` accepts SQL expressions, e.g. `{"stock": Product.stock - 1}` with `where=[Product.stock >= 1]`.

```bash
# pessimistic: no version needed; concurrent calls are serialised
curl -s -X PUT localhost:8000/heroes/1/locked -H 'Content-Type: application/json' \
  -d '{"name":"Spider","age":22,"secret_name":"Peter"}'

# atomic: 30 concurrent calls always add exactly 30
curl -s -X POST localhost:8000/heroes/1/age/increment -H 'Content-Type: application/json' \
  -d '{"by":1}'
```

### Error format

All domain errors share one shape:

```json
{"code": "duplicate", "detail": "Hero name already exists"}
```

Codes: `not_found` (404), `conflict` (409), `duplicate` (409). Request validation errors use FastAPI's standard 422 body.

## Logging and tracing

- Logs are **one JSON object per line** on stdout: `timestamp`, `level`, `logger`, `module`, `event`, plus `trace_id`, `session_id`, `duration_ms`, `details` and `exception` (with traceback) when present.
- Default level: `INFO` in `dev`, `WARNING` in `prod`. Override with `LOG_LEVEL`.
- `TraceMiddleware` reads `X-Trace-Id` / `X-Session-Id` from the request (a `trace_id` is generated if missing), attaches them to every log line of that request, echoes `X-Trace-Id` in the response and logs one `request completed` line per request.
- uvicorn's own loggers are routed through the same JSON handler. Run uvicorn with `--no-access-log` to avoid duplicating the access line.
- `X-Trace-Id` is trusted as sent by the client (truncated to 64 characters). If the API is exposed to the internet, only accept it from your gateway/proxy.

## Project layout

```
main.py                 App factory, lifespan, middleware, routers
controllers/            HTTP layer: routes, status codes, response models
services/               Business rules; raises domain errors (no HTTP types)
repositories/           Data access; BaseRepository is generic and flush-only
entities/               SQLModel tables
models/                 Pydantic request/response schemas
core/
  settings.py           Environment-driven configuration
  database.py           Async engine, session dependency (one transaction per request)
  exceptions.py         Domain errors + their HTTP handlers
observability/          JSON logging and the trace middleware
migrations/             Alembic environment and versions
tests/                  pytest suite
```

### Architecture notes

- **Unit of work:** repositories only `flush`. The `get_session` dependency commits once per request (before the response is sent) and rolls back on any error, so a service call is atomic.
- **Uniqueness and races:** duplicates are rejected by DB constraints, never by "check then insert" in application code.
- **Pagination:** list queries always have a deterministic `ORDER BY id`, and `page_size` is capped at 100.

## Testing

```bash
uv run pytest
```

The suite needs a reachable PostgreSQL server and a role allowed to `CREATE DATABASE`. For each run it creates a throwaway database named `test_<pid>` next to the one in `DATABASE_URL`, applies the migrations to it and drops it afterwards. Your real database is never touched.

It covers the CRUD flow, validation, pagination, 404/409 handling, concurrent-create and concurrent-update race conditions, logging and trace-id behaviour.
