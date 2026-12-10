/* vRSI centre node: the latest metrics table of every store of every sub-node. Reads /api/v1/nodes. */
(function () {
  "use strict";
  var REFRESH_MS = 5000;    /* how often the tables are read again */
  var QUIET_SECONDS = 120;  /* a store not heard of for this long is marked */
  function $(id) { return document.getElementById(id); }
  var I18N = window.VRSI_I18N, LANGS = Object.keys(I18N.strings);
  LANGS.forEach(function (code) {  /* the centre's own texts join the dashboard's */
    var own = window.VRSI_CENTER_I18N[code];
    Object.keys(own).forEach(function (key) { I18N.strings[code][key] = own[key]; });
  });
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
  function T(key) {
    var str = I18N.strings[lang][key] || I18N.strings.en[key] || key, args = arguments;
    return str.replace(/\{(\d)\}/g, function (_, i) { return String(args[+i + 1]); });
  }
  Array.prototype.forEach.call(document.querySelectorAll("[data-i18n]"), function (el) {
    el.textContent = T(el.getAttribute("data-i18n"));
  });

  function el(tag, text, cls) {
    var e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  }
  function tile(label, value) {
    var t = el("div", undefined, "tile");
    t.appendChild(el("div", label, "k"));
    t.appendChild(el("div", String(value), "v"));
    return t;
  }
  function age(seconds) {
    if (seconds < 90) return T("ctr_seconds", Math.max(0, seconds));
    if (seconds < 5400) return T("ctr_minutes", Math.round(seconds / 60));
    return T("ctr_hours", Math.round(seconds / 3600));
  }
  function runsOf(rows) {
    var seen = {};
    rows.forEach(function (r) { if (r.run) seen[r.run] = 1; });
    return Object.keys(seen).length;
  }
  function verified(rows) { return rows[0].metric === "verified" && rows[0].value === 1; }

  var open = null;   /* "node/store" of the table shown in detail */
  function detail(held) {
    $("ctr-detail").hidden = !held;
    if (!held) return;
    $("ctr-detail-h").textContent = held.node + " · " + held.store;
    var body = $("ctr-rows").tBodies[0];
    body.textContent = "";
    held.rows.forEach(function (r) {
      var tr = el("tr");
      [r.run, r.template, r.stage, r.metric, r.field].forEach(function (v) { tr.appendChild(el("td", v)); });
      tr.appendChild(el("td", r.value === null ? "" : String(r.value), "num"));
      tr.appendChild(el("td", r.of === null ? "" : String(r.of), "num"));
      body.appendChild(tr);
    });
  }
  function show(data) {
    var tables = data.tables, sending = {}, failing = 0, runs = 0;
    tables.forEach(function (t) {
      sending[t.node] = 1; runs += runsOf(t.rows);
      if (!verified(t.rows)) failing += 1;
    });
    var tiles = $("ctr-tiles");
    tiles.textContent = "";
    tiles.appendChild(tile(T("ctr_t_nodes"), Object.keys(sending).length + " / " + data.pinned.length));
    tiles.appendChild(tile(T("ctr_t_stores"), tables.length));
    tiles.appendChild(tile(T("ctr_t_runs"), runs));
    tiles.appendChild(tile(T("ctr_t_failing"), failing));
    $("ctr-empty").hidden = tables.length > 0;
    var body = $("ctr-table").tBodies[0], shown = null;
    body.textContent = "";
    tables.forEach(function (t) {
      var key = t.node + "/" + t.store, quiet = data.now - t.received;
      var tr = el("tr", undefined, "click");
      tr.appendChild(el("td", t.node));
      tr.appendChild(el("td", t.store));
      tr.appendChild(el("td", age(quiet) + (quiet > QUIET_SECONDS ? " · " + T("ctr_quiet") : ""), "num"));
      tr.appendChild(el("td", verified(t.rows) ? T("ctr_ok") : T("ctr_failed")));
      tr.appendChild(el("td", String(runsOf(t.rows)), "num"));
      tr.appendChild(el("td", String(t.snapshot), "num"));
      tr.addEventListener("click", function () { open = open === key ? null : key; detail(open ? t : null); });
      body.appendChild(tr);
      if (key === open) shown = t;
    });
    detail(shown);
  }
  function load() {
    if (document.hidden) return;
    fetch("/api/v1/nodes", { credentials: "same-origin" })
      .then(function (r) {
        if (r.status === 401) { window.location.reload(); throw new Error("login"); }
        return r.json();
      })
      .then(show)
      .catch(function () { /* the next round tries again */ });
  }
  fetch("/api/v1/account", { credentials: "same-origin" })
    .then(function (r) { return r.json(); })
    .then(function (a) {
      $("acct-user").textContent = T("acct_signed_in", a.user);
      $("acct-new-user").value = a.user;
      $("default-login").hidden = !a.default_password;
      var m = /[?&]account=(changed|wrong|invalid)/.exec(window.location.search);
      $("acct-result").hidden = !m;
      if (m) $("acct-result").textContent = T("acct_" + m[1]);
    })
    .catch(function () { /* the page works without this card */ });
  load();
  window.setInterval(load, REFRESH_MS);
  document.addEventListener("visibilitychange", load);
})();
