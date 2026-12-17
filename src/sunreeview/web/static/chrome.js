/* Shared top bar of the pages other than the deck list (notes, stats, sync).
 *
 * A page has <header class="topbar" id="topbar" data-chrome="notes|stats|sync">. This file
 * builds the same bar as the deck list: logo, links to decks, notes, stats, sync and settings.
 * Elements that the page already holds in the header (language and theme controls) move into
 * the bar after the links. The link text follows document.documentElement.lang, which every
 * page sets when its language changes.
 */
(function () {
  "use strict";

  var LABELS = {
    ko: { decks: "덱", notes: "노트", stats: "통계", sync: "동기화", settings: "설정" },
    en: { decks: "Decks", notes: "Notes", stats: "Stats", sync: "Sync", settings: "Settings" }
  };
  var LINKS = [
    ["decks", "/"],
    ["notes", "/static/notes.html"],
    ["stats", "/stats"],
    ["sync", "/sync"],
    ["settings", "/#/settings"]
  ];

  var header = document.getElementById("topbar");
  if (!header) { return; }
  var current = header.getAttribute("data-chrome") || "";

  function storedLang() {
    var saved = null;
    try { saved = window.localStorage.getItem("sunreeview.lang"); } catch (e) { saved = null; }
    if (saved === "ko" || saved === "en") { return saved; }
    var first = String((navigator.languages && navigator.languages[0]) || navigator.language || "ko");
    return first.toLowerCase().indexOf("en") === 0 ? "en" : "ko";
  }

  function el(tag, attrs, children) {
    var node = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (key) { node.setAttribute(key, attrs[key]); });
    (children || []).forEach(function (child) { node.appendChild(child); });
    return node;
  }

  var extras = Array.prototype.slice.call(header.children);
  var links = {};
  var nav = el("nav", { "class": "topbar-actions", "aria-label": "sunReeview" });
  LINKS.forEach(function (item) {
    var link = el("a", { "class": "btn ghost", href: item[1] });
    if (item[0] === current) { link.setAttribute("aria-current", "page"); }
    links[item[0]] = link;
    nav.appendChild(link);
  });
  extras.forEach(function (node) { nav.appendChild(node); });

  var brand = el("a", { "class": "brand", href: "/", "aria-label": "sunReeview" }, [
    el("img", { "class": "brand-mark", src: "/static/favicon.svg", alt: "", width: "26", height: "26" }),
    el("span", { "class": "brand-name" })
  ]);
  brand.lastChild.textContent = "sunReeview";
  header.replaceChildren(el("div", { "class": "topbar-in" }, [brand, nav]));

  function paint() {
    var lang = document.documentElement.lang === "en" ? "en" : document.documentElement.lang === "ko" ? "ko" : storedLang();
    Object.keys(links).forEach(function (key) { links[key].textContent = LABELS[lang][key]; });
  }
  paint();
  new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ["lang"] });

  function onScroll() { header.classList.toggle("scrolled", window.scrollY > 4); }
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
})();
