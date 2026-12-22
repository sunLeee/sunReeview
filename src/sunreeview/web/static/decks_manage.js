/* sunReeview deck management: a "..." menu on each deck row (study options, rename, reset progress, delete)
 * and the trash dialog (restore, delete for good).
 *
 * It does not change app.js. It watches #main for a new deck list and adds its controls to
 * the rows (every row has data-deck-id). All text from the server goes in with textContent.
 * No inline script or style attribute is used (CSP). Its strings are in this file, in Korean
 * and English, and follow the language of the app (window.srI18n.language()).
 */
"use strict";

(function () {
  var main = document.getElementById("main");
  if (!main) { return; }

  var S = {
    ko: {
      menuLabel: "{name} 덱 관리 메뉴",
      menuTitle: "덱 관리",
      options: "학습 설정",
      rename: "이름 바꾸기",
      reset: "학습 진도 초기화",
      del: "삭제",
      trash: "휴지통",
      cancel: "취소",
      close: "닫기",
      renameTitle: "덱 이름 바꾸기",
      renameLabel: "새 이름",
      renameHelp: "하위 덱은 함께 바뀝니다. '상위::하위' 처럼 쓰면 덱을 옮길 수 있습니다.",
      renameDo: "바꾸기",
      renamed: "이름을 바꿨습니다: {name}",
      nameTaken: "같은 이름의 덱이 이미 있습니다.",
      nameBad: "이름이 올바르지 않습니다. 비어 있거나 '::' 사이가 빈 이름은 쓸 수 없습니다.",
      nameInside: "덱을 자기 안으로 옮길 수 없습니다.",
      resetTitle: "학습 진도 초기화",
      resetBody1: "'{name}' 덱{sub}의 카드 {n}장을 모두 새 카드로 되돌립니다.",
      resetBody2: "지금까지의 복습 일정(간격, 난이도)이 사라지며 되돌릴 수 없습니다.",
      resetBody3: "노트와 카드 내용은 그대로 남고, 과거 학습 기록(통계)도 지워지지 않습니다.",
      resetDo: "초기화",
      resetDone: "{n}장을 새 카드로 되돌렸습니다.",
      delTitle: "덱 삭제",
      delBody1: "'{name}' 덱{sub}{and} 그 노트를 휴지통으로 옮깁니다. 노트는 휴지통에서 복원할 수 있습니다.",
      delBody2: "학습 기록(복습 이력과 통계)은 지워지지 않고 남습니다. 미디어 파일도 지우지 않습니다.",
      delBody3: "삭제한 덱은 학습 목록과 오늘의 큐에서 바로 빠집니다.",
      delDo: "휴지통으로 이동",
      deleted: "'{name}' 덱을 휴지통으로 옮겼습니다.",
      subDecks: " 및 하위 덱 {n}개",
      trashTitle: "휴지통",
      trashIntro: "삭제한 덱은 여기에서 복원하거나 영구 삭제할 수 있습니다.",
      trashEmpty: "휴지통이 비어 있습니다.",
      trashMeta: "삭제 {when} · 노트 {notes}개 · 덱 {decks}개",
      trashBroken: "읽을 수 없는 항목입니다. 영구 삭제만 할 수 있습니다.",
      restore: "복원",
      restoreLabel: "{name} 복원",
      purge: "영구 삭제",
      purgeLabel: "{name} 영구 삭제",
      restored: "'{name}' 덱을 복원했습니다.",
      restoredRenamed: "같은 이름의 덱이 있어 '{name}' 이름으로 복원했습니다.",
      purgeTitle: "영구 삭제",
      purgeBody1: "'{name}' 을(를) 휴지통에서 완전히 지웁니다. 이 작업은 되돌릴 수 없습니다.",
      purgeBody2: "노트 {notes}개의 내용이 사라집니다. 학습 기록(통계)은 남습니다.",
      purged: "영구 삭제했습니다.",
      errGeneric: "문제가 생겼습니다. 다시 시도해 주세요.",
      errNetwork: "앱에 연결할 수 없습니다. 앱이 아직 실행 중인가요?",
      errUnavailable: "이 컬렉션에서는 덱 관리를 쓸 수 없습니다.",
      errNotFound: "대상을 찾을 수 없습니다. 목록을 새로 불러옵니다.",
      loading: "불러오는 중..."
    },
    en: {
      menuLabel: "Manage deck {name}",
      menuTitle: "Manage deck",
      options: "Study options",
      rename: "Rename",
      reset: "Reset study progress",
      del: "Delete",
      trash: "Trash",
      cancel: "Cancel",
      close: "Close",
      renameTitle: "Rename deck",
      renameLabel: "New name",
      renameHelp: "Sub decks follow. Write 'Parent::Child' to move the deck.",
      renameDo: "Rename",
      renamed: "Renamed to {name}",
      nameTaken: "A deck with this name already exists.",
      nameBad: "This name is not valid. It must not be empty or have an empty part between '::'.",
      nameInside: "A deck cannot be moved into itself.",
      resetTitle: "Reset study progress",
      resetBody1: "All {n} cards of '{name}'{sub} will become new cards again.",
      resetBody2: "The review schedule (intervals, difficulty) is lost. This cannot be undone.",
      resetBody3: "Notes and card content stay. Your past study history (stats) is kept.",
      resetDo: "Reset",
      resetDone: "{n} cards are new again.",
      delTitle: "Delete deck",
      delBody1: "'{name}'{sub} and its notes move to the trash. You can restore the notes from the trash.",
      delBody2: "Your study history (reviews and stats) is not deleted. Media files stay too.",
      delBody3: "The deck leaves the deck list and today's queue right away.",
      delDo: "Move to trash",
      deleted: "Moved '{name}' to the trash.",
      subDecks: " and {n} sub decks",
      trashTitle: "Trash",
      trashIntro: "Deleted decks can be restored here or deleted for good.",
      trashEmpty: "The trash is empty.",
      trashMeta: "Deleted {when} · {notes} notes · {decks} decks",
      trashBroken: "This item cannot be read. You can only delete it for good.",
      restore: "Restore",
      restoreLabel: "Restore {name}",
      purge: "Delete for good",
      purgeLabel: "Delete {name} for good",
      restored: "Restored '{name}'.",
      restoredRenamed: "A deck with the same name exists, so it was restored as '{name}'.",
      purgeTitle: "Delete for good",
      purgeBody1: "'{name}' will be removed from the trash completely. This cannot be undone.",
      purgeBody2: "The content of {notes} notes is lost. Your study history (stats) is kept.",
      purged: "Deleted for good.",
      errGeneric: "Something went wrong. Please try again.",
      errNetwork: "Cannot reach the app. Is it still running?",
      errUnavailable: "This collection cannot manage decks.",
      errNotFound: "The item was not found. Reloading the list.",
      loading: "Loading..."
    }
  };

  function lang() {
    var l = window.srI18n && window.srI18n.language ? window.srI18n.language() : "ko";
    return l === "en" ? "en" : "ko";
  }

  function tr(key, vars) {
    var text = S[lang()][key];
    if (text === undefined) { text = S.ko[key]; }
    if (vars) {
      text = text.replace(/\{(\w+)\}/g, function (whole, name) {
        return vars[name] === undefined ? whole : String(vars[name]);
      });
    }
    return text;
  }

  /* ---------- small helpers ---------- */

  function h(tag, props) {
    var el = document.createElement(tag);
    var entries = Object.entries(props || {});
    for (var i = 0; i < entries.length; i++) {
      var key = entries[i][0];
      var value = entries[i][1];
      if (value === null || value === undefined || value === false) { continue; }
      if (key === "class") { el.className = value; }
      else if (key.indexOf("on") === 0) { el.addEventListener(key.slice(2), value); }
      else { el.setAttribute(key, value === true ? "" : String(value)); }
    }
    for (var j = 2; j < arguments.length; j++) {
      var kid = arguments[j];
      if (Array.isArray(kid)) { kid.forEach(function (k) { el.append(k); }); }
      else if (kid !== null && kid !== undefined && kid !== false) { el.append(kid); }
    }
    return el;
  }

  function ApiError(status, body) {
    this.status = status;
    this.code = (body && body.error) || "internal_error";
  }

  function api(method, url, json) {
    var init = { method: method, headers: {}, credentials: "same-origin" };
    if (json !== undefined) {
      init.headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(json);
    }
    return fetch(url, init).then(function (response) {
      return response.text().then(function (text) {
        var body = null;
        try { body = text ? JSON.parse(text) : null; } catch (e) { body = null; }
        if (!response.ok) { throw new ApiError(response.status, body); }
        return body;
      });
    }, function () {
      throw new ApiError(0, { error: "network" });
    });
  }

  function errorText(error, special) {
    if (error instanceof ApiError) {
      if (error.code === "network") { return tr("errNetwork"); }
      if (error.code === "not_implemented") { return tr("errUnavailable"); }
      if (error.code === "not_found") { return tr("errNotFound"); }
      if (special && special[error.code]) { return special[error.code]; }
    }
    return tr("errGeneric");
  }

  function toast(text, isError) {
    var box = document.getElementById("toasts");
    if (!box) { return; }
    var el = h("div", { class: "toast" + (isError ? " error" : "") }, text);
    box.append(el);
    window.setTimeout(function () { el.remove(); }, 6000);
  }

  function refreshDecks() {
    // app.js shows the deck list again on every hashchange.
    window.dispatchEvent(new HashChangeEvent("hashchange"));
  }

  /* ---------- dialogs ---------- */

  function openDialog(labelId, content, onClosed) {
    var dialog = h("dialog", { class: "dm-dialog", "aria-labelledby": labelId }, content);
    dialog.addEventListener("close", function () {
      dialog.remove();
      if (onClosed) { onClosed(); }
    });
    document.body.append(dialog);
    dialog.showModal();
    return dialog;
  }

  function confirmDialog(options) {
    // options: title, paragraphs[], action, danger, onConfirm() -> Promise, onClosed
    var errorBox = h("div", { class: "notice error", role: "alert", hidden: true });
    var cancel = h("button", { type: "button", class: "btn", autofocus: true }, tr("cancel"));
    var go = h("button", {
      type: "submit", class: "btn " + (options.danger ? "danger" : "primary")
    }, options.action);
    var form = h("form", { method: "dialog", class: "dialog-body" },
      h("h2", { id: "dm-title" }, options.title),
      options.paragraphs.map(function (text, index) {
        return h("p", { class: index === 0 ? "dm-lead" : "muted" }, text);
      }),
      errorBox,
      h("div", { class: "dialog-actions" }, cancel, go));
    var dialog = openDialog("dm-title", form, options.onClosed);
    cancel.addEventListener("click", function () { dialog.close(); });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      go.disabled = true;
      cancel.disabled = true;
      options.onConfirm().then(function () {
        dialog.close();
      }, function (error) {
        errorBox.hidden = false;
        errorBox.textContent = errorText(error);
        go.disabled = false;
        cancel.disabled = false;
        cancel.focus();
      });
    });
    return dialog;
  }

  /* ---------- deck actions ---------- */

  function subtree(name) {
    var rows = main.querySelectorAll(".deck-row[data-deck-id]");
    var out = [];
    rows.forEach(function (row) {
      var n = row.getAttribute("data-deck-name") || "";
      if (n === name || n.indexOf(name + "::") === 0) { out.push(row); }
    });
    return out;
  }

  function subText(name) {
    var extra = subtree(name).length - 1;
    return extra > 0 ? tr("subDecks", { n: extra }) : "";
  }

  // "and" particle that follows the deck phrase of the delete text (Korean only).
  function andParticle(name) {
    if (lang() !== "ko") { return ""; }
    return window.srI18n.josa("덱" + subText(name), "과/와");
  }

  function cardCount(deckId) {
    return api("GET", "/api/decks").then(function (body) {
      var found = (body.decks || []).filter(function (d) { return d.deck_id === deckId; })[0];
      return found ? found.total_cards : 0;
    }, function () { return 0; });
  }

  function doRename(deck, returnFocus) {
    var error = h("div", { class: "notice error", role: "alert", hidden: true });
    var input = h("input", {
      type: "text", id: "dm-name", class: "input", maxlength: 500, autocomplete: "off",
      spellcheck: "false", value: deck.name
    });
    var cancel = h("button", { type: "button", class: "btn" }, tr("cancel"));
    var go = h("button", { type: "submit", class: "btn primary" }, tr("renameDo"));
    var form = h("form", { method: "dialog", class: "dialog-body" },
      h("h2", { id: "dm-title" }, tr("renameTitle")),
      h("div", { class: "field" },
        h("label", { for: "dm-name" }, tr("renameLabel")), input,
        h("span", { class: "muted small", id: "dm-name-help" }, tr("renameHelp"))),
      error,
      h("div", { class: "dialog-actions" }, cancel, go));
    input.setAttribute("aria-describedby", "dm-name-help");
    var dialog = openDialog("dm-title", form, returnFocus);
    input.focus();
    input.select();
    cancel.addEventListener("click", function () { dialog.close(); });
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var name = input.value.trim();
      if (name === deck.name) { dialog.close(); return; }
      go.disabled = true;
      api("POST", "/api/decks/" + encodeURIComponent(deck.id) + "/rename", { name: name })
        .then(function (body) {
          dialog.close();
          toast(tr("renamed", { name: body.name }));
          refreshDecks();
        }, function (e) {
          error.hidden = false;
          error.textContent = errorText(e, {
            conflict: tr("nameTaken"), bad_request: tr("nameBad")
          });
          go.disabled = false;
          input.focus();
        });
    });
  }

  function doReset(deck, returnFocus) {
    cardCount(deck.id).then(function (n) {
      confirmDialog({
        title: tr("resetTitle"),
        paragraphs: [
          tr("resetBody1", { name: deck.name, sub: subText(deck.name), n: n }),
          tr("resetBody2"), tr("resetBody3")
        ],
        action: tr("resetDo"),
        danger: true,
        onClosed: returnFocus,
        onConfirm: function () {
          return api("POST", "/api/decks/" + encodeURIComponent(deck.id) + "/reset",
            { confirm: true }).then(function (body) {
            toast(tr("resetDone", { n: body.cards_reset }));
            refreshDecks();
          });
        }
      });
    });
  }

  function doDelete(deck, returnFocus) {
    confirmDialog({
      title: tr("delTitle"),
      paragraphs: [
        tr("delBody1", { name: deck.name, sub: subText(deck.name), and: andParticle(deck.name) }),
        tr("delBody2"), tr("delBody3")
      ],
      action: tr("delDo"),
      danger: true,
      onClosed: returnFocus,
      onConfirm: function () {
        return api("POST", "/api/decks/" + encodeURIComponent(deck.id) + "/delete", {})
          .then(function () {
            toast(tr("deleted", { name: deck.name }));
            refreshDecks();
          });
      }
    });
  }

  /* ---------- the "..." menu ---------- */

  var openMenu = null;   // { button, menu }

  function closeMenu(restoreFocus) {
    if (!openMenu) { return; }
    var current = openMenu;
    openMenu = null;
    current.button.setAttribute("aria-expanded", "false");
    current.menu.remove();
    if (restoreFocus) { current.button.focus(); }
  }

  function items(menu) {
    return Array.prototype.slice.call(menu.querySelectorAll("[role=menuitem]"));
  }

  function focusItem(menu, index) {
    var list = items(menu);
    if (!list.length) { return; }
    list[(index + list.length) % list.length].focus();
  }

  // The options page is a separate screen; it picks the deck from the ?deck= query.
  function openOptions(deck) {
    window.location.href = "/static/options.html?deck=" + encodeURIComponent(deck.id);
  }

  function showMenu(button, deck) {
    closeMenu(false);
    var returnFocus = function () {
      if (document.contains(button)) { button.focus(); } else { main.focus(); }
    };
    var entries = [
      { label: tr("options"), run: function () { openOptions(deck); } },
      { label: tr("rename"), run: function () { doRename(deck, returnFocus); } },
      { label: tr("reset"), run: function () { doReset(deck, returnFocus); } },
      { label: tr("del"), run: function () { doDelete(deck, returnFocus); }, danger: true }
    ];
    var menu = h("div", { class: "dm-menu", role: "menu", "aria-label": tr("menuTitle") });
    entries.forEach(function (entry) {
      var item = h("button", {
        type: "button", role: "menuitem", tabindex: "-1",
        class: "dm-item" + (entry.danger ? " danger" : "")
      }, entry.label);
      item.addEventListener("click", function () {
        closeMenu(false);
        entry.run();
      });
      menu.append(item);
    });
    menu.addEventListener("keydown", function (event) {
      var list = items(menu);
      var at = list.indexOf(document.activeElement);
      if (event.key === "ArrowDown") { event.preventDefault(); focusItem(menu, at + 1); }
      else if (event.key === "ArrowUp") { event.preventDefault(); focusItem(menu, at - 1); }
      else if (event.key === "Home") { event.preventDefault(); focusItem(menu, 0); }
      else if (event.key === "End") { event.preventDefault(); focusItem(menu, -1); }
      else if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeMenu(true); }
      else if (event.key === "Tab") { closeMenu(false); }
    });
    button.parentNode.append(menu);
    button.setAttribute("aria-expanded", "true");
    openMenu = { button: button, menu: menu };
    return menu;
  }

  document.addEventListener("click", function (event) {
    if (openMenu && !openMenu.menu.contains(event.target) && event.target !== openMenu.button) {
      closeMenu(false);
    }
  });
  window.addEventListener("hashchange", function () { closeMenu(false); });

  function addMenuButton(row) {
    var cell = row.querySelector(".deck-action");
    if (!cell || row.querySelector(".dm-more")) { return; }
    var deck = { id: row.getAttribute("data-deck-id"), name: row.getAttribute("data-deck-name") };
    var wrap = h("span", { class: "dm-wrap" });
    var button = h("button", {
      type: "button", class: "btn ghost dm-more",
      "aria-haspopup": "menu", "aria-expanded": "false",
      "aria-label": tr("menuLabel", { name: deck.name }), title: tr("menuTitle")
    }, "⋯");
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      if (openMenu && openMenu.button === button) { closeMenu(true); return; }
      focusItem(showMenu(button, deck), 0);
    });
    button.addEventListener("keydown", function (event) {
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        var menu = showMenu(button, deck);
        focusItem(menu, event.key === "ArrowDown" ? 0 : -1);
      }
    });
    wrap.append(button);
    cell.append(wrap);
  }

  /* ---------- the trash ---------- */

  function formatWhen(iso) {
    var date = new Date(iso);
    if (isNaN(date.getTime())) { return iso || ""; }
    try {
      return date.toLocaleString(lang() === "en" ? "en" : "ko-KR",
        { dateStyle: "medium", timeStyle: "short" });
    } catch (e) {
      return date.toISOString();
    }
  }

  function openTrash(returnFocus) {
    var list = h("ul", { class: "dm-trash-list" });
    var status = h("p", { class: "muted", role: "status" }, tr("loading"));
    var closeBtn = h("button", { type: "button", class: "btn primary" }, tr("close"));
    var form = h("form", { method: "dialog", class: "dialog-body" },
      h("h2", { id: "dm-trash-title" }, tr("trashTitle")),
      h("p", { class: "muted" }, tr("trashIntro")),
      status, list,
      h("div", { class: "dialog-actions" }, closeBtn));
    var dialog = openDialog("dm-trash-title", form, returnFocus);
    closeBtn.addEventListener("click", function () { dialog.close(); });

    function load() {
      return api("GET", "/api/trash").then(function (body) {
        render(body.items || []);
      }, function (error) {
        status.hidden = false;
        status.textContent = errorText(error);
      });
    }

    function render(entries) {
      list.replaceChildren();
      status.hidden = entries.length > 0;
      status.textContent = tr("trashEmpty");
      entries.forEach(function (entry) {
        var restore = h("button", {
          type: "button", class: "btn", "aria-label": tr("restoreLabel", { name: entry.name })
        }, tr("restore"));
        var purge = h("button", {
          type: "button", class: "btn danger-outline",
          "aria-label": tr("purgeLabel", { name: entry.name })
        }, tr("purge"));
        if (entry.broken) { restore.disabled = true; }
        restore.addEventListener("click", function () { runRestore(entry, restore); });
        purge.addEventListener("click", function () { askPurge(entry, purge); });
        list.append(h("li", { class: "dm-trash-row" },
          h("div", { class: "dm-trash-info" },
            h("div", { class: "dm-trash-name" }, entry.name),
            h("div", { class: "muted small" },
              entry.broken ? tr("trashBroken")
                : tr("trashMeta", {
                  when: formatWhen(entry.deleted_at), notes: entry.notes, decks: entry.decks
                }))),
          h("div", { class: "dm-trash-actions" }, restore, purge)));
      });
    }

    function runRestore(entry, button) {
      button.disabled = true;
      api("POST", "/api/trash/" + encodeURIComponent(entry.trash_id) + "/restore", {})
        .then(function (body) {
          toast(body.renamed ? tr("restoredRenamed", { name: body.name })
                             : tr("restored", { name: body.name }));
          refreshDecks();
          return load();
        }, function (error) {
          button.disabled = false;
          toast(errorText(error), true);
          if (error instanceof ApiError && error.code === "not_found") { load(); }
        });
    }

    function askPurge(entry, button) {
      confirmDialog({
        title: tr("purgeTitle"),
        paragraphs: [
          tr("purgeBody1", { name: entry.name }),
          tr("purgeBody2", { notes: entry.notes })
        ],
        action: tr("purge"),
        danger: true,
        onClosed: function () { if (document.contains(button)) { button.focus(); } },
        onConfirm: function () {
          return api("DELETE",
            "/api/trash/" + encodeURIComponent(entry.trash_id) + "?confirm=permanent")
            .then(function () {
              toast(tr("purged"));
              return load();
            });
        }
      });
    }

    load();
  }

  function addTrashButton(head) {
    if (head.querySelector(".dm-trash-btn")) { return; }
    var button = h("button", { type: "button", class: "btn dm-trash-btn" }, tr("trash"));
    button.addEventListener("click", function () {
      openTrash(function () { if (document.contains(button)) { button.focus(); } });
    });
    var last = head.lastElementChild;
    if (last && last.tagName === "BUTTON") {
      var group = h("div", { class: "dm-head-actions" });
      last.replaceWith(group);
      group.append(button, last);
    } else {
      head.append(button);
    }
  }

  /* ---------- wire up ---------- */

  function enhance() {
    var head = main.querySelector(".view-head");
    if (head) { addTrashButton(head); }
    main.querySelectorAll(".deck-row[data-deck-id]").forEach(addMenuButton);
  }

  new MutationObserver(enhance).observe(main, { childList: true });
  enhance();
})();
