const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..", "webresources", "lam_", "html");
const kit = fs.readFileSync(path.join(root, "s2kit.js"), "utf8");
const html = fs.readFileSync(path.join(root, "asset_evaluation.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("S2.mount("));

async function evaluation(opportunity) {
    const navigations = [], buttons = [];
    const body = {
        contents: "",
        set innerHTML(value) {
            this.contents = value;
            buttons.length = 0;
            for (const match of value.matchAll(/<button[^>]*data-e="([^"]+)" data-id="([^"]+)"[^>]*>([\s\S]*?)<\/button>/g)) {
                buttons.push({ label: match[3], getAttribute: name => name === "data-e" ? match[1] : match[2] });
            }
        },
        get innerHTML() { return this.contents; },
        querySelectorAll: selector => selector.includes("button[data-e]") ? buttons : []
    };
    const context = vm.createContext({
        document: { body: { getAttribute: () => "false" }, getElementById: () => null },
        setTimeout() {},
        LK: {
            X: () => ({
                WebApi: { retrieveRecord: async () => ({ msdyn_customerassetid: "asset-1", msdyn_name: "Evaluation tool" }) }
            }),
            recordId: () => "asset-1", $: selector => selector === "#body" ? body : null,
            esc: value => String(value == null ? "" : value), icon: () => "", day: String, tone: () => "",
            fv: (record, field) => record[field] || "",
            get: async entity => entity === "opportunity" && opportunity ? [opportunity] : [],
            open: (entity, id) => navigations.push({ entity, id })
        }
    });
    vm.runInContext(kit, context);
    vm.runInContext(script, context);
    await new Promise(resolve => setImmediate(resolve));
    return { body, buttons, navigations };
}

test("evaluation header opens its own opportunity even after the decline branch", async () => {
    for (const id of ["23466", "23464"]) {
        const page = await evaluation({
            opportunityid: "opportunity-" + id, lam_oppid: id, name: "Evaluation " + id,
            msdyn_forecastcategory: "Lost", lam_shippingapproval: 520000000
        });
        const button = page.buttons.find(item => item.label.includes("Open Opportunity " + id));
        assert.ok(button, "The opportunity button remains available when actions are hidden");
        button.onclick();
        assert.deepEqual(page.navigations, [{ entity: "opportunity", id: "opportunity-" + id }]);
    }
});

test("a tool without a linked evaluation has no dead opportunity button", async () => {
    const page = await evaluation(null);
    assert.match(page.body.innerHTML, /No evaluation opportunity references this tool/);
    assert.equal(page.buttons.length, 0);
});
