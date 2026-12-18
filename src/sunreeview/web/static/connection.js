/* Lost-connection notice, shared by every page (deck list, notes, stats, sync, settings, ops).
 *
 * Load this file first. It wraps window.fetch once, so no page needs its own check. For a
 * same-origin /api/ request it watches three things:
 *   - 401 with error "token_required": the session cookie is gone. The notice shows at once.
 *   - a network error: the server is gone. The notice shows after NETWORK_LIMIT in a row.
 *   - a 5xx answer: the notice shows after SERVER_LIMIT in a row.
 * Any other answer resets the count. The notice covers the page (role alertdialog). After a
 * network or 5xx notice it offers a "Try again" button and a later good answer hides it; after a
 * lost cookie it only asks the person to close the app window and start the app again, because
 * only a new launch can fix that.
 *
 * "Try again" asks GET /health (public, Host check only) whether the server answers, then GET
 * /api/decks to see that the session cookie still works: a server restarted on the same port has
 * a new token, so a good /health with a refused cookie turns the notice into the lost-cookie one.
 * These two requests use the real fetch, so they do not touch the failure counts. While they run
 * the button is disabled and aria-busy; a failure is said in the status line (role status).
 * Focus moves to the button when the notice shows and goes back to where it was when it closes.
 * Texts are Korean and English here (the other pages have no shared dictionary); the language
 * follows the same "sunreeview.lang" choice as chrome.js.
 */
(function () {
  "use strict";

  var NETWORK_LIMIT = 2;
  var SERVER_LIMIT = 3;
  var RETRY_TIMEOUT_MS = 5000;
  var HEALTH_PATH = "/health";
  var COOKIE_PROBE_PATH = "/api/decks";
  var LANG_KEY = "sunreeview.lang";
  var STYLE_HREF = "/static/connection.css";
  var TEXT = {
    ko: {
      title: "앱과의 연결이 끊어졌습니다",
      body: "앱 창을 닫고 다시 실행해 주세요.",
      bodyRetry: "앱이 다시 응답하는지 확인해 보세요. 계속 안 되면 앱 창을 닫고 다시 실행해 주세요.",
      retry: "다시 시도",
      checking: "확인하는 중...",
      stillDown: "아직 앱이 응답하지 않습니다. 앱이 실행 중인지 확인하고 다시 시도해 주세요."
    },
    en: {
      title: "The connection to the app was lost",
      body: "Close this app window and start the app again.",
      bodyRetry: "Check whether the app answers again. If it still does not, close this app window and start the app again.",
      retry: "Try again",
      checking: "Checking...",
      stillDown: "The app still does not answer. Make sure it is running, then try again."
    }
  };

  var realFetch = window.fetch;
  if (typeof realFetch !== "function") { return; }

  var networkFailures = 0;
  var serverFailures = 0;
  var overlay = null;
  var lostCookie = false;
  var inerted = [];
  var retryButton = null;
  var statusLine = null;
  var bodyLine = null;
  var returnFocus = null;
  var checking = false;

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
    var body = make("p", "conn-body", lostCookie ? text.body : text.bodyRetry);
    body.id = "conn-body";
    bodyLine = body;
    panel.appendChild(title);
    panel.appendChild(body);
    statusLine = make("p", "conn-status", "");
    statusLine.setAttribute("role", "status");
    statusLine.setAttribute("aria-live", "polite");
    panel.appendChild(statusLine);
    if (!lostCookie) {
      retryButton = make("button", "conn-retry", text.retry);
      retryButton.type = "button";
      retryButton.addEventListener("click", retry);
      panel.appendChild(retryButton);
    }
    overlay.appendChild(panel);
    returnFocus = document.activeElement;
    // Keep the page behind the notice out of reach of the keyboard and screen readers.
    Array.prototype.forEach.call(document.body.children, function (child) {
      if (!child.inert) { child.inert = true; inerted.push(child); }
    });
    document.body.appendChild(overlay);
    (retryButton || panel).focus();
  }

  function hide() {
    if (!overlay) { return; }
    overlay.remove();
    overlay = null;
    retryButton = null;
    statusLine = null;
    bodyLine = null;
    inerted.forEach(function (child) { child.inert = false; });
    inerted = [];
    var back = returnFocus;
    returnFocus = null;
    if (back && back !== document.body && document.contains(back) && typeof back.focus === "function") {
      back.focus();
    }
  }

  // The session cookie no longer works: only a new launch helps, so the notice drops its button.
  function markCookieLost() {
    lostCookie = true;
    if (!overlay) { show(); return; }
    var text = TEXT[language()];
    if (bodyLine) { bodyLine.textContent = text.body; }
    if (statusLine) { statusLine.textContent = ""; }
    if (retryButton) {
      retryButton.remove();
      retryButton = null;
      overlay.firstChild.focus();
    }
  }

  function check(path) {
    var controller = new AbortController();
    var timer = window.setTimeout(function () { controller.abort(); }, RETRY_TIMEOUT_MS);
    return realFetch.call(window, path, {
      cache: "no-store",
      credentials: "same-origin",
      signal: controller.signal
    }).then(function (response) {
      window.clearTimeout(timer);
      return response;
    }, function (error) {
      window.clearTimeout(timer);
      throw error;
    });
  }

  function retryFailed() {
    checking = false;
    if (!retryButton) { return; }
    retryButton.disabled = false;
    retryButton.removeAttribute("aria-busy");
    retryButton.textContent = TEXT[language()].retry;
    statusLine.className = "conn-status";
    statusLine.textContent = TEXT[language()].stillDown;
    // A disabled button drops focus; give it back so the keyboard stays on the notice.
    retryButton.focus();
  }

  function retry() {
    if (checking || !retryButton) { return; }
    checking = true;
    var text = TEXT[language()];
    retryButton.disabled = true;
    retryButton.setAttribute("aria-busy", "true");
    retryButton.textContent = text.checking;
    statusLine.className = "conn-status conn-status-busy";
    statusLine.textContent = text.checking;
    check(HEALTH_PATH).then(function (health) {
      if (!health.ok) { throw new Error("health " + health.status); }
      return check(COOKIE_PROBE_PATH);
    }).then(function (probe) {
      if (probe.status === 401) {
        return probe.json().then(function (body) { return body && body.error === "token_required"; },
          function () { return false; }).then(function (lost) {
          if (!lost) { throw new Error("probe 401"); }
          checking = false;
          markCookieLost();
        });
      }
      if (probe.status >= 500) { throw new Error("probe " + probe.status); }
      checking = false;
      networkFailures = 0;
      serverFailures = 0;
      hide();
    }).catch(retryFailed);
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
        if (body && body.error === "token_required") { markCookieLost(); }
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
