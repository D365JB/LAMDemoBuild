/* Lam Research demo - Opportunity form + command bar logic (solution LamSales).
   - Hides the standard process bar; the Overview retains Lam stage and gate controls.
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
    var SKIPPED = { Resourcing: "Qualification", DTOR: "Commercial / Negotiate", PTOR: "Commercial / Negotiate" };
    var SHORT_PROCESS = {
        520000000: { id: "0f23b858-310d-5265-86f5-a2bd53bcd7d5", name: "lam_servicesstrategicprocess" },
        520000002: { id: "775a095d-1328-54f5-baee-a31a190ecf2c", name: "lam_servicestransactionprocess" }
    };
    var GATE_NOTE = "lam_gate";
    var UNIQUE = { "e94b7573-a72e-5dc6-8009-713f3987fda1": "lam_strategicopportunityprocess", "30913116-4fe7-5bce-b738-bba4dd214e49": "lam_transactionopportunityprocess" };
    UNIQUE[SHORT_PROCESS[OPPTYPE.Strategic].id] = UNIQUE[PROCESS[OPPTYPE.Strategic]];
    UNIQUE[SHORT_PROCESS[OPPTYPE.Transaction].id] = UNIQUE[PROCESS[OPPTYPE.Transaction]];
    function shortProcess(type, transaction) {
        return transaction === 520000001 || transaction === 520000005 ? SHORT_PROCESS[type] : null;
    }

    function stageNames(fc) {
        var names = [];
        fc.data.process.getActivePath().forEach(function (stage) { names.push(stage.getName()); });
        return names;
    }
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

    function getGateApproval(fc) {
        var oid = fc.data.entity.getId().replace(/[{}]/g, ""), process = fc.data.process;
        var active = process && process.getActiveProcess(), stage = process && process.getActiveStage();
        var processId = active && active.getId().replace(/[{}]/g, "").toLowerCase(), uname = UNIQUE[processId];
        if (!oid || !uname || !stage) { return Promise.resolve(null); }
        var cur = stage.getName(), names = stageNames(fc), index = names.indexOf(cur), next = names[index + 1];
        if (index < 0 || !next) { return Promise.resolve(null); }
        return Xrm.WebApi.retrieveMultipleRecords("environmentvariabledefinition", "?$select=defaultvalue&$filter=schemaname eq 'lam_StageGateApprovers'" +
            "&$expand=environmentvariabledefinition_environmentvariablevalue($select=value)").then(function (r) {
            var d = r.entities[0], v = d && (d.environmentvariabledefinition_environmentvariablevalue || [])[0], cfg;
            if (!d) { throw new Error("Stage gate configuration is missing."); }
            try { cfg = JSON.parse(v ? v.value : d.defaultvalue); }
            catch (e) { throw new Error("Stage gate configuration is invalid: " + e.message); }
            if (!cfg || typeof cfg !== "object" || Array.isArray(cfg)) { throw new Error("Stage gate configuration must be an object."); }
            gateCfg = cfg;
            var rule = (cfg[uname] || {})[cur];
            if (!rule || !rule.approval) { return null; }
            if (!rule.approver) { throw new Error("The " + cur + " gate requires approval but has no configured approver."); }
            var subject = "Gate approval: " + cur + " \u2192 " + next;
            return Xrm.WebApi.retrieveMultipleRecords("task", "?$select=activityid,subject,statecode,description,createdon,modifiedon&$filter=_regardingobjectid_value eq " +
                oid + " and subject eq '" + subject.replace(/'/g, "''") + "'&$orderby=createdon desc&$top=1").then(function (tasks) {
                if (process.getActiveStage().getName() !== cur || process.getActiveProcess().getId().replace(/[{}]/g, "").toLowerCase() !== processId) {
                    throw new Error("The current stage changed. Review the current gate before continuing.");
                }
                var task = tasks.entities[0] || null;
                gateDone = gateDone.filter(function (s) { return s !== subject; });
                if (task && task.statecode === 1) { gateDone.push(subject); }
                return { opportunityId: oid, stage: cur, next: next, subject: subject, approver: rule.approver, task: task };
            });
        });
    }

    function gateApprovalAction(fc, expected, approve) {
        return getGateApproval(fc).then(function (gate) {
            if (!gate || gate.subject !== expected.subject || gate.approver !== expected.approver) {
                throw new Error("The gate or approver changed. Review the current gate before continuing.");
            }
            var who = Xrm.Utility.getGlobalContext().userSettings.userName, date = new Date().toISOString().slice(0, 10), task = gate.task;
            if (approve && (!task || task.statecode !== 0)) { throw new Error("There is no pending approval for this gate."); }
            if (!approve && task) { throw new Error("This gate already has an approval request. Review its current status."); }
            var work = approve ? Xrm.WebApi.updateRecord("task", task.activityid, {
                description: (task.description || "") + "\nApproved by " + who + " (" + gate.approver + ") on " + date + "."
            }).then(function () { return Xrm.WebApi.updateRecord("task", task.activityid, { statecode: 1, statuscode: 5 }); }) :
                Xrm.WebApi.createRecord("task", {
                    subject: gate.subject, description: "Approver: " + gate.approver + ". Requested by " + who + " on " + date + " for " + (val(fc, "name") || gate.opportunityId) + ".",
                    "regardingobjectid_opportunity_task@odata.bind": "/opportunities(" + gate.opportunityId + ")",
                    scheduledend: new Date(Date.now() + 2 * 864e5).toISOString()
                });
            return work.then(function () {
                return Xrm.WebApi.updateRecord("opportunity", gate.opportunityId, {
                    lam_gatestatus: (approve ? "Gate approved " : "Awaiting gate approval ") + gate.stage + " \u2192 " + gate.next +
                        (approve ? " by " : " from ") + gate.approver + (approve ? " (" + date + ")" : " (requested " + date + ")")
                });
            }).then(function () {
                if (approve && gateDone.indexOf(gate.subject) < 0) { gateDone.push(gate.subject); }
                if (approve) { fc.ui.clearFormNotification(GATE_NOTE); }
            });
        });
    }

    function requestGateApproval(fc, gate) { return gateApprovalAction(fc, gate, false); }
    function approveGate(fc, gate) { return gateApprovalAction(fc, gate, true); }

    function stamp() {
        return new Date().toLocaleString();
    }

    function switchPath(fc, target, descriptor, userChange) {
        var current = fc.data.process.getActiveStage();
        var stage = current ? current.getName() : STAGES[(val(fc, "lam_stage") || 520000000) - 520000000];
        if (stage === "Qualify") {
            stage = STAGES[(val(fc, "lam_stage") || 520000000) - 520000000];
        }
        var shortened = descriptor.name === "lam_servicesstrategicprocess" || descriptor.name === "lam_servicestransactionprocess";
        var names = shortened ? STAGES.filter(function (name) { return !SKIPPED[name]; }) : STAGES;
        if (shortened) { stage = SKIPPED[stage] || stage; }
        if (names.indexOf(stage) < 0) { return Promise.reject(new Error("Cannot map the current process stage: " + stage)); }
        var oid = fc.data.entity.getId().replace(/[{}]/g, ""), ids;
        return (userChange ? fc.data.save() : Promise.resolve()).then(function () {
            return Xrm.WebApi.retrieveMultipleRecords("processstage", "?$select=processstageid,stagename&$filter=processid/workflowid eq " + target);
        }).then(function (rows) {
            ids = names.map(function (name) {
                var match = rows.entities.filter(function (row) { return row.stagename === name.toLowerCase().replace(/[^a-z0-9]/g, ""); });
                if (match.length !== 1) { throw new Error("Missing or duplicate stage " + name + " in the target process."); }
                return match[0].processstageid;
            });
            return setProcess(oid, target);
        }).then(function () {
            return Xrm.WebApi.retrieveMultipleRecords(descriptor.name, "?$select=businessprocessflowinstanceid&$filter=_bpf_opportunityid_value eq " + oid);
        }).then(function (rows) {
            if (rows.entities.length !== 1) { throw new Error("Expected one target process instance; reopen the opportunity to review its process."); }
            var index = names.indexOf(stage);
            return Xrm.WebApi.updateRecord(descriptor.name, rows.entities[0].businessprocessflowinstanceid, {
                "activestageid@odata.bind": "/processstages(" + ids[index] + ")", traversedpath: ids.slice(0, index + 1).join(",")
            });
        }).then(function () {
            return Xrm.WebApi.updateRecord("opportunity", oid, { lam_stage: 520000000 + STAGES.indexOf(stage), lam_gatestatus: null });
        }).then(function () {
            fc.data.process.setActiveProcess(target, function (result) {
                if (result !== "success") { fc.ui.setFormNotification("Process updated, but the form could not reload it. Reopen this opportunity.", "ERROR", "lam_bpf"); }
            });
        });
    }

    function selectProcess(fc, userChange) {
        var type = val(fc, "lam_opptype"), short = shortProcess(type, val(fc, "lam_transactiontype"));
        var target = short ? short.id : PROCESS[type];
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
            var fromShort = Object.keys(SHORT_PROCESS).some(function (t) {
                return active && active.getId().replace(/[{}]/g, "").toLowerCase() === SHORT_PROCESS[t].id;
            });
            if (short || (fromShort && UNIQUE[target])) {
                switchPath(fc, target, short || { name: UNIQUE[target] }, userChange).catch(function (e) {
                    if (store) { store.removeItem(key); }
                    fc.ui.setFormNotification("Could not switch the Lam process: " + e.message, "ERROR", "lam_bpf");
                });
                return;
            }
            fc.data.process.setActiveProcess(target, function () { /* switched */ });
        });
    }

    function onStageChange(ctx) {
        var fc = ctx.getFormContext();
        var stage = ctx.getEventArgs().getStage();
        var idx = STAGES.indexOf(stage.getName());
        if (val(fc, "lam_opptype") === OPPTYPE.Deal || val(fc, "lam_opptype") === OPPTYPE.VPA) {
            idx = { Draft: 1, "Deal Analysis": 4, Approval: 5, Approved: 6 }[stage.getName()];
        }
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
        var names = stageNames(fc), next = names[names.indexOf(stage.getName()) + 1];
        var subject = "Gate approval: " + stage.getName() + " \u2192 " + next;
        if (!missing.length && next && rule && rule.approval && gateDone.indexOf(subject) < 0) {
            args.preventDefault();
            var why = "Gate approval needed to leave " + stage.getName() + ": " + rule.approver + ". Use Request gate approval on the Overview.";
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
        if (fc.ui.process) {
            fc.ui.process.setVisible(false);
        }
        if (val(fc, "lam_opptype") != null) {
            ["lam_transactiontype", "lam_stage"].forEach(function (name) {
                var attr = fc.getAttribute(name);
                if (attr && attr.setRequiredLevel) { attr.setRequiredLevel("required"); }
            });
        }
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
        if (fc.getAttribute("lam_transactiontype")) {
            fc.getAttribute("lam_transactiontype").addOnChange(function () { selectProcess(fc, true); });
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
                    var short = shortProcess(OPPTYPE.Transaction, p.txn);
                    return setProcess(res.id, short ? short.id : PROCESS[OPPTYPE.Transaction]).then(function () { return res.id; });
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
        canAddRecommendedServices: canAddRecommendedServices, isStrategic: isStrategic, refreshGates: refreshGates,
        getGateApproval: getGateApproval, requestGateApproval: requestGateApproval, approveGate: approveGate };
}());
