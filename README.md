<p align="center">
  <a href="http://nestjs.com/" target="blank">
    <img src="https://em-content.zobj.net/source/twitter/376/toolbox_1f9f0.png" width="128" alt="Nest Logo" />
  </a>
</p>

<h1 align="center">
  FPBP
</h1>

<div align="center">
  <p>
    <img src="https://hits.seeyoufarm.com/api/count/incr/badge.svg?url=https%3A%2F%2Fgithub.com%2Fbeerjoa%2Ffastapi-postgresql-boilerplate&count_bg=%2379C83D&title_bg=%23555555&icon=&icon_color=%23E7E7E7&title=hits&edge_flat=false" alt="hits" />
    <img src="https://img.shields.io/github/license/beerjoa/fastapi-postgresql-boilerplate" alt="GitHub" />
    <img src="https://img.shields.io/github/issues/beerjoa/fastapi-postgresql-boilerplate" alt="GitHub issues" />
    <img src="https://img.shields.io/github/last-commit/beerjoa/fastapi-postgresql-boilerplate" alt="GitHub last commit" />
    <img src="https://img.shields.io/github/languages/top/beerjoa/fastapi-postgresql-boilerplate" alt="GitHub top language" />
  </p>
  <p>
    <img src="https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=Python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=FastAPI&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=Docker&logoColor=white" alt="Docker" />
    <img src="https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=PostgreSQL&logoColor=white" alt="PostgreSQL" />
    <img src="https://img.shields.io/badge/SQLAlchemy-008080?style=flat-square&logo=SQLAlchemy&logoColor=white" alt="SQLAlchemy" />
    <img src="https://img.shields.io/badge/Poetry-5037E9?style=flat-square&logo=Python&logoColor=white" alt="Poetry" />
    <img src="https://img.shields.io/badge/Pytest-0A9EDC?style=flat-square&logo=Pytest&logoColor=white" alt="Pytest" />
    <img src="https://img.shields.io/badge/Ruff-000000?style=flat-square&logo=Rust&logoColor=white" alt="Ruff" />
  </p>
</div>

## Overview

`FPBP (fastapi-postgresql-boilerplate)` is a boilerplate that can serve as a base for FastAPI with PostgreSQL.

🚀 FastAPI is a modern, fast (high-performance) web framework for building APIs with Python 3.6+ based on standard Python-type hints.
I made and used this boilerplate for projects that I’m working on. 🧑‍💻
it was powerful for building data-driven applications using schema for data validation, serialization, and documentation. 📝

## Technology Stacks

- 🐍 [Python 3.12](https://docs.python.org/3.12/) - A programming language that lets you work quickly and integrate systems more effectively.
- 🚀 [FastAPI](https://fastapi.tiangolo.com) - A modern, fast (high-performance), web framework for building APIs with Python 3.8+ based on standard Python type hints.
- 🐳 [Docker](https://docs.docker.com) - A platform designed to help developers build, share, and run container applications.
- 🐘 [PostgreSQL 16.15](https://www.postgresql.org/docs/16/) - An open-source object-relational database system.
- 💾 [SQLAlchemy](https://docs.sqlalchemy.org/en/20/) - the Python SQL toolkit and Object Relational Mapper.
- 📦 [Poetry](https://python-poetry.org/docs) - A tool for dependency management and packaging in Python.
- 🧪 [Pytest](https://docs.pytest.org/en/8.0.x/) -  A framework that makes writing small, readable tests easy.
- 🦀 [Ruff](https://docs.astral.sh/ruff/) - A fast Python linter and code formatter written in Rust.

## Development Features

- 🚫 JWT authentication, to ensure secure access to the API.
- 🎢 A Layered architecture (Controller, Service, Repository, Model).
- 📦 Dependency injection for better code organization.
- 📝 Swagger and Redoc for API documentation and testing.
- ♻️ Schema validation, to ensure that input and output data conform to the defined schema.

## Requirements

- Python 3.12
- Poetry
- Docker with Docker Compose

## Getting Started

Docker Compose and CI both use `postgres:16.15`. Update the image tags in `docker-compose.yml` and `.github/workflows/tests.yml` together. Run the test suite against a separate local PostgreSQL 16.15 instance.

### Set Environment Variables

```bash
# Copy service env file
$ cp .env.example .env
# Copy db env file
$ cp .db.env.example .db.env
```

With `APP_ENV=prod`, provide `SECRET_KEY` to both the app and Alembic processes through your deployment environment. Use a new random key with at least 32 bytes after trimming. The processes reject missing or shorter keys. After rotating the signing key, users must sign in again. Keep the new key if you roll back the application code.

### Start the local stack

Build the app image, wait for PostgreSQL to become healthy, then apply the Accounts and Todos migrations before starting the app:

```bash
docker compose build app &&
  docker compose up -d --wait postgresql &&
  docker compose run --rm -T app poetry run alembic upgrade head &&
  docker compose up -d app
```

Open [Swagger UI](http://localhost:8000/docs) or run `docker compose logs -f app` to watch the app logs.

### Run Compose with production settings

Export `SECRET_KEY` from your secret store. Keep the key out of the mounted `.env` file. You can leave `APP_ENV=dev` in that file. The override sets `APP_ENV=prod` and passes the key to Alembic and the app. Use both Compose files for each command:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml build app &&
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --wait postgresql &&
  docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm -T app poetry run alembic upgrade head &&
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d app
```

This override selects production application settings for local verification; it is not a production deployment configuration.

### Keep data from an existing PostgreSQL 12.2 stack

Stop the old Compose stack with `docker compose down` before starting the new one. Do not pass `--volumes` or remove the old volume.

PostgreSQL 16.15 uses `postgresql_data_v16`. Compose leaves the old `postgresql_data` volume untouched. The new volume starts empty; Alembic creates the schema but does not transfer data. To keep your old data, back it up with the old PostgreSQL server and plan a [logical dump and restore](https://www.postgresql.org/docs/16/upgrading.html) into PostgreSQL 16 before running `alembic upgrade head` against the restored database. Do not mount the PostgreSQL 12.2 data directory in PostgreSQL 16.

Rolling back app code does not roll back the database schema or data. When rolling back to a compatible app revision, keep this Compose configuration so the app still uses PostgreSQL 16.15 and `postgresql_data_v16`.

### Test

Use a dedicated PostgreSQL instance on numeric loopback. Create a new empty database named `accounts_p0_test_<suffix>` for each test run. Use a disposable test role with permission to migrate that database. Never aim these commands at a shared or deployed database.

From the repository root, install the locked dependencies with `poetry install --no-root`. Ensure runtime database overrides such as `DB_URL` and `PG*` variables are not exported. Set the test URL and approve its database name explicitly:

```bash
export TEST_DB_URL='postgresql+asyncpg://user:password@127.0.0.1:55432/accounts_p0_test_local'
export TEST_DB_APPROVED_NAME=accounts_p0_test_local
poetry run python -m pytest -q
```

Pytest applies Alembic and resets the test data between cases. It leaves the migrated database in place. Use a different fresh database to rerun the suite with `TEST_DB_SCHEMA_VARIANT=historical_unique_indexes` or to run a single test.

### Lint and format

The Ruff is an extremely fast Python linter and code formatter written in Rust.
It can replace flake8, isort, and black at once.

```bash
# Run Ruff

## Code linting
$ docker compose exec app poetry run ruff check .

## Code formatting
$ docker compose exec app poetry run ruff format .
```

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE.md) file for details.
