/* Lam Research demo - integration commands (solution LamSales).
   Users never touch the integration log: each command changes a business record or queues a log row,
   the Lam integration service (Azure) picks it up via the Dataverse webhook, and this script follows the
   resulting log rows live on the form (Sent -> Retrying -> Completed) and refreshes the record.
   - Opportunity: "Request Slot (Kinaxis)"  opens a pre-filled slot request (Scene 1.4)
   - Opportunity: "Get Cost (SAP S/4)"      queues SAP GetCost; reopens an approved deal if cost moved (Scene 1.5)
   - Opportunity: "Submit for Approval"     routes the deal to only the approvers whose rules fire (Scene 1.4)
   - Slot Request: "Submit to Kinaxis"      Submitted -> Kinaxis commit -> SAP sales order -> Approved
   - Booking: "Run PO Intake Agent"         form or multi-select grid; agent validates, books and releases (Scene 1.5)
   - Lead: "Submit to MDM" / "Activate Customer (MDM)"  duplicate + sanctions screen, prospect, activation releases held POs (Scene 1.6)
   - Quote: "Submit Revision"              re-approval only where the revision is worse than approved guardrails (Scene 2.5)
   - Quote: "Configure Service" / "Accept & Send to Icertis"; Agreement: "Activate Contract" (Scene 3.1) */
var Lam = window.Lam || {};
Lam.Integration = (function () {
    "use strict";
    var OPPTYPE = { Deal: 520000001, Transaction: 520000002, VPA: 520000004 };
    var SLOT = { Draft: 520000000, Submitted: 520000001, Changed: 520000003, Rejected: 520000004 };
    var LOG = { 520000000: "Sent", 520000001: "Acknowledged", 520000002: "Failed", 520000003: "Retrying", 520000004: "Completed" };
    var NOTE = "lam_int";

    function id(fc) {
        return fc.data.entity.getId().replace(/[{}]/g, "").toLowerCase();
    }

    function val(fc, name) {
        var a = fc.getAttribute(name);
        return a ? a.getValue() : null;
    }

    var lastLabel = "";
    function notify(fc, level, text) {
        if (level === "WARNING") { lastLabel = text; }
        fc.ui.setFormNotification(text, level, NOTE);
    }

    /* Live "Agent run" side pane (lam_/html/agentrun.html): a timeline of the log rows instead of a banner. */
    function openRun(label, filter, since, extra) {
        var sp = window.Xrm && Xrm.App && Xrm.App.sidePanes;
        if (!sp || !sp.createPane) { return false; }
        var parts = String(label || "Agent run").replace(/\.{3}$|\u2026$/, "").split(/:\s+/);
        var title = parts[0], lead = parts.slice(1).join(": ");
        var data = JSON.stringify(Object.assign({ title: title, lead: lead ? lead.charAt(0).toUpperCase() + lead.slice(1) : "", filter: filter,
            since: since }, extra || {}));
        var existing = sp.getPane && sp.getPane("lamrun");
        var p = existing ? Promise.resolve(existing) : sp.createPane({ title: "Agent run", paneId: "lamrun", canClose: true, width: 420 });
        p.then(function (pane) {
            sp.state = 1;
            if (pane.select) { pane.select(); }
            return pane.navigate({ pageType: "webresource", webresourceName: "lam_/html/agentrun.html", data: data });
        }).catch(function () { /* pane unavailable: the banner still carries the progress */ });
        return true;
    }

    /* Grid commands: follow the run in the pane and refresh the view as rows change - no "refresh the view" alert. */
    function watchGrid(grid, label, filter, since, timeoutSec) {
        openRun(label, filter, since);
        if (!grid || !grid.refresh) { return; }
        var started = Date.now(), last = "";
        (function tick() {
            Xrm.WebApi.retrieveMultipleRecords("lam_integrationlog", "?$select=lam_logstatus&$filter=" + filter).then(function (r) {
                var k = r.entities.map(function (l) { return l.lam_logstatus; }).join(",");
                var done = r.entities.length > 0 && r.entities.every(function (l) { return l.lam_logstatus === 520000004 || l.lam_logstatus === 520000002; });
                if (k !== last) { last = k; grid.refresh(); }
                if (!done && Date.now() - started < timeoutSec * 1000) { setTimeout(tick, 3000); } else { setTimeout(function () { grid.refresh(); }, 2500); }
            }, function () { /* the pane shows errors */ });
        }());
    }

    /* One focused HTML sheet (lam_/html/ask.html) instead of a chain of window.prompt boxes. Resolves to the values or null. */
    function ask(spec, height) {
        var key = "lam_ask:" + spec.key;
        try { localStorage.removeItem(key); } catch (e) { /* storage blocked */ }
        return Xrm.Navigation.navigateTo({ pageType: "webresource", webresourceName: "lam_/html/ask.html", data: JSON.stringify(spec) },
            { target: 2, position: 1, width: { value: 500, unit: "px" }, height: { value: height || 460, unit: "px" }, title: " " })
            .then(function () {
                var v = null;
                try { v = localStorage.getItem(key); localStorage.removeItem(key); } catch (e) { /* storage blocked */ }
                return v ? JSON.parse(v) : null;
            });
    }

    function refresh(fc) {
        fc.data.refresh(false).then(function () {
            fc.ui.controls.forEach(function (c) {
                if (c.getControlType && c.getControlType() === "subgrid") {
                    c.refresh();
                }
            });
        });
    }

    /* Follow the log rows for this record created since `since` until all are Completed/Failed. */
    function watch(fc, lookupCol, since, timeoutSec) {
        watchFilter(fc, "_" + lookupCol + "_value eq " + id(fc) + " and createdon ge " + since.toISOString(), timeoutSec);
    }

    function watchFilter(fc, filter, timeoutSec) {
        var started = Date.now();
        var lastText = "";
        var since = (/createdon ge ([0-9T:.\-Z]+)/.exec(filter) || [])[1];
        var pane = openRun(lastLabel, filter, since, { timeout: timeoutSec + 60 });
        if (pane) {
            // the pane carries progress; the form only refreshes as rows change and shows a short, transient outcome
            fc.ui.clearFormNotification(NOTE);
            return watchQuiet(fc, filter, timeoutSec);
        }
        function tick() {
            Xrm.WebApi.retrieveMultipleRecords("lam_integrationlog",
                "?$select=lam_name,lam_logstatus,lam_retrycount,lam_httpstatus,lam_businessstate&$filter=" + filter + "&$orderby=createdon asc")
                .then(function (r) {
                    var rows = r.entities;
                    var done = rows.length > 0 && rows.every(function (l) { return l.lam_logstatus === 520000004 || l.lam_logstatus === 520000002; });
                    var failed = rows.some(function (l) { return l.lam_logstatus === 520000002; });
                    var text = rows.map(function (l) {
                        var s = l.lam_name + ": " + LOG[l.lam_logstatus];
                        if (l.lam_retrycount) { s += " (retries " + l.lam_retrycount + ")"; }
                        if (l.lam_businessstate && (done || l.lam_logstatus === 520000003)) { s += " - " + l.lam_businessstate; }
                        return s;
                    }).join("  |  ") || "Waiting for the Lam integration service...";
                    if (text !== lastText) {
                        notify(fc, failed ? "ERROR" : (done ? "INFO" : "WARNING"), text);
                        lastText = text;
                        refresh(fc);
                    }
                    if (!done && Date.now() - started < timeoutSec * 1000) {
                        setTimeout(tick, 2000);
                    } else if (!done) {
                        notify(fc, "WARNING", text + "  (still processing - see the Integration Log)");
                    }
                }, function (e) { notify(fc, "ERROR", e.message); });
        }
        setTimeout(tick, 1500);
    }

    function watchQuiet(fc, filter, timeoutSec) {
        var started = Date.now(), last = "";
        function tick() {
            Xrm.WebApi.retrieveMultipleRecords("lam_integrationlog", "?$select=lam_logstatus,lam_retrycount,lam_businessstate&$filter=" + filter +
                "&$orderby=createdon asc").then(function (r) {
                var rows = r.entities;
                var done = rows.length > 0 && rows.every(function (l) { return l.lam_logstatus === 520000004 || l.lam_logstatus === 520000002; });
                var failed = rows.some(function (l) { return l.lam_logstatus === 520000002; });
                var k = JSON.stringify(rows);
                if (k !== last) { last = k; refresh(fc); }
                if (done) {
                    var outcome = (rows[rows.length - 1].lam_businessstate || "Done").split("\n")[0];
                    fc.ui.setFormNotification(outcome, failed ? "ERROR" : "INFO", NOTE);
                    if (!failed) { setTimeout(function () { fc.ui.clearFormNotification(NOTE); }, 9000); }
                } else if (Date.now() - started < timeoutSec * 1000) {
                    setTimeout(tick, 2000);
                }
            }, function (e) { notify(fc, "ERROR", e.message); });
        }
        setTimeout(tick, 1500);
    }

    function saved(fc) {
        return fc.ui.getFormType() !== 1 && !fc.data.entity.getIsDirty();
    }

    /* ---------- Opportunity: Get Cost (SAP S/4) ---------- */
    function getCost(fc) {
        var since = new Date(Date.now() - 5000);
        fc.data.save().then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", {
                lam_name: "SAP S/4HANA GetCost", lam_system: 520000000, lam_operation: "GetCost", lam_direction: 520000000,
                lam_logstatus: 520000000, lam_retrycount: 0, "lam_opportunity@odata.bind": "/opportunities(" + id(fc) + ")",
                lam_businessstate: "Deal analysis: requesting current product cost from SAP S/4HANA."
            });
        }).then(function () {
            notify(fc, "WARNING", "SAP S/4HANA GetCost: Sent");
            watch(fc, "lam_opportunity", since, 45);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function isDeal(fc) {
        var t = val(fc, "lam_opptype");
        return fc.ui.getFormType() !== 1 && (t === OPPTYPE.Deal || t === OPPTYPE.VPA);
    }

    /* ---------- Opportunity: Submit for Approval (Power Automate Approvals) ---------- */
    var DEAL = { Draft: 520000000, InApproval: 520000001, Approved: 520000002, Reopened: 520000003, Rejected: 520000004 };

    function submitDeal(fc) {
        var since = new Date(Date.now() - 5000);
        fc.data.save().then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", {
                lam_name: "Deal approval submission", lam_system: 520000013, lam_operation: "SubmitDeal", lam_direction: 520000000,
                lam_logstatus: 520000000, lam_retrycount: 0, "lam_opportunity@odata.bind": "/opportunities(" + id(fc) + ")",
                lam_businessstate: "Deal submitted: evaluating approval rules."
            });
        }).then(function () {
            notify(fc, "WARNING", "Deal approval: evaluating approval rules...");
            watch(fc, "lam_opportunity", since, 30);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function canSubmitDeal(fc) {
        var s = val(fc, "lam_dealstatus");
        return isDeal(fc) && (s === null || s === DEAL.Draft || s === DEAL.Reopened || s === DEAL.Rejected);
    }

    /* ---------- Quote: Validate Configuration (SAP VC) ---------- */
    function validateConfig(fc) {
        // Mach IQ (BRD config-rules demo) quotes are checked by the scripted rules in the Configure tab, not the SAP VC mock
        var cfg = val(fc, "lam_configuration") || "";
        var t = fc.ui.tabs.get("lam_ttab_configure");
        if (cfg.indexOf("Mach IQ") === 0 && t) {
            t.setVisible(true); t.setFocus();
            notify(fc, "INFO", "Mach IQ configuration rules run in the Configure tab (demo model)");
            return;
        }
        var since = new Date(Date.now() - 5000);
        fc.data.save().then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", {
                lam_name: "SAP S/4HANA VCCheck", lam_system: 520000000, lam_operation: "VCCheck", lam_direction: 520000000,
                lam_logstatus: 520000000, lam_retrycount: 0, "lam_quote@odata.bind": "/quotes(" + id(fc) + ")",
                lam_businessstate: "Configuration sent to SAP Variant Configuration for a consistency check."
            });
        }).then(function () {
            notify(fc, "WARNING", "SAP S/4HANA VCCheck: Sent");
            watch(fc, "lam_quote", since, 45);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function isQuoteSaved(fc) {
        return fc.ui.getFormType() !== 1;
    }

    /* ---------- Quote: Submit Revision (approval guardrails) ---------- */
    function submitRevision(fc) {
        var since = new Date(Date.now() - 5000);
        fc.data.save().then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", {
                lam_name: "Quote revision approval", lam_system: 520000013, lam_operation: "SubmitDeal", lam_direction: 520000000,
                lam_logstatus: 520000000, lam_retrycount: 0, "lam_quote@odata.bind": "/quotes(" + id(fc) + ")",
                lam_businessstate: "Quote revision submitted: comparing with the approved version and its guardrails."
            });
        }).then(function () {
            notify(fc, "WARNING", "Quote revision: checking approval guardrails...");
            watch(fc, "lam_quote", since, 45);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function canSubmitRevision(fc) {
        return fc.ui.getFormType() !== 1 && val(fc, "lam_isprimary") !== true;
    }

    /* ---------- Opportunity: Request Slot (Kinaxis) ---------- */
    function newSlotRequest(fc) {
        var opp = { id: id(fc), name: val(fc, "name"), entityType: "opportunity" };
        Xrm.WebApi.retrieveMultipleRecords("quote",
            "?$select=quoteid,name&$filter=_opportunityid_value eq " + opp.id + " and statecode ne 3&$orderby=modifiedon desc&$top=1")
            .then(function (q) {
                var params = {
                    lam_name: "CTL-" + String(Math.floor(600000 + Math.random() * 399999)),
                    lam_opportunity: [opp], lam_slotstatus: SLOT.Draft
                };
                var close = val(fc, "estimatedclosedate");
                var d = close ? new Date(close.getTime()) : new Date();
                d.setMonth(d.getMonth() + 9);
                params.lam_requesteddate = d.toISOString().slice(0, 10);
                if (q.entities.length) {
                    params.lam_quote = [{ id: q.entities[0].quoteid, name: q.entities[0].name, entityType: "quote" }];
                }
                return Xrm.Navigation.openForm({ entityName: "lam_slotrequest", openInNewWindow: false }, params);
            }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function isTransaction(fc) {
        return fc.ui.getFormType() !== 1 && val(fc, "lam_opptype") === OPPTYPE.Transaction;
    }

    /* ---------- Slot Request: Submit to Kinaxis ---------- */
    function submitSlot(fc) {
        if (!val(fc, "lam_requesteddate")) {
            notify(fc, "ERROR", "Enter the Customer Requested Date before submitting to Kinaxis.");
            return;
        }
        var since = new Date(Date.now() - 5000);
        fc.getAttribute("lam_slotstatus").setValue(SLOT.Submitted);
        fc.data.save().then(function () {
            notify(fc, "WARNING", "Submitted to Kinaxis - quote held until a ship date is committed.");
            watch(fc, "lam_slotrequest", since, 60);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function canSubmitSlot(fc) {
        var s = val(fc, "lam_slotstatus");
        return s === null || s === SLOT.Draft || s === SLOT.Changed || s === SLOT.Rejected;
    }

    /* ---------- Booking (PO inbox): Run PO Intake Agent ---------- */
    var BOOKING = { Received: 520000000, Validating: 520000001, Held: 520000002 };

    function queueIntake(bookingId) {
        return Xrm.WebApi.updateRecord("lam_booking", bookingId, { lam_bookingstatus: BOOKING.Validating }).then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", {
                lam_name: "PO Intake Agent Intake", lam_system: 520000014, lam_operation: "Intake", lam_direction: 520000000,
                lam_logstatus: 520000000, lam_retrycount: 0, "lam_booking@odata.bind": "/lam_bookings(" + bookingId + ")",
                lam_businessstate: "PO queued for the intake agent: extract, validate, book."
            });
        });
    }

    function runPoIntake(fc) {
        var since = new Date(Date.now() - 5000);
        fc.data.save().then(function () {
            return queueIntake(id(fc));
        }).then(function () {
            notify(fc, "WARNING", "PO Intake Agent: validating purchase order...");
            watch(fc, "lam_booking", since, 60);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function canRunPoIntake(fc) {
        var s = val(fc, "lam_bookingstatus");
        return fc.ui.getFormType() !== 1 && (s === null || s === BOOKING.Received || s === BOOKING.Held);
    }

    /* ids: id strings (classic grid) or item references (modern command) */
    function runPoIntakeGrid(ids, grid) {
        if (!ids || !ids.length) {
            Xrm.Navigation.openAlertDialog({ title: "Run PO Intake Agent", text: "Select one or more purchase orders in the list, then run the agent again. Or use View Intake Board to run it on a single PO." });
            return;
        }
        var clean = ids.map(function (x) { return (typeof x === "string" ? x : x.Id).replace(/[{}]/g, "").toLowerCase(); });
        var since = new Date(Date.now() - 5000).toISOString();
        Promise.all(clean.map(queueIntake)).then(function () {
            watchGrid(grid, "PO Intake Agent: " + clean.length + " purchase order" + (clean.length > 1 ? "s" : "") + " \u2014 extract, validate, book",
                "createdon ge " + since, since, 120);
        }, function (e) { Xrm.Navigation.openErrorDialog({ message: e.message }); });
    }

    function hasSelection(ids) {
        return !!(ids && ids.length);
    }

    function isEmailSelection(ids, typeName) {
        return !!(ids && ids.length) && (!typeName || typeName === "email");
    }

    /* ---------- Email (spares inbox, Act IV): Run Spares Intake Agent on the selected emails, or on every open spares email ----------
       ids: id strings (classic email grid) or item references (modern command on the Activity grid; non-email activities are skipped) */
    function runSparesIntakeGrid(ids, grid) {
        var clean = (ids || []).filter(function (x) { return typeof x === "string" || !x.TypeName || x.TypeName === "email"; })
            .map(function (x) { return (typeof x === "string" ? x : x.Id).replace(/[{}]/g, "").toLowerCase(); });
        var since = new Date(Date.now() - 5000).toISOString();
        var what = clean.length ? clean.length + " email" + (clean.length > 1 ? "s" : "") : "All open spares emails";
        Xrm.WebApi.createRecord("lam_integrationlog", {
            lam_name: "Spares Intake Agent Intake", lam_system: 520000017, lam_operation: "Intake", lam_direction: 520000000,
            lam_logstatus: 520000000, lam_retrycount: 0, lam_request: JSON.stringify({ emailIds: clean }),
            lam_businessstate: what + " queued for the Spares Intake agent."
        }).then(function () {
            watchGrid(grid, "Spares Intake Agent: " + what + " \u2014 read, match, quote or order", "createdon ge " + since, since, 240);
        }, function (e) { Xrm.Navigation.openErrorDialog({ message: e.message }); });
    }

    /* ---------- Lead (new customer request): Submit to MDM / Activate Customer (MDM) ---------- */
    var REQ = { Submitted: 520000000, DuplicateCheck: 520000001, SanctionsCheck: 520000002, ProspectCreated: 520000003, Active: 520000004, Rejected: 520000005 };

    function mdmCall(fc, op, label, state) {
        var since = new Date(Date.now() - 5000);
        fc.data.save().then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", {
                lam_name: "Informatica MDM " + op, lam_system: 520000003, lam_operation: op, lam_direction: 520000000,
                lam_logstatus: 520000000, lam_retrycount: 0, "lam_lead@odata.bind": "/leads(" + id(fc) + ")",
                lam_businessstate: state
            });
        }).then(function () {
            notify(fc, "WARNING", label);
            watch(fc, "lam_lead", since, 45);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function submitMdm(fc) {
        mdmCall(fc, "CustomerRequest", "Informatica MDM: duplicate and sanctions screening...",
            "New customer request sent to MDM: duplicate (name + alias) and denied-party screening.");
    }

    function canSubmitMdm(fc) {
        var s = val(fc, "lam_requeststatus");
        return fc.ui.getFormType() !== 1 && (s === null || s === REQ.Submitted || s === REQ.DuplicateCheck || s === REQ.SanctionsCheck);
    }

    function activateMdm(fc) {
        mdmCall(fc, "ActivateCustomer", "Informatica MDM: activating customer and creating SAP sold-to...",
            "Activation requested: MDM golden record to Active and distributed to SAP S/4HANA.");
    }

    function canActivateMdm(fc) {
        return fc.ui.getFormType() !== 1 && val(fc, "lam_requeststatus") === REQ.ProspectCreated;
    }

    /* ---------- Services (Scene 3.1): Quote "Configure Service" / "Accept & Send to Icertis", Agreement "Activate Contract" ---------- */
    var ENGINE = 520000015, VERSION_ACCEPTED = 520000002, AGR_ESTIMATE = 690970000;

    function engineCall(fc, op, lookupCol, eset, state, label, timeoutSec, request) {
        var since = new Date(Date.now() - 5000);
        var body = {
            lam_name: "Service Contract Engine " + op, lam_system: ENGINE, lam_operation: op, lam_direction: 520000000,
            lam_logstatus: 520000000, lam_retrycount: 0, lam_businessstate: state
        };
        body[lookupCol + "@odata.bind"] = "/" + eset + "(" + id(fc) + ")";
        if (request) { body.lam_request = JSON.stringify(request); }
        fc.data.save().then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", body);
        }).then(function () {
            notify(fc, "WARNING", label);
            watch(fc, lookupCol, since, timeoutSec);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function isServiceQuote(fc) {
        return fc.ui.getFormType() !== 1 && (!!val(fc, "lam_serviceconfig") || /^Created from Account 360/.test(val(fc, "description") || ""));
    }

    /* Save only when needed and never let a slow or stuck save keep the dialog from opening */
    function saveIfDirty(fc, capMs) {
        if (!fc.data.entity.getIsDirty()) { return Promise.resolve(); }
        return Promise.race([fc.data.save(), new Promise(function (res) { setTimeout(res, capMs || 5000); })]);
    }

    function configureService(fc) {
        var since = new Date(Date.now() - 5000);
        saveIfDirty(fc).then(function () {
            return Xrm.Navigation.navigateTo({ pageType: "webresource", webresourceName: "lam_/html/serviceconfig.html", data: id(fc) },
                { target: 2, position: 1, width: { value: 560, unit: "px" }, height: { value: 680, unit: "px" }, title: "Configure service" });
        }).then(function () {
            notify(fc, "WARNING", "Service Contract Engine: pricing the configuration...");
            watch(fc, "lam_quote", since, 90);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    var resultsQuote = {};
    /* Scene 3.2: a quote with a results-based (CoC Optimization) line is modelled in the same dialog. */
    function isResultsQuote(fc) {
        var qid = fc.ui.getFormType() !== 1 && id(fc);
        if (!qid) { return Promise.resolve(false); }
        if (resultsQuote[qid] !== undefined) { return Promise.resolve(resultsQuote[qid]); }
        return Xrm.WebApi.retrieveMultipleRecords("quotedetail", "?$select=quotedetailid&$top=1&$filter=_quoteid_value eq " + qid +
            " and (productid/productnumber eq 'SVC-COC-OPT' or productid/productnumber eq 'SVC-SPARES-FCST')").then(function (r) {
            resultsQuote[qid] = r.entities.length > 0;
            return resultsQuote[qid];
        }, function () { return false; });
    }

    function canConfigureService(fc) {
        if (val(fc, "lam_versiontype") === VERSION_ACCEPTED) { return false; }
        return isServiceQuote(fc) ? true : isResultsQuote(fc);
    }

    function releaseServiceQuote(fc) {
        engineCall(fc, "QuoteRelease", "lam_quote", "quotes", "Quote Approver: release to customer.",
            "Quote Approver: releasing the quote to the customer...", 90,
            { decision: "Release", approver: Xrm.Utility.getGlobalContext().userSettings.userName });
    }

    function acceptService(fc) {
        engineCall(fc, "Accept", "lam_quote", "quotes", "Customer accepted the quote: assemble the contract in Icertis.",
            "Customer acceptance: Icertis contract assembly and SAP service order...", 90);
    }

    function canAcceptService(fc) {
        // stays enabled after acceptance until Icertis has created the contract, so a failed assembly can be re-sent
        return isServiceQuote(fc) && !!val(fc, "lam_serviceconfig") && !(val(fc, "lam_versiontype") === VERSION_ACCEPTED && val(fc, "lam_agreement"));
    }

    function activateContract(fc) {
        engineCall(fc, "Activate", "lam_agreement", "msdyn_agreements", "Activate the contract: entitlements and asset coverage.",
            "Activating contract: entitlements and asset coverage...", 60);
    }

    function canActivateContract(fc) {
        return fc.ui.getFormType() !== 1 && !!val(fc, "lam_s4contract") && val(fc, "msdyn_systemstatus") === AGR_ESTIMATE;
    }

    /* A03 Deal Desk proposal: the agent writes the narrative, code renders the priced table; release only on an approved deal */
    var DEALDESK = 520000016, DEAL_APPROVED = 520000002, PROP_RELEASED = 520000001;

    function dealDeskCall(fc, op, state, label) {
        var since = new Date(Date.now() - 5000);
        saveIfDirty(fc).then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", {
                lam_name: "Deal Desk Agent " + op, lam_system: DEALDESK, lam_operation: op, lam_direction: 520000000,
                lam_logstatus: 520000000, lam_retrycount: 0, lam_businessstate: state, "lam_quote@odata.bind": "/quotes(" + id(fc) + ")"
            });
        }).then(function () {
            notify(fc, "WARNING", label);
            watch(fc, "lam_quote", since, 90);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function generateProposal(fc) {
        dealDeskCall(fc, "Proposal", "Deal desk agent drafting the customer proposal from the quote.", "Deal Desk agent: drafting the proposal...");
    }

    function canGenerateProposal(fc) {
        return isServiceQuote(fc) && !!val(fc, "lam_serviceconfig") && val(fc, "lam_proposalstatus") !== PROP_RELEASED;
    }

    function releaseProposal(fc) {
        dealDeskCall(fc, "ReleaseProposal", "Release the proposal to the customer.", "Releasing the proposal...");
    }

    /* Resolves true only when a draft proposal exists and the services deal is Approved (the service enforces the same rule) */
    function canReleaseProposal(fc) {
        if (!isServiceQuote(fc) || !val(fc, "lam_proposaldata") || val(fc, "lam_proposalstatus") === PROP_RELEASED) { return Promise.resolve(false); }
        var opp = fc.getAttribute("opportunityid") && fc.getAttribute("opportunityid").getValue();
        if (!opp || !opp.length) { return Promise.resolve(false); }
        return Xrm.WebApi.retrieveRecord("opportunity", opp[0].id.replace(/[{}]/g, ""), "?$select=_lam_deal_value").then(function (c) {
            return c._lam_deal_value ? Xrm.WebApi.retrieveRecord("opportunity", c._lam_deal_value, "?$select=lam_dealstatus") : null;
        }).then(function (d) { return !!d && d.lam_dealstatus === DEAL_APPROVED; }, function () { return false; });
    }

    /* Scene 3.4: generate the renewal deal / CID / quote from tool health and the customer price list once the window is open */
    var AGR_ACTIVE = 690970001;
    function generateRenewal(fc) {
        engineCall(fc, "GenerateRenewal", "lam_agreement", "msdyn_agreements", "Generate renewal: tool health, usage and customer price list.",
            "Generating renewal: sizing from tool health and pricing from the customer price list...", 60);
    }

    function canGenerateRenewal(fc) {
        var w = val(fc, "lam_renewalwindowstart");
        return fc.ui.getFormType() !== 1 && val(fc, "msdyn_systemstatus") === AGR_ACTIVE && !!w && new Date(w) <= new Date();
    }

    /* ---------- Act V: Field Service agents (5.1 micro-schedule, 5.2 alarm -> WO -> debrief, 5.3 billable, 5.5 warranty) ---------- */
    var FSAGENT = 520000018, EI = 520000011, INBOUND = 520000001;
    var SCHED = { Draft: 520000000, Review: 520000001, Released: 520000002, Replan: 520000003 };
    var BILLABLE = 520000002, WO_COMPLETED = 690970003, WO_POSTED = 690970004;
    var CASE_ALARM = 520000005, CASE_SR = 520000003, CLAIM_SUBMITTED = 520000001;

    function fsCall(fc, op, lookupCol, eset, state, label, timeoutSec, request) {
        var since = new Date(Date.now() - 5000);
        var body = {
            lam_name: "Field Service Agent " + op, lam_system: FSAGENT, lam_operation: op, lam_direction: 520000000,
            lam_logstatus: 520000000, lam_retrycount: 0, lam_businessstate: state
        };
        if (request) { body.lam_request = JSON.stringify(request); }
        body[lookupCol + "@odata.bind"] = "/" + eset + "(" + id(fc) + ")";
        fc.data.save().then(function () {
            return Xrm.WebApi.createRecord("lam_integrationlog", body);
        }).then(function () {
            notify(fc, "WARNING", label);
            watch(fc, lookupCol, since, timeoutSec);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function lookupName(fc, name) {
        var v = val(fc, name);
        return v && v.length ? v[0].name : "";
    }

    function isInstallWo(fc) {
        return fc.ui.getFormType() !== 1 && lookupName(fc, "msdyn_workordertype") === "Tool Install";
    }

    function woOpen(fc) {
        var s = val(fc, "msdyn_systemstatus");
        return s !== WO_COMPLETED && s !== WO_POSTED;
    }

    function buildMicroSchedule(fc) {
        fsCall(fc, "MicroSchedule", "lam_workorder", "msdyn_workorders", "Build the install micro-schedule from the procedure, parts and crew.",
            "Field Service Agent: building the micro-schedule (procedure steps, kit supply, dependencies)...", 90);
    }

    function canBuildMicroSchedule(fc) {
        return isInstallWo(fc) && woOpen(fc);
    }

    function releaseSchedule(fc) {
        fsCall(fc, "ReleaseSchedule", "lam_workorder", "msdyn_workorders", "Release the reviewed micro-schedule: task work orders, crew bookings, field parts.",
            "Releasing the schedule: task work orders, crew bookings and field parts request...", 120);
    }

    function canReleaseSchedule(fc) {
        var s = val(fc, "lam_schedulestatus");
        return isInstallWo(fc) && woOpen(fc) && (s === SCHED.Draft || s === SCHED.Review || s === SCHED.Replan);
    }

    function isServiceWo(fc) {
        return fc.ui.getFormType() !== 1 && !isInstallWo(fc) && !!val(fc, "msdyn_servicerequest") && woOpen(fc);
    }

    function acceptWo(fc) {
        fsCall(fc, "AcceptWO", "lam_workorder", "msdyn_workorders", "Planner accepted the proposed work order: schedule it.",
            "Scheduling: skills, export control, badge and availability...", 90);
    }

    function canAcceptWo(fc) {
        var s = val(fc, "lam_schedulestatus");
        return isServiceWo(fc) && (s === SCHED.Draft || s === SCHED.Review) && !canRecordCustomerPo(fc) && !/^Held/.test(val(fc, "lam_customerauth") || "");
    }

    function recordCustomerPo(fc) {
        var limit = val(fc, "lam_costlimit"), cov = heldCoveredScope(fc);
        var xm = cov ? /extra scope ([\d,.]+) USD/.exec(val(fc, "lam_customerauth") || "") : null;
        ask({ key: "po", title: "Customer authorization", subtitle: cov ? "The customer's PO authorises the extra scope only; the covered work stays on the contract. Scheduling resumes as soon as you record it."
                : "The customer's PO authorises this billable estimate. Scheduling starts as soon as you record it.",
            icon: "file-text", primary: "Record PO & schedule",
            context: cov ? [["Work order", val(fc, "msdyn_name") || ""], ["Billing", (val(fc, "lam_billingbasis") === WARRANTY ? "Warranty" : "Entitled") + " + billable extra scope"],
                ["Extra scope to authorise", xm ? "$" + xm[1] : (val(fc, "lam_customerauth") || "-")]]
                : [["Work order", val(fc, "msdyn_name") || ""], ["Billing", "Billable (not entitled)"],
                ["Approved cost limit", limit ? "$" + Math.round(limit).toLocaleString("en-US") : "Set by the estimate"]],
            fields: [{ k: "po", label: "Customer PO number", value: "4500" + Math.floor(100000 + Math.random() * 899999), required: true,
                hint: "Received by email from the customer's purchasing team" }] }, 440).then(function (v) {
            if (!v || !v.po) { return; }
            fsCall(fc, "CustomerAuth", "lam_workorder", "msdyn_workorders", "Customer authorised the estimate with PO " + v.po + ".",
                "Customer authorization: recording PO " + v.po + " and scheduling...", 90, { po: v.po });
        });
    }

    function canRecordCustomerPo(fc) {
        if (heldCoveredScope(fc)) { return true; }
        return isServiceWo(fc) && val(fc, "lam_billingbasis") === BILLABLE && !/^(PO |Held for approval)/.test(val(fc, "lam_customerauth") || "");
    }

    // Covered (Entitled / Warranty) WO with a scope change held In Review: the customer's PO authorises the extra scope only.
    var ENTITLED = 520000000, WARRANTY = 520000001;
    function heldCoveredScope(fc) {
        var b = val(fc, "lam_billingbasis");
        return isServiceWo(fc) && (b === ENTITLED || b === WARRANTY) && val(fc, "lam_schedulestatus") === SCHED.Review &&
            /^Re-authorisation requested/.test(val(fc, "lam_customerauth") || "");
    }

    /* BQ: parts picker (catalog search), optional incident type and labor hours; old callers' {part} preset is still accepted */
    function scopeChange(fc, preset) {
        var p = preset || {}, key = "lam_ask:scope", b = val(fc, "lam_billingbasis");
        try { localStorage.removeItem(key); } catch (e) { /* storage blocked */ }
        var spec = { key: "scope", wo: val(fc, "msdyn_name") || "", auth: val(fc, "lam_customerauth") || "-", limit: val(fc, "lam_costlimit"),
            hours: p.hours != null ? p.hours : 4, covered: b === ENTITLED || b === WARRANTY };
        Xrm.Navigation.navigateTo({ pageType: "webresource", webresourceName: "lam_/html/scopechange.html", data: JSON.stringify(spec) },
            { target: 2, position: 1, width: { value: 640, unit: "px" }, height: { value: 680, unit: "px" }, title: " " })
            .then(function () {
                var v = null;
                try { v = localStorage.getItem(key); localStorage.removeItem(key); } catch (e) { /* storage blocked */ }
                v = v ? JSON.parse(v) : null;
                if (!v) { return; }
                var parts = v.parts || [];
                fsCall(fc, "ScopeChange", "lam_workorder", "msdyn_workorders", "Engineer reported a scope change on site.",
                    "Field Service Agent: re-estimating against the authorised cost limit...", 90,
                    { hours: Number(v.hours) || 0, parts: parts, incidentType: v.incidentType || null, part: parts.length ? parts[0].pn : (p.part || ""), reason: v.reason });
            });
    }

    function canScopeChange(fc) {
        return isServiceWo(fc) && val(fc, "lam_schedulestatus") === SCHED.Released;
    }

    function debrief(fc) {
        var go = function () {
            fsCall(fc, "Debrief", "lam_workorder", "msdyn_workorders", "Engineer completed the work: debrief.",
                "Debrief: installed base, CQ failure record, SAP confirmation, knowledge draft...", 120);
        };
        /* CP: a work order from a non-alarm case (e.g. a billable service request) settles on the Overview's Engineer debrief card */
        var cs = fc.getAttribute("msdyn_servicerequest"), cv = cs && cs.getValue();
        if (!cv || !cv.length || val(fc, "lam_billingbasis") === 520000001) { go(); return; }
        Xrm.WebApi.retrieveRecord("incident", cv[0].id.replace(/[{}]/g, ""), "?$select=lam_casetype").then(function (c) {
            if (c.lam_casetype === CASE_ALARM) { go(); return; }
            var t = fc.ui.tabs.get("lam_wotab_hero");
            if (t) { t.setFocus(); }
            Xrm.Navigation.openAlertDialog({ text: "This work order is not an alarm (break-fix) job. Use Submit debrief on the Engineer debrief card in the Overview: " +
                "it settles labor, parts, travel and expenses." });
        }, go);
    }

    function canDebrief(fc) {
        return isServiceWo(fc) && val(fc, "lam_schedulestatus") === SCHED.Released;
    }

    var caseWo = {};
    function canProposeWo(fc) {
        var t = val(fc, "lam_casetype"), st = fc.getAttribute("statecode");
        if (fc.ui.getFormType() === 1 || (st && st.getValue() !== 0) || (t !== CASE_ALARM && t !== CASE_SR)) { return false; }
        var cid = id(fc);
        if (caseWo[cid] !== undefined) { return Promise.resolve(!caseWo[cid]); }
        return Xrm.WebApi.retrieveMultipleRecords("msdyn_workorder", "?$select=msdyn_workorderid&$top=1&$filter=_msdyn_servicerequest_value eq " + cid)
            .then(function (r) { caseWo[cid] = r.entities.length > 0; return !caseWo[cid]; }, function () { return true; });
    }

    function proposeWo(fc) {
        caseWo[id(fc)] = undefined;
        fsCall(fc, "ProposeWO", "lam_incident", "incidents", "Troubleshoot the case and propose a work order.",
            "Troubleshooter + WO Generation agents: matching knowledge, entitlement and parts...", 90);
    }

    /* Scene 5.2: the engineer on site asks product support in Teams; the agent packages the case context into the card */
    function escalatePse(fc) {
        ask({ key: "pse", title: "Ask product support", subtitle: "Posts to Lam Product Support \u203a Etch Escalations in Teams with the alarm, tool, " +
            "coverage, work order and the agent's diagnosis attached. The answer comes back to this case.", icon: "send", primary: "Post to Teams",
            context: [["Case", val(fc, "lam_caseid") || val(fc, "title") || ""], ["Channel", "Lam Product Support \u203a Etch Escalations"]],
            fields: [{ k: "question", label: "Your question", type: "textarea", required: true,
                value: "Turbo pump replaced per the cited article, but PM2 vibration is still 9.1 mm/s RMS after the soak (limit 7.1). " +
                    "Foreline and mounting look fine. Is there a known issue on this tool or software level?" }] }, 520).then(function (v) {
            if (!v || !v.question) { return; }
            fsCall(fc, "EscalatePSE", "lam_incident", "incidents", "Field engineer escalated to product support in Teams.",
                "Field Service Agent: packaging the case and posting to Lam Product Support in Teams...", 45, { question: v.question });
        });
    }

    function canEscalatePse(fc) {
        var t = val(fc, "lam_casetype"), st = fc.getAttribute("statecode");
        return fc.ui.getFormType() !== 1 && !(st && st.getValue() !== 0) && (t === CASE_ALARM || t === CASE_SR);
    }

    /* EI server alarm (plus the duplicate a second later) for this tool; the case is created by the integration service */
    function simulateAlarm(fc) {
        var eq = val(fc, "lam_equipmentid");
        var since = new Date(Date.now() - 5000);
        Xrm.WebApi.retrieveMultipleRecords("incident", "?$select=incidentid&$filter=startswith(lam_alarmid,'ALM-')").then(function (r) {
            var alarmId = "ALM-" + (5001 + r.entities.length);
            var base = { equipmentId: eq, code: "(synthetic) TMP-VIB-HIGH", severity: "Critical", source: "EI-01 (EI Server Fab 1)",
                detail: "Turbo pump vibration 14.2 mm/s RMS (limit 7.1) on PM2; pump current rising" };
            function send(aid, ts) {
                var req = Object.assign({ alarmId: aid, timestamp: ts }, base);
                return Xrm.WebApi.createRecord("lam_integrationlog", {
                    lam_name: "Equipment Intelligence Alarm " + aid, lam_system: EI, lam_operation: "Alarm", lam_direction: INBOUND,
                    lam_logstatus: 520000000, lam_retrycount: 0, lam_request: JSON.stringify(req),
                    lam_businessstate: "EI alarm " + req.code + " on " + eq
                });
            }
            return send(alarmId, "2027-01-10T02:14:00Z").then(function () { return send(alarmId + "-DUP", "2027-01-10T02:14:05Z"); });
        }).then(function () {
            notify(fc, "WARNING", "Equipment Intelligence: alarm received for " + eq + "...");
            watchFilter(fc, "lam_operation eq 'Alarm' and createdon ge " + since.toISOString(), 60);
        }, function (e) { notify(fc, "ERROR", e.message); });
    }

    function canSimulateAlarm(fc) {
        return fc.ui.getFormType() !== 1 && !!val(fc, "lam_equipmentid");
    }

    function validateClaim(fc) {
        fsCall(fc, "ValidateWarranty", "lam_warrantyclaim", "lam_warrantyclaims", "Validate the warranty claim against the WO, parts life and entitlement.",
            "Validating the claim: parts life, labor, entitlement; ComplianceQuest NCR...", 90);
    }

    function canValidateClaim(fc) {
        return fc.ui.getFormType() !== 1 && val(fc, "lam_claimstatus") === CLAIM_SUBMITTED;
    }

    /* 5.6 field change / PCN campaign */
    var FC_DRAFT = 520000000, FC_CONFIRM = 520000001, PCN = 520000000;

    function findAffected(fc) {
        fsCall(fc, "FindAffected", "lam_fieldchange", "lam_fieldchanges", "Find the tools this change applies to across the installed base.",
            "Field Change Agent: scanning the installed base and checking as-maintained BOMs in Teamcenter...", 90);
    }

    function canFindAffected(fc) {
        var s = val(fc, "lam_fcstatus");
        return fc.ui.getFormType() !== 1 && val(fc, "lam_noticetype") === PCN && (s === FC_DRAFT || s === FC_CONFIRM);
    }

    function createCampaignWos(fc) {
        fsCall(fc, "CreateCampaignWOs", "lam_fieldchange", "lam_fieldchanges", "Create one campaign work order per affected tool in the customer's window.",
            "Creating campaign work orders in the customer's confirmed window...", 120);
    }

    function canCreateCampaignWos(fc) {
        return fc.ui.getFormType() !== 1 && val(fc, "lam_fcstatus") === FC_CONFIRM && !!val(fc, "lam_affectedtools") && /recorded by/i.test(val(fc, "lam_customertiming") || "");
    }

    /* Form onLoad for the Act V forms (work order, case, warranty claim): hands the form context to every lam_ HTML tab so its
       buttons run these commands in place; the pages re-render on fc.data.addOnLoad as the agents update the record.
       Tabs can load late (cold cache, collapsed tab) or be recreated, so keep checking and re-link any page without a context. */
    var heroTimer = null;
    /* A new lead raised from the account form's "Raise New Customer Request" opens on the MDM request tab
       (delayed so it wins over the OOB loaders that select Summary). */
    function focusMdmRequest(fc) {
        try {
            var s = fc.getAttribute("subject"), tab = fc.ui.tabs.get("lam_ltab_mdm");
            if (!tab || fc.ui.getFormType() !== 1 || !s || !/^New customer request/i.test(s.getValue() || "")) { return; }
            [300, 1200].forEach(function (ms) { setTimeout(function () { tab.setVisible(true); tab.setFocus(); }, ms); });
        } catch (e) { /* not a lead form */ }
    }

    function onLoadHero(ec) {
        var fc = ec.getFormContext(), formId = id(fc), busy = {};
        focusMdmRequest(fc);
        var ctls = fc.ui.controls.get().filter(function (ctl) {
            var n = ctl.getName && ctl.getName();
            return n && n.indexOf("WebResource_lam_") === 0 && ctl.getContentWindow;
        });
        if (heroTimer) { clearInterval(heroTimer); }
        if (!ctls.length) { return; }
        function link() {
            var alive;
            try { alive = id(fc) === formId; } catch (e) { alive = false; }
            if (!alive) { clearInterval(heroTimer); heroTimer = null; return; }
            ctls.forEach(function (ctl, i) {
                if (busy[i]) { return; }
                busy[i] = true;
                ctl.getContentWindow().then(function (w) {
                    busy[i] = false;
                    if (w && typeof w.setContext === "function" && !w.fc) { w.setContext(fc, Lam); }
                }, function () { busy[i] = false; /* control not rendered (tab collapsed) */ });
            });
        }
        link();
        heroTimer = setInterval(link, 500);
    }

    /* A form-context stand-in for a related record, so an HTML page can run these commands on it (e.g. the case story page
       accepting or debriefing the case's work order). attrs: column -> value, lookups as [{ id, name }]. */
    function recordContext(entityId, attrs, onChange, host) {
        return {
            data: {
                entity: { getId: function () { return entityId; }, getIsDirty: function () { return false; } },
                save: function () { return Promise.resolve(); },
                refresh: function () {
                    if (host) { host.data.refresh(false); }
                    if (onChange) { onChange(); }
                    return Promise.resolve();
                }
            },
            getAttribute: function (n) { return Object.prototype.hasOwnProperty.call(attrs, n) ? { getValue: function () { return attrs[n]; } } : null; },
            ui: {
                getFormType: function () { return 2; }, controls: [],
                setFormNotification: function (t, l) { if (host) { host.ui.setFormNotification(t, l, NOTE); } },
                clearFormNotification: function () { if (host) { host.ui.clearFormNotification(NOTE); } }
            }
        };
    }

    return {
        onLoadHero: onLoadHero, recordContext: recordContext,
        buildMicroSchedule: buildMicroSchedule, canBuildMicroSchedule: canBuildMicroSchedule, releaseSchedule: releaseSchedule,
        canReleaseSchedule: canReleaseSchedule, acceptWo: acceptWo, canAcceptWo: canAcceptWo, recordCustomerPo: recordCustomerPo,
        canRecordCustomerPo: canRecordCustomerPo, scopeChange: scopeChange, canScopeChange: canScopeChange, debrief: debrief,
        canDebrief: canDebrief, proposeWo: proposeWo, canProposeWo: canProposeWo, escalatePse: escalatePse, canEscalatePse: canEscalatePse,
        simulateAlarm: simulateAlarm,
        canSimulateAlarm: canSimulateAlarm, validateClaim: validateClaim, canValidateClaim: canValidateClaim,
        findAffected: findAffected, canFindAffected: canFindAffected, createCampaignWos: createCampaignWos, canCreateCampaignWos: canCreateCampaignWos,
        generateRenewal: generateRenewal, canGenerateRenewal: canGenerateRenewal,
        isServiceQuote: isServiceQuote, configureService: configureService, canConfigureService: canConfigureService, acceptService: acceptService, releaseServiceQuote: releaseServiceQuote,
        canAcceptService: canAcceptService, activateContract: activateContract, canActivateContract: canActivateContract,
        generateProposal: generateProposal, canGenerateProposal: canGenerateProposal, releaseProposal: releaseProposal, canReleaseProposal: canReleaseProposal,
        submitMdm: submitMdm, canSubmitMdm: canSubmitMdm, activateMdm: activateMdm, canActivateMdm: canActivateMdm,
        runPoIntake: runPoIntake, canRunPoIntake: canRunPoIntake, runPoIntakeGrid: runPoIntakeGrid, hasSelection: hasSelection, isEmailSelection: isEmailSelection,
        runSparesIntakeGrid: runSparesIntakeGrid, always: function () { return true; },
        getCost: getCost, isDeal: isDeal, submitDeal: submitDeal, canSubmitDeal: canSubmitDeal,
        validateConfig: validateConfig, isQuoteSaved: isQuoteSaved, submitRevision: submitRevision, canSubmitRevision: canSubmitRevision,
        newSlotRequest: newSlotRequest, isTransaction: isTransaction,
        submitSlot: submitSlot, canSubmitSlot: canSubmitSlot
    };
}());
