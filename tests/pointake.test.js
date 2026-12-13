const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "pointake.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)].map(match => match[1]).find(source => source.includes("function visible("));
const tick = () => new Promise(resolve => setImmediate(resolve));

async function board(records) {
    const elements = {}, writes = [], updates = [], timers = [], reads = [];
    for (const id of ["board", "kpis", "matches", "posearch", "runall", "runlbl", "grid", "scrim", "sub", "stamp"]) {
        elements["#" + id] = { innerHTML: "", textContent: "", value: "" };
    }
    const channels = ["", "520000000", "520000001", "520000002"].map(value => ({
        getAttribute: () => value, classList: { toggle() {} }
    }));
    const xrm = { WebApi: {
        createRecord: async (entity, body) => { writes.push({ entity, body }); return { id: "log" }; },
        updateRecord: async (entity, id, body) => { updates.push({ entity, id, body }); }
    } };
    vm.runInNewContext(script, {
        LK: {
            X: () => xrm, $: selector => elements[selector], data: () => ({}), icon: () => "", money: String, ago: () => "now",
            esc: value => String(value == null ? "" : value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"),
            get: async (entity, query) => { reads.push({ entity, query }); return records; }, toast() {}
        },
        document: { hidden: false, querySelectorAll: selector => selector === "#seg button" ? channels : [], addEventListener() {} },
        setTimeout: fn => { timers.push(fn); return timers.length; }, clearTimeout() {}
    });
    await tick();
    return {
        elements, reads, writes, updates,
        search: value => { elements["#posearch"].value = value; elements["#posearch"].oninput(); },
        channel: index => channels[index].onclick(),
        refresh: async () => { timers[timers.length - 1](); await tick(); }
    };
}

function bookings() {
    return [
        { lam_bookingid: "email", lam_ponumber: "4500098778", lam_bookingstatus: 520000000, lam_intakechannel: 520000000 },
        { lam_bookingid: "portal", lam_ponumber: "4500012778", lam_bookingstatus: 520000003, lam_intakechannel: 520000001 },
        { lam_bookingid: "edi", lam_ponumber: "4500099001", lam_bookingstatus: 520000000, lam_intakechannel: 520000002 },
        { lam_bookingid: "extracted", lam_poextract: '{"po":"4500099779"}', lam_bookingstatus: 520000002, lam_intakechannel: 520000000 },
        { lam_bookingid: "named", lam_name: "PO 4500099880", lam_bookingstatus: 520000005, lam_intakechannel: 520000000 }
    ];
}

test("PO search finds three-digit suffixes, full numbers and existing display-number fallbacks", async () => {
    const view = await board(bookings());
    view.search(" 778 ");
    assert.match(view.elements["#board"].innerHTML, /data-id="email"/);
    assert.match(view.elements["#board"].innerHTML, /data-id="portal"/);
    assert.doesNotMatch(view.elements["#board"].innerHTML, /data-id="edi"/);
    assert.equal(view.elements["#matches"].textContent, "2 matching POs");
    for (const [query, id] of [["4500099001", "edi"], ["001", "edi"], ["779", "extracted"], ["880", "named"]]) {
        view.search(query);
        assert.deepEqual([...view.elements["#board"].innerHTML.matchAll(/data-id="([^"]+)"/g)].map(match => match[1]), [id]);
    }
    assert.equal(view.reads.length, 1);
    assert.deepEqual(view.writes, []);
});

test("search combines with channel filters and survives live refresh; clear restores the channel view", async () => {
    const records = bookings(), view = await board(records);
    view.search("778");
    view.channel(2);
    assert.equal(view.elements["#matches"].textContent, "1 matching PO");
    assert.doesNotMatch(view.elements["#board"].innerHTML, /data-id="email"/);
    assert.equal(view.elements["#runall"].disabled, true);
    await view.refresh();
    assert.equal(view.elements["#matches"].textContent, "1 matching PO");
    assert.equal(view.elements["#posearch"].value, "778");
    view.search("999999");
    assert.equal(view.elements["#matches"].textContent, "No POs match");
    assert.doesNotMatch(view.elements["#board"].innerHTML, /data-id=/);
    view.search("");
    assert.match(view.elements["#board"].innerHTML, /data-id="portal"/);
    view.channel(0);
    assert.equal([...view.elements["#board"].innerHTML.matchAll(/data-id=/g)].length, 5);
    assert.deepEqual(view.writes, []);
});

test("KPIs and bulk intake target only Received POs matching the search", async () => {
    const view = await board(bookings());
    view.search("778");
    assert.equal(view.elements["#runlbl"].textContent, "Run intake agent on 1 new");
    assert.match(view.elements["#kpis"].innerHTML, /New purchase orders<\/div><div class="v">1/);
    view.elements["#runall"].onclick();
    await tick();
    assert.equal(view.writes.length, 1);
    assert.equal(view.writes[0].entity, "lam_integrationlog");
    assert.equal(view.writes[0].body["lam_booking@odata.bind"], "/lam_bookings(email)");
    assert.deepEqual(view.updates.map(update => [update.entity, update.id, update.body.lam_bookingstatus]),
        [["lam_booking", "email", 520000001]]);
});
