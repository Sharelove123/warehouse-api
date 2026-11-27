# Warehouse Management System — API (`warehouse-api`)

Django REST Framework backend for the 5×5 Automated Warehouse Management System.

## Links & Hosted Services

* **UI Repository & Primary Docs:** https://github.com/Sharelove123/warehouse-ui
* **API Repository:** https://github.com/Sharelove123/warehouse-api
* **Hosted API:** https://warehouse-api-5y9p.onrender.com
* **Hosted UI:** https://warehouse-ui-seven.vercel.app

## Supported Runtime

* **Python:** 3.12+ (developed and verified locally on Python 3.14)
* **Framework:** Django 6.0 / Django REST Framework 3.18 / SimpleJWT

## Local Setup & Evaluation Commands

1. Create and activate a virtual environment, then install dependencies:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. Run database migrations (honours `SQLITE_PATH` if set, otherwise defaults to `db.sqlite3` in the repository root):
   ```bash
   python manage.py migrate --noinput
   ```

3. Seed demo users, 5×5 grid cells (`A1`–`E5`), shuttle (`SHUTTLE-01`), initial synthetic pallets, and 7-day occupancy history (idempotent — safe to re-run):
   ```bash
   export EVAL_ADMIN_USERNAME=demo_admin
   export EVAL_ADMIN_PASSWORD='<local-admin-password>'
   export EVAL_AUDITOR_USERNAME=demo_auditor
   export EVAL_AUDITOR_PASSWORD='<local-auditor-password>'
   export EVAL_TECHNICIAN_USERNAME=demo_technician
   export EVAL_TECHNICIAN_PASSWORD='<local-technician-password>'
   python manage.py seed_demo
   ```

4. Start the local server:
   ```bash
   python manage.py runserver 127.0.0.1:8000 --noreload
   ```

5. Run Django API unit/integration tests:
   ```bash
   python manage.py test
   ```

## Environment Variables

See `.env.example` for placeholders:
* `DJANGO_SECRET_KEY`: Django cryptographic signing key (required in production).
* `DJANGO_DEBUG`: `True` or `False` (defaults to `True` for `runserver`, `False` otherwise).
* `DJANGO_ALLOWED_HOSTS`: Comma-separated allowed hostnames (e.g., `127.0.0.1,localhost`).
* `CORS_ALLOWED_ORIGINS`: Comma-separated allowed frontend origins (e.g., `http://127.0.0.1:5173`).
* `SQLITE_PATH`: Filesystem path for SQLite database (used for local evaluation).
* `DATABASE_URL`: PostgreSQL connection string for hosted production deployment (overrides SQLite when `SQLITE_PATH` is unset).
* `EVAL_ADMIN_USERNAME` / `EVAL_ADMIN_PASSWORD` (or `DEMO_ADMIN_PASSWORD`)
* `EVAL_AUDITOR_USERNAME` / `EVAL_AUDITOR_PASSWORD` (or `DEMO_AUDITOR_PASSWORD`)
* `EVAL_TECHNICIAN_USERNAME` / `EVAL_TECHNICIAN_PASSWORD` (or `DEMO_TECHNICIAN_PASSWORD`)
* `SEED_DEMO_ON_START`: Optional (`true`/`false`) for container startup seeding.

## Local vs. Hosted Differences

* **Database engine:** Local evaluation uses SQLite via `SQLITE_PATH`; hosted deployment uses managed PostgreSQL via `DATABASE_URL` so data persists across container restarts.
* **Server & static files:** Local evaluation runs `manage.py runserver --noreload`; hosted deployment runs Gunicorn inside Docker (`Dockerfile` + `docker-entrypoint.sh`) with WhiteNoise serving static assets.

## Key API Endpoints

* `GET /health/` — Unauthenticated readiness check.
* `POST /api/auth/login/` — Returns JWT `access`, `refresh`, and user profile.
* `POST /api/auth/refresh/` — Refreshes JWT access token.
* `GET /api/auth/me/` — Current authenticated user profile.
* `GET /api/warehouse/map/` — Full 5×5 grid (`A1`–`E5`), active pallets, and occupancy counts (all authenticated roles).
* `POST /api/warehouse/load/` — Load pallet via `A1` into a free storage cell (Technician, Admin).
* `POST /api/warehouse/unload/` — Unload pallet back through `A1` out of stock (Technician, Admin).
* `GET /api/shuttle/` — Shuttle identifier, status, and battery percentage (all authenticated roles).
* `GET /api/auditor/dashboard/` — Live counts, 7-day occupancy history, active pallets, and page 1 of transfer logs (Auditor, Admin).
* `GET /api/auditor/movements/?page=&page_size=&action=&q=` — Paginated, filterable transfer activity audit logs (Auditor, Admin).
* `GET/POST /api/admin/users/`, `PATCH/DELETE /api/admin/users/<id>/`, `POST /api/admin/users/<id>/reset-password/` — User management (Admin only).
