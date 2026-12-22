"""Allowlist HTML and CSS normalization plus media reference rewriting.

Card HTML comes from untrusted deck repositories. It is shown in a sandboxed iframe, and this
module is the second line of defence. The output is built only from allowed tags and
attributes, escaped text and rewritten URLs. Scripts, event handlers, ``javascript:`` URLs,
forms, frames and external loads are dropped. Safe markup is kept. Media references
(``<img src>``, ``<audio>``, ``<video>``, ``[sound:x]``, CSS ``url()``) are checked and
rewritten to ``media_base``.
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from html.parser import HTMLParser
from urllib.parse import quote, unquote

from sunreeview.render.textutil import replace_specials

MAX_ATTR_CHARS = 4_000
MAX_NAME_BYTES = 255
VIDEO_EXTENSIONS = (".mp4", ".webm", ".mkv", ".mov", ".ogv", ".avi", ".m4v")

ALLOWED_TAGS = frozenset(
    """a abbr acronym address article aside audio b bdi bdo big blockquote br caption center cite
    code col colgroup dd del details dfn div dl dt em figcaption figure font footer h1 h2 h3 h4
    h5 h6 header hr i img ins kbd li main mark nav ol p picture pre q rb rp rt ruby s samp
    section small source span strike strong style sub summary sup table tbody td tfoot th thead
    time tr tt u ul var video wbr""".split()
)
VOID_TAGS = frozenset({"br", "hr", "img", "wbr", "source", "col"})
# Tags whose content is dropped with the tag. Other unknown tags lose only the tag itself.
SKIP_CONTENT_TAGS = frozenset(
    """script iframe object applet noscript template svg math head title textarea select xmp
    noembed noframes frameset""".split()
)
GLOBAL_ATTRS = frozenset(
    """class id title lang dir align valign width height bgcolor color face size border
    cellpadding cellspacing colspan rowspan span start reversed value open datetime nowrap abbr
    scope role translate controls loop muted preload type""".split()
)
MEDIA_SRC_TAGS = frozenset({"img", "audio", "video", "source"})
SAFE_DATA_IMAGE = re.compile(r"data:image/(?:png|jpe?g|gif|webp|bmp|avif|svg\+xml)[;,]", re.I)
SAFE_DATA_CSS = re.compile(r"data:(?:image|font|application/font)[a-z0-9.+/-]*[;,]", re.I)
_SCHEME = re.compile(r"[a-z][a-z0-9+.\-]*:", re.I)
_CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)"'\s]*))\s*\)""", re.I)
_CSS_IMPORT = re.compile(r"@import\b[^;{}]*;?", re.I)
# image-set() and src() take a bare string URL, which the url() rewrite would not see.
_CSS_BAD = re.compile(
    r"expression\s*\(|-moz-binding|behavior\s*:|javascript:|vbscript:|image-set\s*\(|(?<![\w-])src\s*\(",
    re.I,
)
_CSS_ESCAPE = re.compile(r"\\([0-9a-fA-F]{1,6})\s?")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_STRIP_SPACE = re.compile(r"[\x00-\x20]+")


class MediaRewriter:
    """Checks media names and builds their URLs. Collects the names in first-use order."""

    def __init__(
        self,
        media_base: str,
        warn: Callable[[str], None],
        charge: Callable[[int], None] | None = None,
    ) -> None:
        self.media_base = media_base
        self.warn = warn
        self.charge = charge  # counts the output that markup expansion adds
        self.refs: dict[str, None] = {}

    @staticmethod
    def is_safe_name(name: str) -> bool:
        if not name or len(name.encode("utf-8", "replace")) > MAX_NAME_BYTES:
            return False
        if name in (".", "..") or name.startswith(".") or "\ufffd" in name:
            return False
        return not any(c in name for c in "/\\:") and _CONTROL.search(name) is None

    def url_for(self, name: str) -> str | None:
        """The URL of a media name, or None if the name is not safe."""
        if not self.is_safe_name(name):
            self.warn("unsafe_media_ref")
            return None
        self.refs.setdefault(name, None)
        return self.media_base + quote(name, safe="")

    def rewrite_src(self, value: str, *, allow_data_image: bool = True) -> str | None:
        """Rewrite a ``src`` value. None means the attribute must go."""
        raw = value.strip()
        squeezed = _STRIP_SPACE.sub("", raw)
        if not squeezed:
            return None
        if allow_data_image and SAFE_DATA_IMAGE.match(squeezed):
            return squeezed
        if _SCHEME.match(squeezed) or squeezed.startswith("//"):
            self.warn("external_resource_blocked")
            return None
        if squeezed.startswith("#"):
            return None
        try:
            name = unquote(raw, errors="strict")
        except UnicodeDecodeError:
            self.warn("unsafe_media_ref")
            return None
        return self.url_for(name)

    def sound_markup(self, name: str) -> str:
        name = html.unescape(name)
        url = self.url_for(name)
        if url is None:
            return ""
        tag = "video" if name.lower().endswith(VIDEO_EXTENSIONS) else "audio"
        markup = f'<{tag} class="sound" controls preload="none" src="{html.escape(url)}"></{tag}>'
        if self.charge is not None:
            self.charge(len(markup))
        return markup


def _risk_counts(css: str) -> tuple[int, int, int]:
    """How often the checks below find a risky construct: bad words, url( and @import."""
    lower = css.lower()
    return len(_CSS_BAD.findall(css)), lower.count("url("), lower.count("@import")


def sanitize_css(css: str, media: MediaRewriter) -> str:
    """Rewrite ``url()`` to media, drop ``@import`` and script-like constructs."""
    if "\\" in css:
        # An escape such as "u\\72l(" must not hide a construct from the checks below.
        decoded = _CSS_ESCAPE.sub(lambda m: chr(min(int(m.group(1), 16), 0x10FFFF)), css)
        # Decoding must not reveal a construct the raw text does not show. Comparing counts
        # (not "any") also catches an escaped one that sits next to a harmless url().
        if _risk_counts(decoded) != _risk_counts(css):
            media.warn("css_escape_blocked")
            return ""
    css = _CSS_IMPORT.sub("", css)
    css = _CSS_BAD.sub("", css)

    def replace(match: re.Match[str]) -> str:
        ref = next(g for g in match.groups() if g is not None)
        ref = ref.strip()
        squeezed = _STRIP_SPACE.sub("", ref)
        if squeezed.startswith("#"):
            return match.group(0)
        if SAFE_DATA_CSS.match(squeezed):
            return f'url("{squeezed}")'
        if not squeezed:
            return 'url("")'
        if _SCHEME.match(squeezed) or squeezed.startswith("//"):
            media.warn("external_resource_blocked")
            return 'url("")'
        try:
            name = unquote(ref, errors="strict")
        except UnicodeDecodeError:
            media.warn("unsafe_media_ref")
            return 'url("")'
        url = media.url_for(name)
        return f'url("{url}")' if url else 'url("")'

    css = _CSS_URL.sub(replace, css)
    # "<" cannot end the surrounding <style> element once it is a CSS escape.
    return css.replace("<", "\\3c ")


def _href_ok(value: str) -> bool:
    squeezed = _STRIP_SPACE.sub("", value).lower()
    return squeezed.startswith(("http://", "https://", "mailto:", "tel:", "#"))


class _Sanitizer(HTMLParser):
    def __init__(
        self,
        media: MediaRewriter,
        type_resolver: Callable[[str], str] | None,
    ) -> None:
        super().__init__(convert_charrefs=False)
        self.media = media
        self.type_resolver = type_resolver
        self.out: list[str] = []
        self.text: list[str] = []
        self.skip_name: str | None = None
        self.skip_depth = 0
        self.style_buf: list[str] | None = None

    # -- text ---------------------------------------------------------------------------

    def flush_text(self) -> None:
        if not self.text:
            return
        text = "".join(self.text)
        self.text = []
        if "[" in text:
            text = replace_specials(text, self._sound, self._type)
        self.out.append(text)

    def _sound(self, name: str) -> str:
        return self.media.sound_markup(name)

    def _type(self, spec: str) -> str:
        if self.type_resolver is None:
            return f"[[type:{spec}]]"
        return self.type_resolver(html.unescape(spec))

    def handle_data(self, data: str) -> None:
        if self.skip_name is not None:
            return
        if self.style_buf is not None:
            self.style_buf.append(data)
            return
        self.text.append(data.replace("<", "&lt;"))

    def handle_entityref(self, name: str) -> None:
        if self.skip_name is None and self.style_buf is None:
            self.text.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self.skip_name is None and self.style_buf is None:
            self.text.append(f"&#{name};")

    # -- tags ---------------------------------------------------------------------------

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skip_name is None and tag != "style" and tag not in SKIP_CONTENT_TAGS:
            self.handle_starttag(tag, attrs)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.skip_name is not None:
            if tag == self.skip_name:
                self.skip_depth += 1
            return
        if tag in SKIP_CONTENT_TAGS:
            self.flush_text()
            self.skip_name = tag
            self.skip_depth = 1
            return
        if tag not in ALLOWED_TAGS or self.style_buf is not None:
            return
        self.flush_text()
        if tag == "style":
            self.style_buf = []
            return
        rendered = self._attrs(tag, attrs)
        if tag == "img" and " src=" not in rendered:
            return  # the source was blocked, so a broken image would only confuse
        self.out.append(f"<{tag}{rendered}>")

    def handle_endtag(self, tag: str) -> None:
        if self.skip_name is not None:
            if tag == self.skip_name:
                self.skip_depth -= 1
                if self.skip_depth == 0:
                    self.skip_name = None
            return
        if tag == "style":
            if self.style_buf is not None:
                css = sanitize_css("".join(self.style_buf), self.media)
                self.out.append(f"<style>{css}</style>")
                self.style_buf = None
            return
        if tag in ALLOWED_TAGS and tag not in VOID_TAGS and self.style_buf is None:
            self.flush_text()
            self.out.append(f"</{tag}>")

    def _attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> str:
        parts: list[str] = []
        for name, value in attrs[:32]:
            name = name.lower()
            if value is None:
                value = ""
            value = value[:MAX_ATTR_CHARS]
            if name == "style":
                value = sanitize_css(value, self.media)
                if not value:
                    continue
            elif name == "src" and tag in MEDIA_SRC_TAGS:
                rewritten = self.media.rewrite_src(value, allow_data_image=tag == "img")
                if rewritten is None:
                    continue
                value = rewritten
            elif name == "poster" and tag == "video":
                rewritten = self.media.rewrite_src(value)
                if rewritten is None:
                    continue
                value = rewritten
            elif name == "href" and tag == "a":
                if not _href_ok(value):
                    continue
            elif not (
                name in GLOBAL_ATTRS
                or (name.startswith(("data-", "aria-")) and re.fullmatch(r"[a-z0-9_.:-]+", name))
            ):
                continue
            if name in ("controls", "loop", "muted", "open", "reversed", "nowrap") and not value:
                parts.append(f" {name}")
            else:
                parts.append(f' {name}="{html.escape(value, quote=True)}"')
        if tag == "a" and any(p.startswith(" href=") for p in parts):
            parts.append(' rel="noopener noreferrer"')
        return "".join(parts)

    # Comments, declarations and processing instructions are dropped.
    def handle_comment(self, data: str) -> None:
        pass

    def handle_decl(self, decl: str) -> None:
        pass

    def handle_pi(self, data: str) -> None:
        pass

    def unknown_decl(self, data: str) -> None:
        pass

    def finish(self) -> str:
        self.close()
        if self.style_buf is not None:  # unclosed <style>: keep what is safe
            css = sanitize_css("".join(self.style_buf), self.media)
            self.out.append(f"<style>{css}</style>")
            self.style_buf = None
        self.flush_text()
        return "".join(self.out)


def sanitize_html(
    text: str,
    media: MediaRewriter,
    type_resolver: Callable[[str], str] | None = None,
) -> str:
    """Normalize card HTML to the allowlist. ``type_resolver`` maps a ``[[type:..]]`` spec to
    safe markup; without it the placeholders stay as text."""
    # The standard parser rescans the whole rest of the text for each opener that never closes,
    # which is quadratic on "<a <a <a ..." and "<!--x> <!--x> ...". Such openers are plain text:
    # no "<" after the last ">" can open a complete tag, no "<!--" after the last "-->" can
    # open a complete comment and no "<![" after the last "]>" can open a marked section.
    last_comment = text.rfind("-->") + 3 if "-->" in text else 0
    if "<!--" in text[last_comment:]:
        text = text[:last_comment] + text[last_comment:].replace("<!--", "&lt;!--")
    last_section = text.rfind("]>") + 2 if "]>" in text else 0
    if "<![" in text[last_section:]:
        text = text[:last_section] + text[last_section:].replace("<![", "&lt;![")
    last_gt = text.rfind(">") + 1
    if "<" in text[last_gt:]:
        text = text[:last_gt] + text[last_gt:].replace("<", "&lt;")
    parser = _Sanitizer(media, type_resolver)
    parser.feed(text)
    return parser.finish()
