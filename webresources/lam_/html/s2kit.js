/* Lam Research demo - shared kit for the Scenario 2 record pages (quote_refurb_upgrade, net_tool_requirement, asset_upgrades,
   asset_evaluation, booking_software, deal_rules_revisions). Pages are launched from a record (form tab: ?id=..., pop-up: data={"id":...})
   and read everything live. Actions preview first; Confirm writes a Demo Control "S2Action" log (integration/ext/s2.py) or queues the
   PO Intake Agent the same way as the PO Intake Board. Cancel writes nothing. Requires lamkit.js. */
var S2 = (function () {
  var E = LK.esc, NIL = "00000000-0000-0000-0000-000000000000", view = null;
  (function (day) { LK.day = function (v) { var m = /^(\d{4}-\d{2}-\d{2})(T00:00:00Z)?$/.exec(v || ""); return m ? day(m[1] + "T12:00:00Z") : day(v); }; })(LK.day);
  (function () {
    if (document.body.getAttribute("data-s2-styles") === "false") { return; }
    var s = document.createElement("style");
    s.textContent = "body{padding:16px}table.t{width:100%;border-collapse:collapse;font-size:12.5px}table.t th{text-align:left;color:var(--ink3);font-weight:600;border-bottom:1px solid #e3e6ea;padding:5px 6px;white-space:nowrap}" +
      "table.t td{border-bottom:1px solid #f1f2f4;padding:6px;vertical-align:top}b[data-e]{color:var(--brand);cursor:pointer}.cols{display:grid;grid-template-columns:1.35fr 1fr;gap:12px}" +
      ".acts{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.lk-card{margin-top:12px}.kb{border-left:4px solid var(--brand)}.num{text-align:right;font-variant-numeric:tabular-nums}" +
      ".rel{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.chip{background:#eef1f5;border-radius:14px;padding:3px 10px;font-size:12.5px}" +
      ".hdr{display:flex;align-items:flex-start;gap:12px}.hdr .grow{flex:1}@media(max-width:900px){.cols{grid-template-columns:1fr}}";
    document.head.appendChild(s);
  })();

  function q(e, s) { return LK.get(e, s).catch(function () { return []; }); }
  function one(e, id, sel) { return id ? LK.X().WebApi.retrieveRecord(e, id, "?$select=" + sel).catch(function () { return null; }) : Promise.resolve(null); }
  function pill(t) { return t ? '<span class="lk-pill ' + (/^(invalid|lost|declined|rejected|overdue|failed)/i.test(String(t)) ? LK.tone("Failed") : LK.tone(String(t))) + '">' + E(t) + "</span>" : '<span class="lk-faint">-</span>'; }
  function link(e, id, t) { return id ? '<b data-e="' + e + '" data-id="' + id + '">' + E(t) + "</b>" : E(t || ""); }
  function card(title, inner, cls) { return '<div class="lk-card ' + (cls || "") + '"><div class="lk-h3" style="margin-bottom:6px">' + title + "</div>" + inner + "</div>"; }
  function table(head, rows) {
    return '<table class="t"><tr>' + head.map(function (h) { return "<th>" + h + "</th>"; }).join("") + "</tr>" +
      (rows.length ? rows.map(function (r) { return "<tr>" + r.map(function (c) { return "<td>" + (c == null ? "" : c) + "</td>"; }).join("") + "</tr>"; }).join("")
        : '<tr><td colspan="' + head.length + '" class="lk-faint">None</td></tr>') + "</table>";
  }
  function kv(pairs) { return table(["Field", "Value"], pairs.map(function (p) { return ['<span class="lk-muted">' + p[0] + "</span>", p[1]]; })); }
  function num(v) { return '<span class="num">' + v + "</span>"; }
  function ors(col, ids) { return ids.filter(Boolean).map(function (i) { return col + " eq " + i; }).join(" or ") || col + " eq " + NIL; }

  var OPPCOLS = "opportunityid,lam_oppid,name,estimatedvalue,msdyn_forecastcategory,lam_transactiontype,lam_slottingapproval,lam_shippingapproval," +
    "lam_acceptanceresult,lam_evaloutcome,lam_buyoutpo,lam_gatestatus,lam_forecastrisk,lam_toolownership,lam_ownershipdate,lam_acceptancewindowend,lam_extensionend," +
    "lam_extensionnote,lam_evaloverdue,lam_returnref,lam_orderreference,lam_licensekeys,lam_discounttier,lam_renewaluplift,lam_application,lam_node,lam_newfab," +
    "lam_originalapplication,lam_originalnode,lam_originalfab,lam_dealstatus,lam_approveddealvalue,lam_paymentterms,lam_margin,lam_evaluationterms," +
    "lam_withconfiguration,lam_upgradelocation,lam_refurbished,lam_subscriptionmonths," +
    "_lam_deal_value,_lam_installedasset_value,_parentaccountid_value,_lam_parentopportunity_value,_lam_renewalopportunity_value,_lam_coveredtoolopp_value";
  function opp(id) { return one("opportunity", id, OPPCOLS); }
  function opps(filter) { return q("opportunity", "?$select=" + OPPCOLS + "&$orderby=lam_oppid asc&$filter=" + filter); }
  function tt(o) { return LK.fv(o || {}, "lam_transactiontype"); }
  /* transaction type -> variant rule order type and TT-* rule (lam_variantrule) */
  var TT = { Reliant: ["System", "TT-RELIANT"], Upgrade: ["Upgrade", "TT-UPGRADE"], Evaluation: ["Evaluation", "TT-EVAL"], Software: ["Software", "TT-SOFTWARE"] };
  function rulesFor(o, extra) {
    var t = TT[tt(o)]; if (!t) { return Promise.resolve([]); }
    return rules(["lam_ordertype eq '" + t[0] + "'", "lam_name eq '" + t[1] + "'"].concat(extra || []).join(" or ")).then(function (rs) {
      return t[0] === "System" ? rs.filter(function (r) { return /^(REL-|TT-)/.test(r.lam_name); }) : rs;
    });
  }
  function kit(o) { return /without/i.test(LK.fv(o || {}, "lam_withconfiguration")); }
  /* Phase 1: these integration handlers still act on one fixed demo record and ignore the oppid they are sent, so their buttons only show
     on that record. Phase 2 makes the handlers record-driven and removes this map. */
  var FIXED = { extension: "23464", overdueCheck: "23464", resetBranch: "23466", resetBuyout: "23469", stewardFix: "23461", newUpgradeVersion: "23461",
    tierApproval: "23463", tierDecide: "23463", legalDecision: "23463", revInside: "70004", revRound2: "70004", approvePending: "70004", costCheck: "70004", revConfig: "70004" };
  function fixed(action, o) { return !FIXED[action] || (o && o.lam_oppid === FIXED[action]); }
  function shippingApproval(o) {
    if (!o || o.lam_transactiontype !== 520000004 || o.lam_shippingapproval === 520000001 ||
        /lost/i.test(LK.fv(o, "msdyn_forecastcategory")) || /passed/i.test(LK.fv(o, "lam_acceptanceresult"))) { return null; }
    return { label: "Approve shipping", icon: "check", payload: { action: "setShipping", oppid: o.lam_oppid, value: "Approved" },
      preview: "Sets shipping approval on <b>" + E(o.lam_oppid) + "</b> to Approved. Under REL-EVAL the ZEVL order is released only when the zero-value PO is booked and slotting is also approved, in any order." };
  }

  /* ---------- related strip: account, parent, deal, tool, primary quote, bookings, SAP orders */
  function related(o) {
    if (!o) { return Promise.resolve(""); }
    return Promise.all([q("quote", "?$select=quoteid,lam_quoteversionid,lam_isprimary&$orderby=lam_quoteversionid desc&$filter=_opportunityid_value eq " + o.opportunityid),
      q("lam_booking", "?$select=lam_bookingid,lam_name,lam_bookingstatus&$filter=_lam_opportunity_value eq " + o.opportunityid),
      q("salesorder", "?$select=salesorderid,lam_sapsoid,name&$filter=_opportunityid_value eq " + o.opportunityid)]).then(function (r) {
      var qt = r[0].filter(function (x) { return x.lam_isprimary; })[0] || r[0][0];
      var c = [];
      if (o._parentaccountid_value) { c.push(["Account", "account", o._parentaccountid_value, LK.fv(o, "_parentaccountid_value")]); }
      if (o._lam_parentopportunity_value) { c.push(["Strategic", "opportunity", o._lam_parentopportunity_value, LK.fv(o, "_lam_parentopportunity_value")]); }
      if (o._lam_deal_value) { c.push(["Deal", "opportunity", o._lam_deal_value, LK.fv(o, "_lam_deal_value")]); }
      if (o._lam_installedasset_value) { c.push(["Tool", "msdyn_customerasset", o._lam_installedasset_value, LK.fv(o, "_lam_installedasset_value")]); }
      if (o._lam_renewalopportunity_value) { c.push(["Renewal", "opportunity", o._lam_renewalopportunity_value, LK.fv(o, "_lam_renewalopportunity_value")]); }
      if (qt) { c.push(["Quote", "quote", qt.quoteid, qt.lam_quoteversionid]); }
      r[1].forEach(function (b) { c.push(["Booking", "lam_booking", b.lam_bookingid, b.lam_name + " · " + LK.fv(b, "lam_bookingstatus")]); });
      r[2].forEach(function (s) { c.push(["SAP", "salesorder", s.salesorderid, s.lam_sapsoid || s.name]); });
      return chips(c);
    });
  }
  function chips(c) {
    return '<div class="rel">' + c.map(function (x) { return '<span class="chip"><span class="lk-faint">' + E(x[0]) + "</span> " + link(x[1], x[2], x[3]) + "</span>"; }).join("") + "</div>";
  }
  function header(eyebrow, title, lead, rel) {
    return '<div class="lk-card" style="margin-top:0"><div class="hdr"><div class="grow"><div class="lk-eyebrow">' + E(eyebrow) + '</div><div style="font-size:20px;font-weight:600">' + title + "</div>" +
      (lead ? '<div class="lk-muted">' + E(lead) + "</div>" : "") + '</div><button class="lk-btn" id="refresh">&#x21bb; Refresh</button></div>' + (rel || "") + "</div>";
  }

  /* ---------- actions: preview, then confirm */
  function show(html) { LK.$("#out").innerHTML = html; bind(LK.$("#out")); }
  function confirm(label, preview, run) {
    var id = "c" + Math.random().toString(36).slice(2, 8);
    show('<div class="lk-card hl-warn"><div class="lk-h3">' + E(label) + '</div><div class="lk-small" style="margin:4px 0 8px">' + preview + '</div><div class="acts" id="' + id + '"></div></div>');
    LK.buttons(document.getElementById(id), [{ label: "Confirm", icon: "check", cls: "primary", fn: run }, { label: "Cancel", icon: "x", fn: function () { show(""); } }]);
    LK.$("#out").scrollIntoView({ block: "nearest" });
  }
  function wait(logId, label, onComplete) {
    var n = 0;
    show('<div class="lk-card hl-warn">' + E(label) + " &hellip;</div>");
    (function poll() {
      LK.X().WebApi.retrieveRecord("lam_integrationlog", logId, "?$select=lam_logstatus,lam_businessstate").then(function (g) {
        if (g.lam_logstatus === 520000004 || g.lam_logstatus === 520000002) {
          show('<div class="lk-card ' + (g.lam_logstatus === 520000004 ? "hl-ok" : "hl-bad") + '">' + E(g.lam_businessstate) +
            '<div class="lk-small lk-faint">Follow-on integration steps run in the background; the page refreshes again in 15 s.</div></div>');
          var after = onComplete || refresh;
          after(); setTimeout(after, 15000);
        } else if (++n < 90) { setTimeout(poll, 2000); }
      });
    })();
  }
  function act(label, payload, onComplete) {
    var body = { lam_name: "S2 " + payload.action, lam_system: 520000021, lam_operation: "S2Action", lam_direction: 520000000, lam_logstatus: 520000000,
      lam_retrycount: 0, lam_businessstate: label, lam_request: JSON.stringify(payload) };
    LK.X().WebApi.createRecord("lam_integrationlog", body).then(function (r) { wait(r.id, label, onComplete); }, function (e) { show('<div class="lk-card hl-bad">' + E(e.message) + "</div>"); });
  }
  /* Same as the PO Intake Board / "Run PO Intake Agent": booking -> Validating, then an Intake log for the agent. */
  function intake(b) {
    var label = "PO Intake Agent: PO " + b.lam_ponumber;
    LK.X().WebApi.updateRecord("lam_booking", b.lam_bookingid, { lam_bookingstatus: 520000001 }).then(function () {
      return LK.X().WebApi.createRecord("lam_integrationlog", { lam_name: "PO Intake Agent Intake", lam_system: 520000014, lam_operation: "Intake", lam_direction: 520000000,
        lam_logstatus: 520000000, lam_retrycount: 0, "lam_booking@odata.bind": "/lam_bookings(" + b.lam_bookingid + ")", lam_businessstate: "PO " + b.lam_ponumber + " queued to the PO Intake Agent." });
    }).then(function (r) { wait(r.id, label); }, function (e) { show('<div class="lk-card hl-bad">' + E(e.message) + "</div>"); });
  }
  /* list items: { label, icon, cls, preview, payload } (S2Action) or { ..., run: fn } */
  /* Bars are often built before the page HTML is inserted (views await further queries), so their buttons are filled by bind(). */
  var bars = {};
  function fillBars() {
    Object.keys(bars).forEach(function (id) {
      var el = document.getElementById(id); if (!el) { return; }
      var list = bars[id]; delete bars[id];
      LK.buttons(el, list.filter(Boolean).map(function (b) {
        return { label: b.label, icon: b.icon || "play", cls: b.cls || "", fn: function () {
          confirm(b.label, b.preview || "Sends this step to the integration service.", function () { if (b.run) { b.run(); } else { act(b.label, b.payload, b.onComplete); } });
        } };
      }));
    });
  }
  function bar(list) {
    var id = "a" + Math.random().toString(36).slice(2, 8);
    bars[id] = list;
    setTimeout(fillBars, 0);
    return '<div class="acts" id="' + id + '"></div>';
  }

  /* ---------- shared data blocks */
  function rules(filter) {
    return q("lam_variantrule", "?$select=lam_name,lam_ruletype,lam_ordertype,lam_trigger,lam_requirement,lam_setting,lam_active,lam_approverrole,lam_threshold," +
      "lam_watchedinput,lam_comparator,lam_sequence,lam_variantruleid&$orderby=lam_sequence asc" + (filter ? "&$filter=" + filter : ""));
  }
  function ruleTable(rs, cols) {
    return table(["Rule", "Type", "Order type", "Trigger", "Requirement", "Setting"].concat(cols ? ["Role", "Threshold"] : []), rs.map(function (r) {
      return [link("lam_variantrule", r.lam_variantruleid, r.lam_name) + (r.lam_active ? "" : ' <span class="lk-pill bad">off</span>'), E(LK.fv(r, "lam_ruletype")), E(r.lam_ordertype || "All"),
        E(r.lam_trigger), E(r.lam_requirement), "<b>" + E(r.lam_setting) + "</b>"].concat(cols ? [E(r.lam_approverrole || ""), r.lam_threshold == null ? "" : E(r.lam_threshold + " " + (r.lam_comparator || ""))] : []);
    }));
  }
  function logs(oppGuids, extra, title) {
    var f = oppGuids.filter(Boolean).map(function (i) { return "_lam_opportunity_value eq " + i; }).concat(extra || []);
    if (!f.length) { return Promise.resolve(""); }
    return q("lam_integrationlog", "?$select=lam_integrationlogid,lam_operation,lam_logstatus,lam_businessstate,createdon,lam_system&$orderby=createdon desc&$top=14&$filter=" +
      f.join(" or ")).then(function (r) {
      return card(title || "Integration activity", table(["When", "System", "Operation", "Status", "Business state"], r.map(function (g) {
        return [LK.ago(g.createdon), E(LK.fv(g, "lam_system")), link("lam_integrationlog", g.lam_integrationlogid, g.lam_operation), pill(LK.fv(g, "lam_logstatus")), E(g.lam_businessstate)];
      })));
    });
  }
  function orders(oppGuids) {
    return q("salesorder", "?$select=salesorderid,name,lam_sapsoid,lam_ordertype,lam_releaserule,lam_quoteversion,lam_customerpo,lam_billingref,totalamount,_opportunityid_value&$filter=" + ors("_opportunityid_value", oppGuids));
  }
  function orderTable(r) {
    return table(["SAP order", "Opportunity", "Order type", "Quote version", "Customer PO", "Release rule", "Billing", "Value"], r.map(function (s) {
      return [link("salesorder", s.salesorderid, s.lam_sapsoid || s.name), E(LK.fv(s, "_opportunityid_value")), pill(LK.fv(s, "lam_ordertype")), E(s.lam_quoteversion),
        E(s.lam_customerpo), "<b>" + E(s.lam_releaserule) + "</b>", E(s.lam_billingref), num(LK.money(s.totalamount, 0))];
    }));
  }
  var BKCOLS = "lam_bookingid,lam_name,lam_ponumber,lam_bookingstatus,lam_poamount,lam_sapsoid,lam_holdreason,lam_requireddocs,lam_billingref,lam_pooppref,lam_poquoteref,_lam_opportunity_value,_lam_quote_value";
  function bookings(filter) { return q("lam_booking", "?$select=" + BKCOLS + "&$orderby=lam_ponumber asc&$filter=" + filter); }
  /* bookings of these opportunities, plus POs that reference them ("FID 23464") but are not booked yet */
  function oppBookings(os) {
    var f = os.map(function (o) { return "_lam_opportunity_value eq " + o.opportunityid + " or contains(lam_pooppref,'FID " + o.lam_oppid + "')"; }).join(" or ");
    return f ? bookings(f) : Promise.resolve([]);
  }
  function bookingTable(r) {
    return table(["PO", "Booking", "Status", "Opportunity", "Amount", "SAP order", "Required documents / hold"], r.map(function (b) {
      return [link("lam_booking", b.lam_bookingid, b.lam_ponumber), E(b.lam_name), pill(LK.fv(b, "lam_bookingstatus")), E(LK.fv(b, "_lam_opportunity_value") || b.lam_pooppref),
        num(LK.money(b.lam_poamount, 0)), E(b.lam_sapsoid) + (b.lam_billingref ? '<div class="lk-small">Billing: <b>' + E(b.lam_billingref) + "</b></div>" : ""),
        E(b.lam_requireddocs || b.lam_holdreason || "")];
    }));
  }
  function received(b) { return b.lam_bookingstatus === 520000000 || b.lam_bookingstatus === 520000002; }
  function intakeBtn(b, extra) {
    return { label: "PO Intake: " + b.lam_ponumber, icon: "mail", cls: "primary", run: function () { intake(b); },
      preview: "Queues PO <b>" + E(b.lam_ponumber) + "</b> (" + E(LK.money(b.lam_poamount, 0)) + ", " + E(b.lam_pooppref || b.lam_poquoteref || "") + ") to the PO Intake Agent, " +
        "exactly as <i>Run intake agent</i> on the PO Intake Board. " + (extra || "The agent validates it against the quote and the booking rules, then books or holds it.") };
  }
  var QCOLS = "quoteid,lam_quoteversionid,totalamount,lam_isprimary,lam_versiontype,lam_configstatus,lam_orderreference,lam_licensekeys,paymenttermscode," +
    "lam_changesfromprevious,lam_ibhold,lam_evalterms,lam_ownership,_opportunityid_value";
  function quotes(oppGuids) { return q("quote", "?$select=" + QCOLS + "&$orderby=lam_quoteversionid asc&$filter=" + ors("_opportunityid_value", oppGuids)); }
  function quoteTable(r, extra) {
    return table(["Version", "Total", "Primary", "Type", "Config", "Terms", "Order ref"].concat(extra ? [extra[0]] : []), r.map(function (x) {
      return [link("quote", x.quoteid, x.lam_quoteversionid), num(LK.money(x.totalamount, 0)), x.lam_isprimary ? pill("Primary") : "",
        E(LK.fv(x, "lam_versiontype")), pill(LK.fv(x, "lam_configstatus")), E(LK.fv(x, "paymenttermscode")), E(x.lam_orderreference)].concat(extra ? [extra[1](x)] : []);
    }));
  }
  function slots(oppGuids) {
    return q("lam_slotrequest", "?$select=lam_slotrequestid,lam_name,lam_slotstatus,lam_requesteddate,lam_committedshipdate,lam_buildlocation,_lam_opportunity_value,_lam_quote_value&$filter=" + ors("_lam_opportunity_value", oppGuids)).then(function (r) {
      return table(["Slot", "Opportunity", "Quote", "Status", "Requested", "Committed ship", "Build"], r.map(function (s) {
        return [link("lam_slotrequest", s.lam_slotrequestid, s.lam_name), E(LK.fv(s, "_lam_opportunity_value")), E(LK.fv(s, "_lam_quote_value")), pill(LK.fv(s, "lam_slotstatus")),
          LK.day(s.lam_requesteddate), LK.day(s.lam_committedshipdate), E(s.lam_buildlocation)];
      }));
    });
  }
  function tasks(oppGuids) {
    return q("task", "?$select=activityid,subject,statecode,lam_resolution&$orderby=createdon desc&$filter=" + ors("_regardingobjectid_value", oppGuids)).then(function (r) {
      return table(["Task", "State", "Resolution"], r.map(function (t) { return [link("task", t.activityid, t.subject), pill(LK.fv(t, "statecode")), '<span class="lk-small">' + E(t.lam_resolution) + "</span>"]; }));
    });
  }

  /* ---------- page mount */
  function bind(root) {
    fillBars();
    Array.prototype.forEach.call((root || document).querySelectorAll("b[data-e], button[data-e]"), function (b) { b.onclick = function () { LK.open(b.getAttribute("data-e"), b.getAttribute("data-id")); }; });
  }
  function refresh() {
    if (!view) { return; }
    Promise.resolve(view()).then(function (h) { LK.$("#body").innerHTML = h; bind(LK.$("#body")); var r = LK.$("#refresh"); if (r) { r.onclick = refresh; } })
      .catch(function (e) { LK.$("#body").innerHTML = '<div class="lk-card hl-bad">' + E(e && e.message) + "</div>"; });
  }
  function mount(fn) {
    view = fn;
    if (!LK.X()) { LK.$("#body").innerHTML = '<div class="lk-empty">Open this page from a record in D365.</div>'; return; }
    if (!LK.recordId()) { LK.$("#body").innerHTML = '<div class="lk-empty">Save the record first.</div>'; return; }
    refresh();
  }
  function id() { return (LK.recordId() || "").replace(/[{}]/g, "").toLowerCase(); }

  return { q: q, one: one, pill: pill, link: link, card: card, table: table, kv: kv, num: num, ors: ors, opp: opp, opps: opps, tt: tt, TT: TT, rulesFor: rulesFor, kit: kit, fixed: fixed, OPPCOLS: OPPCOLS, id: id,
    related: related, chips: chips, header: header, shippingApproval: shippingApproval, confirm: confirm, act: act, intake: intake, bar: bar, show: show, rules: rules, ruleTable: ruleTable,
    logs: logs, orders: orders, orderTable: orderTable, bookings: bookings, oppBookings: oppBookings, bookingTable: bookingTable, received: received,
    intakeBtn: intakeBtn, quotes: quotes, quoteTable: quoteTable, slots: slots, tasks: tasks, refresh: refresh, mount: mount, NIL: NIL };
})();
