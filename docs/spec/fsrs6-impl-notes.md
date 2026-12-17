# FSRS-6 구현 노트 (fsrs 레인)

확인일: 2026-12-17. 코드: `src/sunreeview/sched/fsrs6.py`. 근거: `docs/spec/fsrs6.md`(식), `docs/spec/impl-interfaces.md` 2.1절(계약). 시험: `tests/sched/test_fsrs6_scheduler.py`, `tests/oracle/test_fsrs6_parity.py`.

이 문서는 구현이 명세 `fsrs6.md`와 다른 곳, Anki 상태 기계에서 옮긴 부분, oracle 측정 결과와 허용 오차 제안을 적습니다.

## 1. 구현 범위

- 기억 모델 `Fsrs6Model`: 기본 파라미터 21개, 17개와 19개 변환, 망각 곡선, 다음 간격, 초기 안정성과 난이도, 다음 난이도, 성공과 실패와 같은 날 안정성, `step`, `next_states`.
- 상태 기계 `Fsrs6Scheduler`: 새 카드, 학습, 복습, 재학습의 평점별 전이. `after.s`, `after.d`, `after.dr`, `after.dec`, `rev.rr`, `rev.fac`(난이도에서 환산)를 채웁니다.
- `Fsrs6Model.memory_from_reviews`: `(평점, 경과 일수)` 목록에서 memory state를 다시 계산합니다. reset, cram, 수동 일정 행은 다루지 않는 단순한 경우입니다.
- 범위 밖: 옵티마이저, simulator, 최적 유지율, FSRS 끄기와 켜기 사이의 SM-2 변환(`memory_state_from_sm2`).

## 2. Anki 상태 기계에서 옮긴 것

원본은 Anki commit `d0d3522`입니다. 읽기만 했고 실행하지 않았습니다.

| 이 코드 | 원본 |
|---|---|
| 학습 단계 `_Steps` | `rslib/src/scheduler/states/steps.rs` |
| 학습, 재학습, 복습 전이 | `states/learning.rs`, `relearning.rs`, `review.rs`, `normal.rs`, `mod.rs` |
| fuzz 범위와 최소 간격 | `states/fuzz.rs` |
| 카드 상태 쓰기, 하루 경계, 학습 대기 fuzz | `answering/mod.rs`, `answering/learning.rs`, `relearning.rs`, `review.rs`, `current.rs` |
| revlog의 `ivl`, `lastivl`, `fac` | `answering/revlog.rs`, `states/interval_kind.rs` |
| 버튼 라벨 | `scheduler/timespan.rs` |
| 저장 정밀도 | `storage/card/data.rs` |
| params 선택과 decay | `deckconfig/mod.rs`, `scheduler/fsrs/memory_state.rs` |

### 2.1 규칙 요약

- 경과 일수 `delta_t`는 `(다음 날 시작 - 마지막 복습 시각) // 86400`입니다. 같은 날이면 0이고 같은 날 식을 씁니다.
- 학습 단계가 남아 있으면 단계를 따릅니다. 단계를 마치면 FSRS 간격을 `round().max(1)`로 정수 일수로 만듭니다.
- 단계가 비어 있고 `w17`, `w18`이 양수이고 간격이 0.5일 미만이면 하루 안의 대기(초)로 둡니다.
- 복습 Hard, Good, Easy는 서로 겹치지 않게 `hard + 1`, `good + 1` 이상으로 올립니다. 이전 간격보다 줄지 않게 합니다.
- Easy가 Good보다 길게 `good + 1` 이상을 보장합니다. 학습과 재학습의 Easy도 같습니다.
- `after.fac`는 SM-2 규칙입니다. 졸업 때 `starting_ease`, Again -200(하한 1300), Hard -150, Easy +150입니다.
- `rev.fac`는 `round(((d - 1) / 9 + 0.1) * 1000)`입니다(계약 6.4 규칙 3b).
- 하루 끝을 넘는 대기는 일 단위 학습(`qu` 3)이 됩니다. `rev.ivl`은 일수가 됩니다.
- `lk`는 lapse 때 leech 기준을 채운 답변에만 붙습니다.

## 3. Anki와 다르게 한 곳

| 항목 | 결정 | 이유 |
|---|---|---|
| 저장 정밀도 | `after.s`는 소수 4자리, `after.d`는 3자리, `dr`은 2자리, `dec`는 3자리로 반올림합니다. | Anki가 카드 data JSON에 그렇게 저장합니다(`data.rs`). 같게 해야 연쇄 계산이 Anki와 같이 움직입니다. 다음 간격과 `rev.fac`는 반올림 전 값으로 계산합니다. |
| fuzz 난수 | `random.Random(fuzz_seed).random()`을 씁니다. | Anki의 `StdRng`와 같지 않습니다(계획 1.16). 시드가 없거나 `disable_fuzz`이면 fuzz가 없습니다. |
| load balancer | 만들지 않았습니다. | 계획 범위 밖입니다. |
| 짧은 단계와 FSRS 간격(`fsrs_short_term_with_steps`) | 항상 끔입니다. | `SchedConfig`에 이 필드가 없습니다. Anki 기본도 끔입니다. |
| 버튼 라벨의 `<` 접두사 기준 | 1200초 고정입니다. | learn-ahead 설정이 `SchedConfig`에 없습니다. `labels.py`가 병합되면 합칩니다. |
| memory state가 없는 복습 카드 | `ValueError`입니다. | 이력에서 계산하는 일은 호출자의 몫입니다(계약 6.4 규칙 5). `memory_from_reviews`를 쓸 수 있습니다. |
| `reps`, `lapses` | `reps`는 항상 1을 더합니다. `lapses`는 복습 카드가 Again일 때만 더합니다. | `fold.lapses`와 같은 규칙입니다(`fq` review이고 평점 1). |

## 4. oracle 측정

방법: `anki==26.11`, FSRS 켬. 단계마다 같은 입력으로 Anki와 이 코드를 한 번씩 돌립니다. 이 코드의 입력은 Anki 카드에서 다시 만듭니다(그래서 한 단계의 차이가 다음 단계로 번지지 않습니다). 경과 일수는 카드의 `last_review_time`을 옮겨 만듭니다. `ANKI_TEST_MODE=1`이라 fuzz가 없습니다. macOS arm64, Python 3.11입니다.

### 4.1 고정 시나리오 (시험 파일, 12개, 70단계)

정수 필드(type, queue, ivl, left, factor)와 revlog(type, ivl, lastIvl, factor), 학습 대기 초, leech 태그가 모두 같았습니다.

| 값 | 최대 상대 차이 |
|---|---|
| stability | 4.4e-6 |
| difficulty | 5.6e-8 |
| 학습 대기(초) | 0 |

시나리오는 첫 답변 4종, 학습 단계 안의 Again과 Hard, 같은 날 졸업, 일찍과 늦게 한 복습, 반복 lapse와 leech, 단계 없음(하루 안의 대기), 하루 이상의 단계(일 단위 학습), 목표 유지율 0.8, 파라미터 17개와 19개와 21개입니다.

### 4.2 무작위 측정 (시험 파일에 넣지 않음)

1,500개 시나리오, 21,000단계입니다. 단계 설정(없음, 1개, 2개, 3개), 재학습 단계, 파라미터 길이(21, 19, 17), 목표 유지율(0.75-0.95)을 섞었습니다. 경과 일수는 0에서 1000일입니다.

| 값 | 결과 |
|---|---|
| type, queue, left, factor 불일치 | 0건 |
| ivl 불일치 | 8건 (0.04%). 모두 ±1일. 모두 stability 280일 이상 |
| revlog factor 불일치 | 2건 (0.01%). ±1 |
| stability 최대 상대 차이 | 4.1e-5 (저장 단위 한 칸이 뒤집힌 경우) |
| difficulty 최대 상대 차이 | 1.5e-4 (저장 단위 한 칸) |

ivl 불일치의 원인은 Anki의 f32와 이 코드의 f64가 반올림 경계(`x.5`)에서 갈리는 것입니다. 추측입니다. 간격이 길수록 f32의 절대 오차가 커서 큰 stability에서만 나왔습니다.

## 5. 허용 오차 제안 (계약 O09, spike S13)

`fsrs6.md`에는 S13의 확정 기준이 없고 5.7절 10번의 상대 오차 1e-3이 "근거 없는 초기값"으로만 있습니다. 위 측정으로 다음을 제안합니다.

| 항목 | 허용 | 근거 |
|---|---|---|
| stability | Anki 저장 단위 한 칸(1e-4) + 상대 1e-5 | 최대 차이가 저장 단위 한 칸이었습니다. 초기값 1e-3보다 25배 엄합니다. |
| difficulty | 저장 단위 한 칸(1e-3) + 상대 1e-5 | 같음 |
| ivl | stability 250일 미만은 같아야 합니다. 그 이상은 ±1일 | 21,000단계 중 불일치 8건이 모두 280일 이상이었습니다. |
| `rev.fac` | ±1 | 2건 |
| type, queue, left, `after.fac`, 학습 대기 | 같아야 합니다. | 불일치 0건 |

시험 파일의 기준은 stability와 difficulty가 이 제안과 같고, 정수 필드는 모두 정확 일치입니다. 고정 시나리오가 모두 통과합니다.

## 6. 한계와 미확인

- f32를 흉내 내지 않았습니다. 표준 라이브러리만 쓰는 제약 때문입니다. 위 ±1일 불일치는 남습니다.
- Linux와 Windows에서는 측정하지 않았습니다. oracle이 macOS arm64에서만 확인됐습니다.
- oracle 시험은 실제 시계를 읽습니다. 하루 끝(기본 새벽 4시) 전후 몇 초에는 실패할 수 있습니다.
- 필터 덱, cram, 수동 일정 변경, `ignore_revlogs_before`, SM-2에서 FSRS로 바꾼 카드의 memory state는 다루지 않았습니다.
- `fsrs-rs` 소스는 이 환경에 없습니다. 식은 `fsrs6.md`를 따랐고 oracle로 검증했습니다.
