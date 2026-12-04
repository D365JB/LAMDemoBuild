/* Lam Tell: isometric 3D world on a 2D canvas (no dependencies). */
window.TellWorld = function (canvas, layer) {
  "use strict";
  var ctx = canvas.getContext("2d"), dpr = 1, W = 0, H = 0, inset = { l: 0, t: 0, r: 0, b: 0 }, dark = true;
  var C30 = 0.8660254, S30 = 0.5, RX = 1.2247449, RY = 0.7071068;
  var KIND = { f: "#3b9bff", ai: "#a78bfa", p: "#ff4d5e", ok: "#2ecc71" };
  var Z = {
    fab:    { x: -9, y: -1.5, w: 7, d: 6, c: "#14b8a6", name: "Customer fab", sub: "Fab 1 · cleanroom · Lam tools" },
    buyer:  { x: -10.5, y: 6.5, w: 4.5, d: 3.6, c: "#14b8a6", name: "Customer buyer", sub: "POs · email · MyLam portal" },
    sales:  { x: -1, y: -9.5, w: 7, d: 4.4, c: "#3b82f6", name: "Lam Sales & Deal Desk", sub: "account · quote · approvals" },
    d365:   { x: 0, y: 0, r: 3.9, c: "#2f8cff", name: "Dynamics 365", sub: "one Dataverse record" },
    agents: { x: 0, y: 0, z: 4.3, c: "#a78bfa", name: "AI agents", sub: "Azure AI Foundry · Copilot Studio", virt: true },
    spares: { x: 4, y: 8.6, w: 5.4, d: 4, c: "#f59e0b", name: "Spares", sub: "plants 4100 · Livermore · Singapore" },
    field:  { x: -3.8, y: 9.6, w: 5.6, d: 4, c: "#22c55e", name: "Field service", sub: "engineers · Dextro cobot" },
    mdm:    { x: 10.5, y: -9, s: 1, c: "#e879f9", name: "Informatica MDM", sub: "golden customer record" },
    sap:    { x: 10.5, y: -6.3, s: 1, c: "#38bdf8", name: "SAP S/4HANA", sub: "VC · orders · cost · service" },
    kin:    { x: 10.5, y: -3.6, s: 1, c: "#fb923c", name: "Kinaxis", sub: "slots · supply · demand" },
    ice:    { x: 10.5, y: -0.9, s: 1, c: "#60a5fa", name: "Icertis", sub: "terms · e-signature" },
    tc:     { x: 10.5, y: 1.8, s: 1, c: "#34d399", name: "Teamcenter", sub: "as-maintained BOM · FCO" },
    wd:     { x: 10.5, y: 4.5, s: 1, c: "#facc15", name: "Workday Adaptive", sub: "revenue forecast" },
    cq:     { x: 10.5, y: 7.2, s: 1, c: "#f87171", name: "ComplianceQuest", sub: "NCR · EHS" }
  };
  var SYS = ["mdm", "sap", "kin", "ice", "tc", "wd", "cq"];
  var TOOL = { x: -7.8, y: 0.3 };
  var cam = { x: 0, y: 0, z: 30 }, from = null, to = null, t0 = 0, TW = 1200;
  var shot = { f: null, h: {}, fl: [], m: [] }, fadeAt = 0;
  var tour = [], tf = -1, holdTo = 0, tourOn = true, HOLD = 1500;
  var plates = {}, chips = [], start = performance.now();

  function iso(x, y, z) { return [(x - y) * C30, (x + y) * S30 - (z || 0)]; }
  function cx0() { return inset.l + (W - inset.l - inset.r) / 2; }
  function cy0() { return inset.t + (H - inset.t - inset.b) / 2; }
  function P(x, y, z) { var p = iso(x, y, z); return [(p[0] - cam.x) * cam.z + cx0(), (p[1] - cam.y) * cam.z + cy0()]; }
  function shade(hex, k) {
    var n = parseInt(hex.slice(1), 16), r = n >> 16, g = (n >> 8) & 255, b = n & 255;
    function f(v) { return Math.max(0, Math.min(255, Math.round(k < 1 ? v * k : v + (255 - v) * (k - 1)))); }
    return "rgb(" + f(r) + "," + f(g) + "," + f(b) + ")";
  }
  function rgba(hex, a) { var n = parseInt(hex.slice(1), 16); return "rgba(" + (n >> 16) + "," + ((n >> 8) & 255) + "," + (n & 255) + "," + a + ")"; }
  function T() {
    return dark ? { bg0: "#060a14", bg1: "#0d1733", grid: "rgba(120,150,255,0.07)", top: "#17213d", l: "#0f1830", r: "#0a1226", prop: "#3a4a6b", propTop: "#56688f", glass: "#0f6cbd" }
      : { bg0: "#f3f6fb", bg1: "#dde5f2", grid: "rgba(30,60,120,0.08)", top: "#ffffff", l: "#d8dfeb", r: "#c4cddd", prop: "#9aa8bf", propTop: "#c9d3e3", glass: "#0f6cbd" };
  }

  /* ---------- primitives ---------- */
  function poly(pts, fill, stroke, lw) {
    ctx.beginPath(); ctx.moveTo(pts[0][0], pts[0][1]);
    for (var i = 1; i < pts.length; i++) { ctx.lineTo(pts[i][0], pts[i][1]); }
    ctx.closePath();
    if (fill) { ctx.fillStyle = fill; ctx.fill(); }
    if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lw || 1; ctx.stroke(); }
  }
  function box(x, y, z, w, d, h, top, left, right, edge) {
    var x1 = x + w, y1 = y + d, z1 = z + h;
    poly([P(x, y1, z), P(x1, y1, z), P(x1, y1, z1), P(x, y1, z1)], left);
    poly([P(x1, y, z), P(x1, y1, z), P(x1, y1, z1), P(x1, y, z1)], right);
    poly([P(x, y, z1), P(x1, y, z1), P(x1, y1, z1), P(x, y1, z1)], top, edge, edge ? 1.2 : 0);
  }
  function cbox(x, y, z, w, d, h, col) { box(x - w / 2, y - d / 2, z, w, d, h, shade(col, 1.15), shade(col, 0.8), shade(col, 0.62)); }
  function cyl(x, y, z, r, h, top, side, edge) {
    var b = P(x, y, z), t = P(x, y, z + h), rx = r * RX * cam.z, ry = r * RY * cam.z;
    ctx.beginPath(); ctx.moveTo(t[0] - rx, t[1]); ctx.lineTo(b[0] - rx, b[1]);
    ctx.ellipse(b[0], b[1], rx, ry, 0, Math.PI, 0, true); ctx.lineTo(t[0] + rx, t[1]);
    ctx.ellipse(t[0], t[1], rx, ry, 0, 0, Math.PI, false); ctx.closePath(); ctx.fillStyle = side; ctx.fill();
    ctx.beginPath(); ctx.ellipse(t[0], t[1], rx, ry, 0, 0, Math.PI * 2); ctx.fillStyle = top; ctx.fill();
    if (edge) { ctx.strokeStyle = edge; ctx.lineWidth = 1.3; ctx.stroke(); }
  }
  function person(x, y, col) {
    cyl(x, y, 0.35, 0.17, 0.45, shade(col, 1.1), shade(col, 0.7));
    var h = P(x, y, 1.0); ctx.beginPath(); ctx.arc(h[0], h[1], 0.15 * cam.z, 0, 7); ctx.fillStyle = dark ? "#e2e8f0" : "#475569"; ctx.fill();
  }
  function orb(x, y, z, r, col, glow) {
    var p = P(x, y, z), R = r * cam.z, g = ctx.createRadialGradient(p[0] - R * 0.3, p[1] - R * 0.3, R * 0.1, p[0], p[1], R);
    g.addColorStop(0, "#ffffff"); g.addColorStop(0.35, col); g.addColorStop(1, shade(col, 0.45));
    if (glow) { ctx.save(); ctx.shadowColor = col; ctx.shadowBlur = 18 * glow; }
    ctx.beginPath(); ctx.arc(p[0], p[1], R, 0, 7); ctx.fillStyle = g; ctx.fill();
    if (glow) { ctx.restore(); }
  }

  /* ---------- scene graph ---------- */
  function zoneOf(id) { return id === "tool" ? "fab" : id; }
  function alphaFor(z) {
    if (!shot.f) { return 1; }
    var on = shot.f[z] || shot.h[z] || (z === "fab" && shot.h.tool);
    if (z === "strip") { on = SYS.some(function (s) { return shot.f[s] || shot.h[s]; }); }
    return on ? 1 : 0.2;
  }
  function pulse() { return 0.5 + 0.5 * Math.sin((performance.now() - start) / 380); }
  function platform(z) {
    var o = Z[z], t = T(), hl = shot.h[z], col = o.c;
    var x = o.x - o.w / 2, y = o.y - o.d / 2;
    if (hl) { ctx.save(); ctx.shadowColor = col; ctx.shadowBlur = 24 + 18 * pulse(); }
    box(x, y, 0, o.w, o.d, 0.35, t.top, t.l, t.r, rgba(col, hl ? 0.95 : 0.55));
    if (hl) { ctx.restore(); }
    ctx.save(); ctx.lineWidth = 3; ctx.strokeStyle = rgba(col, 0.9);
    var a = P(x, y + o.d, 0.35), b = P(x + o.w, y + o.d, 0.35), c = P(x + o.w, y, 0.35);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.lineTo(c[0], c[1]); ctx.stroke(); ctx.restore();
  }
  function clusterTool(x, y, col, hot) {
    var t = T(), base = hot ? col : t.prop, items = [];
    [[-0.85, 0], [0, -0.85], [0.85, 0], [0, 0.85]].forEach(function (o, i) {
      if (i === 3) { return; }
      items.push({ d: x + o[0] + y + o[1], fn: function () { cbox(x + o[0], y + o[1], 0.35, 0.62, 0.62, 0.75, i === 1 && hot ? shade(col, 1.0) : base); } });
    });
    items.push({ d: x + y, fn: function () { cbox(x, y, 0.35, 0.9, 0.9, 0.5, hot ? shade(col, 0.85) : t.propTop); } });
    items.push({ d: x + y + 1.4, fn: function () { cbox(x, y + 1.05, 0.35, 0.8, 0.5, 0.35, t.propTop); } });
    return items;
  }
  function build() {
    var t = T(), L = [];
    function add(zone, d, fn) { L.push({ z: zone, d: d, fn: fn }); }
    ["fab", "buyer", "sales", "spares", "field"].forEach(function (z) { add(z, -999 + Z[z].x + Z[z].y, function () { platform(z); }); });
    add("strip", -999 + 10.5, function () {
      var on = SYS.some(function (s) { return shot.h[s]; });
      box(9.3, -10.6, 0, 2.4, 19.4, 0.3, t.top, t.l, t.r, dark ? "rgba(148,163,184,0.35)" : "rgba(71,85,105,0.3)");
      if (on) { return; }
    });
    add("d365", -999, function () {
      var o = Z.d365, hl = shot.h.d365;
      if (hl) { ctx.save(); ctx.shadowColor = o.c; ctx.shadowBlur = 26 + 20 * pulse(); }
      cyl(0, 0, 0, o.r, 0.35, t.top, t.l, rgba(o.c, hl ? 1 : 0.6));
      if (hl) { ctx.restore(); }
      cyl(0, 0, 0.35, 2.5, 0.18, dark ? "#11336b" : "#dbeafe", dark ? "#0b2550" : "#bfdbfe", rgba(o.c, 0.8));
    });
    /* fab */
    [[-11, -3.2], [-8.3, -3.2], [-11, -0.2]].forEach(function (p) { clusterTool(p[0], p[1], Z.fab.c, false).forEach(function (i) { add("fab", i.d, i.fn); }); });
    clusterTool(TOOL.x, TOOL.y, "#2dd4bf", true).forEach(function (i) { add("fab", i.d, i.fn); });
    add("fab", -6.3 - 3.9, function () { cbox(-6.2, -4, 0.35, 0.5, 0.7, 1.3, dark ? "#334155" : "#94a3b8"); });
    add("fab", TOOL.x + TOOL.y + 3, function () {
      if (!shot.h.tool) { return; }
      var p = P(TOOL.x, TOOL.y, 0.37), k = pulse();
      ctx.save(); ctx.strokeStyle = rgba("#2dd4bf", 0.5 + 0.5 * k); ctx.lineWidth = 2.5; ctx.shadowColor = "#2dd4bf"; ctx.shadowBlur = 16;
      ctx.beginPath(); ctx.ellipse(p[0], p[1], 2.0 * RX * cam.z, 2.0 * RY * cam.z, 0, 0, 7); ctx.stroke(); ctx.restore();
    });
    /* buyer */
    add("buyer", Z.buyer.x + Z.buyer.y - 0.5, function () { cbox(-11.2, 6.0, 0.35, 1.3, 0.7, 0.4, t.propTop); cbox(-11.5, 6.0, 0.75, 0.08, 0.6, 0.45, "#0ea5a4"); });
    add("buyer", Z.buyer.x + Z.buyer.y + 0.5, function () { person(-10.4, 6.2, "#14b8a6"); });
    add("buyer", Z.buyer.x + Z.buyer.y + 1, function () { cbox(-9.3, 7.4, 0.35, 0.12, 1.3, 1.0, dark ? "#0e7490" : "#67e8f9"); });
    /* sales */
    [[-3, -10.6], [-1, -10.6], [1, -10.6], [-2, -8.6], [0, -8.6]].forEach(function (p, i) {
      add("sales", p[0] + p[1], function () { cbox(p[0], p[1], 0.35, 1.2, 0.6, 0.35, t.propTop); cbox(p[0] - 0.3, p[1], 0.7, 0.07, 0.5, 0.35, "#3b82f6"); });
      add("sales", p[0] + p[1] + 0.6, function () { person(p[0] + 0.25, p[1] + 0.55, i % 2 ? "#60a5fa" : "#3b82f6"); });
    });
    add("sales", 2.3 - 11.5, function () { cbox(2.4, -11.2, 0.35, 0.12, 1.6, 1.2, dark ? "#1d4ed8" : "#93c5fd"); });
    /* d365 hub */
    add("d365", 0, function () {
      var hl = shot.h.d365;
      cyl(0, 0, 0.53, 1.0, 0.9, dark ? "#2f8cff" : "#60a5fa", dark ? "#1859b8" : "#3b82f6", hl ? "#bfdbfe" : null);
    });
    [["Sales", -150], ["Customer Service", -30], ["Field Service", 90]].forEach(function (m) {
      var a = m[1] * Math.PI / 180, x = Math.cos(a) * 1.9, y = Math.sin(a) * 1.9;
      add("d365", x + y + 0.01, function () { cbox(x, y, 0.53, 0.75, 0.75, 0.45, "#2563eb"); });
    });
    /* spares */
    [[2.2, 7.1], [2.2, 8.3], [2.2, 9.5]].forEach(function (p) { add("spares", p[0] + p[1], function () { box(p[0], p[1] - 0.25, 0.35, 2.4, 0.5, 1.4, t.propTop, shade("#f59e0b", 0.75), shade("#f59e0b", 0.55)); }); });
    [[5.6, 7.6], [5.9, 8.6], [5.3, 9.6]].forEach(function (p) { add("spares", p[0] + p[1], function () { cbox(p[0], p[1], 0.35, 0.6, 0.6, 0.5, "#b45309"); }); });
    /* field */
    add("field", -3.4 + 8.6, function () { cbox(-2.6, 8.6, 0.35, 0.75, 1.7, 0.8, dark ? "#e2e8f0" : "#f8fafc"); cbox(-2.6, 9.75, 0.35, 0.75, 0.55, 0.55, "#22c55e"); });
    add("field", -5.5 + 9.6, function () { person(-5.3, 9.0, "#22c55e"); });
    add("field", -4.8 + 10.4, function () { person(-4.6, 10.6, "#16a34a"); });
    add("field", -4.6 + 11.2, function () {
      cyl(-4.6, 11.2, 0.35, 0.28, 0.3, "#f97316", "#c2410c");
      var a = P(-4.6, 11.2, 0.65), b = P(-4.6, 11.2, 1.5), c = P(-4.0, 11.2, 1.3);
      ctx.save(); ctx.strokeStyle = "#f97316"; ctx.lineWidth = 0.16 * cam.z; ctx.lineCap = "round";
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.lineTo(c[0], c[1]); ctx.stroke(); ctx.restore();
    });
    /* systems */
    SYS.forEach(function (s) {
      var o = Z[s];
      add(s, o.x + o.y, function () {
        var hl = shot.h[s];
        if (hl) { ctx.save(); ctx.shadowColor = o.c; ctx.shadowBlur = 22 + 16 * pulse(); }
        box(o.x - 0.8, o.y - 0.8, 0.3, 1.6, 1.6, 0.9, shade(o.c, dark ? 0.9 : 1.15), shade(o.c, 0.55), shade(o.c, 0.4), hl ? "#fff" : null);
        if (hl) { ctx.restore(); }
      });
    });
    L.sort(function (a, b) { return a.d - b.d; });
    return L;
  }

  /* ---------- flows ---------- */
  function anchor(id) {
    if (id === "tool") { return P(TOOL.x, TOOL.y, 1.4); }
    var o = Z[id];
    if (o.virt) { return P(o.x, o.y, o.z); }
    if (o.s) { return P(o.x, o.y, 1.4); }
    return P(o.x, o.y, id === "d365" ? 1.8 : 1.3);
  }
  function curve(a, b) {
    var dx = b[0] - a[0], dy = b[1] - a[1], dist = Math.sqrt(dx * dx + dy * dy);
    return [a, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2 - Math.min(160, dist * 0.28 + 18)], b];
  }
  function qp(c, t) { var u = 1 - t; return [u * u * c[0][0] + 2 * u * t * c[1][0] + t * t * c[2][0], u * u * c[0][1] + 2 * u * t * c[1][1] + t * t * c[2][1]]; }
  function drawFlows(now, fade) {
    (shot.fl || []).forEach(function (f, i) {
      var col = KIND[f[2]] || KIND.f, c = curve(anchor(f[0]), anchor(f[1])), pain = f[2] === "p", dim = tf >= 0 && i !== tf ? 0.22 : 1;
      ctx.save(); ctx.globalAlpha = fade * dim;
      ctx.strokeStyle = rgba(col.length === 7 ? col : "#3b9bff", 0.85); ctx.lineWidth = tf === i ? 3.6 : 2.4; ctx.shadowColor = col; ctx.shadowBlur = 10;
      if (pain) { ctx.setLineDash([7, 6]); ctx.lineDashOffset = -now / 40; }
      ctx.beginPath(); ctx.moveTo(c[0][0], c[0][1]); ctx.quadraticCurveTo(c[1][0], c[1][1], c[2][0], c[2][1]); ctx.stroke();
      ctx.setLineDash([]);
      for (var k = 0; k < 3; k++) {
        var tt = ((now / 1000) * 0.32 + k / 3 + i * 0.13) % 1;
        if (pain && tt > 0.55) { continue; }
        var p = qp(c, tt); ctx.beginPath(); ctx.arc(p[0], p[1], 3.6, 0, 7); ctx.fillStyle = "#fff"; ctx.shadowBlur = 14; ctx.fill();
        ctx.beginPath(); ctx.arc(p[0], p[1], 2.2, 0, 7); ctx.fillStyle = col; ctx.fill();
      }
      ctx.restore();
      var e = c[2]; ctx.save(); ctx.globalAlpha = fade * dim; ctx.beginPath(); ctx.arc(e[0], e[1], 4, 0, 7); ctx.fillStyle = col; ctx.fill(); ctx.restore();
      if (chips[i]) { var mid = qp(c, 0.5); place(chips[i], mid[0], mid[1]); chips[i].style.opacity = dim < 1 ? 0.3 : ""; }
    });
  }

  /* ---------- labels ---------- */
  function el(cls, html) { var d = document.createElement("div"); d.className = cls; d.innerHTML = html; layer.appendChild(d); return d; }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  Object.keys(Z).forEach(function (k) {
    var o = Z[k];
    plates[k] = el("plate" + (o.s ? " sys" : "") + (k === "agents" ? " ai" : ""), '<i style="background:' + o.c + '"></i><b>' + esc(o.name) + "</b><span>" + esc(o.sub) + "</span>");
  });
  var mods = [["Sales", -150], ["Customer Service", -30], ["Field Service", 90]].map(function (m) { return { a: m[1], el: el("plate mini", "<b>" + m[0] + "</b>") }; });
  var markEls = [];
  function place(d, x, y) { d.style.transform = "translate(" + Math.round(x) + "px," + Math.round(y) + "px)"; }
  function labels() {
    Object.keys(Z).forEach(function (k) {
      var o = Z[k], p, d = plates[k];
      var LP = { fab: ["back", "up"], sales: ["back", "up"], buyer: ["left", "left"], field: ["front", "down"], spares: ["front", "down"] }[k];
      if (o.virt) { p = P(o.x, o.y, o.z + 1.3); }
      else if (o.s) { p = P(o.x + 0.8, o.y, 0.6); p[0] += 14; }
      else if (o.r) { p = P(o.r * 0.707, -o.r * 0.707, 0.2); p[0] += 12; d.style.translate = "0 -50%"; }
      else {
        var x0 = o.x - o.w / 2, y0 = o.y - o.d / 2, x1 = x0 + o.w, y1 = y0 + o.d;
        p = LP[0] === "back" ? P(x0, y0, 0.35) : LP[0] === "left" ? P(x0, y1, 0.35) : P(x1, y1, 0);
        if (LP[1] === "up") { p[1] -= 10; d.style.translate = "-50% -100%"; }
        else if (LP[1] === "left") { p[0] -= 12; d.style.translate = "-100% -50%"; }
        else { p[1] += 8; d.style.translate = "-50% 0"; }
      }
      place(d, p[0], p[1]);
      var a = alphaFor(k === "agents" ? "agents" : k), inTour = tf < 0 || !shot.fl[tf] || zoneOf(shot.fl[tf][0]) === k || zoneOf(shot.fl[tf][1]) === k;
      d.style.opacity = a < 1 ? 0.25 : inTour ? 1 : 0.15;
      d.classList.toggle("hl", !!shot.h[k]);
    });
    var on = alphaFor("d365") === 1;
    mods.forEach(function (m) {
      var r = m.a * Math.PI / 180, p = P(Math.cos(r) * 1.9, Math.sin(r) * 1.9, 1.15);
      place(m.el, p[0], p[1]); m.el.style.opacity = on && cam.z > 22 ? 1 : 0;
    });
    var per = {};
    (shot.m || []).forEach(function (m, i) {
      var id = m[0], n = per[id] = (per[id] || 0) + 1, p;
      if (id === "tool") { p = P(TOOL.x, TOOL.y, 2.6); }
      else { var o = Z[id]; p = o.virt ? P(o.x, o.y, o.z + 2.4) : o.s ? P(o.x, o.y, 2.6) : P(o.x, o.y, id === "d365" ? 3.0 : 2.8); }
      if (markEls[i]) { place(markEls[i], p[0], p[1] - (n - 1) * 34); markEls[i].style.opacity = tf < 0 ? "" : 0.15; }
    });
  }

  /* ---------- frame ---------- */
  function ease(t) { return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; }
  function frame(now) {
    if (to) {
      var k = Math.min(1, (now - t0) / TW), e = ease(k);
      cam.x = from.x + (to.x - from.x) * e; cam.y = from.y + (to.y - from.y) * e; cam.z = from.z + (to.z - from.z) * e;
      if (k >= 1) { to = null; holdTo = now + HOLD; }
    } else if (tour.length && now >= holdTo) {
      var n = tour.shift(); tf = n.i; from = { x: cam.x, y: cam.y, z: cam.z }; to = n.c; t0 = now;
    }
    var t = T();
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    var g = ctx.createLinearGradient(0, 0, 0, H); g.addColorStop(0, t.bg0); g.addColorStop(1, t.bg1);
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = t.grid; ctx.lineWidth = 1; ctx.beginPath();
    for (var i = -24; i <= 24; i += 2) { var a = P(i, -24, 0), b = P(i, 24, 0), c = P(-24, i, 0), d = P(24, i, 0); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.moveTo(c[0], c[1]); ctx.lineTo(d[0], d[1]); }
    ctx.stroke();
    build().forEach(function (it) { ctx.globalAlpha = alphaFor(it.z); it.fn(); });
    ctx.globalAlpha = alphaFor("agents");
    var hub = P(0, 0, 1.45), top = P(0, 0, Z.agents.z), beam = ctx.createLinearGradient(0, hub[1], 0, top[1]);
    beam.addColorStop(0, "rgba(167,139,250,0.0)"); beam.addColorStop(1, "rgba(167,139,250,0.55)");
    ctx.strokeStyle = beam; ctx.lineWidth = 0.5 * cam.z; ctx.beginPath(); ctx.moveTo(hub[0], hub[1]); ctx.lineTo(top[0], top[1]); ctx.stroke();
    var spin = (now - start) / 4000, hlA = shot.h.agents ? 1 + 0.6 * pulse() : 0.6;
    for (var j = 0; j < 5; j++) {
      var an = spin + j * Math.PI * 2 / 5;
      orb(Math.cos(an) * 1.5, Math.sin(an) * 1.5, Z.agents.z, 0.32, j % 2 ? "#a78bfa" : "#8b5cf6", hlA);
    }
    orb(0, 0, Z.agents.z, 0.45, "#c4b5fd", hlA);
    ctx.globalAlpha = 1;
    drawFlows(now, Math.min(1, (now - fadeAt) / 500));
    labels();
    requestAnimationFrame(frame);
  }

  /* ---------- camera fit ---------- */
  function fit(ids) {
    var xs = [], ys = [], ext = [];
    function pt(x, y, z) { var p = iso(x, y, z); xs.push(p[0]); ys.push(p[1]); }
    function pw(k) { return (plates[k] ? plates[k].offsetWidth : 150) + 18; }
    ids.forEach(function (id) {
      var o = Z[zoneOf(id)];
      if (!o) { return; }
      if (o.virt) { pt(o.x, o.y, o.z + 2.5); pt(o.x - 1.5, o.y + 1.5, o.z); pt(o.x + 1.5, o.y - 1.5, o.z); }
      else if (o.s) { pt(o.x - 0.8, o.y - 0.8, 2.4); pt(o.x + 0.8, o.y + 0.8, 0); ext.push([iso(o.x + 0.8, o.y, 0)[0], pw(zoneOf(id)) + 14]); }
      else if (o.r) { pt(-o.r, o.r, 0); pt(o.r, -o.r, 0); pt(o.r, o.r, -1.6); pt(-o.r, -o.r, 3); ext.push([iso(o.r * 0.707, -o.r * 0.707, 0)[0], pw("d365") + 12]); }
      else { pt(o.x - o.w / 2, o.y - o.d / 2, 3.2); pt(o.x + o.w / 2, o.y - o.d / 2, 0); pt(o.x - o.w / 2, o.y + o.d / 2, 0); pt(o.x + o.w / 2, o.y + o.d / 2, -1.8);
        if (id === "buyer") { ext.push([iso(o.x - o.w / 2, o.y + o.d / 2, 0)[0], -pw("buyer") - 12]); } }
    });
    if (!xs.length) { return { x: 0, y: 0, z: 30 }; }
    var aw = W - inset.l - inset.r - 60, ah = H - inset.t - inset.b - 60, z = 30, x0, x1, y0, y1;
    y0 = Math.min.apply(0, ys); y1 = Math.max.apply(0, ys);
    for (var it = 0; it < 4; it++) {
      x0 = Math.min.apply(0, xs); x1 = Math.max.apply(0, xs);
      ext.forEach(function (e) { var v = e[0] + e[1] / z; x0 = Math.min(x0, v); x1 = Math.max(x1, v); });
      z = Math.max(12, Math.min(62, Math.min(aw / (x1 - x0 + 1), ah / (y1 - y0 + 2.5))));
    }
    return { x: (x0 + x1) / 2, y: (y0 + y1) / 2, z: z };
  }

  function setShot(s, instant) {
    s = s || {};
    shot = { f: null, h: {}, fl: s.fl || [], m: s.m || [] };
    if (s.f) { shot.f = {}; s.f.forEach(function (z) { shot.f[zoneOf(z)] = 1; }); }
    (s.h || []).forEach(function (z) { shot.h[z] = 1; });
    chips.concat(markEls).forEach(function (c) { if (c) { c.remove(); } });
    chips = shot.fl.map(function (f) { return f[3] ? el("chip k-" + f[2], esc(f[3])) : null; });
    markEls = shot.m.map(function (m) { return el("mark k-" + m[1], '<span class="dot"></span>' + esc(m[2])); });
    fadeAt = performance.now();
    var target = fit((s.f || Object.keys(Z)).concat(s.h || []));
    tour = []; tf = -1;
    if (instant) { cam = { x: target.x, y: target.y, z: target.z }; to = null; } else { from = { x: cam.x, y: cam.y, z: cam.z }; to = target; t0 = performance.now(); }
    // Wide shots with several flows: follow each flow in turn, then settle back on the whole picture.
    if (tourOn && target.z < 24 && shot.fl.length >= 2) {
      shot.fl.slice(0, 4).forEach(function (f, i) {
        var c = fit([f[0], f[1]]); c.z = Math.min(c.z, Math.max(target.z * 1.6, 26));
        tour.push({ i: i, c: c });
      });
      tour.push({ i: -1, c: target });
      if (instant) { holdTo = performance.now() + HOLD; }
    }
    labels();
  }
  function resize() {
    dpr = Math.min(2, window.devicePixelRatio || 1); W = canvas.clientWidth; H = canvas.clientHeight;
    canvas.width = W * dpr; canvas.height = H * dpr;
  }
  resize();
  requestAnimationFrame(frame);
  return {
    setShot: setShot, resize: resize,
    setInsets: function (i) { inset = i; },
    setTheme: function (d) { dark = d; },
    setTour: function (on) { tourOn = on; if (!on) { tour = []; tf = -1; } },
    busy: function () { return !!to || tour.length > 0; },
    refit: function (s) { tour = []; tf = -1; var tg = fit((s.f || Object.keys(Z)).concat(s.h || [])); from = { x: cam.x, y: cam.y, z: cam.z }; to = tg; t0 = performance.now(); }
  };
};
