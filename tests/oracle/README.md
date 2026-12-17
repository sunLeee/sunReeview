# Oracle 테스트 (anki==26.11)

실제 Anki 패키지를 기준값(oracle)으로 삼아 sunReeview의 동작을 비교하는 테스트다. 개발·테스트 전용이다.

## 조건

- `anki==26.11`을 정확히 pin한다 (`pyproject.toml`의 `oracle` dependency group).
- `ANKI_TEST_MODE=1`이 필수다. 이 모드가 interval fuzz를 꺼서 결과가 결정적이 된다.
  `tests/oracle/conftest.py`가 anki를 import하기 전에 설정하며, 값이 `1`이 아니면 테스트가 실패한다.
- anki wheel은 AGPL-3.0-or-later이며 개발·테스트 전용이다. 앱 코드(`src/`)에서 import하지 않는다.
- 검증한 플랫폼은 macOS arm64뿐이다. Linux와 Windows는 확인하지 않았다.
- Python 3.12~3.14에서 확인했다. 3.14 미만에서는 `.anki21b`(zstd) 해제용 `zstandard`가 필요하며 같은 group에 들어 있다.
- anki가 설치되어 있지 않으면 일반 실행(`-m` 없음)에서는 oracle 테스트가 skip된다. 단 `-m oracle`로 명시 실행했는데 anki가 없으면 `pytest.UsageError`로 즉시 실패한다(종료코드 4).

## 실행

```sh
uv run --group oracle pytest -m oracle -q
```

기본 `uv run pytest`는 `-m "not oracle"`이라 oracle 테스트를 제외한다.

oracle 테스트는 `uv run --group oracle pytest -m oracle`로만 돌린다. `pytest tests/oracle`처럼 `-m oracle` 없이 실행하면 `addopts`의 `-m 'not oracle'` 때문에 모두 deselect되어 테스트가 0개 실행되고 종료코드 5로 끝난다.

## 기본 실행 결과

기본 실행(`uv run pytest -q`)의 출력은 anki 설치 여부에 따라 다르며, 둘 다 정상이다.

- anki가 없으면: `1 passed, 1 skipped`
- anki가 있으면(oracle group이 설치된 환경): `1 passed, 12 deselected` 계열 (deselected 개수는 oracle 테스트 수에 따라 달라진다)

참고: `uv run`(`--group` 없이)은 이전에 `--group oracle`로 설치한 패키지를 제거하지 않는다. 제거하려면 `uv sync`를 실행한다.

## CI 주의

CI는 pytest 종료코드 5(실행된 테스트 없음)를 성공으로 취급하면 안 된다. oracle 단계가 테스트를 하나도 실행하지 않았는데 통과로 보이는 일을 막기 위해서다. oracle 단계는 반드시 `uv run --group oracle pytest -m oracle`로 실행하고, 종료코드 0만 성공으로 본다.
