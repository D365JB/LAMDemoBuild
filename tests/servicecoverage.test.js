const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..", "webresources", "lam_", "html");
function script(name) {
    return [...fs.readFileSync(path.join(root, name), "utf8").matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
        .map(match => match[1]).find(source => source.includes("(function ()"));
}
const accountId = "11111111-2222-3333-4444-555555555555";
const settle = () => new Promise(resolve => setImmediate(resolve));
function elements() {
    const nodes = {};
    return selector => nodes[selector] ||= {
        innerHTML: "", textContent: "", value: "", disabled: true, classList: { toggle() {} }
    };
}
async function coverage(id = accountId, failOpen = false) {
    const $ = elements(), opened = [], errors = [], reads = [];
    vm.runInNewContext(script("servicecoverage.html"), {
        document: { querySelectorAll: () => [] },
        LK: {
            X: () => ({
                Navigation: { navigateTo: async (page, options) => {
                    opened.push({ page, options });
                    if (failOpen) { throw new Error("Cannot open dialog"); }
                } },
                WebApi: { retrieveMultipleRecords: async () => ({ entities: [] }) }
            }),
            recordId: () => id, $, esc: String, icon: () => "",
            fv: (row, field) => row[field], day: String,
            get: async (entity, query) => { reads.push({ entity, query }); return []; },
            toast: message => errors.push(message)
        }
    });
    await settle();
    return { $, opened, errors, reads };
}

test("coverage launches an account-scoped console dialog and refreshes on close", async () => {
    const page = await coverage();
    page.$("#asof").value = "2026-12-17";
    assert.equal(page.$("#console").disabled, false);
    page.$("#console").onclick();
    await settle();
    assert.equal(page.opened.length, 1);
    const { page: input, options } = page.opened[0];
    assert.equal(input.webresourceName, "lam_/html/gap_fix3_console.html");
    assert.deepEqual(JSON.parse(input.data), { accountId, tab: "base", asof: "2026-12-17" });
    assert.equal(options.target, 2);
    assert.equal(page.$("#console").disabled, false);
    assert.equal(page.reads.filter(row => row.entity === "msdyn_customerasset").length, 2);
    assert.ok(page.reads.every(row => row.query.includes(accountId)));
});

test("unsaved accounts cannot launch; dialog failures are surfaced and allow retry", async () => {
    const unsaved = await coverage(null);
    assert.equal(unsaved.$("#console").disabled, true);
    assert.match(unsaved.$("#hero").innerHTML, /Save the account/);
    const failed = await coverage(accountId, true);
    failed.$("#console").onclick();
    await settle();
    assert.deepEqual(failed.errors, ["Cannot open dialog"]);
    assert.equal(failed.$("#console").disabled, false);
});

async function consolePage(tab, respond, data = { accountId }) {
    const $ = elements(), requests = [], handlers = {};
    vm.runInNewContext(script("gap_fix3_console.html"), {
        document: { getElementById: id => $("#" + id), addEventListener: (event, handler) => { handlers[event] = handler; } },
        fetch: async url => {
            const query = url.split("/api/data/v9.2/")[1];
            requests.push(query);
            const response = respond(query);
            return { ok: !response.error, status: response.error ? 403 : 200, json: async () => response };
        },
        LK: {
            X: () => ({ Utility: { getGlobalContext: () => ({ getClientUrl: () => "https://forge-lam.crm.dynamics.com" }) } }),
            data: () => ({ tab, ...data }), param: () => null, esc: String, fv: (row, field) => row[field]
        }
    });
    await settle();
    return { $, requests, handlers };
}
function accountResponse(query) {
    if (query.startsWith("accounts(")) { return { accountid: accountId, name: "Selected customer" }; }
    return { value: [] };
}

test("console installed base uses the supplied account instead of the fixed demo customer", async () => {
    const page = await consolePage("base", accountResponse);
    assert.match(page.$("#title").textContent, /Selected customer/);
    assert.match(page.$("#out").innerHTML, /Selected customer - installed base coverage/);
    assert.ok(page.requests.some(query => query.includes("_msdyn_account_value eq " + accountId)));
    assert.ok(page.requests.every(query => !query.includes("100245")));
});

test("account with no service CIDs or contracts shows empty results without unfiltered queries", async () => {
    const page = await consolePage("cids", accountResponse);
    assert.ok(page.requests.some(query => query.startsWith("opportunities?") && query.includes("_parentaccountid_value eq " + accountId)));
    assert.ok(!page.requests.some(query => /^(quotes|salesorders)\?/.test(query)));
    assert.match(page.$("#out").innerHTML, /Services opportunities/);
    const trace = await consolePage("trace", accountResponse);
    assert.match(trace.$("#out").innerHTML, /No contracts on this account/);
});

test("contract trace selects only a contract belonging to the launch account", async () => {
    const page = await consolePage("trace", query => {
        if (query.startsWith("accounts(")) { return accountResponse(query); }
        if (query.startsWith("msdyn_agreements?$select=")) {
            return { value: [{ msdyn_agreementid: "agreement-1", lam_contractnumber: "OTHER-123" }] };
        }
        if (query.startsWith("msdyn_agreements?$filter=")) {
            return { value: [{ msdyn_agreementid: "agreement-1", lam_contractnumber: "OTHER-123" }] };
        }
        return { value: [] };
    });
    assert.ok(page.requests.some(query => query.includes("lam_contractnumber eq 'OTHER-123' and _msdyn_serviceaccount_value eq " + accountId)));
    assert.doesNotMatch(page.$("#out").innerHTML, /data-c="456800"/);
    assert.match(page.$("#out").innerHTML, /data-c="OTHER-123"/);
});

test("Dataverse errors are displayed instead of rendering success-shaped empty data", async () => {
    const page = await consolePage("base", () => ({ error: { message: "Account access denied" } }));
    assert.match(page.$("#out").innerHTML, /Account access denied/);
    assert.equal(page.requests.length, 2);
});

test("renewal and strategic tabs restrict their demo records to the current account", async () => {
    for (const [tab, entity, field] of [
        ["renewal", "quotes", "_customerid_value"],
        ["strategic", "opportunities", "_parentaccountid_value"]
    ]) {
        const page = await consolePage(tab, accountResponse);
        assert.ok(page.requests.some(query => query.startsWith(entity + "?") && query.includes(field + " eq " + accountId)));
    }
});

test("legacy console entry remains available and invalid account context fails explicitly", async () => {
    const legacy = await consolePage("cids", () => ({ value: [] }), {});
    assert.ok(legacy.requests[0].startsWith("opportunities?"));
    assert.ok(!legacy.requests[0].includes("_parentaccountid_value eq"));
    assert.match(legacy.$("#out").innerHTML, /Services opportunities/);
    const invalid = await consolePage("base", accountResponse, { accountId: "not-an-account" });
    assert.equal(invalid.requests.length, 0);
    assert.match(invalid.$("#out").innerHTML, /Invalid account reference/);
});
