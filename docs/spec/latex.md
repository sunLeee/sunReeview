# LaTeX 명세

결정(2026-12-17, docs/design/decisions.md): LaTeX는 반드시 지원합니다. 보안을 이유로 기능을 줄이지 않습니다.

## 1. 구성

- 수식 그리기는 KaTeX 0.19.1입니다. 외부 CDN은 쓰지 않습니다.
- 파일은 `src/sunreeview/web/static/vendor/katex/`에 있습니다. 목록과 sha256은 `third_party/vendor.toml`에 있습니다.
- 글꼴은 woff2만 둡니다. 라이선스는 KaTeX가 MIT, 글꼴이 OFL-1.1입니다.
- `scripts/check_licenses.py`의 허용 목록에 OFL-1.1을 더했습니다. 법률 검토는 하지 않았고, MIT-0 때와 같은 소유자 결정입니다.
- 공용 모듈은 `/static/mathrender.js`입니다. `window.SrMath.render(root)`와 `window.SrMath.toDelimiters(html)`를 줍니다.

## 2. 구분자

| 형태 | 모양 |
| --- | --- |
| 인라인 | `\( … \)` |
| 디스플레이 | `\[ … \]`, `$$ … $$` |
| 환경 | `\begin{equation}`, `align`, `alignat`, `gather`, `CD`(별표 형태 포함) |
| 화학 | 식 안의 `\ce{H2O}`(mhchem) |

홑 `$ … $`는 구분자로 읽지 않습니다. Anki와 같습니다.

## 3. Anki 구문 변환 (render/latex.py)

변환은 가져오기가 아니라 렌더 단계에서 합니다. 저장된 노트는 바뀌지 않습니다.

- `[$]x[/$]`는 `\(x\)`가 됩니다.
- `[$$]x[/$$]`는 `\[x\]`가 됩니다.
- `[latex]x[/latex]`는 본문이 수식뿐이면 `\[x\]`가 됩니다.
- 본문에 `$…$`나 `$$…$$`가 섞여 있으면 글은 그대로 두고 그 부분만 `\( \)`, `\[ \]`로 바꿉니다.
- 본문이 `\begin{align}…\end{align}` 하나이면 감싸지 않고 그대로 둡니다.
- 수식 문법이 없는 글만 있으면 글로 둡니다.
- 태그는 대소문자를 가리지 않습니다. `<br>`과 `<div>`는 줄바꿈이 되고 다른 태그는 지웁니다.
- 본문의 HTML 엔티티는 풀어서 읽고, 다시 HTML로 내보낼 때 이스케이프합니다.
- 이미 있는 `\( \)`와 `\[ \]` 안의 태그는 지웁니다. 편집기가 만든 `<b>` 같은 조각 때문입니다.
- 닫는 태그가 없는 태그는 글로 둡니다.

KaTeX가 못 읽는 `[latex]` 본문은 원문 그대로 둡니다. 이 경우 `latex_not_rendered` 경고를 남깁니다.

- 패키지와 문서 명령: `\usepackage`, `\documentclass`, `\begin{document}`, tikz.
- 파일과 셸: `\input`, `\include`, `\write`, `\openin`, `\openout`, `\read`, `\immediate`.
- 기타: `\catcode`, `\csname`, `^^` 표기, `\special`.
- 글 모드 명령이 섞인 본문: `\textbf`, `\section`, `\item` 등.

## 4. 카드 화면

- 카드 문서는 `\(`, `\[`, `$$`, `\begin{`이 있는 면에만 KaTeX 파일을 링크합니다. 다른 카드는 아무것도 더 불러오지 않습니다.
- iframe은 `sandbox="allow-scripts"`를 유지하고 `allow-same-origin`을 주지 않습니다. 문서의 출처는 opaque(`null`)입니다.
- 확인한 사실: 이 iframe의 하위 요청은 세션 쿠키를 보내지 못합니다. `/static/…`은 401을 받습니다.
- 그래서 카드 전용 공개 경로 `/card/assets/`를 둡니다. 보안 규칙은 이렇게 둡니다.
  - 서빙 대상은 `katex/` 아래의 `.js`, `.css`, `.woff2`와 `mathrender.js`뿐입니다.
  - GET과 HEAD만 받고 Host 검사는 그대로 합니다. 경로 이탈은 막습니다.
  - 파일은 공개 오픈소스이고 비밀이 없습니다. 글꼴은 CORS 때문에 `Access-Control-Allow-Origin: *`를 줍니다.
- 수식이 있는 카드 문서의 CSP는 `script-src`, `style-src`, `font-src`에 `<origin>/card/assets/` 하나만 더합니다.
  - `'self'`, 와일드카드, `'unsafe-eval'`은 넣지 않습니다. `connect-src 'none'`도 그대로입니다.
  - 수식이 없는 카드의 CSP(`CARD_CSP`)는 바뀌지 않습니다.
- `/static/`은 `.woff2`도 서빙합니다. 편집기 화면이 같은 글꼴을 쓰기 위해서입니다.
- KaTeX 설정: `trust:false`, `maxExpand:1000`, `maxSize:20`, `strict:"ignore"`. 파싱 실패는 원문을 그대로 둡니다.
- mhchem은 항상 켭니다. `\ce{}`는 수식 구분자 안에서 씁니다.

## 5. 선택 경로: TeX 이미지

시스템에 `latex`와 `dvipng`가 있고 호출자가 미디어 폴더를 주면, Anki처럼 이미지로 만듭니다. 기본은 끕니다.

- 호출은 `render_card(..., latex_media_dir=폴더)`입니다. 설정 화면의 켜는 스위치는 이 작업에 포함하지 않았습니다.
- 파일 이름은 `latex-<sha1>.png`입니다. Anki와 같은 규칙이라 같은 식은 한 번만 만듭니다.
- 하위 프로세스는 셸 없이 인자 목록으로 부르고, 명령마다 20초 제한을 둡니다. 입력은 임시 폴더에 둡니다.
- `-no-shell-escape`와 `openin_any=p`, `openout_any=p`를 씁니다. 환경 변수는 필요한 것만 넘깁니다.
- 위의 금지 목록에 걸리면 만들지 않습니다. 도구가 없거나 TeX가 실패하면 KaTeX 경로로 넘어갑니다.
- 한 번의 렌더에서 만드는 이미지는 20개까지입니다.

## 6. 알려진 한계

- 글 모드 LaTeX(`\textbf` 등)는 KaTeX가 그리지 못합니다. 이미지 경로를 켜야 합니다.
- `align` 환경은 식 번호가 붙습니다. LaTeX의 기본 동작과 같습니다.
- `/media/…`의 이미지도 카드 iframe에서는 쿠키가 없어 같은 문제를 겪을 수 있습니다. 이 작업의 범위가 아닙니다.
