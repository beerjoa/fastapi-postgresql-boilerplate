# 기능과 업무 규칙

Accounts와 Todos의 사용 사례, 저장 경계, 중요한 예외를 설명한다. HTTP 입력·응답 형식은 [API](api.md), DB 제약은 [데이터베이스](database.md)가 소유한다.

## Accounts

계정은 `deleted_at is None`일 때 활성 상태다. 탈퇴는 행을 물리적으로 제거하지 않고 탈퇴 시각을 기록한다. `Account`는 불변 도메인 모델이고 저장된 자격 증명은 별도 `Credential`로 표현한다.

| 기능 | 처리 및 예외 | 근거 |
| --- | --- | --- |
| 가입 | 활성 계정 중 username 또는 email이 정확히 일치하면 중복 오류. 값을 정규화하지 않는다. 비밀번호에 salt를 결합해 해시하고 새 계정을 저장한다. 토큰 생성과 결과 구성 이후 커밋한다. 토큰 생성 실패 시 커밋하지 않는다. | `AccountUseCases.sign_up`, `SqlAlchemyAccountRepository.has_active_duplicate`, `add` |
| 로그인 | email로 활성 계정을 찾고 저장된 자격 증명을 읽는다. 읽기 세션을 닫은 후 비밀번호를 검증한다. 성공하면 JWT를 발급한다. 계정이 없거나 비밀번호가 틀리면 오류. | `sign_in`, `find_sign_in_account`, `LegacyPasswordHasher` |
| 인증된 계정 정보 | v1 호환 토큰을 해석하고 email에 일치하는 활성 계정을 조회한다. ID claim과 조회 행 ID가 같은지는 이 읽기 정책에서 검사하지 않는다. | `resolve_legacy_account`, `find_active_by_email` |
| 계정 목록 | 인증 없이 공개 필드만 조회한다. 탈퇴 행도 포함하고 별도 정렬을 보장하지 않는다. 결과가 비어 있으면 HTTP 계층에서 404로 변환한다. | `list_accounts`, `list_page` |
| ID 조회 | 호출자를 v1 읽기 정책으로 인증한 후 대상 ID를 별도로 조회한다. 대상과 호출자가 같을 필요는 없으며 탈퇴한 대상 행도 조회된다. | `get_account_by_id`, `get_by_id` |
| 수정 | 토큰의 ID/email로 활성 계정을 검증한 후 쓰기 UoW에서 같은 조건을 잠금 상태로 재검증한다. 요청된 변경 필드만 갱신한다. 누락 필드는 `UNSET`, 명시적 null은 별도로 취급한다. 변경 없는 요청도 커밋하되 UPDATE는 하지 않는다. 비어 있거나 null인 비밀번호는 변경하지 않는다. username/email의 명시적 null은 DB 제약 오류가 될 수 있다. | `authenticate_account_write`, `update_me`, `lock_active_by_id`, `update` |
| 탈퇴 | 쓰기 UoW에서 토큰의 ID/email과 활성 상태를 재검증하고 행을 잠근 뒤 DB `now()`로 `deleted_at`을 설정한다. 기존 할 일 데이터는 남는다. | `delete_me`, `deactivate` |

소스: [domain/model.py](../app/modules/accounts/domain/model.py), [application/use_cases.py](../app/modules/accounts/application/use_cases.py), [infrastructure/persistence.py](../app/modules/accounts/infrastructure/persistence.py), [infrastructure/passwords.py](../app/modules/accounts/infrastructure/passwords.py).

가입 시 활성 계정의 중복을 검사하지만 현재 마이그레이션은 username/email의 유일성을 DB 제약으로 강제하지 않는다. 과거 인덱스 변형과 동시성 경계는 [데이터베이스](database.md)에 설명한다. 수정은 가입과 같은 선행 중복 검사를 하지 않는다. 현재 동작을 보편적인 유일성 보장으로 해석하지 않는다.

## 인증 정책

발급 토큰은 `id`, `username`, `email`, `sub=access`, `exp`를 포함하며 HS256으로 서명한다. 소스의 발급 유효시간은 30분이다. 키는 설정에서 앱을 거쳐 어댑터에 주입한다.

| 정책 | 인증에 사용하는 정보 | 적용 |
| --- | --- | --- |
| v1 호환 읽기 | 서명·토큰 해석 후 email에 일치하는 활성 계정. `exp`는 필수가 아니며 `sub`는 확인하지 않고 identity claim coercion을 허용한다. | `/auth/info`, 계정 ID 조회의 호출자 인증 |
| v1 호환 쓰기 | 위 호환 디코딩 후 ID의 활성 행과 email 일치 확인. 쓰기 시 잠금 후 재검증. | 계정 수정·탈퇴 |
| 엄격 주체 인증 | 서명, 필수 `exp`와 `sub=access`, 엄격한 타입의 identity claim, 현재 시각보다 큰 정수 `exp`, ID와 email에 일치하는 활성 행 | Todos |

소스: [tokens.py](../app/modules/accounts/infrastructure/tokens.py), [use_cases.py](../app/modules/accounts/application/use_cases.py), [API 인증 연결부](../app/api/v1/router.py). 호환 경로는 신규 보호 기능을 위한 권장 검증 정책이 아니며, 예를 들어 비정상적인 `exp` 타입에서 모든 예외를 인증 오류로 매핑하지는 않는다. JWT denylist나 로그아웃 경로는 구현되어 있지 않다. 계정 탈퇴 뒤 요청은 활성 계정 확인에서 차단된다. email 변경 뒤 이전 email을 담은 토큰도 활성 행 확인에 실패할 수 있다. 키 회전 시 기존 토큰은 다시 발급받아야 한다.

## Todos

할 일의 소유자는 인증된 계정 ID다. 요청 본문의 `owner_id`를 소유권에 사용하지 않는다. 할 일에는 제목, 생성 시각, 완료 시각이 있다. 완료 시각이 없으면 미완료 상태다.

| 기능 | 처리 및 예외 | 근거 |
| --- | --- | --- |
| 생성 | 제목 앞뒤 공백 제거. 1–120자, NUL 없음, UTF-8 인코딩 가능 조건을 검사한다. 주입된 시각으로 생성하고 자신의 ID로 저장 및 커밋한다. 부적합 제목은 저장하지 않는다. | `TodoTitle`, `TodoUseCases.create` |
| 목록 | 인증된 소유자의 행만 ID 내림차순으로 읽는다. 결과가 없으면 빈 배열. DB에서 표현할 수 없는 큰 offset(2⁶³ 이상)은 빈 목록으로 처리한다. | `list_owned` |
| 완료 | 인증된 소유자와 ID 조건으로 행을 잠근다. 최초 완료만 시각을 저장하고 커밋한다. 이미 완료된 행은 기존 시각을 반환하고 저장·커밋하지 않는다. 없는 ID와 타인 소유 ID는 구분하지 않는다. 2³¹ 이상의 ID도 찾을 수 없는 것으로 처리한다. | `Todo.complete`, `TodoUseCases.complete`, `get_owned_for_update`, `save_completion` |

소스: [domain/model.py](../app/modules/todos/domain/model.py), [application/use_cases.py](../app/modules/todos/application/use_cases.py), [infrastructure/persistence.py](../app/modules/todos/infrastructure/persistence.py). 계정 삭제가 할 일을 연쇄 삭제하지 않고, 모든 후속 Todo 요청은 활성 계정 인증을 거친다. DB FK는 물리 삭제를 제한한다.

## 검증 위치

- 순수 업무 규칙: [test_todos_domain.py](../tests/test_todos_domain.py), [test_todos_use_cases.py](../tests/test_todos_use_cases.py), [test_accounts_acc01.py](../tests/test_accounts_acc01.py), [test_accounts_acc03.py](../tests/test_accounts_acc03.py)
- HTTP와 기존 계약: [tests/api/v1/](../tests/api/v1/), [test_todos_http.py](../tests/test_todos_http.py), [test_todos_app.py](../tests/test_todos_app.py), [test_http_contract.py](../tests/test_http_contract.py)
- DB 잠금·소유권·마이그레이션: [test_todos_persistence.py](../tests/test_todos_persistence.py), [test_todos_migration_todo02.py](../tests/test_todos_migration_todo02.py), 계정 수정·탈퇴 HTTP 통합 테스트

## 변경 이력

- 2026-12-18: 최초 작성.
