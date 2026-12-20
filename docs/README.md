# 개발 문서

FPBP의 현행 구현을 이해하고 실행·수정·검증하기 위한 개발 문서다. 코드, 설정, 마이그레이션, 테스트 정의를 근거로 작성했으며 설계 제안은 포함하지 않는다.

## 읽는 순서

| 목적 | 문서 |
| --- | --- |
| 프로젝트 범위와 기술 스택 파악 | [프로젝트 개요](overview.md) |
| 앱 조립, 모듈 경계, 의존성, 트랜잭션 이해 | [현행 아키텍처](architecture.md) |
| Accounts·Todos 업무 규칙 확인 | [기능과 업무 규칙](features.md) |
| 요청·응답·인증·오류 계약 확인 | [HTTP API](api.md) |
| 테이블·마이그레이션·DB 안전 절차 확인 | [데이터베이스](database.md) |
| 로컬 개발 환경·테스트·CI 이해 | [개발 온보딩](onboarding.md) |
| 업무 용어 확인 | [용어집](GLOSSARY.md) |
| 신규 코드 작성 및 변경 검토 | [아키텍처 규칙](architecture-rules.md) |

처음 실행하려면 [루트 README의 Quick start](../README.md#quick-start)를 먼저 따른다. API 계약의 상세 원본은 `api.md`, 스키마의 상세 원본은 `database.md`이며 다른 문서에서는 해당 원본을 참조한다. 문서 갱신 방법은 [루트 README](../README.md#documentation-maintenance)에 있다.

## 변경 이력

- 2026-12-18: 현행 백엔드 문서 색인 최초 작성.
