## 서명하지 않은 릴리스 후보입니다

이 설치 파일과 번들은 서명하지 않았고 공증도 받지 않았습니다.
운영체제가 경고를 냅니다. 여는 방법은 `docs/release/how-to-release.md`에 있습니다.

- macOS: dmg를 열어 앱을 Applications로 끌어 놓습니다. 처음에는 앱을 우클릭하고 "열기"를 고릅니다.
- Windows: Setup.exe를 실행하면 SmartScreen이 뜹니다. "추가 정보"에서 "실행"을 누릅니다.

## 받는 법

학습자에게는 설치 파일(dmg, Setup.exe)을 나눠 주세요.
선생님이 파일을 직접 건네므로 학습자는 GitHub에 들어갈 필요가 없습니다.

| 파일 | 대상 |
|---|---|
| `sunReeview-<버전>-mac-arm64.dmg` | Apple Silicon Mac (M1 이후) |
| `sunReeview-<버전>-mac-x64.dmg` | Intel Mac |
| `sunReeview-Setup-<버전>-win-x64.exe` | Windows |

Mac의 칩 종류를 모르면 화면 왼쪽 위 애플 메뉴의 "이 Mac에 관하여"를 봅니다.
"칩"에 Apple이 보이면 arm64, "프로세서"에 Intel이 보이면 x64입니다.

아래 파일은 CI와 직접 풀어 쓰는 사람을 위한 것입니다.

| 파일 | 대상 |
|---|---|
| `sunReeview-<버전>-macos-arm64.zip` | Apple Silicon Mac (앱을 담은 zip) |
| `sunReeview-<버전>-macos-x86_64.zip` | Intel Mac (앱을 담은 zip) |
| `sunreeview-<버전>-windows-x86_64.zip` | Windows |
| `sunreeview-<버전>-linux-x86_64.tar.gz` | Linux (x86_64) |

받은 뒤 `SHA256SUMS`와 비교합니다. 방법은 `docs/release/how-to-release.md`에 있습니다.

## 변경 내용

(공개 전에 소유자가 채웁니다.)

## 알려진 한계

`docs/release/0.1-checklist.md`의 "알려진 한계" 절을 봅니다.
