/* vRSI dashboard. No dependencies, no network beyond this local server. */
(function () {
  "use strict";
  var SVGNS = "http://www.w3.org/2000/svg";
  var state = { run: null, split: "dev", metric: null };
  var embedded = document.getElementById("vrsi-data");

  function $(id) { return document.getElementById(id); }

  /* ---- language: ?lang= > saved choice > default set by the server or report > browser > en ---- */
  var I18N = window.VRSI_I18N || { names: { en: "English" }, strings: { en: {} } };
  var LANGS = ["en", "zh-CN", "ja", "ko", "es", "de", "fr"].filter(function (l) { return I18N.strings[l]; });
  function matchLang(v) {
    if (!v) return null;
    v = String(v).toLowerCase();
    for (var i = 0; i < LANGS.length; i++) if (LANGS[i].toLowerCase() === v) return LANGS[i];
    for (var j = 0; j < LANGS.length; j++) if (LANGS[j].toLowerCase().split("-")[0] === v.split("-")[0]) return LANGS[j];
    return null;
  }
  function saved() { try { return window.localStorage.getItem("vrsi_lang"); } catch (e) { return null; } }
  function pickLang() {
    var q = /[?&]lang=([^&#]+)/.exec(window.location.search || "");
    var l = matchLang(q && decodeURIComponent(q[1])) || matchLang(saved()) ||
      matchLang(document.documentElement.getAttribute("data-default-lang"));
    if (l) return l;
    var nav = navigator.languages || [navigator.language];
    for (var i = 0; i < nav.length; i++) { l = matchLang(nav[i]); if (l) return l; }
    return "en";
  }
  var lang = pickLang();
  function T(key) {
    var str = (I18N.strings[lang] || {})[key];
    if (str === undefined) str = (I18N.strings.en || {})[key];
    if (str === undefined) return key;
    var args = arguments;
    return str.replace(/\{(\d)\}/g, function (_, i) { return String(args[+i + 1]); });
  }
  function verdictName(v) { var k = "v_" + v; return T(k) === k ? v : T(k); }
  function applyStatic() {
    document.documentElement.setAttribute("lang", lang);
    Array.prototype.forEach.call(document.querySelectorAll("[data-i18n]"), function (e) { e.textContent = T(e.getAttribute("data-i18n")); });
    Array.prototype.forEach.call(document.querySelectorAll("[data-i18n-aria]"), function (e) { e.setAttribute("aria-label", T(e.getAttribute("data-i18n-aria"))); });
  }
  var lastOverview = null, lastSummary = null;
  /* vRSI's interpretation (evidence levels): off unless the viewer, the server or the report turns it on. */
  var interp = false, interpAvailable = true;
  function savedInterp() { try { return window.localStorage.getItem("vrsi_interpret"); } catch (e) { return null; } }
  function applyInterp() {
    Array.prototype.forEach.call(document.querySelectorAll(".interp-only"), function (e) { e.hidden = !interp; });
    $("interp-wrap").hidden = !interpAvailable;
    $("interp").checked = interp;
  }
  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    for (var k in attrs || {}) e.setAttribute(k, attrs[k]);
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function svg(tag, attrs) {
    var e = document.createElementNS(SVGNS, tag);
    for (var k in attrs || {}) e.setAttribute(k, attrs[k]);
    return e;
  }
  function fmt(x, d) {
    if (x === null || x === undefined) return "–";
    if (typeof x !== "number") return String(x);
    return x.toFixed(d === undefined ? 3 : d);
  }
  function kfmt(n) {
    if (n >= 1e9) return (n / 1e9).toFixed(1) + "G";
    if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
    if (n >= 1e3) return (n / 1e3).toFixed(1) + "k";
    return String(n);
  }
  function pfmt(p) {
    if (p === null || p === undefined) return "–";
    return p < 1e-4 ? p.toExponential(1) : p.toFixed(4);
  }

  var tip = $("tip");
  function showTip(evt, lines) {
    tip.textContent = "";
    lines.forEach(function (l, i) { if (i) tip.appendChild(el("br")); tip.appendChild(document.createTextNode(l)); });
    tip.hidden = false;
    var x = evt.clientX + 14, y = evt.clientY + 14;
    var w = tip.offsetWidth, h = tip.offsetHeight;
    if (x + w > window.innerWidth - 8) x = evt.clientX - w - 14;
    if (y + h > window.innerHeight - 8) y = evt.clientY - h - 14;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  function hideTip() { tip.hidden = true; }

  var overviewLoaded = false;

  /* ---- tracing: every number can be followed back to the log lines it was computed from ---- */
  var embeddedTrace = null;
  function ids() { var out = []; for (var i = 0; i < arguments.length; i++) { var a = arguments[i]; if (a) out = out.concat(a); } return out.filter(function (x) { return !!x; }); }
  /* A clickable value. what: short description shown as the panel's heading. */
  function tr(text, refs, what) {
    refs = ids(refs);
    if (text === "–" || text === null || text === undefined || !refs.length) return text;
    var b = el("button", { type: "button", "class": "tr", title: T("tr_open") }, text);
    b.addEventListener("click", function () { openTrace(refs, (what ? what + ": " : "") + text); });
    return { node: b, num: true };
  }
  function srcName(s) { return T("src_" + s) === "src_" + s ? s : T("src_" + s); }
  function srcTag(s) { return el("span", { "class": "src src-" + s }, srcName(s)); }
  function srcTags(list) {
    var box = el("span");
    (list || []).forEach(function (s, i) { if (i) box.appendChild(document.createTextNode(" ")); box.appendChild(srcTag(s)); });
    return { node: box };
  }
  function storeArg() { return (lastSummary && lastSummary.store_root) || "STORE"; }
  function openTrace(refs, what) {
    var panel = $("src-panel"), body = $("src-body");
    panel.hidden = false; $("src-what").textContent = what || ""; body.textContent = "";
    function show(t) { body.textContent = ""; renderTrace(body, t, refs); }
    if (embedded) {
      var have = embeddedTrace && embeddedTrace.nodes ? embeddedTrace.nodes : {};
      show({ roots: refs.filter(function (r) { return have[r]; }), nodes: have, unknown: refs.filter(function (r) { return !have[r]; }) });
      return;
    }
    body.appendChild(el("p", { "class": "empty" }, T("tr_loading")));
    fetch("/api/v1/trace?id=" + refs.map(encodeURIComponent).join(","), { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(show)
      .catch(function (e) { body.textContent = T("load_fail", e.message); });
  }
  function val(v) { return typeof v === "string" ? v : JSON.stringify(v); }
  function num6(x) { return typeof x === "number" ? String(+x.toPrecision(6)) : String(x); }
  var ENVELOPE = { v: 1, t: 1, id: 1, run: 1, seq: 1, ts: 1, tns: 1, prev: 1, pd: 1, src: 1, x: 1, inferred: 1 };
  function renderNode(host, t, id, role, seen, extra) {
    var n = t.nodes[id];
    var box = el("div", { "class": "rec" });
    var head = el("div", { "class": "rec-head" });
    if (role) head.appendChild(el("span", { "class": "role" }, T("role_" + role) === "role_" + role ? role : T("role_" + role)));
    head.appendChild(el("span", {}, n.t));
    head.appendChild(srcTag(n.src));
    if (extra) head.appendChild(el("span", { "class": "role" }, extra));
    box.appendChild(head);
    var loc = el("div", { "class": "loc" });
    loc.appendChild(el("code", {}, n.file + ":" + n.line));
    loc.appendChild(document.createTextNode("  ·  " + T("tr_seq", n.seq) + "  ·  " + String(n.ts || "").slice(0, 23).replace("T", " ")));
    box.appendChild(loc);
    if (seen[id]) { box.appendChild(el("div", { "class": "meta" }, T("tr_above"))); host.appendChild(box); return; }
    seen[id] = true;
    var meta = el("div", { "class": "meta" + (n.chain_ok ? "" : " bad") });
    meta.appendChild(document.createTextNode(T(n.chain_ok ? "tr_chain_ok" : "tr_chain_bad") + " "));
    meta.appendChild(el("code", {}, "sha256 " + n.sha256));
    box.appendChild(meta);
    var c = n.check;
    if (c) {
      var txt = c.what === "eval_mean" ? T("tr_chk_eval", num6(c.num), num6(c.den), num6(c.recomputed), num6(c.recorded)) + (c.evaluated !== c.items ? " " + T("tr_chk_partial", c.evaluated, c.items) : "")
        : c.what === "stats_pair" ? T("tr_chk_stats", c.recomputed.n, c.recomputed.n01, c.recomputed.n10, c.recorded.n, c.recorded.n01, c.recorded.n10)
        : T("tr_chk_index", c.items);
      box.appendChild(el("div", { "class": "chk " + (c.ok ? "ok" : "bad") }, txt + " " + T(c.ok ? "tr_match" : "tr_mismatch")));
    }
    var dl = el("dl"), inf = {}, comp = {};
    (n.inferred || []).forEach(function (f) { inf[f] = true; });
    (n.computed || []).forEach(function (f) { comp[f] = true; });
    Object.keys(n.record).sort().forEach(function (k) {
      if (ENVELOPE[k]) return;
      var dt = el("dt", {}, k), dd = el("dd", {}, val(n.record[k]));
      if (inf[k]) { dt.appendChild(document.createTextNode(" ")); dt.appendChild(el("span", { "class": "src src-inf" }, T("tr_f_inferred"))); }
      else if (comp[k]) { dt.appendChild(document.createTextNode(" ")); dt.appendChild(el("span", { "class": "src src-comp" }, T("tr_f_computed"))); }
      dl.appendChild(dt); dl.appendChild(dd);
    });
    box.appendChild(dl);
    if ((n.not_recorded || []).length) box.appendChild(el("div", { "class": "meta" }, T("tr_not_recorded", n.not_recorded.map(function (r) { return T("role_" + r) === "role_" + r ? r : T("role_" + r); }).join(", "))));
    if (n.shortened) box.appendChild(el("div", { "class": "meta" }, T("tr_shortened")));
    box.appendChild(el("div", { "class": "meta" }, n.id));
    (n.inputs || []).forEach(function (i) {
      if (t.nodes[i.id]) renderNode(box, t, i.id, i.role, seen, i.listed === false ? T("tr_paired_now") : "");
      else box.appendChild(el("div", { "class": "meta" }, (T("role_" + i.role) === "role_" + i.role ? i.role : T("role_" + i.role)) + ": " + i.id + "  " + T("tr_not_expanded")));
    });
    host.appendChild(box);
  }
  function renderTrace(host, t, refs) {
    var roots = t.roots || [];
    if (!roots.length) { host.appendChild(el("p", { "class": "empty" }, T("tr_none"))); }
    var seen = {}, sessions = {};
    roots.forEach(function (id) {
      if (!seen[id]) renderNode(host, t, id, "", seen, "");
      var sid = t.nodes[id].session; if (sid && t.nodes[sid]) sessions[sid] = true;
    });
    Object.keys(sessions).forEach(function (sid) {
      host.appendChild(el("h2", { "class": "sub2" }, T("tr_session")));
      var e = ((lastSummary && lastSummary.environment) || []).filter(function (x) { return x.id === sid; })[0];
      if (e) host.appendChild(el("div", { "class": "meta" }, envLine(e)));
      renderNode(host, t, sid, "", seen, "");
    });
    host.appendChild(el("h2", { "class": "sub2" }, T("tr_cmd")));
    var cmd = el("div", { "class": "cmd" });
    cmd.appendChild(el("code", {}, "vrsi trace " + storeArg() + " " + (roots.length ? roots : refs).join(" ")));
    host.appendChild(cmd);
    if ((t.unknown || []).length && roots.length) host.appendChild(el("p", { "class": "hint" }, T("tr_some_missing", t.unknown.length)));
  }
  function envLine(e) {
    var l = e.local || {}, os = e.os || {}, py = e.py || {};
    return [l.hostname || (e.host ? T("e_host_pseudo", e.host.slice(5, 17)) : ""), l.user || "", [os.system, os.release, os.machine].filter(Boolean).join(" "),
      py.impl ? py.impl + " " + py.version : "", e.vrsi ? "vrsi " + e.vrsi : "", e.pid ? "pid " + e.pid : "", l.cwd || ""].filter(Boolean).join("  ·  ");
  }

  function load() {
    if (embedded) {
      var payload = JSON.parse(embedded.textContent);
      embeddedTrace = payload.trace || null;
      interpAvailable = !!((payload.overview && payload.overview.interpretation) || (payload.summary && payload.summary.interpretation));
      if (!interpAvailable) interp = false;
      applyInterp();
      if (payload.overview) renderOverview(payload.overview);
      if (payload.summary) render(payload.summary); else $("detail").hidden = true;
      return;
    }
    if (!overviewLoaded) {
      overviewLoaded = true;
      fetch("/api/v1/overview" + (interp ? "?interpret=1" : ""), { credentials: "same-origin" })
        .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
        .then(renderOverview)
        .catch(function () { overviewLoaded = false; });
    }
    var q = [];
    if (state.run) q.push("run=" + encodeURIComponent(state.run));
    if (state.split) q.push("split=" + encodeURIComponent(state.split));
    if (state.metric) q.push("metric=" + encodeURIComponent(state.metric));
    q.push("lang=" + encodeURIComponent(lang));
    if (interp) q.push("interpret=1");
    fetch("/api/v1/summary?" + q.join("&"), { credentials: "same-origin" })
      .then(function (r) {
        if (r.status === 401) window.location.reload();   /* the login ran out: back to the login page */
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(render)
      .catch(function (e) { $("tiles").textContent = T("load_fail", e.message); });
  }

  function fillSelect(sel, values, current, labeler) {
    sel.textContent = "";
    values.forEach(function (v) {
      var o = el("option", { value: v }, labeler ? labeler(v) : v);
      if (v === current) o.selected = true;
      sel.appendChild(o);
    });
    sel.disabled = !!embedded || values.length < 2;
  }

  function badge(d) {
    var chain = $("chain");
    if (!d.verify) return;
    chain.className = "badge " + (d.verify.ok ? "ok" : "bad");
    chain.textContent = d.verify.ok ? T("chain_ok", d.verify.records.toLocaleString(lang)) : T("chain_bad", d.verify.errors[0] || "");
    chain.title = (d.verify.warnings || []).join("\n");
    $("snap").textContent = T("snap", d.snapshot, (d.store || "").slice(0, 8)) + (d.encrypted ? T("encrypted") : "");
  }

  var LEVELS = ["E0", "E1", "E2", "E3", "E4"];
  function evColor(l) { return l && l !== "none" ? "var(--ev" + l.charAt(1) + ")" : "var(--none)"; }

  var VERDICTS = ["accept", "reject", "hold"];
  function verdictColor(v) { return v === "accept" ? "var(--series-1)" : v === "hold" ? "var(--warn)" : v === "reject" ? "var(--rej)" : "var(--none)"; }
  var BY_LEVEL = { keys: LEVELS.concat(["none"]), color: evColor,
    name: function (k) { return k === "none" ? T("no_evidence") : k; },
    tip: function (k) { return k === "none" ? T("no_evidence") : k; } };
  var BY_VERDICT = { keys: VERDICTS, color: verdictColor, name: verdictName, tip: verdictName };

  function legend(host, keys, extra, scheme) {
    scheme = scheme || BY_LEVEL;
    var lg = el("div", { "class": "legend" });
    keys.forEach(function (l) {
      var sp = el("span"), i = el("i"); i.style.background = scheme.color(l);
      sp.appendChild(i); sp.appendChild(document.createTextNode(scheme.name(l))); lg.appendChild(sp);
    });
    (extra || []).forEach(function (t) { lg.appendChild(el("span", {}, t)); });
    host.appendChild(lg);
  }

  /* Horizontal stacked bars on one shared count axis. rows: [{label, counts:{key: n}, note}] */
  function stackBars(host, rows, aria, scheme) {
    host.textContent = "";
    scheme = scheme || BY_LEVEL;
    var keys = scheme.keys;
    var max = 0;
    rows.forEach(function (r) { r._tot = keys.reduce(function (a, k) { return a + (r.counts[k] || 0); }, 0); max = Math.max(max, r._tot); });
    if (!rows.length || !max) { host.appendChild(el("p", { "class": "empty" }, T("nothing"))); return; }
    var W = 900, lw = 110, nw = 330, bh = 18, gap = 12, top = 6;
    var H = top + rows.length * (bh + gap) + 22, pw = W - lw - nw;
    var s = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": aria });
    var g = svg("g", { "class": "grid" });
    var tick = Math.pow(10, Math.floor(Math.log(max) / Math.LN10)); if (max / tick < 2.5) tick /= 2; if (tick < 1) tick = 1;
    for (var v = 0; v <= max; v += tick) {
      var x = lw + v * pw / max;
      g.appendChild(svg("line", { x1: x, x2: x, y1: top, y2: H - 20 }));
      var tx = svg("text", { x: x, y: H - 6, "text-anchor": "middle" }); tx.textContent = String(v); s.appendChild(tx);
    }
    s.appendChild(g);
    rows.forEach(function (r, i) {
      var y = top + i * (bh + gap), x = lw;
      var lab = svg("text", { x: lw - 8, y: y + bh - 5, "text-anchor": "end", "class": "lab" }); lab.textContent = r.label; s.appendChild(lab);
      keys.forEach(function (k) {
        var n = r.counts[k] || 0; if (!n) return;
        var w = n * pw / max;
        var rc = svg("rect", { x: x, y: y, width: Math.max(1, w - 2), height: bh, rx: 2, fill: scheme.color(k) });
        rc.addEventListener("mousemove", function (e) { showTip(e, [r.label, T("share", scheme.tip(k), n, r._tot)]); });
        rc.addEventListener("mouseleave", hideTip);
        s.appendChild(rc); x += w;
      });
      var note = svg("text", { x: x + 6, y: y + bh - 5, "class": "lab" }); note.textContent = r.note || String(r._tot); s.appendChild(note);
    });
    host.appendChild(s);
    legend(host, keys.filter(function (k) { return rows.some(function (r) { return r.counts[k]; }); }), [], scheme);
  }

  function levelNote(c) {
    return LEVELS.concat(["none"]).filter(function (k) { return c[k]; }).map(function (k) { return (k === "none" ? T("none_short") : k) + " " + c[k]; }).join(" · ");
  }
  function pct(a, b) { return b ? (100 * a / b).toFixed(1) + "%" : "–"; }
  /* How a run ended, as its last run_end record says, and the share of its budget used; a run without that
     record did not report its end. */
  function endedCells(d) {
    var e = d.ended;
    if (!e) return [T("end_none"), "–"];
    return [T("end_" + e.outcome), e.unit ? T("budget_of", pct(e.used, e.of), T("bu_" + e.unit)) : "–"];
  }
  function splitCells(sp) {
    if (!sp) return ["–", "–"];
    var sign = sp.last - sp.first >= 0 ? "+" : "−", diff = Math.abs(sp.last - sp.first);
    // a change of a share is shown in percentage points, a change of any other mean in the metric's own unit
    return [fmt(sp.first) + " → " + fmt(sp.last), sp.share === false ? sign + fmt(diff) : sign + (100 * diff).toFixed(2) + " " + T("pp")];
  }

  function renderOverview(o) {
    lastOverview = o;
    badge(o);
    if (!o.runs || !o.runs.length) return;
    $("overview").hidden = false;
    var showLv = interp && !!o.interpretation;
    var t = o.totals, tiles = $("ov-tiles"); tiles.textContent = "";
    [[T("t_runs"), t.runs], [T("t_candidates"), t.candidates], [T("t_decisions"), t.decisions], [T("t_steps"), t.steps],
      [T("t_steps_acc"), t.steps_accepted], [T("t_accepts"), t.accepts]]
      .concat(showLv ? [[T("t_weak", o.weak_below), t.accepts_weak, t.accepts_weak > 0]] : []).forEach(function (it) {
      var c = el("div", { "class": "tile" + (it[2] ? " warn" : "") });
      c.appendChild(el("div", { "class": "v" }, it[1].toLocaleString(lang))); c.appendChild(el("div", { "class": "k" }, it[0])); tiles.appendChild(c);
    });
    var named = o.groups.length > 1 || (o.groups[0] && o.groups[0].group);
    var units = named ? o.groups.map(function (g) { return { label: g.group || T("no_label"), d: g }; })
      : o.runs.map(function (r) { return { label: r.name || r.run.slice(0, 8), d: r }; });
    $("ov-verdict-hint").textContent = named ? T("ov_hint_verdict_group", o.group_by) : T("ov_hint_verdict_run");
    stackBars($("ov-verdicts"), units.map(function (u) {
      var d = u.d;
      return { label: u.label, counts: { accept: d.accepts, reject: d.rejects, hold: d.holds },
        note: (d.steps ? T("note_acc_steps", d.accepts, d.steps) : T("note_acc", d.accepts)) + " · " + T("note_decisions", d.decisions) };
    }), T("h_verdicts"), BY_VERDICT);
    if (showLv) {
      $("ov-hint").textContent = named ? T("ov_hint_group", o.group_by, o.weak_below) : T("ov_hint_run", o.weak_below);
      stackBars($("ov-accepts"), units.map(function (u) {
        var d = u.d;
        return { label: u.label, counts: d.accept_levels, note: (d.steps ? T("note_acc_steps", d.accepts, d.steps) : T("note_acc", d.accepts)) + (d.accepts ? " · " + levelNote(d.accept_levels) : "") };
      }), T("h_accepts"));
    } else $("ov-accepts").textContent = "";
    var splits = Object.keys(t.splits || {}).sort();
    function cols(first) {
      var h = [T("c_" + first)].concat(named && first === "run" ? [T("c_group")] : []).concat(first === "run" ? [] : [T("c_runs")])
        .concat([T("c_candidates"), T("c_steps"), T("c_steps_acc"), T("c_rate"), T("c_accepted"), T("c_rejected"), T("c_failed")]).concat(first === "run" ? [T("c_ended"), T("c_budget_used")] : [])
        .concat(showLv ? [T("c_below_i", o.weak_below), T("c_share_below_i", o.weak_below)] : []);
      splits.forEach(function (sp) { h.push(T(first === "run" ? "c_firstlast" : "c_firstlast_mean", sp)); h.push(T("c_change", sp)); });
      return h;
    }
    function cells(d, first) {
      var c = first.concat([d.candidates, d.steps || "–", d.steps ? d.steps_accepted : "–", pct(d.steps_accepted, d.steps), d.accepts, d.rejects, d.failed || 0])
        .concat(d.run ? endedCells(d) : [])
        .concat(showLv ? [d.accepts_weak, pct(d.accepts_weak, d.accepts)] : []);
      splits.forEach(function (sp) { c = c.concat(splitCells((d.splits || {})[sp])); });
      return c;
    }
    $("ov-groups-title").textContent = named ? T("groups", o.group_by) : T("totals");
    table($("ov-groups"), cols("group"), o.groups.map(function (g) { return cells(g, [g.group || T("no_label"), g.runs]); })
      .concat(o.groups.length > 1 ? [cells(t, [T("all"), t.runs])] : []));
    table($("ov-runs"), cols("run"), o.runs.map(function (r) {
      var name = r.name || r.run.slice(0, 8), first;
      if (embedded) first = name;
      else {
        var a = el("a", { "class": "runlink", href: "#detail" }, name);
        a.addEventListener("click", function () { state.run = r.run; state.metric = null; load(); });
        first = { node: a };
      }
      return cells(r, named ? [first, r.group] : [first]);
    }));
  }

  function runEvidence(d) {
    if (!(interp && d.interpretation)) { $("run-evidence").textContent = ""; return; }
    var by = {};
    (d.decisions || []).forEach(function (x) {
      var c = by[x.verdict] = by[x.verdict] || {};
      var l = LEVELS.indexOf(x.evidence) >= 0 ? x.evidence : "none";
      c[l] = (c[l] || 0) + 1;
    });
    var rows = ["accept", "reject", "hold"].filter(function (v) { return by[v]; }).map(function (v) {
      return { label: verdictName(v), counts: by[v], note: levelNote(by[v]) };
    });
    stackBars($("run-evidence"), rows, T("h_run_evidence"));
  }

  function render(d) {
    lastSummary = d;
    state.run = d.run || null; state.split = d.split || "dev"; state.metric = d.metric || null;
    badge(d);
    var names = {};
    (d.runs || []).forEach(function (r) { names[r.run] = (r.name || r.run.slice(0, 8)) + " (" + r.mode + ")"; });
    fillSelect($("run"), (d.runs || []).map(function (r) { return r.run; }), d.run, function (v) { return names[v]; });
    fillSelect($("split"), d.splits || [], d.split);
    fillSelect($("metric"), d.metrics || [], d.metric);
    tiles(d);
    replay = null;   /* a page that was read again shows the log as it is now */
    tplCard(d.template, d.machine);
    if (!embedded) pollFlow(true);   /* the summary is one moment; the age of the latest record and the rules on quiet time come with this reading */
    flowCard(d.flow);
    splitCompare(d);
    itemsCard(d);
    scoreChart(d);
    runEvidence(d);
    lineage(d);
    decisions(d);
    training(d);
    tools(d);
    reads(d);
    provenanceCard(d);
    environmentCard(d);
  }

  function tiles(d) {
    var t = $("tiles"); t.textContent = "";
    if (!d.run) { t.appendChild(el("p", { "class": "empty" }, T("no_runs"))); return; }
    var arts = d.artifacts || [];
    var best = null;
    var showLv = interp && !!d.interpretation;
    (d.decisions || []).forEach(function (x) { var l = x.evidence; if (l && (!best || l > best)) best = l; });
    var acc = arts.filter(function (a) { return a.accepted; }).length;
    var items = [
      [T("t_candidates"), arts.length],
      [T("t_accepted"), acc]
    ].concat(showLv ? [[T("t_strongest_i"), best || "–"]] : []).concat([
      [T("t_calls"), (d.model || {}).calls || 0],
      [T("t_tokens"), kfmt((d.model || {}).tok_in || 0) + " / " + kfmt((d.model || {}).tok_out || 0)]
    ]);
    if (d.holdout) items.push([T("t_holdout"), d.holdout.used + " / " + d.holdout.budget]);
    items.forEach(function (it) {
      var c = el("div", { "class": "tile" });
      c.appendChild(el("div", { "class": "v" }, it[1]));
      c.appendChild(el("div", { "class": "k" }, it[0]));
      t.appendChild(c);
    });
  }

  /* Comparisons whose two evaluations name different evaluators: one line each above the table, and a ⚠ on
     the compared values. A warning only: the numbers, the decisions and everything else stay as recorded. */
  var EVW = " ⚠";
  function evWarn(id, lines) {
    var box = $(id);
    box.textContent = "";
    box.hidden = !lines.length;
    lines.forEach(function (l) { box.appendChild(el("p", {}, l)); });
  }

  function signed(x) { return typeof x === "number" ? (x >= 0 ? "+" : "−") + fmt(Math.abs(x)) : "–"; }
  function dash(x) { return x === undefined || x === null ? "–" : x; }

  /* First artifact of the run next to the latest accepted one, one row per split: recorded facts only. */
  function splitCompare(d) {
    var c = d.start_vs_latest, host = $("cmp");
    $("cmp-card").hidden = !c;
    if (!c) return;
    var changed = c.latest && c.latest !== c.start;
    $("cmp-hint").textContent = changed ? T("cmp_hint", c.start_short, c.latest_short, d.metric) : T("cmp_none", c.start_short, d.metric);
    evWarn("cmp-evwarn", (c.splits || []).filter(function (f) { return f.paired && f.evaluator_differs; }).map(function (f) {
      return T("evw_cmp", f.split, f.evaluators[0], f.evaluators[1]);
    }));
    table(host, [T("f_split"), T("cmp_n"), T("cmp_first"), T("cmp_latest"), T("cmp_change"), T("cmp_gained"), T("cmp_lost"), "p", T("d_origin")],
      (c.splits || []).map(function (f) {
        var ev = f.evals || [], w = f.split + " ";
        if (!f.paired) return [f.split, changed && f.cand_mean !== null && f.base_mean !== null ? T("cmp_unpaired") : "–", tr(fmt(f.base_mean), f.base_mean === null ? [] : ev.slice(0, 1), w + T("cmp_first")), changed ? tr(fmt(f.cand_mean), ev.slice(-1), w + T("cmp_latest")) : "–", "–", "–", "–", "–", srcTags(f.src)];
        return [f.split, tr(f.n, ev, w + T("cmp_n")), tr(fmt(f.base_mean), ev.slice(0, 1), w + T("cmp_first")), tr(fmt(f.cand_mean), ev.slice(1), w + T("cmp_latest")), tr(signed(f.effect) + (f.evaluator_differs ? EVW : ""), ev, w + T("cmp_change")), tr(f.gained, ev, w + T("cmp_gained")), tr(f.lost, ev, w + T("cmp_lost")), tr(pfmt(f.p), ev, w + "p"), srcTags(f.src)];
      }));
  }

  /* The same item across evaluations: rows and counts come computed from the server (vrsi.core.items). */
  var itemsPath = null;
  function itemsCard(d) {
    var t = d.items, card = $("items-card");
    card.hidden = !t || !t.evals.length;
    if (card.hidden) return;
    var names = { wrong_right: T("it_p_wrong_right"), right_wrong: T("it_p_right_wrong"), right_back: T("it_p_right_back"), wrong_back: T("it_p_wrong_back"), right: T("it_p_right"), wrong: T("it_p_wrong"), none: T("it_p_none") };
    var bar = $("items-paths");
    bar.textContent = "";
    if (!t.paths || !(itemsPath in t.paths)) itemsPath = null;   /* another run or metric: the choice no longer applies */
    (t.paths ? ["wrong_right", "right_wrong", "right_back", "wrong_back", "right", "wrong", "none"] : []).forEach(function (p) {
      var b = el("button", { type: "button", "aria-pressed": String(itemsPath === p) }, names[p] + " " + t.paths[p]);
      b.addEventListener("click", function () { itemsPath = itemsPath === p ? null : p; itemsCard(d); });
      bar.appendChild(b);
    });
    var warn = [];
    var head = [T("it_pos"), T("it_item")].concat(t.evals.map(function (e, i) {
      var step = i ? t.steps[i - 1] : null;
      var compared = e.since ? [e.since] : [];   /* the comparisons this column's tooltip lists */
      if (step && !(e.since && e.since.col === i - 1)) compared.push({ col: i - 1, evaluator_differs: step.evaluator_differs });
      var differs = compared.filter(function (c) { return c.evaluator_differs; });
      differs.forEach(function (c) { warn.push(T("evw_items", i + 1, e.evaluator, c.col + 1, t.evals[c.col].evaluator)); });
      var lines = [T("it_col", i + 1, e.seq), e.label || e.artifact.slice(0, 19), T("it_mean", fmt(e.mean), e.evaluated)];
      if (e.verdict) lines.push(verdictName(e.verdict));
      if (e.attempt) lines.push(T("it_attempt", e.attempt));
      if (e.feedback) lines.push(T("it_feedback", e.feedback));
      if (e.since) lines.push(T("it_since", e.since.col + 1, e.since.up, e.since.down, e.since.both));
      if (e.again) lines.push(T("it_again"));
      if (step && !(e.since && e.since.col === i - 1)) lines.push(T("it_step", step.up, step.down, step.both));   /* not the same comparison twice */
      lines.push(T("it_evaluator", e.evaluator));
      var b = el("button", { type: "button", "class": "tr", title: lines.join("\n") }, String(i + 1) + (e.attempt > 1 ? "↻" : "") + (differs.length ? EVW : ""));
      b.addEventListener("click", function () { openTrace([e.id], T("it_col", i + 1, e.seq)); });
      return { node: b, again: e.again };
    }));
    evWarn("items-evwarn", warn);
    if (t.paths) head.push(T("it_path"));
    var rows = t.items.filter(function (r) { return !itemsPath || r.path === itemsPath; });
    var host = $("items"), tb = el("table"), hr = el("tr"), body = el("tbody");
    host.textContent = "";
    head.forEach(function (h) {
      var th = el("th", { scope: "col", "class": h.again ? "again" : "" }, h.node ? null : h);
      if (h.node) th.appendChild(h.node);
      hr.appendChild(th);
    });
    var thead = el("thead"); thead.appendChild(hr); tb.appendChild(thead);
    rows.forEach(function (r) {
      var row = el("tr");
      row.appendChild(el("td", { "class": "num" }, r.pos));
      row.appendChild(el("td", { title: r.item }, r.item.length > 22 ? r.item.slice(0, 21) + "…" : r.item));
      var hint = {};
      (r.shown || []).forEach(function (s) { hint[s[0]] = s[1] || true; });
      r.results.forEach(function (v, i) {
        var bin = t.evals[i].kind === "binary";
        var cls = v === null ? "ic-n" : bin ? "ic-" + v : "";
        var txt = v === null ? "·" : bin ? (v ? "✓" : "✗") : fmt(v);
        var word = v === null ? T("it_no_result") : bin ? (v ? T("it_right") : T("it_wrong")) : fmt(v);
        var tip = T("it_col", i + 1, t.evals[i].seq) + ": " + word;
        if (hint[i]) tip += "\n" + T("it_shown") + (hint[i] === true ? "" : " " + hint[i]);
        row.appendChild(el("td", { "class": "ic " + cls + (hint[i] ? " ic-h" : ""), title: tip }, txt));
      });
      if (t.paths) row.appendChild(el("td", {}, names[r.path]));
      body.appendChild(row);
    });
    tb.appendChild(body); host.appendChild(tb);
    $("items-note").textContent = T("items_shown", t.evals.length, t.evals_total, rows.length, itemsPath ? t.paths[itemsPath] : t.items_total, storeArg(), d.metric, d.split);
  }

  function scoreChart(d) {
    var host = $("score"); host.textContent = "";
    $("score-title").textContent = T("h_score", d.metric || T("no_metric"), d.split);
    var pts = (d.artifacts || []).filter(function (a) { return typeof a.mean === "number"; });
    if (!pts.length) { host.appendChild(el("p", { "class": "empty" }, T("no_evals"))); return; }
    var W = 900, H = 260, m = { l: 44, r: 12, t: 10, b: 28 };
    var lo = Infinity, hi = -Infinity;
    pts.forEach(function (p) { var a = p.ci ? p.ci[0] : p.mean, b = p.ci ? p.ci[1] : p.mean; lo = Math.min(lo, a); hi = Math.max(hi, b); });
    if (hi - lo < 1e-9) { lo -= 0.5; hi += 0.5; }
    var pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
    var n = pts.length;
    function X(i) { return m.l + (n === 1 ? (W - m.l - m.r) / 2 : i * (W - m.l - m.r) / (n - 1)); }
    function Y(v) { return m.t + (hi - v) * (H - m.t - m.b) / (hi - lo); }
    var s = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": $("score-title").textContent });
    var g = svg("g", { "class": "grid" });
    for (var k = 0; k <= 4; k++) {
      var v = lo + (hi - lo) * k / 4, y = Y(v);
      g.appendChild(svg("line", { x1: m.l, x2: W - m.r, y1: y, y2: y }));
      var tx = svg("text", { x: m.l - 6, y: y + 4, "text-anchor": "end" }); tx.textContent = v.toFixed(2); s.appendChild(tx);
    }
    s.appendChild(g);
    var xl = svg("text", { x: (W + m.l) / 2, y: H - 6, "text-anchor": "middle" }); xl.textContent = T("x_arrival"); s.appendChild(xl);
    var path = "";
    pts.forEach(function (p, i) { path += (i ? "L" : "M") + X(i).toFixed(1) + "," + Y(p.mean).toFixed(1); });
    s.appendChild(svg("path", { d: path, fill: "none", stroke: "var(--series-1)", "stroke-width": 2, "stroke-linejoin": "round" }));
    pts.forEach(function (p, i) {
      if (p.ci) s.appendChild(svg("line", { x1: X(i), x2: X(i), y1: Y(p.ci[0]), y2: Y(p.ci[1]), stroke: "var(--series-1)", "stroke-width": 1, opacity: 0.6 }));
      s.appendChild(svg("circle", { cx: X(i), cy: Y(p.mean), r: 4.5, fill: p.accepted ? "var(--series-1)" : "var(--surface-1)", stroke: "var(--series-1)", "stroke-width": 2 }));
    });
    var cross = svg("line", { y1: m.t, y2: H - m.b, stroke: "var(--axis)", "stroke-dasharray": "3 3", visibility: "hidden" });
    s.appendChild(cross);
    var hit = svg("rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, fill: "transparent" });
    hit.addEventListener("mousemove", function (e) {
      var r = s.getBoundingClientRect(), x = (e.clientX - r.left) * W / r.width;
      var i = n === 1 ? 0 : Math.max(0, Math.min(n - 1, Math.round((x - m.l) / ((W - m.l - m.r) / (n - 1)))));
      var p = pts[i];
      cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("visibility", "visible");
      showTip(e, [p.short + (p.label ? "  " + p.label : ""), T("tip_kind", p.kind) + (p.op ? ", " + T("tip_op", p.op) : ""),
        T("tip_mean", fmt(p.mean)) + (p.ci ? "  [" + fmt(p.ci[0]) + ", " + fmt(p.ci[1]) + "]" : "") + "  n=" + p.n,
        p.verdict ? T("tip_decision", verdictName(p.verdict)) + (interp && p.evidence ? " (" + T("evidence_i", p.evidence) + ")" : "") : T("tip_no_decision"),
        T("d_origin") + ": " + srcName(p.eval_src || "obs")]);
    });
    hit.addEventListener("mouseleave", function () { cross.setAttribute("visibility", "hidden"); hideTip(); });
    hit.addEventListener("click", function (e) {
      var r = s.getBoundingClientRect(), x = (e.clientX - r.left) * W / r.width;
      var p = pts[n === 1 ? 0 : Math.max(0, Math.min(n - 1, Math.round((x - m.l) / ((W - m.l - m.r) / (n - 1)))))];
      openTrace(ids(p.eval), p.short + " " + T("tip_mean", fmt(p.mean)));
    });
    hit.style.cursor = "pointer";
    s.appendChild(hit);
    host.appendChild(s);
  }

  function lineageLayout(d) {
    /* Nodes with _col/_row and edges. With decision families: one node per decision, one column per
       step, undecided bases in a first column. Without: one node per artifact, columns = depth. */
    var arts = d.artifacts || [], byHash = {}, cols = [], nodes = [], edges = [];
    arts.forEach(function (a) { byHash[a.hash] = a; });
    var decs = (d.decisions || []).filter(function (x) { return x.family; });
    var bySteps = decs.length > 0;
    if (bySteps) {
      var colOf = {}, last = {}, decided = {}, roots = { key: "", nodes: [] };
      cols.push(roots);
      (d.decisions || []).forEach(function (x) { decided[x.artifact] = true; });
      function rootFor(h) {
        if (!last["r" + h]) {
          var a = byHash[h] || {};
          var nd = { hash: h, short: a.short || h.slice(0, 17), label: a.label, op: a.op, mean: a.mean, root: true, ref: a.rec };
          last["r" + h] = nd; roots.nodes.push(nd); nodes.push(nd);
        }
        return last["r" + h];
      }
      decs.forEach(function (x, i) {
        if (colOf[x.family] === undefined) { colOf[x.family] = cols.length; cols.push({ key: x.family, nodes: [] }); }
        var a = byHash[x.artifact] || {};
        var nd = { hash: x.artifact, short: x.short, label: a.label, op: a.op, family: x.family, verdict: x.verdict,
          accepted: x.verdict === "accept", evidence: x.evidence, effect: x.effect, p: x.p, p_adj: x.p_adj, n: x.n, i: i, base: x.base, ref: x.id };
        cols[colOf[x.family]].nodes.push(nd); nodes.push(nd);
      });
      cols.slice(1).forEach(function (c) {
        c.nodes.forEach(function (nd) {
          if (!nd.accepted || !nd.base) return;
          edges.push([last["a" + nd.base] || rootFor(nd.base), nd]);
        });
        c.nodes.forEach(function (nd) { if (nd.accepted) last["a" + nd.hash] = nd; });
      });
      if (!roots.nodes.length) cols.shift();
    } else {
      var depth = {};
      arts.forEach(function (a) {
        var dd = 0;
        a.parents.forEach(function (p) { if (depth[p] !== undefined) dd = Math.max(dd, depth[p] + 1); });
        depth[a.hash] = dd;
        (cols[dd] = cols[dd] || { key: "", nodes: [] }).nodes.push(a); nodes.push(a);
      });
      arts.forEach(function (a) { a.parents.forEach(function (p) { if (byHash[p]) edges.push([byHash[p], a]); }); });
    }
    var maxRow = 0;
    cols.forEach(function (c, ci) {
      if (bySteps) c.nodes.sort(function (x, y) { return (y.accepted ? 1 : 0) - (x.accepted ? 1 : 0) || (x.i || 0) - (y.i || 0); });
      c.nodes.forEach(function (a, ri) { a._col = ci; a._row = ri; maxRow = Math.max(maxRow, ri); });
    });
    return { cols: cols, nodes: nodes, edges: edges, maxRow: maxRow, bySteps: bySteps };
  }

  function lineage(d) {
    var host = $("lineage"); host.textContent = "";
    if (!(d.artifacts || []).length) { host.appendChild(el("p", { "class": "empty" }, T("no_cands"))); return; }
    var L = lineageLayout(d), bySteps = L.bySteps, n = L.cols.length;
    var showLv = interp && !!d.interpretation;
    $("lineage-hint").textContent = T((bySteps ? "lin_hint_steps" : "lin_hint_depth") + (showLv ? "" : "_f"));
    var rh = 16, top = 14, bot = bySteps ? 24 : 8;
    var step = Math.max(16, Math.min(60, 850 / Math.max(1, n - 1)));
    var W = Math.max(900, 50 + (n - 1) * step), H = top + (L.maxRow + 1) * rh + bot;
    function X(a) { return 30 + a._col * step; }
    function Y(a) { return top + a._row * rh; }
    var s = svg("svg", { viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": T("h_lineage") });
    if (W > 900) s.style.minWidth = W + "px";
    L.edges.forEach(function (e) {
      var b = e[0], a = e[1], mx = (X(a) - X(b)) / 2;
      s.appendChild(svg("path", { d: "M" + X(b) + "," + Y(b) + " C" + (X(b) + mx) + "," + Y(b) + " " + (X(a) - mx) + "," + Y(a) + " " + X(a) + "," + Y(a), fill: "none", stroke: "var(--axis)", "stroke-width": 1.5 }));
    });
    L.nodes.forEach(function (a) {
      var c = svg("circle", { cx: X(a), cy: Y(a), r: 5.5, fill: showLv ? evColor(a.evidence) : verdictColor(a.verdict), stroke: a.accepted ? "var(--text-primary)" : "var(--surface-1)", "stroke-width": 2 });
      var lines = [a.short + (a.label ? "  " + a.label : "")];
      if (a.root) lines.push(T("tip_root"));
      else {
        lines.push((a.family ? T("tip_step", a.family) : T("tip_depth", a._col)) + (a.op ? ", " + T("tip_op", a.op) : ""));
        lines.push(a.verdict ? T("tip_decision", verdictName(a.verdict)) : T("tip_no_decision"));
        if (showLv) lines.push(T("evidence_i", a.evidence || T("none_short")));
        if (bySteps && typeof a.effect === "number") lines.push(T("tip_gain", fmt(a.effect), pfmt(a.p)) + (a.p_adj !== null && a.p_adj !== undefined ? "  " + T("tip_adj", pfmt(a.p_adj)) : "") + "  n=" + a.n);
        else if (typeof a.mean === "number") lines.push(T("tip_mean", fmt(a.mean)));
      }
      c.addEventListener("mousemove", function (e) { showTip(e, lines); });
      c.addEventListener("mouseleave", hideTip);
      if (a.ref || a.rec) { c.style.cursor = "pointer"; c.addEventListener("click", function () { openTrace(ids(a.ref || a.rec), a.short); }); }
      s.appendChild(c);
    });
    if (bySteps) {
      var k = 0;
      L.cols.forEach(function (c, ci) {
        if (!c.key) return;
        k += 1;
        if (k !== 1 && k % 5) return;
        var tx = svg("text", { x: 30 + ci * step, y: H - 6, "text-anchor": "middle" }); tx.textContent = String(k); s.appendChild(tx);
      });
      var ax = svg("text", { x: 2, y: H - 6 }); ax.textContent = T("axis_step"); s.appendChild(ax);
    }
    host.appendChild(s);
    if (showLv) legend(host, LEVELS.concat(["none"]), [T("ring")]);
    else legend(host, VERDICTS.concat(["none"]), [], { color: verdictColor, name: function (k) { return k === "none" ? T("tip_no_decision") : verdictName(k); } });
  }

  /* ---- process diagram: the stages of the loop and the recorded links between them ----
     The boxes and arrows come from the server (vrsi.dashboard.flow); nothing here decides which
     stages a run has or where they sit. Layout: "main" stages left to right in the given order, "side" stages in a
     row below, each under the stage it is linked to when that column is free. */
  var FLOW = { w: 170, h: 120, gap: 50, W: 1320, pad: 16, step: 22 };
  var shownFlow = null;
  function nloc(n) { return typeof n === "number" ? n.toLocaleString(lang) : String(n); }
  function clock(m) { return m && m.ts ? m.ts.slice(11, 19) : "–"; }
  function countList(o) { return Object.keys(o || {}).sort(function (a, b) { return o[b] - o[a] || (a < b ? -1 : 1); }).map(function (k) { return k + " " + nloc(o[k]); }); }
  function stageName(nd) { return nd.auto ? nd.key : T("flow_s_" + nd.key); }
  function tokLine(f) { return f.calls_tok ? T("flow_tok", kfmt(f.tok_in), kfmt(f.tok_out)) + (f.calls_tok < f.calls ? " (" + f.calls_tok + "/" + f.calls + ")" : "") : ""; }
  /* Short lines inside a box, from whichever facts the stage has; the tooltip carries everything. */
  function flowLines(nd) {
    var f = nd.facts, out = [];
    if (f.item_results !== undefined) out.push(T("flow_items", nloc(f.item_results)));
    if (f.accept !== undefined) VERDICTS.forEach(function (v) { out.push(verdictName(v) + " " + nloc(f[v])); });
    ["kinds", "splits", "outcomes"].forEach(function (g) { if (f[g]) out.push(countList(f[g]).slice(0, 3).join(" · ")); });
    if (f.calls && nd.unit !== "calls") out.push(T("flow_calls", nloc(f.calls)));
    else if (tokLine(f)) out.push(tokLine(f));
    if (nd.computed) out.push(T("tr_f_computed"));
    if (f.latest) out.push(T("flow_latest_art", f.latest.slice(0, 15)));
    if (nd.derived) out.push(T("flow_from_dec", nloc(nd.records)));
    return out.slice(0, 3);
  }
  function flowTip(nd) {
    var f = nd.facts, lines = [stageName(nd), nd.auto ? T("flow_d_auto", nd.key) : T("flow_d_" + nd.key)];
    if (!nd.records) return lines.concat([T(nd.unseen ? "flow_none_unseen" : nd.declared ? "flow_none_declared" : "flow_none_long")]);
    lines.push(BY_SRC.keys.filter(function (o) { return nd.src[o]; }).map(function (o) { return srcName(o) + " " + nloc(nd.src[o]); }).join(" · "));
    if (f.calls) lines.push(T("flow_calls", nloc(f.calls)) + (tokLine(f) ? " · " + tokLine(f) : ""));
    if (typeof f.usd === "number") lines.push(T("flow_usd", fmt(f.usd, 4)));
    if (typeof f.secs === "number") lines.push(T("flow_secs", fmt(f.secs, 1)));
    ["kinds", "splits", "by", "outcomes"].forEach(function (g) { if (f[g]) lines.push(countList(f[g]).join(" · ")); });
    lines.push(T("flow_first", clock(nd.first), nd.first.seq));
    lines.push(T("flow_last", clock(nd.last), nd.last.seq));
    return lines;
  }
  /* Positions of the boxes and paths of the arrows for any set of nodes and edges. */
  function flowLayout(f) {
    var L = FLOW, main = f.nodes.filter(function (n) { return n.lane === "main"; }), side = f.nodes.filter(function (n) { return n.lane !== "main"; });
    var cols = Math.max(main.length, side.length, 2);
    var gap = Math.max(L.gap, (L.W - 2 * L.pad - cols * L.w) / (cols - 1));
    var pos = {}, edges = [], over = 0, under = 0, cross = 0, taken = {};
    main.forEach(function (n, i) { pos[n.key] = { col: i, main: true }; });
    f.edges.forEach(function (e) {
      var a = pos[e.from], b = pos[e.to];
      if (a && b && b.col > a.col + 1) over += 1;
      if (a && b && b.col < a.col) under += 1;
      if (!a || !b) cross += 1;
    });
    var low = 0;
    side.forEach(function (n) {   /* under the main stage it is linked to, else the first free column */
      var want = 0;
      f.edges.forEach(function (e) {
        var other = e.from === n.key ? e.to : e.to === n.key ? e.from : null;
        if (other && pos[other] && pos[other].main) want = pos[other].col;
      });
      while (taken[want]) want = (want + 1) % cols;
      taken[want] = true; pos[n.key] = { col: want, main: false };
    });
    var top = 24 + L.step * over, laneY = top + L.h + 24, bottom = laneY + L.step * under + 14 * cross + 30;
    function X(k) { return L.pad + pos[k].col * (L.w + gap); }
    function Y(k) { return pos[k].main ? top : bottom; }
    var o = 0, u = 0, c = 0;
    f.edges.forEach(function (e) {
      var a = pos[e.from], b = pos[e.to], ax = X(e.from) + L.w / 2, bx = X(e.to) + L.w / 2, r;
      if (a.main && b.main && b.col === a.col + 1) {          /* next stage: straight */
        r = { d: "M" + (X(e.from) + L.w) + "," + (top + L.h / 2) + " H" + (X(e.to) - 6), tip: [X(e.to), top + L.h / 2, 1, 0], lx: X(e.from) + L.w + gap / 2, ly: top + L.h / 2 - 7 };
      } else if (a.main && b.main && b.col > a.col) {         /* skips stages: over the top */
        var oy = top - 24 - L.step * o; o += 1;
        r = { d: "M" + (ax + 30) + "," + top + " V" + oy + " H" + (bx - 30) + " V" + (top - 6), tip: [bx - 30, top, 0, 1], lx: (ax + bx) / 2, ly: oy - 6 };
      } else if (a.main && b.main) {                           /* back to an earlier stage: under the row */
        var uy = laneY + L.step * u, off = 24 * u; u += 1;
        r = { d: "M" + (ax + off) + "," + (top + L.h) + " V" + uy + " H" + (bx - off) + " V" + (top + L.h + 6), tip: [bx - off, top + L.h, 0, -1], lx: (ax + bx) / 2, ly: uy - 6 };
      } else if (!a.main && !b.main) {                         /* two side stages: under the lower row */
        var by = bottom + L.h + 18 + 20 * low; low += 1;
        r = { d: "M" + ax + "," + (bottom + L.h) + " V" + by + " H" + bx + " V" + (bottom + L.h + 6), tip: [bx, bottom + L.h, 0, -1], lx: (ax + bx) / 2, ly: by - 5 };
      } else {                                                 /* between the rows: each arrow has its own level and its own
                                                                  place on the main box; the label sits by the side box */
        var up = !a.main, mx = (up ? bx : ax) - 60 + 20 * c, sideX = up ? ax : bx, midY = bottom - 26 - 14 * c; c += 1;
        r = up ? { d: "M" + sideX + "," + bottom + " V" + midY + " H" + mx + " V" + (top + L.h + 6), tip: [mx, top + L.h, 0, -1] }
          : { d: "M" + mx + "," + (top + L.h) + " V" + midY + " H" + sideX + " V" + (bottom - 6), tip: [sideX, bottom, 0, 1] };
        r.lx = sideX + 8; r.ly = bottom - 9; r.anchor = "start";
      }
      r.e = e; edges.push(r);
    });
    return { X: X, Y: Y, edges: edges, width: 2 * L.pad + cols * L.w + (cols - 1) * gap, height: (side.length ? bottom + L.h + (low ? 18 + 20 * low : 0) : laneY + L.step * under) + 8 };
  }
  function flowCard(f) {
    var host = $("flow"); host.textContent = "";
    $("flow-card").hidden = !(f && f.run);
    if (!f || !f.run) { shownFlow = null; return; }
    shownFlow = f;
    var L = FLOW, P = flowLayout(f), by = {};
    f.nodes.forEach(function (nd) { by[nd.key] = nd; });
    var s = svg("svg", { viewBox: "0 0 " + P.width + " " + P.height, role: "group", "aria-label": T("h_flow") });
    s.style.minWidth = Math.round(P.width * 0.73) + "px";
    /* arrow head at (x, y) pointing along (ux, uy); drawn as a shape: an SVG marker needs a URL reference, which the offline report does not use */
    function head(x, y, ux, uy) { return svg("path", { "class": "flow-head", d: "M" + x + "," + y + " l" + (-9 * ux - 4.5 * uy) + "," + (-9 * uy - 4.5 * ux) + " l" + (9 * uy) + "," + (9 * ux) + " z" }); }
    P.edges.forEach(function (r) {
      var e = r.e, g = svg("g", { "class": "flow-edge" + (e.n ? "" : " none") });
      g.appendChild(svg("path", { d: r.d })); g.appendChild(head.apply(null, r.tip));
      var tx = svg("text", { x: r.lx, y: r.ly, "text-anchor": r.anchor || "middle" }); tx.textContent = e.of ? nloc(e.n) + " / " + nloc(e.of) : "–"; g.appendChild(tx);
      g.appendChild(svg("path", { d: r.d, "class": "flow-hit" }));
      g.addEventListener("mousemove", function (ev) { showTip(ev, [stageName(by[e.from]) + " → " + stageName(by[e.to]), T("flow_e_" + e.key, nloc(e.n), nloc(e.of))]); });
      g.addEventListener("mouseleave", hideTip);
      s.appendChild(g);
    });
    f.nodes.forEach(function (nd) {
      var x = P.X(nd.key), y = P.Y(nd.key), name = stageName(nd), unit = T("flow_u_" + nd.unit);
      var g = svg("g", { "class": "flow-node" + (nd.records ? "" : nd.unseen ? " none unseen" : " none") + (f.latest === nd.key ? " latest" : "") });
      g.appendChild(svg("rect", { x: x, y: y, width: L.w, height: L.h, rx: 8 }));
      function text(cls, dy, str) { var t = svg("text", { x: x + 10, y: y + dy, "class": cls }); t.textContent = str; g.appendChild(t); return t; }
      text("flow-title", 20, name);
      /* origin, when some of the stage's records were not observed live */
      var other = ["inf", "imp"].filter(function (o) { return nd.src[o]; }).map(srcName).join(" + ");
      if (other) { var o = text("flow-src", 20, other); o.setAttribute("x", x + L.w - 8); o.setAttribute("text-anchor", "end"); }
      if (nd.records) {
        var num = text("flow-num", 46, nloc(nd.main));
        var us = svg("tspan", { "class": "flow-unit", dx: 6 }); us.textContent = unit; num.appendChild(us);
        flowLines(nd).forEach(function (ln, i) { text("flow-fact", 64 + 14 * i, ln); });
        text("flow-fact", 110, clock(nd.last) + " · " + T("tr_seq", nd.last.seq));
        g.setAttribute("tabindex", "0"); g.setAttribute("role", "button"); g.setAttribute("aria-label", name + " " + nloc(nd.main) + " " + unit);
        var open = function () { openTrace(nd.recent, name + " · " + T("flow_latest_n", nd.recent.length, nloc(nd.records))); };
        g.addEventListener("click", open);
        g.addEventListener("keydown", function (ev) { if (ev.key === "Enter") open(); });
      } else text("flow-fact", 46, T(nd.unseen ? "flow_unseen" : "flow_none"));
      g.addEventListener("mousemove", function (ev) { showTip(ev, flowTip(nd)); });
      g.addEventListener("mouseleave", hideTip);
      s.appendChild(g);
    });
    host.appendChild(s);
    /* a line longer than its box (long words in some languages) is squeezed to fit, never cut */
    Array.prototype.forEach.call(s.querySelectorAll(".flow-node text"), function (t) {
      if (t.getAttribute("text-anchor") !== "end" && t.getComputedTextLength() > L.w - 18) { t.setAttribute("textLength", L.w - 18); t.setAttribute("lengthAdjust", "spacingAndGlyphs"); }
    });
    var un = countList(f.unplaced);
    $("flow-unplaced").textContent = un.length ? T("flow_unplaced", un.join(", ")) : "";
    function names(keys) { return keys.map(function (k) { return T("flow_s_" + k); }).join(", "); }
    var ad = f.adapters;   /* what the run's adapters declared they report; null without a declaration */
    $("flow-adapters").textContent = ad ? T("flow_adapters", ad.names.join(", "), ad.observes.join(", ")) : "";
    $("flow-unseen").textContent = f.unseen.length ? T("flow_unseen_list", names(f.unseen)) : "";
    $("flow-key-unseen").hidden = !ad;
    $("flow-absent").textContent = f.absent.length ? T("flow_absent", names(f.absent)) : "";
    flowStale();
  }
  /* The diagram follows the log by itself; the tables below do not, so say when they differ. */
  function flowStale() {
    var stale = !embedded && shownFlow && lastSummary && shownFlow.snapshot !== lastSummary.snapshot;
    $("flow-stale").hidden = !stale;
    $("flow-live").hidden = !!embedded;
    if (stale) $("flow-stale-text").textContent = T("flow_stale", shownFlow.snapshot, lastSummary.snapshot);
  }
  /* Reads the diagrams again and draws them when the log has grown, or in any case with now === true. */
  function pollFlow(now) {
    if (document.hidden || !state.run) return;
    var at = replay;
    fetch("/api/v1/flow?run=" + encodeURIComponent(state.run) + "&lang=" + encodeURIComponent(lang) + (at === null ? "" : "&upto=" + at), { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (f) {
        if (f.run !== state.run || at !== replay) return;   /* an answer to an older question */
        if (now === true || !shownFlow || f.snapshot !== shownFlow.snapshot) { tplCard(f.template, f.machine); flowCard(f); }
      })
      .catch(function () { /* the next event tries again; the page keeps what it shows */ });
  }

  /* ---- state machine of the run ----
     Everything shown comes from the server. The states and the counted moves between them are read from the log
     (vrsi.dashboard.machine). With the run's template (vrsi.dashboard.diagram) the boxes, their positions and their
     numbers are the template's, and every arrow says whether the template draws it; without one the boxes are the
     stages that have records, in the order they first appeared. */
  var TPL = { w: 190, h: 104, gx: 60, gy: 84, pad: 16, cols: 6 };
  var tplIcons = null;   /* icon images arrive with the summary; the refresh of the diagrams carries numbers only */
  var replay = null;     /* how many of the run's records the card shows while looking back; null: it follows the log */
  function tplNumber(v) { return v === null ? "–" : nloc(Number(v.toPrecision(6))); }
  /* a box for a state the template has no stage for, or for any state of a run without a template */
  function smNode(s, x, y) {
    var k = "flow_s_" + s.key;
    return { stage: s.key, label: s.outside || T(k) === k ? s.key : T(k), x: x, y: y, records: s.visits, recent: s.recent, tiles: [], outside: s.outside, reach: null, expected: "" };
  }
  /* Marks on the state machine. Two kinds, kept apart: what the records say (verdicts, outcomes other than ok, moves the
     template does not draw, the age of the latest record) and the rules the author of the template wrote in [alerts].
     A rule that holds colours its stage or arrow in the level its author chose; vRSI has no rule of its own. */
  var LEVELS_OF_RULE = ["info", "warn", "alarm"], OPS = { lt: "<", le: "≤", gt: ">", ge: "≥", eq: "=", ne: "≠" };
  function levelColor(l) { return l === "alarm" ? "var(--bad)" : l === "warn" ? "var(--warn)" : "var(--series-1)"; }
  function outcomeColor(o) { return o === "error" ? "var(--bad)" : "var(--warn)"; }
  /* the highest level among the rules that hold, or null */
  function topLevel(rules) { var top = -1; rules.forEach(function (r) { top = Math.max(top, LEVELS_OF_RULE.indexOf(r.level)); }); return top < 0 ? null : LEVELS_OF_RULE[top]; }
  function hms(secs) { var s = Math.floor(secs), h = Math.floor(s / 3600), mi = Math.floor(s % 3600 / 60), ss = s % 60; return h + ":" + (mi < 10 ? "0" : "") + mi + ":" + (ss < 10 ? "0" : "") + ss; }
  function ruleWhat(r, name) {
    if (r.on === "move") return name(r.from) + " → " + name(r.to) + ": " + T("sm_r_move");
    if (r.on === "quiet") return (r.stage ? name(r.stage) + ": " : "") + T("sm_r_quiet");
    if (r.on === "streak") return name(r.stage) + ": " + T("sm_r_streak", r.field, r.is);
    return name(r.stage) + ": " + r.metric + (r.field ? "(" + r.field + ")" : "");
  }
  function smRules(m, name) {
    var host = $("sm-rules"); host.textContent = "";
    $("sm-rules-head").hidden = !m.alerts.length;
    m.alerts.forEach(function (r) {
      var li = el("li", { "class": r.holds ? "holds" : "" }), dot = el("i", { "class": "sm-dot" });
      if (r.holds) dot.style.background = levelColor(r.level);
      li.appendChild(dot);
      var seen = r.observed === null ? "–" : r.on === "quiet" ? hms(r.observed) : tplNumber(r.observed);
      var body = r.text + " — " + ruleWhat(r, name) + " " + seen + " " + OPS[r.op] + " " + (r.on === "quiet" ? hms(r.value) : tplNumber(r.value)) + " · " + T(r.holds === null ? "sm_r_unknown" : r.holds ? "sm_r_holds" : "sm_r_not") + (r.holds ? " (" + T("sm_lv_" + r.level) + ")" : "");
      li.appendChild(r.recent.length ? tr(body, r.recent).node : document.createTextNode(body));
      host.appendChild(li);
    });
  }
  function smFacts(m) {
    var host = $("sm-facts"); host.textContent = "";
    var v = lastSummary && lastSummary.verify;
    if (v && !v.ok) host.appendChild(el("span", { "class": "sm-bad" }, T("chain_bad", v.errors[0] || "") + " "));
    if (m.cursor && m.age_secs !== null) host.appendChild(document.createTextNode(T("sm_age", clock(m.cursor), hms(m.age_secs))));
  }
  function tplCard(t, m) {
    var host = $("tpl"); host.textContent = "";
    $("tpl-card").hidden = !m;
    if (!m) return;
    var found = !!(t && t.found), id = t ? t.template + ":" + t.hash : "";
    if (t && t.icons) tplIcons = { id: id, images: t.icons.images, problems: t.icons.problems };
    var ic = t && tplIcons && tplIcons.id === id ? tplIcons : { images: {}, problems: [] };
    $("tpl-line").textContent = found ? T("tpl_line", t.name, t.template, t.hash.slice(0, 12)) + (t.status ? " · " + t.status : "")
      : t ? T("tpl_missing", t.template, t.hash.slice(0, 12)) + " " + T("sm_by_records") : T("sm_by_records");
    $("tpl-hint").textContent = T(found ? "tpl_hint" : "sm_hint_records");
    $("tpl-icons").textContent = ic.problems.map(function (p) { return T("tpl_icon_problem", p.icon, p.problem); }).join(" ");
    Array.prototype.forEach.call(document.querySelectorAll(".sm-key-tpl"), function (e) { e.hidden = !found; });
    smControls(m);
    smFacts(m);
    var held = m.alerts.filter(function (r) { return r.holds; });
    var L = TPL, by = {}, st = {}, nodes, minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    m.states.forEach(function (s) { st[s.key] = s; });
    if (found) {
      nodes = t.nodes.slice();
      nodes.forEach(function (nd) { minX = Math.min(minX, nd.x); maxY = Math.max(maxY, nd.y); });
      m.states.filter(function (s) { return s.outside; }).forEach(function (s, i) { nodes.push(smNode(s, minX + i % L.cols, maxY + 1 + Math.floor(i / L.cols))); });
    } else nodes = m.states.map(function (s, i) { return smNode(s, i % L.cols, Math.floor(i / L.cols)); });
    smRules(m, function (key) { var nd = nodes.filter(function (n) { return n.stage === key; })[0]; return nd ? nd.label : key; });
    if (!nodes.length) { host.appendChild(el("p", { "class": "empty" }, T("sm_empty"))); return; }
    minX = Infinity; maxY = -Infinity;
    nodes.forEach(function (nd) { by[nd.stage] = nd; minX = Math.min(minX, nd.x); minY = Math.min(minY, nd.y); maxX = Math.max(maxX, nd.x); maxY = Math.max(maxY, nd.y); });
    var tplEdge = {};
    if (found) t.edges.forEach(function (e) { tplEdge[e.from + "\n" + e.to] = e; });
    /* How each arrow runs: straight to the next box of its row, or along a level of its own in the space under a row.
       The space under a row grows with the number of arrows that run through it. */
    var levels = {};
    var routes = m.transitions.map(function (e) {
      var a = by[e.from], b = by[e.to], row = Math.min(a.y, b.y);
      var between = nodes.some(function (n) { return n !== a && n !== b && n.y === a.y && n.x > Math.min(a.x, b.x) && n.x < Math.max(a.x, b.x); });
      if (a.y === b.y && b.x > a.x && !between) return { e: e, a: a, b: b, straight: true };
      var k = levels[row] || 0; levels[row] = k + 1;
      return { e: e, a: a, b: b, k: k };
    });
    function room(row) { return levels[row] ? Math.max(L.gy, 46 + 12 * levels[row]) : L.gy; }
    var rows = nodes.map(function (n) { return n.y; }).filter(function (y, i, all) { return all.indexOf(y) === i; }).sort(function (p, q) { return p - q; });
    var rowY = {};
    rows.forEach(function (y, i) { rowY[y] = i ? rowY[rows[i - 1]] + (L.h + room(rows[i - 1])) * (y - rows[i - 1]) : L.pad; });
    function X(nd) { return L.pad + (nd.x - minX) * (L.w + L.gx); }
    function Y(nd) { return rowY[nd.y]; }
    var width = 2 * L.pad + (maxX - minX) * (L.w + L.gx) + L.w, height = rowY[maxY] + L.h + (levels[maxY] ? 16 + 12 * levels[maxY] : 0) + L.pad;
    var s = svg("svg", { viewBox: "0 0 " + width + " " + height, role: "group", "aria-label": T("h_tpl") });
    s.style.minWidth = Math.round(width * 0.73) + "px";
    s.style.maxWidth = Math.round(width * 1.15) + "px";
    /* arrow head at (x, y) pointing along the unit vector (ux, uy); a shape, since the offline report uses no URL reference */
    function head(x, y, ux, uy) { return svg("path", { "class": "flow-head", d: "M" + x + "," + y + " L" + (x - 9 * ux - 4.5 * uy) + "," + (y - 9 * uy + 4.5 * ux) + " L" + (x - 9 * ux + 4.5 * uy) + "," + (y - 9 * uy - 4.5 * ux) + " z" }); }
    routes.forEach(function (r) {
      var e = r.e, a = r.a, b = r.b, ax = X(a) + L.w / 2, ay = Y(a) + L.h / 2, bx = X(b) + L.w / 2, d, tip, lx, ly;
      if (r.straight) {
        d = "M" + (X(a) + L.w) + "," + ay + " H" + (X(b) - 7); tip = [X(b), ay, 1, 0]; lx = (X(a) + L.w + X(b)) / 2; ly = ay - 7;
      } else {
        var upper = a.y <= b.y ? a : b, level = Y(upper) + L.h + 16 + 12 * r.k, off = 26 + 22 * (r.k % 4), sx, ex, y0, yEnd, dir;
        if (a.y === b.y) {   /* same row (back, past other boxes, or the box itself): out of the bottom, along the level, in from below */
          var left = b.x < a.x || a === b;
          sx = ax + (left ? -off : off); ex = bx + (left ? off : -off); y0 = Y(a) + L.h; yEnd = Y(b) + L.h; dir = -1;
        } else {             /* another row: into the space under the upper row, across, and in */
          var down = b.y > a.y, shift = ax === bx ? 0 : (r.k % 2 ? -1 : 1) * 18 * Math.ceil((r.k % 8 + 1) / 2);
          sx = ax + shift; ex = bx - shift; y0 = down ? Y(a) + L.h : Y(a); yEnd = down ? Y(b) : Y(b) + L.h; dir = down ? 1 : -1;
        }
        d = "M" + sx + "," + y0 + " V" + level + " H" + ex + " V" + (yEnd - 7 * dir); tip = [ex, yEnd, 0, dir]; lx = (sx + ex) / 2; ly = level - 4;
      }
      var drawn = tplEdge[e.from + "\n" + e.to], extra = e.defined === false;
      var rules = held.filter(function (r) { return r.on === "move" && r.from === e.from && r.to === e.to; }), level = topLevel(rules);
      var g = svg("g", { "class": "flow-edge" + (e.n ? extra ? " extra" : " seen" : " none") + (level ? " ruled" : "") });
      var line = svg("path", { d: d }), arrow = head.apply(null, tip);
      if (level) { line.style.stroke = levelColor(level); arrow.style.fill = levelColor(level); }
      g.appendChild(line); g.appendChild(arrow);
      var tx = svg("text", { x: lx, y: ly, "text-anchor": "middle" });
      tx.textContent = (level ? "⚑ " : "") + (e.n ? "×" + nloc(e.n) : "0") + (extra ? " · " + T("sm_extra") : ""); g.appendChild(tx);
      if (level) tx.style.fill = levelColor(level);
      g.appendChild(svg("path", { d: d, "class": "flow-hit" }));
      var lines = [a.label + " → " + b.label, T(e.n ? "sm_moved" : "sm_never", nloc(e.n))];
      if (e.defined !== null) lines.push(T(e.defined ? "sm_in_tpl" : "sm_not_in_tpl") + (drawn ? " (" + T("tpl_k_" + drawn.kind) + (drawn.label ? ": " + drawn.label : "") + ")" : ""));
      if (e.n) { lines.push(T("flow_first", clock(e.first), e.first.seq)); lines.push(T("flow_last", clock(e.last), e.last.seq)); }
      rules.forEach(function (r) { lines.push(T("sm_r_tip", r.text, T("sm_lv_" + r.level))); });
      g.addEventListener("mousemove", function (ev) { showTip(ev, lines); });
      g.addEventListener("mouseleave", hideTip);
      if (e.n) {
        g.setAttribute("tabindex", "0"); g.setAttribute("role", "button"); g.setAttribute("aria-label", lines[0] + " " + lines[1]);
        var open = function () { openTrace(e.recent, lines[0] + " · " + T("flow_latest_n", e.recent.length, nloc(e.n))); };
        g.addEventListener("click", open);
        g.addEventListener("keydown", function (ev) { if (ev.key === "Enter") open(); });
      }
      s.appendChild(g);
    });
    nodes.forEach(function (nd) {
      var x = X(nd), y = Y(nd), unseen = nd.reach === "unseen", state = st[nd.stage] || { visits: 0, entries: 0 }, now = m.current === nd.stage;
      var rules = held.filter(function (r) { return r.on !== "move" && r.stage === nd.stage; }), level = topLevel(rules);
      var g = svg("g", { "class": "flow-node" + (nd.records ? "" : unseen ? " none unseen" : " none") + (nd.outside ? " outside" : "") + (now ? " latest" : "") });
      g.appendChild(svg("rect", { x: x, y: y, width: L.w, height: L.h, rx: 8 }));
      if (level) { var bar = svg("path", { "class": "sm-bar", d: "M" + (x + 3) + "," + (y + 8) + " V" + (y + L.h - 8) }); bar.style.stroke = levelColor(level); g.appendChild(bar); }
      var img = found && !nd.outside ? ic.images[nd.icon] || ic.images.stage : null;
      if (img) g.appendChild(svg("image", { x: x + 10, y: y + 8, width: 20, height: 20, href: img }));
      function text(cls, dx, dy, str) { var tx = svg("text", { x: x + dx, y: y + dy, "class": cls }); tx.textContent = str; g.appendChild(tx); return tx; }
      text("flow-title", img ? 36 : 10, 23, nd.label);
      if (now) { var mark = text("flow-now", L.w - 8, 23, T("sm_now")); mark.setAttribute("text-anchor", "end"); }
      var facts = [], unit = T("tpl_records");
      nd.tiles.forEach(function (tile) {
        if (tile.metric === "count") { if (tile.unit) unit = tile.unit; return; }
        facts.push((tile.unit || tile.metric + "(" + tile.field + ")") + ": " + tplNumber(tile.value));
      });
      var tipLines = [nd.label];
      if (nd.record_type) tipLines.push(T("tpl_holds", nd.record_type + (nd.where ? " [" + nd.where + "]" : "")));
      if (nd.outside) tipLines.push(T("sm_outside"));
      if (m.start === nd.stage) tipLines.push(T("sm_start"));
      if (nd.records) {
        var num = text("flow-num", 10, 52, nloc(nd.records));
        var us = svg("tspan", { "class": "flow-unit", dx: 6 }); us.textContent = unit; num.appendChild(us);
        /* a line of facts is a list of [text, colour] parts; the verdicts and the outcomes other than ok are coloured */
        var said = [];
        VERDICTS.forEach(function (v) { if ((state.verdicts || {})[v]) said.push([verdictName(v) + " " + nloc(state.verdicts[v]), verdictColor(v)]); });
        Object.keys(state.outcomes || {}).sort().forEach(function (o) { said.push([o + " " + nloc(state.outcomes[o]), outcomeColor(o)]); });
        facts = [[[T("sm_entries", nloc(state.entries)) + (nd.outside ? " · " + T("sm_extra") : ""), ""]]].concat(said.length ? [said] : [], facts.map(function (ln) { return [[ln, ""]]; }));
        facts.slice(0, 3).forEach(function (parts, i) {
          var ln = text("flow-fact", 10, 70 + 14 * i, "");
          parts.forEach(function (part, j) { var sp = svg("tspan", {}); sp.textContent = (j ? " · " : "") + part[0]; if (part[1]) { sp.style.fill = part[1]; sp.style.fontWeight = "600"; } ln.appendChild(sp); });
        });
        if (level) { var flag = text("sm-flag", L.w - 10, 52, "⚑"); flag.setAttribute("text-anchor", "end"); flag.style.fill = levelColor(level); }
        nd.tiles.forEach(function (tile) { if (tile.metric !== "count") tipLines.push(T("tpl_of", (tile.unit || tile.metric + "(" + tile.field + ")") + ": " + tplNumber(tile.value), nloc(tile.of))); });
        tipLines.push(T("sm_visits", nloc(state.visits), nloc(state.entries), nloc(state.visits - state.entries)));
        rules.forEach(function (r) { tipLines.push(T("sm_r_tip", r.text, T("sm_lv_" + r.level))); });
        if (state.first) { tipLines.push(T("flow_first", clock(state.first), state.first.seq)); tipLines.push(T("flow_last", clock(state.last), state.last.seq)); }
        g.setAttribute("tabindex", "0"); g.setAttribute("role", "button"); g.setAttribute("aria-label", nd.label + " " + nloc(nd.records) + " " + unit + (now ? " · " + T("sm_now") : ""));
        var open = function () { openTrace(nd.recent, nd.label + " · " + T("flow_latest_n", nd.recent.length, nloc(nd.records))); };
        g.addEventListener("click", open);
        g.addEventListener("keydown", function (ev) { if (ev.key === "Enter") open(); });
      } else {
        text("flow-fact", 10, 50, T(unseen ? "flow_unseen" : "flow_none") + (nd.expected === "optional" ? " · " + T("tpl_optional") : ""));
        tipLines.push(T(unseen ? "flow_none_unseen" : nd.reach === "declared" ? "flow_none_declared" : "flow_none_long"));
      }
      g.addEventListener("mousemove", function (ev) { showTip(ev, tipLines); });
      g.addEventListener("mouseleave", hideTip);
      s.appendChild(g);
    });
    host.appendChild(s);
    /* a line longer than its box is squeezed to fit, never cut */
    Array.prototype.forEach.call(s.querySelectorAll(".flow-node text"), function (tx) {
      var cls = tx.getAttribute("class"), room = L.w - (cls === "flow-title" ? 44 + (tx.parentNode.querySelector(".flow-now") ? 44 : 0) : 18);
      if (cls !== "flow-now" && cls !== "sm-flag" && tx.getComputedTextLength() > room) { tx.setAttribute("textLength", room); tx.setAttribute("lengthAdjust", "spacingAndGlyphs"); }
    });
  }
  /* Looking back: the card as it stood after the first n records of the run. The log names no rounds, so the
     steps are records. The offline report holds one moment only and has no such control. */
  function smControls(m) {
    $("sm-replay").hidden = !!embedded || !m.total;
    $("sm-pos").max = m.total; $("sm-pos").value = m.at;
    $("sm-prev").disabled = m.at < 1; $("sm-next").disabled = m.at >= m.total; $("sm-live").disabled = replay === null;
    $("sm-at").textContent = T(replay === null ? "sm_at_live" : "sm_at", nloc(m.at), nloc(m.total)) + (m.cursor ? " · " + clock(m.cursor) + " · " + T("tr_seq", m.cursor.seq) : "");
  }
  function smGo(n) {
    var total = +$("sm-pos").max;
    replay = n >= total ? null : Math.max(0, n);
    pollFlow(true);
  }

  function table(host, headers, rows) {
    host.textContent = "";
    if (!rows.length) { host.appendChild(el("p", { "class": "empty" }, T("nothing"))); return; }
    var t = el("table"), tr = el("tr");
    headers.forEach(function (h) { tr.appendChild(el("th", { scope: "col" }, h)); });
    var th = el("thead"); th.appendChild(tr); t.appendChild(th);
    var tb = el("tbody");
    rows.forEach(function (r) {
      var row = el("tr");
      r.forEach(function (c) {
        var td;
        if (c && typeof c === "object" && c.node) { td = el("td", { "class": c.num ? "num" : "" }); td.appendChild(c.node); }
        else td = el("td", { "class": typeof c === "number" ? "num" : "" }, c);
        row.appendChild(td);
      });
      tb.appendChild(row);
    });
    t.appendChild(tb); host.appendChild(t);
  }

  function decisions(d) {
    var showLv = interp && !!d.interpretation;
    var seen = {};
    (d.decisions || []).forEach(function (x) { Object.keys(x.by_split || {}).forEach(function (sp) { seen[sp] = true; }); });
    var splits = (d.splits || []).filter(function (sp) { return seen[sp]; });
    var warn = [];
    var rows = (d.decisions || []).slice().reverse().map(function (x) {
      var v = el("span", { "class": "verdict-" + x.verdict }, verdictName(x.verdict));
      var open = el("button", { type: "button", "class": "tr", title: T("tr_open") }, x.short);
      open.addEventListener("click", function () { openTrace(ids(x.id), verdictName(x.verdict) + " " + x.short); });
      var r = [x.ts.slice(0, 19).replace("T", " "), { node: v }, { node: open }, x.base_short || "–"];
      var origin = {}; origin[x.src || "obs"] = true;
      splits.forEach(function (sp) {
        var f = (x.by_split || {})[sp];
        if (f) (f.src || []).forEach(function (o) { origin[o] = true; });
        var from = f ? ids(sp === x.split ? x.stats : null, f.evals) : [], w = x.short + " " + sp + " ";
        if (f && f.evaluator_differs) warn.push(T("evw_dec", x.short, sp, f.evaluators[0], f.evaluators[1]));
        r = r.concat(f ? [tr(signed(f.effect) + (f.evaluator_differs ? EVW : ""), from, w + T("cmp_change")), tr(f.gained + " / " + f.lost, from, w + T("cmp_gained") + " / " + T("cmp_lost")), tr(pfmt(f.p), from, w + "p"), tr(f.n, from, w + "n")] : ["–", "–", "–", "–"]);
      });
      r = r.concat([x.p_adj === undefined || x.p_adj === null ? "–" : tr(pfmt(x.p_adj), [x.id], x.short + " " + T("d_padj")), x.family_size ? tr(x.family_size, [x.id], x.short + " " + T("d_famsize")) : "–",
        x.log_e === undefined || x.log_e === null ? "–" : tr(fmt(x.log_e, 2), [x.stats], x.short + " log e"), x.family || "–", x.gate || x.by,
        srcTags(["obs", "inf", "imp"].filter(function (o) { return origin[o]; })), x.reason || ""]);
      if (showLv) r = r.concat([{ node: el("span", { "class": "lvl" }, x.evidence || "–") }, (x.why_not_next || [])[0] || ""]);
      return r;
    });
    var head = [T("d_time"), T("d_verdict"), T("d_candidate"), T("d_base")];
    splits.forEach(function (sp) { head = head.concat([T("c_change", sp), T("d_gl", sp), sp + " p", sp + " n"]); });
    head = head.concat([T("d_padj"), T("d_famsize"), "log e", T("axis_step"), T("d_gate"), T("d_origin"), T("d_reason")]);
    if (showLv) head = head.concat([T("d_evidence_i"), T("d_next_i")]);
    $("decisions-hint").textContent = T("hint_decisions");
    evWarn("decisions-evwarn", warn);
    table($("decisions"), head, rows);
  }

  /* Loss curve of one training as a small line: logged values only, no smoothing. */
  function sparkline(points, label) {
    if (points.length < 2) return "–";
    var W = 120, H = 28, lo = Infinity, hi = -Infinity, x0 = points[0][0], x1 = points[points.length - 1][0];
    points.forEach(function (p) { lo = Math.min(lo, p[1]); hi = Math.max(hi, p[1]); });
    if (hi - lo < 1e-12) { lo -= 0.5; hi += 0.5; }
    var s = svg("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, role: "img", "aria-label": label, "class": "spark" });
    s.appendChild(svg("polyline", { fill: "none", stroke: "var(--series-1)", "stroke-width": 1.5, points: points.map(function (p) {
      return (2 + (x1 === x0 ? 0 : (p[0] - x0) / (x1 - x0)) * (W - 4)).toFixed(1) + "," + (2 + (hi - p[1]) / (hi - lo) * (H - 4)).toFixed(1);
    }).join(" ") }));
    return { node: s };
  }

  /* Trainings of the run (full fine-tuning, LoRA, QLoRA): what the trainer reported, nothing derived. */
  function training(d) {
    var list = d.training || [];
    $("train-card").hidden = !list.length;
    if (!list.length) return;
    table($("training"), [T("tn_base"), T("tn_adapter"), T("tn_quant"), T("tn_params"), T("tn_examples"), T("tn_steps"), T("tn_loss"), T("tn_curve"), T("tn_end"), T("tn_output"), T("d_origin")],
      list.map(function (t) {
        var p = t.peft, q = t.quant, e = t.end, w = (t.label || t.base_model || T("h_training")) + " ";
        var adapter = p ? p.type + (p.r !== undefined ? " r=" + p.r : "") + (p.alpha !== undefined ? " α=" + p.alpha : "") + (p.targets ? " [" + p.targets.join(", ") + "]" : "") : "–";
        var quant = q ? T("tn_bits", q.bits) + (q.type ? " " + q.type : "") : "–";
        var loss = t.loss_first ? { node: (function () {
          var span = el("span"), a = tr(num6(t.loss_first.value), [t.loss_first.id], w + T("tn_loss")), b = tr(num6(t.loss_last.value), [t.loss_last.id], w + T("tn_loss"));
          span.appendChild(a.node); span.appendChild(document.createTextNode(" → ")); span.appendChild(b.node);
          if (t.nonfinite) span.appendChild(el("span", { "class": "meta" }, " " + T("tn_nonfinite", t.nonfinite)));
          return span;
        })() } : (t.nonfinite ? T("tn_nonfinite", t.nonfinite) : "–");
        var end = !e ? T("end_none") : tr(e.outcome === "ok" ? T("end_ok") : T("end_error", e.error || "–"), [e.id], w + T("tn_end"));
        return [tr(t.base_model || "–", [t.id], w + T("tn_base")), tr(adapter, [t.id], w + T("tn_adapter")), tr(quant, [t.id], w + T("tn_quant")),
          t.params ? tr(t.params.trainable.toLocaleString(lang) + " / " + t.params.total.toLocaleString(lang), [t.id], w + T("tn_params")) : "–",
          t.data && t.data.n !== undefined ? tr(t.data.n.toLocaleString(lang), [t.id], w + T("tn_examples")) : "–",
          (e && e.steps !== undefined ? e.steps : "–") + " / " + dash(t.steps),
          loss, sparkline(t.loss || [], w + T("tn_curve")), end,
          (t.outputs || []).map(function (o) { return o.short; }).join(", ") || "–", srcTags([t.src])];
      }));
  }

  /* Tool calls of the run per tool: counts, time and sizes. Inputs and results are not stored. */
  function tools(d) {
    var t = d.tools || { calls: 0, by_tool: [] };
    $("tools-card").hidden = !t.calls;
    if (!t.calls) return;
    $("tools-hint").textContent = T("tools_hint", t.calls.toLocaleString(lang), t.sessions.toLocaleString(lang)) +
      (t.from_code ? " " + T("tools_code_hint", t.from_code.toLocaleString(lang)) : "");
    table($("tools"), [T("tl_harness"), T("tl_server"), T("tl_tool"), T("tl_calls"), T("tl_ok"), T("tl_error"), T("tl_denied"), T("tl_code"), T("tl_time"), T("tl_in"), T("tl_out")],
      t.by_tool.map(function (r) {
        return [r.harness, r.server || "–", { node: tr(r.tool, [r.first], T("tl_tool")).node }, r.calls, r.ok, r.error, r.denied, r.code,
          r.timed ? (r.latency_ms / 1000).toFixed(2) + " s" + (r.timed < r.calls ? " (" + T("tl_timed", r.timed, r.calls) + ")" : "") : "–",
          kfmt(r.args_bytes), kfmt(r.result_bytes)];
      }));
  }

  function reads(d) {
    var rows = [];
    var r = d.reads || {};
    Object.keys(r).sort().forEach(function (q) { Object.keys(r[q]).sort().forEach(function (o) { rows.push([q, o, r[q][o]]); }); });
    table($("reads"), [T("r_query"), T("r_outcome"), T("r_count")], rows);
  }

  /* Origin of the run's records, and what the run did not record. */
  var BY_SRC = { keys: ["obs", "inf", "imp"], color: function (k) { return k === "obs" ? "var(--series-1)" : k === "inf" ? "var(--warn)" : "var(--rej)"; }, name: srcName, tip: srcName };
  function provenanceCard(d) {
    var p = d.provenance; $("prov-card").hidden = !p;
    if (!p) return;
    var types = Object.keys(p.by_type).sort(function (a, b) { var x = p.by_type[a], y = p.by_type[b]; return (y.obs + y.inf + y.imp) - (x.obs + x.inf + x.imp); });
    stackBars($("prov-bars"), [{ label: T("prov_all"), counts: p.totals }].concat(types.map(function (t) { return { label: t, counts: p.by_type[t] }; })).map(function (r) {
      var c = r.counts; r.note = BY_SRC.keys.filter(function (k) { return c[k]; }).map(function (k) { return srcName(k) + " " + c[k]; }).join(" · ") + (c.with_inferred ? " · " + T("prov_with_inf", c.with_inferred) : "");
      return r;
    }), T("h_prov"), BY_SRC);
    var f = Object.keys(p.inferred_fields || {}).sort();
    $("prov-fields").textContent = f.length ? T("prov_inf_fields", f.map(function (k) { return k + " (" + p.inferred_fields[k] + ")"; }).join(", ")) : "";
    var ul = $("prov-missing"); ul.textContent = "";
    (p.not_recorded || []).forEach(function (g) { ul.appendChild(el("li", {}, T("gap_" + g.key, g.n.toLocaleString(lang), g.of.toLocaleString(lang)))); });
    (p.flags || []).forEach(function (k) { ul.appendChild(el("li", {}, T("flag_" + k))); });
    if (!ul.firstChild) ul.appendChild(el("li", { "class": "empty" }, T("missing_none")));
  }

  function environmentCard(d) {
    var rows = d.environment || [], host = $("env");
    var anyLocal = rows.some(function (e) { return e.local; });
    $("env-hint").textContent = (d.store_root ? T("e_store", d.store_root) + " " : "") + T(anyLocal ? "env_hint_local" : "env_hint");
    if (!rows.length) { host.textContent = ""; host.appendChild(el("p", { "class": "empty" }, T("env_none"))); return; }
    function code(v) { return v ? { node: el("code", {}, v) } : "–"; }
    table(host, [T("d_time"), T("e_host"), T("e_system"), T("e_software"), T("e_records"), T("e_dirs"), T("e_cmd")], rows.map(function (e) {
      var l = e.local || {}, os = e.os || {}, py = e.py || {};
      var hostTxt = l.hostname ? l.hostname + (l.user ? " (" + l.user + ")" : "") : e.host ? T("e_host_pseudo", e.host.slice(5, 17)) : "–";
      if (!e.local && e.detail === "erased") hostTxt += " · " + T("e_erased");
      else if (!e.local && e.detail === "present") hostTxt += " · " + T("e_hidden");
      else if (e.detail === "mismatch") hostTxt += " · " + T("e_changed");
      var pk = Object.keys(e.pkgs || {}).sort().map(function (k) { return k + " " + e.pkgs[k]; });
      var soft = [py.impl ? py.impl + " " + py.version : "", e.vrsi ? "vrsi " + e.vrsi : ""].concat(pk).concat(e.git ? ["git " + e.git.slice(0, 12)] : []).filter(Boolean).join(", ");
      var dirs = el("span");
      [["cwd", l.cwd], ["store", l.store], ["script", l.script], ["python", l.executable]].forEach(function (kv) {
        if (!kv[1]) return;
        if (dirs.firstChild) dirs.appendChild(el("br"));
        dirs.appendChild(document.createTextNode(kv[0] + " ")); dirs.appendChild(el("code", {}, kv[1]));
      });
      var envv = Object.keys(l.env || {}).sort().map(function (k) { return k + "=" + l.env[k]; }).join(" ");
      return [e.ts.slice(0, 19).replace("T", " "), tr(hostTxt, [e.id], T("h_env")), [os.system, os.release, os.machine].filter(Boolean).join(" ") + (e.cpus ? ", " + e.cpus + " CPU" : "") + (e.pid ? ", pid " + e.pid : ""),
        soft || "–", T("e_range", e.seq_first, e.seq_last, e.records) + " " + (e.files || []).join(", "),
        dirs.firstChild ? { node: dirs } : "–", code([(l.argv || []).join(" "), envv].filter(Boolean).join("  |  "))];
    }));
  }

  $("flow-reload").addEventListener("click", load);
  /* ---- account: who is logged in, the warning while the default login is in use, the result of a change ---- */
  function account() {
    fetch("/api/v1/account", { credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (a) {
        if (!a.login) return;   /* started with the debug switch: there is no login */
        $("account-card").hidden = false;
        $("acct-user").textContent = T("acct_signed_in", a.user);
        $("acct-new-user").value = a.user;
        $("default-login").hidden = !a.default_password;
        var m = /[?&]account=(changed|wrong|invalid)/.exec(window.location.search);
        $("acct-result").hidden = !m;
        if (m) $("acct-result").textContent = T("acct_" + m[1]);
      })
      .catch(function () { /* the page works without this card */ });
  }
  if (!embedded) {   /* the server says when the log changed; the diagrams are then read again */
    account();
    $("metrics-csv").hidden = false;   /* a link to the server: not in an offline report */
    new window.EventSource("/api/v1/events").addEventListener("log", pollFlow);
    $("sm-pos").addEventListener("input", function () { smGo(+this.value); });
    $("sm-prev").addEventListener("click", function () { smGo(+$("sm-pos").value - 1); });
    $("sm-next").addEventListener("click", function () { smGo(+$("sm-pos").value + 1); });
    $("sm-live").addEventListener("click", function () { smGo(Infinity); });
    /* time passes without a new record: the age of the latest record and the rules on quiet time are read again */
    window.setInterval(function () { if (replay === null) pollFlow(true); }, 30000);
    document.addEventListener("visibilitychange", pollFlow);   /* a hidden page skips reading; catch up when shown */
  }
  $("src-close").addEventListener("click", function () { $("src-panel").hidden = true; });
  document.addEventListener("keydown", function (e) { if (e.key === "Escape") $("src-panel").hidden = true; });

  ["run", "split", "metric"].forEach(function (k) {
    $(k).addEventListener("change", function (e) { state[k] = e.target.value; if (k === "run") { state.metric = null; } load(); });
  });
  $("theme").addEventListener("click", function () {
    var root = document.documentElement;
    var dark = root.getAttribute("data-theme") ? root.getAttribute("data-theme") === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.setAttribute("data-theme", dark ? "light" : "dark");
  });
  (function () {
    var sv = savedInterp();
    interp = sv === null ? document.documentElement.getAttribute("data-default-interpret") === "1" : sv === "1";
    applyInterp();
    $("interp").addEventListener("change", function (e) {
      interp = !!e.target.checked;
      try { window.localStorage.setItem("vrsi_interpret", interp ? "1" : "0"); } catch (err) { /* private mode or file: page */ }
      applyInterp();
      if (embedded) { if (lastOverview) renderOverview(lastOverview); if (lastSummary) render(lastSummary); }
      else { overviewLoaded = false; load(); }
    });
  })();
  var langSel = $("lang");
  LANGS.forEach(function (l) {
    var o = el("option", { value: l }, I18N.names[l] || l);
    if (l === lang) o.selected = true;
    langSel.appendChild(o);
  });
  langSel.addEventListener("change", function (e) {
    lang = matchLang(e.target.value) || "en";
    try { window.localStorage.setItem("vrsi_lang", lang); } catch (err) { /* private mode or file: page */ }
    applyStatic();
    if (lastOverview) renderOverview(lastOverview);
    if (lastSummary) render(lastSummary);
    if (!embedded && lastSummary) load();  /* explanations written by the library come from the server */
  });
  applyStatic();
  load();
})();
