const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "oppoverview.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("function render("));
const kit = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "s2kit.js"), "utf8");

async function overview(opportunity, bookings = [], options = {}) {
    const elements = {}, requests = [], navigations = [], writes = [], delayed = [], notices = [];
    let bookingButtons = [];
    function element(selector) {
        const el = { children: [], ids: [], querySelectorAll() { return this.children; }, scrollIntoView() {},
            appendChild(child) { this.children.push(child); } };
        Object.defineProperty(el, "innerHTML", {
            get() { return this.contents || ""; },
            set(value) {
                this.contents = value;
                for (const id of this.ids) { delete elements["#" + id]; }
                this.ids = [];
                for (const match of value.matchAll(/\bid="([^"]+)"/g)) {
                    this.ids.push(match[1]);
                    elements["#" + match[1]] = element("#" + match[1]);
                }
                if (selector === "#hero") {
                    bookingButtons = [...value.matchAll(/data-booking="([^"]+)"/g)]
                        .map(match => ({ getAttribute: () => match[1] }));
                }
            }
        });
        return el;
    }
    for (const id of ["out", "hero", "stats", "desk", "kids"]) { elements["#" + id] = element("#" + id); }
    const context = vm.createContext({
        document: {
            body: { getAttribute: () => "false" },
            getElementById: id => elements["#" + id],
            createElement: () => ({}),
            querySelectorAll: selector => selector === "button[data-booking]" ? bookingButtons : []
        },
        setTimeout: (callback, delay) => delay ? delayed.push(callback) : queueMicrotask(callback),
        LK: {
            X: () => ({
                WebApi: {
                    retrieveRecord: async (entity, id, query) => {
                        requests.push({ entity, id, query });
                        return entity === "opportunity" ? opportunity : { lam_logstatus: 520000004, lam_businessstate: "Shipping approved" };
                    },
                    createRecord: async (entity, body) => {
                        if (options.failSubmission) { throw new Error("Shipping service unavailable"); }
                        writes.push({ entity, body });
                        opportunity.lam_shippingapproval = 520000001;
                        return { id: "shipping-log" };
                    }
                }
            }),
            recordId: () => "opportunity-1", $: selector => elements[selector] || null,
            fv: (record, field) => record[field + "@OData.Community.Display.V1.FormattedValue"] || record[field] || "",
            esc: value => String(value == null ? "" : value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"),
            icon: () => "", tone: () => "", money: String, day: String,
            get: async (entity, query) => {
                requests.push({ entity, query });
                if (entity === "opportunityproduct") {
                    if (options.failProducts) { throw new Error("Agreement scope unavailable"); }
                    return options.productLines || [];
                }
                if (entity !== "lam_booking") { return []; }
                if (options.failBookings) { throw new Error("Booking lookup unavailable"); }
                const filter = /_lam_opportunity_value eq ([^& ]+)/.exec(query);
                return bookings.filter(row => !filter || row._lam_opportunity_value === filter[1]);
            },
            buttons: (el, list) => { el.children = list.map(button => ({ textContent: button.label, onclick: button.fn })); },
            open: (entity, id) => navigations.push({ entity, id }),
            toast: message => notices.push(message)
        }
    });
    vm.runInContext(kit, context);
    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    if (options.formContext) {
        context.fc = options.formContext;
        context.Lam = { Opportunity: options.commands };
        context.render();
        await new Promise(resolve => setImmediate(resolve));
    }
    return {
        elements, requests, navigations, writes, delayed, notices,
        bookingButtons: () => bookingButtons,
        button: label => Object.values(elements).flatMap(el => el.children).find(button => button.textContent === label)
    };
}

test("the installed-tool button opens the asset linked to this opportunity", async () => {
    const card = await overview({
        name: "Upgrade", lam_oppid: "other-opportunity",
        _lam_installedasset_value: "other-asset",
        "_lam_installedasset_value@OData.Community.Display.V1.FormattedValue": 'Other tool <A&B>'
    });
    assert.match(card.requests[0].query, /(?:,|=)_lam_installedasset_value(?:,|$)/);
    assert.match(card.elements["#hero"].innerHTML, /Installed Tool: Other tool &lt;A&amp;B&gt;/);
    card.elements["#installedtool"].onclick();
    assert.deepEqual(card.navigations, [{ entity: "msdyn_customerasset", id: "other-asset" }]);
});

test("Deal and VPA journeys use their four-stage approval path, not the equipment pipeline", async () => {
    for (const kind of [520000001, 520000004]) {
        const card = await overview({ name: "Agreement approval", lam_opptype: kind,
            lam_dealstatus: 520000001, lam_stage: 520000005 });
        const hero = card.elements["#hero"].innerHTML;
        const stages = [...hero.matchAll(/class="st ([^"]*)" title="([^"]+)"/g)];
        assert.deepEqual(stages.map(match => match[2]), ["Draft", "Deal Analysis", "Approval", "Approved"]);
        assert.deepEqual(stages.filter(match => match[1] === "cur").map(match => match[2]), ["Approval"]);
        assert.deepEqual(card.writes, []);
    }
});

test("VPA Overview shows agreement products, quantity and negotiated terms without requiring a quote", async () => {
    const card = await overview({ name: "VPA-5001", lam_opptype: 520000004, lam_dealstatus: 520000002,
        lam_committedvolume: 3, lam_pricemin: 9500000, lam_pricemax: 10500000, lam_discountmin: 16, lam_discountmax: 24,
        lam_termstart: "2027-01-01", lam_termend: "2029-12-31" }, [], {
        productLines: [{ quantity: 3, priceperunit: 12500000, lam_toolconfiguration: "Kiyo GX, L6, 6 PMs",
            "_productid_value@OData.Community.Display.V1.FormattedValue": "Kiyo GX <configured>" }]
    });
    const details = card.elements["#kids"].innerHTML;
    assert.match(details, /Agreement scope and terms/);
    assert.match(details, /Kiyo GX &lt;configured&gt;/);
    assert.match(details, /Kiyo GX, L6, 6 PMs<\/td><td>3<\/td><td>12500000/);
    assert.match(details, /Agreed unit price: <b>9500000 - 10500000/);
    assert.match(details, /16%.*24%/);
    assert.match(details, /2027-01-01.*2029-12-31/);
    assert.match(details, /List prices below are not the negotiated agreement price/);
    assert.match(card.requests.find(r => r.entity === "opportunityproduct").query, /_opportunityid_value eq opportunity-1/);
    assert.deepEqual(card.writes, []);
    const failed = await overview({ lam_opptype: 520000004 }, [], { failProducts: true });
    assert.match(failed.elements["#kids"].innerHTML, /Could not load opportunity details: Agreement scope unavailable/);
    const missing = await overview({ lam_opptype: 520000004 });
    assert.match(missing.elements["#kids"].innerHTML, /No agreement product lines are recorded/);
});

    function gateCommands() {
        const state = {
            stage: "Qualification", processId: "e94b7573-a72e-5dc6-8009-713f3987fda1", opportunityType: 520000000,
            config: { lam_strategicopportunityprocess: { Qualification: { approval: true, approver: "Sales Director (strategic accounts)" } } },
            path: ["Research", "Sizing", "Resourcing", "Qualification", "DTOR", "PTOR", "Commercial / Negotiate", "Ramp"],
            tasks: [], reads: [], writes: [], notifications: [], required: {}
        };
        const fc = {
            data: {
                entity: { getId: () => "{opportunity-1}" },
                save: async () => { state.saves = (state.saves || 0) + 1; },
                process: {
                    getActiveProcess: () => ({ getId: () => state.processId }),
                    getActiveStage: () => ({ getName: () => state.stage,
                        getSteps: () => ({ forEach: callback => (state.steps || []).forEach(callback) }) }),
                    getActivePath: () => ({ getLength: () => state.path.length,
                        forEach: callback => state.path.forEach(name => callback({ getName: () => name })) }),
                    getEnabledProcesses: callback => callback({
                        "775a095d-1328-54f5-baee-a31a190ecf2c": "Software and Services",
                        "30913116-4fe7-5bce-b738-bba4dd214e49": "Lam Transaction"
                    }),
                    setActiveProcess: (id, callback) => { state.processId = id; callback("success"); },
                    movePrevious: callback => {
                        state.previousMoves = (state.previousMoves || 0) + 1;
                        callback(state.moveResult || "success");
                    },
                    addOnStageChange() {},
                    addOnPreStageChange: handler => { state.beforeMove = handler; }
                }
            },
            getAttribute: name => name === "name" ? { getValue: () => "Current opportunity" } :
                name === "lam_opptype" ? { getValue: () => state.opportunityType, addOnChange() {} } :
                name === "lam_transactiontype" ? { getValue: () => state.transactionType,
                    setRequiredLevel: level => { state.required[name] = level; },
                    addOnChange: callback => { state.transactionChanged = callback; } } : null,
            getControl: () => null,
            ui: { clearFormNotification() {}, setFormNotification: message => state.notifications.push(message), getFormType: () => 2,
                process: { setVisible: visible => { state.processBarVisible = visible; } } }
        };
        const context = {
            window: {},
            Xrm: {
                Utility: { getGlobalContext: () => ({ userSettings: { userName: "Presenter" } }) },
                WebApi: {
                    retrieveMultipleRecords: async (entity, query) => {
                        state.reads.push({ entity, query });
                        if (state.readError) { throw new Error(state.readError); }
                        if (entity === "environmentvariabledefinition") {
                            return { entities: [{ defaultvalue: JSON.stringify(state.config),
                                environmentvariabledefinition_environmentvariablevalue: state.override === undefined ? [] : [{ value: state.override }] }] };
                        }
                        if (entity === "processstage") {
                            const names = query.includes("30913116-4fe7-5bce-b738-bba4dd214e49") ?
                                ["Research", "Sizing", "Resourcing", "Qualification", "DTOR", "PTOR", "Commercial / Negotiate", "Ramp"] :
                                ["Research", "Sizing", "Qualification", "Commercial / Negotiate", "Ramp"];
                            return { entities: names
                                .map(name => ({ stagename: name.toLowerCase().replace(/[^a-z0-9]/g, ""),
                                    processstageid: "stage-" + name })) };
                        }
                        if (entity === "lam_servicestransactionprocess" || entity === "lam_transactionopportunityprocess") {
                            return { entities: [{ businessprocessflowinstanceid: "short-instance" }] };
                        }
                        const subject = /subject eq '([^']+)'/.exec(query);
                        return { entities: state.tasks.filter(task => (!subject || task.subject === subject[1]) &&
                            (!query.includes("statecode eq 1") || task.statecode === 1)).slice(0, 1) };
                    },
                    createRecord: async (entity, body) => {
                        state.writes.push({ entity, body });
                        state.tasks.push({ ...body, activityid: "gate-task", statecode: 0 });
                        return { id: "gate-task" };
                    },
                    updateRecord: async (entity, id, body) => {
                        state.writes.push({ entity, id, body });
                        if (entity === "task") { Object.assign(state.tasks.find(task => task.activityid === id), body); }
                    },
                    online: { execute: async req => { state.writes.push({ operation: req.getMetadata().operationName,
                        process: req.NewProcess.id }); return { ok: true }; } }
                }
            }
        };
        vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "scripts", "opportunity.js"), "utf8"), context);
        return { state, fc, commands: context.Lam.Opportunity };
    }

    test("classified forms require Transaction Type and Lam Stage without forcing them on legacy opportunities", async () => {
        for (const classified of [true, false]) {
            const { state, fc, commands } = gateCommands();
            if (!classified) { state.opportunityType = null; }
            const getAttribute = fc.getAttribute;
            fc.getAttribute = name => name === "lam_stage" ? {
                getValue: () => 520000003, setRequiredLevel: level => { state.required[name] = level; }
            } : getAttribute(name);
            await commands.onLoad({ getFormContext: () => fc });
            assert.deepEqual(state.required, classified ? { lam_transactiontype: "required", lam_stage: "required" } : {});
        }
    });

    test("Previous stage follows the native full or short path and appears immediately before Next stage", async () => {
        for (const shortened of [false, true]) {
            const { state, fc } = gateCommands();
            state.stage = "Commercial / Negotiate";
            if (shortened) { state.path = ["Research", "Sizing", "Qualification", "Commercial / Negotiate", "Ramp"]; }
            const card = await overview({ name: "Stage navigation" }, [], { formContext: fc });
            const labels = card.elements["#acts"].children.map(button => button.textContent);
            assert.equal(labels[labels.indexOf("\u2190 Previous stage") + 1], "Next stage \u2192");
            card.button("\u2190 Previous stage").onclick();
            assert.equal(state.previousMoves, 1);
            assert.deepEqual(state.writes, []);
            assert.deepEqual(card.notices, []);
        }
    });

    test("Previous stage works independently of forward gates, but is absent at the start or without a native stage", async () => {
        for (const stage of ["Research", "Qualification", "Ramp", "Unknown"]) {
            const { state, fc, commands } = gateCommands();
            state.stage = stage;
            state.steps = [{ getAttribute: () => "missing-required-field", getName: () => "Required field", isRequired: () => true }];
            const getAttribute = fc.getAttribute;
            fc.getAttribute = name => name === "missing-required-field" ? { getValue: () => null } : getAttribute(name);
            const card = await overview({ name: "Incomplete forward gate" }, [], { formContext: fc });
            assert.equal(!!card.button("\u2190 Previous stage"), stage === "Qualification" || stage === "Ramp");
            assert.equal(card.button("Next stage \u2192"), undefined);
            commands.onLoad({ getFormContext: () => fc });
            let blocked = false;
            state.beforeMove({ getFormContext: () => fc, getEventArgs: () => ({
                getDirection: () => "Previous", preventDefault: () => { blocked = true; }
            }) });
            assert.equal(blocked, false);
        }
        const readOnly = await overview({ name: "Read-only opportunity" });
        assert.equal(readOnly.button("\u2190 Previous stage"), undefined);
        const { fc } = gateCommands();
        fc.data.process.getActiveStage = () => null;
        const noStage = await overview({ name: "No active stage" }, [], { formContext: fc });
        assert.equal(noStage.button("\u2190 Previous stage"), undefined);
    });

    test("Previous stage surfaces native move failures without writing stage or approval data", async () => {
        const { state, fc } = gateCommands();
        state.moveResult = "dirtyForm";
        const card = await overview({ name: "Unsaved opportunity" }, [], { formContext: fc });
        card.button("\u2190 Previous stage").onclick();
        assert.match(card.notices.at(-1), /Could not move to the previous stage \(dirtyForm\)/);
        assert.deepEqual(state.writes, []);
        assert.equal(state.saves, undefined);
    });

    test("Opportunity forms hide the standard process bar without changing process selection or business data", async () => {
        for (const [type, processId] of [
            [520000000, "e94b7573-a72e-5dc6-8009-713f3987fda1"],
            [520000001, "e4efd7f0-e34e-5e5b-a512-f96ffc222d79"],
            [520000002, "30913116-4fe7-5bce-b738-bba4dd214e49"],
            [520000003, null],
            [520000004, "e4efd7f0-e34e-5e5b-a512-f96ffc222d79"]
        ]) {
            const { state, fc, commands } = gateCommands();
            state.opportunityType = type;
            state.processId = processId;
            commands.onLoad({ getFormContext: () => fc });
            await new Promise(resolve => setImmediate(resolve));
            assert.equal(state.processBarVisible, false);
            assert.equal(state.processId, processId);
            assert.equal(typeof state.beforeMove, "function");
            assert.deepEqual(state.writes, []);
        }
    });

    test("new Opportunity forms hide the process bar even before process data is available", () => {
        const { state, fc, commands } = gateCommands();
        fc.ui.getFormType = () => 1;
        delete fc.data.process;
        commands.onLoad({ getFormContext: () => fc });
        assert.equal(state.processBarVisible, false);
        assert.deepEqual(state.writes, []);
    });

    test("Software and Services render five stages with the same full-width journey; equipment retains eight", async () => {
        for (const transaction of [520000001, 520000005, 520000000, 520000002, 520000003, 520000004, null]) {
            const card = await overview({ name: "Stage path", lam_transactiontype: transaction, lam_stage: 520000006 });
            const journey = card.elements["#hero"].innerHTML.split('class="lk-journey"')[1].split('<div class="gate">')[0];
            const shortened = transaction === 520000001 || transaction === 520000005;
            assert.equal((journey.match(/class="st /g) || []).length, shortened ? 5 : 8);
            assert.equal(journey.includes('title="Resourcing"'), !shortened);
            assert.equal(journey.includes('title="DTOR"'), !shortened);
            assert.equal(journey.includes('title="PTOR"'), !shortened);
            assert.match(journey, /class="st cur" title="Commercial \/ Negotiate"/);
        }
    });

    test("short-path Qualification approval targets Negotiate and cannot reuse an old Qualification-to-DTOR approval", async () => {
        const { state, fc, commands } = gateCommands();
        state.processId = "0f23b858-310d-5265-86f5-a2bd53bcd7d5";
        state.transactionType = 520000001;
        state.path = ["Research", "Sizing", "Qualification", "Commercial / Negotiate", "Ramp"];
        state.tasks.push({ subject: "Gate approval: Qualification \u2192 DTOR", statecode: 1 });
        commands.onLoad({ getFormContext: () => fc });
        await new Promise(resolve => setImmediate(resolve));
        let blocked = false;
        state.beforeMove({ getFormContext: () => fc, getEventArgs: () => ({
            getDirection: () => "Next", preventDefault: () => { blocked = true; }
        }) });
        assert.equal(blocked, true);
        const gate = await commands.getGateApproval(fc);
        assert.equal(gate.next, "Commercial / Negotiate");
        assert.equal(gate.task, null);
        await commands.requestGateApproval(fc, gate);
        const pending = await commands.getGateApproval(fc);
        await commands.approveGate(fc, pending);
        assert.equal(state.tasks.at(-1).subject, "Gate approval: Qualification \u2192 Commercial / Negotiate");
        assert.equal(state.tasks.at(-1).statecode, 1);
    });

    test("switching a transaction to Services maps PTOR to Negotiate without resetting its stage or fabricating an approval", async () => {
        const { state, fc, commands } = gateCommands();
        state.opportunityType = 520000002;
        state.processId = "30913116-4fe7-5bce-b738-bba4dd214e49";
        state.stage = "PTOR";
        commands.onLoad({ getFormContext: () => fc });
        state.transactionType = 520000001;
        state.transactionChanged();
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(state.saves, 1);
        assert.equal(state.processId, "775a095d-1328-54f5-baee-a31a190ecf2c");
        const instance = state.writes.find(write => write.entity === "lam_servicestransactionprocess").body;
        assert.equal(instance["activestageid@odata.bind"], "/processstages(stage-Commercial / Negotiate)");
        assert.equal(instance.traversedpath, "stage-Research,stage-Sizing,stage-Qualification,stage-Commercial / Negotiate");
        assert.deepEqual(state.writes.filter(write => write.entity === "opportunity").map(write => write.body.lam_stage), [520000006]);
        assert.equal(state.writes.some(write => write.entity === "task"), false);
        assert.deepEqual(state.notifications, []);
    });

    test("a failed process switch is reported and never writes an invented stage or approval", async () => {
        const { state, fc, commands } = gateCommands();
        state.opportunityType = 520000002;
        state.processId = "30913116-4fe7-5bce-b738-bba4dd214e49";
        commands.onLoad({ getFormContext: () => fc });
        await new Promise(resolve => setImmediate(resolve));
        state.readError = "Stage definitions unavailable";
        state.transactionType = 520000005;
        state.transactionChanged();
        await new Promise(resolve => setImmediate(resolve));
        assert.match(state.notifications.at(-1), /Could not switch the Lam process: Stage definitions unavailable/);
        assert.deepEqual(state.writes, []);
    });

    test("a new Software opportunity on the default Qualify stage starts the short Lam path at Research", async () => {
        const { state, fc, commands } = gateCommands();
        Object.assign(state, { opportunityType: 520000002, transactionType: 520000005,
            processId: "3e8ebee6-a2bc-4451-9c5f-b146b085413a", stage: "Qualify" });
        commands.onLoad({ getFormContext: () => fc });
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(state.processId, "775a095d-1328-54f5-baee-a31a190ecf2c");
        const instance = state.writes.find(write => write.entity === "lam_servicestransactionprocess").body;
        assert.equal(instance["activestageid@odata.bind"], "/processstages(stage-Research)");
        assert.equal(instance.traversedpath, "stage-Research");
        assert.deepEqual(state.writes.filter(write => write.entity === "opportunity").map(write => write.body.lam_stage), [520000000]);
        assert.equal(state.saves, undefined);
        assert.deepEqual(state.notifications, []);
    });

    test("changing Services back to Tools restores the eight-stage process without losing Negotiate", async () => {
        const { state, fc, commands } = gateCommands();
        Object.assign(state, { opportunityType: 520000002, transactionType: 520000001,
            processId: "775a095d-1328-54f5-baee-a31a190ecf2c", stage: "Commercial / Negotiate" });
        commands.onLoad({ getFormContext: () => fc });
        state.transactionType = 520000000;
        state.transactionChanged();
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(state.processId, "30913116-4fe7-5bce-b738-bba4dd214e49");
        const instance = state.writes.find(write => write.entity === "lam_transactionopportunityprocess").body;
        assert.equal(instance["activestageid@odata.bind"], "/processstages(stage-Commercial / Negotiate)");
        assert.equal(instance.traversedpath.split(",").length, 7);
        assert.deepEqual(state.writes.filter(write => write.entity === "opportunity").map(write => write.body.lam_stage), [520000006]);
        assert.equal(state.writes.some(write => write.entity === "task"), false);
        assert.deepEqual(state.notifications, []);
    });

    test("current-gate controls request and approve on the opportunity, then show approved state", async () => {
        const { state, fc, commands } = gateCommands();
        const card = await overview({ name: "Current opportunity" }, [], { formContext: fc, commands });
        assert.ok(card.button("Request gate approval"));
        assert.equal(card.button("Approve as Sales Director (strategic accounts)"), undefined);
        card.button("Request gate approval").onclick();
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(card.button("Request gate approval"), undefined);
        assert.ok(card.button("Approve as Sales Director (strategic accounts)"));
        const request = state.writes.find(write => write.entity === "task" && !write.id).body;
        assert.equal(request.subject, "Gate approval: Qualification \u2192 DTOR");
        assert.equal(request["regardingobjectid_opportunity_task@odata.bind"], "/opportunities(opportunity-1)");
        assert.match(request.description, /Requested by Presenter.*Current opportunity/);
        assert.ok(new Date(request.scheduledend) > new Date());
        card.button("Approve as Sales Director (strategic accounts)").onclick();
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(card.button("Approve as Sales Director (strategic accounts)"), undefined);
        assert.match(card.elements["#hero"].innerHTML, /Approved by Sales Director/);
        assert.equal(state.tasks[0].statecode, 1);
        assert.match(state.tasks[0].description, /Approved by Presenter \(Sales Director/);
        assert.equal(state.writes.filter(write => write.entity === "task" && !write.id).length, 1);
        assert.match(state.writes.at(-1).body.lam_gatestatus, /Gate approved Qualification \u2192 DTOR/);
        assert.ok(state.reads.filter(read => read.entity === "task").every(read => read.query.includes("_regardingobjectid_value eq opportunity-1")));
    });

    test("gate approval controls are absent for optional gates, terminal stages, and non-gated processes", async () => {
        for (const change of [
            state => { state.config.lam_strategicopportunityprocess.Qualification.approval = false; },
            state => { state.stage = "Ramp"; },
            state => { state.processId = "e4efd7f0-e34e-5e5b-a512-f96ffc222d79"; }
        ]) {
            const { state, fc, commands } = gateCommands();
            state.tasks.push({ subject: "Gate approval: Qualification \u2192 DTOR", statecode: 0 });
            change(state);
            const card = await overview({ name: "Other gate" }, [], { formContext: fc, commands });
            assert.equal(card.elements["#gateApproval"], undefined);
            assert.equal(card.button("Request gate approval"), undefined);
            assert.equal(card.button("Approve as Sales Director (strategic accounts)"), undefined);
            assert.deepEqual(state.writes, []);
        }
    });

    test("gate commands follow the live process configuration, ignore earlier transitions, and reject stale decisions", async () => {
        const { state, fc, commands } = gateCommands();
        state.processId = "30913116-4fe7-5bce-b738-bba4dd214e49";
        state.override = JSON.stringify({ lam_transactionopportunityprocess: { Qualification: { approval: true, approver: "Transaction owner" } } });
        state.tasks.push({ subject: "Gate approval: Resourcing \u2192 Qualification", statecode: 1 });
        const gate = await commands.getGateApproval(fc);
        assert.equal(gate.approver, "Transaction owner");
        assert.equal(gate.task, null);
        await assert.rejects(commands.approveGate(fc, gate), /no pending approval/);
        state.override = JSON.stringify({ lam_transactionopportunityprocess: { Qualification: { approval: false } } });
        await assert.rejects(commands.requestGateApproval(fc, gate), /gate or approver changed/);
        assert.deepEqual(state.writes, []);
    });

    test("gate lookup failures surface explicitly and do not produce approval actions or writes", async () => {
        const { state, fc, commands } = gateCommands();
        state.override = "{invalid";
        await assert.rejects(commands.getGateApproval(fc), /configuration is invalid/);
        state.readError = "Gate lookup unavailable";
        const card = await overview({ name: "Unavailable gate" }, [], { formContext: fc, commands });
        assert.match(card.elements["#hero"].innerHTML, /Gate lookup unavailable/);
        assert.equal(card.button("Request gate approval"), undefined);
        assert.deepEqual(state.writes, []);
    });

    test("the existing BPF blocks progression until approval and recognizes it without a dialog or form refresh", async () => {
        const { state, fc, commands } = gateCommands();
        commands.onLoad({ getFormContext: () => fc });
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(state.processBarVisible, false);
        let blocked = false;
        const attempt = {
            getFormContext: () => fc,
            getEventArgs: () => ({ getDirection: () => "Next", preventDefault: () => { blocked = true; } })
        };
        state.beforeMove(attempt);
        assert.equal(blocked, true);
        await new Promise(resolve => setImmediate(resolve));
        const gate = await commands.getGateApproval(fc);
        await commands.requestGateApproval(fc, gate);
        await commands.approveGate(fc, gate);
        blocked = false;
        state.beforeMove(attempt);
        assert.equal(blocked, false);
        assert.equal(state.stage, "Qualification");
    });
test("an opportunity without an installed tool renders without a dead navigation button", async () => {
    const card = await overview({ name: "New tool sale", lam_oppid: "new-tool" });
    assert.match(card.elements["#hero"].innerHTML, /New tool sale/);
    assert.equal(card.elements["#installedtool"], undefined);
    assert.deepEqual(card.navigations, []);
});

test("header booking buttons open only this opportunity's related records", async () => {
    const card = await overview({ name: "Evaluation" }, [
        { lam_bookingid: "booking-1", lam_name: "BK-EVAL-01", _lam_opportunity_value: "opportunity-1" },
        { lam_bookingid: "booking-2", lam_name: "BK-EVAL-02", _lam_opportunity_value: "opportunity-1" },
        { lam_bookingid: "unrelated", lam_name: "BK-OTHER-01", _lam_opportunity_value: "opportunity-2" }
    ]);
    assert.match(card.elements["#hero"].innerHTML, /Booking: BK-EVAL-01/);
    assert.match(card.elements["#hero"].innerHTML, /Booking: BK-EVAL-02/);
    assert.doesNotMatch(card.elements["#hero"].innerHTML, /BK-OTHER-01/);
    card.bookingButtons().forEach(button => button.onclick());
    assert.deepEqual(card.navigations, [
        { entity: "lam_booking", id: "booking-1" }, { entity: "lam_booking", id: "booking-2" }
    ]);
});

test("shipping approval previews without writes, cancels safely, then confirms and refreshes", async () => {
    const card = await overview({
        name: "Evaluation", lam_oppid: "another-evaluation",
        lam_transactiontype: 520000004, lam_shippingapproval: 520000000
    });
    card.button("Approve shipping").onclick();
    assert.match(card.elements["#out"].innerHTML, /another-evaluation/);
    assert.deepEqual(card.writes, []);
    card.button("Cancel").onclick();
    assert.equal(card.elements["#out"].innerHTML, "");
    assert.deepEqual(card.writes, []);

    card.button("Approve shipping").onclick();
    card.button("Confirm").onclick();
    await new Promise(resolve => setImmediate(resolve));

    assert.equal(card.writes.length, 1);
    assert.equal(card.writes[0].entity, "lam_integrationlog");
    assert.equal(card.writes[0].body.lam_operation, "S2Action");
    assert.deepEqual(JSON.parse(card.writes[0].body.lam_request), {
        action: "setShipping", oppid: "another-evaluation", value: "Approved"
    });
    assert.equal(card.button("Approve shipping"), undefined);
    assert.equal(card.delayed.length, 1);
});

test("shipping approval is hidden for non-evaluations and completed or lost evaluations", async () => {
    for (const fields of [
        { lam_transactiontype: 520000003 },
        { lam_transactiontype: 520000004, lam_shippingapproval: 520000001 },
        { lam_transactiontype: 520000004, "msdyn_forecastcategory@OData.Community.Display.V1.FormattedValue": "Lost" },
        { lam_transactiontype: 520000004, "lam_acceptanceresult@OData.Community.Display.V1.FormattedValue": "Passed" }
    ]) {
        const card = await overview({ name: "Other state", lam_shippingapproval: 520000000, ...fields });
        assert.equal(card.button("Approve shipping"), undefined);
        assert.deepEqual(card.writes, []);
    }
});

test("shipping submission and booking lookup failures are surfaced", async () => {
    const card = await overview({
        name: "Evaluation", lam_oppid: "eval-1", lam_transactiontype: 520000004, lam_shippingapproval: 520000000
    }, [], { failSubmission: true });
    card.button("Approve shipping").onclick();
    card.button("Confirm").onclick();
    await new Promise(resolve => setImmediate(resolve));
    assert.match(card.elements["#out"].innerHTML, /Shipping service unavailable/);
    assert.deepEqual(card.writes, []);

    const failedLookup = await overview({ name: "Evaluation" }, [], { failBookings: true });
    assert.match(failedLookup.elements["#hero"].innerHTML, /Booking lookup unavailable/);
});
