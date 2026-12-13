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
    let elapsed = 0;
    const barHtml = '<textarea id="cmt"></textarea><button id="yes"></button><button id="no"></button><button id="all"></button><span id="hint"></span>';
    const element = () => ({ innerHTML: "", textContent: "", value: "", style: {}, setAttribute() {} });
    const bar = element();
    let contents = barHtml;
    Object.defineProperty(bar, "innerHTML", {
        get: () => contents,
        set: value => {
            contents = value;
            for (const id of ["cmt", "yes", "no", "all", "hint"]) {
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
    const remaining = options.roles?.slice();
    let requestReads = 0;
    function syncRoles() {
        opportunity.lam_dealstatus = remaining.length ? 520000001 : 520000002;
        opportunity.lam_approvalsnapshot = JSON.stringify({ pending: remaining });
        request.lam_request = JSON.stringify({ role: remaining[0], inputs: { Margin: 30 } });
        request.lam_integrationlogid = "request-" + (options.roles.length - remaining.length + 1);
        request.lam_logstatus = remaining.length ? 520000001 : 520000004;
    }
    if (remaining) { syncRoles(); }
    const webApi = {
        retrieveRecord: async entity => entity === "opportunity" ? opportunity :
            options.failedDecision || options.failRole === decisions.length ? { lam_logstatus: 520000002, lam_businessstate: "Decision could not be saved" } :
                { lam_logstatus: 520000004, lam_httpstatus: options.conflict ? 409 : 200 },
        createRecord: async (entity, body) => {
            if (failSubmission) { throw new Error("Submission unavailable"); }
            decisions.push({ entity, body });
            const outcome = JSON.parse(body.lam_request).outcome;
            if (remaining) {
                if (options.failRole !== decisions.length) {
                    remaining.shift();
                    if (options.changedRoute) { remaining.push("New approval role"); }
                    if (options.rejected) { remaining.length = 0; }
                    syncRoles();
                    if (options.rejected) { opportunity.lam_dealstatus = 520000004; }
                }
                return { id: "decision-" + decisions.length };
            }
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
        Date: { now: () => elapsed },
        setInterval() {},
        setTimeout: (callback, delay) => { delays.push(delay); elapsed += delay; queueMicrotask(callback); },
        LK: {
            X: () => ({
                WebApi: webApi,
                Utility: { getGlobalContext: () => ({ userSettings: { userName: "Presenter" } }) }
            }),
            recordId: () => "vpa-1", $: selector => elements[selector],
            get: async () => {
                requestReads++;
                if (options.missingNext && decisions.length) { return []; }
                if (options.delayedRequest && decisions.length === 1 && requestReads === 3) { return []; }
                return [request];
            }, esc: String, money: String, icon: () => "",
            fv: () => "Customer 1", ago: () => "just now", hydrate() {}, tone: () => "bad", LOGTONE: {},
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

test("demo approval completes every remaining role in order with separate audited decisions and waits for routing", async () => {
    const roles = ["Services Finance", "Services BD Executive", "Services VP APAC"];
    const card = await approvalCard(false, { roles, delayedRequest: true });
    card.elements["#cmt"].value = "Rehearsal";
    const click = card.elements["#all"].onclick;
    const running = click();
    click();
    await running;
    assert.deepEqual(card.decisions.map(d => JSON.parse(d.body.lam_request).role), roles);
    for (const [index, decision] of card.decisions.entries()) {
        assert.equal(decision.body.lam_operation, "Decide");
        assert.equal(decision.body["lam_opportunity@odata.bind"], "/opportunities(vpa-1)");
        assert.deepEqual(JSON.parse(decision.body.lam_request), {
            requestLogId: "request-" + (index + 1), outcome: "Approve",
            comments: "[Demo: approve all roles] Rehearsal", responder: "Presenter", role: roles[index]
        });
    }
    assert.deepEqual(card.delays, [750]);
    assert.match(card.elements["#root"].innerHTML, /Deal approved/);
    assert.deepEqual(card.notifications, []);
});

test("demo approval handles a concurrent Teams answer through the existing conflict response", async () => {
    const card = await approvalCard(false, { roles: ["Legal", "Treasury"], conflict: true });
    await card.elements["#all"].onclick();
    assert.equal(card.decisions.length, 2);
    assert.match(card.elements["#root"].innerHTML, /Deal approved/);
    assert.deepEqual(card.notifications, []);
});

test("demo approval stops on partial failure, rejection or a changed route without success-shaped fallback", async () => {
    for (const options of [{ failRole: 2 }, { rejected: true }, { changedRoute: true }]) {
        const card = await approvalCard(false, { roles: ["Legal", "Treasury", "Finance"], ...options });
        await card.elements["#all"].onclick();
        assert.equal(card.decisions.length, options.failRole ? 2 : 1);
        assert.match(card.notifications[0], /Demo approval stopped: .*Earlier completed approvals are retained/);
        assert.doesNotMatch(card.elements["#root"].innerHTML, /Deal approved|done-view/);
        if (!options.rejected) { assert.equal(typeof card.elements["#all"].onclick, "function"); }
    }
});

test("demo submission failure restores controls for a retry without recording approvals", async () => {
    const card = await approvalCard(true, { roles: ["Legal", "Treasury"] });
    await card.elements["#all"].onclick();
    assert.equal(card.decisions.length, 0);
    assert.match(card.notifications[0], /Demo approval stopped: Submission unavailable/);
    assert.equal(typeof card.elements["#yes"].onclick, "function");
    assert.equal(typeof card.elements["#all"].onclick, "function");
});

test("demo approval times out waiting for the next request without submitting duplicates or claiming success", async () => {
    const card = await approvalCard(false, { roles: ["Legal", "Treasury"], missingNext: true });
    await card.elements["#all"].onclick();
    assert.equal(card.decisions.length, 1);
    assert.match(card.notifications[0], /next approval is still processing/);
    assert.doesNotMatch(card.elements["#root"].innerHTML, /Deal approved|done-view/);
    assert.ok(card.delays.length <= 41);
});
