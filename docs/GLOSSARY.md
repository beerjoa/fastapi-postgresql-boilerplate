# 도메인 용어집

이 용어집은 현재 Accounts와 Todos의 업무 개념을 정의한다. API·DB·코드 식별자는 원문으로 표기한다.

## 용어

### Accounts

> **계정(Account)**: username, email과 생명주기 시각을 갖는 사용자 계정. DB에서는 `users` 행으로 저장한다.

> **활성 계정**: `deleted_at`이 없는 계정. 로그인과 보호된 기능의 주체 확인에 사용한다.

> **탈퇴**: 계정의 `deleted_at`을 기록하는 소프트 삭제. 계정 행 및 참조하는 할 일은 남는다.

> **인증된 주체(AuthenticatedPrincipal)**: 엄격한 토큰과 활성 계정 검증을 통과한 주체. 할 일의 소유자 ID를 제공한다.

### Todos

> **할 일(Todo)**: 계정 하나에 속하며 제목과 생성 시각, 선택적인 완료 시각을 갖는 항목.

> **소유자**: 할 일을 소유하는 계정. API에서는 인증된 주체의 ID로 결정하며 본문의 계정 ID를 신뢰하지 않는다.

> **완료**: 미완료 할 일에 최초 완료 시각을 설정하는 상태 변화. 반복 완료에서는 이 시각을 유지한다.

근거: [Account](../app/modules/accounts/domain/model.py), [AuthenticatedPrincipal](../app/modules/accounts/public.py), [Todo](../app/modules/todos/domain/model.py), [사용 사례](features.md).

## 변경 이력

- 2026-12-18: 최초 작성.
