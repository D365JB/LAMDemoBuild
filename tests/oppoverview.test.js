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
    const elements = {}, requests = [], navigations = [], writes = [], delayed = [];
    let bookingButtons = [];
    function element(selector) {
        const el = { children: [], ids: [], querySelectorAll: () => [], scrollIntoView() {} };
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
                if (entity !== "lam_booking") { return []; }
                if (options.failBookings) { throw new Error("Booking lookup unavailable"); }
                const filter = /_lam_opportunity_value eq ([^& ]+)/.exec(query);
                return bookings.filter(row => !filter || row._lam_opportunity_value === filter[1]);
            },
            buttons: (el, list) => { el.children = list.map(button => ({ textContent: button.label, onclick: button.fn })); },
            open: (entity, id) => navigations.push({ entity, id })
        }
    });
    vm.runInContext(kit, context);
    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return {
        elements, requests, navigations, writes, delayed,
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
