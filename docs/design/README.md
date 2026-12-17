# docs/design 안내

sunReeview의 설계 문서 모음입니다. 처음이면 아래 순서로 읽습니다.

## 읽는 순서

| 순서 | 문서 | 목적 | 분량 |
|---|---|---|---|
| 1 | [decision-sheet.md](decision-sheet.md) | 지금 답해야 하는 결정과 나중에 답해도 되는 결정 | 약 80줄 |
| 2 | [anki-port-plan-v2-summary.md](anki-port-plan-v2-summary.md) | 계획 v2의 요약본 | 약 900줄 |
| 3 | [decisions.md](decisions.md) | 확정 결정, 위임 결정, 용어 | 약 270줄 |
| 4 | [anki-port-plan-v2.md](anki-port-plan-v2.md) | 계획 v2 본문. 근거 ID와 부록 포함 | 약 9,900줄 |
| 5 | [data-contract.md](data-contract.md) | 데이터·git 계약. 코드의 유일한 명세 | 약 2,680줄 |

## 보조 문서

| 문서 | 내용 |
|---|---|
| [delegated-decisions.md](delegated-decisions.md) | 위임 결정 5-12의 제안과 근거 |
| [legal-questions.md](legal-questions.md) | 변호사에게 물을 질문 15개와 사실 정리 (법률 자문 아님) |
| [anki-port-plan.md](anki-port-plan.md) | 계획 v1. 기록으로만 남김 |
| [card-db-schema.md](card-db-schema.md) | 초기 카드 DB 스키마 제안. 결정 4에 따라 캐시·집계 스키마로 축소 예정 |

조사 원본(JSON)은 `docs/research/`에 있습니다. 설명은 [docs/research/README.md](../research/README.md)를 봅니다.

## 현재 상태

- 전송 프로필은 P(공개 운영자 리포, 학습자 fork와 PR, 서버 없음)로 확정됐습니다(2026-12-17, 사용자 지시). R(릴레이)은 대안으로 남긴 기록입니다.
- 학습 기록은 공개됩니다. 동의 화면의 공개 경고는 필수입니다.
- 한 장 요약과 변경 영향 표는 [profile-p.md](../spec/profile-p.md)에 있습니다.
- 계획 v2는 초안입니다. R/P 선택은 닫혔고 결정 9 등 다른 선택 대기가 남아 있습니다.
- 법적 검토(결정 11)는 열린 질문입니다.
- 공수 추정은 측정값이 아닙니다.
