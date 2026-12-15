const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const { createHash } = require("node:crypto");

const html = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "presenter.html"), "utf8");
const script = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
    .map(match => match[1]).find(source => source.includes("var ACTS ="));
const tellWindow = {};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "tell_content.js"), "utf8"),
    { window: tellWindow });
const tells = tellWindow.TELL_STORIES;
const fieldSource = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures", "scenario5-presenter.json"), "utf8"));
const sceneTells = tells.filter(story => /^[123]\./.test(story.no));
const audienceText = story => story.steps.map(step =>
    [step.t, ...step.b.map(bullet => bullet.slice(1, 3).join(" ")), ...(step.kp || []).map(row => row.join(" "))].join(" ")).join(" ");
const releaseVersion = "presenter-hardening-20261215-2";

async function presenter(agreement = null, quote = null, account = null, reset = null, memory = {}, pageHtml = html) {
    const elements = {}, pages = [], queries = [], notifications = [], navigation = [], writes = [], confirmations = [];
    const refreshBuyout = {}, events = {};
    let targetButtons = [];
    const windowEvents = {}, scrolls = [];
    const window = {
        history: { scrollRestoration: "auto" }, scrollY: 0,
        open: (url, target) => pages.push({ url, target }),
        addEventListener: (type, handler) => { windowEvents[type] = handler; },
        requestAnimationFrame: handler => setImmediate(handler),
        scrollTo: (_x, y) => { window.scrollY = y; scrolls.push(y); }
    };
    const appScript = pageHtml === html ? script : [...pageHtml.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi)]
        .map(match => match[1]).find(source => source.includes("var ACTS ="));
    vm.runInNewContext(appScript.replace("  function tell(", "  window.testActs = ACTS;\n  function tell("), {
        window,
        location: { hostname: "forge-lam.crm.dynamics.com", origin: "https://forge-lam.crm.dynamics.com" },
        sessionStorage: { getItem: key => memory[key] ?? null, setItem: (key, value) => { memory[key] = String(value); } },
        document: {         querySelectorAll: selector => {
            if (selector === ".refresh-buyout" && elements["#scenes"]?.innerHTML.includes("refresh-buyout")) return [refreshBuyout];
            if (selector === ".tell[data-target]") {
                targetButtons = [...elements["#scenes"].innerHTML.matchAll(/data-scene="(\d+)" data-target="(\d+)"/g)]
                    .map(([, scene, target]) => ({ getAttribute: name => name === "data-scene" ? scene : target }));
                return targetButtons;
            }
            return [];
        },
            addEventListener: (type, handler) => { events[type] = handler; } },
        clearTimeout() {}, setTimeout() {},
        LK: {
            $: selector => elements[selector] ||= { innerHTML: "", textContent: "" },
            get: async (entity, query) => {
                queries.push({ entity, query });
                if (entity === "webresource" && reset) { return [{ webresourceid: "pack" }]; }
                if (entity === "lam_integrationlog" && reset?.logs) {
                    return reset.logs.filter(log => !query.includes("lam_operation eq 'Reset'") || log.lam_operation === "Reset").slice(0, 1);
                }
                return entity === "msdyn_agreement" && agreement ? [agreement] : entity === "quote" && quote ? (Array.isArray(quote) ? quote : [quote]) :
                    entity === "account" && account ? [account] : [];
            },
            esc: String, icon: () => "", fv: (row, field) => row[field], ago: String,
            page: name => pages.push(name), toast: message => notifications.push(message),
            X: () => ({
                Navigation: {
                    navigateTo: input => navigation.push(input),
                    openConfirmDialog: async input => { confirmations.push(input); return { confirmed: reset?.confirmed }; }
                },
                WebApi: {
                    createRecord: async (entity, body) => { writes.push({ entity, body }); return { id: "reset-log" }; },
                    retrieveRecord: async (_entity, id) => reset?.logs?.find(log => log.lam_integrationlogid === id) ||
                        ({ lam_logstatus: 520000004, lam_httpstatus: 200 })
                }
            })
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    await new Promise(resolve => setImmediate(resolve));
    queries.length = 0;
    return { window, elements, pages, queries, notifications, navigation, refreshBuyout, writes, confirmations, scrolls,
        scroll: y => { windowEvents.wheel(); window.scrollY = y; windowEvents.scroll(); },
        leave: () => windowEvents.pagehide(),
        key: (key, tagName = "BODY") => { windowEvents.keydown(); events.keydown({ key, target: { tagName }, preventDefault() {} }); },
        openTarget: (no, index) => {
            const scene = window.testActs.find(act => act.n === "5").scenes.findIndex(scene => scene.no === no);
            const button = targetButtons.find(button => +button.getAttribute("data-scene") === scene && +button.getAttribute("data-target") === index);
            assert.ok(button, no + " target " + index + " is rendered");
            button.onclick({ stopPropagation() {} });
        } };
}

test("the approved Scenario 1, 2, 3 and 5 storylines cannot silently be replaced by an older copy", async () => {
    const approved = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures", "presenter-approved.json"), "utf8"));
    const h = await presenter();
    const hash = value => createHash("sha256").update(JSON.stringify(value)).digest("hex");
    for (const no of ["1", "2", "3", "5"]) {
        const act = h.window.testActs.find(act => act.n === no);
        assert.equal(hash([act.n, act.t, act.s, act.scenes]), approved[no].presenter, "Scenario " + no + " approved walkthrough");
        assert.equal(hash(tells.filter(story => story.id === "a" + no || (story.no || "").startsWith(no + "."))),
            approved[no].tells, "Scenario " + no + " approved Tells and recaps");
    }
    for (const [file, solutions] of [
        ["presenter.html", ["LamCore", "LamSales"]],
        ["tell.html", ["LamSales"]], ["tell_content.js", ["LamSales"]]
    ]) {
        for (const solution of solutions) {
            assert.deepEqual(fs.readFileSync(path.join(__dirname, "..", "solution", solution, "WebResources", "lam_", "html", file)),
                fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", file)),
                solution + " must not import an older " + file);
        }
    }
    const tellShell = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "tell.html"), "utf8");
    assert.ok(tellShell.includes("tell_content.js?v=" + releaseVersion));
});

test("Demo status starts collapsed and stays closed when readiness checks refresh", async () => {
    const h = await presenter();
    assert.match(html, /<details class="demo-status" id="demo-status">\s*<summary>Demo status<\/summary>/);
    assert.equal(h.elements["#demo-status"].open, false);
    h.key("r");
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(h.elements["#demo-status"].open, false);
});

test("reopening Presenter watches the actual reset, not a newer completed Disarm operation", async () => {
    const now = new Date().toISOString();
    const h = await presenter(null, null, null, { logs: [
        { lam_integrationlogid: "disarm", lam_operation: "Disarm", lam_name: "Demo Control Disarm (reset)",
            lam_logstatus: 520000004, lam_httpstatus: 200, createdon: now, modifiedon: now },
        { lam_integrationlogid: "actual-reset", lam_operation: "Reset", lam_name: "Demo reset: Scenario 2 data",
            lam_logstatus: 520000001, lam_businessstate: "Step 3 of 3: gaps", createdon: now, modifiedon: now }
    ] });
    assert.match(h.elements["#rst"].innerHTML, /Demo reset: Scenario 2 data/);
    assert.match(h.elements["#rst"].innerHTML, /Resetting/);
    assert.doesNotMatch(h.elements["#rst"].innerHTML, /Reset complete|Disarm/);
    assert.equal(h.elements["#resetall"].disabled, true);
});

test("returning to Presenter restores the scenario, scene, scroll and status expansion", async () => {
    const memory = {};
    const first = await presenter(null, null, null, null, memory);
    first.key("2");
    await new Promise(resolve => setImmediate(resolve));
    first.key("ArrowDown");
    first.elements["#demo-status"].open = true;
    first.elements["#demo-status"].ontoggle();
    first.scroll(1260);
    first.leave();
    const returned = await presenter(null, null, null, null, memory);
    assert.equal(returned.window.scrollY, 1260);
    assert.equal(returned.elements["#demo-status"].open, true);
    assert.match(returned.elements["#scenes"].innerHTML, /class="scene sel" data-i="1"/);
    assert.equal(returned.window.history.scrollRestoration, "manual");
    assert.deepEqual(returned.writes, []);
});

test("each scenario remembers its own position without overwriting it during restoration", async () => {
    const memory = {};
    const h = await presenter(null, null, null, null, memory);
    h.scroll(900);
    h.key("3");
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(h.window.scrollY, 0);
    h.scroll(420);
    h.key("1");
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(h.window.scrollY, 900);
    h.key("3");
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(h.window.scrollY, 420);
});

test("invalid saved positions are ignored and corrupt view data is reported", async () => {
    const h = await presenter(null, null, null, null, {
        lamPresAct: "2", lamPresView2: JSON.stringify({ y: -10, scene: 999, statusOpen: "true" })
    });
    assert.equal(h.window.scrollY, 0);
    assert.equal(h.elements["#demo-status"].open, false);
    assert.match(h.elements["#scenes"].innerHTML, /class="scene sel" data-i="0"/);
    const broken = await presenter(null, null, null, null, { lamPresView0: "{" });
    assert.match(broken.notifications[0], /position could not be restored/);
});

test("requirement summaries appear once per use-case group across every scenario, not on individual scenes", async () => {
    const h = await presenter();
    const groups = [
        ["1", ["1.1", "1.2", "1.3", "1.4", "1.5"]],
        ["2", ["2.1", "2.2", "2.3", "2.4", "2.5"]],
        ["3", ["3.1", "3.2", "3.3", "3.4"]],
        ["4", ["4.1", "4.2", "4.3", "4.4", "4.5"]],
        ["5", ["5.1", "5.2", "5.3", "5.4", "5.5", "5.A", "5.F", "\u00a79.7", "Extra"]],
        ["C", ["\u00a74.1", "\u00a74.3", "\u00a74.2", "App. A"]]
    ];
    for (const [key, ids] of groups) {
        h.key(key);
        const content = h.elements["#scenes"].innerHTML;
        const headers = [...content.matchAll(/<div class="uc">([\s\S]*?)<\/ul><\/div><\/div>/g)].map(match => match[1]);
        assert.deepEqual(headers.map(header => /class="ucn">(?:Use case )?([^<]+)/.exec(header)[1]), ids);
        assert.equal((content.match(/What we\u2019re solving for/g) || []).length, ids.length);
        assert.doesNotMatch(content, /Lam asks:/);
        headers.forEach((header, index) => {
            const count = (header.match(/<li>/g) || []).length;
            assert.ok(count >= (ids[index] === "Extra" ? 1 : 3) && count <= 4, ids[index]);
            assert.equal((header.match(/<ul>/g) || []).length, 1);
            if (ids[index] !== "Extra") { assert.match(header, /class="pg">PDF p\d+/); }
        });
        h.key("ArrowDown");
        assert.equal((h.elements["#scenes"].innerHTML.match(/What we\u2019re solving for/g) || []).length, ids.length);
    }
    assert.deepEqual(h.writes, []);
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.queries, []);
});

test("all 33 Scenario 1-3 scenes have their own correctly numbered Tell and recap", async () => {
    const h = await presenter();
    const seen = new Set();
    assert.equal(new Set(tells.map(story => story.id)).size, tells.length);
    for (const [scenario, count] of [["1", 15], ["2", 9], ["3", 9]]) {
        h.key(scenario);
        const cards = h.elements["#scenes"].innerHTML.split(/<div class="scene(?: sel)?" data-i="\d+">/).slice(1);
        assert.equal(cards.length, count);
        for (const card of cards) {
            const no = /class="no">([^<]+)/.exec(card)[1];
            const links = [...card.matchAll(/data-tell="([^"]+)"([^>]*)>/g)];
            assert.equal(links.length, 2, no + " needs both Tell and Recap");
            assert.equal(links[0][1], links[1][1], no);
            assert.match(links[1][2], /data-k="3"/);
            const story = tells.find(candidate => candidate.id === links[0][1]);
            assert.ok(story, no + " links to an existing story");
            assert.equal(story.no, no, no + " must not open another scene's narrative");
            assert.ok(!seen.has(story.id), no + " needs a scene-specific recap");
            seen.add(story.id);
            assert.deepEqual(Array.from(story.steps, step => step.st), ["Today", "What changes", "Watch for", "What you just saw"]);
            assert.equal(story.steps[3].rc, 1);
            for (const step of story.steps) {
                assert.ok(step.b.length >= 2 && step.b.length <= 3, no);
                assert.ok(step.sh.f.length > 0, no + " keeps its visual");
            }
        }
    }
    assert.equal(seen.size, 33);
    assert.equal(sceneTells.length, 33);
    for (const solution of ["LamSales", "LamCore"]) {
        const packaged = fs.readFileSync(path.join(__dirname, "..", "solution", solution, "WebResources", "lam_", "html", "presenter.html"), "utf8");
        const mappings = [...packaged.matchAll(/\{ no: "([123]\.[^"]+)", ref: "[^"]+"(?:, tk: "([^"]+)")?/g)];
        assert.equal(mappings.length, 33, solution);
        for (const [, no, id] of mappings) {
            assert.equal(tells.find(story => story.id === id)?.no, no, solution + " " + no);
        }
    }
    const packagedWindow = {};
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "solution", "LamSales", "WebResources", "lam_", "html", "tell_content.js"), "utf8"),
        { window: packagedWindow });
    assert.equal(JSON.stringify(packagedWindow.TELL_STORIES.filter(story => /^[123]\./.test(story.no) || /^a[123]$/.test(story.id))),
        JSON.stringify(tells.filter(story => /^[123]\./.test(story.no) || /^a[123]$/.test(story.id))));
    assert.deepEqual(h.writes, []);
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.queries, []);
});

test("Scenario 1-3 change visuals connect their users through D365, including inherited recaps", () => {
    const portalStories = new Set(["s2.4", "s3.1b"]);
    for (const story of tells.filter(story => /^[123]\./.test(story.no) || /^a[123]$/.test(story.id))) {
        const actor = portalStories.has(story.id) ? "buyer" : "sales";
        const steps = story.steps.filter(step => step.st === "What changes" || step.rc);
        for (const step of steps) {
            assert.ok(step.sh.f.includes(actor), story.no + " keeps its user visible");
            assert.ok(step.sh.f.includes("d365"), story.no + " keeps D365 visible");
            const entry = step.sh.fl.filter(flow => flow[0] === actor && flow[1] === "d365");
            assert.equal(entry.length, 1, story.no + " needs exactly one user-to-D365 connection");
            if (portalStories.has(story.id)) {
                assert.equal(entry[0][3], "MyLam portal");
                assert.ok(!step.sh.f.includes("sales"), story.no + " stays customer self-service");
            }
        }
    }
    const config = tells.find(story => story.id === "s1.2").steps[1].sh.fl;
    assert.ok(config.some(flow => flow[0] === "d365" && flow[1] === "sap" && flow[3] === "SAP VC check"));
    assert.ok(config.some(flow => flow[0] === "sap" && flow[1] === "d365" && flow[3] === "Valid + option prices"));
    const sharedContext = tells.find(story => story.id === "s1.1").steps[1].sh.fl;
    assert.equal(sharedContext.find(flow => flow[0] === "sales" && flow[1] === "d365")[3], "",
        "bidirectional user connections must not add overlapping labels to the same curve");
    assert.ok(sharedContext.some(flow => flow[0] === "d365" && flow[1] === "sales" && flow[3] === "Customer + opportunity context"));
});

test("Tell future-state diagrams connect every relevant system without replacing indirect routes", () => {
    const systems = ["mdm", "sap", "kin", "ice", "tc", "wd", "cq"];
    const expected = {
        open: systems, a1: ["mdm", "sap", "kin", "ice", "wd"],
        a2: ["sap", "kin", "tc", "wd"], a3: ["sap", "ice", "wd"],
        "s1.5a": ["sap", "kin", "wd"], "s2.1": ["sap", "kin", "wd"],
        "s2.3b": ["sap", "kin", "wd"], "s3.2c": ["sap", "ice"],
        "s3.3b": ["sap", "ice", "wd"]
    };
    const portalStories = new Set(["s2.4", "s3.1b"]);
    for (const story of tells.filter(story => story.id === "open" || /^a[123]$/.test(story.id) || /^[123]\./.test(story.no))) {
        for (const step of story.steps.filter(step => /^(What changes|What you'll see|Watch for|What you just saw)$/.test(step.st))) {
            const flows = step.sh.fl || [];
            const reached = new Set(["d365"]);
            const pending = ["d365"];
            while (pending.length) {
                const zone = pending.pop();
                for (const flow of flows.filter(flow => flow[2] !== "p")) {
                    if (![flow[0], flow[1]].every(node => node === "d365" || systems.includes(node))) continue;
                    const next = flow[0] === zone ? flow[1] : flow[1] === zone ? flow[0] : null;
                    if (next && !reached.has(next)) { reached.add(next); pending.push(next); }
                }
            }
            for (const system of new Set([...(expected[story.id] || []), ...step.sh.f.filter(zone => systems.includes(zone))])) {
                assert.ok(step.sh.f.includes(system), story.id + " " + step.st + " shows " + system);
                assert.ok(reached.has(system), story.id + " " + step.st + " connects D365 to " + system);
            }
            const actor = portalStories.has(story.id) ? "buyer" : "sales";
            assert.ok(flows.some(flow => flow[0] === actor && flow[1] === "d365"), story.id + " " + step.st);
            assert.equal(new Set(flows.map(flow => flow[0] + ">" + flow[1])).size, flows.length,
                story.id + " " + step.st + " must not duplicate existing connections");
        }
    }
    for (const id of ["a2", "s2.2"]) {
        for (const step of tells.find(story => story.id === id).steps.filter(step => step.st !== "Today" && step.st !== "The situation" && step.st !== "How it works today")) {
            assert.ok(step.sh.fl.some(flow => flow[0] === "tc" && flow[1] === "sap"), id + " retains SAP VC's Teamcenter route");
            assert.ok(!step.sh.fl.some(flow => [flow[0], flow[1]].includes("tc") && [flow[0], flow[1]].includes("d365")),
                id + " must not invent a direct Teamcenter call");
        }
    }
});

test("Tell integration completion leaves Today and Scenario 4 content unchanged", () => {
    const source = fs.readFileSync(path.join(__dirname, "..", "webresources", "lam_", "html", "tell_content.js"), "utf8");
    const authored = {};
    vm.runInNewContext(source.slice(0, source.indexOf('\n  var systems = ["mdm"')) + "\n  return stories;\n}());", { window: authored });
    for (const story of tells) {
        const original = authored.TELL_STORIES.find(candidate => candidate.id === story.id);
        if (story.id !== "open" && !/^a[1235]$/.test(story.id) && !/^[1235]\./.test(story.no)) {
            assert.equal(JSON.stringify(story), JSON.stringify(original), story.id);
        }
        story.steps.forEach((step, index) => {
            if (/^(Today|The situation|How it works today)$/.test(step.st)) {
                assert.equal(JSON.stringify(step), JSON.stringify(original.steps[index]), story.id + " " + step.st);
            }
            if (step.rc && /^[1235]\./.test(story.no)) {
                assert.ok(step.sh.fl.every(flow => flow[2] === "ok"), story.id + " keeps recap outcome styling");
            }
        });

    }
});

test("Scenario 5 mirrors all 44 source entries one-to-one, including exact details, Tell, recap and runbook order", async () => {
            const h = await presenter();
            const scenes = h.window.testActs.find(act => act.n === "5").scenes;
            const sequence = [
                ["5.1", ["1", "2", "3", "4", "5", "6", "7", "8", "9-10", "11"]],
                ["5.2", Array.from({ length: 9 }, (_, i) => String(i + 1))],
                ["5.3", Array.from({ length: 7 }, (_, i) => String(i + 1))],
                ["5.4", ["1", "2", "3"]],
                ...["5.5", "5.A", "5.F"].map(id => [id, ["1", "2", "3", "4", "5"]])
            ].flatMap(([group, beats]) => beats.map(beat => group + ":" + beat));
            const covered = Array.from(scenes).flatMap(scene => Array.from(scene.beats));
            assert.deepEqual(covered, sequence);
            const walkthroughs = scenes.filter(scene => scene.beats.length);
            assert.equal(walkthroughs.length, 44);
            assert.ok(walkthroughs.every(scene => scene.beats.length === 1));
            const expected = fieldSource.useCases.flatMap(uc => uc.beats.map((beat, i) => ({
                no: uc.id + String.fromCharCode(97 + i), uc, beat
            })));
            assert.deepEqual(Array.from(walkthroughs, scene => scene.no), expected.map(entry => entry.no));
            const runbook = fs.readFileSync(path.join(__dirname, "..", "07-Demo-Runbook.md"), "utf8");
            const documented = [...runbook.matchAll(/\*\*Source ([\w.]+)\/([\w-]+) -/g)].map(match => match[1] + ":" + match[2]);
            assert.deepEqual(documented, sequence);
            for (const [i, scene] of Array.from(walkthroughs).entries()) {
                const { uc, beat } = expected[i];
                assert.equal(scene.t, beat.t, scene.no);
                assert.equal(scene.who, uc.who, scene.no);
                assert.equal(scene.c, beat.show.join(" > "), scene.no);
                assert.deepEqual(JSON.parse(JSON.stringify(scene.walkthrough)), beat, scene.no);
                assert.deepEqual(Array.from(scene.uc.outcomes), uc.see, scene.no);
                assert.deepEqual(Array.from(scene.targets, target => target.label), beat.open.map(target => target.label), scene.no);
                const story = tells.find(story => story.id === scene.tk);
                assert.ok(story, scene.no + " has a Tell");
                assert.equal(story.no, scene.no);
                assert.equal(story.title, beat.t, scene.no);
                assert.equal(story.who, uc.who, scene.no);
                assert.equal(story.steps[0].b[0][2], beat.tell, scene.no);
                assert.equal(story.steps[1].b[0][2], beat.recap, scene.no);
                assert.deepEqual(Array.from(story.steps, step => step.st), ["Today", "What changes", "Watch for", "What you just saw"]);
                assert.deepEqual(Array.from(story.steps[2].b, bullet => bullet[1]), beat.show, scene.no);
                assert.equal(story.steps[3].t, beat.recap, scene.no);
                assert.equal(story.steps[3].b[0][1], beat.recap, scene.no);
            }
        });

        test("Scenario 5 navigation retains every source action, legacy campaign links and device-only steps without writes", async () => {
            const h = await presenter();
            const scenes = h.window.testActs.find(act => act.n === "5").scenes;
            for (const scene of scenes) {
                h.queries.length = 0;
                assert.equal(h.window.lamShow(scene.no), true, scene.no);
                if (scene.tellOnly) {
                    assert.equal(h.pages.at(-1).target, "lamtell", scene.no);
                    assert.equal(h.pages.at(-1).url, "tell.html?v=" + releaseVersion + "#s=" + encodeURIComponent(scene.tk) + (scene.tellAt ? "&k=" + scene.tellAt : ""));
                } else if (scene.device) {
                    assert.match(h.notifications.at(-1), /actual disconnected phone or iPad/);
                    assert.equal(scene.targets.length, 0);
                    assert.deepEqual(h.queries, []);
                } else if (scene.go) {
                    assert.ok(h.queries.some(query => query.entity === scene.go.e && query.query.includes("$filter=" + scene.go.f)), scene.no);
                    assert.doesNotMatch(scene.go.f, /[a-f0-9]{8}-[a-f0-9-]{27}/i, scene.no + " must not depend on a seeded asset GUID");
                } else if (scene.page) {
                    assert.equal(h.pages.at(-1), scene.page);
                } else {
                    assert.match(h.pages.at(-1).url, /\/portal/);
                }
            }
            assert.match(scenes.find(scene => scene.no === "5.4a").go.f, /34560/);
            assert.match(scenes.find(scene => scene.no === "5.5b").go.f, /34534/);
            assert.match(scenes.find(scene => scene.no === "5.Aa").go.f, /34590/);
            assert.match(scenes.find(scene => scene.no === "5.3g").go.f, /lam_caseid eq 'SR-5302'/);
            assert.match(scenes.find(scene => scene.no === "5.5d").go.f, /WC-5501/);
            assert.equal(scenes.find(scene => scene.no === "5.X1").tk, "s5.4");
            h.key("5");
            for (const scene of scenes.filter(scene => scene.walkthrough)) {
                for (const [i, target] of Array.from(scene.targets).entries()) {
                    h.queries.length = 0;
                    h.openTarget(scene.no, i);
                    if (target.go) {
                        assert.ok(h.queries.some(query => query.entity === target.go.e && query.query.includes("$filter=" + target.go.f)), scene.no);
                        assert.ok(h.queries.every(query => !query.query.includes("undefined")), scene.no + " has a defined record key");
                    } else if (target.page) {
                        assert.equal(h.pages.at(-1), target.page, scene.no);
                    } else {
                        assert.match(h.pages.at(-1).url, /\/portal/, scene.no);
                    }
                }
            }
            for (const legacy of ["5.A3", "5.A4"]) {
                h.queries.length = 0;
                assert.equal(h.window.lamShow(legacy), true);
                assert.ok(h.queries.some(query => query.entity === "lam_fieldchange" && query.query.includes("PCN-6001")));
            }
            assert.deepEqual(h.writes, []);
        });

        test("restored Tell content reloads for every scenario even when an older Tell tab is open", async () => {
            const h = await presenter();
            h.key("t");
            assert.equal(h.pages.at(-1).url, "tell.html?v=" + releaseVersion + "#s=s1.1");
            h.key("5");
            h.key("t");
            assert.equal(h.pages.at(-1).url, "tell.html?v=" + releaseVersion + "#s=a5");
            h.window.lamShow("5.1c");
            h.key("t");
            assert.equal(h.pages.at(-1).url, "tell.html?v=" + releaseVersion + "#s=s5.1c");
            assert.equal(h.pages.at(-1).target, "lamtell");
            assert.deepEqual(h.writes, []);
        });

        test("native keyboard activation of a source action does not also open the primary target", async () => {
            const h = await presenter();
            h.key("5");
            h.queries.length = 0;
            h.key("Enter", "BUTTON");
            assert.deepEqual(h.pages, []);
            assert.deepEqual(h.queries, []);
            h.openTarget("5.1a", 1);
            assert.equal(h.queries.length, 1);
            assert.equal(h.queries[0].entity, "msdyn_customerasset");
            assert.match(h.queries[0].query, /startswith\(msdyn_name,'54645'\)/);
            assert.deepEqual(h.writes, []);
        });

        test("Scenario 5 has separate opening and closing Tells without replacing offline or fleet walkthroughs", async () => {
            const h = await presenter();
            const scenes = Array.from(h.window.testActs.find(act => act.n === "5").scenes);
            assert.deepEqual(scenes.filter(scene => scene.tellOnly).map(scene => scene.no), ["5.a", "5.F"]);
            assert.equal(scenes[0].no, "5.a");
            const closingIndex = scenes.findIndex(scene => scene.no === "5.F");
            assert.equal(scenes[closingIndex - 1].no, "5.Fe");
            assert.equal(scenes[closingIndex + 1].no, "5.E1");
            for (const group of ["5.A", "5.F"]) {
                assert.equal(scenes.filter(scene => scene.beats.some(beat => beat.startsWith(group + ":"))).length, 5);
            }
            const opening = tells.find(story => story.id === scenes[0].tk);
            assert.ok(audienceText(opening).includes(fieldSource.opening));
            const closing = tells.find(story => story.id === scenes[closingIndex].tk);
            assert.deepEqual(Array.from(closing.steps[3].b, bullet => bullet[1]), fieldSource.closing);
            assert.equal(closing.live, false, "closing Tell must not offer a circular Show-the-scene action");
            h.window.lamShow("5.F");
            assert.match(h.pages.at(-1).url, /#s=s5\.close&k=3$/);
            h.key("t");
            assert.match(h.pages.at(-1).url, /#s=s5\.close&k=3$/);
            h.key("5");
            assert.equal((h.elements["#scenes"].innerHTML.match(/<details class="walkthrough">/g) || []).length, 44);
            assert.deepEqual(h.writes, []);
        });

        test("Scenario 5 diagrams connect relevant systems through D365 with field or customer entry", () => {
            const systems = ["sap", "kin", "tc", "wd", "cq"];
            for (const story of tells.filter(story => /^5\./.test(story.no) || story.id === "a5")) {
                const change = story.steps.find(step => step.st === "What changes");
                const actor = change.sh.actor;
                assert.ok(["buyer", "field"].includes(actor), story.id);
                const scope = systems.filter(zone => change.sh.f.includes(zone));
                for (const step of story.steps.filter(step => /^(What changes|What you'll see|Watch for|What you just saw)$/.test(step.st))) {
                    assert.ok(step.sh.fl.some(flow => flow[0] === actor && flow[1] === "d365"), story.id + " " + step.st);
                    for (const zone of scope) {
                        assert.ok(step.sh.fl.some(flow => [flow[0], flow[1]].includes("d365") && [flow[0], flow[1]].includes(zone)),
                            story.id + " " + step.st + " " + zone);
                    }
                    assert.ok(!step.sh.fl.some(flow => flow[0] === "sales" || flow[1] === "sales"), story.id + " is not a Sales-led flow");
                }
            }
            assert.match(tells.find(story => story.id === "s5.offline").steps[2].n, /actual device|physical devices/);
            assert.match(tells.find(story => story.id === "a5").steps[2].n, /simulated/);
        });

        test("Scenario 5 Tell and Presenter content match the packaged solutions", async () => {
            const h = await presenter();
            const expected = JSON.stringify(h.window.testActs.find(act => act.n === "5").scenes);
            for (const solution of ["LamSales", "LamCore"]) {
                const packaged = fs.readFileSync(path.join(__dirname, "..", "solution", solution, "WebResources", "lam_", "html", "presenter.html"), "utf8");
                const start = packaged.indexOf('      scenes: [].concat(', packaged.indexOf('{ n: "5",'));
                const end = packaged.indexOf('    { n: "C",', start);
                const sourceStart = html.indexOf('      scenes: [].concat(', html.indexOf('{ n: "5",'));
                const sourceEnd = html.indexOf('    { n: "C",', sourceStart);
                assert.equal(packaged.slice(start, end), html.slice(sourceStart, sourceEnd), solution);
                const app = await presenter(null, null, null, null, {}, packaged);
                const scenes = Array.from(app.window.testActs.find(act => act.n === "5").scenes);
                assert.equal(JSON.stringify(scenes), expected, solution + " runtime metadata");
                app.key("5");
                assert.equal((app.elements["#scenes"].innerHTML.match(/<details class="walkthrough">/g) || []).length, 44, solution);
                app.openTarget("5.1a", 1);
                assert.ok(app.queries.some(query => query.entity === "msdyn_customerasset" && query.query.includes("54645")), solution);
                assert.deepEqual(app.writes, []);
            }
            assert.ok(expected.includes("5.Fb"));
            const packaged = {};
            vm.runInNewContext(fs.readFileSync(path.join(__dirname, "..", "solution", "LamSales", "WebResources", "lam_", "html", "tell_content.js"), "utf8"), { window: packaged });
            const scope = stories => stories.filter(story => story.id === "a5" || /^5\./.test(story.no));
            assert.equal(JSON.stringify(scope(packaged.TELL_STORIES)), JSON.stringify(scope(tells)));
        });

test("Tell outcomes stay business-level and respect the current scene boundaries", () => {
    for (const story of sceneTells) {
        const watch = story.steps[2];
        const visible = [watch.t, ...watch.b.map(bullet => bullet.slice(1, 3).join(" "))].join(" ");
        assert.ok(visible.split(/\s+/).length <= 75, story.no + " introduction should stay concise");
        assert.doesNotMatch(visible, /\b\d{5,}(?:_v\d+)?\b|→|\b(?:click|ribbon|refresh frame)\b/i, story.no);
    }
    const byNo = no => sceneTells.find(story => story.no === no);
    assert.doesNotMatch(audienceText(byNo("1.1a")), /three transactions and the deal|3 transactions \+ deal/i);
    assert.doesNotMatch(audienceText(byNo("1.1a")), /\bMDM\b|mastered|mastering|golden record/i);
    assert.match(audienceText(byNo("1.1a")), /installed tools/);
    assert.match(audienceText(byNo("1.1a")), /Lam's sales stages/);
    for (const step of byNo("1.1a").steps) {
        assert.ok(!step.sh.f.includes("mdm"));
        assert.ok(!(step.sh.fl || []).some(flow => flow[0] === "mdm" || flow[1] === "mdm"));
    }
    assert.match(audienceText(byNo("1.1g")), /7 of 10/);
    assert.doesNotMatch(audienceText(byNo("1.1g")), /4500098767|6 of 10/);
    assert.match(audienceText(byNo("1.4a")), /no-price change/i);
    assert.match(audienceText(byNo("1.4a")), /price-changing order.*(?:notified|notifies|waits)/i);
    assert.doesNotMatch(audienceText(byNo("2.3a")), /bought out at|9\.5M|BK-23464-02/);
    assert.match(audienceText(byNo("2.3b")), /acceptance evidence/);
    assert.match(audienceText(byNo("2.4a")), /Legal.*(?:hold|held|redline)/i);
    assert.doesNotMatch(audienceText(byNo("2.5a")), /400123_v4|20\.1M|v4 is primary/i);
    assert.match(audienceText(byNo("3.1a")), /coverage waits for each agreed start date/);
    assert.match(audienceText(byNo("3.2a")), /regional VP/i);
    assert.doesNotMatch(audienceText(byNo("3.2a")), /no cards|three approvers/i);
    assert.doesNotMatch(audienceText(byNo("3.3a")), /2\.96M|2\.98M|three flags/i);
    assert.match(audienceText(byNo("3.3a")), /does not activate a contract/);
    assert.match(audienceText(byNo("3.3b")), /activation/i);
});

test("Scene 2.3a opens the PO Intake Board without looking up the opportunity", async () => {
    const { window, elements, pages, queries, notifications } = await presenter();
    assert.equal(window.lamShow("2.3a"), true);
    await new Promise(resolve => setImmediate(resolve));

    assert.deepEqual(pages, ["pointake"]);
    assert.deepEqual(queries, []);
    assert.deepEqual(notifications, []);
    assert.match(elements["#scenes"].innerHTML, /PO Intake Board \u2192 PO 4500098775/);
});

test("Scene 2.3b refresh requires confirmation and queues only its isolated buy-out reset", async () => {
    for (const confirmed of [false, true]) {
        const h = await presenter(null, null, null, { confirmed });
        h.window.lamShow("2.3b");
        await new Promise(resolve => setImmediate(resolve));
        assert.match(h.elements["#scenes"].innerHTML, /EV-23469/);
        assert.doesNotMatch(h.elements["#scenes"].innerHTML, /EV-23462/);
        h.refreshBuyout.onclick({ stopPropagation() {} });
        await new Promise(resolve => setImmediate(resolve));
        assert.equal(h.confirmations.length, 1);
        assert.match(h.confirmations[0].title, /Scene 1 preserved/);
        assert.equal(h.writes.length, confirmed ? 1 : 0);
        if (confirmed) {
            assert.deepEqual(JSON.parse(h.writes[0].body.lam_request), { groups: ["s2eval"] });
            assert.equal(h.writes[0].body.lam_operation, "Reset");
        }
    }
});

test("Scene 3.2c opens Agreement 345346 directly on its embedded Contract Desk", async () => {
    const h = await presenter({ msdyn_agreementid: "agreement-345346" });
    assert.equal(h.window.lamShow("3.2c"), true);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "msdyn_agreement",
        query: "?$select=msdyn_agreementid&$filter=lam_contractnumber eq '345346'&$top=1"
    }]);
    assert.equal(h.navigation.length, 1);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation[0])), {
        pageType: "entityrecord", entityName: "msdyn_agreement", entityId: "agreement-345346", tabName: "gaps3_desk"
    });
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.notifications, []);
    assert.match(h.elements["#scenes"].innerHTML, /Agreement 345346 \u2192 Contract Desk/);
});

test("Scene 3.2c reports the missing prerequisite instead of opening a context-free Contract Desk", async () => {
    const h = await presenter();
    h.window.lamShow("3.2c");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.notifications, ["Agreement 345346 was not found. Complete Scene 3.2b before opening its Contract Desk."]);
});

test("Scene 2.5a follows the current primary, not a fixed version, directly into Studio", async () => {
    for (const version of [5, 12]) {
        const h = await presenter(null, { quoteid: "primary-v" + version });
        h.window.lamShow("2.5a");
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(h.queries, [{
            entity: "quote",
            query: "?$select=quoteid&$filter=startswith(lam_quoteversionid,'400123_v') and lam_isprimary eq true and opportunityid/lam_oppid eq '23456'&$top=2"
        }]);
        assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
            pageType: "entityrecord", entityName: "quote", entityId: "primary-v" + version, tabName: "lam_qtab_studio"
        }]);
        assert.match(h.elements["#scenes"].innerHTML, /Quote 400123 \(current primary\).*Start revision/);
        assert.deepEqual(h.writes, []);
    }
});

test("Scene 2.5a stops on a missing or ambiguous primary without falling back to an old quote", async () => {
    for (const quotes of [null, [{ quoteid: "one" }, { quoteid: "two" }]]) {
        const h = await presenter(null, quotes);
        h.window.lamShow("2.5a");
        await new Promise(resolve => setImmediate(resolve));
        assert.deepEqual(h.navigation, []);
        assert.equal(h.notifications.length, 1);
        assert.match(h.notifications[0], quotes ? /duplicate primary/ : /No primary quote.*400123.*23456/);
        assert.deepEqual(h.writes, []);
    }
});

test("Scene 3.3a opens the current primary quote in its isolated family directly in Studio", async () => {
    const h = await presenter(null, { quoteid: "isolated-v2" });
    h.window.lamShow("3.3a");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "quote", query: "?$select=quoteid&$filter=startswith(lam_quoteversionid,'400144_v') and lam_isprimary eq true&$top=1"
    }]);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
        pageType: "entityrecord", entityName: "quote", entityId: "isolated-v2", tabName: "lam_qtab_studio"
    }]);
    assert.doesNotMatch(JSON.stringify(h.queries), /400124/);
    assert.deepEqual(h.pages, []);
});

test("Scene 3.3b opens Customer 1 directly on Service Coverage without a quote prerequisite", async () => {
    const h = await presenter(null, null, { accountid: "customer-1" });
    h.window.lamShow("3.3b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "account", query: "?$select=accountid&$filter=name eq 'Customer 1 APAC Ltd.'&$top=1"
    }]);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
        pageType: "entityrecord", entityName: "account", entityId: "customer-1", tabName: "lam_atab_svc"
    }]);
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.notifications, []);
    assert.match(h.elements["#scenes"].innerHTML, /Customer 1 APAC Ltd\. \u2192 Service Coverage \(Account 360\) \u2192 tools 23435 \/ 567658 \u2192 Spares forecast/);
});

test("Scene 3.3b reports a missing account instead of opening the standalone Contract Desk", async () => {
    const h = await presenter();
    h.window.lamShow("3.3b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.notifications, [
        "Customer 1 APAC Ltd. was not found. Restore the Scenario 3 customer before starting Scene 3.3b."
    ]);
});

test("Scene 3.4b opens Agreement 456800 on Overview rather than a context-free Contract Desk", async () => {
    const h = await presenter({ msdyn_agreementid: "agreement-456800" });
    h.window.lamShow("3.4b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.queries, [{
        entity: "msdyn_agreement",
        query: "?$select=msdyn_agreementid&$filter=lam_contractnumber eq '456800'&$top=1"
    }]);
    assert.deepEqual(JSON.parse(JSON.stringify(h.navigation)), [{
        pageType: "entityrecord", entityName: "msdyn_agreement", entityId: "agreement-456800", tabName: "lam_gtab_story"
    }]);
    assert.deepEqual(h.pages, []);
    assert.match(h.elements["#scenes"].innerHTML, /Agreement 456800/);
});

test("Scene 3.4b reports its missing prerequisite instead of falling back to another agreement", async () => {
    const h = await presenter();
    h.window.lamShow("3.4b");
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(h.navigation, []);
    assert.deepEqual(h.pages, []);
    assert.deepEqual(h.notifications, ["Agreement 456800 was not found. Complete Scene 3.1a before starting Scene 3.4b."]);
});
