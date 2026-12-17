# P0 slice의 backend RPC 열거와 "약 180개", "약 40개" 확인 (Lane F)

확인일: 2026-12-17. 담당: Lane F. 근거 계획: `docs/design/anki-port-plan-v2.md` 1.8절, 2.5절 표, 2.13절, 7.6절 [Lane F] 항목 6, U11.

이 문서는 Anki의 protobuf 정의에서 이름을 열거하고 세었습니다. 코드를 실행하지 않았습니다. 새 설계는 RPC를 쓰지 않으므로(계획 1.8절 "protobuf RPC와 PyBackend는 쓰지 않습니다") 이 목록은 "P0가 같은 동작을 Python 함수로 제공해야 하는 Anki RPC의 이름"입니다.

## 1. 방법과 환경

- 소스: `/tmp/anki-src/repo`, commit `d0d3522`. 읽기 전용입니다.
- proto 열거: `proto/anki/*.proto`의 `rpc` 줄과 `service` 줄을 정규식으로 읽었습니다 (스크립트는 저장소 밖 임시 디렉터리에 두었다가 지웠습니다. 읽기 전용입니다). `grep -c '^\s*rpc ' proto/anki/*.proto`로도 같은 합계를 얻었습니다.
- 이름 변환: Python 래퍼의 이름은 proto 이름의 snake_case입니다 (`rslib/proto_gen/src/lib.rs:156`의 `method.name().to_snake_case()`, `rslib/proto/python.rs`의 `render_method`).
- pylib 래퍼가 만들어지는 서비스: `rslib/proto/python.rs`는 `BackendAnkidroidService`와 `BackendFrontendService`를 건너뜁니다. 그 둘을 뺀 나머지가 `_backend_generated.py`에 들어갑니다.
- "호출하는 이름": `pylib/anki`와 `qt/aqt`의 `.py`에서 `\w*backend\w*\s*\.\s*<이름>` 형태로 접근하는 이름 중 proto에 있는 것을 셌습니다. `_vendor`는 제외했고 `_raw` 접미사는 뗐습니다. `qt/aqt/mediasrv.py`의 `exposed_backend_list`(동적 `getattr`, `mediasrv.py:1277`)는 따로 더했습니다.

## 2. 전체 개수 (U11의 "약 180개")

### 2.1 proto별 RPC 줄 수

| proto | 줄 수 | proto | 줄 수 |
|---|---|---|---|
| scheduler | 39 | tags | 11 |
| frontend | 27 | import_export | 11 |
| decks | 24 | config | 11 |
| notetypes | 19 | media | 10 |
| card_rendering | 17 | deck_config | 10 |
| collection | 16 | sync | 9 |
| notes | 14 | search | 9 |
| ankidroid | 13 | image_occlusion | 6 |
| i18n | 6 | stats | 5 |
| cards | 5 | github, ankiweb, ankihub | 각 2 |
| links | 1 | **합계** | **269** |

- 합계 269는 map 12의 `data_model[8]`(`12-media-sync-backend.json:336`)과 줄마다 같습니다.
- 그러나 `collection`, `card_rendering`, `i18n`의 `Backend*Service`가 같은 이름을 다시 선언합니다(`StripHtml`, `LatestProgress`, `SetWantsAbort`, `TranslateString`, `FormatTimespan`, `I18nResources`, 6개). **고유 이름은 263개**입니다.
- map 12의 "약 214개"(`:291`, 269 − 27 − 13 − 2 − 2 − 2 − 9)는 줄 수 기준이라 이 6개를 두 번 셉니다. 고유 이름 기준으로는 **208개**입니다. 계산입니다: 263 − 27(frontend) − 13(ankidroid) − 6(github, ankiweb, ankihub) − 9(sync) = 208.

### 2.2 pylib가 호출하는 고유 이름

| 범위 | 개수 |
|---|---|
| pylib 래퍼가 생성되는 고유 이름 (263에서 ankidroid 13과 frontend 27을 뺀 값) | 223 |
| **`pylib/anki`가 backend로 호출하는 고유 이름** | **179** |
| `qt/aqt`가 호출하는 고유 이름 | 16 (그중 pylib에 없는 것 11) |
| pylib 또는 aqt가 호출하는 고유 이름 | 190 |
| `mediasrv.py`의 `exposed_backend_list` (프런트 직접 통로) | 55 |
| 위 셋의 합집합 | 212 |
| 생성되지만 pylib, aqt, 목록 어디서도 호출되지 않는 이름 | 11 (`add_notetype`, `compute_fsrs_params_from_items`, `counts_for_deck_today`, `evaluate_params`, `fsrs_benchmark`, `get_deck_config`, `render_uncommitted_card`, `set_custom_certificate`, `strip_html`, `translate_string`, `update_deck`) |

**판정: "pylib가 호출하는 고유 이름 약 180"은 맞다.** `pylib/anki` 기준 179입니다. aqt와 프런트 통로까지 더하면 212이므로, 수치를 인용할 때는 어느 범위인지 적어야 합니다.

한계:

- 호출 판정은 정규식입니다. `getattr`로 이름을 조립하는 곳은 `mediasrv.py:1277` 하나를 찾았고 그 목록은 따로 더했습니다. 다른 동적 호출은 찾지 못했습니다.
- `\w*backend\w*` 접근자가 아닌 별칭(`b = col._backend`)은 찾지 못했습니다 (`grep -rnE '=\s*[A-Za-z_.]*_?backend\s*$'`는 `self.backend = backend` 같은 속성 대입만 냈습니다).
- 이름이 proto에 있고 `backend` 객체가 아닌 다른 객체에서 같은 이름이 쓰이는 경우의 오탐은 걸러내지 못했습니다. 그러나 과대 계수가 있어도 179가 약 180이라는 결론은 바뀌지 않습니다. 추측입니다: 오탐은 있어도 한 자리 수입니다.

## 3. P0 slice의 RPC (U11의 "약 40개")

### 3.1 범위 정의

계획에는 "P0 slice의 RPC 이름"이라는 목록이 없었습니다. 그래서 다음 기준으로 정했습니다. 추측입니다: 이 범위 정의 자체는 계획에서 나온 것이 아니라 이 문서의 판단입니다.

- 범위 안: 계획 2.13절의 VS1-VS7(`.apkg` import, 렌더링, 큐 빌드, 답변, undo, 재구축, 큐 종료 상태)과 계획 36행의 Frontend P0(덱 목록, 복습 페이지, import, 통계, 설정, 큐 종료 상태).
- 범위 밖: 검색 전체(20행 P1, 계획 2.9절), 필터 덱과 custom study(17행 P1), deck options 일괄 갱신(19행 P1), 통계 P1(22행), CSV/JSON import와 `.colpkg`(24행 P1), export(25행 P2), FSRS optimizer와 simulator(13, 14행 P2), image occlusion(10행 P2), sync 전부.
- 기준 경로: Anki 자신의 복습 경로를 따라 어떤 RPC를 부르는지 읽었습니다. `qt/aqt/reviewer.py`, `overview.py`, `deckbrowser.py`, `qt/aqt/operations/{scheduling,deck,collection,note}.py`, `pylib/anki/scheduler/{base,v3}.py`, `pylib/anki/{collection,media,decks,template}.py`, `ts/reviewer`, `ts/routes/{congrats,import-anki-package}`.
- 등급: **A** 핵심(없으면 VS1-VS7이 성립하지 않음), **B** 조건부(P0 화면에 있지만 계획이 정책을 따로 정했거나 선택 기능), **C** 교사 모드 편집(계획 5행이 노트 add, update, remove를 `port-P0`로 두었지만 P0 화면의 범위는 36행의 "노트 편집은 교사 모드"뿐이라 포함 여부가 정해지지 않았습니다).
- 표의 "호출" 열: `P`는 `pylib/anki`가 호출, `Q`는 `qt/aqt`가 호출, `M`은 `exposed_backend_list`에 있음, `-`는 해당 없음. `.proto` 위치는 줄 번호입니다.

### 3.2 열거

| 등급 | RPC | 위치 | 이름 | 호출 | 쓰임 |
|---|---|---|---|---|---|
| A | `GetQueuedCards` | `proto/anki/scheduler.proto:18` | get_queued_cards | P-- | VS3 큐 빌드 |
| A | `AnswerCard` | `proto/anki/scheduler.proto:19` | answer_card | P-- | VS4 답변 |
| A | `GetSchedulingStates` | `proto/anki/scheduler.proto:38` | get_scheduling_states | P-- | 답변 단추의 다음 상태 |
| A | `DescribeNextStates` | `proto/anki/scheduler.proto:39` | describe_next_states | P-- | 단추 라벨(다음 간격) |
| A | `StateIsLeech` | `proto/anki/scheduler.proto:40` | state_is_leech | P-- | 답변의 leech 판정(`lk`) |
| A | `SchedTimingToday` | `proto/anki/scheduler.proto:20` | sched_timing_today | P-- | 날짜 경계(rollover) |
| A | `CongratsInfo` | `proto/anki/scheduler.proto:26` | congrats_info | P-- | VS7 큐 종료 상태 |
| A | `StudiedToday` | `proto/anki/scheduler.proto:21` | studied_today | P-- | 덱 목록의 오늘 학습 문장 |
| A | `StudiedTodayMessage` | `proto/anki/scheduler.proto:22` | studied_today_message | P-- | 오늘 통계 문장 |
| A | `GetCard` | `proto/anki/cards.proto:13` | get_card | P-M | 복습 화면의 카드 읽기 |
| A | `GetUndoStatus` | `proto/anki/collection.proto:15` | get_undo_status | P-- | VS5 undo 가능 여부 |
| A | `Undo` | `proto/anki/collection.proto:16` | undo | P-- | VS5 undo 1회 |
| A | `RenderExistingCard` | `proto/anki/card_rendering.proto:18` | render_existing_card | P-- | VS2 렌더링 |
| A | `ExtractAvTags` | `proto/anki/card_rendering.proto:15` | extract_av_tags | P-- | `[sound:]` 추출 |
| A | `StripAvTags` | `proto/anki/card_rendering.proto:21` | strip_av_tags | P-- | AV 태그 제거 |
| A | `DeckTree` | `proto/anki/decks.proto:18` | deck_tree | P-- | 덱 목록과 오늘 개수 |
| A | `GetCurrentDeck` | `proto/anki/decks.proto:37` | get_current_deck | P-- | 선택한 덱 |
| A | `SetCurrentDeck` | `proto/anki/decks.proto:36` | set_current_deck | P-- | 덱 선택 |
| A | `SetDeckCollapsed` | `proto/anki/decks.proto:25` | set_deck_collapsed | P-- | 덱 목록 접기 |
| A | `GetAbsoluteMediaPath` | `proto/anki/media.proto:22` | get_absolute_media_path | --M | `/media/<name>` 서빙 |
| A | `ExtractMediaFiles` | `proto/anki/media.proto:21` | extract_media_files | --M | 노트의 media 참조 추출 |
| A | `AddMediaFile` | `proto/anki/media.proto:15` | add_media_file | P-M | import의 media 쓰기 |
| A | `ImportAnkiPackage` | `proto/anki/import_export.proto:16` | import_anki_package | P-M | VS1 `.apkg` import |
| B | `BuryOrSuspendCards` | `proto/anki/scheduler.proto:29` | bury_or_suspend_cards | P-- | 복습 중 bury, suspend 메뉴 |
| B | `RestoreBuriedAndSuspendedCards` | `proto/anki/scheduler.proto:27` | restore_buried_and_suspended_cards | P-- | bury, suspend 해제 단추 |
| B | `UnburyDeck` | `proto/anki/scheduler.proto:28` | unbury_deck | P-- | 개요 화면의 bury 해제 |
| B | `GetConfigJson` | `proto/anki/config.proto:14` | get_config_json | P-- | 설정 읽기(rollover, 제한) |
| B | `SetConfigJson` | `proto/anki/config.proto:15` | set_config_json | P-M | 설정 쓰기(`cfg` 이벤트에 대응) |
| B | `GetPreferences` | `proto/anki/config.proto:23` | get_preferences | P-- | 학습 설정 묶음 |
| B | `SetPreferences` | `proto/anki/config.proto:24` | set_preferences | P-- | 학습 설정 쓰기 |
| B | `GetImportAnkiPackagePresets` | `proto/anki/import_export.proto:17` | get_import_anki_package_presets | --M | import 옵션 기본값(계획 2.8절이 자체 정책을 정해서 불필요할 수 있음) |
| B | `EncodeIriPaths` | `proto/anki/card_rendering.proto:23` | encode_iri_paths | P-M | media 참조 인코딩 |
| B | `DecodeIriPaths` | `proto/anki/card_rendering.proto:24` | decode_iri_paths | P-M | media 참조 디코딩 |
| B | `GetDeckNames` | `proto/anki/decks.proto:27` | get_deck_names | P-M | 덱 선택 목록 |
| C | `NewNote` | `proto/anki/notes.proto:16` | new_note | P-M | 교사 모드 노트 추가 |
| C | `AddNote` | `proto/anki/notes.proto:17` | add_note | P-M | 교사 모드 노트 추가 |
| C | `UpdateNotes` | `proto/anki/notes.proto:21` | update_notes | P-M | 교사 모드 노트 수정 |
| C | `RemoveNotes` | `proto/anki/notes.proto:23` | remove_notes | P-- | 교사 모드 노트 삭제 |
| C | `GetNote` | `proto/anki/notes.proto:22` | get_note | P-M | 노트 읽기 |
| C | `NoteFieldsCheck` | `proto/anki/notes.proto:27` | note_fields_check | P-M | 필드 검사(중복, 빈 필드) |
| C | `DefaultsForAdding` | `proto/anki/notes.proto:19` | defaults_for_adding | P-M | 추가 화면 기본값 |
| C | `CardsOfNote` | `proto/anki/notes.proto:28` | cards_of_note | P-- | 노트의 카드 |
| C | `GetNotetype` | `proto/anki/notetypes.proto:20` | get_notetype | --M | notetype 읽기 |
| C | `GetNotetypeNames` | `proto/anki/notetypes.proto:22` | get_notetype_names | P-M | notetype 목록 |
| C | `GetFieldNames` | `proto/anki/notetypes.proto:30` | get_field_names | --M | 필드 이름 |
| C | `RenderUncommittedCard` | `proto/anki/card_rendering.proto:19` | render_uncommitted_card | --- | 편집 중 미리보기 |
| C | `AddDeck` | `proto/anki/decks.proto:15` | add_deck | P-- | 덱 추가 |

### 3.3 개수와 판정

| 범위 | 개수 |
|---|---|
| A 핵심 | 23 |
| A + B (학습 루프와 import, 조건부 포함) | 34 |
| A + B + C (교사 모드 편집까지) | 47 |

**판정: "P0 약 40개"는 같은 자릿수에서 맞다. 단 숫자는 범위 정의에 따라 23에서 47까지 움직인다.**

- 학습 루프와 `.apkg` import만 보면 34개(A+B)이고 "약 40"보다 약간 적습니다. 교사 모드 편집을 넣으면 47개이고 약간 많습니다. 계획의 "약 40"이 어느 범위를 뜻했는지는 계획에 없어서 확인할 수 없습니다. 미확인입니다.
- 이 숫자는 비용 추정에 쓰이지 않습니다. 계획은 RPC 수가 아니라 하위 시스템 단위로 공수를 잡았습니다(2.4절, 1302-1347행). 따라서 이 결과가 공수를 바꾸지 않습니다.

### 3.4 발견한 불일치

- **큐 종료 상태가 P0와 P1에 모두 있습니다.** 계획 2.13절 VS7과 36행(Frontend P0 "큐 종료 상태")은 `CongratsInfo`를 P0로 요구합니다. 그런데 1320행(17번 하위 시스템)은 "congrats info"를 `port-P1`로 묶었습니다. 1629행은 큐 종료 상태가 P0라고 적었습니다(M11). 17행의 설명 문구에서 congrats info를 빼거나 P0 행으로 옮겨야 합니다. 이 Lane은 계획을 고치지 않았습니다.
- **설정 화면의 범위.** 36행은 Frontend P0에 "설정"을 넣었지만 19행(deck options 일괄 갱신)은 P1입니다. Anki의 deck options 화면이 부르는 `GetDeckConfigsForUpdate`와 `UpdateDeckConfigs`(`deck_config.proto:23-24`)는 위 열거에서 뺐습니다. P0의 "설정"이 무엇을 담는지가 계획에 없어서 B 등급의 `GetConfigJson`, `SetConfigJson`, `GetPreferences`, `SetPreferences`만 넣었습니다. 미확인입니다.
- **`.colpkg`는 뺐습니다.** `ImportCollectionPackage`(`import_export.proto:30`)는 컬렉션 전체를 바꾸는 RPC입니다. 계획 24행은 ".colpkg 읽기"를 P1로 두었습니다.
- **통계.** 21행의 "오늘 통계, 기본 chart"는 `StudiedToday`와 `StudiedTodayMessage`만 넣었습니다. `Graphs`(`stats.proto:16`)를 P0의 기본 chart가 부르는지는 계획에 없어서 열거에 넣지 않았습니다. 미확인입니다.

## 4. 이 문서가 계획에 요구하는 수정

| 위치 | 고칠 내용 |
|---|---|
| 계획 1.8절, 2.5절 표 (273, 1431, 1432, 1761, 2258행) | "약 180"은 `pylib/anki` 기준 179로 확인됨(범위 명시). "약 40"은 범위에 따라 34 또는 47이며, 범위 정의를 이 문서 3.1절로 둡니다. |
| 계획 1320행 | 17번의 "congrats info"를 P0로 옮깁니다(3.4절). |
| `docs/research/anki-maps/12-media-sync-backend.json:291` (참고) | "about 214"는 줄 수 기준입니다. 고유 이름은 208입니다(2.1절). map은 연구 기록이라 고치지 않아도 됩니다. |
