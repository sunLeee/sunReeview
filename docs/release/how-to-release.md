# 릴리스 방법

릴리스 후보는 GitHub Actions의 `release` 워크플로(`.github/workflows/release.yml`)가 만듭니다.
번들과 설치 파일은 서명하지 않습니다. 공증도 하지 않습니다.
배포는 선생님이 설치 파일을 학습자에게 직접 건네는 방식입니다. 학습자는 GitHub에 들어가지 않습니다.
이 문서는 이 흐름을 실제 GitHub에서 한 번도 돌리지 않은 상태에서 썼습니다.
첫 실행에서 어긋나는 곳이 있으면 이 문서와 워크플로를 함께 고칩니다.

## 릴리스 순서

1. 버전을 올립니다. `pyproject.toml`의 `version`만 고칩니다.
   `sunreeview --version`은 이 값을 읽는 `__version__`을 씁니다.
   두 값이 같은지는 시험이 확인합니다.
2. 점검표를 갱신합니다. `docs/release/0.1-checklist.md`의 상태와 시험 개수를 맞춥니다.
   로컬에서 `uv run pytest -q`, `uv run ruff check .`, `uv run ruff format --check .`를 돌립니다.
   `check_serve`, `check_licenses`, `check_dist`도 돌립니다.
3. 변경을 `main`에 합칩니다. `ci.yml`, `oracle.yml`, `packaging.yml`이 초록인지 봅니다.
4. 태그를 만들어 올립니다. 태그는 `v` 뒤에 버전을 붙입니다.

   ```bash
   git tag v0.1.0
   git push origin v0.1.0
   ```

   태그와 `pyproject.toml`의 버전이 다르면 워크플로가 실패합니다.
5. `release` 워크플로가 끝나기를 기다립니다. 먼저 `test` 작업(ruff와 pytest, Ubuntu 한 곳)이 초록이어야 합니다. 빨강이면 번들을 만들지 않습니다.
   그다음 4개 대상이 모두 초록이어야 합니다.
   한 대상이라도 빨강이면 체크섬과 초안 릴리스 단계가 건너뛰어집니다(다른 대상의 설치 파일은 산출물로만 남습니다).
   Windows 설치 파일 단계는 아직 한 번도 돌지 않았으니, 처음에는 태그 없이 `workflow_dispatch`로 돌려 보고 Windows가 빨강일 수 있다고 생각합니다.
   대상은 macOS(arm64, x86_64), Windows, Linux입니다.
6. 초안을 확인합니다. GitHub의 Releases 화면에 초안(draft)이 생깁니다.
   - 파일이 설치 파일 3개, 압축 파일 4개, `SHA256SUMS`인지 봅니다.
   - 파일 이름에 플랫폼과 버전이 있는지 봅니다. 설치 파일 이름은 아래 표와 같아야 합니다.
   - 본문의 "서명하지 않았습니다" 문구가 남아 있는지 봅니다.
   - 한 대상 이상에서 설치 파일을 내려받아 설치하고 앱이 열리는지 봅니다.
7. 공개합니다. 초안을 편집해 `Publish release`를 누릅니다.
8. 설치 파일(dmg, Setup.exe)을 내려받아 학습자에게 직접 건넵니다.

태그 없이 `workflow_dispatch`로 돌리면 번들과 체크섬을 Actions의 산출물로만 올립니다.
이 경우에는 릴리스를 만들지 않습니다. 첫 점검에 쓰면 됩니다.

## GitHub Actions 없이 릴리스하기

GitHub Actions는 결제 문제로 쓰지 못합니다. 위의 "릴리스 순서" 3~7번(워크플로가 초록인지 보기, 태그로 `release` 워크플로 돌리기, 초안 확인)은 그대로는 할 수 없습니다.
태그를 올려도 `release` 워크플로가 돌지 않으므로 초안 릴리스와 `SHA256SUMS`는 자동으로 생기지 않습니다.
그래서 병합과 릴리스 전에 이 Mac에서 `scripts/verify_local.sh`를 돌려 CI를 대신합니다.

```bash
scripts/verify_local.sh --quick    # ruff, ruff format, pytest만
scripts/verify_local.sh            # --quick + check_serve, check_licenses, gen_notice, check_dist
scripts/verify_local.sh --bundle   # 위 전부 + .app 빌드, smoke_bundle, dmg 만들기와 점검
```

각 단계는 PASS, FAIL, SKIP 한 줄로 나오고 마지막에 요약이 나옵니다. FAIL이 하나라도 있으면 종료 코드가 1입니다.
실패한 단계는 로그의 끝 40줄을 함께 보여 줍니다. 스크립트는 푸시하지 않고 `.github/`를 건드리지 않습니다.
네트워크는 `uv`가 의존성을 받을 때만 씁니다.

### 로컬 게이트가 확인하는 것

- 기본(`--quick` 포함): `ruff check`와 `ruff format --check`(`ci.yml`과 같은 대상 `src tests scripts packaging`), `uv run pytest -q`(oracle 시험은 제외).
  `packaging.yml`의 portability, 쓰기 잠금, CRLF 시험은 이 pytest에 이미 들어 있습니다.
- 기본(`--quick` 포함)은 `uv run pyright`(`src`, basic 모드)의 마지막 줄도 `INFO`로 보여 줍니다. 실패로 세지 않습니다.
  `ci.yml`에서도 `continue-on-error: true`인 경고 단계입니다. 기존 오류가 남아 있어 필수로 만들지 않았습니다.
- 기본(`--quick` 제외): `scripts/check_serve.py`, `scripts/check_licenses.py`, `scripts/gen_notice.py`, `scripts/check_dist.py`.
  `check_serve.py`는 워크플로에는 없고 위 "릴리스 순서" 2번에 있던 점검입니다. `check_dist.py`는 워크플로에서는 Linux에서만 돌았습니다.
- `--bundle`: `packaging/build.py --app --probe`(tzdata, zstandard 확인 포함)로 `sunReeview.app` 빌드와 헤드리스 시작 확인,
  `scripts/smoke_bundle.py`(첫 실행, 가져오기, 학습, 재시작), `packaging/make_dmg.py`(dmg를 만들고 열어서 점검).
  빌드는 PyInstaller를 새 venv에 설치하므로 오래 걸리고 `uv`가 받을 수 있어야 합니다.

### 로컬 게이트가 확인하지 못하는 것

- Windows 설치 파일(Inno Setup 빌드, 조용한 설치, 실행, 제거)과 Windows 번들.
- Windows 시험(`ci.yml`의 `windows-latest`와 `packaging.yml`의 Windows 단계).
- Intel Mac 빌드(`macos-15-intel`). 이 Mac은 Apple Silicon이라 arm64 번들과 dmg만 만들 수 있습니다.
- Linux 시험과 번들. Docker도 이 Mac에는 없습니다.
- oracle 시험(실제 Anki 휠과 비교, `oracle.yml`). 로컬 게이트는 oracle 시험을 제외합니다.
- `screens.yml`의 화면 캡처(수동 워크플로).

이 항목들은 게이트가 초록이어도 확인된 것이 아닙니다. 릴리스 노트나 점검표에 "확인하지 못함"으로 적습니다.

### macOS 릴리스 파일을 로컬에서 만들기

태그 기반 워크플로는 돌 수 없으므로 macOS 릴리스 파일은 선생님(소유자)이 이 Mac에서 직접 만들어 올립니다.

1. `pyproject.toml`의 버전을 올리고 `scripts/verify_local.sh --bundle`이 PASS인지 확인합니다.
2. 번들과 앱을 만듭니다. `release.yml`과 같은 옵션입니다(`--probe` 없음).

   ```bash
   uv sync --frozen --group build --extra desktop
   uv run --no-sync python packaging/build.py --app --keep --install tzdata --out-dir build-output
   ```

   `build-output/dist/`에 `sunReeview.app`과 `sunReeview-<버전>-macos-<arch>.zip`이 생깁니다.
3. dmg를 만듭니다. 이름 규칙은 아래 "설치 파일" 표와 같습니다.

   ```bash
   uv run --no-sync python packaging/make_dmg.py build-output/dist/sunReeview.app sunReeview-<버전>-mac-arm64.dmg
   ```

4. 올릴 파일을 한 폴더에 모으고 체크섬 파일을 만듭니다. 폴더에는 파일만 둡니다(하위 폴더가 있으면 `shasum`이 실패합니다).

   ```bash
   mkdir release-files
   cp build-output/dist/sunReeview-*-macos-*.zip sunReeview-<버전>-mac-arm64.dmg release-files/
   (cd release-files && shasum -a 256 -- * > SHA256SUMS)
   ```

   배포용 빌드는 `--probe` 없이 만들기 때문에 게이트(`--bundle`)가 검사한 빌드와 같지 않습니다. 만든 `.app`에서 `Contents/MacOS/sunreeview-cli --version`을 한 번 실행해 버전을 확인합니다.
5. GitHub의 Releases 화면에서 새 릴리스를 만들어 dmg, zip, `SHA256SUMS`를 올립니다(서명하지 않았다는 문구는 `release-notes-template.md`에서 가져옵니다).
   Windows 파일은 만들 수 없으므로 릴리스 본문에 빠졌다고 적습니다.

Intel Mac용 앱은 Apple Silicon Mac에서 Rosetta로 만들 수 있습니다(2026-12-21에 앱 빌드와 `scripts/smoke_bundle.py`까지 통과). 진짜 Intel 기기에서는 실행해 보지 못했습니다.

1. Rosetta가 있는지 `arch -x86_64 /usr/bin/true`로 확인합니다. 실패하면 설치에 관리자 권한이 필요하므로 여기서 멈춥니다.
2. 설치된 `uv`는 arm64용이라 다른 구조의 Python을 설치하지 못합니다. 같은 버전의 x86_64 `uv`를 `astral-sh/uv` 릴리스에서 받아 임시 폴더에 풉니다. 체크섬을 릴리스 페이지의 값과 비교합니다.
3. `UV_PYTHON_INSTALL_DIR`를 임시 폴더로 정하고 `UV_NATIVE_TLS=1`을 설정한 뒤 `arch -x86_64 <x86_64 uv> python install 3.11`을 실행합니다. 인증서 검사가 `UnknownIssuer`로 실패하면 `UV_NATIVE_TLS=1`이 해결합니다.
4. `arch -x86_64 <그 Python> packaging/build.py --app --keep --install tzdata --out-dir <폴더>`로 빌드하고, `file`이 x86_64로 나오는지와 `scripts/smoke_bundle.py` 통과를 확인합니다.

## 설치 파일

학습자에게는 설치 파일을 줍니다. 압축 파일은 CI와 직접 풀어 쓰는 사람을 위한 것입니다.

| 파일 | 대상 | 만드는 곳 |
|---|---|---|
| `sunReeview-<버전>-mac-arm64.dmg` | Apple Silicon Mac | `macos-latest` |
| `sunReeview-<버전>-mac-x64.dmg` | Intel Mac | `macos-15-intel` |
| `sunReeview-Setup-<버전>-win-x64.exe` | Windows | `windows-latest` |

- dmg는 `packaging/make_dmg.py`가 만듭니다. `sunReeview.app`과 `Applications` 바로가기를 담습니다.
  만든 뒤 스스로 열어 앱과 `codesign --verify --deep --strict`를 확인합니다.
- Windows 설치 파일은 `packaging/windows/sunReeview.iss`(Inno Setup)로 만듭니다.
  사용자 단위 설치라서 관리자 권한이 필요 없습니다. 위치는 `%LOCALAPPDATA%\Programs\sunReeview`입니다.
- Windows 설치 파일은 CI에서 임시 폴더에 조용히 설치합니다. 설치한 `sunreeview-cli.exe`로 스모크를 돌리고 제거까지 확인합니다.
  하나라도 틀리면 job이 실패합니다(`packaging/windows/verify_installer.ps1`).
- 업데이트는 새 설치 파일을 덮어 설치합니다. 설치 파일의 `AppId`는 바꾸지 않습니다.
  바꾸면 옛 버전과 나란히 설치되어 덮어쓰기가 되지 않습니다.
- Mac의 칩 종류를 모르는 학습자가 있으면 애플 메뉴의 "이 Mac에 관하여"를 보게 합니다. Apple이면 arm64, Intel이면 x64입니다.
- 이 Mac에서 dmg를 만들어 보려면 아래처럼 합니다.

  ```bash
  uv run python packaging/make_dmg.py /path/to/sunReeview.app sunReeview-0.1.0-mac-arm64.dmg
  ```

## 서명하지 않은 번들 여는 법

번들은 서명하지 않았으므로 운영체제가 경고를 냅니다. 먼저 체크섬을 확인한 뒤 엽니다.

### macOS

dmg를 열면 `sunReeview.app`과 `Applications` 바로가기가 보입니다. 앱을 바로가기로 끌어 놓습니다.
zip을 받았다면 풀면 `sunReeview.app`이 나옵니다.
처음 실행할 때 "열 수 없습니다"가 나옵니다.

- 방법 1: Finder에서 `sunReeview.app`을 우클릭하고 "열기"를 고릅니다. 대화상자에서 다시 "열기"를 누릅니다.
- 방법 2: 터미널에서 격리 속성을 지웁니다.

  ```bash
  xattr -dr com.apple.quarantine sunReeview.app
  open sunReeview.app
  ```

최신 macOS에서는 시스템 설정의 "개인정보 보호 및 보안"에서 "그래도 열기"를 눌러야 할 수 있습니다.
앱은 임시(ad hoc) 서명만 있습니다. 개발자 서명과 공증은 없습니다.

### Windows

`sunReeview-Setup-<버전>-win-x64.exe`를 실행합니다. SmartScreen 창이 뜹니다.
zip을 받았다면 풀고 `sunreeview\sunReeview.exe`를 실행합니다.
`sunreeview-cli.exe`는 검사용 콘솔 실행 파일입니다. 사용자는 쓰지 않습니다.

1. "추가 정보"를 누릅니다.
2. 나타나는 "실행" 버튼을 누릅니다.

인터넷에서 받은 zip을 먼저 풀면 경고가 줄어드는 경우가 있습니다.
파일 속성에서 "차단 해제"를 고른 뒤 풀어도 됩니다.

### Linux

압축을 풀고 `./sunreeview/sunreeview-cli`를 실행합니다. 경고 대화상자는 없습니다.

## 체크섬 확인

릴리스에는 `SHA256SUMS` 파일이 있습니다. 내려받은 압축 파일과 같은 폴더에 둡니다.
한 줄이 파일 하나에 해당합니다. 받은 파일이 한 개뿐이면 그 파일의 줄만 확인합니다.

macOS:

```bash
shasum -a 256 -c SHA256SUMS --ignore-missing
```

Linux:

```bash
sha256sum -c SHA256SUMS --ignore-missing
```

Windows(PowerShell):

```powershell
(Get-FileHash .\sunReeview-Setup-0.1.0-win-x64.exe -Algorithm SHA256).Hash.ToLower()
```

출력된 값을 `SHA256SUMS`의 해당 줄과 눈으로 비교합니다. `Get-FileHash`는 대문자로 출력하고 `SHA256SUMS`는 소문자이므로 `.ToLower()`로 맞춥니다.
한 글자라도 다르면 실행하지 않습니다.

체크섬은 내려받는 중에 파일이 깨졌는지만 알려 줍니다. 만든 사람을 증명하지는 않습니다.
`SHA256SUMS`가 릴리스와 같은 곳에 있기 때문입니다.

## 알려진 한계

- 서명과 공증이 없습니다. 서명 인증서는 소유자의 결정이 필요합니다.
- 번들 실행은 CI로만 확인합니다. Windows는 이 Mac에서 실행하지 못했습니다.
- Windows 설치 파일 단계(Inno Setup 설치, 컴파일, 조용한 설치와 제거)는 아직 GitHub에서 한 번도 돌지 않았습니다.
  첫 실행에서 어긋나면 `build_installer.ps1`과 `verify_installer.ps1`을 먼저 봅니다.
- dmg는 이 Mac(Apple Silicon)에서 만들어 열어 보았고 앱 실행까지 확인했습니다. Intel용 dmg는 CI로만 만듭니다.
- Windows 창 모드(WebView2, pythonnet 포함)는 CI에서 `/health`까지만 봅니다. 창은 사람이 확인해야 합니다.
- macOS 앱은 이 Mac(Apple Silicon, macOS 14)에서 열어 가져오기와 학습까지 확인했습니다.
- `pywebview` 창은 실기로 확인하지 않았습니다(점검표 1절).
