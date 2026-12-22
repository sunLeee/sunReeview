/* Keyboard shortcuts of the study screen, as a data table.
 *
 * The key list is Anki's reviewer: _shortcutKeys() and korean_shortcuts() of
 * qt/aqt/reviewer.py, and default_answer_keys of qt/aqt/profiles.py. Each row says what the key
 * does in this app: "supported", "planned" (a toast says so) or "unsupported" (out of scope).
 *
 * Input rules (they do not depend on the keyboard layout):
 *  - A letter key is judged by event.code first (KeyE), so the "e" key works on a Korean
 *    two-set layout too. Only when the browser gives no code is event.key used.
 *  - A Hangul letter (ㄷ) that arrives as event.key works as well.
 *  - A symbol key (* = - ! @ ?) is judged by event.key, and Shift is not compared, because the
 *    layout decides whether the symbol needs Shift.
 *  - Nothing is handled while an IME composes, while an input or a dialog is open, for a held
 *    key (event.repeat), or when Ctrl, Alt or Meta do not match the row exactly.
 */
"use strict";

(function () {
  var STATUS = { SUPPORTED: "supported", PLANNED: "planned", UNSUPPORTED: "unsupported" };
  var ANSWER_KEYS_STORAGE = "sunreeview.answerKeys";
  var EASES = 4;
  var FLAGS = 7;

  /* ---------- key specs ---------- */

  // A letter on its physical key. extra: ctrl, alt, shift.
  function letter(name, extra) {
    return Object.assign({ code: "Key" + name.toUpperCase() }, extra);
  }
  // A key judged by its text: Hangul letter, symbol or named key.
  function text(key, extra) {
    return Object.assign({ key: key }, extra);
  }
  // A digit on the top row or the number pad.
  function digit(n, extra) {
    return Object.assign({ key: String(n), code: "Digit" + n }, extra);
  }

  var CTRL = { ctrl: true };
  var CTRL_ALT = { ctrl: true, alt: true };
  var SHIFT = { shift: true };

  var flagKeys = [];
  for (var n = 1; n <= FLAGS; n++) { flagKeys.push(digit(n, { ctrl: true, arg: n })); }

  /* One row per Anki action. show: the keys as Anki names them (Korean ones after the Latin).
   * group: review, card, audio or app. passive: Anki's key, but this app leaves it to the
   * browser (F5 reloads the page). Rows with anki:false are keys of this app only. */
  var TABLE = [
    { id: "enter", group: "review", status: STATUS.SUPPORTED, show: ["Space", "Enter"],
      keys: [text(" "), text("Enter")], skipOnControl: true },
    { id: "rate", group: "review", status: STATUS.SUPPORTED, show: ["1", "2", "3", "4"],
      keys: [], face: "answer" },
    { id: "undo", group: "review", status: STATUS.SUPPORTED, show: ["u", "ㅕ"],
      keys: [letter("u"), text("ㅕ")] },
    { id: "menu", group: "review", status: STATUS.SUPPORTED, show: ["m", "ㅡ"],
      keys: [letter("m"), text("ㅡ")] },
    { id: "card_info", group: "review", status: STATUS.SUPPORTED, show: ["i", "ㅑ"],
      keys: [letter("i"), text("ㅑ")] },
    { id: "prev_card_info", group: "review", status: STATUS.SUPPORTED,
      show: ["Ctrl+Alt+I", "Ctrl+Alt+ㅑ"],
      keys: [letter("i", CTRL_ALT), text("ㅑ", CTRL_ALT)] },
    { id: "options", group: "review", status: STATUS.PLANNED, show: ["o", "ㅐ"],
      keys: [letter("o"), text("ㅐ")] },
    { id: "edit", group: "card", status: STATUS.SUPPORTED, show: ["e", "ㄷ"],
      keys: [letter("e"), text("ㄷ")] },
    { id: "flag", group: "card", status: STATUS.SUPPORTED, show: ["Ctrl+1 … 7"], keys: flagKeys },
    { id: "mark", group: "card", status: STATUS.SUPPORTED, show: ["*"], keys: [text("*")] },
    { id: "bury_note", group: "card", status: STATUS.SUPPORTED, show: ["="], keys: [text("=")] },
    { id: "bury_card", group: "card", status: STATUS.SUPPORTED, show: ["-"], keys: [text("-")] },
    { id: "suspend_note", group: "card", status: STATUS.SUPPORTED, show: ["!"],
      keys: [text("!")] },
    { id: "suspend_card", group: "card", status: STATUS.SUPPORTED, show: ["@"],
      keys: [text("@")] },
    { id: "forget", group: "card", status: STATUS.SUPPORTED, show: ["Ctrl+Alt+N", "Ctrl+Alt+ㅜ"],
      keys: [letter("n", CTRL_ALT), text("ㅜ", CTRL_ALT)] },
    { id: "set_due", group: "card", status: STATUS.SUPPORTED, show: ["Ctrl+Shift+D"],
      keys: [letter("d", { ctrl: true, shift: true })] },
    { id: "create_copy", group: "card", status: STATUS.SUPPORTED, show: ["Ctrl+Alt+E"],
      keys: [letter("e", CTRL_ALT)] },
    { id: "delete_note", group: "card", status: STATUS.SUPPORTED,
      show: ["Ctrl+Backspace", "Ctrl+Delete"],
      keys: [text("Backspace", CTRL), text("Delete", CTRL)] },
    { id: "replay_audio", group: "audio", status: STATUS.PLANNED, show: ["r", "ㄱ", "F5"],
      keys: [letter("r"), text("ㄱ"), text("F5", { passive: true })] },
    { id: "audio_pause", group: "audio", status: STATUS.PLANNED, show: ["5"], keys: [digit(5)] },
    { id: "audio_back", group: "audio", status: STATUS.PLANNED, show: ["6"], keys: [digit(6)] },
    { id: "audio_forward", group: "audio", status: STATUS.PLANNED, show: ["7"],
      keys: [digit(7)] },
    { id: "auto_advance", group: "audio", status: STATUS.PLANNED, show: ["Shift+A"],
      keys: [letter("a", SHIFT)] },
    { id: "replay_recorded", group: "audio", status: STATUS.UNSUPPORTED, show: ["v", "ㅍ"],
      keys: [letter("v"), text("ㅍ")] },
    { id: "record_voice", group: "audio", status: STATUS.UNSUPPORTED,
      show: ["Shift+V", "Shift+ㅍ"], keys: [letter("v", SHIFT), text("ㅍ", SHIFT)] },
    { id: "help", group: "app", status: STATUS.SUPPORTED, anki: false, show: ["?"],
      keys: [text("?")], anywhere: true },
    { id: "back", group: "app", status: STATUS.SUPPORTED, anki: false, show: ["Esc"],
      keys: [text("Escape")] }
  ];

  /* ---------- matching ---------- */

  function isLetterSpec(spec) { return /^Key[A-Z]$/.test(spec.code || ""); }

  function mods(spec, event) {
    return event.ctrlKey === !!spec.ctrl && event.altKey === !!spec.alt && !event.metaKey;
  }

  function matchSpec(spec, event) {
    if (spec.passive || !mods(spec, event)) { return false; }
    if (isLetterSpec(spec)) {
      if (event.shiftKey !== !!spec.shift) { return false; }
      if (event.code === spec.code) { return true; }
      // A virtual keyboard may send no code. Then the key text is all there is.
      var noCode = !event.code || event.code === "Unidentified";
      return noCode && typeof event.key === "string" &&
        event.key.toLowerCase() === spec.code.slice(3).toLowerCase();
    }
    if (spec.code && /^Digit\d$/.test(spec.code)) {
      // The digit by its text, or by its key position when Shift is not held (a French
      // layout needs Shift for the text "1").
      if (event.key === spec.key) { return true; }
      var pad = "Numpad" + spec.key;
      return !event.shiftKey && (event.code === spec.code || event.code === pad);
    }
    // Hangul letters keep Shift in the match; symbols and named keys ignore it.
    if (/[ㄱ-ㆎ]/.test(spec.key)) {
      return event.shiftKey === !!spec.shift && event.key === spec.key;
    }
    return event.key === spec.key;
  }

  /* ---------- answer keys (Anki: default_answer_keys, set_answer_key) ---------- */

  var answerCache = null;

  function defaultAnswerKeys() { return ["1", "2", "3", "4"]; }

  function storageGet() {
    try { return window.localStorage.getItem(ANSWER_KEYS_STORAGE); } catch (e) { return null; }
  }

  function validList(list) {
    if (!Array.isArray(list) || list.length !== EASES) { return false; }
    return list.every(function (key, index) {
      return typeof key === "string" && key.length === 1 && key !== " " &&
        list.indexOf(key) === index;
    });
  }

  function answerKeys() {
    if (answerCache === null) {
      var list = null;
      try { list = JSON.parse(storageGet() || "null"); } catch (e) { list = null; }
      answerCache = validList(list) ? list : defaultAnswerKeys();
    }
    return answerCache.slice();
  }

  function saveAnswerKeys(list) {
    answerCache = list.slice();
    try {
      if (JSON.stringify(list) === JSON.stringify(defaultAnswerKeys())) {
        window.localStorage.removeItem(ANSWER_KEYS_STORAGE);
      } else {
        window.localStorage.setItem(ANSWER_KEYS_STORAGE, JSON.stringify(list));
      }
    } catch (e) { /* private mode: the choice lasts until the page closes */ }
  }

  function resetAnswerKeys() { saveAnswerKeys(defaultAnswerKeys()); }

  // Single characters the table already uses (without Ctrl or Alt), so a rating key cannot
  // hide another shortcut.
  function reservedKeys() {
    var set = {};
    TABLE.forEach(function (row) {
      row.keys.forEach(function (spec) {
        if (spec.ctrl || spec.alt) { return; }
        if (isLetterSpec(spec)) {
          var name = spec.code.slice(3).toLowerCase();
          set[name] = true;
          set[name.toUpperCase()] = true;
        } else if (spec.key.length === 1) {
          set[spec.key] = true;
        }
      });
    });
    return set;
  }

  // "" when key may be the rating key number `ease` (1-4), else "invalid", "reserved" or
  // "duplicate".
  function checkAnswerKey(ease, key) {
    if (typeof key !== "string" || key.length !== 1 || /\s/.test(key)) { return "invalid"; }
    if (/^[A-Z]$/.test(key)) { key = key.toLowerCase(); }
    var reserved = reservedKeys();
    var keys = answerKeys();
    if (reserved[key] && key !== defaultAnswerKeys()[ease - 1]) { return "reserved"; }
    for (var i = 0; i < EASES; i++) {
      if (i !== ease - 1 && keys[i] === key) { return "duplicate"; }
    }
    return "";
  }

  function setAnswerKey(ease, key) {
    var keys = answerKeys();
    keys[ease - 1] = /^[A-Z]$/.test(key) ? key.toLowerCase() : key;
    saveAnswerKeys(keys);
  }

  function answerSpec(key) {
    if (/^[a-z]$/.test(key)) { return letter(key); }
    if (/^[0-9]$/.test(key)) { return digit(Number(key)); }
    return text(key);
  }

  /* ---------- resolving a key press ---------- */

  function isTyping(target) {
    if (!target || !target.closest) { return false; }
    return !!target.closest("input, select, textarea") || target.isContentEditable === true;
  }

  // The row (and the argument) for a key press, or null when the key is not for us.
  // ctx: { view: "study" | "decks", face: "question" | "answer" }.
  function resolve(event, ctx) {
    if (event.defaultPrevented || event.isComposing || event.repeat) { return null; }
    if (isTyping(event.target) || document.querySelector("dialog[open]")) { return null; }
    var onControl = !!(event.target && event.target.closest &&
      event.target.closest("button, a, summary, [role=menuitem]"));
    for (var i = 0; i < TABLE.length; i++) {
      var row = TABLE[i];
      if (ctx.view !== "study" && !row.anywhere) { continue; }
      if (row.face && row.face !== ctx.face) { continue; }
      if (row.skipOnControl && onControl) { continue; }
      for (var j = 0; j < row.keys.length; j++) {
        if (matchSpec(row.keys[j], event)) {
          var arg = row.keys[j].arg;
          return { id: row.id, arg: arg === undefined ? null : arg, row: row };
        }
      }
    }
    if (ctx.view === "study" && ctx.face === "answer") {
      var keys = answerKeys();
      for (var e = 0; e < EASES; e++) {
        if (matchSpec(answerSpec(keys[e]), event)) { return { id: "rate", arg: e + 1 }; }
      }
    }
    return null;
  }

  function find(id) {
    return TABLE.filter(function (row) { return row.id === id; })[0] || null;
  }

  // The keys to show for a row. The rating row shows the keys chosen in the settings.
  function shownKeys(row) {
    return row.id === "rate" ? answerKeys() : row.show;
  }

  window.srShortcuts = {
    STATUS: STATUS,
    TABLE: TABLE,
    find: find,
    resolve: resolve,
    shownKeys: shownKeys,
    answerKeys: answerKeys,
    defaultAnswerKeys: defaultAnswerKeys,
    checkAnswerKey: checkAnswerKey,
    setAnswerKey: setAnswerKey,
    resetAnswerKeys: resetAnswerKeys
  };
})();
