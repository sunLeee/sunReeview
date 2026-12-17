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

## 남은 일

- 노트 목록과 편집 화면(wave6)에 편집기를 연결하는 일은 아직 안 했습니다.
- 표 편집 도구는 없습니다. 붙여넣은 표만 유지합니다.
- 이미지 크기 줄이기는 없습니다. 상한 8 MiB 는 추정값입니다.
