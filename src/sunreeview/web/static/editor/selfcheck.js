/* Scenario self-check of the note editor, run in a real browser (see docs/spec/editor.md).
 *
 * window.runSelfCheck() builds its own editors, runs the scenarios and stores the result in
 * window.selfCheckResults: [{name, ok, detail}]. It returns a promise of the same list.
 */
"use strict";

(function () {
  var results = [];

  function check(name, actual, expected) {
    var ok = actual === expected;
    results.push({ name: name, ok: ok, detail: ok ? "" : "got " + JSON.stringify(actual) + ", want " + JSON.stringify(expected) });
  }
  function truthy(name, value, detail) {
    results.push({ name: name, ok: !!value, detail: value ? "" : detail || "false" });
  }
  function wait(ms) {
    return new Promise(function (r) { setTimeout(r, ms); });
  }
  function nb(s) {
    return s.replace(/&nbsp;/g, " ");
  }
  function fieldOf(host) { return host.querySelector(".sr-ed-field"); }
  function press(target, init) {
    var e = new KeyboardEvent("keydown", Object.assign({ bubbles: true, cancelable: true }, init));
    target.dispatchEvent(e);
    return e;
  }
  function selectText(host, needle) {
    var f = fieldOf(host);
    f.focus();
    var w = document.createTreeWalker(f, NodeFilter.SHOW_TEXT);
    while (w.nextNode()) {
      var i = w.currentNode.data.indexOf(needle);
      if (i >= 0) {
        var r = document.createRange();
        r.setStart(w.currentNode, i);
        r.setEnd(w.currentNode, i + needle.length);
        var s = getSelection();
        s.removeAllRanges();
        s.addRange(r);
        return true;
      }
    }
    return false;
  }
  function caretAtEnd(host) {
    var f = fieldOf(host);
    f.focus();
    var r = document.createRange();
    r.selectNodeContents(f);
    r.collapse(false);
    var s = getSelection();
    s.removeAllRanges();
    s.addRange(r);
  }
  function btn(host, action) {
    return host.querySelector('[data-action="' + action + '"]');
  }

  function makeHost() {
    var h = document.createElement("div");
    h.className = "selfcheck-host";
    document.body.appendChild(h);
    return h;
  }

  function run() {
    results = [];
    var changes = [];
    var host = makeHost();
    var uploads = [];
    var ed = window.SrEditor.create(host, {
      html: "",
      kind: "standard",
      label: "check",
      lang: "ko",
      onChange: function (h) { changes.push(h); },
      onUploadImage: function (file) {
        uploads.push(file.name);
        return Promise.resolve({ name: "abc123.png" });
      },
    });
    var cloze = window.SrEditor.create(makeHost(), { html: "", kind: "cloze", lang: "ko" });
    var chost = cloze === null ? null : document.querySelectorAll(".selfcheck-host")[1];
    var f = fieldOf(host);

    return wait(100).then(function () {
      // E1-1 bold through the toolbar button
      ed.setHTML("abc");
      selectText(host, "abc");
      btn(host, "bold").click();
      check("E1 bold button wraps the selection", ed.getHTML(), "<b>abc</b>");

      // E1-2 cloze numbering (kind cloze only)
      truthy("E1 cloze buttons only for kind cloze", !btn(host, "cloze") && !!btn(chost, "cloze"));
      cloze.setHTML("{{c1::a}} b d");
      selectText(chost, " b ");
      btn(chost, "cloze").click();
      check("E1 cloze number = max + 1", nb(cloze.getHTML()), "{{c1::a}}{{c2:: b }}d");
      selectText(chost, "d");
      press(fieldOf(chost), { key: "C", code: "KeyC", ctrlKey: true, shiftKey: true, altKey: true });
      check("E1 same-number cloze (Ctrl+Alt+Shift+C)", nb(cloze.getHTML()), "{{c1::a}}{{c2:: b }}{{c2::d}}");
      selectText(chost, "{{c1::a}}");
      press(fieldOf(chost), { key: "C", code: "KeyC", ctrlKey: true, shiftKey: true });
      check("E1 new cloze number (Ctrl+Shift+C)", nb(cloze.getHTML()), "{{c3::{{c1::a}}}}{{c2:: b }}{{c2::d}}");

      // E1-3 math: inline through the button, then restored to the original text
      ed.setHTML("x");
      caretAtEnd(host);
      btn(host, "mathInline").click();
      var input = host.querySelector(".sr-ed-math-input");
      truthy("E1 math popup opens", !!input);
      input.value = "a<b";
      input.dispatchEvent(new Event("input", { bubbles: true }));
      press(input, { key: "Enter", code: "Enter" });
      var html = ed.getHTML();
      check("E1 math piece is saved as its source text", html, "x\\(a&lt;b\\)");
      truthy("E1 saved HTML holds no KaTeX markup", html.indexOf("katex") < 0 && html.indexOf("sr-math") < 0);
      truthy("E1 the field shows one non-editable piece", f.querySelectorAll('.sr-math[contenteditable="false"]').length === 1);

      // E1-4 shortcuts chords: Ctrl+M then E (display), Ctrl+T then E and M (Anki tags)
      ed.setHTML("");
      caretAtEnd(host);
      press(f, { key: "m", code: "KeyM", ctrlKey: true });
      press(f, { key: "e", code: "KeyE" });
      host.querySelector(".sr-ed-math-input").value = "\\int x";
      press(host.querySelector(".sr-ed-math-input"), { key: "Enter", code: "Enter" });
      check("E1 Ctrl+M E gives display math", ed.getHTML(), "\\[\\int x\\]");
      ed.setHTML("");
      caretAtEnd(host);
      press(f, { key: "t", code: "KeyT", ctrlKey: true });
      press(f, { key: "m", code: "KeyM" });
      host.querySelector(".sr-ed-math-input").value = "y";
      press(host.querySelector(".sr-ed-math-input"), { key: "Enter", code: "Enter" });
      check("E1 Ctrl+T M gives [$$]", ed.getHTML(), "[$$]y[/$$]");
      ed.setHTML("");
      caretAtEnd(host);
      press(f, { key: "ㅡ", code: "KeyM", ctrlKey: true }); // Korean layout key
      press(f, { key: "ㅊ", code: "KeyC" });
      var chem = host.querySelector(".sr-ed-math-input");
      truthy("E1 chemistry chord on a Hangul layout (event.code)", chem && chem.value === "\\ce{}");
      press(chem, { key: "Escape", code: "Escape" });
      truthy("E1 Esc cancels and drops an empty new piece", !f.querySelector(".sr-math") && ed.getHTML() === "");

      // E1-5 stored forms survive: Anki tags and mixed content give the same HTML back
      var mixed = "a [$]x[/$] b [latex]\\alpha[/latex] \\(\\ce{H2O}\\) <b>c</b> $$q$$";
      ed.setHTML(mixed);
      check("E1 setHTML/getHTML keep math delimiters", ed.getHTML(), mixed);
      truthy("E1 four math pieces are shown", f.querySelectorAll(".sr-math").length === 4);

      // E1-6 source toggle round trip
      var rich =
        '<b>x</b> \\(a\\) <i>y</i><br><ul><li>q</li></ul><a href="https://e.com/p?a=1&amp;b=2">l</a> <span style="color: #dc2626">r</span><img src="abc.png">';
      ed.setHTML(rich);
      var before = ed.getHTML();
      btn(host, "source").click();
      check("E1 source box shows getHTML()", host.querySelector(".sr-ed-source").value, before);
      btn(host, "source").click();
      check("E1 source toggle round trip is the same HTML", ed.getHTML(), before);
      check("E1 sanitizer is idempotent", window.SrEditor.sanitize(before), before);
      btn(host, "source").click();
      host.querySelector(".sr-ed-source").value = '<b onclick="x()">k</b><script>alert(1)</script>';
      btn(host, "source").click();
      check("E1 source edit is cleaned on the way back", ed.getHTML(), "<b>k</b>");

      // E1-7 sanitizer rules
      var S = window.SrEditor.sanitize;
      check("E1 script, handlers and javascript: links go", S('<p onclick="x">a</p><script>1</script><a href="javascript:alert(1)">t</a><iframe src="//x"></iframe>'), "<p>a</p>t");
      check("E1 only color and font-size styles stay", S('<span style="color: red; background: url(x); font-size: 20px; position: fixed">s</span>'), '<span style="color: red; font-size: 20px">s</span>');
      check("E1 foreign images are dropped, media names stay", S('<img src="http://e.com/a.png"><img src="data:image/png;base64,AA"><img src="//e.com/x.png"><img src="my pic.png" onerror="1">'), '<img src="my pic.png">');
      check("E1 links need http, https or mailto", S('<a href="mailto:a@b.c">m</a><a href="ftp://x">f</a><a href="HTTPS://x.y">h</a>'), '<a href="mailto:a@b.c">m</a>f<a href="HTTPS://x.y">h</a>');
      check("E1 an empty field is the empty string", S("<div><br></div>"), "");

      // E1-8 paste: HTML is cleaned inside the editor; images go to onUploadImage
      ed.setHTML("");
      f.focus();
      var dt = new DataTransfer();
      dt.setData("text/html", '<meta charset="utf-8"><b style="font-weight:bold" onclick="x()">P</b><script>1</script><span style="color:#16a34a;font-family:Foo">G</span>');
      f.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
      check("E1 pasted HTML is cleaned", ed.getHTML(), '<b>P</b><span style="color: rgb(22, 163, 74)">G</span>');
      var dt2 = new DataTransfer();
      dt2.items.add(new File([new Uint8Array([137, 80, 78, 71])], "shot.png", { type: "image/png" }));
      ed.setHTML("p");
      caretAtEnd(host);
      f.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt2, bubbles: true, cancelable: true }));
      return wait(150).then(function () {
        check("E1 pasted image calls onUploadImage", uploads.join(","), "shot.png");
        check("E1 uploaded image is saved as a media name", ed.getHTML(), 'p<img src="abc123.png">');
        truthy("E1 the field shows it under /media/", f.querySelector("img") && f.querySelector("img").getAttribute("src") === "/media/abc123.png");
      });
    }).then(function () {
      // E1-9 IME: no onChange and no cleaning while composing
      ed.setHTML("");
      changes.length = 0;
      f.focus();
      f.dispatchEvent(new CompositionEvent("compositionstart", { bubbles: true }));
      document.execCommand("insertText", false, "한");
      f.dispatchEvent(new Event("input", { bubbles: true }));
      return wait(400).then(function () {
        check("E1 no onChange while composing", changes.length, 0);
        f.dispatchEvent(new CompositionEvent("compositionend", { bubbles: true, data: "한" }));
        return wait(400);
      }).then(function () {
        check("E1 onChange after compositionend", changes[changes.length - 1], "한");
      });
    }).then(function () {
      // E1-10 link dialog and the toolbar keyboard
      ed.setHTML("go");
      selectText(host, "go");
      press(f, { key: "L", code: "KeyL", ctrlKey: true, shiftKey: true });
      var li = host.querySelector(".sr-ed-link-input");
      truthy("E1 Ctrl+Shift+L opens the link dialog", !!li);
      li.value = "javascript:alert(1)";
      press(li, { key: "Enter", code: "Enter" });
      truthy("E1 a javascript: link is refused with a message", host.querySelector(".sr-ed-link-input") && ed.getHTML() === "go");
      li.value = "example.com/a";
      press(li, { key: "Enter", code: "Enter" });
      check("E1 a link without a scheme gets https", ed.getHTML(), '<a href="https://example.com/a">go</a>');
      var tb = host.querySelector('[role="toolbar"]');
      truthy("E1 toolbar has role and label", tb && tb.getAttribute("aria-label"));
      var first = tb.querySelector("button");
      first.focus();
      press(first, { key: "ArrowRight", code: "ArrowRight" });
      truthy("E1 arrow key moves along the toolbar", document.activeElement !== first && tb.contains(document.activeElement));
      check("E1 field has an aria-label", f.getAttribute("aria-label"), "check");
      ed.setHTML("z");
      check("E1 isDirty is false after setHTML", ed.isDirty(), false);
      f.focus();
      document.execCommand("insertText", false, "!");
      check("E1 isDirty is true after typing", ed.isDirty(), true);
      ed.destroy();
      cloze.destroy();
      Array.prototype.forEach.call(document.querySelectorAll(".selfcheck-host"), function (h) { h.remove(); });
      window.selfCheckResults = results;
      return results;
    });
  }

  window.runSelfCheck = function () {
    return run().catch(function (e) {
      results.push({ name: "exception", ok: false, detail: String(e && e.stack || e) });
      window.selfCheckResults = results;
      return results;
    });
  };
})();
