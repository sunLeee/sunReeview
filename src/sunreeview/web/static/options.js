/* sunReeview study settings screen (deck options).
 *
 * No framework and no build step. Text from the server is put in the page with textContent.
 * The server checks every value again; the checks here only give quick feedback.
 */
"use strict";

(function () {
  var MESSAGES = {
    ko: {
      skip: "본문으로 건너뛰기", back: "덱 목록", title: "학습 설정", deck: "덱",
      loading: "불러오는 중...", retry: "다시 시도",
      "sec.limits": "하루 한도", "sec.limits.help": "하루에 보여 줄 카드 수입니다.",
      "sec.learn": "학습 단계", "sec.learn.help": "새 카드가 복습 카드가 되기까지의 단계입니다.",
      "sec.review": "복습 간격", "sec.review.help": "복습 카드의 다음 간격을 정하는 값입니다.",
      "sec.lapse": "실수 후 재학습", "sec.lapse.help": "복습 카드에서 Again을 누른 뒤의 처리입니다.",
      "sec.fsrs": "FSRS", "sec.fsrs.help": "기본 알고리즘은 SM-2입니다. FSRS는 선택 사항입니다.",
      "sec.day": "하루 시작", "sec.day.help": "이 시각 전에 공부하면 전날로 셉니다.",
      new_per_day: "새 카드/일", new_per_day_h: "0에서 9999까지입니다.",
      review_per_day: "복습/일", review_per_day_h: "0에서 9999까지입니다.",
      learn_steps_min: "학습 단계(분)", learn_steps_min_h: "공백으로 구분합니다. 예: 1 10",
      relearn_steps_min: "재학습 단계(분)", relearn_steps_min_h: "공백으로 구분합니다. 예: 10",
      graduating_interval_days: "졸업 간격(일)", graduating_interval_days_h: "Good으로 학습을 마칠 때의 간격입니다.",
      easy_interval_days: "쉬움 간격(일)", easy_interval_days_h: "Easy로 바로 졸업할 때의 간격입니다.",
      starting_ease: "시작 ease(%)", starting_ease_h: "130에서 1000까지입니다.",
      easy_bonus: "쉬움 보너스(배)", easy_bonus_h: "Easy의 간격에 곱합니다. 1.0에서 5.0까지입니다.",
      hard_interval: "어려움 간격(배)", hard_interval_h: "Hard의 간격에 곱합니다. 0.5에서 2.0까지입니다.",
      interval_modifier: "간격 계수(배)", interval_modifier_h: "모든 복습 간격에 곱합니다. 0.5에서 2.0까지입니다.",
      max_interval_days: "최대 간격(일)", max_interval_days_h: "1에서 36500까지입니다.",
      lapse_new_interval: "실수 후 새 간격(%)", lapse_new_interval_h: "0이면 처음부터 다시 시작합니다. 0에서 100까지입니다.",
      fsrs_enabled: "FSRS 켜기", fsrs_enabled_h: "모든 덱에 적용됩니다.",
      desired_retention: "목표 유지율", desired_retention_h: "0.70에서 0.97까지입니다. 높일수록 복습이 늘어납니다.",
      rollover_hour: "하루 시작 시각(시)", rollover_hour_h: "모든 덱에 적용됩니다. 0에서 23까지입니다.",
      fsrsWarn: "FSRS를 켜면 Anki와 수치가 다를 수 있음",
      "src.default": "기본", "src.teacher": "교사", "src.learner": "내 설정", locked: "잠김",
      resetField: "복원", save: "변경 사항 저장", revert: "되돌리기", defaults: "기본값 복원",
      saved: "저장했습니다.", nothing: "바뀐 것이 없습니다.", fixFirst: "빨간 표시를 먼저 고쳐 주세요.",
      reverted: "저장하지 않은 변경을 되돌렸습니다.", defaultsFilled: "기본값을 채웠습니다. 저장하면 적용됩니다.",
      "err.number": "숫자로 입력해 주세요.", "err.int": "정수로 입력해 주세요.",
      "err.range": "{min}에서 {max} 사이여야 합니다.", "err.steps": "0보다 큰 숫자를 공백으로 구분해 주세요.",
      "err.empty": "값을 입력해 주세요.",
      "err.unavailable": "이 컬렉션은 아직 설정을 저장할 수 없습니다.", "err.generic": "문제가 생겼습니다. 다시 시도해 주세요.",
      "err.network": "앱에 연결할 수 없습니다. 실행 중인지 확인해 주세요.", "err.nodeck": "덱을 찾을 수 없습니다.",
      "err.bad": "허용되지 않는 값이 있습니다.", noDecks: "덱이 없습니다. 먼저 가져오기를 해 주세요.",
      hourFmt: "{h}시", presetNone: "이 덱에는 교사 preset이 없어 일부 값을 저장할 수 없습니다."
    },
    en: {
      skip: "Skip to content", back: "Decks", title: "Study options", deck: "Deck",
      loading: "Loading...", retry: "Try again",
      "sec.limits": "Daily limits", "sec.limits.help": "How many cards are shown each day.",
      "sec.learn": "Learning steps", "sec.learn.help": "The steps before a new card becomes a review card.",
      "sec.review": "Review intervals", "sec.review.help": "Values that set the next interval of a review card.",
      "sec.lapse": "Relearning after a lapse", "sec.lapse.help": "What happens after Again on a review card.",
      "sec.fsrs": "FSRS", "sec.fsrs.help": "SM-2 is the default. FSRS is optional.",
      "sec.day": "Start of the day", "sec.day.help": "Studying before this hour counts for the day before.",
      new_per_day: "New cards/day", new_per_day_h: "0 to 9999.",
      review_per_day: "Reviews/day", review_per_day_h: "0 to 9999.",
      learn_steps_min: "Learning steps (minutes)", learn_steps_min_h: "Separate with spaces. Example: 1 10",
      relearn_steps_min: "Relearning steps (minutes)", relearn_steps_min_h: "Separate with spaces. Example: 10",
      graduating_interval_days: "Graduating interval (days)", graduating_interval_days_h: "The interval after finishing learning with Good.",
      easy_interval_days: "Easy interval (days)", easy_interval_days_h: "The interval when Easy graduates a card at once.",
      starting_ease: "Starting ease (%)", starting_ease_h: "130 to 1000.",
      easy_bonus: "Easy bonus (times)", easy_bonus_h: "Multiplies the Easy interval. 1.0 to 5.0.",
      hard_interval: "Hard interval (times)", hard_interval_h: "Multiplies the Hard interval. 0.5 to 2.0.",
      interval_modifier: "Interval modifier (times)", interval_modifier_h: "Multiplies every review interval. 0.5 to 2.0.",
      max_interval_days: "Maximum interval (days)", max_interval_days_h: "1 to 36500.",
      lapse_new_interval: "New interval after a lapse (%)", lapse_new_interval_h: "0 restarts from the beginning. 0 to 100.",
      fsrs_enabled: "Use FSRS", fsrs_enabled_h: "Applies to all decks.",
      desired_retention: "Desired retention", desired_retention_h: "0.70 to 0.97. Higher means more reviews.",
      rollover_hour: "Day starts at (hour)", rollover_hour_h: "Applies to all decks. 0 to 23.",
      fsrsWarn: "With FSRS on, the numbers may differ from Anki.",
      "src.default": "Default", "src.teacher": "Teacher", "src.learner": "Mine", locked: "Locked",
      resetField: "Reset", save: "Save changes", revert: "Revert", defaults: "Restore defaults",
      saved: "Saved.", nothing: "Nothing has changed.", fixFirst: "Fix the marked fields first.",
      reverted: "Unsaved changes were reverted.", defaultsFilled: "Defaults are filled in. Save to apply them.",
      "err.number": "Enter a number.", "err.int": "Enter a whole number.",
      "err.range": "Must be between {min} and {max}.", "err.steps": "Enter numbers above 0 separated by spaces.",
      "err.empty": "Enter a value.",
      "err.unavailable": "This collection cannot save settings yet.", "err.generic": "Something went wrong. Please try again.",
      "err.network": "Cannot reach the app. Is it still running?", "err.nodeck": "The deck was not found.",
      "err.bad": "Some values are not allowed.", noDecks: "There are no decks. Import one first.",
      hourFmt: "{h}:00", presetNone: "This deck has no teacher preset, so some values cannot be saved."
    }
  };

  var SECTIONS = [
    { id: "limits", fields: ["new_per_day", "review_per_day"] },
    { id: "learn", fields: ["learn_steps_min", "graduating_interval_days", "easy_interval_days", "starting_ease"] },
    { id: "review", fields: ["interval_modifier", "easy_bonus", "hard_interval", "max_interval_days"] },
    { id: "lapse", fields: ["relearn_steps_min", "lapse_new_interval"] },
    { id: "fsrs", fields: ["fsrs_enabled", "desired_retention"] },
    { id: "day", fields: ["rollover_hour"] }
  ];
  // control: how the value is shown. scale: api value = shown value / scale.
  var CONTROLS = {
    new_per_day: { type: "int" }, review_per_day: { type: "int" },
    learn_steps_min: { type: "steps" }, relearn_steps_min: { type: "steps" },
    graduating_interval_days: { type: "int" }, easy_interval_days: { type: "int" },
    starting_ease: { type: "int", scale: 10 },
    easy_bonus: { type: "float", step: "0.05" }, hard_interval: { type: "float", step: "0.05" },
    interval_modifier: { type: "float", step: "0.05" }, max_interval_days: { type: "int" },
    lapse_new_interval: { type: "int", scale: 0.01 },
    fsrs_enabled: { type: "bool" },
    desired_retention: { type: "range", min: 0.7, max: 0.97, step: "0.01" },
    rollover_hour: { type: "hour" }
  };

  var state = { view: null, deck: null, controls: {}, pendingReset: {}, busy: false };
  var lang = "ko";

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }
  function detectLang() {
    var choice = storageGet("sunreeview.lang");
    if (choice === "en" || choice === "ko") { return choice; }
    if (choice === "auto") {
      var first = (navigator.languages && navigator.languages[0]) || navigator.language || "ko";
      return String(first).toLowerCase().indexOf("ko") === 0 ? "ko" : "en";
    }
    return "ko";
  }
  function t(key, vars) {
    var text = MESSAGES[lang][key];
    if (text === undefined) { text = MESSAGES.ko[key]; }
    if (text === undefined) { return key; }
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, function (whole, name) {
        return vars[name] === undefined ? whole : String(vars[name]);
      });
    }
    return text;
  }
  function $(id) { return document.getElementById(id); }

  function h(tag, props) {
    var el = document.createElement(tag);
    var entries = Object.entries(props || {});
    entries.forEach(function (pair) {
      var value = pair[1];
      if (value === null || value === undefined || value === false) { return; }
      if (pair[0] === "class") { el.className = value; }
      else if (pair[0].indexOf("on") === 0) { el.addEventListener(pair[0].slice(2), value); }
      else { el.setAttribute(pair[0], value === true ? "" : String(value)); }
    });
    for (var i = 2; i < arguments.length; i++) {
      if (arguments[i] !== null && arguments[i] !== undefined && arguments[i] !== false) { el.append(arguments[i]); }
    }
    return el;
  }

  /* ---------- API ---------- */

  function ApiError(status, body) {
    this.status = status;
    this.code = (body && body.error) || "http_" + status;
    this.detail = body && body.detail;
  }

  function api(url, options) {
    var init = { method: (options && options.method) || "GET", headers: { Accept: "application/json" }, credentials: "same-origin" };
    if (options && options.json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.json);
    }
    return fetch(url, init).then(function (response) {
      return response.text().then(function (text) {
        var body = null;
        try { body = text ? JSON.parse(text) : null; } catch (e) { body = null; }
        if (!response.ok) { throw new ApiError(response.status, body); }
        return body;
      });
    }, function () { throw new ApiError(0, { error: "network" }); });
  }

  function errorText(error) {
    if (error instanceof ApiError) {
      if (error.code === "network") { return t("err.network"); }
      if (error.code === "settings_unavailable") { return t("err.unavailable"); }
      if (error.code === "not_found") { return t("err.nodeck"); }
      if (error.code === "bad_request") { return t("err.bad"); }
    }
    return t("err.generic");
  }

  /* ---------- theme, text and toasts ---------- */

  function applyTheme() {
    var theme = storageGet("sunreeview.theme");
    if (theme === "dark" || theme === "light") { document.documentElement.setAttribute("data-theme", theme); }
  }

  function applyStaticText() {
    document.documentElement.lang = lang;
    document.title = t("title") + " - sunReeview";
    $("skip").textContent = t("skip");
    $("page-title").textContent = t("title");
    $("deck-label").textContent = t("deck");
    $("loading-text").textContent = t("loading");
  }

  function toast(text, isError) {
    var el = h("div", { class: "toast" + (isError ? " error" : "") }, text);
    $("toasts").append(el);
    window.setTimeout(function () { el.remove(); }, 5000);
  }

  function showNotice(text, kind) {
    var box = $("notice");
    box.textContent = text || "";
    box.className = "notice " + (kind || "error");
    box.hidden = !text;
  }

  /* ---------- value conversion ---------- */

  function round(value) { return Math.round(value * 1e6) / 1e6; }

  function toShown(name, apiValue) {
    var c = CONTROLS[name];
    if (c.type === "steps") { return apiValue.join(" "); }
    if (c.type === "bool") { return !!apiValue; }
    if (c.scale) { return String(round(apiValue / c.scale)); }
    return String(apiValue);
  }

  function parseShown(name, raw) {
    var c = CONTROLS[name];
    var meta = state.view.meta[name];
    if (c.type === "bool") { return { value: !!raw }; }
    var text = String(raw).trim();
    if (c.type === "steps") {
      if (text === "") { return { value: [] }; }
      var parts = text.split(/[\s,]+/);
      var steps = [];
      for (var i = 0; i < parts.length; i++) {
        var n = Number(parts[i]);
        if (!isFinite(n) || n <= 0) { return { error: t("err.steps") }; }
        steps.push(n);
      }
      return { value: steps };
    }
    if (text === "") { return { error: t("err.empty") }; }
    var num = Number(text);
    if (!isFinite(num)) { return { error: t("err.number") }; }
    if (c.type === "int" && Math.floor(num) !== num) { return { error: t("err.int") } }
    var apiValue = c.scale ? round(num * c.scale) : num;
    if (c.type === "int" && c.scale) { apiValue = Math.round(apiValue); }
    if (meta.min !== null && apiValue < meta.min - 1e-9 || meta.max !== null && apiValue > meta.max + 1e-9) {
      var min = c.scale ? round(meta.min / c.scale) : meta.min;
      var max = c.scale ? round(meta.max / c.scale) : meta.max;
      return { error: t("err.range", { min: min, max: max }) };
    }
    return { value: apiValue };
  }

  function sameValue(a, b) { return JSON.stringify(a) === JSON.stringify(b); }

  /* ---------- rendering ---------- */

  function makeControl(name) {
    var c = CONTROLS[name];
    var id = "f-" + name;
    var meta = state.view.meta[name];
    var input;
    if (c.type === "bool") {
      input = h("input", { type: "checkbox", id: id });
    } else if (c.type === "range") {
      input = h("input", { type: "range", id: id, min: c.min, max: c.max, step: c.step });
    } else if (c.type === "hour") {
      input = h("select", { id: id, class: "input" });
      for (var hour = 0; hour <= 23; hour++) {
        input.append(h("option", { value: String(hour) }, t("hourFmt", { h: hour })));
      }
    } else if (c.type === "steps") {
      input = h("input", { type: "text", id: id, class: "input", inputmode: "decimal", autocomplete: "off", spellcheck: "false" });
    } else {
      var lo = c.scale ? meta.min / c.scale : meta.min;
      var hi = c.scale ? meta.max / c.scale : meta.max;
      input = h("input", {
        type: "number", id: id, class: "input", inputmode: "decimal",
        min: round(lo), max: round(hi), step: c.step || "1"
      });
    }
    // The message slot (err-<name>) always exists; aria-invalid says whether it applies.
    input.setAttribute("aria-describedby", "err-" + name);
    input.addEventListener("input", function () { onEdit(name); });
    input.addEventListener("change", function () { onEdit(name); });
    return input;
  }

  function render() {
    var view = state.view;
    var form = $("options-form");
    form.textContent = "";
    state.controls = {};
    state.pendingReset = {};
    SECTIONS.forEach(function (section) {
      var box = h("section", { class: "opt-section", "aria-labelledby": "sec-" + section.id },
        h("h2", { id: "sec-" + section.id }, t("sec." + section.id)),
        h("p", { class: "muted small" }, t("sec." + section.id + ".help")));
      section.fields.forEach(function (name) { box.append(renderRow(name)); });
      if (section.id === "fsrs") {
        var warn = h("div", { class: "notice warn", id: "fsrs-warning", role: "note" }, h("p", null, t("fsrsWarn")));
        warn.hidden = true;
        box.append(warn);
      }
      form.append(box);
    });
    if (!view.preset_id) { form.prepend(h("div", { class: "notice warn" }, h("p", null, t("presetNone")))); }
    form.append(h("div", { class: "opt-actions" },
      h("button", { type: "submit", class: "btn primary", id: "save" }, t("save")),
      h("button", { type: "button", class: "btn", id: "revert", onclick: onRevert }, t("revert")),
      h("span", { class: "spacer" }),
      h("button", { type: "button", class: "btn ghost", id: "defaults", onclick: onDefaults }, t("defaults"))));
    Object.keys(CONTROLS).forEach(function (name) { setControl(name, view.values[name]); });
    refreshAll();
    form.hidden = false;
    $("loading").hidden = true;
  }

  function renderRow(name) {
    var view = state.view;
    var control = makeControl(name);
    var locked = view.locked.indexOf(name) >= 0;
    var readout = CONTROLS[name].type === "range" ? h("span", { class: "retention-readout", id: "readout" }) : null;
    var badge = h("span", { class: "badge", id: "badge-" + name });
    var reset = h("button", { type: "button", class: "btn ghost small", id: "reset-" + name, onclick: function () { onResetField(name); } }, t("resetField"));
    // Not a live region: it would re-announce on every keystroke. Submit moves focus to the
    // first invalid field instead, and the field reads this text as its description.
    var err = h("div", { class: "opt-error", id: "err-" + name });
    var row = h("div", { class: "opt-row", id: "row-" + name },
      h("label", { class: "opt-label", for: "f-" + name }, t(name), h("span", { class: "opt-help" }, t(name + "_h"))),
      h("div", { class: "opt-control" }, control, readout, err),
      h("div", { class: "opt-extra" }, badge, locked ? h("span", { class: "badge locked" }, t("locked")) : reset));
    if (locked) { control.disabled = true; }
    state.controls[name] = { input: control, row: row, locked: locked };
    return row;
  }

  function setControl(name, apiValue) {
    var ctl = state.controls[name].input;
    var shown = toShown(name, apiValue);
    if (CONTROLS[name].type === "bool") { ctl.checked = shown; } else { ctl.value = shown; }
  }

  function readControl(name) {
    var ctl = state.controls[name].input;
    return parseShown(name, CONTROLS[name].type === "bool" ? ctl.checked : ctl.value);
  }

  function onEdit(name) {
    delete state.pendingReset[name];
    refreshField(name);
    if (name === "fsrs_enabled" || name === "desired_retention") { refreshFsrs(); }
  }

  function refreshField(name) {
    var ctl = state.controls[name];
    var parsed = readControl(name);
    var view = state.view;
    var pending = state.pendingReset[name];
    var dirty = pending || (!parsed.error && !sameValue(parsed.value, view.values[name]));
    ctl.row.classList.toggle("invalid", !!parsed.error);
    ctl.row.classList.toggle("dirty", !!dirty);
    ctl.input.setAttribute("aria-invalid", parsed.error ? "true" : "false");
    $("err-" + name).textContent = parsed.error || "";
    var source = view.sources[name];
    var badge = $("badge-" + name);
    badge.textContent = t("src." + source);
    badge.className = "badge " + source;
    var reset = $("reset-" + name);
    if (reset) { reset.hidden = source === "default" && !dirty; }
    if (name === "desired_retention") {
      $("readout").textContent = parsed.error ? "" : Number(parsed.value).toFixed(2);
    }
  }

  function refreshFsrs() {
    var on = state.controls.fsrs_enabled.input.checked;
    $("fsrs-warning").hidden = !(on && state.view.fsrs_parity_warning);
    state.controls.desired_retention.input.disabled = state.controls.desired_retention.locked || !on;
  }

  function refreshAll() {
    Object.keys(CONTROLS).forEach(refreshField);
    refreshFsrs();
  }

  /* ---------- actions ---------- */

  function onResetField(name) {
    // Show the value the field would have without the layer the learner or teacher set.
    setControl(name, state.view.defaults[name]);
    state.pendingReset[name] = true;
    refreshField(name);
    if (name === "fsrs_enabled" || name === "desired_retention") { refreshFsrs(); }
  }

  function onRevert() {
    render();
    showNotice("");
    toast(t("reverted"));
  }

  function onDefaults() {
    Object.keys(CONTROLS).forEach(function (name) {
      if (state.controls[name].locked) { return; }
      setControl(name, state.view.defaults[name]);
      state.pendingReset[name] = true;
    });
    refreshAll();
    toast(t("defaultsFilled"));
  }

  function collectChanges() {
    var changes = {};
    var bad = false;
    Object.keys(CONTROLS).forEach(function (name) {
      if (state.controls[name].locked) { return; }
      var parsed = readControl(name);
      if (parsed.error) { bad = true; return; }
      if (state.pendingReset[name]) {
        if (state.view.sources[name] !== "default") { changes[name] = null; }
      } else if (!sameValue(parsed.value, state.view.values[name])) {
        changes[name] = parsed.value;
      }
    });
    return bad ? null : changes;
  }

  function focusFirstInvalid() {
    var first = $("options-form").querySelector('[aria-invalid="true"]');
    if (first) { first.focus(); }
  }

  function onSubmit(event) {
    event.preventDefault();
    if (state.busy) { return; }
    var changes = collectChanges();
    if (changes === null) { showNotice(t("fixFirst")); focusFirstInvalid(); return; }
    if (Object.keys(changes).length === 0) { showNotice(""); toast(t("nothing")); return; }
    state.busy = true;
    $("save").disabled = true;
    showNotice("");
    api("/api/settings", { method: "POST", json: { deck: state.deck, changes: changes } }).then(function (view) {
      state.view = view;
      render();
      toast(t("saved"));
    }, function (error) {
      var fields = error instanceof ApiError && error.detail && error.detail.fields;
      if (fields) {
        Object.keys(fields).forEach(function (name) {
          var slot = $("err-" + name);
          if (slot) {
            slot.textContent = String(fields[name]);
            state.controls[name].row.classList.add("invalid");
            state.controls[name].input.setAttribute("aria-invalid", "true");
          }
        });
        focusFirstInvalid();
      }
      showNotice(errorText(error));
    }).then(function () {
      state.busy = false;
      var save = $("save");
      if (save) { save.disabled = false; }
    });
  }

  /* ---------- loading ---------- */

  function loadDeck(deckId) {
    state.deck = deckId;
    $("options-form").hidden = true;
    $("loading").hidden = false;
    showNotice("");
    var url = new URL(window.location.href);
    url.searchParams.set("deck", deckId);
    window.history.replaceState(null, "", url.pathname + url.search);
    return api("/api/settings?deck=" + encodeURIComponent(deckId)).then(function (view) {
      state.view = view;
      render();
    }, function (error) {
      $("loading").hidden = true;
      showNotice(errorText(error));
    });
  }

  // Language and theme are chosen in the shared top bar (chrome.js), which fires this event.
  window.addEventListener("sunreeview:prefs", function () {
    lang = detectLang();
    applyTheme();
    applyStaticText();
    if (state.view && !document.querySelector(".opt-row.dirty")) { render(); }
  });

  function start() {
    lang = detectLang();
    applyTheme();
    applyStaticText();
    var form = $("options-form");
    form.addEventListener("submit", onSubmit);
    var select = $("deck-select");
    select.addEventListener("change", function () { loadDeck(select.value); });
    api("/api/decks").then(function (body) {
      var decks = body.decks || [];
      if (decks.length === 0) { $("loading").hidden = true; showNotice(t("noDecks"), "warn"); return; }
      decks.forEach(function (deck) {
        select.append(h("option", { value: deck.deck_id }, deck.name));
      });
      var wanted = new URLSearchParams(window.location.search).get("deck");
      var known = decks.some(function (deck) { return deck.deck_id === wanted; });
      select.value = known ? wanted : decks[0].deck_id;
      return loadDeck(select.value);
    }, function (error) {
      $("loading").hidden = true;
      showNotice(errorText(error));
    });
  }

  start();
})();
