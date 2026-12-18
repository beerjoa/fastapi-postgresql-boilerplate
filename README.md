# FPBP — FastAPI PostgreSQL Boilerplate

A Python 3.12 backend starter for FastAPI and PostgreSQL, organized into feature modules with explicit dependency and transaction boundaries. Accounts and Todos provide working examples of authentication, persistence, validation, and ownership checks.

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=Python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=FastAPI&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=PostgreSQL&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-008080?style=flat-square&logo=SQLAlchemy&logoColor=white)

## Features

- Feature-owned domain, application, infrastructure, and presentation layers.
- Constructor injection through application composition; per-app settings and database engine lifecycle.
- Explicit unit-of-work boundaries with async SQLAlchemy and PostgreSQL 16.15.
- Accounts with JWT authentication and Todos with owner-scoped access.
- Pydantic request/response models, Alembic migrations, Swagger UI and ReDoc.
- Poetry dependency management, Ruff, import-linter architecture contracts, and pytest suites backed by isolated PostgreSQL databases.

## Quick start

Run these commands from the repository root. Docker with Docker Compose is required for this path. Python 3.12 and Poetry are needed for host-based development and testing.

For a new checkout, create local environment files if they do not already exist:

```bash
[ -f .env ] || cp .env.example .env
[ -f .db.env ] || cp .db.env.example .db.env
```

Review the local database settings. Do not commit credentials or overwrite existing environment files. The default stack uses host ports 8000 and 5432 and fixed container names; check for conflicts first.

Build the app, wait for PostgreSQL to become healthy, apply the migrations to the intended local development database, and start the app:

```bash
docker compose build app &&
  docker compose up -d --wait postgresql &&
  docker compose run --rm -T app poetry run alembic upgrade head &&
  docker compose up -d app
```

Alembic changes the target database schema. If upgrading an existing database, read the [database guide](docs/database.md) before running it.

- [Swagger UI](http://localhost:8000/docs)
- [ReDoc](http://localhost:8000/redoc)
- [OpenAPI JSON](http://localhost:8000/openapi.json)

Inspect app logs with `docker compose logs -f app`. Stop the local stack with `docker compose down` without `--volumes` to preserve the database volume. The commands above are derived from the Compose configuration and existing startup procedure; they have not been rerun as part of this documentation revision.

For local production-settings verification, key management, and preserving older PostgreSQL data, follow the [database guide](docs/database.md). For a separate test database and host-based checks, follow the [onboarding guide](docs/onboarding.md).

## Project structure

```text
app/
  main.py                  # ASGI entry point and process logging
  bootstrap.py             # App factory and HTTP setup
  composition.py           # Concrete adapter and use-case wiring
  core/                    # Settings and application lifespan
  api/                     # Router assembly and shared HTTP error rendering
  modules/
    accounts/              # Accounts and authentication
    todos/                 # Todo ownership and completion
  database/migraions/       # Alembic revisions and migration environment
  schemas/                 # Shared HTTP response models
tests/                     # Domain, application, HTTP and database tests
docs/                      # Engineering documentation
```

Each feature module contains its own `domain`, `application`, `infrastructure`, and `presentation` packages. See the [architecture guide](docs/architecture.md) for dependency direction and resource ownership.

## Documentation

The [engineering documentation index](docs/README.md) links the current implementation guides and architecture rules. The detailed guides are written in Korean.

| Guide | Purpose |
| --- | --- |
| [Overview](docs/overview.md) | Project scope and stack |
| [Architecture](docs/architecture.md) | Module boundaries, dependency injection, lifespan and transactions |
| [Features](docs/features.md) | Business rules and authentication policies |
| [API](docs/api.md) | HTTP contracts and error shapes |
| [Database](docs/database.md) | Schema, migrations and data safety |
| [Onboarding](docs/onboarding.md) | Development, linting, tests and CI |
| [Architecture rules](docs/architecture-rules.md) | Guardrails for changes |

### Documentation maintenance

The Markdown files in `docs/` and their embedded Mermaid diagrams are the official documentation source. Keep them aligned with changes to features, APIs, database schemas, architecture, and execution procedures. Use `docs/api.md` as the detailed HTTP contract reference, `docs/database.md` for schema and database procedures, and `docs/architecture.md` for the current structure. Link to the owning document instead of duplicating details. Record substantive updates with a dated change-history entry. Distinguish source-derived instructions from executed verification results.

## License

This project is licensed under the [MIT License](LICENSE.md).

## Change history (변경 이력)

- 2026-12-18: Reorganized the README and linked the current implementation documentation; retained database safety and verification procedures in their dedicated guides.
