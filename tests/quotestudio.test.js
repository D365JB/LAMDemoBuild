const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const dir = path.join(__dirname, "..", "webresources", "lam_", "html");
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

async function studio(current, quotes, opportunity = { name: "Tool opportunity" }, agreement = null, options = {}) {
    const elements = {}, cards = [], opened = [], queries = [], related = [], actionButtons = [], notifications = [];
    const navigation = [], forecastButtons = [], lineCards = [], requests = [];
    const element = selector => elements[selector] ||= {
        innerHTML: "", textContent: "", style: {}, scrollIntoView() {},
        querySelectorAll: child => {
            if (selector === "#forecastRecords" && child === "[data-forecast]") {
                forecastButtons.length = 0;
                for (const match of element(selector).innerHTML.matchAll(/data-forecast="([^"]+)"/g)) {
                    forecastButtons.push({ getAttribute: () => match[1] });
                }
                return forecastButtons;
            }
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
                if (selector === "[data-l]") {
                    lineCards.length = 0;
                    for (const match of element("#lines").innerHTML.matchAll(/data-l="([^"]+)"/g)) {
                        lineCards.push({ getAttribute: () => match[1], classList: { add() {} } });
                    }
                    return lineCards;
                }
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
                WebApi: { retrieveRecord: async (entity, id, query) => {
                    if (entity === "quote") { return current; }
                    if (entity === "msdyn_agreement") {
                        assert.equal(id, current._lam_agreement_value);
                        return agreement;
                    }
                    if (!opportunity) { return null; }
                    const selected = query.split("?$select=")[1].split("&")[0].split(",");
                    return Object.fromEntries(Object.entries(opportunity).filter(([key]) => selected.includes(key.split("@")[0])));
                } },
                Navigation: { navigateTo: async (page, settings) => {
                    navigation.push({ page, settings });
                    if (options.navigationError) { throw new Error(options.navigationError); }
                } }
            }),
            get: async (entity, query) => {
                if (entity === "quotedetail") { return options.lines || []; }
                if (entity === "lam_sparesforecastline") {
                    requests.push({ entity, query });
                    if (options.forecastError) { throw new Error(options.forecastError); }
                    const scope = /_lam_quote_value eq ([^& ]+)/.exec(query);
                    return (options.forecasts || []).filter(row => !scope || row._lam_quote_value === scope[1]);
                }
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
    return { head: element("#head").innerHTML, cards, opened, queries, related, elements, context, actionButtons, notifications,
        navigation, forecastButtons, lineCards, requests };
}

const sparesLine = {
    quotedetailid: "actual-service-line", quantity: 1, priceperunit: 100, extendedamount: 100,
    productid: { productnumber: "SVC-SPARES-FCST", name: "Spares forecast contract" }
};

test("spares navigation shows only this quote's persisted forecast records and opens related forms without leaving Studio", async () => {
    const current = { ...quote("quote-current", "different_v3", "cid-current", 100), _customerid_value: "customer-current" };
    const page = await studio(current, [current], undefined, null, {
        lines: [sparesLine], forecasts: [
            { lam_sparesforecastlineid: "forecast-current", _lam_quote_value: current.quoteid, lam_name: "Current part",
                lam_historyqty: 833, lam_forecastqty: 1000, lam_contractprice: 2000, lam_unitcost: 1150, lam_onsiteconsignment: true },
            { lam_sparesforecastlineid: "forecast-other", _lam_quote_value: "another-version", lam_name: "Other version part" }
        ]
    });
    assert.match(page.head, /Spares forecast lines/);
    assert.match(page.elements["#notes"].innerHTML, /Service agreement not created yet/);
    await page.elements["#forecasts"].onclick();
    assert.match(page.elements["#forecastRecords"].innerHTML, /Current part/);
    assert.doesNotMatch(page.elements["#forecastRecords"].innerHTML, /Other version part/);
    assert.match(page.elements["#forecastRecords"].innerHTML, /833.*1000.*2000.*1150/);
    assert.equal(page.forecastButtons.length, 1);
    await page.forecastButtons[0].onclick();
    assert.equal(page.navigation[0].page.entityName, "lam_sparesforecastline");
    assert.equal(page.navigation[0].page.entityId, "forecast-current");
    assert.equal(page.navigation[0].settings.target, 2);
    assert.match(page.elements["#lines"].innerHTML, /Contract price terms/);
    await page.lineCards[0].onclick({ target: { closest: selector => selector === "[data-terms]" } });
    assert.equal(page.navigation[1].page.entityName, "quotedetail");
    assert.equal(page.navigation[1].page.entityId, sparesLine.quotedetailid);
    assert.equal(page.navigation[1].page.tabName, "lam_qltab");
    assert.equal(page.navigation[1].settings.target, 2);
    assert.deepEqual(page.opened, []);
});

test("empty or failed forecast reads give actionable feedback rather than invented forecast rows", async () => {
    const current = quote("quote-current", "different_v3", "cid-current", 100);
    for (const error of [null, "Forecast access denied"]) {
        const page = await studio(current, [current], undefined, null, { lines: [sparesLine], forecastError: error });
        await page.elements["#forecasts"].onclick();
        assert.match(page.elements["#forecastRecords"].innerHTML, error ? /Forecast access denied/ : /Configure service &gt; Build forecast/);
        assert.equal(page.elements["#forecasts"].disabled, false);
        assert.equal(page.forecastButtons.length, 0);
        if (error) { assert.deepEqual(page.notifications, [error]); }
    }
});

test("Studio opens the console for the actual customer and CID, and reports missing context or navigation errors", async () => {
    const current = { ...quote("quote-current", "different_v3", "cid-current", 100), _customerid_value: "customer-current" };
    const page = await studio(current, [current], undefined, null, { lines: [sparesLine] });
    await page.elements["#serviceConsole"].onclick();
    assert.equal(page.navigation[0].page.webresourceName, "lam_/html/gap_fix3_console.html");
    assert.deepEqual(JSON.parse(page.navigation[0].page.data), {
        accountId: "customer-current", opportunityId: "cid-current", tab: "cids", contract: ""
    });
    assert.equal(page.navigation[0].settings.target, 2);
    for (const [changes, error] of [[{ _customerid_value: null }, null], [{}, "Console unavailable"]]) {
        const failed = await studio({ ...current, ...changes }, [current], undefined, null, { lines: [sparesLine], navigationError: error });
        await failed.elements["#serviceConsole"].onclick();
        assert.match(failed.notifications[0], error ? /Console unavailable/ : /needs a customer account and CID/);
        if (error) { assert.equal(failed.elements["#serviceConsole"].disabled, false); }
        else { assert.equal(failed.navigation.length, 0); }
    }
});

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

test("Installed Tool opens the asset linked through the quote's opportunity without leaving Studio", async () => {
    for (const [asset, label] of [["asset-21345", "21345 - Kiyo GX"], ["asset-other", "Other installed tool"]]) {
        const current = quote("quote-current", "upgrade_v2", "upgrade-opportunity", 420000);
        const result = await studio(current, [current], {
            name: "Upgrade opportunity", _lam_installedasset_value: asset,
            "_lam_installedasset_value@OData.Community.Display.V1.FormattedValue": label
        });
        assert.ok(result.head.includes("Installed Tool: " + label));
        await result.elements["#installedtool"].onclick();
        assert.equal(result.navigation.length, 1);
        assert.equal(result.navigation[0].page.pageType, "entityrecord");
        assert.equal(result.navigation[0].page.entityName, "msdyn_customerasset");
        assert.equal(result.navigation[0].page.entityId, asset);
        assert.equal(result.navigation[0].settings.target, 2);
        assert.deepEqual(result.opened, []);
    }
});

test("quotes without an installed asset or opportunity do not show an Installed Tool button", async () => {
    for (const opportunity of [null, { name: "New tool opportunity", _lam_installedasset_value: null }]) {
        const current = quote("quote-current", "new-tool_v1", opportunity ? "new-tool-opportunity" : null, 10000000);
        const result = await studio(current, [current], opportunity);
        assert.doesNotMatch(result.head, /Installed Tool|id="installedtool"/);
    }
});

test("Installed Tool navigation failures are reported", async () => {
    const current = quote("quote-current", "upgrade_v1", "upgrade-opportunity", 600000);
    const result = await studio(current, [current], {
        name: "Upgrade opportunity", _lam_installedasset_value: "installed-asset"
    }, null, { navigationError: "Asset access denied" });
    await result.elements["#installedtool"].onclick();
    assert.deepEqual(result.notifications, ["Asset access denied"]);
    assert.equal(result.navigation[0].page.entityId, "installed-asset");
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

test("Scene 1.2a splits quote removal from dedicated recommended services", () => {
    const gap = fs.readFileSync(path.join(dir, "gap_s1a.html"), "utf8");
    const solutionGap = fs.readFileSync(path.join(dir, "..", "..", "..", "solution", "LamSales", "WebResources", "lam_", "html", "gap_s1a.html"), "utf8");
    const quote = fs.readFileSync(path.join(dir, "..", "scripts", "quote.js"), "utf8");
    const opp = fs.readFileSync(path.join(dir, "..", "scripts", "opportunity.js"), "utf8");
    assert.match(gap, /function vRecommended\(\)/);
    assert.match(gap, /lam_oppid eq '90008'/);
    assert.match(gap, /FID 23477/);
    assert.match(gap, /Quote 400160_v1/);
    assert.match(gap, /Reclassify to Tools and Services/);
    assert.match(gap, /Add recommended services/);
    assert.match(gap, /s\.strategic\.lam_opportunitytype !== REC_TYPE\.ToolsAndServices/);
    assert.match(gap, /lam_transactiontype: REC_TYPE\.Services/);
    assert.match(gap, /lam_opportunitytype: REC_TYPE\.Services, lam_stage: 520000000/);
    assert.match(gap, /"lam_parentopportunity@odata\.bind": "\/opportunities\("/);
    assert.match(gap, /"lam_coveredtoolopp@odata\.bind": "\/opportunities\("/);
    assert.match(gap, /description: "Tool uptime >90% \/ 12 months"/);
    assert.match(gap, /lineitemnumber: 2, quantity: 1, ispriceoverridden: true, priceperunit: REC_PRICE/);
    assert.match(gap, /lam_listprice: REC_PRICE, lam_offeredprice: REC_PRICE, lam_finalprice: REC_PRICE/);
    assert.match(gap, /"lam_lineopportunity@odata\.bind": "\/opportunities\("/);
    assert.doesNotMatch(gap, /var addRecommended|add-rec-services|id="reclassify"/);
    const sourceFlow = gap.match(/var REC_TYPE[\s\S]*?\nfunction vOneQuote/)[0];
    const solutionFlow = solutionGap.match(/var REC_TYPE[\s\S]*?\nfunction vOneQuote/)[0];
    assert.equal(solutionFlow, sourceFlow);
    const lineUpsert = sourceFlow.match(/var body = \{\n      lineitemnumber:[\s\S]*?\n    \};/)[0];
    assert.doesNotMatch(lineUpsert, /lam_coveredtoolopp@odata\.bind/);
    assert.match(quote, /openRecommendedServices/);
    assert.match(opp, /oppid === "90008"/);
});

function recommendedServicesHarness(existing = false, options = {}) {
    const gap = fs.readFileSync(path.join(dir, "gap_s1a.html"), "utf8");
    const flow = gap.match(/var REC_TYPE[\s\S]*?\nfunction vOneQuote/)[0].replace(/\nfunction vOneQuote$/, "");
        const writes = [], action = { innerHTML: "" };
        const service = { opportunityid: "23459-guid", lam_oppid: "23459", estimatedvalue: 450000, _lam_coveredtoolopp_value: "23477-guid" };
        const state = {
            strategic: { opportunityid: "90008-guid", lam_opportunitytype: 520000002, _parentaccountid_value: "account-guid", estimatedvalue: 450000 },
            tool: { opportunityid: "23477-guid", name: "FID 23477", _lam_parentopportunity_value: "90008-guid" },
            toolLine: { quotedetailid: "tool-line-guid", _lam_lineopportunity_value: "23477-guid" },
            service: existing ? service : null,
            quote: { quoteid: "400160-guid", lam_quoteversionid: "400160_v1", _opportunityid_value: "23477-guid" },
            line: existing ? { quotedetailid: "line-guid", quantity: 1, priceperunit: 30000 } : null,
            account: { paymenttermscode: options.missingTerms ? null : 1 },
            children: [{ opportunityid: "23477-guid", estimatedvalue: 11800000 }],
            logs: []
        };
        if (existing) { state.children.push(service); }
        function merge(target, body) {
            Object.assign(target, body);
            for (const [key, value] of Object.entries(body)) {
                if (key.endsWith("@odata.bind")) { target[`_${key.split("@")[0]}_value`] = value.match(/\((.+)\)/)[1]; }
            }
        }
        const api = {
            retrieveMultipleRecords: async entity => ({
                entities: entity === "opportunity" && state.service ? [state.service]
                    : entity === "quotedetail" && state.line ? [state.line] : []
            }),
            createRecord: async (entity, body) => {
                writes.push({ method: "create", entity, body });
                if (entity === "opportunity") {
                    state.service = { opportunityid: "23459-guid" };
                    merge(state.service, body);
                    state.children.push(state.service);
                } else if (entity === "quotedetail") {
                    if (options.lineFailure) { throw new Error("Quote line write denied"); }
                    state.line = { quotedetailid: "line-guid" };
                    merge(state.line, body);
                } else if (entity === "lam_integrationlog") {
                    state.logs.unshift({ lam_integrationlogid: "check-guid", ...body });
                    return { id: "check-guid" };
                }
                return { id: entity === "opportunity" ? "23459-guid" : "line-guid" };
            },
            updateRecord: async (entity, id, body) => {
                if (entity === "quotedetail" && options.lineFailure) { throw new Error("Quote line write denied"); }
                writes.push({ method: "update", entity, id, body });
                merge(entity === "quotedetail" ? state.line : id === "90008-guid" ? state.strategic : state.service, body);
            },
            retrieveRecord: async () => ({ lam_opportunitytype: 520000002 })
        };
        const context = {
            Promise, document: { getElementById: () => action },
            LK: {
                toast() {}, runPane() {}, buttons: (el, buttons) => { el.buttons = buttons; }, fv: () => "", money: String,
                get: async entity => entity === "product"
                    ? [{ productid: "product-guid", _defaultuomid_value: "uom-guid" }] : state.children
            },
            OTYPE: {}, E: String, lnk: (_entity, _id, text) => text, out() {}, head() {}, fail(error) { throw error; },
            W: () => api
        };
        vm.runInNewContext(flow, context);
        context.recommendedState = async () => state;
        context.vRecommended = () => {};
        return { context, writes, state };
}

test("recommended services creates or repairs consistent prices, coverage, revenue and a real terms-check request", async () => {
    for (const existing of [false, true]) {
        const { context, writes, state } = recommendedServicesHarness(existing);
        await context.addRecommendedServices();
        const cid = writes.find(write => write.entity === "opportunity");
        const line = writes.find(write => write.entity === "quotedetail");
        assert.equal(cid.method, existing ? "update" : "create");
        assert.equal(cid.body.lam_oppid, "23459");
        assert.equal(cid.body.lam_opptype, 520000002);
        assert.equal(cid.body.lam_transactiontype, 520000001);
        assert.equal(cid.body.lam_opportunitytype, 520000001);
        assert.equal(cid.body.lam_stage, 520000000);
        assert.equal(cid.body["lam_parentopportunity@odata.bind"], "/opportunities(90008-guid)");
        assert.equal(cid.body["customerid_account@odata.bind"], "/accounts(account-guid)");
        assert.equal(cid.body["lam_coveredtoolopp@odata.bind"], "/opportunities(23477-guid)");
        assert.equal(line.method, existing ? "update" : "create");
        assert.equal(line.body.lineitemnumber, 2);
        assert.equal(line.body.quantity, 1);
        assert.equal(cid.body.estimatedvalue, 450000);
        assert.equal(line.body.priceperunit, cid.body.estimatedvalue);
        assert.equal(line.body.lam_listprice, cid.body.estimatedvalue);
        assert.equal(line.body.lam_offeredprice, cid.body.estimatedvalue);
        assert.equal(line.body.lam_finalprice, cid.body.estimatedvalue);
        assert.equal(line.body.description, "Tool uptime >90% / 12 months");
        assert.equal(line.body["quoteid@odata.bind"], "/quotes(400160-guid)");
        assert.equal(line.body["lam_lineopportunity@odata.bind"], "/opportunities(23459-guid)");
        assert.equal(line.body["lam_coveredtoolopp@odata.bind"], undefined);
        assert.equal(line.body["lam_coveredquoteline@odata.bind"], "/quotedetails(tool-line-guid)");
        assert.equal(state.strategic.estimatedvalue, 12250000);
        assert.equal(context.recommendedReady(state), true);
        const log = writes.find(write => write.entity === "lam_integrationlog");
        assert.equal(log.body.lam_operation, "TermsCheck");
        assert.equal(log.body.lam_logstatus, 520000000);
        assert.equal(log.body.lam_response, undefined);
        assert.equal(log.body["lam_quote@odata.bind"], "/quotes(400160-guid)");
        assert.equal(log.body["lam_opportunity@odata.bind"], "/opportunities(23459-guid)");
        const request = JSON.parse(log.body.lam_request);
        assert.equal(request.value, 450000);
        assert.equal(request.paymentTerms, "Net 30");
        assert.equal(request.serviceLines[0].lineId, "line-guid");
        assert.equal(request.serviceLines[0].coveredQuoteLine, "tool-line-guid");
        assert.equal(writes.some(write => write.id === "23477-guid" || write.id === "tool-line-guid" || write.entity === "quote"), false);
    }
});

test("recommended-services reruns reuse matching pending and completed checks without duplicating records", async () => {
    const { context, state, writes } = recommendedServicesHarness();
    await context.addRecommendedServices();
    await context.addRecommendedServices();
    state.logs[0].lam_logstatus = 520000004;
    await context.addRecommendedServices();
    assert.equal(writes.filter(write => write.method === "create" && write.entity === "opportunity").length, 1);
    assert.equal(writes.filter(write => write.method === "create" && write.entity === "quotedetail").length, 1);
    assert.equal(writes.filter(write => write.entity === "lam_integrationlog").length, 1);
    assert.equal(state.strategic.estimatedvalue, 12250000);
    state.line.lam_finalprice = 30000;
    assert.equal(context.recommendedReady(state), false);
    assert.equal(context.recommendedTermsLog(state), null);
});

test("recommended services reports incomplete writes and missing terms instead of sending a success-shaped check", async () => {
    for (const options of [{ lineFailure: true }, { missingTerms: true }]) {
        const { context, writes } = recommendedServicesHarness(true, options);
        await assert.rejects(context.addRecommendedServices(), options.lineFailure ? /write denied/ : /payment terms/);
        assert.equal(writes.some(write => write.entity === "lam_integrationlog"), false);
        assert.equal(writes.some(write => write.id === "90008-guid"), false);
    }
});

test("adding recommended services stays on Opportunity 90008, separate from quote-line management", () => {
    const quoteStudio = fs.readFileSync(path.join(dir, "quotestudio.html"), "utf8");
    const oppOverview = fs.readFileSync(path.join(dir, "oppoverview.html"), "utf8");
    assert.doesNotMatch(quoteStudio, /Add recommended services/);
    assert.match(oppOverview, /lam_oppid === "90008"/);
    assert.match(oppOverview, /Add recommended services/);
    assert.match(oppOverview, /Add recommended services", ""/);
});

test("400161 restores Tools and Services with the current quote context, not the opportunity recommendation flow", async () => {
    for (const version of ["400161_v1", "400160_v1"]) {
        const current = quote("current-quote", version, "tool-opportunity", 20000000);
        const result = await studio(current, [current]);
        const navigation = [];
        const commands = { window: {}, Xrm: { Navigation: { navigateTo: (page, settings) => navigation.push({ page, settings }) } } };
        vm.runInNewContext(fs.readFileSync(path.join(dir, "..", "scripts", "quote.js"), "utf8"), commands);
        result.context.fc = {
            ui: { getFormType: () => 2 },
            data: { entity: { getId: () => "{current-quote}" } },
            getAttribute: name => ({ getValue: () => name === "lam_quoteversionid" ? version : null })
        };
        result.context.Lam = { Integration: {}, Quote: commands.Lam.Quote };
        result.context.actions(current, false);
        await new Promise(resolve => setImmediate(resolve));
        if (version === "400161_v1") {
            assert.match(result.elements["#acts"].innerHTML, /Tools and Services/);
            result.actionButtons[0].onclick();
            assert.equal(navigation.length, 1);
            assert.equal(navigation[0].page.webresourceName, "lam_/html/gap_s1a.html");
            assert.deepEqual(JSON.parse(navigation[0].page.data), { view: "onequote", id: current.quoteid });
        } else {
            assert.doesNotMatch(result.elements["#acts"].innerHTML, /Tools and Services/);
            assert.equal(navigation.length, 0);
        }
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

function serviceCommands(current) {
    const context = {
        window: {},
        Xrm: { WebApi: { retrieveMultipleRecords: async () => ({ entities: [] }) } }
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "scripts", "integration.js"), "utf8"), context);
    const commands = context.Lam.Integration;
    const fc = commands.recordContext(current.quoteid, {
        ...current,
        lam_agreement: current._lam_agreement_value ? [{ id: current._lam_agreement_value }] : null
    });
    return { commands, fc };
}

test("equipment revisions start from the primary and remain submittable on later saved draft versions", async () => {
    for (const version of [5, 12]) {
        const current = { ...quote("current", "400123_v" + version, "tool", 100), lam_isprimary: true, lam_configstatus: 520000001 };
        const result = await studio(current, [current], {}, null, {
            lines: [{ quotedetailid: "price-line", quantity: 1, lam_finalprice: 100 }]
        });
        const { commands, fc } = serviceCommands(current), calls = [];
        result.context.fc = fc;
        result.context.Lam = {
            Integration: { canSubmitRevision: commands.canSubmitRevision, submitRevision: () => calls.push("submit") },
            Quote: { newVersion: (form, tab) => { assert.equal(form, fc); calls.push(tab || "default"); } }
        };
        result.context.actions(current, false);
        await new Promise(resolve => setImmediate(resolve));
        assert.match(result.elements["#acts"].innerHTML, /class="lk-btn primary" data-i="0"> Start revision/);
        assert.doesNotMatch(result.elements["#acts"].innerHTML, /Submit revision/);
        result.actionButtons[0].onclick();
        assert.deepEqual(calls, ["lam_qtab_studio"]);
        assert.match(result.elements["#acts"].innerHTML, /New version/);

        const draft = { ...current, lam_isprimary: false, totalamount: 110 };
        const draftContext = serviceCommands(draft).fc;
        result.context.fc = draftContext;
        result.context.actions(draft, false);
        await new Promise(resolve => setImmediate(resolve));
        assert.doesNotMatch(result.elements["#acts"].innerHTML, /Start revision/);
        assert.match(result.elements["#acts"].innerHTML, /Submit revision/);
        result.actionButtons[0].onclick();
        assert.deepEqual(calls, ["lam_qtab_studio", "submit"]);
        assert.equal(current.totalamount, 100);
        assert.equal(current.lam_isprimary, true);
    }
});

test("renewal-sweep quotes expose service acceptance using the real shared commands", async () => {
    const current = {
        ...quote("renewal", "400315_v1", "cid", 5849516.40),
        description: "Created from renewal sweep of contract 456800 (2027-10-01): 4 tools co-termed to 2028-12-31.",
        lam_serviceconfig: JSON.stringify({ input: { product: "SVC-FLEET-MATCH", renewalOf: "456800" } }),
        lam_quoterelease: 520000002
    };
    const { commands, fc } = serviceCommands(current);
    assert.equal(await commands.canConfigureService(fc), true);
    assert.equal(commands.canAcceptService(fc), true);
    assert.equal(commands.canGenerateProposal(fc), true);
    const result = await studio(current, [current]);
    result.context.fc = fc;
    result.context.Lam = { Integration: commands, Quote: {} };
    result.context.render(current, [current], [], null, null);
    await new Promise(resolve => setImmediate(resolve));
    assert.match(result.elements["#head"].innerHTML, /Service quote/);
    assert.match(result.elements["#acts"].innerHTML, /Customer accepted/);
    assert.doesNotMatch(result.elements["#acts"].innerHTML, /Validate configuration|Release to customer/);
});

test("accepted renewal stays in the service workflow and permits assembly retry only until its agreement exists", async () => {
    for (const agreement of [null, "new-agreement"]) {
        const current = {
            ...quote("renewal", "400315_v1", "cid", 5849516.40),
            description: "Created from renewal sweep of contract 456800",
            lam_serviceconfig: JSON.stringify({ input: { product: "SVC-FLEET-MATCH" } }),
            lam_versiontype: 520000002, lam_quoterelease: 520000002, _lam_agreement_value: agreement
        };
        const { commands, fc } = serviceCommands(current);
        assert.equal(await commands.canConfigureService(fc), false);
        assert.equal(commands.canAcceptService(fc), !agreement);
        const result = await studio(current, [current], undefined, { lam_contractnumber: "new-agreement" });
        result.context.fc = fc;
        result.context.Lam = { Integration: commands, Quote: {} };
        result.context.render(current, [current], [], null, null);
        await new Promise(resolve => setImmediate(resolve));
        assert.match(result.elements["#acts"].innerHTML, /Contract Desk/);
        assert.doesNotMatch(result.elements["#acts"].innerHTML, /Validate configuration|Configure service/);
        assert.equal(result.elements["#acts"].innerHTML.includes("Customer accepted"), !agreement);
    }
});

test("service classification preserves Account 360 quotes and excludes equipment and unsaved quotes", async () => {
    for (const [attrs, formType, configure, accept] of [
        [{ description: "Created from Account 360: Fleet Matching" }, 2, true, false],
        [{ description: "Created from Account 360: Fleet Matching", lam_serviceconfig: "{}" }, 2, true, true],
        [{ description: "Equipment renewal", lam_configuration: "{}" }, 2, false, false],
        [{ description: "Created from renewal sweep", lam_serviceconfig: "{}" }, 1, false, false]
    ]) {
        const { commands, fc } = serviceCommands({ quoteid: "quote", ...attrs });
        fc.ui.getFormType = () => formType;
        assert.equal(await commands.canConfigureService(fc), configure);
        assert.equal(commands.canAcceptService(fc), accept);
    }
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
