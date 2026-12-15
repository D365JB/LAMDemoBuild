/* Lam Research demo - POC gap package s5a: Scenario 5 close-out on the Work order "Overview" tab (lam_/html/workorder.html).
   Service WO: entitlement check-in + service-level timer, work package (procedure, service history, similar work), shift pass-down,
   engineer debrief (labor, parts, travel, expenses once), scheduling override with guard, extra-scope deny, entitlement review,
   service report, customer signature, core return and closure. Install WO: install record, pre-shipment shortages against tasks,
   progress vs plan, Workday labour demand, goods receipt rule, acceptance vs as-shipped, portal visibility case, macro-schedule.
   Every action writes a Field Service Agent integration log (lam_integrationlog) that the integration service runs. */
var S5A = (function () {
    "use strict";
    var FSAGENT = 520000018, seq = 0;
    var SIGN = { 520000000: "Not required", 520000001: "Open", 520000002: "Signed" };
    var CLOSED = 690970004, COMPLETED = 690970003;
    var KG = { "853-55120-001": 32, "831-87374-086": 41, "P-10001": 38 };
    var SLH = { "Machine Down": 4, "Expedite": 24, "Standard": 72 };
    var WOX = "lam_customersignoff,lam_signedby,lam_corereturn,lam_lamstatus,lam_travelhours,lam_otherexpenses,lam_signoffrequired,lam_servicelevel,lam_costlimit";

    function E(s) { return LK.esc(s); }
    function q(e, s) { return LK.get(e, s).catch(function () { return []; }); }
    function one(e, id, s) { return id ? LK.X().WebApi.retrieveRecord(e, id, s).catch(function () { return {}; }) : Promise.resolve({}); }
    function pill(t, tone, ic) { return '<span class="lk-pill ' + (tone || "") + '">' + (ic ? LK.icon(ic, { size: 12 }) : "") + E(t) + "</span>"; }
    function card(title, ic, inner, hl, id) {
        return '<div class="lk-card ' + (hl || "") + '"' + (id ? ' id="' + id + '"' : "") + ' style="margin-top:12px"><div class="lk-row" style="margin-bottom:8px">' +
            LK.icon(ic, { size: 16 }) + '<b class="lk-grow">' + E(title) + "</b></div>" + inner + "</div>";
    }
    function kv(rows) {
        return '<div class="lk-kv">' + rows.filter(function (r) { return r[1] !== "" && r[1] != null; }).map(function (r) {
            return "<div><span class=\"lk-muted\">" + E(r[0]) + "</span> " + (r[2] ? r[1] : E(r[1])) + "</div>";
        }).join("") + "</div>";
    }

    /* run a Field Service Agent operation through the integration log and wait for the outcome */
    var last = {};
    function run(wid, op, request, label, done) {
        LK.toast(label || ("Running " + op + "..."));
        var body = { lam_name: "Field Service Agent " + op, lam_system: FSAGENT, lam_operation: op, lam_direction: 520000000, lam_logstatus: 520000000,
            lam_retrycount: 0, lam_businessstate: label || op, lam_request: JSON.stringify(request || {}) };
        if (wid) { body["lam_workorder@odata.bind"] = "/msdyn_workorders(" + wid + ")"; }
        var out = document.getElementById("s5a-out");
        if (out) { out.innerHTML = '<div class="lk-card"><span class="lk-pill info">' + LK.icon("refresh", { size: 12 }) + E(op) + "</span> " + E(label || "") + "</div>"; }
        return LK.X().WebApi.createRecord("lam_integrationlog", body).then(function (r) {
            var t0 = Date.now();
            return new Promise(function (res) {
                (function poll() {
                    one("lam_integrationlog", r.id, "?$select=lam_logstatus,lam_businessstate,lam_response").then(function (g) {
                        /* the Debrief wrapper appends its EHS / Teamcenter / core-return summary just after the base debrief completes */
                        var pending = op === "Debrief" && g.lam_logstatus === 520000004 && !/Confirmed by/.test(g.lam_businessstate || "") && Date.now() - t0 < 60000;
                        if (!pending && (g.lam_logstatus === 520000004 || g.lam_logstatus === 520000002 || Date.now() - t0 > 180000)) { res(g); } else { setTimeout(poll, 2000); }
                    });
                })();
            });
        }).then(function (g) {
            var ok = g.lam_logstatus === 520000004, rs = {};
            try { rs = JSON.parse(g.lam_response || "{}") || {}; } catch (e) { rs = {}; }
            var kid = String(rs.articleId || (rs.kb && rs.kb.articleId) || "").replace(/[^0-9a-fA-F-]/g, "");
            var msg = E(g.lam_businessstate || "(still running)");
            if (ok && kid) { msg = msg.replace(/knowledge candidate/, '<a href="#" onclick="LK.open(\'knowledgearticle\',\'' + kid + '\');return false">knowledge candidate</a>'); }
            last = { wid: wid, html: '<div class="lk-card ' + (ok ? "hl-ok" : "hl-bad") + '"><div class="lk-row">' + LK.icon(ok ? "check-circle" : "x-circle", { size: 16 }) +
                "<b>" + E(op) + (ok ? " done" : " blocked") + '</b></div><div style="margin-top:6px">' + msg + "</div></div>" };
            out = document.getElementById("s5a-out");
            if (out) { out.innerHTML = last.html; }
            if (done) { done(g, ok); }
        }, function (e) { LK.toast(e.message, 5000); });
    }

    function render(d, fc, Lam, rerender) {
        var my = ++seq, w = d.w, wid = w.msdyn_workorderid || LK.recordId();
        var type = LK.fv(w, "_msdyn_workordertype_value"), install = type === "Tool Install";
        var refresh = function () { if (fc && fc.data) { fc.data.refresh(false).then(rerender, rerender); } else { rerender(); } };
        var host = document.getElementById("s5a");
        if (!host) { host = document.createElement("div"); host.id = "s5a"; document.getElementById("body").appendChild(host); }
        Promise.all([
            one("msdyn_workorder", wid, "?$select=" + WOX),
            one("msdyn_agreement", w._msdyn_agreement_value, "?$select=lam_contractnumber,lam_contracttype,lam_signoffrequired,lam_signoffsignerrole,lam_servicelevel"),
            one("incident", w._msdyn_servicerequest_value, "?$select=lam_caseid,lam_casetype,lam_alarmtime,createdon,lam_urgency,statecode,title"),
            one("msdyn_customerasset", w._msdyn_customerasset_value, "?$select=msdyn_name,lam_equipmentid,lam_configasshipped,lam_configasmaintained,lam_asmaintainedbom," +
                "lam_asshippedbom,lam_warrantyend,lam_installdate,lam_toolstatus,_msdyn_functionallocation_value,_msdyn_account_value"),
            q("lam_integrationlog", "?$select=lam_operation,lam_logstatus,lam_businessstate,lam_request,lam_response,createdon&$filter=_lam_workorder_value eq " + wid +
                "&$orderby=createdon desc&$top=60"),
            q("annotation", "?$select=annotationid,subject,notetext,createdon,filename&$filter=_objectid_value eq " + wid + "&$orderby=createdon desc&$top=30")
        ]).then(function (r) {
            if (my !== seq) { return; }
            var x = { w: w, d: d, ext: r[0], agr: r[1], cs: r[2], asset: r[3], logs: r[4], notes: r[5], wid: wid, refresh: refresh };
            x.log = function (op) { return x.logs.filter(function (g) { return g.lam_operation === op; })[0]; };
            x.okLog = function (op) { return x.logs.filter(function (g) { return g.lam_operation === op && g.lam_logstatus === 520000004; })[0]; };
            x.signrule = signrule(x, install);
            var h = '<div id="s5a-out">' + (last.wid === wid ? last.html : "") + "</div>";
            if (install && w._msdyn_parentworkorder_value) { h += phaseCard(x); }
            else if (install) { h += installCards(x); }
            else { h += serviceCards(x); }
            if (!w._msdyn_parentworkorder_value) { h += closeCard(x); }
            host.innerHTML = '<div class="sect"><div class="lk-eyebrow">Execution &amp; close-out</div><span class="lk-small lk-faint">Field Service Agent \u00b7 Lam rules</span></div>' + h;
            wire(x, install);
        });
    }

    /* -------- sign-off rule (the server applies the same rule; shown here so the user sees why) */
    function signrule(x, install) {
        var g = x.agr || {};
        if (g.lam_contracttype === 520000001) { return { req: false, why: "Results-based contract " + g.lam_contractnumber + ": closes without individual sign-off" }; }
        if (g.lam_signoffrequired) { return { req: true, role: g.lam_signoffsignerrole || "Equipment Manager", why: "Contract " + g.lam_contractnumber + " requires customer sign-off" }; }
        if (install) { return { req: true, role: "Equipment Manager", why: "Tool install: customer acceptance sign-off" }; }
        if (x.w.lam_billingbasis === 520000002 || x.w.lam_billingbasis === 520000003) { return { req: true, role: "Equipment Manager", why: "Billable work: customer signs before invoicing" }; }
        return { req: false, why: g.lam_contractnumber ? "Contract " + g.lam_contractnumber + " does not require sign-off" : "No sign-off rule applies" };
    }

    /* -------- service WO */
    function slaHtml(x) {
        var c = x.cs || {};
        if (!c.lam_caseid) { return ""; }
        var urg = LK.fv(c, "lam_urgency") || "Standard";
        var m = /(\d+)\s*(h|hours?)\b/.exec((x.agr && x.agr.lam_servicelevel) || "");
        var hrs = m ? +m[1] : (SLH[urg] || 72);
        var t0 = new Date(c.lam_alarmtime || c.createdon).getTime(), due = t0 + hrs * 36e5;
        var bk = (x.d.bks || []).filter(function (b) { return (b.name || "").indexOf("COBOT") < 0; }).sort(function (a, b) { return a.starttime < b.starttime ? -1 : 1; })[0];
        var on = bk ? new Date(bk.starttime).getTime() : null;
        var met = on ? on <= due : Date.now() <= due;
        var left = (due - Date.now()) / 36e5;
        var done = x.w.msdyn_systemstatus === COMPLETED || x.w.msdyn_systemstatus === CLOSED;
        return '<div class="lk-row wrap" style="gap:8px">' + pill("SL " + urg + " " + hrs + " h", "info", "timer") +
            pill(on ? ("On site " + new Date(on).toISOString().slice(11, 16) + " UTC vs due " + new Date(due).toISOString().slice(5, 16).replace("T", " ") + ": " + (met ? "MET" : "AT RISK"))
                : "Due " + new Date(due).toISOString().slice(5, 16).replace("T", " ") + " UTC", met ? "ok" : "bad", met ? "check" : "alert-triangle") +
            (done ? "" : pill(left >= 0 ? (left.toFixed(1) + " h left on the response clock") : ("Response clock overdue " + (-left).toFixed(1) + " h"), left >= 0 ? "" : "bad", "clock")) +
            '<span class="lk-small lk-faint">Clock from ' + E(c.lam_alarmtime ? "alarm" : "case") + " " + E(c.lam_caseid) + "</span></div>";
    }

    function serviceCards(x) {
        var w = x.w, h = "", alarm = (x.cs || {}).lam_casetype === 520000005, done = w.msdyn_systemstatus === COMPLETED || w.msdyn_systemstatus === CLOSED;
        var ce = x.log("ConfirmEntitlement");
        h += card("At the tool: service level and entitlement check-in", "shield-check",
            slaHtml(x) + '<div style="margin-top:8px">' + (ce ? '<span class="lk-pill ' + (ce.lam_logstatus === 520000004 ? "ok" : "bad") + '">Check-in</span> ' + E(ce.lam_businessstate)
                : '<span class="lk-muted">Entitlement is re-confirmed for the tool when the engineer checks in.</span>') + '</div><div class="lk-row" id="s5a-ce" style="margin-top:8px"></div>',
            ce && ce.lam_logstatus === 520000004 ? "hl-ok" : "");
        if (w.lam_entitlementstatus === 520000002) {
            h += card("Coverage unresolved: entitlement review", "alert-triangle",
                '<div>' + E(w.lam_customerauth || "Held for entitlement review") + '</div><div class="lk-small lk-muted" style="margin-top:4px">' +
                "The work order is held (not billed, not scheduled) until the service coordinator resolves the coverage.</div>" +
                '<div class="lk-row" id="s5a-er" style="margin-top:8px"></div>', "hl-warn");
        }
        if (w.lam_schedulestatus === 520000001 && w.lam_billingbasis === 520000002) {
            h += card("Extra scope awaiting approval", "pause",
                '<div>' + E(w.lam_customerauth || "") + '</div><div class="lk-small lk-muted" style="margin-top:4px">Approver: Service Manager (task on the case) and the customer (revised PO). ' +
                "If denied, the extra task is held and the original scope continues.</div>" + '<div class="lk-row" id="s5a-scope" style="margin-top:8px"></div>', "hl-warn");
        }
        h += '<div class="lk-grid c2">' + card("Work package", "book-open", '<div id="s5a-wp" class="lk-small lk-muted">Loading procedure and history...</div>') +
            card("Shift pass-down", "users", passdownHtml(x)) + "</div>";
        h += startShiftHtml(x);
        if (!done) {
            h += '<div class="lk-grid c2">' + card("Engineer debrief" + (alarm ? " (break-fix)" : " (labor, parts, travel, expenses)"), "clipboard",
                '<div class="lk-field"><span>Notes / findings</span><textarea class="lk-input" id="s5a-notes" rows="3">' +
                E(alarm ? "Finding: bearing wear on the removed turbo pump. Mounting dampers inspected, no damage. 2-hour vibration soak run after the replacement; vibration within spec."
                    : "Work completed per the work package; tool returned to production.") + '</textarea></div>' +
                '<div class="lk-row" style="gap:8px"><div class="lk-field lk-grow"><span>Travel (h)</span><input class="lk-input" id="s5a-travel" type="number" value="' +
                (x.ext.lam_travelhours != null ? x.ext.lam_travelhours : 4) + '"></div><div class="lk-field lk-grow"><span>Other expenses (USD)</span><input class="lk-input" id="s5a-exp" type="number" value="' +
                (x.ext.lam_otherexpenses != null ? x.ext.lam_otherexpenses : 2000) + '"></div></div><div class="lk-small lk-faint">Captured once; settled against the contract, warranty or the customer PO.</div>' +
                '<div class="lk-row" id="s5a-deb" style="margin-top:8px"></div>') +
                card("Change the assigned engineer", "shuffle",
                    '<div class="lk-row" style="gap:8px"><div class="lk-field lk-grow"><span>Engineer</span><select class="lk-input" id="s5a-res"></select></div>' +
                    '<div class="lk-field" style="width:110px"><span>Shift (h)</span><input class="lk-input" id="s5a-shift" type="number" value="0"></div></div>' +
                    '<div class="lk-small lk-faint">Guard: skill, export control, site badge, availability and the cobot for heavy parts; shows the service-level impact.</div>' +
                    '<div class="lk-row" id="s5a-ov" style="margin-top:8px"></div>') + "</div>";
        }
        return h;
    }

    /* BS: the incoming engineer's start of shift from the confirmed pass-down */
    function startShiftHtml(x) {
        var cf = x.notes.filter(function (n) { return /^Shift pass-down \(confirmed/.test(n.subject || ""); })[0];
        if (!cf) { return ""; }
        var t = cf.notetext || "", sec = function (k) { return pdSection(t, k); };
        var to = /Handed to: ([^(\n]+?) \(/.exec(t), from = /^Outgoing: ([^.\n]+)/m.exec(t), conf = x.okLog("ConfirmPassdown");
        var who = to ? to[1] : "Incoming engineer";
        var bk = (x.d.bks || []).filter(function (b) { return /\(shift 2\)/.test(b.name || ""); })[0];
        var st = x.notes.filter(function (n) { return /^Start of shift:/.test(n.subject || ""); })[0];
        var when = conf ? new Date(conf.createdon).toISOString().slice(0, 16).replace("T", " ") + " UTC" : LK.day(cf.createdon);
        var body = '<div class="lk-small lk-muted">Handed over by ' + E(from ? from[1] : "the outgoing engineer") + " at " + E(when) + " to " + E(who) +
            (bk ? " \u00b7 booking " + E(bk.name) : "") + "</div>" +
            '<div style="display:grid;grid-template-columns:max-content 1fr;gap:8px 16px;margin-top:8px">' + ["Done", "Open", "Safety", "Next"].map(function (k) {
                return '<div class="lk-muted">' + E(k) + '</div><div>' + (sec(k).map(function (i) { return "<div>" + E(i) + "</div>"; }).join("") || "-") + "</div>";
            }).join("") + "</div>" +
            (st ? '<div style="margin-top:6px">' + pill("Started", "ok", "check") + " " + E((st.notetext || "").split("\n")[0]) + "</div>"
                : '<div class="lk-row" id="s5a-ss" style="margin-top:8px"></div>');
        return card("Start of shift: " + who, "play", body, st ? "hl-ok" : "");
    }

    /* pass-down section items: new layout ("Done" line, then "- item" lines) or the old one ("Done: a; b.") */
    function pdSection(t, k) {
        var m = new RegExp("^" + k + "\\s*\\n((?:- .*(?:\\n|$))+)", "m").exec(t);
        if (m) { return m[1].split("\n").map(function (l) { return l.replace(/^- /, "").trim(); }).filter(Boolean); }
        m = new RegExp("^" + k + ":\\s*(.*)$", "m").exec(t);
        return m ? m[1].replace(/\.$/, "").split(/;\s*/).filter(Boolean) : [];
    }

    function passdownHtml(x) {
        var dr = x.notes.filter(function (n) { return /^Shift pass-down \(draft/.test(n.subject || ""); })[0];
        var cf = x.notes.filter(function (n) { return /^Shift pass-down \(confirmed/.test(n.subject || ""); })[0];
        if (cf) { return '<span class="lk-pill ok">' + LK.icon("check", { size: 12 }) + 'Handed over</span><div class="aiout" style="margin-top:6px;white-space:pre-line">' + E(cf.notetext) + "</div>"; }
        if (dr) {
            return '<span class="lk-pill ai">' + LK.icon("sparkles", { size: 12 }) + 'Draft from WO activity - confirm</span><textarea class="lk-input" id="s5a-pd" rows="6" style="margin-top:6px">' +
                E(dr.notetext) + '</textarea><div class="lk-row" style="gap:8px;margin-top:6px"><div class="lk-field lk-grow"><span>Incoming engineer</span>' +
                '<select class="lk-input" id="s5a-inc"></select></div></div><div class="lk-row" id="s5a-pdb" style="margin-top:8px"></div>';
        }
        return '<div class="lk-muted">At shift end the agent drafts the pass-down from the work order activity; the outgoing engineer confirms and the incoming engineer starts from it.</div>' +
            '<div class="lk-row" id="s5a-pdb" style="margin-top:8px"></div>';
    }

    /* -------- install WO */
    function installCards(x) {
        var w = x.w, a = x.asset || {}, kids = x.d.kids || [], tasks = x.d.tasks || [];
        var doneK = kids.filter(function (k) { return k.msdyn_systemstatus === COMPLETED || k.msdyn_systemstatus === CLOSED; }).length;
        var pct = kids.length ? Math.round(100 * doneK / kids.length) : 0;
        var sh = x.log("PreShipmentShortage"), shs = [];
        try { shs = JSON.parse(sh.lam_request).shortages || []; } catch (e) { shs = []; }
        var gr = /RECEIVED/.test(w.lam_partshortages || "");
        /* CG: record names open their records (plain text without an id) */
        var to = function (etn, id, t) { return id ? '<a href="#" onclick="LK.open(\'' + etn + "','" + id + '\');return false">' + E(t) + "</a>" : E(t); };
        var site = LK.fv(a, "_msdyn_functionallocation_value");
        var rec = kv([["Tool", to("msdyn_customerasset", a.msdyn_customerassetid || w._msdyn_customerasset_value, (a.msdyn_name || "") + " (" + (a.lam_equipmentid || "") + ")"), 1],
            ["Configuration (as shipped)", a.lam_configasshipped || ""],
            ["Site", site ? to("msdyn_functionallocation", a._msdyn_functionallocation_value, site) : "", 1], ["Target window", LK.day(w.lam_moveindate || w.msdyn_timefrompromised) + " \u2013 " + LK.day(w.msdyn_datewindowend)],
            ["Entitlement", to("entitlement", w._lam_entitlement_value, (LK.fv(w, "lam_entitlementstatus") || "Warranty") + (a.lam_warrantyend ? " to " + LK.day(a.lam_warrantyend) : "") + " (from shipment)"), 1],
            ["As-maintained", a.lam_configasmaintained ? a.lam_configasmaintained + " (accepted " + LK.day(a.lam_installdate) + ")" : "not yet accepted"]]);
        var sht = shs.length ? shs.map(function (s) {
            var t = tasks.filter(function (k) { return ("Step " + k.msdyn_lineorder) === (s.neededForTask || "").split(":")[0]; })[0];
            var got = gr && s.part === "716-98900-001";
            var tk = t ? kids.filter(function (k) { return new RegExp(" - Task " + t.msdyn_lineorder + ":").test(k.msdyn_workordersummary || ""); })[0] : null;
            return '<div class="cand"><div class="ic ' + (got ? "ok" : "warn") + '">' + LK.icon(got ? "check" : "package", { size: 12 }) + '</div><div class="lk-grow"><b data-s5pn="' + E(s.part) + '">' + E(s.part) + "</b> " + E(s.description) +
                '<div class="why">' + E(s.neededForTask) + (t ? " \u2192 " + (tk ? to("msdyn_workorder", tk.msdyn_workorderid, "task " + t.msdyn_name) : to("msdyn_workorderservicetask", t.msdyn_workorderservicetaskid, "task " + t.msdyn_name)) : "") + " \u00b7 projected ship " + E(s.projectedShipDate) + (got ? " \u00b7 RECEIVED" : "") + "</div></div></div>";
        }).join("") : '<div class="lk-muted">No pre-shipment shortages.</div>';
        var pns = shs.map(function (s) { return s.part; }).filter(Boolean), som = /\bSO (\d{6,})/.exec((sh && sh.lam_businessstate) || "");
        Promise.all([pns.length ? q("product", "?$select=productid,productnumber&$filter=" + pns.map(function (p) { return "productnumber eq '" + String(p).replace(/'/g, "''") + "'"; }).join(" or ")) : [],
            som ? q("salesorder", "?$select=salesorderid&$filter=name eq 'Order " + som[1] + "'&$top=1") : []]).then(function (r) {
            r[0].forEach(function (p) {
                Array.prototype.forEach.call(document.querySelectorAll("[data-s5pn]"), function (el) {
                    if (el.getAttribute("data-s5pn") === p.productnumber) { el.innerHTML = to("product", p.productid, p.productnumber); }
                });
            });
            var el = document.getElementById("s5a-so");
            if (el && r[1].length) { el.innerHTML = to("salesorder", r[1][0].salesorderid, som[0]); }
        });
        var perTask = kids.some(function (k) { return / phase \d+ - Task \d+:/.test(k.msdyn_workordersummary || ""); });
        var prog = '<div class="lk-row" style="gap:10px"><div class="big">' + pct + '%</div><div class="lk-grow lk-small">' + doneK + " of " + kids.length +
            (perTask ? " task" : " phase") + " work orders complete \u00b7 " + tasks.length + " planned tasks" + (x.okLog("WorkforceDemand") ? " \u00b7 labour demand in Workday Adaptive" : "") +
            '<div class="lim"><i style="width:' + pct + '%"></i></div></div></div>';
        var rp = (x.notes || []).filter(function (n) { return /^Re-plan /.test(n.subject || ""); }), rst = LK.fv(w, "lam_schedulestatus") || "";
        var lastLog = x.log("ReleaseSchedule"), blocked = lastLog && lastLog.lam_logstatus === 520000002 && /NOT approved/.test(lastLog.lam_businessstate || "") ? lastLog : null;
        var replan = rp.length ? card("Re-plan after a " + (/move-in/.test(rp[0].subject || "") ? "move-in change" : /\(part /.test(rp[0].subject || "") ? "SAP part date change" : "task slip") + " (" + rst + ")", "calendar", rp.slice(0, 3).map(function (n, i) {
            var body = (n.notetext || "").split("\n\n"), conf = /Conflicts: (.+?)\. Approval is blocked/.exec(body[0] || "");
            /* BC: once a later approval released the plan, the proposal-time conflicts are history; do not list them again */
            var rel = x.okLog("ReleaseSchedule"), appr = rel && rel.createdon > n.createdon;
            return '<div style="' + (i ? "margin-top:8px;opacity:.75" : "") + '"><b>' + E(n.subject) + '</b> <span class="lk-small lk-faint">' + LK.ago(n.createdon) + "</span>" +
                '<div class="lk-small" style="margin-top:4px">' + E((body[0] || "").replace(/Conflicts: .+$/, "")) + "</div>" +
                (conf && appr ? '<div style="margin-top:4px">' + pill("Approved " + LK.ago(rel.createdon) + "; " + conf[1].split("; ").length + " conflict(s) at proposal resolved", "ok", "check") + "</div>"
                    : conf ? conf[1].split("; ").map(function (c) { return '<div class="cand"><div class="ic bad">' + LK.icon("alert-triangle", { size: 12 }) + '</div><div class="lk-grow lk-small">' + E(c) + "</div></div>"; }).join("") : "") +
                (body[1] && i === 0 ? '<div class="lk-small lk-faint" style="margin-top:4px;white-space:pre-wrap">' + E(body.slice(1).join("\n").slice(0, 600)) + "</div>" : "") + "</div>";
        }).join("") + (blocked && rst === "Re-plan Proposed" ? '<div class="lk-card hl-bad" style="margin-top:8px;padding:10px">' + LK.icon("lock", { size: 14 }) + " " + E(blocked.lam_businessstate) + "</div>" : "") +
            '<div class="lk-small" style="margin-top:6px">' + (perTask ? "Task" : "Phase") + ' WOs now: ' + kids.map(function (k) { var a = LK.day(k.msdyn_timefrompromised), b = LK.day(k.msdyn_timetopromised); return E(k.msdyn_name) + " " + E(a) + (b !== a ? "\u2013" + E(b) : ""); }).join(" \u00b7 ") + "</div>",
            rst === "Re-plan Proposed" ? "hl-warn" : "") : "";
        return '<div class="lk-grid c2">' + card("Install record (from SAP shipment confirmation)", "truck", rec) +
            card("Pre-shipment shortages (SO BOM check) against install tasks", "package", sht + (sh ? '<div class="lk-small lk-faint" style="margin-top:6px">' + E(sh.lam_businessstate).replace(/\bSO \d{6,}/, function (m) { return '<span id="s5a-so">' + m + "</span>"; }) + "</div>" : ""),
                shs.length && !gr ? "hl-warn" : "") + "</div>" +
            shipCard(x) + card("Progress vs plan", "gauge", prog + '<div class="lk-row wrap" id="s5a-inst" style="margin-top:10px;gap:6px"></div>') + replan + acceptCard(x);
    }

    /* BJ: as-shipped (SAP, simulated) vs installed per position, from release on. Before acceptance the rows come from a read-only
       InstallConfigView log (nothing recorded); after acceptance from the InstallAcceptance log, with match / differs per row. */
    var peeked = {};
    function shipData(x) {
        var parse = function (g) { try { return g ? JSON.parse(g.lam_response || "{}") : {}; } catch (e) { return {}; } };
        var acc = x.okLog("InstallAcceptance"), vw = x.okLog("InstallConfigView"), ra = parse(acc), rv = parse(vw);
        if (ra.positions && (!rv.positions || acc.createdon >= vw.createdon)) { return { r: ra, g: acc, accepted: true }; }
        return rv.positions ? { r: rv, g: vw, accepted: false } : null;
    }
    function shipHtml(x) {
        var s = shipData(x);
        if (!s) { return '<div class="lk-muted">Reading the as-shipped positions from SAP (simulated) and the installed values from the task debriefs...</div>'; }
        var r = s.r, P = r.positions, nOk = P.filter(function (p) { return p.match; }).length;
        var nd = P.filter(function (p) { return p.installedFrom && !/^as-shipped default/.test(p.installedFrom); }).length;
        var td = '<td style="padding:3px 6px;border-bottom:1px solid #edebe9">';
        var head = s.accepted ? (nOk + " of " + P.length + " match, " + (r.confirmed ? "accepted " + LK.day(r.installDate) + ", written to the installed base and Teamcenter"
            : "NOT accepted " + LK.day(s.g.createdon) + ": differences routed to the data steward, baseline not written"))
            : (P.length + " positions \u00b7 " + nd + " recorded by a task debrief, " + (P.length - nd) + " as-shipped default \u00b7 not yet accepted");
        var rows = P.map(function (p) {
            return "<tr>" + td + E(p.position) + "</td>" + td + E(p.asShipped) + "</td>" + td + E(p.asInstalled) + "</td>" + td + '<span class="lk-small lk-faint">' +
                E(p.installedFrom || r.source || "") + "</span></td>" + (s.accepted ? td + pill(p.match ? "Match" : "Differs", p.match ? "ok" : "bad") + "</td>" : "") + "</tr>";
        }).join("");
        return '<div class="lk-small" style="margin-bottom:6px"><b>' + E(head) + "</b><br>As shipped: " + E(r.asShipped || "") + " (SAP as-shipped BOM, simulated; BOM revision " +
            E(r.revision || "-") + ") \u00b7 installed: " + E(r.installed || "") + " (task WO debriefs; the installed base is written only at acceptance) \u00b7 " +
            E(LK.ago(s.g.createdon)) + '</div><div style="max-height:260px;overflow:auto"><table style="width:100%;font-size:12px;border-collapse:collapse;text-align:left"><thead><tr>' +
            "<th>Position / module</th><th>As shipped (SAP)</th><th>Installed</th><th>Installed value from</th>" + (s.accepted ? "<th>Result</th>" : "") +
            "</tr></thead><tbody>" + rows + '</tbody></table></div><div class="lk-row" id="s5a-asbb" style="margin-top:8px"></div>';
    }
    function shipCard(x) {
        if (!(x.d.kids || []).length) { return ""; }
        var s = shipData(x);
        return card("As-shipped vs installed", "layers", '<div id="s5a-asb">' + shipHtml(x) + "</div>",
            s && s.accepted ? (s.r.confirmed ? "hl-ok" : "hl-bad") : "");
    }
    /* quiet read-only refresh: one InstallConfigView log, then redraw only this panel */
    function shipPeek(x) {
        var el = document.getElementById("s5a-asb");
        if (!el) { return; }
        peeked[x.wid] = true;
        LK.X().WebApi.createRecord("lam_integrationlog", { lam_name: "Field Service Agent InstallConfigView", lam_system: FSAGENT, lam_operation: "InstallConfigView",
            lam_direction: 520000000, lam_logstatus: 520000000, lam_retrycount: 0, lam_businessstate: "As-shipped vs installed (read-only)", lam_request: "{}",
            "lam_workorder@odata.bind": "/msdyn_workorders(" + x.wid + ")" }).then(function (c) {
            var t0 = Date.now();
            (function poll() {
                one("lam_integrationlog", c.id, "?$select=lam_operation,lam_logstatus,lam_businessstate,lam_response,createdon").then(function (g) {
                    if (g.lam_logstatus === 520000004) {
                        x.logs = [g].concat(x.logs);
                        var e2 = document.getElementById("s5a-asb");
                        if (e2) { e2.innerHTML = shipHtml(x); shipWire(x); }
                    } else if (g.lam_logstatus !== 520000002 && Date.now() - t0 < 120000) { setTimeout(poll, 2000); }
                });
            })();
        }, function () { });
    }
    function shipWire(x) {
        var b = document.getElementById("s5a-asbb");
        if (b) { LK.buttons(b, [{ label: "Refresh from the task debriefs", icon: "refresh", fn: function () { shipPeek(x); } }]); }
    }

    /* acceptance: per-position comparison, installed (task 8 debrief) vs the as-shipped baseline, same positions as the tool's 3D tab */
    function acceptCard(x) {
        var g = x.log("InstallAcceptance"), r = {};
        try { r = g ? JSON.parse(g.lam_response || "{}") : {}; } catch (e) { r = {}; }
        if (!g) { return ""; }
        if (!r.positions) { return card("Acceptance vs as-shipped", "check-circle", '<div class="lk-small">' + E(g.lam_businessstate || "") + "</div>", g.lam_logstatus === 520000002 ? "hl-bad" : ""); }
        var ok = r.confirmed, nOk = r.positions.filter(function (p) { return p.match; }).length;
        var td = '<td style="padding:3px 6px;border-bottom:1px solid #edebe9">';
        var rows = r.positions.map(function (p) {
            return "<tr>" + td + E(p.position) + "</td>" + td + E(p.asShipped) + "</td>" + td + E(p.asInstalled) + "</td>" + td +
                pill(p.match ? "Match" : "Not confirmed", p.match ? "ok" : "bad") + "</td></tr>";
        }).join("");
        return card("Acceptance vs as-shipped: " + (ok ? "confirmed" : "NOT CONFIRMED") + " (" + nOk + " of " + r.positions.length + " positions match)", "check-circle",
            '<div class="lk-small" style="margin-bottom:6px">Installed configuration ' + E(r.installed || "") + " from the " + E(r.source || "") + " \u00b7 as shipped " +
            E(r.asShipped || "") + " \u00b7 BOM revision " + E(r.revision || "-") + (ok ? " \u00b7 install date " + E(LK.day(r.installDate)) + " (task " + E(r.acceptanceTask || "") + ")" : " \u00b7 baseline not written") +
            '</div><div style="max-height:260px;overflow:auto"><table style="width:100%;font-size:12px;border-collapse:collapse;text-align:left"><thead><tr><th>Position / module</th><th>As shipped</th><th>As installed</th><th>Match</th></tr></thead><tbody>' +
            rows + "</tbody></table></div>", ok ? "hl-ok" : "hl-bad");
    }

    function phaseCard(x) {
        var w = x.w, a = x.asset || {}, aid = w._msdyn_customerasset_value, proc = w.lam_procedureref || "KB-2001";
        var to = function (etn, id, t) { return id ? '<a href="#" onclick="LK.open(\'' + etn + "','" + id + '\');return false">' + E(t) + "</a>" : E(t); };
        // the procedure is text on the WO: resolve it to the knowledge article (latest version) after the card is drawn
        q("knowledgearticle", "?$select=knowledgearticleid&$filter=lam_articleid eq '" + proc.replace(/'/g, "''") + "' and islatestversion eq true&$top=1").then(function (k) {
            var el = document.getElementById("s5a-proc");
            if (el && k.length) { el.innerHTML = to("knowledgearticle", k[0].knowledgearticleid, proc); }
        });
        return card((/ phase \d+ - Task \d+:/.test(w.msdyn_workordersummary || "") ? "Task" : "Phase") + " work package contents", "layers", kv([
            ["Tool", to("msdyn_customerasset", aid, (a.msdyn_name || "") + " (" + (a.lam_equipmentid || "") + ")"), 1],
            ["Configuration", a.lam_configasshipped ? to("msdyn_customerasset", aid, a.lam_configasshipped) : "", 1],
            ["As-shipped BOM", (a.lam_asshippedbom || a.lam_asmaintainedbom) ? to("msdyn_customerasset", aid, a.lam_asshippedbom || (a.lam_asmaintainedbom || "").split("\n")[0]) : "", 1],
            ["Procedure", '<span id="s5a-proc">' + E(proc) + "</span>", 1],
            ["Entitlement", to("lam_entitlement", w._lam_entitlement_value, (LK.fv(w, "_lam_entitlement_value") ? LK.fv(w, "_lam_entitlement_value") + " \u00b7 " : "") +
                (LK.fv(w, "lam_entitlementstatus") || "Warranty") + (a.lam_warrantyend ? " to " + LK.day(a.lam_warrantyend) : "")), 1],
            ["Parent install WO", w._msdyn_parentworkorder_value ? to("msdyn_workorder", w._msdyn_parentworkorder_value, LK.fv(w, "_msdyn_parentworkorder_value")) : "", 1]]));
    }

    /* -------- close-out (all non-phase WOs) */
    function closeCard(x) {
        var e = x.ext, w = x.w, r = x.signrule, closed = w.msdyn_systemstatus === CLOSED;
        var sr = x.okLog("ServiceReport"), lines = [];
        try { lines = sr ? (JSON.parse(sr.lam_response || "{}").lines || []) : []; } catch (er) { lines = []; }
        var lim = +(e.lam_costlimit || 0), tm = lim > 0 && lines.some(function (l) { return l.basis === "Billable"; });
        var outNte = function () { return false; };
        var tbl = lines.length ? '<div class="calc">' + lines.map(function (l) {
            var tag = l.authorized ? " \u00b7 " + l.authorized : tm && l.basis === "Billable" ? " \u00b7 within NTE" : "";
            return '<div class="ln"><span>' + E(l.text) + '</span><span>' + LK.money(l.amount, 1) + ' <span class="lk-pill ' + (l.authorized === "outside limit" ? "bad" : l.basis === "Billable" ? "warn" : "ok") + '">' + E(l.basis) +
                E(tag) + "</span></span></div>";
        }).join("") + "</div>" : "";
        var declined = x.notes.filter(function (n) { return /^Extra scope declined by/.test(n.subject || ""); })[0];
        if (declined) {
            tbl += '<div class="lk-card hl-warn" style="margin-top:8px;padding:10px"><b>' + LK.icon("x-circle", { size: 14 }) + " " + E(declined.subject) + '</b><div class="lk-small" style="margin-top:4px;white-space:pre-wrap">' + E(declined.notetext || "") + "</div></div>";
        }
        if (tm && lines.length) {
            var inS = 0, outS = 0;
            lines.forEach(function (l) { if (outNte(l)) { outS += l.amount; } else if (l.basis === "Billable") { inS += l.amount; } });
            var ok = inS <= lim;
            tbl += '<div class="lk-card ' + (ok ? "hl-ok" : "hl-bad") + '" style="margin-top:8px;padding:10px"><div class="lk-row" style="gap:8px">' + LK.icon(ok ? "check-circle" : "alert-triangle", { size: 16 }) +
                "<b>NTE check: labour, call-out, parts, travel and expenses " + LK.money(inS, 1) + " of " + LK.money(lim, 1) + " authorised \u2014 " + (ok ? "within the not-to-exceed limit" : "OVER the limit") + "</b></div>" +
                '<div class="lim" style="margin-top:6px"><i style="width:' + Math.min(100, Math.round(100 * inS / lim)) + '%"></i></div>' +
                (outS ? '<div class="lk-small" style="margin-top:6px">Note: travel and expenses ' + LK.money(outS, 1) + " are billed separately at actuals under the T&amp;M terms on customer PO; " +
                    "they are outside the NTE, so the invoice total " + LK.money(inS + outS, 1) + " is not a breach of the " + LK.money(lim, 1) + " cost limit.</div>" : "") + "</div>";
        }
        var core = e.lam_corereturn || "";
        var st = [pill(closed ? "Closed" : (w.msdyn_systemstatus === COMPLETED ? "Completed - ready to close" : LK.fv(w, "msdyn_systemstatus")), closed ? "ok" : "", closed ? "check" : "circle"),
            pill("Sign-off: " + (r.req ? (SIGN[e.lam_customersignoff] || "Open") + " (" + r.role + ")" : "not required"), r.req ? (e.lam_customersignoff === 520000002 ? "ok" : "warn") : "", "pencil"),
            core ? pill("Core: " + core.split(":")[0], /^Open/.test(core) ? "bad" : "ok", "refresh") : ""];
        var bs = x.log("BillingSettlement"), rel = x.log("BillingBlockRelease");
        if (rel) { st.push(pill("SAP billing block released", "ok", "receipt")); }
        else if (bs && /BILLING BLOCK/.test(bs.lam_businessstate || "")) { st.push(pill("SAP billing block until customer sign-off", "warn", "receipt")); }
        var sent = x.notes.filter(function (n) { return /^Sent for customer sign-off/.test(n.subject || ""); })[0];
        if (sent && e.lam_customersignoff !== 520000002) { st.push(pill("Sent to customer for sign-off (MyLam)", "info", "send")); }
        var u53 = (x.asset || {}).lam_equipmentid === "12545";
        x.u53sign = u53 && r.req && e.lam_customersignoff !== 520000002 && !closed && (w.msdyn_systemstatus === COMPLETED);
        var sig = r.req && e.lam_customersignoff !== 520000002 && sr && !u53 ?
            '<div class="lk-card" style="margin-top:10px;background:#f6f7f9"><div class="lk-row" style="gap:8px"><div class="lk-field lk-grow"><span>Signer (customer contact)</span>' +
            '<select class="lk-input" id="s5a-signer"></select></div><div class="lk-field" style="width:200px"><span>Role</span><input class="lk-input" id="s5a-role" readonly></div></div>' +
            '<canvas id="s5a-pad" width="560" height="120" style="border:1px dashed var(--line);border-radius:8px;background:#fff;touch-action:none;cursor:crosshair;margin-top:6px;max-width:100%"></canvas>' +
            '<div class="lk-row" id="s5a-sigb" style="margin-top:6px"></div></div>' : "";
        /* S (POC 5.1.7): the Tool Install report is one PDF attachment, Draft then Signed */
        var inst = LK.fv(w, "_msdyn_workordertype_value") === "Tool Install";
        var rep = inst ? x.notes.filter(function (n) { return /^Service report WO .*\(install, (Draft|Signed)\)/.test(n.subject || "") && n.filename; })[0] : null;
        x.report = rep ? { id: rep.annotationid, filename: rep.filename, signed: /\(install, Signed\)/.test(rep.subject) } : null;
        var so = inst && x.okLog("SignOff"), who = null;
        try { who = so ? JSON.parse(so.lam_response || "{}").signer : null; } catch (er) { who = null; }
        var repHtml = rep ? '<div style="margin-top:8px"><b>' + (x.report.signed ? "Signed installation service report" : "Installation service report (Draft)") + "</b> " +
            '<span class="lk-small lk-faint">' + E(rep.filename) + " \u00b7 " + LK.ago(rep.createdon) + "</span>" +
            (x.report.signed && who ? kv([["Signer", who.name], ["Role", (who.role || "") + " (from the contact record)"], ["Signed", who.at], ["Channel", who.channel]]) : "") +
            '<div class="lk-row wrap" id="s5a-rep" style="margin-top:6px;gap:6px"></div></div>' : "";
        return card("Service report, sign-off and closure", "file-text",
            '<div class="lk-row wrap" style="gap:6px">' + st.join("") + "</div>" +
            '<div class="lk-small lk-muted" style="margin-top:6px">Rule: ' + E(r.why) + (r.req ? " \u2192 signer role " + E(r.role) : "") + "</div>" +
            (e.lam_signedby ? '<div style="margin-top:6px">' + LK.icon("check-circle", { size: 14 }) + " Signed by " + E(e.lam_signedby) + "</div>" : "") +
            (core ? '<div class="lk-small" style="margin-top:6px">Exchange core: ' + E(core) + "</div>" : "") +
            (inst ? repHtml : sr ? '<div style="margin-top:8px"><b>Service report</b> <span class="lk-small lk-faint">' + LK.ago(sr.createdon) + "</span>" + tbl + "</div>" : "") + sig +
            '<div class="lk-row wrap" id="s5a-close" style="margin-top:10px;gap:6px"></div>', closed ? "hl-ok" : "");
    }

    /* -------- wiring */
    function wire(x, install) {
        var w = x.w, wid = x.wid, rf = x.refresh, $ = function (id) { return document.getElementById(id); };
        var closed = w.msdyn_systemstatus === CLOSED, done = w.msdyn_systemstatus === COMPLETED || closed;
        if ($("s5a-ce")) {
            LK.buttons($("s5a-ce"), closed ? [] : [{ label: "Check in at the tool: confirm entitlement", icon: "shield-check", fn: function () {
                run(wid, "ConfirmEntitlement", {}, "Confirming entitlement for this tool at check-in...", rf); } }]);
        }
        if ($("s5a-er")) {
            var rsn = function (def) { var t = window.prompt("Reason for the resolution (recorded on the work order):", def); return t && t.trim() ? t.trim() : null; };
            LK.buttons($("s5a-er"), [
                { label: "Link tool to contract and proceed", cls: "primary", icon: "check", fn: function () { var t = rsn("Tool 33671 is installed under contract 456744; covered-tools list was missing it");
                    if (t) { run(wid, "ResolveEntitlement", { decision: "link", reason: t }, "Resolving coverage: link tool to the contract...", rf); } } },
                { label: "Confirm not covered (billable)", icon: "receipt", fn: function () { var t = rsn("");
                    if (t) { run(wid, "ResolveEntitlement", { decision: "billable", reason: t }, "Confirming billable...", rf); } } }]);
        }
        if ($("s5a-scope")) {
            LK.buttons($("s5a-scope"), [{ label: "Deny extra scope", icon: "x", fn: function () {
                var t = window.prompt("Reason for denying the extra scope (recorded on the work order):", "");
                if (!t || !t.trim()) { LK.toast("A reason is required to deny the extra scope.", 4000); return; }
                run(wid, "ScopeDecision", { decision: "deny", reason: t.trim() }, "Denying the extra scope...", rf); } }]);
        }
        if ($("s5a-pdb")) {
            var draft = $("s5a-pd");
            if (draft) {
                var fit = function () {
                    var lh = parseFloat(getComputedStyle(draft).lineHeight) || 20;
                    draft.style.height = "auto";
                    draft.style.height = Math.min(24 * lh, Math.max(12 * lh, draft.scrollHeight + 4)) + "px";
                };
                draft.style.resize = "vertical"; fit(); draft.addEventListener("input", fit);
            }
            LK.buttons($("s5a-pdb"), draft ? [{ label: "Confirm pass-down and hand over", cls: "primary", icon: "send", fn: function () {
                run(wid, "ConfirmPassdown", { text: draft.value, incoming: $("s5a-inc").value }, "Handing over to the incoming engineer...", rf); } }]
                : (done ? [] : [{ label: "End shift: draft pass-down", cls: "ai", icon: "sparkles", fn: function () {
                    run(wid, "EndShift", {}, "Drafting the pass-down from the work order activity...", rf); } }]));
        }
        if ($("s5a-ss")) {
            LK.buttons($("s5a-ss"), [{ label: "Acknowledge and start", cls: "primary", icon: "play", fn: function () {
                run(wid, "StartShift", {}, "Starting the shift from the pass-down...", rf); } }]);
        }
        if ($("s5a-deb")) {
            var alarm = (x.cs || {}).lam_casetype === 520000005;
            LK.buttons($("s5a-deb"), [{ label: "Submit debrief", cls: "primary", icon: "check", fn: function () {
                var rq = { notes: $("s5a-notes").value, travel: +$("s5a-travel").value, expenses: +$("s5a-exp").value, confirmedBy: LK.me ? LK.me() : "engineer" };
                run(wid, alarm ? "Debrief" : "Settle", rq, alarm ? "Debrief: installed base, EHS, Teamcenter, SAP, core return..." : "Settling labor, parts, travel and expenses...", rf);
            } }]);
        }
        if ($("s5a-res") || $("s5a-inc")) {
            q("bookableresource", "?$select=name,lam_resourcekey&$filter=lam_resourcekey ne null&$orderby=lam_resourcekey").then(function (rs) {
                var o = rs.filter(function (r) { return /^(ENG|LSP)-/.test(r.lam_resourcekey); }).map(function (r) {
                    return '<option value="' + E(r.lam_resourcekey) + '">' + E(r.name + " (" + r.lam_resourcekey + ")") + "</option>"; }).join("");
                if ($("s5a-res")) { $("s5a-res").innerHTML = o; }
                if ($("s5a-inc")) { $("s5a-inc").innerHTML = o; $("s5a-inc").value = "ENG-MK"; }
            });
        }
        if ($("s5a-ov")) {
            LK.buttons($("s5a-ov"), [{ label: "Override assignment", icon: "shuffle", fn: function () {
                run(wid, "OverrideAssign", { resource: $("s5a-res").value, shiftHours: +$("s5a-shift").value }, "Checking the override against the constraints...", rf); } }]);
        }
        if ($("s5a-wp")) { workPackage(x); }
        if ($("s5a-asb")) {
            shipWire(x);
            var sd = shipData(x);
            if (!peeked[wid] && !(sd && sd.accepted && sd.r.confirmed)) { shipPeek(x); }
        }
        if ($("s5a-inst")) {
            LK.buttons($("s5a-inst"), [
                { label: "Send labour demand to Workday Adaptive", icon: "users", fn: function () { run(wid, "WorkforceDemand", {}, "Sending resource requirements to Workday Adaptive...", rf); } },
                { label: "Simulate goods receipt 716-98900-001", icon: "package", fn: function () {
                    var b = this;  /* BG: one press, one receipt */
                    if (b.disabled) { return; }
                    b.disabled = true;
                    run(wid, "GoodsReceipt", { part: "716-98900-001" }, "SAP goods receipt for the short kit...", rf).then(function () { b.disabled = false; });
                } },
                { label: "Acceptance vs as-shipped", icon: "check-circle", cls: "primary", fn: function () { run(wid, "InstallAcceptance", {}, "Comparing installed vs as-shipped and recording the baseline...", rf); } },
                { label: w._msdyn_servicerequest_value ? "Visibility case: " + LK.fv(w, "_msdyn_servicerequest_value") : "Add case for portal visibility", icon: "inbox",
                    fn: function () { run(wid, "AddVisibilityCase", {}, "Adding a visibility-only case...", rf); } },
                { label: "Install macro-schedule", icon: "calendar", fn: function () { LK.page("gap_s5a_macro"); } }].concat(
                LK.fv(w, "lam_schedulestatus") === "Re-plan Proposed" ? [{ label: "Resolve conflicts (substitute crew)", icon: "users", cls: "ai",
                    fn: function () { run(wid, "ResolveReplan", {}, "Finding an eligible, free substitute...", rf); } }] : [],
                /^(AI Draft|In Review)$/.test(LK.fv(w, "lam_schedulestatus") || "") && (x.d.tasks || []).length && !(x.d.kids || []).length ? [{ label: "Release: one child WO per task",
                    icon: "layers", fn: function () { run(wid, "ReleaseSchedule", { grouping: "task" }, "Releasing the micro-schedule as one child work order per task...", rf); } }] : []));
        }
        if ($("s5a-close")) {
            var b = [];
            if (!closed) {
                b.push({ label: "Generate service report", icon: "file-text", fn: function () { run(wid, "ServiceReport", {}, "Generating the service report...", rf); } });
                if (x.u53sign) {
                    b.push({ label: "Send for customer sign-off", cls: "primary", icon: "send", fn: function () { run(wid, "SendForSignoff", {}, "Emailing the service report PDF and the MyLam sign-off link...", rf); } });
                }
                var core = x.ext.lam_corereturn || "";
                if (/^Open/.test(core)) {
                    b.push({ label: "Core received", icon: "check", fn: function () { run(wid, "CoreReturn", { action: "received" }, "Recording the core receipt...", rf); } });
                    b.push({ label: "Waive core", icon: "x", fn: function () { run(wid, "CoreReturn", { action: "waive", reason: "Core scrapped on site (contaminated), approved by Service Manager" }, "Waiving the core...", rf); } });
                }
                b.push({ label: "Close work order", cls: "primary", icon: "lock", fn: function () { run(wid, "CloseWO", {}, "Closing the work order...", rf); } });
            }
            LK.buttons($("s5a-close"), b);
        }
        if ($("s5a-rep") && x.report) {
            LK.buttons($("s5a-rep"), [{ label: x.report.signed ? "Open signed report" : "Open report", cls: x.report.signed ? "primary" : "", icon: "file-text",
                fn: function () { openReport(x.report); } }]);
        }
        if ($("s5a-signer")) { signPad(x); }
    }

    /* open the report attachment (PDF) in a new tab; the tab is opened on the click so the popup blocker allows it */
    function openReport(rep) {
        var win = window.open("", "_blank");
        one("annotation", rep.id, "?$select=documentbody,filename,mimetype").then(function (n) {
            if (!n.documentbody) { if (win) { win.close(); } LK.toast("The report attachment could not be read.", 4000); return; }
            var bin = atob(n.documentbody), u8 = new Uint8Array(bin.length);
            for (var i = 0; i < bin.length; i++) { u8[i] = bin.charCodeAt(i); }
            var url = URL.createObjectURL(new Blob([u8], { type: n.mimetype || "application/pdf" }));
            if (win) { win.location.href = url; return; }
            var X = LK.X();
            if (X && X.Navigation && X.Navigation.openFile) {
                X.Navigation.openFile({ fileContent: n.documentbody, fileName: n.filename || rep.filename, mimeType: n.mimetype || "application/pdf", fileSize: bin.length }, { openMode: 1 });
            } else { window.location.href = url; }
        });
    }

    function signPad(x) {
        var $ = function (id) { return document.getElementById(id); }, acc = x.w._msdyn_serviceaccount_value;
        q("contact", "?$select=contactid,fullname,jobtitle&$filter=_parentcustomerid_value eq " + acc + "&$orderby=fullname").then(function (cs) {
            $("s5a-signer").innerHTML = cs.map(function (c) { return '<option data-id="' + E(c.contactid || "") + '" data-role="' + E(c.jobtitle || "") + '">' + E(c.fullname) + "</option>"; }).join("");
            var pick = function () { var o = $("s5a-signer").selectedOptions[0]; $("s5a-role").value = o ? o.getAttribute("data-role") : ""; };
            $("s5a-signer").onchange = pick;
            var em = cs.filter(function (c) { return c.jobtitle === x.signrule.role; })[0];
            if (em) { $("s5a-signer").value = em.fullname; }
            pick();
        });
        var cv = $("s5a-pad"), ctx = cv.getContext("2d"), down = false, ink = false;
        ctx.lineWidth = 2.2; ctx.lineCap = "round"; ctx.strokeStyle = "#1b1f24";
        var pt = function (e) { var r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * cv.width / r.width, (e.clientY - r.top) * cv.height / r.height]; };
        cv.onpointerdown = function (e) { down = true; var p = pt(e); ctx.beginPath(); ctx.moveTo(p[0], p[1]); };
        cv.onpointermove = function (e) { if (!down) { return; } var p = pt(e); ctx.lineTo(p[0], p[1]); ctx.stroke(); ink = true; };
        cv.onpointerup = cv.onpointerleave = function () { down = false; };
        LK.buttons($("s5a-sigb"), [
            { label: "Clear", icon: "x", fn: function () { ctx.clearRect(0, 0, cv.width, cv.height); ink = false; } },
            { label: "Sign and close", cls: "primary", icon: "pencil", fn: function () {
                if (!ink) { LK.toast("Please sign in the box first"); return; }
                var rq = { signer: $("s5a-signer").value, role: $("s5a-role").value, png: cv.toDataURL("image/png") }, opt = $("s5a-signer").selectedOptions[0];
                /* install: the server looks the role up on this contact record (F37); other WO types keep today's request */
                if (LK.fv(x.w, "_msdyn_workordertype_value") === "Tool Install" && opt && opt.getAttribute("data-id")) { rq.contactId = opt.getAttribute("data-id"); }
                run(x.wid, "SignOff", rq, "Recording the customer signature...", x.refresh);
            } }]);
    }

    /* procedure inline, service history of the tool, similar work across the fleet */
    function workPackage(x) {
        var w = x.w, el = document.getElementById("s5a-wp");
        var txt = (w.msdyn_workordersummary || "") + " " + (x.d.tasks || []).map(function (t) { return (t.msdyn_description || "") + " " + (t.lam_safety || ""); }).join(" ");
        var kbs = (txt.match(/KB-\d{4}/g) || []).concat(w.lam_procedureref ? [w.lam_procedureref] : []).filter(function (v, i, a) { return a.indexOf(v) === i; }).slice(0, 2);
        var kw = /turbo/i.test(txt) ? "turbo" : /RF|ESC|chuck/i.test(txt) ? (/ESC|chuck/i.test(txt) ? "ESC" : "RF") : "";
        Promise.all([
            kbs.length ? q("knowledgearticle", "?$select=knowledgearticleid,statecode,lam_articleid,title,content&$filter=" + kbs.map(function (k) { return "lam_articleid eq '" + k + "'"; }).join(" or ") + "&$orderby=createdon desc") : [],
            w._msdyn_customerasset_value ? q("msdyn_workorder", "?$select=msdyn_workorderid,msdyn_name,msdyn_workordersummary,msdyn_timefrompromised,createdon&$filter=_msdyn_customerasset_value eq " +
                w._msdyn_customerasset_value + " and msdyn_workorderid ne " + x.wid + " and (msdyn_systemstatus eq 690970003 or msdyn_systemstatus eq 690970004)&$orderby=createdon desc&$top=4") : [],
            kw ? q("msdyn_workorder", "?$select=msdyn_workorderid,msdyn_name,msdyn_workordersummary,_msdyn_customerasset_value&$filter=contains(msdyn_workordersummary,'" + kw + "') and msdyn_workorderid ne " + x.wid +
                " and (msdyn_systemstatus eq 690970003 or msdyn_systemstatus eq 690970004)&$top=4") : []
        ]).then(function (r) {
            // one line per article number: the published version (statecode 3) when there is one; every line opens its record in a new window
            var seen = {}, kb = r[0].slice().sort(function (a, b) { return (b.statecode === 3) - (a.statecode === 3); })
                .filter(function (a) { if (seen[a.lam_articleid]) { return false; } seen[a.lam_articleid] = 1; return true; });
            var plain = function (h) { var d = document.createElement("div"); d.innerHTML = h || ""; return (d.textContent || "").replace(/\s+/g, " ").trim(); };
            var lnk = function (ent, rid, t) { return rid ? '<a href="#" data-ent="' + ent + '" data-rid="' + E(rid) + '">' + t + "</a>" : t; };
            el.className = "";
            el.innerHTML = (kb.length ? kb.map(function (a) {
                return '<div class="task"><b>' + lnk("knowledgearticle", a.knowledgearticleid, E(a.lam_articleid)) + "</b> " + E(a.title) + '<div class="lk-small lk-muted" style="margin-top:3px">' + E(plain(a.content).slice(0, 260)) + "\u2026</div></div>";
            }).join("") : '<div class="lk-muted lk-small">No procedure linked.</div>') +
                '<div class="lk-eyebrow" style="margin-top:8px">Service history of this tool</div>' + (r[1].length ? r[1].map(function (h) {
                    return '<div class="lk-small">' + LK.icon("clock", { size: 12 }) + " " + lnk("msdyn_workorder", h.msdyn_workorderid, "WO " + E(h.msdyn_name)) + " \u00b7 " + E(LK.day(h.msdyn_timefrompromised || h.createdon)) + " \u00b7 " + E((h.msdyn_workordersummary || "").slice(0, 90)) + "</div>";
                }).join("") : '<div class="lk-small lk-faint">No prior work orders.</div>') +
                (kw ? '<div class="lk-eyebrow" style="margin-top:8px">Similar work (' + E(kw) + ")</div>" + (r[2].length ? r[2].map(function (h) {
                    return '<div class="lk-small">' + LK.icon("layers", { size: 12 }) + " " + lnk("msdyn_workorder", h.msdyn_workorderid, "WO " + E(h.msdyn_name)) + " \u00b7 " + E(LK.fv(h, "_msdyn_customerasset_value")) + " \u00b7 " + E((h.msdyn_workordersummary || "").slice(0, 80)) + "</div>";
                }).join("") : '<div class="lk-small lk-faint">None found.</div>') : "");
            Array.prototype.forEach.call(el.querySelectorAll("a[data-rid]"), function (a) {
                a.onclick = function (e) {
                    e.preventDefault();
                    try { LK.X().Navigation.openForm({ entityName: a.getAttribute("data-ent"), entityId: a.getAttribute("data-rid"), openInNewWindow: true }); } catch (ex) { LK.toast("Cannot open the record here."); }
                };
            });
        });
    }

    return { render: render, run: run };
})();
