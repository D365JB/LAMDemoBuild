/* Lam Tell: story player UI. Needs TELL_STORIES and TellWorld. */
(function () {
  "use strict";
  var S = window.TELL_STORIES, $ = function (id) { return document.getElementById(id); };
  var ICON = {
    fab: '<path d="M3 21V10l5 3V10l5 3V10l5 3V5h3v16z"/>',
    users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.5 3.4-5.5 6.5-5.5s5.7 2 6.5 5.5"/><circle cx="17" cy="9" r="2.6"/><path d="M16 14.6c2.7 0 4.7 1.7 5.4 4.4"/>',
    box: '<path d="M3 7.5 12 3l9 4.5v9L12 21l-9-4.5z"/><path d="M3 7.5 12 12l9-4.5M12 12v9"/>',
    doc: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17v.5"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>',
    spark: '<path d="M12 3c.8 4.5 2.7 6.4 7 7.2-4.3.8-6.2 2.7-7 7.3-.8-4.6-2.7-6.5-7-7.3 4.3-.8 6.2-2.7 7-7.2z"/><path d="M19 15c.3 1.6 1 2.3 2.5 2.6-1.5.3-2.2 1-2.5 2.6-.3-1.6-1-2.3-2.5-2.6 1.5-.3 2.2-1 2.5-2.6z"/>',
    flag: '<path d="M5 21V4M5 4h12l-2 4 2 4H5"/>',
    chart: '<path d="M4 20V4M4 20h16"/><path d="M8 16v-4M12 16V8M16 16v-6"/>',
    check: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1"/>',
    mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
    tag: '<path d="M3 12V3h9l9 9-9 9z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.6-4M4 13a8 8 0 0 0 14.6 4"/><path d="M5 3v4h4M19 21v-4h-4"/>',
    eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    shield: '<path d="M12 3 4 6v6c0 4.5 3.4 8 8 9 4.6-1 8-4.5 8-9V6z"/><path d="m9 12 2 2 4-4"/>',
    map: '<path d="M12 21s-7-6.2-7-11.5a7 7 0 0 1 14 0C19 14.8 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    wrench: '<path d="M14.5 6.5a4 4 0 0 0 5.2 5.2L21 13l-8 8-3-3 8-8-1.3-1.3a4 4 0 0 0-5.2-5.2L14 6z" transform="rotate(0)"/><path d="M3 21l6-6"/>'
  };
  function svg(k) { return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">' + (ICON[k] || ICON.spark) + "</svg>"; }
  function esc(s) { return String(s || "").replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  var FLAG = "⚑ Inferred from the RFP and POC scripts — confirm with Lam.";

  var world = TellWorld($("stage"), $("labels"));
  var si = 0, ki = 0, auto = null, dark = true, tourOn = !/notour/.test(location.search + location.hash);
  world.setTour(tourOn);

  function eyebrow(s) {
    if (s.grp === "Opening") { return "OPENING"; }
    var g = s.grp.toUpperCase();
    return s.id.charAt(0) === "a" ? g + " · ACT OPENER" : g + " · SCENE " + s.no;
  }
  function insets() {
    var panel = $("panel"), wide = window.innerWidth > 900;
    world.setInsets({ l: wide ? panel.offsetLeft + panel.offsetWidth : 0, t: 64, r: 10, b: wide ? 84 : panel.offsetHeight + 84 });
  }
  function render(instant) {
    var s = S[si], st = s.steps[ki];
    $("title").textContent = (s.no ? s.no + " · " : "") + s.title;
    $("who").textContent = s.who || "";
    $("count").textContent = (si + 1) + " / " + S.length;
    $("eyebrow").textContent = eyebrow(s) + " · " + (ki + 1) + "/" + s.steps.length;
    var today = /today/i.test(st.st);
    $("stagechip").textContent = st.st;
    $("stagechip").className = "stagechip" + (today ? " today" : st.rc ? " recap" : /watch|see/i.test(st.st) ? " see" : ki > 0 ? " change" : "");
    $("h1").textContent = st.t;
    $("bullets").innerHTML = (st.b || []).map(function (b) {
      var tag = b[3] ? '<em class="tag t-' + b[3].toLowerCase() + '">' + esc(b[3]) + "</em>" : "";
      return '<li><span class="ic">' + svg(b[0]) + "</span><div><b>" + esc(b[1]) + "</b> " + esc(b[2]) + tag + "</div></li>";
    }).join("");
    $("kpi").innerHTML = st.kp ? '<table><thead><tr><th>POC measure</th><th>Today</th><th>' + (st.rc ? "In this scene" : "In the demo") + "</th></tr></thead><tbody>" +
      st.kp.map(function (r) { return "<tr><td>" + esc(r[0]) + '</td><td class="was">' + esc(r[1]) + '</td><td class="now">' + esc(r[2]) + "</td></tr>"; }).join("") +
      '</tbody></table><div class="kfoot">Demo values; today\'s values are inferred — confirm with Lam.</div>' : "";
    var lv = s.live && st.st === "Watch for" && liveFn();
    $("live").style.display = lv ? "" : "none";
    $("livenote").textContent = "";
    $("notes").innerHTML = "<h3>Presenter notes</h3><p>" + esc(st.n || "—") + "</p>" + (today || st.kp ? '<p class="flag">' + FLAG + "</p>" : "") +
      '<p class="src">Story ' + esc(s.id) + " · step " + (ki + 1) + "</p>";
    $("pills").innerHTML = s.steps.map(function (x, i) { return '<button class="pill' + (i === ki ? " on" : i < ki ? " done" : "") + '" data-k="' + i + '">' + esc(x.st) + "</button>"; }).join("");
    $("prev").disabled = si === 0 && ki === 0;
    $("next").textContent = ki < s.steps.length - 1 ? "Next ›" : si < S.length - 1 ? "Next story ›" : "End";
    var p = $("panel"); p.classList.remove("in"); void p.offsetWidth; p.classList.add("in");
    insets();
    world.setShot(st.sh, instant);
    history.replaceState(null, "", "#s=" + encodeURIComponent(s.id) + "&k=" + ki);
    paintLib();
  }
  function liveFn() { try { return window.opener && !window.opener.closed && typeof window.opener.lamShow === "function" ? window.opener.lamShow : null; } catch (e) { return null; } }
  $("live").onclick = function () {
    var f = liveFn(), s = S[si];
    if (!f) { $("livenote").textContent = "The Presenter tab is closed. Open the scene from the Presenter."; return; }
    stopAuto();
    try { f(s.no); window.opener.focus(); $("livenote").textContent = "Opened scene " + s.no + " in the Presenter tab."; }
    catch (e) { $("livenote").textContent = "Couldn't reach the Presenter tab: " + e.message; }
  };
  function go(dir) {
    var s = S[si];
    if (dir > 0) {
      if (ki < s.steps.length - 1) { ki++; } else if (si < S.length - 1) { si++; ki = 0; } else { stopAuto(); return; }
    } else {
      if (ki > 0) { ki--; } else if (si > 0) { si--; ki = S[si].steps.length - 1; } else { return; }
    }
    render();
  }
  function open(id, k) {
    for (var i = 0; i < S.length; i++) { if (S[i].id === id) { si = i; ki = Math.max(0, Math.min(S[i].steps.length - 1, k || 0)); return true; } }
    return false;
  }
  function stopAuto() { if (auto) { clearInterval(auto); auto = null; } $("auto").classList.remove("on"); }
  function toggleAuto() {
    if (auto) { stopAuto(); return; }
    var since = Date.now();
    auto = setInterval(function () { if (Date.now() - since >= 9000 && !world.busy()) { since = Date.now(); go(1); } }, 500);
    $("auto").classList.add("on");
  }
  function toggle(id, on) { var e = $(id); e.classList.toggle("open", on === undefined ? !e.classList.contains("open") : on); }
  function setTheme(d) { dark = d; document.body.classList.toggle("light", !d); world.setTheme(d); try { localStorage.setItem("lamtell.theme", d ? "dark" : "light"); } catch (e) { } }
  function paintLib() {
    var groups = [], by = {};
    S.forEach(function (s, i) { if (!by[s.grp]) { by[s.grp] = []; groups.push(s.grp); } by[s.grp].push(i); });
    $("libgrid").innerHTML = groups.map(function (g) {
      return '<section><h4>' + esc(g) + "</h4>" + by[g].map(function (i) {
        var s = S[i];
        return '<button class="libitem' + (i === si ? " on" : "") + '" data-i="' + i + '"><span>' + esc(s.id.charAt(0) === "a" ? "Act opener" : s.no || "Opening") + "</span>" + esc(s.title) + "</button>";
      }).join("") + "</section>";
    }).join("");
  }
  function fromHash() {
    var m = /s=([^&]+)/.exec(location.hash), k = /k=(\d+)/.exec(location.hash);
    if (m) { open(decodeURIComponent(m[1]), k ? +k[1] : 0); }
  }

  $("prev").onclick = function () { stopAuto(); go(-1); };
  $("next").onclick = function () { stopAuto(); go(1); };
  $("auto").onclick = toggleAuto;
  $("pills").onclick = function (e) { var b = e.target.closest(".pill"); if (b) { stopAuto(); ki = +b.dataset.k; render(); } };
  $("btnLib").onclick = function () { toggle("library"); };
  $("btnNotes").onclick = function () { toggle("notes"); };
  $("btnTheme").onclick = function () { setTheme(!dark); };
  $("btnFull").onclick = function () { if (document.fullscreenElement) { document.exitFullscreen(); } else if (document.documentElement.requestFullscreen) { document.documentElement.requestFullscreen(); } };
  $("library").onclick = function (e) {
    var b = e.target.closest(".libitem");
    if (b) { si = +b.dataset.i; ki = 0; toggle("library", false); render(); } else if (e.target.id === "library") { toggle("library", false); }
  };
  document.addEventListener("keydown", function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) { return; }
    var k = e.key;
    if (k === "ArrowRight" || k === " " || k === "PageDown") { e.preventDefault(); stopAuto(); go(1); }
    else if (k === "ArrowLeft" || k === "PageUp") { e.preventDefault(); stopAuto(); go(-1); }
    else if (k === "m" || k === "M") { toggle("library"); }
    else if (k === "n" || k === "N") { toggle("notes"); }
    else if (k === "t" || k === "T") { setTheme(!dark); }
    else if (k === "f" || k === "F") { $("btnFull").onclick(); }
    else if (k === "a" || k === "A") { toggleAuto(); }
    else if (k === "c" || k === "C") { tourOn = !tourOn; world.setTour(tourOn); }
    else if (k === "Escape") { toggle("library", false); toggle("notes", false); }
  });
  window.addEventListener("resize", function () { world.resize(); insets(); world.refit(S[si].steps[ki].sh || {}); });
  window.addEventListener("hashchange", function () { var a = si, b = ki; fromHash(); if (a !== si || b !== ki) { render(); } });

  var saved = null; try { saved = localStorage.getItem("lamtell.theme"); } catch (e) { }
  setTheme(saved !== "light");
  fromHash();
  render(true);
})();
