/* sunReeview stats page: summary cards and five charts drawn as inline SVG.
 *
 * No library and no build step. The page loads one JSON document from /api/stats and draws it.
 * Every number and label goes into the page with textContent. Colors come from classes in
 * stats.css (style.css tokens), because the CSP forbids inline style attributes.
 */
"use strict";

(function () {
  var SVG_NS = "http://www.w3.org/2000/svg";

  /* ---------- text ---------- */

  var STR = {
    ko: {
      "skip": "본문으로 건너뛰기", "nav.decks": "덱",
      "title": "통계", "deck": "덱", "deck.all": "전체 덱",
      "loading": "불러오는 중...", "retry": "다시 시도",
      "err.generic": "통계를 불러오지 못했습니다.",
      "err.network": "앱에 연결할 수 없습니다. 앱이 아직 실행 중인가요?",
      "err.not_implemented": "이 컬렉션에는 아직 통계가 없습니다.",
      "err.not_found": "그 덱을 찾을 수 없습니다.",
      "empty.title": "아직 기록이 없습니다",
      "empty.body": "카드를 학습하면 이곳에 통계가 나타납니다.",
      "today.answers": "오늘 답변", "today.answers.sub": "새 {new} · 학습 {learn} · 복습 {review}",
      "today.accuracy": "정답률", "today.accuracy.sub": "{n}장 중 {p}장 정답",
      "today.time": "걸린 시간", "today.time.sub": "카드당 평균 {avg}",
      "today.streak": "연속 학습일", "today.streak.value": "{n}일", "today.streak.sub": "최장 {n}일",
      "queue.label": "오늘 남은 카드", "queue.new": "새 카드", "queue.learn": "학습 중",
      "queue.review": "복습",
      "daily.title": "최근 30일 답변 수", "daily.sub": "하루에 답한 카드 수입니다. 막대는 새 카드, 학습, 복습으로 나뉩니다.",
      "daily.empty": "최근 30일 동안 답변이 없습니다.",
      "series.new": "새 카드", "series.learn": "학습", "series.review": "복습",
      "heat.title": "최근 12주 달력", "heat.sub": "하루 답변 수가 많을수록 진합니다.",
      "heat.empty": "최근 12주 동안 답변이 없습니다.", "heat.less": "적음", "heat.more": "많음",
      "btn.title": "답변 버튼 분포", "btn.sub": "최근 30일, 버튼별 비율입니다.",
      "btn.empty": "최근 30일 동안 답변이 없습니다.",
      "btn.again": "다시", "btn.hard": "어려움", "btn.good": "알맞음", "btn.easy": "쉬움",
      "ret.label": "진실 유지율", "ret.sub": "최근 30일, 복습 {n}장 중 {p}장을 맞혔습니다.",
      "ret.none": "최근 30일 동안 복습한 카드가 없습니다.",
      "state.title": "카드 상태", "state.sub": "카드 {n}장의 현재 상태입니다.",
      "state.empty": "카드가 없습니다.", "state.total": "카드",
      "state.new": "새 카드", "state.learning": "학습 중", "state.young": "어린 카드 (21일 미만)",
      "state.mature": "성숙 카드 (21일 이상)", "state.suspended": "보류", "state.buried": "묻음",
      "fc.title": "앞으로 30일 예정", "fc.sub": "복습이 예정된 카드 수입니다. 밀린 카드는 오늘에 더했습니다.",
      "fc.empty": "앞으로 30일 안에 예정된 카드가 없습니다.", "fc.today": "오늘",
      "tip.total": "합계", "tip.answers": "답변", "tip.due": "예정", "tip.cards": "{n}장", "tip.none": "답변 없음",
      "table.show": "표로 보기", "table.date": "날짜", "table.count": "수", "table.share": "비율",
      "table.state": "상태", "table.button": "버튼",
      "unit.n": "{n}", "weekdays": ["일", "월", "화", "수", "목", "금", "토"],
      "dur.s": "{s}초", "dur.ms": "{m}분 {s}초", "dur.hm": "{h}시간 {m}분",
      "month": "{m}월", "date": "{m}월 {d}일 ({w})"
    },
    en: {
      "skip": "Skip to content", "nav.decks": "Decks",
      "title": "Statistics", "deck": "Deck", "deck.all": "All decks",
      "loading": "Loading...", "retry": "Try again",
      "err.generic": "The statistics could not be loaded.",
      "err.network": "Cannot reach the app. Is it still running?",
      "err.not_implemented": "This collection has no statistics yet.",
      "err.not_found": "That deck was not found.",
      "empty.title": "No history yet",
      "empty.body": "Study some cards and your statistics will appear here.",
      "today.answers": "Answers today", "today.answers.sub": "New {new} · Learn {learn} · Review {review}",
      "today.accuracy": "Accuracy", "today.accuracy.sub": "{p} of {n} correct",
      "today.time": "Time spent", "today.time.sub": "{avg} per card",
      "today.streak": "Study streak", "today.streak.value": "{n} d", "today.streak.sub": "Longest {n} d",
      "queue.label": "Left today", "queue.new": "New", "queue.learn": "Learning",
      "queue.review": "Review",
      "daily.title": "Answers, last 30 days", "daily.sub": "Cards answered per day, split into new, learning and review.",
      "daily.empty": "No answers in the last 30 days.",
      "series.new": "New", "series.learn": "Learning", "series.review": "Review",
      "heat.title": "Last 12 weeks", "heat.sub": "Darker means more answers that day.",
      "heat.empty": "No answers in the last 12 weeks.", "heat.less": "Less", "heat.more": "More",
      "btn.title": "Answer buttons", "btn.sub": "Last 30 days, share of each button.",
      "btn.empty": "No answers in the last 30 days.",
      "btn.again": "Again", "btn.hard": "Hard", "btn.good": "Good", "btn.easy": "Easy",
      "ret.label": "True retention", "ret.sub": "Last 30 days: {p} of {n} review answers were not Again.",
      "ret.none": "No review answers in the last 30 days.",
      "state.title": "Card states", "state.sub": "Current state of {n} cards.",
      "state.empty": "There are no cards.", "state.total": "cards",
      "state.new": "New", "state.learning": "Learning", "state.young": "Young (under 21 days)",
      "state.mature": "Mature (21 days or more)", "state.suspended": "Suspended", "state.buried": "Buried",
      "fc.title": "Forecast, next 30 days", "fc.sub": "Reviews due per day. Overdue cards are added to today.",
      "fc.empty": "Nothing is due in the next 30 days.", "fc.today": "Today",
      "tip.total": "Total", "tip.answers": "Answers", "tip.due": "Due", "tip.cards": "{n} cards", "tip.none": "No answers",
      "table.show": "View as table", "table.date": "Date", "table.count": "Count", "table.share": "Share",
      "table.state": "State", "table.button": "Button",
      "unit.n": "{n}", "weekdays": ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
      "dur.s": "{s}s", "dur.ms": "{m}m {s}s", "dur.hm": "{h}h {m}m",
      "month": "{m}", "date": "{w}, {m}/{d}"
    }
  };

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }

  /* Korean is the default. "auto" is English only when the browser asks for English. */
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
    if (vars && typeof text === "string") {
      text = text.replace(/\{(\w+)\}/g, function (whole, name) {
        return vars[name] === undefined ? whole : String(vars[name]);
      });
    }
    return text;
  }

  /* ---------- DOM helpers ---------- */

  function h(tag, props) {
    var el = document.createElement(tag);
    var entries = Object.entries(props || {});
    for (var i = 0; i < entries.length; i++) {
      var key = entries[i][0], value = entries[i][1];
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

  function s(tag, props) {
    var el = document.createElementNS(SVG_NS, tag);
    var entries = Object.entries(props || {});
    for (var i = 0; i < entries.length; i++) {
      if (entries[i][1] !== null && entries[i][1] !== undefined) {
        el.setAttribute(entries[i][0], String(entries[i][1]));
      }
    }
    for (var j = 2; j < arguments.length; j++) { appendKid(el, arguments[j]); }
    return el;
  }

  function $(id) { return document.getElementById(id); }

  var uid = 0;
  function nextId(prefix) { uid += 1; return prefix + uid; }

  /* ---------- formatting ---------- */

  function pct(share) { return (Math.round(share * 1000) / 10) + "%"; }

  function duration(ms) {
    var secs = Math.round(ms / 1000);
    if (secs < 60) { return t("dur.s", { s: secs }); }
    if (secs < 3600) { return t("dur.ms", { m: Math.floor(secs / 60), s: secs % 60 }); }
    return t("dur.hm", { h: Math.floor(secs / 3600), m: Math.floor((secs % 3600) / 60) });
  }

  function seconds(ms) {
    var value = (Math.round(ms / 100) / 10).toFixed(1);
    return t("dur.s", { s: value });
  }

  function parseDay(day) {
    var p = day.split("-");
    return { y: Number(p[0]), m: Number(p[1]), d: Number(p[2]) };
  }

  function weekdayOf(day) {
    var p = parseDay(day);
    return new Date(Date.UTC(p.y, p.m - 1, p.d)).getUTCDay();
  }

  function shortDay(day) { var p = parseDay(day); return p.m + "/" + p.d; }

  function longDay(day) {
    var p = parseDay(day);
    return t("date", { m: p.m, d: p.d, w: t("weekdays")[weekdayOf(day)] });
  }

  function niceTicks(max) {
    if (max <= 0) { return [0, 1]; }
    var raw = max / 3, mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var step = [1, 2, 5, 10].map(function (k) { return k * mag; })
      .filter(function (v) { return v >= raw; })[0];
    var ticks = [0];
    while (ticks[ticks.length - 1] < max) { ticks.push(ticks[ticks.length - 1] + step); }
    return ticks;
  }

  /* ---------- tooltip ---------- */

  function makeTip(wrap) {
    var tip = h("div", { class: "tip", role: "presentation", hidden: true });
    wrap.append(tip);
    return {
      show: function (event, title, rows) {
        tip.replaceChildren(h("div", { class: "tip-title" }, title));
        rows.forEach(function (row) {
          tip.append(h("div", { class: "tip-row" },
            row.cls ? h("span", { class: "chip " + row.cls }) : null,
            h("span", {}, row.label), h("b", {}, row.value)));
        });
        tip.hidden = false;
        var box = wrap.getBoundingClientRect();
        var x = event.clientX - box.left, y = event.clientY - box.top;
        var left = x + 14;
        if (left + tip.offsetWidth > box.width) { left = x - tip.offsetWidth - 14; }
        tip.style.left = Math.max(0, left) + "px";
        tip.style.top = Math.max(0, y - tip.offsetHeight - 10) + "px";
      },
      hide: function () { tip.hidden = true; }
    };
  }

  function hover(el, tip, content) {
    function show(event) { var c = content(); tip.show(event, c.title, c.rows); }
    el.addEventListener("pointerenter", show);
    el.addEventListener("pointermove", show);
    el.addEventListener("pointerleave", tip.hide);
    el.addEventListener("pointerdown", show);
  }

  /* ---------- chart pieces ---------- */

  function chartCard(titleKey, subText, extraClass) {
    var titleId = nextId("chart-title-");
    var wrap = h("div", { class: "chart-wrap" });
    var card = h("section", { class: "chart-card " + (extraClass || ""), "aria-labelledby": titleId },
      h("h2", { id: titleId }, t(titleKey)),
      h("p", { class: "chart-sub" }, subText),
      wrap);
    return { card: card, wrap: wrap, titleId: titleId };
  }

  function legend(items) {
    return h("ul", { class: "legend" }, items.map(function (item) {
      return h("li", {}, h("span", { class: "chip " + item.cls }), h("span", {}, item.label),
        item.num === undefined ? null : h("span", { class: "num" }, item.num));
    }));
  }

  function tableView(headers, rows) {
    return h("details", { class: "table-view" },
      h("summary", {}, t("table.show")),
      h("div", { class: "table-scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, headers.map(function (x) { return h("th", { scope: "col" }, x); }))),
        h("tbody", {}, rows.map(function (row) {
          return h("tr", {}, row.map(function (cell, i) {
            return i === 0 ? h("th", { scope: "row" }, cell) : h("td", {}, cell);
          }));
        })))));
  }

  function emptyNote(text) { return h("p", { class: "chart-empty" }, text); }

  function svgRoot(w, hgt, titleId, title, desc) {
    var descId = nextId("chart-desc-");
    return s("svg", { class: "chart", viewBox: "0 0 " + w + " " + hgt, role: "img",
      "aria-labelledby": titleId + "-svg " + descId },
      s("title", { id: titleId + "-svg" }, title), s("desc", { id: descId }, desc));
  }

  function roundedTop(x, y, w, hgt, r) {
    r = Math.min(r, hgt, w / 2);
    return "M" + x + "," + (y + hgt) + "V" + (y + r) + "Q" + x + "," + y + " " + (x + r) + "," + y +
      "H" + (x + w - r) + "Q" + (x + w) + "," + y + " " + (x + w) + "," + (y + r) +
      "V" + (y + hgt) + "Z";
  }

  function roundedRight(x, y, w, hgt, r) {
    r = Math.min(r, w, hgt / 2);
    return "M" + x + "," + y + "H" + (x + w - r) + "Q" + (x + w) + "," + y + " " + (x + w) + "," + (y + r) +
      "V" + (y + hgt - r) + "Q" + (x + w) + "," + (y + hgt) + " " + (x + w - r) + "," + (y + hgt) +
      "H" + x + "Z";
  }

  /* A stacked bar chart. items: [{label, name, parts: [{cls, label, value}]}]. */
  function barChart(chart, items, o) {
    var W = 640, H = 220, m = { l: 34, r: 6, t: 10, b: 30 };
    var pw = W - m.l - m.r, ph = H - m.t - m.b;
    var totals = items.map(function (it) {
      return it.parts.reduce(function (a, p) { return a + p.value; }, 0);
    });
    var ticks = niceTicks(Math.max.apply(null, totals));
    var top = ticks[ticks.length - 1];
    var svg = svgRoot(W, H, chart.titleId, o.title, o.desc);
    svg.setAttribute("class", "chart bars");
    ticks.forEach(function (tick) {
      var y = m.t + ph - (tick / top) * ph;
      svg.append(s("line", { class: tick === 0 ? "base-line" : "grid-line", x1: m.l, x2: W - m.r, y1: y, y2: y }));
      svg.append(s("text", { class: "axis-text", x: m.l - 6, y: y + 4, "text-anchor": "end" }, tick));
    });
    var tip = makeTip(chart.wrap);
    var slot = pw / items.length, bw = Math.min(22, Math.max(2, slot - 3));
    items.forEach(function (it, i) {
      var x = m.l + i * slot + (slot - bw) / 2, cy = m.t + ph;
      var shown = it.parts.filter(function (p) { return p.value > 0; });
      shown.forEach(function (p, k) {
        var segH = (p.value / top) * ph, gap = k === 0 ? 0 : 2;
        var y = cy - segH, hgt = Math.max(1, segH - gap);
        if (k === shown.length - 1) { svg.append(s("path", { class: p.cls, d: roundedTop(x, y, bw, hgt, 4) })); }
        else { svg.append(s("rect", { class: p.cls, x: x, y: y, width: bw, height: hgt })); }
        cy = y;
      });
      if (totals[i] === 0) {
        svg.append(s("rect", { class: "zero-mark", x: x, y: m.t + ph - 2, width: bw, height: 2, rx: 1 }));
      }
      if ((items.length - 1 - i) % 5 === 0) {
        svg.append(s("text", { class: "axis-text", x: x + bw / 2, y: H - 6, "text-anchor": "middle" }, it.label));
      }
      var hit = s("rect", { class: "hit", x: m.l + i * slot, y: m.t, width: slot, height: ph + 4 });
      hover(hit, tip, function () {
        var rows = totals[i] === 0 ? [{ label: t("tip.none"), value: "0" }]
          : it.parts.filter(function (p) { return p.value > 0 || it.parts.length === 1; })
            .map(function (p) { return { cls: p.cls, label: p.label, value: p.value }; });
        if (totals[i] > 0 && it.parts.length > 1) { rows.push({ label: t("tip.total"), value: totals[i] }); }
        return { title: it.name, rows: rows };
      });
      svg.append(hit);
    });
    chart.wrap.prepend(svg);
  }

  /* ---------- the five charts ---------- */

  var SERIES = [["new", "s-new"], ["learn", "s-learn"], ["review", "s-review"]];

  function dailyChart(data) {
    var chart = chartCard("daily.title", t("daily.sub"), "wide");
    var days = data.daily, total = days.reduce(function (a, d) { return a + d.n; }, 0);
    if (total === 0) { chart.wrap.append(emptyNote(t("daily.empty"))); return chart.card; }
    barChart(chart, days.map(function (d) {
      return { label: shortDay(d.day), name: longDay(d.day), parts: SERIES.map(function (x) {
        return { cls: x[1], label: t("series." + x[0]), value: d[x[0]] };
      }) };
    }), { title: t("daily.title"), desc: t("daily.sub") + " " + total });
    chart.wrap.prepend(legend(SERIES.map(function (x) { return { cls: x[1], label: t("series." + x[0]) }; })));
    chart.card.append(tableView(
      [t("table.date")].concat(SERIES.map(function (x) { return t("series." + x[0]); }), [t("tip.total")]),
      days.map(function (d) { return [d.day, d.new, d.learn, d.review, d.n]; })));
    return chart.card;
  }

  function heatLevel(n, max) {
    if (n === 0) { return 0; }
    return Math.min(4, Math.max(1, Math.ceil((n / max) * 4)));
  }

  function heatmapChart(data) {
    var chart = chartCard("heat.title", t("heat.sub"), "wide");
    var heat = data.heatmap, counts = heat.counts;
    var max = Math.max.apply(null, counts.map(function (n) { return n === null ? 0 : n; }));
    if (max === 0) { chart.wrap.append(emptyNote(t("heat.empty"))); return chart.card; }
    var cell = 22, gap = 4, left = 30, topPad = 20, weeks = heat.weeks;
    var W = left + weeks * (cell + gap), H = topPad + 7 * (cell + gap);
    var svg = svgRoot(W, H, chart.titleId, t("heat.title"), t("heat.sub"));
    var tip = makeTip(chart.wrap);
    var names = t("weekdays"), order = [1, 2, 3, 4, 5, 6, 0]; /* Monday first */
    [0, 2, 4].forEach(function (row) {
      svg.append(s("text", { class: "axis-text", x: left - 8, y: topPad + row * (cell + gap) + cell / 2 + 4,
        "text-anchor": "end" }, names[order[row]]));
    });
    var start = parseDay(heat.start), lastMonth = -1;
    counts.forEach(function (n, i) {
      var week = Math.floor(i / 7), row = i % 7;
      var date = new Date(Date.UTC(start.y, start.m - 1, start.d + i));
      var day = date.toISOString().slice(0, 10);
      var nextWeek = new Date(Date.UTC(start.y, start.m - 1, start.d + i + 7));
      var roomy = week > 0 || nextWeek.getUTCMonth() === date.getUTCMonth();
      if (row === 0 && date.getUTCMonth() !== lastMonth) {
        lastMonth = date.getUTCMonth();
        if (roomy) {
          svg.append(s("text", { class: "axis-text", x: left + week * (cell + gap), y: 12 },
            t("month", { m: lastMonth + 1 })));
        }
      }
      if (n === null) { return; }
      var level = heatLevel(n, max);
      var rect = s("rect", { class: "heat heat-" + level, x: left + week * (cell + gap),
        y: topPad + row * (cell + gap), width: cell, height: cell, rx: 4 });
      hover(rect, tip, function () {
        return { title: longDay(day), rows: [{ label: t("tip.answers"), value: n }] };
      });
      svg.append(rect);
    });
    var wrap = h("div", { class: "heat-wrap" }, svg);
    chart.wrap.prepend(wrap);
    var scale = h("div", { class: "heat-scale" }, t("heat.less"));
    [0, 1, 2, 3, 4].forEach(function (lv) {
      scale.append(s("svg", { viewBox: "0 0 14 14", "aria-hidden": "true" },
        s("rect", { class: "heat heat-" + lv, x: 1, y: 1, width: 12, height: 12, rx: 3 })));
    });
    scale.append(t("heat.more"));
    chart.wrap.append(scale);
    chart.card.append(tableView([t("table.date"), t("table.count")],
      counts.map(function (n, i) {
        var d = new Date(Date.UTC(start.y, start.m - 1, start.d + i)).toISOString().slice(0, 10);
        return [d, n === null ? "" : n];
      }).filter(function (row) { return row[1] !== ""; })));
    return chart.card;
  }

  var BUTTONS = [["again", "s-again"], ["hard", "s-hard"], ["good", "s-good"], ["easy", "s-easy"]];

  function buttonsChart(data) {
    var chart = chartCard("btn.title", t("btn.sub"), "");
    var b = data.buttons;
    if (b.total === 0) { chart.wrap.append(emptyNote(t("btn.empty"))); }
    else {
      var W = 400, rowH = 38, H = BUTTONS.length * rowH + 4, left = 70, right = 92;
      var svg = svgRoot(W, H, chart.titleId, t("btn.title"), t("btn.sub"));
      var tip = makeTip(chart.wrap);
      var track = W - left - right;
      BUTTONS.forEach(function (x, i) {
        var y = 4 + i * rowH, share = b.share[x[0]], count = b.counts[x[0]];
        svg.append(s("text", { class: "row-label", x: 0, y: y + 19 }, t("btn." + x[0])));
        svg.append(s("rect", { class: "row-track", x: left, y: y + 4, width: track, height: 22, rx: 4 }));
        if (count > 0) {
          svg.append(s("path", { class: x[1], d: roundedRight(left, y + 4, Math.max(4, share * track), 22, 4) }));
        }
        svg.append(s("text", { class: "row-value", x: W, y: y + 19, "text-anchor": "end" },
          pct(share) + "  (" + count + ")"));
        var hit = s("rect", { class: "hit", x: 0, y: y, width: W, height: rowH });
        hover(hit, tip, function () {
          return { title: t("btn." + x[0]), rows: [{ cls: x[1], label: t("table.count"), value: count },
            { label: t("table.share"), value: pct(share) }] };
        });
        svg.append(hit);
      });
      chart.wrap.prepend(svg);
    }
    var r = data.retention;
    chart.card.append(h("div", { class: "retention" },
      h("span", { class: "stat-label" }, t("ret.label")),
      h("span", { class: "stat-value" }, r.rate === null ? "—" : pct(r.rate)),
      h("span", { class: "stat-sub" }, r.rate === null ? t("ret.none") : t("ret.sub", { n: r.answers, p: r.passed }))));
    if (b.total > 0) {
      chart.card.append(tableView([t("table.button"), t("table.count"), t("table.share")],
        BUTTONS.map(function (x) { return [t("btn." + x[0]), b.counts[x[0]], pct(b.share[x[0]])]; })));
    }
    return chart.card;
  }

  var STATES = [["new", "st-new"], ["learning", "st-learning"], ["young", "st-young"],
    ["mature", "st-mature"], ["suspended", "st-suspended"], ["buried", "st-buried"]];

  function arcPath(cx, cy, r0, r1, a0, a1) {
    function pt(r, a) { return [cx + r * Math.sin(a), cy - r * Math.cos(a)]; }
    var big = a1 - a0 > Math.PI ? 1 : 0;
    var p0 = pt(r1, a0), p1 = pt(r1, a1), p2 = pt(r0, a1), p3 = pt(r0, a0);
    return "M" + p0 + "A" + r1 + "," + r1 + " 0 " + big + " 1 " + p1 + "L" + p2 +
      "A" + r0 + "," + r0 + " 0 " + big + " 0 " + p3 + "Z";
  }

  function statesChart(data) {
    var st = data.states;
    var chart = chartCard("state.title", t("state.sub", { n: st.total }), "");
    if (st.total === 0) { chart.wrap.append(emptyNote(t("state.empty"))); return chart.card; }
    var size = 200, c = size / 2, r1 = 92, r0 = 58;
    var svg = svgRoot(size, size, chart.titleId, t("state.title"), t("state.sub", { n: st.total }));
    var tip = makeTip(chart.wrap);
    var angle = 0, full = Math.PI * 2, gapA = 0.025;
    var present = STATES.filter(function (x) { return st[x[0]] > 0; });
    present.forEach(function (x) {
      var span = (st[x[0]] / st.total) * full, a0 = angle, a1 = angle + span;
      angle = a1;
      if (present.length === 1) { a1 = a0 + full - 0.0001; }
      var path = s("path", { class: x[1], d: arcPath(c, c, r0, r1, present.length === 1 ? a0 : a0 + gapA / 2,
        present.length === 1 ? a1 : a1 - gapA / 2) });
      hover(path, tip, function () {
        return { title: t("state." + x[0]), rows: [{ cls: x[1], label: t("tip.cards", { n: st[x[0]] }), value: pct(st[x[0]] / st.total) }] };
      });
      svg.append(path);
    });
    svg.append(s("text", { class: st.total > 99999 ? "center-num long" : "center-num", x: c, y: c + 6 },
      st.total));
    svg.append(s("text", { class: "center-sub", x: c, y: c + 24 }, t("state.total")));
    chart.wrap.append(h("div", { class: "donut-row" }, h("div", { class: "donut" }, svg),
      legend(STATES.map(function (x) {
        return { cls: x[1], label: t("state." + x[0]), num: st[x[0]] };
      }))));
    chart.card.append(tableView([t("table.state"), t("table.count"), t("table.share")],
      STATES.map(function (x) { return [t("state." + x[0]), st[x[0]], pct(st[x[0]] / st.total)]; })));
    return chart.card;
  }

  function forecastChart(data) {
    var chart = chartCard("fc.title", t("fc.sub"), "wide");
    var days = data.forecast, total = days.reduce(function (a, d) { return a + d.n; }, 0);
    if (total === 0) { chart.wrap.append(emptyNote(t("fc.empty"))); return chart.card; }
    barChart(chart, days.map(function (d, i) {
      return { label: i === 0 ? t("fc.today") : shortDay(d.day), name: longDay(d.day),
        parts: [{ cls: "s-accent", label: t("tip.due"), value: d.n }] };
    }), { title: t("fc.title"), desc: t("fc.sub") + " " + total });
    chart.card.append(tableView([t("table.date"), t("table.count")],
      days.map(function (d) { return [d.day, d.n]; })));
    return chart.card;
  }

  /* ---------- summary ---------- */

  function statCard(label, value, sub) {
    return h("div", { class: "stat-card" },
      h("div", { class: "stat-label" }, label),
      h("div", { class: "stat-value" }, value),
      h("div", { class: "stat-sub" }, sub));
  }

  function summary(data) {
    var td = data.today, st = data.streak;
    var cards = h("div", { class: "stat-cards" },
      statCard(t("today.answers"), td.answers,
        t("today.answers.sub", { new: td.new, learn: td.learn, review: td.review })),
      statCard(t("today.accuracy"), td.accuracy === null ? "—" : pct(td.accuracy),
        td.judged === 0 ? "" : t("today.accuracy.sub", { n: td.judged, p: td.passed })),
      statCard(t("today.time"), td.answers === 0 ? "—" : duration(td.ms_total),
        td.ms_avg === null ? "" : t("today.time.sub", { avg: seconds(td.ms_avg) })),
      statCard(t("today.streak"), t("today.streak.value", { n: st.current }),
        t("today.streak.sub", { n: st.longest })));
    var q = td.queue;
    var strip = h("p", { class: "queue-strip" }, t("queue.label"),
      [["new", "q-new"], ["learn", "q-learn"], ["review", "q-review"]].map(function (x) {
        return h("span", {}, t("queue." + x[0]) + " ", h("span", { class: "q " + x[1] }, q[x[0]]));
      }));
    return [cards, strip];
  }

  /* ---------- page ---------- */

  var state = { deck: "all", decks: [], data: null };
  var main = $("main");

  function request(url) {
    return fetch(url, { credentials: "same-origin" }).then(function (response) {
      return response.text().then(function (text) {
        var body = null;
        try { body = text ? JSON.parse(text) : null; } catch (e) { body = null; }
        if (!response.ok) {
          var error = new Error("http");
          error.code = (body && body.error) || "internal_error";
          throw error;
        }
        return body;
      });
    }, function () {
      var error = new Error("network");
      error.code = "network";
      throw error;
    });
  }

  function errorNote(error) {
    var key = "err." + (error && error.code);
    var text = STR.en[key] === undefined ? t("err.generic") : t(key);
    return h("div", { class: "notice error", role: "alert" }, h("p", {}, text),
      h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: load }, t("retry"))));
  }

  function deckSelect() {
    var select = h("select", { class: "input", id: "deck-select" },
      h("option", { value: "all" }, t("deck.all")),
      state.decks.map(function (d) { return h("option", { value: d.deck_id }, d.name); }));
    select.value = state.deck;
    select.addEventListener("change", function () {
      state.deck = select.value;
      window.location.hash = state.deck === "all" ? "" : "deck=" + encodeURIComponent(state.deck);
      load();
    });
    return h("div", { class: "deck-pick" }, h("label", { for: "deck-select" }, t("deck")), select);
  }

  function head() {
    return h("div", { class: "stats-head" }, h("h1", {}, t("title")), deckSelect());
  }

  /* Replace the page content but give focus back to the same control (by id), so a
     keyboard user who changes the deck select does not lose their place. */
  function swapMain(nodes) {
    var active = document.activeElement;
    var focusId = active && active.id && main.contains(active) ? active.id : "";
    main.replaceChildren.apply(main, nodes);
    var again = focusId ? document.getElementById(focusId) : null;
    if (again) { again.focus(); }
  }

  function render() {
    var data = state.data;
    main.className = "stats-main";
    var hasAny = data.today.answers > 0 || data.states.total > 0 ||
      data.daily.some(function (d) { return d.n > 0; });
    if (!hasAny) {
      swapMain([head(), h("div", { class: "empty" }, h("h2", {}, t("empty.title")),
        h("p", {}, t("empty.body")))]);
      return;
    }
    var parts = [head()].concat(summary(data), [h("div", { class: "chart-grid" },
      dailyChart(data), heatmapChart(data), buttonsChart(data), statesChart(data), forecastChart(data))]);
    swapMain(parts);
  }

  var loadNo = 0;

  function load() {
    var query = state.deck === "all" ? "" : "?deck=" + encodeURIComponent(state.deck);
    var mine = ++loadNo; /* a slower, older answer must not overwrite a newer deck */
    request("/api/stats" + query).then(function (data) {
      if (mine !== loadNo) { return; }
      state.data = data;
      render();
    }, function (error) {
      if (mine !== loadNo) { return; }
      main.className = "stats-main";
      swapMain([head(), errorNote(error)]);
    });
  }

  function applyChrome() {
    document.documentElement.lang = lang;
    document.title = t("title") + " - sunReeview";
    $("skip-link").textContent = t("skip");
  }

  // The language choice lives in the shared top bar (chrome.js), which fires this event.
  window.addEventListener("sunreeview:prefs", function () {
    lang = detectLang();
    applyChrome();
    if (state.data) { render(); }
  });

  function start() {
    applyChrome();
    var match = /deck=([^&]+)/.exec(window.location.hash);
    if (match) { try { state.deck = decodeURIComponent(match[1]); } catch (e) { state.deck = "all"; } }
    main.replaceChildren(h("p", { class: "loading" }, t("loading")));
    request("/api/decks").then(function (body) { state.decks = body.decks || []; }, function () { state.decks = []; })
      .then(function () {
        if (state.deck !== "all" && !state.decks.some(function (d) { return d.deck_id === state.deck; })) {
          state.deck = "all";
        }
        load();
      });
  }

  start();
})();
