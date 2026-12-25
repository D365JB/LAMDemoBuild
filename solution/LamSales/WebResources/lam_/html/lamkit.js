/* Lam Research demo - shared helpers for every lam_/html page (solution LamSales). */
var LK = (function () {
    "use strict";
    function X() { return window.Xrm || (window.parent && window.parent.Xrm) || (window.top && window.top.Xrm); }
    function esc(s) { return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
    function fv(r, c) { var f = r[c + "@OData.Community.Display.V1.FormattedValue"]; return f == null ? (r[c] == null ? "" : String(r[c])) : f; }
    function param(n) {
        var m = new RegExp("[?&]" + n + "=([^&]*)").exec(location.search);
        return m ? decodeURIComponent(m[1].replace(/\+/g, " ")) : null;
    }
    /* `data` query parameter: a record id (embedded on a form) or a JSON object (dialogs / side panes) */
    function data() {
        var d = param("data");
        if (!d) { return {}; }
        try { return JSON.parse(d); } catch (e) { return { id: d.replace(/[{}]/g, "").toLowerCase() }; }
    }
    function recordId() {
        var d = data();
        if (d.id) { return d.id; }
        var i = param("id");
        return i ? i.replace(/[{}]/g, "").toLowerCase() : null;
    }
    function money(v, dp) {
        if (v == null || isNaN(v)) { return "-"; }
        var a = Math.abs(v), s = v < 0 ? "-" : "";
        if (!dp && a >= 1e6) { return s + "$" + (a / 1e6).toFixed(a >= 1e7 ? 1 : 2).replace(/\.0+$/, "") + "M"; }
        if (!dp && a >= 1e4) { return s + "$" + Math.round(a / 1e3) + "K"; }
        return s + "$" + Math.round(a).toLocaleString("en-US");
    }
    function day(v) {
        if (!v) { return ""; }
        // Date-only values are UTC midnight; anchor at noon so US time zones don't show the previous day.
        var m = /^(\d{4}-\d{2}-\d{2})(T00:00:00Z)?$/.exec(String(v));
        var d = new Date(m ? m[1] + "T12:00:00Z" : v);
        return isNaN(d) ? String(v).slice(0, 10) : d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
    }
    function ago(v) {
        var s = Math.max(0, (Date.now() - new Date(v).getTime()) / 1000);
        if (s < 60) { return Math.round(s) + "s ago"; }
        if (s < 3600) { return Math.round(s / 60) + "m ago"; }
        if (s < 86400) { return Math.round(s / 3600) + "h ago"; }
        return day(v);
    }
    function $(sel) { return document.querySelector(sel); }
    function toast(text, ms) {
        var t = document.createElement("div");
        t.className = "lk-toast";
        t.textContent = text;
        document.body.appendChild(t);
        setTimeout(function () { t.remove(); }, ms || 2600);
    }
    /* Dialogs opened with Xrm.Navigation.navigateTo(target 2) have no close API from inside the page */
    function closeDialog() {
        try {
            /* Last visible dialog close button (top dialog); other panes (e.g. Teams chats) have their own hidden "Close" */
            var d = window.parent.document, vis = function (e) { return !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length); };
            var bs = Array.prototype.filter.call(d.querySelectorAll("button[data-id='dialogCloseIconButton']"), vis);
            if (!bs.length) bs = Array.prototype.filter.call(d.querySelectorAll("[role='dialog'] button[aria-label='Close']"), vis);
            if (bs.length) { bs[bs.length - 1].click(); return; }
        } catch (e) { /* cross-frame access blocked */ }
        window.close();
    }
    function open(entity, id) {
        X().Navigation.navigateTo({ pageType: "entityrecord", entityName: entity, entityId: id }, { target: 1 });
    }
    function get(entity, query) { return X().WebApi.retrieveMultipleRecords(entity, query).then(function (r) { return r.entities; }); }
    /* Full-page HTML view in the main area, e.g. page("pointake", {id: bookingId}) */
    function page(name, d) {
        return X().Navigation.navigateTo({ pageType: "webresource", webresourceName: "lam_/html/" + name + ".html", data: d ? JSON.stringify(d) : undefined }, { target: 1 });
    }
    /* Deal approval card as a centred dialog; resolves when it closes */
    function approval(oppId) {
        return X().Navigation.navigateTo({ pageType: "webresource", webresourceName: "lam_/html/approval.html", data: JSON.stringify({ id: oppId }) },
            { target: 2, position: 1, width: { value: 640, unit: "px" }, height: { value: 88, unit: "%" }, title: "Deal approval" });
    }
    var LOG = { 520000000: "Sent", 520000001: "Acknowledged", 520000002: "Failed", 520000003: "Retrying", 520000004: "Completed" };
    var LOGTONE = { 520000000: "run", 520000001: "run", 520000002: "bad", 520000003: "warn", 520000004: "ok" };
    function tone(text) {
        var t = (text || "").toLowerCase();
        if (/(reject|fail|block|denied|overdue|down|uncovered|short|hold|held|expired|missing|not )/.test(t)) { return "bad"; }
        if (/(review|pending|waiting|ending|retry|reopen|change|draft|partial|at risk|approval)/.test(t)) { return "warn"; }
        if (/(approv|complet|released|active|covered|booked|ok|pass|accepted|committed|valid|done|clear)/.test(t)) { return "ok"; }
        return "";
    }
    /* Figma-style line icons (Lucide set, ISC licence): 24px grid, 1.75 stroke, inherit currentColor. No emoji anywhere. */
    var ICONS = {
        check: '<path d="M20 6 9 17l-5-5"/>',
        undo: '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
        copy: '<rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/>',
        presentation: '<path d="M2 3h20"/><path d="M21 3v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V3"/><path d="m7 21 5-5 5 5"/>',
        x: '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
        plus: '<path d="M5 12h14"/><path d="M12 5v14"/>',
        mail: '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
        globe: '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/>',
        plug: '<path d="M12 22v-5"/><path d="M9 8V2"/><path d="M15 8V2"/><path d="M18 8v5a4 4 0 0 1-4 4h-4a4 4 0 0 1-4-4V8Z"/>',
        zap: '<path d="M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z"/>',
        lock: '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
        info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
        play: '<polygon points="6 3 20 12 6 21 6 3"/>',
        "chevron-right": '<path d="m9 18 6-6-6-6"/>',
        external: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
        clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
        user: '<circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/>',
        "shield-check": '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
        kanban: '<path d="M6 5v11"/><path d="M12 5v6"/><path d="M18 5v14"/>',
        teams: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
        alert: '<path d="M12 6v8"/><path d="M12 18h.01"/>',
        "alert-triangle": '<path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
        sparkles: '<path d="M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.14-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.14a.5.5 0 0 1 .96 0l1.58 6.14a2 2 0 0 0 1.44 1.44l6.14 1.58a.5.5 0 0 1 0 .96l-6.14 1.58a2 2 0 0 0-1.44 1.44l-1.58 6.14a.5.5 0 0 1-.96 0z"/><path d="M20 3v4"/><path d="M22 5h-4"/><path d="M4 17v2"/><path d="M5 18H3"/>',
        refresh: '<path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/>',
        wrench: '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z"/>',
        "arrow-down": '<path d="M12 5v14"/><path d="m19 12-7 7-7-7"/>',
        "arrow-up": '<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>',
        "arrow-right": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
        star: '<path d="M11.53 2.3a.53.53 0 0 1 .94 0l2.31 4.68a2.12 2.12 0 0 0 1.6 1.16l5.17.76a.53.53 0 0 1 .29.9l-3.74 3.64a2.12 2.12 0 0 0-.61 1.88l.88 5.14a.53.53 0 0 1-.77.56l-4.62-2.43a2.12 2.12 0 0 0-1.97 0L6.4 21.02a.53.53 0 0 1-.77-.56l.88-5.14a2.12 2.12 0 0 0-.61-1.88L2.16 9.8a.53.53 0 0 1 .29-.9l5.17-.76a2.12 2.12 0 0 0 1.6-1.16z"/>',
        pencil: '<path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z"/><path d="m15 5 4 4"/>',
        building: '<path d="M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z"/><path d="M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2"/><path d="M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2"/><path d="M10 6h4"/><path d="M10 10h4"/><path d="M10 14h4"/><path d="M10 18h4"/>',
        message: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
        "package": '<path d="m7.5 4.27 9 5.15"/><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"/><path d="m3.3 7 8.7 5 8.7-5"/><path d="M12 22V12"/>',
        lifebuoy: '<circle cx="12" cy="12" r="10"/><path d="m4.93 4.93 4.24 4.24"/><path d="m14.83 9.17 4.24-4.24"/><path d="m14.83 14.83 4.24 4.24"/><path d="m9.17 14.83-4.24 4.24"/><circle cx="12" cy="12" r="4"/>',
        truck: '<path d="M14 18V6a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v11a1 1 0 0 0 1 1h2"/><path d="M15 18H9"/><path d="M19 18h2a1 1 0 0 0 1-1v-3.65a1 1 0 0 0-.22-.62l-3.48-4.35A1 1 0 0 0 17.52 8H14"/><circle cx="17" cy="18" r="2"/><circle cx="7" cy="18" r="2"/>',
        layers: '<path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/>',
        scale: '<path d="m16 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="m2 16 3-8 3 8c-.87.65-1.92 1-3 1s-2.13-.35-3-1Z"/><path d="M7 21h10"/><path d="M12 3v18"/><path d="M3 7h2c2 0 5-1 7-2 2 1 5 2 7 2h2"/>',
        pause: '<path d="M10 15V9"/><path d="M14 15V9"/><path d="M7.71 2h8.58L22 7.71v8.58L16.29 22H7.71L2 16.29V7.71z"/>',
        clipboard: '<rect width="8" height="4" x="8" y="2" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M12 11h4"/><path d="M12 16h4"/><path d="M8 11h.01"/><path d="M8 16h.01"/>',
        calendar: '<rect width="18" height="18" x="3" y="4" rx="2"/><path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 10h18"/>',
        target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
        inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"/>',
        bot: '<path d="M12 8V4H8"/><rect width="16" height="12" x="4" y="8" rx="2"/><path d="M2 14h2"/><path d="M20 14h2"/><path d="M15 13v2"/><path d="M9 13v2"/>',
        circle: '<circle cx="12" cy="12" r="8"/>',
        sliders: '<path d="M21 4h-7"/><path d="M10 4H3"/><path d="M21 12h-9"/><path d="M8 12H3"/><path d="M21 20h-5"/><path d="M12 20H3"/><path d="M14 2v4"/><path d="M8 10v4"/><path d="M16 18v4"/>',
        send: '<path d="M14.54 21.69a.5.5 0 0 0 .94-.03l6.5-19a.5.5 0 0 0-.64-.64l-19 6.5a.5.5 0 0 0-.02.94l7.93 3.18a2 2 0 0 1 1.11 1.11z"/><path d="m21.85 2.15-10.94 10.94"/>',
        factory: '<path d="M2 20a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V8l-7 5V8l-7 5V4a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2Z"/><path d="M17 18h1"/><path d="M12 18h1"/><path d="M7 18h1"/>',
        "file-text": '<path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
        keyboard: '<path d="M10 8h.01"/><path d="M12 12h.01"/><path d="M14 8h.01"/><path d="M16 12h.01"/><path d="M18 8h.01"/><path d="M6 8h.01"/><path d="M7 16h10"/><path d="M8 12h.01"/><rect width="20" height="16" x="2" y="4" rx="2"/>',
        activity: '<polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/>',
        users: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
        receipt: '<path d="M4 2v20l2-1 2 1 2-1 2 1 2-1 2 1 2-1 2 1V2l-2 1-2-1-2 1-2-1-2 1-2-1-2 1Z"/><path d="M16 8h-6a2 2 0 1 0 0 4h4a2 2 0 1 1 0 4H8"/><path d="M12 17.5v-11"/>',
        calculator: '<rect width="16" height="20" x="4" y="2" rx="2"/><line x1="8" x2="16" y1="6" y2="6"/><line x1="16" x2="16" y1="14" y2="18"/><path d="M16 10h.01"/><path d="M12 10h.01"/><path d="M8 10h.01"/><path d="M12 14h.01"/><path d="M8 14h.01"/><path d="M12 18h.01"/><path d="M8 18h.01"/>',
        shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/>',
        timer: '<line x1="10" x2="14" y1="2" y2="2"/><line x1="12" x2="15" y1="14" y2="11"/><circle cx="12" cy="14" r="8"/>',
        flag: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><line x1="4" x2="4" y1="22" y2="15"/>',
        "bell-ring": '<path d="M10.268 21a2 2 0 0 0 3.464 0"/><path d="M22 8c0-2.3-.8-4.3-2-6"/><path d="M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326"/><path d="M4 2C2.8 3.7 2 5.7 2 8"/>',
        stethoscope: '<path d="M11 2v2"/><path d="M5 2v2"/><path d="M5 3H4a2 2 0 0 0-2 2v4a6 6 0 0 0 12 0V5a2 2 0 0 0-2-2h-1"/><path d="M8 15a6 6 0 0 0 12 0v-3"/><circle cx="20" cy="10" r="2"/>',
        "book-open": '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/>',
        gauge: '<path d="m12 14 4-4"/><path d="M3.34 19a10 10 0 1 1 17.32 0"/>',
        "hard-hat": '<path d="M10 10V5a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1v5"/><path d="M14 6a6 6 0 0 1 6 6v3"/><path d="M4 15v-3a6 6 0 0 1 6-6"/><rect x="2" y="15" width="20" height="4" rx="1"/>',
        shuffle: '<path d="m18 14 4 4-4 4"/><path d="m18 2 4 4-4 4"/><path d="M2 18h1.973a4 4 0 0 0 3.3-1.7l5.454-8.6a4 4 0 0 1 3.3-1.7H22"/><path d="M2 6h1.972a4 4 0 0 1 3.6 2.2"/><path d="M22 18h-6.041a4 4 0 0 1-3.3-1.8l-.359-.45"/>',
        minus: '<path d="M5 12h14"/>',
        "check-circle": '<circle cx="12" cy="12" r="10"/><path d="m9 12 2 2 4-4"/>',
        "x-circle": '<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>'
    };
    /* opts: { size: px, fill: true, cls: "extra" } */
    function icon(name, opts) {
        var o = opts || {}, s = o.size || 16, p = ICONS[name];
        if (!p) { return ""; }
        return '<svg class="lk-i' + (o.fill ? " fill" : "") + (o.cls ? " " + o.cls : "") + '" width="' + s + '" height="' + s +
            '" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' + p + "</svg>";
    }
    /* Static markup: <span data-icon="sparkles" data-size="14"></span> */
    function hydrate(root) {
        Array.prototype.forEach.call((root || document).querySelectorAll("[data-icon]"), function (el) {
            el.innerHTML = icon(el.getAttribute("data-icon"), { size: +el.getAttribute("data-size") || 16, fill: el.hasAttribute("data-fill") });
        });
    }
    /* Follow an agent run in the shared "Agent run" side pane (lam_/html/agentrun.html) */
    function runPane(title, lead, filter, since) {
        var sp = X().App && X().App.sidePanes;
        if (!sp || !sp.createPane) { return; }
        var d = JSON.stringify({ title: title, lead: lead, filter: filter, since: since });
        var ex = sp.getPane && sp.getPane("lamrun");
        (ex ? Promise.resolve(ex) : sp.createPane({ title: "Agent run", paneId: "lamrun", canClose: true, width: 420 })).then(function (p) {
            sp.state = 1;
            return p.navigate({ pageType: "webresource", webresourceName: "lam_/html/agentrun.html", data: d });
        }).catch(function () { /* the page still shows progress */ });
    }
    /* Wire a list of {label, cls, icon, fn} into a container of lk-btn buttons */
    function buttons(el, list) {
        el.innerHTML = "";
        list.forEach(function (a) {
            var b = document.createElement("button");
            b.className = "lk-btn " + (a.cls || "");
            b.innerHTML = (a.icon ? icon(a.icon, { size: 14 }) + " " : "") + esc(a.label);
            b.onclick = a.fn;
            el.appendChild(b);
        });
    }
    /* Human-in-the-loop review of one lam_agentaction row: Accept / Modify / Reject inline, with a reason for Modify and Reject.
       Suggestions that a business command decides (PO board, Release, Accept & Schedule) point there instead, so the decision on
       the record always matches what actually happened. opts: { here: id of the record the page is on, onChange: fn(action) } */
    var HD = { none: 520000000, Accepted: 520000001, Modified: 520000002, Rejected: 520000003 };
    var HDNAME = { 520000000: "Touchless", 520000001: "Accepted", 520000002: "Modified", 520000003: "Rejected" };
    var ROUTES = [
        { agent: 520000000, ref: "_lam_booking_value", text: "Decided on the PO board", go: function (a) { page("pointake", { id: a._lam_booking_value }); } },
        { agent: 520000005, ref: "_lam_workorder_value", text: "Decided when you Release the install plan", go: function (a) { open("msdyn_workorder", a._lam_workorder_value); } },
        { agent: 520000006, ref: "_lam_workorder_value", name: /^WO Generation/, text: "Decided when you Accept & Schedule the work order",
            go: function (a) { open("msdyn_workorder", a._lam_workorder_value); } }
    ];
    var REVIEW_COLS = "lam_agentactionid,lam_name,lam_agent,lam_humandecision,lam_reviewnote,_lam_booking_value,_lam_workorder_value,_lam_incident_value,modifiedon,_modifiedby_value";
    function me() { try { return X().Utility.getGlobalContext().userSettings.userName; } catch (e) { return "you"; } }
    function review(el, a, opts) {
        opts = opts || {};
        var hd = a.lam_humandecision, route = null;
        ROUTES.forEach(function (r) { if (!route && r.agent === a.lam_agent && a[r.ref] && (!r.name || r.name.test(a.lam_name || ""))) { route = r; } });
        el.className = "lk-review";
        if (hd != null) {
            var nm = HDNAME[hd] || fv(a, "lam_humandecision"), t = hd === HD.Rejected ? "bad" : hd === HD.Modified ? "warn" : "ok";
            var who = a._mine ? me() : fv(a, "_modifiedby_value");
            el.innerHTML = '<div class="lk-row"><span class="lk-pill ' + t + '">' + icon(hd === HD.none ? "zap" : hd === HD.Rejected ? "x" : hd === HD.Modified ? "pencil" : "check", { size: 12 }) +
                esc(nm) + '</span><span class="lk-small lk-faint lk-grow">' + (hd === HD.none ? "No human step needed" : esc((who ? "by " + who + " \u00b7 " : "") + (a._mine ? "just now" : ago(a.modifiedon)))) +
                '</span>' + (a._mine && hd !== HD.none ? '<button class="lk-btn sm ghost" data-r="undo">' + icon("undo", { size: 13 }) + " Undo</button>" : "") + '</div>' +
                (a.lam_reviewnote ? '<div class="note">' + esc(a.lam_reviewnote) + '</div>' : "");
        } else if (route) {
            el.innerHTML = '<div class="lk-row"><span class="lk-pill warn">' + icon("clock", { size: 12 }) + 'Awaiting you</span><span class="lk-small lk-muted lk-grow">' + esc(route.text) + '</span>' +
                (opts.here && opts.here === a[route.ref] ? "" : '<button class="lk-btn sm ghost" data-r="go">Open ' + icon("chevron-right", { size: 13 }) + '</button>') + '</div>';
        } else {
            el.innerHTML = '<div class="lk-row"><span class="lk-small lk-muted lk-grow">Your call</span>' +
                '<button class="lk-btn sm primary" data-r="Accepted">' + icon("check", { size: 13 }) + ' Accept</button>' +
                '<button class="lk-btn sm" data-r="Modified">' + icon("pencil", { size: 13 }) + ' Modify</button>' +
                '<button class="lk-btn sm danger" data-r="Rejected">' + icon("x", { size: 13 }) + ' Reject</button></div>' +
                '<div class="why" hidden><textarea class="lk-input" rows="2"></textarea><div class="lk-row" style="margin-top:8px;justify-content:flex-end">' +
                '<button class="lk-btn sm ghost" data-r="cancel">Cancel</button><button class="lk-btn sm primary" data-r="save" disabled>Save</button></div></div>';
        }
        var pick = null;
        function save(dec, note) {
            el.classList.add("busy");
            var body = { lam_humandecision: dec == null ? null : HD[dec], lam_reviewnote: note || null };
            return X().WebApi.updateRecord("lam_agentaction", a.lam_agentactionid, body).then(function () {
                a.lam_humandecision = body.lam_humandecision; a.lam_reviewnote = body.lam_reviewnote; a._mine = dec != null;
                toast(dec == null ? "Decision undone" : dec + " \u00b7 recorded on the agent action");
                review(el, a, opts);
                if (opts.onChange) { opts.onChange(a); }
            }, function (e) { el.classList.remove("busy"); toast(e.message, 5000); });
        }
        Array.prototype.forEach.call(el.querySelectorAll("[data-r]"), function (b) {
            b.onclick = function (ev) {
                ev.stopPropagation();
                var r = b.getAttribute("data-r"), why = el.querySelector(".why"), ta = why && why.querySelector("textarea");
                if (r === "go") { route.go(a); }
                else if (r === "undo") { save(null, null); }
                else if (r === "Accepted") { save("Accepted", null); }
                else if (r === "Modified" || r === "Rejected") {
                    pick = r; why.hidden = false; el.classList.toggle("rej", r === "Rejected");
                    ta.placeholder = r === "Modified" ? "What did you change? The agent learns from this." : "Why reject it? The agent learns from this.";
                    ta.focus();
                    ta.oninput = function () { why.querySelector('[data-r="save"]').disabled = !ta.value.trim(); };
                    ta.onkeydown = function (k) { if (k.key === "Enter" && (k.ctrlKey || k.metaKey) && ta.value.trim()) { save(pick, ta.value.trim()); } if (k.key === "Escape") { why.hidden = true; } };
                }
                else if (r === "cancel") { why.hidden = true; ta.value = ""; }
                else if (r === "save") { save(pick, ta.value.trim()); }
            };
        });
    }
    if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", function () { hydrate(); }); } else { hydrate(); }
    return { X: X, esc: esc, fv: fv, param: param, data: data, recordId: recordId, money: money, day: day, ago: ago, $: $,
        toast: toast, closeDialog: closeDialog, open: open, get: get, page: page, approval: approval, LOG: LOG, LOGTONE: LOGTONE, tone: tone, icon: icon, hydrate: hydrate,
        runPane: runPane, buttons: buttons, review: review, REVIEW_COLS: REVIEW_COLS };
}());

/* Read-only, version-labelled history shared by the services Proposal and Contract Desk. */
var LQH = (function () {
  "use strict";
  var narrative = ["lam_propsummary", "lam_propscope", "lam_propvalue", "lam_propassumptions"];
  function version(q) { return /^(.*)_v([1-9]\d*)$/.exec(q.lam_quoteversionid || ""); }
  function all(entity, query) {
    return LK.X().WebApi.retrieveMultipleRecords(entity, query, 5000).then(function (r) {
      return r.nextLink ? all(entity, "?" + r.nextLink.split("?")[1]).then(function (rest) { return r.entities.concat(rest); }) : r.entities;
    });
  }
  function load(q) {
    var v = version(q), id = q.quoteid || LK.recordId();
    var family = v && q._opportunityid_value && q._customerid_value ? all("quote",
      "?$select=quoteid,lam_quoteversionid,_opportunityid_value,_customerid_value,totalamount,paymenttermscode,createdon,lam_quoterelease,lam_quotereleasedby,lam_quotereleasedon," +
      "lam_proposalstatus,lam_proposaldata," + narrative.join(",") + "&$filter=startswith(lam_quoteversionid,'" + v[1].replace(/'/g, "''") +
      "_v') and _opportunityid_value eq " + q._opportunityid_value + " and _customerid_value eq " + q._customerid_value) : Promise.resolve([q]);
    return family.then(function (rows) {
      rows = rows.filter(function (r) {
        var rv = version(r);
        return r.quoteid === id || (v && rv && rv[1] === v[1] && r._opportunityid_value === q._opportunityid_value && r._customerid_value === q._customerid_value);
      });
      if (!rows.some(function (r) { return r.quoteid === id; })) { rows.push(Object.assign({ quoteid: id }, q)); }
      rows.sort(function (a, b) { return Number((version(b) || [])[2] || 0) - Number((version(a) || [])[2] || 0); });
      function filter(field) { return rows.map(function (r) { return field + " eq " + r.quoteid; }).join(" or "); }
      return Promise.all([
        all("annotation", "?$select=annotationid,_objectid_value,subject,notetext,filename,isdocument,createdon&$filter=(" + filter("_objectid_value") + ")&$orderby=createdon desc"),
        all("lam_integrationlog", "?$select=lam_integrationlogid,_lam_quote_value,lam_operation,lam_logstatus,lam_businessstate,createdon&$filter=(" + filter("_lam_quote_value") + ")&$orderby=createdon desc"),
        all("quotedetail", "?$select=_quoteid_value,lam_equipmentids,lam_waterfall&$filter=(" + filter("_quoteid_value") + ")")
      ]).then(function (r) { return { versions: rows, notes: r[0], events: r[1], lines: r[2] }; });
    });
  }
  function carry(q, snapshot, versions) {
    if (q.lam_proposaldata) { return q; }
    var v = version(q);
    if (!v) { return q; }
    var source = versions.filter(function (r) {
      var rv = version(r);
      return rv && rv[1] === v[1] && Number(rv[2]) < Number(v[2]) &&
        r._opportunityid_value === q._opportunityid_value && r._customerid_value === q._customerid_value &&
        narrative.some(function (key) { return !!r[key]; });
    }).sort(function (a, b) { return Number(version(b)[2]) - Number(version(a)[2]); })[0];
    if (!source) { return q; }
    var draft = Object.assign({}, q);
    narrative.forEach(function (key) { draft[key] = source[key] || ""; });
    draft.lam_proposalstatus = 520000000;
    draft.lam_proposaldata = JSON.stringify(Object.assign({}, snapshot, {
      path: "Carried forward", carriedFrom: source.lam_quoteversionid, reviewRequired: true
    }));
    return draft;
  }
  function pre(text) { return '<pre style="white-space:pre-wrap;overflow-wrap:anywhere;font:inherit">' + LK.esc(text || "") + "</pre>"; }
  function proposal(q) {
    var h = narrative.map(function (key, i) {
      return q[key] ? "<b>" + ["Executive summary", "Scope", "Value", "Assumptions"][i] + "</b>" + pre(q[key].replace("[[TABLE]]", "")) : "";
    }).join("");
    if (q.lam_proposaldata) {
      try {
        var data = JSON.parse(q.lam_proposaldata);
        h += "<div>Saved proposal snapshot: " + LK.esc(data.terms || "") + " &middot; " + LK.money(data.total) + "</div>" +
          '<table style="width:100%"><tr><th>Tool</th><th>Service</th><th>Start</th><th>End</th><th>Amount</th></tr>' +
          (data.lines || []).map(function (l) { return "<tr><td>" + LK.esc(l.eq) + "</td><td>" + LK.esc(l.product) + "</td><td>" +
            LK.esc(l.start) + "</td><td>" + LK.esc(l.end) + "</td><td>" + LK.money(l.price) + "</td></tr>"; }).join("") + "</table>";
      } catch (e) { h += "<div>Saved proposal snapshot could not be parsed.</div>" + pre(q.lam_proposaldata); }
    }
    return h;
  }
  function render(selector, q, data) {
    var box = LK.$(selector), esc = LK.esc;
    box.innerHTML = '<details class="lk-card" style="padding:14px 16px;margin-top:12px"><summary style="cursor:pointer;font-weight:600">Quote history &amp; documents &middot; ' +
      data.versions.length + ' version(s)</summary><div class="lk-small lk-muted" style="margin:8px 0">Shared history for this quote family. Evidence remains on its original version; past releases do not approve or release the current quote.</div>' +
      '<button class="lk-btn" data-history-refresh>Refresh history</button>' +
      data.versions.map(function (v) {
        var id = v.quoteid, notes = data.notes.filter(function (n) { return n._objectid_value === id; });
        var events = data.events.filter(function (e) { return e._lam_quote_value === id; });
        var checks = data.lines.filter(function (l) { return l._quoteid_value === id && l.lam_waterfall; });
        return '<details style="margin-top:12px"><summary style="cursor:pointer"><b>' + esc(v.lam_quoteversionid) + "</b> &middot; " + LK.money(v.totalamount) +
          " &middot; " + esc(LK.fv(v, "paymenttermscode")) + (id === (q.quoteid || LK.recordId()) ? " &middot; Current record" : " &middot; Historical version") + "</summary>" +
          '<div class="lk-small lk-muted" style="margin:8px 0">Quote Approver: ' + esc(LK.fv(v, "lam_quoterelease") || "Not released") +
          (v.lam_quotereleasedby ? " by " + esc(v.lam_quotereleasedby) + " on " + esc(LK.day(v.lam_quotereleasedon)) : "") + "</div>" +
          proposal(v) +
          "<h4>Saved notes and documents</h4>" + (notes.map(function (n) {
            return "<div><b>" + esc(n.subject || n.filename || "Note") + "</b> &middot; " + esc(LK.day(n.createdon)) + pre(n.notetext) +
              (n.isdocument ? '<button class="lk-btn" data-history-note="' + esc(n.annotationid) + '">Download ' + esc(n.filename || "document") + "</button>" : "") + "</div>";
          }).join("") || '<div class="lk-small lk-muted">No saved notes or documents on this version.</div>') +
          "<h4>Pricing and check evidence</h4>" + (checks.map(function (l) {
            return "<details><summary>" + esc(l.lam_equipmentids || "Line evidence") + "</summary>" + pre(l.lam_waterfall) + "</details>";
          }).join("") || '<div class="lk-small lk-muted">No stored check evidence on this version.</div>') +
          "<h4>Integration events</h4>" + (events.map(function (e) {
            return '<div style="padding:6px 0;border-bottom:1px solid var(--line)"><b>' + esc(e.lam_operation) + "</b> &middot; " + esc(LK.fv(e, "lam_logstatus")) +
              " &middot; " + esc(LK.day(e.createdon)) + pre(e.lam_businessstate) + "</div>";
          }).join("") || '<div class="lk-small lk-muted">No integration events on this version.</div>') + "</details>";
      }).join("") + '<div data-history-error class="lk-small"></div></details>';
    box.querySelector("[data-history-refresh]").onclick = function () { mount(selector, q); };
    Array.prototype.forEach.call(box.querySelectorAll("[data-history-note]"), function (button) {
      button.onclick = function () {
        LK.X().WebApi.retrieveRecord("annotation", button.getAttribute("data-history-note"), "?$select=documentbody,filename,mimetype").then(function (note) {
          if (!note.documentbody) { throw new Error("The saved document has no attachment content."); }
          return LK.X().Navigation.openFile({ fileContent: note.documentbody, fileName: note.filename, mimeType: note.mimetype }, { openMode: 2 });
        }).catch(function (e) { box.querySelector("[data-history-error]").textContent = "Document download failed: " + e.message; });
      };
    });
  }
  function mount(selector, q) {
    var box = LK.$(selector);
    box.innerHTML = '<div class="lk-small">Loading quote history...</div>';
    return load(q).then(function (data) { render(selector, q, data); }, function (e) { failure(selector, q, e); });
  }
  function failure(selector, q, e) {
    var box = LK.$(selector);
    box.innerHTML = '<div class="lk-card" style="padding:14px">Quote history could not be loaded: ' + LK.esc(e.message) +
      ' <button class="lk-btn" data-history-retry>Retry</button></div>';
    box.querySelector("[data-history-retry]").onclick = function () { mount(selector, q); };
  }
  return { load: load, carry: carry, render: render, mount: mount, failure: failure };
}());
