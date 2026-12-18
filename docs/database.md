# 데이터베이스

현재 저장소의 Alembic 리비전 `b2437a6523e3`과 `3f8d2a6c9b41`에 선언된 PostgreSQL 스키마 및 데이터 관리 절차를 설명한다. 기준은 2026-12-18 소스이며, 실행 중인 운영 DB의 카탈로그를 조사한 결과는 아니다. 아래 명령은 이번 문서 작성에서는 미실행 상태다.

## 스키마

```mermaid
erDiagram
    users ||..o{ todos : owns
    users {
        integer id PK
        text username
        text email
        text salt
        text hashed_password
        timestamptz created_at
        timestamptz updated_at
        timestamptz deleted_at
    }
    todos {
        integer id PK
        integer owner_id FK
        text title
        timestamptz created_at
        timestamptz completed_at
    }
```

### users

Accounts 모듈이 소유한다. [최초 리비전](../app/database/migraions/versions/b2437a6523e3_first.py).

| 컬럼 | 타입 | NULL 허용 | 기본값/제약 |
| --- | --- | --- | --- |
| `id` | integer | 아니오 | PK, 자동 증가 정수 |
| `username` | text | 아니오 | `ix_users_username`, 비유일 인덱스 |
| `email` | text | 아니오 | `ix_users_email`, 비유일 인덱스 |
| `salt` | text | 아니오 | 없음 |
| `hashed_password` | text | 예 | 없음 |
| `created_at` | timestamp with time zone | 아니오 | DB `now()` |
| `updated_at` | timestamp with time zone | 예 | DB `now()` |
| `deleted_at` | timestamp with time zone | 예 | 없음 |

`update_updated_at_column()` PL/pgSQL 함수와 `update_user_modtime` BEFORE UPDATE 트리거가 갱신 시각을 DB에서 설정한다. 가입 INSERT는 `updated_at`, `deleted_at`에 명시적 NULL을 보낸다. 탈퇴는 `deleted_at`을 설정하는 소프트 삭제다. 자격 증명은 API 출력에서 제외한다.

**스키마 변형:** 같은 최초 Alembic revision을 사용한 과거 DB에는 username/email의 유일 인덱스가 있을 수 있다. 현재 최초 리비전은 비유일 인덱스를 선언한다. 활성 계정 중복 확인은 DB 유일 제약과 동일하지 않다. 인덱스의 실제 상태는 카탈로그에서 확인해야 한다. [테스트 DB 가드](../tests/db_target.py)는 두 스키마 변형을 구분한다.

### todos

Todos가 소유한다. [추가 리비전](../app/database/migraions/versions/3f8d2a6c9b41_add_todos.py).

| 컬럼 | 타입 | NULL 허용 | 기본값/제약 |
| --- | --- | --- | --- |
| `id` | integer | 아니오 | PK, 자동 증가 정수 |
| `owner_id` | integer | 아니오 | `fk_todos_owner_id_users` → `users.id`, ON DELETE RESTRICT |
| `title` | text | 아니오 | 없음 |
| `created_at` | timestamp with time zone | 아니오 | 서버 기본값 없음, 앱 주입 시계 |
| `completed_at` | timestamp with time zone | 예 | 없음 |

복합 인덱스 `ix_todos_owner_id_id`는 `(owner_id, id)`를 사용한다. FK는 각 할 일이 계정 하나를 참조하게 하며, 행이 존재하는 한 해당 계정의 물리 삭제를 제한한다. 제목 길이·UTF-8·완료 규칙은 앱 Domain 규칙이고 DB CHECK 제약으로 선언되지 않는다. 추가 리비전은 기존 `users` DDL이나 행을 변경하지 않는다.

## 마이그레이션

```text
b2437a6523e3 (users, 함수·트리거)
  -> 3f8d2a6c9b41 (todos, FK·인덱스)
```

[alembic.ini](../alembic.ini)의 `script_location`은 `app/database/migraions`이다. [env.py](../app/database/migraions/env.py)는 설정의 DB 주소를 사용한다. 시작 전 대상 환경과 DB를 확인한다. 앱 시작은 자동으로 DDL을 적용하지 않는다.

리포지터리 루트에서 개발 DB 서비스가 healthy이고 앱 이미지가 빌드돼 있을 때:

```bash
docker compose run --rm -T app poetry run alembic upgrade head
```

이 명령은 대상 DB의 스키마를 변경한다. 빈 개발 DB의 최초 설치 또는 확인된 DB의 업그레이드에 사용한다. 새 스키마 변경은 새 Alembic revision으로 관리한다. 배포했을 수 있는 기존 revision을 다시 작성하지 않는다.

Todos downgrade는 온라인 READ COMMITTED 트랜잭션을 요구하며 `ACCESS EXCLUSIVE` 잠금 후 행이 있으면 거부한다. 데이터가 없는 테이블이라도 제거하는 DDL이다. 코드 롤백을 이유로 DB downgrade를 자동 수행하지 않는다.

## production 설정으로 로컬 확인

이 Compose override는 로컬 검증용이지 운영 배포 구성은 아니다. `SECRET_KEY`는 비밀 저장소에서 쉘 환경으로 제공하고 `.env`나 문서에 저장하지 않는다. `APP_ENV=prod`에서는 앱과 Alembic 모두 서명 키가 필요하다. 공백 제거 후 UTF-8 기준 32 bytes 이상인 새 무작위 키를 사용한다. 키 회전 후 로그인해야 하며 앱 코드만 롤백할 때도 새 키를 유지한다.

작업 위치는 저장소 루트다. 기본 Compose의 고정 컨테이너 이름과 포트가 다른 스택과 충돌하지 않는지 확인하고, 적용할 DB가 로컬 검증 대상인지 확인한다. 모든 명령에서 두 Compose 파일을 사용한다.

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml build app &&
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --wait postgresql &&
  docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm -T app poetry run alembic upgrade head &&
  docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d app
```

## 기존 PostgreSQL 12.2 데이터 보존

기존 Compose 프로젝트를 중지할 때 `docker compose down`을 사용하고 `--volumes`를 지정하거나 기존 볼륨을 삭제하지 않는다. 현행 `postgres:16.15`는 `postgresql_data_v16`을 사용한다. 기존 `postgresql_data`와 다른 볼륨이며 새 볼륨은 빈 DB로 시작한다. Alembic은 스키마를 적용하지만 기존 데이터를 이관하지 않는다.

기존 DB를 보존해야 한다면 기존 PostgreSQL 서버에서 논리 백업을 받고 PostgreSQL 16으로 [논리 덤프/복원](https://www.postgresql.org/docs/16/upgrading.html)을 계획한다. 복원 대상 확인 후 Alembic을 적용한다. 12.2 데이터 디렉터리를 16에 직접 마운트하지 않는다. 앱 코드 롤백은 스키마나 데이터 롤백이 아니다. 호환 앱으로 돌아가더라도 PostgreSQL 16.15와 `postgresql_data_v16`을 유지한다.

Compose와 CI의 PostgreSQL 이미지 태그([Compose](../docker-compose.yml), [CI](../.github/workflows/tests.yml))는 함께 관리한다. 테스트는 개발 DB와 분리한다. [온보딩의 테스트 절차](onboarding.md#postgresql-통합-테스트)를 참고한다.

## 변경 이력

- 2026-12-18: 최초 작성. 현행 선언 스키마 및 기존 DB 안전 지침 통합.
