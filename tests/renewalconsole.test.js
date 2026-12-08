const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "gap_fix3_console.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("function renewal()"));
const account = "148dee26-88e7-f111-84ea-70a8a5b246f4";

async function consolePage(options = {}) {
    const nodes = {}, calls = [];
    const element = id => nodes[id] ||= { innerHTML: "", textContent: "" };
    const agreement = { msdyn_agreementid: "selected-agreement", lam_contractnumber: "456800",
        msdyn_enddate: "2027-12-31", lam_renewalwindowstart: "2027-09-02", lam_renewalleaddays: 120 };
    vm.runInNewContext(script, {
        document: { getElementById: element, addEventListener() {} },
        LK: {
            data: () => ({ tab: "renewal", contract: "456800", accountId: account }), param: () => "",
            X: () => ({ Utility: { getGlobalContext: () => ({ getClientUrl: () => "https://forge-lam.crm.dynamics.com" }) } }),
            esc: String, fv: (row, field) => row[field] || ""
        },
        fetch: async url => {
            calls.push(url);
            let data;
            if (url.includes("/accounts(")) { data = { name: "Customer 1" }; }
            else if (url.includes("/msdyn_agreements?")) { data = [agreement]; }
            else if (url.includes("/opportunities?")) { data = options.noRenewal ? [] : [{ opportunityid: "actual-renewal-cid" }]; }
            else if (url.includes("/quotes?")) {
                data = options.noQuote ? [] : [{ quoteid: "actual-primary-quote", lam_quoteversionid: "different_v3",
                    _opportunityid_value: "actual-renewal-cid", _lam_priorquote_value: "source-quote" }];
            } else if (url.includes("/quotes(source-quote)")) { data = { quoteid: "source-quote", lam_quoteversionid: "earlier_v2" }; }
            else if (url.includes("/lam_integrationlogs?")) {
                data = [{ lam_request: JSON.stringify({ asOf: "2027-10-01", coterm: "2028-12-31" }) }];
            } else if (url.includes("/quotedetails?")) { data = []; }
            else { throw new Error("Unexpected request: " + url); }
            return { ok: true, json: async () => Array.isArray(data) ? { value: data } : data };
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    return { calls, output: element("out").innerHTML };
}

test("Renewal console follows the selected agreement's actual primary quote, earlier quote and completed sweep", async () => {
    const h = await consolePage();
    assert.match(h.output, /different_v3/);
    assert.match(h.output, /earlier_v2/);
    assert.match(h.output, /inside window/);
    assert.match(h.calls.find(url => url.includes("/opportunities?")), /_lam_existingagreement_value eq selected-agreement/);
    assert.match(h.calls.find(url => url.includes("/quotes?")), /_opportunityid_value eq actual-renewal-cid.*lam_isprimary desc,createdon desc/);
    assert.match(h.calls.find(url => url.includes("/lam_integrationlogs?")), /lam_logstatus eq 520000004 and _lam_agreement_value eq selected-agreement and _lam_opportunity_value eq actual-renewal-cid/);
    assert.doesNotMatch(h.calls.join("\n"), /400314_v1/);
});

for (const missing of ["noRenewal", "noQuote"]) {
    test(`Renewal console reports ${missing} without falling back to another scene's quote`, async () => {
        const h = await consolePage({ [missing]: true });
        assert.match(h.output, /No renewal.*agreement 456800/);
        assert.doesNotMatch(h.output, /different_v3/);
        assert.equal(h.calls.some(url => url.includes("/quotedetails?")), false);
    });
}
