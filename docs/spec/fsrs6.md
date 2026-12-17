# FSRS-6 명세와 참조 벡터 (Lane F)

확인일: 2026-12-17. 담당: Lane F. 근거 계획: `docs/design/anki-port-plan-v2.md` 2.11절, 7.6절 [Lane F] 항목 6, 5.7절 10번(FSRS parity).

이 문서는 FSRS-6의 공개 정의를 정리한 것입니다. 식을 새로 만들지 않았습니다. 모든 식에는 출처를 달았습니다. 출처에서 확인하지 못한 것은 "미확인"으로 두었습니다. 이 문서는 구현 지침이 아니라 Phase 2의 spec 입력입니다. Phase 2는 oracle(`anki==26.11`)과의 비교(5.7절 10번)로 이 문서를 다시 검증합니다.

## 1. 출처와 확인 방법

| ID | 출처 | URL | 확인일 | 확인한 것 |
|---|---|---|---|---|
| W | FSRS 알고리즘 위키 "The Algorithm" (open-spaced-repetition 조직). 위키 저장소 commit `3d7c336` (2026-12-06) | https://github.com/open-spaced-repetition/awesome-fsrs/wiki/The-Algorithm | 2026-12-17 | 기본 파라미터 21개, 망각 곡선, 같은 날 복습 식, FSRS-5와 4.5와 v4의 식(FSRS-6이 "같다"고 한 부분). 위키 저장소를 `git clone --depth 1 https://github.com/open-spaced-repetition/awesome-fsrs.wiki.git`로 새 빈 디렉터리에 받아 `The-Algorithm.md`(600줄)를 읽었습니다. 옛 위치 `fsrs4anki/wiki/The-Algorithm`은 "Page moved" 안내만 있습니다(commit `01c6b1d`, 2026-03-18). |
| R | `fsrs-rs` v6.6.2 태그. Anki 소스가 이 버전을 씁니다 (`/tmp/anki-src/repo/Cargo.toml:34-36`, `version = "6.6.2"`) | https://raw.githubusercontent.com/open-spaced-repetition/fsrs-rs/v6.6.2/src/model.rs , `/src/inference.rs`, `/src/simulation.rs`, `/src/parameter_clipper.rs` | 2026-12-17 | 순전파 식 전부(`model.rs`), 기본 파라미터와 기본 decay(`inference.rs`), 클램프 상수(`simulation.rs`), 파라미터 범위(`parameter_clipper.rs`) |
| P | `py-fsrs` main (commit `cb8b14e5157d14e7f8e448be2e5cbb933197ff6c`. PyPI 최신 `fsrs` 6.3.4) | https://raw.githubusercontent.com/open-spaced-repetition/py-fsrs/main/fsrs/scheduler.py | 2026-12-17 | FSRS-6의 독립된 순수 Python 구현. R과 식을 대조했습니다. |
| A | Anki 소스 (commit `d0d3522`) | `/tmp/anki-src/repo/rslib/src/scheduler/states/learning.rs:73,185` 등 | 2026-12-17 | 간격 반올림 |
| T | 이 저장소의 oracle smoke test | `tests/oracle/test_smoke.py` | 2026-12-17 | 기본 파라미터와 첫 답변 결과(5절) |

제한 사항:

- 위키 W의 FSRS-6 절은 **차이만** 적습니다(같은 날 복습 식, 망각 곡선). 성공 뒤 안정성, 실패 뒤 안정성, 난이도 식은 "FSRS-5, FSRS-4.5와 같다"는 문장과 v4 절의 식에 의존합니다. 그 식들은 R과 P 코드로 확인했습니다. 3절에 식마다 확인 출처를 적었습니다.
- 위키는 FSRS-7(파라미터 34개)도 적습니다. FSRS-7은 이 계획의 범위가 아닙니다(oracle은 21개 파라미터, `fsrs` 6.6.2). `fsrs-rs`의 main 브랜치에는 이미 FSRS-7 코드가 있어서(`src/inference.rs`가 `inference_v7`을 가져옴) main을 읽으면 6.6.2와 다릅니다. 반드시 태그 `v6.6.2`를 봐야 합니다.
- `v6.6.2` 태그가 Anki가 쓰는 crate 6.6.2와 같은 커밋이라는 확인은 하지 않았습니다. 미확인입니다. 이름이 같다는 이유로 같다고 본 것입니다. 추측입니다.
- 이 문서의 수치 식은 부동소수 `f32`(R)로 정의된 것을 수학식으로 옮긴 것입니다. 추측입니다: Python `float`(f64)로 구현하면 5.7절 10번의 허용 오차(상대 오차 1e-3, 근거 없는 초기값)에 든다고 봅니다. Phase 2 parity에서 측정합니다.

## 2. 기호

| 기호 | 뜻 |
|---|---|
| R | 회상 확률 (retrievability) |
| S | 안정성 (stability). R이 90%가 되는 간격(일) |
| D | 난이도 (difficulty), `[1, 10]` |
| G | 평가. 1 Again, 2 Hard, 3 Good, 4 Easy |
| t | 마지막 복습 뒤 경과 일수 |
| w[i] | 파라미터 배열의 i번째 원소 (0부터) |
| r | 요청 유지율 (desired retention). 기본 0.9 |

출처: W "Symbol", R `model.rs` 전체.

## 3. 식

### 3.1 파라미터 21개

기본값(출처 W "FSRS-6 Default parameters", R `inference.rs:27-48`, P `scheduler.py:32-54`, T `test_smoke.py:41-63`. 네 곳이 같습니다).

| 인덱스 | 기본값 | 역할 (식에서 읽은 것) | 최적화 시 범위 (R `parameter_clipper.rs:62-84`, P `scheduler.py:56-104`) |
|---|---|---|---|
| w0 | 0.212 | 첫 평가 Again의 초기 안정성 | [0.001, 100] |
| w1 | 1.2931 | 첫 평가 Hard의 초기 안정성 | [0.001, 100] |
| w2 | 2.3065 | 첫 평가 Good의 초기 안정성 | [0.001, 100] |
| w3 | 8.2956 | 첫 평가 Easy의 초기 안정성 | [0.001, 100] |
| w4 | 6.4133 | 초기 난이도의 기준값 | [1, 10] |
| w5 | 0.8334 | 초기 난이도의 평가 의존 지수 | [0.001, 4] |
| w6 | 3.0194 | 난이도 변화량의 크기 | [0.001, 4] |
| w7 | 0.001 | 난이도의 평균 회귀 비율 | [0.001, 0.75] |
| w8 | 1.8722 | 회상 뒤 안정성: 크기(지수 상수) | [0, 4.5] |
| w9 | 0.1666 | 회상 뒤 안정성: S의 감쇠 지수 | [0, 0.8] |
| w10 | 0.796 | 회상 뒤 안정성: R 의존 | [0.001, 3.5] |
| w11 | 1.4835 | 실패 뒤 안정성: 크기 | [0.001, 5] |
| w12 | 0.0614 | 실패 뒤 안정성: D의 지수 | [0.001, 0.25] |
| w13 | 0.2629 | 실패 뒤 안정성: S의 지수 | [0.001, 0.9] |
| w14 | 1.6483 | 실패 뒤 안정성: R 의존 | [0, 4] |
| w15 | 0.6014 | Hard의 감점 곱 | [0, 1] |
| w16 | 1.8729 | Easy의 가점 곱 | [1, 6] |
| w17 | 0.5425 | 같은 날 복습: 평가 의존 | [0, 상한] (아래 참고) |
| w18 | 0.0912 | 같은 날 복습: 평가 오프셋 | [0, 상한] |
| w19 | 0.0658 | 같은 날 복습: S의 감쇠 지수 | [0.01 또는 0, 0.8] |
| w20 | 0.1542 | 망각 곡선의 decay(양수로 저장) | [0.1, 0.8] |

- "역할" 열은 3.2-3.7절의 식에서 각 인덱스가 어디 쓰이는지를 읽어 적은 것입니다. 공식 이름표가 아닙니다.
- 범위는 optimizer의 클램프입니다. 추론(추정된 파라미터를 쓰는 순방향 계산)에는 적용하지 않는 것으로 읽었습니다(`check_and_fill_parameters`, R `model.rs:335-357`는 길이와 유한성만 검사). 추론 시 범위 검사를 하는지는 Anki 쪽 코드를 읽지 않아 미확인입니다.
- w17, w18의 상한은 `num_relearning_steps > 1`이면 `sqrt(max(0.01, -(ln w11 + ln(2^w13 - 1) + 0.3 w14) / 재학습 단계 수))`와 2.0 중 작은 값이고, 단계가 1 이하이면 2.0입니다 (R `parameter_clipper.rs:51-59`). w19의 하한은 단기 안정성을 켜면 0.01, 끄면 0입니다 (`:60`). P는 하한 0, 상한 2.0과 0.8을 씁니다.
- 파라미터 17개, 19개를 21개로 바꾸는 규칙은 R `model.rs:335-357`입니다 (5.7절 10번의 "params 17, 19, 21개"에 해당).
  - 0개: 기본 21개를 씁니다.
  - 17개(FSRS-4.5): `w4 ← w4 + 2·w5`, `w5 ← ln(3·w5 + 1) / 3`, `w6 ← w6 + 0.5`, 끝에 `[0, 0, 0, 0.5]`를 붙입니다. 0.5는 `FSRS5_DEFAULT_DECAY`(`inference.rs:22`)입니다.
  - 19개(FSRS-5): 끝에 `[0, 0.5]`를 붙입니다.
  - 21개: 그대로 씁니다. 그 밖의 길이와 유한하지 않은 값은 오류입니다.

### 3.2 망각 곡선 (회상 확률)

```text
decay  = -w20
factor = 0.9^(1/decay) - 1          (= 0.9^(-1/w20) - 1)
R(t, S) = (1 + factor * t / S)^decay
```

- 출처: W "FSRS-6" (`R(t,S) = (1 + factor·t/S)^(-w20)`, `factor = 0.9^(-1/w20) - 1`, `R(S,S) = 90%`). R `model.rs:218-223`은 `factor = exp(ln(0.9)/decay) - 1`로 같은 값입니다. P `scheduler.py:187-188, 234`도 같습니다.
- 기본값에서 `factor = 0.98035` (이 문서 5.3절의 계산).

### 3.3 간격

```text
I(r, S) = S / factor * (r^(1/decay) - 1)
```

- 출처: W "FSRS-4.5"의 `I(r,S) = S/FACTOR·(r^(1/DECAY) - 1)`에 FSRS-6의 factor와 decay를 넣은 것입니다. R `model.rs:225-230`, P `scheduler.py:681-684`가 같은 식입니다. `r = 0.9`이면 `I = S`입니다.
- 반올림과 한도: Anki는 FSRS 간격을 `interval.round().max(1.0)`로 정수 일수로 만듭니다 (A `learning.rs:73,185`). 복습 상태에서의 한도(`maximum_review_interval`)와 fuzz는 `states/fuzz.rs:59-75`에 있습니다. 이 문서는 fuzz를 다루지 않았습니다. 미확인입니다. P는 `round`, 하한 1, 상한 `maximum_interval`(36500)입니다 (`scheduler.py:681-696`).
- 학습 단계(learning steps)와 간격의 상호작용(첫 답변이 Good이면 학습 상태로 들어가고 `ivl`이 0인 것 등, 5절 참조 벡터)은 Anki의 상태 기계(`states/learning.rs` 등)가 정합니다. 읽지 않았습니다. 미확인입니다.

### 3.4 첫 복습 (초기 안정성과 난이도)

```text
S0(G) = w[G-1]
D0(G) = w4 - e^(w5 * (G-1)) + 1
첫 복습 뒤 상태: S = clamp(S0(G), S_MIN, S_MAX), D = clamp(D0(G), D_MIN, D_MAX)
```

- 출처: W "FSRS-5"(`D0(G) = w4 - e^(w5·(G-1)) + 1`), W "FSRS v4"(`S0(G) = w[G-1]`). R `model.rs:232-240, 174-189`와 P `scheduler.py:664-679`가 같습니다.
- 클램프 상수: `S_MIN = 0.001`, `S_MAX = 36500`, `D_MIN = 1`, `D_MAX = 10` (R `simulation.rs:58-61`). P는 `S_MAX`가 없고 `S_MIN = 0.001`뿐입니다(`scheduler.py:56, 653-662`). 위키는 `D ∈ [1,10]`만 적습니다.

### 3.5 난이도 갱신

```text
ΔD  = -w6 * (G - 3)
D'  = D + ΔD * (10 - D) / 9                       (선형 감쇠)
D'' = w7 * D0(4) + (1 - w7) * D'                  (평균 회귀, D0(4)는 클램프하지 않음)
D_new = clamp(D'', 1, 10)
```

- 출처: W "FSRS-5"(선형 감쇠와 `D'' = w7·D0(4) + (1-w7)·D'`, "FSRS 5에서 D0(4)가 평균 회귀의 목표"). W "FSRS-6"은 이 식을 바꾸지 않습니다("The other formulas are the same as FSRS-4.5"의 FSRS-5 절 위에 얹는 형태). R `model.rs:242-256, 307`은 `w7·(D0(4) - D') + D'`로 같은 값입니다. P `scheduler.py:718-736`도 같습니다.
- `D0(4)`는 클램프하지 않은 값입니다. 기본값에서 `D0(4) = -4.7716`입니다 (5.3절). R은 `init_difficulty(w, 4)`를 그대로 쓰고 P는 `clamp=False`로 부릅니다.

### 3.6 안정성 갱신

**회상 성공 (G = 2, 3, 4)**

```text
S'_r = S * (1 + e^w8 * (11 - D) * S^(-w9) * (e^((1 - R) * w10) - 1) * hard * easy)
hard = w15 (G == 2), 아니면 1
easy = w16 (G == 4), 아니면 1
```

- 출처: W "FSRS v4"의 `S'_r` (FSRS-4.5, 5, 6이 "같다"고 적은 식). 인덱스는 v4와 같이 w8-w10, w15, w16입니다. R `model.rs:258-270`, P `scheduler.py:787-806`이 같은 식입니다.

**실패 (G = 1)**

```text
S'_f = min( w11 * D^(-w12) * ((S + 1)^w13 - 1) * e^((1 - R) * w14),
            S / e^(w17 * w18) )
```

- 첫 항의 출처: W "FSRS v4"의 `S'_f`. 둘째 항(`S / e^(w17·w18)` 상한)은 **위키에 없고 코드에만** 있습니다. R `model.rs:272-280`, P `scheduler.py:768-785`가 같습니다. 위키만으로는 구현할 수 없는 부분입니다.

**같은 날 복습 (경과 일수가 0)**

```text
S' = S * e^(w17 * (G - 3 + w18)) * S^(-w19)
G >= 2이면 S' >= S (곱 인자의 하한을 1로 둠)
```

- 출처: W "FSRS-6" (식과 "SInc ≥ 1 when G ≥ 2"). R `model.rs:282-285`이 `sinc.max(1.0)`(G ≥ 2)로 구현합니다. P `scheduler.py:699-716`도 같습니다.
- 같은 날의 판정이 다릅니다. R은 `delta_t == 0.0`(정수 일수 0)이고(`model.rs:302`), P는 `days_since_last_review < 1`입니다. 정수 일수만 쓰면 같은 조건입니다. Anki가 `delta_t`를 어떻게 만드는지(예: 학습 단계 뒤의 경과 일수)는 읽지 않았습니다. 미확인입니다.

**클램프**: `S_new = clamp(S_new, S_MIN, S_MAX)`. 입력 상태도 `step` 첫머리에서 `clamp(S_MIN, S_MAX)`, `clamp(D_MIN, D_MAX)`됩니다 (R `model.rs:288-289, 321`).

### 3.7 한 단계 전체 (R `model.rs:287-324`의 순서)

1. `last_S, last_D`를 클램프합니다.
2. `R = R(delta_t, last_S)`.
3. `new_S`는 `G == 1`이면 실패 식, 아니면 성공 식. `delta_t == 0`이면 같은 날 식으로 덮어씁니다.
4. `new_D`는 3.5절. `clamp(1, 10)`.
5. 상태가 비어 있고(`S == 0`) 첫 복습이면 `new_S = S0(G)`, `new_D = clamp(D0(G))`로 덮어씁니다.
6. `rating == 0`(수동)이면 상태를 바꾸지 않습니다. 이 평가 0은 Anki의 수동 일정 변경 행에 해당하는 것으로 읽었습니다. 추측입니다.
7. `new_S`를 `[S_MIN, S_MAX]`로 클램프합니다.

## 4. 미확인과 범위 밖

| 항목 | 상태 |
|---|---|
| 위키가 FSRS-6의 성공, 실패, 난이도 식을 한곳에 적었는가 | 아니오. 차이만 적습니다. 위 식은 위키 v4와 FSRS-5 절, R, P를 합친 것입니다. |
| `fsrs-rs` v6.6.2 태그 = Anki가 쓰는 crate 6.6.2 | 미확인 (1절) |
| Anki가 `delta_t`를 구하는 방법, 학습 단계와 FSRS 상태의 상호작용 | 미확인 (`states/learning.rs` 등을 읽지 않음) |
| FSRS 간격의 fuzz 범위와 한도 | 미확인 (`states/fuzz.rs`를 읽지 않음) |
| `memory_state_from_sm2`, `reviews_for_fsrs`, 카드 이력에서 상태를 다시 계산하는 규칙 | 미확인. 계획 2.11절과 5.7절 10번의 "memory state 재계산 경로"가 이 항목을 요구합니다. Phase 2 시작 전에 `rslib/src/scheduler/fsrs/memory_state.rs`를 읽어야 합니다. |
| 추론 시 파라미터 범위 검사 | 미확인 (3.1절) |
| optimizer(학습), simulator, 최적 유지율 | 범위 밖 (계획 13, 14행 P2) |
| FSRS-7 | 범위 밖. 위키와 `fsrs-rs` main에 있으나 oracle이 쓰지 않습니다. |
| `desired_retention`의 허용 범위와 덱별 값 | 미확인. 이번에 읽지 않았습니다. 기본값 0.9는 T `test_smoke.py:198-200`에서 확인합니다. |

## 5. 참조 벡터

출처는 모두 `tests/oracle/test_smoke.py`입니다. oracle(`anki==26.11`)이 만든 값을 이 시험이 기록한 것입니다. 시험 파일의 머리말은 "macOS arm64, Python 3.12-3.14의 기록된 증거"라고 적습니다. 이 Lane은 oracle을 실행하지 않았습니다(`anki`를 설치하지 않음). 시험 파일의 숫자를 옮겨 적었습니다.

### 5.1 기본 파라미터 (`test_smoke.py:41-63`, 시험 `:182-191`)

```text
[0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796,
 1.4835, 0.0614, 0.2629, 1.6483, 0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542]
```

- 길이 21. `defaults.fsrs_params_6`이 이 값이고 `fsrs_params_5`와 `fsrs_params_4`는 비어 있습니다 (`:188-191`).
- 새 설정의 `fsrs_params_6`은 최적화 전까지 비어 있습니다 (`:186`). 비어 있으면 기본값을 쓴다는 해석은 R `check_and_fill_parameters`의 `0 => DEFAULT_PARAMETERS`와 일치합니다.
- 기본 desired retention은 0.9입니다 (`:198-200`, `pytest.approx(0.9)`).

### 5.2 첫 답변 결과 (FSRS 켬, Basic 노트 1개, SM-2 기본 단계)

| 시험 | 입력 | 기대 결과 | 허용 오차 | 위치 |
|---|---|---|---|---|
| Good | 새 카드에 Good | `type = 1`, `queue = 1`(학습), `stability = 2.3065`, `difficulty = 2.118` | 절대 1e-3 | `:203-213` |
| Easy | 새 카드에 Easy | `type = 2`, `queue = 2`(복습), `ivl = 8`, `due = today + 8`, `stability = 8.2956` | `stability` 절대 1e-3 | `:216-226` |
| 학습 중 두 번째 Good | 위 Good 직후 카드를 지금 due로 만들고 Good | `ivl = 2`, `due = today + 2`, `stability = 2.3065`, `difficulty = 2.111` | 절대 1e-3 | `:229-246` |

### 5.3 위 벡터와 3절의 식이 맞는지 계산한 결과

식이 참조 벡터를 재현하는지만 확인했습니다. oracle 값이 아니라 3절 식을 기본 파라미터에 넣은 계산입니다. 스크립트는 저장소 밖 임시 디렉터리에 두었다가 지웠습니다(순수 계산, `uv run --no-project python -I`로 실행). 식 3.2-3.5절을 기본 파라미터에 넣은 것이라 다시 만들 수 있습니다.

| 값 | 계산 | 참조 | 일치 |
|---|---|---|---|
| `factor` | 0.98035 | - | - |
| `D0(3) = w4 - e^(2·w5) + 1` | 2.11810 | 2.118 | 일치 |
| `S0(3) = w2` | 2.3065 | 2.3065 | 일치 |
| `S0(4) = w3` | 8.2956 | 8.2956 | 일치 |
| `I(0.9, 8.2956)` | 8.2956 → 반올림 8 | `ivl = 8` | 일치 |
| `I(0.9, 2.3065)` | 2.3065 → 반올림 2 | `ivl = 2` | 일치 |
| `D0(4)` (클램프 없음) | -4.7716 | - | - |
| 같은 날 Good의 `SInc = e^(w17·w18)·S^(-w19)` | 0.99450 → 하한 1로 `S = 2.3065` | 2.3065 | 일치 |
| 같은 날 Good 뒤 `D` | 2.1112 | 2.111 | 일치 |

- 위 행 중 `S0`와 `D0`의 일치는 식이 단순해서 당연합니다. 의미가 있는 확인은 **같은 날 Good의 `S`가 2.3065로 변하지 않는 것**과 **`D = 2.111`(평균 회귀의 `D0(4)` 클램프 없음 때문에 0.007 내려감)**입니다. 이 둘은 3.5절과 3.6절의 하한 1, 클램프 없는 `D0(4)`가 없으면 틀리게 나옵니다.
- 회상 성공, 실패 식(3.6절)은 이 벡터로 확인되지 않습니다. 참조 벡터가 첫 답변과 같은 날 복습뿐이기 때문입니다. 성공과 실패 식, Hard와 Easy의 곱, `S^(-w9)` 항은 Phase 2의 FSRS parity(5.7절 10번, 답변 5,000회)로 처음 검증됩니다. 이 문서는 그 식을 R과 P의 코드 일치로만 뒷받침합니다.

### 5.4 이 문서가 더 필요로 하는 벡터

- 회상 성공(Hard, Good, Easy)과 실패(Again)의 다음 `S`, `D`. 1일 이상 지난 뒤의 복습.
- 17개, 19개 파라미터에서 온 변환 결과 (3.1절의 규칙).
- `tests/golden/fsrs/defaults.json` (계획 7.7절 Lane C2의 시작 조건). 이 파일은 이번 임무의 범위가 아니며 만들지 않았습니다.
