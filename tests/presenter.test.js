const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "presenter.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("var ACTS ="));

async function presenter(agreement = null, quote = null, account = null, reset = null) {
    const elements = {}, pages = [], queries = [], notifications = [], navigation = [], writes = [], confirmations = [];
    const refreshBuyout = {}, events = {};
    const window = {};
    vm.runInNewContext(script, {
        window,
        location: { hostname: "forge-lam.crm.dynamics.com", origin: "https://forge-lam.crm.dynamics.com" },
        sessionStorage: { getItem: () => null, setItem() {} },
        document: { querySelectorAll: selector => selector === ".refresh-buyout" &&
            elements["#scenes"]?.innerHTML.includes("refresh-buyout") ? [refreshBuyout] : [],
            addEventListener: (type, handler) => { events[type] = handler; } },
        clearTimeout() {}, setTimeout() {},
        LK: {
            $: selector => elements[selector] ||= { innerHTML: "", textContent: "" },
            get: async (entity, query) => {
                queries.push({ entity, query });
                if (entity === "webresource" && reset) { return [{ webresourceid: "pack" }]; }
                return entity === "msdyn_agreement" && agreement ? [agreement] : entity === "quote" && quote ? (Array.isArray(quote) ? quote : [quote]) :
                    entity === "account" && account ? [account] : [];
            },
            esc: String, icon: () => "", fv: (row, field) => row[field], ago: String,
            page: name => pages.push(name), toast: message => notifications.push(message),
            X: () => ({
                Navigation: {
                    navigateTo: input => navigation.push(input),
                    openConfirmDialog: async input => { confirmations.push(input); return { confirmed: reset?.confirmed }; }
                },
                WebApi: {
                    createRecord: async (entity, body) => { writes.push({ entity, body }); return { id: "reset-log" }; },
                    retrieveRecord: async () => ({ lam_logstatus: 520000004, lam_httpstatus: 200 })
                }
            })
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    queries.length = 0;
    return { window, elements, pages, queries, notifications, navigation, refreshBuyout, writes, confirmations,
        key: key => events.keydown({ key, target: { tagName: "BODY" }, preventDefault() {} }) };
}

test("requirement summaries appear once per use-case group across every scenario, not on individual scenes", async () => {
    const h = await presenter();
    const groups = [
        ["1", ["1.1", "1.2", "1.3", "1.4", "1.5"]],
        ["2", ["2.1", "2.2", "2.3", "2.4", "2.5"]],
        ["3", ["3.1", "3.2", "3.3", "3.4"]],
        ["4", ["4.1", "4.2", "4.3", "4.4", "4.5"]],
        ["5", ["5.1", "5.2", "5.3", "5.4 + 5.5", "Additional", "\u00a79.7", "Extra"]],
        ["C", ["\u00a74.1", "\u00a74.3", "\u00a74.2", "App. A"]]
    ];
    for (const [key, ids] of groups) {
        h.key(key);
        const content = h.elements["#scenes"].innerHTML;
        const headers = [...content.matchAll(/<div class="uc">([\s\S]*?)<\/ul><\/div><\/div>/g)].map(match => match[1]);
        assert.deepEqual(headers.map(header => /class="ucn">(?:Use case )?([^<]+)/.exec(header)[1]), ids);
        assert.equal((content.match(/What we\u2019re solving for/g) || []).length, ids.length);
        assert.doesNotMatch(content, /Lam asks:/);
        headers.forEach((header, index) => {
            const count = (header.match(/<li>/g) || []).length;
            assert.ok(count >= (ids[index] === "Extra" ? 1 : 3) && count <= 4, ids[index]);
            assert.equal((header.match(/<ul>/g) || []).length, 1);
            if (ids[index] !== "Extra") { assert.match(header, /class="pg">PDF p\d+/); }
        });
        h.key("ArrowDown");
        assert.equal((h.elements["#scenes"].innerHTML.match(/What we\u2019re solving for/g) || []).length, ids.length);
    }
    assert.deepEqual(h.writes, []);
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.queries, []);
});

test("Scene 2.3a opens the PO Intake Board without looking up the opportunity", async () => {
    const { window, elements, pages, queries, notifications } = await presenter();
    assert.equal(window.lamShow("2.3a"), true);
    await new Promise(resolve => setImmediate(resolve));

    assert.deepEqual(pages, ["pointake"]);
    assert.deepEqual(queries, []);
    assert.deepEqual(notifications, []);
    assert.match(elements["#scenes"].innerHTML, /PO Intake Board \u2192 PO 4500098775/);
});

test("Scene 2.3b refresh requires confirmation and queues only its isolated buy-out reset", async () => {
    for (const confirmed of [false, true]) {
        const h = await presenter(null, null, null, { confirmed });
        h.window.lamShow("2.3b");
        await new Promise(resolve => setImmediate(resolve));
        assert.match(h.elements["#scenes"].innerHTML, /EV-23469/);
        assert.doesNotMatch(h.elements["#scenes"].innerHTML, /EV-23462/);
        h.refreshBuyout.onclick({ stopPropagation() {} });
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(h.confirmations.length, 1);
        assert.match(h.confirmations[0].title, /Scene 1 preserved/);
        assert.equal(h.writes.length, confirmed ? 1 : 0);
        if (confirmed) {
            assert.deepEqual(JSON.parse(h.writes[0].body.lam_request), { groups: ["s2eval"] });
            assert.equal(h.writes[0].body.lam_operation, "Reset");
        }
    }
});

test("Scene 3.2c opens Agreement 345346 directly on its embedded Contract Desk", async () => {
    const h = await presenter({ msdyn_agreementid: "agreement-345346" });
    assert.equal(h.window.lamShow("3.2c"), true);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "msdyn_agreement",
        query: "?$select=msdyn_agreementid&$filter=lam_contractnumber eq '345346'&$top=1"
    }]);
    assert.equal(h.navigation.length, 1);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation[0])), {
        pageType: "entityrecord", entityName: "msdyn_agreement", entityId: "agreement-345346", tabName: "gaps3_desk"
    });
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.notifications, []);
    assert.match(h.elements["#scenes"].innerHTML, /Agreement 345346 \u2192 Contract Desk/);
});

test("Scene 3.2c reports the missing prerequisite instead of opening a context-free Contract Desk", async () => {
    const h = await presenter();
    h.window.lamShow("3.2c");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.notifications, ["Agreement 345346 was not found. Complete Scene 3.2b before opening its Contract Desk."]);
});

test("Scene 2.5a follows the current primary, not a fixed version, directly into Studio", async () => {
    for (const version of [5, 12]) {
        const h = await presenter(null, { quoteid: "primary-v" + version });
        h.window.lamShow("2.5a");
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(h.queries, [{
            entity: "quote",
            query: "?$select=quoteid&$filter=startswith(lam_quoteversionid,'400123_v') and lam_isprimary eq true and opportunityid/lam_oppid eq '23456'&$top=2"
        }]);
        assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
            pageType: "entityrecord", entityName: "quote", entityId: "primary-v" + version, tabName: "lam_qtab_studio"
        }]);
        assert.match(h.elements["#scenes"].innerHTML, /Quote 400123 \(current primary\).*Start revision/);
        assert.deepEqual(h.writes, []);
    }
});

test("Scene 2.5a stops on a missing or ambiguous primary without falling back to an old quote", async () => {
    for (const quotes of [null, [{ quoteid: "one" }, { quoteid: "two" }]]) {
        const h = await presenter(null, quotes);
        h.window.lamShow("2.5a");
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(h.navigation, []);
        assert.equal(h.notifications.length, 1);
        assert.match(h.notifications[0], quotes ? /duplicate primary/ : /No primary quote.*400123.*23456/);
        assert.deepEqual(h.writes, []);
    }
});

test("Scene 3.3a opens the current primary quote in its isolated family directly in Studio", async () => {
    const h = await presenter(null, { quoteid: "isolated-v2" });
    h.window.lamShow("3.3a");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "quote", query: "?$select=quoteid&$filter=startswith(lam_quoteversionid,'400144_v') and lam_isprimary eq true&$top=1"
    }]);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
        pageType: "entityrecord", entityName: "quote", entityId: "isolated-v2", tabName: "lam_qtab_studio"
    }]);
    assert.doesNotMatch(JSON.stringify(h.queries), /400124/);
    assert.deepEqual(h.pages, []);
});

test("Scene 3.3b opens Customer 1 directly on Service Coverage without a quote prerequisite", async () => {
    const h = await presenter(null, null, { accountid: "customer-1" });
    h.window.lamShow("3.3b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "account", query: "?$select=accountid&$filter=name eq 'Customer 1 APAC Ltd.'&$top=1"
    }]);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
        pageType: "entityrecord", entityName: "account", entityId: "customer-1", tabName: "lam_atab_svc"
    }]);
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.notifications, []);
    assert.match(h.elements["#scenes"].innerHTML, /Customer 1 APAC Ltd\. \u2192 Service Coverage \(Account 360\) \u2192 tools 23435 \/ 567658 \u2192 Spares forecast/);
});

test("Scene 3.3b reports a missing account instead of opening the standalone Contract Desk", async () => {
    const h = await presenter();
    h.window.lamShow("3.3b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.notifications, [
        "Customer 1 APAC Ltd. was not found. Restore the Scenario 3 customer before starting Scene 3.3b."
    ]);
});

test("Scene 3.4b opens Agreement 456800 on Overview rather than a context-free Contract Desk", async () => {
    const h = await presenter({ msdyn_agreementid: "agreement-456800" });
    h.window.lamShow("3.4b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "msdyn_agreement",
        query: "?$select=msdyn_agreementid&$filter=lam_contractnumber eq '456800'&$top=1"
    }]);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
        pageType: "entityrecord", entityName: "msdyn_agreement", entityId: "agreement-456800", tabName: "lam_gtab_story"
    }]);
    assert.deepEqual(h.pages, []);
    assert.match(h.elements["#scenes"].innerHTML, /Agreement 456800/);
});

test("Scene 3.4b reports its missing prerequisite instead of falling back to another agreement", async () => {
    const h = await presenter();
    h.window.lamShow("3.4b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.notifications, ["Agreement 456800 was not found. Complete Scene 3.1a before starting Scene 3.4b."]);
});
