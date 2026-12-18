/* sunReeview course connection and teacher mode: two blocks of the settings dialog.
 *
 * The markup is in index.html. This file fills the texts (Korean and English, following
 * window.srI18n.language()), loads /api/course when the dialog opens and saves the two forms.
 * All text from the server goes in with textContent. The GitHub token is only sent, never shown.
 * No inline script or style attribute is used (CSP).
 */
"use strict";

(function () {
  var dialog = document.getElementById("settings-dialog");
  if (!dialog || !document.getElementById("course-block")) { return; }

  var TEXT = {
    ko: {
      courseTitle: "코스 연결",
      courseHint: "선생님이 알려 준 저장소 이름과 Client ID를 '고급'에 입력하세요. 저장하면 동기화 화면에서 로그인할 수 있습니다.",
      courseHintReady: "보통은 아무것도 바꾸지 않아도 됩니다. 다른 과정에 연결할 때만 '고급'을 여세요.",
      advanced: "고급",
      repoLabel: "저장소 이름 (owner/name)",
      clientLabel: "Client ID",
      clientHint: "선생님이 알려 주는 공개 값입니다. 비밀번호가 아닙니다.",
      save: "저장",
      openSync: "동기화 열기",
      connected: "이 앱은 선생님 과정({repo})에 연결되어 있습니다.",
      needClient: "저장소는 정했지만 Client ID가 없습니다. 선생님이 알려 준 값을 입력하세요.",
      notConnected: "아직 연결하지 않았습니다.",
      lockedEnv: "이 컴퓨터의 환경 설정으로 정해져 있어 여기서 바꿀 수 없습니다.",
      lockedLogin: "바꾸려면 먼저 동기화 화면에서 로그아웃하세요.",
      saved: "저장했습니다.",
      opsTitle: "선생님 모드",
      opsHint: "공개 records 저장소 이름을 입력하고 켜면 운영자 화면에서 학습자 기록을 볼 수 있습니다. 앱을 다시 열 필요가 없습니다.",
      opsRepoLabel: "records 저장소 (owner/name)",
      tokenLabel: "GitHub 토큰 (선택)",
      tokenHint: "운영자 화면의 '지금 검증 실행' 버튼에만 쓰입니다. 이 컴퓨터의 파일에만 저장하며 화면에 다시 보이지 않습니다.",
      tokenSaved: "토큰이 저장되어 있습니다.",
      tokenEnv: "환경 변수의 토큰을 쓰고 있습니다.",
      tokenNone: "저장된 토큰이 없습니다.",
      tokenClear: "토큰 지우기",
      tokenCleared: "토큰을 지웠습니다.",
      opsOn: "켜기",
      opsUpdate: "저장",
      opsOff: "끄기",
      opsOpen: "운영자 화면 열기",
      opsIsOn: "켜져 있습니다: {repo}",
      opsIsOff: "꺼져 있습니다.",
      errBadRepo: "저장소 이름은 owner/name 형식이어야 합니다. 주소나 경로는 쓸 수 없습니다.",
      errBadClient: "Client ID에는 영문, 숫자, 점, 밑줄만 쓸 수 있습니다.",
      errBadToken: "토큰 형식이 올바르지 않습니다.",
      errLocked: "이 코스는 환경 설정으로 정해져 있어 바꿀 수 없습니다.",
      errLoggedIn: "먼저 동기화 화면에서 GitHub 로그아웃을 하세요.",
      errGeneric: "저장하지 못했습니다. 다시 시도해 주세요.",
      errNetwork: "앱에 연결할 수 없습니다. 앱이 아직 실행 중인가요?"
    },
    en: {
      courseTitle: "Connect a course",
      courseHint: "Enter the repository name and Client ID from your teacher under 'Advanced'. After saving, you can log in on the sync screen.",
      courseHintReady: "Usually you change nothing here. Open 'Advanced' only to join a different course.",
      advanced: "Advanced",
      repoLabel: "Repository (owner/name)",
      clientLabel: "Client ID",
      clientHint: "Your teacher gives you this public value. It is not a password.",
      save: "Save",
      openSync: "Open sync",
      connected: "This app is connected to your teacher's course ({repo}).",
      needClient: "The repository is set but the Client ID is missing. Enter the value from your teacher.",
      notConnected: "Not connected yet.",
      lockedEnv: "This computer's environment sets the course, so it cannot be changed here.",
      lockedLogin: "To change it, log out on the sync screen first.",
      saved: "Saved.",
      opsTitle: "Teacher mode",
      opsHint: "Enter the public records repository and turn it on to see learner records on the operator screen. No restart is needed.",
      opsRepoLabel: "Records repository (owner/name)",
      tokenLabel: "GitHub token (optional)",
      tokenHint: "Only the \"Run validation now\" button of the operator screen uses it. It stays in a file on this computer and is never shown again.",
      tokenSaved: "A token is saved.",
      tokenEnv: "The token of the environment variable is in use.",
      tokenNone: "No token is saved.",
      tokenClear: "Delete token",
      tokenCleared: "The token was deleted.",
      opsOn: "Turn on",
      opsUpdate: "Save",
      opsOff: "Turn off",
      opsOpen: "Open operator screen",
      opsIsOn: "On: {repo}",
      opsIsOff: "Off.",
      errBadRepo: "Write the repository as owner/name. An address or a path is not allowed.",
      errBadClient: "The Client ID has only letters, digits, dots and underscores.",
      errBadToken: "The token is not in the right shape.",
      errLocked: "This course is set by the environment and cannot be changed.",
      errLoggedIn: "Log out of GitHub on the sync screen first.",
      errGeneric: "Could not save. Please try again.",
      errNetwork: "Cannot reach the app. Is it still running?"
    }
  };
  var ERROR_KEY = {
    bad_repo: "errBadRepo", bad_client_id: "errBadClient", bad_token: "errBadToken",
    course_locked: "errLocked", course_logged_in: "errLoggedIn"
  };

  function $(id) { return document.getElementById(id); }
  function lang() {
    return window.srI18n && window.srI18n.language() === "en" ? "en" : "ko";
  }
  function t(key, vars) {
    var text = TEXT[lang()][key];
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, function (whole, name) { return String(vars[name]); });
    }
    return text;
  }

  function api(method, url, json) {
    var init = { method: method, headers: {}, credentials: "same-origin" };
    if (json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(json);
    }
    return fetch(url, init).then(function (response) {
      return response.json().catch(function () { return null; }).then(function (body) {
        return { ok: response.ok, body: body };
      });
    }, function () { return { ok: false, body: { error: "network" } }; });
  }

  function errorText(body) {
    var code = body && body.error;
    if (code === "network") { return t("errNetwork"); }
    return t(ERROR_KEY[code] || "errGeneric");
  }
  function show(id, text, ok) {
    var node = $(id);
    node.textContent = text;
    node.classList.toggle("ok", !!ok);
  }
  function fail(id, text) {
    var node = $(id);
    node.textContent = text || "";
    node.hidden = !text;
  }

  var view = null;

  function paintTexts() {
    Array.prototype.forEach.call(dialog.querySelectorAll("[data-course-text]"), function (node) {
      node.textContent = t(node.getAttribute("data-course-text"));
    });
  }

  function paintSync(sync) {
    var locked = sync.locked !== null;
    var repo = $("course-repo");
    var client = $("course-client");
    if (document.activeElement !== repo) { repo.value = sync.operator_repo || ""; }
    if (document.activeElement !== client) { client.value = sync.client_id || ""; }
    repo.disabled = locked;
    client.disabled = locked;
    $("course-save").disabled = locked;
    $("course-open-sync").hidden = !sync.ready;
    $("course-hint").textContent = t(sync.ready ? "courseHintReady" : "courseHint");
    // Folded while the course is set (the learner changes nothing); open when it is not.
    if (!sync.ready) { $("course-advanced").open = true; }
    var text = t("notConnected");
    if (sync.ready) { text = t("connected", { repo: sync.operator_repo }); }
    else if (sync.operator_repo) { text = t("needClient"); }
    if (sync.locked === "env") { text += " " + t("lockedEnv"); }
    if (sync.locked === "logged_in") { text += " " + t("lockedLogin"); }
    show("course-status", text, sync.ready);
  }

  function paintOps(ops) {
    var repo = $("ops-repo");
    if (document.activeElement !== repo) { repo.value = ops.records_repo || ""; }
    $("ops-save").textContent = t(ops.enabled ? "opsUpdate" : "opsOn");
    $("ops-off").hidden = !ops.enabled;
    $("ops-open").hidden = !ops.enabled;
    $("ops-token-clear").hidden = !ops.enabled || !ops.has_token || ops.token_from_env;
    show("ops-status", ops.enabled ? t("opsIsOn", { repo: ops.records_repo }) : t("opsIsOff"), ops.enabled);
    var state = ops.token_from_env ? t("tokenEnv") : t(ops.has_token ? "tokenSaved" : "tokenNone");
    $("ops-token-state").textContent = state;
  }

  function paint() {
    paintTexts();
    if (!view) { return; }
    paintSync(view.sync);
    paintOps(view.ops);
  }

  function load() {
    return api("GET", "/api/course").then(function (res) {
      if (res.ok) { view = res.body; paint(); }
    });
  }

  function saveCourse() {
    fail("course-error", "");
    var body = { operator_repo: $("course-repo").value };
    var client = $("course-client");
    var shown = view && view.sync.client_id;
    if (client.value.trim() !== "" && client.value.trim() !== shown) { body.client_id = client.value; }
    api("POST", "/api/course/sync", body).then(function (res) {
      if (!res.ok) { fail("course-error", errorText(res.body)); return; }
      view = res.body;
      paint();
      if (view.sync.ready) { show("course-status", t("saved") + " " + t("connected", { repo: view.sync.operator_repo }), true); }
    });
  }

  function saveOps(extra) {
    fail("ops-error", "");
    var body = { records_repo: $("ops-repo").value };
    var token = $("ops-token").value;
    if (token.trim() !== "") { body.token = token; }
    if (extra) { Object.keys(extra).forEach(function (key) { body[key] = extra[key]; }); }
    return api("POST", "/api/course/ops", body).then(function (res) {
      if (!res.ok) { fail("ops-error", errorText(res.body)); return false; }
      $("ops-token").value = "";
      view = res.body;
      paint();
      return true;
    });
  }

  function clearToken() {
    // The button is only shown while the mode is on, so the saved repository exists.
    fail("ops-error", "");
    api("POST", "/api/course/ops", { records_repo: view.ops.records_repo, token: "" }).then(function (res) {
      if (!res.ok) { fail("ops-error", errorText(res.body)); return; }
      view = res.body;
      paint();
      show("ops-status", t("tokenCleared"), true);
    });
  }

  function opsOff() {
    fail("ops-error", "");
    api("POST", "/api/course/ops/off", {}).then(function (res) {
      if (!res.ok) { fail("ops-error", errorText(res.body)); return; }
      view = res.body;
      paint();
    });
  }

  function onEnter(id, handler) {
    // The dialog is a form: Enter would close it. Save instead.
    $(id).addEventListener("keydown", function (event) {
      if (event.key === "Enter") { event.preventDefault(); handler(); }
    });
  }

  $("course-save").addEventListener("click", saveCourse);
  $("ops-save").addEventListener("click", function () { saveOps(null); });
  $("ops-token-clear").addEventListener("click", clearToken);
  $("ops-off").addEventListener("click", opsOff);
  onEnter("course-repo", saveCourse);
  onEnter("course-client", saveCourse);
  onEnter("ops-repo", function () { saveOps(null); });
  onEnter("ops-token", function () { saveOps(null); });

  new MutationObserver(function () { if (dialog.open) { load(); } })
    .observe(dialog, { attributes: true, attributeFilter: ["open"] });
  new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });
  paintTexts();
  if (dialog.open) { load(); }
})();
