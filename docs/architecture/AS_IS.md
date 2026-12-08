# 백엔드 아키텍처 현황 (AS-IS)

> 기준: 커밋 `41ba965`, 애플리케이션 버전 `0.3.0`. 앱 진입점에서 실제로 등록하는 라우트와 그 호출 경로를 추적하고, 설정·마이그레이션·테스트 소스와 대조했다. 운영 DB와 배포 환경은 조사 범위에 포함하지 않았으며 서버·마이그레이션·테스트는 실행하지 않았다. 아래 테스트 매핑은 정적 분석이며 성공 여부나 라인·분기 커버리지를 뜻하지 않는다.

## 1. 시스템 개요와 도메인 경계

이 저장소는 **사용자 계정 하나를 구현한 FastAPI/PostgreSQL 보일러플레이트**다. `/auth`와 `/users`는 두 도메인이 아니라 같은 `User`와 `users` 테이블을 다루는 두 API 묶음이다. 인증은 자격 증명 확인, JWT 발급, 요청 주체 식별을 맡고, 계정 관리는 조회·수정·탈퇴를 맡는다. 가입은 `/auth`에 배치되어 있지만 실제 쓰기는 계정 저장소가 수행한다. 별도 인증 DB, 조직·테넌트, 역할·권한 모델, 이메일 확인, 비밀번호 재설정, 토큰 갱신·폐기 API는 현재 등록 경로에 없다.

| 경계 | 현재 책임 | 코드 근거 |
|---|---|---|
| 앱 조립 | 앱 설정을 로드해 라우터·예외 핸들러·미들웨어·수명주기 이벤트를 등록한다. | [app/main.py:28–84](../../app/main.py#L28-L84) |
| HTTP와 인증 | 요청 스키마와 경로를 정의하고 서비스·저장소를 주입한다. 보호 경로에서는 헤더와 토큰을 검사해 현재 `User`를 읽는다. | [app/api/v1/__init__.py:3–7](../../app/api/v1/__init__.py#L3-L7), [app/api/dependencies/auth.py:37–98](../../app/api/dependencies/auth.py#L37-L98) |
| 계정 유스케이스 | 중복·사용자 존재·비밀번호 검사 결과를 판단하고, 토큰 발급·저장소 호출·응답 구성을 조율한다. | [app/services/users.py:33–197](../../app/services/users.py#L33-L197) |
| 계정 저장 | `users` 조회 조건, 비밀번호 해시 생성 경로, 쓰기와 커밋을 구현한다. ORM 모델은 계정 상태와 자격 증명 컬럼을 매핑한다. | [app/database/repositories/users.py:9–95](../../app/database/repositories/users.py#L9-L95), [app/models/user.py:8–26](../../app/models/user.py#L8-L26) |
| 공통 인프라 | 환경 설정, DB 세션 팩토리, JWT·비밀번호 유틸, 예외 변환과 요청 상관관계 로깅을 제공한다. | [app/core/config.py:9–20](../../app/core/config.py#L9-L20), [app/database/events.py:12–27](../../app/database/events.py#L12-L27), [app/utils/custom_logging.py:54–89](../../app/utils/custom_logging.py#L54-L89) |

기본 API 접두사는 `/api/v1`이다. 앱이 제공하는 문서·OpenAPI·`/static`은 업무 API와 별개이며, `/static` 아래의 테스트 HTML과 문서 번들은 정적 자산이다. `get_current_user_auth(required=False)`의 선택 인증 경로는 정의되어 있지만 등록된 라우트에서는 사용하지 않는다. [app/core/settings/app.py:13–27](../../app/core/settings/app.py#L13-L27), [app/main.py:41–64](../../app/main.py#L41-L64), [app/api/dependencies/auth.py:101–116](../../app/api/dependencies/auth.py#L101-L116)

## 2. 활성 기능, 비즈니스 규칙과 API → DB 흐름

### 2.1 요청 처리 공통 경로

1. `create_app()`이 `/auth`·`/users` 라우터를 등록한다. DB 시작 핸들러는 비동기 엔진과 `sessionmaker`를 생성해 `app.state.pool`에 둔다. 이름과 달리 이 상태 값은 커넥션 풀 자체가 아니라 **세션 팩토리**다. [app/main.py:28–42](../../app/main.py#L28-L42), [app/main.py:78–84](../../app/main.py#L78-L84), [app/core/events.py:9–18](../../app/core/events.py#L9-L18), [app/database/events.py:12–17](../../app/database/events.py#L12-L17)
2. DB 의존성은 `async with pool() as session`으로 세션을 제공한다. `get_repository()`가 만드는 저장소는 각각 생성되지만 공통 하위 의존성 `_get_connection_from_session`을 사용한다. FastAPI의 기본 의존성 재사용을 전제로 하면 보호 경로의 인증 조회와 핸들러 저장소는 요청 안에서 같은 `AsyncSession`을 쓴다. PATCH·DELETE가 인증에서 얻은 ORM 인스턴스를 그대로 넘기는 이유다. [app/api/dependencies/database.py:10–29](../../app/api/dependencies/database.py#L10-L29), [app/api/dependencies/auth.py:68–92](../../app/api/dependencies/auth.py#L68-L92), [app/api/v1/users.py:57–89](../../app/api/v1/users.py#L57-L89)
3. 라우터가 입력·서비스·저장소를 연결한다. `@return_service`는 성공 내용을 `JSONResponse`에 담고 `handle_result`가 이를 그대로 반환한다. 서비스가 반환한 업무 예외는 `handle_result`에서 다시 raise한다. 등록된 핸들러의 응답은 `AppExceptionCase`의 `{app_exception, context}`와 HTTP·입력 검증 오류의 `{detail}`로 나뉜다. [app/utils/service_result.py:9–20](../../app/utils/service_result.py#L9-L20), [app/utils/service_result.py:44–59](../../app/utils/service_result.py#L44-L59), [app/main.py:66–76](../../app/main.py#L66-L76), [app/utils/app_exceptions.py:42–46](../../app/utils/app_exceptions.py#L42-L46), [app/utils/request_exceptions.py:8–16](../../app/utils/request_exceptions.py#L8-L16)

### 2.2 엔드포인트별 호출과 결과

| 기본 경로 | 인증 | 호출과 관찰된 규칙 | 쓰기 |
|---|---|---|---|
| `POST /api/v1/auth/signup` | 없음 | [가입 핸들러](../../app/api/v1/auth.py#L40-L60) → [`UsersService.signup_user`](../../app/services/users.py#L95-L123) → [`get_duplicated_user`와 `signup_user`](../../app/database/repositories/users.py#L35-L72). 비삭제 행의 `username` 또는 `email`이 일치하면 400. 아니면 해시 저장 후 JWT를 발급하고 201을 응답한다. | `INSERT` 후 commit·refresh |
| `POST /api/v1/auth/signin` | 없음 | [로그인 핸들러](../../app/api/v1/auth.py#L63-L83) → [`UsersService.signin_user`](../../app/services/users.py#L125-L164) → [email 조회와 비밀번호 검증](../../app/database/repositories/users.py#L13-L33). 비삭제 계정을 조회하고 비밀번호를 확인한다. 계정 없음과 비밀번호 불일치는 별도 업무 오류(400)이며 성공하면 JWT와 사용자 정보를 반환한다. 로그인 서비스의 `deleted_at` 검사에는 현재 저장소 구현으로 도달하지 않는다. | 없음 |
| `GET /api/v1/auth/info` | 필수 | [내 정보 핸들러](../../app/api/v1/auth.py#L18-L37) → [토큰 email로 비삭제 사용자 조회](../../app/api/dependencies/auth.py#L68-L98) → [`get_user_by_token`](../../app/services/users.py#L54-L71)이 전달받은 객체를 `UserOutData`로 직렬화한다. 서비스에서 추가로 조회하지 않는다. | 없음 |
| `GET /api/v1/users` | **없음** | [목록 핸들러](../../app/api/v1/users.py#L17-L35) → [`get_users`](../../app/services/users.py#L73-L93) → [`get_filtered_users`](../../app/database/repositories/users.py#L47-L58). `skip=0`, `limit=100`이 기본이고 별도 상한·정렬·삭제 필터가 없다. 결과가 비면 404다. 사용자 출력에는 email과 상태 타임스탬프가 포함된다. | 없음 |
| `GET /api/v1/users/{user_id}` | 필수 | [ID 조회 핸들러](../../app/api/v1/users.py#L38-L54) → [`get_user_by_id`](../../app/services/users.py#L33-L52) → [PK 조회](../../app/database/repositories/users.py#L17-L24). 인증용 조회와 별개로 대상 행을 읽으며, 소유권 검사나 삭제 필터는 없다. 없으면 404다. | 없음 |
| `PATCH /api/v1/users` | 필수 | [수정 핸들러](../../app/api/v1/users.py#L57-L72) → [`update_user` 서비스](../../app/services/users.py#L166-L181) → [`update_user` 저장소](../../app/database/repositories/users.py#L74-L86). 경로 ID가 아니라 인증된 `User`를 수정한다. 보내지 않은 필드는 제외하고, 비어 있지 않은 비밀번호는 재해시한다. email·username 변경 시 별도 중복 검사가 없다. | 행 수정 후 commit·refresh |
| `DELETE /api/v1/users` | 필수 | [탈퇴 핸들러](../../app/api/v1/users.py#L75-L89) → [`delete_user` 서비스](../../app/services/users.py#L183-L197) → [`delete_user` 저장소](../../app/database/repositories/users.py#L88-L95). 현재 계정의 `deleted_at`을 DB `now()`로 설정한다. 행을 지우지 않으며 이후 비삭제 email을 찾는 인증 경로에서는 그 행을 찾지 않는다. | soft delete 후 commit·refresh |

페이징 인자 정의는 [app/api/dependencies/users.py:4–8](../../app/api/dependencies/users.py#L4-L8), 사용자 출력 필드는 [app/schemas/user.py:10–20](../../app/schemas/user.py#L10-L20)에 있다. 가입·로그인 입력의 email과 password는 `str`이며 별도 이메일 형식·비밀번호 정책 검증은 선언되어 있지 않다. 수정 입력은 `None`을 허용하고 `exclude_unset=True`는 **미전송**만 제외한다. 따라서 명시적 `null`과 미전송은 다르다. 예를 들어 명시적으로 넘긴 `username`·`email`의 `null`은 DB의 `NOT NULL` 제약에 걸릴 수 있다. [app/schemas/user.py:35–55](../../app/schemas/user.py#L35-L55), [app/database/repositories/users.py:74–86](../../app/database/repositories/users.py#L74-L86)

### 2.3 인증과 계정 상태의 경계

- 발급 시 HS256을 사용하고 계정 액세스 토큰 만료는 30분이다. payload에 `id`, `username`, `email`, `exp`, `sub`가 들어가지만 요청 주체를 찾을 때 쓰는 것은 **email**이다. 검증 코드에는 `sub`가 액세스 토큰용 값인지 비교하는 분기가 없다. 토큰 상태를 따로 저장하지 않으므로 인증은 JWT 검증과 현재 계정 행 조회의 조합이다. [app/core/token.py:10–48](../../app/core/token.py#L10-L48), [app/api/dependencies/auth.py:68–98](../../app/api/dependencies/auth.py#L68-L98)
- 보호 경로는 기본적으로 `Authorization` 헤더의 `bearer` 접두사를 확인한다. 헤더가 없을 때는 상위 `APIKeyHeader`의 상태를 전달하고 오류 문구를 바꾼다. 접두사·토큰 오류에는 코드가 명시적으로 403을, 토큰의 email에 해당하는 비삭제 행이 없으면 400을 반환한다. [app/core/settings/app.py:23–27](../../app/core/settings/app.py#L23-L27), [app/api/dependencies/auth.py:19–55](../../app/api/dependencies/auth.py#L19-L55), [app/api/dependencies/auth.py:68–98](../../app/api/dependencies/auth.py#L68-L98)
- **삭제 정책은 조회별로 다르다.** 인증·로그인·가입 중복 판정에서는 삭제 행을 제외하지만 목록·ID 조회에서는 제외하지 않는다. 삭제 후 동일 식별자 재사용을 허용하려는 것인지는 코드만으로 확정할 수 없다. 지금의 술어와 ORM 유니크 선언이 서로 다른 규칙을 시사하며, 운영 정책과 구분해야 한다. [app/database/repositories/users.py:17–58](../../app/database/repositories/users.py#L17-L58), [app/models/user.py:16–17](../../app/models/user.py#L16-L17)

## 3. 의존관계 및 순환 참조

| 관점 | 확인된 방향과 결합 |
|---|---|
| 런타임 호출 | 앱 → 라우터 → 의존성과 `UsersService` → `UsersRepository` → `User` → PostgreSQL. 인증 의존성도 `UsersRepository.get_user_by_email`을 직접 호출한다. 인증과 계정 관리가 같은 데이터에 의존하지만, 서비스가 인증 라우터를 재호출하는 런타임 순환은 확인되지 않았다. |
| 계층 간 import | 라우터는 서비스에 의존하고, 서비스는 다시 `app.api.dependencies`에서 DB 주입 함수와 페이징 함수를 import한다. **계층 방향의 역전**이지 라우터 모듈과 서비스 모듈이 서로 import하는 순환은 아니다. [app/api/v1/users.py:1–15](../../app/api/v1/users.py#L1-L15), [app/services/users.py:1–29](../../app/services/users.py#L1-L29) |
| 패키지 순환 | 앱 Python 모듈 44개의 명시적 내부 import를 정적으로 매핑한 결과, `app.utils → app.utils.service_result → app.utils`가 확인됐다. `app.utils.__init__`이 먼저 `AppExceptionCase`를 재노출한 뒤 `service_result`를 import하므로 초기화 순서에 의존한다. 동적 import와 암묵적 패키지 초기화는 이 검사 범위 밖이다. [app/utils/__init__.py:1–14](../../app/utils/__init__.py#L1-L14), [app/utils/service_result.py:1–6](../../app/utils/service_result.py#L1-L6) |
| DB 관계 | 업무 테이블은 `users` 하나이고 저장소에 들어 있는 마이그레이션에는 FK가 없다. `update_updated_at_column()` 함수와 `update_user_modtime` 트리거가 `users.updated_at` 갱신을 담당한다. [app/database/migraions/versions/b2437a6523e3_first.py:20–32](../../app/database/migraions/versions/b2437a6523e3_first.py#L20-L32), [app/database/migraions/versions/b2437a6523e3_first.py:58–76](../../app/database/migraions/versions/b2437a6523e3_first.py#L58-L76) |

## 4. 트랜잭션 경계와 데이터 소유권

- **쓰기와 커밋의 소유자는 `UsersRepository`**다. `signup_user`, `update_user`, `delete_user`가 각각 `add → commit → refresh`를 실행한다. 서비스나 요청 의존성에는 유스케이스 전체를 감싸는 자동 커밋·롤백 경계가 없다. 읽기 경로에 명시적 `commit`은 없지만 이것이 DB 조회에 트랜잭션이 없다는 뜻은 아니다. [app/database/repositories/users.py:60–95](../../app/database/repositories/users.py#L60-L95), [app/api/dependencies/database.py:14–18](../../app/api/dependencies/database.py#L14-L18)
- **요청 수명과 원자성은 다르다.** 가입의 중복 조회와 INSERT 사이에 다른 요청을 막는 잠금이나 마이그레이션상의 유니크 제약이 없다. 반대로 커밋 이후의 `refresh`, 가입 토큰 발급, 응답 직렬화는 해당 커밋을 되돌리지 못한다. 현재 쓰기 유스케이스는 각각 커밋 한 번이지만, 복수의 쓰기 메서드를 호출하는 기능을 추가할 경우 같은 세션만으로 전체 원자성이 보장되지는 않는다. [app/services/users.py:95–123](../../app/services/users.py#L95-L123), [app/database/repositories/users.py:60–95](../../app/database/repositories/users.py#L60-L95)
- **오류 복구는 요청 끝 세션 정리에 의존한다.** `db_error_handler`는 `DatabaseError`를 500 업무 예외로 바꾸고 명시적 `rollback()`은 하지 않는다. 커밋되지 않은 트랜잭션의 정리는 세션 종료에 맡기며, 이미 성공한 커밋까지 되돌리는 구조는 아니다. 앱 세션은 `expire_on_commit=False`, `autoflush=True`로 설정되어 있다. [app/database/repositories/base.py:18–41](../../app/database/repositories/base.py#L18-L41), [app/database/events.py:12–17](../../app/database/events.py#L12-L17)
- **데이터의 논리적 소유자는 계정 기능**이다. 인증은 계정의 email, 비밀번호 해시·salt, `deleted_at`을 사용하고 별도 자격 증명·토큰 테이블을 소유하지 않는다. DB는 PK, 필수 컬럼, 타임스탬프 기본값과 갱신 트리거를 담당한다. 어떤 행을 활성 계정으로 취급할지는 DB 공통 정책이 아니라 저장소의 개별 쿼리가 결정한다. [app/models/user.py:8–26](../../app/models/user.py#L8-L26), [app/database/repositories/users.py:13–58](../../app/database/repositories/users.py#L13-L58)

### 4.1 마이그레이션과 ORM 모델의 차이

다음 표는 **저장소의 유일한 리비전을 적용했을 때의 선언**과 ORM 모델을 비교한 것이다. 현재 운영 DB가 이 스키마와 같다는 뜻은 아니다.

| 항목 | Alembic 리비전 | ORM 선언 | 영향 |
|---|---|---|---|
| `username`, `email` | `Text NOT NULL`, 비유니크 인덱스 | 각각 `String(32)`, `String(256)`, 둘 다 `NOT NULL UNIQUE` | 초기 마이그레이션에는 모델의 길이·유니크 제약이 없다. 수정과 동시 가입에서 중복이 생길 수 있고, email로 단건을 고르는 인증의 전제가 약해진다. |
| `salt`, `hashed_password` | `Text`; salt만 `NOT NULL` | 길이 제한이 있는 문자열; salt만 `NOT NULL` | 해시가 nullable인 선언과, 검증 함수가 해시 값을 기대하는 경로를 구분해야 한다. |
| `created_at` | timezone 포함, `NOT NULL`, `now()` 기본값 | timezone 옵션 없는 `DateTime`, `now()` 기본값, `NOT NULL` 미지정 | 타입과 null 허용 선언이 다르다. |
| `updated_at`, `deleted_at` | timezone 포함. `updated_at` 기본값과 갱신 트리거 존재 | timezone 옵션 없는 `DateTime`. 모델 자체에 갱신 동작 없음 | 마이그레이션 적용 DB가 `updated_at`을 관리한다. 모델 정의만으로 같은 동작을 재현하지 못한다. |

근거: [app/database/migraions/versions/b2437a6523e3_first.py:35–76](../../app/database/migraions/versions/b2437a6523e3_first.py#L35-L76), [app/models/user.py:8–19](../../app/models/user.py#L8-L19), [app/models/common.py:5–9](../../app/models/common.py#L5-L9). `alembic.ini`의 실제 경로는 오타를 포함한 `app/database/migraions`이고 `env.py`는 `target_metadata = None`으로 둔다. 현재 설정은 모델 메타데이터를 통한 자동 비교를 구성하지 않으며, 기동 과정에서 마이그레이션을 적용하지 않고 README에 수동 적용을 안내한다. [alembic.ini:1–3](../../alembic.ini#L1-L3), [app/database/migraions/env.py:15–44](../../app/database/migraions/env.py#L15-L44), [README.md:94–101](../../README.md#L94-L101)

## 5. 프레임워크와 비즈니스 로직의 결합도

| 경계 | 현재 결합 | 변경·테스트에 미치는 영향 |
|---|---|---|
| 서비스 ↔ FastAPI/Starlette | 서비스 메서드가 `Depends` 기본값, HTTP 상태 상수, `jsonable_encoder`를 사용한다. 결과 래퍼가 HTTP 응답 객체를 만든다. 라우터는 저장소를 명시 전달한다. | HTTP 없이 서비스 호출은 가능하지만, 저장소를 직접 공급해야 하고 결과도 HTTP 계약의 영향을 받는다. `Depends` 기본값만으로 직접 호출 시 주입되지는 않는다. [app/services/users.py:1–52](../../app/services/users.py#L1-L52), [app/utils/service_result.py:9–20](../../app/utils/service_result.py#L9-L20) |
| 서비스 ↔ Pydantic/SQLAlchemy | 입력 스키마와 SQLAlchemy `User`가 서비스·저장소 경계를 넘고, 서비스가 `model_validate`와 `from_attributes`로 출력 스키마를 조립한다. 저장소는 `AsyncSession`의 쿼리·커밋 API를 직접 쓴다. | 조회·갱신 규칙을 실제 ORM 동작과 분리하기 어렵지만, 명시적인 저장소 매개변수는 좁은 대역을 주입할 수 있는 연결점이다. [app/schemas/user.py:10–32](../../app/schemas/user.py#L10-L32), [app/services/users.py:166–181](../../app/services/users.py#L166-L181), [app/database/repositories/users.py:74–86](../../app/database/repositories/users.py#L74-L86) |
| 자격 증명 ↔ 모델·스키마 | 가입은 `UserInDB.change_password`, 수정은 ORM `User.change_password`, 로그인은 `User.check_password`를 사용한다. 모델과 저장용 스키마 모두 salt·해시 유틸을 호출한다. | 같은 비밀번호 규칙이 서로 다른 계층의 두 타입에 구현돼 있다. JWT 발급 역시 별도 포트 없이 서비스에서 직접 호출한다. [app/core/security.py:7–16](../../app/core/security.py#L7-L16), [app/models/user.py:21–26](../../app/models/user.py#L21-L26), [app/schemas/user.py:23–32](../../app/schemas/user.py#L23-L32), [app/services/users.py:95–164](../../app/services/users.py#L95-L164) |
| 앱 수명주기 ↔ 설정·DB | 환경별 설정은 캐시되고 `app.core` import 때 전역 객체가 생성된다. 엔진은 앱 startup에서 만들고 UoW가 아니라 앱 상태에 세션 팩토리를 보관한다. | 테스트는 앱 팩토리로 인스턴스를 다시 만들 수 있지만, import 전 환경 설정 순서와 별도의 DB 연결·수명 주기를 관리해야 한다. [app/core/__init__.py:1–3](../../app/core/__init__.py#L1-L3), [app/core/config.py:9–20](../../app/core/config.py#L9-L20), [app/database/events.py:12–27](../../app/database/events.py#L12-L27) |

## 6. 중복 로직과 기술 부채

| 우선 확인 | 코드에서 관찰한 문제 | 영향·미확인 범위 |
|---|---|---|
| 계정 식별과 제약 | 가입만 중복 검사, 수정은 검사하지 않음, DB 리비전에는 유니크 제약 없음. 인증은 email 조회 결과의 첫 행을 사용한다. [app/database/repositories/users.py:26–45](../../app/database/repositories/users.py#L26-L45), [app/database/repositories/users.py:74–86](../../app/database/repositories/users.py#L74-L86) | email과 계정의 1:1 관계를 리비전이 강제하지 않는다. 변경 가능한 email을 인증 식별자로 쓰는 정책과 삭제 후 재사용 정책을 함께 확인할 필요가 있다. |
| 응답 필드 계약 | 다른 단건 응답과 달리 DELETE는 `UserOutData`가 아닌 ORM 객체를 `jsonable_encoder`에 직접 전달한다. 성공 응답은 이미 만든 `JSONResponse`를 반환해 `response_model`을 런타임 필터로 삼지 않는다. [app/services/users.py:166–197](../../app/services/users.py#L166-L197), [app/utils/service_result.py:44–50](../../app/utils/service_result.py#L44-L50) | 탈퇴 응답에서 저장 전용 필드가 제외된다는 보장이 코드에 드러나지 않는다. 기존 테스트도 응답 필드 집합을 검증하지 않아 실제 노출 여부는 실행으로 확인해야 한다. |
| 계정 가시성과 페이지 경계 | 공개 목록·인증된 ID 조회에 삭제 필터가 없고 ID 조회에는 소유권 조건도 없다. 목록은 정렬·limit 상한이 없고 비어 있으면 404다. [app/api/v1/users.py:17–54](../../app/api/v1/users.py#L17-L54), [app/database/repositories/users.py:17–24](../../app/database/repositories/users.py#L17-L24), [app/database/repositories/users.py:47–58](../../app/database/repositories/users.py#L47-L58), [app/services/users.py:73–93](../../app/services/users.py#L73-L93) | 의도된 공개 범위인지 확인이 필요하다. 페이지 순서가 계약으로 고정되어 있지 않고, 마지막 빈 페이지 처리도 일반 조회 결과와 다르다. |
| 비밀번호와 응답 구성 중복 | 모델·스키마의 해시/검증 로직이 겹치고 스키마의 `check_password`는 호출처가 없다. 서비스에 출력 변환과 응답 dict 조립이 반복되며 삭제 경로처럼 일부만 다르다. [app/models/user.py:21–26](../../app/models/user.py#L21-L26), [app/schemas/user.py:23–32](../../app/schemas/user.py#L23-L32), [app/services/users.py:33–197](../../app/services/users.py#L33-L197) | 보안 정책이나 응답 계약을 수정할 때 경로별로 누락될 수 있다. 비밀번호 검증은 비동기 저장소 메서드 안에서 동기 함수로 호출되며, 부하 영향은 측정하지 않았다. |
| 오류·자원·운영 기본값 | DB 래퍼가 원본 예외 체인에 접근하고 일부 정보를 클라이언트 오류에 포함한다. DB SQL echo가 고정되어 있고 종료 핸들러에는 실질적인 엔진 정리가 없다. 환경별 설정에 기본 시크릿·DB URL이 각각 정의되어 있다. [app/database/repositories/base.py:31–41](../../app/database/repositories/base.py#L31-L41), [app/database/events.py:12–27](../../app/database/events.py#L12-L27), [app/core/settings/prod.py:8–15](../../app/core/settings/prod.py#L8-L15) | 오류 응답·SQL 로그의 정보 범위와 운영 설정 주입을 점검해야 한다. 실제 운영 값과 로그 내용은 확인하지 않았다. |
| 미사용 분기·중복 초기화 | 로그인 서비스의 삭제 검사, 선택 인증 DI, 중복된 서비스 레벨 DI 기본값, 앱과 테스트의 세션 팩토리 생성이 남아 있다. [app/services/users.py:125–153](../../app/services/users.py#L125-L153), [app/api/dependencies/auth.py:101–116](../../app/api/dependencies/auth.py#L101-L116), [tests/conftest.py:22–41](../../tests/conftest.py#L22-L41) | 코드를 읽을 때 실제 경로와 선언된 경로를 구분해야 하며, 앱 세션 설정을 바꿔도 테스트의 덮어쓴 설정에는 자동 반영되지 않는다. |

### 6.1 실행 구성과 배포 범위

- 설정은 `APP_ENV`에 따라 dev·prod·test를 선택하며 미지정 기본값은 dev다. 앱의 DB URL과 Compose의 `.db.env`는 별도 입력이다. Compose는 `base` 이미지에 Uvicorn reload 명령을 지정하고 PostgreSQL `12.2-alpine`을 띄운다. `Dockerfile`의 `development`·`production` 타깃은 메시지 출력만 하므로, 이 파일만으로 운영 기동 방법을 판단할 수 없다. [app/core/settings/base.py:8–15](../../app/core/settings/base.py#L8-L15), [app/core/config.py:9–20](../../app/core/config.py#L9-L20), [docker-compose.yml:17–41](../../docker-compose.yml#L17-L41), [Dockerfile:25–40](../../Dockerfile#L25-L40)
- 앱은 CORS·correlation ID·Loguru를 등록한다. 설정에서 FastAPI에 문서 경로를 넘긴 뒤 같은 기본 경로에 커스텀 문서 핸들러도 등록하므로 실제로 어느 핸들러가 응답하는지는 실행 확인이 필요하다. 저장소에서 추적하는 CI 워크플로 설정은 확인되지 않았다. 외부 CI/CD의 유무는 알 수 없다. [app/core/settings/app.py:13–39](../../app/core/settings/app.py#L13-L39), [app/main.py:28–64](../../app/main.py#L28-L64), [app/utils/custom_logging.py:54–89](../../app/utils/custom_logging.py#L54-L89)

## 7. 기존 테스트 범위와 테스트 가능성

### 7.1 정적 테스트 매핑

테스트 함수 선언은 **11개**다. 1개는 [버전 상수 검사](../../tests/test_app.py#L4)이고, 나머지 10개는 ASGI 요청을 통해 앱과 PostgreSQL 접근 경로를 함께 검증하도록 작성됐다. 7개 업무 엔드포인트에 각각 최소 한 테스트가 있지만, 이는 분기 커버리지나 테스트 성공을 뜻하지 않는다.

| 기능 | 현재 테스트에 있는 검증 | 확인되지 않는 주요 계약 |
|---|---|---|
| 가입 | 201, 응답의 username·email, 중복 가입 400과 이유. [tests/api/v1/test_users.py:35–57](../../tests/api/v1/test_users.py#L35-L57) | 입력 구조 오류, username/email 각각의 충돌, 동시 가입, 삭제 계정 재가입, 마이그레이션 제약 |
| 로그인 | email 없음·비밀번호 불일치 400, 로그인 성공과 토큰 필드. [tests/api/v1/test_users.py:60–94](../../tests/api/v1/test_users.py#L60-L94) | 만료·폐기 정책, 삭제 계정의 로그인, 수정된 자격 증명의 재로그인 |
| 내 정보 | 토큰으로 조회한 사용자 ID·username·email. [tests/api/v1/test_users.py:97–111](../../tests/api/v1/test_users.py#L97-L111) | 헤더 없음, 형식·검증·만료 오류, 삭제 후 접근 |
| 목록 | 200, 메시지, `data`가 리스트인지 확인. [tests/api/v1/test_users.py:114–120](../../tests/api/v1/test_users.py#L114-L120) | 페이징·순서·빈 결과·삭제 계정 포함 여부, 허용 필드 |
| ID 조회 | 인증 후 성공 및 없는 ID 404. [tests/api/v1/test_users.py:123–154](../../tests/api/v1/test_users.py#L123-L154) | 인증 실패, 다른 계정과 삭제된 계정에 대한 조회 정책 |
| 수정 | 200, 메시지, ID 및 요청과 응답의 username·email 비교. [tests/api/v1/test_users.py:157–178](../../tests/api/v1/test_users.py#L157-L178) | 실제 이름·이메일 변경, 비밀번호 변경 효과, 중복·명시적 `null` 오류 |
| 탈퇴 | 200과 메시지. [tests/api/v1/test_users.py:181–190](../../tests/api/v1/test_users.py#L181-L190) | DB soft delete 상태, 이후 인증 거부, 응답에 저장 전용 필드가 없는지 |

`test_update_user`의 `{"username": "new_username", **created_random_user}`는 뒤쪽 fixture의 `username`으로 앞 값을 덮어쓴다. 검증도 그 합친 요청을 기준으로 하므로 테스트가 통과하더라도 이름이 바뀌었다는 증거가 아니다. [tests/conftest.py:68–75](../../tests/conftest.py#L68-L75), [tests/api/v1/test_users.py:163–178](../../tests/api/v1/test_users.py#L163-L178)

### 7.2 격리와 검증 지점

- **현재 통합 테스트는 DB와 실행 순서에 의존한다.** `APP_ENV=test`, `LifespanManager`, `HTTPX ASGITransport`를 사용하되 lifespan 실행 후 같은 설정 URL을 사용하는 테스트용 세션 팩토리로 교체한다. DB 초기화·마이그레이션·테스트별 트랜잭션 롤백은 fixture에 없다. dev와 test의 DB URL 기본값이 같으므로 실행 전 대상을 분리해야 한다. 가입 테스트가 module-scope dict에 ID를 넣고 로그인 테스트가 토큰을 채워 후속 조회·수정·탈퇴가 이용한다. 일부 테스트를 개별 실행하는 것은 전체 실행과 같은 전제 조건을 갖지 않는다. [tests/conftest.py:12–75](../../tests/conftest.py#L12-L75), [app/core/settings/dev.py:14–15](../../app/core/settings/dev.py#L14-L15), [app/core/settings/test.py:14–15](../../app/core/settings/test.py#L14-L15), [tests/api/v1/test_users.py:35–49](../../tests/api/v1/test_users.py#L35-L49), [tests/api/v1/test_users.py:84–102](../../tests/api/v1/test_users.py#L84-L102)
- **격리해서 검증할 수 있는 부분도 있다.** `create_app()`과 DB·인증 DI는 앱 단위 테스트에서 의존성을 바꿀 수 있는 지점이다. 서비스는 저장소 인자를 명시 전달하면 가짜 저장소로 분기와 커밋 전후의 호출 순서를 검증할 수 있다. 토큰·비밀번호 유틸은 DB 없이 검증할 수 있다. 현재 저장소에는 이런 단위 테스트가 없다. 반대로 마이그레이션과 모델의 차이, 실제 제약·트리거·쓰기 원자성은 별도의 PostgreSQL에서 검증해야 한다. [app/main.py:28–42](../../app/main.py#L28-L42), [app/api/dependencies/database.py:14–29](../../app/api/dependencies/database.py#L14-L29), [app/services/users.py:95–123](../../app/services/users.py#L95-L123), [app/core/token.py:16–48](../../app/core/token.py#L16-L48)
- **우선 검증할 계약:** 마이그레이션을 적용한 격리 DB의 계정 제약, 수정 후 실제 저장값과 로그인, 탈퇴 직후 토큰·조회 정책, 탈퇴 응답의 허용 필드. `coverage`·`pytest-cov`는 개발 의존성에 있지만 여기에서는 실행 결과와 수치를 확보하지 않았다. [pyproject.toml:38–44](../../pyproject.toml#L38-L44)
