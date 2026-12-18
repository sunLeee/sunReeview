/* Lost-connection notice, shared by every page (deck list, notes, stats, sync, settings, ops).
 *
 * Load this file first. It wraps window.fetch once, so no page needs its own check. For a
 * same-origin /api/ request it watches three things:
 *   - 401 with error "token_required": the session cookie is gone. The notice shows at once.
 *   - a network error: the server is gone. The notice shows after NETWORK_LIMIT in a row.
 *   - a 5xx answer: the notice shows after SERVER_LIMIT in a row.
 * Any other answer resets the count. The notice covers the page (role alertdialog) and asks the
 * person to close the app window and start the app again. After a network or 5xx notice, a later
 * good answer hides it; after a lost cookie it stays, because only a new launch can fix that.
 * Texts are Korean and English here (the other pages have no shared dictionary); the language
 * follows the same "sunreeview.lang" choice as chrome.js.
 */
(function () {
  "use strict";

  var NETWORK_LIMIT = 2;
  var SERVER_LIMIT = 3;
  var LANG_KEY = "sunreeview.lang";
  var STYLE_HREF = "/static/connection.css";
  var TEXT = {
    ko: {
      title: "앱과의 연결이 끊어졌습니다",
      body: "앱 창을 닫고 다시 실행해 주세요."
    },
    en: {
      title: "The connection to the app was lost",
      body: "Close this app window and start the app again."
    }
  };

  var realFetch = window.fetch;
  if (typeof realFetch !== "function") { return; }

  var networkFailures = 0;
  var serverFailures = 0;
  var overlay = null;
  var lostCookie = false;
  var inerted = [];

  function language() {
    var saved = null;
    try { saved = window.localStorage.getItem(LANG_KEY); } catch (e) { saved = null; }
    if (saved === "ko" || saved === "en") { return saved; }
    var first = String((navigator.languages && navigator.languages[0]) || navigator.language || "ko");
    return first.toLowerCase().indexOf("en") === 0 ? "en" : "ko";
  }

  function make(tag, className, text) {
    var node = document.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  }

  function ensureStyle() {
    if (document.querySelector('link[href="' + STYLE_HREF + '"]')) { return; }
    var link = document.createElement("link");
    link.rel = "stylesheet";
    link.href = STYLE_HREF;
    document.head.appendChild(link);
  }

  function show() {
    if (overlay || !document.body) { return; }
    var text = TEXT[language()];
    overlay = document.createElement("div");
    overlay.className = "conn-overlay";
    overlay.setAttribute("role", "alertdialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-labelledby", "conn-title");
    overlay.setAttribute("aria-describedby", "conn-body");
    var panel = document.createElement("div");
    panel.className = "conn-panel";
    panel.tabIndex = -1;
    var title = make("h2", "conn-title", text.title);
    title.id = "conn-title";
    var body = make("p", "conn-body", text.body);
    body.id = "conn-body";
    panel.appendChild(title);
    panel.appendChild(body);
    overlay.appendChild(panel);
    // Keep the page behind the notice out of reach of the keyboard and screen readers.
    Array.prototype.forEach.call(document.body.children, function (child) {
      if (!child.inert) { child.inert = true; inerted.push(child); }
    });
    document.body.appendChild(overlay);
    panel.focus();
  }

  function hide() {
    if (!overlay) { return; }
    overlay.remove();
    overlay = null;
    inerted.forEach(function (child) { child.inert = false; });
    inerted = [];
  }

  function failedNetwork() {
    networkFailures += 1;
    if (networkFailures >= NETWORK_LIMIT) { show(); }
  }

  function failedServer() {
    serverFailures += 1;
    if (serverFailures >= SERVER_LIMIT) { show(); }
  }

  function succeeded() {
    networkFailures = 0;
    serverFailures = 0;
    if (!lostCookie) { hide(); }
  }

  function isApiRequest(input) {
    try {
      var url = new URL(typeof input === "string" ? input : input.url, window.location.href);
      return url.origin === window.location.origin && url.pathname.indexOf("/api/") === 0;
    } catch (e) {
      return false;
    }
  }

  function inspect(response) {
    if (response.status === 401) {
      response.clone().json().then(function (body) {
        if (body && body.error === "token_required") {
          lostCookie = true;
          show();
        }
      }, function () { /* not our JSON: leave it to the page */ });
    } else if (response.status >= 500) {
      failedServer();
    } else {
      succeeded();
    }
  }

  // Load the style sheet now, while the server still answers: after a shutdown it cannot.
  ensureStyle();

  window.fetch = function (input) {
    var watched = isApiRequest(input);
    return realFetch.apply(this, arguments).then(function (response) {
      if (watched) { inspect(response); }
      return response;
    }, function (error) {
      if (watched && !(error && error.name === "AbortError")) { failedNetwork(); }
      throw error;
    });
  };
})();
