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

  function errorText(error) {
    if (error instanceof ApiError) {
      if (error.code === "network") { return t("err.network"); }
      if (window.srI18n.has("err." + error.code)) { return t("err." + error.code); }
    }
    return t("err.generic");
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
  var study = null;   // state of the open study view, or null

  function route() {
    var hash = window.location.hash;
    leaveStudy();
    if (hash === "#/study" || hash.indexOf("#/study/") === 0) {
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

  function renderLoading() {
    main.replaceChildren(h("p", { class: "loading", role: "status" }, t("common.loading")));
  }

  function renderError(error, retry) {
    main.replaceChildren(
      h("div", { class: "empty" },
        h("h2", null, t("err.generic")),
        h("p", null, errorText(error)),
        h("button", { type: "button", class: "btn primary", onclick: retry }, t("common.retry")))
    );
  }

  /* ---------- deck list ---------- */

  function showDecks() {
    renderLoading();
    request("GET", "/api/decks").then(function (body) {
      if (window.location.hash.indexOf("#/study") === 0) { return; }
      renderDecks(body.decks || []);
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

  function renderDecks(decks) {
    var head = h("div", { class: "view-head" },
      h("h1", null, t("decks.title")),
      h("button", { type: "button", class: "btn primary", onclick: openImport }, t("nav.import")));
    if (decks.length === 0) {
      main.replaceChildren(head, h("div", { class: "empty" },
        h("h2", null, t("decks.empty.title")),
        h("p", null, t("decks.empty.body")),
        h("button", { type: "button", class: "btn primary", onclick: openImport },
          t("decks.empty.action"))));
      return;
    }
    var list = h("ul", { class: "deck-list" });
    decks.forEach(function (deck) {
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
      list.append(h("li", { class: "deck-row" },
        nameCell,
        countCell("new", counts.new),
        countCell("learn", counts.learn),
        countCell("review", counts.review),
        h("div", { class: "deck-action" },
          h("button", {
            type: "button", class: "btn " + (finished ? "" : "primary"),
            "aria-label": t("decks.studyLabel", { name: deck.name }),
            onclick: function () {
              window.location.hash = "#/study/" + encodeURIComponent(deck.deck_id);
            }
          }, t("decks.study")))));
    });
    main.replaceChildren(head, h("div", { class: "deck-table" },
      h("div", { class: "deck-head", "aria-hidden": "true" },
        h("span", null, t("decks.title")),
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
        window.location.hash = "#/";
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

  function countsBar(s) {
    var current = s.card ? queueKind(s.card) : "";
    return h("div", { class: "study-counts", role: "group", "aria-label": t("decks.title") },
      ["new", "learn", "review"].map(function (kind) {
        return h("span", {
          class: "count-" + kind + (kind === current ? " current" : ""),
          title: t("study.queue." + kind),
          "aria-label": t("study.queue." + kind) + ": " + fmtNum(s.counts[kind])
        }, fmtNum(s.counts[kind]));
      }));
  }

  function backButton() {
    return h("button", {
      type: "button", class: "btn ghost",
      onclick: function () { window.location.hash = "#/"; }
    }, "← " + t("study.back"));
  }

  function frameUrl(url) {
    return url + (isDark() ? "?dark=1" : "");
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
        h("div", { class: "study-title" }, s.card.deck_name), countsBar(s)),
      h("div", { class: "card-wrap" }, frame),
      s.actions,
      h("p", { class: "key-hint" }, t("study.hint")));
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
      grid.append(rateColumn(s, rating));
    }
    s.actions.replaceChildren(grid);
  }

  function rateColumn(s, rating) {
    var name = t(RATING_KEYS[rating - 1]);
    var when = s.card.intervals[String(rating)] || "";
    return h("div", { class: "rate rate-" + rating },
      h("button", {
        type: "button", class: "rate-btn" + (s.busy && s.chosen === rating ? " selected" : ""),
        "data-rating": rating,
        "aria-label": t("study.rate", { name: name, when: when }),
        disabled: s.busy,
        onclick: function () { rate(rating); }
      }, name, h("kbd", null, String(rating))),
      h("span", { class: "interval", "aria-hidden": "true" }, when));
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
    var lines = [h("p", { class: "muted" }, t("done.body"))];
    if (s.answered > 0) { lines.push(h("p", null, t("done.studied", { n: fmtNum(s.answered) }))); }
    if (s.nextLabel) { lines.push(h("p", null, t("done.next", { when: s.nextLabel }))); }
    var toDecks = h("button", {
      type: "button", class: "btn primary", id: "done-back",
      onclick: function () { window.location.hash = "#/"; }
    }, t("done.back"));
    var again = h("button", {
      type: "button", class: "btn",
      onclick: function () { showStudy(s.deckId); }
    }, t("done.again"));
    main.replaceChildren(
      h("div", { class: "study-head" }, backButton(), h("div", { class: "study-title" },
        s.deckName), countsBar(s)),
      h("div", { class: "done" },
        h("div", { class: "done-mark", "aria-hidden": "true" }, "✓"),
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

  /* ---------- import dialog ---------- */

  var importDialog = $("import-dialog");
  var importBusy = false;

  function resetImport() {
    $("import-start").hidden = false;
    $("import-working").hidden = true;
    $("import-error").hidden = true;
    $("import-result").hidden = true;
    $("import-file").value = "";
    importBusy = false;
    $("import-close").disabled = false;
  }

  function openImport() {
    resetImport();
    if (!importDialog.open) { importDialog.showModal(); }
  }

  function setImportBusy(busy) {
    importBusy = busy;
    $("import-start").hidden = busy;
    $("import-working").hidden = !busy;
    $("import-error").hidden = true;
    $("import-result").hidden = true;
    $("import-close").disabled = busy;
  }

  function showImportError(error) {
    importBusy = false;
    $("import-working").hidden = true;
    $("import-start").hidden = false;
    $("import-close").disabled = false;
    var box = $("import-error");
    var parts = [h("p", null, t("import.failed"))];
    if (error instanceof ApiError && error.code === "import_failed") {
      if (error.serverMessage) { parts.push(h("p", null, error.serverMessage)); }
      if (error.detail && error.detail.code) {
        parts.push(h("p", { class: "small" }, t("import.code", { code: error.detail.code })));
      }
    } else {
      parts.push(h("p", null, errorText(error)));
    }
    box.replaceChildren.apply(box, parts);
    box.hidden = false;
  }

  function formatLabel(code) {
    var key = "fmt." + code;
    return window.srI18n.has(key) ? t(key) : code;
  }

  function showImportResult(result) {
    importBusy = false;
    $("import-working").hidden = true;
    $("import-close").disabled = false;
    $("import-start").hidden = true;
    var box = $("import-result");
    var rows = [
      ["import.format", formatLabel(result.source_format)],
      ["import.decks", (result.decks || []).join(", ") || "-"],
      ["import.added", result.notes_added],
      ["import.skipped", result.notes_skipped],
      ["import.updated", result.notes_updated],
      ["import.media", result.media_added]
    ];
    var summary = h("dl", { class: "summary" });
    rows.forEach(function (row) {
      var value = typeof row[1] === "number" ? fmtNum(row[1]) : String(row[1]);
      summary.append(h("dt", null, t(row[0])), h("dd", null, value));
    });
    var parts = [
      h("div", { class: "result-title" },
        h("span", { class: "done-mark", "aria-hidden": "true" }, "✓"), t("import.done")),
      summary
    ];
    var warnings = result.warnings || [];
    if (warnings.length > 0) {
      var list = h("ul", { class: "warn-list" });
      warnings.forEach(function (w) {
        list.append(h("li", null, h("code", null, w.code), " ", w.message,
          w.source_ref ? " (" + w.source_ref + ")" : ""));
      });
      parts.push(h("div", { class: "notice warn" },
        h("p", null, h("strong", null, t("import.warnings", { n: fmtNum(warnings.length) }))), list));
    }
    parts.push(h("div", { class: "row" },
      h("button", { type: "button", class: "btn", onclick: resetImport }, t("import.another"))));
    box.replaceChildren.apply(box, parts);
    box.hidden = false;
    refreshDecksIfShown();
  }

  function refreshDecksIfShown() {
    if (!study) { showDecks(); }
  }

  function runImport(promise) {
    setImportBusy(true);
    promise.then(showImportResult, showImportError);
  }

  function importFile(file) {
    if (!file || importBusy) { return; }
    if (file.size > MAX_UPLOAD_MIB * 1024 * 1024) {
      showImportError(new ApiError(0, { error: "too_big" }));
      var box = $("import-error");
      box.replaceChildren(h("p", null, t("import.tooBig", { max: MAX_UPLOAD_MIB })));
      return;
    }
    runImport(request("POST", "/api/import/upload?name=" + encodeURIComponent(file.name),
      { file: file }));
  }

  $("import-file").addEventListener("change", function (event) {
    importFile(event.target.files && event.target.files[0]);
  });

  $("import-path-go").addEventListener("click", function () {
    var value = $("import-path").value.trim();
    if (!value || importBusy) { return; }
    runImport(request("POST", "/api/import", { json: { path: value } }));
  });
  $("import-path").addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); $("import-path-go").click(); }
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

  $("import-close").addEventListener("click", function () { importDialog.close(); });
  importDialog.addEventListener("cancel", function (event) {
    if (importBusy) { event.preventDefault(); }
  });
  $("open-import").addEventListener("click", openImport);

  /* ---------- settings dialog ---------- */

  var settingsDialog = $("settings-dialog");
  $("open-settings").addEventListener("click", function () {
    $("set-lang").value = settings.lang;
    $("set-theme").value = settings.theme;
    settingsDialog.showModal();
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

  /* ---------- start ---------- */

  applyLanguage();
  applyTheme();
  window.addEventListener("hashchange", route);
  route();
})();
