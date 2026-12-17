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
  var RATING_KEYS = ["study.again", "study.hard", "study.good", "study.easy"];
  var RATING_CLASS = ["again", "hard", "good", "easy"];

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
    document.title = "sunReeview";
    applyStaticText();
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

  function toast(text, isError) {
    var el = h("div", { class: "toast" + (isError ? " error" : "") }, text);
    $("toasts").append(el);
    window.setTimeout(function () { el.remove(); }, 5000);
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
      var id = hash.length > 8 ? decodeURIComponent(hash.slice(8)) : null;
      showStudy(id);
    } else {
      showDecks();
    }
    main.focus({ preventScroll: true });
  }

  function leaveStudy() {
    study = null;
  }

  function goDecks() { window.location.hash = "#/"; }

  function renderLoading() {
    main.replaceChildren(h("p", { class: "loading", role: "status" }, t("common.loading")));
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
    renderLoading();
    fetchDecks().then(function (decks) {
      if (isStudyHash(window.location.hash)) { return; }
      renderDecks(decks);
    }, function (error) {
      renderError(error, showDecks);
    });
  }

  function countCell(kind, value) {
    return h("span", {
      class: "num count count-" + kind + (value === 0 ? " zero" : ""),
      "aria-label": t("decks." + kind) + ": " + fmtNum(value)
    }, fmtNum(value));
  }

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
    var line = left === 0 ? t("today.none")
      : richText(left === 1 ? "today.one" : "today.remaining", { n: fmtNum(left) }, "n");
    return h("div", { class: "today" }, icon("sun", "today-icon"),
      h("div", null,
        h("div", { class: "today-greet" }, t(greetingKey())),
        h("div", { class: "today-main" }, line)));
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

  function deckRow(deck) {
    var counts = deck.counts;
    var finished = counts.new + counts.learn + counts.review === 0;
    var depth = Math.max(0, (deck.path || []).length - 1);
    var label = (deck.path && deck.path.length ? deck.path[deck.path.length - 1] : deck.name);
    var nameCell = h("div", { class: "deck-name" }, label,
      h("div", { class: "deck-sub" },
        finished
          ? (deck.next_due_label ? t("decks.nextDue", { when: deck.next_due_label })
                                 : t("decks.doneToday"))
          : t("decks.cards", { n: fmtNum(deck.total_cards) })));
    nameCell.style.setProperty("--depth", String(depth));
    var numbers = finished
      ? [h("span", { class: "done-chip" }, icon("check"), t("decks.done"))]
      : [countCell("new", counts.new), countCell("learn", counts.learn),
         countCell("review", counts.review)];
    return h("li", { class: "deck-row " + (finished ? "is-done" : "has-due") },
      nameCell, numbers,
      h("div", { class: "deck-action" },
        h("button", {
          type: "button", class: "btn" + (finished ? "" : " primary"),
          "aria-label": t("decks.studyLabel", { name: deck.name }),
          onclick: function () {
            window.location.hash = "#/study/" + encodeURIComponent(deck.deck_id);
          }
        }, h("span", { class: "collapse-sm" }, t(finished ? "decks.studyMore" : "decks.study")),
        icon("play"))));
  }

  function renderDecks(decks) {
    if (decks.length === 0) {
      renderWelcome();
      return;
    }
    var list = h("ul", { class: "deck-list" }, decks.map(deckRow));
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
      shownAt: 0, busy: false, answered: 0, deckName: "", chosen: 0
    };
    renderLoading();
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
    if (!state.card) { renderDone(s); } else { renderStudy(s); }
  }

  function queueKind(card) {
    if (card.queue === "new") { return "new"; }
    if (card.queue === "review") { return "review"; }
    return "learn";
  }

  // Number on top, name below. The marker shape (circle, diamond, square) is drawn by the
  // style sheet, so the three kinds differ without colour.
  function countsBar(s) {
    var current = queueKind(s.card);
    return h("div", { class: "study-counts", role: "group", "aria-label": t("decks.title") },
      ["new", "learn", "review"].map(function (kind) {
        return h("span", { class: "cnt cnt-" + kind + (kind === current ? " current" : "") },
          h("b", null, fmtNum(s.counts[kind])),
          h("small", null, t("decks." + kind)));
      }));
  }

  function backButton() {
    return h("button", { type: "button", class: "btn ghost", onclick: goDecks },
      icon("arrow-left"), h("span", { class: "collapse-sm" }, t("study.back")));
  }

  function frameUrl(url) {
    return url + (isDark() ? "?dark=1" : "");
  }

  function keyHint() {
    return h("p", { class: "key-hint" },
      h("span", null, h("kbd", null, "Space"), t("study.hint.space")),
      h("span", null, h("kbd", null, "1-4"), t("study.hint.rate")),
      h("span", null, h("kbd", null, "Esc"), t("study.hint.back")));
  }

  function renderStudy(s) {
    var frame = h("iframe", {
      class: "card-frame", title: t("study.frame"), sandbox: "allow-scripts",
      referrerpolicy: "no-referrer", src: frameUrl(s.card.question_url),
      onload: sendThemeToCard
    });
    s.frame = frame;
    s.actions = h("div", { class: "actions" });
    main.replaceChildren(
      h("div", { class: "study-head" }, backButton(),
        h("div", { class: "study-title", title: s.card.deck_name }, s.card.deck_name),
        countsBar(s)),
      h("div", { class: "card-wrap" }, frame),
      s.actions,
      keyHint());
    s.shownAt = performance.now();
    renderActions(s);
  }

  function renderActions(s) {
    if (!s.revealed) {
      s.actions.replaceChildren(h("div", { class: "show-row" },
        h("button", { type: "button", class: "btn primary big", onclick: function () { reveal(); } },
          t("study.show"), h("kbd", null, "Space"))));
      return;
    }
    var grid = h("div", { class: "rating-grid", role: "group", "aria-label": t("study.show") });
    for (var rating = 1; rating <= 4; rating++) {
      grid.append(rateButton(s, rating));
    }
    s.actions.replaceChildren(grid);
  }

  function rateButton(s, rating) {
    var name = t(RATING_KEYS[rating - 1]);
    var when = s.card.intervals[String(rating)] || "";
    return h("button", {
      type: "button",
      class: "rate-btn rate-" + rating + (s.busy && s.chosen === rating ? " selected" : ""),
      "data-rating": rating,
      "aria-label": t("study.rate", { name: name, when: when }),
      disabled: s.busy,
      onclick: function () { rate(rating); }
    }, h("span", { class: "rate-top" }, name, h("kbd", null, String(rating))),
    h("span", { class: "rate-int", "aria-hidden": "true" }, when));
  }

  function reveal() {
    var s = study;
    if (!s || !s.card || s.revealed) { return; }
    s.revealed = true;
    s.frame.src = frameUrl(s.card.answer_url);
    renderActions(s);
  }

  function rate(rating) {
    var s = study;
    if (!s || !s.card || !s.revealed || s.busy) { return; }
    s.busy = true;
    s.chosen = rating;
    renderActions(s);
    var answered = s.card;
    var ms = Math.min(MS_MAX, Math.max(0, Math.round(performance.now() - s.shownAt)));
    request("POST", "/api/study/answer", {
      json: { card_id: answered.card_id, rating: rating, ms: ms, card_token: answered.card_token }
    }).then(function (outcome) {
      if (study !== s) { return; }
      s.answered += 1;
      // The answer reply carries no deck choice, so its next state may be scoped to the
      // answered card's own deck. Ask again unless the studied deck is exactly that deck.
      if (s.deckId === answered.deck_id) { applyState(s, outcome.next); }
      else { loadNext(s); }
    }, function (error) {
      if (study !== s) { return; }
      s.busy = false;
      if (error instanceof ApiError && error.code === "stale_card") {
        toast(t("err.stale"), false);
        loadNext(s);
      } else {
        toast(errorText(error), true);
        renderActions(s);
      }
    });
  }

  function renderDone(s) {
    var name = s.deckName;
    if (!name) {
      var known = lastDecks.filter(function (deck) { return deck.deck_id === s.deckId; })[0];
      name = known ? known.name : "";
    }
    var lines = [h("p", { class: "done-body" }, t("done.body"))];
    if (s.answered > 0) {
      lines.push(h("p", { class: "done-body" }, t("done.studied", { n: fmtNum(s.answered) })));
    }
    if (s.nextLabel) {
      lines.push(h("p", { class: "done-next" }, richText("done.next", { when: s.nextLabel }, "when")));
    }
    var toDecks = h("button", {
      type: "button", class: "btn primary", id: "done-back", onclick: goDecks
    }, t("done.back"));
    var again = h("button", {
      type: "button", class: "btn ghost",
      onclick: function () { showStudy(s.deckId); }
    }, t("done.again"));
    main.replaceChildren(
      h("div", { class: "study-head simple" }, backButton(),
        h("div", { class: "study-title", title: name }, name)),
      h("div", { class: "done" },
        h("div", { class: "done-mark", "aria-hidden": "true" }, icon("check")),
        h("h2", null, t("done.title")),
        lines,
        h("div", { class: "row" }, toDecks, again)));
    toDecks.focus();
  }

  /* Height reports and theme sync with the card frame. Only the study frame is trusted
     as a sender, and only a plain number is used from the message. */
  window.addEventListener("message", function (event) {
    var frame = document.querySelector(".card-frame");
    if (!frame || event.source !== frame.contentWindow) { return; }
    var data = event.data;
    if (!data || data.type !== "sunreeview-card-height") { return; }
    if (typeof data.height !== "number" || !isFinite(data.height)) { return; }
    var height = Math.max(120, Math.min(3000, Math.ceil(data.height)));
    frame.style.height = height + "px";
  });

  /* ---------- keyboard ---------- */

  function dialogOpen() {
    return !!document.querySelector("dialog[open]");
  }

  document.addEventListener("keydown", function (event) {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) { return; }
    if (!study || dialogOpen()) { return; }
    var target = event.target;
    var typing = target && target.closest && target.closest("input, select, textarea");
    if (typing) { return; }
    var onControl = target && target.closest && target.closest("button, a, summary");
    if (event.key === " " || event.key === "Enter") {
      if (onControl || !study.card) { return; }
      event.preventDefault();
      if (!study.revealed) { reveal(); }
      else if (event.key === " ") { rate(3); }
    } else if (event.key >= "1" && event.key <= "4") {
      if (study.card && study.revealed) { event.preventDefault(); rate(Number(event.key)); }
    } else if (event.key === "Escape") {
      window.location.hash = "#/";
    }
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
    $("import-working").hidden = true;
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

  function setImportBusy(busy) {
    importBusy = busy;
    $("import-start").hidden = busy;
    $("import-working").hidden = !busy;
    $("import-error").hidden = true;
    $("import-result").hidden = true;
    $("import-close").disabled = busy;
    $("import-x").disabled = busy;
  }

  function showImportError(error, message) {
    importBusy = false;
    $("import-working").hidden = true;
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
    $("import-working").hidden = true;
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
        h("span", { class: "done-mark", "aria-hidden": "true" }, icon("check")),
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
        list.append(h("li", null, h("code", null, w.code), " ", w.message,
          w.source_ref ? " (" + w.source_ref + ")" : ""));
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
    setImportBusy(true);
    promise.then(showImportResult, showImportError);
  }

  function importFile(file) {
    if (!file || importBusy) { return; }
    if (file.size > MAX_UPLOAD_MIB * 1024 * 1024) {
      showImportError(null, t("import.tooBig", { max: MAX_UPLOAD_MIB }));
      return;
    }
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

  $("open-settings").addEventListener("click", function () {
    checkRadio("set-lang", settings.lang);
    checkRadio("set-theme", settings.theme);
    openDialog(settingsDialog, "settings-title");
  });
  $("set-lang").addEventListener("change", function (event) {
    settings.lang = event.target.value;
    storageSet("sunreeview.lang", settings.lang);
    applyLanguage();
    route();
  });
  $("set-theme").addEventListener("change", function (event) {
    settings.theme = event.target.value;
    storageSet("sunreeview.theme", settings.theme);
    applyTheme();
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
})();
