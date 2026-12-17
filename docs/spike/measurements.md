# 재측정 기록: 줄 수 재현과 usn, sync 폐기 확인 (Lane F)

확인일: 2026-12-17. 담당: Lane F. 근거 계획: `docs/design/anki-port-plan-v2.md` 2.5절, 7.6절 [Lane F] 항목 6, U10, U14.

이 문서는 측정 결과와 판정만 적습니다. 계획 본문과 계약은 이 Lane이 고치지 않습니다. 고쳐야 할 곳은 4절에 모았습니다.

## 1. 환경

- Anki 소스: `/tmp/anki-src/repo`, commit `d0d3522` (`git log -1 --format=%h`로 확인). 읽기 전용으로만 썼습니다. 실행과 빌드는 하지 않았습니다.
- 명령은 `wc`, `grep`, `find`, `sed`, `awk`뿐입니다. 소스 트리를 바꾸지 않았습니다.
- `ts/node_modules`는 없습니다 (`ls ts/node_modules` 결과 없음). 제외 디렉터리 때문에 값이 달라질 일은 없습니다.
- 줄 수는 `wc -l`의 `total` 값입니다. 모든 `find | xargs wc -l`은 `total` 줄이 하나뿐이었습니다(`grep -c total`로 확인). xargs가 묶음을 나눠 값이 틀어진 곳은 없습니다.

## 2. 줄 수 재현 (2.5절)

명령은 2.5절의 "재현용 명령"을 그대로 썼습니다. 소스 트리 루트에서 실행했습니다.

| 항목 | 명령 | 기대값 | 실측 | 판정 |
|---|---|---|---|---|
| `ts/` `.ts`와 `.svelte` | `find ts \( -name '*.ts' -o -name '*.svelte' \) -print0 \| xargs -0 wc -l` | 45,360 | 45,360 | 일치 |
| `ts/` scss와 css 포함 | `find ts \( -name '*.ts' -o -name '*.svelte' -o -name '*.scss' -o -name '*.css' \) -print0 \| xargs -0 wc -l` | 47,349 | 47,349 | 일치 |
| editor의 `bridgeCommand` | `grep -rn 'bridgeCommand' ts/routes/editor \| wc -l` | 39 | 39 | 일치 |
| `ts/` 전체의 `bridgeCommand` | `grep -rn 'bridgeCommand' ts \| wc -l` | 56 | **65** | **불일치 (+9)** |
| `mediasrv.py` | `wc -l qt/aqt/mediasrv.py` | 1,417 | 1,417 | 일치 |
| `rslib/src` (`.rs`, 331개 파일) | `find rslib/src -name '*.rs' -print0 \| xargs -0 wc -l` | 77,960 | 77,960 | 일치 |
| `pylib/anki` (`.py`, 41개 파일) | `find pylib/anki -name '*.py' -print0 \| xargs -0 wc -l` | 8,838 | 8,838 | 일치 |
| `qt/aqt` (`.py`, 137개 파일) | `find qt/aqt -name '*.py' -print0 \| xargs -0 wc -l` | 33,874 | 33,874 | 일치 |
| 디렉터리 합 | 위 세 값의 합 | 120,672 | 120,672 (계산) | 일치 |

rslib, pylib, qt의 세 명령은 계획에 적혀 있지 않습니다. 위 형태(`-name '*.rs'`와 `-name '*.py'`)로 세면 기대값과 정확히 맞았습니다. 같은 값을 얻으려면 이 명령을 2.5절에 더해야 합니다.

### 2.1 `bridgeCommand` 56 대 65의 원인

- 65건 중 9건은 `ts/tests/e2e/`에 있습니다 (`grep -rn bridgeCommand ts | cut -d: -f1 | awk -F/ '{print $2"/"$3}' | sort | uniq -c`).
- 65에서 `ts/tests`를 빼면 56입니다. 계획 2.5절 표의 설명("`ts/routes`와 `ts/lib`와 `ts/reviewer` 합 56")은 그 세 디렉터리를 각각 센 값으로 재현됩니다 (`routes` 42, `lib` 9, `reviewer` 5, 합 56).
- 그러나 같은 절의 재현 명령 `grep -rn 'bridgeCommand' ts | wc -l`은 65를 냅니다. 표의 설명과 명령이 서로 다른 범위를 셉니다. 명령이 틀렸습니다.
- 디렉터리별 분포는 다음과 같습니다: `routes/editor` 39, `tests/e2e` 9, `lib/tslib` 7, `reviewer/index.ts` 4, `routes/graphs` 2, `lib/editable` 2, `routes/congrats` 1, `reviewer/mathjax.test.ts` 1.
- 이 값은 "줄 수"이지 "호출 지점 수"가 아닙니다. 예를 들어 `routes/editor`의 39줄 중 11줄은 `import` 줄이고, `bridgeCommand(`가 나오는 비-import 줄은 28줄입니다 (`grep -rn 'bridgeCommand\s*(' ts/routes/editor | grep -v 'import '`). `lib/tslib/bridgecommand.ts`의 7줄은 정의입니다. 계획이 "호출 지점"이라고 부르는 값은 줄 수입니다.
- 결정에 미치는 영향은 없습니다. 38행(Svelte 재사용)은 `drop`이고 U10의 결론("결정을 바꾸지 않는다")은 유지됩니다.

### 2.2 2.5절 표의 다른 값 중 이번에 확인하지 못한 것

- `ts/routes/editor` 8,777, `image-occlusion` 5,155, `deck-options` 5,373, `graphs` 5,202, `ts/reviewer` 903은 다시 세지 않았습니다. 임무 범위(재현 명령 5개와 디렉터리 3개) 밖입니다. 미확인입니다.
- mediasrv passthrough 이름은 계획이 "인용된 이름 54"라고 적었습니다. 이번에 `qt/aqt/mediasrv.py`의 `exposed_backend_list`를 직접 세면 **55개**입니다 (`sed -n 1196,1306p qt/aqt/mediasrv.py | grep -cE '^\s*"[a-z_0-9]+",'`). 55개 모두 proto에 있는 이름입니다. v1의 52, 인용 54와는 다릅니다. 같은 범위의 post handler(`post_handler_list`)는 32개로 계획과 일치합니다 (`awk '/^post_handler_list/,/^\]/' qt/aqt/mediasrv.py | grep -cE '^\s+[a-z_0-9]+,'`).

## 3. U14: usn 폐기와 sync 제거로 format을 동결해도 되는가

읽은 것: `docs/research/anki-maps/08-storage.json`, `docs/research/anki-maps/12-media-sync-backend.json` 전체. 인용 줄은 JSON 파일의 줄 번호입니다. map이 말한 것을 Anki 소스로 다시 확인했습니다 (아래 "소스 확인").

### 3.1 판정

**맞다. 단 세 곳의 서술을 고쳐야 한다.**

- usn, graves, `col.scm`, `col.ls`, 미디어 sync DB를 새 format에서 빼도 된다는 결론은 근거로 확인됩니다. 이 필드들이 하는 일은 AnkiWeb 동기화의 변경 감지뿐이고, 학습 동작을 결정하는 분기가 없습니다.
- 그래서 format 동결(`format_version` 1)을 U14 때문에 미룰 이유는 없습니다.
- 다만 "다시 계산한다"는 서술 하나가 틀렸고, `media.db2`에는 sync가 아닌 역할이 하나 있습니다. 4절에 정리했습니다.

### 3.2 map의 근거

| 주장 | map 근거 (파일:줄) | 내용 |
|---|---|---|
| usn은 sync 장부다 | `08-storage.json:210` | "usn = update sequence number: -1 = pending local change (client side), 0 = synced/cleared, >0 = server usn; clear_pending_*_usns resets -1 to 0 after upload." |
| 같은 내용을 sync 쪽에서 | `12-media-sync-backend.json:273` | "every syncable row ... carries usn. Client stamps changed rows usn=-1 (pending). Server stamps with its usn". |
| graves는 sync용 tombstone이다 | `08-storage.json:216`, `12-media-sync-backend.json:274` | "deletion tombstones ... so sync can propagate deletes; remove_grave only used by undo; cleared on full upload. Revlog deletions are NOT synced. Under git, deletions can be represented by file deletion instead." |
| config의 usn과 mtime은 sync 병합용 | `08-storage.json:215` | "per-row usn+mtime_secs (config merges per key on AnkiWeb sync)". |
| 충돌 규칙은 usn과 mtime의 last-write-wins | `12-media-sync-backend.json:275` | "last-write-wins by `mod`/mtime per object ... Revlog is append-only, merged with INSERT OR IGNORE keyed by id". |
| col.mod, scm, usn, ls는 sync 변경 감지다 | `12-media-sync-backend.json:276` | "Collection-level change detection: col.mod (ms), col.scm (schema mod ms), col.usn, col.ls (last sync)". |
| 미디어 sync는 자기 usn 카운터를 쓴다 | `12-media-sync-backend.json:281` | "Media sync is its own protocol with its own USN counter ... sha1". |
| media.db2는 변경 추적 캐시다 | `12-media-sync-backend.json:298` | "The media.db2 change-tracker and media sync are not needed because git tracks files by content: drop them." |
| sync는 git으로 대체된다 | `12-media-sync-backend.json:295`, `:298`, `:420` | `SyncLogin` 등 9개는 "Replaced, not ported". "(c) Sync ...: REPLACE with git; do not port the protocol." |
| 대체 방법 목록 | `12-media-sync-backend.json:420` (teacher_learner_notes) | "WHAT SYNC DID THAT GIT MUST REPLACE": (1) 변경 감지 (2) graves를 파일 삭제로 (3) mtime-LWW 충돌 규칙 (4) scm 스키마 변경을 format 버전 파일로 (5) sanity check (6) media sync (7) auth (8) full upload/download. |
| 쓰기 전용 필드의 존재 | `08-storage.json:237` | "drop upgrade/downgrade/v11 compat ... AnkiWeb usn/graves/ls/scm sync plumbing and before_upload". |

### 3.3 소스 확인

map의 주장이 "usn은 쓰기 전용 장부다"라는 형태이므로, 비-sync 코드에서 usn 값으로 분기하는 곳이 있는지 `rslib/src`에서 찾았습니다. 읽기 전용 명령입니다.

- `grep -rn 'usn' --include=*.rs . | grep -v '^./sync\|^./backend/sync' | grep -E 'usn *(==|!=|<|>|<=|>=)|if .*usn|match .*usn|pending|Usn\(-1\)'` (rslib/src에서 실행). 비-sync 코드에서 나온 것은 다음뿐입니다.
  - `collection/mod.rs:186-197`: `usn()` 주석과 `before_upload()`가 `clear_pending_*_usns`, `clear_all_graves`, `increment_usn`, `set_schema_modified`를 부릅니다. 업로드 준비 전용입니다.
  - `storage/{note,card,revlog,config,deck,deckconfig,notetype,tag}`의 `clear_pending_*_usns`와 `update ... set usn = 0 where usn != 0`. 같은 업로드 준비입니다.
  - `storage/sync.rs:37-72`, `storage/graves/mod.rs:51-71`, `storage/tag/mod.rs:120`의 `pending_object_clause`와 `pending_graves`. sync 전용입니다 (`sync.rs:42`의 `usn.pending_object_clause()`).
  - 나머지 `usn` 사용은 `col.usn()?`를 `add_*_inner`, `update_*_inner`, `set_modified`에 넘겨 **찍는** 곳입니다 (예: `scheduler/answering/mod.rs:327`, `card/mod.rs:294`, `decks/addupdate.rs:13`, `notes/mod.rs:382`). 값으로 분기하지 않습니다.
- 학습 루프(`scheduler/answering/revlog.rs:37-46`)와 .apkg import(`import_export/package/apkg/import/{mod,notes,cards,decks}.rs`)도 `usn`을 받아 행에 쓸 뿐입니다 (`import/mod.rs:92`의 `let usn = target_col.usn()?`).
- graves 쓰기는 삭제 경로(`card/undo.rs:52-82`)와 undo에서만 일어나고, 읽기는 sync(`storage/graves/mod.rs:51`)와 sync sanity(`storage/sync_check.rs:31,50`)뿐입니다.
- pylib에서도 `usn`은 `col.usn()`과 `graves` 삽입(`pylib/anki/collection.py:323,1313`), 객체에 usn을 찍는 호출(`pylib/anki/decks.py:560-562`)뿐입니다. 값으로 분기하는 곳은 찾지 못했습니다.
- `set_schema_modified`는 `notetype/schemachange.rs:79,102,136`이 부릅니다. 결과는 "다음 sync는 full sync"라는 표시와 UI 확인창입니다. 데이터 의미를 바꾸지 않습니다.

한계: 위 검색은 정규식 기반입니다. 정규식에 안 걸리는 형태의 분기는 놓쳤을 수 있습니다. 추측입니다: 놓친 분기는 없을 가능성이 높습니다. 근거는 위의 모든 비-sync 사용처를 하나하나 읽었을 때 "찍기"뿐이었다는 점입니다.

### 3.4 "이 부분이 틀렸다"고 판정하는 곳

**(1) `mod`는 "다시 계산"할 수 없습니다.** `docs/design/data-contract.md:376`("`mod`, `usn`, `sfld`, `csum`은 저장하지 않고 다시 계산합니다")과 계획 2627행, 2724행도 같습니다.

- `sfld`와 `csum`은 필드 내용에서 다시 계산됩니다. `usn`은 의미가 없어져 버립니다. 그러나 `mod`(노트 수정 시각)는 내용에서 나오는 값이 아닙니다. 다시 계산할 수 없고 **버려지는** 값입니다.
- `mod`는 sync 전용이 아닙니다. 두 곳이 `mod`를 씁니다.
  - .apkg 재import의 갱신 판단: `rslib/src/import_export/package/apkg/import/notes.rs:198` (`UpdateCondition::IfNewer => existing.mtime_secs < incoming.mtime_secs`)와 `:421`. 계획 2.8절은 이미 내용 해시와 git 이력으로 대체했습니다(R7). 이 쪽은 처리됐습니다.
  - 검색 `edited:N`: `rslib/src/search/sqlwriter.rs:924-926` (`n.mod > {cutoff}`). 검색은 P1(20행)입니다. 계획과 계약에 `edited:`를 어떻게 대체하는지 적은 곳을 찾지 못했습니다. 노트의 마지막 commit 시각을 쓰면 가능하지만 얕은 clone에서는 미검증입니다 (계획 2.8절이 같은 한계를 적었습니다). P1에서 정할 일이고 format 동결을 막지는 않습니다.
- 고칠 서술: "`mod`는 저장하지 않는다. 대체는 git 이력(commit 시각)이다. `sfld`와 `csum`은 다시 계산한다."

**(2) `media.db2`는 sync 전용이 아닙니다.** map 12(`12-media-sync-backend.json:298`)는 "not needed because git tracks files by content"라고 합니다. 이 결론은 맞지만 이유가 하나 빠졌습니다.

- .apkg import의 media 중복 판단이 이 DB를 sha1 캐시로 씁니다. `rslib/src/import_export/package/apkg/import/media.rs:41-47`은 `media_manager.all_checksums_after_checking(...)`로 기존 파일의 sha1 목록을 얻어 `prepare_media`에 넘깁니다. `.colpkg` import는 `checksum_getter`(`media/mod.rs:165`, `colpkg/import.rs:172`)를 씁니다.
- 새 설계는 DB 대신 폴더의 sha1을 직접 계산하거나 캐시 표를 둬야 합니다. 계획 27행("sha1 기준 고유 추가")이 이 역할을 맡습니다. 캐시는 재구축 가능한 파생 값이므로 영속 형식(동결 대상)에 들어가지 않습니다. 결론은 같고, 27행의 요구사항에 "import 때 기존 media의 sha1 목록 조회"를 더해야 합니다.

**(3) 계획 1431, 1510, 1714행의 "미검증" 표시는 이 판정으로 해제할 수 있습니다.** 해제하면서 위 (1)과 (2)를 함께 적어야 합니다.

### 3.5 동결에 주는 의미

- U14는 "확인"입니다. `scripts/check_freeze.py`의 "U14 확인 기록 있음"(exit check 15)은 이 문서의 3절로 충족할 수 있습니다. 스크립트가 찾는 형식은 정해져 있지 않아 이 문서가 그 형식을 만족하는지는 미확인입니다.
- 위 (1), (2)는 영속 형식의 필드를 추가하거나 삭제하게 만들지 않습니다. 노트 파일에 `mod`가 없는 것은 계약 4.3이 이미 정했습니다. 따라서 U14 때문에 `format_version` 1의 구조를 바꿀 필요는 없습니다.

## 4. 다른 문서에서 고쳐야 할 곳 (이 Lane은 고치지 않았습니다)

| 문서 | 위치 | 고칠 내용 |
|---|---|---|
| `docs/design/anki-port-plan-v2.md` | 2.5절 재현 명령(약 1459행) | `bridgeCommand` 전체 명령이 65를 냅니다. 56은 `ts/routes ts/lib ts/reviewer`의 합입니다. 명령을 `grep -rn 'bridgeCommand' ts/routes ts/lib ts/reviewer \| wc -l`로 바꾸거나 기대값을 65로 바꿉니다. `ts/tests` 9건은 시험 코드입니다. |
| 같은 문서 | 2.5절 표 | rslib, pylib, qt 줄 수의 재현 명령을 더합니다 (이 문서 2절). mediasrv passthrough는 55로 정정합니다. |
| 같은 문서 | 1431, 1510, 1714, 2248행 | U14 "미검증" 표시를 이 문서 3절의 판정으로 갱신합니다. |
| 같은 문서 | 2627, 2724행. `docs/design/data-contract.md` 376행 | "`mod`... 다시 계산" 표현을 3.4절 (1)대로 고칩니다. |
| 같은 문서 | 1330행 (27행 Media core) | "import 때 기존 media의 sha1 목록 조회"를 요구사항에 더합니다 (3.4절 (2)). |
