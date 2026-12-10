/* vRSI login page: texts in the reader's language and the note after a failed login. No data of the store. */
(function () {
  "use strict";
  var I18N = window.VRSI_I18N, LANGS = Object.keys(I18N.strings);
  function matchLang(v) {
    v = String(v || "").toLowerCase();
    for (var i = 0; i < LANGS.length; i++) if (LANGS[i].toLowerCase() === v) return LANGS[i];
    for (var j = 0; j < LANGS.length; j++) if (v && LANGS[j].toLowerCase().split("-")[0] === v.split("-")[0]) return LANGS[j];
    return null;
  }
  function saved() { try { return window.localStorage.getItem("vrsi_lang"); } catch (e) { return null; } }
  var lang = matchLang(saved()) || matchLang(document.documentElement.getAttribute("data-default-lang"));
  var nav = navigator.languages || [navigator.language];
  for (var i = 0; !lang && i < nav.length; i++) lang = matchLang(nav[i]);
  lang = lang || "en";
  document.documentElement.setAttribute("lang", lang);
  Array.prototype.forEach.call(document.querySelectorAll("[data-i18n]"), function (el) {
    var key = el.getAttribute("data-i18n");
    el.textContent = I18N.strings[lang][key] || I18N.strings.en[key];
  });
  document.getElementById("login-failed").hidden = !/[?&]login=failed/.test(window.location.search);
})();
