# 릴리스 방법

릴리스 후보는 GitHub Actions의 `release` 워크플로(`.github/workflows/release.yml`)가 만듭니다.
번들은 서명하지 않습니다. 공증도 하지 않습니다.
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
5. `release` 워크플로가 끝나기를 기다립니다. 4개 대상이 모두 초록이어야 합니다.
   대상은 macOS(arm64, x86_64), Windows, Linux입니다.
6. 초안을 확인합니다. GitHub의 Releases 화면에 초안(draft)이 생깁니다.
   - 파일이 4개의 압축 파일과 `SHA256SUMS`인지 봅니다.
   - 파일 이름에 플랫폼과 버전이 있는지 봅니다.
   - 본문의 "서명하지 않았습니다" 문구가 남아 있는지 봅니다.
   - 한 대상 이상에서 내려받아 실행하고 `--version`을 확인합니다.
7. 공개합니다. 초안을 편집해 `Publish release`를 누릅니다.

태그 없이 `workflow_dispatch`로 돌리면 번들과 체크섬을 Actions의 산출물로만 올립니다.
이 경우에는 릴리스를 만들지 않습니다. 첫 점검에 쓰면 됩니다.

## 서명하지 않은 번들 여는 법

번들은 서명하지 않았으므로 운영체제가 경고를 냅니다. 먼저 체크섬을 확인한 뒤 엽니다.

### macOS

zip을 풀면 `sunReeview.app`이 나옵니다. 처음 실행할 때 "열 수 없습니다"가 나옵니다.

- 방법 1: Finder에서 `sunReeview.app`을 우클릭하고 "열기"를 고릅니다. 대화상자에서 다시 "열기"를 누릅니다.
- 방법 2: 터미널에서 격리 속성을 지웁니다.

  ```bash
  xattr -dr com.apple.quarantine sunReeview.app
  open sunReeview.app
  ```

최신 macOS에서는 시스템 설정의 "개인정보 보호 및 보안"에서 "그래도 열기"를 눌러야 할 수 있습니다.
앱은 임시(ad hoc) 서명만 있습니다. 개발자 서명과 공증은 없습니다.

### Windows

zip을 풀고 `sunreeview\sunReeview.exe`를 실행합니다. SmartScreen 창이 뜹니다.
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
Get-FileHash .\sunreeview-0.1.0-windows-x86_64.zip -Algorithm SHA256
```

출력된 값을 `SHA256SUMS`의 해당 줄과 눈으로 비교합니다. 한 글자라도 다르면 실행하지 않습니다.

체크섬은 내려받는 중에 파일이 깨졌는지만 알려 줍니다. 만든 사람을 증명하지는 않습니다.
`SHA256SUMS`가 릴리스와 같은 곳에 있기 때문입니다.

## 알려진 한계

- 서명과 공증이 없습니다. 서명 인증서는 소유자의 결정이 필요합니다.
- 번들 실행은 CI로만 확인합니다. Windows는 이 Mac에서 실행하지 못했습니다.
- Windows 창 모드(WebView2, pythonnet 포함)는 CI에서 `/health`까지만 봅니다. 창은 사람이 확인해야 합니다.
- macOS 앱은 이 Mac(Apple Silicon, macOS 14)에서 열어 가져오기와 학습까지 확인했습니다.
- `pywebview` 창은 실기로 확인하지 않았습니다(점검표 1절).
