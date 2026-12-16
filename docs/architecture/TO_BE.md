# 목표 아키텍처 (TO-BE)

> **상태:** 단일 `accounts` 모듈 방향 승인. 두 번째 도메인으로 `todos` 예제를 설계에 포함한다. 이 문서는 설계이며 코드·의존성·DB를 변경하지 않았다. 기존 동작의 근거는 [AS-IS](AS_IS.md)와 [설계 배경](DESIGN_RATIONALE.md), 구현 시 적용할 기준은 [아키텍처 규칙](ARCHITECTURE_RULES.md)을 참조한다.

## 1. 목표와 설계 선택

FastAPI/PostgreSQL 보일러플레이트를 **도메인 중심 모듈러 모놀리스**로 구성한다. 내부의 업무 규칙을 웹·DB 없이 테스트하고, 도메인을 하나 더 추가해도 기존 모듈의 테이블과 구현을 침범하지 않도록 한다. 프로세스, API 앱, PostgreSQL, Alembic 이력은 각각 하나로 유지한다.

| 안 | 모양 | 장점 | 비용과 판단 |
| --- | --- | --- | --- |
| **A. 도메인 우선, 모듈 내부 네 계층** | `modules/accounts/{domain,application,infrastructure,presentation}`. 같은 형태의 `modules/todos` 추가. | 계정과 할 일의 변경 지점·데이터 소유자가 선명하다. 계정에 대한 라우트 단위 전환과 새 도메인의 독립 추가가 가능하다. | ORM/엔티티/DTO 매핑과 명시적 조립이 필요하다. 현재 원자성 경계와 두 번째 도메인 예제를 모두 설명할 수 있어 **채택**한다. |
| B. 계정 자체를 `identity`/`profile`로 분리 | 인증이 자격 증명을, 프로필이 이름·이메일·상태를 소유한다. | 별도 자격 증명 저장소와 팀 책임이 있는 시스템에서는 변경을 격리할 수 있다. | 지금은 가입·이메일 변경·탈퇴가 같은 행을 바꾼다. 소유권이 둘로 갈라지거나 공유 쓰기/교차 모듈 트랜잭션이 필요해 **보류**한다. 별도 소유 데이터와 수명주기가 실제로 생기면 재검토한다. |
| C. 기존 최상위 계층을 유지하고 포트 도입 | 전역 `api`, `services`, `repositories`를 유지하며 안쪽 의존성부터 정리한다. | 한 라우트의 초기 변경량이 작다. 프레임워크 의존 제거부터 시작하기 좋다. | 수직 기능 하나가 전역 계층을 가로지르고 도메인 간 접근을 강제하기 어렵다. **전환 중 공존 방식**으로만 쓴다. |

두 독립 검토 모두 A를 추천했다. 최종안은 **유스케이스마다 새 작업 단위**, **삭제 시간은 기존 DB 시계**, **기존 계약과 정책 변경의 분리**를 결합한다. 두 번째 예제로 빈 `sample`보다 `todos`를 택한 이유는 별도 쓰기 소유권, 사용자별 접근 제어, `미완료 → 완료` 상태 전이를 작은 범위로 검증할 수 있기 때문이다. 태그·기한·공유·할 일 삭제/재개·관리자 기능은 넣지 않는다. 별도 DI 프레임워크, 범용 저장소, 메시지 버스, CQRS, 별도 DB도 도입하지 않는다.

## 2. 도메인과 계층

| 모듈 | 소유 데이터 | 책임과 규칙 | 소유하지 않는 것 |
| --- | --- | --- | --- |
| `accounts` | `users`와 저장된 자격 증명 | 가입·로그인·현재 계정 해석, 프로필 조회·자기 수정·자기 탈퇴. 계정 정체성은 `users.id`. 상태 변경은 활성 계정만 가능하고 탈퇴는 소프트 삭제다. 가입 중복 판정은 현행대로 활성 행 기준이다. DB 차이 때문에 이것이 전역 유일성을 보장하지는 않는다. | 할 일과 그 권한. `/auth`는 별도 도메인이 아니라 이 모듈의 HTTP 진입점이다. |
| `todos` | 신규 `todos` | 활성 계정 주체가 자기 할 일을 생성·조회·완료한다. 소유자는 생성 때 고정한다. 완료를 반복 호출해도 최초 완료 시각은 바뀌지 않는다. | 계정 조회·비밀번호·토큰, 타 사용자 접근, 계정 탈퇴 정책. |

```text
app/
  main.py                             # 기존 create_app()/ASGI 진입점, 수명주기와 라우터 등록
  composition.py                      # 세션 팩토리, 어댑터, 유스케이스, 라우터를 명시적으로 조립
  modules/
    accounts/
      public.py                       # AuthenticatedPrincipal: 외부에 노출할 최소 계약
      domain/model.py                 # Account, AccountId, Credential
      application/{dto,ports,use_cases}.py
      infrastructure/{persistence,security}.py
      presentation/v1/{auth,users,schemas}.py
    todos/
      domain/model.py                 # Todo, TodoTitle
      application/{dto,ports,use_cases}.py
      infrastructure/persistence.py
      presentation/v1/{router,schemas}.py
  database/migraions/                 # 기존 Alembic 경로와 개정 이력 유지
```

파일 배치는 출발점이다. 작은 매퍼와 트랜잭션 어댑터를 `persistence.py`에 함께 두고, 결합할 이유가 없어질 때만 나눈다. 빈 패키지나 미래 용도만을 위한 인터페이스는 만들지 않는다.

| 계층 | 책임 | 의존성 방향 |
| --- | --- | --- |
| Domain | 식별자·값·상태 전이. 시간·I/O·프레임워크를 직접 얻지 않는다. | Python 표준 라이브러리만 |
| Application | 유스케이스, 입력/결과 DTO, 업무 오류, 포트 및 트랜잭션 결정 | 같은 모듈의 Domain |
| Infrastructure | SQLAlchemy 행 매핑, PostgreSQL 쿼리/작업 단위, 해시/JWT 구현 | 같은 모듈의 Application 포트·Domain |
| Presentation | HTTP 스키마, 인증 헤더, DTO 매핑, 상태 코드·오류·응답 직렬화 | 같은 모듈의 Application과 전달받은 외부 의존성 |
| Composition root | 위 구현 선택과 전달, 설정과 엔진 수명 관리 | 모든 계층을 **조립 목적으로만** 참조 |

### 데이터 표현과 최소 포트

- **계정 엔티티:** `Account(id: AccountId | None, username: str, email: str, credential: Credential, created_at, updated_at, deleted_at)`. `AccountId`는 `users.id`의 정수 값을 나타내는 불변 타입이며, 신규 객체는 DB에서 ID를 받기 전까지만 `None`이다. `is_active`는 `deleted_at is None`으로 계산한다. 활성 상태 확인과 프로필·자격 증명 변경 규칙은 엔티티에 둔다. `Credential(salt, digest)`는 불변 값 객체이고 로그/출력에 포함하지 않는다. 저장된 nullable 해시를 읽을 수 있어야 하며, 깨진 자격 증명으로는 인증을 성공시키지 않는다. `email`/`username`은 v1에서 추가 정규화·검증을 도입하지 않으므로 단순 문자열로 둔다.
- **할 일 엔티티:** `Todo(id: int | None, owner_id: int, title: TodoTitle, created_at, completed_at)`. `TodoTitle`은 앞뒤 공백을 제거한 길이 1–120자의 불변 값이다. `Todo.complete(at) -> bool`은 최초 완료에만 시각을 설정하고 `True`를 반환한다. 시각의 UTC 값은 유스케이스가 조립부에서 받은 함수로 전달한다.
- **HTTP DTO → Application 입력:** Pydantic은 HTTP 경계에서만 쓴다. PATCH는 변경 필드의 **누락 / 명시적 `null` / 값**을 구분하는 `UNSET`을 유지하고, 대상 계정 ID는 인증 경로에서만 얻는다. 평문 비밀번호는 해시 어댑터 호출용이며 엔티티·DB·로그·출력에 넣지 않는다.
- **Application 결과 → HTTP DTO:** `AccountView`는 ID·이름·이메일·시각만, `TodoView`는 ID·제목·생성/완료 시각만 투영한다. 가입·로그인 결과는 `AccountView`에 토큰 결과를 별도로 묶는다. ORM 행과 도메인 엔티티를 통째로 직렬화하지 않는다. 반대 방향의 ORM↔엔티티 변환은 Infrastructure가 맡는다.

다음 이름과 시그니처는 설계를 읽기 위한 스케치다. `AccountUseCases`, `TodoUseCases`에 이름 있는 비동기 메서드로 시작한다. 유스케이스마다 클래스/인터페이스를 만들지 않는다.

| Application | 계약의 핵심 시그니처 |
| --- | --- |
| `AccountUseCases` | `sign_up(SignUp) -> AuthResult`, `sign_in(SignIn) -> AuthResult`, `resolve_legacy_account(token) -> AccountView`, `authenticate_principal(token) -> AuthenticatedPrincipal`, `get_by_id(id) -> AccountView`, `list_accounts(ListAccounts) -> list[AccountView]`, `update_me(actor_id, UpdateAccount) -> AccountView`, `delete_me(actor_id) -> AccountView` |
| `AccountRepository` | `get_by_id(id)`, `get_active_by_email(email)`, `get_active_for_update(id)`, `has_active_conflict(username, email)`, `list_page(skip, limit)`, `add(account)`, `save_profile(account)`, `deactivate(account)`; 조회·반환값은 행이 아닌 엔티티. `deactivate`는 잠근 활성 행에만 DB 시각을 기록한다. |
| `PasswordHasher`, `TokenService` | `hash(plain) -> Credential`, `verify(plain, credential) -> bool`; `issue(identity_fields) -> IssuedToken`, `decode(token) -> TokenClaims`. `issue`에는 ID·이름·이메일만 전달한다. 자격 증명이나 ORM을 넘기지 않는다. |
| `TodoUseCases` | `create(owner_id, CreateTodo) -> TodoView`, `list_owned(owner_id, ListTodos) -> list[TodoView]`, `complete(owner_id, todo_id) -> TodoView` |
| `TodoRepository` | `add(todo)`, `list_owned(owner_id, skip, limit)`, `get_owned_for_update(owner_id, todo_id)`, `save_completion(todo)`; 조회·변경은 소유자 조건을 포함한다. |
| 모듈별 작업 단위 (`AccountUnitOfWork`, `TodoUnitOfWork`) | 비동기 컨텍스트, 그 세션에 바인딩된 자기 모듈 `repository`, 명시적 `commit()`. 생성자는 재사용 가능한 팩토리를 받고, 매 호출은 새 작업 단위를 연다. |

## 3. 조립과 트랜잭션

기존 `create_app()`과 ASGI 진입점을 유지한다. `app/composition.py`가 앱 수명주기에서 엔진과 세션 팩토리를 하나 만들고 각 유스케이스를 조립해 앱 상태에 둔다. 앱 상태에 세션 인스턴스를 넣지 않는다. 앱 종료 시 엔진을 닫는다. 라우트와 OpenAPI는 수명주기 시작 전 `create_app()`에서 구성하며, 라우터 팩토리에는 요청 때 조립된 유스케이스를 반환하는 타입 지정 제공 함수와 인증 의존성 함수를 전달한다. `Depends`와 앱 상태 조회는 웹 경계에만 둔다. Application이 앱이나 전역 컨테이너에서 의존성을 꺼내지 않는다. 테스트는 조립 인자를 대체하거나 HTTP 의존성을 오버라이드할 수 있다. 공존 기간에는 기존 세션 의존성도 같은 엔진의 팩토리를 쓰되, 레거시 라우트만 사용한다.

**쓰기 범위는 요청 전체가 아니라 유스케이스 한 번이다.** 세션은 그 범위에서 공유하고, 서로 다른 유스케이스·요청·모듈 간 공유하지 않는다. Application이 성공 여부를 판단하고 `commit()`을 호출한다. 어댑터는 SQL 실행·`flush`·서버 생성값 조회를 담당한다. 운영 코드에서 커밋은 작업 단위 구현으로만 위임되며 저장소와 HTTP 종료 훅이 커밋하지 않는다. 커밋 실패와 미커밋 이탈에는 롤백을 시도하고 세션을 닫는다. 읽기는 세션을 열고 정리하되 커밋하지 않는다. 실패한 쓰기 결과나 발급한 토큰을 반환하지 않으며, 성공한 커밋 이후의 응답 전송 실패까지 되돌릴 수는 없다.

| 경로 | 호출과 트랜잭션 |
| --- | --- |
| 가입 | 입력 매핑 → 한 작업 단위에서 활성 중복 확인 → 기존 포맷으로 해시 생성 → `INSERT`·`flush`·ID/시각 조회 → 로컬 JWT 생성과 결과 DTO 조립 → 커밋 → 201. JWT 생성은 I/O 없는 로컬 연산으로, 실패 시 계정도 커밋하지 않는 방향이다. 현행의 `커밋 → 토큰 생성`과 실패 시 의미가 달라지는 점을 전환 테스트에 명시한다. |
| 로그인 | 활성 계정을 읽어 세션 밖에서 해시 확인 → 성공 시 토큰과 결과 반환. DB 쓰기/커밋 없음. 현행의 이메일 불일치와 비밀번호 불일치 응답을 유지한다. |
| 내 정보·목록·ID 조회 | 인증 필요 여부는 v1 라우트가 정한다. 토큰에서 현재 계정을 읽거나 목록·ID 읽기 유스케이스를 호출하고 DTO만 출력한다. 내 정보는 인증 조회 결과를 재사용한다. 목록·ID 조회의 삭제 행 가시성은 v1 호환 경로에 한해 유지한다. |
| 자기 수정·탈퇴 | 인증 결과에서 ID만 전달한다. 쓰기 세션에서 대상 활성 행을 잠그고 상태를 다시 확인한다. 수정은 전달된 필드만 반영한다. 탈퇴는 `deleted_at`을 DB의 현재 시각으로 갱신한다. `flush` 후 트리거 갱신값을 읽어 DTO를 만든 뒤 커밋하고 응답한다. 인증 세션의 ORM 객체를 재사용하지 않는다. |
| 할 일 생성·조회·완료 | 조립된 인증 의존성 → `owner_id` → `TodoUseCases` → `TodoRepository` → `todos` → DTO. 완료는 소유자 조건으로 행을 잠근 뒤 전이한다. 이미 완료면 UPDATE 없이 같은 완료 시각을 반환한다. |

중복 확인과 INSERT가 같은 트랜잭션에 있어도 **유일성 제약이 없으면** 동시 가입 경쟁을 막지 못한다. 기존 DB에서 발생한 충돌은 어댑터가 안전한 오류로 변환한다. 원자성과 유일성 강제는 별개이며, 유일성 정책과 DDL은 §6에서 분리한다.

## 4. 두 모듈의 통신과 `todos` 예제 계약

`accounts.public.AuthenticatedPrincipal(account_id: int)`만 인증 조립에 노출한다. 새 할 일 라우터에 주입하는 `resolve_owner`는 Accounts의 토큰 검증과 활성 계정 확인 결과에서 ID만 반환한다. `todos`는 JWT를 파싱하거나 `accounts`를 import하지 않는다. 본문·경로·쿼리에 쓰기 주체로 사용할 `owner_id`를 받지 않는다. **인증은 Accounts, 할 일 인가는 Todos**의 책임이다. 대상이 없거나 타인 소유인 경우 모두 404로 처리한다. 보호된 할 일 API는 토큰의 서명·만료·액세스 용도를 확인하고, `id`로 조회한 활성 계정의 이메일이 토큰 클레임과 일치할 때만 주체를 만든다. 이 새 경로는 기존 토큰 형식을 사용하되 레거시 라우트의 이메일 단독 주체 해석은 공유하지 않는다. 예를 들어 이메일이 변경되면 기존 토큰으로 Todos에 접근할 수 없으므로 다시 로그인해야 한다.

| 신규 라우트 | 입력 | 성공 | 주요 오류 |
| --- | --- | --- | --- |
| `POST /api/v1/todos` | `{"title": "…"}` | 201, 새 할 일 | 인증 실패 401, 제목 검증 422 |
| `GET /api/v1/todos?skip=0&limit=50` | `skip >= 0`, `1 <= limit <= 100`; ID 내림차순 | 200, 자기 할 일 배열. 없으면 `[]` | 인증 실패 401, 페이징 검증 422 |
| `POST /api/v1/todos/{todo_id}/complete` | 양의 경로 ID, 본문 없음 | 200, 완료 시각을 담은 할 일. 반복 호출도 동일 시각 | 인증 실패 401, 없거나 타인 소유 404, 잘못된 ID 422 |

신규 성공 본문은 `{message, data}`, 단건 `data`는 `{id, title, created_at, completed_at}`이고 목록은 해당 객체 배열이다. API 시각은 UTC ISO 8601로 직렬화하며 미완료 시 `completed_at`은 `null`이다. 오류는 `{detail}` 형태를 쓰고, 401에는 `WWW-Authenticate: Bearer`를 포함한다. 제목 값 객체의 검증 실패는 새 라우트에서 422로 매핑한다. 이 계약은 신규 라우트에만 적용하고 계정 API의 400/403 인증 오류와 빈 목록 404를 바꾸지 않는다.

신규 `todos` 테이블: `id` 정수 PK, `owner_id` 필수 정수, `title` 필수 문자열, `created_at` 필수·`completed_at` 선택 timezone 포함 시각. `(owner_id, id)` 인덱스로 소유자별 페이지를 지원한다. `owner_id → users.id` FK는 삭제 제한(`RESTRICT`)으로 둔다. 이는 존재를 검증하는 **DB 참조**이지 타 모듈에 대한 쓰기 권한이 아니다. ORM 관계·교차 JOIN·캐스케이드는 만들지 않는다. 계정 소프트 삭제는 할 일 데이터를 지우거나 넘기지 않으며 이후의 보호 요청은 차단된다. 이 예제의 인증은 요청 시작 시점 기준이므로, 그 확인을 마친 요청과 동시 탈퇴의 완료 순서까지 보장하지 않는다. 물리 삭제·보존 기한·복구는 별도 정책이다.

다른 도메인이 실제로 추가되면 필요한 값이나 읽기 기능만 `public.py`에 공개하고 조립부에서 주입한다. 상호 호출, 다른 모듈의 작업 단위 재사용, 여러 모듈을 조용히 한 트랜잭션에 넣는 행위는 금지한다. 현재 예제에는 이벤트/후속 쓰기가 없다. 이후 전달 보장이 필요한 요구가 생기면 동기 호출과 후속 처리의 실패 의미부터 별도 설계한다.

## 5. 기존 v1과의 호환성

[인증 라우트](../../app/api/v1/auth.py#L18-L83)와 [계정 라우트](../../app/api/v1/users.py#L17-L89)를 아래 계약의 출발점으로 삼되, 구현 전 실제 응답 특성 테스트로 고정한다. 특히 현재 성공 응답은 서비스에서 만든 `JSONResponse`이므로 [실제 본문](../../app/services/users.py#L110-L123)이 [선언 스키마](../../app/schemas/user.py#L62-L73)의 기본값과 같다고 가정하지 않는다.

| 유지할 라우트와 이름 | 성공 | 기존 분기 |
| --- | --- | --- |
| `POST /api/v1/auth/signup` · `auth:signup` | 201, 사용자 + `data.token` | 활성 중복 400 |
| `POST /api/v1/auth/signin` · `auth:signin` | 200, 사용자 + `data.token` | 이메일 없음/비밀번호 불일치의 400 사유 구분 |
| `GET /api/v1/auth/info` · `auth:info` | 200, 자기 정보 | 기존 헤더·토큰 오류와 계정 없음 응답 |
| `GET /api/v1/users` · `users:all` | 200, 사용자 배열 | 공개, `skip=0`/`limit=100`, 정렬·상한·삭제 필터 추가 없음, 빈 결과 404 |
| `GET /api/v1/users/{user_id}` · `user:info-by-id` | 200, 사용자 | 로그인 필요, 대상 자기 계정 제한·삭제 필터 추가 없음, 미존재 404 |
| `PATCH /api/v1/users` · `user:patch-by-id` | 200, 수정한 자기 정보 | 누락은 그대로, 비어 있거나 `null`인 비밀번호는 미변경. `username`/`email`의 명시적 `null` 실패는 0단계에서 특성화하고 당장 400/422로 바꾸지 않는다. 도메인 엔티티에 잘못된 `null`을 넣을 필요는 없다. |
| `DELETE /api/v1/users` · `user:delete-by-id` | 200, 소프트 삭제한 자기 정보 | 응답 필드는 명시적 허용 목록으로 제한한다. |

- **호환:** 기본 접두어와 메서드·라우트 이름, 기본 입력과 필드 유무, 메시지 문자열, 성공의 `{message, data}`, 업무/저장 오류의 `{app_exception, context}`, HTTP/검증 오류의 `{detail}`를 유지한다. 기존 액세스 토큰의 HS256·키·30분·클레임·헤더 형식과 저장된 bcrypt 해시(`salt + password`)를 계속 읽는다. 기존 라우트는 초기 전환에서 이메일 기반 인증과 현재 실패 매핑을 유지한다. 설정으로 하던 접두어·헤더 변경 가능성도 유지한다.
- **보안 예외:** 탈퇴 응답에는 기존 [사용자 출력의 공개 필드](../../app/schemas/user.py#L10-L20)만 담는다. salt/해시가 실제 나온다는 전제 없이 테스트하고, 나왔더라도 보존하지 않는다. DB 장애의 상태·envelope는 유지하되 클라이언트에 드라이버 원문·SQL·파라미터를 싣지 않는다. 안전한 오류 코드/사유를 사용하고 요청 상관관계 ID로 운영 추적을 유지한다. 형식 보존은 비밀값 보존을 뜻하지 않는다.
- **별도 정책 릴리스:** 기존 API의 인증 주체를 `id + 현재 이메일 일치 + 액세스 용도`로 전환할지, PK만 사용하고 이메일 변경 후에도 토큰을 인정할지 먼저 결정한다. 계정 목록·ID 읽기 인가/탈퇴 행 노출, 페이징·정렬·빈 결과 룰, 로그인 오류 통합, PATCH `null` 및 중복 응답, 식별자 정규화·재사용도 같은 전환 PR에 끼워 넣지 않는다. 영향받는 호출자 확인, 계약 테스트, 호환되지 않는 경우 버전/전환 계획이 필요하다. Todos 전용 엄격한 주체 확인은 기존 라우트 마이그레이션과 독립적이다.

## 6. DB 호환성과 마이그레이션

[기존 리비전](../../app/database/migraions/versions/b2437a6523e3_first.py#L35-L81) `b2437a6523e3`과 경로 `app/database/migraions`는 바꾸지 않는다. 이 ID는 과거 전체 행 유일성이 있는 정의와 현재 비유일 인덱스 정의로 사용됐고, 과거 초기화 SQL로 만든 DB 여부도 미확인이다. **리비전 번호만으로 배포 DB의 구조를 보증할 수 없다.** 각 환경의 PK/컬럼 타입·null 허용 여부·인덱스/유일 제약·트리거·식별자 중복 건수를 읽기 전용으로 확인하고, 실제 정의가 지원 범위에 있는지 확인한다. 중복 보고에는 계정 식별자 원문을 남기지 않는다.

- **구현 기준:** 체크인된 DDL의 `users.id INTEGER PRIMARY KEY`와 `TIMESTAMPTZ`를 기준으로 삼는다. 현재 비유일 인덱스 DB와 확인된 과거 전체 유일성 DB를 테스트한다. 배포 조사에서 이 범위를 벗어난 PK/타입/시간대 또는 지원하지 않은 초기화 SQL 변형이 나오면 그 환경의 전환을 멈추고 지원/정규화 방법을 결정한다. 여러 DDL을 실행 중 자동 감지해 분기하는 어댑터는 만들지 않는다.
- 계정 구조 전환은 **DDL 없이** 기존 `users`와 해시를 읽고 쓴다. ORM 매핑은 기준 컬럼과 DB 생성값을 반영하고, ORM에만 있는 길이·유일성 가정을 신규 업무 규칙으로 삼지 않는다. `updated_at` 트리거와 시간대/nullable 차이는 통합 테스트로 확인한다. 애플리케이션이 테이블을 자동 생성하거나 배포 DB를 조용히 보정하지 않는다. 활성 이메일이 중복된 환경에서는 이메일 기반 인증의 행 선택이 보장되지 않으므로, 임의의 정렬로 동작을 재정의하지 않고 데이터와 정책을 확인할 때까지 기존 인증 의존성의 전환을 보류한다.
- Todos의 `owner_id`는 기준 `users.id`에 맞춘 `INTEGER`다. FK를 포함한 테이블은 **새 추가형 Alembic 리비전**이 도입한다. Todos ORM은 `owner_id`를 스칼라로 매핑하며 FK를 위해 Accounts ORM이나 메타데이터를 import하지 않는다. 신설 DB와 지원하는 기존 DB 양쪽에서 업그레이드하고 기존 계정 행이 바뀌지 않는지 확인한다. 테이블 준비 → 새 앱 배포 순서다. 코드 롤백은 테이블을 남기는 방식이며, 데이터가 생긴 뒤 자동 downgrade로 삭제하지 않는다.
- `users` 유일성 강화는 Todos와도 별도 변경이다. 탈퇴 후에 식별자를 재사용할 정책이면 활성 행에만 제약을 두는 안, 재사용을 금지하면 전체 행 제약 안을 검토한다. 배포별 기존 제약의 정의와 중복을 확인하고 소유자 승인 아래 정리한 후 **후속 리비전**을 설계한다. 전역 제약을 활성 행 제약으로 교체할 때 보호 공백이 없어야 한다. 마이그레이션 재실행·부분 실패 복구·제약 적용 후 구버전 앱 동작을 확인하기 전에는 무조건적인 앱 롤백 가능성을 가정하지 않는다.

## 7. 단계별 전환과 검증 게이트

| 단계 | 변경 단위 | 통과 조건 |
| --- | --- | --- |
| 0. 기준선 | 전용 PostgreSQL과 독립 fixture. 기존 PATCH 테스트의 입력 덮어쓰기를 바로잡고 7개 엔드포인트 특성화. 환경별 스키마 조사. | 라우트 이름/상태/본문과 OpenAPI를 비교할 기준, 기존 토큰과 해시의 테스트 fixture, 지원할 DB 정의 확보. 기존 버그를 새 정책의 성공 조건으로 고정하지 않는다. |
| 1. 계정 코어·어댑터 | 새 `accounts` 모듈과 조립을 레거시 옆에 추가하고, 개발 의존성으로 `import-linter` 도입. | 계정 모듈의 import 계약, 프레임워크 없는 단위 테스트, 현재 Alembic 맨 처음 적용 및 확인된 역사적 DB 변형에 대한 저장소/트랜잭션 테스트 통과. 기존 라우트와 스키마 불변. |
| 2. 계정 전환 | 내 정보·목록·ID 읽기 → 로그인 → 가입 → 자기 수정 → 탈퇴 순. 경로별로 핸들러와 그 인증 의존성을 함께 갈아 끼운다. | 각 `(메서드, 경로)`의 활성 구현은 하나. 구/신 토큰·해시 교차 검증, rollback/동시 쓰기 테스트, 허용한 응답 예외만 차이. 문제가 생기면 해당 라우트 코드만 되돌린다. |
| 3. 레거시 제거 | 사용처가 사라진 서비스·저장소·응답 래퍼와 역방향 import 제거. Alembic 경로 불변. | 기존 HTTP 계약 테스트 및 경계 규칙 통과. 제거 대상 import와 중복 라우트가 없다. |
| 4. 할 일 예제 추가 | `todos` 모듈을 별도 단위로 도입. 추가형 리비전 검증/적용 후 신규 라우트 등록. | `accounts`–`todos` 독립성 검사 통과, 두 계정으로 소유권 분리, 계정 탈퇴 후 접근 차단, 중복 완료의 시각 보존, 타인 대상 404, 업그레이드 시 `users` 불변, 기존 7개 라우트 회귀 없음. |
| 별도 릴리스 | 승인된 계정/토큰/유일성 정책만 각각 출시. | 소비자·데이터 영향, 배포와 복구 절차, 새 계약을 항목별로 검증. |

표의 순서는 권장 배포 순서다. 할 일 도메인의 기술적 선행조건은 `authenticate_principal` 조립과 검증된 `users.id`뿐이다. 기존 계정 라우트의 전환 완료를 코드 의존성으로 두지는 않는다.

도메인 테스트는 `TodoTitle`, 상태 전이, 활성 계정 변경을 순수 객체로 검증한다. Application 테스트는 가짜 작업 단위와 저장소/해시/토큰으로 커밋 횟수, 토큰 생성·커밋 실패, 조회 결과를 확인한다. SQL 테스트는 전용 PostgreSQL에서 제약·잠금·트리거·실제 롤백을 확인하고, HTTP 테스트는 마이그레이션이 적용된 별도 테스트 DB와 앱 수명주기까지 검증한다. 런타임 의존성은 추가하지 않는다. `import-linter`는 개발·CI에서만 사용하며, 검사 범위는 [아키텍처 규칙 R7](ARCHITECTURE_RULES.md#r7-경계가-지켜지는지-검증한다)에 정의한다.
