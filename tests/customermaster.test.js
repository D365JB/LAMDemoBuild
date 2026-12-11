const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const dir = path.join(__dirname, "..", "webresources", "lam_", "html");
const renderer = fs.readFileSync(path.join(dir, "customermaster.js"), "utf8");
const scripts = name => [...fs.readFileSync(path.join(dir, name), "utf8").matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]);
const standalone = scripts("customermaster.html").find(script => script.includes("LamCustomerMaster.load"));
const evidence = scripts("gap_zzz_fix1_evidence.html").find(script => script.includes("var D ="));
const settle = () => new Promise(resolve => setImmediate(resolve));

function harness(options = {}) {
    const nodes = {}, calls = [], opened = [], events = {};
    const node = id => nodes[id] ||= {
        innerHTML: "", textContent: "", disabled: false, events: {},
        addEventListener(name, callback) { this.events[name] = callback; }
    };
    const data = {
        lead: [{
            leadid: "request", lam_mdmrequestid: "NCR-2003", companyname: "<Customer 4>", lam_requeststatus: "Prospect Created",
            lam_duplicatecheckresult: "No duplicate found", lam_sanctionsresult: "Clear", _parentaccountid_value: "account"
        }],
        account: [{ accountid: "account", name: "Customer 4", lam_mdmid: "100260", lam_customerstatus: "Prospect" }],
        lam_integrationlog: [{ _lam_lead_value: "request", lam_operation: "CustomerRequest", createdon: "2026-12-09T15:00:00Z" }],
        msdyn_functionallocation: [
            { msdyn_name: "Customer 4 ship-to", lam_partnerid: "C4-FAB-S1", _lam_account_value: "account" },
            { msdyn_name: "Unrelated partner", _lam_account_value: "unrelated" }
        ],
        task: [],
        opportunity: [{ opportunityid: "strategic", name: "Strategic 90004", estimatedvalue: 9800000 }]
    };
    const context = vm.createContext({
        document: { getElementById: node, addEventListener: (name, callback) => { events[name] = callback; } },
        LK: {
            X: () => options.noX ? null : {},
            data: () => ({ tab: "customer" }),
            recordId: () => null,
            esc: value => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;"),
            fv: (row, field) => row[field],
            get: async (entity, query) => {
                calls.push({ entity, query });
                if (options.fail === entity) { throw new Error("MDM read denied"); }
                return data[entity] || [];
            },
            open: (entity, id) => opened.push({ entity, id })
        }
    });
    vm.runInContext(renderer, context);
    return { context, nodes, node, calls, opened, events, data };
}

test("standalone page loads without an opportunity and refreshes MDM results", async () => {
    const h = harness();
    vm.runInContext(standalone, h.context);
    await settle();
    const first = h.node("out").innerHTML;
    for (const section of ["Requests", "Accounts from MDM", "Partner functions", "Sales rep notified", "Strategic 90004"]) {
        assert.ok(first.includes(section), section);
    }
    assert.match(first, /&lt;Customer 4&gt;/);
    assert.doesNotMatch(first, /<Customer 4>/);
    assert.match(first, /C4-FAB-S1/);
    assert.doesNotMatch(first, /Unrelated partner/);
    assert.equal(h.calls.length, 6);
    assert.equal(h.node("refresh").disabled, false);
    h.data.lead[0].lam_requeststatus = "Active";
    h.data.account[0].lam_sapsoldto = "709";
    h.node("refresh").events.click();
    assert.equal(h.node("refresh").disabled, true);
    await settle();
    assert.equal(h.calls.length, 12);
    assert.match(h.node("out").innerHTML, /709/);
    assert.equal(h.node("refresh").disabled, false);
});

test("standalone record links use Dynamics navigation", async () => {
    const h = harness();
    vm.runInContext(standalone, h.context);
    await settle();
    let prevented = false;
    h.node("out").events.click({
        preventDefault: () => { prevented = true; },
        target: { closest: () => ({ getAttribute: name => name === "data-e" ? "lead" : "request" }) }
    });
    assert.deepEqual(h.opened, [{ entity: "lead", id: "request" }]);
    assert.equal(prevented, true);
});

test("existing Evidence customer tab reuses the same renderer and data without record context", async () => {
    const h = harness();
    vm.runInContext(evidence, h.context);
    await settle();
    const standaloneHarness = harness();
    vm.runInContext(standalone, standaloneHarness.context);
    await settle();
    assert.equal(h.node("out").innerHTML, standaloneHarness.node("out").innerHTML);
    assert.deepEqual(h.calls, standaloneHarness.calls);
});

test("orders and measures scopes booked totals to strategic 90001", () => {
    const source = fs.readFileSync(path.join(dir, "gap_zzz_fix1_evidence.html"), "utf8");
    assert.match(source, /q\("opportunity", "\?\$select=opportunityid,lam_oppid,_lam_parentopportunity_value&\$top=500"\)/);
    assert.match(source, /lam_oppid === "90001"/);
    assert.match(source, /var hBks = strategic \? bks\.filter/);
    assert.match(source, /Booked value under strategic 90001/);
    assert.doesNotMatch(source, /tile\(M\(bks\.reduce/);
});

test("failed MDM reads and missing app context show an error rather than empty success", async () => {
    for (const options of [{ fail: "lead" }, { noX: true }]) {
        const h = harness(options);
        vm.runInContext(standalone, h.context);
        await settle();
        assert.match(h.node("out").innerHTML, /role="alert"/);
        assert.match(h.node("out").innerHTML, options.noX ? /inside Dynamics 365/ : /MDM read denied/);
        assert.doesNotMatch(h.node("out").innerHTML, /No customer requests found/);
        assert.equal(h.node("refresh").disabled, false);
    }
});
