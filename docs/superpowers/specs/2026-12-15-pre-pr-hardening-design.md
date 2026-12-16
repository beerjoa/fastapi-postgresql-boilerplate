# PR 전 개선 작업 설계

기준 커밋은 `3c9df13`이다. 이 문서는 개선 범위와 검증 기준을 정한다. 구현, 푸시, PR 생성은 하지 않았다.

## 범위와 완료 기준

- **PR 전 필수:** `.db.env`를 빌드 컨텍스트에서 제외한다. 같은 더미 파일이 기존 앱 이미지에는 들어가고 수정한 이미지에는 들어가지 않는 것을 확인한다. `.db.env`를 사용하는 PostgreSQL 런타임 경로는 유지한다.
- **별도 변경:** 현재 로깅 변경은 이번 PR에서 제외한다. 포함 범위가 바뀌면 전용 테스트, 두 스키마 회귀, 실제 Compose 로그 검증을 먼저 통과한다.
- **PR 생성 후:** GitHub Actions의 두 PostgreSQL 매트릭스와 import 검사 결과를 실제 PR 커밋에서 확인한다. 로컬 Docker 결과와 별도로 기록한다.
- **후속 개선:** Poetry 통일은 의존성 갱신 없이 Dockerfile만 바꾼다. 클린 빌드와 기본 명령, Compose 실행을 검증한다.

네 작업은 따로 검토할 수 있다. 예상 작업량은 이미지 제외 20~45분, 로깅을 포함할 경우 30~60분, 원격 CI 확인 10~30분, Poetry 정렬 30~60분이다. 이미지 다운로드, 빌드, Actions 대기는 환경에 따라 더 길어질 수 있다. 이미지 경계는 기존/수정 이미지의 파일을 직접 확인하고, 로그 경로는 실제 요청으로 확인한다. YAML 판독이나 로컬 pytest는 원격 CI를 대신하지 않는다.

같은 작업 트리의 미커밋 로깅 변경을 테스트 기준선에 섞지 않는다. 기준선과 후보는 해당 커밋에서 만든 별도 임시 빌드 컨텍스트를 사용한다. Compose 검증은 별도 프로젝트 이름, 컨테이너 이름, 루프백 포트, 신규 볼륨을 쓴다. 실제 자격 증명 파일이나 기존 스택·볼륨은 읽거나 복사하거나 삭제하지 않는다. API, PostgreSQL `16.15`, Alembic 이력 및 `poetry.lock`은 바꾸지 않는다.

## PR-01. `.db.env`를 이미지에서 제외

**현행.** [README](../../../README.md#L68-L75)는 `.db.env`를 만들도록 안내한다. [`.dockerignore`](../../../.dockerignore#L5-L8)의 `.db.env.*`는 끝의 점이 없는 `.db.env`와 일치하지 않는다. [Dockerfile](../../../Dockerfile#L23-L29)은 전체 빌드 컨텍스트를 `/data/backend`에 복사한다. 이 구성에는 파일이 포함될 수 있지만, 실제 자격 증명의 노출을 확인한 것은 아니다.

**설계.** `.dockerignore`에 `.db.env`를 한 줄 추가한다. 기존 `.env`, `.env.*`, `.db.env.*` 규칙과 PostgreSQL 서비스의 [`env_file`](../../../docker-compose.yml#L34-L38)은 유지한다. Dockerfile에서 복사 후 삭제하는 방식은 빌더로 전송되는 파일과 이전 이미지 레이어를 막지 못하므로 쓰지 않는다. 현재 `.dockerignore`의 미커밋 `logs/` 줄은 PR-02 소유다. 이 변경과 함께 스테이징하지 않는다.

**검증.** 깨끗한 임시 소스에 더미 `.db.env`, `.env`, `.db.env.local`과 무해한 대조 파일을 둔다. 실제 Dockerfile의 `base` 대상을 변경 전후에 각각 빌드한다. 마운트 없이 이미지를 실행해 `/data/backend/.db.env`가 기존 이미지에 있고 수정 이미지에는 없는지 확인한다. 양쪽에서 기존 제외 파일은 없고, 대조 파일과 앱 파일은 있어야 한다. 파일 내용을 출력할 필요는 없다. 이어서 더미 설정을 사용한 격리 Compose 프로젝트에서 PostgreSQL이 `.db.env`를 받아 healthy가 되고, Alembic head가 `3f8d2a6c9b41`이며 앱 `/docs`가 HTTP 200을 반환해야 한다. 기존 이미지에서도 `.db.env`가 없다면 재현이 실패한 것이므로 빌드 대상과 입력 경로부터 확인한다.

## PR-02. 로깅 변경을 분리하고 검증

**현행.** 미커밋 변경은 로그 경로를 `/var/logs/app`에서 `<프로젝트 루트>/logs/access.log`로 바꾼다. [`CustomizeLogger.make_logger`](../../../app/utils/custom_logging.py#L35-L49)는 설정 파일 위치를 기준으로 상대 경로를 계산한다. [기존 신규 테스트](../../../tests/test_logging.py#L8-L31)는 다른 작업 디렉터리에서도 파일이 생성되는지 확인하는 형태다. [통합 테스트 fixture](../../../tests/conftest.py#L56-L74)는 파일 경로를 임시 절대 경로로 바꾼다. 지난 402개씩의 제품 회귀에는 이 미커밋 변경을 포함하지 않았다.

**설계.** 이번 PR에는 로깅 변경을 넣지 않는 것을 기본으로 한다. 별도 작업에서 상대 경로만 설정 파일 기준으로 해석하고 절대 경로 오버라이드는 그대로 사용한다. 로그 레벨, 형식, stdout, rotation, retention은 유지한다. `logs/`는 이미지에 복사하지 않는다. Compose에서 로그 디렉터리를 새로 마운트하거나 컨테이너 재생성 후 파일 로그 보존을 보장하지 않는다. 작업 트리의 로깅 파일과 `logs/` 줄은 그대로 보존한다.

**검증.** 기존 테스트를 실제로 실행하고, 격리된 임시 프로젝트에서 다른 현재 작업 디렉터리를 사용해도 프로젝트의 `logs/access.log`에 기록되는지 확인한다. 절대 경로 오버라이드는 지정한 임시 디렉터리에만 기록되어야 한다. 격리 Compose에서 테스트용 요청 한 건을 호출하고 그 요청의 로그가 컨테이너 stdout과 `/data/backend/logs/access.log`에 남는지 본다. 앱이 시작됐거나 빈 파일이 생겼다는 것만으로 통과시키지 않는다. 로깅을 PR에 넣는다면 그 커밋으로 두 스키마 회귀와 import 계약을 다시 실행한다. 테스트 실패가 로깅 변경에 한정되면 변경을 별도 작업으로 남기고 PR-01과 묶지 않는다.

## PR-03. 첫 GitHub Actions 실행 확인

**현행.** [Tests 워크플로](../../../.github/workflows/tests.yml#L1-L56)는 PR과 `main` push를 대상으로 한다. `import-contracts`와 `postgres` 매트릭스 `current`, `historical_unique_indexes`가 있다. 로컬에서 두 스키마가 각각 402개 테스트를 통과했고 import 계약 13개가 유지됐다. 원격 워크플로 결과로 확인한 것은 아니다. 현재 로컬 `main` 트리에는 이 워크플로가 없다.

**설계.** PR 전에는 워크플로를 바꾸지 않는다. 사용자 승인으로 PR을 연 뒤 PR 번호, head SHA, `actions/checkout`이 실제로 가져온 merge SHA, Actions run 링크를 기록한다. [기본 `pull_request` 실행은 병합 결과를 검사한다](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#pull_request). 최신 PR에 대응하는 run에서 세 잡이 모두 실제로 실행되고 통과해야 한다. 테스트가 건너뛰어졌거나 이전 run만 녹색인 경우는 통과가 아니다. 첫 실행 권한이나 러너가 막혀 있으면 미검증 상태로 남긴다.

**실패 처리.** Actions 로그에서 서비스 시작, Poetry 설치, DB 준비와 Alembic, pytest 중 최초 실패 단계를 구분한다. 서비스가 초기화 중 일찍 healthy가 된 증거가 있는 경우에만 Compose처럼 TCP `pg_isready`로 바꾸는 최소 수정안을 검토한다. 원인 확인 없이 시간을 늘리거나 테스트를 끄지 않는다. 수정이 필요하면 이 작업의 변경으로만 분리하고 새 PR 커밋에서 세 잡을 다시 확인한다.

## PR-04. Poetry 2.4.1로 통일

**현행.** [Dockerfile](../../../Dockerfile#L9-L30)은 Poetry `1.8.2`, [CI](../../../.github/workflows/tests.yml#L16-L22)와 [`poetry.lock`](../../../poetry.lock#L1)은 `2.4.1`이다. 이전 Docker 빌드는 성공했으나 잠금 파일 호환 경고가 발생했다. Dockerfile 기본 명령이 `poetry shell`인데, [Poetry 2에서는 이 명령이 플러그인으로 이동했다](https://python-poetry.org/docs/cli/#shell). [Compose](../../../docker-compose.yml#L13-L25)는 이 기본 명령을 사용하지 않고 `poetry run uvicorn`으로 덮어쓴다.

**설계.** 별도 변경으로 Dockerfile의 Poetry를 `2.4.1`로 고정한다. 기본 `base` 이미지는 `poetry run sh`로 바꿔 대화형 셸 용도를 유지한다. 새 셸 플러그인이나 Poetry 버전 공유 스크립트는 추가하지 않는다. `poetry install --no-interaction`의 패키지 설치 계약과 Compose 실행 명령을 그대로 둔다. `--no-root`로 조용히 우회하거나 잠금 파일을 다시 만들지 않는다. 첫 원격 CI가 녹색이어도 Compose용 Poetry 검증을 대신하지 않는다.

**검증.** PR-01을 포함한 기준 이미지의 버전과 빌드 경고를 기록한다. 후보 이미지는 클린 빌드에서 `poetry --version`이 `2.4.1`을 반환하고 기존 잠금 파일 호환 경고 없이 설치를 완료해야 한다. 기본 명령으로 셸에 들어가고 설치된 앱 패키지를 import할 수 있는지 확인한다. README 순서대로 격리 Compose를 시작해서 Alembic head와 `/docs`, Accounts·Todos의 인증된 요청을 각각 확인한다. 잠금 파일이나 의존성을 바꿔야 통과할 경우 이 작업은 미완료로 남기고 원인을 별도로 검토한다.

## PR-05. Accounts 전용 파일을 모듈 안으로 이동

**현행.** 계정 전용 HTTP 스키마와 기존 인증 헤더 파서는 앱 공통 위치에 있다. 비밀번호 해시 구현은 `app/core/`에 있지만 Accounts의 `LegacyPasswordHasher`만 호출한다.

**설계.** 다음 세 파일을 옮기고 호출부의 import를 갱신한다. 이전 경로에 재노출 모듈은 두지 않는다.

| 이전 경로 | 새 경로 |
| --- | --- |
| `app/schemas/user.py` | `app/modules/accounts/presentation/v1/schemas.py` |
| `app/api/dependencies/auth_header.py` | `app/modules/accounts/presentation/v1/auth_header.py` |
| `app/core/security.py` | `app/modules/accounts/infrastructure/security.py` |

공용 응답 스키마 `app/schemas/message.py`, 라우터 조립부 `app/api/v1/__init__.py`, `app/database/migraions/`는 제자리에 둔다. 요청·응답 필드, 인증 동작, 기존 해시 형식은 바꾸지 않는다.

**검증.** 이동 전후 전체 OpenAPI가 같아야 한다. PostgreSQL 16.15의 두 스키마 변형에서 HTTP·기존 해시 호환 회귀를 실행하고 import 계약을 확인한다.

## 실행 순서와 변경 제외 항목

1. PR-05의 소유권에 맞춰 Accounts 파일을 옮기고 계약을 검증한다.
2. PR-01의 더미 파일, 대조 파일, 기준 이미지를 준비한다. 기존 이미지에서 재현한 뒤 `.db.env` 제외 한 줄만 적용하고 검증한다.
3. PR-02를 PR diff에서 제외했는지 확인한다. 포함하기로 결정한 경우에만 별도 작업 단위로 변경하고 검증한다.
4. 승인 후 PR을 생성한다. PR-03을 실제 Actions 결과로 판정한다.
5. PR-04를 별도 변경으로 검증한다. PR-01과 PR-04의 이미지 검증을 같은 변경에 묶지 않는다. 그래야 실패가 파일 제외 때문인지 Poetry 때문인지 구분할 수 있다.

검증 기록에는 대상 커밋, 실행 대상, 결과를 남긴다. 판정은 `VERIFIED`, `NOT VERIFIED`, `INCONCLUSIVE` 중 하나로 적는다. PR-05는 이미지 검증과 독립적으로 판정한다. PR-01의 새 이미지, PR-02의 로깅 회귀, PR-03의 원격 CI, PR-04의 Poetry 후보 이미지는 아직 검증하지 않았다.
