/* Toolbar of the sunReeview note editor (loaded by editor.js when needed).
 *
 * window.SrEditorToolbar.build({strings, colors, kind, canUpload, actions, label})
 *   -> {el, update(state)}
 * role="toolbar": one tab stop, arrow keys, Home and End move between buttons. A button keeps
 * the text selection of the field (mousedown does not take focus). No inline style.
 */
"use strict";

(function () {
  function build(ctx) {
    var S = ctx.strings;
    var A = ctx.actions;
    var bar = document.createElement("div");
    bar.className = "sr-ed-toolbar";
    bar.setAttribute("role", "toolbar");
    bar.setAttribute("aria-label", ctx.label || S.toolbar);
    var buttons = [];
    var byId = {};
    var palette = null;

    function glyph(node, text) {
      if (typeof text === "string") node.textContent = text;
      else text.forEach(function (part) {
        if (typeof part === "string") node.appendChild(document.createTextNode(part));
        else {
          var el = document.createElement(part.tag);
          el.textContent = part.text;
          node.appendChild(el);
        }
      });
    }

    function group() {
      var g = document.createElement("span");
      g.className = "sr-ed-group";
      g.setAttribute("role", "group");
      bar.appendChild(g);
      return g;
    }

    function add(g, id, text, label, toggle, extraClass) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "sr-ed-tb sr-ed-tb-" + id + (extraClass ? " " + extraClass : "");
      b.setAttribute("aria-label", label);
      b.title = label;
      b.setAttribute("data-action", id);
      if (toggle) b.setAttribute("aria-pressed", "false");
      b.tabIndex = buttons.length === 0 ? 0 : -1;
      glyph(b, text);
      b.addEventListener("mousedown", function (e) { e.preventDefault(); });
      b.addEventListener("click", function () {
        if (b.disabled) return;
        closePalette();
        if (id !== "color" && A[id]) A[id]();
      });
      g.appendChild(b);
      buttons.push(b);
      byId[id] = b;
      return b;
    }

    var g1 = group();
    add(g1, "bold", "B", S.bold, true, "sr-ed-tb-strong");
    add(g1, "italic", "I", S.italic, true, "sr-ed-tb-em");
    add(g1, "underline", "U", S.underline, true, "sr-ed-tb-under");
    add(g1, "superscript", ["x", { tag: "sup", text: "2" }], S.superscript, true);
    add(g1, "subscript", ["x", { tag: "sub", text: "2" }], S.subscript, true);
    var colorBtn = add(g1, "color", "A", S.color, false, "sr-ed-tb-colorbtn");
    colorBtn.setAttribute("aria-haspopup", "true");
    colorBtn.setAttribute("aria-expanded", "false");
    colorBtn.addEventListener("click", function () {
      if (palette) closePalette();
      else openPalette();
    });
    add(g1, "removeFormat", "Tx", S.removeFormat, false);

    var g2 = group();
    add(g2, "ul", "•≡", S.ul, true);
    add(g2, "ol", "1.", S.ol, true);
    add(g2, "link", "🔗", S.link, false);
    if (ctx.canUpload) add(g2, "image", "🖼", S.image, false);

    var g3 = group();
    add(g3, "mathInline", "ƒ(x)", S.mathInline, false);
    add(g3, "mathDisplay", "∑", S.mathDisplay, false);
    add(g3, "mathChem", "⚗", S.mathChem, false);
    add(g3, "mathTag", "[$]", S.mathTag, false);

    if (ctx.kind === "cloze") {
      var g4 = group();
      add(g4, "cloze", "[…]", S.cloze, false, "sr-ed-tb-cloze");
      add(g4, "clozeSame", "[…]=", S.clozeSame, false, "sr-ed-tb-cloze");
    }

    var g5 = group();
    add(g5, "source", "</>", S.source, true);

    // ----- color palette

    function openPalette() {
      closePalette();
      palette = document.createElement("div");
      palette.className = "sr-ed-palette";
      palette.setAttribute("role", "menu");
      palette.setAttribute("aria-label", S.color);
      ctx.colors.forEach(function (c, i) {
        var sw = document.createElement("button");
        sw.type = "button";
        sw.className = "sr-ed-swatch";
        sw.setAttribute("role", "menuitem");
        sw.setAttribute("aria-label", S.colorNames[i] || c);
        sw.title = S.colorNames[i] || c;
        sw.style.backgroundColor = c;
        sw.addEventListener("mousedown", function (e) { e.preventDefault(); });
        sw.addEventListener("click", function () {
          A.color(c);
          closePalette();
        });
        palette.appendChild(sw);
      });
      var custom = document.createElement("input");
      custom.type = "color";
      custom.className = "sr-ed-swatch-custom";
      custom.setAttribute("aria-label", S.colorCustom);
      custom.title = S.colorCustom;
      custom.addEventListener("change", function () {
        A.color(custom.value);
        closePalette();
      });
      palette.appendChild(custom);
      colorBtn.parentNode.appendChild(palette);
      colorBtn.setAttribute("aria-expanded", "true");
      palette.addEventListener("keydown", function (e) {
        if (e.key === "Escape") {
          e.stopPropagation();
          closePalette();
          colorBtn.focus();
        }
      });
      setTimeout(function () { document.addEventListener("mousedown", outside, true); }, 0);
    }
    function outside(e) {
      if (palette && !palette.contains(e.target) && e.target !== colorBtn) closePalette();
    }
    function closePalette() {
      if (!palette) return;
      palette.remove();
      palette = null;
      colorBtn.setAttribute("aria-expanded", "false");
      document.removeEventListener("mousedown", outside, true);
    }

    // ----- roving tabindex

    function focusAt(i) {
      var enabled = buttons.filter(function (b) { return !b.disabled; });
      if (!enabled.length) return;
      var target = enabled[(i + enabled.length) % enabled.length];
      buttons.forEach(function (b) { b.tabIndex = b === target ? 0 : -1; });
      target.focus();
    }
    bar.addEventListener("keydown", function (e) {
      var i = buttons.indexOf(document.activeElement);
      if (i < 0) return;
      var enabled = buttons.filter(function (b) { return !b.disabled; });
      var k = enabled.indexOf(buttons[i]);
      if (e.key === "ArrowRight") focusAt(k + 1);
      else if (e.key === "ArrowLeft") focusAt(k - 1);
      else if (e.key === "Home") focusAt(0);
      else if (e.key === "End") focusAt(enabled.length - 1);
      else return;
      e.preventDefault();
    });
    bar.addEventListener("focusin", function (e) {
      if (buttons.indexOf(e.target) >= 0) buttons.forEach(function (b) { b.tabIndex = b === e.target ? 0 : -1; });
    });

    function update(state) {
      var st = state || {};
      var map = { bold: "bold", italic: "italic", underline: "underline", superscript: "superscript",
        subscript: "subscript", ul: "insertUnorderedList", ol: "insertOrderedList" };
      Object.keys(map).forEach(function (id) {
        byId[id].setAttribute("aria-pressed", st[map[id]] ? "true" : "false");
      });
      byId.source.setAttribute("aria-pressed", st.source ? "true" : "false");
      buttons.forEach(function (b) {
        var off = !!st.source && b !== byId.source;
        b.disabled = off;
        b.setAttribute("aria-disabled", off ? "true" : "false");
      });
      if (st.source) {
        closePalette();
        buttons.forEach(function (b) { b.tabIndex = b === byId.source ? 0 : -1; });
      }
    }

    return { el: bar, update: update };
  }

  window.SrEditorToolbar = { build: build };
})();
