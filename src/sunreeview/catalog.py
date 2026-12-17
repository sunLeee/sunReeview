"""String catalog: every user-visible sentence is looked up here, never written inline.

Code and templates call ``get("some.key", name=value)`` instead of embedding sentences
(delegated decision 12, plan v2 section 7.6 Lane D). Adding a language means adding one
more dict to ``_MESSAGES``; no call site changes.

Lookup order for a key: requested locale, then the default locale (English; plan v2 section
1.13: English is complete and Korean is limited to error messages), then English.
A key that exists in none of them raises :class:`MissingKeyError` (a ``KeyError``) with the
key and the locales that were tried. A message whose placeholders are not all supplied raises
:class:`FormatError` (a ``ValueError``), never a bare ``KeyError`` from ``str.format``.

Messages use ``str.format`` syntax (``{name}``). Write a literal brace as ``{{`` or ``}}``.
"""

from __future__ import annotations

import os
import string
from collections.abc import Iterator, Mapping

DEFAULT_LOCALE = "en"
FALLBACK_LOCALE = "en"
LOCALE_ENV_VAR = "SUNREEVIEW_LOCALE"


class CatalogError(Exception):
    """Base class for catalog failures."""


class MissingKeyError(CatalogError, KeyError):
    """The key is not defined in any locale of the lookup chain."""

    def __init__(self, key: str, tried: tuple[str, ...]) -> None:
        self.key = key
        self.tried = tried
        super().__init__(key, tried)

    def __str__(self) -> str:
        return f"catalog key {self.key!r} is not defined (tried locales: {', '.join(self.tried)})"


class FormatError(CatalogError, ValueError):
    """The message needs a placeholder value that the caller did not supply."""


# Message tables. Keys are dotted, lower-case, and stable: they are the contract with callers.
# English is complete; Korean covers the same keys at this stage (plan 1.13: English first,
# Korean grows with the screens that use it).
#
# ``error.<reason>`` keys belong to the reason codes of the web layer (``ERROR_REASONS`` in
# ``sunreeview.web.security``): the JSON body of a refusal is ``{"error": reason, "message":
# <this text>}``. ``serve.*`` keys are the sentences the server command prints on stderr.
_MESSAGES: dict[str, dict[str, str]] = {
    "en": {
        "app.name": "sunReeview",
        "app.tagline": "Spaced-repetition flashcards with GitHub-based deck sharing",
        "app.version": "Version {version}",
        "about.source_link": "Source code",
        "about.license_notice": (
            "sunReeview is free software under the GNU AGPL, version 3 or later. "
            "It comes with ABSOLUTELY NO WARRANTY."
        ),
        "serve.port_range": "error: --port must be 0-65535, got {port}",
        "serve.cannot_listen": "error: cannot listen on {host}:{port}: {reason}",
        "serve.not_started": "error: the server did not start",
        "serve.already_running": (
            "sunReeview is already running (pid {pid}) at {url}. Use that window. Exiting."
        ),
        "serve.already_starting": "sunReeview is already running (it is still starting). Exiting.",
        "shell.demo_fallback": (
            "The study collection is not available in this build yet. "
            "Showing sample decks held in memory; nothing is saved."
        ),
        "shell.backend_failed": "error: the data folder could not be opened: {reason}",
        "shell.window_fallback": "No app window is available. Opening your web browser instead.",
        "shell.first_run": "Your data lives in {data_dir}. Press Import to add your first deck.",
        "error.host_not_allowed": "This host name is not allowed",
        "error.launch_value_invalid": "The launch link was already used or is invalid",
        "error.token_required": "Authentication is required",
        "error.origin_not_allowed": "This origin is not allowed",
        "error.bad_content_length": "The Content-Length header is not a number",
        "error.conflicting_body_headers": (
            "A request must not send both Content-Length and Transfer-Encoding"
        ),
        "error.body_too_large": "The request body is larger than the allowed size",
        "error.json_content_type_required": "A request body must have a JSON content type",
        "error.not_found": "Not found",
        "error.path_not_allowed": "This path is not allowed",
        "review.again": "Again",
        "review.hard": "Hard",
        "review.good": "Good",
        "review.easy": "Easy",
        "review.show_answer": "Show answer",
        "review.nothing_due": "Nothing is due right now",
        "review.cards_due": "{count} cards due",
    },
    "ko": {
        "app.name": "sunReeview",
        "app.tagline": "GitHub로 덱을 나누는 간격 반복 암기 카드",
        "app.version": "버전 {version}",
        "about.source_link": "소스 코드",
        "about.license_notice": (
            "sunReeview는 GNU AGPL 3판 이상에 따르는 자유 소프트웨어입니다. 보증은 전혀 없습니다."
        ),
        "serve.port_range": "오류: --port는 0부터 65535 사이여야 합니다 (받은 값: {port})",
        "serve.cannot_listen": "오류: {host}:{port}에서 기다릴 수 없습니다: {reason}",
        "serve.not_started": "오류: 서버가 시작되지 않았습니다",
        "serve.already_running": (
            "sunReeview가 이미 실행 중입니다 (pid {pid}, {url}). 그 창을 쓰십시오. 종료합니다."
        ),
        "serve.already_starting": (
            "sunReeview가 이미 실행 중입니다 (아직 시작하는 중입니다). 종료합니다."
        ),
        "shell.demo_fallback": (
            "이 빌드에는 아직 학습 컬렉션이 없습니다. 메모리에 둔 예시 덱을 보여 줍니다. "
            "저장되지 않습니다."
        ),
        "shell.backend_failed": "오류: 데이터 폴더를 열 수 없습니다: {reason}",
        "shell.window_fallback": "앱 창을 열 수 없습니다. 대신 웹 브라우저를 엽니다.",
        "shell.first_run": "데이터는 {data_dir}에 저장됩니다. 가져오기로 첫 덱을 추가하십시오.",
        "error.host_not_allowed": "허용되지 않은 호스트 이름입니다",
        "error.launch_value_invalid": "실행 링크가 이미 쓰였거나 올바르지 않습니다",
        "error.token_required": "인증이 필요합니다",
        "error.origin_not_allowed": "허용되지 않은 출처입니다",
        "error.bad_content_length": "Content-Length 헤더가 숫자가 아닙니다",
        "error.conflicting_body_headers": (
            "요청은 Content-Length와 Transfer-Encoding을 함께 보낼 수 없습니다"
        ),
        "error.body_too_large": "요청 본문이 허용 크기를 넘습니다",
        "error.json_content_type_required": "요청 본문은 JSON 콘텐츠 형식이어야 합니다",
        "error.not_found": "찾을 수 없습니다",
        "error.path_not_allowed": "허용되지 않은 경로입니다",
        "review.again": "다시",
        "review.hard": "어려움",
        "review.good": "알맞음",
        "review.easy": "쉬움",
        "review.show_answer": "답 보기",
        "review.nothing_due": "지금 복습할 카드가 없습니다",
        "review.cards_due": "복습할 카드 {count}장",
    },
}


def normalize_locale(locale: str) -> str:
    """Reduce ``ko_KR.UTF-8``, ``ko-KR``, ``KO`` to the bare language code ``ko``."""
    base = locale.strip().split(".", 1)[0].replace("_", "-").split("-", 1)[0]
    return base.lower()


def default_locale() -> str:
    """The locale used when a call does not name one.

    ``SUNREEVIEW_LOCALE`` overrides the built-in default; an unknown value is ignored.
    """
    env = os.environ.get(LOCALE_ENV_VAR, "")
    if env and normalize_locale(env) in _MESSAGES:
        return normalize_locale(env)
    return DEFAULT_LOCALE


def available_locales() -> tuple[str, ...]:
    return tuple(sorted(_MESSAGES))


def keys(locale: str = FALLBACK_LOCALE) -> frozenset[str]:
    """All keys defined for one locale."""
    return frozenset(_MESSAGES[normalize_locale(locale)])


def _chain(locale: str | None) -> tuple[str, ...]:
    chain: list[str] = []
    for candidate in (locale, default_locale(), FALLBACK_LOCALE):
        if candidate is None:
            continue
        code = normalize_locale(candidate)
        if code in _MESSAGES and code not in chain:
            chain.append(code)
    return tuple(chain)


def get(key: str, /, *, locale: str | None = None, **fmt: object) -> str:
    """Return the message for ``key`` with ``fmt`` substituted.

    Raises :class:`MissingKeyError` if no locale in the chain defines ``key`` and
    :class:`FormatError` if the message needs a value that ``fmt`` lacks.
    """
    chain = _chain(locale)
    for code in chain:
        template = _MESSAGES[code].get(key)
        if template is not None:
            try:
                return template.format(**fmt)
            except KeyError as exc:
                raise FormatError(
                    f"catalog key {key!r} ({code}) needs placeholder {exc.args[0]!r}"
                ) from None
            except (IndexError, ValueError) as exc:
                raise FormatError(
                    f"catalog key {key!r} ({code}) has a bad template: {exc}"
                ) from exc
    raise MissingKeyError(key, chain)


def placeholders(template: str) -> frozenset[str]:
    """Names of the ``{name}`` fields in a message template."""
    return frozenset(
        name.split(".", 1)[0].split("[", 1)[0]
        for _, name, _, _ in string.Formatter().parse(template)
        if name
    )


def iter_messages() -> Iterator[tuple[str, str, str]]:
    """Yield ``(locale, key, template)`` for every message, in sorted order."""
    for code in sorted(_MESSAGES):
        for key in sorted(_MESSAGES[code]):
            yield code, key, _MESSAGES[code][key]


def problems(messages: Mapping[str, Mapping[str, str]] | None = None) -> list[str]:
    """Consistency problems of a message table (empty list means consistent).

    Checks that English is complete relative to every other locale, that each message parses
    as a format string, and that a key uses the same placeholders in every locale.
    """
    table = _MESSAGES if messages is None else messages
    found: list[str] = []
    english = table.get(FALLBACK_LOCALE, {})
    for code, entries in table.items():
        for key, template in entries.items():
            try:
                names = placeholders(template)
            except ValueError as exc:
                found.append(f"{code}:{key}: bad template ({exc})")
                continue
            if key not in english:
                found.append(f"{code}:{key}: missing in {FALLBACK_LOCALE}")
            elif code != FALLBACK_LOCALE:
                try:
                    if names != placeholders(english[key]):
                        found.append(f"{code}:{key}: placeholders differ from {FALLBACK_LOCALE}")
                except ValueError:
                    pass
    return sorted(found)
