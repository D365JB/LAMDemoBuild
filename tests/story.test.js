const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "story.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("var M ="));
const settle = () => new Promise(resolve => setImmediate(resolve));
const cid = {
    opportunityid: "renewal-cid", lam_oppid: "different-cid", _lam_deal_value: "renewal-deal",
    _lam_existingagreement_value: "agreement", description: "Created from renewal of contract 345345"
};
const deal = { opportunityid: "renewal-deal", lam_oppid: "different-deal" };
const quote = { quoteid: "renewal-v2", lam_quoteversionid: "different_v2", lam_isprimary: true, _opportunityid_value: "renewal-cid" };

async function agreementStory(options = {}) {
    const nodes = {}, calls = [], opened = [], timers = new Map(), notifications = [];
    const rows = options.opportunities || [], quotes = options.quotes || [];
    let onLoad, timerId = 0, formRefreshes = 0;
    const element = selector => nodes[selector] ||= { innerHTML: "", children: [] };
    const context = vm.createContext({
        document: { querySelectorAll: () => [] },
        clearTimeout: id => timers.delete(id),
        setTimeout: fn => { timers.set(++timerId, fn); return timerId; },
        LK: {
            recordId: () => null, param: () => "msdyn_agreement", $: element,
            X: () => ({ WebApi: { retrieveRecord: async () => ({
                msdyn_name: options.contract || "345345", lam_contractnumber: options.contract || "345345",
                msdyn_systemstatus: 690970001,
                lam_renewalwindowstart: options.contract === "456800" ? "2027-09-02" : "2026-10-01",
                _msdyn_serviceaccount_value: "customer"
            }) } }),
            get: async (entity, query) => {
                calls.push({ entity, query });
                if (entity === "opportunity") {
                    if (query.includes("_lam_existingagreement_value")) {
                        if (options.fail === "renewals") { throw new Error("Renewal opportunities unavailable"); }
                        const id = /_lam_existingagreement_value eq ([^ &]+)/.exec(query)[1];
                        return rows.filter(row => row._lam_existingagreement_value === id && row.description.startsWith("Created from renewal"));
                    }
                    return rows.filter(row => query.includes("opportunityid eq " + row.opportunityid));
                }
                if (entity === "quote") {
                    if (options.fail === "quotes") { throw new Error("Renewal quotes unavailable"); }
                    return quotes.filter(row => query.includes("_opportunityid_value eq " + row._opportunityid_value));
                }
                return [];
            },
            fv: (row, field) => row[field] || "", esc: value => String(value ?? ""),
            icon: () => "", tone: () => "", day: value => value || "", ago: () => "",
            buttons: (el, list) => { el.children = list; },
            open: (entity, id) => opened.push({ entity, id }),
            toast: message => notifications.push(message)
        }
    });
    vm.runInContext(script, context);
    context.setContext({
        data: {
            entity: { getEntityName: () => "msdyn_agreement", getId: () => "agreement" },
            addOnLoad: callback => { onLoad = callback; },
            refresh: () => { formRefreshes++; }
        }
    }, { Integration: { canGenerateRenewal: () => true } });
    await settle();
    return {
        calls, opened, rows, quotes, nodes, timers, notifications,
        formRefreshes: () => formRefreshes,
        buttons: () => element("#acts").children,
        refresh: async () => { onLoad(); await settle(); },
        tick: async () => {
            const [id, fn] = timers.entries().next().value;
            timers.delete(id);
            fn();
            await settle();
        }
    };
}

test("Agreement renewal buttons open its actual Deal, CID and labelled quote versions, not other contracts or the source quote", async () => {
    const h = await agreementStory({
        opportunities: [
            cid, deal,
            { ...cid, opportunityid: "unrelated-cid", _lam_existingagreement_value: "other-agreement" },
            { ...cid, opportunityid: "not-a-renewal", description: "Created from Account 360" }
        ],
        quotes: [
            quote, { ...quote, quoteid: "renewal-v1", lam_quoteversionid: "different_v1", lam_isprimary: false },
            { ...quote, quoteid: "source-quote", _opportunityid_value: "old-cid" },
            { ...quote, quoteid: "unrelated-quote", _opportunityid_value: "unrelated-cid" }
        ]
    });
    const buttons = h.buttons().filter(button => button.label.startsWith("Renewal "));
    assert.deepEqual(Array.from(buttons, button => button.label), [
        "Renewal Deal different-deal", "Renewal CID different-cid",
        "Renewal Quote different_v2 (Primary)", "Renewal Quote different_v1"
    ]);
    buttons.forEach(button => button.fn());
    assert.deepEqual(h.opened, [
        { entity: "opportunity", id: "renewal-deal" }, { entity: "opportunity", id: "renewal-cid" },
        { entity: "quote", id: "renewal-v2" }, { entity: "quote", id: "renewal-v1" }
    ]);
    assert.ok(h.buttons().some(button => button.label === "Customer"));
    assert.ok(h.buttons().some(button => button.label === "Generate renewal"));
    assert.match(h.calls.find(call => call.entity === "quote").query, /\$orderby=lam_isprimary desc,createdon desc/);
});

test("Agreement form refresh adds newly generated renewal links without creating records or showing dead buttons beforehand", async () => {
    const h = await agreementStory();
    assert.equal(h.buttons().filter(button => button.label.startsWith("Renewal ")).length, 0);
    assert.equal(h.calls.some(call => call.entity === "quote"), false);
    h.rows.push(cid, deal);
    h.quotes.push(quote);
    await h.refresh();
    assert.equal(h.buttons().filter(button => button.label.startsWith("Renewal ")).length, 3);
    h.buttons().find(button => button.label === "Renewal Quote different_v2 (Primary)").fn();
    assert.deepEqual(h.opened, [{ entity: "quote", id: "renewal-v2" }]);
});

for (const [fail, message] of [["renewals", "Renewal opportunities unavailable"], ["quotes", "Renewal quotes unavailable"]]) {
    test(`Agreement explicitly reports ${fail} lookup failures instead of pretending there are no renewals`, async () => {
        const h = await agreementStory({ opportunities: [cid, deal], quotes: [quote], fail });
        assert.match(h.nodes["#hero"].innerHTML, new RegExp(message));
        assert.equal(h.buttons().length, 0);
    });
}

for (const contract of ["345345", "456800"]) {
    test(`Agreement ${contract} adds late renewal buttons automatically without refreshing the form or story body`, async () => {
        const h = await agreementStory({ contract });
        const body = h.nodes["#body"].innerHTML;
        h.rows.push(cid, deal);
        await h.tick();
        assert.equal(h.buttons().filter(button => button.label.startsWith("Renewal ")).length, 2);
        h.quotes.push(quote);
        await h.tick();
        assert.equal(h.buttons().filter(button => button.label.startsWith("Renewal ")).length, 3);
        assert.equal(h.formRefreshes(), 0);
        assert.equal(h.nodes["#body"].innerHTML, body);
        h.buttons().find(button => button.label === "Renewal Quote different_v2 (Primary)").fn();
        assert.deepEqual(h.opened, [{ entity: "quote", id: "renewal-v2" }]);
        h.rows.length = 0;
        h.quotes.length = 0;
        await h.tick();
        assert.equal(h.buttons().filter(button => button.label.startsWith("Renewal ")).length, 0);
    });
}

test("Automatic renewal lookup failures notify the presenter instead of silently stopping", async () => {
    const options = {};
    const h = await agreementStory(options);
    options.fail = "renewals";
    await h.tick();
    assert.deepEqual(h.notifications, ["Could not update renewal links: Renewal opportunities unavailable"]);
    assert.equal(h.timers.size, 0);
});
