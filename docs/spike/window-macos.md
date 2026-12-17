<!-- spike-report: window-macos -->
# 창 spike 보고서 (macOS arm64, pywebview)

이 문서는 Phase 1 Lane D의 창 spike 기록지입니다(계획 v2 7.6절 산출물 4, exit check 13). pywebview 창이 학습 앱에 필요한 동작을 하는지 macOS arm64에서 직접 열어 보고 결과를 적습니다.

- 이 시험은 GUI 창이 필요합니다. 소유자가 직접 합니다. 이 문서를 만든 쪽은 창을 열지 않았습니다.
- 처음 상태는 5개 항목이 모두 "미확인"입니다.
- 근거: `docs/design/anki-port-plan-v2.md` 1.14절(pywebview의 창 동작은 열어 보지 않았음), 7.6절 exit check 13, 위임 결정 6과 7. 로그인은 device flow와 시스템 브라우저로 하고 임베디드 OAuth 팝업은 쓰지 않습니다(R-pkg-11).
- 판정 규칙(exit check 13): 5개 항목의 결과가 모두 기록돼야 합니다. 파일 선택기(W1)와 다운로드(W2)가 모두 `확인`이면 창 모드가 기본입니다. 아니면 브라우저 모드가 기본입니다. 브라우저 모드는 어느 경우에도 대체 실행으로 남깁니다.

## 결과 칸을 적는 법

항목마다 `- 결과:` 줄이 하나 있습니다. 값은 아래 셋 중 하나입니다. 글자를 그대로 씁니다.

| 값 | 뜻 |
|---|---|
| `확인` | 항목의 기대대로 동작했습니다(통과). 증거 칸에 관찰한 내용을 적습니다. |
| `불일치(대안 기록)` | 동작하지 않았거나 기대와 달랐습니다(실패). 증거 칸에 현상을, 대안 칸에 대신 쓸 방법을 적습니다. |
| `미확인` | 아직 시험하지 않았습니다. 처음 상태입니다. |

작성이 끝나면 다음 명령으로 검사합니다. 종료코드 0이 통과이고, 통과하면 기본 모드(창 또는 브라우저)도 출력합니다.

```bash
uv run python scripts/check_spike_report.py docs/spike/window-macos.md
```

W1부터 W5까지 제목(`### W1. ...`)과 `- 결과:` 줄을 지우거나 바꾸지 않습니다. 증거에는 토큰이나 개인 정보를 쓰지 않습니다. 이 spike에서는 실제 로그인 토큰이 필요하지 않습니다.

## 1. 준비

### 1.1 환경 기록

시험 전에 아래 표를 채웁니다.

| 항목 | 값 |
|---|---|
| macOS 버전 | (예: 14.x) |
| 칩 | arm64 (Apple silicon) |
| Python | 3.11 (`.python-version`) |
| pywebview 버전 | (계획은 6.2.1) |
| uv 버전 |  |
| 시험 날짜와 시험자 |  |

### 1.2 시험 앱

시험용 앱을 저장소 밖의 새 디렉터리에 만듭니다. 이 앱은 시험이 끝나면 지웁니다. 프로세스 안에서 uvicorn을 띄우고 pywebview가 그 주소를 엽니다. 이 구성은 계획의 스택과 같습니다(1.14절).

```bash
export WIN_DIR="$(mktemp -d /tmp/sunreeview-window-spike.XXXXXX)"
cd "$WIN_DIR"
```

`$WIN_DIR/app.py`로 저장합니다. 창 API의 이름은 pywebview 버전에 따라 다를 수 있습니다. 실행이 안 되면 설치된 pywebview 문서에 맞게 고치고, 고친 내용을 증거 칸에 적습니다.

```python
import threading
import webbrowser

import uvicorn
import webview
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

PAGE = """<!doctype html><meta charset=utf-8><title>window spike</title>
<style>#drop{border:2px dashed #888;padding:24px;margin:8px 0}
#item{display:inline-block;padding:8px;background:#ddd}</style>
<h1>window spike</h1>
<h2>W1 file picker</h2>
<input id=file type=file> <button onclick="pick()">native dialog</button>
<pre id=w1></pre>
<h2>W2 download</h2>
<a href="/download.txt">server attachment</a> |
<a id=blob download="blob.txt" href="#">blob download</a>
<h2>W3 drag</h2>
<div id=item draggable=true>drag me inside</div>
<div id=drop>drop here (element or Finder file)</div>
<pre id=w3></pre>
<h2>W4 loopback</h2>
<button onclick="ping()">fetch /health</button> <pre id=w4></pre>
<h2>W5 system browser</h2>
<button onclick="ext()">open github.com/login/device (system browser)</button>
<a href="https://github.com/login/device" target="_blank">target=_blank link</a>
<button onclick="window.open('https://github.com/login/device')">window.open</button>
<pre id=w5></pre>
<script>
const out = (id, v) => document.getElementById(id).textContent += v + "\\n";
file.onchange = () => out("w1", "input file: " + [...file.files].map(f => f.name + " " + f.size));
async function pick() { out("w1", "native: " + JSON.stringify(await pywebview.api.pick())); }
blob.href = URL.createObjectURL(new Blob(["blob download ok\\n"]));
item.ondragstart = e => e.dataTransfer.setData("text/plain", "item");
drop.ondragover = e => e.preventDefault();
drop.ondrop = e => { e.preventDefault();
  out("w3", "drop: " + e.dataTransfer.getData("text/plain") + " files=" +
      [...e.dataTransfer.files].map(f => f.name + " fullpath=" + (f.pywebviewFullPath || "none"))); };
async function ping() { const r = await fetch("/health"); out("w4", r.status + " " + await r.text()); }
async function ext() { out("w5", "open_external: " + JSON.stringify(await pywebview.api.ext())); }
</script>"""


async def index(request):
    return HTMLResponse(PAGE)


async def health(request):
    seen = {k: request.headers.get(k) for k in ("host", "origin", "referer")}
    print("health request headers:", seen, flush=True)
    return JSONResponse({"ok": True, **seen})


async def download(request):
    return Response(
        "server attachment ok\n",
        media_type="text/plain",
        headers={"Content-Disposition": 'attachment; filename="spike.txt"'},
    )


class Api:
    def pick(self):
        window = webview.windows[0]
        return window.create_file_dialog(webview.FileDialog.OPEN)  # 구버전: webview.OPEN_DIALOG

    def ext(self):
        return webbrowser.open("https://github.com/login/device")


app = Starlette(
    routes=[Route("/", index), Route("/health", health), Route("/download.txt", download)]
)

if __name__ == "__main__":
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        pass
    port = server.servers[0].sockets[0].getsockname()[1]
    print(f"PORT={port}", flush=True)
    webview.settings["ALLOW_DOWNLOADS"] = True  # 설정 이름은 pywebview 문서로 확인합니다
    webview.create_window("window spike", f"http://127.0.0.1:{port}/", js_api=Api())
    webview.start()
```

실행합니다. 저장소의 프로젝트 파일과 섞이지 않도록 `--no-project`를 쓰고, 시험 앱은 `$WIN_DIR`에서 인수로 넘깁니다.

```bash
uv run --no-project --python 3.11 --with pywebview --with starlette --with uvicorn \
  python -I "$WIN_DIR/app.py"
```

터미널에 `PORT=<번호>`가 찍히고 창이 열려야 합니다. 창이 열리지 않으면 오류 메시지 전문을 W4의 증거에 적습니다. 항목마다 해당 버튼과 링크를 눌러 아래 기준으로 판정합니다.

### 1.3 모든 항목에 공통

- 시험은 처음 실행 한 번과 앱을 껐다 켠 두 번째 실행에서 모두 해 봅니다. 두 번째 실행에서 달라지면 적습니다.
- 창이 멈추거나(spinner, 무반응 5초 이상) 터미널에 예외가 찍히면 그 내용을 증거에 적습니다.
- 시험이 끝나면 `rm -rf "$WIN_DIR"`로 지웁니다.

## 2. 항목별 시험

### W1. 파일 선택기

| 칸 | 내용 |
|---|---|
| 확인할 것 | 창 안에서 파일을 고를 수 있는지. 두 경로를 모두 봅니다. (가) 페이지의 `<input type="file">` (나) pywebview의 `create_file_dialog`. |
| 계획 위치 | 1.14절, 7.6절 산출물 4, exit check 13. `.apkg` 가져오기(D2)와 덱 열기에 필요합니다. |
| 통과 기준 | (가) 또는 (나) 중 학습 앱이 쓸 하나로 `.apkg` 크기의 파일(수 MB)을 골라 이름과 크기를 페이지가 읽습니다. 취소해도 창이 멀쩡합니다. |

**방법**

1. 시험용 파일을 만듭니다: `head -c 5000000 /dev/urandom > "$WIN_DIR/sample.apkg"`.
2. (가) 파일 선택 칸을 눌러 `sample.apkg`를 고릅니다. 페이지에 `input file:`이 이름과 크기를 보이는지 봅니다.
3. (나) `native dialog` 버튼을 눌러 같은 파일을 고릅니다. 반환된 경로가 절대 경로인지 봅니다. 취소하면 어떻게 되는지도 봅니다.
4. 두 경로 중 되는 것과 안 되는 것을 증거에 적습니다. 파일 입력이 안 되고 네이티브 대화상자만 되면, 학습 앱은 네이티브 대화상자와 경로 기반 API를 쓰는 설계로 바꿔야 합니다. 이 경우도 학습 앱이 쓸 수 있는 경로가 하나라도 있으면 `확인`입니다. 둘 다 안 되면 `불일치(대안 기록)`입니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### W2. 다운로드

| 칸 | 내용 |
|---|---|
| 확인할 것 | 창 안에서 파일 내려받기가 되는지. (가) 서버 응답의 `Content-Disposition: attachment` (나) JS의 blob 링크. |
| 계획 위치 | 1.14절, exit check 13. export(`.apkg`와 복습 기록)에 필요합니다. |
| 통과 기준 | 저장 위치를 고르거나 기본 위치에 파일이 만들어지고, 내용이 일치합니다(`server attachment ok`, `blob download ok`). 파일 이름이 `spike.txt`, `blob.txt`로 유지됩니다. |

**방법**

1. `server attachment` 링크를 누릅니다. 저장 대화상자가 뜨는지, 아니면 기본 위치(`~/Downloads`)에 저장되는지, 아무 일도 없는지 봅니다.
2. `blob download` 링크를 누릅니다.
3. 저장된 파일을 `cat`으로 열어 내용이 맞는지 확인합니다. 파일이 없거나 비어 있으면 `ALLOW_DOWNLOADS` 설정을 켰는지, 껐을 때와 켰을 때가 어떻게 다른지 기록합니다.
4. 큰 파일(수십 MB) 응답도 한 번 시험합니다. `app.py`에 응답을 하나 더 만들어 `head -c` 같은 방법으로 큰 본문을 보냅니다. 완료까지 걸린 시간과 창의 반응을 적습니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### W3. 드래그

| 칸 | 내용 |
|---|---|
| 확인할 것 | 창 안에서 HTML5 드래그 이벤트가 동작하는지. (가) 창 안의 요소를 끌어 놓기 (나) Finder의 파일을 창에 끌어 놓기. |
| 계획 위치 | 1.14절, exit check 13. 카드 정렬, 필드 순서 바꾸기, `.apkg` 끌어 놓기 가져오기에 쓰일 수 있습니다. |
| 통과 기준 | (가) `drag me inside`를 `drop here` 영역에 놓으면 페이지가 `drop: item`을 찍습니다. (나) Finder의 `sample.apkg`를 영역에 놓으면 페이지가 파일 이름을 찍습니다. 창 전체가 파일을 직접 여는 일이 없습니다(브라우저처럼 파일 내용으로 화면이 바뀌면 안 됩니다). |

**방법**

1. (가)를 시험합니다. 요소를 끌어 영역에 놓습니다.
2. (나)를 시험합니다. Finder에서 `sample.apkg`를 끌어 영역에 놓습니다. 페이지에 `fullpath=`가 어떻게 찍히는지(경로가 보이는지 `none`인지) 적습니다. 경로를 얻을 수 없으면 가져오기는 W1의 파일 선택기를 쓰는 설계가 됩니다.
3. 영역 밖에 파일을 놓았을 때 창이 어떻게 반응하는지도 적습니다.
4. 두 방식 중 하나라도 학습 앱에 필요한 동작이 되면 `확인`으로 쓰고, 안 되는 방식은 증거에 적습니다. 학습 앱의 P0 기능은 드래그에 의존하지 않으므로, 모두 안 돼도 `불일치(대안 기록)`와 대안(드래그 없이 버튼으로 같은 기능을 제공)을 적으면 됩니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### W4. `http://127.0.0.1` 로딩

| 칸 | 내용 |
|---|---|
| 확인할 것 | 창이 `http://127.0.0.1:<임의 포트>/`의 페이지를 로드하고 같은 출처로 `fetch`가 되는지. 서버가 받는 `Host`와 `Origin` 값. |
| 계획 위치 | 1.13절(Host와 Origin allowlist), 1.14절, exit check 13. 서버 보안 뼈대(exit check 10)의 허용 목록을 정할 때 쓰는 값입니다. |
| 통과 기준 | 페이지가 5초 안에 로드됩니다. `fetch /health` 버튼이 `200`과 JSON을 보입니다. 터미널에 찍힌 `host`가 `127.0.0.1:<포트>`입니다. 인증서 경고나 보안 차단 화면이 없습니다. |

**방법**

1. 앱을 실행하고 첫 화면이 뜨는 시간을 대략 적습니다.
2. `fetch /health`를 누릅니다. 페이지와 터미널 양쪽의 `host`, `origin`, `referer` 값을 증거에 적습니다. 값이 `localhost`로 오는지 `127.0.0.1`로 오는지가 allowlist에 중요합니다.
3. 앱을 끄고 다시 켭니다. 포트가 바뀌므로 출처가 바뀌어 `localStorage`가 이어지지 않는 것이 정상입니다. 이어지는지 여부만 적습니다.
4. 가능하면 sandbox된 iframe 페이지와 `Content-Security-Policy` 응답 헤더가 창에서 그대로 적용되는지도 본 대로 적습니다(필수 아님).
5. 같은 URL을 시스템 브라우저에서 열어 창과 다르게 동작하는 부분이 있으면 적습니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### W5. 시스템 브라우저 로그인

| 칸 | 내용 |
|---|---|
| 확인할 것 | 창 안에서 시스템 기본 브라우저를 열 수 있는지(device flow의 `verification_uri` 열기). 임베디드 OAuth 팝업이 열리지 않는지. 로그인 동안 창이 멀쩡한지. |
| 계획 위치 | 1.14절, 1.15절, exit check 13, R-pkg-11. 임베디드 OAuth 팝업은 쓰지 않습니다. |
| 통과 기준 | `open_external` 버튼이 `true`를 돌려주고 기본 브라우저에서 GitHub 장치 페이지가 열립니다. 창은 계속 응답합니다. `target=_blank` 링크와 `window.open`이 창 안에 새 창이나 팝업을 열지 않거나, 열더라도 로그인에 쓰지 않는 방식으로 막을 수 있습니다. |

**방법**

1. `open github.com/login/device (system browser)` 버튼을 누릅니다. 기본 브라우저에서 해당 페이지가 열리는지, 창이 앞으로 나오거나 멈추는 일이 있는지 봅니다. 이 시험은 GitHub에 로그인하지 않아도 됩니다.
2. `target=_blank` 링크와 `window.open` 버튼을 눌러 어떤 일이 일어나는지 적습니다(아무 일 없음, 창 안 이동, 새 창, 시스템 브라우저).
3. 선택 사항입니다. 로그인 전체를 확인하려면 `docs/spike/github-contract.md`의 S7 절차(device code 요청, 브라우저에서 승인)를 창을 켜 둔 채로 하고, 승인 중에 창이 응답하는지 봅니다. 이때도 토큰은 이 문서에 쓰지 않습니다.
4. 시스템 브라우저로 나갔다가 창으로 돌아올 때(포커스 복귀) 창의 상태가 유지되는지 적습니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

## 3. 종합과 판정

5개 항목의 결과가 정해지면 아래 표를 채웁니다. 검사 스크립트는 이 절을 읽지 않습니다. 기본 모드는 스크립트가 출력한 값과 같아야 합니다.

| 항목 | 결과 | 비고 |
|---|---|---|
| W1 파일 선택기 |  |  |
| W2 다운로드 |  |  |
| W3 드래그 |  |  |
| W4 `http://127.0.0.1` 로딩 |  |  |
| W5 시스템 브라우저 로그인 |  |  |

판정 규칙입니다.

- W1과 W2가 모두 `확인`이면 창 모드가 기본입니다.
- 둘 중 하나라도 `불일치(대안 기록)`이면 브라우저 모드가 기본이고 창은 선택 기능이 됩니다.
- W3, W4, W5의 불일치는 기본 모드를 바꾸지 않습니다. 대안 칸의 내용을 Phase 3 설계에 반영합니다.
- 시스템 브라우저 대체 실행은 어느 경우에도 유지합니다(1.14절).

| 기본 모드 | 결정한 날짜 | 결정자 |
|---|---|---|
| (창 또는 브라우저) |  |  |
