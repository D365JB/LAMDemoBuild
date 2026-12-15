const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname, "..", "webresources", "lam_", "html");

async function evidence({ missing = false, tab = "proposal", dialog = false, missingHelper = false, cleanFirstKind = false, failProposalUpdate = false, oneQuote = false, intercept } = {}) {
    const html = fs.readFileSync(path.join(root, dialog ? "gap_s1a.html" : "gap_zzz_fix1_evidence.html"), "utf8");
    const nodes = {}, reads = [], writes = [], notifications = [];
    const opportunities = [
        { opportunityid: "root", name: "90001 - Fab 1", lam_oppid: "90001", lam_opptype: 520000000 },
        { opportunityid: "tool", name: "FID 23456", _lam_parentopportunity_value: "root" },
        { opportunityid: "service", name: "CID 12345", _lam_parentopportunity_value: "root", lam_transactiontype: 520000001 },
        { opportunityid: "other-parent", name: "90008 - Fab 2" },
        { opportunityid: "tool-b", name: "FID 23477", lam_oppid: "23477", estimatedvalue: 11800000,
            _parentaccountid_value: "account", _lam_parentopportunity_value: "other-parent" },
        { opportunityid: "deal", name: "Deal 70001", lam_opptype: 520000001, lam_dealstatus: 520000002,
            lam_proposalid: "PR-7001", lam_proposalround: 2,
            lam_proposalquotes: "Quote 400123_v3; Quote 400124_v2; Quote 400160_v1", lam_approveddealvalue: 30000000 }
    ];
    const quotes = [
        { quoteid: "tool-quote", lam_quoteversionid: "400123_v3", _opportunityid_value: "tool" },
        { quoteid: "service-quote", lam_quoteversionid: "400124_v2", _opportunityid_value: "service" },
        { quoteid: "tool-b-quote", lam_quoteversionid: "400160_v1", _opportunityid_value: "tool-b" },
        { quoteid: "newer-tool", lam_quoteversionid: "400123_v4", _opportunityid_value: "tool" }
    ].filter(quote => !cleanFirstKind || quote.quoteid !== "tool-b-quote")
        .map(quote => ({ ...quote, _pricelevelid_value: "prices", _transactioncurrencyid_value: "usd", statecode: 0 }));
    if (cleanFirstKind) {
        opportunities.find(row => row.opportunityid === "deal").lam_proposalquotes = "Quote 400123_v3; Quote 400124_v2";
    }
    const lines = quotes.map(quote => ({ quotedetailid: quote.quoteid + "-line", _quoteid_value: quote.quoteid,
        lineitemnumber: 1, quantity: 1, priceperunit: quote.quoteid === "service-quote" ? 45000 : 11800000,
        _lam_lineopportunity_value: quote._opportunityid_value,
        productdescription: quote.quoteid === "service-quote" ? "Recommended service" : quote.lam_quoteversionid,
        lam_coveredtool: quote.quoteid === "service-quote" ? "23456" : null }));
    const incidents = [];
    const logs = [{ lam_integrationlogid: "service-log", _lam_quote_value: "service-quote",
        lam_name: "Icertis TermsCheck", lam_operation: "TermsCheck", lam_logstatus: 520000004,
        lam_businessstate: "Terms validated for the selected service quote", lam_request: '{"quote":"400124_v2"}', lam_response: '{"standard":true}' }];
    if (oneQuote) {
        quotes.push({ quoteid: "combined-quote", name: "Quote 400161_v1", lam_quoteversionid: "400161_v1",
            _opportunityid_value: "tool", paymenttermscode: 1 });
        lines.push({ quotedetailid: "combined-tool", _quoteid_value: "combined-quote", lineitemnumber: 1, quantity: 1,
            priceperunit: 10000000, _lam_lineopportunity_value: "tool" });
        for (const [number, price] of [[2, 10000000], [3, 30000]]) lines.push({
            quotedetailid: "combined-service-" + number, _quoteid_value: "combined-quote", lineitemnumber: number,
            quantity: 1, priceperunit: price, _lam_lineopportunity_value: "service",
            _lam_coveredquoteline_value: "combined-tool", lam_coveredtool: "FID 23456"
        });
    }
    const records = { opportunity: opportunities, quote: quotes, quotedetail: lines, incident: incidents, lam_integrationlog: logs, annotation: [] };
    const applyBody = (row, body) => {
        Object.assign(row, body);
        for (const [field, value] of Object.entries(body)) {
            if (field.endsWith("@odata.bind")) row["_" + field.replace("@odata.bind", "") + "_value"] = /\(([^)]+)\)/.exec(value)?.[1];
        }
    };
    const api = {
        retrieveMultipleRecords: async (entity, query) => {
            reads.push({ entity, query });
            if (intercept) await intercept(entity, query);
            let rows = [];
            if (entity === "opportunity") {
                if (query.includes("contains(lam_proposalquotes,") || query.includes("lam_proposalid eq 'PR-7001'")) {
                    rows = opportunities.filter(row => row.opportunityid === "deal");
                } else if (query.includes("lam_oppid eq")) {
                    rows = opportunities.filter(row => query.includes("lam_oppid eq '" + row.lam_oppid + "'"));
                } else if (query.includes("_lam_parentopportunity_value eq")) {
                    rows = opportunities.filter(row => row._lam_parentopportunity_value &&
                        query.includes("_lam_parentopportunity_value eq " + row._lam_parentopportunity_value + " "));
                } else {
                    const ids = [...query.matchAll(/\bopportunityid eq ([^ &()]+)/g)].map(match => match[1]);
                    rows = opportunities.filter(row => ids.includes(row.opportunityid));
                }
            } else if (entity === "quote") {
                const id = /\bquoteid eq ([^ &]+)/.exec(query)?.[1];
                rows = quotes.filter(row => id ? row.quoteid === id : query.includes("startswith(lam_quoteversionid,'400123_v')")
                    ? row.lam_quoteversionid.startsWith("400123_v") : query.includes("lam_quoteversionid eq")
                    ? query.includes("lam_quoteversionid eq '" + row.lam_quoteversionid + "'")
                    : query.includes("_opportunityid_value eq " + row._opportunityid_value));
                if (missing && query.includes("lam_quoteversionid eq")) {
                    rows = rows.filter(row => row.quoteid !== "tool-b-quote");
                }
            } else if (entity === "quotedetail") {
                const id = /_quoteid_value eq ([^ &]+)/.exec(query)?.[1];
                rows = lines.filter(line => line._quoteid_value === id);
            } else if (entity === "incident") {
                rows = incidents.filter(row => !query.includes("lam_approvalstatus eq 520000000") || row.lam_approvalstatus === 520000000);
                if (query.includes("_lam_quotedetail_value eq null")) rows = rows.filter(row => !row._lam_quotedetail_value);
            } else if (entity === "environmentvariabledefinition") {
                rows = [{ defaultvalue: "Override" }];
            } else if (entity === "product") {
                rows = [{ productid: "config", _defaultuomid_value: "unit" }];
            } else if (entity === "lam_integrationlog") {
                const id = /_lam_quote_value eq ([^ &]+)/.exec(query)?.[1];
                rows = logs.filter(log => log._lam_quote_value === id);
            }
            return { entities: rows };
        },
        createRecord: async (entity, body) => {
            writes.push({ entity, body, method: "create" });
            const id = "created-" + entity + "-" + records[entity].length, row = { [entity + "id"]: id };
            applyBody(row, body);
            records[entity].push(row);
            return { id };
        },
        deleteRecord: async (entity, id) => {
            writes.push({ entity, id, method: "delete" });
            const index = records[entity].findIndex(row => row[entity + "id"] === id);
            assert.ok(index >= 0);
            records[entity].splice(index, 1);
        },
        updateRecord: async (entity, id, body) => {
            writes.push({ entity, id, body, method: "update" });
            if (entity === "opportunity" && id === "deal" && failProposalUpdate) {
                failProposalUpdate = false;
                throw new Error("Proposal write denied");
            }
            const row = records[entity].find(row => row[entity + "id"] === id);
            assert.ok(row, entity + " " + id + " exists");
            applyBody(row, body);
        }
    };
    const makeElement = () => ({
        textContent: "", children: [], value: "",
        get innerHTML() { return this.html || ""; },
        set innerHTML(value) { this.html = value; this.children = []; },
        appendChild(child) { this.children.push(child); }
    });
    const element = id => nodes[id] ||= makeElement();
    const context = vm.createContext({
        window: { Xrm: { WebApi: api }, scrollTo() {} }, setTimeout() {},
        location: { search: "?data=" + encodeURIComponent(JSON.stringify({
            id: dialog && oneQuote ? "combined-quote" : cleanFirstKind ? "tool-b" : "root", tab,
            view: oneQuote ? "onequote" : cleanFirstKind ? "toolb" : "proposal"
        })) },
        document: {
            readyState: "loading", addEventListener() {},
            createElement: makeElement, body: { appendChild: child => notifications.push(child.textContent) },
            getElementById: element, querySelector: selector => element(selector.replace(/^#/, ""))
        }
    });
    for (const match of html.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/gi)) {
        const src = /\bsrc="([^"]+)"/.exec(match[1]);
        if (missingHelper && src?.[1].startsWith("proposal_evidence.js")) continue;
        vm.runInContext(src ? fs.readFileSync(path.join(root, src[1].split("?")[0]), "utf8") : match[2], context);
    }
    await new Promise(resolve => setImmediate(resolve));
    return { nodes, reads, writes, records, notifications, element, go: context.go, oneQuoteTerms: context.oneQuoteTerms, click: async (id, label) => {
        const button = element(id).children.find(button => button.innerHTML.includes(label));
        assert.ok(button, id + " contains " + label);
        await button.onclick();
        await new Promise(resolve => setImmediate(resolve));
    } };
}

test("the shipped Evidence page loads its real dependencies and renders every saved proposal quote, including the other pursuit", async () => {
    const solution = path.join(__dirname, "..", "solution", "LamSales");
    const packaged = path.join(solution, "WebResources", "lam_", "html");
    for (const name of ["gap_zzz_fix1_evidence.html", "gap_s1a.html", "proposal_evidence.js"]) {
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
    assert.match(nodes.out.innerHTML, /Request.*400124_v2.*Response.*standard/s);
    assert.doesNotMatch(nodes.out.innerHTML, /LPR is not defined|No quoted services found|400160_v1/);
});

test("a late forecast response cannot repaint the selected service evidence, including a return to the same tab", async () => {
    let release;
    const waiting = new Promise(resolve => { release = resolve; });
    const h = await evidence({ tab: "rollup", intercept: (entity, query) =>
        entity === "opportunity" && query.includes("lam_bookedvalue,msdyn_forecastcategory") ? waiting : undefined });
    h.go("contract");
    await new Promise(resolve => setImmediate(resolve));
    const expected = h.nodes.out.innerHTML;
    assert.match(expected, /Icertis calls linked to/);
    release();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(h.nodes.out.innerHTML, expected);
    h.go("proposal"); h.go("contract");
    await new Promise(resolve => setImmediate(resolve));
    assert.match(h.nodes.out.innerHTML, /Icertis calls linked to/);
    assert.doesNotMatch(h.nodes.out.innerHTML, /Children of 90001|Proposal total:/);
    assert.equal(h.writes.length, 0, "Evidence remains read-only");
});

test("the combined service view never borrows the separate service quote's Icertis call", async () => {
    const h = await evidence({ tab: "contract", oneQuote: true });
    assert.match(h.nodes.out.innerHTML, /Icertis calls linked to 400161_v1/);
    assert.match(h.nodes.out.innerHTML, /No Icertis call is logged for this quote/);
    assert.doesNotMatch(h.nodes.out.innerHTML, /Terms validated for the selected service quote/);
    h.records.lam_integrationlog.push({ _lam_quote_value: "combined-quote", lam_name: "Combined quote terms check",
        lam_request: '{"quote":"400161_v1","value":10030000}', lam_response: '{"final":{"standard":true,"checkId":"OWN-CHECK"}}' });
    h.go("contract");
    await new Promise(resolve => setImmediate(resolve));
    assert.match(h.nodes.out.innerHTML, /OWN-CHECK/);
    assert.doesNotMatch(h.nodes.out.innerHTML, /Terms validated for the selected service quote/);
    assert.equal(h.writes.length, 0);
});

test("an old service-request failure cannot replace a newly selected proposal", async () => {
    let reject;
    const waiting = new Promise((resolve, fail) => { reject = fail; });
    const h = await evidence({ tab: "contract", intercept: entity => entity === "lam_integrationlog" ? waiting : undefined });
    h.go("proposal");
    await new Promise(resolve => setImmediate(resolve));
    const expected = h.nodes.out.innerHTML;
    assert.match(expected, /PR-7001/);
    reject(new Error("Late service query failure"));
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(h.nodes.out.innerHTML, expected);
});

test("the combined-quote workflow checks its own service lines, reuses an unchanged request, and rechecks after removal", async () => {
    const h = await evidence({ dialog: true, oneQuote: true });
    let own = h.records.lam_integrationlog.filter(log => log._lam_quote_value === "combined-quote");
    assert.equal(own.length, 1);
    const first = JSON.parse(own[0].lam_request);
    assert.equal(first.quote, "400161_v1");
    assert.equal(first.value, 10030000, "Hardware is excluded from the quoted-service check");
    assert.deepEqual(first.serviceLines.map(line => line.lineNumber), [2, 3]);
    await h.oneQuoteTerms(h.records.quote.find(quote => quote.quoteid === "combined-quote"),
        h.records.quotedetail.filter(line => line._quoteid_value === "combined-quote"));
    assert.equal(h.records.lam_integrationlog.filter(log => log._lam_quote_value === "combined-quote").length, 1);
    await h.click("rm3", "Remove");
    h.element("why3").value = "Customer self-maintains";
    await h.nodes.rm3.children[0].children[0].onclick();
    await new Promise(resolve => setImmediate(resolve));
    own = h.records.lam_integrationlog.filter(log => log._lam_quote_value === "combined-quote");
    assert.equal(own.length, 2);
    const second = JSON.parse(own[1].lam_request);
    assert.equal(second.value, 10000000);
    assert.deepEqual(second.serviceLines.map(line => line.lineNumber), [2]);
    assert.equal(h.writes.some(write => write.entity === "msdyn_agreement"), false);
    assert.match(h.nodes.oneQuoteTerms.textContent, /Icertis terms check requested/);
});

test("the first-of-kind dialog loads the real proposal dependency and replaces the spinner with all saved quotes", async () => {
    const { nodes } = await evidence({ dialog: true });
    assert.match(nodes.ttl.textContent, /Proposal PR-7001/);
    for (const version of ["400123_v3", "400124_v2", "400160_v1"]) assert.ok(nodes.out.innerHTML.includes(version));
    assert.doesNotMatch(nodes.out.innerHTML, /lk-shimmer|role="alert"/);
});

test("a missing first-of-kind proposal dependency produces a visible error instead of an endless spinner", async () => {
    const { nodes, notifications } = await evidence({ dialog: true, missingHelper: true });
    assert.match(nodes.out.innerHTML, /role="alert"/);
    assert.match(nodes.out.innerHTML, /proposal helper did not load/);
    assert.doesNotMatch(nodes.out.innerHTML, /lk-shimmer/);
    assert.ok(notifications.some(message => message.includes("proposal helper did not load")));
});

test("a clean first-of-kind run creates the quote only on click, links the NSR, enforces approval, and then loads the complete proposal", async () => {
    const h = await evidence({ dialog: true, cleanFirstKind: true });
    assert.equal(h.records.quote.some(row => row.lam_quoteversionid === "400160_v1"), false);
    assert.equal(h.writes.length, 0);
    await h.click("a1", "Raise NSR-3102");
    await h.click("a2", "Create quote 400160_v1");
    const quote = h.records.quote.find(row => row.lam_quoteversionid === "400160_v1");
    assert.ok(quote);
    const line = h.records.quotedetail.find(row => row._quoteid_value === quote.quoteid);
    assert.equal(h.records.incident[0]._lam_quotedetail_value, line.quotedetailid);
    h.element("tp").value = "11200000";
    await h.nodes.a3.children[0].children[0].onclick();
    await new Promise(resolve => setImmediate(resolve));
    await h.click("a4", "Submit quote for approval");
    assert.match(quote.lam_quoteapproval, /^Blocked:/);
    await h.click("a4", "Approve NSR-3102");
    await h.click("a4", "Submit quote for approval");
    assert.match(quote.lam_quoteapproval, /^Approved:/);
    await h.click("acts", "Combined proposal");
    assert.match(h.nodes.ttl.textContent, /Proposal PR-7001/, h.notifications.join("; "));
    assert.ok(h.nodes.out.innerHTML.includes("400160_v1"));
    assert.doesNotMatch(h.nodes.out.innerHTML, /lk-shimmer|role="alert"/);
    const saved = h.records.opportunity.find(row => row.opportunityid === "deal").lam_proposalquotes;
    assert.equal(saved.split(";").filter(value => value.trim() === "Quote 400160_v1").length, 1);
    assert.equal(h.writes.filter(write => write.method === "create" && write.entity === "quote").length, 1);
    assert.equal(h.records.opportunity.find(row => row.opportunityid === "tool-b")._lam_parentopportunity_value, "other-parent");
});

test("a failed proposal inclusion is reported and retried without recreating the first-of-kind quote", async () => {
    const h = await evidence({ dialog: true, cleanFirstKind: true, failProposalUpdate: true });
    await h.click("a1", "Raise NSR-3102");
    await h.click("a2", "Create quote 400160_v1");
    assert.ok(h.notifications.some(message => message.includes("Proposal write denied")));
    const proposal = h.records.opportunity.find(row => row.opportunityid === "deal");
    assert.doesNotMatch(proposal.lam_proposalquotes, /400160_v1/);
    await h.click("acts", "Combined proposal");
    assert.match(h.nodes.ttl.textContent, /Proposal PR-7001/, h.notifications.join("; "));
    assert.match(proposal.lam_proposalquotes, /400160_v1/);
    assert.equal(h.writes.filter(write => write.method === "create" && write.entity === "quote").length, 1);
});
