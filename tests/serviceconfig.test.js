const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "serviceconfig.html"), "utf8");
const script = /<script>([\s\S]*?)<\/script>/.exec(html)[1];
const settle = () => new Promise(resolve => setImmediate(resolve));

async function configurator(previous = {}, product = "SVC-FLEET-MATCH") {
    const nodes = {}, requests = [], options = {};
    let closed = false;
    function element(id) {
        return nodes[id] ||= {
            value: "", checked: false, disabled: false, innerHTML: "", textContent: "", style: {},
            reportValidity() {
                const value = Number(this.value);
                return String(this.value).trim() !== "" && Number.isFinite(value) && value > 0 &&
                    (id !== "kitqty" || Number.isInteger(value));
            }
        };
    }
    for (const match of html.matchAll(/<(?:input|fieldset)\b([^>]*\bid="([^"]+)"[^>]*)>/g)) {
        const node = element(match[2]), attrs = match[1];
        node.value = /value="([^"]*)"/.exec(attrs)?.[1] || "";
        node.checked = /\bchecked\b/.test(attrs);
        node.disabled = /\bdisabled\b/.test(attrs);
    }
    element("product").value = product;
    element("ei").value = "standard";
    element("terms").value = "Net 30";
    function fleetOptions() {
        for (const match of element("options").innerHTML.matchAll(/<input[^>]*value="([^"]+)"([^>]*)>/g)) {
            options[match[1]] ||= { value: match[1], checked: /\bchecked\b/.test(match[2]), disabled: false };
        }
        return Object.values(options);
    }
    const xrm = { WebApi: {
        retrieveRecord: async () => ({
            name: "Quote 400311_v2", lam_serviceconfig: Object.keys(previous).length ? JSON.stringify({ input: previous }) : null,
            opportunityid: { lam_serviceproduct: { productnumber: product, name: "Offering" } }
        }),
        retrieveMultipleRecords: async entity => ({
            entities: entity === "product" ? [
                { productnumber: "SVC-FLEET-MATCH", name: "Fleet Matching", price: 20000 },
                { productnumber: "SVC-F-ETCHRATE", name: "Etch rate", price: 1500 },
                { productnumber: "SVC-F-UPTIME", name: "Uptime", price: 2500 }
            ] : []
        }),
        createRecord: async (entity, body) => { requests.push({ entity, body }); return { id: "log-1" }; }
    } };
    vm.runInNewContext(script, {
        location: { search: "?data=quote-id" },
        window: { Xrm: xrm, parent: { document: { querySelector: () => null } }, close: () => { closed = true; } },
        document: {
            getElementById: element,
            querySelector: () => fleetOptions().find(option => option.value === "SVC-F-UPTIME"),
            querySelectorAll: selector => selector.startsWith("#options") ?
                fleetOptions().filter(option => !selector.includes(":checked") || option.checked) : []
        }
    });
    await settle();
    return {
        element, requests, options,
        closed: () => closed,
        select(id, checked) { element(id).checked = checked; element(id).onchange(); },
        async submit() { element("go").onclick(); await settle(); },
        payload: () => JSON.parse(requests.at(-1).body.lam_request)
    };
}

test("labor and kits are opt-in and submit the slide quantities and prices to the current quote", async () => {
    const page = await configurator();
    assert.equal(page.element("laborfields").disabled, true);
    assert.equal(page.element("kitfields").disabled, true);
    page.select("addlabor", true);
    page.select("addkit", true);
    assert.equal(page.element("laborfields").disabled, false);
    assert.equal(page.element("kitfields").disabled, false);
    await page.submit();
    const request = page.requests[0], payload = page.payload();
    assert.equal(request.entity, "lam_integrationlog");
    assert.equal(request.body.lam_operation, "Configure");
    assert.equal(request.body["lam_quote@odata.bind"], "/quotes(quote-id)");
    assert.deepEqual(
        [payload.addLabor, payload.laborHours, payload.laborRate, payload.addKit, payload.kitQty, payload.kitPrice],
        [true, 120, 185, true, 4, 6500]
    );
    assert.equal(3967200 + payload.laborHours * payload.laborRate + payload.kitQty * payload.kitPrice, 4015400);
    assert.deepEqual(payload.options, ["SVC-F-ETCHRATE", "SVC-F-UPTIME"]);
    assert.equal(page.closed(), true);
});

test("reopening restores additional-line choices and amounts; deselecting removes them from the request", async () => {
    const page = await configurator({ addLabor: true, laborHours: 60, laborRate: 200, addKit: true, kitQty: 2, kitPrice: 6000 });
    assert.equal(page.element("addlabor").checked, true);
    assert.equal(page.element("laborfields").disabled, false);
    assert.equal(page.element("kitfields").disabled, false);
    await page.submit();
    assert.equal(page.payload().laborHours, 60);
    assert.equal(page.payload().laborRate, 200);
    assert.equal(page.payload().kitQty, 2);
    assert.equal(page.payload().kitPrice, 6000);
    page.select("addlabor", false);
    page.select("addkit", false);
    await page.submit();
    assert.equal(page.payload().addLabor, false);
    assert.equal(page.payload().addKit, false);
    assert.ok(!("laborHours" in page.payload()));
    assert.ok(!("kitQty" in page.payload()));
});

test("invalid selected extras block queuing and display an error", async () => {
    for (const [id, value] of [["laborhours", ""], ["laborrate", "0"], ["kitprice", "-1"], ["kitqty", "1.5"]]) {
        const page = await configurator();
        page.select("addlabor", true);
        page.select("addkit", true);
        page.element(id).value = value;
        await page.submit();
        assert.equal(page.requests.length, 0, id);
        assert.match(page.element("err").textContent, /positive/);
        assert.equal(page.closed(), false);
    }
});

test("omitting extras preserves the existing three-line configuration and bundle-rule validation", async () => {
    const page = await configurator();
    await page.submit();
    assert.equal(page.payload().addLabor, false);
    assert.equal(page.payload().addKit, false);
    assert.ok(!("laborRate" in page.payload()));
    page.element("ei").value = "none";
    page.element("ei").onchange();
    assert.equal(page.element("go").disabled, true);
    assert.match(page.element("rulelist").innerHTML, /Inconsistent/);
});

test("results-based and spares modes do not submit Fleet Matching extras", async () => {
    for (const product of ["SVC-COC-OPT", "SVC-SPARES-FCST"]) {
        const page = await configurator({}, product);
        assert.equal(page.element("fleet").style.display, "none");
        await page.submit();
        assert.equal(page.requests[0].body.lam_operation, product === "SVC-COC-OPT" ? "CostModel" : "SparesForecast");
        assert.ok(!("addLabor" in page.payload()));
        assert.ok(!("addKit" in page.payload()));
    }
});
