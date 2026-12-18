/* Shared top bar of every page: deck list, notes, stats, sync, settings and operator screens.
 *
 * A page has <header class="topbar" id="topbar" data-chrome="decks|notes|stats|sync|options|ops">.
 * This file builds the bar: logo, links to decks, notes, stats, sync and settings, then the
 * page's own items, then the language and theme choices. It is the one place that holds these
 * two choices. The page's own items and the two choices sit at the right edge of the bar (the
 * first of them carries the class topbar-extra); the links do not move from page to page. Children of the header stay in the bar:
 *   - data-chrome-item="settings" replaces the settings link (the deck list opens a dialog);
 *   - data-chrome-slot="brand" goes inside the logo link (the operator tag);
 *   - any other child goes after the links.
 * Under 640px wide the two choices are hidden by style.css (they carry data-chrome-pref); the
 * settings dialog of the deck list holds them there.
 * The link text follows document.documentElement.lang. A change of language or theme is saved
 * in localStorage and announced with the "sunreeview:prefs" event; a page that changes the
 * choices itself fires the same event so the bar can follow.
 */
(function () {
  "use strict";

  var LABELS = {
    ko: {
      decks: "덱", notes: "노트", stats: "통계", sync: "동기화", settings: "설정", ops: "운영",
      lang: "언어", theme: "테마", auto: "자동", light: "밝게", dark: "어둡게"
    },
    en: {
      decks: "Decks", notes: "Notes", stats: "Stats", sync: "Sync", settings: "Settings", ops: "Operator",
      lang: "Language", theme: "Theme", auto: "Auto", light: "Light", dark: "Dark"
    }
  };
  var LINKS = [
    ["decks", "/#/"],
    ["notes", "/static/notes.html"],
    ["stats", "/stats"],
    ["sync", "/sync"],
    ["settings", "/#/settings"]
  ];
  var LANG_KEY = "sunreeview.lang";
  var THEME_KEY = "sunreeview.theme";
  var EVENT = "sunreeview:prefs";

  var header = document.getElementById("topbar");
  if (!header) { return; }
  var current = header.getAttribute("data-chrome") || "";

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (e) { return null; }
  }
  function storageSet(key, value) {
    try { window.localStorage.setItem(key, value); } catch (e) { /* private mode: ignore */ }
  }
  function choice(key, allowed) {
    var saved = storageGet(key);
    return allowed.indexOf(saved) >= 0 ? saved : "auto";
  }
  function resolveLang(pick) {
    if (pick === "ko" || pick === "en") { return pick; }
    var first = String((navigator.languages && navigator.languages[0]) || navigator.language || "ko");
    return first.toLowerCase().indexOf("en") === 0 ? "en" : "ko";
  }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    (children || []).forEach(function (child) { node.appendChild(child); });
    return node;
  }

  var kids = Array.prototype.slice.call(header.children);
  var own = {};
  var slots = [];
  var extras = [];
  kids.forEach(function (node) {
    var item = node.getAttribute("data-chrome-item");
    if (item) { own[item] = node; }
    else if (node.getAttribute("data-chrome-slot") === "brand") { slots.push(node); }
    else if (!node.classList.contains("topbar-in")) { extras.push(node); }
  });

  var links = {};
  var nav = el("nav", { "class": "topbar-actions", "aria-label": "sunReeview" });
  LINKS.forEach(function (item) {
    if (own[item[0]]) {
      nav.appendChild(own[item[0]]);
      return;
    }
    var link = el("a", { "class": "btn ghost nav-link", href: item[1] });
    if (item[0] === current) { link.setAttribute("aria-current", "page"); }
    links[item[0]] = link;
    nav.appendChild(link);
  });
  extras.forEach(function (node) { nav.appendChild(node); });

  function field(id, key, values) {
    var select = el("select", { id: id, "class": "input compact" });
    var name = el("span", { "class": "chrome-field-label" });
    var box = el("label", { "class": "chrome-field", "for": id, "data-chrome-pref": key }, [name, select]);
    values.forEach(function (value) {
      var option = el("option", { value: value });
      select.appendChild(option);
    });
    return { box: box, name: name, select: select, key: key, values: values };
  }
  var fields = [
    field("chrome-lang", "lang", ["auto", "ko", "en"]),
    field("chrome-theme", "theme", ["auto", "light", "dark"])
  ];
  fields.forEach(function (item) { nav.appendChild(item.box); });
  // The links keep their place at the left on every page. The first thing after them (the
  // page's own items, or else the language choice) and everything after it sits at the right.
  (extras[0] || fields[0].box).classList.add("topbar-extra");

  var brand = el("a", { "class": "brand", href: "/#/", "aria-label": "sunReeview" }, [
    el("img", { "class": "brand-mark", src: "/static/favicon.svg", alt: "", width: "26", height: "26" }),
    el("span", { "class": "brand-name" })
  ]);
  brand.lastChild.textContent = "sunReeview";
  slots.forEach(function (node) { brand.appendChild(node); });
  header.replaceChildren(el("div", { "class": "topbar-in" }, [brand, nav]));

  function pageLang() {
    var lang = document.documentElement.lang;
    return lang === "en" || lang === "ko" ? lang : resolveLang(storedChoice("lang"));
  }
  function storedChoice(key) {
    return key === "lang" ? choice(LANG_KEY, ["ko", "en"]) : choice(THEME_KEY, ["light", "dark"]);
  }

  function paint() {
    var text = LABELS[pageLang()];
    // The operator page (ops.js) leaves the title to the bar; every other page sets its own.
    if (current === "ops") { document.title = text.ops + " - sunReeview"; }
    Object.keys(links).forEach(function (key) { links[key].textContent = text[key]; });
    fields.forEach(function (item) {
      item.name.textContent = text[item.key];
      item.select.setAttribute("aria-label", text[item.key]);
      Array.prototype.forEach.call(item.select.options, function (option) {
        var value = option.value;
        option.textContent = value === "ko" ? "한국어" : value === "en" ? "English" : text[value];
      });
    });
  }

  function showChoices() {
    fields.forEach(function (item) { item.select.value = storedChoice(item.key); });
  }

  function applyTheme() {
    var pick = storedChoice("theme");
    if (pick === "auto") { document.documentElement.removeAttribute("data-theme"); }
    else { document.documentElement.setAttribute("data-theme", pick); }
  }

  fields.forEach(function (item) {
    item.select.addEventListener("change", function () {
      if (item.key === "lang") {
        storageSet(LANG_KEY, item.select.value);
        document.documentElement.lang = resolveLang(item.select.value);
      } else {
        storageSet(THEME_KEY, item.select.value);
        applyTheme();
      }
      paint();
      window.dispatchEvent(new CustomEvent(EVENT));
    });
  });
  // A page that changes the choices itself (the settings dialog) fires the event after saving.
  window.addEventListener(EVENT, function () { showChoices(); paint(); });

  paint();
  showChoices();
  new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });

  function onScroll() { header.classList.toggle("scrolled", window.scrollY > 4); }
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
})();
