# 카드 DB 스키마 제안 (v0.1 초안)

상태: 제안. 확정 전입니다. 작성일 2026-12-16.
범위: sunReeview의 카드 저장 모델. Anki의 note type 구조를 따르고, 교사(teacher)와 학습자(learner) 개념을 더합니다.

## 결론

1. 콘텐츠와 학습 상태를 분리합니다. 교사는 콘텐츠(`note`, `card`)를 만들고, 학습자는 상태(`card_state`, `review_log`)를 남깁니다.
2. Anki의 `notetype → field/template → note → card` 구조를 그대로 둡니다. 가져오기와 내보내기(.apkg)가 쉬워집니다.
3. Anki는 한 컬렉션에 학습자 한 명을 가정합니다. 그래서 스케줄링 열(`due`, `ivl`, `factor` 등)이 `cards`에 있습니다. 이 열을 `card_state`로 옮깁니다. 이것이 Anki와 가장 큰 차이입니다.
4. 모든 `note`에 고정 `guid`를 둡니다. 내용을 고쳐도 학습 이력이 유지됩니다.
5. 셔클 카드는 `note_evidence`로 코드 근거(리포, 경로, commit)를 추적합니다.

근거: Anki 컬렉션 스키마(`col`, `notes`, `cards`, `revlog`)는 [Anki 소스 `rslib/src/storage/schema11.sql`](https://github.com/ankitects/anki)에 있습니다. 이 문서는 그 구조를 일반 지식 수준으로 옮겼습니다. 열 이름과 타입은 구현 전에 소스와 대조해야 합니다. **확실하지 않음.**

## 구조 (텍스트 다이어그램)

```
user (role: teacher | learner)
 ├─ deck ── deck_config
 │    └─ enrollment ← learner가 deck에 등록
 ├─ notetype
 │    ├─ field      (Front, Back, Evidence ...)
 │    └─ template   (질문면, 답면, 카드 생성 규칙)
 ├─ note ── note_field_value
 │    ├─ note_evidence   (리포, 경로, 줄, commit)
 │    └─ card            (note × template → 1장)
 │         └─ card_state (learner × card, 스케줄링 상태)
 │              └─ review_log (복습 1회 = 1행)
 └─ review_comment (학습 리뷰: 교사 피드백, 학습자 메모)
```

교사가 note와 card를 만들고, 학습자는 card_state와 review_log에 학습 기록을 남긴다.

## 구조 (Mermaid ER)

```mermaid
erDiagram
    USER ||--o{ DECK : creates
    DECK ||--|| DECK_CONFIG : uses
    DECK ||--o{ ENROLLMENT : has
    USER ||--o{ ENROLLMENT : joins
    NOTETYPE ||--o{ FIELD : defines
    NOTETYPE ||--o{ TEMPLATE : defines
    NOTETYPE ||--o{ NOTE : types
    DECK ||--o{ NOTE : contains
    NOTE ||--o{ NOTE_FIELD_VALUE : stores
    NOTE ||--o{ NOTE_EVIDENCE : cites
    NOTE ||--o{ CARD : generates
    TEMPLATE ||--o{ CARD : renders
    CARD ||--o{ CARD_STATE : tracked_by
    USER ||--o{ CARD_STATE : owns
    CARD_STATE ||--o{ REVIEW_LOG : logs
    USER ||--o{ REVIEW_COMMENT : writes
    CARD ||--o{ REVIEW_COMMENT : receives
```

두 다이어그램은 같은 12개 엔티티와 같은 관계를 담는다.

## 테이블 정의 (SQLite 기준)

시간은 UTC epoch 밀리초입니다. 기본 키는 정수 id입니다. 가져오기용 식별자는 `guid`입니다.

### user
| 열 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| name | TEXT | 표시 이름 |
| role | TEXT | `teacher` 또는 `learner`. 한 사람이 둘 다 하면 행을 나누지 않고 `user_role` 테이블로 확장(추후) |
| created_at | INTEGER | |

### notetype / field / template (Anki의 model)
| 테이블 | 핵심 열 |
|---|---|
| notetype | id, name, kind(`standard` \| `cloze`), css, created_at |
| field | id, notetype_id, ord, name, sticky(bool) |
| template | id, notetype_id, ord, name, qfmt(질문면), afmt(답면) |

기본 notetype 3개: `Basic`, `Basic (and reversed card)`, `Cloze`. 셔클용으로 `Evidence` 필드를 더한 `Shucle Basic`, `Shucle Cloze`를 둡니다.

### deck / deck_config / enrollment
| 테이블 | 핵심 열 |
|---|---|
| deck | id, parent_id(계층: `Shucle::Arch::Matching`), name, owner_id(teacher), config_id |
| deck_config | id, new_per_day, reviews_per_day, algorithm(`sm2` \| `fsrs`), params_json |
| enrollment | learner_id, deck_id, enrolled_at, PK(learner_id, deck_id) |

### note / note_field_value / note_evidence
| 테이블 | 핵심 열 |
|---|---|
| note | id, guid(UNIQUE), notetype_id, deck_id, author_id, tags(공백 구분 TEXT), created_at, modified_at, version |
| note_field_value | note_id, field_id, value(TEXT), PK(note_id, field_id) |
| note_evidence | id, note_id, repo, path, line_start, line_end, commit_sha, quote(선택) |

Anki는 필드를 `0x1f`로 이어 한 열에 저장합니다. 여기서는 정규화해 필드 단위로 검색하고 검증합니다. 내보내기 때 다시 이어 붙입니다.

### card / card_state / review_log
| 테이블 | 핵심 열 |
|---|---|
| card | id, note_id, template_id, ord(cloze 번호 포함), suspended_by_teacher(bool) |
| card_state | learner_id, card_id, state(`new` \| `learning` \| `review` \| `relearning`), due, interval_days, ease_factor, reps, lapses, stability, difficulty, last_review_at, PK(learner_id, card_id) |
| review_log | id(epoch ms), learner_id, card_id, rating(1=Again 2=Hard 3=Good 4=Easy), state_before, interval_before, interval_after, elapsed_ms, kind(`learn` \| `review` \| `relearn` \| `cram`) |

`stability`와 `difficulty`는 FSRS용입니다. SM-2만 쓰면 `ease_factor`만 씁니다.

### review_comment (학습 리뷰)
| 열 | 설명 |
|---|---|
| id, card_id, author_id | 카드와 작성자 |
| kind | `question`(학습자 질문), `feedback`(교사 답), `note`(개인 메모), `report`(카드 오류 신고) |
| body, created_at, resolved_at | |

## 학습 이력으로 답할 수 있는 질문

1. 학습자 A는 이 덱을 며칠 공부했고, 마지막 복습은 언제인가? (`review_log` 집계)
2. 어떤 카드가 가장 자주 틀리는가? (`card_state.lapses`, `review_log.rating = 1`)
3. 카드 내용을 고친 뒤 정답률이 달라졌는가? (`note.version`과 `review_log` 조인)
4. 코드가 바뀐 뒤 근거가 낡은 카드는 무엇인가? (`note_evidence.commit_sha` 대비 현재 HEAD)

## 열려 있는 결정

1. 교사와 학습자를 한 사람이 겸하는 경우의 모델: `role` 열 하나, 또는 `user_role` 테이블.
2. 스케줄링 알고리즘: SM-2만 먼저, 또는 FSRS를 처음부터 지원.
3. 미디어(다이어그램 이미지)의 저장: DB BLOB, 또는 파일과 해시 참조. 제안은 파일과 해시 참조입니다.
4. 카드 수정 이력: `note.version`만 둘지, `note_revision` 테이블을 둘지.
5. 다른 에이전트가 설계 중인 `sunReeview` 포팅 모델과의 정합성. 이 문서는 그 설계를 읽지 않고 썼습니다. 병합 전에 대조가 필요합니다.
