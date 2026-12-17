# 가져오기 형식 (CSV, TSV, JSON, 로컬 폴더)

확인일: 2026-12-17. 구현은 `src/sunreeview/ioport/tabular/`입니다. 마크다운과 Excel은 범위에서 뺐습니다(`decisions.md`). `.apkg`는 `ioport/apkg` 레인이 맡습니다.

모든 reader는 `PackageReader`이고 표준 라이브러리만 씁니다. 입력은 신뢰하지 않습니다. 크기, 깊이, 개수는 `ImportLimits`로 막습니다. 노트 하나의 문제는 `ImportNotice`로 알리고 계속합니다.

## 1. 공통 규칙

| 항목 | 규칙 |
|---|---|
| 인코딩 | UTF-8(BOM 허용)과 UTF-16(BOM, 또는 ASCII 글자의 NUL 바이트로 추정)을 읽습니다. 다른 인코딩은 `E_FORMAT`입니다. |
| guid | 원본에 guid가 있으면 그대로 씁니다. 없으면 만듭니다. 아래 1.1절입니다. |
| 덱 | `A::B`는 계층 덱 `("A", "B")`입니다. 빈 부분은 버립니다. 덱 깊이는 `max_depth` 이하입니다. |
| 태그 | 공백으로 나눕니다. 빈 태그와 중복을 버리고 순서를 지킵니다. 최대 200개입니다. |
| 필드 크기 | `max_field_bytes`를 넘으면 자르고 `W_TRUNCATED`를 알립니다. |
| 첫 필드 | 첫 필드가 비면 노트를 빼고 `W_NOTE_SKIPPED`를 알립니다. Anki와 같습니다. |
| 경고 | 200개까지만 담고 나머지는 "더 있음" 한 줄로 줄입니다. |

### 1.1 guid

guid가 없는 노트는 내용으로 guid를 만듭니다. 다시 가져와도 같은 노트가 같은 guid를 받습니다.

- 입력: 원본 이름(폴더 안에서는 상대 경로), 노트 유형 키, 덱, 정규화한 필드입니다.
- 정규화: NFC, 줄 끝을 `\n`으로, 앞뒤 공백 제거입니다.
- 출력: SHA-256의 앞 24자(hex)입니다.
- 한 파일에 같은 행이 여러 번 있으면 몇 번째인지를 해시에 더합니다. 중복 행이 한 노트로 합쳐지지 않습니다.
- 필드를 고치면 guid가 바뀝니다. 고친 내용을 갱신으로 다루려면 원본에 guid를 넣으세요(CSV는 `#guid column`, JSON은 `guid`).
- 255 byte를 넘는 guid는 새로 만들고 `W_GUID_REPLACED`를 알립니다.

## 2. CSV, TSV, Anki 텍스트 (`csv_text.py`)

`.csv`, `.tsv`, 그리고 Anki 내보내기 `.txt`(머리 지시문이 있는 것)를 읽습니다. 규칙은 `anki-import-behavior.md`와 같습니다. 다른 점은 2.5절에 모았습니다.

### 2.1 머리 지시문

파일 맨 앞의 `#키:값` 줄과, 첫 줄에 한해 `tags:값` 줄입니다. 열 번호는 1부터 셉니다. 키는 대소문자를 가리지 않습니다.

| 지시문 | 뜻 |
|---|---|
| `#separator:tab` | 구분자입니다. `tab`, `pipe`, `semicolon`, `colon`, `comma`, `space` 또는 문자 하나입니다. |
| `#html:true` | 필드를 HTML로 봅니다. `false`이면 `& < > " '`를 바꾸고 줄바꿈을 `<br>`로 만듭니다. |
| `#tags:a b` 또는 `tags:a b` | 모든 노트에 붙일 태그입니다. |
| `#columns:Front,Back` | 열 이름입니다. 구분자와 같은 규칙으로 나눕니다. |
| `#notetype:Cloze` | 노트 유형 이름입니다. |
| `#deck:A::B` | 덱입니다. |
| `#notetype column:N`, `#deck column:N`, `#tags column:N`, `#guid column:N` | 그 열이 노트 유형, 덱, 태그, guid입니다. |

- `#html`이 없으면 앞 5행에 HTML 태그가 있는지 보고 정합니다.
- 값 뒤의 구분자 찌꺼기는 잘라냅니다. `#separator:tab` 뒤에 탭이 붙어도 됩니다.
- 머리 뒤에 `#`로 시작하는 줄은 주석입니다. 따옴표 안의 줄은 주석이 아닙니다.
- 빈 줄은 건너뜁니다. 큰따옴표 안에서 줄바꿈과 구분자를 쓸 수 있고, `""`는 따옴표 하나입니다.

### 2.2 구분자 감지

`#separator`가 없으면 파일 앞 8 KiB(머리 지시문 제외)에서 정합니다. `.tsv` 파일은 탭입니다.

1. 탭, 파이프, 세미콜론, 쉼표, 콜론 중 샘플에 있는 후보를 모읍니다. `::`는 구분자로 세지 않습니다(cloze와 덱 경로).
2. 후보마다 샘플 줄을 나눠 봅니다. 열이 2개 이상이고 열 개수가 같은 줄이 가장 많은 후보를 고릅니다.
3. 같으면 탭, 파이프, 세미콜론, 쉼표, 콜론 순서입니다.
4. 그런 후보가 없으면 Anki처럼 샘플에 처음 나온 후보(탭, 파이프, 세미콜론, 콜론, 쉼표)를 씁니다.
5. 후보가 하나도 없으면 공백입니다.

### 2.3 노트 유형과 열 연결

Anki는 사용자가 노트 유형을 고릅니다. 여기서는 아래 순서로 정합니다.

1. `#notetype column`이 있으면 행마다 그 열의 이름으로 정합니다. 이름이 없으면 Basic입니다.
2. `#notetype:이름`이 Anki의 기본 이름이면 그것입니다. 이름은 `Basic`, `Basic (and reversed card)`, `Basic (optional reversed card)`, `Basic (type in the answer)`, `Cloze`입니다.
3. 그 밖의 이름이거나, `#columns`가 있고 기본 유형에 맞지 않으면 열 이름으로 필드를 만든 노트 유형을 새로 만듭니다. 앞면은 첫 필드, 뒷면은 나머지입니다.
4. 아무것도 없으면 Basic입니다.

연결 규칙은 Anki와 같습니다.

- 열 이름이 없으면 메타 열(덱, 노트 유형, 태그, guid)을 뺀 열을 왼쪽부터 필드 순서에 맞춥니다.
- 열 이름이 있으면 필드 이름과 같은 열을 찾습니다. 못 찾은 필드는 비웁니다.
- 첫 필드가 비어 연결되지 않으면 첫 번째 메타 아닌 열을 씁니다.
- `#tags column`이 없으면 마지막 필드 열 다음의 첫 빈 열이 태그 열입니다.
- 행마다 노트 유형을 정할 때는 메타 열이 아닌 모든 열이 필드입니다. 필드 수가 다르면 모자란 필드는 비우고 남는 열은 버립니다.

### 2.4 예시

```text
#separator:tab
#html:true
#tags column:3
#deck:Lang::Korean
<b>안녕</b>	hello	greeting basic
"두 줄
필드"	two lines
```

덱 `Lang::Korean`에 노트 2개입니다. 첫 노트의 태그는 `greeting`, `basic`입니다.

```text
#notetype:Cloze
#columns:Text,Back Extra
{{c1::서울}}은 한국의 수도입니다,도시
```

### 2.5 Anki와 다른 점

| 항목 | 다른 점 |
|---|---|
| 구분자 감지 | 2.2절의 열 개수 점검과 콜론 순서가 추가입니다. |
| 열 이름 | `#columns`에서 `Tags`, `Guid`, `Deck`, `Notetype`이라는 열은 지시문이 없을 때 그 열로 봅니다. |
| 노트 유형 | 컬렉션이 없어서 기본 5종을 스스로 갖고 있고, 모르는 이름은 열 이름으로 만듭니다. |
| 기본 덱 | `#deck`이 없으면 파일 이름(확장자 없이)이 덱입니다. 폴더 안에서는 폴더 경로입니다. |
| 줄 끝 | 필드 안의 `\r\n`을 `\n`으로 바꿉니다. |
| 열 개수 | 앞 5행과 `#columns` 중 가장 큰 값입니다. Anki는 첫 행입니다. |
| 노트 위치 | `source_ref`는 `파일 이름:line 번호`입니다. |

`source_format`은 구분자가 탭이면 `tsv`, 아니면 `csv`입니다.

## 3. JSON (`json_deck.py`)

`.json` 파일은 이 앱의 형식입니다. 맨 위는 노트의 목록이거나 덱 객체입니다. 깊이는 `max_depth` 이하입니다.

### 3.1 덱 객체

| 키 | 뜻 |
|---|---|
| `name` | 덱 이름입니다. `A::B`를 쓸 수 있습니다. 맨 위 객체에서는 파일 이름을 대신합니다. |
| `description` | 덱 설명입니다. |
| `notetypes` | 노트 유형 정의의 목록입니다. 3.3절입니다. |
| `notes` | 노트의 목록입니다. |
| `decks` | 하위 덱 객체의 목록입니다. 이름은 상위 덱 아래에 붙습니다. |

### 3.2 노트 객체

| 키 | 뜻 |
|---|---|
| `fields` | 필드 이름에서 글로 가는 객체, 또는 글의 목록입니다. 숫자와 불리언은 글로 바꿉니다. |
| `front`, `back` | `fields`를 쓰지 않을 때 Basic 노트의 줄임입니다. |
| `text`, `extra` | Cloze 노트의 줄임입니다(`Text`, `Back Extra`). |
| `notetype` | 노트 유형 이름입니다. `notetypes`에 정의한 것이 기본 5종보다 먼저입니다. |
| `tags` | 글 목록 또는 공백으로 나눈 글입니다. |
| `guid` | 원본 guid입니다. |
| `deck` | 이 노트만의 덱입니다. 처음부터의 전체 경로입니다. |

- 필드 값은 HTML 그대로 씁니다. 바꾸지 않습니다.
- `notetype`이 없으면 이렇게 고릅니다. `text`가 있으면 Cloze, 필드 이름이 정의한 유형이나 Basic, Cloze와 같으면 그 유형, `Front`와 `Back`의 부분 집합이면 Basic입니다. 목록은 2개 이하면 Basic입니다. 그 밖에는 필드 이름으로 새 유형을 만듭니다.
- 유형에 없는 필드 이름은 버리고 `W_UNSUPPORTED`를 알립니다.
- 글이 아닌 필드 값(객체, 목록)이 있는 노트는 빼고 `W_NOTE_SKIPPED`를 알립니다.

### 3.3 노트 유형 정의

```json
{
  "name": "Vocab",
  "kind": "standard",
  "fields": ["Word", "Meaning"],
  "templates": [{"name": "Recall", "front": "{{Word}}", "back": "{{FrontSide}}<hr id=answer>{{Meaning}}"}],
  "css": ".card { font-size: 24px; }",
  "sort_field": "Word"
}
```

- `kind`는 `standard`(기본)와 `cloze`입니다. cloze는 템플릿이 정확히 1개입니다.
- `templates`를 빼면 만들어 줍니다. 앞면은 첫 필드, 뒷면은 나머지입니다.
- 필드 이름은 비지 않고 겹치지 않아야 합니다(대소문자 무시). 어기면 `E_CORRUPT`입니다.
- 필드는 100개, 템플릿은 50개 이하입니다.
- 노트 유형 키는 정의의 해시입니다. 같은 정의는 파일이 달라도 하나로 합쳐집니다.

### 3.4 예시

```json
{
  "name": "Lang::Korean",
  "notes": [
    {"front": "안녕", "back": "hello", "tags": ["greeting"]},
    {"text": "{{c1::서울}}은 수도입니다"},
    {"fields": ["사과", "apple"], "guid": "apple-1"}
  ],
  "decks": [{"name": "Verbs", "notes": [{"front": "가다", "back": "go"}]}]
}
```

### 3.5 덱 저장소의 노트 파일

계약 4.3절의 노트 JSON(`note_id`, `fields`, `notetype`이 있는 객체)을 파일 하나로 열면 한 노트로 읽습니다.

- 노트 유형 정의가 없어서 필드 id를 필드 이름으로 씁니다.
- guid는 `anki_guid`이고 없으면 `note_id`입니다.
- 제대로 읽으려면 폴더로 여세요(4.3절).

## 4. 로컬 폴더 (`folder.py`, `detect.py`)

### 4.1 훑기

- 폴더를 이름 순서로 재귀로 훑습니다. 항목 수는 `max_files`, 깊이는 `max_depth` 이하입니다. 넘으면 `E_LIMIT`입니다.
- 심볼릭 링크는 따라가지 않습니다. 건너뛰고 `W_UNSUPPORTED`를 알립니다.
- `.`으로 시작하는 이름과 `__MACOSX`는 건너뜁니다.
- 파일 하나가 깨졌거나 모르는 형식이면 그 파일만 건너뛰고 알립니다. 한도 초과와 위험한 경로는 전체 실패입니다.
- 읽은 바이트 합은 `max_expanded_bytes` 이하입니다.

### 4.2 형식 감지 (`detect.detect`)

| 종류 | 조건 |
|---|---|
| `apkg` | 확장자 `.apkg`이고 zip 매직 `PK\x03\x04`로 시작합니다. 확장자가 없으면 매직만 봅니다. |
| `json` | 확장자 `.json`이고 첫 글자(BOM과 공백 제외)가 `{` 또는 `[`입니다. |
| `table` | 확장자 `.csv`, `.tsv`이고 바이너리가 아닙니다. 또는 `.txt`이고 `#키:` 또는 `tags:`로 시작합니다. |
| `media` | 이미지(`png jpg jpeg gif webp svg bmp`), 소리(`mp3 ogg oga wav m4a flac opus`), 영상(`mp4 webm ogv mov`) 확장자입니다. |
| `folder` | 디렉터리입니다. |

그 밖의 파일(예: `README.md`)은 무시합니다. 알리지 않습니다.

### 4.3 덱 계층

- 폴더 이름이 맨 위 덱이고 하위 폴더가 하위 덱입니다. `Lang/Korean/words.csv`를 `Lang` 폴더로 열면 덱은 `Lang::Korean`입니다.
- 파일 이름은 덱이 되지 않습니다. 같은 폴더의 파일들은 한 덱에 모입니다.
- 파일 안의 `#deck`(CSV)와 `deck`(JSON 노트)은 처음부터의 전체 경로이고 폴더 구조보다 앞섭니다.
- JSON 맨 위 객체의 `name`은 폴더 덱 아래에 붙습니다.
- `.apkg`의 덱은 폴더 덱 아래에 붙습니다. 노트 유형 키에는 `a1:`, `a2:` 같은 접두어가 붙어 파일끼리 겹치지 않습니다.
- 노트 유형 키가 같은 정의는 합칩니다(CSV와 JSON의 키는 정의의 해시입니다).

### 4.4 media

- 이미지와 소리 파일은 `workdir`에 복사하고 `ImportedMedia`로 담습니다. 이름은 파일 이름(NFC)입니다.
- 이름이 같은 파일이 또 있으면 처음 것만 씁니다. 내용이 다르면 `W_MEDIA_SHA1`을 알립니다.
- `max_media_bytes`를 넘는 파일은 빼고 `W_UNSUPPORTED`를 알립니다.
- 필드가 가리키는 파일이 없는 경우는 알리지 않습니다. 쓰기 단계가 맡습니다.

### 4.5 덱 저장소 모양의 폴더

루트에 `notetypes/`와 `decks/`가 있으면 계약 4.1절의 덱 저장소로 읽습니다.

- `notetypes/<id>/notetype.json`: `name`, `kind`, `fields`(`field_id`와 `name`), `templates`(`template_id`와 `name`), `sort_field_id`입니다. `style.css`와 `templates/<template_id>/front.html`, `back.html`을 읽습니다.
- `decks/<slug>/deck.json`: `deck_id`, `name`, `parent`, `description`입니다. 덱 경로는 `parent`를 따라가 만듭니다. 순환과 깊이는 `max_depth`로 막습니다.
- `decks/<slug>/notes/<xx>/<note_id>.json`: 필드 id를 필드 이름으로 바꿔 읽습니다. guid는 `anki_guid`이고 없으면 `note_id`입니다.
- 이 모양의 폴더에서는 `.csv`, `.json`, `.apkg`를 따로 찾지 않습니다.
- `notetype.json`의 정확한 모양은 계약에 없습니다. 위 키는 계획서 표(2669행)에서 읽은 가정입니다.

## 5. 한도와 오류

| 상황 | 결과 |
|---|---|
| 파일이 `max_bytes`보다 큼 | `E_LIMIT` |
| 행이나 노트가 `max_notes`보다 많음 | `E_LIMIT` |
| JSON 깊이, 폴더 깊이, 덱 깊이가 `max_depth`보다 큼 | `E_LIMIT` |
| 항목 수가 `max_files`보다 많음 | `E_LIMIT` |
| UTF-8, UTF-16이 아님 | `E_FORMAT` |
| CSV 따옴표가 깨짐 | `E_FORMAT` |
| JSON 문법 오류, 노트 유형 정의 오류 | `E_CORRUPT` |
| 링크 파일을 직접 열음 | `E_UNSAFE` |
