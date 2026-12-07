const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "presenter.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("var ACTS ="));

test("Scene 2.3a opens the PO Intake Board without looking up the opportunity", async () => {
    const elements = {}, pages = [], queries = [], notifications = [];
    const window = {};
    vm.runInNewContext(script, {
        window,
        location: { hostname: "forge-lam.crm.dynamics.com", origin: "https://forge-lam.crm.dynamics.com" },
        sessionStorage: { getItem: () => null, setItem() {} },
        document: { querySelectorAll: () => [], addEventListener() {} },
        LK: {
            $: selector => elements[selector] ||= { innerHTML: "", textContent: "" },
            get: async (entity, query) => { queries.push({ entity, query }); return []; },
            esc: String, icon: () => "", fv: (row, field) => row[field],
            page: name => pages.push(name), toast: message => notifications.push(message)
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    queries.length = 0;

    assert.equal(window.lamShow("2.3a"), true);
    await new Promise(resolve => setImmediate(resolve));

    assert.deepEqual(pages, ["pointake"]);
    assert.deepEqual(queries, []);
    assert.deepEqual(notifications, []);
    assert.match(elements["#scenes"].innerHTML, /PO Intake Board \u2192 PO 4500098775/);
});
