# 노트 편집 API

노트 편집은 이벤트가 아니라 덱 저장소 파일 변경입니다. 코드는 `app/notes.py`, `web/notes_api.py`, `web/demo_notes.py`에 있습니다.

## 경로

| 메서드와 경로 | 본문 | 응답 |
|---|---|---|
| `GET /api/notes` | 쿼리 `q`, `deck`, `sort`, `dir`, `limit`, `offset` | `{"total", "items": [Note]}` |
| `POST /api/notes` | `deck_id`, `notetype_id`, `fields`, `tags?` | Note (201) |
| `GET /api/notes/{note_id}` | 없음 | Note |
| `PUT /api/notes/{note_id}` | `fields?`, `tags?`, `deck_id?` | Note |
| `DELETE /api/notes/{note_id}` | 없음 | 204 |
| `POST /api/notes/bulk` | `note_ids`, `op`, `value?` | `{"changed": int}` |
| `GET /api/notes/{note_id}/preview?card=<ord>` | 없음 | `{"question_html", "answer_html", "css"}` |
| `GET /api/notetypes` | 없음 | `[{"id", "name", "kind", "fields", "templates"}]` |

- `sort`는 `field`, `created`, `due`, `ivl`, `random` 중 하나입니다. 기본값은 `created`와 `asc`입니다.
- `limit` 기본값은 50, 최대는 500입니다. `deck`은 하위 덱을 포함합니다.
- `due`와 `ivl`로 정렬하면 카드가 없거나 새 카드뿐인 노트는 맨 뒤에 놓입니다.
- `op`는 `add_tag`, `remove_tag`, `move`, `suspend`, `unsuspend`, `delete`입니다. `move`의 `value`는 덱 id입니다.
- 미리보기는 렌더 결과와 CSS만 줍니다. HTML 문서는 UI가 `/card` 경로 규칙으로 조립합니다.

## 오류

- 본문은 `{"code", "message"}`입니다. 옛 화면을 위해 `error`도 `code`와 같은 값으로 들어갑니다.
- 404는 없는 노트나 덱, 모양이 틀린 note_id입니다. 409는 저장소와 충돌할 때입니다.
- 422는 입력이 노트가 될 수 없을 때입니다. 코드는 아래 표와 같습니다.
- 검색식을 읽을 수 없으면 `422 {"code": "E_SEARCH", "message", "pos"}`입니다.
- 백엔드에 노트 메서드가 없으면 501입니다.

| 코드 | 뜻 |
|---|---|
| `E_UNKNOWN_NOTETYPE`, `E_UNKNOWN_DECK`, `E_UNKNOWN_FIELD` | 모르는 노트 유형, 덱, 필드입니다. |
| `E_TOO_LARGE` | 필드가 20만 자를 넘거나 노트가 50만 자를 넘습니다. |
| `E_EMPTY_FIELD` | 첫 필드가 비었습니다. |
| `E_NO_CARDS`, `E_NO_CLOZE` | 노트가 카드를 하나도 만들지 못합니다. |
| `E_TAGS` | 태그가 200개를 넘거나 128자를 넘거나 제어 문자를 가집니다. |
| `E_NOTE_ID`, `E_BULK`, `E_BULK_OP` | 일괄 작업의 입력이 틀립니다. |

`POST`와 `PUT`은 첫 필드가 같은 노트가 이미 있으면 Note에 `"warnings": ["duplicate_first_field"]`를 더합니다. 저장은 막지 않습니다.

## 저장 규칙

- note_id는 guid에서 나오고 편집해도 바뀌지 않습니다(계약 4.3). 카드 키는 note_id와 템플릿 id나 cloze 번호에서 나옵니다.
- 덱 이동은 노트 파일을 새 덱 폴더로 옮깁니다. 카드 키가 같아 학습 기록이 이어집니다.
- cloze 번호를 더하면 새 카드가 큐에 새 카드로 나타납니다. 번호를 빼면 그 카드는 orphan이 됩니다(7.8절). 기록은 로그에 남습니다.
- 모든 파일 쓰기는 임시 파일을 쓰고 `os.replace`로 바꿉니다. 중간에 죽어도 옛 파일이나 새 파일이 남습니다.
- 삭제는 파일을 `<data_dir>/local/trash/<note_id>-<밀리초>.json`으로 옮깁니다.
- `suspend`와 `unsuspend`는 카드마다 `ovr` 이벤트를 씁니다. 태그 편집이 이전 `tag` 덮어쓰기와 어긋나면 한 줄을 더 씁니다.
- 노트 파일에는 만든 시각이 없습니다. 앱이 만든 노트는 `<data_dir>/local/notemeta.json`에 시각을 적습니다. 가져온 노트는 파일 수정 시각을 처음 편집할 때 같은 곳에 고정합니다.
- 기본 노트 유형은 Basic, Basic (and reversed card), Cloze입니다. 처음 쓸 때 저장소에 쓰입니다. 덱이 하나도 없으면 `Default` 덱의 id로 첫 노트를 만들 수 있습니다.

## 검색

`q`는 `NotesMixin.note_matcher`가 읽습니다. 기본 구현은 HTML을 뗀 모든 필드에서 대소문자 없이 부분 일치를 찾습니다. 공백은 AND, `"구절"`과 앞의 `-`를 읽습니다. 닫히지 않은 따옴표는 `E_SEARCH`입니다. 검색 레인의 질의 언어는 이 훅으로 끼웁니다.
