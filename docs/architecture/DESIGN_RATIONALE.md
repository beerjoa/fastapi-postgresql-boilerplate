# 현재 아키텍처의 설계 근거와 변경 제약

기준: `41ba965` (2024-03-14). 현재 동작과 호출 경로는 [AS_IS.md](AS_IS.md)에 정리했다. 이 문서는 `HEAD`에 도달 가능한 커밋 30개, #20·#21의 로컬 작업 브랜치 원본 커밋, 관련 GitHub PR 본문·댓글·리뷰와 연결 이슈, README·테스트·구현을 대조해 **왜 지금의 구조가 되었는지** 분석한다. 외부 소비자, 실제 배포 DB, 실행 환경은 조사하지 않았다. 테스트는 실행하지 않았으며, 테스트 관련 기술은 코드에 작성된 검증 범위를 뜻한다.

- **확인 — 기록**: 작성자가 이슈·PR·커밋·README에서 밝힌 목적.
- **확인 — 구현**: diff·현재 코드·테스트에서 확인한 변화나 동작. 그것만으로 설계 의도까지 확인되지는 않는다.
- **추론 / 미확인**: 자료가 설명하지 않는 이유 또는 변경 시 예상되는 결과. 유지·개선 판단은 현재 분석의 권고이지 과거 작성자의 결정이 아니다.

## 1. 현재 구조가 만들어진 과정

| 시기 | 확인 — 기록·구현 | 추론 / 기록의 한계 |
| --- | --- | --- |
| 2022-03, Docker DB와 실행 가능한 예제 (`643fa87`, `1f19620`, `ac30ef4`) | [이슈 #3]은 PostgreSQL을 Docker로 실행한다는 목표를, [PR #9]는 DB 연결·`users` CRUD·테스트·오프라인 Swagger/ReDoc·커스텀 로거를 명시했다. 초기 라우터는 범용 CRUD 모듈을 직접 호출했다. | 계정 기능은 프레임워크·DB 연결법을 보여 주는 예제로 읽힌다. 별도 도메인 모듈이나 분산 경계가 검토됐다는 근거는 없다. |
| 2022-03~05, 서비스 계층과 응답 공통화 (`8b17f98`, `2035581`, `bf40fa4`) | [이슈 #10]은 CRUD 기반 서비스 구조와 커스텀 결과·예외를, [이슈 #13]은 반복되는 응답 처리 코드를 서비스 데코레이터로 줄이겠다고 명시했다. [PR #11]에서 서비스가 CRUD를 호출하는 구조가 생겼고 [PR #14]에서 `@return_service`가 들어왔다. | 이 분리의 근거는 유스케이스와 공통 코드의 정리다. 서비스가 HTTP 응답을 영구 소유해야 한다거나 프레임워크 독립성이 목표였다는 기록은 없다. |
| 2022-05, 요청 상관 ID (`777c7ce`) | [PR #12]의 목적은 “To make it simple to retrieve all logs from a single HTTP request.”였다. 현재 앱도 상관 ID 미들웨어를 등록한다. | 유지할 것은 요청 단위 로그 추적성이다. 현 로거 구성 전체를 그대로 유지해야 하는 근거는 아니다. |
| 2022-07~08, 비동기 전환 (`b7445e5`, `4ad732c`, `91ac73d`) | [이슈 #15]/[PR #16]은 DB 클라이언트 교체와 비동기 CRUD를 목표로 했다. `asyncpg`, 비동기 세션·CRUD 호출, dev/prod/test 설정 분리가 이 시기에 들어왔다. | HTTP→DB 비동기 호출은 명시적 선택이다. 부하 측정, 풀 크기, 환경별 DB 물리 분리에 관한 결정은 확인하지 못했다. |
| 2022-11~12, 마이그레이션·계정 인증·저장소 분리 (`22615f7`, `14f5b24`) | [이슈 #4]/[PR #18]은 Alembic 도입을 명시했다. 첫 revision은 `users` 및 타임스탬프/트리거를 정의했다. [PR #20]의 스쿼시 본문과 원본 `4e4a270`, `73409aa`, `9ae20b7`, `643750f`는 스키마, 세션 로딩, 서비스/저장소·의존성·토큰 인증, `/auth/info`의 토큰 사용자 사용을 각각 기록한다. 기존 범용 CRUD가 `UsersRepository`로 대체됐다. | 계정 인증과 삭제 상태가 단순 CRUD를 넘어선 시점에 저장소가 계정에 특화됐다. 이메일을 토큰 조회 키로 택한 이유, 삭제 행의 조회 정책, 인가 범위, 트랜잭션 소유권 기준은 기록에서 확인되지 않는다. |
| 2023-01, 실행법과 테스트 재정리 (`470bdb6`) | [PR #21]의 원본 `7db68ee`는 테스트 이동·비동기 테스트 도구 추가를, `e067036`은 DB 초기화 스크립트 제거 이유를 “for only using the DB migration tool”로 명시했다. 테스트는 앱 lifespan과 비동기 HTTP 클라이언트를 쓰도록 바뀌었다. README는 컨테이너 시작 후 `alembic upgrade head`를 별도 명령으로 안내한다. | 스키마 생성 경로를 하나로 통일한 것은 명시적이다. 마이그레이션을 영구적으로 수동 실행해야 한다거나 테스트에서 DB를 공유해야 한다는 요구는 확인되지 않는다. |
| 2024-03, 런타임 갱신과 DB 오류 매핑 (`41ba965`) | [이슈 #22]/[PR #23]은 Python·주요 패키지와 린트 도구를 갱신했다. 커밋에는 `Add db error handler`가 명시되고, 저장소 예외 매핑 도입과 삭제 시각을 `func.now()`로 바꾼 diff도 확인된다. | 패키지 갱신은 분명하지만, 각 DB 오류의 HTTP 의미나 삭제 시각 계산 방식에 대한 별도 설계 결정은 찾지 못했다. |

PR #6·#8·#9·#11·#12·#14·#16·#18·#20·#21·#23에서 공개 댓글·리뷰 본문은 확인되지 않았다. 특히 #20·#21은 PR 본문도 비어 있어 스쿼시 본문과 로컬 원본 커밋을 우선 근거로 삼았다. [README.md](../../README.md#L31-L56)는 이 프로젝트를 재사용할 수 있는 FastAPI/PostgreSQL 베이스로 소개하고, 계층·DI·인증·문서·스키마 검증을 기능으로 명시한다. 이는 구조의 목표를 뒷받침하지만 개별 쿼리나 상태 코드의 선택 이유까지 설명하지는 않는다.

## 2. 유지할 설계 결정

| 유지할 것 | 확인된 근거 | 유지 범위와 이유 |
| --- | --- | --- |
| **얇은 라우터, 유스케이스와 영속성의 분리** | [이슈 #10], #20 `9ae20b7`, [README의 계층·DI](../../README.md#L50-L56). | 입력·인증 조립, 계정 정책, SQL 실행의 책임을 분리한다. 한 `users` 테이블을 공유하는 Auth/Users 라우터를 별도 데이터 소유 도메인으로 나눌 근거는 없다. 현재 구현의 `Service → API dependency` 역참조까지 유지할 필요는 없다. |
| **비동기 DB 접근과 요청 단위 세션 생성** | [이슈 #15], `91ac73d`, #20 `73409aa`, [세션 의존성](../../app/api/dependencies/database.py#L10-L29). | 드라이버까지 이어지는 비동기 경로와 세션 수명 경계는 유지한다. `app.state.pool` 이름, 풀 수치, 저장소 내부 커밋은 별개의 결정이다. |
| **마이그레이션을 통한 단일 스키마 변경 경로** | [이슈 #4], `22615f7`, #21 `e067036`, [README 실행 절차](../../README.md#L94-L101). | 컨테이너 초기화 SQL이나 ORM 자동 생성으로 별도 스키마를 만들지 않는다. 수동/배포 단계 자동화 여부는 별도로 판단한다. |
| **인증된 계정 기준의 자기 수정·삭제** | #20 `9ae20b7`에서 임의 ID 기반 쓰기를 토큰 사용자 기반으로 바꿈. [현재 쓰기 라우트](../../app/api/v1/users.py#L57-L89), [HTTP 테스트](../../tests/api/v1/test_users.py#L157-L190). | 클라이언트가 보낸 대상 ID가 아니라 서버가 해석한 현재 계정에 쓰기를 제한한다. 현재 토큰 클레임·조회 키·오류 형식과는 구분한다. |
| **응답 중복 제거, 요청 추적, HTTP 통합 검증** | [이슈 #13], [PR #12], #21 `7db68ee`, [테스트 fixture](../../tests/conftest.py#L19-L51). | 반복 매핑을 한 경계에서 처리하고, 요청 단위 로그를 연결하며, 앱 기동부터 DB까지 통합 경로를 검증한다. HTTP 응답을 서비스에서 조립하거나 상태를 테스트 간 공유하는 방식은 유지 대상이 아니다. 오프라인 API 문서가 필요하다면 [PR #9]의 목적을 보존하되 `/docs` 등록은 별도로 검증한다. |

## 3. 개선할 결정과 예상 부작용

| 우선 검토 | 확인된 상태·도입 경로 | 권고 및 변경 시 예상 부작용 (추론) |
| --- | --- | --- |
| **출력 경계와 민감 필드** | #14의 목표는 응답 중복 제거였다. #20부터 삭제 응답의 `data`에 ORM 객체를 직접 인코딩한다. [서비스](../../app/services/users.py#L185-L197)와 [결과 래퍼](../../app/utils/service_result.py#L9-L59)는 출력 스키마만으로 민감 필드를 제외했다고 볼 수 없는 구조이며, [삭제 테스트](../../tests/api/v1/test_users.py#L181-L190)는 메시지만 검증한다. 실제 노출은 실행 검증하지 않았다. | 삭제 응답에서 외부에 허용한 필드만 명시하고 다른 응답에도 계약 테스트를 추가한다. `data` 형식과 오류 envelope가 바뀌면 소비자가 영향받을 수 있다. 민감 필드는 호환성을 이유로 보존하지 않는다. |
| **토큰과 계정 정체성** | #20은 JWT를 도입했다. 현재 [토큰](../../app/core/token.py#L10-L48)에 `id`·`username`·`email`이 있지만 [현재 사용자 조회](../../app/api/dependencies/auth.py#L74-L97)는 이메일에 의존하며, [수정 스키마](../../app/schemas/user.py#L46-L49)는 이메일 변경을 허용한다. | 안정적인 식별자와 활성 계정 조건을 기준으로 인증을 검토한다. 이메일 변경 후 기존 토큰을 계속 인정할지, 폐기할지를 먼저 정해야 한다. 조회 키만 바꾸면 토큰 수명 중 권한 유지의 의미도 달라질 수 있다. |
| **삭제 행과 읽기 인가 정책** | #20에서 물리 삭제를 `deleted_at` 갱신으로 바꿨다. 이메일/중복 확인은 활성 행만 보지만 [ID·목록 조회](../../app/database/repositories/users.py#L17-L58)는 그렇지 않다. 목록은 공개, ID 조회는 인증만 요구한다([라우터](../../app/api/v1/users.py#L17-L54)). 이 조합을 선택한 명시적 근거는 없다. | 삭제 행의 가시성, 식별자 재사용, 다른 계정 조회의 허용 범위를 먼저 결정한다. 조회 필터나 인증 요구를 바꾸면 목록 결과·페이지 경계·빈 목록 `404`의 빈도와 기존 호출의 접근 가능 여부가 달라진다. 소프트 삭제 자체를 감사·복구 요건으로 단정하지 않는다. |
| **유일성·스키마 정합성** | 첫 migration `22615f7`은 `username/email`을 고유하게 정의했다. `4e4a270`(#20)은 같은 revision ID를 두고 인덱스를 비고유로 바꿨고, ORM에는 `unique=True`를 넣었다. 현재 가입은 사전 중복 확인 후 따로 삽입하며 수정에는 같은 검사가 없다([서비스](../../app/services/users.py#L99-L111), [저장소](../../app/database/repositories/users.py#L60-L85)). 비고유 전환 이유는 기록에 없다. | 활성 행만의 고유성인지 전체 행 고유성인지 정한 뒤 기존 DB와 데이터 중복을 확인하고 후속 revision으로 반영한다. 삭제 후 재가입을 지원하려면 전체 고유성 제약은 동작을 바꾼다. DB 제약 도입 시 충돌은 쓰기 시점에도 생기므로 가입·수정 모두 API 오류 매핑과 검증이 필요하다. |
| **트랜잭션 소유권** | 비동기 전환 당시 범용 CRUD가 이미 `commit()`을 했다(`91ac73d:app/services/crud/base.py`). #20이 같은 방식을 특화 저장소로 가져왔다. 현재 쓰기 메서드는 `commit → refresh`를 수행하고, 가입 토큰은 커밋 뒤 생성된다([저장소](../../app/database/repositories/users.py#L60-L95), [가입 서비스](../../app/services/users.py#L99-L124)). #23의 [오류 처리기](../../app/database/repositories/base.py#L18-L41)는 DB 오류를 매핑하지만 그 자리에서 롤백하지 않는다. | 저장소별 커밋은 단건 CRUD 시절의 연속으로 보이며, 복수 쓰기 원자성까지 보장하려는 설계였다는 근거는 없다. 유스케이스 단위 경계로 이동한다면 실패한 commit이 성공 응답 뒤로 밀리지 않도록 하고, ID/트리거 값을 읽는 flush·refresh 시점, 테스트 fixture의 커밋 의존성, 충돌 오류 매핑을 함께 검증한다. |
| **서비스와 HTTP 어댑터 분리** | [서비스](../../app/services/users.py#L1-L37)가 API의 `Depends`와 HTTP 응답에 의존하며, [결과 래퍼](../../app/utils/service_result.py#L1-L59)와 [유틸 재노출](../../app/utils/__init__.py#L1-L14)에는 상호 import가 있다. README의 계층 구분과 실제 import 방향은 다르다. | 유스케이스는 명시적 인자와 결과를 사용하고 HTTP 매핑은 바깥에 둔다. 형식만 바꾸려는 리팩터링이라면 `status`, `message`, `data`, `{app_exception, context}`와 `{detail}`이 의도치 않게 바뀌지 않도록 한다. HTTP 외 실행 경로가 당장 필요하다는 뜻은 아니다. |
| **테스트 격리와 실행 수명** | #21은 lifespan/비동기 HTTP 도구를 도입했다. 그러나 [테스트 fixture](../../tests/conftest.py#L19-L85)는 앱 세션 팩토리를 교체하고 여러 테스트가 DB 상태를 공유한다. [test DB 기본값](../../app/core/settings/test.py#L10-L16)은 dev/prod 기본값과 같고, [갱신 테스트](../../tests/api/v1/test_users.py#L157-L180)는 dict 전개 순서 때문에 새 username을 보내지 않는다. [종료 핸들러](../../app/database/events.py#L20-L25)의 정리는 주석 상태다. | 별도 테스트 DB와 독립 fixture, 운영과 동일한 마이그레이션 경로를 먼저 마련한다. 순서 의존 테스트는 개별 실행에서 실패할 수 있어 격리 변경과 함께 손봐야 한다. 세션·엔진 정리 방식 변경은 앱 테스트의 lifespan과 fixture 정리 경로를 함께 확인한다. |

## 4. 레거시와 하위 호환성: 무엇을 먼저 확인할 것인가

1. **배포 DB — 같은 revision이 같은 스키마를 뜻하지 않을 수 있다.** `22615f7`과 #20 `4e4a270`은 둘 다 `b2437a6523e3`이지만 고유성 정의가 다르다. #21 전에는 DB 컨테이너의 초기화 스크립트도 존재했다. 어느 경로로 만들어진 DB가 남아 있는지는 미확인이다. 기존 revision을 또 수정하기보다 인덱스·컬럼·트리거와 데이터 중복을 실제 DB에서 확인한 뒤 후속 migration을 설계한다. [현재 DDL](../../app/database/migraions/versions/b2437a6523e3_first.py#L20-L76), [현재 ORM](../../app/models/user.py#L8-L26), [Alembic 설정](../../app/database/migraions/env.py#L15-L44)을 대조한다. `alembic.ini`의 `migraions` 경로 오타도 현재 실행 경로 일부이므로 이름만 바꾸지 않는다.
2. **HTTP 계약 — 오래된 API는 이력이고, 현재 계약은 별도로 검증해야 한다.** `91ac73d`의 `POST /api/v1/users`, `PUT /api/v1/users/{user_id}`, `DELETE /api/v1/users/{user_id}`는 #20에서 가입 및 토큰 사용자 기준 쓰기 API로 대체됐다. 현재 별도 호환 라우트는 없다. #21은 라우트 이름을 정비했고 [현재 테스트](../../tests/api/v1/test_users.py#L35-L71)는 `app.url_path_for()`를 사용한다. 따라서 라우트 이름 변경은 내부 호출·테스트를, 메서드·경로·상태·응답 본문 변경은 HTTP 소비자를 각각 확인해야 한다. 외부 사용자가 실제로 어떤 계약에 의존하는지는 미확인이다.
3. **인증·계정 데이터 — 배포 시 토큰과 저장된 해시를 따로 고려한다.** [설정](../../app/core/settings/app.py#L22-L27) 및 [인증 파서](../../app/api/dependencies/auth.py#L16-L69), [JWT 구현](../../app/core/token.py#L10-L48)이 헤더·접두어·토큰 형식의 기준이다. 형식·서명 키를 바꾸면 유효한 기존 토큰도 만료 전에 영향받을 수 있다. [ORM](../../app/models/user.py#L21-L26)과 [스키마](../../app/schemas/user.py#L23-L32)의 해시 코드를 합칠 때도 기존 `salt`/`hashed_password` 검증은 보존한다. 형식 자체를 바꿀 때는 재해싱이나 재인증 전략을 구분한다.
4. **실행 설정 — 문서에 적힌 명령과 실제 분리 수준은 다르다.** [README](../../README.md#L69-L108)는 `.env`, `.db.env`, Compose, 별도 migration/test 명령을 제공한다. `APP_ENV=test` 설정 클래스가 존재한다고 테스트 DB가 자동으로 분리되지는 않는다. DB URL 분리 시 CI·로컬 fixture와 마이그레이션 대상을 함께 맞춘다. 기본 비밀 값과 개발 편의 설정은 호환을 보장할 계약이 아니며, 운영에서 실제로 쓰이는 설정은 배포 기록 없이는 확인할 수 없다.

**결론:** 근거가 뚜렷한 선택은 재사용 가능한 계층 구조, 응답 중복 제거, 요청 추적, 비동기 CRUD, Alembic을 통한 스키마 관리다. 반면 서비스의 HTTP 결합, 저장소별 커밋, 삭제 행의 가시성, 이메일 기반 토큰 조회는 구현의 연속성은 확인되지만 그대로 유지해야 할 의도는 확인되지 않는다. 변경 전에는 **현재 HTTP 계약과 배포 DB의 실제 스키마**를 먼저 확인한다. 그 다음 응답의 민감 필드 제한과 계정·삭제 정책을 명확히 하고, 경계 리팩터링은 동작을 고정하는 테스트와 함께 진행하는 편이 안전하다.

## P0 결정 기록

### BASE-01과 BASE-02. 새 테스트 DB에서 현행 계약을 고정한다

테스트는 매 실행 새로 만든 빈 PostgreSQL DB를 사용한다. URL과 승인 이름을 따로 설정한다. 대상 검증을 마친 뒤 Alembic을 적용하고, 테스트마다 행과 시퀀스를 초기화한다. 앱의 실제 시작·종료 핸들러를 사용한다. 기존 로컬 테스트는 `/var/logs/app` 쓰기 권한 때문에 앱 초기화에 실패했으므로 테스트에서만 로그 경로를 임시 디렉터리로 바꿨다. 런타임 설정은 그대로 둔다.

현재 스키마와 과거 유일 인덱스 변형에서 동일한 HTTP 테스트를 실행한다. 합성 토큰과 해시는 테스트에서만 생성한다. 응답과 DB를 다시 읽어 PATCH가 실제로 새 이름을 저장하는지 확인한다. 공개 목록의 삭제 행 노출과 PATCH의 명시적 `null` 오류는 현행 동작으로 기록한다. P0에서 정책을 바꾸지 않는다.

### DB-01. 같은 리비전도 카탈로그로 구분한다

승인된 테스트용 PostgreSQL 14.23에서 현재 마이그레이션과 `22615f7`의 원본 마이그레이션을 서로 다른 빈 DB에 적용했다. 두 DB의 리비전은 모두 `b2437a6523e3`이다. 기존 리비전과 앱 스키마 코드는 수정하지 않았다.

| 확인 항목 | 현재 마이그레이션 | `22615f7` 원본 |
| --- | --- | --- |
| `id` | `INTEGER NOT NULL`, `PRIMARY KEY (id)` | 동일 |
| 식별자·비밀번호 컬럼 | `username`, `email`, `salt`는 `TEXT NOT NULL`. `hashed_password`는 nullable `TEXT`. | 동일 |
| 시각 컬럼 | 세 컬럼 모두 `TIMESTAMPTZ`. `created_at`만 `NOT NULL`. | 동일 |
| 식별자 인덱스 | `ix_users_username`, `ix_users_email`은 비유일 B-tree. | 동일 이름의 전체 행 유일 B-tree. |
| 갱신 트리거 | 활성 `update_user_modtime`이 `UPDATE` 전에 `updated_at`을 갱신. | 동일 |
| 활성 중복 식별자 그룹 | 빈 스키마에서 양쪽 모두 0건. 합성 양성 대조군에서는 username·email 각 1그룹을 검출했고 삭제 행은 제외했다. | 빈 스키마에서 양쪽 모두 0건. |

[읽기 전용 조사 SQL](DB_01_READ_ONLY.sql)은 승인된 읽기 전용 계정의 `psql -X -v ON_ERROR_STOP=1 -f docs/architecture/DB_01_READ_ONLY.sql` 세션에서만 사용한다. 활성 중복은 식별자별 그룹 수로 기록한다. 원문은 내보내지 않는다. `public.users`나 `public.alembic_version`이 없다면 조회는 실패하며, 이력을 별도로 확인한다. 배포 환경의 접속 대상과 권한은 확인되지 않아 조회하지 않았다. 로컬에서 재현한 두 정의는 검증 후보이며, 배포 DB의 지원 판정은 카탈로그와 중복 건수를 확인할 때까지 보류한다.

### SAFE-01. HTTP 응답에서만 민감한 내부 값을 제거한다

`DELETE /api/v1/users`는 기존 200과 메시지를 유지한다. `data`는 공개 계정 필드 여섯 개만 반환한다. 삭제 전후의 타임스탬프 문자열 형식을 보존하기 위해 공개 DTO를 Python 값으로 변환한 뒤 기존 인코더로 직렬화한다. 삭제 여부, DB 행 보존, 후속 인증의 결과는 그대로다.

저장소 `DatabaseError`는 기존 500과 `app_exception`·`context` 객체를 유지한다. `context.reason`과 `context.code`는 고정 문구 `Database error`와 `database_error`를 반환한다. 드라이버 메시지·오류 코드·SQL·파라미터는 내보내지 않는다. 정상 경로, 잘못된 요청·인증, 다른 예외 매핑, 운영 로그 설정은 변경하지 않았다. 두 보안 예외를 되돌려 이전 내부 값을 다시 반환하는 빌드는 롤백에 사용하지 않는다.

## P1 결정 기록

### ACC-01. 공개 목록에 필요한 열만 조회한다

목록 어댑터는 SQLAlchemy의 조회 표현식으로 `users`의 공개 열 여섯 개만 읽는다. 계정 조회에 레거시 ORM을 재사용하면 인증·해시 코드와 연결되고, 목록에 필요 없는 자격 증명 열까지 읽게 된다. 새 테이블을 선언하거나 DDL을 적용하지 않고 기존 드라이버의 시각 값을 그대로 받아, 어댑터에서 엔티티로, Application에서 `AccountView`로 변환한다.

조립에는 기존 세션 팩토리를 사용한다. 작업 단위는 호출마다 새 세션을 열고 읽기 후 커밋하지 않고 정리한다. `import-linter`는 개발·CI에만 추가한다. 기존 런타임 패키지 버전은 유지한다. 이 작업만 적용할 때는 HTTP 등록이 바뀌지 않는다.

### ACC-02. 공개 목록 한 경로만 교체한다

신규 라우터는 조립부가 제공한 유스케이스를 호출하고, 나머지 여섯 라우트는 기존 저장소·서비스를 사용한다. 웹 경계에서만 기존 `UserResponse`·`UserOutData`와 공용 HTTP 오류 헬퍼를 재사용한다. 이 호환 장치로 OpenAPI의 모델 이름, `Z` 타임스탬프 표기, 본문 키를 유지한다. 새 import 계약은 웹 계층이 목록 어댑터나 레거시 저장소에 직접 연결되는 것을 막는다.

공개 조회, 미정렬, 삭제 행 포함, 빈 목록 404와 음수 페이징의 비-JSON 500은 호환 동작이다. 별도 정책 결정 없이 바꾸지 않는다. 빈 목록은 더 이상 `ServiceResult`를 거치지 않아 그 래퍼의 오류 로그를 남기지 않는다. HTTP 응답은 동일하다.

롤백 단위는 `ACC-02` 전체다. 이 커밋을 되돌리면 등록뿐 아니라 제거된 목록 전용 레거시 호출도 복구된다. `ACC-01`, 공용 세션 팩토리 및 P0의 응답 보호를 되돌리거나 DDL을 실행할 필요가 없다.

[이슈 #3]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/issues/3
[이슈 #4]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/issues/4
[이슈 #10]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/issues/10
[이슈 #13]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/issues/13
[이슈 #15]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/issues/15
[이슈 #22]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/issues/22
[PR #9]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/9
[PR #11]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/11
[PR #12]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/12
[PR #14]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/14
[PR #16]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/16
[PR #18]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/18
[PR #20]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/20
[PR #21]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/21
[PR #23]: https://github.com/beerjoa/fastapi-postgresql-boilerplate/pull/23
