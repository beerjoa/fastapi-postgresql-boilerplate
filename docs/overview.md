# 프로젝트 개요

FastAPI PostgreSQL Boilerplate(FPBP)는 Python으로 HTTP 백엔드를 개발할 때 사용하는 템플릿이다. 계정(Accounts)과 할 일(Todos)을 예제로 제공하여 기능 단위 모듈, 인증, 저장소, 트랜잭션, 테스트의 구성 방법을 보여 준다.

## 제공 범위

| 모듈 | 기능 | 데이터 |
| --- | --- | --- |
| Accounts | 가입, 로그인, 인증된 계정 확인, 계정 목록 및 ID 조회, 자기 계정 수정·탈퇴 | `users` |
| Todos | 자기 할 일 생성·목록·완료 | `todos` |

HTTP 클라이언트와 백엔드 사이의 접점은 기본 `/api/v1`이다. Swagger UI와 ReDoc은 API 탐색용이다. 별도 사용자용 프런트엔드, 메시지 큐, 작업 스케줄러는 이 구현의 구성 요소가 아니다.

## 기술 구성

- Python 3.12 계열, FastAPI, Pydantic, Uvicorn
- PostgreSQL 16.15, SQLAlchemy 비동기 세션, asyncpg, Alembic
- python-jose JWT, Passlib/bcrypt, Loguru, ASGI correlation ID
- Poetry 의존성 관리, pytest, Ruff, import-linter

버전 범위는 [pyproject.toml](../pyproject.toml), 잠금 버전은 [poetry.lock](../poetry.lock), 로컬 컨테이너와 CI DB 이미지는 [Compose](../docker-compose.yml) 및 [CI](../.github/workflows/tests.yml)를 기준으로 한다. 설치·실행 절차와 버전 구분은 [온보딩](onboarding.md)에 있다.

## 다음 문서

- [아키텍처](architecture.md): 앱과 모듈의 의존성, DB 수명주기 및 요청 흐름
- [기능](features.md): 계정·할 일 규칙과 정상 및 실패 경로
- [API](api.md): 요청과 실제 응답 계약
- [데이터베이스](database.md): 마이그레이션과 선언된 스키마

## 변경 이력

- 2026-12-18: 최초 작성.
