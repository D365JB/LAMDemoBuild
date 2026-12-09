/* Lam Research demo - shared Deals & Packages logic (dealspkg.html, dealdlg.html). Requires lamkit.js.
   Everything is read from Dataverse from the record context: no record ids or demo values are hard-coded here.
   Package model: a Package is an opportunity with lam_opptype = Package and no value of its own; deals point to it with lam_package.
   Its totals are always computed from the member deals (Account > Package > Deal > Transaction). */
var LD = (function () {
    "use strict";
    var T = { Strategic: 520000000, Deal: 520000001, Transaction: 520000002, Placeholder: 520000003, VPA: 520000004, Package: 520000005 };
    var DS = { Draft: 520000000, InApproval: 520000001, Approved: 520000002, Reopened: 520000003, Rejected: 520000004 };
    var BOOK = { Received: 520000000, Validating: 520000001, Held: 520000002, Booked: 520000003, Released: 520000004 };
    var SLOT = { Draft: 520000000, Submitted: 520000001, Committed: 520000002, Changed: 520000003, Rejected: 520000004, Approved: 520000005 };
    var SYS = { approvals: 520000013, poagent: 520000014, dealdesk: 520000016, kinaxis: 520000002 };
    var LOGS = { Sent: 520000000, Completed: 520000004, Failed: 520000002 };
    var FC = [[100000001, "Pipeline"], [100000002, "Best case"], [100000003, "Committed"], [100000004, "Omitted"]];
    var OCOLS = "opportunityid,name,lam_oppid,lam_opptype,estimatedvalue,lam_approveddealvalue,lam_bookedvalue,lam_dealstatus,lam_paymentterms," +
        "lam_discountmin,lam_discountmax,lam_margin,lam_margintarget,lam_costsnapshot,lam_costatapproval,lam_gatestatus,_lam_deal_value,_lam_package_value," +
        "_lam_parentopportunity_value,msdyn_forecastcategory,lam_publishedcategory,lam_committedvolume,lam_bookedvolume,lam_remainingvolume,lam_pricemin," +
        "lam_pricemax,lam_termstart,lam_termend,lam_customerrequesteddate,lam_committedshipdate,_customerid_value,statecode,modifiedon";
    var BCOLS = "lam_bookingid,lam_name,lam_ponumber,lam_bookingstatus,lam_bookedvalue,lam_holdreason,lam_sapsoid,lam_agentfindings,lam_poquoteref," +
        "lam_pooppref,lam_poamount,_lam_opportunity_value,_lam_quote_value,_lam_account_value,createdon,modifiedon";
    var QCOLS = "quoteid,lam_quoteversionid,totalamount,_opportunityid_value,lam_isprimary,lam_versiontype,lam_changesfromprevious,lam_approvedby," +
        "lam_releasehold,lam_releaseddate,createdon";
    var SCOLS = "lam_slotrequestid,lam_name,lam_requesteddate,lam_committedshipdate,lam_slotstatus,lam_kinaxisref,_lam_opportunity_value,_lam_quote_value,modifiedon";

    function W() { return LK.X().WebApi; }
    function E(s) { return LK.esc(s); }
    function q(e, s) { return LK.get(e, s).catch(function () { return []; }); }
    function one(e, s) { return q(e, s).then(function (r) { return r[0] || null; }); }
    function fv(r, c) { return r ? LK.fv(r, c) : ""; }
    function M(v) { return v == null || v === "" || isNaN(v) ? "-" : Number(v).toLocaleString("en-US", { maximumFractionDigits: 0 }); }
    function pct(v) { return v == null || isNaN(v) ? "-" : (Math.round(v * 100) / 100) + "%"; }
    function pill(text, tone) { return text ? '<span class="lk-pill ' + (tone || "") + '">' + E(text) + "</span>" : ""; }
    function tone(st) {
        st = String(st || "");
        return /Approved|Booked|Released|Committed|Won|Active/.test(st) ? "ok" : /Held|Reopened|Rejected|Late|Failed|breach/i.test(st) ? "bad" :
            /In Approval|Draft|Submitted|Validating|Received|Prospect/.test(st) ? "warn" : "info";
    }
    function lnk(entity, id, text) { return id ? '<a class="lk-link" data-e="' + entity + '" data-i="' + id + '">' + E(text) + "</a>" : E(text); }
    document.addEventListener("click", function (ev) {
        var a = ev.target.closest && ev.target.closest("a[data-e]");
        if (a) { ev.preventDefault(); LK.open(a.getAttribute("data-e"), a.getAttribute("data-i")); }
    });
    function me() { try { return LK.X().Utility.getGlobalContext().userSettings.userName; } catch (e) { return "Order Manager"; } }
    function day(v) { return v ? String(v).slice(0, 10) : "-"; }
    function late(sl) { return !!(sl && sl.lam_committedshipdate && sl.lam_requesteddate && day(sl.lam_committedshipdate) > day(sl.lam_requesteddate)); }
    function oppLabel(o) { return o ? (o.lam_opptype === T.Transaction && o.lam_oppid ? "FID " : "") + (o.lam_oppid || o.name) : "-"; }
    /* id plus name without repeating the id the name already starts with ("Deal 70001 - Customer 1" -> "70001 - Customer 1") */
    function fullLabel(o) {
        if (!o) { return "-"; }
        if (!o.lam_oppid) { return o.name || "-"; }
        var id = o.lam_oppid.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), syn = /^\(synthetic ID\)/.test(o.name || "");
        var n = (o.name || "").replace(/^\(synthetic ID\)\s*/, "").replace(new RegExp("^((Deal|FID|CID|VPA)\\s+)?" + id + "\\s*-?\\s*"), "");
        return oppLabel(o) + (n ? " - " + (syn ? "(synthetic ID) " : "") + n : "");
    }
    function sleep(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
    function transactionSelection(account, fid) {
        try {
            var key = "lam.deal.transaction." + account;
            if (arguments.length > 1) { sessionStorage.setItem(key, fid); }
            return sessionStorage.getItem(key);
        } catch (e) {
            console.warn("Could not remember the Deals & Packages transaction", e);
            return null;
        }
    }

    /* ---------- integration log: post, follow, read-only preview ---------- */
    function post(sys, op, reg, request, state) {
        var body = { lam_name: op, lam_system: SYS[sys], lam_operation: op, lam_direction: 520000000, lam_logstatus: LOGS.Sent, lam_retrycount: 0,
            lam_businessstate: state || (op + " requested by " + me()) };
        Object.keys(reg || {}).forEach(function (k) { body[k + "@odata.bind"] = "/" + reg[k][0] + "(" + reg[k][1] + ")"; });
        if (request) { body.lam_request = JSON.stringify(request, null, 1); }
        return W().createRecord("lam_integrationlog", body).then(function (r) { return follow(r.id, 0, 2500, 48); });
    }
    function follow(id, n, every, max) {
        return sleep(n ? every : Math.min(every, 1500)).then(function () {
            return W().retrieveRecord("lam_integrationlog", id, "?$select=lam_logstatus,lam_businessstate,lam_response");
        }).then(function (l) {
            l.id = id;
            l.ok = l.lam_logstatus === LOGS.Completed;
            l.failed = l.lam_logstatus === LOGS.Failed;
            try { l.res = JSON.parse(l.lam_response || "null"); } catch (e) { l.res = null; }
            return l.ok || l.failed || n >= max ? l : follow(id, n + 1, every, max);
        });
    }
    /* Deal desk S1BPreview: computes the impact of a join/move, configuration change or change order without writing anything.
       The log row is removed afterwards so Cancel leaves nothing behind. */
    function preview(request) {
        var body = { lam_name: "S1BPreview", lam_system: SYS.dealdesk, lam_operation: "S1BPreview", lam_direction: 520000000, lam_logstatus: LOGS.Sent,
            lam_retrycount: 0, lam_businessstate: "Impact preview (" + request.action + ")", lam_request: JSON.stringify(request) };
        return W().createRecord("lam_integrationlog", body).then(function (r) {
            return follow(r.id, 0, 1200, 60).then(function (l) {
                W().deleteRecord("lam_integrationlog", r.id).catch(function () { });
                if (!l.ok) { return { ok: false, problems: [l.failed ? (l.lam_businessstate || "Preview failed") : "Preview timed out: is the integration service running?"] }; }
                return l.res || { ok: false, problems: ["Empty preview"] };
            });
        });
    }
    function intake(bid) {
        return W().updateRecord("lam_booking", bid, { lam_bookingstatus: BOOK.Validating }).then(function () {
            return post("poagent", "Intake", { lam_booking: ["lam_bookings", bid] }, null, "PO queued for the intake agent by " + me() + ": extract, validate, book.");
        });
    }
    function setPackage(dealId, pkgId) {
        if (pkgId) { return W().updateRecord("opportunity", dealId, { "lam_package@odata.bind": "/opportunities(" + pkgId + ")" }); }
        var url = LK.X().Utility.getGlobalContext().getClientUrl() + "/api/data/v9.2/opportunities(" + dealId + ")/lam_package/$ref";
        return fetch(url, { method: "DELETE", credentials: "same-origin", headers: { "OData-Version": "4.0", "OData-MaxVersion": "4.0", Accept: "application/json" } })
            .then(function (r) { if (!r.ok && r.status !== 404) { throw new Error("Could not remove the deal from its package (" + r.status + ")"); } });
    }

    /* ---------- account context ---------- */
    function load(accountId, opts) {
        opts = opts || {};
        var acc = accountId ? "&$filter=_customerid_value eq " + accountId : "";
        return Promise.all([
            accountId ? LK.get("account", "?$select=accountid,name,lam_customerstatus,lam_mdmid&$filter=accountid eq " + accountId).then(function (rows) { return rows[0] || null; }) : Promise.resolve(null),
            LK.get("opportunity", "?$select=" + OCOLS + acc + "&$orderby=lam_oppid asc"),
            accountId ? LK.get("quote", "?$select=" + QCOLS + "&$filter=_customerid_value eq " + accountId + "&$orderby=createdon asc") : Promise.resolve([]),
            LK.get("lam_slotrequest", "?$select=" + SCOLS + "&$orderby=modifiedon desc&$top=500"),
            opts.bookings === false ? Promise.resolve([]) : LK.get("lam_booking", "?$select=" + BCOLS + "&$orderby=lam_ponumber asc&$top=500"),
            LK.get("lam_integrationlog", "?$select=lam_integrationlogid,_lam_opportunity_value,lam_request,lam_businessstate,createdon&$filter=lam_operation eq 'RequestApproval' and lam_logstatus ne " +
                LOGS.Completed + " and lam_logstatus ne " + LOGS.Failed + "&$orderby=createdon desc&$top=200"),
            LK.get("account", "?$select=accountid,name&$top=500")
        ]).then(function (r) {
            var c = { account: r[0], opps: r[1], quotes: r[2], byId: {}, byOid: {}, accounts: {} };
            r[6].forEach(function (a) { c.accounts[a.accountid] = a.name; });
            c.opps.forEach(function (o) { c.byId[o.opportunityid] = o; c.byOid[o.lam_oppid] = o; });
            c.slots = r[3].filter(function (s) { return c.byId[s._lam_opportunity_value]; });
            var seenRole = {};
            c.pending = r[5].filter(function (l) {
                if (!c.byId[l._lam_opportunity_value]) { return false; }
                var rq = {}; try { rq = JSON.parse(l.lam_request || "{}"); } catch (e) { }
                var k = l._lam_opportunity_value + "|" + (rq.role || "");
                if (seenRole[k]) { return false; }
                seenRole[k] = true; return true;
            });
            c.of = function (t) { return c.opps.filter(function (o) { return o.lam_opptype === t; }); };
            c.deals = c.of(T.Deal); c.packages = c.of(T.Package); c.vpas = c.of(T.VPA); c.txns = c.of(T.Transaction); c.strategics = c.of(T.Strategic);
            c.members = function (pkgId) { return c.deals.filter(function (d) { return d._lam_package_value === pkgId; }); };
            c.inDeal = function (dealId) { return c.txns.filter(function (t) { return t._lam_deal_value === dealId; }); };
            c.primary = function (oid) { var x = c.quotes.filter(function (k) { return k._opportunityid_value === oid && k.lam_isprimary; }); return x[x.length - 1] || null; };
            c.versions = function (oid) { return c.quotes.filter(function (k) { return k._opportunityid_value === oid; }); };
            c.slotOf = function (oid) { return c.slots.filter(function (s) { return s._lam_opportunity_value === oid; })[0] || null; };
            /* an approval waits only while its record is in approval; older rehearsal requests on an approved record are ignored */
            c.waiting = function (oid) {
                var o = c.byId[oid], s = o && o.lam_dealstatus;
                if (s !== DS.InApproval && s !== DS.Reopened) { return []; }
                return c.pending.filter(function (l) { return l._lam_opportunity_value === oid; });
            };
            c.dealLate = function (d) { return c.inDeal(d.opportunityid).some(function (t) { return late(c.slotOf(t.opportunityid)); }); };
            c.bookings = accountId ? r[4].filter(function (b) { return !!bookingOpp(c, b) || b._lam_account_value === accountId; }) : r[4];
            c.bookingOpp = function (b) { return bookingOpp(c, b); };
            return c;
        });
    }
    /* A PO belongs to the opportunity it was booked on, else the FID / VPA / quote version the customer referenced on it */
    function bookingOpp(c, b) {
        if (b._lam_opportunity_value && c.byId[b._lam_opportunity_value]) { return c.byId[b._lam_opportunity_value]; }
        var ref = String(b.lam_pooppref || "") + " " + String(b.lam_poquoteref || "");
        var m = /(VPA-\d+)/.exec(ref) || /FID\s*(\d+)/.exec(ref);
        if (m && c.byOid[m[1]]) { return c.byOid[m[1]]; }
        var qv = /(\d{6})_v\d+/.exec(ref);
        if (qv) {
            var k = c.quotes.filter(function (x) { return String(x.lam_quoteversionid || "").indexOf(qv[1] + "_v") === 0; })[0];
            if (k && c.byId[k._opportunityid_value]) { return c.byId[k._opportunityid_value]; }
        }
        return null;
    }
    /* Package roll-up: computed from member deals (a package has no value of its own) */
    function pkgTotals(c, pkgId, members) {
        var ds = members || c.members(pkgId), t = { deals: ds.length, value: 0, approved: 0, booked: 0, cost: 0, late: false }, mv = 0;
        ds.forEach(function (d) {
            t.value += d.estimatedvalue || 0; t.approved += d.lam_approveddealvalue || 0; t.booked += d.lam_bookedvalue || 0;
            t.late = t.late || c.dealLate(d);
            if (d.lam_costsnapshot && d.estimatedvalue) { t.cost += d.lam_costsnapshot; mv += d.estimatedvalue; }
        });
        /* margin only over deals that have a cost snapshot, so an uncosted draft deal does not inflate it */
        t.margin = mv ? (mv - t.cost) / mv * 100 : null;
        t.costed = ds.filter(function (d) { return d.lam_costsnapshot && d.estimatedvalue; }).length;
        return t;
    }
    function vpaListPrice(v) { return v && v.lam_pricemax ? v.lam_pricemax / (1 - (v.lam_discountmin || 0) / 100) : null; }

    /* ---------- approvals waiting (approve here or on the D365 approval card) ---------- */
    function approvalsHtml(c, oids) {
        var rows = [];
        oids.forEach(function (oid) { c.waiting(oid).forEach(function (l) { rows.push(l); }); });
        if (!rows.length) { return ""; }
        return '<div class="lk-card hl-warn ld-card"><div class="lk-eyebrow">Approvals waiting</div><table class="ld-tbl"><tr><th>Record</th><th>Waiting for</th><th>Why</th><th class="n">Requested</th><th></th></tr>' +
            rows.map(function (l) {
                var rq = {}; try { rq = JSON.parse(l.lam_request || "{}"); } catch (e) { }
                var o = c.byId[l._lam_opportunity_value];
                return "<tr><td>" + lnk("opportunity", o.opportunityid, oppLabel(o)) + "</td><td><b>" + E(rq.role || "approver") + "</b></td><td>" +
                    E((rq.changed && rq.changed.length ? "Changed: " + rq.changed.join(", ") + ". " : "") + (rq.reason || l.lam_businessstate || "")) + '</td><td class="n">' + LK.ago(l.createdon) +
                    '</td><td class="n"><button class="lk-btn sm primary" data-approve="' + l.lam_integrationlogid + '" data-opp="' + o.opportunityid + '" data-role="' + E(rq.role || "approver") + '">' +
                    LK.icon("check", { size: 13 }) + " Approve as " + E(rq.role || "approver") + "</button></td></tr>";
            }).join("") + "</table></div>";
    }
    function wireApprovals(root, done) {
        Array.prototype.forEach.call(root.querySelectorAll("[data-approve]"), function (b) {
            b.onclick = function () {
                b.disabled = true;
                var role = b.getAttribute("data-role");
                LK.toast("Recording approval: " + role);
                post("approvals", "Decide", { lam_opportunity: ["opportunities", b.getAttribute("data-opp")] },
                    { requestLogId: b.getAttribute("data-approve"), outcome: "Approve", responder: me() + " (" + role + ")", comments: "Approved in D365" },
                    "Approval recorded: " + role).then(function (l) { LK.toast(l.lam_businessstate || "Approved", 5000); return sleep(3000); }).then(done, done);
            };
        });
    }

    /* ---------- hierarchy tree ---------- */
    var ICON = {}; ICON[T.Package] = ["package", "pkg"]; ICON[T.Deal] = ["layers", "deal"]; ICON[T.VPA] = ["scale", "vpa"];
    ICON[T.Strategic] = ["target", ""]; ICON[T.Transaction] = ["file-text", ""];
    function node(kind, o, label, val, chips, kids, focus, entity) {
        var ic = ICON[o && o.lam_opptype] || [kind === "Quote" ? "receipt" : kind === "Slot" ? "calendar" : kind === "Account" ? "building" : "circle", ""];
        var open = kids && kids.indexOf("focus") >= 0 || kind === "Account" || kind === "Package" || kind === "Strategic";
        return '<li class="' + (kids ? (open ? "" : "closed") : "") + '"><div class="nd' + (focus ? " focus" : "") + '"><button class="tg' + (kids ? "" : " leaf") + '" aria-label="Expand">' +
            LK.icon("chevron-right", { size: 14 }) + '</button><span class="ic ' + ic[1] + '">' + LK.icon(ic[0], { size: 15 }) + '</span><span class="ty">' + E(kind) +
            '</span><span class="nm">' + (o ? lnk(entity || "opportunity", o.opportunityid || o.quoteid || o.lam_slotrequestid, label) : E(label)) + " " + (chips || "") +
            '</span><span class="val">' + (val == null ? "" : M(val)) + "</span></div>" + (kids ? "<ul>" + kids + "</ul>" : "") + "</li>";
    }
    function dealChips(c, d) {
        return pill(fv(d, "lam_dealstatus"), tone(fv(d, "lam_dealstatus"))) + (c.waiting(d.opportunityid).length ? " " + pill("Approval waiting", "warn") : "") +
            (c.dealLate(d) ? " " + pill("Late slot", "bad") : "");
    }
    function txnNode(c, t, focusId, withDeal) {
        var pq = c.primary(t.opportunityid), sl = c.slotOf(t.opportunityid), kids = "";
        if (pq) { kids += node("Quote", pq, pq.lam_quoteversionid, pq.totalamount, pill(fv(pq, "lam_versiontype")), "", pq.quoteid === focusId, "quote"); }
        if (sl) { kids += node("Slot", sl, sl.lam_name, null, pill(fv(sl, "lam_slotstatus"), tone(fv(sl, "lam_slotstatus"))) + " " + E("req " + day(sl.lam_requesteddate) + ", committed " + day(sl.lam_committedshipdate)) + (late(sl) ? " " + pill("Late", "bad") : ""), "", false, "lam_slotrequest"); }
        if (withDeal && t._lam_deal_value && c.byId[t._lam_deal_value]) {
            var d = c.byId[t._lam_deal_value], p = d._lam_package_value && c.byId[d._lam_package_value];
            kids += node(d.lam_opptype === T.VPA ? "VPA" : "Deal", d, oppLabel(d), d.estimatedvalue, dealChips(c, d),
                p ? node("Package", p, p.name, pkgTotals(c, p.opportunityid).value, "", "", p.opportunityid === focusId) : "", d.opportunityid === focusId);
        }
        return node("Transaction", t, fullLabel(t), t.estimatedvalue,
            pill(fv(t, "msdyn_forecastcategory")), kids || "", t.opportunityid === focusId);
    }
    /* lens "package": Account > Package > Deal > Transaction > Quote/Slot.  lens "strategic": Strategic > Transaction > Deal > Package */
    function tree(c, lens, focusId) {
        var h = "";
        if (lens === "strategic") {
            c.strategics.forEach(function (s) {
                var ts = c.txns.filter(function (t) { return t._lam_parentopportunity_value === s.opportunityid; });
                var tot = ts.reduce(function (a, t) { return a + (t.estimatedvalue || 0); }, 0);
                h += node("Strategic", s, s.name, tot, "", ts.map(function (t) { return txnNode(c, t, focusId, true); }).join("") || "", s.opportunityid === focusId);
            });
        } else {
            var dealKids = function (d) { return c.inDeal(d.opportunityid).map(function (t) { return txnNode(c, t, focusId, false); }).join(""); };
            c.packages.forEach(function (p) {
                var ms = c.members(p.opportunityid), t = pkgTotals(c, p.opportunityid);
                h += node("Package", p, p.name, t.value, pill(t.deals + " deal" + (t.deals === 1 ? "" : "s"), "ai") + (t.late ? " " + pill("Late slot", "bad") : ""),
                    ms.map(function (d) { return node("Deal", d, fullLabel(d), d.estimatedvalue, dealChips(c, d), dealKids(d), d.opportunityid === focusId); }).join(""),
                    p.opportunityid === focusId);
            });
            var loose = c.deals.filter(function (d) { return !d._lam_package_value || !c.byId[d._lam_package_value]; }).concat(c.vpas);
            loose.forEach(function (d) {
                h += node(d.lam_opptype === T.VPA ? "VPA" : "Deal", d, fullLabel(d), d.estimatedvalue, dealChips(c, d) + (d.lam_opptype === T.Deal ? " " + pill("No package") : ""),
                    dealKids(d), d.opportunityid === focusId);
            });
        }
        return '<ul class="ld-tree">' + (h || '<li class="ld-empty">Nothing to show for this account yet.</li>') + "</ul>";
    }
    function wireTree(root) {
        Array.prototype.forEach.call(root.querySelectorAll(".ld-tree .tg"), function (b) {
            b.onclick = function () { b.closest("li").classList.toggle("closed"); };
        });
        /* open the path to the focused record */
        Array.prototype.forEach.call(root.querySelectorAll(".ld-tree .nd.focus"), function (n) {
            var li = n.closest("li");
            while (li) { li.classList.remove("closed"); li = li.parentElement && li.parentElement.closest("li"); }
            n.scrollIntoView({ block: "center" });
        });
    }
    function expandAll(root, open) {
        Array.prototype.forEach.call(root.querySelectorAll(".ld-tree li"), function (li) { if (li.querySelector("ul")) { li.classList.toggle("closed", !open); } });
    }

    /* ---------- dialogs ---------- */
    var TITLES = { join: "Add item to deal", move: "Move item between deals", package: "Create or edit package", pkgmove: "Move deal into or out of a package",
        slot: "Quote and slot check", po: "PO to booking", change: "Change order", vpa: "Volume agreement (VPA) check", leadslot: "Reserve a slot for the prospect",
        forecast: "Forecast category" };
    function dialog(mode, d) {
        var data = Object.assign({ mode: mode }, d || {});
        return LK.X().Navigation.navigateTo({ pageType: "webresource", webresourceName: "lam_/html/dealdlg.html", data: JSON.stringify(data) },
            { target: 2, position: 1, width: { value: 780, unit: "px" }, height: { value: 88, unit: "%" }, title: TITLES[mode] || "Deals & Packages" });
    }
    function options(list, val, label, sel) {
        return list.map(function (x) { var v = val(x); return '<option value="' + E(v) + '"' + (v === sel ? " selected" : "") + ">" + E(label(x)) + "</option>"; }).join("");
    }
    return { T: T, DS: DS, BOOK: BOOK, SLOT: SLOT, SYS: SYS, FC: FC, OCOLS: OCOLS, BCOLS: BCOLS, QCOLS: QCOLS, SCOLS: SCOLS, W: W, E: E, q: q, one: one, fv: fv, M: M, pct: pct,
        pill: pill, tone: tone, lnk: lnk, me: me, day: day, late: late, oppLabel: oppLabel, fullLabel: fullLabel, sleep: sleep, post: post, follow: follow, preview: preview, intake: intake,
        setPackage: setPackage, load: load, pkgTotals: pkgTotals, vpaListPrice: vpaListPrice, approvalsHtml: approvalsHtml, wireApprovals: wireApprovals,
        tree: tree, wireTree: wireTree, expandAll: expandAll, dialog: dialog, TITLES: TITLES, options: options, transactionSelection: transactionSelection };
}());
