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
        innerHTML: "", textContent: "", value: "", disabled: true, classList: { toggle() {} }, scrollIntoView() {}
    };
}
async function coverage(id = accountId, failOpen = false, options = {}) {
    const $ = elements(), opened = [], errors = [], reads = [], links = [], writes = [], navigated = [];
    vm.runInNewContext(script("servicecoverage.html"), {
        document: { querySelectorAll: selector => {
            if (selector !== "#services [data-e]") { return []; }
            links.length = 0;
            for (const match of $("#services").innerHTML.matchAll(/data-e="([^"]+)" data-id="([^"]+)"/g)) {
                links.push({ getAttribute: name => name === "data-e" ? match[1] : match[2] });
            }
            return links;
        } },
        LK: {
            X: () => ({
                Navigation: { navigateTo: async (page, options) => {
                    opened.push({ page, options });
                    if (failOpen) { throw new Error("Cannot open dialog"); }
                } },
                WebApi: {
                    retrieveMultipleRecords: async (entity, query) => {
                        if (entity === "environmentvariabledefinition") { return { entities: [] }; }
                        reads.push({ entity, query });
                        return options.serviceResponse ? options.serviceResponse(entity, query) : { entities: [] };
                    },
                    createRecord: async (entity, body) => { writes.push({ entity, body }); return { id: "log-1" }; },
                    retrieveRecord: async () => options.completedLog
                }
            }),
            recordId: () => id, $, esc: String, icon: () => "",
            fv: (row, field) => row[field], day: String,
            get: async (entity, query) => { reads.push({ entity, query }); return entity === "msdyn_customerasset" ? options.assets || [] : []; },
            toast: message => errors.push(message),
            open: (entity, id) => navigated.push({ entity, id })
        }
    });
    await settle();
    return { $, opened, errors, reads, links, writes, navigated };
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

const deal = { opportunityid: "deal-70005", lam_oppid: "70005", name: "Services deal", lam_opptype: 520000001, createdon: "2026-12-07" };
const cid = { opportunityid: "cid-12350", lam_oppid: "12350", name: "Fleet Matching (3 tools)", lam_opptype: 520000002, _lam_deal_value: deal.opportunityid, createdon: "2026-12-07" };
const quote = { quoteid: "quote-400311", lam_quoteversionid: "400311_v1", lam_isprimary: true, _opportunityid_value: cid.opportunityid };
function serviceResponse(entity) {
    return { entities: entity === "opportunity" ? [cid, deal] : entity === "quote" ? [quote] :
        [{ _opportunityid_value: cid.opportunityid, lam_equipmentids: "23435 64567 567658" }] };
}

test("services list persists actual related records and navigates to deal, CID and quote", async () => {
    const page = await coverage(accountId, false, { serviceResponse });
    const html = page.$("#services").innerHTML;
    for (const label of ["Deal 70005", "Opportunity (CID) 12350", "400311_v1 (Primary)", "23435 / 64567 / 567658"]) {
        assert.ok(html.includes(label), label);
    }
    assert.equal((html.match(/Deal 70005/g) || []).length, 1);
    assert.doesNotMatch(html, /Deal 70004/);
    page.links.forEach(link => link.onclick());
    assert.deepEqual(page.navigated, [
        { entity: "opportunity", id: deal.opportunityid },
        { entity: "opportunity", id: cid.opportunityid },
        { entity: "quote", id: quote.quoteid }
    ]);
    assert.ok(page.reads.find(row => row.entity === "opportunity").query.includes("_parentaccountid_value eq " + accountId));
    const quoteQuery = page.reads.find(row => row.entity === "quote").query;
    assert.ok(quoteQuery.includes("_customerid_value eq " + accountId));
    assert.ok(quoteQuery.includes("_opportunityid_value eq " + cid.opportunityid));
    assert.ok(!page.reads.some(row => row.entity === "lam_integrationlog"));
    await page.$("#refresh-services").onclick();
    assert.equal(page.$("#services").innerHTML, html);
    assert.deepEqual(page.writes, []);
});

test("empty account avoids unfiltered child queries; load failures are explicit and retryable", async () => {
    const empty = await coverage();
    assert.match(empty.$("#services").innerHTML, /No services deals or opportunities/);
    assert.ok(!empty.reads.some(row => ["quote", "opportunityproduct"].includes(row.entity)));
    let fail = true;
    const page = await coverage(accountId, false, { serviceResponse: entity => {
        if (fail) { throw new Error("Services access denied"); }
        return serviceResponse(entity);
    } });
    assert.match(page.$("#services").innerHTML, /Could not load services records: Services access denied/);
    assert.equal(page.$("#refresh-services").disabled, false);
    fail = false;
    await page.$("#refresh-services").onclick();
    assert.match(page.$("#services").innerHTML, /Opportunity \(CID\) 12350/);
});

test("services list follows pagination and retains deals without a CID", async () => {
    const standalone = { ...deal, opportunityid: "deal-alone", lam_oppid: "70006" };
    const page = await coverage(accountId, false, { serviceResponse: (entity, query) => {
        if (entity !== "opportunity") { return serviceResponse(entity); }
        return query === "?page=2" ? { entities: [deal, standalone] } :
            { entities: [cid], nextLink: "https://forge-lam.crm.dynamics.com/api/data/v9.2/opportunities?page=2" };
    } });
    assert.ok(page.reads.some(row => row.entity === "opportunity" && row.query === "?page=2"));
    assert.match(page.$("#services").innerHTML, /Deal 70006/);
    assert.match(page.$("#services").innerHTML, /No linked services opportunity yet/);
});

test("linked account deals are included even when they are not classified as services deals", async () => {
    const page = await coverage(accountId, false, { serviceResponse: (entity, query) => {
        if (entity !== "opportunity") { return serviceResponse(entity); }
        return { entities: query.includes("lam_dealtype") ? [cid] : [deal] };
    } });
    const lookup = page.reads.find(row => row.entity === "opportunity" && !row.query.includes("lam_dealtype"));
    assert.ok(lookup.query.includes("_parentaccountid_value eq " + accountId));
    assert.ok(lookup.query.includes("opportunityid eq " + deal.opportunityid));
    assert.match(page.$("#services").innerHTML, /Deal 70005/);
    assert.doesNotMatch(page.$("#services").innerHTML, /No linked account deal/);
});

test("successful creation refreshes persistent links without requiring a second creation", async () => {
    let created = false;
    const page = await coverage(accountId, false, {
        assets: [{
            msdyn_customerassetid: "asset-23435", lam_equipmentid: "23435",
            lam_coveragestatus: "Uncovered", lam_toolstatus: "Up"
        }],
        get completedLog() {
            created = true;
            return { lam_logstatus: 520000004, lam_response: JSON.stringify({
                deal: { id: deal.opportunityid, oppid: deal.lam_oppid },
                cid: { id: cid.opportunityid, oppid: cid.lam_oppid },
                quote: { id: quote.quoteid, version: quote.lam_quoteversionid }
            }) };
        },
        serviceResponse: entity => created ? serviceResponse(entity) : { entities: [] }
    });
    assert.match(page.$("#services").innerHTML, /No services deals/);
    page.$("#create").onclick();
    await settle();
    assert.match(page.$("#services").innerHTML, /Deal 70005/);
    assert.equal(page.writes.length, 1);
    assert.equal(page.writes[0].body.lam_operation, "CreateOpportunity");
    assert.equal(page.$("#create").disabled, false);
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

test("quote-launched console scopes the CID row and explicitly distinguishes a forecast quote from an agreement", async () => {
    const opportunityId = "11111111-2222-3333-4444-555555555555";
    const respond = query => {
        if (query.startsWith("accounts(")) { return accountResponse(query); }
        if (query.startsWith("msdyn_agreements?")) {
            return { value: [{ msdyn_agreementid: "unrelated-agreement", lam_contractnumber: "456800" }] };
        }
        if (query.startsWith("opportunities?")) {
            return { value: [{ opportunityid: opportunityId, lam_oppid: "12363" }] };
        }
        if (query.startsWith("quotes?")) {
            return { value: [{ quoteid: "current-quote", lam_quoteversionid: "400144_v1", _opportunityid_value: opportunityId }] };
        }
        return { value: [] };
    };
    const page = await consolePage("cids", respond, { accountId, opportunityId });
    assert.ok(page.requests.some(query => query.startsWith("opportunities?") &&
        query.includes("_parentaccountid_value eq " + accountId) && query.includes("and opportunityid eq " + opportunityId)));
    assert.match(page.$("#out").innerHTML, /400144_v1/);
    assert.match(page.$("#out").innerHTML, /No agreement yet/);
    const trace = await consolePage("trace", respond, { accountId, opportunityId });
    assert.match(trace.$("#out").innerHTML, /No service agreement for this CID yet/);
    assert.ok(!trace.requests.some(query => query.startsWith("msdyn_agreements?$filter=")));
    assert.doesNotMatch(trace.$("#out").innerHTML, /456800/);
    const invalid = await consolePage("cids", accountResponse, { accountId, opportunityId: "invalid" });
    assert.equal(invalid.requests.length, 0);
    assert.match(invalid.$("#out").innerHTML, /Invalid CID reference/);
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
        ["renewal", "msdyn_agreements", "_msdyn_serviceaccount_value"],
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
