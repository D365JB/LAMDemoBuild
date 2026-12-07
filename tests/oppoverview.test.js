const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "oppoverview.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("function render("));

async function overview(opportunity) {
    const elements = {}, requests = [], navigations = [];
    for (const id of ["hero", "stats", "desk", "kids"]) { elements["#" + id] = { innerHTML: "" }; }
    Object.defineProperty(elements["#hero"], "innerHTML", {
        get() { return this.contents || ""; },
        set(value) {
            this.contents = value;
            elements["#installedtool"] = value.includes('id="installedtool"') ? {} : null;
        }
    });
    vm.runInNewContext(script, {
        document: { querySelectorAll: () => [] },
        LK: {
            X: () => ({
                WebApi: {
                    retrieveRecord: async (entity, id, query) => {
                        requests.push({ entity, id, query });
                        return opportunity;
                    }
                }
            }),
            recordId: () => "opportunity-1", $: selector => elements[selector] || null,
            fv: (record, field) => record[field + "@OData.Community.Display.V1.FormattedValue"] || record[field] || "",
            esc: value => String(value == null ? "" : value).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"),
            icon: () => "", tone: () => "", money: String, get: async () => [],
            open: (entity, id) => navigations.push({ entity, id })
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    return { elements, requests, navigations };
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
    assert.equal(card.elements["#installedtool"], null);
    assert.deepEqual(card.navigations, []);
});
