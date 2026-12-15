const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..", "webresources", "lam_", "html");
const html = fs.readFileSync(path.join(root, "gap_zzz_fix1_evidence.html"), "utf8");

async function evidence({ missing = false, tab = "proposal" } = {}) {
    const nodes = {}, reads = [];
    const opportunities = [
        { opportunityid: "root", name: "90001 - Fab 1", lam_oppid: "90001", lam_opptype: 520000000 },
        { opportunityid: "tool", name: "FID 23456", _lam_parentopportunity_value: "root" },
        { opportunityid: "service", name: "CID 12345", _lam_parentopportunity_value: "root", lam_transactiontype: 520000001 },
        { opportunityid: "other-parent", name: "90008 - Fab 2" },
        { opportunityid: "tool-b", name: "FID 23477", _lam_parentopportunity_value: "other-parent" },
        { opportunityid: "deal", name: "Deal 70001", lam_opptype: 520000001, lam_dealstatus: 520000002,
            lam_proposalid: "PR-7001", lam_proposalround: 2,
            lam_proposalquotes: "Quote 400123_v3; Quote 400124_v2; Quote 400160_v1", lam_approveddealvalue: 30000000 }
    ];
    const quotes = [
        { quoteid: "tool-quote", lam_quoteversionid: "400123_v3", _opportunityid_value: "tool" },
        { quoteid: "service-quote", lam_quoteversionid: "400124_v2", _opportunityid_value: "service" },
        { quoteid: "tool-b-quote", lam_quoteversionid: "400160_v1", _opportunityid_value: "tool-b" },
        { quoteid: "newer-tool", lam_quoteversionid: "400123_v4", _opportunityid_value: "tool" }
    ].map(quote => ({ ...quote, _transactioncurrencyid_value: "usd", statecode: 0 }));
    const api = {
        retrieveMultipleRecords: async (entity, query) => {
            reads.push({ entity, query });
            let rows = [];
            if (entity === "opportunity") {
                if (query.includes("contains(lam_proposalquotes,")) {
                    rows = opportunities.filter(row => row.opportunityid === "deal");
                } else if (query.includes("_lam_parentopportunity_value eq")) {
                    rows = opportunities.filter(row => row._lam_parentopportunity_value &&
                        query.includes("_lam_parentopportunity_value eq " + row._lam_parentopportunity_value + " "));
                } else {
                    rows = opportunities.filter(row => query.includes("opportunityid eq " + row.opportunityid));
                }
            } else if (entity === "quote") {
                rows = quotes.filter(row => query.includes("lam_quoteversionid eq")
                    ? query.includes("lam_quoteversionid eq '" + row.lam_quoteversionid + "'")
                    : query.includes("_opportunityid_value eq " + row._opportunityid_value));
                if (missing && query.includes("lam_quoteversionid eq")) {
                    rows = rows.filter(row => row.quoteid !== "tool-b-quote");
                }
            } else if (entity === "quotedetail") {
                const quote = quotes.find(row => query.includes("_quoteid_value eq " + row.quoteid + "&"));
                rows = [{ quotedetailid: quote.quoteid + "-line", lineitemnumber: 1, quantity: 1,
                    priceperunit: quote.quoteid === "service-quote" ? 45000 : 11800000,
                    _lam_lineopportunity_value: quote._opportunityid_value,
                    productdescription: quote.quoteid === "service-quote" ? "Recommended service" : quote.lam_quoteversionid,
                    lam_coveredtool: quote.quoteid === "service-quote" ? "23456" : null }];
            } else if (entity === "lam_integrationlog") {
                rows = [{ lam_name: "Icertis TermsCheck", lam_operation: "TermsCheck", lam_logstatus: 520000004,
                    lam_businessstate: "Terms validated for the selected service quote", lam_response: "{}" }];
            }
            return { entities: rows };
        }
    };
    const element = id => nodes[id] ||= { innerHTML: "", textContent: "" };
    const context = vm.createContext({
        window: { Xrm: { WebApi: api } },
        location: { search: "?data=" + encodeURIComponent(JSON.stringify({ id: "root", tab })) },
        document: {
            readyState: "loading", addEventListener() {},
            getElementById: element, querySelector: selector => element(selector.replace(/^#/, ""))
        }
    });
    for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
        const src = /\bsrc="([^"]+)"/.exec(match[1]);
        vm.runInContext(src ? fs.readFileSync(path.join(root, src[1].split("?")[0]), "utf8") : match[2], context);
    }
    await new Promise(resolve => setImmediate(resolve));
    return { nodes, reads };
}

test("the shipped Evidence page loads its real dependencies and renders every saved proposal quote, including the other pursuit", async () => {
    const solution = path.join(__dirname, "..", "solution", "LamSales");
    const packaged = path.join(solution, "WebResources", "lam_", "html");
    for (const name of ["gap_zzz_fix1_evidence.html", "proposal_evidence.js"]) {
        assert.deepEqual(fs.readFileSync(path.join(packaged, name)), fs.readFileSync(path.join(root, name)),
            "Solution imports must keep the same Evidence dependencies: " + name);
    }
    assert.match(fs.readFileSync(path.join(packaged, "proposal_evidence.js.data.xml"), "utf8"),
        /<Name>lam_\/html\/proposal_evidence\.js<\/Name>/);
    assert.match(fs.readFileSync(path.join(solution, "Other", "Solution.xml"), "utf8"),
        /<RootComponent type="61" schemaName="lam_\/html\/proposal_evidence\.js"/);
    const { nodes, reads } = await evidence();
    assert.equal(nodes.ttl.textContent, "Deal 70001");
    for (const value of ["PR-7001", "400123_v3", "400124_v2", "400160_v1", "FID 23477", "90008 - Fab 2", "45,000"]) {
        assert.ok(nodes.out.innerHTML.includes(value), value);
    }
    assert.doesNotMatch(nodes.out.innerHTML, /LPR is not defined|400123_v4|Loading saved proposal/);
    assert.ok(reads.some(read => read.query.includes("lam_quoteversionid eq '400160_v1'")));
});

test("a missing saved quote produces an explicit error instead of a partial proposal", async () => {
    const { nodes } = await evidence({ missing: true });
    assert.match(nodes.out.innerHTML, /400160_v1 is missing, inaccessible or ambiguous/);
    assert.match(nodes.out.innerHTML, /No partial proposal is shown/);
    assert.doesNotMatch(nodes.out.innerHTML, /Proposal total:/);
});

test("the services Evidence tab also loads the extracted helper and keeps actual service prices and Icertis evidence", async () => {
    const { nodes } = await evidence({ tab: "contract" });
    assert.match(nodes.out.innerHTML, /Recommended service/);
    assert.match(nodes.out.innerHTML, /45,000/);
    assert.match(nodes.out.innerHTML, /Terms validated for the selected service quote/);
    assert.doesNotMatch(nodes.out.innerHTML, /LPR is not defined|No quoted services found|400160_v1/);
});
