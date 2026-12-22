/* sunReeview operator dashboard: learner list, one learner, cohort, the 28 metrics.
 *
 * Read-only except two buttons (fetch the records now, run the validator now). No framework,
 * no build step, no inline style. Every text from the server (names, deck names, card keys)
 * is put in the page with textContent, never as HTML. Charts are inline SVG built with
 * createElementNS; colours come from CSS classes.
 */
"use strict";

(function () {
  var NS = "http://www.w3.org/2000/svg";

  var DICT = {
    ko: {
      skip: "본문으로 건너뛰기", tag: "운영자",
      "region.dispatch": "검증 실행", "region.joincode": "가입 코드",
      "nav.learners": "학습자", "nav.cohort": "코호트", "nav.metrics": "지표 28개",
      banner: "읽기 전용 화면입니다. 모든 값은 학습자의 자기 보고 기록입니다. 기준일 {asof}, 오늘 {today}.",
      "banner.none": "읽기 전용 화면입니다. 모든 값은 학습자의 자기 보고 기록입니다. 오늘 {today}.",
      loading: "불러오는 중...", error: "화면을 불러오지 못했습니다.", back: "← 학습자 목록",
      "off.body": "선생님 모드가 꺼져 있습니다. 설정에서 records 저장소를 입력해 켜세요.",
      "off.open": "설정 열기",
      "state.syncing": "동기화 중", "state.sharing_paused": "공유 중지", "state.unknown": "알 수 없음",
      "state.pending": "승인 대기", "state.consent_outdated": "동의 갱신 필요", "state.erased": "삭제됨",
      "state.paused": "중지", "state.no_consent": "동의 대기", "state.profile_error": "프로필 오류",
      "hint.hidden": "이 학습자의 기록은 보이지 않습니다. 동의하지 않았거나 삭제되었습니다.",
      "hint.erased": "삭제됨. 기록과 지표를 보이지 않습니다.",
      "hint.unknown": "마지막 병합이 오래되었습니다. 학습하지 않은 것이 아닐 수 있습니다.",
      "hint.sharing_paused": "학습자가 공유를 껐습니다. 끈 시점까지의 기록만 있습니다.",
      "hint.consent_outdated": "동의 버전이 낮습니다. 기록은 이전 동의 기준입니다.",
      "hint.paused": "운영자가 중지한 학습자입니다.",
      "health.badge": "기록 손상",
      "health.partial": "일부 줄이 손상되어 읽은 부분만 계산했습니다.",
      "health.error": "이 학습자의 기록을 읽지 못했습니다. 다른 학습자는 정상입니다.",
      "health.app_update_needed": "앱 업데이트가 필요합니다. 이 학습자의 계산을 멈췄습니다.",
      "warn.course_unreadable": "course.json을 읽지 못했습니다. 기본값을 씁니다.",
      "warn.roster_unreadable": "roster.yml을 읽지 못했습니다. 모든 학습자가 승인 대기로 보입니다.",
      "col.name": "이름", "col.state": "상태", "col.last": "마지막 활동", "col.d7": "7일", "col.d30": "30일",
      "col.streak": "연속일", "col.pass": "정답률", "col.new": "새", "col.review": "복습", "col.overdue": "연체",
      "col.leech": "leech", "col.warn": "경고", "col.deck": "덱", "col.answers": "답변", "col.cards": "카드",
      "col.retention": "유지율", "col.lapses": "lapse", "col.lapse_rate": "lapse 비율", "col.seconds": "초",
      "col.learners": "학습자", "col.studied": "평균 학습 카드", "col.progress": "평균 진도", "col.passed": "통과율",
      "col.card": "카드", "col.n": "표본 n", "col.again": "Again 비율", "col.sched": "스케줄러",
      "col.no": "번호", "col.metric": "지표", "col.status": "상태", "col.reason": "이유",
      "col.week": "주", "col.period": "기간", "col.young": "young", "col.mature": "mature", "col.all": "전체",
      "inactive": "{n}일 활동 없음", "inactive.never": "기록 없음", "none": "없음", "id": "ID {id}",
      "counts": "상태별 학습자 수",
      "enroll.line": "등록 현황: {n}명, 최근 등록 {date}", "enroll.none": "등록 현황: 아직 등록한 학습자가 없습니다.",
      "t.today": "오늘 (부분 값)", "t.d7": "최근 7일", "t.d30": "최근 30일", "t.streak": "현재/최장 연속일",
      "t.pass": "정답률", "t.newrev": "새 / 복습", "t.overdue": "연체 카드", "t.leech": "leech", "t.time": "총 학습 시간",
      "s.daily": "일별 답변 수 (최근 90일)", "s.calendar": "학습 달력 (최근 26주)", "s.buttons": "답변 버튼 분포",
      "s.states": "카드 상태 분포", "s.future": "미래 예정 (오늘부터 30일)", "s.retention": "유지율",
      "s.hourly": "시간대별 답변", "s.decks": "덱별 표", "s.habits": "학습 습관", "s.manual": "수동 개입과 장치",
      "legend.passed": "통과", "legend.failed": "실패", "legend.total": "전체",
      "btn.again": "Again", "btn.hard": "Hard", "btn.good": "Good", "btn.easy": "Easy",
      "stage.learning": "학습 중", "stage.young": "young", "stage.mature": "mature", "stage.all": "전체",
      "per.d30": "30일", "per.all": "전체", "per.today": "오늘", "per.yesterday": "어제", "per.week": "주",
      "per.month": "월", "per.year": "연",
      "cs.new": "새 카드", "cs.learning": "학습 중", "cs.young": "young", "cs.mature": "mature",
      "cs.suspended": "보류",
      "cs.note": "복습 기록이 있는 카드만 셉니다. 덱의 전체 카드 수는 알 수 없습니다.",
      "future.over": "연체", "future.later": "30일 뒤",
      "k.ratio30": "30일 학습일 비율", "k.days7": "7일 학습일", "k.days30": "30일 학습일", "k.days90": "90일 학습일",
      "k.longestgap": "최장 공백(일)", "k.meangap": "평균 공백(일)",
      "k.sessions": "세션 수", "k.cardsper": "세션당 카드", "k.secper": "세션당 초", "k.mainhour": "주된 시간대",
      "k.median": "답변 시간 중앙값(ms)", "k.mean": "답변 시간 평균(ms)", "k.rushing": "빠른 답변(1초 미만)",
      "k.idle": "idle(60초 이상, 가정)", "k.devices": "장치 id 수", "k.overlaps": "장치 세션 겹침",
      "k.early": "조기 복습 비율", "k.latemean": "평균 연체 일수", "k.lapses": "lapse 수", "k.lapserate": "lapse 비율",
      "k.perday": "일평균 답변", "k.secans": "답변당 초", "k.revnew": "신규당 복습",
      "k.undo": "취소(undo) 줄", "k.ops": "개입", "k.why": "일정 변경",
      "c.activity": "활동 학습자 수 분포 (최근 7일 답변 수)", "c.inactive": "비활동 학습자",
      "c.decks": "덱별 평균 진도", "c.weekly": "주별 답변 수 (ISO 주)", "c.sched": "스케줄러 코호트별 유지율",
      "c.hardest": "가장 어려운 카드 (표본 n 포함)", "c.hidden": "보이지 않는 학습자 {n}명",
      "c.visible": "볼 수 있는 학습자", "c.active": "최근 7일 활동 학습자",
      "c.noinactive": "비활동 경고가 없습니다.",
      "m.title": "복습 지표 28개", "m.note": "계획 4.4절. 가능, 부분, 불가를 구분합니다.",
      "m.ok": "가능", "m.partial": "부분", "m.unavailable": "불가", "sync.mixed": "sm2와 fsrs6은 섞지 않습니다.",
            "weekday": "월,화,수,목,금,토,일",
      "rec.merge": "마지막 병합 {when}", "rec.nomerge": "병합 기록 없음", "rec.fetched": "마지막 가져오기 {when}",
      "rec.never": "아직 가져오지 못했습니다.", "rec.stale": "기록이 낡았습니다. 주기({n}분)보다 오래 가져오지 못했습니다.",
      "rec.failed": "지금 가져오기를 요청하지 못했습니다. 다시 시도하세요.",
      "table.show": "표로 보기", "table.item": "항목", "table.total": "합계", "table.answers": "답변 수",
      "chart.summary": "합계 {total}, 가장 큰 값 {label} {max}", "chart.summaryNone": "값이 없습니다.",
      "rec.refresh": "지금 가져오기", "rec.busy": "가져오는 중...", "rec.changed": "바뀐 학습자 {n}명",
      "err.history_changed": "저장소 이력이 바뀌었습니다(강제 푸시). 가져오기를 멈추고 마지막 정상 기록을 보여 줍니다.",
      "err.git_failed": "git으로 가져오지 못했습니다.", "err.network": "GitHub에 연결하지 못했습니다.",
      "err.rate_limited": "GitHub 요청 한도에 걸렸습니다. 잠시 뒤 다시 시도하세요.",
      "err.bad_archive": "받은 파일이 안전하지 않아 버렸습니다.", "err.too_large": "받은 파일이 한도보다 커서 버렸습니다.",
      "err.bad_folder": "기록 폴더를 갱신하지 못했습니다.",
      "dispatch.button": "지금 검증 실행", "dispatch.busy": "실행 중...",
      "dispatch.note": "자동 실행은 GitHub 사정으로 40분 이상 늦을 수 있습니다 (2026-12-17 관찰).",
      "dispatch.no_token": "운영자 토큰(SUNREEVIEW_GITHUB_TOKEN)이 없어 검증을 실행할 수 없습니다.",
      "dispatch.no_repo": "기록 저장소 이름을 알 수 없어 검증을 실행할 수 없습니다.",
      "dispatch.starting": "실행을 요청하는 중입니다.",
      "dispatch.waiting": "요청했습니다. 실행이 시작되기를 기다립니다.",
      "dispatch.queued": "대기 중입니다. 곧 시작합니다.",
      "dispatch.in_progress": "검증이 실행 중입니다.",
      "dispatch.success": "검증이 성공했습니다. 대시보드를 새로 읽었습니다.",
      "dispatch.failure": "검증이 실패했습니다. GitHub Actions에서 로그를 확인하세요.",
      "dispatch.other": "검증이 끝났습니다. 결과: {c}. 대시보드를 새로 읽었습니다.",
      "dispatch.timeout": "2분 안에 끝나지 않았습니다. GitHub Actions에서 확인하세요.",
      "dispatch.cooldown": "방금 실행을 요청했습니다. {n}초 뒤에 다시 누를 수 있습니다.",
      "dispatch.ops_dispatch_cooldown": "방금 실행을 요청했습니다. 잠시 뒤에 다시 누르세요.",
      "dispatch.ops_dispatch_rejected": "GitHub가 토큰을 받아들이지 않았습니다. repo와 workflow 권한을 확인하세요.",
      "dispatch.ops_dispatch_not_found": "기록 저장소나 검증 워크플로를 찾지 못했습니다.",
      "dispatch.ops_dispatch_rate_limited": "GitHub 요청 한도에 걸렸습니다. 잠시 뒤 다시 시도하세요.",
      "dispatch.ops_dispatch_network": "GitHub에 연결하지 못했습니다.",
      "dispatch.failed": "검증 실행을 요청하지 못했습니다.",
      "joincode.show": "가입 코드 보기", "joincode.copy": "복사", "joincode.copied": "복사했습니다.",
      "joincode.label": "가입 코드", "joincode.note": "30초 뒤에 다시 숨깁니다.",
      "joincode.none": "이 컴퓨터에 저장된 가입 코드가 없습니다. 터미널에서 uv run sunreeview ops set-join-code 기록폴더를 다시 실행하면 저장됩니다.",
      "joincode.failed": "가입 코드를 불러오지 못했습니다."
    },
    en: {
      skip: "Skip to content", tag: "Operator",
      "region.dispatch": "Validation", "region.joincode": "Join code",
      "nav.learners": "Learners", "nav.cohort": "Cohort", "nav.metrics": "28 metrics",
      banner: "Read-only. Every value is self-reported by learners. As of {asof}, today {today}.",
      "banner.none": "Read-only. Every value is self-reported by learners. Today {today}.",
      loading: "Loading...", error: "Could not load this screen.", back: "← Learners",
      "off.body": "Teacher mode is off. Turn it on in the settings with the records repository.",
      "off.open": "Open settings",
      "state.syncing": "Syncing", "state.sharing_paused": "Sharing paused", "state.unknown": "Unknown",
      "state.pending": "Pending", "state.consent_outdated": "Consent outdated", "state.erased": "Erased",
      "state.paused": "Paused", "state.no_consent": "Awaiting consent", "state.profile_error": "Profile error",
      "hint.hidden": "This learner's records are not shown: no consent, or erased.",
      "hint.erased": "Erased. Records and metrics are not shown.",
      "hint.unknown": "The last merge is old. It does not mean the learner stopped studying.",
      "hint.sharing_paused": "The learner switched sharing off. Records stop at that point.",
      "hint.consent_outdated": "The consent version is old. Records follow the earlier consent.",
      "hint.paused": "This learner was paused by the operator.",
      "health.badge": "Damaged data",
      "health.partial": "Some lines are damaged. Only the readable part is counted.",
      "health.error": "This learner's records could not be read. Other learners are fine.",
      "health.app_update_needed": "An app update is needed. Calculation for this learner stopped.",
      "warn.course_unreadable": "course.json could not be read. Defaults are used.",
      "warn.roster_unreadable": "roster.yml could not be read. Every learner looks pending.",
      "col.name": "Name", "col.state": "State", "col.last": "Last active", "col.d7": "7 days", "col.d30": "30 days",
      "col.streak": "Streak", "col.pass": "Pass rate", "col.new": "New", "col.review": "Review", "col.overdue": "Overdue",
      "col.leech": "Leech", "col.warn": "Warning", "col.deck": "Deck", "col.answers": "Answers", "col.cards": "Cards",
      "col.retention": "Retention", "col.lapses": "Lapses", "col.lapse_rate": "Lapse rate", "col.seconds": "Seconds",
      "col.learners": "Learners", "col.studied": "Mean cards studied", "col.progress": "Mean progress", "col.passed": "Pass rate",
      "col.card": "Card", "col.n": "n", "col.again": "Again rate", "col.sched": "Scheduler",
      "col.no": "No.", "col.metric": "Metric", "col.status": "Status", "col.reason": "Reason",
      "col.week": "Week", "col.period": "Period", "col.young": "young", "col.mature": "mature", "col.all": "All",
      "inactive": "No activity for {n} days", "inactive.never": "No answers yet", "none": "none", "id": "ID {id}",
      "counts": "Learners by state",
      "enroll.line": "Enrollment: {n} learners, latest {date}", "enroll.none": "Enrollment: no learner is enrolled yet.",
      "t.today": "Today (partial)", "t.d7": "Last 7 days", "t.d30": "Last 30 days", "t.streak": "Streak now / longest",
      "t.pass": "Pass rate", "t.newrev": "New / review", "t.overdue": "Overdue cards", "t.leech": "Leech", "t.time": "Total study time",
      "s.daily": "Answers per day (last 90 days)", "s.calendar": "Study calendar (last 26 weeks)", "s.buttons": "Answer buttons",
      "s.states": "Card states", "s.future": "Upcoming (next 30 days)", "s.retention": "Retention",
      "s.hourly": "Answers by hour", "s.decks": "By deck", "s.habits": "Study habits", "s.manual": "Manual actions and devices",
      "legend.passed": "Passed", "legend.failed": "Failed", "legend.total": "All",
      "btn.again": "Again", "btn.hard": "Hard", "btn.good": "Good", "btn.easy": "Easy",
      "stage.learning": "Learning", "stage.young": "Young", "stage.mature": "Mature", "stage.all": "All",
      "per.d30": "30 days", "per.all": "All", "per.today": "Today", "per.yesterday": "Yesterday", "per.week": "Week",
      "per.month": "Month", "per.year": "Year",
      "cs.new": "New", "cs.learning": "Learning", "cs.young": "Young", "cs.mature": "Mature",
      "cs.suspended": "Suspended",
      "cs.note": "Only cards with review records are counted. The deck's full card count is not known.",
      "future.over": "Overdue", "future.later": "Later",
      "k.ratio30": "Study-day ratio, 30 days", "k.days7": "Study days, 7", "k.days30": "Study days, 30", "k.days90": "Study days, 90",
      "k.longestgap": "Longest gap (days)", "k.meangap": "Mean gap (days)",
      "k.sessions": "Sessions", "k.cardsper": "Cards per session", "k.secper": "Seconds per session", "k.mainhour": "Main hour",
      "k.median": "Median answer time (ms)", "k.mean": "Mean answer time (ms)", "k.rushing": "Rushing (under 1 s)",
      "k.idle": "Idle (60 s or more, assumed)", "k.devices": "Device ids", "k.overlaps": "Session overlaps",
      "k.early": "Early reviews", "k.latemean": "Mean days late", "k.lapses": "Lapses", "k.lapserate": "Lapse rate",
      "k.perday": "Answers per day", "k.secans": "Seconds per answer", "k.revnew": "Reviews per new card",
      "k.undo": "Undo lines", "k.ops": "Overrides", "k.why": "Schedule changes",
      "c.activity": "Active learners (answers in the last 7 days)", "c.inactive": "Inactive learners",
      "c.decks": "Mean progress by deck", "c.weekly": "Answers per ISO week", "c.sched": "Retention by scheduler cohort",
      "c.hardest": "Hardest cards (with sample size n)", "c.hidden": "{n} learners not shown",
      "c.visible": "Visible learners", "c.active": "Active in the last 7 days",
      "c.noinactive": "No inactivity warnings.",
      "m.title": "The 28 review metrics", "m.note": "Plan 4.4. Available, partial or unavailable.",
      "m.ok": "Available", "m.partial": "Partial", "m.unavailable": "Unavailable", "sync.mixed": "sm2 and fsrs6 are never mixed.",
            "weekday": "Mon,Tue,Wed,Thu,Fri,Sat,Sun",
      "rec.merge": "Last merge {when}", "rec.nomerge": "No merge on record", "rec.fetched": "Last fetch {when}",
      "rec.never": "Nothing fetched yet.", "rec.stale": "The records are stale: no fetch for longer than the period ({n} min).",
      "rec.failed": "Could not start the fetch. Try again.",
      "table.show": "Show as table", "table.item": "Item", "table.total": "Total", "table.answers": "Answers",
      "chart.summary": "Total {total}, highest {label} {max}", "chart.summaryNone": "No values.",
      "rec.refresh": "Fetch now", "rec.busy": "Fetching...", "rec.changed": "{n} learners changed",
      "err.history_changed": "The repository history changed (force push). Fetching stopped; the last good records are shown.",
      "err.git_failed": "Fetching with git failed.", "err.network": "Could not reach GitHub.",
      "err.rate_limited": "GitHub rate limit reached. Try again later.",
      "err.bad_archive": "The downloaded file was unsafe and was dropped.", "err.too_large": "The downloaded file was over the limit and was dropped.",
      "err.bad_folder": "Could not update the records folder.",
      "dispatch.button": "Run validation now", "dispatch.busy": "Running...",
      "dispatch.note": "The scheduled run can be 40 minutes or more late because of GitHub (seen 2026-12-17).",
      "dispatch.no_token": "The operator token (SUNREEVIEW_GITHUB_TOKEN) is missing, so validation cannot run.",
      "dispatch.no_repo": "The records repository name is unknown, so validation cannot run.",
      "dispatch.starting": "Requesting a run.",
      "dispatch.waiting": "Requested. Waiting for the run to start.",
      "dispatch.queued": "Queued. It starts soon.",
      "dispatch.in_progress": "Validation is running.",
      "dispatch.success": "Validation succeeded. The dashboard was read again.",
      "dispatch.failure": "Validation failed. Check the log in GitHub Actions.",
      "dispatch.other": "Validation ended. Result: {c}. The dashboard was read again.",
      "dispatch.timeout": "It did not finish within 2 minutes. Check GitHub Actions.",
      "dispatch.cooldown": "A run was just requested. You can press again in {n} s.",
      "dispatch.ops_dispatch_cooldown": "A run was just requested. Try again shortly.",
      "dispatch.ops_dispatch_rejected": "GitHub did not accept the token. Check the repo and workflow scopes.",
      "dispatch.ops_dispatch_not_found": "The records repository or the validation workflow was not found.",
      "dispatch.ops_dispatch_rate_limited": "GitHub rate limit reached. Try again later.",
      "dispatch.ops_dispatch_network": "Could not reach GitHub.",
      "dispatch.failed": "Could not request a validation run.",
      "joincode.show": "Show join code", "joincode.copy": "Copy", "joincode.copied": "Copied.",
      "joincode.label": "Join code", "joincode.note": "It hides again after 30 seconds.",
      "joincode.none": "No join code is stored on this computer. Run uv run sunreeview ops set-join-code <records folder> in a terminal again to store it.",
      "joincode.failed": "Could not load the join code."
    }
  };

  var STATE_CLASS = {
    syncing: "good", sharing_paused: "info", unknown: "warn", pending: "info",
    consent_outdated: "warn", erased: "bad", paused: "warn", no_consent: "info", profile_error: "bad"
  };
  var METRIC_CLASS = { ok: "good", partial: "warn", unavailable: "bad" };

  var lang = detectLang();
  var main = document.getElementById("main");
  var decksInfo = {};

  /* ---------- helpers ---------- */

  function storageGet(key) { try { return window.localStorage.getItem(key); } catch (e) { return null; } }

  /* Korean is the default; "auto" is English only when the browser asks for English. */
  function detectLang() {
    var saved = storageGet("sunreeview.lang");
    if (saved === "ko" || saved === "en") { return saved; }
    var first = String((navigator.languages && navigator.languages[0]) || navigator.language || "ko");
    return first.toLowerCase().indexOf("en") === 0 ? "en" : "ko";
  }

  function hasKey(key) { return Boolean((DICT[lang] && DICT[lang][key]) || DICT.ko[key]); }

  function t(key, vars) {
    var text = (DICT[lang] && DICT[lang][key]) || DICT.ko[key] || key;
    if (vars) { Object.keys(vars).forEach(function (k) { text = text.split("{" + k + "}").join(String(vars[k])); }); }
    return text;
  }

  function h(tag, props) {
    var el = document.createElement(tag);
    Object.keys(props || {}).forEach(function (key) {
      var v = props[key];
      if (v === null || v === undefined || v === false) { return; }
      if (key === "class") { el.className = v; }
      else if (key.indexOf("on") === 0) { el.addEventListener(key.slice(2), v); }
      else { el.setAttribute(key, v === true ? "" : String(v)); }
    });
    for (var i = 2; i < arguments.length; i++) { kid(el, arguments[i]); }
    return el;
  }
  function kid(el, k) {
    if (Array.isArray(k)) { k.forEach(function (x) { kid(el, x); }); }
    else if (k !== null && k !== undefined && k !== false) { el.append(k); }
  }
  function s(tag, props) {
    var el = document.createElementNS(NS, tag);
    Object.keys(props || {}).forEach(function (key) { el.setAttribute(key, String(props[key])); });
    for (var i = 2; i < arguments.length; i++) { if (arguments[i]) { el.append(arguments[i]); } }
    return el;
  }
  function svgTitle(text) { var el = document.createElementNS(NS, "title"); el.textContent = text; return el; }

  /* Run a re-render and give focus back to the control that had it (by id). A control that is
   * gone falls back to fallbackId, so a keyboard user never lands on <body>. */
  function keepFocus(rebuild, fallbackId) {
    var active = document.activeElement;
    var id = active && active.id ? active.id : "";
    var inside = id && document.getElementById(id) === active;
    rebuild();
    if (!inside) { return; }
    var again = document.getElementById(id) || (fallbackId ? document.getElementById(fallbackId) : null);
    if (again && again !== document.activeElement) { again.focus(); }
  }

  /* A busy button stays focusable: aria-disabled says "not now", disabled would drop focus. */
  function setBusy(btn, busy) {
    if (busy) { btn.setAttribute("aria-disabled", "true"); } else { btn.removeAttribute("aria-disabled"); }
  }
  function isBusy(btn) { return btn.getAttribute("aria-disabled") === "true"; }

  function pct(v) { return v === null || v === undefined ? "-" : (Math.round(v * 1000) / 10) + "%"; }
  function num(v) { return v === null || v === undefined ? "-" : String(v); }
  function dur(sec) {
    if (sec === null || sec === undefined) { return "-"; }
    if (sec < 90) { return sec + (lang === "ko" ? "초" : " s"); }
    var m = Math.round(sec / 60);
    return m < 90 ? m + (lang === "ko" ? "분" : " min") : (Math.round(sec / 360) / 10) + (lang === "ko" ? "시간" : " h");
  }

  function badge(state) { return h("span", { class: "badge " + (STATE_CLASS[state] || "") }, t("state." + state)); }

  function get(path) {
    return fetch(path, { credentials: "same-origin" }).then(function (r) {
      if (r.ok) { return r.json(); }
      return r.json().catch(function () { return {}; }).then(function (body) {
        var error = new Error("http " + r.status);
        error.code = body && body.error;
        throw error;
      });
    });
  }

  function table(caption, heads, rows, rightFrom) {
    return h("table", { class: "t" },
      caption ? h("caption", {}, caption) : null,
      h("thead", {}, h("tr", {}, heads.map(function (x, i) {
        return h("th", { class: i >= rightFrom ? "n" : "", scope: "col" }, x);
      }))),
      h("tbody", {}, rows));
  }
  function tile(value, label) {
    return h("div", { class: "tile" }, h("div", { class: "v" }, value), h("div", { class: "l" }, label));
  }
  function kv(pairs) {
    var dl = h("dl", { class: "kv" });
    pairs.forEach(function (p) { dl.append(h("dt", {}, p[0]), h("dd", {}, p[1])); });
    return dl;
  }
  function section(title, body) {
    return h("section", {}, h("h2", { class: "sec" }, title), body);
  }
  function deckName(id) {
    var info = decksInfo[id];
    return info && info.name ? info.name : id;
  }

  /* ---------- charts ---------- */

  var chartNo = 0;

  /* A chart is a picture, so it also gets a one-line summary (<desc>) and a table with the values.
   * The scroll box is focusable, so a keyboard user can scroll a wide chart sideways. */
  function describe(svg, text) {
    var id = "chart-desc-" + (++chartNo);
    var desc = document.createElementNS(NS, "desc");
    desc.id = id;
    desc.textContent = text;
    svg.append(desc);
    svg.setAttribute("aria-describedby", id);
  }

  function chartBlock(svg, label, headers, rows) {
    var scroll = h("div", { class: "chart-scroll", role: "region", tabindex: "0", "aria-label": label }, svg);
    if (!rows.length) { return scroll; }
    var details = h("details", { class: "table-view" },
      h("summary", {}, t("table.show")),
      h("div", { class: "table-scroll" }, table(null, headers, rows.map(function (row) {
        return h("tr", {}, row.map(function (cell, i) {
          return i === 0 ? h("th", { scope: "row" }, cell) : h("td", { class: "n" }, cell);
        }));
      }), 1)));
    return h("div", {}, scroll, details);
  }

  function bars(values, opts) {
    var w = opts.w || 640, ht = opts.h || 140, pad = 20, n = values.length;
    var max = 1;
    values.forEach(function (v) { max = Math.max(max, v.total); });
    var bw = (w - pad) / n;
    var svg = s("svg", { class: "chart", viewBox: "0 0 " + w + " " + (ht + 18), role: "img", "aria-label": opts.label });
    svg.append(svgTitle(opts.label));
    svg.append(s("line", { class: "axis", x1: pad, y1: ht, x2: w, y2: ht }));
    var top = s("text", { x: 0, y: 10 });
    top.textContent = String(max);
    svg.append(top);
    values.forEach(function (v, i) {
      var x = pad + i * bw;
      var th = (v.total / max) * (ht - 14);
      var ph = (v.top / max) * (ht - 14);
      if (v.total > 0) {
        var r1 = s("rect", { class: opts.cls || "f-accent", x: x + 0.5, y: ht - th, width: Math.max(1, bw - 1), height: th });
        r1.append(svgTitle(v.label + ": " + v.total));
        svg.append(r1);
        if (ph > 0) { svg.append(s("rect", { class: opts.topCls || "f-pass", x: x + 0.5, y: ht - th, width: Math.max(1, bw - 1), height: ph })); }
      }
      if (v.tick) {
        var tx = s("text", { x: x, y: ht + 12 }); tx.textContent = v.tick; svg.append(tx);
      }
    });
    var best = null, total = 0, anyTop = false;
    values.forEach(function (v) {
      total += v.total;
      if (v.top > 0) { anyTop = true; }
      if (v.total > 0 && (!best || v.total > best.total)) { best = v; }
    });
    describe(svg, best ? t("chart.summary", { total: total, label: best.label, max: best.total }) : t("chart.summaryNone"));
    var rows = values.filter(function (v) { return v.total > 0; }).map(function (v) {
      return anyTop ? [v.label, String(v.total), String(v.top)] : [v.label, String(v.total)];
    });
    var heads = anyTop ? [t("table.item"), t("table.total"), t("legend.passed")] : [t("table.item"), t("table.total")];
    return chartBlock(svg, opts.label, heads, rows);
  }

  function stacked(parts, label) {
    var total = parts.reduce(function (a, p) { return a + p.value; }, 0);
    var w = 400;
    var svg = s("svg", { class: "chart stack", viewBox: "0 0 " + w + " 26", role: "img", "aria-label": label });
    svg.append(svgTitle(label));
    describe(svg, total === 0 ? t("chart.summaryNone") : parts.map(function (p) { return p.label + " " + p.value; }).join(", "));
    if (total === 0) { svg.append(s("rect", { class: "f-empty", x: 0, y: 2, width: w, height: 20, rx: 4 })); return svg; }
    var x = 0;
    parts.forEach(function (p) {
      if (p.value <= 0) { return; }
      var pw = (p.value / total) * w;
      var r = s("rect", { class: p.cls, x: x, y: 2, width: pw, height: 20 });
      r.append(svgTitle(p.label + ": " + p.value));
      svg.append(r);
      x += pw;
    });
    return svg;
  }

  function legend(items) {
    return h("div", { class: "legend" }, items.map(function (i) {
      return h("span", {}, h("i", { class: i[0] }), i[1]);
    }));
  }

  function heatmap(cal) {
    var start = new Date(cal.start + "T00:00:00Z");
    var end = new Date(cal.end + "T00:00:00Z");
    var offset = (start.getUTCDay() + 6) % 7; // Monday first
    var cell = 12, gap = 3;
    var days = Math.round((end - start) / 86400000) + 1;
    var cols = Math.ceil((days + offset) / 7);
    var max = 0;
    Object.keys(cal.cells).forEach(function (k) { max = Math.max(max, cal.cells[k]); });
    var w = 24 + cols * (cell + gap), ht = 7 * (cell + gap) + 4;
    var svg = s("svg", { class: "chart cal", viewBox: "0 0 " + w + " " + ht, role: "img", "aria-label": t("s.calendar") });
    svg.append(svgTitle(t("s.calendar")));
    var names = t("weekday").split(",");
    [0, 2, 4].forEach(function (r) {
      var tx = s("text", { x: 0, y: r * (cell + gap) + 10 }); tx.textContent = names[r]; svg.append(tx);
    });
    var tableRows = [], totalAnswers = 0, bestKey = "";
    for (var i = 0; i < days; i++) {
      var d = new Date(start.getTime() + i * 86400000);
      var key = d.toISOString().slice(0, 10);
      var idx = i + offset;
      var n = cal.cells[key] || 0;
      var level = n === 0 ? 0 : Math.min(4, Math.max(1, Math.ceil((n / max) * 4)));
      var r = s("rect", {
        class: level === 0 ? "f-empty" : "f-h" + level,
        x: 24 + Math.floor(idx / 7) * (cell + gap), y: (idx % 7) * (cell + gap),
        width: cell, height: cell, rx: 2
      });
      r.append(svgTitle(key + ": " + n));
      svg.append(r);
      if (n > 0) { tableRows.push([key, String(n)]); totalAnswers += n; if (n === max && !bestKey) { bestKey = key; } }
    }
    describe(svg, tableRows.length ? t("chart.summary", { total: totalAnswers, label: bestKey, max: max }) : t("chart.summaryNone"));
    return chartBlock(svg, t("s.calendar"), [t("table.item"), t("table.answers")], tableRows);
  }

  /* ---------- views ---------- */

  var lastRec = null;
  function setBanner(today, asof, rec) {
    bannerInfo = { today: today, asof: asof };
    paintBanner(rec);
  }

  function paintBanner(rec) {
    if (rec !== undefined) { lastRec = rec; }
    var b = document.getElementById("banner");
    var text = bannerInfo.asof ? t("banner", { asof: bannerInfo.asof, today: bannerInfo.today }) : t("banner.none", { today: bannerInfo.today });
    keepFocus(function () { b.replaceChildren(h("div", {}, text), recordsBlock(lastRec)); }, "main");
  }

  function when(ms) { return ms ? new Date(ms).toLocaleString(lang === "en" ? "en-US" : "ko-KR") : "-"; }

  var recTimer = null;
  var bannerInfo = { today: "", asof: null };

  /* The records block shows the status the server gave. While a fetch runs it asks /records again
   * (no page reload, so scroll position, focus and the join code stay). When the fetch ends the
   * current view is read again, because the learners may have changed. */
  function pollRecords() {
    recTimer = setTimeout(function () {
      recTimer = null;
      get("/api/ops/records").then(function (body) {
        var wasRefreshing = fetchAsked || (lastRec && lastRec.refreshing);
        fetchAsked = false;
        paintBanner(body.records);
        if (wasRefreshing && body.records && !body.records.refreshing) { route(); }
      }).catch(function () {
        recFailed("network");
      });
    }, 2000);
  }

  function recFailed(code) {
    recError = code;
    fetchAsked = false;
    // Stop polling: the button is usable again so the teacher can retry.
    paintBanner(lastRec ? Object.assign({}, lastRec, { refreshing: false }) : lastRec);
  }

  var recError = null;
  var fetchAsked = false;   // the click was accepted; the server may not show "refreshing" yet

  function recordsBlock(rec) {
    if (recTimer) { clearTimeout(recTimer); recTimer = null; }
    if (!rec) { return h("span", {}); }
    var box = h("div", { class: "records", id: "records" });
    var line = [rec.last_merge_at ? t("rec.merge", { when: when(rec.last_merge_at) }) : t("rec.nomerge"),
      rec.fetched_at ? t("rec.fetched", { when: when(rec.fetched_at) }) : t("rec.never")];
    if (rec.changed_learners && rec.changed_learners.length) { line.push(t("rec.changed", { n: rec.changed_learners.length })); }
    box.append(h("div", {}, line.join(" · ")));
    if (rec.error) { box.append(h("div", { class: "notice error", role: "alert" }, h("p", {}, t("err." + rec.error.code)))); }
    if (recError) {
      var key = "err." + recError;
      box.append(h("div", { class: "notice error", role: "alert", id: "records-error" },
        h("p", {}, hasKey(key) ? t(key) : t("rec.failed"))));
    }
    if (rec.stale && rec.fetched_at) { box.append(h("div", { class: "notice warn", role: "status" }, h("p", {}, t("rec.stale", { n: rec.interval_minutes })))); }
    var btn = h("button", { type: "button", class: "btn ghost", id: "records-refresh" }, rec.refreshing ? t("rec.busy") : t("rec.refresh"));
    setBusy(btn, !!rec.refreshing);
    btn.addEventListener("click", function () {
      if (isBusy(btn)) { return; }
      recError = null;
      setBusy(btn, true);
      fetch("/api/ops/records/refresh", { method: "POST", credentials: "same-origin" }).then(function (r) {
        if (r.ok) { fetchAsked = true; pollRecords(); return null; }
        return r.json().catch(function () { return {}; }).then(function (body) { recFailed((body && body.error) || "http"); });
      }).catch(function () { recFailed("network"); });
    });
    box.append(btn);
    if (rec.refreshing) { pollRecords(); }
    return box;
  }

  function loading() { main.replaceChildren(h("p", { class: "loading" }, t("loading"))); }
  function failed(error) {
    if (error && error.code === "ops_not_enabled") {
      main.replaceChildren(h("div", { class: "notice warn", role: "status" },
        h("p", {}, t("off.body")),
        h("p", {}, h("a", { class: "btn", href: "/#/settings" }, t("off.open")))));
      return;
    }
    main.replaceChildren(h("div", { class: "notice error", role: "alert" }, h("p", {}, t("error"))));
  }

  function warningsBlock(list) {
    // One element: replaceChildren would print an array as "[object HTMLDivElement]".
    return h("div", {}, (list || []).map(function (w) { return h("div", { class: "notice warn", role: "status" }, h("p", {}, t("warn." + w))); }));
  }

  function viewList() {
    loading();
    get("/api/ops/learners").then(function (data) {
      setBanner(data.today, data.as_of, data.records);
      var tiles = Object.keys(data.counts).map(function (k) { return tile(String(data.counts[k]), t("state." + k)); });
      var rows = data.learners.map(function (l) {
        var go = function () { location.hash = "#/learner/" + l.id; };
        var name = l.name ? l.name : t("id", { id: l.id });
        var link = h("a", { class: "rowlink", href: "#/learner/" + l.id }, name);
        if (!l.visible) {
          return h("tr", { class: "row-hidden click", onclick: go }, h("td", {}, link), h("td", {}, badge(l.state)),
            h("td", { colspan: 10 }, l.state === "erased" ? t("hint.erased") : t("hint.hidden")));
        }
        var warn = [];
        if (l.health !== "ok") { warn.push(h("span", { class: "badge bad" }, t("health.badge"))); }
        if (l.inactive && l.inactive.flag) {
          warn.push(h("span", { class: "badge warn" }, l.inactive.never ? t("inactive.never") : t("inactive", { n: l.inactive.days })));
        }
        return h("tr", { class: "click", onclick: go },
          h("td", {}, link), h("td", {}, badge(l.state)),
          h("td", {}, l.last_active_day || "-"),
          h("td", { class: "n" }, num(l.answers_7d)), h("td", { class: "n" }, num(l.answers_30d)),
          h("td", { class: "n" }, num(l.streak)), h("td", { class: "n" }, pct(l.pass_rate)),
          h("td", { class: "n" }, num(l.new_count)), h("td", { class: "n" }, num(l.review_count)),
          h("td", { class: "n" }, num(l.overdue)), h("td", { class: "n" }, num(l.leech)),
          h("td", {}, warn));
      });
      var heads = ["col.name", "col.state", "col.last", "col.d7", "col.d30", "col.streak", "col.pass",
        "col.new", "col.review", "col.overdue", "col.leech", "col.warn"].map(t);
      var enrolled = data.enrollment || { count: 0, latest: null };
      main.replaceChildren(
        warningsBlock(data.warnings),
        h("p", { class: "muted", id: "enroll-line" },
          enrolled.latest ? t("enroll.line", { n: enrolled.count, date: enrolled.latest }) : t("enroll.none")),
        section(t("counts"), h("div", { class: "cards" }, tiles)),
        section(t("nav.learners"), h("div", { class: "panel" }, table(null, heads, rows, 3)))
      );
    }).catch(failed);
  }

  function viewLearner(id) {
    loading();
    get("/api/ops/learners/" + encodeURIComponent(id)).then(function (data) {
      setBanner(data.today, null);
      decksInfo = data.decks || {};
      var sum = data.summary, d = data.detail;
      var back = h("a", { class: "back", href: "#/" }, t("back"));
      var name = sum.name ? sum.name : t("id", { id: sum.id });
      var head = h("div", { class: "head" }, h("h1", {}, name), badge(sum.state));
      var notes = [];
      if (!sum.visible) {
        notes.push(h("div", { class: "notice warn", role: "status" },
          h("p", {}, sum.state === "erased" ? t("hint.erased") : t("hint.hidden"))));
        main.replaceChildren(back, head, notes);
        return;
      }
      if (t("hint." + sum.state) !== "hint." + sum.state) {
        notes.push(h("div", { class: "notice warn", role: "status" }, h("p", {}, t("hint." + sum.state))));
      }
      if (sum.health !== "ok") {
        notes.push(h("div", { class: "notice error", role: "alert" }, h("p", {}, t("health." + sum.health))));
      }
      if (sum.inactive && sum.inactive.flag) {
        notes.push(h("div", { class: "notice warn", role: "status" },
          h("p", {}, sum.inactive.never ? t("inactive.never") : t("inactive", { n: sum.inactive.days }))));
      }
      if (!d) { main.replaceChildren(back, head, notes); return; }
      main.replaceChildren(back, head, notes, learnerBody(sum, d));
    }).catch(failed);
  }

  function learnerBody(sum, d) {
    var tiles = h("div", { class: "cards" },
      tile(num(d.today.answers), t("t.today")),
      tile(num(sum.answers_7d), t("t.d7")),
      tile(num(sum.answers_30d), t("t.d30")),
      tile(sum.streak + " / " + sum.streak_longest, t("t.streak")),
      tile(pct(sum.pass_rate), t("t.pass")),
      tile(sum.new_count + " / " + sum.review_count, t("t.newrev")),
      tile(num(sum.overdue), t("t.overdue")),
      tile(num(sum.leech), t("t.leech")),
      tile(dur(d.totals.seconds), t("t.time")));

    var series = d.daily.map(function (x, i) {
      return { total: x.n, top: x.passed, label: x.day, tick: i % 15 === 0 ? x.day.slice(5) : "" };
    });
    var daily = h("div", { class: "panel" }, bars(series, { label: t("s.daily"), w: 720, h: 150 }),
      legend([["f-pass", t("legend.passed")], ["f-accent", t("legend.failed")]]));

    var cal = h("div", { class: "panel" }, heatmap(d.calendar),
      kv([[t("k.ratio30"), d.calendar.ratios["30"].days + "/" + d.calendar.ratios["30"].span + " (" + pct(d.calendar.ratios["30"].ratio) + ")"]]));

    // answer buttons
    var stageRows = ["learning", "young", "mature", "all"].map(function (stage) {
      var cells = ["d30", "all"].map(function (per) {
        var b = d.buttons[per][stage];
        var parts = [["btn.again", "f-again"], ["btn.hard", "f-hard"], ["btn.good", "f-good"], ["btn.easy", "f-easy"]].map(function (p, i) {
          return { value: b.counts[i], cls: p[1], label: t(p[0]) };
        });
        return h("div", {}, h("div", { class: "small muted" }, t("stage." + stage) + " · " + t("per." + per) + " · n=" + b.n),
          stacked(parts, t("stage." + stage) + " " + t("per." + per)));
      });
      return h("div", {}, cells);
    });
    var buttonsPanel = h("div", { class: "panel" }, stageRows,
      legend([["f-again", "Again"], ["f-hard", "Hard"], ["f-good", "Good"], ["f-easy", "Easy"]]));

    // card states
    var cs = d.card_states;
    var statesPanel = h("div", { class: "panel" },
      stacked([
        { value: cs.states.new, cls: "f-new", label: t("cs.new") },
        { value: cs.states.learning, cls: "f-learn", label: t("cs.learning") },
        { value: cs.states.young, cls: "f-young", label: t("cs.young") },
        { value: cs.states.mature, cls: "f-mature", label: t("cs.mature") },
        { value: cs.states.suspended, cls: "f-susp", label: t("cs.suspended") }
      ], t("s.states")),
      legend([["f-new", t("cs.new") + " " + cs.states.new], ["f-learn", t("cs.learning") + " " + cs.states.learning],
        ["f-young", t("cs.young") + " " + cs.states.young], ["f-mature", t("cs.mature") + " " + cs.states.mature],
        ["f-susp", t("cs.suspended") + " " + cs.states.suspended]]),
      h("p", { class: "small muted" }, t("cs.note")));

    var future = cs.due_in.map(function (n, i) {
      return { total: n, top: 0, label: i === 30 ? t("future.later") : "+" + i, tick: i % 5 === 0 ? "+" + i : "" };
    });
    var futurePanel = h("div", { class: "panel" }, bars(future, { label: t("s.future"), w: 480, h: 110 }),
      h("p", { class: "small muted" }, t("future.over") + ": " + cs.overdue));

    // retention
    var perNames = ["today", "yesterday", "week", "month", "year", "all"];
    var retRows = perNames.map(function (p) {
      var r = d.retention[p];
      return h("tr", {}, h("td", {}, t("per." + p)),
        h("td", { class: "n" }, pct(r.young.rate) + " (" + (r.young.passed + r.young.failed) + ")"),
        h("td", { class: "n" }, pct(r.mature.rate) + " (" + (r.mature.passed + r.mature.failed) + ")"),
        h("td", { class: "n" }, pct(r.all.rate)));
    });
    var retPanel = h("div", { class: "panel" },
      table(t("s.retention"), [t("col.period"), t("col.young"), t("col.mature"), t("col.all")].map(String), retRows, 1));

    var hours = d.hourly.total.map(function (n, i) {
      return { total: n, top: d.hourly.passed[i], label: i + ":00", tick: i % 6 === 0 ? String(i) : "" };
    });
    var hourPanel = h("div", { class: "panel" }, bars(hours, { label: t("s.hourly"), w: 480, h: 110 }));

    var deckRows = d.decks.map(function (x) {
      return h("tr", {}, h("td", {}, deckName(x.deck)), h("td", { class: "n" }, x.answers), h("td", { class: "n" }, x.cards),
        h("td", { class: "n" }, pct(x.passed_rate)), h("td", { class: "n" }, pct(x.retention)),
        h("td", { class: "n" }, x.lapses), h("td", { class: "n" }, pct(x.lapse_rate)), h("td", { class: "n" }, x.seconds));
    });
    var deckPanel = h("div", { class: "panel" }, table(null,
      ["col.deck", "col.answers", "col.cards", "col.passed", "col.retention", "col.lapses", "col.lapse_rate", "col.seconds"].map(t),
      deckRows, 1));

    var c = d.consistency, ss = d.sessions, at = d.answer_time, la = d.lateness, wl = d.workload, lp = d.lapses;
    var habits = h("div", { class: "grid2" },
      h("div", { class: "panel" }, kv([
        [t("k.days7"), c.days_7], [t("k.days30"), c.days_30], [t("k.days90"), c.days_90],
        [t("k.longestgap"), c.longest_gap], [t("k.meangap"), num(c.mean_gap)],
        [t("k.sessions"), ss.count], [t("k.cardsper"), num(ss.mean_cards)], [t("k.secper"), num(ss.mean_seconds)],
        [t("k.mainhour"), ss.main_hour === null ? "-" : ss.main_hour + ":00"]])),
      h("div", { class: "panel" }, kv([
        [t("k.median"), num(at.median_ms)], [t("k.mean"), num(at.mean_ms)],
        [t("k.rushing"), pct(at.rushing_ratio)], [t("k.idle"), pct(at.idle_ratio)],
        [t("k.early"), pct(la.early_ratio)], [t("k.latemean"), num(la.mean_late_days)],
        [t("k.lapses"), lp.lapses], [t("k.lapserate"), pct(lp.rate)],
        [t("k.perday"), wl.answers_per_day], [t("k.secans"), num(wl.seconds_per_answer)], [t("k.revnew"), num(wl.reviews_per_new)]])));

    var ops = Object.keys(d.manual.ops).map(function (k) { return k + " " + d.manual.ops[k]; }).join(", ") || t("none");
    var why = Object.keys(d.manual.sched_why).map(function (k) { return k + " " + d.manual.sched_why[k]; }).join(", ") || t("none");
    var manual = h("div", { class: "panel" }, kv([
      [t("k.ops"), ops], [t("k.why"), why], [t("k.undo"), d.manual.undo_lines],
      [t("k.devices"), d.devices.device_ids], [t("k.overlaps"), d.devices.overlaps]]));

    return h("div", {}, tiles,
      section(t("s.daily"), daily),
      section(t("s.calendar"), cal),
      h("section", { class: "grid2" },
        h("div", {}, h("h2", { class: "sec" }, t("s.buttons")), buttonsPanel),
        h("div", {}, h("h2", { class: "sec" }, t("s.states")), statesPanel)),
      h("section", { class: "grid2" },
        h("div", {}, h("h2", { class: "sec" }, t("s.future")), futurePanel),
        h("div", {}, h("h2", { class: "sec" }, t("s.hourly")), hourPanel)),
      section(t("s.retention"), retPanel),
      section(t("s.decks"), deckPanel),
      section(t("s.habits"), habits),
      section(t("s.manual"), manual));
  }

  function viewCohort() {
    loading();
    get("/api/ops/cohort").then(function (c) {
      setBanner(c.today, null, c.records);
      decksInfo = {};
      var hiddenN = Object.keys(c.hidden).reduce(function (a, k) { return a + c.hidden[k]; }, 0);
      var actBars = c.activity.map(function (a) { return { total: a.learners, top: 0, label: a.bucket, tick: a.bucket }; });
      var inactive = c.inactive.length ? table(null, [t("col.name"), t("col.last")],
        c.inactive.map(function (x) {
          return h("tr", {}, h("td", {}, h("a", { class: "rowlink", href: "#/learner/" + x.id }, x.name || t("id", { id: x.id }))),
            h("td", { class: "n" }, t("inactive", { n: x.days })));
        }), 1) : h("p", { class: "muted" }, t("c.noinactive"));
      var deckRows = c.decks.map(function (x) {
        return h("tr", {}, h("td", {}, x.name || x.deck), h("td", { class: "n" }, x.learners),
          h("td", { class: "n" }, x.mean_cards_studied), h("td", { class: "n" }, x.cards_total === null ? "-" : x.cards_total),
          h("td", { class: "n" }, pct(x.mean_progress)), h("td", { class: "n" }, pct(x.passed_rate)));
      });
      var weeks = Object.keys(c.weekly).map(function (k) {
        return { total: c.weekly[k], top: 0, label: k, tick: k.slice(5) };
      });
      var schedRows = Object.keys(c.retention_by_sched).map(function (k) {
        var r = c.retention_by_sched[k];
        return h("tr", {}, h("td", {}, k), h("td", { class: "n" }, r.n), h("td", { class: "n" }, pct(r.rate)));
      });
      var hard = c.hardest_cards.map(function (x) {
        return h("tr", {}, h("td", {}, x.card), h("td", { class: "n" }, x.n), h("td", { class: "n" }, pct(x.again_rate)),
          h("td", { class: "n" }, x.lapses), h("td", { class: "n" }, x.seconds));
      });
      main.replaceChildren(
        warningsBlock(c.warnings),
        h("div", { class: "cards" },
          tile(c.visible + " / " + c.learners_total, t("c.visible")),
          tile(String(c.active_7d), t("c.active")),
          tile(String(hiddenN), t("c.hidden", { n: hiddenN }))),
        section(t("c.activity"), h("div", { class: "panel" }, bars(actBars, { label: t("c.activity"), w: 480, h: 110, cls: "f-accent" }))),
        section(t("c.inactive"), h("div", { class: "panel" }, inactive)),
        section(t("c.decks"), h("div", { class: "panel" }, table(null,
          ["col.deck", "col.learners", "col.studied", "col.cards", "col.progress", "col.passed"].map(t), deckRows, 1))),
        section(t("c.weekly"), h("div", { class: "panel" }, bars(weeks, { label: t("c.weekly"), w: 640, h: 120 }))),
        section(t("c.sched"), h("div", { class: "panel" },
          table(null, [t("col.sched"), t("col.n"), t("col.retention")], schedRows, 1),
          h("p", { class: "small muted" }, t("sync.mixed")))),
        section(t("c.hardest"), h("div", { class: "panel" }, table(null,
          [t("col.card"), t("col.n"), t("col.again"), t("col.lapses"), t("col.seconds")], hard, 1))));
    }).catch(failed);
  }

  function viewMetrics() {
    loading();
    get("/api/ops/metrics").then(function (data) {
      var rows = data.metrics.map(function (m) {
        return h("tr", {}, h("td", { class: "n" }, m.no), h("td", {}, m.name),
          h("td", {}, h("span", { class: "badge " + METRIC_CLASS[m.status] }, t("m." + m.status))),
          h("td", { class: "reason" }, m.reason || ""));
      });
      main.replaceChildren(section(t("m.title"), h("div", { class: "panel" },
        h("p", { class: "small muted" }, t("m.note")),
        table(null, [t("col.no"), t("col.metric"), t("col.status"), t("col.reason")], rows, 0))));
    }).catch(failed);
  }

  /* ---------- run the validator now ---------- */

  var POLL_MS = 5000, POLL_LIMIT_MS = 120000;
  var dispatch = { info: null, phase: "idle", run: null, code: null, cooldown: 0, tick: null, poll: null, until: 0 };

  function dispatchText() {
    var d = dispatch;
    if (d.info && !d.info.available) { return t("dispatch." + d.info.reason); }
    if (d.cooldown > 0 && d.phase === "idle") { return t("dispatch.cooldown", { n: d.cooldown }); }
    if (d.phase === "starting") { return t("dispatch.starting"); }
    if (d.phase === "polling") {
      if (!d.run) { return t("dispatch.waiting"); }
      return t(d.run.status === "queued" ? "dispatch.queued" : "dispatch.in_progress");
    }
    if (d.phase === "timeout") { return t("dispatch.timeout"); }
    if (d.phase === "error") { return t(DICT.ko["dispatch." + d.code] ? "dispatch." + d.code : "dispatch.failed"); }
    if (d.phase === "done") {
      if (d.run.conclusion === "success") { return t("dispatch.success"); }
      if (d.run.conclusion === "failure") { return t("dispatch.failure"); }
      return t("dispatch.other", { c: d.run.conclusion || d.run.status });
    }
    return "";
  }

  /* The status span is created once and only its text changes, so a screen reader announces
   * each change (queued, in progress, success). The button is aria-disabled while busy: it keeps
   * keyboard focus, and the click handler ignores it. */
  function renderDispatch() {
    var box = document.getElementById("dispatch");
    var d = dispatch;
    if (!d.info) { box.replaceChildren(); return; }
    var busy = d.phase === "starting" || d.phase === "polling";
    var btn = document.getElementById("dispatch-run");
    if (!btn) {
      btn = h("button", { type: "button", class: "btn", id: "dispatch-run" });
      btn.addEventListener("click", function () { if (!isBusy(btn)) { startDispatch(); } });
      var status = h("span", { id: "dispatch-status", role: "status" });
      box.replaceChildren(h("div", { class: "dispatch-row" }, btn, status), h("div", { class: "dispatch-note", id: "dispatch-note" }));
    }
    btn.textContent = busy ? t("dispatch.busy") : t("dispatch.button");
    btn.disabled = !d.info.available;
    setBusy(btn, d.info.available && (busy || d.cooldown > 0));
    var failed = d.phase === "error" || (d.phase === "done" && d.run.conclusion !== "success") || d.phase === "timeout";
    var out = document.getElementById("dispatch-status");
    out.className = "dispatch-status" + (failed || !d.info.available ? " warn" : "");
    var text = dispatchText();
    if (out.textContent !== text) { out.textContent = text; }
    document.getElementById("dispatch-note").textContent = t("dispatch.note");
  }

  function stopTimers() {
    if (dispatch.poll) { clearTimeout(dispatch.poll); dispatch.poll = null; }
  }

  function startCooldown(seconds) {
    dispatch.cooldown = seconds;
    if (dispatch.tick) { clearInterval(dispatch.tick); dispatch.tick = null; }
    if (seconds <= 0) { return; }
    dispatch.tick = setInterval(function () {
      dispatch.cooldown -= 1;
      if (dispatch.cooldown <= 0) { clearInterval(dispatch.tick); dispatch.tick = null; dispatch.cooldown = 0; }
      renderDispatch();
    }, 1000);
  }

  function loadDispatch() {
    get("/api/ops/dispatch").then(function (info) {
      dispatch.info = info;
      startCooldown(info.cooldown_seconds || 0);
      renderDispatch();
    }).catch(function () { dispatch.info = null; renderDispatch(); });
  }

  function startDispatch() {
    stopTimers();
    dispatch.phase = "starting"; dispatch.run = null; dispatch.code = null;
    renderDispatch();
    fetch("/api/ops/dispatch", { method: "POST", credentials: "same-origin" }).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) { return { ok: r.ok, body: body }; });
    }).then(function (res) {
      if (!res.ok) {
        var detail = res.body.detail || {};
        dispatch.phase = "error"; dispatch.code = res.body.error || "failed";
        if (detail.retry_after) { dispatch.phase = "idle"; startCooldown(detail.retry_after); }
        if (res.body.error === "ops_dispatch_unavailable") { loadDispatch(); }
        renderDispatch();
        return;
      }
      startCooldown(60);
      dispatch.phase = "polling"; dispatch.until = Date.now() + POLL_LIMIT_MS;
      renderDispatch();
      dispatch.poll = setTimeout(pollRun, POLL_MS);
    }).catch(function () { dispatch.phase = "error"; dispatch.code = "ops_dispatch_network"; renderDispatch(); });
  }

  function pollRun() {
    get("/api/ops/dispatch/run").then(function (body) {
      dispatch.run = body.fresh ? body.run : null;
      if (body.fresh && body.run.status === "completed") {
        dispatch.phase = "done";
        renderDispatch();
        route(); // read the dashboard again
        return;
      }
      if (Date.now() >= dispatch.until) { dispatch.phase = "timeout"; renderDispatch(); return; }
      renderDispatch();
      dispatch.poll = setTimeout(pollRun, POLL_MS);
    }).catch(function () {
      dispatch.phase = "error"; dispatch.code = "ops_dispatch_network"; renderDispatch();
    });
  }

  /* ---------- show the stored join code ---------- */

  /* The code is fetched only when the button is pressed. It lives in this variable and in the
   * read-only field for JOINCODE_SHOW_MS, never in storage, the URL or the title. */
  var JOINCODE_SHOW_MS = 30000;
  var joincode = { phase: "idle", value: null, copied: false, timer: null };

  function hideJoinCode() {
    if (joincode.timer) { clearTimeout(joincode.timer); joincode.timer = null; }
    joincode.phase = "idle"; joincode.value = null; joincode.copied = false;
    renderJoinCode();
  }

  function renderJoinCode() {
    var box = document.getElementById("joincode");
    keepFocus(function () {
      var btn = h("button", { type: "button", class: "btn", id: "joincode-show" }, t("joincode.show"));
      setBusy(btn, joincode.phase === "loading");   // aria-disabled keeps the focus on the button
      btn.addEventListener("click", function () { if (!isBusy(btn)) { showJoinCode(); } });
      var row = h("div", { class: "joincode-row" }, btn);
      // One status element that stays in the page, so each new message is announced.
      var note = box.querySelector("#joincode-status") || h("div", { id: "joincode-status", role: "status" });
      var text = "", warn = false;
      if (joincode.phase === "shown") {
        var field = h("input", { type: "text", readonly: true, class: "input joincode-field", id: "joincode-value",
          "aria-label": t("joincode.label"), autocomplete: "off", spellcheck: "false" });
        field.value = joincode.value;
        var copy = h("button", { type: "button", class: "btn", id: "joincode-copy" }, t("joincode.copy"));
        copy.addEventListener("click", function () { copyJoinCode(field); });
        row.append(field, copy);
        text = joincode.copied ? t("joincode.copied") : t("joincode.note");
      } else if (joincode.phase === "none" || joincode.phase === "error") {
        text = t(joincode.phase === "none" ? "joincode.none" : "joincode.failed");
        warn = true;
      }
      note.className = "joincode-note" + (warn ? " warn" : "");
      if (note.textContent !== text) { note.textContent = text; }
      box.replaceChildren(row, note);
    }, "joincode-show");
  }

  function copyJoinCode(field) {
    field.select();
    var done = function () { joincode.copied = true; renderJoinCode(); };
    // Without clipboard access the code stays selected, so the teacher can copy it by hand.
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(joincode.value).then(done, function () {});
    }
  }

  function showJoinCode() {
    hideJoinCode();
    joincode.phase = "loading";
    renderJoinCode();
    get("/api/ops/join-code").then(function (body) {
      if (typeof body.join_code !== "string" || !body.join_code) { joincode.phase = "none"; renderJoinCode(); return; }
      joincode.phase = "shown"; joincode.value = body.join_code;
      joincode.timer = setTimeout(hideJoinCode, JOINCODE_SHOW_MS);
      renderJoinCode();
    }).catch(function () { joincode.phase = "error"; renderJoinCode(); });
  }

  /* ---------- router and settings ---------- */

  function route() {
    var hash = location.hash || "#/";
    var parts = hash.replace(/^#\/?/, "").split("/");
    ["learners", "cohort", "metrics"].forEach(function (k) {
      document.getElementById("nav-" + k).removeAttribute("aria-current");
    });
    var current = "learners";
    if (parts[0] === "learner" && /^[0-9]{1,16}$/.test(parts[1] || "")) { viewLearner(parts[1]); }
    else if (parts[0] === "cohort") { current = "cohort"; viewCohort(); }
    else if (parts[0] === "metrics") { current = "metrics"; viewMetrics(); }
    else { viewList(); }
    document.getElementById("nav-" + current).setAttribute("aria-current", "page");
    document.title = t("nav." + current) + " - " + t("tag") + " - sunReeview";
  }

  // After the user opens another screen (not after a background refresh), move focus to the
  // new content so the keyboard and the screen reader start there instead of on a removed link.
  var lastHash = null;
  function onHashChange() {
    var changed = lastHash !== null && location.hash !== lastHash;
    lastHash = location.hash;
    route();
    if (changed) { main.focus(); }
  }

  function applyTheme() {
    var theme = storageGet("sunreeview.theme") || "auto";
    if (theme === "auto") { document.documentElement.removeAttribute("data-theme"); }
    else { document.documentElement.setAttribute("data-theme", theme); }
  }

  function applyStaticText() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-i18n]").forEach(function (el) { el.textContent = t(el.getAttribute("data-i18n")); });
    document.querySelectorAll("[data-i18n-label]").forEach(function (el) {
      el.setAttribute("aria-label", t(el.getAttribute("data-i18n-label")));
    });
  }

  // Language and theme are chosen in the shared top bar (chrome.js), which fires this event.
  window.addEventListener("sunreeview:prefs", function () {
    lang = detectLang();
    applyTheme();
    applyStaticText();
    renderDispatch();
    renderJoinCode();
    route();
  });
  window.addEventListener("hashchange", onHashChange);
  applyTheme();
  applyStaticText();
  loadDispatch();
  renderJoinCode();
  lastHash = location.hash;
  route();
})();
