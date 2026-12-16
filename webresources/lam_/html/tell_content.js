/* Lam Tell stories: content only. Shot keys: f focus zones, h highlight, fl flows [from,to,kind,label] (kind f|ai|p|ok), m markers [zone,kind,text], actor entry zone override.
   Bullet: [icon, bold, text, tag]  tag: AI | Rules | Integration | Person | Today | "" */
window.TELL_STORIES = (function () {
  "use strict";
  var ACT = ["The situation", "How it works today", "What changes", "What you'll see"];
  var SC = ["Today", "What changes", "Watch for", "What you just saw"];
  /* Recap per scene: [title, bullets, kp [[measure, today, in the demo]], markers]. Shot = the "What changes" flows, all shown as outcomes. */
  var RECAP = {
    "s1.1": ["One customer picture, connected pursuits", [["eye", "Shared customer context", "fabs, installed tools and opportunities are visible together.", ""], ["users", "Required gate information", "the rep sees what is needed before deciding to proceed.", "Person"], ["layers", "Linked tool and service opportunities", "each pursuit remains connected to the strategic opportunity.", "Rules"]],
      [["Customer and opportunity context", "Scattered views", "One connected pursuit"]], [["d365", "ok", "Strategy + transactions"]]],
    "s1.2": ["Invalid build caught at the quote, one primary version", [["check", "Invalid configuration held", "SAP VC caught it before any order.", "Integration"], ["users", "Overrides need an approver and a reason", "every price round kept on the line.", "Person"], ["layers", "One primary version", "the selected approved version controls downstream booking.", "Rules"]],
      [["Invalid builds reaching the order", "Found after entry", "0: held at the quote"]], [["sap", "ok", "Valid · 6 PMs"]]],
    "s1.3": ["Slot committed, sales order created, nothing re-keyed", [["check", "Ship date committed", "Kinaxis committed the slot; SAP created the sales order.", "Integration"], ["refresh", "A traceable integration", "request, response and retry history stay with the pursuit.", "Integration"], ["gear", "No AI in this scene", "prefill and retry are rules and integration.", "Rules"]],
      [["Slot dates re-keyed", "CRM and SAP", "0"], ["Failed calls noticed", "When someone asks", "Retried and logged"]], [["d365", "ok", "Ship committed + SO"]]],
    "s1.4": ["A cost change re-asked one approver, not the chain", [["check", "Changed SAP cost caught", "margin was recalculated and the deal reopened itself.", "Integration"], ["users", "Financial ADM re-approved", "Business Development kept: its discount didn't move.", "Person"], ["gear", "The route follows maintained rules", "who is asked is not decided by the model.", "Rules"]],
      [["Approvers re-asked", "Whole chain", "1 of 2"]], [["sales", "ok", "BD: Kept"]]],
    "s1.5": ["Clean POs booked touchless; exceptions held with a reason", [["check", "Clean POs booked and released", "to SAP with no keying.", "Integration"], ["spark", "The model read the PDFs", "header, lines and ship-to; the checks were code.", "AI"], ["users", "Exceptions wait for a person", "in Needs you, with the reason.", "Person"]],
      [["POs booked touchless", "0: all keyed", "7 of 10 in this batch"], ["Fields re-keyed into SAP", "Every PO", "0 on touchless POs"]], [["d365", "ok", "7 of 10 touchless"]]],
    "s1.6a": ["Mastered once; held work resumes after activation", [["check", "Duplicate and sanctions checks", "MDM controls the golden customer record.", "Integration"], ["gear", "Prospect quoting is not permission to book", "customer-status rules separately govern quote release and PO booking.", "Rules"], ["users", "Master data activated the customer", "SAP sold-to created; held quote release and PO intake resumed automatically.", "Person"]],
      [["Customer created", "Twice, by hand", "Once, in MDM"]], [["d365", "ok", "PO released"]]],
    "s1.6b": ["Changed once, published to planning and finance", [["check", "Kinaxis and Workday Adaptive updated", "firm demand and commit revenue.", "Integration"], ["users", "The rep moved Upside to Commit", "the only human step.", "Person"], ["doc", "Publication history", "timestamped on the opportunity; no AI involved.", "Rules"]],
      [["Forecast re-entered", "In 2 systems", "0"], ["Forecast latency", "Days", "On save"]], [["d365", "ok", "Published ×2"]]],
    "s1.6c": ["Out-of-terms release held; only the affected approvers asked", [["check", "Held at intake", "26.4% vs. 24% max on VPA-5001, before booking.", "Rules"], ["users", "BD and Financial ADM decided", "Treasury kept; the agreement stays Approved.", "Person"], ["spark", "AI read the PO; code did the math", "approval re-queued it and booked to SAP.", "AI"]],
      [["Out-of-terms releases found", "At invoicing", "At intake"], ["Approvers re-asked", "Whole agreement", "2 of 3"]], [["d365", "ok", "Booked vs. VPA"]]],
    "s2.1": ["Refurbished pricing, booking and lineage in one flow", [["check", "Reliant price explained", "the new-tool list and recertification determine the target.", "Rules"], ["link", "Same slot and booking flow", "the SAP order and forecast stay linked to the reused tool.", "Integration"], ["doc", "Booked value rolls up once", "the transaction retains its original and new fab context.", "Rules"]],
      [["Refurbished prices from spreadsheets", "Yes", "Rules with a price source"]], [["d365", "ok", "Reused tool, connected flow"]]],
    "s2.2": ["Upgrade sold against the current tool, not its old build", [["check", "As-maintained configuration checked", "Teamcenter exposes field changes and stale installed-base data.", "Integration"], ["users", "The steward confirms the correction", "an incompatible option cannot bypass the check.", "Person"], ["layers", "Sold upgrade linked to the tool", "booking creates the child asset and entitlement; the parent configuration changes at installation.", "Rules"]],
      [["Upgrades checked against", "As-shipped", "As-maintained"]], [["tc", "ok", "Rev D"]]],
    "s2.3": ["Zero-value booking, controlled evaluation release", [["check", "The evaluation booked at zero", "without transferring ownership to the customer.", "Rules"], ["spark", "The agent read the evaluation PO", "the same intake path, with evaluation-specific checks.", "AI"], ["users", "Release waited for its gates", "shipping approval was recorded before the order released; buy-out is a later scene.", "Person"]],
      [["Evaluation release", "Chased manually", "Recorded gates"]], [["d365", "ok", "Evaluation released"]]],
    "s2.4": ["Legal cleared the hold; booking created keys and renewal", [["users", "Legal approved the redline", "the held PO re-entered intake without re-keying.", "Person"], ["link", "License keys from SAP", "for the subscription term, without physical shipment.", "Integration"], ["gear", "Renewal created at booking", "linked to the subscription with its agreed uplift and dates.", "Rules"]],
      [["Renewals set up by hand", "After booking", "Created at booking"]], [["d365", "ok", "Keys + renewal"]]],
    "s2.5": ["Guardrails decided who was asked", [["check", "Improved price auto re-approved", "inside every guardrail; nobody asked.", "Rules"], ["users", "Longer payment terms asked Treasury", "earlier approvals stayed valid where their inputs were no worse.", "Person"], ["layers", "Revision history retained", "the selected primary version controls subsequent booking.", "Rules"]],
      [["Approvers re-asked on revision", "All", "Only affected roles"]], [["d365", "ok", "Governed revision"]]],
    "s3.1": ["Coverage gaps became a governed contract", [["check", "Scope and dates checked", "bundle rules and co-terming prevent invalid or overlapping coverage.", "Rules"], ["users", "Commitment checkpoints retained", "deal approvals and Quote Approver release precede acceptance and signature.", "Person"], ["link", "Entitlements linked to sold scope", "clean booking permits activation; coverage waits for each agreed start date.", "Integration"]],
      [["Entitlements set up by hand", "After signing", "Created at activation"]], [["field", "ok", "Coverage on agreed dates"]]],
    "s3.2": ["Downside risk and policy governed approval", [["chart", "Downside risk made visible", "costs and usage drive low, likely and high margins.", "Rules"], ["shield", "Regional policy still applies", "the APAC deal above $5M needs regional VP approval.", "Rules"], ["users", "Lower pricing reopened review", "weaker downside margin adds service approvers; other exceptions still apply.", "Person"]],
      [["Approval basis", "One margin figure", "Downside risk + policy"]], [["d365", "ok", "Risk-based approval"]]],
    "s3.3": ["A reviewable spares forecast, grounded in SAP history", [["check", "Demand from actual consumption", "history and forecast uplift determine quantities per part.", "Integration"], ["gear", "Part and price exceptions surfaced", "supersession, eligibility and current catalog prices are checked before commitment.", "Rules"], ["doc", "Working quote retained", "forecast lines, margin and customer savings are visible; this scene does not activate a contract.", "Rules"]],
      [["Forecast basis", "Spreadsheet estimate", "Consumption + current prices"]], [["d365", "ok", "Priced forecast"]]],
    "s3.4": ["Renewal generated and pricing risk made explicit", [["check", "Usage and health informed the offer", "the renewal retains its source contract and generated price band.", "Rules"], ["users", "Below-band pricing reopened review", "the relevant approvers saw the price exception and downside margin.", "Person"], ["gear", "Duplicate generation prevented", "one source term cannot silently create two renewals.", "Rules"]],
      [["Renewals re-keyed", "From the old contract", "0: generated"]], [["d365", "ok", "Inside band"]]],
    "s1.1b": ["Stage progression governed by maintained rules", [["gear", "Gate owners and criteria are configuration", "changes do not require a new sales process implementation.", "Rules"], ["users", "Approval recorded before progression", "the decision, approver and time remain on the record.", "Person"], ["layers", "One roll-up model", "transaction bookings contribute once; the deal is not counted again.", "Rules"]],
      [["Stage compliance", "Manual policing", "Recorded gate decisions"]], [["d365", "ok", "Governed gates"]]],
    "s1.1d": ["Explainable tool pricing, one combined proposal", [["tag", "Price source stays with the tool", "standard configurations retain their established pricing basis.", "Rules"], ["users", "Exceptions need explicit ownership", "special pricing and non-standard requests follow their applicable approval controls.", "Person"], ["doc", "One customer-facing proposal", "tool and service lines keep their underlying quote and opportunity links.", "Rules"]],
      [["Proposal preparation", "Separate documents", "Linked commercial package"]], [["d365", "ok", "One proposal"]]],
    "s1.2a": ["Recommended services attached without losing tool lineage", [["gear", "Tool and service lines stay connected", "the service transaction identifies the tool it covers.", "Rules"], ["users", "A removal needs a reason", "recommended coverage cannot be dropped silently.", "Person"], ["layers", "Reclassification preserves the pursuit", "the standard-tool example gains services without recreating the tool quote.", "Rules"]],
      [["Services attachment", "Separate follow-up", "Part of the tool offer"]], [["d365", "ok", "Tools + services"]]],
    "s1.2b": ["One PO, with readiness and rules checked per line", [["check", "The price discrepancy was resolved", "tool and service lines retain their own readiness and document links.", "Rules"], ["users", "The booking packet was released", "a recorded decision covers the complete packet.", "Person"], ["link", "Currency and entitlement context retained", "the applicable booking rules and agreed FX rate remain auditable.", "Integration"]],
      [["Mixed PO handling", "Manual reconciliation", "Linked line-level checks"]], [["d365", "ok", "Governed booking packet"]]],
    "s1.4a": ["Deal changes reached the order and buyer", [["layers", "Scope and configuration stayed linked", "the primary quote, slot and roll-up followed the changed package.", "Rules"], ["check", "No-price change preserved the booking", "validation reran; SAP changed the existing order.", "Integration"], ["users", "Price-changing order notified the buyer", "booking waits for the PO change to be confirmed.", "Person"]],
      [["Post-booking changes", "Re-key and chase", "Revalidate and notify as needed"]], [["d365", "ok", "Controlled change order"]]],
    "s1.4c": ["Forecast and lineage stay connected before booking", [["chart", "Forecast changes reached planning", "customer demand remains distinct from planning placeholders.", "Integration"], ["gear", "Prospect planning can proceed", "slot and forecast activity do not bypass quote-release or booking controls.", "Rules"], ["layers", "The commercial chain is traceable", "strategy, transactions, quotes, bookings and orders retain their relationships.", "Rules"]],
      [["Demand lineage", "Reconciled offline", "Linked to its source"]], [["d365", "ok", "Connected planning"]]],
    "s1.5a": ["Agreement first; controlled releases consume its volume", [["users", "Commercial terms approved before tools exist", "the agreement has its own governed approval route.", "Person"], ["layers", "Releases inherit approved terms", "each tool gets a linked transaction and quote.", "Rules"], ["check", "Booked releases consume the agreement", "committed, booked and remaining volume stay visible; changes outside terms need review.", "Rules"]],
      [["Agreement consumption", "Spreadsheet tracking", "Linked release bookings"]], [["d365", "ok", "Agreement + releases"]]],
    "s2.1b": ["Variant rules turn reuse into the right tool demand", [["gear", "Transaction requirements are maintained data", "the type determines required information and release controls.", "Rules"], ["layers", "Reuse reduces new-tool demand", "net requirements reflect the tools already available.", "Rules"], ["chart", "Sales and supply share the result", "demand is grouped by application, node and quarter.", "Rules"]],
      [["New-tool requirement", "Gross demand", "Net of reuse"]], [["d365", "ok", "Net tool requirement"]]],
    "s2.3b": ["Evaluation outcomes and ownership stayed auditable", [["users", "Gates recorded independently", "declines, extensions and overdue risk remain visible.", "Person"], ["link", "Failed acceptance followed the return path", "the evaluation closes with its return and de-install trail.", "Integration"], ["check", "Dedicated buy-out booked once", "acceptance evidence and the buy-out PO govern conversion; ownership and roll-up update without duplicate booking.", "Rules"]],
      [["Evaluation tracking", "Separate lists", "Gates, dates and outcomes"]], [["d365", "ok", "Controlled buy-out / return"]]],
    "s2.4b": ["Software approvals and fulfillment share one record", [["users", "Discount tiers choose the approver", "Legal review remains separate for non-standard terms.", "Person"], ["link", "No manufacturing slot is needed", "software follows its own SAP order and license release rule.", "Integration"], ["gear", "Entitlement and renewal are linked", "term, uplift and sold scope carry forward from booking.", "Rules"]],
      [["Software hand-offs", "Separate requests", "Governed subscription flow"]], [["d365", "ok", "Subscription lifecycle"]]],
    "s2.5b": ["Material changes reopened only the necessary controls", [["check", "Inside-tolerance revision passed automatically", "the reason and version remained in the trail.", "Rules"], ["users", "Material changes reached affected approvers", "later negotiation and cost changes were checked against the approved baseline.", "Person"], ["link", "Configuration change reached supply and SAP", "validation and slotting reran; the existing order changed rather than duplicating.", "Integration"]],
      [["Revision review", "Restart everything", "Only changed controls"]], [["d365", "ok", "Versioned, connected changes"]]],
    "s3.1b": ["Customers see the same governed coverage records", [["eye", "Contracts and entitlements visible by tool", "status and coverage dates come from the service records.", "Rules"], ["shield", "Each contact stays within its company", "portal views and the assistant respect the same customer boundary.", "Rules"], ["users", "Fewer coverage enquiries", "customers can distinguish current cover, future cover and billable gaps.", "Person"]],
      [["Coverage enquiry", "Call Lam", "Customer self-service"]], [["fab", "ok", "Company-scoped visibility"]]],
    "s3.2b": ["Coverage need became a signed results-based contract", [["gear", "Cost model carried into the offer", "usage-based scope, price and dates remain on the quote.", "Rules"], ["users", "Approvals before customer commitment", "release and acceptance retain their checkpoints.", "Person"], ["link", "Acceptance assembled the agreement", "Icertis and SAP references stay linked; activation conditions are handled next.", "Integration"]],
      [["Contract preparation", "Re-enter agreed terms", "Use the accepted quote"]], [["d365", "ok", "Signed agreement"]]],
    "s3.2c": ["Redlines re-approved before signature and activation", [["users", "Legal reviewed the negotiated change", "deal approval reopened before re-signature.", "Person"], ["link", "Icertis execution waited for approval", "the revised contract and its evidence remain linked.", "Integration"], ["gear", "Activation followed the configured trigger", "a matching PO and clean booking permit activation; entitlements follow agreed dates.", "Rules"]],
      [["Activation control", "Manual reminder", "Trigger + booking checks"]], [["d365", "ok", "Controlled activation"]]],
    "s3.3b": ["A separate spares offer became an activated contract", [["check", "Uploaded parts were checked against SAP history", "unknown parts stayed visible instead of gaining invented demand or prices.", "Rules"], ["users", "Approval and acceptance preceded contracting", "the forecast-building example remained separate.", "Person"], ["link", "Matching PO enabled activation", "the accepted quote, signed agreement, SAP documents and spares entitlement form one chain.", "Integration"]],
      [["Spares contract hand-offs", "Re-key each step", "One traceable chain"]], [["d365", "ok", "Contract + entitlement"]]],
    "s3.4b": ["Renewed coverage reflects the fleet as it is now", [["gear", "Scope, dates and rates recalculated", "co-terming, proration, added tools and removed services appear per line.", "Rules"], ["users", "Regional approval and customer acceptance recorded", "the renewed commercial commitment has its own controls.", "Person"], ["link", "Booking and activation linked to the renewal", "forecast and entitlements follow the revised scope and each coverage start date.", "Integration"]],
      [["Renewal preparation", "Copy and reconcile", "Reprice actual coverage"]], [["field", "ok", "Renewed coverage"]]],
    "s4.1": ["Email in, order out, every system called", [["check", "SP-4101, 4102, 4104 touchless", "part resolved from tool 21345.", "AI"], ["link", "Five systems behind one case", "MDM, Teamcenter, Icertis, Servigistics, SAP.", "Integration"], ["users", "The CSR approved or rejected", "SP-4001 FRU approved; SP-4107 rejected with a reason.", "Person"]],
      [["Spares emails keyed by hand", "10 of 10", "4 of 10 touchless"], ["Manual entitlement lookups", "Per order", "0"]], [["d365", "ok", "Cases"], ["sap", "ok", "Orders"], ["buyer", "ok", "Ack + tracking"]]],
    "s4.2": ["Exceptions routed to owners, then resumed", [["check", "Typed task with an SLA", "missing price, entitlement, credit hold.", "Rules"], ["link", "Pricing workflow set 1,500", "cost + 40%, back on the case.", "Integration"], ["refresh", "Resumed into SAP", "no re-keying, rest of the order never held.", "Rules"]],
      [["Price requests by email", "Yes", "0: typed task"]], [["sales", "ok", "1,500"], ["sap", "ok", "Resumed"]]],
    "s4.3": ["Field request worked like a customer order", [["check", "FP-5102 on SAP 8144457", "from the work order, no re-keying.", "Integration"], ["gear", "Same entitlement and validation", "contract 456743.", "Rules"], ["link", "Commit date on the WO", "refreshed from SAP.", "Integration"]],
      [["Field part requests re-keyed", "Yes", "0"]], [["field", "ok", "Commit on WO"]]],
    "s4.4": ["Shortfall solved from supply, commit revised", [["check", "Singapore lateral transfer", "arrives Nov 25 instead of Dec 9.", "Integration"], ["gear", "Machine-down policy approved it", "no phone calls.", "Rules"], ["mail", "Revised commit drafted", "to the buyer.", "Rules"]],
      [["Supply found by", "Phone", "Kinaxis check"]], [["spares", "ok", "Nov 25"]]],
    "s5.close": ["Scenario 5: what you just saw", [["check", "One record from sale to field change", "", ""], ["check", "AI drafts, people decide", "", ""], ["check", "Lam's rules, shown on every line", "", ""], ["check", "One debrief updates every system", "", ""]], [], []],
    "s5.measures": ["Policy and outcomes were inspectable", [["check", "The maintained rules were visible", "the business can inspect its policy.", ""], ["check", "Measures were tied to this run", "targets were not passed off as results.", ""]], [["Outcome reporting", "Unverified claims", "Live run evidence"]], []],
    "s5.4": ["Usage drove preventive work, with preview limits disclosed", [["check", "The maintenance forecast used RF-hours", "not a claimed live EI deployment.", ""], ["check", "Generated work retained its context", "the preview and synthetic inputs were explicit.", ""]], [["PM due dates", "Calendar alone", "RF-hours-based forecast"]], []]
  };
  /* Outcome measures on the act "What you'll see" steps. */
  var ACTKP = {
    open: [["Fields re-keyed between systems", "Every hand-off", "Target: zero"], ["PO and spares emails keyed by hand", "All", "Touchless where clean"], ["Installed base updated", "After the debrief", "In the debrief"]],
    a1: [["POs booked touchless", "0", "7 of 10 in the intake batch"], ["Approvers re-asked after a change", "Whole chain", "Only the affected"]],
    a2: [["Spreadsheets / unlinked apps for variants", "Yes", "0"]],
    a3: [["Entitlements set up by hand", "After signing", "0"], ["Renewals re-keyed", "Yes", "0: generated"]],
    a4: [["Spares emails keyed by hand", "10 of 10", "4 of 10 touchless"], ["Manual entitlement lookups", "Per order", "0"]],
    a5: [["Alarm response", "Separate hand-offs", "Two recorded acceptance decisions"], ["Installed-base uncertainty", "Separate follow-up", "Explicit steward review"]]
  };
  function recap(id, steps) {
    var r = RECAP[id], ch = steps[1].sh;
    return { t: r[0], rc: 1, b: r[1], kp: r[2],
      sh: { f: ch.f, h: ch.h, fl: (ch.fl || []).map(function (x) { return [x[0], x[1], "ok", x[3]]; }), m: r[3] },
      n: "Close the scene: what changed, who decided, and what was AI vs. rules. The measures are the POC measures; today's values are inferred, so confirm with Lam." };
  }
  function story(id, grp, no, title, who, stages, steps) {
    if (/^(a[1235]|s[1235]\..+)$/.test(id)) {
      var change = steps[stages.indexOf("What changes")].sh, actor = change.actor || "sales";
      [actor, "d365"].forEach(function (zone) {
        if (change.f.indexOf(zone) < 0) { change.f.push(zone); }
      });
      change.fl = change.fl || [];
      if (!change.fl.some(function (flow) { return flow[0] === actor && flow[1] === "d365"; })) {
        var returning = change.fl.some(function (flow) { return flow[0] === "d365" && flow[1] === actor; });
        change.fl.unshift([actor, "d365", "f", returning ? "" : actor === "buyer" ? "MyLam portal" : "Works in D365"]);
      }
    }
    if (RECAP[id]) { steps.push(recap(id, steps)); }
    if (ACTKP[id]) { steps[steps.length - 1].kp = ACTKP[id]; }
    return { id: id, grp: grp, no: no, title: title, who: who, live: stages === SC && id !== "s5.close", steps: steps.map(function (s, i) { s.st = stages[i]; return s; }) };
  }
  function fieldStory(id, no, who, source, zones) {
    var actor = no === "5.3a" || no === "5.3d" ? "buyer" : "field";
    var note = "Source " + no.slice(0, -1) + "/" + source.id + "; POC " + source.poc.join(", ") + "; " + source.min + " min. " +
      "Everything runs live in one Dynamics 365 environment. SAP, Teamcenter, Workday Adaptive, ComplianceQuest, EHS and Equipment Intelligence are simulated endpoints in this POC. Some steps use the story's dates in 2027.";
    if (no.indexOf("5.A") === 0) {
      note += " Use approved physical devices for actual disconnection and offline evidence. An online browser is not proof of offline capability.";
    }
    if (zones.indexOf("agents") >= 0) {
      note += " Inspect the logged execution path: model-backed drafts are AI; rules/fallback runs are rules. People decide.";
    }
    function shot() {
      var flows = zones.indexOf("agents") >= 0 ? [["agents", "d365", "ai", "Draft for review"]] : [];
      if (zones.indexOf("buyer") >= 0 && actor !== "buyer") { flows.push(["buyer", "d365", "f", "Customer action"]); }
      if (zones.indexOf("fab") >= 0) { flows.push(["fab", "d365", "f", "EI alarm"]); }
      return { actor: actor, f: [actor, "d365"].concat(zones), h: ["d365"], fl: flows };
    }
    RECAP[id] = [source.recap, [["check", source.recap, "", ""]], [], []];
    var result = story(id, "Act V", no, source.t, who, SC, [
      { t: "The situation", sh: { f: [actor, "d365"] }, b: [["wrench", source.t, source.tell, ""]], n: note },
      { t: source.t, sh: shot(), b: [["check", "The intended result", source.recap, ""]], n: note },
      { t: "Watch for", sh: shot(), b: source.show.map(function (text) { return ["eye", text, "", ""]; }), n: note }
    ]);
    result.steps[3].n = note;
    return result;
  }
  var ALL = ["fab", "buyer", "sales", "d365", "agents", "spares", "field", "mdm", "sap", "kin", "ice", "tc", "wd", "cq"];
  var stories = [
    story("open", "Opening", "", "One customer, one tool, one record", "Opening · 5 min", ACT, [
      { t: "One customer. One tool. One record.", sh: { f: ALL, h: ["tool"], m: [["tool", "ok", "Tool 21345 · Kiyo GX"]] },
        b: [["fab", "A Lam customer's fab", "runs Lam tools around the clock; every hour a tool is down costs wafers.", ""],
            ["users", "Many Lam teams touch it", "sales, order management, services, spares and field service.", ""],
            ["box", "We follow one tool", "tool 21345 at Customer 1 APAC, from the deal to the install, the alarm and the fix.", ""]],
        n: "Set the frame: this is Lam's business, not a generic CRM. The thread through every act is one customer record and one tool." },
      { t: "Today, every hand-off breaks the record", sh: { f: ALL, fl: [["buyer", "sap", "p", "PO keyed by hand"], ["sales", "sap", "p", "Re-keyed"], ["field", "tc", "p", "Updated later"]],
          m: [["sales", "p", "Spreadsheets"], ["field", "p", "Installed base drifts"]] },
        b: [["doc", "Re-keyed", "quotes, POs and spares emails are keyed again into SAP.", "Today"],
            ["link", "Unlinked", "variants, contracts and entitlements sit in spreadsheets and separate apps.", "Today"],
            ["alert", "Out of date", "the installed base drifts from what is really on the tool.", "Today"]],
        n: "These pain points come from the RFP measures: fields re-keyed (target zero), manual PO intervention, entitlements set up by hand, installed base updated after debrief." },
      { t: "One platform, connected to Lam's systems", sh: { f: ALL, h: ["d365", "agents"],
          fl: [["d365", "sap", "f", ""], ["d365", "kin", "f", ""], ["d365", "ice", "f", ""], ["d365", "tc", "f", ""], ["mdm", "d365", "f", ""], ["d365", "wd", "f", ""], ["d365", "cq", "f", ""], ["agents", "d365", "ai", "Agents"]] },
        b: [["layers", "Dynamics 365", "Sales, Customer Service and Field Service share one Dataverse record.", ""],
            ["link", "Systems of record stay", "SAP S/4HANA, Kinaxis, Icertis, Teamcenter, MDM: connected, logged and retried.", "Integration"],
            ["spark", "Agents read and draft; rules decide", "AI reads POs and emails and drafts answers. Rules do the math. People approve.", "AI"]],
        n: "Be explicit about honesty: we label every step as AI, rules or integration on screen. Pricing, approvals and scheduling math are always code." },
      { t: "Five acts, one thread", sh: { f: ALL, h: ["tool"], fl: [["sales", "d365", "f", "I–II Deal to order"], ["d365", "sap", "f", ""], ["d365", "spares", "ok", "IV Spares"], ["spares", "field", "ok", ""], ["field", "fab", "ok", "V Install & fix"], ["sales", "fab", "f", "III Service contract"]] },
        b: [["chart", "Acts I–II", "win the deal and book the order, then the variants in the same flow.", ""],
            ["doc", "Act III", "sell and activate the service contract on the installed base.", ""],
            ["wrench", "Acts IV–V", "keep the fab running: spares, install, alarm, billable work, warranty, field change.", ""]],
        n: "Run of show: Opening 5, Act I 35, II 15, III 20, IV 20, V 25, Close 5 minutes." }
    ]),

    /* ---------------- ACT I ---------------- */
    story("a1", "Act I", "I", "Opportunity to order", "Sales Rep · Sales Ops · Deal Desk · Order Manager", ACT, [
      { t: "A strategic deal for Customer 1 APAC", sh: { f: ["sales", "d365", "buyer", "fab", "sap", "kin"], h: ["sales"] },
        b: [["chart", "Opportunity 90001", "a strategic, multi-tool opportunity on Lam's own stages.", ""],
            ["doc", "Quotes and slots", "configured, versioned and priced; build slots committed by Kinaxis.", ""],
            ["check", "Deal and POs", "the deal approves the transactions together; the customer's POs book against them.", ""]],
        n: "Strategic vs. transactional opportunities, and Lam's stages (open, quoting, slotting, verification, ordering) come straight from the RFP." },
      { t: "Checks come late and POs are keyed by hand", sh: { f: ["sales", "d365", "buyer", "sap", "kin"], fl: [["buyer", "sap", "p", "PO keyed by hand"], ["sales", "kin", "p", "Slot by email"]], m: [["sap", "p", "Config invalid, found late"]] },
        b: [["alert", "Late surprises", "configuration found invalid late; slot dates chased by email.", "Today"],
            ["clock", "Any change restarts approvals", "even when only one approver's inputs moved.", "Today"],
            ["doc", "POs keyed into SAP", "with exceptions: wrong opportunity, duplicates, header-only portal POs, fab codes instead of ship-to.", "Today"]],
        n: "The PO exceptions are the ones the POC script says Lam encounters today." },
      { t: "Deal to order in one flow", sh: { f: ["sales", "d365", "agents", "buyer", "sap", "kin"], h: ["agents"],
          fl: [["d365", "sap", "f", "Config · cost · order"], ["d365", "kin", "f", "Slot"], ["buyer", "agents", "ai", "PO PDF"], ["agents", "d365", "ai", "Checked PO"]] },
        b: [["gear", "Lam stages, gates, targeted re-approval", "enforced in D365 Sales; only the approver whose inputs changed is asked.", "Rules"],
            ["link", "SAP VC, Kinaxis, SAP cost", "called from the quote and opportunity; every call logged.", "Integration"],
            ["spark", "PO Intake agent", "reads the PO PDF, checks it against quote and deal, then books to SAP or holds with a reason.", "AI"]],
        n: "The PO agent's reading is the model; the checks against the quote and deal are rules. Say so if asked." },
      { t: "From customer strategy to governed booking", sh: { f: ["sales", "d365", "agents", "buyer", "mdm", "sap", "kin", "wd"] },
        b: [["flag", "1.1", "one customer view, governed tool offers, supply commitment and automated PO intake.", ""],
            ["flag", "1.2–1.3", "attach services to tools and onboard new customers without bypassing master data.", ""],
            ["flag", "1.4–1.5", "control changes, align forecasts and consume approved volume agreements.", ""]],
        n: "Start from Presenter mode → Act I. Check the Ready light first." }
    ]),
    story("s1.1", "Act I", "1.1a", "One customer picture. One connected sales pursuit.", "Sales Rep", SC, [
      { t: "The customer picture is scattered", sh: { f: ["sales", "fab", "d365"], fl: [["fab", "sales", "p", "Fragmented customer context"]], m: [["sales", "p", "Strategy ≠ transactions"]] },
        b: [["users", "Customer context in fragments", "fabs, installed tools and opportunities are reviewed in separate views.", "Today"],
            ["doc", "Strategy and transactions apart", "individual tool and service pursuits lose their connection to the strategy.", "Today"],
            ["alert", "Gates on trust", "missing items surface at the review, not at the gate.", "Today"]], n: "" },
      { t: "One customer picture. One connected sales pursuit.", sh: { f: ["sales", "fab", "d365"], h: ["d365"], fl: [["d365", "sales", "f", "Customer + opportunity context"], ["d365", "fab", "ok", "Fabs + installed tools"]] },
        b: [["users", "A shared customer picture", "fabs, installed tools and opportunities in one view.", ""],
            ["gear", "Lam's sales stages", "the strategic opportunity names the information needed to progress.", "Rules"],
            ["layers", "Connected tool and service pursuits", "transactional opportunities stay linked to the strategy.", "Rules"]], n: "Before pursuing a multi-tool deal, the account team needs a shared picture of the customer: their fabs, installed tools and opportunities. Show how that context supports the strategy, the information needed to progress, and connected tool and service pursuits. Customer onboarding through MDM is demonstrated in Scene 1.3a, not here." },
      { t: "Watch for", sh: { f: ["sales", "fab", "d365"], h: ["sales"], m: [["sales", "ok", "Strategy + transactions"]] },
        b: [["eye", "Customer, fab and installed-tool context", "in one shared view.", ""],
            ["eye", "A strategic opportunity", "following Lam's sales stages.", ""],
            ["eye", "Linked tool and service opportunities", "under the same strategy.", ""]], n: "The clean-start example creates transactions, not a deal or booking. The worked strategy supports later scenes." }
    ]),
    story("s1.1b", "Act I", "1.1b", "Enforce stage gates without coding the sales process", "Sales Manager", SC, [
      { t: "Stage compliance depends on chasing people", sh: { f: ["sales", "d365"], fl: [["sales", "d365", "p", "Manual gate checks"]] },
        b: [["alert", "Unclear exit criteria", "a stage can look complete while required approvals are missing.", "Today"],
            ["mail", "Changes need workarounds", "gate owners and criteria live outside the process.", "Today"],
            ["layers", "Totals need reconciliation", "deal and transaction values can be counted twice.", "Today"]], n: "" },
      { t: "Make the gate and its ownership maintained data", sh: { f: ["sales", "d365"], h: ["d365"], fl: [["d365", "sales", "f", "Gate approval"], ["sales", "d365", "ok", "Decision recorded"]] },
        b: [["gear", "Configurable criteria and approvers", "Sales Ops maintains the rules rather than a separate coded process.", "Rules"],
            ["users", "Recorded gate decisions", "progression waits for the required approval.", "Person"],
            ["layers", "One booked-value roll-up", "transactions contribute once, not again through the deal.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365"], h: ["d365"] },
        b: [["eye", "A meaningful gate hold", "the missing decision and its owner are visible.", ""],
            ["eye", "An auditable approval", "who decided and when stays with the opportunity.", ""],
            ["eye", "A consistent roll-up", "booked value comes from transaction bookings, not an extra deal total.", ""]], n: "Roll-up can still be empty before PO intake. Do not describe a forecast or deal amount as booked." }
    ]),
    story("s1.2", "Act I", "1.1c", "A valid, explainable quote with one primary version", "Sales Ops", SC, [
      { t: "Configuration and price live in different places", sh: { f: ["sales", "sap", "d365"], fl: [["sales", "sap", "p", "Checked late"]], m: [["sales", "p", "Which version?"]] },
        b: [["alert", "Invalid builds found late", "after the order is entered.", "Today"],
            ["mail", "Price rounds in email", "and spreadsheets; the history isn't on the line.", "Today"],
            ["doc", "Which version is current?", "versions multiply with no single primary.", "Today"]], n: "" },
      { t: "SAP VC checks the build from the quote", sh: { f: ["sales", "sap", "d365"], h: ["sap"], fl: [["d365", "sap", "f", "SAP VC check"], ["sap", "d365", "ok", "Valid + option prices"]] },
        b: [["link", "SAP Variant Configuration", "validates the configuration and returns option prices.", "Integration"],
            ["tag", "Price waterfall", "list, target, offered, final; an override needs an approver and a reason.", "Rules"],
            ["layers", "Versions", "v1, v2, v3… and only the primary version books.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap"], h: ["sap"], m: [["sap", "p", "8 PMs on L6: invalid"]] },
        b: [["eye", "Configuration checked before commitment", "an invalid build is held at the quote.", ""],
        ["eye", "An explainable price", "prior-sale sources, credits and approved overrides stay visible.", ""],
        ["eye", "One primary version", "version history is retained without ambiguity about the version that books.", ""]], n: "Use the actual version history. Specification responses and overrides retain human review; this is not a click-by-click script." }
    ]),
    story("s1.1d", "Act I", "1.1d", "Govern tool pricing and present one commercial offer", "Sales Rep", SC, [
      { t: "Pricing decisions and proposals become disconnected", sh: { f: ["sales", "d365", "buyer"], fl: [["sales", "buyer", "p", "Separate proposals"]] },
        b: [["tag", "Price provenance is unclear", "the rep cannot easily explain the basis of the target.", "Today"],
        ["mail", "Exceptions live in email", "special pricing lacks a visible owner and decision.", "Today"],
        ["doc", "The customer assembles the offer", "tool and service proposals arrive separately.", "Today"]], n: "" },
      { t: "Keep price governance inside one connected offer", sh: { f: ["sales", "d365", "buyer"], h: ["d365"], fl: [["sales", "d365", "f", "Reviewed pricing"], ["d365", "buyer", "ok", "Combined proposal"]] },
        b: [["tag", "The right price basis", "standard configurations retain established pricing and its source.", "Rules"],
        ["users", "Governed exceptions", "applicable pricing deviations need an owner, reason and approval.", "Person"],
        ["doc", "One combined proposal", "present the commercial package without losing the underlying tool and service links.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365", "buyer"], h: ["buyer"] },
        b: [["eye", "Explainable target pricing", "the source stays on the tool offer.", ""],
        ["eye", "Visible control of exceptions", "a deviation cannot silently become an approved price.", ""],
        ["eye", "A coherent customer proposal", "the commercial presentation can change without changing its lineage.", ""]], n: "Tool B 23477 remains a standard tool under recommended-services strategy 90008. Do not call it first-of-kind or promise an NSR/PLM workflow on that baseline." }
    ]),
    story("s1.3", "Act I", "1.1e", "Connect the sales commitment to factory planning", "Sales Ops", SC, [
      { t: "Slots are requested by email", sh: { f: ["sales", "kin", "sap"], fl: [["sales", "kin", "p", "Email to planning"], ["kin", "sap", "p", "Dates re-keyed"]] },
        b: [["mail", "Slot requests by email", "to planning, outside the opportunity.", "Today"],
            ["doc", "Committed dates re-keyed", "into CRM and SAP.", "Today"],
            ["alert", "Failures are silent", "if a request is lost, nobody knows until someone asks.", "Today"]], n: "" },
      { t: "Request the slot from the opportunity", sh: { f: ["d365", "kin", "sap"], h: ["kin"], fl: [["d365", "kin", "f", "Slot request"], ["kin", "sap", "f", "Sales order"], ["kin", "d365", "ok", "Ship date"]] },
        b: [["doc", "Prefilled request", "opportunity, quote and requested date.", "Rules"],
            ["link", "Kinaxis commits", "ship date and build location; SAP creates the sales order.", "Integration"],
            ["refresh", "Retried and logged", "a failed call retries automatically, with request and response kept.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "kin", "sap"], h: ["kin"], m: [["kin", "p", "503, then retried"]] },
        b: [["eye", "One linked request", "the opportunity, quote and requested date travel together.", ""],
            ["eye", "A supply-backed commitment", "Kinaxis returns the date and build location.", ""],
            ["eye", "An auditable hand-off", "the SAP order reference and integration results return to Sales.", ""]], n: "A transient integration failure may be retried; the business outcome is a traceable commitment, not the specific error code." }
    ]),
    story("s1.4", "Act I", "1.1f", "Protect margin without restarting every approval", "Deal Desk", SC, [
      { t: "Costs move after approval", sh: { f: ["sales", "sap", "d365"], fl: [["sap", "sales", "p", "Noticed late"]], m: [["sales", "p", "Whole chain again"]] },
        b: [["chart", "Cost changes after approval", "unnoticed until a margin review.", "Today"],
            ["clock", "Every approver asked again", "even those whose inputs didn't move.", "Today"],
            ["mail", "Approvals by email", "with the context in attachments.", "Today"]], n: "" },
      { t: "Only the affected approver re-approves", sh: { f: ["sales", "sap", "d365"], h: ["d365"], fl: [["sap", "d365", "f", "Get cost"], ["d365", "sales", "ok", "Financial ADM only"]] },
        b: [["link", "Get cost from SAP S/4", "margin recalculated, deal reopened automatically.", "Integration"],
            ["gear", "Targeted route", "only the role whose inputs changed is asked; the others are kept.", "Rules"],
            ["users", "Approver decides", "in Teams or on the in-app card: the same request, the first answer wins.", "Person"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365", "sap"], h: ["sales"], m: [["sales", "ok", "BD: Kept"]] },
        b: [["eye", "Changed cost, visible margin exposure", "the deal reopens when its approved baseline is no longer valid.", ""],
            ["eye", "Only the affected role asked", "unchanged discount approval is retained.", ""],
            ["eye", "One decision history", "the approval records the new cost and margin baseline.", ""]], n: "" }
    ]),
    story("s1.5", "Act I", "1.1g", "Book clean POs and give exceptions an owner", "Order Manager", SC, [
      { t: "POs are keyed by hand", sh: { f: ["buyer", "sales", "sap"], fl: [["buyer", "sales", "p", "PDF by email"], ["sales", "sap", "p", "Keyed into SAP"]], m: [["buyer", "p", "Duplicates · wrong deal"]] },
        b: [["doc", "Every PO keyed", "from PDF into SAP by an order manager.", "Today"],
            ["alert", "Exceptions found late", "wrong opportunity, duplicates, header-only portal POs.", "Today"],
            ["map", "Fab codes, local language", "the ship-to has to be worked out by hand.", "Today"]], n: "" },
      { t: "The PO Intake agent reads and checks", sh: { f: ["buyer", "agents", "d365", "sap"], h: ["agents"], fl: [["buyer", "agents", "ai", "PO PDF"], ["agents", "d365", "ai", "Matched"], ["d365", "sap", "f", "Booked & released"]] },
        b: [["spark", "Reads the PDF", "header, lines, ship-to, even in a local language.", "AI"],
            ["gear", "Checks against quote and deal", "price, quantity, customer, duplicates.", "Rules"],
            ["users", "Holds with a reason", "exceptions land in Needs you; a person decides.", "Person"]], n: "If asked 'is the AI reading the PDF?': yes, the model reads the PDF as an image; the checks are code." },
      { t: "Watch for", sh: { f: ["agents", "d365", "sap"], h: ["agents"], m: [["d365", "ok", "Booked"], ["agents", "p", "Needs you"]] },
        b: [["eye", "One intake path across channels", "documents and local-language data become structured booking evidence.", ""],
            ["eye", "Clean and resolvable POs book touchlessly", "orders and entitlements keep their source links.", ""],
            ["eye", "Exceptions do not get guessed through", "wrong references and incomplete POs wait; duplicates are rejected.", ""]], n: "The ten-PO batch books seven touchlessly, holds two and rejects one duplicate. Prospect PO 4500098767 belongs to Scene 1.3a, not this batch." }
    ]),
    story("s1.2a", "Act I", "1.2a", "Attach the right services to the tool sale", "Sales Rep", SC, [
      { t: "Services are easy to miss in a tool pursuit", sh: { f: ["sales", "d365", "fab"], fl: [["sales", "fab", "p", "Separate service follow-up"]] },
        b: [["alert", "Coverage is an afterthought", "the equipment offer goes out without its recommended services.", "Today"],
            ["doc", "Relationships get rebuilt", "separate quotes lose which service covers which tool.", "Today"],
            ["users", "Removal is invisible", "there is no reason recorded when recommended coverage is dropped.", "Today"]], n: "" },
      { t: "Make services part of the same commercial pursuit", sh: { f: ["sales", "d365", "fab", "ice"], h: ["d365"], fl: [["sales", "d365", "f", "Tools + services"], ["d365", "fab", "ok", "Coverage links"], ["d365", "ice", "f", "Terms check"]] },
        b: [["gear", "Recommended scope on the quote", "a removal requires a recorded reason.", "Rules"],
            ["layers", "Linked tool and service transactions", "reclassification preserves the standard tool and its quote relationships.", "Rules"],
            ["link", "Contract terms checked in flow", "services remain connected to the commercial offer.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365", "fab"], h: ["d365"] },
        b: [["eye", "A complete offer", "tools and recommended services appear together.", ""],
            ["eye", "Deliberate service removal", "the reason stays visible.", ""],
            ["eye", "Preserved lineage", "each service identifies the tool it covers without recreating the tool sale.", ""]], n: "Use the dedicated standard-tool recommended-services example. Account creation remains governed by MDM, not a rep-created duplicate." }
    ]),
    story("s1.2b", "Act I", "1.2b", "Handle a mixed PO without losing line-level control", "Order Manager", SC, [
      { t: "A mixed PO creates manual reconciliation", sh: { f: ["buyer", "sales", "sap"], fl: [["buyer", "sales", "p", "Tools + services PO"], ["sales", "sap", "p", "Reconcile lines"]] },
        b: [["layers", "Different readiness on one PO", "a price issue on one line obscures what can proceed.", "Today"],
            ["doc", "Documents split across teams", "tool, service and entitlement evidence must be matched by hand.", "Today"],
            ["tag", "Currency adds another check", "the original PO and agreed conversion can become disconnected.", "Today"]], n: "" },
      { t: "Keep the PO together and validate each line", sh: { f: ["buyer", "agents", "d365", "sap"], h: ["d365"], fl: [["buyer", "agents", "ai", "Mixed PO"], ["agents", "d365", "f", "Line checks"], ["d365", "sap", "f", "Booking packet"]] },
        b: [["gear", "Readiness per line", "price, references and release conditions are visible.", "Rules"],
            ["users", "One governed booking packet", "resolve discrepancies and record the release decision.", "Person"],
            ["link", "Customer rules and agreed FX", "original currency, rate, orders and entitlements retain their links.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap"], h: ["d365"] },
        b: [["eye", "A specific discrepancy", "the affected line is named instead of hiding the issue at header level.", ""],
            ["eye", "Controlled release", "the packet and line readiness remain auditable.", ""],
            ["eye", "No lost commercial context", "service documents, entitlements and currency evidence follow the booking.", ""]], n: "" }
    ]),
    story("s1.6a", "Act I", "1.3a", "Onboard once and release work when the customer is ready", "Master Data", SC, [
      { t: "New customers are created by hand", sh: { f: ["sales", "mdm", "sap"], fl: [["sales", "sap", "p", "Sold-to by hand"]], m: [["mdm", "p", "Duplicates"]] },
        b: [["users", "Accounts created twice", "in CRM and SAP, so duplicates creep in.", "Today"],
            ["clock", "PO waits", "while the customer is set up; nobody owns the hold.", "Today"],
            ["alert", "Prospects can't be quoted", "or are quoted outside any record.", "Today"]], n: "" },
      { t: "MDM is the gate", sh: { f: ["sales", "mdm", "d365", "sap"], h: ["mdm"], fl: [["d365", "mdm", "f", "Duplicate check"], ["mdm", "sap", "f", "Sold-to"], ["mdm", "d365", "ok", "Active"]] },
        b: [["shield", "Duplicate check", "Informatica MDM blocks a duplicate at the lead.", "Integration"],
            ["gear", "Prospect work can continue", "quote creation, release and PO booking have separate status controls.", "Rules"],
            ["link", "Activation", "MDM distributes the golden record; SAP creates the sold-to; the PO is released.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["mdm", "d365", "sap"], h: ["mdm"], m: [["mdm", "ok", "NCR-2003"]] },
        b: [["eye", "One mastered customer", "duplicate, alias and sanctions checks precede activation.", ""],
            ["eye", "Status-aware commercial controls", "a prospect quote does not imply permission to release or book.", ""],
            ["eye", "Work resumes automatically", "activation releases the eligible held quote and re-queues the PO.", ""]], n: "The prospect PO is handled here, separately from the ten-PO intake batch. A held release is not customer acceptance." }
    ]),
    story("s1.4a", "Act I", "1.4a", "Carry deal changes through to the order and customer", "BD / Order Manager", SC, [
      { t: "A changed deal breaks downstream commitments", sh: { f: ["sales", "d365", "buyer", "sap", "kin"], fl: [["sales", "sap", "p", "Re-enter changes"], ["sales", "buyer", "p", "Chase confirmation"]] },
        b: [["layers", "Scope moves between packages", "value and approvals can drift from the actual transaction.", "Today"],
            ["clock", "Configuration changes affect supply", "the quote, requested date and committed slot no longer agree.", "Today"],
            ["mail", "Post-booking changes are chased", "the buyer may not know when price or terms moved.", "Today"]], n: "" },
      { t: "Revalidate what changed, preserve what did not", sh: { f: ["sales", "d365", "buyer", "sap", "kin"], h: ["d365"], fl: [["sales", "d365", "f", "Scope + configuration"], ["d365", "kin", "f", "Revised slot"], ["d365", "sap", "f", "Order change"], ["d365", "buyer", "f", "Changed commercial commitment"]] },
        b: [["gear", "Govern package and quote changes", "affected approvals and supply commitments are rechecked.", "Rules"],
            ["link", "Book against the revised commercial chain", "the transaction and roll-up remain linked without duplicate value.", "Integration"],
            ["users", "Notify the buyer when needed", "a price-changing order waits for confirmation of the PO change.", "Person"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "buyer", "sap", "kin"], h: ["buyer"] },
        b: [["eye", "Continuity through the change", "scope, quote, slot and booking stay connected.", ""],
            ["eye", "No-price change", "validation reruns while the booking stands without unnecessary customer notification.", ""],
            ["eye", "Price-changing order", "the buyer is notified and the booking is held pending confirmation.", ""]], n: "This scene includes booking before the two post-booking changes. It is not complete at quote re-approval." }
    ]),
    story("s1.6b", "Act I", "1.4b", "Change the forecast once; align supply and finance", "Sales Rep", SC, [
      { t: "The forecast is typed three times", sh: { f: ["sales", "kin", "wd"], fl: [["sales", "kin", "p", "Re-entered"], ["sales", "wd", "p", "Re-entered"]] },
        b: [["doc", "Re-entered", "in Kinaxis for demand and Workday Adaptive for revenue.", "Today"],
            ["clock", "Forecast latency", "planning sees a change days after sales does.", "Today"],
            ["alert", "No trail", "what was published, and when, isn't on the opportunity.", "Today"]], n: "Forecast latency is one of the POC measures." },
      { t: "Change it once, publish to both", sh: { f: ["d365", "kin", "wd"], h: ["d365"], fl: [["d365", "kin", "f", "Firm demand"], ["d365", "wd", "f", "Commit revenue"]] },
        b: [["gear", "Forecast category", "Lam's Upside and Commit map to D365 categories.", "Rules"],
            ["link", "Publish", "firm demand to Kinaxis and revenue to Workday Adaptive.", "Integration"],
            ["doc", "History", "timestamped publications on the opportunity.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "kin", "wd"], h: ["kin", "wd"] },
        b: [["eye", "One category change", "saving the rep's decision triggers publication automatically.", ""],
            ["eye", "Two planning views updated", "Kinaxis receives demand; Workday Adaptive receives revenue.", ""],
            ["eye", "Visible publication history", "the category, timestamps and integration results remain on the opportunity.", ""]], n: "There is no separate manual Publish step in this flow." }
    ]),
    story("s1.4c", "Act I", "1.4c", "Plan early without losing commercial lineage", "Sales Manager", SC, [
      { t: "Planning loses sight of where demand came from", sh: { f: ["sales", "d365", "kin", "wd"], fl: [["sales", "kin", "p", "Unlinked demand"]] },
        b: [["chart", "Forecasts are reconciled offline", "planning placeholders can be confused with real customer demand.", "Today"],
            ["clock", "Prospect demand waits too long", "supply cannot see a pursuit until onboarding is complete.", "Today"],
            ["layers", "Lineage is hard to follow", "strategy, quotes and orders need manual matching.", "Today"]], n: "" },
      { t: "Connect early planning to the commercial source", sh: { f: ["sales", "d365", "kin", "wd", "mdm"], h: ["d365"], fl: [["d365", "kin", "f", "Prospect demand"], ["d365", "wd", "f", "Forecast"], ["mdm", "d365", "f", "Customer status"]] },
        b: [["chart", "Forecast from the transaction", "planning placeholders remain distinguishable.", "Rules"],
            ["link", "Prospect slot and forecast activity", "supply planning can start while MDM onboarding proceeds.", "Integration"],
            ["layers", "Trace the chain", "quotes, bookings and orders retain their strategic parent.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "kin", "wd", "mdm"], h: ["d365"] },
        b: [["eye", "Demand with a source", "the opportunity's category reaches the planning systems.", ""],
            ["eye", "Early planning, unchanged controls", "a prospect slot is not permission to release a quote or book.", ""],
            ["eye", "End-to-end lineage", "the account view connects strategy through to booked orders.", ""]], n: "" }
    ]),
    story("s1.5a", "Act I", "1.5a", "Approve the volume agreement before individual tools exist", "BD / Approvers", SC, [
      { t: "Volume commitments are managed outside the releases", sh: { f: ["sales", "buyer", "d365"], fl: [["buyer", "sales", "p", "Agreement spreadsheet"]] },
        b: [["doc", "Terms live apart from the tools", "each release needs the agreement interpreted again.", "Today"],
            ["clock", "Approvals wait for individual quotes", "the broader commercial commitment is not governed first.", "Today"],
            ["chart", "Consumption is reconciled later", "remaining volume and value are not immediately clear.", "Today"]], n: "" },
      { t: "Make the agreement the governed commercial baseline", sh: { f: ["sales", "buyer", "d365", "sap", "kin", "wd"], h: ["d365"], fl: [["sales", "d365", "f", "Approved agreement"], ["d365", "sap", "f", "Release booking"]] },
        b: [["users", "Agreement-level approval", "approve volumes, ranges, margin and term before tools or quotes exist.", "Person"],
            ["layers", "Linked releases", "each tool gets its transaction and quote under the agreed terms.", "Rules"],
            ["chart", "Visible consumption", "forecast, booked and remaining commitments update from releases.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365", "sap"], h: ["d365"] },
        b: [["eye", "Commercial approval first", "the agreement stands independently of individual tool definitions.", ""],
            ["eye", "A controlled release", "quotes are held until the agreement permits customer commitment.", ""],
            ["eye", "The agreement being consumed", "booked releases reduce remaining volume without re-entry.", ""]], n: "The next scene focuses on a separate release outside approved agreement terms." }
    ]),
    story("s1.6c", "Act I", "1.5b", "Enforce agreement terms at release, not invoicing", "Order Manager", SC, [
      { t: "Out-of-terms releases slip through", sh: { f: ["buyer", "sales", "sap"], fl: [["buyer", "sap", "p", "Booked anyway"]], m: [["sales", "p", "Re-approve everything?"]] },
        b: [["alert", "Found late", "a release outside the agreed discount surfaces at invoicing.", "Today"],
            ["mail", "Chased by email", "someone works out the math and finds the approvers.", "Today"],
            ["clock", "Whole agreement re-approved", "even for one release.", "Today"]], n: "" },
      { t: "Hold, compute, ask only who's affected", sh: { f: ["buyer", "agents", "d365", "sales", "sap"], h: ["agents"], fl: [["buyer", "agents", "ai", "Release PO"], ["agents", "sales", "f", "Exception"], ["sales", "d365", "ok", "Approved"], ["d365", "sap", "f", "Booked"]] },
        b: [["spark", "The agent reads the PO", "and holds it: price outside VPA-5001 terms.", "AI"],
            ["gear", "Exception on the agreement", "26.4% vs. 24% max; BD and Financial ADM asked, Treasury kept.", "Rules"],
            ["link", "Approval re-queues the PO", "booked against the VPA and released to SAP.", "Integration"]], n: "The discount math is code, not the model." },
      { t: "Watch for", sh: { f: ["agents", "d365", "sales", "sap"], h: ["sales"], m: [["agents", "p", "Held: 26.4%"]] },
        b: [["eye", "A reasoned hold", "the release discount exceeds the agreement's approved range.", ""],
            ["eye", "A scoped exception", "only affected approvers decide; the agreement itself stays Approved.", ""],
            ["eye", "Automatic resumption", "approval re-queues the PO and updates agreement consumption after booking.", ""]], n: "" }
    ]),

    /* ---------------- ACT II ---------------- */
    story("a2", "Act II", "II", "Beyond the new tool", "Sales Ops · Order Manager", ACT, [
      { t: "Not every deal is a new tool", sh: { f: ["sales", "d365", "fab", "buyer"], h: ["tool"] },
            b: [["refresh", "Reliant", "refurbished tools, priced from the new list.", ""],
                ["wrench", "Upgrades", "configured against a tool already in the fab.", ""],
                ["box", "Evaluations and software", "zero-value POs, license keys and subscriptions.", ""]], n: "One governed commercial flow, adapted to each transaction type." },
      { t: "Each variant has its own workaround", sh: { f: ["sales", "d365", "sap", "tc"], fl: [["sales", "sap", "p", "Spreadsheet price"], ["tc", "sales", "p", "As-shipped only"]], m: [["sales", "p", "Separate apps"]] },
            b: [["link", "Spreadsheets and unlinked apps", "for refurbished, eval and software deals.", "Today"],
                ["alert", "Upgrades checked as shipped", "not as the tool is maintained today.", "Today"],
                ["clock", "Keys and renewals after the fact", "set up by hand after booking.", "Today"]], n: "Spreadsheets/unlinked apps for variants is a POC measure." },
      { t: "Same flow; the transaction type changes the rules", sh: { f: ["sales", "d365", "agents", "sap", "tc"], h: ["d365"], fl: [["d365", "sap", "f", "SAP VC"], ["tc", "sap", "f", "As-maintained BOM"], ["agents", "d365", "ai", "PO agent"]] },
            b: [["layers", "One opportunity, quote and PO agent", "the type switches pricing, gates and booking.", "Rules"],
                ["link", "As-maintained BOM", "SAP VC reads Teamcenter for upgrades.", "Integration"],
                ["shield", "Guardrails", "decide when a revision needs re-approval, and by whom.", "Rules"]], n: "Say it: same opportunity, same quote, same PO agent; the transaction type changes the rules, not the process." },
      { t: "Different commercial models, the same control", sh: { f: ["sales", "d365", "sap", "tc", "buyer"] },
            b: [["flag", "2.1–2.2", "Reliant pricing; upgrade against the as-maintained installed base.", ""],
                ["flag", "2.3–2.4", "evaluation tool to buy-out; software keys and renewal at booking.", ""],
                ["flag", "2.5", "quote revision inside vs. outside the approved guardrails.", ""]], n: "These variants share the customer hierarchy. Scene 2.5a uses the current primary quote from Scenario 1; do not assume fixed versions or totals, or reset between scenarios." }
    ]),
    story("s2.1", "Act II", "2.1a", "Sell a reused tool through the same governed flow", "Sales Ops", SC, [
      { t: "Refurbished prices are worked out offline", sh: { f: ["sales", "sap"], fl: [["sales", "sap", "p", "Manual price"]] },
            b: [["tag", "Priced in a spreadsheet", "from the new list, by hand.", "Today"],
                ["alert", "Hard to explain", "the source of the target price isn't on the quote.", "Today"],
                ["doc", "Separate process", "from new-tool quotes.", "Today"]], n: "" },
      { t: "The refurbished attribute switches the method", sh: { f: ["d365", "sap", "kin", "wd"], h: ["d365"], fl: [["d365", "sap", "f", "SAP VC"], ["sap", "d365", "ok", "Reliant price"]] },
            b: [["link", "Same SAP VC check", "the build is validated as usual.", "Integration"],
                ["gear", "Reliant pricing", "50% of new list plus recertification.", "Rules"],
                ["doc", "Explainable", "the line keeps list, target and the target-price source.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap"], h: ["sap"], m: [["d365", "ok", "6.0M, 49% below new"]] },
            b: [["eye", "An explainable Reliant price", "refurbished attributes select the right pricing method.", ""],
                ["eye", "The normal slot and booking controls", "reused equipment does not need a separate sales application.", ""],
                ["eye", "Preserved lineage", "original and new fab context, forecast and booked value remain linked.", ""]], n: "" }
    ]),
    story("s2.1b", "Act II", "2.1b", "Count reused tools correctly in the demand plan", "Sales Ops", SC, [
      { t: "Variant workarounds distort the tool requirement", sh: { f: ["sales", "d365", "kin"], fl: [["sales", "kin", "p", "Gross tool demand"]] },
        b: [["gear", "Rules are scattered", "transaction requirements are interpreted differently by each team.", "Today"],
            ["layers", "Reuse is missed", "factory demand still includes tools already available elsewhere.", "Today"],
            ["doc", "Demand needs a spreadsheet", "application, node and quarter are reconciled manually.", "Today"]], n: "" },
      { t: "Maintain the variant rules and recompute net demand", sh: { f: ["sales", "d365", "kin"], h: ["d365"], fl: [["sales", "d365", "f", "Variant rules"], ["d365", "kin", "ok", "Net requirement"]] },
        b: [["gear", "Transaction-type requirements", "required information and release gates are maintained as data.", "Rules"],
            ["layers", "Net of reuse", "Reliant tools reduce the remaining new-tool requirement.", "Rules"],
            ["chart", "A planning-ready result", "demand remains grouped by application, node and quarter.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365", "kin"], h: ["d365"] },
        b: [["eye", "Rules Lam can maintain", "different transaction types do not mean separate applications.", ""],
            ["eye", "Reuse reflected in the requirement", "available tools reduce new demand.", ""],
            ["eye", "One explainable demand calculation", "Sales and supply can see what changed and why.", ""]], n: "" }
    ]),
    story("s2.2", "Act II", "2.2a", "Sell only upgrades that fit the tool as maintained", "Sales Ops", SC, [
      { t: "Upgrades are checked against the wrong build", sh: { f: ["sales", "tc", "fab"], h: ["tool"], fl: [["tc", "sales", "p", "As-shipped"]], m: [["tool", "p", "Record out of date"]] },
            b: [["alert", "As-shipped configuration", "field changes since shipment are missed.", "Today"],
                ["box", "Wrong option sold", "an incompatible kit is found at install.", "Today"],
                ["doc", "Installed base drifts", "nobody notices the record is stale.", "Today"]], n: "" },
      { t: "Configure against the tool as it is today", sh: { f: ["d365", "sap", "tc", "fab"], h: ["tool", "tc"], fl: [["d365", "sap", "f", "SAP VC"], ["tc", "sap", "f", "As-maintained BOM"], ["d365", "fab", "ok", "Steward task"]] },
            b: [["link", "Teamcenter BOM", "SAP VC reads the as-maintained BOM.", "Integration"],
                ["gear", "Incompatible options locked", "and the quote is held.", "Rules"],
                ["users", "Steward confirms", "a task goes to the IB data steward; nothing is overwritten.", "Person"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap", "tc", "fab"], h: ["tool"], m: [["sap", "p", "HT ESC: locked"], ["tc", "ok", "Rev D, FCO-2026-114"]] },
            b: [["eye", "A compatibility decision based on today's tool", "incompatible options are locked.", ""],
                ["eye", "A person resolves stale data", "the steward confirms the installed-base correction before recheck.", ""],
                ["eye", "A linked sold upgrade", "booking creates the child asset and entitlement; installation changes the parent build.", ""]], n: "Configured upgrades and kits follow their own slot and order rules. Do not equate selling the upgrade with installing it." }
    ]),
    story("s2.3", "Act II", "2.3a", "Book an evaluation at zero without bypassing release gates", "Order Manager", SC, [
      { t: "Evaluations run outside the order flow", sh: { f: ["buyer", "sales", "sap"], fl: [["buyer", "sales", "p", "Zero-value PO"]], m: [["sales", "p", "Tracked on the side"]] },
            b: [["doc", "Zero-value POs", "don't fit the normal booking.", "Today"],
                ["alert", "Release gates by memory", "shipping approval and acceptance tracked separately.", "Today"],
                ["refresh", "Buy-out re-keyed", "the sale is entered again from scratch.", "Today"]], n: "" },
      { t: "One intake path, evaluation-specific release controls", sh: { f: ["buyer", "agents", "d365", "sap"], h: ["d365"], fl: [["buyer", "agents", "ai", "Eval PO"], ["agents", "d365", "f", "Booked at 0"], ["d365", "sap", "f", "Evaluation order"]] },
            b: [["spark", "PO agent reads the eval PO", "it books at zero; release waits for shipping approval.", "AI"],
                ["gear", "Release gates", "booking, validation and shipping approval.", "Rules"],
                ["link", "No-charge evaluation order", "SAP release stays linked to the recorded gates.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap"], h: ["d365"], m: [["d365", "ok", "Zero-value evaluation"]] },
            b: [["eye", "A real booking at zero value", "the evaluation remains Lam-owned.", ""],
                ["eye", "A visible release hold", "booking does not substitute for shipping approval.", ""],
                ["eye", "Release after the gates", "the no-charge SAP order is traceable to the evaluation.", ""]], n: "This scene proves zero-value booking and controlled release. Buy-out and return are demonstrated in Scene 2.3b." }
    ]),
    story("s2.3b", "Act II", "2.3b", "Control the evaluation through buy-out or return", "Order Manager", SC, [
      { t: "Evaluations disappear into side lists", sh: { f: ["sales", "fab", "sap"], fl: [["sales", "fab", "p", "Chase evaluation outcome"]] },
        b: [["clock", "Windows expire unnoticed", "extensions and overdue risk do not reach the forecast.", "Today"],
            ["users", "Gates depend on sequence", "different approval timing creates manual workarounds.", "Today"],
            ["doc", "Outcomes are re-entered", "ownership, returns and buy-out revenue lose the original evaluation trail.", "Today"]], n: "" },
      { t: "Track independent gates, dates and commercial outcomes", sh: { f: ["sales", "agents", "d365", "sap", "fab", "kin", "wd"], h: ["d365"], fl: [["sales", "d365", "f", "Gates + acceptance"], ["agents", "d365", "ai", "Buy-out PO"], ["d365", "sap", "f", "Sale or return"]] },
        b: [["gear", "Independent gate records", "release waits for the required conditions, in any order.", "Rules"],
            ["users", "Visible acceptance and window decisions", "declines, extensions and overdue risk affect the evaluation.", "Person"],
            ["link", "A controlled outcome", "return follows its own trail; buy-out requires acceptance evidence and a second booking pass.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap", "fab"], h: ["d365"] },
        b: [["eye", "Decisions reflected in the forecast", "a declined or overdue evaluation cannot look like firm demand.", ""],
            ["eye", "Return and buy-out remain distinct", "each has its own evidence and ownership outcome.", ""],
            ["eye", "A buy-out booked once", "a repeat intake does not duplicate the sale or roll-up.", ""]], n: "Use the dedicated EV-23469 buy-out chain and its actual value, not the older 23464 example. No broad reset between scenes." }
    ]),
    story("s2.4", "Act II", "2.4a", "Clear Legal, then create licenses and renewal at booking", "Order Manager", SC, [
      { t: "Software is set up after the order", sh: { f: ["buyer", "sales", "sap"], fl: [["sales", "sap", "p", "Keys requested later"]] },
            b: [["clock", "Keys requested after booking", "by email to licensing.", "Today"],
                ["alert", "Renewals remembered", "or missed.", "Today"],
                ["map", "Fab code as ship-to", "a software PO confuses shipping.", "Today"]], n: "" },
      { t: "Booking creates the keys and the renewal", sh: { actor: "buyer", f: ["buyer", "agents", "d365", "sap"], h: ["d365"], fl: [["buyer", "agents", "ai", "Portal PO"], ["d365", "sap", "f", "Software order"], ["sap", "d365", "ok", "License keys"]] },
            b: [["users", "Legal clears non-standard terms", "the held PO re-queues automatically after approval.", "Person"],
                ["link", "License keys from SAP", "for the subscription term.", "Integration"],
                ["gear", "Renewal created at booking", "with the uplift and close date.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap"], h: ["d365"], m: [["d365", "ok", "Renewal 24567"]] },
            b: [["eye", "The Legal hold first", "the agent does not book around a customer redline.", ""],
                ["eye", "No physical fulfillment", "software follows its own order and license rules.", ""],
                ["eye", "Renewal pipeline created immediately", "term, uplift and dates come from the sold subscription.", ""]], n: "The held decision and later booking are separate agent decisions. Booking resumes after Legal approval; it is not an approval-free path." }
    ]),
    story("s2.4b", "Act II", "2.4b", "Govern subscription discounts and lifecycle together", "Software PM / Order Manager", SC, [
      { t: "Software approvals and fulfillment are separate hand-offs", sh: { f: ["sales", "d365", "sap"], fl: [["sales", "sap", "p", "Separate license request"]] },
        b: [["tag", "Discount decisions lack a common route", "tiers are interpreted outside the quote.", "Today"],
            ["doc", "Custom terms lose their review", "commercial approval is confused with Legal clearance.", "Today"],
            ["clock", "Renewal setup happens later", "sold coverage and the next term can drift apart.", "Today"]], n: "" },
      { t: "Use software rules within the shared commercial platform", sh: { f: ["sales", "d365", "sap"], h: ["d365"], fl: [["d365", "sales", "f", "Tier approval"], ["d365", "sap", "f", "Software order"], ["sap", "d365", "ok", "Keys + entitlement"]] },
        b: [["users", "Tier-based discount approval", "the software approver reviews the applicable exception.", "Person"],
            ["gear", "Separate Legal and release controls", "non-standard terms and no-slot fulfillment follow their own rules.", "Rules"],
            ["link", "Booking carries the term forward", "license keys, entitlement and renewal remain connected.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365", "sap"], h: ["d365"] },
        b: [["eye", "The right discount approver", "a maintained tier determines who is asked.", ""],
            ["eye", "No artificial manufacturing slot", "software orders follow the subscription release rule.", ""],
            ["eye", "One subscription lineage", "the sold term connects its keys, entitlement and renewal.", ""]], n: "" }
    ]),
    story("s2.5", "Act II", "2.5a", "Keep valid approvals when the quote changes", "Sales Ops / Approvers", SC, [
      { t: "Every revision restarts approval", sh: { f: ["sales", "d365"], m: [["sales", "p", "All approvers again"]] },
            b: [["clock", "Any change, full chain", "even a higher price.", "Today"],
                ["mail", "Approvers don't see what changed", "since they last approved.", "Today"],
                ["alert", "Which version booked?", "isn't always clear.", "Today"]], n: "" },
      { t: "Guardrails decide who is asked", sh: { f: ["sales", "d365"], h: ["d365"], fl: [["d365", "sales", "ok", "Only Treasury"]] },
            b: [["shield", "An approval stays valid", "while its inputs are no worse: discount, margin, value, payment days.", "Rules"],
                ["gear", "Auto re-approval", "inside every guardrail, nobody is asked.", "Rules"],
                ["users", "Outside one guardrail", "only that role decides.", "Person"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365"], h: ["sales"], m: [["d365", "ok", "+100K: auto"], ["sales", "p", "Net 90: Treasury"]] },
            b: [["eye", "An inside-guardrail revision", "improved price can retain the existing approvals.", ""],
                ["eye", "An outside-guardrail request", "longer payment terms reach Treasury, not the whole chain.", ""],
                ["eye", "Versioned evidence", "the decision and selected primary remain traceable.", ""]], n: "Start from the current primary quote. Version numbers and deal totals depend on earlier scenes and are not the business promise." }
    ]),
    story("s2.5b", "Act II", "2.5b", "Carry material revisions through approval and supply", "Sales Ops / Approvers", SC, [
      { t: "Later negotiation disconnects approval from the order", sh: { f: ["sales", "d365", "kin", "sap"], fl: [["sales", "sap", "p", "Re-enter revised order"]] },
        b: [["clock", "Small changes restart everything", "unchanged decisions are needlessly repeated.", "Today"],
            ["alert", "Material changes slip through", "configuration or cost has moved since approval.", "Today"],
            ["layers", "Downstream records drift", "the slot and SAP order still describe the old version.", "Today"]], n: "" },
      { t: "Reopen only the controls affected by a material change", sh: { f: ["sales", "d365", "kin", "sap"], h: ["d365"], fl: [["d365", "sales", "f", "Affected approvers"], ["d365", "kin", "f", "Recommit slot"], ["d365", "sap", "f", "Change existing order"]] },
        b: [["gear", "Maintained tolerances and owners", "inside-guardrail changes re-approve automatically.", "Rules"],
            ["users", "Targeted re-approval", "negotiation and cost changes are checked against the approved baseline.", "Person"],
            ["link", "Configuration changes propagate", "SAP VC, slot and the existing order follow the revised version.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "d365", "kin", "sap"], h: ["d365"] },
        b: [["eye", "A second negotiation round", "the new change is assessed against what was actually approved.", ""],
            ["eye", "An explainable approval trail", "only affected roles are re-engaged.", ""],
            ["eye", "Changed, not duplicated", "the revised configuration reaches supply and the existing SAP order.", ""]], n: "" }
    ]),

    /* ---------------- ACT III ---------------- */
    story("a3", "Act III", "III", "Services contracts", "Account Manager · Services Ops · Services Finance", ACT, [
      { t: "Service is sold on the installed base", sh: { f: ["sales", "d365", "fab", "ice", "sap"], h: ["fab"] },
            b: [["shield", "Coverage per tool", "warranty and contracts across every tool in the fab.", ""],
                ["chart", "Results-based contracts", "the customer pays per RF-minute; Lam carries the cost.", ""],
                ["box", "Spares and renewals", "spares forecast contracts and renewals from tool health.", ""]], n: "" },
      { t: "Coverage and entitlements by hand", sh: { f: ["sales", "d365", "fab", "ice", "sap", "field"], fl: [["sales", "ice", "p", "Whole contract to Legal"], ["ice", "field", "p", "Entitlements keyed"]], m: [["fab", "p", "Who is covered?"]] },
            b: [["doc", "Coverage worked out tool by tool", "across warranty and contracts.", "Today"],
                ["alert", "Entitlements set up by hand", "after the contract is signed.", "Today"],
                ["refresh", "Renewals re-keyed", "from the old contract.", "Today"]], n: "Manual entitlement set-up is a POC measure." },
      { t: "Price, check, sign, activate", sh: { f: ["sales", "d365", "agents", "fab", "ice", "sap", "field"], h: ["d365"], fl: [["d365", "ice", "f", "Terms · e-sign"], ["d365", "sap", "f", "Service contract"], ["d365", "field", "ok", "Entitlements"], ["agents", "d365", "ai", "Proposal draft"]] },
            b: [["gear", "Contract engine", "coverage scan, cost models, sensitivity, Lam's approval rules.", "Rules"],
                ["link", "Icertis and SAP", "terms check and e-signature; SAP creates the service contract.", "Integration"],
                ["spark", "Deal desk proposal", "drafted by AI; the margin math and the route stay rules.", "AI"]], n: "Activation creates one entitlement per tool, the same ones Customer Service and Field Service use." },
      { t: "From coverage need to the next service term", sh: { f: ["sales", "d365", "fab", "ice", "sap"] },
            b: [["flag", "3.1", "from Account 360 to an activated service contract.", ""],
                ["flag", "3.2–3.3", "risk-priced results-based offers and spares forecasts carried through controlled contracting.", ""],
                ["flag", "3.4", "renewals from current coverage, pricing and tool health, not a copied contract.", ""]], n: "Customer self-service, negotiated changes and activation conditions each have their own scene and recap." }
    ]),
    story("s3.1", "Act III", "3.1a", "Turn coverage gaps into a governed service contract", "Account Manager", SC, [
      { t: "Which tools are covered?", sh: { f: ["sales", "fab", "ice"], h: ["fab"], fl: [["sales", "ice", "p", "Full legal review"]], m: [["fab", "p", "Spreadsheet of tools"]] },
            b: [["doc", "Coverage in spreadsheets", "warranty and contracts checked by hand.", "Today"],
                ["alert", "Double coverage", "new contracts overlap old ones.", "Today"],
                ["clock", "Every contract to Legal", "whatever changed.", "Today"]], n: "" },
      { t: "Scan, configure, check, activate", sh: { f: ["sales", "d365", "fab", "ice", "sap", "field"], h: ["d365"], fl: [["d365", "fab", "f", "Coverage scan"], ["d365", "ice", "f", "Terms check"], ["d365", "field", "ok", "Entitlements"]] },
            b: [["gear", "Coverage and bundle checks", "exclude ineligible tools, prevent overlap and price each tool's scope and dates.", "Rules"],
                ["spark", "Deal Desk drafts the value and risk story", "people review the recommendation; math and routing remain rules.", "AI"],
                ["users", "Distinct commitment checkpoints", "deal approval and Quote Approver release precede customer acceptance, signature and clean booking.", "Person"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "fab", "ice", "sap", "field"], h: ["fab"], m: [["field", "ok", "Coverage on agreed dates"]] },
            b: [["eye", "The right tools, scope and dates", "coverage scanning and co-terming avoid gaps and double coverage.", ""],
                ["eye", "A governed customer commitment", "approved terms flow through Icertis and SAP without re-keying.", ""],
                ["eye", "Activation is not immediate coverage", "entitlements follow clean booking and each agreed start date.", ""]], n: "Follow the generated services quote rather than a fixed quote number. Executed, activated and in-coverage are distinct states." }
    ]),
    story("s3.1b", "Act III", "3.1b", "Let customers see their own coverage without calling Lam", "Customer", SC, [
      { t: "Customers must ask Lam what is covered", sh: { f: ["fab", "sales", "field"], fl: [["fab", "sales", "p", "Coverage enquiry"]] },
        b: [["clock", "Answers need a manual lookup", "equipment and contract views are disconnected.", "Today"],
            ["doc", "Dates and status are unclear", "signed or future coverage can be mistaken for active coverage.", "Today"],
            ["shield", "Information must stay customer-specific", "a helpful assistant must not expose another company's records.", "Today"]], n: "" },
      { t: "Expose the governed service record through MyLam", sh: { actor: "buyer", f: ["fab", "d365", "field", "agents"], h: ["fab"], fl: [["d365", "fab", "ok", "Contracts + entitlements"], ["fab", "agents", "ai", "Company-scoped question"]] },
        b: [["eye", "Coverage by equipment", "contracts and entitlements show their dates and status.", "Rules"],
            ["link", "The same service data", "the customer view does not rely on a separately maintained coverage list.", "Integration"],
            ["shield", "Company-scoped access", "portal views and assistant answers respect the contact's customer.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["fab", "d365", "agents"], h: ["fab"] },
        b: [["eye", "Current cover and future cover distinguished", "a billable gap is not hidden by a signed future contract.", ""],
            ["eye", "Self-service contract visibility", "customers can see what covers each tool and until when.", ""],
            ["eye", "The customer boundary enforced", "another company's orders and equipment stay out of reach.", ""]], n: "" }
    ]),
    story("s3.2", "Act III", "3.2a", "Price the outcome and expose its downside risk", "Services Ops", SC, [
      { t: "Results-based risk is hard to see", sh: { f: ["sales", "d365"], m: [["sales", "p", "Margin by gut"]] },
            b: [["chart", "One margin number", "no low or high case.", "Today"],
                ["alert", "Cost of uptime unclear", "PMs, parts and labor priced separately.", "Today"],
                ["clock", "Every deal routed", "even the safe ones.", "Today"]], n: "" },
      { t: "Cost model, sensitivity and all applicable policies", sh: { f: ["sales", "d365"], h: ["d365"], fl: [["d365", "sales", "f", "Risk + regional approval"]] },
            b: [["gear", "Cost and value per feature", "PM consumables, PM labor, the Dextro cobot.", "Rules"],
                ["chart", "Sensitivity", "most likely, low case and high case margin.", "Rules"],
                ["shield", "Profitability and exception rules", "a safe low case can remove standard reviews, not regional or other applicable controls.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sales"], h: ["d365"], m: [["d365", "ok", "Downside risk visible"], ["sales", "p", "Regional policy still applies"]] },
            b: [["eye", "Costs and value per feature", "usage assumptions drive low, likely and high margins.", ""],
                ["eye", "Policy-aware approval", "the large APAC deal still requires regional VP review.", ""],
                ["eye", "A negotiated lower rate", "worse downside exposure brings the relevant service approvers back in.", ""]], n: "The active APAC rule adds Services VP approval above $5M. Low-case margin at or above 10% does not mean no approval cards when an exception rule applies." }
    ]),
    story("s3.2b", "Act III", "3.2b", "Carry a results-based offer into the signed agreement", "Services Sales", SC, [
      { t: "The service model is rebuilt at each hand-off", sh: { f: ["sales", "d365", "ice", "sap"], fl: [["sales", "ice", "p", "Re-enter agreed scope"]] },
        b: [["doc", "Coverage need and quote are disconnected", "tools, dates and usage terms get re-entered.", "Today"],
            ["tag", "The model loses its commercial context", "agreed price and scope can drift before signature.", "Today"],
            ["clock", "Approval evidence is chased", "contracting cannot easily see what was approved.", "Today"]], n: "" },
      { t: "Build the agreement from the reviewed results-based quote", sh: { f: ["sales", "d365", "ice", "sap"], h: ["d365"], fl: [["d365", "sales", "f", "Approval + release"], ["d365", "ice", "f", "Accepted terms"], ["ice", "sap", "f", "Contract references"]] },
        b: [["gear", "Coverage becomes a priced offer", "the selected tools and cost model remain on the quote.", "Rules"],
            ["users", "Approve, release and accept", "each commercial checkpoint retains its decision.", "Person"],
            ["link", "Assemble the signed agreement", "Icertis and SAP receive the accepted terms without re-keying.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "ice", "sap"], h: ["ice"] },
        b: [["eye", "Model and offer stay together", "scope, dates and usage price are reviewable.", ""],
            ["eye", "Customer commitment after approval", "release and acceptance are explicit.", ""],
            ["eye", "A linked signed agreement", "the next scene governs redlines and activation conditions.", ""]], n: "Do not recap active coverage here merely because the contract is signed." }
    ]),
    story("s3.2c", "Act III", "3.2c", "Re-approve redlines and activate only when conditions are met", "Legal / Services Ops", SC, [
      { t: "A signature can hide an unapproved late change", sh: { f: ["sales", "ice", "d365", "field"], fl: [["ice", "d365", "p", "Negotiated redline"]] },
        b: [["alert", "Terms change after approval", "the signed document may no longer match the reviewed deal.", "Today"],
            ["clock", "Activation relies on a reminder", "signature is mistaken for permission to start coverage.", "Today"],
            ["doc", "Booking evidence is separate", "a missing or mismatched PO is noticed too late.", "Today"]], n: "" },
      { t: "Treat redlines and activation as controlled events", sh: { f: ["sales", "ice", "d365", "field", "sap"], h: ["d365"], fl: [["ice", "d365", "f", "Changed terms"], ["d365", "sales", "f", "Legal re-approval"], ["d365", "field", "ok", "Coverage on agreed dates"]] },
        b: [["users", "Negotiated change reopens approval", "Legal clearance is required before re-signature.", "Person"],
            ["link", "Icertis execution respects the hold", "the revised contract stays linked to the decision.", "Integration"],
            ["gear", "Configurable activation trigger", "a matching PO and clean booking are required when PO-triggered activation is chosen.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["sales", "ice", "d365", "field"], h: ["d365"] },
        b: [["eye", "A real re-signature hold", "execution cannot jump past the reopened approval.", ""],
            ["eye", "Conditions checked before activation", "the PO references the contract and accepted amount.", ""],
            ["eye", "A complete audit chain", "redline, approval, execution, booking and coverage dates stay connected.", ""]], n: "" }
    ]),
    story("s3.3", "Act III", "3.3a", "Build spares demand from actual consumption", "Services Sales", SC, [
      { t: "Spares contracts are priced from spreadsheets", sh: { f: ["sales", "sap", "spares"], fl: [["sap", "sales", "p", "Export"]] },
            b: [["doc", "Consumption exported", "from SAP into a spreadsheet.", "Today"],
                ["alert", "Superseded parts missed", "history splits across old and new numbers.", "Today"],
                ["tag", "Missing prices", "found after the contract is signed.", "Today"]], n: "" },
      { t: "Forecast from actual consumption", sh: { f: ["d365", "sap", "spares"], h: ["sap"], fl: [["sap", "d365", "f", "12 months goods issues"], ["d365", "spares", "ok", "Consignment"]] },
            b: [["link", "SAP consumption history", "for the customer's tools.", "Integration"],
                ["gear", "Forecast and flags", "supersession roll-in, not-a-spare, no-price.", "Rules"],
                ["doc", "Price schedule", "PN, price, quantity per year, consignment, into the contract.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "sap", "spares"], h: ["spares"], m: [["d365", "ok", "Consumption-based forecast"]] },
            b: [["eye", "An explainable forecast", "history, uplift and consuming tools support the quantities.", ""],
                ["eye", "Exceptions before commitment", "part transitions, eligibility and missing prices are visible.", ""],
                ["eye", "A reviewable commercial model", "forecast lines show current value, margin and customer savings.", ""]], n: "This isolated working quote builds the forecast, not an activated agreement. Read current prices and flags; a part priced in another scene can change the total." }
    ]),
    story("s3.3b", "Act III", "3.3b", "Turn a spares forecast into usable contract coverage", "BD / Spares Planner", SC, [
      { t: "The forecast does not automatically become contract coverage", sh: { f: ["sales", "spares", "ice", "sap"], fl: [["sales", "ice", "p", "Rebuild forecast as contract"]] },
        b: [["doc", "Customer parts lists need interpretation", "unknown parts can acquire guessed demand or prices.", "Today"],
            ["clock", "Contracting repeats the work", "approved forecast terms are re-entered at signature.", "Today"],
            ["alert", "Coverage is assumed too early", "a quote is treated as an entitlement before booking and activation.", "Today"]], n: "" },
      { t: "Validate the parts and carry the accepted offer forward", sh: { f: ["sales", "d365", "spares", "ice", "sap", "wd"], h: ["d365"], fl: [["sap", "d365", "f", "Parts + history"], ["d365", "ice", "f", "Accepted offer"], ["d365", "spares", "ok", "Activated entitlement"]] },
        b: [["gear", "Customer scope, SAP demand", "uploaded parts identify what to consider; consumption determines the forecast.", "Rules"],
            ["users", "Reviewed customer commitment", "approvals, release and acceptance precede contracting.", "Person"],
            ["link", "PO-triggered booking and activation", "the signed agreement and spares entitlement retain accepted-quote lineage.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "spares", "ice", "sap"], h: ["spares"] },
        b: [["eye", "Unknown parts flagged, not invented", "the customer list and SAP evidence stay visible.", ""],
            ["eye", "A separate commercial chain", "this offer does not alter the earlier forecast-building example.", ""],
            ["eye", "Usable coverage after the checks", "agreement, SAP documents and entitlement trace to the accepted quote.", ""]], n: "Use the generated agreement and accepted value. A clean booking and the configured activation condition must precede entitlement creation." }
    ]),
    story("s3.4", "Act III", "3.4a", "Renew from actual usage and protect the price band", "Services Ops", SC, [
      { t: "Renewals start from a blank page", sh: { f: ["sales", "fab", "d365"], fl: [["sales", "d365", "p", "Re-keyed"]] },
            b: [["refresh", "Re-keyed", "from the old contract.", "Today"],
                ["alert", "Priced without tool health", "usage and wear aren't considered.", "Today"],
                ["clock", "No price band", "every renewal routed.", "Today"]], n: "" },
      { t: "Generated from the contract and the tools", sh: { f: ["d365", "fab", "ice", "sales"], h: ["fab"], fl: [["fab", "d365", "f", "Health & usage"], ["d365", "ice", "f", "Terms check"], ["d365", "sales", "ok", "Inside band"]] },
            b: [["gear", "Generate Renewal", "usage, tool health, price list plus escalator.", "Rules"],
                ["shield", "Approval band", "inside-band pricing and a safe low case can auto-approve, subject to all applicable policies.", "Rules"],
                ["link", "Icertis terms check", "on the renewal.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "fab", "sales"], h: ["fab"], m: [["d365", "ok", "$0.2575, band $0.24–0.28"]] },
            b: [["eye", "A renewal linked to the source contract", "tool health, usage and the agreed escalator inform the offer.", ""],
                ["eye", "Inside-band pricing", "the low-case margin and all applicable policies determine approval.", ""],
                ["eye", "Outside-band negotiation", "the price exception and downside exposure reach the relevant approvers.", ""]], n: "The renewal cannot be generated twice for the same source term. This scene does not yet activate a renewed contract." }
    ]),
    story("s3.4b", "Act III", "3.4b", "Renew the right fleet coverage at current terms", "Services Sales", SC, [
      { t: "Copying last year's contract preserves the wrong scope", sh: { f: ["sales", "fab", "d365", "ice"], fl: [["sales", "ice", "p", "Copy old coverage"]] },
        b: [["layers", "The fleet has changed", "warranties end and customers add or remove services.", "Today"],
            ["tag", "Old prices outlive their agreement", "expired bands and changed tool health are missed.", "Today"],
            ["clock", "Dates need manual alignment", "different start dates make proration and coverage difficult to reconcile.", "Today"]], n: "" },
      { t: "Generate a renewal for the coverage the customer now needs", sh: { f: ["sales", "fab", "d365", "ice", "wd", "field"], h: ["d365"], fl: [["fab", "d365", "f", "Current fleet + health"], ["d365", "wd", "f", "Renewed demand"], ["d365", "ice", "f", "Renewal terms"], ["d365", "field", "ok", "Dated coverage"]] },
        b: [["gear", "Reassess scope and prices", "add tools, remove services and apply current rates and health adjustments.", "Rules"],
            ["users", "Govern the renewed commitment", "regional approvals, release and customer acceptance remain explicit.", "Person"],
            ["link", "Align and activate coverage", "co-terming, proration, booking and entitlement dates follow the renewed scope.", "Integration"]], n: "" },
      { t: "Watch for", sh: { f: ["d365", "fab", "ice", "field"], h: ["field"] },
        b: [["eye", "More than a copied contract", "each line explains its coverage period, scope and current price.", ""],
            ["eye", "Forecast and commercial decisions aligned", "the approved renewal drives the next term.", ""],
            ["eye", "Coverage on the correct dates", "clean booking and activation create entitlements for the renewed fleet.", ""]], n: "Recheck Account 360 as of the renewal period. Future-dated added-tool coverage must not be described as already active today." }
    ]),

    /* ---------------- ACT IV ---------------- */
    story("a4", "Act IV", "IV", "Spares", "Spares CSR · Pricing · Order admin", ACT, [
      { t: "The spares mailbox at 7 AM", sh: { f: ["buyer", "sales", "spares", "fab"], h: ["buyer"], m: [["buyer", "p", "10 new emails"]] },
        b: [["mail", "POs in every shape", "tables in the body, Excel, a part described in words.", ""],
                ["alert", "Machine down", "one fab needs a pump tomorrow.", ""],
                ["doc", "Questions and changes", "a technical question, a forward, a change to an open order.", ""]], n: "" },
      { t: "A CSR keys every one into SAP", sh: { f: ["buyer", "sales", "sap", "kin", "spares"], fl: [["buyer", "sales", "p", "Read by hand"], ["sales", "sap", "p", "Keyed into SAP"], ["sales", "kin", "p", "Supply by phone"]] },
        b: [["doc", "Manual entry", "each email becomes an SAP order by hand.", "Today"],
                ["shield", "Entitlement looked up", "per customer and part.", "Today"],
                ["mail", "Exceptions chased", "missing prices and supply shortfalls by email.", "Today"]], n: "Manual entitlement lookup and spares exceptions are POC measures." },
      { t: "The Spares Intake agent works the inbox", sh: { f: ["buyer", "agents", "d365", "sap", "kin", "spares"], h: ["agents"], fl: [["buyer", "agents", "ai", "Emails"], ["agents", "d365", "ai", "Cases"], ["d365", "sap", "f", "Orders"], ["d365", "kin", "f", "Supply"], ["sap", "spares", "ok", "Ship"]] },
        b: [["spark", "Reads each email", "sender, part, ship-to; answers only from governed knowledge; asks for what's missing.", "AI"],
                ["gear", "Entitlement, price, supply policy", "superseded parts, machine-down urgency, pricing exceptions.", "Rules"],
                ["users", "CSR has the last word", "accept, modify or reject, with a reason kept.", "Person"]], n: "Spares Intake (A04), technical answers (A09) and clarification emails (A05) are model-backed. Exception resolution is still rules." },
      { t: "Four beats", sh: { f: ["buyer", "agents", "d365", "sap", "kin", "spares", "field"] },
        b: [["flag", "4.1", "email to order: ten emails, one run.", ""],
                ["flag", "4.2", "exceptions: typed, routed to an owner, resumed.", ""],
                ["flag", "4.3", "a field engineer orders from the work order.", ""],
                ["flag", "4.4–4.5", "order change and supply: a lateral transfer.", ""]], n: "" }
    ]),
    story("s4.1", "Act IV", "4.1", "Email to order", "Spares CSR ? Customer buyer", SC, [
      { t: "Every spares email is keyed by hand", sh: { f: ["buyer", "sales", "sap", "tc", "spares"], fl: [["buyer", "sales", "p", "Email ? PDF ? Excel"], ["sales", "sap", "p", "Keyed into SAP"], ["sales", "tc", "p", "Part looked up"], ["sales", "spares", "p", "Stock by phone"]], m: [["buyer", "p", "Where's my order?"]] },
        b: [["doc", "Keyed from every format", "PO tables, PDF and Excel attachments, parts described in words.", "Today"],
                ["alert", "Checked in four places", "customer, part status, entitlement and stock, each in its own system.", "Today"],
                ["mail", "Status by email", "the buyer chases the commit date and the tracking number.", "Today"]], n: "" },
      { t: "Email in, SAP order and acknowledgment out", sh: { f: ["buyer", "agents", "d365", "mdm", "sap", "ice", "tc", "spares"], h: ["agents", "d365"],
          fl: [["buyer", "agents", "ai", "Email + attachment"], ["agents", "d365", "ai", "Case"], ["mdm", "d365", "f", "Sender ? ship-to"], ["tc", "d365", "f", "Part ? successor"], ["ice", "d365", "f", "Contract terms"], ["spares", "d365", "f", "Stock"], ["d365", "sap", "f", "Entitlement + order"], ["d365", "buyer", "ok", "Ack ? commit ? tracking"]] },
        b: [["spark", "The agent reads it", "email body, PDF or Excel: sender, ship-to, parts; described parts resolved from the tool's configuration.", "AI"],
                ["link", "One case calls the systems of record", "MDM customer, Teamcenter part data, Icertis terms, Servigistics stock, SAP entitlement and order.", "Integration"],
                ["gear", "Rules decide, the CSR approves", "superseded ? successor, duplicates, FRU, MDM plant extension, price tolerance; a reason kept on every override.", "Rules"]], n: "Same agent on the inbox run (EM-01..10 ? SP-41xx) and on the Spares Intake Desk (EM-11+ ? SP-40xx). The buyer sees the result in MyLam." },
      { t: "Watch for", sh: { f: ["buyer", "agents", "d365", "mdm", "sap", "tc", "spares"], h: ["d365"], m: [["d365", "ok", "SP-4101 touchless"], ["sap", "ok", "SAP order"], ["mdm", "f", "Plant extended"], ["buyer", "ok", "MyLam tracking"]] },
        b: [["eye", "Inbox run: SP-4101, 4102, 4104", "touchless; -020 held, successor -021 and alternate shown, ordered after approval; part from tool 21345. SP-4105 answer cites KB-2005; SP-4107 held, rejected with a reason.", ""],
                ["eye", "Desk: EM-11 PDF ? SP-4001, EM-12 Excel ? SP-4002", "FRU approved onto SAP 8153489; plant extension written back to MDM; contract price stands.", ""],
                ["eye", "Spares Case Lens ? MyLam", "the source-system calls and Sent emails on the case; Mei sees commit date and UPS tracking.", ""]], n: "" }
    ]),
    story("s4.2", "Act IV", "4.2", "Exceptions: missing price and validation", "Spares CSR ? Pricing ? Account team ? Credit", SC, [
      { t: "One problem line stalls the order", sh: { f: ["buyer", "sales", "sap"], fl: [["sales", "sap", "p", "Order held"]], m: [["sales", "p", "Email to pricing"], ["sap", "p", "Order waits"]] },
        b: [["tag", "No price, no order", "the CSR emails pricing and waits.", "Today"],
                ["clock", "Nobody owns it", "no priority, no SLA, nothing measured.", "Today"],
                ["refresh", "Re-keyed when it returns", "the whole order is entered again.", "Today"]], n: "" },
      { t: "A typed exception, routed, then resumed", sh: { f: ["buyer", "agents", "d365", "sales", "mdm", "sap"], h: ["d365"],
          fl: [["agents", "d365", "ai", "Exception found"], ["d365", "sales", "f", "Pricing workflow"], ["sales", "d365", "ok", "1,500 USD"], ["d365", "mdm", "f", "Plant extension"], ["sap", "d365", "f", "Credit status"], ["d365", "sap", "f", "Order resumes"], ["d365", "buyer", "ok", "Acknowledgment"]] },
        b: [["gear", "Typed task with an owner and SLA", "missing price, entitlement, credit hold, MDM gap: each goes to its owner.", "Rules"],
                ["link", "Resolved in the source system", "pricing workflow returns 1,500 (cost + 40%); credit releases in SAP; extension written to MDM.", "Integration"],
                ["refresh", "The case resumes on its own", "into SAP and the acknowledgment, no restart of intake; the rest of the order never waited.", "Rules"]], n: "Code decides the outcome; the Exception Resolution agent writes the recommended next step on each task." },
      { t: "Watch for", sh: { f: ["agents", "d365", "sales", "sap"], h: ["d365"], m: [["sales", "ok", "1,500"], ["sap", "ok", "Resumed"]] },
        b: [["eye", "SP-4103 quartz window", "the red ? 'no price' is the trigger, not a failure; task closed, line source Pricing Workflow.", ""],
                ["eye", "Desk EM-15 ? SP-4004", "no contract on tool 88790: entitlement to the account team, approved to 86576.", ""],
                ["eye", "SP-4005 ? SP-4006 ? SP-4007", "overlap rule picks 456743; expired contract uses default terms; credit hold released in SAP.", ""]], n: "" }
    ]),
    story("s4.3", "Act IV", "4.3", "Parts request from the field", "Resident Field Service Engineer", SC, [
      { t: "The engineer calls spares", sh: { f: ["field", "sales", "sap", "tc"], fl: [["field", "sales", "p", "Phone / email"], ["sales", "sap", "p", "Re-keyed"]], m: [["field", "p", "Tool down, no ETA"]] },
        b: [["doc", "Re-keyed by a CSR", "the request leaves the work order.", "Today"],
                ["alert", "Dead part numbers", "a superseded part is ordered, then corrected.", "Today"],
                ["clock", "No status on the job", "the engineer chases the commit date.", "Today"]], n: "" },
      { t: "Requested from the work order, worked like a customer order", sh: { f: ["field", "d365", "tc", "sap", "spares"], h: ["d365"],
          fl: [["tc", "field", "f", "Superseded ? successor"], ["field", "d365", "f", "Request parts"], ["d365", "sap", "f", "Entitlement + order"], ["spares", "d365", "f", "Stock"], ["sap", "field", "ok", "Commit date on WO"]] },
        b: [["wrench", "From the Field desk on WO 34534", "the tool's configuration, the reason and the removed-part condition travel with it.", "Person"],
                ["gear", "Same spares flow", "field parts case, tool-down urgency, contract 456743 entitlement and price.", "Rules"],
                ["link", "SAP status back on the WO", "order and commit date refresh from SAP.", "Integration"]], n: "4.3 is shown live in Scenario 5 (scene 5.4a, WO 34534)." },
      { t: "Watch for", sh: { f: ["field", "d365", "sap"], h: ["d365"], m: [["field", "ok", "FP-5102"], ["sap", "ok", "8144457"]] },
        b: [["eye", "Check part 716-23455-020", "superseded: successor and approved alternate shown.", ""],
                ["eye", "FP-5102 ? Spares Fulfilment", "contract 456743, price basis per line.", ""],
                ["eye", "Refresh SAP status", "order 8144457, commit date, one shipment per line.", ""]], n: "" }
    ]),
    story("s4.4", "Act IV", "4.4–4.5", "Order change and supply", "Order admin", SC, [
      { t: "Changes and shortfalls by phone", sh: { f: ["buyer", "sales", "kin", "spares"], fl: [["sales", "kin", "p", "Calls"]], m: [["spares", "p", "No stock"]] },
        b: [["mail", "Order changes by email", "matched to the open order by hand.", "Today"],
                ["alert", "Shortfall", "planning is called to find stock.", "Today"],
                ["clock", "Buyer waits", "for a revised date.", "Today"]], n: "" },
      { t: "Supply check, policy, revised commit", sh: { f: ["d365", "kin", "spares", "buyer"], h: ["kin"], fl: [["d365", "kin", "f", "Supply check"], ["kin", "spares", "ok", "Lateral transfer"], ["d365", "buyer", "f", "Revised commit"]] },
        b: [["link", "Kinaxis supply check", "and a proposed lateral transfer.", "Integration"],
                ["gear", "Machine-down policy", "auto-approves the transfer.", "Rules"],
                ["mail", "Revised commit", "drafted to the buyer.", "Rules"]], n: "" },
      { t: "Watch for", sh: { f: ["kin", "spares", "d365"], h: ["spares"], m: [["spares", "ok", "Singapore → Nov 25"]] },
        b: [["eye", "Case 1235", "Mei adds one more pump.", ""],
                ["eye", "No free stock until Dec 9", "Kinaxis proposes Singapore.", ""],
                ["eye", "Arrives Nov 25", "shipment 8013896-10-X1.", ""]], n: "" }
    ]),

    /* ---------------- ACT V ---------------- */
    story("a5", "Act V", "5.a", "Field service", "Install Lead / Coordinator / Engineer / Warranty", ACT, [
      {t: "The life of a tool after the sale", sh: {f: ["fab", "field", "d365", "buyer", "spares"]}, b: [["wrench", "The story", "We install the tool sold in Scenario 1, fix a covered fault and a paid one, get parts from the field, handle a warranty failure, work offline, and run a field change across a fleet.", ""], ["shield", "Keep service governed", "covered, billable, parts and warranty follow their own rules.", ""], ["link", "Keep the full lifecycle connected", "offline work and fleet changes finish the story.", ""]], n: "Install and warranty use tool 54645; the covered alarm uses tool 21345. Do not describe them as the same asset."},
      {t: "Separate hand-offs lose context", sh: {f: ["field", "d365", "sap", "tc", "cq"], fl: [["field", "sap", "p", "Re-keying"], ["field", "tc", "p", "Later update"]]}, b: [["doc", "Planning and dispatch", "procedures, parts, coverage and availability are reconciled separately.", "Today"], ["refresh", "Completion and follow-up", "customer sign-off, installed base, quality and billing can drift.", "Today"]], n: "These are inferred comparison points, not measured customer baselines."},
      {t: "People decide; D365 connects the work", sh: {actor: "field", f: ["fab", "field", "d365", "agents", "sap", "kin", "tc", "cq", "wd"], fl: [["fab", "d365", "f", "EI alarm"], ["agents", "d365", "ai", "Draft for review"]]}, b: [["spark", "Reviewed assistance", "procedure plans, governed help and handovers support the engineer.", "AI"], ["shield", "Enforced decisions", "acceptance, eligibility, authorization, coverage and signatures stay explicit.", "Rules"], ["link", "Connected evidence", "planning, engineering, quality, finance and the installed base share the job context.", "Integration"]], n: "Inspect actual Agent Run paths: model-backed drafts are AI; deterministic gates, scheduling and fallback are rules. The walkthrough's SAP, Teamcenter, Workday Adaptive, ComplianceQuest/EHS and EI endpoints are simulated in this one-environment POC."},
      {t: "Seven connected stories", sh: {actor: "field", f: ["field", "d365", "fab", "buyer", "spares", "sap", "kin", "tc", "cq", "wd"]}, b: [["flag", "5.1 and 5.2", "install planning and acceptance, then a covered service event.", ""], ["flag", "5.3, 5.4 and 5.5", "authorized billable work, field parts, then warranty on actuals.", ""], ["flag", "5.A and 5.F", "real offline work, then customer-scheduled and verified field change.", ""]], n: "Main run: 44 source entries shown as 44 individual lettered scenes, in source order. The combined 9-10 source entry stays together. Overall opening 5.a and closing 5.F are separate from the five offline and five fleet steps. Evaluation and usage-based PM remain optional extras, outside the 44 beats."}
    ]),
    fieldStory("s5.1", "5.1a", "Install lead \u00b7 Lin Wu, customer", {"id": "1", "t": "The shipped tool becomes an install", "poc": ["5.1.1"], "tell": "The shipment confirmation should start the install by itself.", "show": ["Confirm the shipment of tool 54645", "The install appears on the macro-schedule", "Open its work order: tool, configuration, site, window, warranty"], "recap": "The install was created from the shipment, with nothing typed.", "open": [{"label": "Install macro-schedule", "page": "lam_/html/gap_s5a_macro.html"}, {"label": "Tool 54645", "rec": "tool54645"}], "min": 3}, ["sap"]),
    fieldStory("s5.1b", "5.1b", "Install lead \u00b7 Lin Wu, customer", {"id": "2", "t": "AI micro-schedule, released by the lead", "poc": ["5.1.2"], "tell": "Planning from a long procedure takes days. AI drafts it, and the lead decides.", "show": ["Build the micro-schedule from the published procedure", "Check the parts, skills, safety and quality points per task", "Release: task work orders and crew bookings"], "recap": "Eight tasks from the procedure, reviewed and released by a person.", "open": [{"label": "Install work order", "rec": "install"}], "min": 4}, ["kin", "sap", "agents"]),
    fieldStory("s5.1c", "5.1c", "Install lead \u00b7 Lin Wu, customer", {"id": "3", "t": "Crew demand to workforce planning", "poc": ["5.1.3"], "tell": "Workforce planning needs the hours and skills, not a spreadsheet.", "show": ["Send the labor demand from the install", "See the skills and hours by week in the log"], "recap": "Demand by week and skill went out from the released plan.", "open": [{"label": "Install work order", "rec": "install"}], "min": 1}, ["wd"]),
    fieldStory("s5.1d", "5.1d", "Install lead \u00b7 Lin Wu, customer", {"id": "4", "t": "A task work order carries everything", "poc": ["5.1.4"], "tell": "Each crew needs the whole job, not only a date.", "show": ["Open a task from the schedule", "See the tool, configuration, as-shipped parts list, procedure and warranty"], "recap": "Parent and task work orders all carry the same facts.", "open": [{"label": "Install work order", "rec": "install"}], "min": 1}, ["sap", "tc"]),
    fieldStory("s5.1e", "5.1e", "Install lead \u00b7 Lin Wu, customer", {"id": "5", "t": "Lin follows the install", "poc": ["5.1.E3"], "tell": "The customer asks to follow the install in the portal.", "show": ["Add a case for visibility only", "Lin sees it in MyLam"], "recap": "The customer can follow along; the work and its coverage are unchanged.", "open": [{"label": "Install work order", "rec": "install"}, {"label": "MyLam", "portal": true}], "min": 1}, ["buyer"]),
    fieldStory("s5.1f", "5.1f", "Install lead \u00b7 Lin Wu, customer", {"id": "6", "t": "The customer moves the date", "poc": ["5.1.E1"], "tell": "Now the customer changes the move-in date.", "show": ["Change the move-in date", "Review the proposed shift and its conflicts", "Approve: work orders and bookings move together"], "recap": "One approval moved the tasks and their crew; the step waiting for the kit kept its date.", "open": [{"label": "Install work order", "rec": "install"}, {"label": "Install macro-schedule", "page": "lam_/html/gap_s5a_macro.html"}], "min": 1}, ["kin", "buyer"]),
    fieldStory("s5.1g", "5.1g", "Install lead \u00b7 Lin Wu, customer", {"id": "7", "t": "A task slips", "poc": ["5.1.5"], "tell": "Work has started and one task needs two more days. The plan should adjust, not start over.", "show": ["Move the facilities hook-up by two days", "The platform proposes a re-plan", "The lead approves it"], "recap": "Proposed, checked and approved; nothing moved silently.", "open": [{"label": "Install work order", "rec": "install"}], "min": 2}, ["kin"]),
    fieldStory("s5.1h", "5.1h", "Install lead \u00b7 Lin Wu, customer", {"id": "8", "t": "A short part arrives", "poc": ["5.1.E2"], "tell": "One part was short before shipment.", "show": ["See the short part, its date and the task it affects", "Receive the part", "A rule creates the work order to fit it"], "recap": "The shortage was visible early, and its arrival created the work.", "open": [{"label": "Install work order", "rec": "install"}], "min": 1}, ["sap", "spares"]),
    fieldStory("s5.1i", "5.1i", "Install lead \u00b7 Lin Wu, customer", {"id": "9-10", "t": "End of the install: acceptance", "poc": ["5.1.5", "5.1.6"], "tell": "Is what we installed what we shipped?", "show": ["Progress against the plan", "Compare the installed configuration with the as-shipped baseline"], "recap": "The configuration was confirmed and recorded in the installed base.", "open": [{"label": "Install work order", "rec": "install"}], "min": 1}, ["tc"]),
    fieldStory("s5.1j", "5.1j", "Install lead \u00b7 Lin Wu, customer", {"id": "11", "t": "Service report and the right signer", "poc": ["5.1.7"], "tell": "Only the right person may sign for the customer.", "show": ["Generate the service report", "The wrong signer is refused", "The Equipment Manager signs, and the install closes"], "recap": "Signed by the right person; the install and its tasks closed together.", "open": [{"label": "Install work order", "rec": "install"}], "min": 2}, ["buyer"]),
    fieldStory("s5.2", "5.2a", "Service coordinator \u00b7 Field engineer", {"id": "1", "t": "Alarm, case and proposed work order", "poc": ["5.2.1", "5.2.E1"], "tell": "Tool 21345 raises an alarm, and the same alarm arrives twice.", "show": ["Raise the alarm on the tool", "The coordinator reviews and accepts the one case", "AI proposes the work order; the coordinator accepts it"], "recap": "Two alarms, one case, and two separate human decisions.", "open": [{"label": "Tool 21345", "rec": "tool21345"}], "min": 4}, ["fab", "agents"]),
    fieldStory("s5.2b", "5.2b", "Service coordinator \u00b7 Field engineer", {"id": "2", "t": "Work order with coverage at creation", "poc": ["5.2.2"], "tell": "Who pays should be clear before anyone travels.", "show": ["Open the work order", "See category, priority, contract and coverage"], "recap": "Covered, and the customer pays nothing, known from the start.", "open": [{"label": "Alarm work order", "rec": "alarmwo"}], "min": 1}, []),
    fieldStory("s5.2c", "5.2c", "Service coordinator \u00b7 Field engineer", {"id": "3", "t": "Why this engineer", "poc": ["5.2.3", "5.2.E2"], "tell": "The best-placed engineer isn't always allowed on the job.", "show": ["See who was chosen and who was ruled out, with reasons", "The lifting cobot is booked with the engineer", "An override to an ineligible engineer is blocked"], "recap": "Export control, site badge and skills are enforced, also on an override.", "open": [{"label": "Alarm case", "rec": "alarmcase"}, {"label": "Alarm work order", "rec": "alarmwo"}], "min": 2}, []),
    fieldStory("s5.2d", "5.2d", "Service coordinator \u00b7 Field engineer", {"id": "4", "t": "The work package", "poc": ["5.2.4"], "tell": "The engineer should arrive prepared.", "show": ["Configuration and as-maintained parts list", "Service history, procedures and safety content"], "recap": "Everything for the job is on the work order.", "open": [{"label": "Alarm work order", "rec": "alarmwo"}], "min": 1}, ["tc"]),
    fieldStory("s5.2e", "5.2e", "Service coordinator \u00b7 Field engineer", {"id": "5", "t": "Check-in confirms coverage", "poc": ["5.2.5"], "tell": "Coverage can change between booking and arrival.", "show": ["Check in at the tool", "Coverage is checked again before work starts"], "recap": "Coverage was confirmed at the point of service.", "open": [{"label": "Alarm work order", "rec": "alarmwo"}], "min": 1}, []),
    fieldStory("s5.2f", "5.2f", "Service coordinator \u00b7 Field engineer", {"id": "6", "t": "Knowledge and expert help", "poc": ["5.2.6", "5.2.E4"], "tell": "The engineer has a question, then a problem the procedure doesn't solve.", "show": ["Ask a question and get an answer with its source", "Escalate to product support with the full context", "The expert's answer returns to the work order"], "recap": "Cited answers first, then a real expert, all on the record.", "open": [{"label": "Alarm work order", "rec": "alarmwo"}], "min": 2}, ["tc", "agents"]),
    fieldStory("s5.2g", "5.2g", "Service coordinator \u00b7 Field engineer", {"id": "7", "t": "Work beyond the coverage", "poc": ["5.2.E3"], "tell": "The engineer finds extra work that the contract doesn't cover.", "show": ["Report the scope change", "It is held for approval", "The customer's PO releases the extra work"], "recap": "Extra work waited for approval and the customer's PO.", "open": [{"label": "Alarm work order", "rec": "alarmwo"}], "min": 2}, ["buyer"]),
    fieldStory("s5.2h", "5.2h", "Service coordinator \u00b7 Field engineer", {"id": "8", "t": "Shift pass-down", "poc": ["5.2.E5"], "tell": "The shift ends before the job does.", "show": ["AI drafts the pass-down from the work done", "The engineer edits and confirms it", "The next engineer is booked and starts from it"], "recap": "Nothing was lost between shifts, and useful lessons were captured.", "open": [{"label": "Alarm work order", "rec": "alarmwo"}], "min": 2}, ["agents"]),
    fieldStory("s5.2i", "5.2i", "Service coordinator \u00b7 Field engineer", {"id": "9", "t": "One debrief updates everything", "poc": ["5.2.7", "5.2.E6", "5.2.E7"], "tell": "The engineer should write the debrief once.", "show": ["Submit the debrief", "See each system it updated", "One uncertain change waits for the data steward"], "recap": "One debrief, every record updated, and the doubtful change reviewed by a person.", "open": [{"label": "Alarm work order", "rec": "alarmwo"}], "min": 3}, ["sap", "tc", "cq"]),
    fieldStory("s5.3a", "5.3a", "Lin Wu, customer \u00b7 Service coordinator", {"id": "1", "t": "Lin asks in MyLam", "poc": ["5.3.1"], "tell": "Lin needs service on tool 12545.", "show": ["Request service in the portal", "She is told straight away that it's billable"], "recap": "Her request opened a case, with coverage already checked.", "open": [{"label": "MyLam", "portal": true}], "min": 2}, ["buyer"]),
    fieldStory("s5.3", "5.3b", "Lin Wu, customer \u00b7 Service coordinator", {"id": "2", "t": "Accept and propose", "poc": ["5.3.1"], "tell": "The coordinator takes over the request.", "show": ["Review and accept the case", "AI proposes the work order and explains why it isn't covered"], "recap": "A work order without a contract, with the reasons on record.", "open": [{"label": "Lin's case", "rec": "lincase"}], "min": 1}, ["agents"]),
    fieldStory("s5.3c", "5.3c", "Lin Wu, customer \u00b7 Service coordinator", {"id": "3", "t": "Held until the customer authorizes", "poc": ["5.3.2"], "tell": "Billable work should not start on a promise.", "show": ["See the estimate and the hold", "Try to book: refused", "The estimate went to Lin by email"], "recap": "Held means held: nobody can book it yet.", "open": [{"label": "Lin's work order", "rec": "linwo"}], "min": 2}, ["buyer"]),
    fieldStory("s5.3d", "5.3d", "Lin Wu, customer \u00b7 Service coordinator", {"id": "4", "t": "Lin authorizes", "poc": ["5.3.2"], "tell": "Lin approves with her PO and a cost limit.", "show": ["Authorize the estimate in MyLam", "The hold lifts and the engineer is booked"], "recap": "PO, limit, who and when are on the work order.", "open": [{"label": "MyLam", "portal": true}, {"label": "Lin's work order", "rec": "linwo"}], "min": 2}, ["buyer"]),
    fieldStory("s5.3e", "5.3e", "Lin Wu, customer \u00b7 Service coordinator", {"id": "5", "t": "Extra scope declined", "poc": ["5.3.E2"], "optional": true, "tell": "The engineer finds a worn part that costs far more than the limit.", "show": ["Report the scope change: over the limit, so it's held", "Lin sees the revised estimate and declines", "The declined line stays on record"], "recap": "The customer decided, and the decision is on the work order.", "open": [{"label": "Lin's work order", "rec": "linwo"}, {"label": "MyLam", "portal": true}], "min": 2}, ["buyer"]),
    fieldStory("s5.3f", "5.3f", "Lin Wu, customer \u00b7 Service coordinator", {"id": "6", "t": "Debrief, billing and signature", "poc": ["5.3.3", "5.3.4"], "tell": "Capture the work once, and bill it only when it's signed.", "show": ["Submit the debrief: SAP gets the request with a billing block", "Lin signs the report in MyLam", "The work order and case close, and the block lifts"], "recap": "Settled at debrief, signed by the customer, then billed.", "open": [{"label": "Lin's work order", "rec": "linwo"}, {"label": "MyLam", "portal": true}], "min": 2}, ["sap", "buyer"]),
    fieldStory("s5.3g", "5.3g", "Lin Wu, customer \u00b7 Service coordinator", {"id": "7", "t": "Missing contract link", "poc": ["5.3.E1"], "optional": true, "tell": "Unclear coverage is not the same as no coverage.", "show": ["A request on tool 33671, whose contract link is missing", "The work order is flagged for entitlement review", "The coordinator links the contract, and it proceeds"], "recap": "A data gap was fixed by a person, not billed to the customer.", "open": [{"label": "Case SR-5302", "rec": "sr5302"}], "min": 2}, []),
    fieldStory("s5.parts", "5.4a", "Field engineer", {"id": "1", "t": "Check the parts and request them", "poc": ["5.4.1", "5.4.2", "5.4.E1", "5.4.E2"], "tell": "The tool is down, and one of the parts has been superseded.", "show": ["Check both parts: price, stock and successor", "Request them once, as machine down", "The request becomes a spares case"], "recap": "The successor was ordered, with the tool and job already filled in.", "open": [{"label": "Work order 34560", "rec": "wo34560"}], "min": 3}, ["sap", "spares"]),
    fieldStory("s5.4b", "5.4b", "Field engineer", {"id": "2", "t": "Order status and commit date", "poc": ["5.4.3"], "tell": "The engineer needs to know when the parts arrive.", "show": ["Refresh the order status", "Open the parts case linked to the work order"], "recap": "Order number and delivery date are on the work order.", "open": [{"label": "Work order 34560", "rec": "wo34560"}], "min": 1}, ["sap", "spares"]),
    fieldStory("s5.partsb", "5.4c", "Field engineer", {"id": "3", "t": "Debrief, core return and closure", "poc": ["5.4.4", "5.4.E3", "5.4.E4"], "tell": "The parts are fitted. Now the records and the old pump.", "show": ["Submit the debrief: the installed base updates by rule", "Closing is refused while the core return is open", "Receive the core, then close"], "recap": "The rule, not memory, made sure the old part came back.", "open": [{"label": "Work order 34560", "rec": "wo34560"}], "min": 4}, ["sap", "tc", "spares"]),
    fieldStory("s5.5a", "5.5a", "Resident engineer \u00b7 Warranty administrator", {"id": "1", "t": "Work order created at the tool", "poc": ["5.5.1"], "tell": "The engineer is standing at the tool when it fails.", "show": ["Create the work order on the tool", "Warranty coverage is decided at creation"], "recap": "Created and assigned at the tool, with no case.", "open": [{"label": "Tool 54645", "rec": "tool54645"}], "min": 2}, []),
    fieldStory("s5.5b", "5.5b", "Resident engineer \u00b7 Warranty administrator", {"id": "2", "t": "Parts, labor and the split", "poc": ["5.5.2"], "tell": "One visit can hold both warranty and billable work.", "show": ["Add the parts used", "Capture labor, travel and expenses", "Each line shows warranty or billable, and why"], "recap": "Warranty and billable were separated during the work.", "open": [{"label": "Warranty work order", "rec": "warrantywo"}], "min": 3}, []),
    fieldStory("s5.5", "5.5c", "Resident engineer \u00b7 Warranty administrator", {"id": "3", "t": "One debrief raises the claim", "poc": ["5.5.3", "5.5.4", "5.5.E1"], "tell": "The part failed early, so quality needs to know.", "show": ["Submit the debrief", "It raises the claim and the non-conformance", "Open the claim: part, serial, failure and labor"], "recap": "One debrief raised the claim and informed quality.", "open": [{"label": "Warranty work order", "rec": "warrantywo"}], "min": 2}, ["sap", "cq", "tc"]),
    fieldStory("s5.5d", "5.5d", "Resident engineer \u00b7 Warranty administrator", {"id": "4", "t": "Validate and close the claim", "poc": ["5.5.3", "5.5.4", "5.5.E1"], "tell": "The warranty administrator decides on what was really used.", "show": ["Validate: partially covered", "See the decision for each line", "Post the credit and close the claim"], "recap": "Credit for what's covered; the rest routed to billing, with an owner.", "open": [{"label": "Claim WC-5501", "rec": "claim"}], "min": 2}, ["sap", "cq"]),
    fieldStory("s5.5c", "5.5e", "Resident engineer \u00b7 Warranty administrator", {"id": "5", "t": "Sign-off and the other core rule", "poc": ["5.5.4"], "tell": "The old part is under a quality investigation, so its return follows another rule.", "show": ["Closing without a signature is refused", "The Equipment Manager signs", "The core return stays open as a follow-up"], "recap": "Closed with a signature, and the follow-up is still tracked.", "open": [{"label": "Warranty work order", "rec": "warrantywo"}], "min": 2}, ["buyer"]),
    fieldStory("s5.offline", "5.Aa", "Field engineer, phone and iPad", {"id": "1", "t": "The package on the device", "poc": ["5.A.1", "5.A.1b", "5.2.4"], "tell": "The device should hold this job, not the whole system.", "show": ["The offline profile that defines what is stored", "The job on the phone and the iPad"], "recap": "Scoped to the engineer and the job, and configurable.", "open": [{"label": "Work order 34590", "rec": "wo34590"}], "min": 2}, []),
    fieldStory("s5.Ab", "5.Ab", "Field engineer, phone and iPad", {"id": "2", "t": "Really offline", "poc": ["5.A.2", "5.A.4"], "tell": "Airplane mode on.", "show": ["The app still opens the job", "Tasks and the procedure open offline"], "recap": "The job and its knowledge are on the device.", "open": [], "min": 2}, []),
    fieldStory("s5.Ac", "5.Ac", "Field engineer, phone and iPad", {"id": "3", "t": "Work offline", "poc": ["5.A.3"], "tell": "The engineer does the whole job without a signal.", "show": ["Start work and complete the tasks", "Record parts, a note, a photo and feedback", "Capture the customer's signature"], "recap": "Time, parts, notes and sign-off were all captured offline.", "open": [], "min": 3}, []),
    fieldStory("s5.Ad", "5.Ad", "Field engineer, phone and iPad", {"id": "4", "t": "The office changes the same job", "poc": ["5.A.E1"], "tell": "Meanwhile, the coordinator adds an instruction.", "show": ["Change the work order in the office", "The online phone has it; the offline iPad doesn't"], "recap": "Two people changed the same job.", "open": [{"label": "Work order 34590", "rec": "wo34590"}], "min": 2}, []),
    fieldStory("s5.sync", "5.Ae", "Field engineer, phone and iPad", {"id": "5", "t": "Reconnect and sync", "poc": ["5.A.4", "5.A.E1"], "tell": "Airplane mode off.", "show": ["The work syncs, and the conflict is shown", "The engineer reads the new line and signs off again", "The audit history shows both people"], "recap": "Both changes were kept, each one once.", "open": [{"label": "Work order 34590", "rec": "wo34590"}], "min": 2}, []),
    fieldStory("s5.6", "5.Fa", "Field change coordinator", {"id": "1", "t": "The notice", "poc": ["5.F.1"], "tell": "The notice says what to fix, but not which customers have it.", "show": ["The problem, the fix and which tools need it"], "recap": "One notice, with clear criteria.", "open": [{"label": "Notice PCN-6001", "rec": "pcn"}], "min": 1}, ["tc"]),
    fieldStory("s5.Fb", "5.Fb", "Field change coordinator", {"id": "2", "t": "Find and rank the tools", "poc": ["5.F.1", "5.F.2", "5.F.E2"], "tell": "Which tools have the old part today?", "show": ["Check the installed base against the notice", "Rank the affected tools by criticality and risk"], "recap": "Three tools need it, most urgent first; a tool without data is flagged.", "open": [{"label": "Notice PCN-6001", "rec": "pcn"}], "min": 2}, ["tc"]),
    fieldStory("s5.6b", "5.Fc", "Field change coordinator", {"id": "3", "t": "Ask the customer", "poc": ["5.F.3"], "tell": "The fab decides when a tool can go down.", "show": ["Send one notice per customer", "Read the date for each tool from the reply", "Confirm the dates"], "recap": "Every tool has a date the customer gave.", "open": [{"label": "Notice PCN-6001", "rec": "pcn"}], "min": 2}, ["buyer"]),
    fieldStory("s5.Fd", "5.Fd", "Field change coordinator", {"id": "4", "t": "Create the work", "poc": ["5.F.4"], "tell": "Now the work can be created, without a case for each tool.", "show": ["Create one work order per tool, on its confirmed date"], "recap": "Work orders with the kit, the plan and the date.", "open": [{"label": "Notice PCN-6001", "rec": "pcn"}], "min": 1}, []),
    fieldStory("s5.Fe", "5.Fe", "Field change coordinator", {"id": "5", "t": "Prove it's done", "poc": ["5.F.5", "5.F.E1"], "tell": "Done means proven, not ticked off.", "show": ["Closing without recorded work is refused", "The tool with recorded work is verified and closed", "Compliance and aging update"], "recap": "Only a proven fix counts.", "open": [{"label": "Notice PCN-6001", "rec": "pcn"}], "min": 2}, ["tc"]),
    story("s5.close", "Act V", "5.F", "Closing Tell", "Presenter", SC, [{"t": "The life of a tool after the sale", "sh": {"f": ["field", "d365"]}, "b": [["wrench", "The story", "We install the tool sold in Scenario 1, fix a covered fault and a paid one, get parts from the field, handle a warranty failure, work offline, and run a field change across a fleet.", ""]], "n": "Everything runs live in one Dynamics 365 environment. SAP, Teamcenter, Workday Adaptive, ComplianceQuest, EHS and Equipment Intelligence are simulated endpoints in this POC. Some steps use the story's dates in 2027."}, {"t": "Seven connected walkthroughs", "sh": {"actor": "field", "f": ["field", "d365", "buyer", "fab", "spares", "agents", "sap", "kin", "tc", "cq", "wd"], "fl": [["buyer", "d365", "f", "Customer decisions"]]}, "b": [["check", "5.1", "Installed", ""], ["check", "5.2", "Serviced under contract", ""], ["check", "5.3", "Serviced and billed", ""], ["check", "5.4", "Parts delivered", ""], ["check", "5.5", "Warranty settled", ""], ["check", "5.A", "Worked offline", ""], ["check", "5.F", "Fleet updated", ""]], "n": "Everything runs live in one Dynamics 365 environment. SAP, Teamcenter, Workday Adaptive, ComplianceQuest, EHS and Equipment Intelligence are simulated endpoints in this POC. Some steps use the story's dates in 2027."}, {"t": "Evidence from the actual run", "sh": {"actor": "field", "f": ["field", "d365", "buyer", "fab", "spares", "agents", "sap", "kin", "tc", "cq", "wd"], "fl": [["buyer", "d365", "f", "Customer decisions"]]}, "b": [["eye", "One record from sale to field change", "", ""], ["eye", "AI drafts, people decide", "", ""], ["eye", "Lam's rules, shown on every line", "", ""], ["eye", "One debrief updates every system", "", ""]], "n": "Recap the work demonstrated; do not present targets or seeded states as completed live work."}]),
    story("s5.measures", "Act V", "5.E1", "Optional: configuration and live outcome measures", "Service Operations Lead", SC, [
      {t: "A demonstration needs configurable rules and measurable evidence", sh: {f: ["field", "d365"], fl: [["field", "d365", "p", "Manual hand-off"]]}, b: [["alert", "Fixed assumptions hide policy", "categories, states and signature rules need ownership.", "Today"], ["alert", "Claims without evidence are weak", "counts and timings must come from the actual run.", "Today"]], n: "Today's comparison is inferred; confirm the baseline with Lam."},
      {t: "Optional: configuration and live outcome measures", sh: {actor: "field", f: ["field", "d365"], h: ["d365"], fl: []}, b: [["users", "Lam owns the maintained rules", "inspect configuration and contract-specific sign-off.", "Person"], ["gear", "Use live evidence", "trace closure, installed-base update latency and remaining manual work.", "Rules"]], n: "Source: supplied Scenario 5 walkthrough. Detailed click path is in the runbook. Third-party endpoints are simulated in this POC."},
      {t: "Watch for", sh: {actor: "field", f: ["field", "d365"], h: ["d365"], fl: []}, b: [["eye", "Configuration versus code", "inspect the maintained service rules.", ""], ["eye", "Measure this run", "do not present targets or seeded examples as measured results.", ""]], n: "Source: supplied Scenario 5 walkthrough. Detailed click path is in the runbook. Third-party endpoints are simulated in this POC."}
    ]),
    story("s5.4", "Act V", "5.X1", "Optional: usage-based PM from RF-hours", "Service Planner", SC, [
      {t: "Calendar dates do not reflect how hard a tool is used", sh: {f: ["field", "d365"], fl: [["field", "d365", "p", "Manual hand-off"]]}, b: [["alert", "Usage varies", "a fixed date can put preventive work too early or too late.", "Today"], ["alert", "Planner re-entry is avoidable", "the asset's usage should drive the forecast.", "Today"]], n: "Today's comparison is inferred; confirm the baseline with Lam."},
      {t: "Optional: usage-based PM from RF-hours", sh: {actor: "field", f: ["field", "d365", "fab"], h: ["d365"], fl: [["fab", "d365", "f", "EI RF-hours"]]}, b: [["gear", "RF-hours drive the forecast", "maintained intervals and usage determine due dates.", "Rules"], ["gear", "Generate inside the lead window", "PM work orders retain asset and maintenance context.", "Rules"]], n: "Source: supplied Scenario 5 walkthrough. Detailed click path is in the runbook. Third-party endpoints are simulated in this POC. Asset maintenance is a preview; intervals and readings are synthetic. RF-hours is the forecast meter."},
      {t: "Watch for", sh: {actor: "field", f: ["field", "d365", "fab"], h: ["d365"], fl: [["fab", "d365", "f", "EI RF-hours"]]}, b: [["eye", "Usage to due date", "follow the actual meter history into the forecast.", ""], ["eye", "Preview disclosure", "intervals and readings are synthetic; inspect current generated jobs.", ""]], n: "Source: supplied Scenario 5 walkthrough. Detailed click path is in the runbook. Third-party endpoints are simulated in this POC. Asset maintenance is a preview; intervals and readings are synthetic. RF-hours is the forecast meter."}
    ])
  ];
  var systems = ["mdm", "sap", "kin", "ice", "tc", "wd", "cq"];
  function future(step) { return /^(What changes|What you'll see|Watch for|What you just saw)$/.test(step.st); }
  function uses(story, zone) {
    return story.steps.some(function (step) {
      return future(step) && ((step.sh.f || []).concat(step.sh.h || []).indexOf(zone) >= 0 ||
        (step.sh.fl || []).some(function (flow) { return flow[0] === zone || flow[1] === zone; }));
    });
  }
  stories.forEach(function (s) {
    if (!/^(open|a[1235]|s[1235]\..+)$/.test(s.id)) { return; }
    // Act overviews include their scenes' systems; individual scenes retain their own scope.
    var act = /^a([1235])$/.exec(s.id), sources = [s].concat(act ? stories.filter(function (scene) { return scene.no.indexOf(act[1] + ".") === 0; }) : []);
    var scope = systems.filter(function (zone) { return sources.some(function (source) { return uses(source, zone); }); });
    var change = s.steps.filter(function (step) { return step.st === "What changes"; })[0].sh, actor = change.actor || "sales";
    var nodes = ["d365"].concat(systems), routes = (change.fl || []).filter(function (flow) {
      return flow[2] !== "p" && (nodes.indexOf(flow[0]) >= 0 && nodes.indexOf(flow[1]) >= 0 ||
        flow[0] === actor && flow[1] === "d365");
    });
    function connected(zone) {
      var seen = ["d365"];
      for (var i = 0; i < seen.length; i++) {
        routes.forEach(function (flow) {
          var next = flow[0] === seen[i] ? flow[1] : flow[1] === seen[i] ? flow[0] : null;
          if (next && seen.indexOf(next) < 0) { seen.push(next); }
        });
      }
      return seen.indexOf(zone) >= 0;
    }
    scope.forEach(function (zone) {
      // Keep authored indirect routes, such as Teamcenter through SAP VC.
      if (!connected(zone)) { routes.push(zone === "mdm" ? [zone, "d365", "f", ""] : ["d365", zone, "f", ""]); }
    });
    if (!routes.some(function (flow) { return flow[0] === actor && flow[1] === "d365"; })) {
      routes.unshift([actor, "d365", "f", actor === "buyer" ? "MyLam portal" : "Works in D365"]);
    }
    s.steps.filter(future).forEach(function (step) {
      var shot = step.sh;
      shot.f = (shot.f || []).slice();
      [actor, "d365"].concat(scope).forEach(function (zone) { if (shot.f.indexOf(zone) < 0) { shot.f.push(zone); } });
      shot.fl = (shot.fl || []).slice();
      routes.forEach(function (route) {
        if (!shot.fl.some(function (flow) { return flow[0] === route[0] && flow[1] === route[1]; })) {
          shot.fl.push([route[0], route[1], step.rc ? "ok" : route[2], route[3]]);
        }
      });
    });
  });
  return stories;
}());
