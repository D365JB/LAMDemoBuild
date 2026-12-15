const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..", "webresources", "lam_", "html");
const shared = fs.readFileSync(path.join(root, "lamdeal.js"), "utf8");
const dialog = [...fs.readFileSync(path.join(root, "dealdlg.html"), "utf8").matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(m => m[1]).find(s => s.trim());
const settle = async () => { for (let i = 0; i < 10; i++) { await new Promise(resolve => setImmediate(resolve)); } };
const esc = value => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll('"', "&quot;");

function harness(data = {}, readError = false) {
    const nodes = {}, timers = new Map(), posts = [], previews = [], selections = new Map();
    let timerId = 0, closed = 0, loads = 0;
    const node = id => nodes[id] ||= {
        value: "", style: {}, disabled: false, textContent: "", html: "", buttons: [],
        get innerHTML() { return this.html; },
        set innerHTML(html) {
            this.html = html;
            for (const m of html.matchAll(/<select[^>]*id="([^"]+)"[^>]*>([\s\S]*?)<\/select>/g)) {
                const options = [...m[2].matchAll(/<option value="([^"]*)"([^>]*)>/g)];
                node(m[1]).value = (options.find(o => o[2].includes("selected")) || options[0] || [null, ""])[1];
            }
            for (const m of html.matchAll(/<input[^>]*id="([^"]+)"[^>]*value="([^"]*)"/g)) { node(m[1]).value = m[2]; }
            for (const m of html.matchAll(/<div[^>]*id="([^"]+)"[^>]*>([\s\S]*?)<\/div>/g)) {
                node(m[1]).buttons = [...m[2].matchAll(/data-v="([^"]+)"/g)].map(b => ({ getAttribute: () => b[1] }));
            }
        },
        querySelectorAll: function () { return this.buttons; }
    };
    const txns = [
        { opportunityid: "fid56", lam_oppid: "23456", _lam_deal_value: "deal1" },
        { opportunityid: "fid57", lam_oppid: "23457", _lam_deal_value: "deal1" },
        { opportunityid: "fid58", lam_oppid: "23458", _lam_deal_value: "deal2" }
    ];
    const quote = { quoteid: "quote57", lam_quoteversionid: "400231_v1", totalamount: 9800000 };
    const slot = { lam_name: "CTL-610047", lam_slotstatus: 520000005, lam_requesteddate: "2027-10-30", lam_committedshipdate: "2027-10-24" };
    const deals = [
        { opportunityid: "deal1", lam_oppid: "70001", lam_opptype: 520000001, statecode: 0, lam_dealstatus: 520000002 },
        { opportunityid: "deal2", lam_oppid: "70012", lam_opptype: 520000001, statecode: 0, lam_dealstatus: 520000000 }
    ];
    const c = {
        account: { name: "Customer 1" }, txns, deals,
        bookings: [{ lam_bookingid: "booking780", lam_ponumber: "4500098780", _lam_quote_value: "quote57",
            lam_bookingstatus: 520000004, lam_sapsoid: "8509075" }],
        bookingOpp: () => txns[1],
        byId: Object.fromEntries([...txns, ...deals].map(t => [t.opportunityid, t])),
        byOid: Object.fromEntries([...txns, ...deals].map(t => [t.lam_oppid, t])),
        primary: id => id === "fid57" ? quote : { quoteid: id, lam_quoteversionid: "other_v1", totalamount: 100 },
        slotOf: () => slot, versions: id => [c.primary(id)]
    };
    const context = vm.createContext({
        document: { getElementById: node, addEventListener: () => {} },
        sessionStorage: { setItem: (k, v) => selections.set(k, v), getItem: k => selections.get(k) || null },
        console, setTimeout: (fn, delay) => { timers.set(++timerId, { fn, delay }); return timerId; },
        clearTimeout: id => timers.delete(id),
        LK: { data: () => ({ mode: "slot", account: "account", ...data }), esc, fv: (r, k) => r[k] ?? "",
            icon: () => "", money: v => "$" + v, closeDialog: () => closed++,
            get: async entity => {
                if (readError) { throw new Error("Dataverse unavailable"); }
                return entity === "product" ? [{ productnumber: "UPG-KGX-RF2", name: "RF kit", price: 420000 },
                    { productnumber: "UPG-KGX-LINER", name: "Liner", price: 60000 }] : [];
            }
        }
    });
    vm.runInContext(shared, context);
    const actualLoad = context.LD.load;
    context.LD.transactionSelection("account", "fid57");
    context.LD.load = async () => { loads++; if (readError) { throw new Error("Dataverse unavailable"); } return c; };
    context.LD.preview = async request => {
        previews.push(request);
        return request.action === "changeorder"
            ? { ok: true, po: request.po, quote: "400231_v3", newVersion: "400231_v4", hold: request.price,
                total: [10220000, 10220000 + request.amount], part: request.part, price: request.price }
            : { ok: true, quote: quote.lam_quoteversionid, newVersion: "400231_v2",
                total: [9800000, 10220000], part: "UPG-KGX-RF2", price: 420000 };
    };
    context.LD.post = async (...args) => {
        posts.push(args);
        if (args[1] === "S1BConfigChange") {
            quote.lam_quoteversionid = "400231_v2"; quote.totalamount = 10220000;
        }
        return { ok: true, lam_businessstate: "Completed", res: { document: "Customer copy - 400231_v2" } };
    };
    vm.runInContext(dialog, context);
    return { node, posts, previews, timers, c, slot, context, actualLoad, loads: () => loads, closed: () => closed,
        action: name => node("act").buttons.find(b => b.getAttribute() === name).onclick() };
}

test("change order requires an explicit price-impact choice and keeps the amount hidden until applicable", async () => {
    const h = harness({ mode: "change", booking: "booking780" });
    await settle();
    assert.equal(h.node("price").value, "");
    assert.equal(h.node("changepricefields").hidden, true);
    assert.equal(h.node("ok").disabled, true);
    assert.equal(h.previews.length, 0);
    h.node("ok").onclick(); await settle();
    assert.equal(h.posts.length, 0);
    h.node("price").value = "0"; h.node("price").onchange(); await settle();
    assert.match(h.node("prev").innerHTML, /No new notification/);
    assert.equal(h.node("ok").textContent, "Confirm no-price-impact change");
    h.node("ok").onclick(); await settle();
    assert.equal(h.posts[0][3].price, false);
    assert.equal(h.posts[0][3].amount, 0);
    assert.equal(h.posts[0][3].part, null);
});

test("60000 price change previews the customer notification and hold and submits that exact intent", async () => {
    const h = harness({ mode: "change", booking: "booking780" });
    await settle();
    h.node("price").value = "1"; h.node("price").onchange(); await settle();
    assert.equal(h.node("changepricefields").hidden, false);
    assert.equal(h.node("amt").value, "60000");
    assert.match(h.node("prev").innerHTML, /10,220,000[\s\S]*10,280,000/);
    assert.match(h.node("prev").innerHTML, /Held until customer PO change/);
    assert.match(h.node("prev").innerHTML, /Customer notification[\s\S]*Revised order confirmation/);
    assert.match(h.node("ok").textContent, /Confirm price change.*60,000/);
    h.node("ok").onclick(); await settle();
    assert.equal(h.posts.length, 1);
    assert.equal(h.posts[0][1], "S1BChangeOrder");
    assert.equal(h.posts[0][2].lam_booking[1], "booking780");
    assert.equal(h.posts[0][3].price, true);
    assert.equal(h.posts[0][3].part, "UPG-KGX-LINER");
    assert.equal(h.posts[0][3].amount, 60000);
});

test("editing a change-order amount immediately invalidates confirmation until a matching preview is ready", async () => {
    const h = harness({ mode: "change", booking: "booking780", price: true });
    await settle();
    assert.equal(h.node("ok").disabled, false);
    h.node("amt").value = "65000"; h.node("amt").oninput();
    assert.equal(h.node("ok").disabled, true);
    h.node("ok").onclick(); await settle();
    assert.equal(h.posts.length, 0);
    [...h.timers.values()].find(t => t.delay === 450).fn(); await settle();
    assert.match(h.node("ok").textContent, /65,000/);
    h.node("ok").onclick(); await settle();
    assert.equal(h.posts[0][3].amount, 65000);
    assert.equal(h.posts[0][3].baseQuote, "400231_v3");
});

test("zero amounts and mismatched change-order previews cannot silently become a default 60000 change", async () => {
    const h = harness({ mode: "change", booking: "booking780", price: true });
    await settle();
    h.node("amt").value = "0"; h.node("amt").onchange(); await settle();
    assert.equal(h.node("ok").disabled, true);
    assert.match(h.node("prev").innerHTML, /amount greater than zero/);
    h.context.LD.preview = async () => ({ ok: true, hold: false, total: [10220000, 10220000] });
    h.node("amt").value = "60000"; h.node("amt").onchange(); await settle();
    assert.equal(h.node("ok").disabled, true);
    assert.match(h.node("prev").innerHTML, /preview does not match/);
    assert.equal(h.posts.length, 0);
});

test("configuration keeps the remembered FID, fresh primary quote and dialog actions", async () => {
    const h = harness();
    await settle();
    assert.equal(h.node("fid").value, "fid57");
    h.action("config"); await settle();
    h.node("ok").onclick(); await settle();
    assert.equal(h.posts.length, 1);
    assert.equal(h.posts[0][2].lam_opportunity[1], "fid57");
    assert.equal(h.node("fid").value, "fid57");
    assert.match(h.node("prev").innerHTML, /400231_v2/);
    assert.ok(h.node("act").buttons.length);
    assert.equal(h.closed(), 0);
    h.node("ok").onclick(); await settle();
    assert.equal(h.posts.length, 1, "read-only check must not repeat the configuration");
    h.slot.lam_committedshipdate = "2027-11-13";
    [...h.timers.values()].find(t => t.delay === 5000).fn(); await settle();
    assert.match(h.node("prev").innerHTML, /Late: after the requested date/);
    assert.equal(h.posts.length, 1);
    assert.equal(h.node("fid").value, "fid57");
    assert.ok(h.loads() >= 3);
});

test("customer document remains visible while other quote actions stay available", async () => {
    const h = harness({ fid: "fid57" }); await settle();
    h.action("doc"); await settle();
    h.node("ok").onclick(); await settle();
    assert.match(h.node("result").innerHTML, /Customer copy - 400231_v2/);
    h.action("config"); await settle();
    assert.match(h.node("result").innerHTML, /Customer copy - 400231_v2/);
    assert.equal(h.node("ok").disabled, false);
    assert.equal(h.closed(), 0);
    assert.equal(h.posts.length, 1);
});

test("explicit FID takes precedence and deal context excludes transactions in other deals", async () => {
    const explicit = harness({ fid: "fid56" }); await settle();
    assert.equal(explicit.node("fid").value, "fid56");
    const scoped = harness({ deal: "70012" }); await settle();
    assert.equal(scoped.node("fid").value, "fid58");
    assert.doesNotMatch(scoped.node("pick").innerHTML, /value="fid57"/);
    scoped.c.txns = [];
    [...scoped.timers.values()].find(t => t.delay === 5000).fn(); await settle();
    assert.match(scoped.node("prev").innerHTML, /No transaction with a primary quote/);
    assert.equal(scoped.node("ok").disabled, true);
});

test("context read failures propagate instead of looking like empty account data", async () => {
    const h = harness({}, true); await settle();
    await assert.rejects(h.actualLoad("account"), /Dataverse unavailable/);
    assert.match(h.node("pick").innerHTML + h.node("prev").innerHTML, /Dataverse unavailable/);
    assert.equal(h.posts.length, 0);
});

test("adding a transaction remembers it and a subsequent move does not replace that quote context", async () => {
    const h = harness({ mode: "join", fid: "fid57", deal: "70001" }); await settle();
    h.context.LD.transactionSelection("account", "fid56");
    h.node("ok").onclick(); await settle();
    assert.equal(h.context.LD.transactionSelection("account"), "fid57");
    h.context.LK.data = () => ({ mode: "move", account: "account", fid: "fid58", deal: "70001" });
    vm.runInContext(dialog, h.context); await settle();
    h.node("ok").onclick(); await settle();
    assert.equal(h.context.LD.transactionSelection("account"), "fid57");
    h.context.LK.data = () => ({ mode: "slot", account: "account", deal: "70001" });
    vm.runInContext(dialog, h.context); await settle();
    assert.equal(h.node("fid").value, "fid57");
    assert.equal(h.posts.filter(p => p[1] === "S1BJoinDeal").length, 2);
});
