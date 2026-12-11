/* Lam Research demo - Opportunity form + command bar logic (solution LamSales).
   - Picks the Lam BPF from Lam Opportunity Type (strategic / transactional / deal).
   - Keeps lam_stage (Lam's stage as business data) in step with the BPF stage.
   - Writes missing gate fields to lam_gatestatus when a stage move is blocked.
   - "Create Transactional Opportunities" command on strategic opportunities (Scene 1.2). */
var Lam = window.Lam || {};
Lam.Opportunity = (function () {
    "use strict";
    var OPPTYPE = { Strategic: 520000000, Deal: 520000001, Transaction: 520000002, Placeholder: 520000003, VPA: 520000004 };
    var TXNTYPE = { Tools: 520000000, Services: 520000001 };
    // Deterministic IDs from provision_processes.py (uuid5), identical in every org
    var PROCESS = {
        520000000: "e94b7573-a72e-5dc6-8009-713f3987fda1",
        520000002: "30913116-4fe7-5bce-b738-bba4dd214e49",
        520000001: "e4efd7f0-e34e-5e5b-a512-f96ffc222d79",
        520000004: "e4efd7f0-e34e-5e5b-a512-f96ffc222d79"
    };
    var STAGES = ["Research", "Sizing", "Resourcing", "Qualification", "DTOR", "PTOR", "Commercial / Negotiate", "Ramp"];
    var GATE_NOTE = "lam_gate";
    var UNIQUE = { "e94b7573-a72e-5dc6-8009-713f3987fda1": "lam_strategicopportunityprocess", "30913116-4fe7-5bce-b738-bba4dd214e49": "lam_transactionopportunityprocess" };
    /* Gate approvals (POC gap s1a): env var lam_StageGateApprovers says which stages need a recorded approval; a completed
       "Gate approval: <stage> -> <next>" task on the opportunity is that approval. Loaded ahead because a stage move cannot wait. */
    var gateCfg = {}, gateDone = [];
    function refreshGates(fc) {
        var oid = fc.data.entity.getId().replace(/[{}]/g, "");
        if (!oid) { return; }
        Xrm.WebApi.retrieveMultipleRecords("environmentvariabledefinition", "?$select=defaultvalue&$filter=schemaname eq 'lam_StageGateApprovers'" +
            "&$expand=environmentvariabledefinition_environmentvariablevalue($select=value)").then(function (r) {
            var d = r.entities[0], v = d && (d.environmentvariabledefinition_environmentvariablevalue || [])[0];
            try { gateCfg = JSON.parse(v ? v.value : d.defaultvalue) || {}; } catch (e) { gateCfg = {}; }
        }, function () { gateCfg = {}; });
        Xrm.WebApi.retrieveMultipleRecords("task", "?$select=subject&$filter=_regardingobjectid_value eq " + oid +
            " and statecode eq 1 and startswith(subject,'Gate approval')").then(function (r) {
            gateDone = r.entities.map(function (t) { return t.subject; });
        }, function () { gateDone = []; });
    }

    function val(fc, name) {
        var a = fc.getAttribute(name);
        return a ? a.getValue() : null;
    }

    function stamp() {
        return new Date().toLocaleString();
    }

    function selectProcess(fc, userChange) {
        var target = PROCESS[val(fc, "lam_opptype")];
        var active = fc.data.process.getActiveProcess();
        if (!target || fc.ui.getFormType() === 1) {
            return;
        }
        if (active && active.getId().replace(/[{}]/g, "").toLowerCase() === target) {
            return;
        }
        // setActiveProcess reloads the form, and onLoad runs again. Keep the guard in sessionStorage
        // (module state is lost on reload), so a failed switch is tried at most once per record and session.
        var key = "lam_bpf|" + fc.data.entity.getId() + "|" + target;
        var store = window.sessionStorage;
        if (!userChange && store && store.getItem(key)) {
            return;
        }
        fc.data.process.getEnabledProcesses(function (enabled) {
            var ok = Object.keys(enabled || {}).some(function (id) {
                return id.replace(/[{}]/g, "").toLowerCase() === target;
            });
            if (!ok) {
                // BPF not in this app or no privilege: switching would only reload the form on the default process
                fc.ui.setFormNotification("The Lam business process for this opportunity type is not available in this app.", "WARNING", "lam_bpf");
                return;
            }
            if (store) { store.setItem(key, "1"); }
            fc.data.process.setActiveProcess(target, function () { /* switched */ });
        });
    }

    function onStageChange(ctx) {
        var fc = ctx.getFormContext();
        var stage = ctx.getEventArgs().getStage();
        var idx = STAGES.indexOf(stage.getName());
        var attr = fc.getAttribute("lam_stage");
        if (idx >= 0 && attr && attr.getValue() !== 520000000 + idx) {
            attr.setValue(520000000 + idx);
        }
        if (fc.getAttribute("lam_gatestatus")) {
            fc.getAttribute("lam_gatestatus").setValue("Gate passed into " + stage.getName() + " (" + stamp() + ")");
        }
        fc.ui.clearFormNotification(GATE_NOTE);
        fc.data.save();
    }

    function onPreStageChange(ctx) {
        var fc = ctx.getFormContext();
        var args = ctx.getEventArgs();
        if (args.getDirection && args.getDirection() !== "Next") {
            return;
        }
        var stage = fc.data.process.getActiveStage();
        var missing = [];
        stage.getSteps().forEach(function (s) {
            if (s.isRequired() && val(fc, s.getAttribute()) === null) {
                missing.push(s.getName());
            }
        });
        var proc = fc.data.process.getActiveProcess(), uname = proc && UNIQUE[proc.getId().replace(/[{}]/g, "").toLowerCase()];
        var rule = uname && (gateCfg[uname] || {})[stage.getName()];
        if (!missing.length && rule && rule.approval && !gateDone.some(function (t) { return t.indexOf("Gate approval: " + stage.getName() + " ") === 0; })) {
            args.preventDefault();
            var why = "Gate approval needed to leave " + stage.getName() + ": " + rule.approver + ". Request it from the Overview (Stage gates).";
            if (fc.getAttribute("lam_gatestatus")) { fc.getAttribute("lam_gatestatus").setValue(why + " (checked " + stamp() + ")"); }
            fc.ui.setFormNotification(why, "WARNING", GATE_NOTE);
            refreshGates(fc);
            return;
        }
        if (missing.length) {
            args.preventDefault();
            var msg = "Gate not met to leave " + stage.getName() + ". Missing: " + missing.join(", ") + ".";
            if (fc.getAttribute("lam_gatestatus")) {
                fc.getAttribute("lam_gatestatus").setValue(msg + " (checked " + stamp() + ")");
            }
            fc.ui.setFormNotification(msg, "WARNING", GATE_NOTE);
        }
    }

    function onLoad(ctx) {
        var fc = ctx.getFormContext();
        if (!fc.data.process) {
            return;
        }
        fc.data.process.addOnStageChange(onStageChange);
        if (fc.data.process.addOnPreStageChange) {
            fc.data.process.addOnPreStageChange(onPreStageChange);
        }
        if (fc.getAttribute("lam_opptype")) {
            fc.getAttribute("lam_opptype").addOnChange(function () { selectProcess(fc, true); });
        }
        selectProcess(fc);
        refreshGates(fc);
        connectOverview(fc);
    }

    /* Overview tab (lam_/html/oppoverview.html): hand it the form context so its buttons and gate chips act on this form.
       The iframe can load late (cold cache) or be recreated (tab switch), so keep checking and re-link any Overview without a context. */
    var overviewTimer = null;
    function connectOverview(fc) {
        var ctl = fc.getControl("WebResource_lam_osec_hero");
        if (!ctl || !ctl.getContentWindow) { return; }
        if (overviewTimer) { clearInterval(overviewTimer); }
        var formId = fc.data.entity.getId(), busy = false;
        function link() {
            if (busy) { return; }
            var alive;
            try { alive = fc.data.entity.getId() === formId; } catch (e) { alive = false; }
            if (!alive) { clearInterval(overviewTimer); overviewTimer = null; return; }
            busy = true;
            ctl.getContentWindow().then(function (w) {
                busy = false;
                if (w && typeof w.setContext === "function" && !w.fc) { w.setContext(fc, Lam); }
            }, function () { busy = false; });
        }
        link();
        overviewTimer = setInterval(link, 500);
    }

    /* ---- command bar ---- */
    function isStrategic(primaryControl) {
        return !!primaryControl && val(primaryControl, "lam_opptype") === OPPTYPE.Strategic && primaryControl.ui.getFormType() !== 1;
    }

    function lookupBind(fc, field, entitySet) {
        var v = val(fc, field);
        return v && v.length ? "/" + entitySet + "(" + v[0].id.replace(/[{}]/g, "") + ")" : null;
    }

    function setProcess(id, processId) {
        var req = {
            Target: { entityType: "opportunity", id: id },
            NewProcess: { entityType: "workflow", id: processId },
            getMetadata: function () {
                return {
                    boundParameter: null, operationType: 0, operationName: "SetProcess",
                    parameterTypes: {
                        Target: { typeName: "mscrm.crmbaseentity", structuralProperty: 5 },
                        NewProcess: { typeName: "mscrm.workflow", structuralProperty: 5 }
                    }
                };
            }
        };
        return Xrm.WebApi.online.execute(req);
    }

    function openRecommendedServices(primaryControl) {
        var fc = primaryControl;
        var id = fc.data.entity.getId().replace(/[{}]/g, "");
        Xrm.Navigation.navigateTo({
            pageType: "webresource",
            webresourceName: "lam_/html/gap_s1a.html",
            data: JSON.stringify({ view: "recommended", id: id })
        }, { target: 2, position: 1, width: { value: 82, unit: "%" }, height: { value: 88, unit: "%" }, title: "Add recommended services" });
    }

    function canAddRecommendedServices(fc) {
        var oppid = val(fc, "lam_oppid");
        return fc.ui.getFormType() !== 1 && oppid === "90008";
    }

    function createTransactions(primaryControl) {
        var fc = primaryControl;
        var id = fc.data.entity.getId().replace(/[{}]/g, "");
        var base = val(fc, "lam_oppid") || val(fc, "name");
        var plan = [
            { suffix: "Tool A - repeat configuration", txn: TXNTYPE.Tools },
            { suffix: "Tool B - first of kind (PLM target price)", txn: TXNTYPE.Tools },
            { suffix: "Services", txn: TXNTYPE.Services }
        ];
        var text = "Create " + plan.length + " transactional opportunities under " + base + "? " +
            plan.map(function (p) { return p.suffix; }).join("; ") +
            ". Each inherits customer, fab, node, application, deal and currency.";
        Xrm.Navigation.openConfirmDialog({ title: "Create Transactional Opportunities", text: text }).then(function (r) {
            if (!r.confirmed) {
                return;
            }
            Xrm.Utility.showProgressIndicator("Creating transactional opportunities...");
            var common = {
                lam_opptype: OPPTYPE.Transaction,
                lam_node: val(fc, "lam_node"),
                lam_application: val(fc, "lam_application"),
                lam_region: val(fc, "lam_region"),
                lam_stage: 520000000,
                "lam_parentopportunity@odata.bind": "/opportunities(" + id + ")"
            };
            [["parentaccountid", "accounts"], ["lam_functionallocation", "msdyn_functionallocations"],
             ["lam_deal", "opportunities"], ["transactioncurrencyid", "transactioncurrencies"],
             ["pricelevelid", "pricelevels"]].forEach(function (m) {
                var b = lookupBind(fc, m[0], m[1]);
                if (b) { common[m[0] + "@odata.bind"] = b; }
            });
            var jobs = plan.map(function (p) {
                var rec = Object.assign({}, common, { name: base + " - " + p.suffix, lam_transactiontype: p.txn });
                return Xrm.WebApi.createRecord("opportunity", rec).then(function (res) {
                    return setProcess(res.id, PROCESS[OPPTYPE.Transaction]).then(function () { return res.id; });
                });
            });
            Promise.all(jobs).then(function () {
                Xrm.Utility.closeProgressIndicator();
                fc.ui.setFormNotification(plan.length + " transactional opportunities created and linked to " + base + ".", "INFO", "lam_txn");
                var grid = fc.getControl("lam_transactions");
                if (grid) { grid.refresh(); }
            }, function (e) {
                Xrm.Utility.closeProgressIndicator();
                Xrm.Navigation.openErrorDialog({ message: e.message });
            });
        });
    }

    return { onLoad: onLoad, createTransactions: createTransactions, openRecommendedServices: openRecommendedServices,
        canAddRecommendedServices: canAddRecommendedServices, isStrategic: isStrategic, refreshGates: refreshGates };
}());
