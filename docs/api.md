# HTTP API

기본 API 접두사는 `/api/v1`이다. 현재 Accounts 7개, Todos 3개 작업이 앱에 등록된다. 아래 계약은 라우터와 실제 반환 코드를 기준으로 한다. 기본 접두사와 Accounts 인증 헤더는 앱 설정에서 변경할 수 있다. 실행 중인 앱의 Swagger UI(`/docs`), ReDoc(`/redoc`), `/openapi.json`도 API 탐색에 사용한다.

## 공통 계약

성공 JSON은 `message`(문자열)와 `data`(객체 또는 배열)로 구성된다. `Success[T]`는 데이터 타입을 드러내는 공통 모델이다. 모든 예시는 가상의 HTTP 본문이다.

```json
{
  "message": "Todo created.",
  "data": {
    "id": 1,
    "title": "Read the documentation",
    "created_at": "2025-01-01T00:00:00Z",
    "completed_at": null
  }
}
```

| 데이터 타입 | 실제 공개 필드 |
| --- | --- |
| 계정 | `id` (integer), `username` (string), `email` (string), `created_at`, `updated_at`, `deleted_at` (ISO 8601 문자열 또는 null) |
| 인증 성공 계정 | 계정 필드 + `token` (`access_token`, `token_type` 두 문자열; 발급된 `token_type`은 `bearer`) |
| 할 일 | `id` (integer), `title` (string), `created_at` (UTC ISO 8601 문자열), `completed_at` (UTC ISO 8601 문자열 또는 null) |

계정의 salt와 저장된 해시, 할 일의 `owner_id`는 성공 응답에 없다. 계정 `DELETE`의 타임스탬프는 기존 UTC 오프셋(`+00:00`) 표기를 보존한다. 다른 Accounts 및 Todo 응답은 UTC 시각에 `Z`를 사용한다. Accounts의 OpenAPI `UserResponse`는 v1 호환을 위해 데이터 union과 `detail` 선언을 보존한다. 실제 성공 본문에는 `detail`이 없다. 선언된 오류 상태와 실제 오류 본문도 일부 다르므로 이 문서의 핸들러 근거와 HTTP 테스트를 함께 확인한다.

근거: [Accounts schemas](../app/modules/accounts/presentation/v1/schemas.py), [Todos schemas](../app/modules/todos/presentation/v1/schemas.py), [공통 응답 모델](../app/schemas/message.py), [HTTP 계약 테스트](../tests/test_http_contract.py).

### 인증

| 표기 | 요청 조건 |
| --- | --- |
| 공개 | 인증 헤더를 요구하지 않는다. |
| 계정 읽기 | 기본 `Authorization: bearer <access_token>`. Accounts는 설정된 헤더와 정확한 접두사(기본 소문자 `bearer`), 정확히 두 부분으로 나뉘는 공백 분리 형식(`split(" ")`)을 검사한다. v1 호환 읽기 정책을 적용한다. |
| 계정 쓰기 | 같은 헤더 형식. 토큰의 ID/email과 활성 계정이 일치해야 하며 쓰기 트랜잭션에서 다시 확인한다. |
| Todos | `Authorization: Bearer <access_token>`. 엄격 주체 인증, 활성 계정 확인 및 소유자 ID를 사용한다. |

토큰 발급은 가입과 로그인에서 수행한다. 정책 차이는 [기능](features.md#인증-정책)에 있다. 실제 토큰이나 비밀번호를 예시 또는 로그에 넣지 않는다.

### 오류

| 본문 형태 | 상태와 의미 |
| --- | --- |
| `{"detail": "<reason>"}` | HTTPException의 일반 오류. Accounts 인증 403 또는 활성 계정 불일치 400, Todos 인증 401, 미존재 404, 저장소 500. |
| `{"detail": [{"type": "...", "loc": ["body", "title"], "msg": "..."}]}` | 422. 요청 파싱·필드 검증과 Todo 제목 규칙 오류. 공개 필드는 type, loc, msg만 허용한다. 입력값, ctx, url을 되돌려 보내지 않는다. |
| `{"app_exception": "Response4XX", "context": {"reason": "..."}}` | Accounts의 기존 업무 오류(400/404). |
| `{"app_exception": "AppExceptionCase", "context": {"reason": "Database error", "code": "database_error"}}` | Accounts의 타입화된 저장소 오류 500. |

Todos 인증 401은 `WWW-Authenticate: Bearer`를 포함한다. 지원하지 않는 HTTP 메서드의 405는 `Allow`를 보존한다. 특정 예외를 공통 핸들러가 렌더링하더라도 알 수 없는 내부 예외까지 위 형식으로 변환한다고 보장하지 않는다. 요청 본문 오류 및 기타 검증 순서에 따라 같은 요청의 실패 상태가 달라질 수 있다. 특히 Todo 라우터의 JSON 파싱은 인증 의존성보다 먼저 실행되고 파싱 후 소유자 의존성이 경로·쿼리·본문 검증보다 먼저 실행된다.

근거: [공통 핸들러](../app/api/errors.py), [기존 예외](../app/utils/app_exceptions.py), [Accounts 오류 매핑](../app/modules/accounts/presentation/v1/errors.py), [Todo 라우터](../app/modules/todos/presentation/v1/router.py), [인증 연결부](../app/api/v1/router.py).

## Accounts API

모든 경로는 기본 접두사를 포함한다. JSON에서 string으로 선언된 이메일과 비밀번호 등은 별도 이메일 형식 또는 비밀번호 강도 검증이 있는 것으로 해석하지 않는다.

| 메서드 | 경로 | 인증 | 입력 | 성공 |
| --- | --- | --- | --- | --- |
| GET | `/api/v1/auth/info` | 계정 읽기 | 없음 | 200, 계정; `The user who matched with token.` |
| POST | `/api/v1/auth/signin` | 공개 | JSON: `email`, `password` (string, 둘 다 필수) | 200, 인증 성공 계정; `Signed in successfully.` |
| POST | `/api/v1/auth/signup` | 공개 | JSON: `username`, `email`, `password` (string, 모두 필수) | 201, 인증 성공 계정; `Signed up successfully.` |
| GET | `/api/v1/users` | 공개 | query `skip` (integer, 기본 0), `limit` (integer, 기본 100) | 200, 계정 배열; `Filtered users.` |
| GET | `/api/v1/users/{user_id}` | 계정 읽기 | path `user_id` (integer, 필수) | 200, 계정; `The user who matched with ID.` |
| PATCH | `/api/v1/users` | 계정 쓰기 | JSON: `username`, `email`, `password` (string 또는 null, 각 필드 선택) | 200, 계정; `Updated user data successfully.` |
| DELETE | `/api/v1/users` | 계정 쓰기 | 없음 | 200, 탈퇴 계정; `Deleted user successfully.` |

| 작업 | 대표 오류와 동작 |
| --- | --- |
| 인증 정보 | 403 누락·잘못된 헤더/자격 증명, 400 활성 계정 없음, 타입화된 저장소 오류 500 |
| 로그인 | 400 email에 대응하는 활성 계정 없음 또는 잘못된 비밀번호(`Response4XX`), 422 요청 검증, 500 타입화된 읽기 오류 |
| 가입 | 400 활성 계정 중복(`Response4XX`), 422 요청 검증, 500 타입화된 DB 오류 |
| 목록 | 404 빈 페이지(`Response4XX`), 422 정수 파싱 오류, 500 저장소 오류 등. `limit=0`은 빈 페이지다. 별도의 nonnegative HTTP 검증은 없으며 음수 페이징은 DB에서 실패할 수 있다. 탈퇴 행을 포함하며 정렬 보장이 없다. |
| ID 조회 | 403/400 호출자 인증 실패, 404 대상 없음(`Response4XX`), 422 path 검증 실패, 500 타입화된 DB 오류. 대상이 자신의 계정일 필요는 없다. |
| 수정 | 403/400 인증 또는 활성 계정 불일치, 422 요청 검증, 500 타입화된 DB 오류. 요청의 `id`는 수정 대상을 결정하지 않는다. 누락 필드는 그대로 두고 명시적 null은 username/email의 DB 제약 오류를 일으킬 수 있다. |
| 탈퇴 | 403/400 인증 또는 활성 계정 불일치, 500 타입화된 DB 오류. 물리 삭제가 아니며 기존 행과 할 일이 남는다. |

Sources: [auth.py](../app/modules/accounts/presentation/v1/auth.py), [users.py](../app/modules/accounts/presentation/v1/users.py), [schemas.py](../app/modules/accounts/presentation/v1/schemas.py), [auth_header.py](../app/modules/accounts/presentation/v1/auth_header.py), [계정 HTTP 테스트](../tests/api/v1/).

## Todos API

모든 작업은 Todos 인증 정책을 요구한다. `owner_id`는 본문이나 query가 아닌 인증 결과에서 가져온다.

| 메서드 | 경로 | 입력 | 성공 |
| --- | --- | --- | --- |
| POST | `/api/v1/todos` | JSON: `title` (string, 필수) | 201, 할 일; `Todo created.` |
| GET | `/api/v1/todos` | query `skip` (integer ≥ 0, 기본 0), `limit` (integer 1–100, 기본 50) | 200, 할 일 배열; `Todos listed.` |
| POST | `/api/v1/todos/{todo_id}/complete` | path `todo_id` (integer > 0, 필수), 본문 없음 | 200, 할 일; `Todo completed.` |

| 작업 | 대표 오류와 동작 |
| --- | --- |
| 생성 | 401 인증 실패, 422 필드/제목 검증, 500 DB 오류. 제목은 앞뒤 공백 제거 후 1–120자이며 NUL 및 UTF-8 인코딩 불가 문자열은 거부한다. |
| 목록 | 401/422/500. 자기 행만 ID 내림차순으로 반환하며 빈 목록은 200과 `data: []`다. |
| 완료 | 401/422/500 및 404 `Todo not found`(미존재·타인 소유를 동일하게 처리). 재완료는 200으로 기존 완료 시각을 반환한다. |

Todos에서 유효하지 않은 자격 증명의 401은 `{"detail": "Invalid credentials"}`, 타입화된 DB 오류 500은 `{"detail": "Database error"}`다. 인증 중 DB 읽기 오류 역시 500으로 전달된다. Todo 제목 업무 오류는 HTTP 422의 detail 배열을 반환한다.

근거: [router.py](../app/modules/todos/presentation/v1/router.py), [schemas.py](../app/modules/todos/presentation/v1/schemas.py), [Todo HTTP 테스트](../tests/test_todos_http.py), [실제 앱 인증 테스트](../tests/test_todos_app.py).

## 변경 이력

- 2026-12-18: 최초 작성. 실제 v1 응답과 선언된 OpenAPI의 차이 포함.
