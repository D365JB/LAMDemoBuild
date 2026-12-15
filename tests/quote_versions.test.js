const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const script = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "scripts", "quote.js"), "utf8");
const settle = () => new Promise(resolve => setImmediate(resolve));

test("New Version retains required pricing context and terms on every successive revision, not approval results", async () => {
    const quotes = {
        original: { name: "Quote 400123_v6", lam_quoteversionid: "400123_v6", paymenttermscode: 2,
            lam_serviceconfig: JSON.stringify({ input: { paymentTerms: "Net 30", clauses: ["Agreed clause"] } }),
            _customerid_value: "customer", _opportunityid_value: "opportunity", _pricelevelid_value: "prices",
            _transactioncurrencyid_value: "currency", lam_quoteapproval: "Approved", lam_isprimary: true,
            lam_configstatus: 520000001 }
    };
    const lines = {
        original: [{ lineitemnumber: 1, quantity: 1, priceperunit: 100, lam_finalprice: 100,
            lam_overrideapprover: "Business development", lam_pricereason: "Competitive response",
            lam_pricemethod: 520000000, lam_targetprice: 95, lam_targetpricesource: "Approved prior sale",
            lam_pricerounds: "Round 1: $100", lam_creditamount: 0, lam_refurbished: false, lam_onsite: 520000000,
            lam_servicestart: "2027-04-01", lam_serviceend: "2027-12-31", lam_linecost: 60, lam_waterfall: '{"net":100}',
            _productid_value: "product", _uomid_value: "unit", _lam_lineopportunity_value: "split-opportunity" }]
    };
    const opened = [], navigation = [], errors = [];
    function project(row, query) {
        const fields = query.match(/\$select=([^&]+)/)[1].split(",");
        return Object.fromEntries(fields.filter(field => row[field] != null).map(field => [field, row[field]]));
    }
    const context = vm.createContext({
        window: {},
        Xrm: {
            WebApi: {
                retrieveRecord: async (entity, id, query) => project(quotes[id], query),
                retrieveMultipleRecords: async (entity, query) => ({
                    entities: entity === "quote" ? Object.values(quotes).map(row => project(row, query)) :
                        lines[query.match(/_quoteid_value eq ([^&]+)/)[1]].map(row => project(row, query))
                }),
                createRecord: async (entity, record) => {
                    const id = "version-" + Object.keys(quotes).length;
                    quotes[id] = { ...record };
                    for (const [navigation, field] of [["customerid_account", "_customerid_value"],
                        ["opportunityid", "_opportunityid_value"], ["pricelevelid", "_pricelevelid_value"],
                        ["transactioncurrencyid", "_transactioncurrencyid_value"]]) {
                        quotes[id][field] = record[navigation + "@odata.bind"].match(/\(([^)]+)\)/)[1];
                    }
                    lines[id] = record.quote_details.map(line => {
                        const row = { ...line };
                        for (const field of ["productid", "uomid", "lam_lineopportunity"]) {
                            row["_" + field + "_value"] = row[field + "@odata.bind"].match(/\(([^)]+)\)/)[1];
                        }
                        return row;
                    });
                    return { id };
                }
            },
            Navigation: {
                openForm: record => opened.push(record.entityId),
                navigateTo: record => { navigation.push(record); opened.push(record.entityId); }
            }
        }
    });
    vm.runInContext(script, context);
    for (const source of ["original", "version-1"]) {
        await context.Lam.Quote.newVersion({
            data: { entity: { getId: () => source }, save: async () => {} },
            ui: { setFormNotification: (...args) => errors.push(args) }
        }, source === "original" ? "lam_qtab_studio" : undefined);
        await settle();
        const created = quotes[opened.at(-1)], line = created.quote_details[0];
        assert.equal(line.lam_overrideapprover, "Business development");
        assert.equal(line.lam_pricereason, "Competitive response");
        assert.equal(line.lam_targetprice, 95);
        assert.equal(line.lam_pricerounds, "Round 1: $100");
        assert.equal(line.lam_creditamount, 0);
        assert.equal(line.lam_refurbished, false);
        assert.equal(line.lam_onsite, 520000000);
        assert.equal(line["lam_lineopportunity@odata.bind"], "/opportunities(split-opportunity)");
        assert.equal(created.paymenttermscode, 2);
        assert.equal(created.lam_serviceconfig, quotes.original.lam_serviceconfig);
        assert.equal(created["lam_priorquote@odata.bind"], "/quotes(" + source + ")");
        assert.equal(line.lam_servicestart, "2027-04-01");
        assert.equal(line.lam_serviceend, "2027-12-31");
        assert.equal(line.lam_linecost, 60);
        assert.equal(line.lam_waterfall, '{"net":100}');
        assert.equal(created.lam_isprimary, false);
        assert.equal(created.lam_configstatus, 520000000);
        assert.equal(created.lam_versiontype, 520000000);
        assert.equal(created.lam_quoteapproval, undefined);
    }
    assert.deepEqual(errors, []);
    assert.equal(quotes["version-2"].lam_quoteversionid, "400123_v8");
    assert.deepEqual(JSON.parse(JSON.stringify(navigation)), [{
        pageType: "entityrecord", entityName: "quote", entityId: "version-1", tabName: "lam_qtab_studio"
    }]);
    assert.equal(quotes.original.lam_isprimary, true);
    assert.equal(lines.original[0].lam_finalprice, 100);
});
