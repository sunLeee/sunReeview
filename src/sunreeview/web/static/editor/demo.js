/* Development page of the note editor: three fields and their stored HTML. */
"use strict";

(function () {
  var ids = ["front", "back", "cloze"];
  var editors = {};
  var current = { front: "", back: "", cloze: "" };
  var lang = "ko";

  function show(id, html) {
    document.getElementById("out-" + id).textContent = html === "" ? "(empty)" : html;
  }

  // The preview shows the stored HTML the way a card would: media names become /media/ URLs.
  function refreshPreview() {
    var box = document.getElementById("preview");
    var stored = current.front + "<hr>" + current.back;
    if (window.SrMath && window.SrMath.toDelimiters) stored = window.SrMath.toDelimiters(stored);
    box.innerHTML = window.SrEditor.sanitize(stored, { live: true });
    // The CSP drops style attributes made by parsing; CSSOM is allowed.
    Array.prototype.forEach.call(box.querySelectorAll("[data-sr-style]"), function (el) {
      el.style.cssText = el.getAttribute("data-sr-style");
      el.removeAttribute("data-sr-style");
    });
    if (window.SrMath && window.SrMath.render) window.SrMath.render(box);
    var dirty = ids.filter(function (id) { return editors[id] && editors[id].isDirty(); });
    document.getElementById("dirty").textContent = "isDirty: " + (dirty.length ? dirty.join(", ") : "none");
  }

  function upload(file) {
    return fetch("/api/media?name=" + encodeURIComponent(file.name || "pasted.png"), {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    }).then(function (r) {
      if (!r.ok) throw new Error("upload failed: " + r.status);
      return r.json();
    });
  }

  function mount(id) {
    var host = document.getElementById("ed-" + id);
    var initial = editors[id] ? editors[id].getHTML() : { front: "", back: "", cloze: "" }[id];
    if (editors[id]) editors[id].destroy();
    editors[id] = window.SrEditor.create(host, {
      html: initial,
      kind: id === "cloze" ? "cloze" : "standard",
      placeholder: { front: "앞면 내용", back: "뒷면 내용", cloze: "빈칸 문장" }[id],
      label: { front: "앞면", back: "뒷면", cloze: "Cloze" }[id],
      lang: lang,
      onChange: function (html) {
        current[id] = html;
        show(id, html);
        refreshPreview();
      },
      onUploadImage: upload,
    });
    current[id] = editors[id].getHTML();
    show(id, current[id]);
  }

  ids.forEach(mount);
  refreshPreview();
  window.demoEditors = editors;

  document.getElementById("demo-lang").addEventListener("change", function (e) {
    lang = e.target.value;
    ids.forEach(mount);
    refreshPreview();
  });
  document.getElementById("demo-theme").addEventListener("change", function (e) {
    if (e.target.value) document.documentElement.setAttribute("data-theme", e.target.value);
    else document.documentElement.removeAttribute("data-theme");
  });
  Array.prototype.forEach.call(document.querySelectorAll("[data-example]"), function (btn) {
    btn.addEventListener("click", function () {
      var ed = editors.front;
      ed.setHTML(ed.getHTML() + (ed.getHTML() ? " " : "") + btn.getAttribute("data-example"));
      current.front = ed.getHTML();
      show("front", current.front);
      refreshPreview();
    });
  });
})();
