/* sunReeview rich note editor: one contenteditable field per editor, like the Anki editor.
 *
 * Public contract:
 *   window.SrEditor.create(container, options) -> {getHTML, setHTML, focus, destroy, isDirty}
 *   options = {html, kind: 'standard'|'cloze', placeholder, label, lang, onChange(html),
 *              onUploadImage(file) -> Promise<{name}>}
 * The stored form is plain field HTML (as in Anki). Math stays as its source text: the editor
 * shows a rendered, non-editable piece, and getHTML() writes the original delimiters back.
 * No inline script and no style attribute is written by this file (CSP: style-src 'self').
 * The server sanitizer is the last defence; getHTML() applies the same allowlist locally.
 */
"use strict";

(function () {
  var XHTML = "http://www.w3.org/1999/xhtml";
  var ZWSP = "\u200b";
  var MEDIA_PREFIX = "/media/";
  var CHANGE_DELAY_MS = 250;
  var CHORD_MS = 2000;

  // ----- strings ---------------------------------------------------------------------

  var STRINGS = {
    ko: {
      toolbar: "서식 도구 막대",
      field: "노트 필드",
      bold: "굵게 (Ctrl+B)",
      italic: "기울임 (Ctrl+I)",
      underline: "밑줄 (Ctrl+U)",
      superscript: "위 첨자 (Ctrl+Shift+=)",
      subscript: "아래 첨자 (Ctrl+=)",
      color: "글자색",
      colorCustom: "다른 색 고르기",
      removeFormat: "글자 서식 지우기 (Ctrl+R)",
      ul: "글머리 기호 목록",
      ol: "번호 목록",
      link: "링크 (Ctrl+Shift+L)",
      image: "이미지 넣기",
      source: "HTML 소스 보기 (Ctrl+Shift+X)",
      cloze: "빈칸(cloze) 만들기 (Ctrl+Shift+C)",
      clozeSame: "같은 번호로 빈칸 만들기 (Ctrl+Alt+Shift+C)",
      mathInline: "인라인 수식 (Ctrl+M, M)",
      mathDisplay: "디스플레이 수식 (Ctrl+M, E)",
      mathChem: "화학식 (Ctrl+M, C)",
      mathTag: "Anki LaTeX 태그 (Ctrl+T 다음 T, E, M)",
      mathTitle: "수식 편집",
      mathPreview: "미리보기",
      mathPiece: "수식",
      mathEmpty: "(수식 입력)",
      mathHint: "Enter 확정, Shift+Enter 줄 바꿈, Esc 취소",
      ok: "확인",
      cancel: "취소",
      remove: "삭제",
      linkTitle: "링크",
      linkUrl: "주소 (http, https, mailto)",
      linkRemove: "링크 제거",
      linkBad: "http, https, mailto 주소만 쓸 수 있습니다.",
      imageFail: "이미지를 올리지 못했습니다.",
      imageBad: "이미지 이름이 올바르지 않습니다.",
      imageOnly: "이미지 파일만 넣을 수 있습니다.",
      chordMath: "수식: M 인라인, E 디스플레이, C 화학식",
      chordTag: "LaTeX 태그: T [latex], E [$], M [$$]",
      colorNames: ["검정", "빨강", "주황", "초록", "파랑", "보라", "회색"],
      sourceOn: "HTML 소스 편집 중",
    },
    en: {
      toolbar: "Formatting toolbar",
      field: "Note field",
      bold: "Bold (Ctrl+B)",
      italic: "Italic (Ctrl+I)",
      underline: "Underline (Ctrl+U)",
      superscript: "Superscript (Ctrl+Shift+=)",
      subscript: "Subscript (Ctrl+=)",
      color: "Text color",
      colorCustom: "Pick another color",
      removeFormat: "Remove text formatting (Ctrl+R)",
      ul: "Bulleted list",
      ol: "Numbered list",
      link: "Link (Ctrl+Shift+L)",
      image: "Insert image",
      source: "Toggle HTML source (Ctrl+Shift+X)",
      cloze: "Make cloze (Ctrl+Shift+C)",
      clozeSame: "Make cloze with the same number (Ctrl+Alt+Shift+C)",
      mathInline: "Inline math (Ctrl+M, M)",
      mathDisplay: "Display math (Ctrl+M, E)",
      mathChem: "Chemistry (Ctrl+M, C)",
      mathTag: "Anki LaTeX tag (Ctrl+T then T, E, M)",
      mathTitle: "Edit formula",
      mathPreview: "Preview",
      mathPiece: "Formula",
      mathEmpty: "(enter a formula)",
      mathHint: "Enter to confirm, Shift+Enter for a new line, Esc to cancel",
      ok: "OK",
      cancel: "Cancel",
      remove: "Delete",
      linkTitle: "Link",
      linkUrl: "Address (http, https, mailto)",
      linkRemove: "Remove link",
      linkBad: "Only http, https and mailto addresses are allowed.",
      imageFail: "The image could not be uploaded.",
      imageBad: "The image name is not valid.",
      imageOnly: "Only image files can be added.",
      chordMath: "Math: M inline, E display, C chemistry",
      chordTag: "LaTeX tag: T [latex], E [$], M [$$]",
      colorNames: ["Black", "Red", "Orange", "Green", "Blue", "Purple", "Gray"],
      sourceOn: "Editing HTML source",
    },
  };
  var COLORS = ["#000000", "#dc2626", "#ea580c", "#16a34a", "#2563eb", "#7c3aed", "#6b7280"];

  function pickLang(lang) {
    var l = String(lang || "").toLowerCase();
    if (l === "auto" || l === "") l = (navigator.language || "ko").toLowerCase();
    return l.indexOf("en") === 0 ? "en" : "ko";
  }

  // ----- sanitizer -------------------------------------------------------------------
  // Allowlist: b i u strong em sub sup br div p span(color, font-size) ul ol li
  // a(href http/https/mailto) img(src: media name) code pre table parts hr.

  var KEEP = {
    b: 1, i: 1, u: 1, strong: 1, em: 1, sub: 1, sup: 1, div: 1, p: 1, ul: 1, ol: 1, li: 1,
    code: 1, pre: 1, table: 1, thead: 1, tbody: 1, tfoot: 1, tr: 1, td: 1, th: 1,
  };
  var VOID = { br: 1, hr: 1 };
  var DROP = {
    script: 1, style: 1, iframe: 1, frame: 1, frameset: 1, object: 1, embed: 1, applet: 1,
    noscript: 1, template: 1, svg: 1, math: 1, head: 1, title: 1, meta: 1, link: 1, base: 1,
    form: 1, input: 1, button: 1, select: 1, option: 1, textarea: 1, audio: 1, video: 1,
    source: 1, track: 1, canvas: 1, map: 1, area: 1, dialog: 1, slot: 1, xmp: 1, plaintext: 1,
  };
  var AS_DIV = {
    h1: 1, h2: 1, h3: 1, h4: 1, h5: 1, h6: 1, blockquote: 1, section: 1, article: 1, header: 1,
    footer: 1, main: 1, aside: 1, figure: 1, figcaption: 1, address: 1, dl: 1, dt: 1, dd: 1,
    details: 1, summary: 1, nav: 1, center: 1,
  };
  var AS_TAG = { strike: "u", s: "u", del: "u", ins: "u", tt: "code", kbd: "code", samp: "code" };
  // Delimiter pairs of math pieces, as stored in a field.
  var MATH_PAIRS = {
    "\\(": "\\)", "\\[": "\\]", $$: "$$", "[$]": "[/$]", "[$$]": "[/$$]", "[latex]": "[/latex]",
  };
  var MATH_RE =
    /\\\(([\s\S]*?)\\\)|\\\[([\s\S]*?)\\\]|\$\$([\s\S]*?)\$\$|\[\$\$\]([\s\S]*?)\[\/\$\$\]|\[\$\]([\s\S]*?)\[\/\$\]|\[latex\]([\s\S]*?)\[\/latex\]/g;
  var MATH_OPEN = ["\\(", "\\[", "$$", "[$$]", "[$]", "[latex]"];

  function escapeText(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/\u00a0/g, "&nbsp;");
  }
  function escapeAttr(s) {
    return s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function safeHref(value) {
    var v = String(value || "").replace(/[\u0000-\u001f\u007f-\u009f\u200b]/g, "").trim();
    if (!/^(https?:|mailto:)/i.test(v) || v.length > 2000) return null;
    return v.replace(/\s/g, "%20");
  }

  // The media name of an img src: a bare name, or the /media/ display form of one.
  function mediaName(src) {
    var s = String(src || "").trim();
    if (s.indexOf(MEDIA_PREFIX) === 0) s = s.slice(MEDIA_PREFIX.length);
    if (!s || s.length > 255 || s.charAt(0) === ".") return null;
    if (/[\/\\:?#"'<>\u0000-\u001f\u007f]/.test(s)) return null;
    return s;
  }

  function safeColor(v) {
    v = String(v || "").trim().toLowerCase();
    if (/^#[0-9a-f]{3,8}$/.test(v)) return v;
    if (/^rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}\s*(,\s*[\d.]+\s*)?\)$/.test(v)) return v;
    if (/^[a-z]{3,20}$/.test(v) && v !== "inherit" && v !== "initial" && v !== "unset") return v;
    return null;
  }
  function safeSize(v) {
    v = String(v || "").trim().toLowerCase();
    var m = /^(\d{1,3}(?:\.\d{1,2})?)(px|pt|em|rem|%)$/.exec(v);
    if (m) {
      var n = parseFloat(m[1]);
      var max = { px: 96, pt: 72, em: 6, rem: 6, "%": 400 }[m[2]];
      var min = { px: 8, pt: 6, em: 0.5, rem: 0.5, "%": 50 }[m[2]];
      return n >= min && n <= max ? m[1] + m[2] : null;
    }
    if (/^(x-small|small|medium|large|x-large|xx-large)$/.test(v)) return v;
    return null;
  }
  function parseStyle(text) {
    var out = {};
    String(text || "").split(";").forEach(function (part) {
      var i = part.indexOf(":");
      if (i < 0) return;
      out[part.slice(0, i).trim().toLowerCase()] = part.slice(i + 1).trim();
    });
    return out;
  }

  function parseInert(html) {
    var doc = new DOMParser().parseFromString("<!doctype html><html><body>" + html, "text/html");
    return doc.body;
  }

  function mathText(el) {
    var open = el.getAttribute("data-open") || "";
    if (!Object.prototype.hasOwnProperty.call(MATH_PAIRS, open)) return null;
    return open + (el.getAttribute("data-src") || "") + MATH_PAIRS[open];
  }

  function walkChildren(node, ctx, out) {
    for (var c = node.firstChild; c; c = c.nextSibling) {
      if (c.nodeType === 3) out.push(escapeText(c.data.replace(/\u200b/g, "")));
      else if (c.nodeType === 1) walkElement(c, ctx, out);
    }
  }

  function walkElement(el, ctx, out) {
    if (el.namespaceURI !== XHTML) return;
    var tag = el.localName;
    if (DROP[tag]) return;
    if (ctx.editor && tag === "span" && el.classList.contains("sr-math")) {
      var text = mathText(el);
      if (text !== null) out.push(escapeText(text));
      return;
    }
    if (AS_TAG[tag]) tag = AS_TAG[tag];
    if (AS_DIV[tag]) tag = "div";
    if (tag === "br" || tag === "hr") {
      out.push("<" + tag + ">");
      return;
    }
    if (tag === "img") {
      var name = mediaName(el.getAttribute("src"));
      if (!name) return;
      var alt = (el.getAttribute("alt") || "").slice(0, 200);
      var src = ctx.live ? MEDIA_PREFIX + name : name;
      out.push('<img src="' + escapeAttr(src) + '"' + (alt ? ' alt="' + escapeAttr(alt) + '"' : "") + ">");
      return;
    }
    if (tag === "a") {
      var href = safeHref(el.getAttribute("href"));
      if (!href) return walkChildren(el, ctx, out);
      out.push('<a href="' + escapeAttr(href) + '">');
      walkChildren(el, ctx, out);
      out.push("</a>");
      return;
    }
    if (tag === "span" || tag === "font") {
      var st = parseStyle(el.getAttribute("style") || el.getAttribute("data-sr-style"));
      var color = safeColor(tag === "font" ? el.getAttribute("color") || st.color : st.color);
      var size = tag === "span" ? safeSize(st["font-size"]) : null;
      var wraps = [];
      if (tag === "span") {
        if (/^(bold|[6-9]00)$/.test(st["font-weight"] || "")) wraps.push("b");
        if ((st["font-style"] || "") === "italic") wraps.push("i");
        if (/underline/.test(st["text-decoration"] || st["text-decoration-line"] || "")) wraps.push("u");
      }
      var css = [];
      if (color) css.push("color: " + color);
      if (size) css.push("font-size: " + size);
      wraps.forEach(function (w) { out.push("<" + w + ">"); });
      // Live HTML goes through innerHTML or insertHTML, where the CSP drops a style attribute.
      if (css.length) out.push("<span " + (ctx.live ? "data-sr-style" : "style") + '="' + css.join("; ") + '">');
      walkChildren(el, ctx, out);
      if (css.length) out.push("</span>");
      wraps.reverse().forEach(function (w) { out.push("</" + w + ">"); });
      return;
    }
    if (KEEP[tag]) {
      var attrs = "";
      if (tag === "td" || tag === "th") {
        ["colspan", "rowspan"].forEach(function (a) {
          var v = el.getAttribute(a);
          if (v && /^\d{1,2}$/.test(v)) attrs += " " + a + '="' + v + '"';
        });
      }
      out.push("<" + tag + attrs + ">");
      walkChildren(el, ctx, out);
      out.push("</" + tag + ">");
      return;
    }
    walkChildren(el, ctx, out); // unknown tag: keep the text, drop the tag
  }

  /* Clean field HTML with the allowlist. Options: editor (accept the editor's own math
   * pieces), live (write img src in the /media/ display form). Idempotent. */
  function sanitize(html, options) {
    var ctx = { editor: !!(options && options.editor), live: !!(options && options.live) };
    var out = [];
    walkChildren(parseInert(String(html == null ? "" : html)), ctx, out);
    var result = out.join("");
    if (/^(\s|<br>|<div>(<br>)?<\/div>)*$/.test(result)) return "";
    return result;
  }

  function decodeEntities(html) {
    return parseInert(html).textContent;
  }

  // ----- math ------------------------------------------------------------------------

  function renderMath(el, open, src, close) {
    var raw = open + src + close;
    var M = window.SrMath;
    var text = raw;
    el.textContent = "";
    if (src.trim() === "") {
      el.textContent = el.getAttribute("data-empty-text") || "\u2026";
      el.classList.add("sr-math-empty");
      return;
    }
    el.classList.remove("sr-math-empty");
    if (M && typeof M.toDelimiters === "function") {
      try {
        text = decodeEntities(M.toDelimiters(escapeText(raw)));
      } catch (e) {
        text = raw;
      }
    }
    el.textContent = text;
    if (M && typeof M.render === "function") {
      try {
        M.render(el);
      } catch (e) {
        el.textContent = raw;
      }
    }
  }

  function makeMathPiece(doc, open, src, labels) {
    var el = doc.createElement("span");
    el.className = "sr-math";
    el.setAttribute("contenteditable", "false");
    el.setAttribute("tabindex", "0");
    el.setAttribute("role", "button");
    el.setAttribute("data-open", open);
    el.setAttribute("data-src", src);
    updateMathPiece(el, labels);
    return el;
  }
  function updateMathPiece(el, labels) {
    var open = el.getAttribute("data-open");
    var src = el.getAttribute("data-src") || "";
    var view = el.firstChild && el.firstChild.className === "sr-math-view" ? el.firstChild : null;
    if (!view) {
      el.textContent = "";
      view = el.ownerDocument.createElement("span");
      view.className = "sr-math-view";
      el.appendChild(view);
    }
    view.setAttribute("data-empty-text", labels.mathEmpty);
    renderMath(view, open, src, MATH_PAIRS[open]);
    el.setAttribute("aria-label", labels.mathPiece + ": " + (src.slice(0, 80) || labels.mathEmpty));
    el.classList.toggle("sr-math-display", open === "\\[" || open === "$$" || open === "[$$]");
  }

  /* Turn math delimiters in text nodes (outside code, pre and existing pieces) into pieces. */
  function mathify(root, labels) {
    var walker = root.ownerDocument.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
      acceptNode: function (n) {
        for (var p = n.parentNode; p && p !== root; p = p.parentNode) {
          if (p.nodeType === 1 && (p.classList.contains("sr-math") || /^(CODE|PRE)$/.test(p.nodeName))) {
            return NodeFilter.FILTER_REJECT;
          }
        }
        return MATH_OPEN.some(function (o) { return n.data.indexOf(o.charAt(0)) >= 0; })
          ? NodeFilter.FILTER_ACCEPT
          : NodeFilter.FILTER_REJECT;
      },
    });
    var nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(function (node) {
      var text = node.data;
      var frag = root.ownerDocument.createDocumentFragment();
      var last = 0;
      var m;
      MATH_RE.lastIndex = 0;
      while ((m = MATH_RE.exec(text))) {
        var which = [1, 2, 3, 4, 5, 6].filter(function (i) { return m[i] !== undefined; })[0];
        var open = ["\\(", "\\[", "$$", "[$$]", "[$]", "[latex]"][which - 1];
        if (m.index > last) frag.appendChild(root.ownerDocument.createTextNode(text.slice(last, m.index)));
        frag.appendChild(makeMathPiece(root.ownerDocument, open, m[which], labels));
        last = m.index + m[0].length;
      }
      if (last === 0) return;
      if (last < text.length) frag.appendChild(root.ownerDocument.createTextNode(text.slice(last)));
      node.parentNode.replaceChild(frag, node);
    });
    // A caret needs a text position next to a non-editable piece.
    var pieces = root.querySelectorAll(".sr-math");
    Array.prototype.forEach.call(pieces, function (p) {
      var prev = p.previousSibling;
      var next = p.nextSibling;
      if (!prev || prev.nodeType !== 3) p.parentNode.insertBefore(root.ownerDocument.createTextNode(ZWSP), p);
      if (!next || next.nodeType !== 3) p.parentNode.insertBefore(root.ownerDocument.createTextNode(ZWSP), next);
    });
  }

  // The style attribute written by HTML parsing is blocked by the CSP; CSSOM is not.
  function applyStyles(root) {
    Array.prototype.forEach.call(root.querySelectorAll("[style], [data-sr-style]"), function (el) {
      var text = el.getAttribute("data-sr-style") || el.getAttribute("style");
      el.removeAttribute("data-sr-style");
      el.style.cssText = text;
    });
  }

  // ----- keys ------------------------------------------------------------------------

  // The letter of a key event: the typed letter, else the physical key (Korean IME gives a Hangul key).
  function letterOf(e) {
    var k = e.key;
    if (k && k.length === 1 && /[a-zA-Z]/.test(k)) return k.toLowerCase();
    var m = /^Key([A-Z])$/.exec(e.code || "");
    return m ? m[1].toLowerCase() : "";
  }
  function isEqualKey(e) {
    return e.code === "Equal" || e.key === "=" || e.key === "+";
  }
  function isModifierOnly(e) {
    return e.key === "Control" || e.key === "Shift" || e.key === "Alt" || e.key === "Meta";
  }

  // ----- editor ----------------------------------------------------------------------

  var toolbarWaiting = [];
  var assetBase = (function () {
    var s = document.currentScript;
    return s && s.src ? s.src.replace(/[^\/]*$/, "") : "/static/editor/";
  })();

  function loadAsset(tag, attrs) {
    var el = document.createElement(tag);
    Object.keys(attrs).forEach(function (k) { el.setAttribute(k, attrs[k]); });
    document.head.appendChild(el);
    return el;
  }
  function ensureAssets() {
    if (!document.querySelector('link[data-sr-editor-css], link[href$="editor/editor.css"], link[href$="editor.css"]')) {
      loadAsset("link", { rel: "stylesheet", href: assetBase + "editor.css", "data-sr-editor-css": "1" });
    }
    if (!window.SrEditorToolbar && !document.querySelector("script[data-sr-editor-toolbar]")) {
      var s = loadAsset("script", { src: assetBase + "toolbar.js", "data-sr-editor-toolbar": "1" });
      s.addEventListener("load", function () {
        var list = toolbarWaiting.splice(0);
        list.forEach(function (fn) { fn(); });
      });
    }
  }

  function create(container, options) {
    var opt = options || {};
    var lang = pickLang(opt.lang);
    var L = STRINGS[lang];
    var kind = opt.kind === "cloze" ? "cloze" : "standard";
    var destroyed = false;
    var composing = false;
    var chord = null;
    var chordTimer = 0;
    var changeTimer = 0;
    var lastEmitted = null;
    var baseline = "";
    var savedRange = null;
    var popup = null;
    var dragFromInside = false;
    var plainNext = false;
    var sourceMode = false;
    var toolbar = null;

    ensureAssets();

    var root = document.createElement("div");
    root.className = "sr-ed sr-ed-" + kind;
    root.setAttribute("data-lang", lang);
    var toolbarHost = document.createElement("div");
    toolbarHost.className = "sr-ed-toolbar-host";
    var body = document.createElement("div");
    body.className = "sr-ed-body";
    var field = document.createElement("div");
    field.className = "sr-ed-field";
    field.setAttribute("contenteditable", "true");
    field.setAttribute("role", "textbox");
    field.setAttribute("aria-multiline", "true");
    field.setAttribute("aria-label", opt.label || L.field);
    field.setAttribute("spellcheck", "true");
    field.setAttribute("data-placeholder", opt.placeholder || "");
    var source = document.createElement("textarea");
    source.className = "sr-ed-source";
    source.hidden = true;
    source.setAttribute("spellcheck", "false");
    source.setAttribute("aria-label", (opt.label || L.field) + " - HTML");
    var status = document.createElement("div");
    status.className = "sr-ed-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    body.appendChild(field);
    body.appendChild(source);
    root.appendChild(toolbarHost);
    root.appendChild(body);
    root.appendChild(status);
    container.appendChild(root);

    // ----- state helpers

    function say(text) {
      status.textContent = text || "";
    }
    function updateEmpty() {
      var empty =
        field.textContent.replace(/\u200b/g, "") === "" && !field.querySelector("img, .sr-math, hr, table, li");
      field.classList.toggle("sr-ed-empty", empty);
    }
    function getHTML() {
      if (sourceMode) return sanitize(source.value, { editor: false });
      return sanitize(field.innerHTML, { editor: true });
    }
    function setHTMLRaw(html) {
      field.innerHTML = sanitize(html, { live: true });
      applyStyles(field);
      mathify(field, L);
      updateEmpty();
    }
    function emit(force) {
      if (destroyed) return;
      var html = getHTML();
      if (!force && html === lastEmitted) return;
      lastEmitted = html;
      if (typeof opt.onChange === "function") opt.onChange(html);
    }
    function schedule() {
      updateEmpty();
      if (composing) return;
      clearTimeout(changeTimer);
      changeTimer = setTimeout(function () {
        if (!composing) emit(false);
      }, CHANGE_DELAY_MS);
    }

    // ----- selection

    function insideField(node) {
      return !!node && field.contains(node.nodeType === 1 ? node : node.parentNode);
    }
    function onSelectionChange() {
      var sel = window.getSelection();
      if (sel && sel.rangeCount && insideField(sel.anchorNode)) {
        savedRange = sel.getRangeAt(0).cloneRange();
        if (toolbar) toolbar.update(stateNow());
      }
    }
    document.addEventListener("selectionchange", onSelectionChange);
    function currentRange() {
      var cur = window.getSelection();
      if (cur && cur.rangeCount && insideField(cur.anchorNode)) return cur.getRangeAt(0).cloneRange();
      return savedRange ? savedRange.cloneRange() : null;
    }
    function restoreSelection() {
      var cur = window.getSelection();
      if (document.activeElement === field && cur.rangeCount && insideField(cur.anchorNode)) return;
      field.focus();
      if (!savedRange) return;
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(savedRange);
    }
    function placeCaret(node, offset) {
      var r = document.createRange();
      r.setStart(node, offset);
      r.collapse(true);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(r);
      savedRange = r.cloneRange();
    }
    function placeAfter(piece) {
      var next = piece.nextSibling;
      if (next && next.nodeType === 3) {
        placeCaret(next, next.data.charAt(0) === ZWSP ? 1 : 0);
      } else {
        var t = document.createTextNode(ZWSP);
        piece.parentNode.insertBefore(t, next);
        placeCaret(t, 1);
      }
    }

    function exec(cmd, arg) {
      if (sourceMode) return false;
      restoreSelection();
      try {
        document.execCommand("styleWithCSS", false, false);
      } catch (e) { /* not supported: ignore */ }
      var ok = document.execCommand(cmd, false, arg);
      schedule();
      if (toolbar) toolbar.update(stateNow());
      return ok;
    }
    function insertHTMLAtCaret(html) {
      restoreSelection();
      document.execCommand("insertHTML", false, html);
      applyStyles(field);
      schedule();
    }
    function stateNow() {
      var st = { source: sourceMode };
      var cur = window.getSelection();
      var here = !sourceMode && cur && cur.rangeCount && insideField(cur.anchorNode);
      ["bold", "italic", "underline", "superscript", "subscript", "insertUnorderedList", "insertOrderedList"].forEach(function (c) {
        try {
          st[c] = here && document.queryCommandState(c);
        } catch (e) {
          st[c] = false;
        }
      });
      return st;
    }

    // ----- popups

    function closePopup(refocus) {
      if (!popup) return;
      popup.el.remove();
      popup = null;
      if (refocus !== false && !sourceMode) restoreSelection();
    }
    function placePopup(el, anchor) {
      var base = root.getBoundingClientRect();
      var rect = anchor.getBoundingClientRect();
      el.style.left = Math.max(0, Math.min(rect.left - base.left, base.width - 320)) + "px";
      el.style.top = rect.bottom - base.top + 4 + "px";
    }
    function makeButton(label, cls, onClick) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "sr-ed-btn " + cls;
      b.textContent = label;
      b.addEventListener("click", onClick);
      return b;
    }

    function openMathPopup(piece, isNew) {
      closePopup(false);
      var el = document.createElement("div");
      el.className = "sr-ed-pop sr-ed-mathpop";
      el.setAttribute("role", "dialog");
      el.setAttribute("aria-label", L.mathTitle);
      var input = document.createElement("textarea");
      input.className = "sr-ed-math-input";
      input.rows = 2;
      input.setAttribute("aria-label", L.mathTitle);
      input.setAttribute("spellcheck", "false");
      input.value = piece.getAttribute("data-src") || "";
      var previewLabel = document.createElement("div");
      previewLabel.className = "sr-ed-pop-label";
      previewLabel.textContent = L.mathPreview;
      var preview = document.createElement("div");
      preview.className = "sr-ed-math-preview";
      preview.setAttribute("aria-live", "polite");
      var hint = document.createElement("div");
      hint.className = "sr-ed-pop-hint";
      hint.textContent = L.mathHint;
      var row = document.createElement("div");
      row.className = "sr-ed-pop-row";
      var open = piece.getAttribute("data-open");

      function refresh() {
        preview.setAttribute("data-empty-text", L.mathEmpty);
        renderMath(preview, open, input.value, MATH_PAIRS[open]);
      }
      function commit() {
        if (input.value.trim() === "") {
          del();
          return;
        }
        piece.setAttribute("data-src", input.value);
        updateMathPiece(piece, L);
        closePopup(false);
        placeAfter(piece);
        field.focus();
        schedule();
      }
      function cancel() {
        var blank = piece.getAttribute("data-src") === "" || piece.getAttribute("data-src") === "\\ce{}";
        if (isNew && blank) piece.remove();
        closePopup(false);
        field.focus();
        schedule();
      }
      function del() {
        var after = piece.nextSibling;
        piece.remove();
        closePopup(false);
        field.focus();
        if (after && after.nodeType === 3) placeCaret(after, 0);
        schedule();
      }
      input.addEventListener("input", refresh);
      input.addEventListener("keydown", function (e) {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          commit();
        } else if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          cancel();
        }
      });
      row.appendChild(makeButton(L.remove, "sr-ed-btn-danger", del));
      row.appendChild(makeButton(L.cancel, "", cancel));
      row.appendChild(makeButton(L.ok, "sr-ed-btn-primary", commit));
      el.appendChild(input);
      el.appendChild(previewLabel);
      el.appendChild(preview);
      el.appendChild(hint);
      el.appendChild(row);
      root.appendChild(el);
      placePopup(el, piece);
      popup = { el: el, kind: "math" };
      refresh();
      input.focus();
      if (isNew && /\{\}$/.test(input.value)) input.setSelectionRange(input.value.length - 1, input.value.length - 1);
      else input.setSelectionRange(input.value.length, input.value.length);
    }

    function insertMath(open, initial) {
      if (sourceMode) return;
      restoreSelection();
      var sel = window.getSelection();
      var picked = sel && sel.rangeCount && !sel.isCollapsed ? sel.toString() : "";
      var src = picked || initial || "";
      var shell =
        '<span class="sr-math" contenteditable="false" tabindex="0" role="button" data-sr-new="1" data-open="' +
        escapeAttr(open) + '" data-src="' + escapeAttr(src) + '">\u2026</span>';
      document.execCommand("insertHTML", false, shell);
      var target = field.querySelector("[data-sr-new]");
      if (!target) return;
      target.removeAttribute("data-sr-new");
      updateMathPiece(target, L);
      mathify(field, L); // adds the caret anchors around the piece
      schedule();
      openMathPopup(target, true);
    }

    function openLinkPopup() {
      if (sourceMode) return;
      var range = currentRange();
      var anchorEl = range ? range.getBoundingClientRect() : field.getBoundingClientRect();
      closePopup(false);
      var el = document.createElement("div");
      el.className = "sr-ed-pop sr-ed-linkpop";
      el.setAttribute("role", "dialog");
      el.setAttribute("aria-label", L.linkTitle);
      var input = document.createElement("input");
      input.type = "text";
      input.className = "sr-ed-link-input";
      input.setAttribute("aria-label", L.linkUrl);
      input.placeholder = "https://";
      var existing = range && range.commonAncestorContainer ? closestTag(range.commonAncestorContainer, "A") : null;
      if (existing) input.value = existing.getAttribute("href") || "";
      var msg = document.createElement("div");
      msg.className = "sr-ed-pop-hint";
      msg.setAttribute("role", "alert");
      var row = document.createElement("div");
      row.className = "sr-ed-pop-row";
      function apply() {
        var raw = input.value.trim();
        if (raw && !/^[a-z][a-z0-9+.\-]*:/i.test(raw)) raw = /^[^\s@]+@[^\s@]+$/.test(raw) ? "mailto:" + raw : "https://" + raw;
        var href = safeHref(raw);
        if (!href) {
          msg.textContent = L.linkBad;
          input.focus();
          return;
        }
        closePopup(false);
        field.focus();
        var sel = window.getSelection();
        if (range) {
          sel.removeAllRanges();
          sel.addRange(range);
          savedRange = range.cloneRange();
        }
        if (sel.isCollapsed) insertHTMLAtCaret('<a href="' + escapeAttr(href) + '">' + escapeText(href) + "</a>");
        else exec("createLink", href);
      }
      function unlink() {
        closePopup(false);
        field.focus();
        if (range) {
          window.getSelection().removeAllRanges();
          window.getSelection().addRange(range);
        }
        exec("unlink");
      }
      input.addEventListener("keydown", function (e) {
        if (e.isComposing || e.keyCode === 229) return;
        if (e.key === "Enter") {
          e.preventDefault();
          apply();
        } else if (e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          closePopup(true);
        }
      });
      row.appendChild(makeButton(L.linkRemove, "sr-ed-btn-danger", unlink));
      row.appendChild(makeButton(L.cancel, "", function () { closePopup(true); }));
      row.appendChild(makeButton(L.ok, "sr-ed-btn-primary", apply));
      el.appendChild(input);
      el.appendChild(msg);
      el.appendChild(row);
      root.appendChild(el);
      placePopup(el, { getBoundingClientRect: function () { return anchorEl; } });
      popup = { el: el, kind: "link" };
      input.focus();
    }
    function closestTag(node, name) {
      for (var n = node; n && n !== field; n = n.parentNode) if (n.nodeName === name) return n;
      return null;
    }

    // ----- images

    function insertImageName(name) {
      var clean = mediaName(name);
      if (!clean) {
        say(L.imageBad);
        return;
      }
      insertHTMLAtCaret('<img src="' + escapeAttr(MEDIA_PREFIX + clean) + '">');
    }
    function uploadImages(files) {
      var images = Array.prototype.filter.call(files, function (f) { return /^image\//.test(f.type); });
      if (!images.length) {
        say(L.imageOnly);
        return;
      }
      if (typeof opt.onUploadImage !== "function") return;
      var range = currentRange();
      images.reduce(function (chain, file) {
        return chain.then(function () {
          return Promise.resolve(opt.onUploadImage(file)).then(function (res) {
            if (destroyed) return;
            if (range) {
              var sel = window.getSelection();
              field.focus();
              sel.removeAllRanges();
              sel.addRange(range);
            }
            insertImageName(res && res.name);
            savedRange = window.getSelection().rangeCount ? window.getSelection().getRangeAt(0).cloneRange() : null;
            range = savedRange ? savedRange.cloneRange() : null;
          });
        });
      }, Promise.resolve()).catch(function () {
        say(L.imageFail);
      });
    }
    function pickImageFile() {
      var input = document.createElement("input");
      input.type = "file";
      input.accept = "image/png,image/jpeg,image/gif,image/webp";
      input.addEventListener("change", function () {
        if (input.files && input.files.length) uploadImages(input.files);
      });
      input.click();
    }

    // ----- cloze

    function nextClozeNumber(same) {
      var max = 0;
      var re = /\{\{c(\d+)::/g;
      var m;
      var html = getHTML();
      while ((m = re.exec(html))) max = Math.max(max, parseInt(m[1], 10));
      return same ? Math.max(max, 1) : max + 1;
    }
    function makeCloze(same) {
      if (kind !== "cloze" || sourceMode) return;
      restoreSelection();
      var n = nextClozeNumber(same);
      var sel = window.getSelection();
      var open = "{{c" + n + "::";
      if (!sel.rangeCount || sel.isCollapsed) {
        document.execCommand("insertText", false, open + "}}");
        if (sel.modify) {
          sel.modify("move", "backward", "character");
          sel.modify("move", "backward", "character");
        }
      } else {
        var r = sel.getRangeAt(0).cloneRange();
        var end = r.cloneRange();
        end.collapse(false);
        sel.removeAllRanges();
        sel.addRange(end);
        document.execCommand("insertText", false, "}}");
        var start = r.cloneRange();
        start.collapse(true);
        sel.removeAllRanges();
        sel.addRange(start);
        document.execCommand("insertText", false, open);
      }
      schedule();
    }

    // ----- source view

    function setSource(on) {
      if (on === sourceMode) return;
      closePopup(false);
      if (on) {
        source.value = getHTML();
        sourceMode = true;
        field.hidden = true;
        source.hidden = false;
        root.classList.add("sr-ed-source-on");
        source.focus();
        say(L.sourceOn);
      } else {
        var clean = sanitize(source.value, { live: true });
        sourceMode = false;
        source.hidden = true;
        field.hidden = false;
        root.classList.remove("sr-ed-source-on");
        setHTMLRaw(clean);
        field.focus();
        say("");
        schedule();
      }
      if (toolbar) toolbar.update(stateNow());
    }
    source.addEventListener("input", function () {
      clearTimeout(changeTimer);
      changeTimer = setTimeout(function () { emit(false); }, CHANGE_DELAY_MS);
    });

    // ----- toolbar actions

    function showChord(kindName) {
      chord = kindName;
      say(kindName === "math" ? L.chordMath : L.chordTag);
      clearTimeout(chordTimer);
      chordTimer = setTimeout(endChord, CHORD_MS);
    }
    function endChord() {
      chord = null;
      clearTimeout(chordTimer);
      if (!sourceMode) say("");
    }
    function insertTag(open) {
      insertMath(open, "");
    }

    var actions = {
      bold: function () { exec("bold"); },
      italic: function () { exec("italic"); },
      underline: function () { exec("underline"); },
      superscript: function () { exec("superscript"); },
      subscript: function () { exec("subscript"); },
      color: function (value) { if (safeColor(value)) exec("foreColor", value); },
      removeFormat: function () { exec("removeFormat"); },
      ul: function () { exec("insertUnorderedList"); },
      ol: function () { exec("insertOrderedList"); },
      link: openLinkPopup,
      image: pickImageFile,
      source: function () { setSource(!sourceMode); },
      cloze: function () { makeCloze(false); },
      clozeSame: function () { makeCloze(true); },
      mathInline: function () { insertMath("\\(", ""); },
      mathDisplay: function () { insertMath("\\[", ""); },
      mathChem: function () { insertMath("\\(", "\\ce{}"); },
      mathTag: function () { insertTag("[latex]"); },
    };

    function attachToolbar() {
      if (destroyed || toolbar || !window.SrEditorToolbar) return;
      toolbar = window.SrEditorToolbar.build({
        strings: L,
        colors: COLORS,
        kind: kind,
        canUpload: typeof opt.onUploadImage === "function",
        actions: actions,
        label: L.toolbar,
      });
      toolbarHost.appendChild(toolbar.el);
      toolbar.update(stateNow());
    }
    if (window.SrEditorToolbar) attachToolbar();
    else toolbarWaiting.push(attachToolbar);

    // ----- events

    function onKeydown(e) {
      if (e.isComposing || e.keyCode === 229) return;
      var mod = e.ctrlKey || e.metaKey;
      var letter = letterOf(e);
      if (chord) {
        if (isModifierOnly(e)) return;
        var current = chord;
        endChord();
        var map = current === "math"
          ? { m: ["\\(", ""], e: ["\\[", ""], c: ["\\(", "\\ce{}"] }
          : { t: ["[latex]", ""], e: ["[$]", ""], m: ["[$$]", ""] };
        if (map[letter]) {
          e.preventDefault();
          insertMath(map[letter][0], map[letter][1]);
        }
        return;
      }
      if (!mod || e.altKey && !(e.shiftKey && letter === "c")) return;
      var done = true;
      if (e.shiftKey && letter === "c") {
        if (kind === "cloze") makeCloze(e.altKey);
      } else if (e.altKey) {
        done = false;
      } else if (e.shiftKey && letter === "x") actions.source();
      else if (e.shiftKey && letter === "l") openLinkPopup();
      else if (e.shiftKey && isEqualKey(e)) actions.superscript();
      else if (!e.shiftKey && isEqualKey(e)) actions.subscript();
      else if (e.shiftKey) {
        plainNext = letter === "v";
        done = false;
      }
      else if (letter === "b") actions.bold();
      else if (letter === "i") actions.italic();
      else if (letter === "u") actions.underline();
      else if (letter === "r") actions.removeFormat();
      else if (letter === "m") showChord("math");
      else if (letter === "t") showChord("tag");
      else done = false;
      if (done) e.preventDefault();
    }
    field.addEventListener("keydown", onKeydown);
    root.addEventListener("keydown", function (e) {
      // Ctrl+Shift+X also works inside the source box and the popups.
      if (e.target === field || e.isComposing) return;
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && !e.altKey && letterOf(e) === "x") {
        e.preventDefault();
        actions.source();
      } else if (e.key === "Escape" && popup) {
        closePopup(true);
      }
    });

    field.addEventListener("input", schedule);
    field.addEventListener("compositionstart", function () { composing = true; });
    field.addEventListener("compositionend", function () {
      composing = false;
      schedule();
    });
    field.addEventListener("blur", function () {
      if (composing || popup) return;
      mathify(field, L);
      clearTimeout(changeTimer);
      emit(false);
    });
    field.addEventListener("focus", function () {
      try {
        document.execCommand("styleWithCSS", false, false);
      } catch (e) { /* ignore */ }
    });

    field.addEventListener("click", function (e) {
      var piece = e.target.closest ? e.target.closest(".sr-math") : null;
      if (piece && field.contains(piece)) {
        e.preventDefault();
        openMathPopup(piece, false);
      }
    });
    field.addEventListener("keydown", function (e) {
      var piece = e.target.closest ? e.target.closest(".sr-math") : null;
      if (piece && (e.key === "Enter" || e.key === " " || e.key === "F2")) {
        e.preventDefault();
        openMathPopup(piece, false);
      }
    });

    field.addEventListener("paste", function (e) {
      var cd = e.clipboardData;
      if (!cd) return;
      var files = Array.prototype.filter.call(cd.files || [], function (f) { return /^image\//.test(f.type); });
      e.preventDefault();
      if (files.length) {
        uploadImages(files);
        return;
      }
      var html = plainNext ? "" : cd.getData("text/html");
      plainNext = false;
      if (html) {
        var clean = sanitize(html, { live: true });
        if (clean) insertHTMLAtCaret(clean);
        return;
      }
      var text = cd.getData("text/plain");
      if (text) {
        insertHTMLAtCaret(escapeText(text.replace(/\r\n?/g, "\n")).replace(/\n/g, "<br>"));
      }
    });
    field.addEventListener("dragstart", function () { dragFromInside = true; });
    field.addEventListener("dragend", function () { dragFromInside = false; });
    field.addEventListener("dragover", function (e) {
      if (!dragFromInside && e.dataTransfer && e.dataTransfer.types && e.dataTransfer.types.indexOf("Files") >= 0) {
        e.preventDefault();
      }
    });
    field.addEventListener("drop", function (e) {
      var dt = e.dataTransfer;
      if (!dt || dragFromInside) {
        dragFromInside = false;
        setTimeout(function () {
          field.innerHTML = sanitize(field.innerHTML, { editor: true, live: true });
          applyStyles(field);
          mathify(field, L);
          schedule();
        }, 0);
        return;
      }
      e.preventDefault();
      var caret = null;
      if (document.caretRangeFromPoint) caret = document.caretRangeFromPoint(e.clientX, e.clientY);
      else if (document.caretPositionFromPoint) {
        var pos = document.caretPositionFromPoint(e.clientX, e.clientY);
        if (pos) {
          caret = document.createRange();
          caret.setStart(pos.offsetNode, pos.offset);
        }
      }
      if (caret && insideField(caret.startContainer)) {
        var sel = window.getSelection();
        field.focus();
        sel.removeAllRanges();
        sel.addRange(caret);
        savedRange = caret.cloneRange();
      }
      if (dt.files && dt.files.length) {
        uploadImages(dt.files);
        return;
      }
      var html = dt.getData("text/html");
      if (html) insertHTMLAtCaret(sanitize(html, { live: true }));
      else if (dt.getData("text/plain")) {
        insertHTMLAtCaret(escapeText(dt.getData("text/plain")).replace(/\n/g, "<br>"));
      }
    });
    // A link is opened by the app, never by a click inside the editor.
    field.addEventListener("click", function (e) {
      if (e.target.closest && e.target.closest("a")) e.preventDefault();
    });

    // ----- initial content and the public object

    setHTMLRaw(opt.html || "");
    baseline = getHTML();
    lastEmitted = baseline;

    return {
      getHTML: getHTML,
      setHTML: function (html) {
        closePopup(false);
        if (sourceMode) {
          source.value = sanitize(html, { live: false });
        }
        setHTMLRaw(html);
        baseline = getHTML();
        lastEmitted = baseline;
      },
      focus: function () {
        if (sourceMode) source.focus();
        else field.focus();
      },
      destroy: function () {
        destroyed = true;
        clearTimeout(changeTimer);
        clearTimeout(chordTimer);
        document.removeEventListener("selectionchange", onSelectionChange);
        root.remove();
      },
      isDirty: function () {
        return getHTML() !== baseline;
      },
      markClean: function () {
        baseline = getHTML();
      },
    };
  }

  window.SrEditor = {
    create: create,
    sanitize: sanitize,
    strings: STRINGS,
    version: 1,
  };
})();
