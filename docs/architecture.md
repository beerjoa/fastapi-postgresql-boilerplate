# 현행 백엔드 아키텍처

각 업무 모듈은 domain, application, infrastructure, presentation으로 구성된다. 앱 조립부가 구체 어댑터를 연결하고, 유스케이스는 포트를 통해 외부 기능을 호출한다. 이 문서는 현재 구현과 그 설계 근거를 설명한다.

## 코드 지도

| 경로 | 책임 |
| --- | --- |
| [app/main.py](../app/main.py) | 배포 진입점 `app.main:app`, 프로세스 로깅 초기화 |
| [app/bootstrap.py](../app/bootstrap.py) | `create_app(settings=...)`, 앱별 설정 복사, 미들웨어·라우터·정적 파일·오류 핸들러 등록 |
| [app/core/events.py](../app/core/events.py) | `app_lifespan`: 엔진과 세션 팩토리의 앱 수명 관리 |
| [app/composition.py](../app/composition.py) | 생성자 주입: UoW 팩토리, JWT·비밀번호 어댑터, 시계 조립 |
| [app/api/v1/router.py](../app/api/v1/router.py) | 모듈 라우터 등록, 인증 주체 연결, 앱 상태에서 유스케이스 제공 |
| [app/api/errors.py](../app/api/errors.py) | 공통 HTTP 오류 렌더링 |
| [app/modules/accounts/](../app/modules/accounts/) | 계정 및 인증 업무 |
| [app/modules/todos/](../app/modules/todos/) | 할 일 및 소유권 업무 |
| [app/schemas/message.py](../app/schemas/message.py) | 공통 성공 응답 모델 `Success[T]` 및 기존 응답 모델 |
| [app/core/settings/](../app/core/settings/) | 환경별 앱 설정, [config.py](../app/core/config.py)의 기본 설정 선택 |
| [app/database/](../app/database/) | 엔진 생성과 Alembic 마이그레이션 |
| [tests/](../tests/) | 계층·HTTP·실제 PostgreSQL 검증 |

## 앱 시작과 종료

1. `app.main`은 `create_app()`을 호출하고 `CustomizeLogger.make_logger()`로 프로세스 로깅을 설정한다. 팩토리 모듈 자체를 import할 때는 앱을 생성하거나 로깅을 설정하지 않는다.
2. `create_app`은 전달 설정 또는 `get_app_settings()`의 기본 설정을 복사한다. 헤더 이름과 토큰 접두사, CORS, API 접두사도 이 앱의 설정을 사용한다.
3. `app_lifespan`은 비동기 엔진과 `async_sessionmaker(expire_on_commit=False, autoflush=True)`를 만들고 조립 함수를 호출한다. 앱 상태(`app.state`)는 엔진과 두 유스케이스를 보관한다. 요청별 세션은 앱 상태에 저장하지 않는다.
4. 정상 종료 또는 유스케이스 조립 실패 시 `finally`에서 `await engine.dispose()`를 실행한다. 앱 시작은 마이그레이션이나 테이블 생성의 주체가 아니다.

설정과 앱 생명주기의 확인 위치는 [test_bootstrap.py](../tests/test_bootstrap.py), [test_production_settings.py](../tests/test_production_settings.py)다.

```mermaid
sequenceDiagram
    participant Main as app.main
    participant Factory as create_app
    participant Life as app_lifespan
    participant DB as DB 엔진
    participant Comp as composition
    Main->>Factory: 앱 생성 및 설정 복사
    Factory-->>Main: FastAPI 앱
    Main->>Main: 프로세스 로깅 초기화
    Note over Life: ASGI startup
    Life->>DB: 엔진 및 세션 팩토리 생성
    Life->>Comp: 모듈 유스케이스 조립
    alt 조립 성공
        Comp-->>Life: 유스케이스
        Note over Life: 앱 상태 등록 및 요청 처리
        Note over Life: ASGI shutdown
    else 조립 실패
        Comp-->>Life: 예외
    end
    Life->>DB: await engine.dispose()
```

## 모듈 경계

| 계층 | 책임 |
| --- | --- |
| `domain` | 엔티티·값 객체 및 업무 불변식. HTTP/DB 라이브러리를 참조하지 않는다. |
| `application` | 사용 사례, 명령·조회·뷰 DTO, 저장소/UoW와 인증 등의 포트. 커밋 시점을 결정한다. |
| `infrastructure` | 포트의 구체 구현. SQLAlchemy 쿼리, 세션, JWT, 비밀번호 해시를 처리한다. |
| `presentation/v1` | HTTP 경로·입출력 모델·인증 의존성 및 업무 오류의 HTTP 변환. |

의존성은 안쪽으로 향한다. Presentation과 Infrastructure가 Application을 사용하고 Application은 자신의 Domain을 사용한다. Domain과 Application에는 FastAPI, Pydantic, SQLAlchemy를 가져오지 않는다. 모듈은 `app.bootstrap`, `app.composition`, `app.main`을 import하지 않으며 Accounts와 Todos도 서로 직접 또는 간접 import하지 않는다. [`pyproject.toml`](../pyproject.toml)의 import-linter 계약과 [아키텍처 규칙](architecture-rules.md)이 이 경계를 관리한다.

Todos는 계정 구현을 직접 호출하지 않는다. API 조립부의 `_current_todo_owner_id`가 Accounts의 `authenticate_principal`을 호출하여 인증된 계정 ID를 Todo 라우터에 넘긴다. PostgreSQL의 FK는 데이터 참조 관계이며 Python 모듈의 import 관계가 아니다.

## 요청 흐름과 트랜잭션

아래 시퀀스는 보호된 할 일 생성의 정상 경로다. 먼저 Accounts가 인증을 위한 읽기 세션을 사용하고 닫는다. 이어 Todos가 별도의 UoW로 생성하고 커밋한다.

```mermaid
sequenceDiagram
    actor Client as HTTP 클라이언트
    participant API as Todo 라우터와 인증 의존성
    participant Account as AccountUseCases
    participant Todo as TodoUseCases
    participant UOW as SqlAlchemyTodoUnitOfWork
    participant DB as PostgreSQL
    Client->>API: POST /api/v1/todos
    API->>Account: authenticate_principal(token)
    Account->>DB: 활성 계정 조회 (Accounts UoW)
    DB-->>Account: 계정 행
    Account-->>API: 인증된 주체 ID (읽기 세션 종료)
    API->>Todo: create(owner_id, command)
    Todo->>Todo: 제목 검증, 시각 설정
    Todo->>UOW: 새 UoW 진입
    UOW->>DB: INSERT RETURNING (저장소)
    DB-->>UOW: 생성된 행
    Todo->>UOW: commit()
    UOW->>DB: COMMIT
    Todo->>UOW: 컨텍스트 종료 및 세션 close
    Todo-->>API: TodoView
    API-->>Client: 201, message + data
```

각 사용 사례 호출은 필요할 때 새로운 UoW를 얻는다. 유스케이스가 읽기·쓰기 및 커밋 여부를 결정한다. 저장소는 SQL 실행과 결과 변환만 담당하고 커밋하지 않는다. UoW의 `__aexit__`는 세션을 닫고 미커밋 상태를 정리한다. 실패 시 성공 응답을 만들지 않는다. 쓰기 간 경쟁은 저장소의 행 잠금과 조건으로 처리한다. 구체 규칙은 [기능](features.md)에 있다.

## HTTP와 인프라

- 공통 성공 모델과 오류 렌더러는 업무 엔티티를 알지 않는다. 업무 예외의 의미는 모듈의 Presentation 또는 인증 연결부에서 HTTP로 변환한다. v1의 기존 계약 차이를 유지한다. 실제 본문과 알려진 OpenAPI 선언 차이는 [API](api.md)를 기준으로 확인한다.
- DB 접속은 `app/database/events.py`의 `create_engine`에서 구성한다. 스키마 원본은 [마이그레이션](../app/database/migraions/versions/)이며 저장소의 SQLAlchemy 테이블 projection은 Alembic metadata가 아니다.
- JWT와 해시는 Accounts infrastructure에서 구현한다. 키는 조립부를 통해 전달한다. Todo의 시간도 조립부가 주입한다.
- [logging_conf.json](../app/logging_conf.json)과 [custom_logging.py](../app/utils/custom_logging.py)가 로깅을 설정한다. 파일 경로는 프로젝트 루트를 기준으로 결정한다. CorrelationIdMiddleware가 요청 상관 ID를 처리한다. 외부 로그 수집 서비스의 실제 배치까지는 코드로 확인하지 않는다.

## 주요 설계 결정과 근거

- **도메인 중심 모듈러 모놀리스:** Accounts와 Todos를 독립적으로 확장하고 테스트하면서 단일 앱·DB의 운영 단순성을 유지한다. Auth와 Users를 분리된 데이터 소유자로 만들지 않는다.
- **명시적 생성자 주입과 포트:** 조립부가 포트의 구현을 전달하므로 업무 코드를 웹·DB 없이 검증할 수 있다. 현재 조립 규모에서는 별도 DI 컨테이너가 필요하지 않다. 범용 Repository나 단순 함수마다 인터페이스를 추가하지 않고 실제 I/O 경계에 포트를 둔다.
- **모듈별 데이터 소유권:** 데이터 접근과 업무 규칙을 한 모듈에서 관리해 타 모듈의 내부 스키마나 구현 변경에 대한 결합을 줄인다. 필요한 인증 정보는 앱 조립부가 연결하고 모듈 간 직접 import는 허용하지 않는다.
- **명시적 UoW:** 저장소 내부의 자동 커밋 대신 유스케이스가 원자적 작업의 완료 시점을 결정한다. 가입 시 토큰 발급 실패로 계정만 저장되는 경우를 방지하고, 쓰기 시 잠금·검증·갱신을 같은 세션에 둔다.
- **HTTP 계약과 업무 규칙 분리:** 입력·출력 변환과 오류 매핑을 HTTP 경계에서 처리한다. 기존 v1 계약을 구조 변경과 함께 일괄 변경하지 않되, 비밀값이나 내부 오류 원문은 호환성을 이유로 보존하지 않는다.
- **단일 스키마 변경 경로:** Alembic만 스키마 변경을 담당해 앱 기동·테스트·배포 환경에서 서로 다른 DDL이 적용되는 위험을 줄인다. 실제 DB 제약과 롤백 안전성은 PostgreSQL 통합 테스트로 확인한다.

## 기능 변경 시 탐색 순서

기존 기능 또는 새 모듈을 수정할 때 먼저 업무 규칙의 소유자를 정한다. Domain과 Application 테스트를 기준으로 사용 사례와 포트를 확인하고, Infrastructure와 Presentation을 연결한다. 조립 및 라우트 등록은 앱 계층에서 관리한다. DB 구조 변경은 신규 Alembic 리비전으로 검증한다. 상세 규칙과 검증 절차는 [아키텍처 규칙](architecture-rules.md) 및 [온보딩](onboarding.md)에 있다.

## 변경 이력

- 2026-12-18: 최초 작성. Bootstrap, lifespan, Accounts/Todos 및 HTTP 공통 처리 구조 반영.
