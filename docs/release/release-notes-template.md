## 서명하지 않은 릴리스 후보입니다

이 번들은 서명하지 않았고 공증도 받지 않았습니다.
운영체제가 경고를 냅니다. 여는 방법은 `docs/release/how-to-release.md`에 있습니다.

- macOS: 우클릭 후 "열기", 또는 `xattr -dr com.apple.quarantine sunreeview`
- Windows: SmartScreen에서 "추가 정보", "실행"

## 받는 법

플랫폼에 맞는 파일 하나를 받습니다.

| 파일 | 대상 |
|---|---|
| `sunreeview-<버전>-macos-arm64.tar.gz` | Apple Silicon Mac |
| `sunreeview-<버전>-macos-x86_64.tar.gz` | Intel Mac (best effort) |
| `sunreeview-<버전>-windows-x86_64.zip` | Windows |
| `sunreeview-<버전>-linux-x86_64.tar.gz` | Linux (x86_64) |

받은 뒤 `SHA256SUMS`와 비교합니다. 방법은 `docs/release/how-to-release.md`에 있습니다.

## 변경 내용

(공개 전에 소유자가 채웁니다.)

## 알려진 한계

`docs/release/0.1-checklist.md`의 "알려진 한계" 절을 봅니다.
