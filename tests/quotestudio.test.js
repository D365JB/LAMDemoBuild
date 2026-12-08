const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "quotestudio.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("function load()"));

function quote(id, version, opportunity, total) {
    return {
        quoteid: id, lam_quoteversionid: version, quotenumber: version.split("_v")[0],
        name: "Quote " + version, _opportunityid_value: opportunity, totalamount: total,
        lam_versiontype: 520000001, createdon: "2026-11-23T21:58:00Z"
    };
}

async function studio(current, quotes, opportunity = { name: "Tool opportunity" }, agreement = null) {
    const elements = {}, cards = [], opened = [], queries = [], related = [], actionButtons = [], notifications = [];
    const element = selector => elements[selector] ||= {
        innerHTML: "", textContent: "", style: {},
        querySelectorAll: child => {
            if (selector !== "#acts" || child !== "button") { return []; }
            actionButtons.length = 0;
            for (const match of element("#acts").innerHTML.matchAll(/data-i="(\d+)"/g)) {
                actionButtons.push({ getAttribute: () => match[1] });
            }
            return actionButtons;
        }
    };
    const context = {
        document: {
            querySelectorAll: selector => {
                if (selector === "button[data-opp]") {
                    for (const match of element("#head").innerHTML.matchAll(/data-opp="([^"]+)"/g)) {
                        related.push({ getAttribute: () => match[1] });
                    }
                    return related;
                }
                if (selector !== ".ver[data-q]") { return []; }
                cards.length = 0;
                for (const match of element("#head").innerHTML.matchAll(/class="ver[^"]*" data-q="([^"]+)"/g)) {
                    cards.push({ getAttribute: () => match[1] });
                }
                return cards;
            }
        },
        LK: {
            recordId: () => current.quoteid,
            X: () => ({
                WebApi: { retrieveRecord: async (entity, id) => {
                    if (entity === "quote") { return current; }
                    if (entity === "msdyn_agreement") {
                        assert.equal(id, current._lam_agreement_value);
                        return agreement;
                    }
                    return opportunity;
                } }
            }),
            get: async (entity, query) => {
                if (entity !== "quote") { return []; }
                queries.push(query);
                const family = /startswith\(lam_quoteversionid,'([^']+)'\)/.exec(query);
                const opportunity = /_opportunityid_value eq ([^& ]+)/.exec(query);
                const selected = query.split("?$select=")[1].split("&")[0].split(",");
                return quotes.filter(row =>
                    (!family || row.lam_quoteversionid.startsWith(family[1])) &&
                    (!opportunity || row._opportunityid_value === opportunity[1])
                ).map(row => Object.fromEntries(selected.map(key => [key, row[key]])));
            },
            $: element, esc: String, money: value => "$" + value,
            icon: () => "", fv: (row, key) => row[key + "@OData.Community.Display.V1.FormattedValue"] || row[key], day: value => value,
            open: (entity, id) => opened.push({ entity, id }), toast: message => notifications.push(message)
        }
    };
    vm.runInNewContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    assert.doesNotMatch(element("#head").innerHTML, /lk-empty/);
    return { head: element("#head").innerHTML, cards, opened, queries, related, elements, context, actionButtons, notifications };
}

test("version rail excludes other quote families and opportunities, preserving navigation and comparison", async () => {
    const v1 = quote("quote-1", "400123_v1", "opp-1", 12500000);
    const v2 = quote("quote-2", "400123_v2", "opp-1", 10400000);
    const v3 = quote("quote-3", "400123_v3", "opp-1", 10150000);
    const otherFamily = quote("quote-services", "400161_v1", "opp-1", 20030000);
    const otherOpportunity = quote("quote-other", "400123_v4", "opp-2", 11000000);
    const result = await studio(v3, [v1, v2, v3, otherFamily, otherOpportunity]);

    assert.match(result.head, /400123_v1/);
    assert.match(result.head, /400123_v2/);
    assert.match(result.head, /class="ver cur" data-q="quote-3"/);
    assert.doesNotMatch(result.head, /400161|400123_v4|undefined/);
    assert.match(result.head, /\$250000 \(-2\.4%\) vs v2/);
    result.cards[0].onclick();
    assert.deepEqual(result.opened, [{ entity: "quote", id: "quote-1" }]);
});

test("header navigation opens the quote's linked deal and strategic opportunity", async () => {
    const current = quote("quote-current", "different_v5", "transaction-other", 100);
    const result = await studio(current, [current], {
        name: "Other transaction", _lam_deal_value: "deal-other", _lam_parentopportunity_value: "strategic-other",
        "_lam_deal_value@OData.Community.Display.V1.FormattedValue": "Deal 70099",
        "_lam_parentopportunity_value@OData.Community.Display.V1.FormattedValue": "Strategic 90099"
    });
    assert.match(result.head, /Open Deal: Deal 70099/);
    assert.match(result.head, /Open Strategic Opportunity: Strategic 90099/);
    result.related.forEach(button => button.onclick());
    assert.deepEqual(result.opened, [
        { entity: "opportunity", id: "deal-other" }, { entity: "opportunity", id: "strategic-other" }
    ]);
});

test("missing deal or strategic relationships do not create dead navigation buttons", async () => {
    const current = quote("quote-current", "other_v1", "transaction-other", 100);
    const result = await studio(current, [current]);
    assert.equal(result.related.length, 0);
    assert.doesNotMatch(result.head, /Open Deal|Open Strategic Opportunity/);
});

test("completed signature and SAP creation expose the actual agreement in the header before activation", async () => {
    const current = {
        ...quote("quote-current", "400311_v2", "cid-current", 4015400),
        lam_versiontype: 520000002, _lam_agreement_value: "signed-agreement",
        lam_serviceorderno: "8091261", lam_customerproject: "CP-456800"
    };
    const result = await studio(current, [current], null, {
        lam_contractnumber: "456800", lam_icertisstatus: "Executed", lam_s4contract: "4100091261",
        msdyn_systemstatus: 690970000
    });
    assert.match(result.head, /Open Agreement: 456800/);
    result.elements["#agreement"].onclick();
    assert.deepEqual(result.opened, [{ entity: "msdyn_agreement", id: "signed-agreement" }]);
});

test("agreement navigation stays hidden until acceptance, signature and every SAP reference exist", async () => {
    const complete = {
        ...quote("quote-current", "400311_v2", "cid-current", 4015400),
        lam_versiontype: 520000002, _lam_agreement_value: "signed-agreement",
        lam_serviceorderno: "8091261", lam_customerproject: "CP-456800"
    };
    const signed = { lam_contractnumber: "456800", lam_icertisstatus: "Executed", lam_s4contract: "4100091261" };
    for (const [changes, agreementChanges] of [
        [{ lam_versiontype: 520000001 }, {}],
        [{ _lam_agreement_value: null }, {}],
        [{}, { lam_icertisstatus: "In Review" }],
        [{}, { lam_icertisstatus: "Out for Signature" }],
        [{}, { lam_s4contract: null }],
        [{ lam_serviceorderno: null }, {}],
        [{ lam_customerproject: null }, {}]
    ]) {
        const current = { ...complete, ...changes };
        const result = await studio(current, [current], undefined, { ...signed, ...agreementChanges });
        assert.doesNotMatch(result.head, /Open Agreement|id="agreement"/);
    }
});

test("a separate tools-and-services quote shows only its own versions", async () => {
    const tool = quote("tool-quote", "400123_v3", "opp-1", 10150000);
    const service1 = quote("services-1", "400161_v1", "opp-1", 20030000);
    const service2 = quote("services-2", "400161_v2", "opp-1", 20000000);
    const result = await studio(service2, [tool, service1, service2]);

    assert.match(result.head, /400161_v1/);
    assert.match(result.head, /400161_v2/);
    assert.doesNotMatch(result.head, /400123/);
});

test("quotes without an opportunity or version ID retain quote-number family lookup", async () => {
    const v1 = quote("quote-1", "400123_v1", null, 12500000);
    const current = quote("quote-2", "400123_v2", null, 10400000);
    current.lam_quoteversionid = null;
    current.quotenumber = "400123-2";
    const result = await studio(current, [v1, quote("quote-2", "400123_v2", null, 10400000),
        quote("other-quote", "400161_v1", null, 20030000)]);

    assert.match(result.head, /400123_v1/);
    assert.doesNotMatch(result.head, /400161/);
    assert.doesNotMatch(result.queries[0], /_opportunityid_value eq/);
});

test("Studio releases through the shared command and keeps Contract Desk navigation on the same quote", async () => {
    const current = { ...quote("current", "400313_v1", "cid", 250000), lam_serviceconfig: "{}", lam_quoterelease: 520000000 };
    const result = await studio(current, [current]);
    const navigation = [], decisions = [];
    result.context.fc = { ui: { tabs: { get: name => {
        assert.equal(name, "gaps3_desk");
        return { setVisible: value => navigation.push(value), setFocus: () => navigation.push("focused") };
    } } } };
    result.context.Lam = {
        Integration: {
            canAcceptService: () => true, acceptService: () => decisions.push("accept"),
            releaseServiceQuote: fc => { assert.equal(fc, result.context.fc); decisions.push("release"); }
        }, Quote: {}
    };
    result.context.actions(current, true);
    await new Promise(resolve => setImmediate(resolve));
    assert.match(result.elements["#acts"].innerHTML, /class="lk-btn primary" data-i="0"> Release to customer/);
    result.actionButtons[0].onclick();
    assert.deepEqual(decisions, ["release"]);
    result.actionButtons[1].onclick();
    assert.deepEqual(navigation, [true, "focused"]);
    assert.deepEqual(result.opened, []);
    assert.deepEqual(decisions, ["release"]);
    current.lam_quoterelease = 520000002;
    result.context.actions(current, true);
    await new Promise(resolve => setImmediate(resolve));
    assert.doesNotMatch(result.elements["#acts"].innerHTML, /Release to customer/);
    assert.match(result.elements["#acts"].innerHTML, /Contract Desk/);
    assert.match(result.elements["#acts"].innerHTML, /class="lk-btn primary" data-i="1"> Customer accepted/);
});

test("missing quote Contract Desk reports an actionable navigation error", async () => {
    const current = { ...quote("current", "400313_v1", "cid", 250000), lam_serviceconfig: "{}" };
    const result = await studio(current, [current]);
    result.context.fc = { ui: { tabs: { get: () => null } } };
    result.context.Lam = { Integration: {}, Quote: {} };
    result.context.actions(current, true);
    await new Promise(resolve => setImmediate(resolve));
    result.actionButtons[1].onclick();
    assert.match(result.notifications[0], /Contract Desk is not available/);
    assert.deepEqual(result.opened, []);
});

test("Release to customer submits QuoteRelease with the quote and approver, not proposal release or acceptance", async () => {
    const writes = [], notices = [], steps = [];
    const fc = {
        data: { entity: { getId: () => "{QUOTE-ID}" }, save: async () => steps.push("saved") },
        ui: { setFormNotification: (...args) => notices.push(args) }
    };
    const context = {
        window: {}, setTimeout() {},
        Xrm: {
            Utility: { getGlobalContext: () => ({ userSettings: { userName: "Presenter" } }) },
            WebApi: { createRecord: async (entity, body) => { steps.push("queued"); writes.push({ entity, body }); } }
        }
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "scripts", "integration.js"), "utf8"), context);
    context.Lam.Integration.releaseServiceQuote(fc);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(steps, ["saved", "queued"]);
    assert.equal(writes.length, 1);
    assert.equal(writes[0].body.lam_operation, "QuoteRelease");
    assert.equal(writes[0].body["lam_quote@odata.bind"], "/quotes(quote-id)");
    assert.deepEqual(JSON.parse(writes[0].body.lam_request), { decision: "Release", approver: "Presenter" });
    assert.match(notices[0][0], /Quote Approver: releasing/);
});
