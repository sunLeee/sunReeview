/* sunReeview study screen: deck list, study view, import dialog, settings.
 *
 * No framework and no build step. All text from the server (deck names, warnings) is put in
 * the page with textContent, never as HTML. Card HTML is only shown in a sandboxed iframe
 * (sandbox="allow-scripts", no allow-same-origin) whose address the server gave.
 */
"use strict";

(function () {
  var t = window.srI18n.t;
  var MAX_UPLOAD_MIB = 200;
  var MS_MAX = 3600000;
  var INTRO_ROWS = 8;
  var RATING_KEYS = ["study.again", "study.hard", "study.good", "study.easy"];
  var TIME_CAP_MS = 60000;      // one slow card adds at most a minute to the session time
  var DAYS_KEY = "sunreeview.days";
  var DAYS_KEEP = 400;
  var TOAST_MAX = 3;

  /* ---------- small helpers ---------- */

  function h(tag, props) {
    var el = document.createElement(tag);
    var entries = Object.entries(props || {});
    for (var i = 0; i < entries.length; i++) {
      var key = entries[i][0];
      var value = entries[i][1];
      if (value === null || value === undefined || value === false) { continue; }
      if (key === "class") { el.className = value; }
      else if (key.indexOf("on") === 0) { el.addEventListener(key.slice(2), value); }
      else { el.setAttribute(key, value === true ? "" : String(value)); }
    }
    for (var j = 2; j < arguments.length; j++) { appendKid(el, arguments[j]); }
    return el;
  }

  function appendKid(el, kid) {
    if (Array.isArray(kid)) { kid.forEach(function (k) { appendKid(el, k); }); }
    else if (kid !== null && kid !== undefined && kid !== false) { el.append(kid); }
  }

  function $(id) { return document.getElementById(id); }

  var numberFormats = {};
  function fmtNum(value) {
    var lang = window.srI18n.language();
    if (!numberFormats[lang]) { numberFormats[lang] = new Intl.NumberFormat(lang); }
    return numberFormats[lang].format(value);
  }

  // "10m" -> "10분". A label that is not number plus unit (or any English label) is kept.
  var SPAN_RE = /^([<>~]?)\s*(\d+(?:\.\d+)?)\s*(mo|s|m|h|d|y)$/;
  function formatSpan(label) {
    var text = String(label === null || label === undefined ? "" : label);
    var match = SPAN_RE.exec(text);
    return match ? match[1] + match[2] + t("unit." + match[3]) : text;
  }

  // Whole milliseconds as "1시간 5분", "3분 12초" or "40초".
  function formatDuration(ms) {
    var total = Math.max(0, Math.round(ms / 1000));
    var hours = Math.floor(total / 3600);
    var minutes = Math.floor((total % 3600) / 60);
    var seconds = total % 60;
    var parts = [];
    if (hours > 0) { parts.push(hours + t("unit.h")); }
    if (minutes > 0) { parts.push(minutes + t("unit.m")); }
    if (seconds > 0 || parts.length === 0) { parts.push(seconds + t("unit.s")); }
    return parts.slice(0, 2).join(" ");
  }

  function formatSize(bytes) {
    var one = new Intl.NumberFormat(window.srI18n.language(), { maximumFractionDigits: 1 });
    if (bytes < 1024) { return one.format(bytes) + " B"; }
    if (bytes < 1048576) { return one.format(bytes / 1024) + " KiB"; }
    return one.format(bytes / 1048576) + " MiB";
  }

  // Run fn after the new nodes have a computed style, so a CSS transition has a start value.
  function afterLayout(fn) {
    window.requestAnimationFrame(function () {
      void document.body.offsetWidth;
      fn();
    });
  }

  /* ---------- icons ---------- */

  // Line icons on a 24 grid, stroke 1.75. Each icon is a list of path strings.
  var SVG_NS = "http://www.w3.org/2000/svg";
  var ICONS = {
    "arrow-left": ["M19 12H5", "M12 19l-7-7 7-7"],
    check: ["M20 6L9 17l-5-5"],
    upload: ["M12 16V4", "M7 9l5-5 5 5", "M4 17v2a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-2"],
    cog: ["M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
      "M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"],
    x: ["M18 6L6 18", "M6 6l12 12"],
    alert: ["M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
      "M12 9v4", "M12 17h.01"],
    info: ["M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z", "M12 16v-4", "M12 8h.01"],
    play: ["M7 4.5l12 7.5-12 7.5z"],
    keyboard: ["M3 6h18a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1z",
      "M6 10h.01", "M10 10h.01", "M14 10h.01", "M18 10h.01", "M7 14h10"],
    star: ["M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"],
    flag: ["M5 21V4", "M5 4h12l-2 4 2 4H5"],
    undo: ["M9 14L4 9l5-5", "M4 9h10a6 6 0 0 1 0 12h-3"],
    more: ["M5 11a1 1 0 1 0 0 2 1 1 0 0 0 0-2z", "M12 11a1 1 0 1 0 0 2 1 1 0 0 0 0-2z",
      "M19 11a1 1 0 1 0 0 2 1 1 0 0 0 0-2z"],
    sun: ["M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z", "M12 2v2", "M12 20v2", "M4.9 4.9l1.4 1.4",
      "M17.7 17.7l1.4 1.4", "M2 12h2", "M20 12h2", "M4.9 19.1l1.4-1.4", "M17.7 6.3l1.4-1.4"]
  };

  function svgEl(tag, attrs) {
    var el = document.createElementNS(SVG_NS, tag);
    Object.keys(attrs).forEach(function (key) { el.setAttribute(key, attrs[key]); });
    return el;
  }

  function icon(name, extraClass) {
    var svg = svgEl("svg", {
      viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "1.75",
      "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true",
      focusable: "false", "class": "icon" + (name === "play" ? " icon-solid" : "") +
        (extraClass ? " " + extraClass : "")
    });
    (ICONS[name] || []).forEach(function (d) { svg.append(svgEl("path", { d: d })); });
    return svg;
  }

  // Every [data-icon] placeholder in the static page gets its icon once.
  function mountIcons() {
    document.querySelectorAll("[data-icon]").forEach(function (slot) {
      slot.append(icon(slot.getAttribute("data-icon")));
      slot.removeAttribute("data-icon");
    });
  }

  // The large sun of the empty state. Its colours come from the style sheet.
  function sunArt() {
    var svg = svgEl("svg", { viewBox: "0 0 96 96", "aria-hidden": "true", focusable: "false",
      "class": "sun-art" });
    svg.append(svgEl("circle", { cx: "48", cy: "48", r: "46", "class": "sun-halo" }));
    for (var i = 0; i < 12; i++) {
      var angle = i * Math.PI / 6;
      var cos = Math.cos(angle);
      var sin = Math.sin(angle);
      svg.append(svgEl("line", {
        x1: (48 + 27 * cos).toFixed(2), y1: (48 + 27 * sin).toFixed(2),
        x2: (48 + 35 * cos).toFixed(2), y2: (48 + 35 * sin).toFixed(2), "class": "sun-ray"
      }));
    }
    svg.append(svgEl("circle", { cx: "48", cy: "48", r: "17", "class": "sun-disc" }));
    return svg;
  }

  // A ring and a tick that draw themselves (the style sheet animates the strokes).
  function checkMark() {
    var svg = svgEl("svg", { viewBox: "0 0 52 52", "aria-hidden": "true", focusable: "false",
      "class": "check-mark" });
    svg.append(svgEl("circle", { cx: "26", cy: "26", r: "24", pathLength: "1", "class": "cm-ring" }));
    svg.append(svgEl("path", { d: "M15.5 27.5l7 7 14-15", pathLength: "1", "class": "cm-tick" }));
    return svg;
  }

  // Text with one {name} value in <strong>. The value goes in with textContent.
  function richText(key, vars, strongName) {
    var marker = "\u0001";
    var copy = Object.assign({}, vars);
    copy[strongName] = marker;
    var parts = t(key, copy).split(marker);
    if (parts.length < 2) { return parts[0]; }
    return [parts[0], h("strong", null, String(vars[strongName])), parts.slice(1).join(marker)];
  }

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }
  function storageSet(key, value) {
    try { window.localStorage.setItem(key, value); } catch (e) { /* private mode: ignore */ }
  }

  /* ---------- study streak (kept on this device) ---------- */

  function dayKey(date) {
    function pad(n) { return (n < 10 ? "0" : "") + n; }
    return date.getFullYear() + "-" + pad(date.getMonth() + 1) + "-" + pad(date.getDate());
  }

  function studyDays() {
    try {
      var list = JSON.parse(storageGet(DAYS_KEY) || "[]");
      return Array.isArray(list) ? list.filter(function (x) { return typeof x === "string"; }) : [];
    } catch (e) { return []; }
  }

  // Remember today as a day with a rated card. Only the last DAYS_KEEP days are kept.
  function recordStudyDay() {
    var today = dayKey(new Date());
    var days = studyDays();
    if (days.indexOf(today) < 0) {
      days.push(today);
      days.sort();
      storageSet(DAYS_KEY, JSON.stringify(days.slice(-DAYS_KEEP)));
    }
    renderStreak();
  }

  // Days in a row up to today. A streak that ran until yesterday still counts, so it is
  // not shown as lost before the first card of the day. This is the one place to replace
  // when the server starts to deliver the number.
  function streakCount() {
    var days = {};
    studyDays().forEach(function (key) { days[key] = true; });
    var date = new Date();
    if (!days[dayKey(date)]) { date.setDate(date.getDate() - 1); }
    var count = 0;
    while (days[dayKey(date)]) {
      count += 1;
      date.setDate(date.getDate() - 1);
    }
    return count;
  }

  // One chip node, built once and moved into the deck list and the study screen. It is not
  // part of the shared top bar, so that bar always stays on one line.
  var streakFull = h("span", { class: "streak-full" });
  var streakShort = h("span", { class: "streak-short", "aria-hidden": "true" });
  var streakChip = h("span", { class: "streak", id: "streak", hidden: true },
    icon("sun"), streakFull, streakShort);

  function renderStreak() {
    var count = streakCount();
    streakChip.hidden = count === 0;
    if (count === 0) { return; }
    streakChip.title = t("streak.title");
    streakFull.textContent = t("streak.label", { n: fmtNum(count) });
    streakShort.textContent = fmtNum(count);
  }

  /* ---------- API ---------- */

  function ApiError(status, body) {
    this.status = status;
    this.code = (body && body.error) || "internal_error";
    this.serverMessage = (body && body.message) || "";
    this.detail = (body && body.detail) || null;
  }

  function request(method, url, options) {
    var init = { method: method, headers: {}, credentials: "same-origin" };
    if (options && options.json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.json);
    }
    if (options && options.file) {
      init.headers["Content-Type"] = "application/octet-stream";
      init.body = options.file;
    }
    return fetch(url, init).then(function (response) {
      return response.text().then(function (text) {
        var body = null;
        try { body = text ? JSON.parse(text) : null; } catch (e) { body = null; }
        if (!response.ok) { throw new ApiError(response.status, body); }
        return body;
      });
    }, function () {
      throw new ApiError(0, { error: "network" });
    });
  }

  function errorText(error, fallbackKey) {
    if (error instanceof ApiError) {
      if (error.code === "network") { return t("err.network"); }
      if (window.srI18n.has("err." + error.code)) { return t("err." + error.code); }
    }
    return t(fallbackKey || "err.generic");
  }

  // Strings of the study-screen additions (live region, extend, edit, copy, delete). They are
  // kept here, not in i18n.js, so this file stands alone; tl() falls back to t() for any
  // other key.
  var LOCAL_TEXT = {
    en: {
      "live.answer": "Answer shown",
      "live.card": "Card {n}",
      "done.extendNew": "Study {n} more new cards",
      "done.extendReview": "Study {n} more reviews",
      "toast.extended": "More cards were added for today.",
      "err.extendMissing": "This version cannot add more cards for today yet.",
      "edit.title": "Edit note",
      "edit.save": "Save",
      "edit.saved": "The note was saved.",
      "edit.noEditor": "The note editor could not be loaded.",
      "copy.done": "A copy of the note was added.",
      "delete.title": "Delete this note?",
      "delete.body": "The note and all its cards are removed from your decks.",
      "delete.ok": "Delete",
      "delete.done": "The note was deleted."
    },
    ko: {
      "live.answer": "정답이 표시되었습니다",
      "live.card": "카드 {n}",
      "done.extendNew": "새 카드 {n}장 더 공부하기",
      "done.extendReview": "복습 {n}장 더 하기",
      "toast.extended": "오늘 공부할 카드를 늘렸습니다.",
      "err.extendMissing": "이 버전은 아직 오늘 공부할 카드를 늘릴 수 없습니다.",
      "edit.title": "노트 편집",
      "edit.save": "저장",
      "edit.saved": "노트를 저장했습니다.",
      "edit.noEditor": "노트 편집기를 불러오지 못했습니다.",
      "copy.done": "노트 복사본을 추가했습니다.",
      "delete.title": "이 노트를 삭제할까요?",
      "delete.body": "노트와 그 카드가 모두 덱에서 사라집니다.",
      "delete.ok": "삭제",
      "delete.done": "노트를 삭제했습니다."
    }
  };

  function tl(key, vars) {
    var table = LOCAL_TEXT[window.srI18n.language()] || LOCAL_TEXT.en;
    var text = table[key] !== undefined ? table[key] : LOCAL_TEXT.en[key];
    if (text === undefined) { return t(key, vars); }
    return text.replace(/\{(\w+)\}/g, function (whole, name) {
      return vars && vars[name] !== undefined ? String(vars[name]) : whole;
    });
  }

  // One polite live region for the study card: a new node each time, so the same text
  // (the answer of the next card) is announced again.
  function announce(text) {
    var live = $("study-live");
    if (live) { live.replaceChildren(h("span", null, text)); }
  }

  /* ---------- theme and settings ---------- */

  var settings = {
    lang: storageGet("sunreeview.lang") || "auto",
    theme: storageGet("sunreeview.theme") || "auto"
  };

  var darkQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  // True when the system asks for less motion. Motion code reads reduceMotion.matches and
  // skips movement; the CSS already shortens transitions and animations.
  var reduceMotion = window.matchMedia
    ? window.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };

  var THEME_COLOR = { light: "#f5f6fa", dark: "#0f1117" };
  // Without light-dark() the style sheet needs data-theme set even in automatic mode.
  var hasLightDark = !!(window.CSS && CSS.supports && CSS.supports("color", "light-dark(#000, #fff)"));

  function isDark() {
    if (settings.theme === "dark") { return true; }
    if (settings.theme === "light") { return false; }
    return !!(darkQuery && darkQuery.matches);
  }

  // The browser bar colour follows the system, or the chosen theme when it is pinned.
  function applyThemeColor() {
    document.querySelectorAll('meta[name="theme-color"]').forEach(function (meta) {
      var media = meta.getAttribute("media") || "";
      var own = media.indexOf("dark") >= 0 ? "dark" : "light";
      meta.setAttribute("content", THEME_COLOR[settings.theme === "auto" ? own : settings.theme]);
    });
  }

  function applyTheme() {
    var root = document.documentElement;
    var pinned = settings.theme;
    if (pinned === "auto" && !hasLightDark) { pinned = isDark() ? "dark" : "light"; }
    if (pinned === "auto") { root.removeAttribute("data-theme"); }
    else { root.setAttribute("data-theme", pinned); }
    applyThemeColor();
    sendThemeToCard();
  }

  function applyStaticText() {
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      el.textContent = t(el.getAttribute("data-i18n"));
    });
    document.querySelectorAll("[data-i18n-label]").forEach(function (el) {
      el.setAttribute("aria-label", t(el.getAttribute("data-i18n-label")));
    });
  }

  function applyLanguage() {
    window.srI18n.setLanguage(settings.lang);
    applyStaticText();
    setTitle();
    renderStreak();
  }

  function sendThemeToCard() {
    var frame = document.querySelector(".card-frame");
    if (frame && frame.contentWindow) {
      frame.contentWindow.postMessage({ type: "sunreeview-theme", dark: isDark() }, "*");
    }
  }

  if (darkQuery && darkQuery.addEventListener) {
    darkQuery.addEventListener("change", applyTheme);
  }

  /* ---------- toasts ---------- */

  var TOAST_MS = 4000;
  var TOAST_ERROR_MS = 8000;

  function toastLive(host) {
    return Array.prototype.filter.call(host.children, function (el) {
      return !el.classList.contains("leaving");
    });
  }

  // Remove with the exit animation. animationend ends it; a timer covers a missed event.
  function dismissToast(el) {
    if (el.classList.contains("leaving")) { return; }
    window.clearTimeout(el.srTimer);
    el.classList.add("leaving");
    var gone = false;
    function remove() {
      if (gone) { return; }
      gone = true;
      el.remove();
    }
    el.addEventListener("animationend", remove);
    window.setTimeout(remove, 300);
  }

  // The timer stops while the pointer or the keyboard focus is on the toast.
  function armToast(el, ms) {
    window.clearTimeout(el.srTimer);
    el.srLeft = ms;
    if (el.srHeld) { return; }
    el.srStarted = Date.now();
    el.srTimer = window.setTimeout(function () { dismissToast(el); }, ms);
  }

  function holdToast(el, held) {
    el.srHeld = held;
    if (held) {
      window.clearTimeout(el.srTimer);
      el.srLeft = Math.max(1000, el.srLeft - (Date.now() - el.srStarted));
    } else if (!el.matches(":hover, :focus-within")) {
      armToast(el, el.srLeft);
    }
  }

  function toast(text, isError) {
    var host = $("toasts");
    var kind = isError ? "error" : "info";
    var ms = isError ? TOAST_ERROR_MS : TOAST_MS;
    var same = toastLive(host).filter(function (el) {
      return el.getAttribute("data-kind") === kind && el.getAttribute("data-text") === text;
    })[0];
    if (same) {
      var count = Number(same.getAttribute("data-count")) + 1;
      same.setAttribute("data-count", String(count));
      var badge = same.querySelector(".toast-count");
      badge.textContent = "×" + count;
      badge.hidden = false;
      same.classList.remove("bump");
      void same.offsetWidth;
      same.classList.add("bump");
      armToast(same, ms);
      return;
    }
    var close = h("button", {
      type: "button", class: "toast-x", "aria-label": t("common.close"),
      onclick: function () { dismissToast(el); }
    }, icon("x"));
    var el = h("div", {
      class: "toast" + (isError ? " error" : ""), role: isError ? "alert" : null,
      "data-kind": kind, "data-text": text, "data-count": "1"
    }, icon(isError ? "alert" : "info", "toast-icon"),
    h("span", { class: "toast-text" }, text),
    h("span", { class: "toast-count", hidden: true }),
    close);
    el.addEventListener("mouseenter", function () { holdToast(el, true); });
    el.addEventListener("mouseleave", function () { holdToast(el, false); });
    el.addEventListener("focusin", function () { holdToast(el, true); });
    el.addEventListener("focusout", function () { holdToast(el, false); });
    host.append(el);
    armToast(el, ms);
    var live = toastLive(host);
    while (live.length > TOAST_MAX) { dismissToast(live.shift()); }
  }

  /* ---------- router ---------- */

  var main = $("main");
  var topbar = $("topbar");
  var study = null;   // state of the open study view, or null
  var lastDecks = []; // the last deck list from the server

  function isStudyHash(hash) {
    return hash === "#/study" || hash.indexOf("#/study/") === 0;
  }

  function route() {
    var hash = window.location.hash;
    leaveStudy();
    document.body.setAttribute("data-view", isStudyHash(hash) ? "study" : "decks");
    if (isStudyHash(hash)) {
      var id = null;
      try { id = hash.length > 8 ? decodeURIComponent(hash.slice(8)) : null; }
      catch (e) { id = null; }  // a hand-typed bad escape: study all decks, do not crash
      showStudy(id);
    } else {
      showDecks();
    }
    setTitle();
    main.focus({ preventScroll: true });
  }

  function leaveStudy() {
    study = null;
  }

  function goDecks() { window.location.hash = "#/"; }

  // The name of the deck a study run belongs to: the card's deck, or the listed deck it started from.
  function deckNameOf(s) {
    if (s.deckName) { return s.deckName; }
    var known = lastDecks.filter(function (deck) { return deck.deck_id === s.deckId; })[0];
    return known ? known.name : "";
  }

  // "Decks - sunReeview" on the deck list, "<deck> - Study - sunReeview" while studying, so the
  // window title, the window list and screen readers tell the two screens apart.
  function setTitle() {
    var parts = [];
    if (isStudyHash(window.location.hash)) {
      var name = study ? deckNameOf(study) : "";
      if (name) { parts.push(name); }
      parts.push(t("title.study"));
    } else {
      parts.push(t("decks.title"));
    }
    parts.push("sunReeview");
    document.title = parts.join(" - ");
  }

  // Grey shapes of the screen that is coming. The style sheet shows them only after 150 ms,
  // so a fast load never flashes them. The status text is there at once for screen readers.
  function renderLoading(kind) {
    var shapes;
    if (kind === "study") {
      shapes = [h("div", { class: "skel skel-head" }), h("div", { class: "skel skel-card" })];
    } else {
      shapes = [h("div", { class: "skel skel-title" }),
        h("div", { class: "skel-table" }, [0, 1, 2].map(function () {
          return h("div", { class: "skel-row" },
            h("div", { class: "skel-name" },
              h("div", { class: "skel skel-line" }), h("div", { class: "skel skel-line short" })),
            h("div", { class: "skel skel-pill" }));
        }))];
    }
    main.replaceChildren(h("div", {
      class: "skeleton skeleton-" + (kind === "study" ? "study" : "decks"), role: "status"
    }, h("span", { class: "visually-hidden" }, t("common.loading")), shapes));
  }

  function renderError(error, retry) {
    var again = h("button", {
      type: "button", class: "btn primary",
      onclick: function () {
        again.disabled = true;
        again.setAttribute("aria-busy", "true");
        retry();
      }
    }, t("common.retry"));
    var row = h("div", { class: "row" }, again,
      isStudyHash(window.location.hash)
        ? h("button", { type: "button", class: "btn ghost", onclick: goDecks }, t("done.back"))
        : null);
    main.replaceChildren(
      h("div", { class: "empty error", role: "alert" },
        icon("alert", "icon-lg"),
        h("h2", null, t("err.title")),
        h("p", null, errorText(error, "err.screen.generic")),
        row));
  }

  /* ---------- deck list ---------- */

  function fetchDecks() {
    return request("GET", "/api/decks").then(function (body) {
      lastDecks = body.decks || [];
      return lastDecks;
    });
  }

  function showDecks() {
    renderLoading("decks");
    fetchDecks().then(function (decks) {
      if (isStudyHash(window.location.hash)) { return; }
      renderDecks(decks);
    }, function (error) {
      renderError(error, showDecks);
    });
  }

  function countCell(kind, value, changed) {
    return h("span", {
      class: "num count count-" + kind + (value === 0 ? " zero" : "") + (changed ? " tick" : "")
    }, h("span", { class: "visually-hidden" }, t("decks." + kind) + ": "), fmtNum(value));
  }

  // What the last deck list showed, so the next one can mark rows and numbers that are new.
  var deckMemory = null;

  function greetingKey() {
    var hour = new Date().getHours();
    if (hour >= 5 && hour < 12) { return "today.greet.morning"; }
    if (hour >= 12 && hour < 18) { return "today.greet.afternoon"; }
    if (hour >= 18 && hour < 22) { return "today.greet.evening"; }
    return "today.greet.night";
  }

  // Cards left today. A deck inside another listed deck is not counted twice.
  function remainingToday(decks) {
    var names = {};
    decks.forEach(function (deck) { names[deck.name] = true; });
    var total = 0;
    decks.forEach(function (deck) {
      var path = deck.path && deck.path.length ? deck.path : [deck.name];
      var parent = path.slice(0, -1).join("::");
      if (parent && names[parent]) { return; }
      total += deck.counts.new + deck.counts.learn + deck.counts.review;
    });
    return total;
  }

  function todayStrip(decks) {
    var left = remainingToday(decks);
    // A deck list with no cards at all has nothing to finish, so it must not say "all done".
    var hasCards = decks.some(function (deck) { return deck.total_cards > 0; });
    var line = left === 0 ? t(hasCards ? "today.none" : "today.noCards")
      : richText(left === 1 ? "today.one" : "today.remaining", { n: fmtNum(left) }, "n");
    return h("div", { class: "today" }, icon("sun", "today-icon"),
      h("div", null,
        h("div", { class: "today-greet" }, t(greetingKey())),
        h("div", { class: "today-main" }, line)),
      streakChip);
  }

  function renderWelcome() {
    main.replaceChildren(
      h("div", { class: "view-head" }, h("h1", null, t("decks.title"))),
      h("div", { class: "empty welcome" },
        sunArt(),
        h("h2", null, t("decks.empty.title")),
        h("p", null, t("decks.empty.body")),
        h("ul", { class: "chips", "aria-label": t("decks.empty.formats") },
          [".apkg", ".csv", ".tsv", ".json"].map(function (name) {
            return h("li", { class: "chip" }, name);
          })),
        h("button", { type: "button", class: "btn primary big", onclick: openImport },
          icon("upload"), t("decks.empty.action"))));
  }

  function deckRow(deck, index, intro) {
    var counts = deck.counts;
    var before = deckMemory && deckMemory[deck.deck_id];
    function changed(kind) { return !!before && before[kind] !== counts[kind]; }
    var finished = counts.new + counts.learn + counts.review === 0;
    var empty = finished && deck.total_cards === 0;
    var depth = Math.max(0, (deck.path || []).length - 1);
    var label = (deck.path && deck.path.length ? deck.path[deck.path.length - 1] : deck.name);
    var nameCell = h("div", { class: "deck-name" }, label,
      h("div", { class: "deck-sub" },
        empty ? t("decks.noCards") : finished
          ? (deck.next_due_label ? t("decks.nextDue", { when: formatSpan(deck.next_due_label) })
                                 : t("decks.doneToday"))
          : t("decks.cards", { n: fmtNum(deck.total_cards) })));
    nameCell.style.setProperty("--depth", String(depth));
    var numbers = empty
      ? [h("span", { class: "muted", "aria-hidden": "true" }, "\u2014")]
      : finished
      ? [h("span", { class: "done-chip" }, icon("check"), t("decks.done"))]
      : [countCell("new", counts.new, changed("new")),
         countCell("learn", counts.learn, changed("learn")),
         countCell("review", counts.review, changed("review"))];
    var isNew = !!deckMemory && !before;
    var row = h("li", {
      class: "deck-row " + (empty ? "is-empty" : finished ? "is-done" : "has-due") + (isNew ? " flash" : "") +
        (intro && index < INTRO_ROWS ? " rise" : ""),
      "data-deck-id": deck.deck_id,
      "data-deck-name": deck.name
    }, nameCell, numbers,
      h("div", { class: "deck-action" },
        h("button", {
          type: "button", class: "btn" + (finished ? "" : " primary"),
          disabled: empty,
          "aria-label": t("decks.studyLabel", { name: deck.name }),
          onclick: function () {
            window.location.hash = "#/study/" + encodeURIComponent(deck.deck_id);
          }
        }, h("span", { class: "collapse-sm" }, t(finished && !empty ? "decks.studyMore" : "decks.study")),
        icon("play"))));
    if (intro && index < INTRO_ROWS) { row.style.setProperty("--i", String(index)); }
    return row;
  }

  function renderDecks(decks) {
    var intro = deckMemory === null;   // only the first list of a page visit slides in
    if (decks.length === 0) {
      deckMemory = {};
      renderWelcome();
      return;
    }
    var list = h("ul", { class: "deck-list" }, decks.map(function (deck, index) {
      return deckRow(deck, index, intro);
    }));
    var memory = {};
    decks.forEach(function (deck) { memory[deck.deck_id] = deck.counts; });
    deckMemory = memory;
    main.replaceChildren(
      h("div", { class: "view-head" },
        h("h1", null, t("decks.title")),
        h("button", { type: "button", class: "btn", onclick: openImport },
          icon("upload"), t("nav.import"))),
      todayStrip(decks),
      h("div", { class: "deck-table" },
        h("div", { class: "deck-head", "aria-hidden": "true" },
          h("span", null, h("span", { class: "visually-hidden" }, t("decks.title"))),
          h("span", { class: "num" }, t("decks.new")),
          h("span", { class: "num" }, t("decks.learn")),
          h("span", { class: "num" }, t("decks.review")),
          h("span", { class: "deck-action-head" })),
        list));
  }

  /* ---------- study view ---------- */

  function showStudy(deckId) {
    study = {
      deckId: deckId, card: null, counts: null, nextLabel: null, revealed: false,
      shownAt: 0, busy: false, answered: 0, deckName: "", chosen: 0,
      shown: 0,            // cards drawn so far, so only later cards slide in
      progress: 0,         // the bar never moves back, except after an undone answer
      progressBack: false, // set by undo: the next bar may be shorter than the last one
      prevCounts: null, prevCurrent: null,
      ratings: [0, 0, 0, 0], timeMs: 0,
      frameReady: true,
      answerLog: [],       // answered cards of this run, for undo and the previous card info
      info: null,          // card info of the shown card (flag and mark), when known
      menu: null           // the open more menu, or null
    };
    renderLoading("study");
    loadNext(study);
  }

  function nextUrl(s) {
    return "/api/study/next" + (s.deckId ? "?deck=" + encodeURIComponent(s.deckId) : "");
  }

  function loadNext(s) {
    return request("GET", nextUrl(s)).then(function (state) {
      if (study !== s) { return; }
      applyState(s, state);
    }, function (error) {
      if (study !== s) { return; }
      if (error instanceof ApiError && error.code === "not_found") {
        goDecks();
        return;
      }
      renderError(error, function () { showStudy(s.deckId); });
    });
  }

  function applyState(s, state) {
    s.card = state.card;
    s.counts = state.counts;
    s.nextLabel = state.next_due_label;
    s.revealed = false;
    s.busy = false;
    s.chosen = 0;
    if (state.card) { s.deckName = state.card.deck_name; }
    setTitle();
    if (!state.card) { renderDone(s); } else { renderStudy(s); }
  }

  function queueKind(card) {
    if (card.queue === "new") { return "new"; }
    if (card.queue === "review") { return "review"; }
    return "learn";
  }

  // Number on top, name below. The marker shape (circle, diamond, square) is drawn by the
  // style sheet, so the three kinds differ without colour. A number that changed ticks in,
  // and the underline slides in under a queue that has just become the current one.
  function countsBar(s) {
    var current = queueKind(s.card);
    var slide = [];
    var bar = h("div", { class: "study-counts", role: "group", "aria-label": t("study.counts") },
      ["new", "learn", "review"].map(function (kind) {
        var changed = !!s.prevCounts && s.prevCounts[kind] !== s.counts[kind];
        var isCurrent = kind === current;
        var moving = isCurrent && !!s.prevCurrent && s.prevCurrent !== current;
        var cell = h("span", { class: "cnt cnt-" + kind + (isCurrent && !moving ? " current" : "") },
          h("b", { class: changed ? "tick" : null }, fmtNum(s.counts[kind])),
          h("small", null, t("decks." + kind)));
        if (moving) { slide.push(cell); }
        return cell;
      }));
    if (slide.length > 0) {
      afterLayout(function () { slide.forEach(function (cell) { cell.classList.add("current"); }); });
    }
    s.prevCounts = Object.assign({}, s.counts);
    s.prevCurrent = current;
    return bar;
  }

  // Thin bar under the head. Done = answered cards; the rest = what the three queues still hold.
  // The bar is rebuilt with every card, so it starts at the old width and moves to the new one.
  function progressBar(s) {
    var left = s.counts.new + s.counts.learn + s.counts.review;
    var total = s.answered + left;
    var ratio = total > 0 ? s.answered / total : 0;
    var from = s.progress;
    s.progress = s.progressBack ? ratio : Math.max(s.progress, ratio);
    s.progressBack = false;
    var fill = h("span", { class: "progress-fill" });
    fill.style.setProperty("--p", String(from));
    afterLayout(function () { fill.style.setProperty("--p", String(s.progress)); });
    return h("div", {
      class: "study-progress", role: "progressbar", "aria-label": t("study.progress"),
      "aria-valuemin": "0", "aria-valuemax": "100",
      "aria-valuenow": String(Math.round(s.progress * 100))
    }, fill);
  }

  function backButton() {
    return h("button", { type: "button", class: "btn ghost", onclick: goDecks },
      icon("arrow-left"), h("span", { class: "collapse-sm" }, t("study.back")));
  }

  function frameUrl(url) {
    return url + (isDark() ? "?dark=1" : "");
  }

  function rateKeysLabel() {
    var keys = window.srShortcuts.answerKeys();
    var plain = keys.join("") === window.srShortcuts.defaultAnswerKeys().join("");
    return plain ? "1-4" : keys.join(" ");
  }

  function keyHint() {
    return h("p", { class: "key-hint" },
      h("span", null, h("kbd", null, "Space"), t("study.hint.space")),
      h("span", null, h("kbd", null, rateKeysLabel()), t("study.hint.rate")),
      h("span", null, h("kbd", null, "u"), t("study.hint.undo")),
      h("span", null, h("kbd", null, "m"), t("study.hint.more")),
      h("span", null, h("kbd", null, "?"), t("study.hint.help")),
      h("span", null, h("kbd", null, "Esc"), t("study.hint.back")));
  }

  // The frame stays clear until its page has loaded, then fades in. A timer covers a frame
  // that never reports a load.
  function releaseFrame(s, frame) {
    if (study !== s || s.frame !== frame) { return; }
    s.frameReady = true;
    frame.classList.remove("pending");
    window.setTimeout(function () { frame.style.minHeight = ""; }, 80);
    sendThemeToCard();
  }

  // Asks the card frame to focus its type-in box. A frame without one ignores it.
  function focusFrameInput(frame) {
    if (frame && frame.contentWindow) {
      frame.contentWindow.postMessage({ type: "sunreeview-focus-input" }, "*");
    }
  }

  // Once the frame has loaded, its type-in box (if it has one) takes the focus. The frame script
  // already tries once while it runs, but the page moves the focus to a button around the same
  // time, and a blur handler may pull it out of the frame again: this runs after both.
  function focusTypeIn(s, frame) {
    if (study !== s || s.frame !== frame || !s.hasTypeIn || document.querySelector("dialog[open]")) { return; }
    if (document.activeElement !== frame) { frame.focus({ preventScroll: true }); }
    focusFrameInput(frame);
  }

  function renderStudy(s) {
    var frame = h("iframe", {
      class: "card-frame pending", title: t("study.frame"), sandbox: "allow-scripts",
      referrerpolicy: "no-referrer", src: frameUrl(s.card.question_url),
      onload: function () { releaseFrame(s, frame); focusTypeIn(s, frame); }
    });
    window.setTimeout(function () { releaseFrame(s, frame); }, 2500);
    s.frame = frame;
    s.frameReady = false;
    s.actions = h("div", { class: "actions" });
    var enter = s.shown > 0 && !reduceMotion.matches;
    s.shown += 1;
    s.menu = null;
    s.info = null;
    main.replaceChildren(
      h("div", { class: "study-head" }, backButton(),
        h("h1", { class: "study-title", title: s.card.deck_name }, s.card.deck_name),
        countsBar(s)),
      h("div", { class: "study-meta" }, progressBar(s), streakChip),
      studyTools(s),
      h("div", { class: "card-wrap" + (enter ? " enter" : "") }, frame),
      s.actions,
      keyHint());
    s.shownAt = performance.now();
    s.frameTyping = false;
    s.hasTypeIn = false;
    renderActions(s);
    refreshInfo(s);
    // The old card's buttons are gone, so a keyboard user would restart at the page top. A
    // later card takes the focus on its Show answer button. The first card leaves it alone.
    var active = document.activeElement;
    var lost = !active || active === document.body;
    var show = s.actions.querySelector(".show-row .btn");
    if (lost && s.shown > 1 && show) { show.focus({ preventScroll: true }); }
    announce(tl("live.card", { n: s.answered + 1 }));
  }

  function renderActions(s) {
    if (!s.revealed) {
      s.actions.replaceChildren(h("div", { class: "show-row" },
        h("button", { type: "button", class: "btn primary big", onclick: function () { reveal(); } },
          t("study.show"), h("kbd", null, "Space"))));
      return;
    }
    var grid = h("div", { class: "rating-grid", role: "group", "aria-label": t("study.rateGroup") });
    for (var rating = 1; rating <= 4; rating++) {
      grid.append(rateButton(s, rating));
    }
    s.actions.replaceChildren(grid);
  }

  function rateButton(s, rating) {
    var name = t(RATING_KEYS[rating - 1]);
    var when = formatSpan(s.card.intervals[String(rating)] || "");
    var button = h("button", {
      type: "button",
      class: "rate-btn rate-" + rating,
      "data-rating": rating,
      "aria-label": t("study.rate", { name: name, when: when }),
      onclick: function () { rate(rating); }
    }, h("span", { class: "rate-top" }, name,
      h("kbd", null, window.srShortcuts.answerKeys()[rating - 1])),
    h("span", { class: "rate-int", "aria-hidden": "true" }, when));
    button.style.setProperty("--i", String(rating - 1));
    return button;
  }

  // The pressed rating is filled and the others dim. A click and a key press go the same way.
  // Buttons are not disabled, so the focus ring stays where it was; rate() ignores a second press.
  function markChosen(s, rating) {
    var grid = s.actions && s.actions.querySelector(".rating-grid");
    if (!grid) { return; }
    if (rating) { grid.setAttribute("aria-busy", "true"); } else { grid.removeAttribute("aria-busy"); }
    grid.querySelectorAll(".rate-btn").forEach(function (button) {
      if (!rating) {
        button.removeAttribute("data-state");
        button.removeAttribute("aria-pressed");
        return;
      }
      var chosen = Number(button.getAttribute("data-rating")) === rating;
      button.setAttribute("data-state", chosen ? "chosen" : "dim");
      button.setAttribute("aria-pressed", chosen ? "true" : "false");
    });
  }

  function reveal() {
    var s = study;
    if (!s || !s.card || s.revealed) { return; }
    s.revealed = true;
    // Keep the frame as tall as the question while the answer page loads, then let it follow.
    s.frameReady = false;
    s.frame.style.minHeight = s.frame.offsetHeight + "px";
    s.frame.src = frameUrl(s.card.answer_url);
    s.frameTyping = false;
    s.hasTypeIn = false;
    renderActions(s);
    // The Show answer button is gone: the rating buttons take the focus, on Good as in Anki.
    var good = s.actions.querySelector('.rate-btn[data-rating="3"]');
    if (good) { good.focus({ preventScroll: true }); }
    announce(tl("live.answer"));
  }

  function rate(rating) {
    var s = study;
    if (!s || !s.card || !s.revealed || s.busy) { return; }
    s.busy = true;
    s.chosen = rating;
    markChosen(s, rating);
    var answered = s.card;
    var ms = Math.min(MS_MAX, Math.max(0, Math.round(performance.now() - s.shownAt)));
    request("POST", "/api/study/answer", {
      json: { card_id: answered.card_id, rating: rating, ms: ms, card_token: answered.card_token }
    }).then(function (outcome) {
      if (study !== s) { return; }
      s.answered += 1;
      s.ratings[rating - 1] += 1;
      s.timeMs += Math.min(ms, TIME_CAP_MS);
      s.answerLog.push({ card_id: answered.card_id, rating: rating, ms: Math.min(ms, TIME_CAP_MS) });
      recordStudyDay();
      // The answer reply carries no deck choice, so its next state may be scoped to the
      // answered card's own deck. Ask again unless the studied deck is exactly that deck.
      if (s.deckId === answered.deck_id) { applyState(s, outcome.next); }
      else { loadNext(s); }
    }, function (error) {
      if (study !== s) { return; }
      s.busy = false;
      markChosen(s, 0);
      if (error instanceof ApiError && error.code === "stale_card") {
        toast(t("err.stale"), false);
        loadNext(s);
      } else {
        toast(errorText(error), true);
      }
    });
  }

  // Three tiles for the session: cards, share not rated Again, and time. No tiles for a
  // session without answers.
  function sessionStats(s) {
    if (s.answered === 0) { return null; }
    var kept = s.answered - s.ratings[0];
    var tiles = [
      [fmtNum(s.answered), t("done.stat.cards")],
      [fmtNum(Math.round(kept * 100 / s.answered)) + "%", t("done.stat.retention")],
      [formatDuration(s.timeMs), t("done.stat.time")]
    ];
    return h("ul", { class: "stats done-stats" }, tiles.map(function (tile) {
      return h("li", { class: "stat" }, h("b", null, tile[0]), h("span", null, tile[1]));
    }));
  }

  function renderDone(s) {
    var name = deckNameOf(s);
    var lines = [h("p", { class: "done-body" }, t("done.body"))];
    if (s.nextLabel) {
      lines.push(h("p", { class: "done-next" },
        richText("done.next", { when: formatSpan(s.nextLabel) }, "when")));
    }
    var toDecks = h("button", {
      type: "button", class: "btn primary", id: "done-back", onclick: goDecks
    }, t("done.back"));
    var again = h("button", {
      type: "button", class: "btn ghost",
      onclick: function () { showStudy(s.deckId); }
    }, t("done.again"));
    var more = ["new", "review"].map(function (kind) {
      return h("button", {
        type: "button", class: "btn ghost", "data-extend": kind,
        onclick: function () { extendToday(s, kind); }
      }, tl(kind === "new" ? "done.extendNew" : "done.extendReview", { n: EXTEND_STEP }));
    });
    main.replaceChildren(
      h("div", { class: "study-head simple" }, backButton(),
        h("h1", { class: "study-title", title: name }, name)),
      h("div", { class: "done" },
        h("div", { class: "done-mark", "aria-hidden": "true" }, checkMark()),
        h("h2", null, t("done.title")),
        lines,
        sessionStats(s),
        h("div", { class: "row" }, toDecks, again),
        h("div", { class: "row extend-row" }, more)));
    toDecks.focus();
  }

  // Raises today's limit of the deck by EXTEND_STEP cards, then asks for the next card. The
  // route may be missing on an older backend: the learner then gets a clear message.
  var EXTEND_STEP = 10;

  function extendToday(s, kind) {
    if (s.acting) { return; }
    s.acting = true;
    var body = { new: kind === "new" ? EXTEND_STEP : 0, review: kind === "review" ? EXTEND_STEP : 0 };
    if (s.deckId) { body.deck = s.deckId; }
    request("POST", "/api/study/extend", { json: body }).then(function () {
      s.acting = false;
      if (study !== s) { return; }
      toast(tl("toast.extended"));
      loadNext(s);
    }, function (error) {
      s.acting = false;
      if (study !== s) { return; }
      var missing = error instanceof ApiError &&
        (error.status === 404 || error.status === 405 || error.code === "not_implemented");
      toast(missing ? tl("err.extendMissing") : errorText(error), true);
    });
  }

  /* Height reports and theme sync with the card frame. Only the study frame is trusted
     as a sender, and only a plain number is used from the message. */
  window.addEventListener("message", function (event) {
    var frame = document.querySelector(".card-frame");
    if (!frame || event.source !== frame.contentWindow) { return; }
    var data = event.data;
    if (!data) { return; }
    // Enter in the type-in-the-answer box of the question side shows the answer.
    if (data.type === "sunreeview-card-typed") {
      if (study && study.card && !study.revealed) { reveal(); }
      return;
    }
    // The learner is typing in the frame: the blur handler must not pull the focus back. The
    // page may already have pulled it before this message came, so take it back.
    // The frame has a type-in box and is about to focus it. This comes before the focus, so
    // the blur handler below does not pull the focus out of the frame in the gap before the
    // first "active" message arrives. The flag lasts until the frame is replaced.
    if (data.type === "sunreeview-card-typein") {
      if (study) { study.hasTypeIn = true; }
      return;
    }
    if (data.type === "sunreeview-card-input") {
      if (study) {
        study.frameTyping = data.active === true;
      }
      if (data.active === true && !document.querySelector("dialog[open]")) {
        // The page may have taken the focus back before this message came, and then the box
        // in the frame is blurred as well: put the focus into the frame and into the box.
        if (document.activeElement !== frame) { frame.focus({ preventScroll: true }); }
        focusFrameInput(frame);
      }
      return;
    }
    if (data.type !== "sunreeview-card-height") { return; }
    if (typeof data.height !== "number" || !isFinite(data.height)) { return; }
    var height = Math.max(120, Math.min(3000, Math.ceil(data.height)));
    frame.style.height = height + "px";
    // The answer page has reported its own height: the lock from reveal() can go.
    if (study && study.frameReady) { frame.style.minHeight = ""; }
  });

  /* ---------- study actions (the keys of the Anki reviewer) ---------- */

  var actionsOk = null;   // null: not known yet. false: the backend has no study actions.
  var FLAG_COUNT = 7;
  var DUE_RE = /^\d{1,4}(-\d{1,4})?!?$/;
  var shortcuts = window.srShortcuts;
  // These three rows are still marked planned in shortcuts.js, but the handlers below work.
  ["edit", "create_copy", "delete_note"].forEach(function (id) {
    var row = shortcuts.find(id);
    if (row) { row.status = shortcuts.STATUS.SUPPORTED; }
  });

  function flagName(n) { return t("flag." + n); }

  function toolButton(iconName, rowId, key, onclick) {
    var label = t("sc." + rowId);
    return h("button", {
      type: "button", class: "btn ghost icon-only tool", "aria-label": label,
      title: label + " (" + key + ")", onclick: onclick
    }, icon(iconName));
  }

  // Flag and mark of the card on the left, undo, info and the more menu on the right.
  function studyTools(s) {
    s.badges = h("div", { class: "tool-badges" });
    s.moreButton = toolButton("more", "menu", "m", function () { runKey("menu"); });
    s.moreButton.setAttribute("aria-haspopup", "menu");
    s.moreButton.setAttribute("aria-expanded", "false");
    s.tools = h("div", {
      class: "study-tools", role: "toolbar", "aria-label": t("study.more"),
      hidden: actionsOk === false
    }, s.badges,
    h("div", { class: "tool-buttons" },
      toolButton("undo", "undo", "u", function () { runKey("undo"); }),
      toolButton("info", "card_info", "i", function () { runKey("card_info"); }),
      s.moreButton));
    return s.tools;
  }

  function renderBadges(s) {
    var info = s.info;
    var kids = [];
    if (info && info.flag > 0) {
      kids.push(h("span", { class: "badge flag-badge flag-" + info.flag }, icon("flag"),
        t("study.flagged", { name: flagName(info.flag) })));
    }
    if (info && info.marked) {
      kids.push(h("span", { class: "badge mark-badge" }, icon("star"), t("study.marked")));
    }
    s.badges.replaceChildren.apply(s.badges, kids);
  }

  // A 501 answer means the backend has no study actions: the tools go away for good.
  function actionFailed(s, error, quiet) {
    if (error instanceof ApiError && error.code === "not_implemented") {
      actionsOk = false;
      if (s.tools) { s.tools.hidden = true; }
    }
    if (!quiet) { toast(errorText(error), true); }
  }

  function infoUrl(cardId) {
    return "/api/study/card_info?card_id=" + encodeURIComponent(cardId);
  }

  // Flag and mark come from the server, so a card that was flagged earlier shows it.
  function refreshInfo(s) {
    if (actionsOk === false || !s.card) { return; }
    var card = s.card;
    request("GET", infoUrl(card.card_id)).then(function (info) {
      actionsOk = true;
      if (study !== s || s.card !== card) { return; }
      s.info = info;
      renderBadges(s);
    }, function (error) { actionFailed(s, error, true); });
  }

  // Sends one action. The studied deck goes along, so the reply carries the next card.
  function sendAction(s, name, body, done) {
    if (s.acting || s.busy) { return; }
    s.acting = true;
    request("POST", "/api/study/" + name, { json: body }).then(function (result) {
      s.acting = false;
      if (study !== s) { return; }
      actionsOk = true;
      done(result);
    }, function (error) {
      s.acting = false;
      if (study === s) { actionFailed(s, error, false); }
    });
  }

  function queueAction(name, extra, toastKey) {
    var s = study;
    if (!s || !s.card) { return false; }
    var body = Object.assign({ card_id: s.card.card_id, deck: s.deckId }, extra);
    sendAction(s, name, body, function (result) {
      if (toastKey) { toast(t(toastKey)); }
      applyState(s, result.next);
    });
  }

  function undoAction() {
    var s = study;
    if (!s) { return false; }
    sendAction(s, "undo", { deck: s.deckId }, function (result) {
      if (result.undone === "answer" && s.answerLog.length > 0) {
        var entry = s.answerLog.pop();
        s.answered = Math.max(0, s.answered - 1);
        s.ratings[entry.rating - 1] = Math.max(0, s.ratings[entry.rating - 1] - 1);
        s.timeMs = Math.max(0, s.timeMs - entry.ms);
        s.progressBack = true;
      }
      toast(t("toast.undone"));
      applyState(s, result.next);
    });
  }

  function markAction() {
    var s = study;
    if (!s || !s.card) { return false; }
    var card = s.card;
    sendAction(s, "mark", { card_id: card.card_id }, function (result) {
      toast(t(result.marked ? "toast.marked" : "toast.unmarked"));
      if (s.card !== card) { return; }
      s.info = Object.assign({ flag: 0 }, s.info, { marked: result.marked });
      renderBadges(s);
    });
  }

  // The same flag key a second time removes the flag, as in Anki.
  function flagAction(n) {
    var s = study;
    if (!s || !s.card) { return false; }
    var card = s.card;
    var target = s.info && s.info.flag === n ? 0 : n;
    sendAction(s, "flag", { card_id: card.card_id, flag: target }, function (result) {
      toast(result.flag > 0 ? t("toast.flagSet", { name: flagName(result.flag) })
                            : t("toast.flagCleared"));
      if (s.card !== card) { return; }
      s.info = Object.assign({ marked: false }, s.info, { flag: result.flag });
      renderBadges(s);
    });
  }

  /* Set due date: a small dialog asks for the days. */
  var dueDialog = $("due-dialog");
  var dueInput = $("due-spec");
  var dueError = $("due-error");

  function openDue() {
    if (!study || !study.card) { return false; }
    dueInput.value = "";
    dueError.hidden = true;
    dueInput.removeAttribute("aria-invalid");
    dueDialog.showModal();
    dueInput.focus();
  }

  $("due-form").addEventListener("submit", function (event) {
    event.preventDefault();
    var spec = dueInput.value.trim();
    if (!DUE_RE.test(spec)) {
      dueError.textContent = t("due.invalid");
      dueError.hidden = false;
      dueInput.setAttribute("aria-invalid", "true");
      dueInput.focus();
      return;
    }
    dueDialog.close();
    queueAction("set_due", { spec: spec }, "toast.dueSet");
  });
  $("due-x").addEventListener("click", function () { dueDialog.close(); });
  $("due-cancel").addEventListener("click", function () { dueDialog.close(); });
  closeOnBackdrop(dueDialog, function () { return false; });

  /* Card info. */
  var infoDialog = $("info-dialog");

  function fmtDate(iso) {
    var date = new Date(String(iso) + "T00:00:00");
    return isNaN(date.getTime()) ? String(iso) : date.toLocaleDateString(window.srI18n.language());
  }

  function infoRows(info) {
    var stateKey = "info.state." + info.state;
    return [
      ["info.deck", info.deck_name],
      ["info.state", window.srI18n.has(stateKey) ? t(stateKey) : info.state],
      ["info.flag", info.flag > 0 ? flagName(info.flag) : t("info.none")],
      ["info.marked", t(info.marked ? "info.yes" : "info.no")],
      ["info.added", fmtDate(info.added)],
      ["info.reps", fmtNum(info.reps)],
      ["info.lapses", fmtNum(info.lapses)],
      ["info.interval", formatSpan(info.interval_label)],
      ["info.ease", info.ease_percent === null ? "-" : fmtNum(info.ease_percent) + "%"],
      ["info.due", info.due_label ? formatSpan(info.due_label) : "-"],
      ["info.avg", formatDuration(info.average_ms)],
      ["info.total", formatDuration(info.total_ms)]
    ];
  }

  function showInfo(info, previous) {
    $("info-title").textContent = t(previous ? "info.titlePrev" : "info.title");
    var list = h("dl", { class: "info-list" }, infoRows(info).map(function (row) {
      return [h("dt", null, t(row[0])), h("dd", null, row[1])];
    }));
    var reviews = info.reviews || [];
    var history = reviews.length === 0
      ? h("p", { class: "muted small" }, t("info.noHistory"))
      : h("ul", { class: "info-history" }, reviews.map(function (review) {
        return h("li", null,
          h("span", { class: "hist-when" }, fmtDate(review.when)),
          h("span", { class: "hist-rate rate-" + review.rating }, t(RATING_KEYS[review.rating - 1])),
          h("span", { class: "hist-ms" }, formatDuration(review.ms)),
          h("span", { class: "hist-ivl" }, formatSpan(review.interval_label)));
      }));
    $("info-body").replaceChildren(list, h("h3", null, t("info.history")), history);
    openDialog(infoDialog, "info-title");
  }

  function openInfo(previous) {
    var s = study;
    if (!s) { return false; }
    var last = s.answerLog[s.answerLog.length - 1];
    var id = previous ? (last && last.card_id) : (s.card && s.card.card_id);
    if (!id) {
      if (!previous) { return false; }
      toast(t("info.noPrev"));
      return undefined;
    }
    request("GET", infoUrl(id)).then(function (info) {
      actionsOk = true;
      showInfo(info, previous);
    }, function (error) { actionFailed(s, error, false); });
    return undefined;
  }
  $("info-x").addEventListener("click", function () { infoDialog.close(); });
  closeOnBackdrop(infoDialog, function () { return false; });

  /* Edit, copy and delete the note of the card under review. They use the routes of the notes
     screen (/api/notes/{id}); the note id is the part of the card id before the first "-". */
  var editDialog = $("edit-dialog");
  var deleteDialog = $("delete-dialog");
  var editSet = [];   // [{name, editor, original}] of the open edit dialog

  function noteIdOf(card) { return card.card_id.split("-")[0]; }
  function noteUrl(card) { return "/api/notes/" + encodeURIComponent(noteIdOf(card)); }

  function uploadImage(file) {
    return fetch("/api/media?name=" + encodeURIComponent(file.name || "pasted.png"), {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/octet-stream" }, body: file
    }).then(function (response) {
      if (!response.ok) { throw new Error("upload " + response.status); }
      return response.json();
    });
  }

  function closeEditDialog() {
    editSet.forEach(function (entry) { entry.editor.destroy(); });
    editSet = [];
    $("edit-fields").replaceChildren();
    if (editDialog.open) { editDialog.close(); }
  }

  function showEdit(note) {
    $("edit-title").textContent = tl("edit.title");
    var names = Object.keys(note.fields);
    $("edit-fields").replaceChildren.apply($("edit-fields"), names.map(function (name, i) {
      var host = h("div", { class: "edit-field-editor" });
      var original = note.fields[name] || "";
      var editor = window.SrEditor.create(host, {
        html: original, kind: note.notetype_kind === "cloze" ? "cloze" : "standard",
        label: name, placeholder: name, lang: window.srI18n.language(), onUploadImage: uploadImage
      });
      editSet.push({ name: name, editor: editor, original: original });
      return h("div", { class: "field" },
        h("div", { class: "edit-field-name", id: "edit-field-" + i }, name), host);
    }));
    $("edit-save").textContent = tl("edit.save");
    openDialog(editDialog, "edit-title");
  }

  // An untouched field keeps its stored text exactly; an edited one is saved as getHTML().
  function saveEdit(s, card) {
    var fields = {};
    editSet.forEach(function (entry) {
      fields[entry.name] = entry.editor.isDirty() ? entry.editor.getHTML() : entry.original;
    });
    request("PUT", noteUrl(card), { json: { fields: fields } }).then(function () {
      closeEditDialog();
      toast(tl("edit.saved"));
      if (study === s) { loadNext(s); }
    }, function (error) { toast(errorText(error), true); });
  }

  function openEdit() {
    var s = study;
    if (!s || !s.card) { return false; }
    if (!window.SrEditor) { toast(tl("edit.noEditor"), true); return undefined; }
    var card = s.card;
    request("GET", noteUrl(card)).then(function (note) {
      if (study === s && s.card === card) { showEdit(note); }
    }, function (error) { toast(errorText(error), true); });
    return undefined;
  }

  $("edit-form").addEventListener("submit", function (event) {
    event.preventDefault();
    if (study && study.card) { saveEdit(study, study.card); }
  });
  $("edit-x").addEventListener("click", closeEditDialog);
  $("edit-cancel").addEventListener("click", closeEditDialog);
  editDialog.addEventListener("close", function () {
    if (editSet.length > 0) { closeEditDialog(); }   // Esc closed it
  });

  function copyNote() {
    var s = study;
    if (!s || !s.card) { return false; }
    var card = s.card;
    request("GET", noteUrl(card)).then(function (note) {
      return request("POST", "/api/notes", { json: {
        deck_id: note.deck_id, notetype_id: note.notetype_id, fields: note.fields, tags: note.tags
      } });
    }).then(function () { toast(tl("copy.done")); },
      function (error) { toast(errorText(error), true); });
    return undefined;
  }

  function openDelete() {
    var s = study;
    if (!s || !s.card) { return false; }
    $("delete-title").textContent = tl("delete.title");
    $("delete-body").textContent = tl("delete.body");
    $("delete-ok").textContent = tl("delete.ok");
    openDialog(deleteDialog, "delete-title");
    return undefined;
  }

  $("delete-x").addEventListener("click", function () { deleteDialog.close(); });
  $("delete-cancel").addEventListener("click", function () { deleteDialog.close(); });
  $("delete-ok").addEventListener("click", function () {
    var s = study;
    deleteDialog.close();
    if (!s || !s.card) { return; }
    request("DELETE", noteUrl(s.card)).then(function () {
      toast(tl("delete.done"));
      if (study === s) { loadNext(s); }
    }, function (error) { toast(errorText(error), true); });
  });
  closeOnBackdrop(deleteDialog, function () { return false; });

  /* The more menu. It lists the same actions as the keys, with their first key. */
  // The groups are told apart by a separator row. The flag colours sit after "mark".
  var MENU_GROUPS = [
    ["undo"],
    ["mark", "flags"],
    ["bury_card", "bury_note", "suspend_card", "suspend_note"],
    ["forget", "set_due"],
    ["card_info", "prev_card_info"],
    ["edit", "create_copy", "delete_note", "options", "help"]
  ];
  // Items that destroy progress get the danger colour.
  var DANGER_ITEMS = ["forget", "delete_note"];

  function closeMenu(s, restoreFocus) {
    if (!s.menu) { return; }
    s.menu.remove();
    s.menu = null;
    s.moreButton.setAttribute("aria-expanded", "false");
    if (restoreFocus) { s.moreButton.focus(); }
  }

  function menuItem(s, id) {
    var row = shortcuts.find(id);
    var status = row && row.status !== shortcuts.STATUS.SUPPORTED
      ? h("small", { class: "menu-status" }, t("shortcuts.status." + row.status)) : null;
    var attrs = {
      type: "button", role: "menuitem",
      class: "menu-item" + (DANGER_ITEMS.indexOf(id) >= 0 ? " danger" : ""),
      onclick: function () { closeMenu(s, false); runKey(id); }
    };
    if (id === "mark" && s.info) {
      attrs.role = "menuitemcheckbox";
      attrs["aria-checked"] = s.info.marked ? "true" : "false";
    }
    return h("button", attrs, h("span", { class: "menu-label" }, t("sc." + id), status),
    row ? h("kbd", null, row.show[0]) : null);
  }

  function menuFlags(s) {
    var current = s.info ? s.info.flag : 0;
    var dots = [];
    for (var n = 1; n <= FLAG_COUNT; n++) {
      dots.push(h("button", {
        type: "button", role: "menuitemradio", class: "flag-dot flag-" + n,
        "aria-checked": current === n ? "true" : "false", "aria-label": flagName(n),
        title: flagName(n) + " (Ctrl+" + n + ")", "data-flag": n,
        onclick: function (event) {
          var which = Number(event.currentTarget.getAttribute("data-flag"));
          closeMenu(s, false);
          flagAction(which);
        }
      }, String(n)));
    }
    return h("div", { class: "menu-flags", role: "group", "aria-label": t("sc.flag") }, dots);
  }

  function menuKeys(event) {
    var buttons = Array.prototype.slice.call(event.currentTarget.querySelectorAll("button"));
    var index = buttons.indexOf(document.activeElement);
    var next = null;
    if (event.key === "ArrowDown") { next = (index + 1) % buttons.length; }
    else if (event.key === "ArrowUp") { next = (index - 1 + buttons.length) % buttons.length; }
    else if (event.key === "Home") { next = 0; }
    else if (event.key === "End") { next = buttons.length - 1; }
    else if (event.key === "Tab") { closeMenu(study, false); return; }
    if (next === null) { return; }
    event.preventDefault();
    buttons[next].focus();
  }

  function toggleMenu() {
    var s = study;
    if (!s || !s.card) { return false; }
    if (s.menu) { closeMenu(s, true); return undefined; }
    var items = [];
    MENU_GROUPS.forEach(function (group, index) {
      if (index > 0) { items.push(h("div", { class: "menu-sep", role: "separator" })); }
      group.forEach(function (id) {
        items.push(id === "flags" ? menuFlags(s) : menuItem(s, id));
      });
    });
    s.menu = h("div", {
      class: "more-menu", role: "menu", "aria-label": t("study.more"), onkeydown: menuKeys
    }, items);
    s.tools.append(s.menu);
    s.moreButton.setAttribute("aria-expanded", "true");
    s.menu.querySelector("button").focus();
    return undefined;
  }

  document.addEventListener("pointerdown", function (event) {
    var s = study;
    if (s && s.menu && !s.menu.contains(event.target) && !s.moreButton.contains(event.target)) {
      closeMenu(s, false);
    }
  });

  /* Shortcut help: the whole table with the status of each Anki key. */
  var shortcutsDialog = $("shortcuts-dialog");
  var GROUPS = ["review", "card", "audio", "app"];

  function statusBadge(status) {
    return h("span", { class: "status status-" + status }, t("shortcuts.status." + status));
  }

  function renderShortcuts() {
    var rows = shortcuts.TABLE;
    var table = h("table", { class: "sc-table" },
      h("thead", null, h("tr", null,
        h("th", { scope: "col" }, t("shortcuts.col.key")),
        h("th", { scope: "col" }, t("shortcuts.col.action")),
        h("th", { scope: "col" }, t("shortcuts.col.status")))),
      GROUPS.map(function (group) {
        return h("tbody", null,
          h("tr", { class: "sc-group" },
            h("th", { colspan: "3", scope: "rowgroup" }, t("shortcuts.group." + group))),
          rows.filter(function (row) { return row.group === group; }).map(function (row) {
            return h("tr", null,
              h("td", { class: "sc-keys" }, shortcuts.shownKeys(row).map(function (key) {
                return h("kbd", null, key);
              })),
              h("td", null, t("sc." + row.id),
                row.id === "rate" ? h("small", { class: "sc-note" }, t("shortcuts.rateNote")) : null),
              h("td", null, statusBadge(row.status)));
          }));
      }));
    $("shortcuts-body").replaceChildren(table);
  }

  function openShortcuts() {
    if (settingsDialog.open) { settingsDialog.close(); }
    renderShortcuts();
    openDialog(shortcutsDialog, "shortcuts-title");
  }
  $("open-shortcuts").addEventListener("click", openShortcuts);
  $("shortcuts-x").addEventListener("click", function () { shortcutsDialog.close(); });
  closeOnBackdrop(shortcutsDialog, function () { return false; });

  /* ---------- keyboard ---------- */

  function plannedToast() { toast(t("toast.planned")); }
  function unsupportedToast() { toast(t("toast.unsupported")); }

  // Planned and unsupported keys only answer with a toast, and only on a study card.
  function withCard(fn) {
    return function (arg) {
      if (!study || !study.card) { return false; }
      return fn(arg);
    };
  }

  // What each row of the shortcut table does. A handler returns false when the key does not
  // apply right now, so the browser keeps it.
  var HANDLERS = {
    enter: function () {
      var s = study;
      if (!s || !s.card) { return false; }
      if (!s.revealed) { reveal(); } else { rate(3); }   // Anki: the answer side rates Good
      return undefined;
    },
    rate: withCard(function (ease) { rate(ease); }),
    undo: undoAction,
    menu: toggleMenu,
    card_info: function () { return openInfo(false); },
    prev_card_info: function () { return openInfo(true); },
    options: withCard(function () { openSettingsDialog(); }),
    edit: openEdit,
    create_copy: copyNote,
    delete_note: openDelete,
    replay_audio: withCard(plannedToast),
    audio_pause: withCard(plannedToast),
    audio_back: withCard(plannedToast),
    audio_forward: withCard(plannedToast),
    auto_advance: withCard(plannedToast),
    replay_recorded: withCard(unsupportedToast),
    record_voice: withCard(unsupportedToast),
    flag: flagAction,
    mark: markAction,
    bury_note: function () { return queueAction("bury", { scope: "note" }, "toast.buryNote"); },
    bury_card: function () { return queueAction("bury", { scope: "card" }, "toast.buryCard"); },
    suspend_note: function () {
      return queueAction("suspend", { scope: "note" }, "toast.suspendNote");
    },
    suspend_card: function () {
      return queueAction("suspend", { scope: "card" }, "toast.suspendCard");
    },
    forget: function () { return queueAction("forget", {}, "toast.forgot"); },
    set_due: openDue,
    help: function () { openShortcuts(); },
    back: function () {
      if (study && study.menu) { closeMenu(study, true); } else { goDecks(); }
    }
  };

  function runKey(id, arg) {
    var handler = HANDLERS[id];
    return handler ? handler(arg) : false;
  }

  document.addEventListener("keydown", function (event) {
    var ctx = { view: study ? "study" : "decks", face: study && study.revealed ? "answer" : "question" };
    var hit = shortcuts.resolve(event, ctx);
    if (!hit) { return; }
    if (study && study.menu && hit.id !== "menu" && hit.id !== "back") { closeMenu(study, false); }
    if (runKey(hit.id, hit.arg) !== false) { event.preventDefault(); }
  });

  // A click on the card moves the focus into its frame, where this page gets no keys. The
  // focus goes back to the page, unless the person is moving through the page with Tab.
  var tabbing = false;
  document.addEventListener("keydown", function (event) {
    if (event.key === "Tab") { tabbing = true; }
  }, true);
  document.addEventListener("pointerdown", function () { tabbing = false; }, true);
  window.addEventListener("blur", function () {
    window.setTimeout(function () {
      var active = document.activeElement;
      var typing = !!study && (study.frameTyping === true || study.hasTypeIn === true);
      if (!tabbing && !typing && active && active.classList && active.classList.contains("card-frame")) {
        main.focus({ preventScroll: true });
      }
    }, 0);
  });

  /* ---------- dialogs ---------- */

  function openDialog(dialog, titleId) {
    if (!dialog.open) { dialog.showModal(); }
    // The title takes the first focus, so no control starts with a heavy ring.
    $(titleId).focus({ preventScroll: true });
  }

  // A click on the backdrop closes the dialog. The press must also start on the backdrop, so
  // that dragging a text selection out of the box does not close it.
  function closeOnBackdrop(dialog, isBlocked) {
    var pressedOutside = false;
    function outside(event) {
      var box = dialog.getBoundingClientRect();
      return event.target === dialog && (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom);
    }
    dialog.addEventListener("pointerdown", function (event) { pressedOutside = outside(event); });
    dialog.addEventListener("click", function (event) {
      var close = pressedOutside && outside(event) && !isBlocked();
      pressedOutside = false;
      if (close) { dialog.close(); }
    });
  }

  /* ---------- import dialog ---------- */

  var importDialog = $("import-dialog");
  var importBusy = false;
  var pathInput = $("import-path");
  var pathGo = $("import-path-go");
  var pathError = $("import-path-error");

  function syncPathField() {
    pathGo.disabled = pathInput.value.trim() === "";
    pathError.hidden = true;
    pathInput.removeAttribute("aria-invalid");
  }

  function resetImport() {
    $("import-start").hidden = false;
    hideImportWorking();
    $("import-error").hidden = true;
    $("import-result").hidden = true;
    $("import-file").value = "";
    importBusy = false;
    $("import-close").disabled = false;
    $("import-x").disabled = false;
    syncPathField();
  }

  function openImport() {
    resetImport();
    openDialog(importDialog, "import-title");
  }

  // While the file goes up, the box keeps the height of the start area, so the dialog does
  // not shrink. The file name and size come in as text.
  function hideImportWorking() {
    $("import-working").hidden = true;
    $("import-working").style.minHeight = "";
    $("import-working-text").textContent = "";
    $("import-file-name").textContent = "";
  }

  function setImportBusy(busy, name, size) {
    importBusy = busy;
    var working = $("import-working");
    if (busy) {
      $("import-working-text").textContent = t("import.working");
      working.style.minHeight = $("import-start").offsetHeight + "px";
      $("import-file-name").textContent = size === null || size === undefined
        ? name : name + " (" + formatSize(size) + ")";
    } else {
      hideImportWorking();
    }
    $("import-start").hidden = busy;
    working.hidden = !busy;
    $("import-error").hidden = true;
    $("import-result").hidden = true;
    $("import-close").disabled = busy;
    $("import-x").disabled = busy;
  }

  function showImportError(error, message) {
    importBusy = false;
    hideImportWorking();
    $("import-start").hidden = false;
    $("import-close").disabled = false;
    $("import-x").disabled = false;
    var box = $("import-error");
    var parts = [h("p", null, t("import.failed"))];
    if (message) {
      parts.push(h("p", null, message));
    } else if (error instanceof ApiError && error.code === "import_failed") {
      if (error.serverMessage) { parts.push(h("p", null, error.serverMessage)); }
      if (error.detail && error.detail.code) {
        parts.push(h("p", { class: "small" }, t("import.code", { code: error.detail.code })));
      }
    } else {
      parts.push(h("p", null, errorText(error)));
    }
    box.replaceChildren(icon("alert"), h("div", null, parts));
    box.hidden = false;
  }

  function formatLabel(code) {
    var key = "fmt." + code;
    return window.srI18n.has(key) ? t(key) : code;
  }

  function importSentence(added) {
    if (added === 0) { return t("import.sum.none"); }
    if (added === 1) { return t("import.sum.added1"); }
    return t("import.sum.added", { n: fmtNum(added) });
  }

  function showImportResult(result) {
    importBusy = false;
    hideImportWorking();
    $("import-close").disabled = false;
    $("import-x").disabled = false;
    $("import-start").hidden = true;
    var box = $("import-result");
    var decks = result.decks || [];
    var tiles = [
      ["import.added", result.notes_added], ["import.skipped", result.notes_skipped],
      ["import.updated", result.notes_updated], ["import.media", result.media_added]
    ];
    var parts = [
      h("div", { class: "result-head" },
        h("span", { class: "done-mark", "aria-hidden": "true" }, checkMark()),
        h("div", null,
          h("p", { class: "result-sentence" }, importSentence(result.notes_added)),
          h("p", { class: "result-format muted small" },
            t("import.format") + ": " + formatLabel(result.source_format)))),
      h("ul", { class: "stats" }, tiles.map(function (tile) {
        return h("li", { class: "stat" + (tile[1] === 0 ? " zero" : "") },
          h("b", null, fmtNum(tile[1])), h("span", null, t(tile[0])));
      }))
    ];
    if (decks.length > 0) {
      parts.push(h("ul", { class: "chips", "aria-label": t("import.decks") },
        decks.map(function (name) { return h("li", { class: "chip" }, name); })));
    }
    var warnings = result.warnings || [];
    if (warnings.length > 0) {
      var list = h("ul", { class: "warn-list" });
      warnings.forEach(function (w) {
        var key = "import.warn." + w.code;
        var raw = w.code + ": " + w.message + (w.source_ref ? " (" + w.source_ref + ")" : "");
        list.append(h("li", null,
          h("span", null, t(window.srI18n.has(key) ? key : "import.warn.unknown")),
          h("details", { class: "warn-raw" },
            h("summary", null, t("import.warn.raw")), h("code", null, raw))));
      });
      parts.push(h("details", { class: "notice warn warn-details" },
        h("summary", null, t("import.warnings", { n: fmtNum(warnings.length) })), list));
    }
    var buttons = h("div", { class: "row" },
      h("button", { type: "button", class: "btn", onclick: resetImport }, t("import.another")));
    parts.push(buttons);
    box.replaceChildren.apply(box, parts);
    box.hidden = false;
    refreshDecks(decks.length === 1 ? decks[0] : null, buttons);
  }

  // Reload the deck list behind the dialog. With one imported deck, add a study button.
  function refreshDecks(importedName, buttons) {
    fetchDecks().then(function (list) {
      if (!study) { renderDecks(list); }
      if (importedName === null || !buttons.isConnected) { return; }
      var deck = list.filter(function (item) { return item.name === importedName; })[0];
      if (!deck) { return; }
      buttons.prepend(h("button", {
        type: "button", class: "btn primary",
        onclick: function () {
          importDialog.close();
          window.location.hash = "#/study/" + encodeURIComponent(deck.deck_id);
        }
      }, icon("play"), t("import.study")));
    }, function () { /* the list is reloaded the next time it is opened */ });
  }

  function runImport(promise) {
    promise.then(showImportResult, showImportError);
  }

  function importFile(file) {
    if (!file || importBusy) { return; }
    if (file.size > MAX_UPLOAD_MIB * 1024 * 1024) {
      showImportError(null, t("import.tooBig", { max: MAX_UPLOAD_MIB }));
      return;
    }
    setImportBusy(true, file.name, file.size);
    runImport(request("POST", "/api/import/upload?name=" + encodeURIComponent(file.name),
      { file: file }));
  }

  $("import-file").addEventListener("change", function (event) {
    importFile(event.target.files && event.target.files[0]);
  });

  pathInput.addEventListener("input", syncPathField);
  pathGo.addEventListener("click", function () {
    var value = pathInput.value.trim();
    if (!value || importBusy) { return; }
    setImportBusy(true, value, null);
    runImport(request("POST", "/api/import", { json: { path: value } }));
  });
  pathInput.addEventListener("keydown", function (event) {
    if (event.key !== "Enter") { return; }
    event.preventDefault();
    if (pathInput.value.trim() === "") {
      pathError.textContent = t("import.pathEmpty");
      pathError.hidden = false;
      pathInput.setAttribute("aria-invalid", "true");
    } else {
      pathGo.click();
    }
  });

  var dropzone = $("dropzone");
  ["dragenter", "dragover"].forEach(function (name) {
    dropzone.addEventListener(name, function (event) {
      event.preventDefault();
      dropzone.classList.add("over");
    });
  });
  ["dragleave", "drop"].forEach(function (name) {
    dropzone.addEventListener(name, function (event) {
      event.preventDefault();
      // Moving over a child of the zone also fires dragleave; the zone stays lit then.
      if (name === "dragleave" && dropzone.contains(event.relatedTarget)) { return; }
      dropzone.classList.remove("over");
    });
  });
  dropzone.addEventListener("drop", function (event) {
    var files = event.dataTransfer && event.dataTransfer.files;
    importFile(files && files[0]);
  });

  // A file dropped anywhere else must not make the browser open it and leave the app.
  ["dragover", "drop"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      event.preventDefault();
      if (name === "dragover" && event.dataTransfer && event.target.closest &&
          !event.target.closest("#dropzone")) {
        event.dataTransfer.dropEffect = "none";
      }
    });
  });

  $("import-close").addEventListener("click", function () { importDialog.close(); });
  $("import-x").addEventListener("click", function () { importDialog.close(); });
  importDialog.addEventListener("cancel", function (event) {
    if (importBusy) { event.preventDefault(); }
  });
  closeOnBackdrop(importDialog, function () { return importBusy; });
  $("open-import").addEventListener("click", openImport);

  /* ---------- settings dialog ---------- */

  var settingsDialog = $("settings-dialog");

  function checkRadio(groupId, value) {
    var inputs = document.querySelectorAll("#" + groupId + " input");
    inputs.forEach(function (input) { input.checked = input.value === value; });
  }

  function openSettingsDialog() {
    checkRadio("set-lang", settings.lang);
    checkRadio("set-theme", settings.theme);
    renderKeyFields();
    openDialog(settingsDialog, "settings-title");
  }

  /* Rating keys: one box per rating. A box takes the next key that is pressed in it. */
  var keyError = $("set-keys-error");

  function showKeyError(ease, why) {
    keyError.textContent = t("settings.key." + why);
    keyError.hidden = false;
    $("set-key-" + ease).setAttribute("aria-invalid", "true");
  }

  function renderKeyFields() {
    var keys = shortcuts.answerKeys();
    keyError.hidden = true;
    var fields = [1, 2, 3, 4].map(function (ease) {
      var input = h("input", {
        type: "text", id: "set-key-" + ease, class: "key-input input",
        readonly: true, value: keys[ease - 1], autocomplete: "off", spellcheck: "false"
      });
      input.addEventListener("keydown", function (event) { onKeyField(event, ease, input); });
      return h("label", { class: "key-field" },
        h("span", null, t(RATING_KEYS[ease - 1])), input);
    });
    var reset = h("button", {
      type: "button", class: "btn sm", onclick: function () {
        shortcuts.resetAnswerKeys();
        renderKeyFields();
      }
    }, t("settings.answerKeysReset"));
    $("set-keys").replaceChildren.apply($("set-keys"), fields.concat([reset]));
  }

  function onKeyField(event, ease, input) {
    if (event.ctrlKey || event.metaKey || event.altKey) { return; }
    if (event.key === "Tab" || event.key === "Escape" || event.key === "Shift") { return; }
    event.preventDefault();
    input.removeAttribute("aria-invalid");
    keyError.hidden = true;
    var why = shortcuts.checkAnswerKey(ease, event.key);
    if (why) {
      if (event.key.length === 1 || event.key === "Process") { showKeyError(ease, why); }
      return;
    }
    shortcuts.setAnswerKey(ease, event.key);
    input.value = shortcuts.answerKeys()[ease - 1];
  }

  $("open-settings").addEventListener("click", openSettingsDialog);
  $("settings-shortcuts").addEventListener("click", openShortcuts);
  // The dialog and the language and theme choices of the top bar (chrome.js) set the same two
  // values. Each one saves the choice and fires "sunreeview:prefs"; every listener reads it back.
  var PREFS_EVENT = "sunreeview:prefs";
  $("set-lang").addEventListener("change", function (event) {
    storageSet("sunreeview.lang", event.target.value);
    window.dispatchEvent(new CustomEvent(PREFS_EVENT));
  });
  $("set-theme").addEventListener("change", function (event) {
    storageSet("sunreeview.theme", event.target.value);
    window.dispatchEvent(new CustomEvent(PREFS_EVENT));
  });
  window.addEventListener(PREFS_EVENT, function () {
    var lang = storageGet("sunreeview.lang") || "auto";
    var theme = storageGet("sunreeview.theme") || "auto";
    var langChanged = lang !== settings.lang;
    settings.lang = lang;
    settings.theme = theme;
    checkRadio("set-lang", lang);
    checkRadio("set-theme", theme);
    applyTheme();
    if (langChanged) {
      applyLanguage();
      renderKeyFields();
      route();
    }
  });
  $("settings-x").addEventListener("click", function () { settingsDialog.close(); });
  closeOnBackdrop(settingsDialog, function () { return false; });

  /* ---------- start ---------- */

  function syncTopbar() {
    topbar.classList.toggle("scrolled", window.scrollY > 4);
  }
  window.addEventListener("scroll", syncTopbar, { passive: true });

  mountIcons();
  applyLanguage();
  applyTheme();
  syncTopbar();
  window.addEventListener("hashchange", route);
  route();
  // The top bar of the other pages links to "/#/settings": open the dialog, keep the deck list.
  if (window.location.hash === "#/settings") {
    window.history.replaceState(null, "", "/#/");
    openSettingsDialog();
  }
})();
