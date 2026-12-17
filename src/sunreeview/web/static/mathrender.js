/* Shared math rendering for the app pages and the card frames.
 *
 * window.SrMath.render(root)       draws \( \), \[ \], $$ $$ and \begin{align}... inside root
 *                                   with KaTeX. A formula that fails to parse stays as its text.
 * window.SrMath.toDelimiters(html) turns the Anki syntax [$]..[/$], [$$]..[/$$] and
 *                                   [latex]..[/latex] into \( \) and \[ \] (HTML in, HTML out).
 *
 * It needs window.katex, window.renderMathInElement (KaTeX auto-render) and, for \ce{}, the
 * mhchem extension; without them render() does nothing and returns false. The server rewrites
 * the same tags at render time (render/latex.py); this file is the same rule for the editor.
 */
(function (global) {
  "use strict";

  var ENVIRONMENTS = ["equation", "align", "alignat", "gather", "CD"];
  var DELIMITERS = [{ left: "$$", right: "$$", display: true }];
  DELIMITERS.push({ left: "\\(", right: "\\)", display: false });
  ENVIRONMENTS.forEach(function (name) {
    DELIMITERS.push({ left: "\\begin{" + name + "}", right: "\\end{" + name + "}", display: true });
    DELIMITERS.push({ left: "\\begin{" + name + "*}", right: "\\end{" + name + "*}", display: true });
  });
  DELIMITERS.push({ left: "\\[", right: "\\]", display: true });

  // trust:false blocks \href, \url, \includegraphics and \htmlClass. maxExpand and maxSize
  // stop endless macros and huge boxes. Parse errors are caught by auto-render, which keeps
  // the original text for that formula.
  var OPTIONS = {
    delimiters: DELIMITERS,
    throwOnError: true,
    trust: false,
    strict: "ignore",
    maxExpand: 1000,
    maxSize: 20,
    ignoredClasses: ["katex", "sr-nomath"],
    errorCallback: function () {},
  };

  function render(root) {
    if (!root || typeof global.renderMathInElement !== "function") { return false; }
    try {
      global.renderMathInElement(root, OPTIONS);
    } catch (error) {
      return false;
    }
    return true;
  }

  var TAG = /\[latex\]([\s\S]+?)\[\/latex\]|\[\$\$\]([\s\S]+?)\[\/\$\$\]|\[\$\]([\s\S]+?)\[\/\$\]/gi;
  var UNSAFE = /\\(?:write|immediate|input|include|openin|openout|read|readline|usepackage|RequirePackage|documentclass|catcode|csname|special)(?![A-Za-z])|\^\^|\\begin\{(?:tikzpicture|document)/i;

  function escapeHtml(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function plainText(htmlText) {
    var withBreaks = htmlText.replace(/<br\s*\/?>|<div>/gi, "\n");
    var box = global.document.createElement("textarea");
    box.innerHTML = withBreaks.replace(/<[^>]*>/g, "");
    return box.value;
  }

  function latexBlock(body) {
    var text = body.trim();
    if (!text || UNSAFE.test(text)) { return null; }
    if (/\\[(\[]/.test(text)) { return escapeHtml(text).replace(/\n/g, "<br>"); }
    if (/(^|[^\\])\$/.test(text)) {
      var out = "";
      var parts = text.split(/(\$\$[\s\S]+?\$\$|\$[^$]+?\$)/);
      for (var i = 0; i < parts.length; i += 1) {
        var part = parts[i];
        if (part.indexOf("$$") === 0 && part.length > 4) {
          out += "\\[" + escapeHtml(part.slice(2, -2)) + "\\]";
        } else if (part.charAt(0) === "$" && part.length > 2) {
          out += "\\(" + escapeHtml(part.slice(1, -1)) + "\\)";
        } else {
          out += escapeHtml(part).replace(/\n/g, "<br>");
        }
      }
      return out;
    }
    if (!/[\\^_=]|\{[^}]*\}/.test(text)) { return escapeHtml(text).replace(/\n/g, "<br>"); }
    return "\\[" + escapeHtml(text) + "\\]";
  }

  function toDelimiters(htmlText) {
    if (typeof htmlText !== "string" || htmlText.indexOf("[") < 0) { return htmlText; }
    return htmlText.replace(TAG, function (whole, latex, display, inline) {
      var body = plainText(latex !== undefined ? latex : display !== undefined ? display : inline);
      if (latex !== undefined) {
        var converted = latexBlock(body);
        return converted === null ? whole : converted;
      }
      if (!body.trim()) { return whole; }
      return (display !== undefined ? "\\[" : "\\(") + escapeHtml(body) + (display !== undefined ? "\\]" : "\\)");
    });
  }

  global.SrMath = { render: render, toDelimiters: toDelimiters };
})(window);
