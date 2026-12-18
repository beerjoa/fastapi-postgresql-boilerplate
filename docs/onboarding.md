# 개발 온보딩

저장소를 처음 인수한 개발자가 환경을 준비하고 코드를 탐색하며 검증하는 절차다. 아래 명령은 저장소 루트의 POSIX 계열 쉘에서 실행한다. 이번 문서 작성에서는 실행하지 않았으며, 저장소의 기존 실행 절차와 CI 및 테스트 소스에서 도출했다.

## 도구와 버전

| 도구 | 프로젝트 기준 | 근거 |
| --- | --- | --- |
| Python | `^3.12`, Docker 3.12.2 | [pyproject.toml](../pyproject.toml), [Dockerfile](../Dockerfile) |
| Poetry | Docker 1.8.2, CI 2.4.1 | Dockerfile, [tests.yml](../.github/workflows/tests.yml) |
| PostgreSQL | 16.15 | [docker-compose.yml](../docker-compose.yml), tests.yml |
| FastAPI / Pydantic / Uvicorn | 0.110.0 / 2.6.4 / 0.28.0 | [poetry.lock](../poetry.lock) |
| SQLAlchemy / asyncpg / Alembic | 2.0.27 / 0.29.0 / 1.13.1 | poetry.lock |
| pytest / Ruff / import-linter | 8.1.1 / 0.3.2 / 2.5.2 | poetry.lock |

잠금 파일의 버전은 현재 호스트에 실제 설치된 버전이라는 뜻이 아니다. Compose로만 실행할 때는 호스트 Python/Poetry 설치 대신 Docker와 Docker Compose가 필요하다.

## 빠른 시작

[루트 README](../README.md#quick-start)의 개발 스택 실행 절차를 따른다. DB 주소와 계정 설정이 일치하는지 확인한다. 기본 Compose에는 고정 컨테이너 이름 `app`, `postgresql`과 호스트 포트 8000, 5432가 있으므로 이미 실행 중인 스택이 있다면 충돌을 확인한다. 개발 DB를 변경하는 Alembic 명령은 지정된 로컬 개발 대상에만 실행한다.

Swagger UI에서 API를 확인하고, [HTTP API 문서](api.md)에서 실제 성공·실패 본문을 확인한다. 운영 설정을 확인하려면 [데이터베이스 가이드](database.md#production-설정으로-로컬-확인)를 따른다.

## 설정 참고

설정 원본은 [base.py](../app/core/settings/base.py), [app.py](../app/core/settings/app.py)와 [dev.py](../app/core/settings/dev.py), [test.py](../app/core/settings/test.py), [prod.py](../app/core/settings/prod.py)다. `.env`를 읽고 `get_app_settings()`가 환경별 구현을 선택한다. 앱 팩토리는 설정을 복사한다.

| 환경 변수 | 용도 | 필요한 경우 |
| --- | --- | --- |
| `APP_ENV` | `dev`, `test`, `prod` 설정 선택 | 기본 dev; 실제 환경에 맞게 지정 |
| `DB_URL` | 앱 및 Alembic의 PostgreSQL DSN | 환경별 기본값과 다른 DB 사용 시 |
| `SECRET_KEY` | JWT 서명 키 | prod 필수, dev/test 기본값은 운영에 사용하지 않는다 |
| `API_V1_PREFIX` | API 경로 접두사 | 기본값 변경 시 |
| `AUTH_HEADER_KEY`, `JWT_TOKEN_PREFIX` | Accounts v1 호환 인증 헤더·접두사 | 기본값 변경 시 |
| `ALLOWED_HOSTS` | CORS 허용 출처 목록 | 출처 정책 변경 시 |
| `DEBUG`, `DOCS_URL`, `REDOC_URL`, `OPENAPI_URL`, `OPENAPI_PREFIX`, `TITLE`, `VERSION` | FastAPI 표시와 전달 설정 | 해당 설정 변경 시 |
| `LOGGING_LEVEL` | 환경별 설정에 선언된 로깅 레벨 | 현재 로깅 초기화에서는 직접 사용하지 않으며 `app/logging_conf.json`을 사용 |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | PostgreSQL 컨테이너의 초기 계정과 DB | `.db.env`에서 구성 |
| `POSTGRES_PORT` | `.db.env.example`에 선언된 변수 | Compose의 포트 매핑은 별도로 고정되어 있음 |
| `DEFAULT_DATABASE`, `LISTEN_ADDRESSES` | `.db.env.example`에 선언된 변수 | 앱 설정과 Compose 명령에서 직접 참조하지 않음 |

`.env.example`, `.db.env.example`은 템플릿이다. 실제 비밀값을 문서·Git에 저장하지 않는다. `APP_ENV=prod`의 키 요구와 PostgreSQL 볼륨 안전 절차는 [database.md](database.md)에 있다.

## 호스트 개발 환경

Python 3.12와 Poetry를 준비한 뒤 저장소 루트에서 잠금 의존성을 설치한다.

```bash
poetry install --no-root
```

코드 탐색은 다음 순서로 한다.

1. [app/main.py](../app/main.py)와 [app/bootstrap.py](../app/bootstrap.py)에서 앱의 조립 진입점을 확인한다.
2. [API 조립부](../app/api/v1/router.py)에서 대상 라우터·인증 의존성·사용 사례 제공자를 찾는다.
3. `app/modules/<module>/presentation/v1/`에서 DTO와 HTTP 매핑을 확인한다.
4. 같은 모듈의 `application`에서 사용 사례와 포트를, `domain`에서 업무 규칙을 확인한다.
5. `infrastructure/persistence.py`와 [마이그레이션](../app/database/migraions/versions/)에서 SQL과 DDL을 확인한다.
6. 대응 테스트를 확인한다. 계층 변경 규칙은 [ARCHITECTURE_RULES](architecture-rules.md)를 따른다.

Python 코드의 패턴과 import 경계는 `pyproject.toml`이 관리한다. Ruff 대상 Python은 3.12, 들여쓰기 폭은 4, 최대 줄 길이 설정은 200이다.

## 검사와 테스트

### DB 없는 검사

호스트 의존성 설치 후 다음 명령을 실행할 수 있다. 전체 pytest에는 실제 PostgreSQL이 필요한 테스트도 포함되므로 아래는 DB 없는 일부 테스트 예시다.

```bash
poetry run lint-imports --no-cache
poetry run ruff check .
poetry run python -m pytest -q tests/test_todos_domain.py tests/test_todos_use_cases.py tests/test_todos_http.py tests/test_bootstrap.py tests/test_http_contract.py tests/test_production_settings.py
```

포맷을 적용하려면 `poetry run ruff format .`을 별도로 실행한다. 이 명령은 파일을 수정한다. 로컬 스택이 실행 중이면 기존 README에서 안내하던 `docker compose exec app poetry run ruff check .` 및 `docker compose exec app poetry run ruff format .`도 사용할 수 있다.

### PostgreSQL 통합 테스트

테스트는 빈 전용 DB에 Alembic을 적용하고 데이터를 초기화한다. 공유·개발·운영 DB를 대상으로 실행하지 않는다. [tests/db_target.py](../tests/db_target.py), [tests/conftest.py](../tests/conftest.py)가 다음 전제를 검사한다.

- `TEST_DB_URL`: `postgresql+asyncpg` DSN, 숫자로 된 루프백 주소(127.x.x.x 또는 ::1), 명시적 포트·사용자·비밀번호. 쿼리, fragment, 공백 없음.
- DB 이름: `accounts_p0_test_` 뒤에 소문자 영문·숫자·밑줄 4–40자. `TEST_DB_APPROVED_NAME`과 정확히 일치해야 한다.
- `APP_ENV`는 설정하지 않거나 `test`. `PG*`, `ALEMBIC_*`, `DATABASE_URL`에 의한 경로 재지정은 금지한다. `DB_URL`을 지우거나 동일한 테스트 DSN으로 한정한다.
- 빈 DB가 필요하다. 테스트 후 마이그레이션된 DB가 남으므로 한 테스트만 실행하거나 재실행할 때도 새 DB를 만든다.
- 변형은 `current`, `historical_unique_indexes` 두 가지다. 자세한 차이는 [DB 문서](database.md#users)를 참고한다.

#### 별도 테스트 인스턴스 준비

다음 예시는 사용하지 않는 컨테이너 이름 `fpbp-docs-test-pg`와 루프백 포트 55432를 전제로 한다. 이름이나 포트가 이미 사용 중이면 다른 값을 정하고 관련 명령을 함께 바꾼다. 현재 쉘에서 일회용 테스트 전용 DB 비밀번호를 `POSTGRES_PASSWORD`로 제공한다. URL 안전 문자만 사용한다. 아래 명령은 새 컨테이너와 빈 DB를 만들며 기존 볼륨을 연결하지 않는다.

```bash
# POSTGRES_PASSWORD must already be set for this disposable instance.
: "${POSTGRES_PASSWORD:?Set a disposable test credential first}"
docker run --rm -d --name fpbp-docs-test-pg \
  -e POSTGRES_USER=fpbp_test -e POSTGRES_PASSWORD -e POSTGRES_DB=postgres \
  -p 127.0.0.1:55432:5432 postgres:16.15
```

`docker exec fpbp-docs-test-pg pg_isready -U fpbp_test -d postgres`로 준비 상태를 확인하고 성공 후 진행한다. 기존에 쓰이는 컨테이너가 아니라 위에서 만든 임시 인스턴스가 맞는지 확인한다.

```bash
docker exec fpbp-docs-test-pg createdb -U fpbp_test accounts_p0_test_local_current
docker exec fpbp-docs-test-pg createdb -U fpbp_test accounts_p0_test_local_hist
```

환경 변수에 다른 DB 설정이 남지 않은 별도 쉘에서 두 변형을 실행한다. `POSTGRES_PASSWORD`는 위에서 사용한 일회용 값과 같아야 한다. `.env` 파일 자체를 지우지 않는다.

```bash
unset DB_URL DATABASE_URL
# Remove any exported PG* and ALEMBIC_* variables before running.
export APP_ENV=test
export TEST_DB_APPROVED_NAME=accounts_p0_test_local_current
export TEST_DB_URL="postgresql+asyncpg://fpbp_test:${POSTGRES_PASSWORD}@127.0.0.1:55432/${TEST_DB_APPROVED_NAME}"
export TEST_DB_SCHEMA_VARIANT=current
poetry run python -m pytest -q

export TEST_DB_APPROVED_NAME=accounts_p0_test_local_hist
export TEST_DB_URL="postgresql+asyncpg://fpbp_test:${POSTGRES_PASSWORD}@127.0.0.1:55432/${TEST_DB_APPROVED_NAME}"
export TEST_DB_SCHEMA_VARIANT=historical_unique_indexes
poetry run python -m pytest -q
```

개별 테스트는 동일한 전제로 새 DB를 만들고 `poetry run python -m pytest -q tests/test_todos_persistence.py`처럼 파일을 지정한다. 완료 후 위에서 생성한 임시 인스턴스만 종료한다. `--rm`으로 만든 이 컨테이너의 임시 데이터는 제거될 수 있다. 개발 DB의 Compose 볼륨은 삭제하지 않는다.

```bash
docker stop fpbp-docs-test-pg
unset TEST_DB_URL TEST_DB_APPROVED_NAME TEST_DB_SCHEMA_VARIANT APP_ENV POSTGRES_PASSWORD
```

CI는 [tests.yml](../.github/workflows/tests.yml)에서 import 계약 검사와 두 PostgreSQL 변형의 전체 pytest를 독립 작업으로 실행한다.

## 문제 확인 순서

| 증상 | 확인 및 조치 |
| --- | --- |
| 앱 또는 Alembic이 시작되지 않음 | `.env`의 환경 및 대상 DB, PostgreSQL healthcheck, `SECRET_KEY` 요구 사항을 확인한다. `docker compose logs app`과 `docker compose logs postgresql`로 해당 서비스의 로그를 읽는다. |
| API에서 테이블 없음 오류 | 앱과 Alembic의 DB 대상이 같은지 확인한다. 해당 개발 DB에 [마이그레이션](database.md#마이그레이션)을 적용했는지 확인한다. |
| 테스트 대상 가드가 거부함 | `tests/db_target.py`의 조건을 읽고 새 빈 테스트 DB 및 승인 이름을 확인한다. 가드를 제거하거나 운영 DB를 승인하지 않는다. |
| import-linter 실패 | 위반 경로와 [아키텍처 규칙](architecture-rules.md)을 확인한다. 의존성을 안쪽으로 향하게 하며 조립은 앱 계층에 둔다. |
| 인증 403/401 | Accounts와 Todos의 [인증 헤더 및 정책 차이](api.md#인증)를 확인한다. 비밀값을 로그에 복사하지 않는다. |

## 변경 이력

- 2026-12-18: 최초 작성. 기존 개발·테스트 안전 절차와 CI 기준 통합.
