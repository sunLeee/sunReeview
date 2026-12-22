/* sunReeview notes browser: search, list, edit panel, bulk actions.
 *
 * Plain JavaScript, no build step, no library. Every server string goes into the page with
 * textContent. Note fields are HTML written by the user; they are edited in the rich editor
 * (SrEditor) and shown as a card only inside a sandboxed iframe with an opaque origin.
 * The CSP forbids inline scripts and style attributes, so all looks come from notes.css.
 */
"use strict";

(function () {
  /* ---------- text (own table; the shared i18n.js is not used) ---------- */

  var STR = {
    ko: {
      "skip": "본문으로 건너뛰기", "nav.decks": "덱", "nav.stats": "통계",
      "title": "노트", "common.close": "닫기", "common.cancel": "취소", "common.ok": "확인",
      "search.label": "검색식", "search.placeholder": "예: deck:영어 tag:중요 -is:suspended",
      "search.go": "검색", "deck": "덱", "deck.all": "모든 덱", "sort": "정렬",
      "sort.created": "만든 날짜", "sort.field": "정렬 필드", "sort.due": "복습 예정",
      "sort.ivl": "간격", "sort.random": "무작위",
      "dir.asc": "오름차순", "dir.desc": "내림차순", "dir.label": "정렬 방향: {d}",
      "help.btn": "문법", "help.label": "검색식 도움말", "help.title": "검색식 문법",
      "help.intro": "예시를 누르면 검색창에 들어갑니다. 띄어쓰기는 AND입니다.",
      "help.col.syntax": "식", "help.col.meaning": "뜻",
      "err.search": "검색식 오류", "err.search.at": "{n}번째 글자 근처입니다.",
      "err.generic": "요청을 처리하지 못했습니다.", "err.network": "앱에 연결할 수 없습니다.",
      "err.unsupported": "이 앱은 아직 노트 기능을 제공하지 않습니다.",
      "err.notfound": "노트를 찾을 수 없습니다. 이미 삭제되었을 수 있습니다.",
      "count.some": "노트 {total}개 중 {from}-{to}번째", "count.none": "맞는 노트가 없습니다.",
      "count.loading": "불러오는 중...", "count.selected": "{n}개 선택됨",
      "list.title": "노트 목록", "list.selectAll": "이 페이지 모두 선택", "list.selectRow": "노트 선택",
      "list.hint": "위아래 화살표로 이동하고, Space로 선택하고, Enter로 편집합니다. Shift를 누르고 누르면 범위를 고릅니다.",
      "col.field": "정렬 필드", "col.deck": "덱", "col.type": "노트 유형", "col.tags": "태그",
      "col.cards": "카드", "col.due": "예정", "col.ivl": "간격",
      "empty.title": "노트가 없습니다", "empty.body": "노트를 추가하거나 검색식을 바꿔 보세요.",
      "empty.nomatch": "검색에 맞는 노트가 없습니다", "empty.nomatch.body": "검색식을 줄이거나 도움말을 확인해 보세요.",
      "state.new": "새", "state.learn": "학습", "state.review": "복습", "state.relearn": "재학습",
      "state.suspended": "정지", "state.buried": "묻음", "flag": "깃발 {n}",
      "ivl.days": "{n}일", "due.none": "-",
      "pager.label": "페이지", "pager.prev": "이전", "pager.next": "다음", "pager.size": "페이지당",
      "pager.info": "{p} / {n} 쪽",
      "bulk.count": "{n}개 선택됨", "bulk.tag": "태그", "bulk.deck": "이동할 덱",
      "bulk.addTag": "태그 추가", "bulk.removeTag": "태그 제거", "bulk.move": "덱 이동",
      "bulk.suspend": "정지", "bulk.unsuspend": "정지 해제", "bulk.delete": "삭제",
      "bulk.clear": "선택 해제", "bulk.needTag": "태그를 입력하세요.",
      "bulk.done": "{n}개 노트를 바꿨습니다.",
      "bulk.confirm.title": "노트 {n}개를 삭제할까요?",
      "bulk.confirm.text": "노트 파일은 휴지통으로 옮겨집니다. 카드의 학습 기록은 남습니다.",
      "edit.title": "노트 편집", "edit.new": "새 노트", "edit.tags": "태그", "edit.deck": "덱",
      "edit.save": "저장", "edit.revert": "되돌리기", "edit.delete": "삭제",
      "edit.meta": "{type} · 만든 날 {created}", "edit.saved": "저장했습니다.",
      "edit.dirty": "저장하지 않은 변경이 있습니다.",
      "edit.tagPh": "태그 입력 후 Enter", "edit.tagRemove": "태그 {t} 지우기",
      "edit.discard.title": "저장하지 않고 닫을까요?",
      "edit.discard.text": "저장하지 않은 변경이 사라집니다.", "edit.discard.yes": "버리고 닫기",
      "edit.discard.no": "계속 편집",
      "del.title": "이 노트를 삭제할까요?",
      "del.text": "노트 파일은 휴지통으로 옮겨집니다. 카드의 학습 기록은 로그에 남습니다.",
      "del.yes": "삭제", "del.no": "취소", "del.done": "노트를 휴지통으로 옮겼습니다.",
      "img.fail": "이미지를 올리지 못했습니다. png, jpg, gif, webp 만 되고 8MB 이하여야 합니다.",
      "preview.title": "카드 미리보기", "preview.note": "저장된 내용을 보여 줍니다.",
      "preview.card": "카드", "preview.side": "면", "preview.q": "앞면", "preview.a": "뒷면",
      "preview.frame": "카드 미리보기", "preview.err": "미리보기를 불러오지 못했습니다.",
      "add.open": "노트 추가", "add.title": "노트 추가", "add.type": "노트 유형", "add.deck": "덱",
      "add.tagsPh": "공백으로 구분", "newdeck.open": "새 덱", "newdeck.label": "새 덱 이름", "newdeck.make": "만들기",
      "newdeck.ph": "예: 1단원 (하위 덱은 :: 로 구분)", "newdeck.done": "덱을 만들었습니다: {name}",
      "newdeck.empty": "덱 이름을 입력하세요.",
      "add.more": "추가 후 계속", "add.submit": "추가",
      "add.done": "노트를 추가했습니다.", "add.empty": "필드를 하나 이상 채우세요.",
      "add.cloze": "cloze 유형입니다. 글을 고르고 Ctrl+Shift+C 를 누르면 빈칸이 됩니다."
    },
    en: {
      "skip": "Skip to content", "nav.decks": "Decks", "nav.stats": "Stats",
      "title": "Notes", "common.close": "Close", "common.cancel": "Cancel", "common.ok": "OK",
      "search.label": "Search expression", "search.placeholder": "e.g. deck:French tag:hard -is:suspended",
      "search.go": "Search", "deck": "Deck", "deck.all": "All decks", "sort": "Sort",
      "sort.created": "Created", "sort.field": "Sort field", "sort.due": "Due",
      "sort.ivl": "Interval", "sort.random": "Random",
      "dir.asc": "Ascending", "dir.desc": "Descending", "dir.label": "Sort direction: {d}",
      "help.btn": "Syntax", "help.label": "Search syntax help", "help.title": "Search syntax",
      "help.intro": "Click an example to put it in the search box. A space means AND.",
      "help.col.syntax": "Syntax", "help.col.meaning": "Meaning",
      "err.search": "Search error", "err.search.at": "Near character {n}.",
      "err.generic": "The request could not be completed.", "err.network": "Cannot reach the app.",
      "err.unsupported": "This app does not offer notes yet.",
      "err.notfound": "That note was not found. It may have been deleted.",
      "count.some": "Notes {from}-{to} of {total}", "count.none": "No notes match.",
      "count.loading": "Loading...", "count.selected": "{n} selected",
      "list.title": "Note list", "list.selectAll": "Select all on this page", "list.selectRow": "Select note",
      "list.hint": "Use the arrow keys to move, Space to select and Enter to edit. Shift-click selects a range.",
      "col.field": "Sort field", "col.deck": "Deck", "col.type": "Note type", "col.tags": "Tags",
      "col.cards": "Cards", "col.due": "Due", "col.ivl": "Interval",
      "empty.title": "No notes yet", "empty.body": "Add a note or change the search.",
      "empty.nomatch": "No note matches the search", "empty.nomatch.body": "Shorten the search or check the syntax help.",
      "state.new": "New", "state.learn": "Learn", "state.review": "Review", "state.relearn": "Relearn",
      "state.suspended": "Suspended", "state.buried": "Buried", "flag": "Flag {n}",
      "ivl.days": "{n} d", "due.none": "-",
      "pager.label": "Pages", "pager.prev": "Previous", "pager.next": "Next", "pager.size": "Per page",
      "pager.info": "Page {p} of {n}",
      "bulk.count": "{n} selected", "bulk.tag": "Tag", "bulk.deck": "Deck to move to",
      "bulk.addTag": "Add tag", "bulk.removeTag": "Remove tag", "bulk.move": "Move",
      "bulk.suspend": "Suspend", "bulk.unsuspend": "Unsuspend", "bulk.delete": "Delete",
      "bulk.clear": "Clear selection", "bulk.needTag": "Enter a tag.",
      "bulk.done": "Changed {n} notes.",
      "bulk.confirm.title": "Delete {n} notes?",
      "bulk.confirm.text": "The note files move to the trash. The study history of their cards stays.",
      "edit.title": "Edit note", "edit.new": "New note", "edit.tags": "Tags", "edit.deck": "Deck",
      "edit.save": "Save", "edit.revert": "Revert", "edit.delete": "Delete",
      "edit.meta": "{type} · created {created}", "edit.saved": "Saved.",
      "edit.dirty": "There are unsaved changes.",
      "edit.tagPh": "Type a tag, press Enter", "edit.tagRemove": "Remove tag {t}",
      "edit.discard.title": "Close without saving?",
      "edit.discard.text": "Your unsaved changes will be lost.", "edit.discard.yes": "Discard and close",
      "edit.discard.no": "Keep editing",
      "del.title": "Delete this note?",
      "del.text": "The note file moves to the trash. The study history of its cards stays in the log.",
      "del.yes": "Delete", "del.no": "Cancel", "del.done": "The note moved to the trash.",
      "img.fail": "The image could not be uploaded. Only png, jpg, gif and webp up to 8 MB.",
      "preview.title": "Card preview", "preview.note": "Shows the saved content.",
      "preview.card": "Card", "preview.side": "Side", "preview.q": "Front", "preview.a": "Back",
      "preview.frame": "Card preview", "preview.err": "The preview could not be loaded.",
      "add.open": "Add note", "add.title": "Add note", "add.type": "Note type", "add.deck": "Deck",
      "add.tagsPh": "separated by spaces", "newdeck.open": "New deck", "newdeck.label": "New deck name", "newdeck.make": "Create",
      "newdeck.ph": "e.g. Unit 1 (use :: for a sub deck)", "newdeck.done": "Deck created: {name}",
      "newdeck.empty": "Type a deck name.",
      "add.more": "Add and keep open", "add.submit": "Add",
      "add.done": "Note added.", "add.empty": "Fill in at least one field.",
      "add.cloze": "This is a cloze type. Select text and press Ctrl+Shift+C to make a blank."
    }
  };

  /* Search syntax table: [example, ko, en]. */
  var SYNTAX = [
    ["dog cat", "둘 다 들어 있음 (AND)", "Both words (AND)"],
    ["dog or cat", "둘 중 하나 (OR)", "Either word (OR)"],
    ["-cat", "cat이 없음 (부정)", "Not cat (negation)"],
    ["(dog or cat) -bird", "괄호로 묶기", "Grouping with parentheses"],
    ["\"a dog\"", "구절 그대로", "Exact phrase"],
    ["d_g, dog*", "_ 한 글자, * 여러 글자", "_ one character, * any run"],
    ["front:dog, front:*", "필드 지정 (front:* 는 비어 있지 않음)", "Field search (front:* is non-empty)"],
    ["deck:영어, deck:영어::*", "덱 (하위 덱 포함, 와일드카드)", "Deck (with subdecks, wildcards)"],
    ["tag:중요, tag:none", "태그 (하위 태그 포함), 태그 없음", "Tag (with children), untagged"],
    ["note:Basic", "노트 유형", "Note type"],
    ["card:1, card:Forward", "카드 번호 또는 템플릿 이름", "Template number or name"],
    ["is:new is:learn is:review", "카드 상태", "Card state"],
    ["is:due is:suspended is:buried", "오늘 복습, 정지, 묻음", "Due today, suspended, buried"],
    ["flag:0 ... flag:7", "깃발 (0은 없음)", "Flag (0 is none)"],
    ["added:7", "최근 7일에 추가", "Added in the last 7 days"],
    ["rated:7, rated:7:1", "최근 7일에 답함 (평점 지정 가능)", "Answered in 7 days (optional rating)"],
    ["prop:ivl>=21", "속성: ivl, due, reps, lapses, ease", "Property: ivl, due, reps, lapses, ease"],
    ["dupe:ID,텍스트", "같은 첫 필드의 노트", "Notes with the same first field"],
    ["nc:uber", "악센트 무시", "Ignore accents"],
    ["re:\\d{3}", "정규식 (시간 제한 있음)", "Regular expression (time limited)"],
    ["\\*, \\_, \\\"", "특수 글자 이스케이프", "Escape special characters"]
  ];

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }

  /* Korean is the default; "auto" is English only when the browser asks for English. */
  function detectLang() {
    var saved = storageGet("sunreeview.lang");
    if (saved === "ko" || saved === "en") { return saved; }
    var first = String((navigator.languages && navigator.languages[0]) || navigator.language || "ko");
    return first.toLowerCase().indexOf("en") === 0 ? "en" : "ko";
  }

  var lang = detectLang();
  var theme = storageGet("sunreeview.theme");
  if (theme === "light" || theme === "dark") {
    document.documentElement.setAttribute("data-theme", theme);
  }

  function t(key, vars) {
    var text = STR[lang][key];
    if (text === undefined) { text = STR.en[key]; }
    if (text === undefined) { return key; }
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, function (whole, name) {
        return vars[name] === undefined ? whole : String(vars[name]);
      });
    }
    return text;
  }

  /* ---------- small helpers ---------- */

  function $(id) { return document.getElementById(id); }

  function h(tag, props) {
    var el = document.createElement(tag);
    var entries = Object.entries(props || {});
    for (var i = 0; i < entries.length; i++) {
      var key = entries[i][0], value = entries[i][1];
      if (value === null || value === undefined || value === false) { continue; }
      if (key === "text") { el.textContent = value; }
      else if (key === "class") { el.className = value; }
      else if (key.indexOf("on") === 0) { el.addEventListener(key.slice(2), value); }
      else if (value === true) { el.setAttribute(key, ""); }
      else { el.setAttribute(key, String(value)); }
    }
    for (var j = 2; j < arguments.length; j++) {
      var child = arguments[j];
      if (child === null || child === undefined || child === false) { continue; }
      el.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
    }
    return el;
  }

  function dayOf(stamp) {
    var m = /^\d{4}-\d{2}-\d{2}/.exec(String(stamp || ""));
    return m ? m[0] : String(stamp || "");
  }

  /* Reduce an HTML string to its text. DOMParser builds an inert document: no script runs. */
  function plainText(html) {
    if (!html) { return ""; }
    var withBreaks = String(html).replace(/<br\s*\/?>/gi, " ").replace(/<\/(div|p|li)>/gi, " ");
    var doc = new DOMParser().parseFromString(withBreaks, "text/html");
    return (doc.body.textContent || "").replace(/\s+/g, " ").trim();
  }

  function announce(text) {
    var live = $("live");
    live.textContent = "";
    window.setTimeout(function () { live.textContent = text; }, 30);
  }

  // A message stays while the pointer or the keyboard focus is on it. An error never goes
  // away by itself (WCAG 2.2.1): the user closes it. The same text is shown once.
  var TOAST_MS = 4000;
  var TOAST_MAX = 3;

  function toast(text, isError) {
    var box = $("toasts");
    Array.prototype.slice.call(box.children).forEach(function (old) {
      if (old.getAttribute("data-text") === text) { old.remove(); }
    });
    var node;
    var timer = null;
    var left = TOAST_MS;
    var started = 0;
    function arm() {
      window.clearTimeout(timer);
      if (isError || node.matches(":hover, :focus-within")) { return; }
      started = Date.now();
      timer = window.setTimeout(function () { node.remove(); }, left);
    }
    function hold() {
      window.clearTimeout(timer);
      left = Math.max(1000, left - (started ? Date.now() - started : 0));
      started = 0;
    }
    var close = h("button", {
      type: "button", class: "toast-x", "aria-label": t("common.close"),
      onclick: function () { window.clearTimeout(timer); node.remove(); }
    }, "\u00d7");
    node = h("div", {
      class: "toast" + (isError ? " error" : ""), role: isError ? "alert" : null,
      "data-text": text
    }, h("span", { class: "toast-text", text: text }), close);
    node.addEventListener("mouseenter", hold);
    node.addEventListener("mouseleave", arm);
    node.addEventListener("focusin", hold);
    node.addEventListener("focusout", arm);
    box.appendChild(node);
    while (box.children.length > TOAST_MAX) { box.firstElementChild.remove(); }
    arm();
  }

  /* ---------- API ---------- */

  function ApiError(status, body) {
    this.status = status;
    var b = body || {};
    this.code = b.code || b.error || (status === 0 ? "network" : "internal_error");
    this.serverMessage = b.message || "";
    this.pos = typeof b.pos === "number" ? b.pos : null;
  }

  function request(method, url, json) {
    var init = { method: method, headers: {}, credentials: "same-origin" };
    if (json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(json);
    }
    return fetch(url, init).then(function (response) {
      return response.text().then(function (text) {
        var body = null;
        try { body = text ? JSON.parse(text) : null; } catch (e) { body = null; }
        if (!response.ok) { throw new ApiError(response.status, body); }
        return body;
      });
    }, function () { throw new ApiError(0, { code: "network" }); });
  }

  function errorText(error) {
    if (!(error instanceof ApiError)) { return t("err.generic"); }
    if (error.code === "network") { return t("err.network"); }
    if (error.status === 501) { return t("err.unsupported"); }
    if (error.status === 404) { return t("err.notfound"); }
    return error.serverMessage || t("err.generic");
  }

  /* ---------- state ---------- */

  var DEFAULTS = { q: "", deck: "", sort: "created", dir: "desc", limit: 50, offset: 0 };
  var S = {
    q: DEFAULTS.q, deck: DEFAULTS.deck, sort: DEFAULTS.sort, dir: DEFAULTS.dir,
    limit: DEFAULTS.limit, offset: 0,
    total: 0, items: [], decks: [], notetypes: null,
    selected: new Set(), anchor: -1, active: -1,
    loadNo: 0, tags: new Set(),
    edit: null /* { note, fields, tags, deck_id, isNew } */
  };

  function readHash() {
    var params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    if (params.has("q")) { S.q = params.get("q"); }
    if (params.has("deck")) { S.deck = params.get("deck"); }
    var sort = params.get("sort");
    if (sort && ["created", "field", "due", "ivl", "random"].indexOf(sort) >= 0) { S.sort = sort; }
    if (params.get("dir") === "asc" || params.get("dir") === "desc") { S.dir = params.get("dir"); }
    var limit = parseInt(params.get("limit") || "", 10);
    if (limit >= 1 && limit <= 500) { S.limit = limit; }
    var offset = parseInt(params.get("offset") || "", 10);
    if (offset >= 0) { S.offset = offset; }
  }

  function writeHash() {
    var params = new URLSearchParams();
    if (S.q) { params.set("q", S.q); }
    if (S.deck) { params.set("deck", S.deck); }
    if (S.sort !== DEFAULTS.sort) { params.set("sort", S.sort); }
    if (S.dir !== DEFAULTS.dir) { params.set("dir", S.dir); }
    if (S.limit !== DEFAULTS.limit) { params.set("limit", String(S.limit)); }
    if (S.offset) { params.set("offset", String(S.offset)); }
    var text = params.toString();
    try { window.history.replaceState(null, "", window.location.pathname + (text ? "#" + text : "")); }
    catch (e) { /* ignore */ }
  }

  function listUrl() {
    var params = new URLSearchParams();
    params.set("q", S.q);
    if (S.deck) { params.set("deck", S.deck); }
    params.set("sort", S.sort);
    params.set("dir", S.dir);
    params.set("limit", String(S.limit));
    params.set("offset", String(S.offset));
    return "/api/notes?" + params.toString();
  }

  /* ---------- static text ---------- */

  function applyStatic() {
    document.documentElement.lang = lang;
    document.title = t("title") + " - sunReeview";
    document.querySelectorAll("[data-n]").forEach(function (el) { el.textContent = t(el.getAttribute("data-n")); });
    document.querySelectorAll("[data-n-label]").forEach(function (el) { el.setAttribute("aria-label", t(el.getAttribute("data-n-label"))); });
    document.querySelectorAll("[data-n-ph]").forEach(function (el) { el.setAttribute("placeholder", t(el.getAttribute("data-n-ph"))); });
    document.querySelectorAll("[data-n-title]").forEach(function (el) { el.setAttribute("title", t(el.getAttribute("data-n-title"))); });
    $("check-all").setAttribute("aria-label", t("list.selectAll"));
    $("tags-label").textContent = t("edit.tags");
    renderHelp();
    renderDirButton();
    renderDeckSelects();
  }

  function renderDirButton() {
    var label = t(S.dir === "asc" ? "dir.asc" : "dir.desc");
    var btn = $("dir-btn");
    btn.textContent = S.dir === "asc" ? "▲" : "▼";
    btn.setAttribute("aria-label", t("dir.label", { d: label }));
    btn.setAttribute("title", label);
  }

  function renderHelp() {
    var body = $("help-body");
    body.replaceChildren();
    SYNTAX.forEach(function (row) {
      var example = h("button", { type: "button", class: "nb-example", text: row[0] });
      example.addEventListener("click", function () {
        var first = row[0].split(",")[0].split(" ... ")[0].trim();
        var input = $("q");
        input.value = (input.value ? input.value + " " : "") + first;
        input.focus();
      });
      body.appendChild(h("tr", null, h("td", null, example), h("td", { text: lang === "ko" ? row[1] : row[2] })));
    });
  }

  /* ---------- decks and note types ---------- */

  function fillDeckSelect(select, withAll, selected) {
    var keep = selected !== undefined ? selected : select.value;
    select.replaceChildren();
    if (withAll) { select.appendChild(h("option", { value: "", text: t("deck.all") })); }
    S.decks.forEach(function (deck) {
      select.appendChild(h("option", { value: deck.deck_id, text: deck.name }));
    });
    select.value = keep;
    if (select.selectedIndex < 0 && select.options.length) { select.selectedIndex = 0; }
  }

  function renderDeckSelects() {
    fillDeckSelect($("deck-sel"), true, S.deck);
    fillDeckSelect($("bulk-deck"), false);
    fillDeckSelect($("add-deck"), false);
    if (S.edit) { fillDeckSelect($("edit-deck"), false, S.edit.deck_id); }
  }

  function loadDecks() {
    return request("GET", "/api/decks").then(function (body) {
      S.decks = (body && body.decks) || [];
    }, function () { S.decks = []; });
  }

  function loadNotetypes() {
    if (S.notetypes) { return Promise.resolve(S.notetypes); }
    return request("GET", "/api/notetypes").then(function (list) {
      S.notetypes = Array.isArray(list) ? list : [];
      return S.notetypes;
    });
  }

  /* ---------- list ---------- */

  function rememberTags(notes) {
    notes.forEach(function (note) { (note.tags || []).forEach(function (tag) { S.tags.add(tag); }); });
    var list = $("tag-list");
    list.replaceChildren();
    Array.from(S.tags).sort().forEach(function (tag) { list.appendChild(h("option", { value: tag })); });
  }

  function showSearchError(error) {
    var box = $("search-error");
    var q = $("q");
    box.replaceChildren();
    if (!error) {
      box.hidden = true;
      q.removeAttribute("aria-invalid");
      return;
    }
    q.setAttribute("aria-invalid", "true");
    box.hidden = false;
    var title = error.code === "E_SEARCH" ? t("err.search") : t("err.generic");
    box.appendChild(h("p", null, h("strong", { text: title + ": " }), error.serverMessage || errorText(error)));
    if (error.code === "E_SEARCH" && error.pos !== null) {
      var text = S.q;
      var pos = Math.max(0, Math.min(error.pos, text.length));
      var end = Math.min(text.length, pos + 1);
      var shown = h("p", { class: "nb-errq" },
        h("code", null, text.slice(0, pos), h("mark", { text: text.slice(pos, end) || "␣" }), text.slice(end)));
      box.appendChild(shown);
      box.appendChild(h("p", { class: "small", text: t("err.search.at", { n: pos + 1 }) }));
      q.focus();
      try { q.setSelectionRange(pos, end); } catch (e) { /* ignore */ }
    }
  }

  function load(keepFocus) {
    var mine = ++S.loadNo;
    writeHash();
    $("count").textContent = t("count.loading");
    return request("GET", listUrl()).then(function (body) {
      if (mine !== S.loadNo) { return; }
      showSearchError(null);
      S.total = body.total || 0;
      S.items = body.items || [];
      if (S.items.length === 0 && S.total > 0 && S.offset > 0) {
        S.offset = Math.max(0, (Math.ceil(S.total / S.limit) - 1) * S.limit);
        return load(keepFocus);
      }
      var ids = new Set(S.items.map(function (n) { return n.note_id; }));
      S.selected.forEach(function (id) { if (!ids.has(id)) { S.selected.delete(id); } });
      rememberTags(S.items);
      if (S.active >= S.items.length) { S.active = S.items.length - 1; }
      if (S.active < 0 && S.items.length) { S.active = 0; }
      renderList(keepFocus);
    }, function (error) {
      if (mine !== S.loadNo) { return; }
      S.items = []; S.total = 0; S.selected.clear();
      showSearchError(error);
      renderList(false);
      $("count").textContent = errorText(error);
      $("empty").hidden = true;
    });
  }

  function stateLabel(card) {
    if (card.suspended) { return t("state.suspended"); }
    if (card.buried) { return t("state.buried"); }
    return t("state." + card.state);
  }

  function chipClass(card) {
    if (card.suspended) { return "chip st-susp"; }
    if (card.buried) { return "chip st-bury"; }
    return "chip st-" + (card.state === "relearn" ? "learn" : card.state);
  }

  function cardsCell(note) {
    var cell = h("td", { class: "c-cards" });
    (note.cards || []).forEach(function (card) {
      var label = stateLabel(card);
      var title = card.template + ": " + label + (card.flag ? ", " + t("flag", { n: card.flag }) : "");
      var chip = h("span", { class: chipClass(card), title: title }, h("span", { class: "visually-hidden", text: card.template + " " }), label);
      if (card.flag) { chip.appendChild(h("span", { class: "flag flag-" + card.flag, "aria-hidden": "true", text: "⚑" })); }
      cell.appendChild(chip);
    });
    return cell;
  }

  /* "2026-12-17T20:10" or "2026-12-17" in local time, written for the app language. */
  function formatDue(text) {
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/.exec(String(text));
    if (!m) { return String(text); }
    var when = new Date(+m[1], +m[2] - 1, +m[3], m[4] ? +m[4] : 0, m[5] ? +m[5] : 0);
    if (isNaN(when.getTime())) { return String(text); }
    var locale = lang === "ko" ? "ko-KR" : "en-GB";
    var out;
    try {
      out = when.toLocaleDateString(locale, { year: "numeric", month: "short", day: "numeric" });
      if (m[4]) {
        out += " " + when.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit", hour12: false });
      }
    } catch (e) { return String(text); }
    return out;
  }

  function dueText(note) {
    var dues = (note.cards || []).map(function (c) { return c.due; }).filter(function (d) { return d; });
    if (!dues.length) { return t("due.none"); }
    dues.sort();
    return formatDue(dues[0]);
  }

  function ivlText(note) {
    var max = 0;
    (note.cards || []).forEach(function (c) { if (c.ivl > max) { max = c.ivl; } });
    return max > 0 ? t("ivl.days", { n: max }) : t("due.none");
  }

  function renderRow(note, index) {
    var checkbox = h("input", {
      type: "checkbox", tabindex: "-1", "aria-label": t("list.selectRow") + ": " + plainText(note.sort_field).slice(0, 60)
    });
    checkbox.checked = S.selected.has(note.note_id);
    checkbox.addEventListener("click", function (event) {
      event.stopPropagation();
      selectAt(index, checkbox.checked, event.shiftKey);
    });
    var tags = h("td", { class: "c-tags" });
    (note.tags || []).forEach(function (tag) { tags.appendChild(h("span", { class: "tag", text: tag })); });
    var row = h("tr", {
      id: "row-" + index, role: "row", "data-id": note.note_id,
      tabindex: index === S.active ? "0" : "-1",
      "aria-selected": S.selected.has(note.note_id) ? "true" : "false"
    },
      h("td", { class: "c-check" }, checkbox),
      h("td", { class: "c-field" }, h("span", { class: "nb-sortfield", text: mathCell(note.sort_field) || "(empty)" })),
      h("td", { class: "c-deck", text: note.deck_name }),
      h("td", { class: "c-type", text: note.notetype_name }),
      tags,
      cardsCell(note),
      h("td", { class: "c-due", text: dueText(note) }),
      h("td", { class: "c-ivl", text: ivlText(note) })
    );
    if (window.SrMath && window.SrMath.render) { window.SrMath.render(row.querySelector(".nb-sortfield")); }
    if (S.selected.has(note.note_id)) { row.classList.add("is-selected"); }
    if (S.edit && !S.edit.isNew && S.edit.note.note_id === note.note_id) { row.classList.add("is-editing"); }
    row.addEventListener("click", function (event) {
      if (event.target.closest("input")) { return; }
      S.active = index;
      if (event.shiftKey) { selectAt(index, true, true); }
      else if (event.ctrlKey || event.metaKey) { selectAt(index, !S.selected.has(note.note_id), false); }
      else { openEditor(note.note_id); }
      focusRow(index);
    });
    return row;
  }

  function renderList(keepFocus) {
    var tbody = $("rows");
    var hadFocus = keepFocus && tbody.contains(document.activeElement);
    tbody.replaceChildren();
    S.items.forEach(function (note, i) { tbody.appendChild(renderRow(note, i)); });
    var first = S.total === 0 ? 0 : S.offset + 1;
    var last = S.offset + S.items.length;
    var text = S.total === 0 ? t("count.none") : t("count.some", { total: S.total, from: first, to: last });
    $("count").textContent = text;
    var empty = $("empty");
    empty.replaceChildren();
    if (S.items.length === 0) {
      var filtered = !!(S.q || S.deck);
      empty.appendChild(h("h2", { text: t(filtered ? "empty.nomatch" : "empty.title") }));
      empty.appendChild(h("p", { text: t(filtered ? "empty.nomatch.body" : "empty.body") }));
    }
    empty.hidden = S.items.length > 0;
    $("grid").hidden = S.items.length === 0;
    var pages = Math.max(1, Math.ceil(S.total / S.limit));
    var page = Math.floor(S.offset / S.limit) + 1;
    $("page-info").textContent = t("pager.info", { p: page, n: pages });
    $("prev-btn").disabled = S.offset <= 0;
    $("next-btn").disabled = S.offset + S.limit >= S.total;
    $("limit-sel").value = String(S.limit);
    renderSelection();
    if (hadFocus && S.active >= 0) { focusRow(S.active); }
  }

  /* ---------- selection ---------- */

  function renderSelection() {
    var rows = $("rows").children;
    for (var i = 0; i < rows.length; i++) {
      var id = S.items[i].note_id;
      var on = S.selected.has(id);
      rows[i].classList.toggle("is-selected", on);
      rows[i].setAttribute("aria-selected", on ? "true" : "false");
      var box = rows[i].querySelector("input[type=checkbox]");
      if (box) { box.checked = on; }
    }
    var all = $("check-all");
    all.checked = S.items.length > 0 && S.selected.size === S.items.length;
    all.indeterminate = S.selected.size > 0 && S.selected.size < S.items.length;
    var bar = $("bulk-bar");
    var was = bar.hidden;
    bar.hidden = S.selected.size === 0;
    $("bulk-count").textContent = t("bulk.count", { n: S.selected.size });
    if (was !== bar.hidden || S.selected.size) { announce(S.selected.size ? t("count.selected", { n: S.selected.size }) : ""); }
  }

  function selectAt(index, on, range) {
    if (index < 0 || index >= S.items.length) { return; }
    if (range && S.anchor >= 0) {
      var from = Math.min(S.anchor, index), to = Math.max(S.anchor, index);
      for (var i = from; i <= to; i++) { S.selected.add(S.items[i].note_id); }
    } else {
      var id = S.items[index].note_id;
      if (on) { S.selected.add(id); } else { S.selected.delete(id); }
      S.anchor = index;
    }
    renderSelection();
  }

  function focusRow(index) {
    var rows = $("rows").children;
    if (index < 0 || index >= rows.length) { return; }
    for (var i = 0; i < rows.length; i++) { rows[i].tabIndex = i === index ? 0 : -1; }
    S.active = index;
    rows[index].focus();
  }

  $("rows").addEventListener("keydown", function (event) {
    var row = event.target.closest("tr");
    if (!row || event.target.tagName === "INPUT" && event.key !== "ArrowUp" && event.key !== "ArrowDown") { return; }
    var index = Array.prototype.indexOf.call($("rows").children, row);
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      var next = Math.max(0, Math.min(S.items.length - 1, index + (event.key === "ArrowDown" ? 1 : -1)));
      if (event.shiftKey) {
        if (S.anchor < 0) { S.anchor = index; }
        S.selected.add(S.items[index].note_id);
        S.selected.add(S.items[next].note_id);
        renderSelection();
      }
      focusRow(next);
    } else if (event.key === " " || event.key === "Spacebar") {
      event.preventDefault();
      selectAt(index, !S.selected.has(S.items[index].note_id), event.shiftKey);
    } else if (event.key === "Enter") {
      event.preventDefault();
      openEditor(S.items[index].note_id);
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      focusRow(event.key === "Home" ? 0 : S.items.length - 1);
    }
  });

  $("check-all").addEventListener("change", function () {
    if ($("check-all").checked) { S.items.forEach(function (n) { S.selected.add(n.note_id); }); }
    else { S.selected.clear(); }
    renderSelection();
  });

  /* ---------- confirm dialog ---------- */

  function confirmDialog(title, text, yes, no) {
    return new Promise(function (resolve) {
      var dlg = $("confirm-dialog");
      $("confirm-title").textContent = title;
      $("confirm-text").textContent = text;
      $("confirm-yes").textContent = yes;
      $("confirm-no").textContent = no;
      var trigger = document.activeElement;
      var result = false;
      function done(value) { result = value; dlg.close(); }
      function onYes() { done(true); }
      function onNo() { done(false); }
      function onClose() {
        $("confirm-yes").removeEventListener("click", onYes);
        $("confirm-no").removeEventListener("click", onNo);
        dlg.removeEventListener("close", onClose);
        if (trigger && trigger.focus && document.contains(trigger)) { trigger.focus(); }
        resolve(result);
      }
      $("confirm-yes").addEventListener("click", onYes);
      $("confirm-no").addEventListener("click", onNo);
      dlg.addEventListener("close", onClose);
      dlg.showModal();
      $("confirm-no").focus();
    });
  }

  /* ---------- field editors (SrEditor), shared by the panel and the add dialog ---------- */

  /* container element -> [{name, editor, original}] */
  var fieldSets = new Map();

  function uploadImage(file) {
    return fetch("/api/media?name=" + encodeURIComponent(file.name || "pasted.png"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/octet-stream" },
      body: file
    }).then(function (response) {
      if (!response.ok) { throw new Error("upload " + response.status); }
      return response.json();
    }).catch(function (error) {
      toast(t("img.fail"), true);
      throw error;
    });
  }

  function destroyFields(container) {
    (fieldSets.get(container) || []).forEach(function (entry) { entry.editor.destroy(); });
    fieldSets.delete(container);
    container.replaceChildren();
  }

  function buildFields(container, names, values, idPrefix, onInput, kind) {
    destroyFields(container);
    var set = [];
    fieldSets.set(container, set);
    names.forEach(function (name, i) {
      var host = h("div", { class: "nb-field-editor" });
      container.appendChild(h("div", { class: "field" },
        h("div", { class: "nb-field-name", id: idPrefix + i, text: name }), host));
      var original = values[name] || "";
      var editor = window.SrEditor.create(host, {
        html: original, kind: kind === "cloze" ? "cloze" : "standard", label: name, placeholder: name,
        lang: lang, onChange: onInput || null, onUploadImage: uploadImage
      });
      set.push({ name: name, editor: editor, original: original });
    });
  }

  function fieldEditors(container) {
    return (fieldSets.get(container) || []).map(function (entry) { return entry.editor; });
  }

  function focusFirstField(container) {
    var first = fieldEditors(container)[0];
    if (first) { first.focus(); }
  }

  function fieldsDirty(container) {
    return fieldEditors(container).some(function (editor) { return editor.isDirty(); });
  }

  /* An untouched field keeps its stored text exactly; an edited one is saved as getHTML(), which
   * writes a formula back as its original delimiters. */
  function readFields(container) {
    var out = {};
    (fieldSets.get(container) || []).forEach(function (entry) {
      out[entry.name] = entry.editor.isDirty() ? entry.editor.getHTML() : entry.original;
    });
    return out;
  }

  function resetFields(container) {
    (fieldSets.get(container) || []).forEach(function (entry) { entry.editor.setHTML(""); entry.original = ""; });
  }

  /* A note list cell: text of the field with Anki math tags turned into \( \) and drawn by KaTeX. */
  function mathCell(html) {
    var source = window.SrMath && window.SrMath.toDelimiters ? window.SrMath.toDelimiters(String(html || "")) : html;
    return plainText(source);
  }

  /* ---------- tag chips input ---------- */

  function TagBox(box, onChange) {
    this.box = box; this.onChange = onChange; this.tags = [];
    var self = this;
    this.input = h("input", { id: "tag-input", class: "tag-input", type: "text", list: "tag-list", autocomplete: "off", spellcheck: "false", maxlength: "200" });
    this.input.setAttribute("placeholder", t("edit.tagPh"));
    this.list = h("span", { class: "tag-chips" });
    box.replaceChildren(this.list, this.input);
    this.input.addEventListener("keydown", function (event) {
      if (event.key === "Enter" || event.key === "," || event.key === " ") {
        if (self.input.value.trim()) { event.preventDefault(); self.commit(); }
        else if (event.key === "Enter") { event.preventDefault(); }
      } else if (event.key === "Backspace" && !self.input.value && self.tags.length) {
        self.tags.pop(); self.render(); self.onChange();
      }
    });
    this.input.addEventListener("change", function () { self.commit(); });
    this.input.addEventListener("blur", function () { self.commit(); });
  }
  TagBox.prototype.commit = function () {
    var self = this;
    var added = false;
    this.input.value.split(/[\s,]+/).forEach(function (tag) {
      if (tag && self.tags.indexOf(tag) < 0) { self.tags.push(tag); added = true; }
    });
    this.input.value = "";
    if (added) { this.render(); this.onChange(); }
  };
  TagBox.prototype.set = function (tags) { this.tags = tags.slice(); this.render(); };
  TagBox.prototype.render = function () {
    var self = this;
    this.list.replaceChildren();
    this.tags.forEach(function (tag) {
      var remove = h("button", { type: "button", class: "tag-x", "aria-label": t("edit.tagRemove", { t: tag }), text: "×" });
      remove.addEventListener("click", function () {
        self.tags = self.tags.filter(function (x) { return x !== tag; });
        self.render(); self.onChange(); self.input.focus();
      });
      self.list.appendChild(h("span", { class: "tag tag-edit" }, tag, remove));
    });
  };

  var tagBox = null;

  /* ---------- editor panel ---------- */

  function sameList(a, b) { return a.length === b.length && a.every(function (x, i) { return x === b[i]; }); }

  function isDirty() {
    if (!S.edit || S.edit.isNew) { return false; }
    if (fieldsDirty($("editor-fields"))) { return true; }
    if (!sameList(tagBox.tags.slice().sort(), S.edit.tags.slice().sort())) { return true; }
    return $("edit-deck").value !== S.edit.deck_id;
  }

  function showEditorError(error) {
    var box = $("editor-error");
    box.hidden = !error;
    box.textContent = error ? (typeof error === "string" ? error : errorText(error)) : "";
  }

  function updateDirtyUi() {
    var dirty = isDirty();
    $("save-btn").disabled = !dirty;
    $("revert-btn").disabled = !dirty;
    $("editor").classList.toggle("is-dirty", dirty);
  }

  function noteKind(note) {
    if (note.notetype_kind) { return note.notetype_kind; }
    var known = (S.notetypes || []).filter(function (x) { return x.id === note.notetype_id; })[0];
    return known ? known.kind : "standard";
  }

  function fillEditor(note) {
    var names = Object.keys(note.fields || {});
    S.edit = {
      note: note, isNew: false, deck_id: note.deck_id,
      fields: Object.assign({}, note.fields), tags: (note.tags || []).slice()
    };
    buildFields($("editor-fields"), names, note.fields, "ef-", updateDirtyUi, noteKind(note));
    if (!tagBox) { tagBox = new TagBox($("tag-box"), updateDirtyUi); }
    tagBox.set(note.tags || []);
    tagBox.input.setAttribute("placeholder", t("edit.tagPh"));
    fillDeckSelect($("edit-deck"), false, note.deck_id);
    $("edit-deck").value = note.deck_id;
    $("editor-meta").textContent = t("edit.meta", { type: note.notetype_name, created: dayOf(note.created) });
    showEditorError(null);
    updateDirtyUi();
    buildPreviewControls(note);
  }

  function openEditor(noteId) {
    var go = function () {
      return request("GET", "/api/notes/" + encodeURIComponent(noteId)).then(function (note) {
        fillEditor(note);
        $("editor").hidden = false;
        $("split").classList.add("has-editor");
        renderEditingMark();
        focusFirstField($("editor-fields"));
      }, function (error) { toast(errorText(error), true); load(true); });
    };
    if (S.edit && !S.edit.isNew && S.edit.note.note_id === noteId) {
      focusFirstField($("editor-fields"));
      return Promise.resolve();
    }
    return guardDirty().then(function (ok) { return ok ? go() : null; });
  }

  function guardDirty() {
    if (!isDirty()) { return Promise.resolve(true); }
    return confirmDialog(t("edit.discard.title"), t("edit.discard.text"), t("edit.discard.yes"), t("edit.discard.no"));
  }

  function closeEditor() {
    return guardDirty().then(function (ok) {
      if (!ok) { return false; }
      S.edit = null;
      $("editor").hidden = true;
      $("split").classList.remove("has-editor");
      $("preview-box").replaceChildren();
      renderEditingMark();
      if (S.active >= 0) { focusRow(S.active); }
      return true;
    });
  }

  function renderEditingMark() {
    var rows = $("rows").children;
    for (var i = 0; i < rows.length; i++) {
      var on = !!(S.edit && !S.edit.isNew && S.items[i].note_id === S.edit.note.note_id);
      rows[i].classList.toggle("is-editing", on);
    }
  }

  $("editor-close").addEventListener("click", function () { closeEditor(); });
  $("editor").addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !event.defaultPrevented && !document.querySelector("dialog[open]")) {
      event.preventDefault();
      closeEditor();
    } else if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      $("editor-form").requestSubmit();
    }
  });

  $("revert-btn").addEventListener("click", function () {
    if (!S.edit) { return; }
    fillEditor(S.edit.note);
    focusFirstField($("editor-fields"));
  });
  $("edit-deck").addEventListener("change", updateDirtyUi);

  $("editor-form").addEventListener("submit", function (event) {
    event.preventDefault();
    if (!S.edit || !isDirty()) { return; }
    tagBox.commit();
    var id = S.edit.note.note_id;
    $("save-btn").disabled = true;
    request("PUT", "/api/notes/" + encodeURIComponent(id), {
      fields: readFields($("editor-fields")), tags: tagBox.tags, deck_id: $("edit-deck").value
    }).then(function (note) {
      fillEditor(note);
      toast(t("edit.saved"));
      announce(t("edit.saved"));
      return load(true);
    }, function (error) { showEditorError(error); updateDirtyUi(); });
  });

  $("delete-btn").addEventListener("click", function () {
    if (!S.edit) { return; }
    var id = S.edit.note.note_id;
    confirmDialog(t("del.title"), t("del.text"), t("del.yes"), t("del.no")).then(function (ok) {
      if (!ok) { return; }
      request("DELETE", "/api/notes/" + encodeURIComponent(id)).then(function () {
        S.edit = null; $("editor").hidden = true; $("split").classList.remove("has-editor");
        S.selected.delete(id);
        toast(t("del.done"));
        return load(false).then(function () { if (S.active >= 0) { focusRow(S.active); } });
      }, function (error) { showEditorError(error); });
    });
  });

  /* A key press may land before the editor's own 250 ms change report: check at once. */
  $("editor-fields").addEventListener("input", function () { updateDirtyUi(); });
  $("editor-fields").addEventListener("focusout", function () { updateDirtyUi(); });

  /* ---------- card preview (sandboxed iframe, opaque origin) ---------- */

  var preview = { side: "q", ord: 0, no: 0 };

  function buildPreviewControls(note) {
    var select = $("preview-card");
    select.replaceChildren();
    (note.cards || []).forEach(function (card) {
      select.appendChild(h("option", { value: String(card.ord), text: (card.ord + 1) + ". " + card.template }));
    });
    select.hidden = (note.cards || []).length === 0;
    preview.ord = note.cards && note.cards.length ? note.cards[0].ord : 0;
    select.value = String(preview.ord);
    preview.side = "q";
    setSideButtons();
    loadPreview();
  }

  function setSideButtons() {
    $("side-q").setAttribute("aria-pressed", preview.side === "q" ? "true" : "false");
    $("side-a").setAttribute("aria-pressed", preview.side === "a" ? "true" : "false");
  }

  /* A card document in the same shape as the study frames: it is shown only inside a sandboxed
   * iframe. If the server gives question_url/answer_url (frames served with the card CSP) they
   * are used; otherwise the document is assembled here as srcdoc. */
  function isDarkTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark" ||
      (!document.documentElement.getAttribute("data-theme") && window.matchMedia &&
        window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  function buildDoc(html, css) {
    var dark = isDarkTheme();
    var base = "html,body{margin:0}body{font-family:system-ui,sans-serif;font-size:20px;text-align:center;" +
      "padding:16px;color:" + (dark ? "#e5e7eb" : "#1f2937") + ";background:" + (dark ? "#181b24" : "#fff") + "}";
    return '<!doctype html><html><head><meta charset="utf-8"><style>' + base + String(css || "").replace(/<\/style/gi, "") +
      "</style></head><body class=\"card" + (dark ? " nightMode" : "") + "\">" + html + "</body></html>";
  }

  function loadPreview() {
    if (!S.edit || S.edit.isNew) { return; }
    var mine = ++preview.no;
    var box = $("preview-box");
    var id = S.edit.note.note_id;
    request("GET", "/api/notes/" + encodeURIComponent(id) + "/preview?card=" + preview.ord).then(function (body) {
      if (mine !== preview.no) { return; }
      var frame = h("iframe", {
        class: "nb-frame", title: t("preview.frame"), sandbox: "allow-scripts", referrerpolicy: "no-referrer"
      });
      var url = preview.side === "q" ? body.question_url : body.answer_url;
      if (url) { frame.setAttribute("src", url + (isDarkTheme() ? "?dark=1" : "")); }
      else { frame.setAttribute("srcdoc", buildDoc(preview.side === "q" ? body.question_html : body.answer_html, body.css)); }
      box.replaceChildren(frame);
    }, function () {
      if (mine !== preview.no) { return; }
      box.replaceChildren(h("p", { class: "muted", text: t("preview.err") }));
    });
  }

  window.addEventListener("message", function (event) {
    var frame = document.querySelector(".nb-frame");
    var data = event.data;
    if (!frame || event.source !== frame.contentWindow || !data || data.type !== "sunreeview-card-height") { return; }
    if (typeof data.height !== "number" || !isFinite(data.height)) { return; }
    frame.style.height = Math.max(100, Math.min(1500, Math.ceil(data.height))) + "px";
  });

  $("preview-card").addEventListener("change", function () { preview.ord = parseInt($("preview-card").value, 10) || 0; loadPreview(); });
  $("side-q").addEventListener("click", function () { preview.side = "q"; setSideButtons(); loadPreview(); });
  $("side-a").addEventListener("click", function () { preview.side = "a"; setSideButtons(); loadPreview(); });

  /* ---------- add note dialog ---------- */

  var addState = { type: null };

  function renderAddFields() {
    var nt = (S.notetypes || []).filter(function (x) { return x.id === $("add-type").value; })[0];
    addState.type = nt || null;
    buildFields($("add-fields"), nt ? nt.fields : [], {}, "af-", null, nt ? nt.kind : "standard");
    var hint = $("add-fields").parentNode.querySelector(".cloze-hint");
    if (hint) { hint.remove(); }
    if (nt && nt.kind === "cloze") {
      $("add-fields").parentNode.insertBefore(h("p", { class: "muted small cloze-hint", text: t("add.cloze") }), $("add-fields"));
    }
  }

  function openAdd() {
    var dlg = $("add-dialog");
    loadNotetypes().then(function (types) {
      var select = $("add-type");
      var previous = select.value;
      select.replaceChildren();
      types.forEach(function (nt) { select.appendChild(h("option", { value: nt.id, text: nt.name })); });
      if (previous) { select.value = previous; }
      fillDeckSelect($("add-deck"), false, S.deck || (S.decks[0] && S.decks[0].deck_id) || "");
      renderAddFields();
      $("add-tags").value = "";
      $("add-error").hidden = true;
      showNewDeck(false);
      dlg.showModal();
      focusFirstField($("add-fields"));
    }, function (error) { toast(errorText(error), true); });
  }

  function submitAdd(keepOpen) {
    var fields = readFields($("add-fields"));
    var any = Object.keys(fields).some(function (k) { return fields[k].trim() !== ""; });
    var err = $("add-error");
    if (!any) { err.hidden = false; err.textContent = t("add.empty"); return; }
    err.hidden = true;
    var tags = $("add-tags").value.split(/[\s,]+/).filter(Boolean);
    request("POST", "/api/notes", {
      deck_id: $("add-deck").value, notetype_id: $("add-type").value, fields: fields, tags: tags
    }).then(function (note) {
      toast(t("add.done"));
      announce(t("add.done"));
      if (keepOpen) {
        resetFields($("add-fields"));
        focusFirstField($("add-fields"));
        load(false);
      } else {
        $("add-dialog").close();
        S.offset = 0;
        load(false).then(function () {
          var idx = S.items.findIndex(function (n) { return n.note_id === note.note_id; });
          if (idx >= 0) { S.active = idx; }
          openEditor(note.note_id);
        });
      }
    }, function (error) { err.hidden = false; err.textContent = errorText(error); });
  }

  function showNewDeck(open) {
    $("newdeck-box").hidden = !open;
    $("newdeck-open").setAttribute("aria-expanded", open ? "true" : "false");
    if (open) { $("newdeck-name").focus(); }
  }

  function makeDeck() {
    var name = $("newdeck-name").value.trim();
    if (!name) { toast(t("newdeck.empty"), true); $("newdeck-name").focus(); return; }
    request("POST", "/api/notes/decks", { name: name }).then(function (deck) {
      return loadDecks().then(function () {
        renderDeckSelects();
        $("add-deck").value = deck.deck_id;
        $("newdeck-name").value = "";
        showNewDeck(false);
        $("add-deck").focus();
        toast(t("newdeck.done", { name: deck.name }));
        announce(t("newdeck.done", { name: deck.name }));
      });
    }, function (error) { toast(errorText(error), true); $("newdeck-name").focus(); });
  }

  $("newdeck-open").addEventListener("click", function () {
    showNewDeck($("newdeck-box").hidden);
  });
  $("newdeck-make").addEventListener("click", makeDeck);
  $("newdeck-name").addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); makeDeck(); }
  });
  $("add-btn").addEventListener("click", openAdd);
  $("add-type").addEventListener("change", renderAddFields);
  $("add-cancel").addEventListener("click", function () { $("add-dialog").close(); });
  $("add-more").addEventListener("click", function () { submitAdd(true); });
  $("add-form").addEventListener("submit", function (event) { event.preventDefault(); submitAdd(false); });
  $("add-dialog").addEventListener("close", function () { $("add-btn").focus(); });

  /* ---------- bulk actions ---------- */

  function bulk(op, value) {
    var ids = Array.from(S.selected);
    if (!ids.length) { return; }
    var run = function () {
      return request("POST", "/api/notes/bulk", { note_ids: ids, op: op, value: value === undefined ? null : value }).then(function (body) {
        var n = body && typeof body.changed === "number" ? body.changed : 0;
        toast(t("bulk.done", { n: n }));
        announce(t("bulk.done", { n: n }));
        if (op === "delete") { S.selected.clear(); }
        if (S.edit && !S.edit.isNew && ids.indexOf(S.edit.note.note_id) >= 0 && !isDirty()) {
          if (op === "delete") { S.edit = null; $("editor").hidden = true; $("split").classList.remove("has-editor"); }
          else { openEditorFresh(S.edit.note.note_id); }
        }
        return load(true);
      }, function (error) { toast(errorText(error), true); });
    };
    if (op === "delete") {
      return confirmDialog(t("bulk.confirm.title", { n: ids.length }), t("bulk.confirm.text"), t("del.yes"), t("del.no")).then(function (ok) { return ok ? run() : null; });
    }
    return run();
  }

  function openEditorFresh(noteId) {
    S.edit = null;
    return openEditor(noteId);
  }

  $("bulk-bar").addEventListener("click", function (event) {
    var button = event.target.closest("button[data-op]");
    if (!button) { return; }
    var op = button.getAttribute("data-op");
    if (op === "add_tag" || op === "remove_tag") {
      var tag = $("bulk-tag").value.trim();
      if (!tag || /\s/.test(tag)) { toast(t("bulk.needTag"), true); $("bulk-tag").focus(); return; }
      bulk(op, tag);
    } else if (op === "move") {
      bulk(op, $("bulk-deck").value);
    } else {
      bulk(op, null);
    }
  });
  $("bulk-clear").addEventListener("click", function () {
    S.selected.clear(); renderSelection();
    if (S.active >= 0) { focusRow(S.active); }
  });

  /* ---------- search form, sort, paging ---------- */

  function search(resetOffset) {
    S.q = $("q").value.trim();
    S.deck = $("deck-sel").value;
    S.sort = $("sort-sel").value;
    if (resetOffset) { S.offset = 0; S.selected.clear(); S.anchor = -1; }
    load(false);
  }

  $("search-form").addEventListener("submit", function (event) { event.preventDefault(); search(true); });
  $("deck-sel").addEventListener("change", function () { search(true); });
  $("sort-sel").addEventListener("change", function () { search(true); });
  $("dir-btn").addEventListener("click", function () {
    S.dir = S.dir === "asc" ? "desc" : "asc";
    renderDirButton();
    search(true);
  });
  $("prev-btn").addEventListener("click", function () {
    S.offset = Math.max(0, S.offset - S.limit); S.selected.clear(); S.active = 0; load(false);
  });
  $("next-btn").addEventListener("click", function () {
    S.offset += S.limit; S.selected.clear(); S.active = 0; load(false);
  });
  $("limit-sel").addEventListener("change", function () {
    S.limit = parseInt($("limit-sel").value, 10) || 50; S.offset = 0; S.selected.clear(); load(false);
  });

  function setHelp(open) {
    $("help-pop").hidden = !open;
    $("help-btn").setAttribute("aria-expanded", open ? "true" : "false");
    if (open) { $("help-close").focus(); } else { $("help-btn").focus(); }
  }
  $("help-btn").addEventListener("click", function () { setHelp($("help-pop").hidden); });
  $("help-close").addEventListener("click", function () { setHelp(false); });
  $("help-pop").addEventListener("keydown", function (event) {
    if (event.key === "Escape") { event.preventDefault(); setHelp(false); }
  });

  window.addEventListener("beforeunload", function (event) {
    if (isDirty()) { event.preventDefault(); event.returnValue = t("edit.dirty"); }
  });

  // The language choice lives in the shared top bar (chrome.js), which fires this event.
  window.addEventListener("sunreeview:prefs", function () {
    lang = detectLang();
    applyStatic();
    renderList(true);
    if (S.edit && !S.edit.isNew) {
      $("editor-meta").textContent = t("edit.meta", { type: S.edit.note.notetype_name, created: dayOf(S.edit.note.created) });
      if (tagBox) { tagBox.input.setAttribute("placeholder", t("edit.tagPh")); tagBox.render(); }
    }
  });

  /* ---------- start ---------- */

  function start() {
    readHash();
    applyStatic();
    $("q").value = S.q;
    $("sort-sel").value = S.sort;
    $("limit-sel").value = String(S.limit);
    loadDecks().then(function () {
      if (S.deck && !S.decks.some(function (d) { return d.deck_id === S.deck; })) { S.deck = ""; }
      renderDeckSelects();
      return load(false);
    });
  }

  start();
})();
