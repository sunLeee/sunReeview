# 구현 레인 공유 인터페이스 (0.1 학습 화면과 가져오기)

확인일: 2026-12-17. 근거: 사용자 결정(2026-12-17), 계획 `docs/design/anki-port-plan-v2.md` 2.3절 5, 7, 11, 12, 16, 23, 24, 27, 35, 36행과 2.8절, 2.12절, 2.13절, 계약 `docs/design/data-contract.md` 6.3, 6.4, 7.2, 7.3절, `docs/spec/fsrs6.md`.

이 문서는 6개 레인이 서로의 코드를 기다리지 않고 일하기 위한 약속입니다. 타입과 Protocol은 코드로도 있습니다. 문서와 코드가 다르면 코드를 따르고 문서를 고칩니다. 계약 개정(`contract-amendments.md`)의 CI-13(cloze 상한 500), CI-18, CI-42, O03(`after.fac`, `left` 규칙)은 이미 계약으로 봅니다.

## 1. 패키지 배치와 소유 규칙

### 1.1 레인

레인 이름은 시험 파일 이름과 oracle 시험 이름에도 씁니다. 이 6개는 제안입니다. 오케스트레이터가 다르게 나누면 소유 열만 바꿉니다.

| 레인 | 하는 일 | 소유 경로 |
|---|---|---|
| `sm2` | SM-2 스케줄러, 학습 단계, 간격 라벨, fuzz | `src/sunreeview/sched/sm2.py`, `sched/labels.py` |
| `fsrs` | FSRS-6 스케줄러 (`docs/spec/fsrs6.md`) | `src/sunreeview/sched/fsrs6.py` |
| `render` | 템플릿, cloze, 내장 filter, media 참조 | `src/sunreeview/render/` (`types.py` 제외) |
| `apkg` | `.apkg` V11, V18 읽기 | `src/sunreeview/ioport/apkg/` |
| `tabular` | CSV/TSV, 마크다운, xlsx, JSON, 로컬 덱 폴더 | `src/sunreeview/ioport/tabular/` |
| `study` | 학습 화면 UI와 JSON 라우트 | `src/sunreeview/web/static/`, `src/sunreeview/web/study_routes.py` |

### 1.2 디렉터리

```text
src/sunreeview/
  sched/      __init__.py (docstring만)   types.py (공유, 동결)   sm2.py  fsrs6.py  labels.py
  render/     __init__.py (docstring만)   types.py (공유, 동결)   (render 레인의 파일)
  ioport/     __init__.py (docstring만)   model.py (공유, 동결)
    apkg/     __init__.py (docstring만)   (apkg 레인의 파일)
    tabular/  __init__.py (docstring만)   (tabular 레인의 파일)
  web/        backend.py (공유, 동결)     static/ (study 레인)   study_routes.py (study 레인)
tests/impl_interfaces/test_interfaces.py  (이 문서의 코드 시험)
```

### 1.3 소유 규칙

1. 레인은 자기 경로의 파일만 만들고 고칩니다. 다른 레인의 파일을 고치지 않습니다.
2. 공유 파일 4개(`sched/types.py`, `render/types.py`, `ioport/model.py`, `web/backend.py`)는 동결입니다. 필드와 시그니처를 바꾸지 않습니다.
3. 공유 파일에 필요한 것이 있으면 오케스트레이터에 "추가 요청"으로 올립니다. 필드 추가는 기본값이 있는 것만 허용합니다.
4. 모든 `__init__.py`는 docstring만 둡니다. 레인은 `__init__.py`를 고치지 않고 하위 모듈에서 직접 import합니다.
5. 기존 파일(`events.py`, `ids.py`, `store/*`, `web/app.py`, `web/security.py`, `pyproject.toml`, `uv.lock`, `third_party/ported.toml`)은 고치지 않습니다.
6. 새 의존성은 쓰지 않습니다. 필요하면 보고의 `deps_needed`에 적습니다. zstd와 xlsx 읽기가 해당합니다. 표준 라이브러리로 직접 읽을 수 있으면 직접 읽습니다.
7. `src/`는 `anki`와 `aqt`를 import하지 않습니다. 이 규칙은 ruff TID251이 검사합니다.
8. Anki 로직을 옮기면 보고의 `ported`에 (파일, 원본 경로, 원본 commit `d0d3522`)를 적습니다.
9. 로컬 컬렉션(`local/` data-dir의 저장과 큐 구성)은 다음 단계입니다. 이번 레인은 만들지 않습니다. `StudyBackend`의 가짜 구현으로 시험합니다.

### 1.4 의존 방향

```text
sched/types.py   <-  sm2, fsrs, (다음 단계) 큐 구성
render/types.py  <-  render, ioport/model.py
ioport/model.py  <-  apkg, tabular, (다음 단계) 컬렉션 쓰기
sched/types.py, web/backend.py  <-  study
```

- 레인 코드는 위 방향으로만 import합니다. `render`가 `ioport`를, `sm2`가 `fsrs`를 import하지 않습니다.
- `fsrs`는 학습 단계 계산이 `sm2`와 같을 수 있습니다. 이때는 `sched/labels.py`가 병합되기 전까지 자기 파일 안에 임시로 둡니다. 병합 뒤에 합칩니다.
- `events.py`와 `ids.py`는 읽기와 import가 가능합니다. 예를 들어 `ids.card_key`, `ids.ord_from_cloze`, `events.FQ_VALUES`, `store.cache.card_seed`입니다.

## 2. 시그니처와 의미

### 2.1 스케줄러 (`sunreeview.sched.types`)

값은 계약 6.3, 6.4와 같은 정수입니다.

| 타입 | 값 |
|---|---|
| `Rating` (IntEnum) | `AGAIN=1`, `HARD=2`, `GOOD=3`, `EASY=4` |
| `CardType` (IntEnum) | `NEW=0`, `LEARNING=1`, `REVIEW=2`, `RELEARNING=3` |
| `Queue` (IntEnum) | `NEW=0`, `LEARNING=1`, `REVIEW=2`, `DAY_LEARN=3`. suspend와 bury는 여기 없습니다. |
| `RevKind` (IntEnum) | `rev.rk`. `LEARNING=0`, `REVIEW=1`, `RELEARNING=2`, `FILTERED=3` |
| `FQ_*`, `SCHED_*` | `rev.fq`의 `new`, `learn`, `day`, `review`. `rev.sched`의 `sm2`, `fsrs6` |

`CardState`(frozen, 키워드 전용)는 `after`와 1:1입니다. `reps`와 `lapses`만 `after`에 없습니다.

| 필드 | 타입 | 뜻 |
|---|---|---|
| `ty`, `qu` | int | 카드 type, 활성 queue |
| `due` | int, str, None | `qu` 0이면 position, 1이면 epoch 초, 2와 3이면 `YYYY-MM-DD` |
| `ivl` | int | 일 단위 interval |
| `fac` | int | SM-2 ease(천분율). 계약 6.4 규칙 3. FSRS를 켜도 졸업한 카드는 0이 아닙니다. |
| `left` | int | 남은 학습 단계 수만. `단계 + 오늘 남은 단계*1000` 인코딩은 쓰지 않습니다. |
| `s`, `d` | float, None | FSRS stability와 difficulty. SM-2이면 None |
| `reps`, `lapses` | int | 이벤트에서 센 값. `answer`가 `reps`에 1을 더하고, 실패하면 `lapses`에도 1을 더합니다. |
| `lrt`, `odue`, `pos`, `dr`, `dec` | 선택 | 계약 6.4의 선택 필드 |

- `CardState.new_card(pos)`는 초기 상태입니다. `fold.initial_state`와 같습니다.
- `to_after()`는 필수 키 8개와, None이 아닌 선택 키를 담은 dict를 줍니다. `from_after(after, reps=, lapses=)`가 역변환입니다.
- 답변 뒤 `odue`는 항상 0입니다(계약 6.4 규칙 3c). `answer`가 0으로 채웁니다.

`SchedConfig`(frozen, 키워드 전용)는 한 덱 preset의 유효 설정입니다. 기본값은 Anki 기본값이며 oracle로 확인한 값이 아닙니다.

| 필드 | 기본값 | 뜻 |
|---|---|---|
| `learn_steps_min`, `relearn_steps_min` | `(1.0, 10.0)`, `(10.0,)` | 단계(분) |
| `graduating_interval_days`, `easy_interval_days` | 1, 4 | 졸업과 Easy 졸업 간격 |
| `starting_ease` | 2500 | 시작 ease(천분율) |
| `easy_bonus`, `hard_interval`, `interval_modifier` | 1.3, 1.2, 1.0 | 복습 간격 곱 |
| `max_interval_days`, `min_interval_days` | 36500, 1 | 간격 한도, 실패 뒤 최소 간격 |
| `lapse_new_interval` | 0.0 | 실패 뒤 새 간격 비율 (0.0-1.0) |
| `new_per_day`, `review_per_day` | 20, 200 | 일일 한도 (큐 구성이 씁니다) |
| `rollover_hour`, `utc_offset_min` | 4, 0 | 하루의 끝. `next_day_start_epoch(today)`가 계산합니다. |
| `disable_fuzz` | False | fuzz 끔 |
| `leech_threshold`, `leech_suspend` | 8, False | leech 판정과 suspend 여부 |
| `bury_new_siblings`, `bury_review_siblings` | False | 형제 bury (큐 구성이 씁니다) |
| `fsrs_enabled`, `desired_retention`, `fsrs_params` | False, 0.9, `()` | 빈 `fsrs_params`는 기본 21개를 뜻합니다. 길이는 0, 17, 19, 21만 됩니다. |

`AnswerResult(new_state, after, rev_extra, next_due_label)`입니다.

- `after`는 `new_state.to_after()`입니다. `rev` 이벤트의 `after`에 그대로 들어갑니다.
- `rev_extra`는 스케줄러만 아는 `rev` 필드입니다: `rk`, `fq`, `ivl`, `lastivl`, `fac`, `rr`, `sched`. 카드가 leech가 되면 `lk`도 넣습니다(1은 태그, 2는 태그와 suspend).
- `rev.fac`와 `after.fac`는 FSRS에서 다릅니다(계약 6.4 규칙 3b). `rev.fac`는 `rk=3`(cram)이면 0입니다.
- 호출자가 채우는 필드는 `card`, `rating`, `ms`, `did`, `odid`, `day`, `off`, `cv`, `bs`, `pe`입니다.
- `next_due_label`은 새 due까지의 짧은 라벨입니다. 예: `10m`, `4d`.

`Scheduler` Protocol(`runtime_checkable`)입니다.

```python
class Scheduler(Protocol):
    name: str  # "sm2" 또는 "fsrs6". rev.sched 값

    def answer(
        self,
        state: CardState,
        rating: Rating,
        now_epoch: int,
        today: dt.date,
        cfg: SchedConfig,
        *,
        fuzz_seed: int | None = None,
    ) -> AnswerResult: ...
    def preview_intervals(
        self, state: CardState, now_epoch: int, today: dt.date, cfg: SchedConfig
    ) -> dict[Rating, str]: ...
```

- 순수 함수입니다. 시계, 파일, 난수를 읽지 않습니다. 같은 입력은 같은 출력을 냅니다.
- `now_epoch`는 UTC 초입니다. `today`는 rollover를 반영한 학습자 현지 날짜입니다. 호출자가 계산합니다.
- `fuzz_seed`는 `store.cache.card_seed(card_key, day)`입니다. None이거나 `cfg.disable_fuzz`이면 fuzz가 없습니다. `preview_intervals`는 fuzz가 없습니다.
- 오류는 `ValueError`입니다. 잘못된 상태(예: `qu`와 `due` 종류가 안 맞음)를 조용히 고치지 않습니다.
- 어느 스케줄러를 쓸지는 `cfg.fsrs_enabled`로 호출자가 고릅니다. 고르는 코드는 다음 단계입니다.
- 라벨 형식은 `sm2` 레인이 `sched/labels.py`에서 정합니다. Anki의 짧은 형식을 따르고 oracle로 확인합니다.

### 2.2 렌더러 (`sunreeview.render.types`)

| 타입 | 필드 |
|---|---|
| `Field` | `name`, `field_id=None` |
| `CardTemplate` | `name`, `qfmt`, `afmt`, `template_id=None` |
| `Notetype` | `id_key`, `name`, `kind`(`standard` 또는 `cloze`), `fields`, `templates`, `css=""`, `sort_field=None` |
| `Note` | `note_id`, `notetype_key`, `fields`(이름에서 원문으로), `tags=()` |
| `RenderedCard` | `question_html`, `answer_html`, `css`, `media_refs`, `card_ord`, `warnings=()` |

```python
class Renderer(Protocol):
    def render(
        self, note: Note, notetype: Notetype, card_ord: int, *, media_base: str = "/media/"
    ) -> RenderedCard: ...
```

- 위치 인자로 만들 수 있습니다. `CardTemplate("Card 1", "{{Front}}", "{{Back}}")`입니다.
- `card_ord`는 standard이면 템플릿 순서(0부터)입니다. cloze이면 `N - 1`입니다(`ids.ord_from_cloze`). 상한은 cloze 500(CI-13)입니다.
- `answer_html`은 답면 전체입니다. `{{FrontSide}}`가 있으면 질문면을 포함합니다.
- `media_refs`는 HTML이 가리키는 media 이름입니다. 처음 나온 순서이고 중복이 없습니다. 렌더러는 파일을 읽지 않습니다.
- media URL은 `media_base` + 퍼센트 인코딩한 이름입니다. 렌더러는 이름을 정규화하지 않습니다. 필드 텍스트에 저장된 이름이 이미 정규화돼 있어야 합니다(가져오기 때 다시 씁니다).
- `warnings`는 낮춘 기능의 짧은 영어 코드입니다. 예: `unknown_filter:foo`, `latex_not_rendered`, `image_occlusion_mask_missing`. 계획 2.12절의 낮춤 동작을 따릅니다.
- 없는 `card_ord`와 깨진 템플릿은 `RenderError(code)`입니다. 코드는 `E_NOTETYPE`, `E_ORD`, `E_TEMPLATE`, `E_LIMIT`입니다.
- 빈 질문면은 오류가 아닙니다. 호출자가 정합니다.
- 카드 JavaScript는 실행하지 않습니다. HTML은 샌드박스 iframe에서만 보여 줍니다.

### 2.3 가져오기 (`sunreeview.ioport.model`)

값 객체는 모두 frozen입니다. 위치 인자로 만들 수 있습니다.

| 타입 | 필드와 규칙 |
|---|---|
| `ImportedMedia` | `name`, `data_path`, `data`, `size`, `sha1`. `data_path`와 `data` 중 정확히 하나입니다. `sha1`은 reader가 계산한 소문자 hex입니다. |
| `ImportedNotetype` | `key`, `name`, `kind`, `fields`(`Field` 튜플), `templates`(`CardTemplate` 튜플), `css`, `sort_field`. `to_notetype()`이 렌더러용 `Notetype`을 줍니다. |
| `ImportedNote` | `guid`(없으면 빈 문자열), `notetype_key`, `fields`(튜플 또는 이름 사전), `tags`, `deck_path`(튜플), `source_ref`. `field_map(names)`가 이름 사전을 줍니다. |
| `ImportedDeck` | `path`, `description=""`, `source_ref=None` |
| `ImportNotice` | `code`, `message`, `source_ref=None`. 중단하지 않는 경고입니다. |
| `ImportedPackage` | `source_format`, `notetypes`, `notes`, `media`, `decks`, `warnings=()`, `workdir=None`. `cleanup()`과 컨텍스트 관리자가 `workdir`을 지웁니다. |

- 원래 요청은 `deck_path: list[str]`과 `warnings: list[Warning]`이었습니다. 불변을 위해 튜플로 했습니다. `Warning`은 내장 이름이라 `ImportNotice`로 했습니다.
- `source_format`은 `apkg-v11`, `apkg-v18`, `csv`, `tsv`, `markdown`, `xlsx`, `json`, `folder` 중 하나입니다.
- reader는 id를 만들지 않고 컬렉션에 쓰지 않습니다. guid, note_id, media 이름 정규화는 다음 단계의 쓰기 코드가 합니다.
- 예외 계열의 뿌리는 `PackageImportError`입니다. 내장 `ImportError`를 가리지 않으려고 이 이름을 씁니다.

| 예외 | `code` | 쓰는 때 |
|---|---|---|
| `PackageImportError` | `E_IMPORT` | 다른 모든 실패 |
| `UnsupportedFormatError` | `E_FORMAT` | reader가 모르는 형식 |
| `UnsafePackageError` | `E_UNSAFE` | zip-slip, 절대 경로, 링크, 위험한 media 이름 |
| `LimitExceededError` | `E_LIMIT` | `ImportLimits` 초과 |
| `TooNewError` | `E_TOO_NEW` | 알 수 없는 새 버전의 패키지 |
| `CorruptPackageError` | `E_CORRUPT` | 내용 손상. 필드 수가 맞지 않는 노트 등 |
| `MissingDependencyError` | `E_DEPENDENCY` | zstandard나 xlsx 읽기 라이브러리가 없음 |

경고 코드는 `W_`로 시작합니다. 기본 코드는 `W_MEDIA_SHA1`, `W_MEDIA_MISSING`, `W_NOTE_SKIPPED`, `W_GUID_REPLACED`, `W_UNSUPPORTED`, `W_TRUNCATED`입니다. 더 만들 수 있습니다.

`ImportLimits`(frozen)의 기본값은 근거 없는 값입니다. 추측입니다. 실제 파일로 재고 정합니다.

| 필드 | 기본값 | 뜻 |
|---|---|---|
| `max_bytes` | 256 MiB | 원본 파일 크기 |
| `max_files` | 50,000 | 압축 멤버 또는 폴더 항목 수 |
| `max_expanded_bytes` | 1 GiB | 풀린 바이트 합 |
| `max_notes` | 200,000 | 노트 수 |
| `max_depth` | 32 | 폴더, JSON, XML, 덱 경로의 깊이 |
| `max_field_bytes` | 1 MiB | 필드 하나 |
| `max_media_bytes` | 64 MiB | media 파일 하나 |

`limits.check("notes", n)`은 `max_notes`를 넘으면 `LimitExceededError`를 냅니다. 이름은 `max_` 뒤의 부분입니다.

```python
class PackageReader(Protocol):
    name: str  # 예: "apkg", "csv"
    extensions: tuple[str, ...]  # 소문자, 점 포함. 폴더 reader는 ()

    def sniff(self, path: Path) -> bool: ...
    def read(self, path: Path, limits: ImportLimits = DEFAULT_LIMITS) -> ImportedPackage: ...
```

- `sniff`는 틀린 파일에 예외를 내지 않고 False를 줍니다. 파일 앞 몇 바이트만 봅니다.
- `read`는 신뢰하지 않는 입력을 읽습니다. 크기, 개수, 깊이 상한을 지키고 모든 경로를 검사합니다.
- 압축 해제는 풀기 전에 선언 크기를 검사하고, 풀면서 실제 바이트도 셉니다. 선언 크기를 믿지 않습니다.
- XML(xlsx)은 외부 엔티티와 DTD를 읽지 않습니다. HTML은 해석하지 않고 문자열로 둡니다.
- 풀린 media는 `workdir`에만 씁니다. 이름이 어떻든 `workdir` 밖에는 쓰지 않습니다.
- 한 파일의 문제는 `ImportNotice`로 알리고 계속합니다. 패키지 전체의 문제는 예외입니다.
- 같은 입력은 같은 출력을 냅니다. 순서는 원본의 순서입니다.

### 2.4 학습 backend (`sunreeview.web.backend`)

```python
class StudyBackend(Protocol):
    def list_decks(self) -> list[DeckSummary]: ...
    def next_card(self, deck_id: str | None = None) -> StudyState: ...
    def answer(
        self, card_id: str, rating: Rating, *, ms: int, card_token: str
    ) -> AnswerOutcome: ...
    def import_file(self, path: Path) -> ImportOutcome: ...
    def media_path(self, name: str) -> Path: ...
```

모두 동기 메서드입니다. 서버가 하나의 잠금 안에서 작업 스레드로 한 번에 하나씩 부릅니다. 그래서 backend가 스레드 안전할 필요는 없습니다.

| dataclass (frozen, 키워드 전용) | 필드 |
|---|---|
| `QueueCounts` | `new`, `learn`, `review` |
| `DeckSummary` | `deck_id`, `name`, `path`, `counts`, `total_cards`, `next_due_label=None` |
| `StudyCard` | `card_id`, `deck_id`, `deck_name`, `queue`, `question_html`, `answer_html`, `css`, `intervals`, `card_token`, `warnings=()` |
| `StudyState` | `card`(None이면 큐 끝), `counts`, `next_due_label=None` |
| `AnswerOutcome` | `card_id`, `rating`, `next_due_label`, `event_id`, `next`(`StudyState`) |
| `ImportOutcome` | `source_format`, `decks`, `notes_added`, `notes_skipped`, `notes_updated`, `media_added`, `warnings` |
| `ImportNoticeInfo` | `code`, `message`, `source_ref` |

- 모든 dataclass에 `to_dict()`가 있습니다. 이 결과가 5절 JSON 응답의 본문입니다.
- `next_card`와 `answer`가 `StudyState`를 주는 이유는 큐 끝 화면에도 개수와 다음 due가 필요해서입니다. 원래 요청에는 `StudyState`가 없었습니다. 보조 타입으로 추가했습니다.
- `next_card`는 답이 없으면 같은 카드를 다시 줍니다. 새로고침이 카드를 건너뛰지 않습니다.
- `card_token`은 불투명한 문자열입니다. 카드의 스케줄이 바뀌면 달라집니다. 다른 탭에서 이미 답한 카드의 두 번째 답변은 `StaleCardError`가 됩니다.
- 오류 클래스는 `BackendError`의 하위 클래스입니다. `code`와 `status`를 갖고 `to_dict()`가 오류 JSON을 줍니다.

| 오류 | `code` | HTTP |
|---|---|---|
| `BadRequestError` | `bad_request` | 400 |
| `NotFoundError` | `not_found` | 404 |
| `StaleCardError` | `stale_card` | 409 |
| `ImportFailedError` | `import_failed` | 422 (`detail.code`에 `E_*`) |
| `BackendError` | `internal_error` | 500 |

## 3. 데이터 흐름

### 3.1 학습 흐름

텍스트 다이어그램입니다.

```text
정상 경로
(U1 학습 화면) -> (A1 GET /api/study/next) -> (B1 next_card) -> (Q1 큐에서 카드 고름)
(Q1) -> (R1 Renderer.render) -> (S1 Scheduler.preview_intervals) -> (U2 카드와 버튼 라벨 표시)
(U2) -> (A2 POST /api/study/answer) -> (B2 answer) -> (S2 Scheduler.answer)
(S2) -> (E1 rev 이벤트 추가) -> (F1 fold와 캐시 갱신) -> (O1 AnswerOutcome) -> (U1)
실패 경로
(Q1) ..큐가 비었음..> (X1 큐 종료 화면: 개수 0과 next_due_label)
(R1) ..RenderError..> (X3 그 카드를 건너뜀, 경고 기록) ..> (Q1)
(B2) ..card_token 불일치..> (X2 409 stale_card) ..> (U1 다시 불러옴)
노드 16개, 간선 18개 (정상 13, 실패 5)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart TD
  U1["U1 학습 화면"] --> A1["A1 GET /api/study/next"]
  A1 --> B1["B1 next_card"]
  B1 --> Q1["Q1 큐에서 카드 고름"]
  Q1 --> R1["R1 Renderer.render"]
  R1 --> S1["S1 Scheduler.preview_intervals"]
  S1 --> U2["U2 카드와 버튼 라벨 표시"]
  U2 --> A2["A2 POST /api/study/answer"]
  A2 --> B2["B2 answer"]
  B2 --> S2["S2 Scheduler.answer"]
  S2 --> E1["E1 rev 이벤트 추가"]
  E1 --> F1["F1 fold와 캐시 갱신"]
  F1 --> O1["O1 AnswerOutcome"]
  O1 --> U1
  Q1 -.->|"큐가 비었음"| X1["X1 큐 종료 화면"]
  R1 -.->|"RenderError"| X3["X3 그 카드를 건너뜀"]
  X3 -.-> Q1
  B2 -.->|"card_token 불일치"| X2["X2 409 stale_card"]
  X2 -.-> U1
```

- `rev` 이벤트의 필드는 `AnswerResult.rev_extra`와 호출자의 값을 합쳐 만듭니다. 줄 형식은 계약 6.3을 통과해야 합니다.
- 이벤트 추가(E1)와 캐시 갱신(F1)은 `store/eventlog.py`와 `store/cache.py`의 몫이며 다음 단계의 backend가 부릅니다.
- 학습 화면의 첫 구현은 가짜 backend로 U1, U2, X1, X2를 완성합니다.

### 3.2 가져오기 흐름

텍스트 다이어그램입니다.

```text
정상 경로
(I1 파일 또는 폴더 선택) -> (I2 POST /api/import) -> (I3 import_file) -> (I4 경로 검사)
(I4) -> (I5 reader 고르기: extension과 sniff) -> (I6 reader.read, limits) -> (I7 ImportedPackage)
(I7) -> (I8 컬렉션에 쓰기: 다음 단계) -> (I9 ImportOutcome) -> (I10 결과 화면)
실패 경로
(I4) ..없는 경로, 위험한 경로..> (Y1 PackageImportError, 422 import_failed)
(I5) ..맞는 reader 없음 E_FORMAT..> (Y1)
(I6) ..상한 초과, 손상, 위험..> (Y1)
(I6) ..파일 하나의 문제..> (W1 ImportNotice 모음) ..> (I9)
(Y1) ..> (I10)
노드 12개, 간선 15개 (정상 9, 실패 6)
```

Mermaid 다이어그램입니다.

```mermaid
flowchart TD
  I1["I1 파일 또는 폴더 선택"] --> I2["I2 POST /api/import"]
  I2 --> I3["I3 import_file"]
  I3 --> I4["I4 경로 검사"]
  I4 --> I5["I5 reader 고르기"]
  I5 --> I6["I6 reader.read"]
  I6 --> I7["I7 ImportedPackage"]
  I7 --> I8["I8 컬렉션에 쓰기 (다음 단계)"]
  I8 --> I9["I9 ImportOutcome"]
  I9 --> I10["I10 결과 화면"]
  I4 -.->|"없는 경로, 위험한 경로"| Y1["Y1 422 import_failed"]
  I5 -.->|"맞는 reader 없음"| Y1
  I6 -.->|"상한 초과, 손상, 위험"| Y1
  I6 -.->|"파일 하나의 문제"| W1["W1 ImportNotice 모음"]
  W1 -.-> I9
  Y1 -.-> I10
```

- reader 고르기는 확장자가 맞는 reader 중 `sniff`가 True인 첫 reader입니다. `.csv`와 `.tsv`와 `.md`는 확장자를 먼저 봅니다. 폴더는 폴더 reader입니다.
- `.json`은 Anki 형식이 아니라 이 앱의 JSON 가져오기 형식입니다. 형식은 `tabular` 레인이 `tests/ioport/tabular`의 fixture와 함께 정합니다.
- 가져오기는 0.1에서 동기 호출입니다. 진행률은 범위 밖입니다.
- 스케줄 상태가 있는 apkg도 새 카드로 가져옵니다(위임 결정 10). 복습 기록 가져오기는 P1입니다.

## 4. 시험 배치 규약

| 레인 | 일반 시험 | oracle 시험 | fixture |
|---|---|---|---|
| `sm2`, `fsrs` | `tests/sched/test_sm2_*.py`, `test_fsrs_*.py` | `tests/oracle/test_sm2_*.py`, `test_fsrs_*.py` | `tests/sched/` 안 |
| `render` | `tests/render/test_render_*.py` | `tests/oracle/test_render_*.py` | `tests/render/` 안 |
| `apkg` | `tests/ioport/apkg/test_apkg_*.py` | `tests/oracle/test_apkg_*.py` | `tests/ioport/apkg/` 안. 작은 파일은 시험이 직접 만듭니다. |
| `tabular` | `tests/ioport/tabular/test_tabular_*.py` | (없음) | `tests/ioport/tabular/` 안 |
| `study` | `tests/web/test_study_*.py` | (없음) | 가짜 backend는 `tests/web/_study_fakes.py` |

- 이 저장소의 시험 폴더에는 `__init__.py`가 없습니다. 그래서 시험 파일 이름이 저장소 전체에서 유일해야 합니다. 레인 접두어가 그 약속입니다. 도우미 모듈도 `_<레인>_helpers.py`처럼 접두어를 둡니다.
- `conftest.py`는 폴더마다 따로 둡니다. 다른 폴더의 conftest를 고치지 않습니다. `tests/conftest.py`는 고치지 않습니다.
- oracle 시험은 `tests/oracle/` 안에 있으면 `oracle` 표식이 자동으로 붙습니다. 실행은 `ANKI_TEST_MODE=1 uv run --group oracle pytest -m oracle -q`입니다.
- 일반 시험은 `anki`를 import하지 않습니다. oracle이 만든 값은 JSON fixture로 굳혀서 일반 시험이 읽게 해도 됩니다. 출처를 fixture 옆에 적습니다.
- 시험을 약하게 만들어 통과시키지 않습니다. 기대값을 바꿀 때는 이유를 보고에 적습니다.
- 신뢰하지 않는 입력의 시험을 포함합니다. 경로 탈출, 압축 폭탄, 깊은 중첩, 큰 필드, 잘못된 UTF-8, 외부 엔티티입니다.
- 이 문서의 코드 시험은 `tests/impl_interfaces/test_interfaces.py`입니다. 공유 파일을 바꾸는 요청은 이 시험도 함께 고칩니다.
- 검사 명령은 `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`입니다. 작업 트리 안에서 통과해야 합니다.

## 5. JSON API 명세

UI 레인과 다음 단계의 backend 서버가 공유합니다. 라우트 코드는 `web/study_routes.py`(study 레인)에 두고 `StudyBackend`만 부릅니다.

### 5.1 공통 규칙

- 모든 경로는 `/api/` 아래입니다. 서버는 `127.0.0.1`에서만 듣습니다.
- 모든 요청에 세션 쿠키가 필요합니다(`web/security.py` H2). 없으면 401 `token_required`입니다. 브라우저가 `/api/` 밖의 주소를 직접 열면(GET, `Accept`에 `text/html`) JSON 대신 안내 페이지(`static/launch-needed.html`)를 같은 401로 돌려줍니다.
- POST는 `Origin`이 앱 origin이어야 하고(H3) `Content-Type: application/json`이어야 합니다. 본문은 1 MiB 이하입니다(H4).
- 응답은 UTF-8 JSON입니다. 예외는 media 경로입니다.
- JSON 키는 5.2-5.6절의 표대로입니다. 모르는 키가 요청에 있으면 400 `bad_request`입니다.
- 응답에 이 컴퓨터의 파일 경로를 넣지 않습니다. 오류 메시지에도 넣지 않습니다.

오류 형식입니다. 보안 미들웨어의 형식(`{"error", "message"}`)과 같고 `detail`만 선택 필드입니다.

```json
{"error": "stale_card", "message": "The card changed. Reload it.", "detail": null}
```

`detail`은 없을 수 있습니다. `import_failed`에서는 `{"code": "E_LIMIT", "source_ref": "..."}`입니다.

| HTTP | `error` | 뜻 |
|---|---|---|
| 400 | `bad_request` | 요청 JSON이 규칙에 맞지 않음 |
| 401 | `token_required` | 세션 쿠키 없음 (미들웨어) |
| 403 | `origin_not_allowed`, `path_not_allowed` | (미들웨어, media) |
| 404 | `not_found` | 덱, 카드, media가 없음 |
| 409 | `stale_card` | `card_token`이 맞지 않음 |
| 413, 415 | `body_too_large`, `json_content_type_required` | (미들웨어) |
| 422 | `import_failed` | reader가 실패함 |
| 500 | `internal_error` | 예상 못 한 실패. 메시지는 고정 문장입니다. |

### 5.2 `GET /api/decks`

요청 본문이 없습니다. 응답 200입니다.

```json
{"decks": [{
  "deck_id": "string", "name": "Lang::Korean", "path": ["Lang", "Korean"],
  "counts": {"new": 20, "learn": 0, "review": 3},
  "total_cards": 120, "next_due_label": null
}]}
```

- `decks`는 부모가 자식보다 앞에 오는 안정된 순서입니다.
- `counts`는 오늘 남은 개수입니다. 하위 덱을 포함합니다.
- `next_due_label`은 오늘 더 볼 카드가 없을 때 다음 카드가 오는 시점입니다. 없으면 null입니다.

### 5.3 `GET /api/study/next?deck=<deck_id>`

`deck`은 선택입니다. 없으면 모든 덱입니다. 같은 키를 두 번 보내면 400입니다. 응답 200입니다.

```json
{
  "card": {
    "card_id": "<card_key>", "deck_id": "string", "deck_name": "Lang::Korean",
    "queue": "new",
    "question_html": "...", "answer_html": "...", "css": "...",
    "intervals": {"1": "1m", "2": "6m", "3": "10m", "4": "4d"},
    "card_token": "opaque", "warnings": []
  },
  "counts": {"new": 19, "learn": 0, "review": 3},
  "next_due_label": null
}
```

- 큐가 끝났으면 `"card": null`입니다. `counts`는 모두 0이고 `next_due_label`이 다음 시점입니다. 이 경우도 200입니다.
- `queue`는 `new`, `learn`, `day`, `review` 중 하나입니다(`rev.fq`와 같은 값).
- `intervals`의 키는 평가 번호 문자열 `"1"`부터 `"4"`입니다. 값은 버튼 라벨입니다.
- 알 수 없는 `deck`은 404 `not_found`입니다.

### 5.4 `POST /api/study/answer`

```json
{"card_id": "<card_key>", "rating": 3, "ms": 4200, "card_token": "opaque"}
```

| 필드 | 규칙 |
|---|---|
| `card_id` | 문자열. `ids.is_card_key`를 통과해야 합니다. |
| `rating` | 정수 1-4. 불리언은 거부합니다. |
| `ms` | 정수 0-3,600,000. 학습 화면이 카드를 보인 뒤 잰 시간입니다. |
| `card_token` | 문자열, 128자 이하. 5.3의 값을 그대로 보냅니다. |

응답 200입니다.

```json
{
  "card_id": "<card_key>", "rating": 3, "next_due_label": "10m",
  "event_id": "d-xxxxxxxxxxxx:42",
  "next": {"card": null, "counts": {"new": 0, "learn": 1, "review": 0}, "next_due_label": "10m"}
}
```

- `next`는 5.3의 응답과 같은 모양입니다. UI는 다음 카드를 위해 따로 요청하지 않아도 됩니다.
- 이미 답한 카드나 토큰이 다른 카드는 409 `stale_card`입니다. UI는 5.3을 다시 부릅니다.
- 같은 답변 요청을 두 번 보내도 이벤트는 한 번만 씁니다. 두 번째는 409입니다.
- 알 수 없는 `card_id`는 404입니다.

### 5.5 `POST /api/import`

```json
{"path": "/absolute/path/to/file-or-folder"}
```

- 이 서버는 `application/json` 본문만 받습니다. 그래서 파일을 올리지 않고 이 컴퓨터의 경로를 보냅니다. 데스크톱 앱은 창의 파일 선택 상자로 경로를 얻습니다.
- 브라우저 모드에서는 경로를 입력하는 칸을 둡니다. 선택 상자 방식은 `study` 레인이 정합니다.
- `path`는 절대 경로 문자열이고 4096자 이하입니다. 상대 경로와 `file://`는 400입니다. 없는 경로는 404입니다.
- 형식은 reader가 확장자와 `sniff`로 고릅니다. 요청에 형식 힌트는 없습니다.

응답 200입니다.

```json
{
  "source_format": "apkg-v18", "decks": ["Lang::Korean"],
  "notes_added": 120, "notes_skipped": 2, "notes_updated": 0, "media_added": 15,
  "warnings": [{"code": "W_MEDIA_SHA1", "message": "...", "source_ref": "media 7"}]
}
```

- 일부 노트만 건너뛰어도 200입니다. 건너뜀은 `notes_skipped`와 `warnings`에 보입니다.
- 읽기에 실패하면 422 `import_failed`이고 `detail.code`가 `E_*`입니다. 컬렉션은 바뀌지 않습니다.
- 가져오기 동안 응답이 늦을 수 있습니다. UI는 진행 표시를 보이고 버튼을 막습니다.

### 5.6 `GET /api/media/<name>`

- `<name>`은 media 이름 하나입니다. 폴더 구분자가 없습니다. 퍼센트 인코딩을 한 번 풉니다.
- 카드 HTML 안의 URL은 `/media/<name>`입니다(렌더러의 `media_base`). `/api/media/<name>`은 같은 처리기를 가리키는 다른 경로입니다. 어느 쪽이나 같은 규칙입니다.
- 서버는 `backend.media_path(name)`로 파일을 얻고 `web.paths.ensure_safe_path`로 한 번 더 검사합니다.
- 응답 200은 파일 바이트입니다. `Content-Type`은 확장자로 정합니다. `Content-Security-Policy`는 `MEDIA_CSP`, `X-Content-Type-Options`는 `nosniff`입니다.
- 없는 파일은 404 `not_found`, 안전하지 않은 이름은 403 `path_not_allowed`입니다. 두 경우의 본문은 5.1의 오류 JSON입니다.

### 5.7 카드 HTML을 보이는 법

- UI는 `question_html`과 `answer_html`을 메인 페이지의 DOM에 넣지 않습니다. 카드 HTML은 신뢰하지 않는 입력입니다.
- UI는 `sandbox="allow-scripts"`만 가진 iframe에 보입니다. `allow-same-origin`을 주지 않습니다.
- iframe이 HTML을 받는 길(서버의 카드 내용 경로와 `CARD_CSP`, 또는 `srcdoc`)은 `study` 레인과 서버 담당이 정합니다. 이 문서는 JSON 필드만 고정합니다. 미결입니다.

## 6. 변경 규칙과 미결 항목

변경 규칙입니다.

- 이 문서와 공유 파일 4개의 필드, 시그니처, 코드 값을 바꾸는 요청은 오케스트레이터가 받습니다.
- 기본값이 있는 필드 추가는 호환되는 변경입니다. 필드 삭제와 이름 변경은 호환되지 않습니다. 레인 전부에 알립니다.

미결 항목입니다. 모두 레인이 정하거나 다음 단계가 정합니다.

| 항목 | 담당 |
|---|---|
| 간격 라벨의 정확한 형식 (`<1m`, `1.2mo` 같은 경계) | `sm2`가 oracle로 확인 |
| `rev.lastivl`과 `rev.ivl`의 학습 단계 표기(음수 초) 규칙 | `sm2`가 oracle로 확인 |
| `rev.fac`의 FSRS 환산(계약 6.4 규칙 3b)과 `rr` 계산 | `fsrs` |
| fuzz의 PRNG (Anki와 같지 않음, 계획 1.16) | `sm2`, `fsrs`가 함께 |
| 기본 `ImportLimits` 값 | 실제 파일로 잰 뒤 `apkg`, `tabular` |
| JSON 가져오기 형식, 마크다운 형식, 폴더 형식 | `tabular` |
| 카드 HTML을 iframe에 넘기는 길 | `study`와 서버 |
| 마지막 답변 undo (계약 6.6, VS5)의 API | 다음 단계. `StudyBackend`에 메서드 추가로 확장합니다. |
| 가져온 media 이름의 정규화와 필드 안 참조 다시 쓰기 | 다음 단계의 컬렉션 쓰기 |
| 오류 메시지의 catalog 키 (`catalog.py`는 고치지 않음) | 다음 단계 |
| `deck_id`의 형태 (로컬 컬렉션 id 또는 `ids.is_deck_id`) | 다음 단계. 지금은 불투명 문자열입니다. |
