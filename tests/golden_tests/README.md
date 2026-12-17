# golden 시험과 oracle 하네스

`tests/golden/`은 `anki==26.11` wheel(oracle)이 만든 기준값을 commit한 것입니다. 일반 CI와 기여자는 wheel 없이 이 값만 읽습니다. 이 폴더의 시험은 anki 없이 돕니다.

## 파일

| 경로 | 내용 |
|---|---|
| `tests/golden/PROVENANCE.json` | anki 버전, 생성 명령, 시각, 플랫폼, Python 버전, 정규화 규칙, 파일별 sha256 |
| `tests/golden/smoke/s4-result.json` | smoke test(S4) 결과와 계약 항목 O01-O12의 상태(`확인`, `불일치`, `미확인`) |
| `tests/golden/fsrs/defaults.json` | FSRS-6 기본 파라미터 21개와 desired_retention (Phase 2 FSRS 작업의 시작 조건) |
| `tests/golden/import/v18-small.json` | 얼린 V18 fixture를 정규화한 내용 |
| `tests/fixtures/v18/v18-small.apkg` | oracle이 한 번 만든 뒤 얼린 V18 fixture (`legacy=False`) |

## 명령

```sh
# 재생성한 결과가 commit된 값과 같은지 검사합니다. 연속 2회 결과가 바이트까지 같아야 합니다.
uv run --group oracle python scripts/regen_golden.py --check

# golden과 PROVENANCE.json을 다시 씁니다. 값이 바뀌면 diff를 읽고 소유자가 승인합니다.
uv run --group oracle python scripts/regen_golden.py write

# V18 fixture를 새로 만듭니다. 얼린 파일은 --force 없이는 덮어쓰지 않습니다.
uv run --group oracle python scripts/regen_golden.py fixture-v18 [--force]

# 허용 차이 목록(tests/oracle/KNOWN_DIFFS.md)의 형식과 만료를 검사합니다.
uv run python scripts/check_known_diffs.py

# 일반 시험 (anki 없이)
uv run pytest tests/golden_tests -q
```

## 규칙

- JSON은 UTF-8(BOM 없음), LF, 키 정렬, 들여쓰기 2칸입니다. 부동소수는 소수점 아래 6자리로 반올림합니다. FSRS가 계산한 memory state(stability, difficulty)만 4자리입니다. f32 계산이 플랫폼의 libm에 따라 마지막 비트에서 달라질 수 있기 때문입니다.
- 카드 id, 노트 id, revlog id, 수정 시각, `.apkg` 바이트는 쓰지 않습니다. 날짜는 `due_offset_days`(일), 학습 중 카드는 `due_offset_s`(마지막 복습 시각 대비 초)로 씁니다.
- V18 `.apkg`는 바이트가 실행마다 다릅니다. 그래서 한 번 만들어 얼리고 sha256을 `PROVENANCE.json`에 적습니다. `--check`는 바이트가 아니라 압축을 푼 `collection.anki21b`를 정규화해서 비교합니다.
- 압축 해제에는 zstd가 필요합니다. Python 3.14 이상은 표준 `compression.zstd`, 3.11-3.13은 oracle group의 `zstandard`를 씁니다. 둘 다 없으면 해제 시험 1개를 건너뛰고(`-rs`로 보임) 나머지 형식 시험은 그대로 돕니다.
- oracle 실행은 로컬 시각 02:00-04:00에 거부합니다. `ANKI_TEST_MODE=1`일 때 Anki가 그 구간의 시계를 2시간 옮기기 때문입니다. CI는 `wait-window`로 구간이 끝날 때까지 기다립니다.
- 허용 차이를 늘리지 않습니다. `KNOWN_DIFFS.md`에 항목을 더하거나 허용 범위를 넓히려면 소유자의 승인이 필요합니다.

## 알려진 불일치

`s4-result.json`의 O03은 `불일치`입니다. 계약 6.4절은 FSRS에서 `after.fac`가 0이라고 쓰지만, oracle은 FSRS 복습 카드의 `card.factor`를 기본값 2500으로 둡니다(revlog의 factor는 난이도에서 온 다른 값입니다). 필드 설명을 고칠지는 Lane A와 소유자가 정합니다.
