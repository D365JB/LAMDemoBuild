const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "approval.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("function decide("));

async function approvalCard(failSubmission = false, options = {}) {
    const elements = {}, decisions = [], notifications = [], delays = [];
    const barHtml = '<textarea id="cmt"></textarea><button id="yes"></button><button id="no"></button><span id="hint"></span>';
    const element = () => ({ innerHTML: "", textContent: "", value: "", style: {}, setAttribute() {} });
    const bar = element();
    let contents = barHtml;
    Object.defineProperty(bar, "innerHTML", {
        get: () => contents,
        set: value => {
            contents = value;
            for (const id of ["cmt", "yes", "no", "hint"]) {
                elements["#" + id] = value.includes('id="' + id + '"') ? element() : null;
            }
        }
    });
    elements["#bar"] = bar;
    bar.innerHTML = barHtml;
    for (const id of ["root", "hist", "close"]) { elements["#" + id] = element(); }
    const opportunity = {
        name: "VPA-5001", lam_oppid: "VPA-5001", lam_dealstatus: 520000001,
        lam_approvalroute: "Business development -> Financial ADM",
        lam_approvalsnapshot: JSON.stringify({ pending: ["Business development", "Financial ADM"] })
    };
    const request = {
        lam_integrationlogid: "request-1", lam_logstatus: 520000001,
        lam_request: JSON.stringify({ role: "Business development", inputs: { Discount: 26.4 } })
    };
    const webApi = {
        retrieveRecord: async entity => entity === "opportunity" ? opportunity :
            options.failedDecision ? { lam_logstatus: 520000002, lam_businessstate: "Decision could not be saved" } : { lam_logstatus: 520000004 },
        createRecord: async (entity, body) => {
            if (failSubmission) { throw new Error("Submission unavailable"); }
            decisions.push({ entity, body });
            const outcome = JSON.parse(body.lam_request).outcome;
            if (!options.failedDecision) {
                opportunity.lam_dealstatus = outcome === "Approve" ? (options.nextRole ? 520000001 : 520000002) : 520000004;
                request.lam_logstatus = options.nextRole ? 520000001 : 520000004;
                if (options.nextRole) {
                    opportunity.lam_approvalsnapshot = JSON.stringify({ pending: ["Financial ADM"] });
                    request.lam_request = JSON.stringify({ role: "Financial ADM", inputs: { Margin: 30 } });
                    request.lam_integrationlogid = "request-2";
                }
            }
            return { id: "decision-1" };
        }
    };
    vm.runInNewContext(script, {
        document: { addEventListener() {} },
        setInterval() {},
        setTimeout: (callback, delay) => { delays.push(delay); queueMicrotask(callback); },
        LK: {
            X: () => ({
                WebApi: webApi,
                Utility: { getGlobalContext: () => ({ userSettings: { userName: "Presenter" } }) }
            }),
            recordId: () => "vpa-1", $: selector => elements[selector],
            get: async () => [request], esc: String, money: String, icon: () => "",
            fv: () => "Customer 1", ago: () => "just now", hydrate() {},
            toast: message => notifications.push(message), closeDialog() {}
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    return { elements, decisions, notifications, delays };
}

for (const outcome of ["Approve", "Reject"]) {
    test(`${outcome} submits the comment before replacing the decision bar`, async () => {
        const card = await approvalCard();
        card.elements["#cmt"].value = "Reviewed discount exception";
        card.elements[outcome === "Approve" ? "#yes" : "#no"].onclick();
        await new Promise(resolve => setImmediate(resolve));

        assert.equal(card.decisions.length, 1);
        assert.equal(card.decisions[0].entity, "lam_integrationlog");
        assert.deepEqual(JSON.parse(card.decisions[0].body.lam_request), {
            requestLogId: "request-1", outcome, comments: "Reviewed discount exception",
            responder: "Presenter", role: "Business development"
        });
        assert.equal(card.elements["#bar"].style.display, "none");
        assert.match(card.elements["#root"].innerHTML, outcome === "Approve" ? /Deal approved/ : /Deal rejected/);
        assert.deepEqual(card.notifications, []);
        assert.deepEqual(card.delays, []);
    });
}

test("routing to the next approver does not update controls removed by the busy bar", async () => {
    const card = await approvalCard(false, { nextRole: true });
    card.elements["#yes"].onclick();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(card.notifications, []);
    assert.match(card.elements["#root"].innerHTML, /on to Financial ADM/);
    assert.match(card.elements["#root"].innerHTML, /Review next approval/);
    card.elements["#hist"].onclick();
    assert.equal(typeof card.elements["#yes"].onclick, "function");
    card.elements["#yes"].onclick();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(JSON.parse(card.decisions[1].body.lam_request).requestLogId, "request-2");
    assert.deepEqual(card.notifications, []);
});

test("a failed backend decision reports failure rather than displaying approval success", async () => {
    const card = await approvalCard(false, { failedDecision: true });
    card.elements["#yes"].onclick();
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(card.notifications, ["Decision could not be saved"]);
    assert.doesNotMatch(card.elements["#root"].innerHTML, /Deal approved|done-view/);
    assert.equal(typeof card.elements["#yes"].onclick, "function");
});

test("a failed submission reports the error and restores the approval controls", async () => {
    const card = await approvalCard(true);
    card.elements["#yes"].onclick();
    await new Promise(resolve => setImmediate(resolve));

    assert.equal(card.decisions.length, 0);
    assert.deepEqual(card.notifications, ["Submission unavailable"]);
    assert.equal(typeof card.elements["#yes"].onclick, "function");
    assert.doesNotMatch(card.elements["#bar"].innerHTML, /Recording your/);
});
