# 학습 설정 화면과 API

이 문서는 학습 설정(덱 옵션) 화면의 주소와 API를 적습니다. 근거는 계약 6.7, 7.7, 12.1절입니다.

## 화면 주소

- 화면은 `/static/options.html?deck=<deck_id>`입니다. `deck`을 빼면 첫 덱을 엽니다.
- 덱 목록이나 기존 설정 대화상자에서 이 주소로 링크만 걸면 됩니다.
- 언어는 `sunreeview.lang`을 따르고 기본은 한국어입니다. 테마는 `sunreeview.theme`을 따릅니다.

## API

| 경로 | 뜻 |
|---|---|
| `GET /api/settings?deck=<id>` | 유효 설정, 값마다 출처(`default`, `teacher`, `learner`), 기본값, 잠금, 범위 |
| `POST /api/settings` | `{"deck": id, "changes": {필드: 값 또는 null}}`. null은 아래 층의 값으로 되돌립니다. |

- 백엔드에 `SettingsBackend`(`settings_inputs`, `write_cfg`, `write_preset`)가 없으면 501입니다.
- 모든 값을 먼저 검증합니다. 하나라도 틀리면 400이고 아무것도 쓰지 않습니다.
- 오류 본문은 `detail.fields`에 필드별 사유를 담습니다.

## 어디에 쓰는가

계약 6.7의 `cfg` 키는 일곱 개뿐입니다. 학습 단계와 간격 계수 같은 값은 `cfg`로 쓸 수 없습니다.
그래서 값마다 쓰는 곳이 다릅니다.

| 필드 | 쓰는 곳 |
|---|---|
| `new_per_day`, `review_per_day`, `desired_retention` | `cfg` `new_limit`, `review_limit`, `dr`, scope `d:<deck>` |
| `fsrs_enabled`, `rollover_hour` | `cfg` `fsrs`, `rollover`, scope `all` |
| 단계, 졸업·쉬움 간격, ease, 보너스, 간격 계수, 최대 간격, 실수 후 간격 | preset JSON(`presets/<id>.json`)의 같은 이름 필드 |

- 로컬 폴더 모드(0.1)에서는 사용자가 교사를 겸하므로 preset 파일을 직접 고칩니다.
- preset의 `locked` 목록에 든 필드는 `cfg`가 있어도 무시하고 화면에서 잠급니다.
- 유효 설정은 `sched/config.py`의 `effective_config`가 계산합니다.
