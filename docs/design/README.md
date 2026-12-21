# docs/design 안내

sunReeview의 설계 문서 모음입니다. 처음이면 아래 순서로 읽습니다.

## 읽는 순서

| 순서 | 문서 | 목적 | 분량 |
|---|---|---|---|
| 1 | [decisions.md](decisions.md) | 확정 결정, 위임 결정, 용어 | 약 270줄 |
| 2 | [data-contract.md](data-contract.md) | 데이터·git 계약. 코드의 유일한 명세 | 약 2,680줄 |

## 보조 문서

| 문서 | 내용 |
|---|---|
| [delegated-decisions.md](delegated-decisions.md) | 위임 결정 5-12의 제안과 근거 |
| [contract-amendments.md](contract-amendments.md) | 데이터 계약 개정안(CI-NN 번호의 출처). 모두 data-contract.md에 반영됨 |
| [card-db-schema.md](card-db-schema.md) | 초기 카드 DB 스키마 제안. 결정 4에 따라 캐시·집계 스키마로 축소 예정 |

## 공개하지 않은 문서

계획 v1과 v2(와 v2 요약), 결정 시트, 법적 질문서, 조사 원본 JSON(`docs/research/`),
작업 장부(`docs/plan/`), UI 개선 목록은 비공개 저장소에만 있습니다.
이 저장소의 문서와 코드 주석에 나오는 "계획 v2 7.6절", "plan v2 section 6.4", `V1:<행>`,
`TR:<ID>`, `OW`, `AM07` 같은 표기는 그 비공개 문서를 가리킵니다. 이 저장소에서는 따라갈 수 없고,
결론은 이 폴더의 결정 기록과 데이터 계약에 옮겨 적었습니다.

## 현재 상태

- 전송 프로필은 P(공개 운영자 리포, 학습자 fork와 PR, 서버 없음)로 확정됐습니다(2026-12-17, 사용자 지시). R(릴레이)은 대안으로 남긴 기록입니다.
- 학습 기록은 공개됩니다. 동의 화면의 공개 경고는 필수입니다.
- 한 장 요약과 변경 영향 표는 [profile-p.md](../spec/profile-p.md)에 있습니다.
- 법적 검토(결정 11)는 열린 질문입니다.
- 공수 추정은 측정값이 아닙니다.
