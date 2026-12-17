# 노트 편집기 명세

노트 편집기는 화면에서 서식을 보며 고치는 방식입니다. Anki 편집기와 같은 모양입니다.
LaTeX 는 반드시 지원합니다. 결정 근거는 `docs/design/decisions.md` 맨 위 항목입니다.

## 파일

- `src/sunreeview/web/static/editor/editor.js`: `window.SrEditor` 본체입니다.
- `src/sunreeview/web/static/editor/toolbar.js`: 도구 막대 단추와 화살표 키 이동입니다.
- `src/sunreeview/web/static/editor/editor.css`: 모양입니다. 기존 CSS 변수가 없으면 자체 기본값을 씁니다.
- `src/sunreeview/web/static/editor/demo.html`, `demo.js`, `demo.css`: 개발용 시험 페이지입니다.
- `src/sunreeview/web/static/editor/selfcheck.js`: 브라우저에서 도는 시나리오 자체 점검입니다.
- `src/sunreeview/web/media_api.py`: 이미지 업로드 라우트 `POST /api/media` 입니다.

## 공개 계약

`window.SrEditor.create(container, options)` 는 편집기 하나를 만듭니다. 한 필드에 편집기 하나입니다.

- `html`: 처음 내용입니다. 저장 형식(Anki 와 같은 필드 HTML)입니다.
- `kind`: `standard` 또는 `cloze` 입니다. cloze 단추는 `cloze` 일 때만 보입니다.
- `placeholder`, `label`: 빈 칸 안내문과 `aria-label` 입니다.
- `lang`: `ko`(기본) 또는 `en` 입니다.
- `onChange(html)`: 입력이 멈춘 뒤 부릅니다. 한글 조합 중에는 부르지 않습니다.
- `onUploadImage(file)`: `Promise<{name}>` 를 돌려줍니다. 붙여넣기, 끌어 놓기, 파일 선택에서 부릅니다.

반환 객체는 `getHTML()`, `setHTML(html)`, `focus()`, `destroy()`, `isDirty()` 입니다.
`window.SrEditor.sanitize(html)` 은 같은 정리 규칙을 문자열에 적용합니다.

## 정리 규칙

붙여넣기, 소스 편집, `getHTML()` 이 모두 같은 허용 목록을 거칩니다. 서버 sanitize 가 최종 방어입니다.

- 태그: b, i, u, strong, em, sub, sup, br, div, p, span, ul, ol, li, a, img, code, pre, table 계열, hr 입니다.
- `span` 의 style 은 `color` 와 `font-size` 만 남습니다.
- 링크는 http, https, mailto 만 허용합니다. 스킴이 없으면 https 를 붙입니다.
- 이미지 `src` 는 `/media/` 아래 이름만 허용합니다. 저장 형식에는 이름만 적습니다.
- 이벤트 속성, script, iframe 은 지웁니다. 정리는 여러 번 해도 결과가 같습니다.

## 수식

수식은 편집기 안에서 `contenteditable=false` 조각으로 보입니다. `window.SrMath.render` 가 없으면 원문을 보입니다.
클릭하면 아래에 수식 팝업이 열립니다. Enter 로 확정하고 Esc 로 취소하며 삭제 단추가 있습니다.
`getHTML()` 은 조각을 원래 구분자 문자열로 되돌립니다. KaTeX 가 만든 DOM 은 저장되지 않습니다.

| 단축키 | 삽입 |
| --- | --- |
| Ctrl+M, M | 인라인 `\( \)` |
| Ctrl+M, E | 디스플레이 `\[ \]` |
| Ctrl+M, C | 화학 `\(\ce{}\)` |
| Ctrl+T, T | `[latex]` |
| Ctrl+T, E | `[$]` |
| Ctrl+T, M | `[$$]` |

## 다른 단축키

Ctrl+B, Ctrl+I, Ctrl+U, Ctrl+Shift+=(위 첨자), Ctrl+=(아래 첨자), Ctrl+Shift+L(링크), Ctrl+Shift+X(소스 전환)입니다.
cloze 는 Ctrl+Shift+C 가 최대 번호+1 로, Ctrl+Alt+Shift+C 가 같은 번호로 감쌉니다.
단축키는 `event.code` 와 `event.key` 를 모두 봅니다. 한글 배열에서도 동작합니다.

## 보안과 CSP

편집기는 인라인 스크립트와 style 속성을 쓰지 않습니다. 색과 크기는 클래스나 CSSOM 으로 지정합니다.
미리보기 요소는 `data-sr-style` 로 받아 CSSOM 으로 적용합니다.

## 이미지 업로드 `POST /api/media`

- 본문은 이미지 한 개이며 `Content-Type: application/octet-stream` 입니다. 이름은 `?name=` 입니다.
- 이름에 폴더, `..`, 제어 문자가 있으면 400 입니다. 허용 확장자는 png, jpg, jpeg, gif, webp 입니다.
- 크기 상한은 8 MiB 입니다. 넘으면 413 입니다. SVG 는 스크립트를 담을 수 있어 받지 않습니다.
- 앞 바이트(매직 바이트)가 허용 이미지이고 확장자와 맞아야 합니다. 아니면 415 입니다.
- 저장 이름은 내용의 sha1 입니다. 같은 내용은 같은 이름이며 반환은 `{name}` 입니다.
- 선택 Protocol `MediaBackend.add_media(name, data)` 가 없는 백엔드는 501 을 돌려줍니다.
- 보안 미들웨어(Host, 토큰, Origin, 크기 상한)는 그대로 적용합니다.

## 시험 절차

1. 서버를 `NO_WINDOW=1`, 포트 0 으로 띄웁니다. 예: `python -m sunreeview.web serve --port 0 --print-port --data-dir <빈 폴더> --launch-file <새 파일>`.
2. 출력의 포트와 launch 값으로 `/?launch=<값>` 을 한 번 엽니다. 쿠키가 생깁니다.
3. 같은 탭에서 `/static/editor/demo.html` 을 엽니다.
4. 콘솔(Orca 의 `orca eval`)에서 `await window.runSelfCheck()` 를 실행합니다.
5. 결과는 `window.selfCheckResults` 의 `[{name, ok, detail}]` 입니다. `ok` 가 모두 참이어야 합니다.

자체 점검은 다음 시나리오를 담습니다.

- 굵게 단추, cloze 번호 증가와 같은 번호, cloze 단추 표시 조건
- 수식 삽입과 원문 복원, 저장 HTML 에 KaTeX 표식이 없음, 단축키 두 단계, 한글 배열
- 소스 토글 왕복이 같은 HTML, 소스 편집 뒤 정리, 정리 규칙의 멱등성
- 붙여넣기 HTML 정리, 이미지 붙여넣기와 업로드 호출
- 한글 조합 중 `onChange` 미룸, 링크 대화상자, 도구 막대 화살표 이동, `isDirty`

서버 쪽 시험은 `tests/scenarios/test_scenario_editor_media.py` 두 개입니다.

## 시험 결과 (2026-12-17)

Orca 브라우저에서 `runSelfCheck()` 38 항목이 모두 통과했습니다.
실제 서버(LocalBackend)에 이미지를 붙여넣어 `/media/<sha1>.png` 로 표시되는 것도 확인했습니다.

## 노트 브라우저 연결 (wave9)

노트 편집 패널과 노트 추가 대화상자의 필드가 모두 `SrEditor` 입니다. textarea 는 없습니다.

- 필드 이름이 보이는 레이블이며 편집기의 `aria-label` 입니다.
- 노트 유형이 cloze 면 `kind: "cloze"` 이며 노트 JSON 의 `notetype_kind` 로 정합니다.
- 변경 감지는 편집기의 `isDirty()` 입니다. 건드리지 않은 필드는 저장된 원문 그대로 보냅니다.
- 고친 필드만 `getHTML()` 결과를 `PUT /api/notes/{id}` 로 보냅니다. 수식은 원래 구분자로 돌아갑니다.
- 이미지는 `onUploadImage` 가 `POST /api/media` 로 올리고 받은 이름을 `<img src>` 에 넣습니다.
- 노트 목록의 정렬 필드 칸도 `SrMath.render` 로 그립니다.
- KaTeX 와 `mathrender.js`, 편집기 파일은 `notes.html` 에서만 불러옵니다.

### 카드 틀의 이미지

카드 iframe 은 sandbox 라 출처가 불투명합니다. 하위 요청에 세션 쿠키가 가지 않아 `/media/` 는 401 이었습니다.
그래서 틀 문서를 만들 때 `<img src="/media/이름">` 을 `/card/frame/<틀 id>/media/<이름>` 으로 바꿉니다.

- 이 경로는 토큰 검사를 건너뜁니다. 대신 틀 id 가 열쇠입니다. 틀 id 는 128비트 난수이며 로그인한 화면만 압니다.
- 살아 있는 틀(최근 64개)의 id 만 받습니다. 모르는 id 는 404 입니다.
- png, jpg, gif, webp 확장자만 내보냅니다. SVG 와 HTML 은 404 입니다.
- 이름에 폴더가 있으면 라우트와 `ensure_safe_path` 가 거절합니다. GET 과 HEAD 만 됩니다.
- Host 검사는 그대로입니다. 응답에는 `MEDIA_CSP` 가 붙고 CORS 헤더는 없습니다.

보안 규칙은 약해지지 않습니다. `/media/`, `/card/frame/<id>`, `/api/*` 는 여전히 쿠키가 필요합니다.
새로 열린 것은 "틀 id 를 아는 쪽이 그 틀의 이미지 파일을 읽는 것" 뿐입니다.
공개 경로(`/card/assets/`)에 미디어를 넣는 방식은 이름을 추측해 읽을 수 있어서 쓰지 않았습니다.

### 시험

`tests/scenarios/test_scenario_editorwire_notes.py` 세 개입니다.
수식과 이미지의 저장 왕복, 미리보기와 학습 틀, 쿠키 없는 이미지 요청, 악성 업로드와 이미지가 아닌 파일, 페이지 연결을 봅니다.
Orca 로 다크와 라이트에서 굵게, 수식(Ctrl+M M), cloze(Ctrl+Shift+C), 소스 전환, 저장, 학습 화면 표시를 확인했습니다.

## 남은 일

- 언어 전환(EN/한)은 이미 열린 편집기에 적용되지 않고 다음에 열 때 적용됩니다.
- 이미지 단추의 파일 선택 창은 자동으로 확인하지 못했습니다. 붙여넣기 경로로 확인했습니다.
- 표 편집 도구는 없습니다. 붙여넣은 표만 유지합니다.
- 이미지 크기 줄이기는 없습니다. 상한 8 MiB 는 추정값입니다.
