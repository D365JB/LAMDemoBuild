const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..", "webresources", "lam_", "html");
const sharedScript = fs.readFileSync(path.join(root, "lamkit.js"), "utf8");
const historyScript = sharedScript.slice(sharedScript.indexOf("var LQH ="));
const inline = name => [...fs.readFileSync(path.join(root, name), "utf8").matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.trim());
const settle = () => new Promise(resolve => setImmediate(resolve));
const old = {
    quoteid: "v1", lam_quoteversionid: "400311_v1", _opportunityid_value: "cid", _customerid_value: "account",
    totalamount: 4015400, paymenttermscode: "Net 30", lam_propsummary: "Prior executive narrative. [[TABLE]]",
    lam_propscope: "Three tools", lam_propvalue: "Uptime benefit", lam_propassumptions: "Original assumptions",
    lam_proposalstatus: 520000001, lam_quoterelease: "Released", lam_quotereleasedby: "Prior approver",
    lam_proposaldata: JSON.stringify({ total: 4015400, terms: "Net 30", lines: [] })
};
const current = {
    quoteid: "v2", lam_quoteversionid: "400311_v2", _opportunityid_value: "cid", _customerid_value: "account",
    totalamount: 4015400, paymenttermscode: "Net 90", lam_serviceconfig: "{}", lam_quoterelease: 520000000
};
const lines = [
    { _quoteid_value: "v1", lam_equipmentids: "23435", lam_waterfall: '{"scopeOverlap":[],"featureBands":[{"name":"Etch rate"}]}' },
    { _quoteid_value: "v2", lineitemnumber: 1, productdescription: "Fleet Matching", quantity: 1, lam_finalprice: 3967200,
        extendedamount: 3967200, lam_waterfall: '{"steps":[{"label":"Current price steps","amount":3967200}]}' },
    { _quoteid_value: "v2", lineitemnumber: 2, productdescription: "Field service labor", quantity: 120, lam_finalprice: 185, extendedamount: 22200 },
    { _quoteid_value: "v2", lineitemnumber: 3, productdescription: "PM spares kit", quantity: 4, lam_finalprice: 6500, extendedamount: 26000 }
];

function harness(overrides = {}) {
    const nodes = {}, calls = [], writes = [], downloads = [], buttons = [], entitlementLinks = [], opened = [], navigation = [], notifications = [], timers = [], renewalLinks = [], approvals = [];
    const esc = text => String(text ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll('"', "&quot;");
    const element = selector => nodes[selector] ||= {
        innerHTML: "", textContent: "", style: {}, value: "",
        insertAdjacentHTML: function (where, html) { this.innerHTML += html; },
        querySelector: child => element(selector + " " + child),
        querySelectorAll: child => {
            if (child === "a[data-entitlement]") {
                entitlementLinks.length = 0;
                for (const match of element(selector).innerHTML.matchAll(/data-entitlement="([^"]+)"/g)) {
                    entitlementLinks.push({ getAttribute: () => match[1] });
                }
                return entitlementLinks;
            }
            if (child !== "[data-history-note]") { return []; }
            buttons.length = 0;
            for (const match of element(selector).innerHTML.matchAll(/data-history-note="([^"]+)"/g)) {
                buttons.push({ getAttribute: () => match[1] });
            }
            return buttons;
        }
    };
    const row = { ...current, ...overrides.current };
    const api = {
        retrieveRecord: async (entity, id, query) => {
            calls.push({ entity, id, query });
            if (overrides.record) {
                const result = await overrides.record(entity, id, query);
                if (result !== undefined) { return result; }
            }
            if (entity === "annotation") { return { documentbody: "aHRtbA==", filename: "V1.html", mimetype: "text/html" }; }
            if (entity === "quote") { return row; }
            if (entity === "msdyn_agreement") { return overrides.agreement; }
            if (entity === "lam_integrationlog" && overrides.log) { return overrides.log; }
            return id === "deal" ? { lam_dealstatus: 520000002, lam_oppid: "70005" } :
                { lam_oppid: "12350", estimatedvalue: 4015400, _lam_deal_value: "deal", lam_serviceproduct: { productnumber: "SVC-FLEET-MATCH" }, ...overrides.cid };
        },
        retrieveMultipleRecords: async (entity, query) => {
            calls.push({ entity, query });
            if (overrides.read) {
                const result = overrides.read(entity, query);
                if (result) { return result; }
            }
            if (entity === "quote") { return { entities: overrides.family || [old, row] }; }
            if (entity === "quotedetail") {
                return { entities: lines.filter(line => !query.includes("&$orderby=lineitemnumber") || line._quoteid_value === row.quoteid) };
            }
            if (entity === "annotation") {
                return { entities: [{ annotationid: "note1", _objectid_value: "v1", subject: "V1 saved detailed document", filename: "V1.html", isdocument: true }] };
            }
            if (entity === "lam_integrationlog") {
                return { entities: [{ _lam_quote_value: "v1", lam_operation: "QuoteRelease", lam_businessstate: "Original release evidence", lam_logstatus: "Completed" }] };
            }
            return { entities: [] };
        },
        createRecord: async (...args) => { writes.push(args); return { id: "created" }; },
        updateRecord: async (...args) => { writes.push(args); }
    };
    const context = vm.createContext({
        document: { querySelectorAll: selector => {
            if (selector !== "#run [data-e]") { return []; }
            renewalLinks.length = 0;
            for (const match of element("#run").innerHTML.matchAll(/data-e="([^"]+)" data-id="([^"]+)"/g)) {
                renewalLinks.push({ getAttribute: name => name === "data-e" ? match[1] : match[2] });
            }
            return renewalLinks;
        } },
        setTimeout: fn => timers.push(fn),
        LK: {
            X: () => ({ WebApi: api, Navigation: {
                openFile: async (...args) => { downloads.push(args); },
                navigateTo: async (page, options) => {
                    navigation.push({ page, options });
                    if (overrides.navigationError) { throw new Error(overrides.navigationError); }
                }
            } }),
            $: element, esc, money: value => "$" + value, recordId: () => overrides.agreement?.msdyn_agreementid || row.quoteid,
            param: () => overrides.agreement ? "msdyn_agreement" : "quote",
            icon: () => "", fv: (r, key) => r[key] ?? "", day: value => value || "", ago: () => "recently",
            open: (entity, id) => opened.push({ entity, id }),
            approval: async id => { approvals.push(id); return overrides.approval?.(id); },
            toast: message => notifications.push(message),
            get: async (entity, query) => (await api.retrieveMultipleRecords(entity, query)).entities
        }
    });
    vm.runInContext(historyScript, context);
    return { context, helper: context.LQH, row, element, calls, writes, downloads, buttons, api, entitlementLinks, opened, navigation, notifications, timers, renewalLinks, approvals };
}

test("agreement Approve deal opens the linked deal's existing approval card and refreshes without leaving Contract Desk", async () => {
    const agreement = { msdyn_agreementid: "agreement", lam_contractnumber: "345346", _lam_quote_value: "accepted-quote" };
    let closeCard;
    const h = harness({
        agreement, current: { _opportunityid_value: "accepted-cid" }, cid: { _lam_deal_value: "related-deal" },
        approval: () => new Promise(resolve => { closeCard = resolve; })
    });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.match(h.element("#app").innerHTML, /id="neg"[^>]*>Receive negotiated change<\/button>.*id="approveDeal"[^>]*>Approve deal<\/button>.*id="exe"[^>]*>Execute in Icertis<\/button>/);
    const button = h.element("#approveDeal");
    const action = button.onclick();
    await settle();
    assert.equal(button.disabled, true);
    await button.onclick();
    assert.deepEqual(h.approvals, ["related-deal"]);
    assert.ok(h.calls.some(call => call.entity === "quote" && call.id === "accepted-quote"));
    assert.ok(h.calls.some(call => call.entity === "opportunity" && call.id === "accepted-cid"));
    agreement.lam_activationstatus = "Legal decision recorded; ready to execute";
    closeCard();
    await action;
    assert.equal(button.disabled, false);
    assert.equal(h.calls.filter(call => call.entity === "msdyn_agreement").length, 2);
    assert.match(h.element("#app").innerHTML, /Legal decision recorded; ready to execute/);
    assert.deepEqual(h.opened, []);
    assert.deepEqual(h.writes, []);
});

test("agreement deal approval reports missing quote, opportunity or deal links instead of choosing another record", async () => {
    for (const missing of ["quote", "opportunity", "deal"]) {
        const h = harness({
            agreement: { msdyn_agreementid: "agreement", _lam_quote_value: missing === "quote" ? null : "accepted-quote" },
            current: { _opportunityid_value: missing === "opportunity" ? null : "cid" },
            cid: { _lam_deal_value: missing === "deal" ? null : "deal" }
        });
        vm.runInContext(inline("gap_s3_desk.html"), h.context);
        await settle();
        await h.element("#approveDeal").onclick();
        assert.match(h.notifications[0], /Could not review the deal approval: .*no .*linked/);
        assert.equal(h.element("#approveDeal").disabled, false);
        assert.deepEqual(h.approvals, []);
        assert.deepEqual(h.writes, []);
    }
});

test("agreement deal approval read, dialog and refresh errors are visible and allow retry", async () => {
    for (const failing of ["quote", "opportunity", "dialog", "refresh"]) {
        let agreementReads = 0;
        const h = harness({
            agreement: { msdyn_agreementid: "agreement", _lam_quote_value: "accepted-quote" },
            record: (entity) => {
                if (entity === "msdyn_agreement") { agreementReads++; }
                if (entity === failing || failing === "refresh" && entity === "msdyn_agreement" && agreementReads > 1) {
                    throw new Error(failing + " unavailable");
                }
            },
            approval: () => { if (failing === "dialog") { throw new Error("dialog unavailable"); } }
        });
        vm.runInContext(inline("gap_s3_desk.html"), h.context);
        await settle();
        await h.element("#approveDeal").onclick();
        assert.equal(h.notifications[0], "Could not review the deal approval: " + failing + " unavailable");
        assert.equal(h.element("#approveDeal").disabled, false);
        assert.deepEqual(h.writes, []);
    }
});

test("family history is scoped, version-labelled and available on V2 without opening V1", async () => {
    const h = harness({ family: [old, current, { ...old, quoteid: "other", _opportunityid_value: "other" },
        { ...old, quoteid: "other-family", lam_quoteversionid: "400312_v1" }] });
    const data = await h.helper.load(h.row);
    assert.deepEqual(Array.from(data.versions, q => q.quoteid), ["v2", "v1"]);
    const query = h.calls.find(call => call.entity === "quote").query;
    assert.match(query, /_opportunityid_value eq cid and _customerid_value eq account/);
    h.helper.render("#history", h.row, data);
    const rendered = h.element("#history").innerHTML;
    assert.match(rendered, /400311_v1.*Historical version/);
    assert.match(rendered, /Prior executive narrative/);
    assert.match(rendered, /V1 saved detailed document/);
    assert.match(rendered, /Original release evidence/);
    assert.match(rendered, /scopeOverlap/);
    assert.doesNotMatch(rendered, /other-family|400312/);
    await h.buttons[0].onclick();
    await settle();
    assert.equal(h.downloads[0][0].fileName, "V1.html");
    assert.equal(h.downloads[0][1].openMode, 2);
    assert.deepEqual(h.writes, []);
});

test("all history pages are retrieved, and missing family metadata never queries all quotes", async () => {
    const h = harness({ read: (entity, query) => {
        if (entity === "quote" && !query.includes("page=2")) { return { entities: [current], nextLink: "https://org/api/data/v9.2/quotes?page=2" }; }
        if (entity === "quote") { return { entities: [old] }; }
        if (entity === "annotation" && !query.includes("page=2")) { return { entities: [], nextLink: "https://org/api/data/v9.2/annotations?page=2" }; }
        if (entity === "annotation") { return { entities: [{ _objectid_value: "v1", subject: "Second page note" }] }; }
    } });
    const data = await h.helper.load(h.row);
    assert.equal(data.versions.length, 2);
    assert.equal(data.notes[0].subject, "Second page note");
    const single = harness({ current: { _opportunityid_value: null } });
    await single.helper.load(single.row);
    assert.ok(!single.calls.some(call => call.entity === "quote"));
    assert.ok(single.calls.filter(call => call.query).every(call => call.query.includes("eq v2")));
});

test("carried draft uses current prices and terms, requires review and never inherits release", () => {
    const h = harness();
    const draft = h.helper.carry(h.row, { total: 4200000, terms: "Net 90", lines: [{ price: 4200000 }] }, [old, current]);
    const snapshot = JSON.parse(draft.lam_proposaldata);
    assert.equal(draft.lam_propsummary, old.lam_propsummary);
    assert.equal(draft.lam_proposalstatus, 520000000);
    assert.equal(draft.lam_quoterelease, 520000000);
    assert.equal(snapshot.total, 4200000);
    assert.equal(snapshot.terms, "Net 90");
    assert.equal(snapshot.carriedFrom, "400311_v1");
    assert.equal(snapshot.reviewRequired, true);
    assert.equal(h.row.lam_proposaldata, undefined);
    assert.equal(h.helper.carry(h.row, {}, [{ ...old, _customerid_value: "other" }]), h.row);
    assert.equal(h.helper.carry(h.row, {}, [{ ...old, lam_quoteversionid: "400311_v3" }]), h.row);
    const own = { ...h.row, lam_proposaldata: "{}" };
    assert.equal(h.helper.carry(own, {}, [old]), own);
});

test("history read and download failures are visible and retryable; note markup is escaped", async () => {
    const h = harness({ read: entity => { if (entity === "quote") { throw new Error("History unavailable"); } } });
    await h.helper.mount("#history", h.row);
    assert.match(h.element("#history").innerHTML, /History unavailable/);
    assert.equal(typeof h.element("#history [data-history-retry]").onclick, "function");
    const good = harness();
    const data = await good.helper.load(good.row);
    data.notes[0].notetext = "<script>unsafe()</script>";
    good.helper.render("#history", good.row, data);
    assert.doesNotMatch(good.element("#history").innerHTML, /<script>/);
    good.api.retrieveRecord = async () => { throw new Error("Attachment unavailable"); };
    good.buttons[0].onclick();
    await settle();
    assert.match(good.element("#history [data-history-error]").textContent, /Attachment unavailable/);
});

test("Contract Desk opens Detailed immediately, supports Summary and renders full labor and kit amounts", async () => {
    const h = harness();
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.doesNotMatch(h.element("#app").innerHTML, /lk-empty/);
    assert.match(h.element("#qdoc").innerHTML, /Detailed quote 400311_v2/);
    assert.match(h.element("#qdoc").innerHTML, /Current price steps/);
    assert.match(h.element("#qdoc").innerHTML, /\$22200/);
    assert.match(h.element("#qdoc").innerHTML, /\$26000/);
    h.element("#docS").onclick();
    assert.match(h.element("#qdoc").innerHTML, /Summary quote 400311_v2/);
    assert.doesNotMatch(h.element("#qdoc").innerHTML, /Current price steps/);
    assert.deepEqual(h.writes, []);
});

test("quote Contract Desk opens its linked agreement even before execution completes", async () => {
    const h = harness({ current: { _lam_agreement_value: "related-agreement" } });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.match(h.calls.find(call => call.entity === "quote" && call.id === "v2").query, /_lam_agreement_value/);
    assert.match(h.element("#app").innerHTML, /id="agreement">Open Agreement<\/button>/);
    h.element("#agreement").onclick();
    assert.deepEqual(h.opened, [{ entity: "msdyn_agreement", id: "related-agreement" }]);
    assert.deepEqual(h.writes, []);
});

test("quote Contract Desk without a linked agreement explains its absence without a dead button", async () => {
    const h = harness();
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.doesNotMatch(h.element("#app").innerHTML, /id="agreement"/);
    assert.match(h.element("#app").innerHTML, /No related agreement yet/);
    assert.equal(h.element("#agreement").onclick, undefined);
    assert.deepEqual(h.opened, []);
    assert.deepEqual(h.writes, []);
});

test("renewal quote opens its source agreement before a new agreement has been created", async () => {
    const h = harness({ cid: { _lam_existingagreement_value: "source-agreement" } });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.match(h.calls.find(call => call.entity === "opportunity" && call.id === "cid").query, /_lam_existingagreement_value/);
    assert.match(h.element("#app").innerHTML, /id="sourceAgreement">Open Source Agreement<\/button>/);
    assert.doesNotMatch(h.element("#app").innerHTML, /No related agreement yet|id="agreement"/);
    assert.match(h.element("#app").innerHTML, /No new agreement linked yet.*Customer accepted.*automatically/);
    h.element("#sourceAgreement").onclick();
    assert.deepEqual(h.opened, [{ entity: "msdyn_agreement", id: "source-agreement" }]);
    assert.deepEqual(h.writes, []);
});

test("quote keeps separate navigation to the source agreement and the agreement created from it", async () => {
    const h = harness({
        cid: { _lam_existingagreement_value: "source-agreement" },
        current: { _lam_agreement_value: "created-agreement" }
    });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.match(h.element("#app").innerHTML, /id="sourceAgreement">Open Source Agreement<\/button>/);
    assert.match(h.element("#app").innerHTML, /id="agreement">Open Agreement<\/button>/);
    h.element("#sourceAgreement").onclick();
    h.element("#agreement").onclick();
    assert.deepEqual(h.opened, [
        { entity: "msdyn_agreement", id: "source-agreement" },
        { entity: "msdyn_agreement", id: "created-agreement" }
    ]);
    assert.deepEqual(h.writes, []);
});

test("quote does not duplicate agreement buttons when both relationships identify the same agreement", async () => {
    const h = harness({
        cid: { _lam_existingagreement_value: "same-agreement" },
        current: { _lam_agreement_value: "same-agreement" }
    });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.doesNotMatch(h.element("#app").innerHTML, /id="sourceAgreement"/);
    assert.equal(h.element("#sourceAgreement").onclick, undefined);
    h.element("#agreement").onclick();
    assert.deepEqual(h.opened, [{ entity: "msdyn_agreement", id: "same-agreement" }]);
    assert.deepEqual(h.writes, []);
});

test("Contract Desk discovers a newly assembled agreement without redrawing the quote or losing entered text", async () => {
    const h = harness({ cid: { _lam_existingagreement_value: "source-agreement" } });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    const originalBody = h.element("#app").innerHTML;
    const originalDoc = h.element("#qdoc").innerHTML;
    h.element("#rnote").value = "Keep this reason";
    h.row._lam_agreement_value = "created-agreement";
    h.timers.shift()();
    await settle();
    assert.match(h.element("#agreementLinks").innerHTML, /id="agreement">Open Agreement/);
    assert.match(h.element("#agreementLinks").innerHTML, /id="sourceAgreement"/);
    h.element("#agreement").onclick();
    assert.deepEqual(h.opened, [{ entity: "msdyn_agreement", id: "created-agreement" }]);
    assert.equal(h.element("#app").innerHTML, originalBody);
    assert.equal(h.element("#qdoc").innerHTML, originalDoc);
    assert.equal(h.element("#rnote").value, "Keep this reason");
    const poll = h.calls.filter(call => call.entity === "quote" && call.query === "?$select=_lam_agreement_value");
    assert.equal(poll.length, 1);
    assert.equal(poll[0].id, h.row.quoteid);
    assert.deepEqual(h.writes, []);
});

test("agreement-link updates handle replacement, deduplication and removal without leaving a stale destination", async () => {
    const h = harness({
        cid: { _lam_existingagreement_value: "source-agreement" },
        current: { _lam_agreement_value: "first-agreement" }
    });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    for (const agreement of ["replacement-agreement", "source-agreement", null]) {
        h.row._lam_agreement_value = agreement;
        h.timers.shift()();
        await settle();
        const links = h.element("#agreementLinks").innerHTML;
        assert.equal(links.includes('id="agreement"'), !!agreement);
        assert.equal(links.includes('id="sourceAgreement"'), agreement !== "source-agreement");
        if (agreement) {
            h.element("#agreement").onclick();
            assert.equal(h.opened.at(-1).id, agreement);
        } else {
            assert.match(links, /No new agreement linked yet/);
        }
    }
    assert.deepEqual(h.writes, []);
});

test("agreement-link polling reports read failures without hiding existing navigation or redrawing the quote", async () => {
    const h = harness({ current: { _lam_agreement_value: "created-agreement" } });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    const originalBody = h.element("#app").innerHTML;
    const retrieveRecord = h.api.retrieveRecord;
    h.api.retrieveRecord = async () => { throw new Error("Dataverse unavailable"); };
    h.timers.shift()();
    await settle();
    assert.match(h.notifications[0], /Could not update agreement links: Dataverse unavailable/);
    assert.equal(h.element("#app").innerHTML, originalBody);
    h.element("#agreement").onclick();
    assert.deepEqual(h.opened, [{ entity: "msdyn_agreement", id: "created-agreement" }]);
    h.api.retrieveRecord = retrieveRecord;
    h.row._lam_agreement_value = "updated-agreement";
    h.timers.shift()();
    await settle();
    h.element("#agreement").onclick();
    assert.equal(h.opened.at(-1).id, "updated-agreement");
    assert.deepEqual(h.writes, []);
});

test("active agreement opens its own account-scoped Contract trace in the Service Contract Console", async () => {
    const h = harness({ agreement: {
        msdyn_agreementid: "agreement-current", lam_contractnumber: "345346", msdyn_systemstatus: "Active",
        _msdyn_serviceaccount_value: "customer-2"
    } });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.match(h.calls.find(call => call.entity === "msdyn_agreement").query, /_msdyn_serviceaccount_value/);
    assert.match(h.element("#app").innerHTML, /id="console">Service Contract Console/);
    const pending = h.element("#console").onclick();
    assert.equal(h.element("#console").disabled, true);
    await pending;
    assert.equal(h.element("#console").disabled, false);
    assert.equal(h.navigation.length, 1);
    const { page, options } = h.navigation[0];
    assert.equal(page.pageType, "webresource");
    assert.equal(page.webresourceName, "lam_/html/gap_fix3_console.html");
    assert.deepEqual(JSON.parse(page.data), { accountId: "customer-2", tab: "trace", contract: "345346" });
    assert.equal(options.target, 2);
    assert.deepEqual(h.notifications, []);
    assert.deepEqual(h.writes, []);
});

test("agreement console reports missing context and navigation errors without unscoped fallback", async () => {
    for (const navigationError of [null, "Console unavailable"]) {
        const h = harness({ agreement: {
            msdyn_agreementid: "agreement-current", lam_contractnumber: "345346", msdyn_systemstatus: "Active",
            _msdyn_serviceaccount_value: navigationError ? "customer-2" : null
        }, navigationError });
        vm.runInContext(inline("gap_s3_desk.html"), h.context);
        await settle();
        await h.element("#console").onclick();
        assert.equal(h.navigation.length, navigationError ? 1 : 0);
        assert.match(h.notifications[0], navigationError ? /Console unavailable/ : /needs a service account and contract number/);
        if (navigationError) { assert.equal(h.element("#console").disabled, false); }
        assert.deepEqual(h.writes, []);
    }
});

test("agreement entitlement names open their own records without changing business data", async () => {
    const entitlements = ["23435", "567658", "64567"].map(tool => ({
        entitlementid: "ent-" + tool, name: "ENT-456800-" + tool, lam_asset: { lam_equipmentid: tool },
        startdate: "2027-01-01", enddate: "2027-12-31", statecode: "Waiting"
    }));
    entitlements[2].name += ' <review & "confirm">';
    const h = harness({
        agreement: { msdyn_agreementid: "agreement-current", lam_contractnumber: "456800", msdyn_systemstatus: "Active" },
        read: entity => entity === "entitlement" ? { entities: entitlements } : undefined
    });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.match(h.element("#app").innerHTML, /Entitlements \(3\)/);
    assert.match(h.element("#app").innerHTML, /<a class="lnk" href="#" data-entitlement="ent-23435">ENT-456800-23435<\/a>/);
    assert.match(h.element("#app").innerHTML, /&lt;review &amp; &quot;confirm&quot;>/);
    const query = h.calls.find(call => call.entity === "entitlement").query;
    assert.match(query, /\$select=entitlementid,/);
    assert.match(query, /_lam_agreement_value eq agreement-current/);
    let prevented = 0;
    h.entitlementLinks.forEach(link => link.onclick({ preventDefault: () => prevented++ }));
    assert.equal(prevented, 3);
    assert.deepEqual(h.opened, entitlements.map(entitlement => ({ entity: "entitlement", id: entitlement.entitlementid })));
    assert.deepEqual(h.writes, []);
});

test("agreement without entitlements keeps the activation placeholder and has no dead links", async () => {
    const h = harness({
        agreement: { msdyn_agreementid: "agreement-current", lam_contractnumber: "456800", msdyn_systemstatus: "Estimate" }
    });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    assert.match(h.element("#app").innerHTML, /Created when the contract is activated/);
    assert.equal(h.entitlementLinks.length, 0);
    assert.deepEqual(h.writes, []);
});

test("Agreement renewal sweep shows direct record buttons on completion and keeps them through the desk's automatic update", async () => {
    const h = harness({
        agreement: { msdyn_agreementid: "agreement-current", lam_contractnumber: "456800", msdyn_systemstatus: "Active" },
        log: { lam_logstatus: 520000004, lam_response: JSON.stringify({ renewals: [{
            deal: { id: "new-deal", oppid: "new-deal-number" }, cid: { id: "new-cid", oppid: "new-cid-number" },
            quote: { id: "new-quote", version: "new-quote_v1" }
        }] }) }
    });
    vm.runInContext(inline("gap_s3_desk.html"), h.context);
    await settle();
    h.element("#asof").value = "2027-10-01";
    h.element("#coterm").value = "2028-12-31";
    h.element("#sweep").onclick();
    await settle();
    assert.match(h.element("#run").innerHTML, /<button[^>]*>Renewal Deal new-deal-number<\/button>/);
    assert.match(h.element("#run").innerHTML, /<button[^>]*>Renewal CID new-cid-number<\/button>/);
    assert.match(h.element("#run").innerHTML, /<button[^>]*>Renewal Quote new-quote_v1<\/button>/);
    h.renewalLinks.forEach(link => link.onclick());
    assert.deepEqual(h.opened, [
        { entity: "opportunity", id: "new-deal" }, { entity: "opportunity", id: "new-cid" },
        { entity: "quote", id: "new-quote" }
    ]);
    h.timers[0]();
    await settle();
    assert.match(h.element("#run").innerHTML, /Renewal Quote new-quote_v1/);
});

test("Proposal shows the inherited draft on existing V2, with current terms and release disabled", async () => {
    const h = harness();
    vm.runInContext(inline("proposal.html"), h.context);
    await settle();
    assert.match(h.element("#doc").innerHTML, /Prior executive narrative/);
    assert.match(h.element("#doc").innerHTML, /Net 90/);
    assert.match(h.element("#bar").innerHTML, /Draft narrative from 400311_v1/);
    assert.match(h.element("#bar").innerHTML, /id="rel" disabled/);
    assert.match(h.element("#match").innerHTML, /regenerate before release/);
    assert.match(h.element("#history").innerHTML, /V1 saved detailed document/);
    assert.deepEqual(h.writes, []);
});

test("history failure does not hide an existing current proposal", async () => {
    const h = harness({
        current: { lam_propsummary: "Current saved narrative [[TABLE]]", lam_proposaldata: '{"total":4015400,"terms":"Net 90","lines":[]}' },
        read: entity => { if (entity === "annotation") { throw new Error("Notes permission unavailable"); } }
    });
    vm.runInContext(inline("proposal.html"), h.context);
    await settle();
    assert.match(h.element("#doc").innerHTML, /Current saved narrative/);
    assert.match(h.element("#history").innerHTML, /Notes permission unavailable/);
});
