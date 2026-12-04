/* Lam Research demo - Scenario 2 record commands. Each opens a record-scoped page from the Scenario 2 rework (Phase 1):
   Quote: Refurb / Upgrade, As-maintained 3D, Software. Booking: Software. Opportunity: Rules & revisions (deal),
   Net tool requirement and Scenario 2 measures (strategic), and a "Scenario 2" modern command that opens Upgrades / Evaluation /
   Software / Refurb by transaction type. Bookings list: View Intake Board.
   Quote and booking enable rules look up the opportunity's transaction type asynchronously (Unified Interface accepts a promise). */
var Lam = window.Lam || {};
Lam.S2 = (function () {
  var TT = { Reliant: 520000002, Upgrade: 520000003, Evaluation: 520000004, Software: 520000005 };
  var OPPTYPE = { Strategic: 520000000, Deal: 520000001, VPA: 520000004 };
  var cache = {};

  function rid(fc) { return fc.data.entity.getId().replace(/[{}]/g, "").toLowerCase(); }
  function val(fc, f) { var a = fc.getAttribute(f); return a ? a.getValue() : null; }
  function saved(fc) { return !!fc && fc.ui.getFormType() !== 1; }
  function page(name, data, popup) {
    return Xrm.Navigation.navigateTo({ pageType: "webresource", webresourceName: "lam_/html/" + name + ".html", data: JSON.stringify(data) },
      popup ? { target: 2, position: 1, width: { value: 92, unit: "%" }, height: { value: 90, unit: "%" }, title: popup } : { target: 1 });
  }
  function opp(id) {
    if (!id) { return Promise.resolve(null); }
    if (!cache[id]) {
      cache[id] = Xrm.WebApi.retrieveRecord("opportunity", id, "?$select=lam_transactiontype,_lam_installedasset_value").catch(function () { return null; });
    }
    return cache[id];
  }
  function lookupId(fc, f) { var v = val(fc, f); return v && v.length ? v[0].id.replace(/[{}]/g, "").toLowerCase() : null; }
  function quoteOpp(fc) { return opp(lookupId(fc, "opportunityid")); }
  function bookingOpp(fc) {
    var id = lookupId(fc, "lam_opportunity");
    if (id) { return opp(id); }
    var m = /FID\s*(\d+)/.exec(val(fc, "lam_pooppref") || "");
    if (!m) { return Promise.resolve(null); }
    var k = "fid" + m[1];
    if (!cache[k]) {
      cache[k] = Xrm.WebApi.retrieveMultipleRecords("opportunity", "?$select=lam_transactiontype,_lam_installedasset_value&$filter=lam_oppid eq '" + m[1] + "'")
        .then(function (r) { return r.entities[0] || null; }).catch(function () { return null; });
    }
    return cache[k];
  }
  function isType(o, types) { return !!o && types.indexOf(o.lam_transactiontype) >= 0; }

  /* Quote */
  function openRefurbUpgrade(fc) { return page("quote_refurb_upgrade", { id: rid(fc) }); }
  function isRefurbUpgradeQuote(fc) { return saved(fc) ? quoteOpp(fc).then(function (o) { return isType(o, [TT.Reliant, TT.Upgrade]); }) : false; }
  function openAsMaintained(fc) {
    return quoteOpp(fc).then(function (o) {
      if (!o || !o._lam_installedasset_value) { return Xrm.Navigation.openAlertDialog({ text: "This quote's opportunity has no tool." }); }
      return page("bom3d", { id: o._lam_installedasset_value, prop: 1 }, "As-maintained 3D");
    });
  }
  function isUpgradeQuote(fc) { return saved(fc) ? quoteOpp(fc).then(function (o) { return isType(o, [TT.Upgrade]) && !!o._lam_installedasset_value; }) : false; }
  function openSoftwareQuote(fc) { return page("booking_software", { id: rid(fc), et: "quote" }); }
  function isSoftwareQuote(fc) { return saved(fc) ? quoteOpp(fc).then(function (o) { return isType(o, [TT.Software]); }) : false; }

  /* Booking */
  function openSoftwareBooking(fc) { return page("booking_software", { id: rid(fc), et: "lam_booking" }); }
  function isSoftwareBooking(fc) { return saved(fc) ? bookingOpp(fc).then(function (o) { return isType(o, [TT.Software]); }) : false; }

  /* Opportunity */
  function openDealRules(fc) { return page("deal_rules_revisions", { id: rid(fc) }); }
  function isDeal(fc) { var t = val(fc, "lam_opptype"); return saved(fc) && (t === OPPTYPE.Deal || t === OPPTYPE.VPA); }
  function openNetToolReq(fc) { return page("net_tool_requirement", { id: rid(fc) }); }
  function openMeasures() { return page("gap_fix2_measures", {}); }
  function isStrategic(fc) { return saved(fc) && val(fc, "lam_opptype") === OPPTYPE.Strategic; }

  function thisOpp(fc) { return saved(fc) ? opp(rid(fc)) : Promise.resolve(null); }
  function openOppAsset(fc, name, title) {
    return thisOpp(fc).then(function (o) {
      if (!o || !o._lam_installedasset_value) { return Xrm.Navigation.openAlertDialog({ text: "This opportunity has no " + title + " tool." }); }
      return page(name, { id: o._lam_installedasset_value });
    });
  }
  function openOppUpgrades(fc) { return openOppAsset(fc, "asset_upgrades", "installed"); }
  function openOppEvaluation(fc) { return openOppAsset(fc, "asset_evaluation", "evaluation"); }
  function openSoftwareOpp(fc) { return page("booking_software", { id: rid(fc), et: "opportunity" }); }
  function openOppRefurb(fc) {
    return Xrm.WebApi.retrieveMultipleRecords("quote", "?$select=quoteid&$filter=_opportunityid_value eq " + rid(fc) + "&$orderby=createdon desc&$top=1")
      .then(function (r) {
        if (!r.entities.length) { return Xrm.Navigation.openAlertDialog({ text: "This Reliant opportunity has no quote yet." }); }
        return page("quote_refurb_upgrade", { id: r.entities[0].quoteid });
      });
  }
  /* "Scenario 2" modern command on the opportunity form: one button that opens the page for this opportunity's type.
     (Classic buttons with per-type enable rules never reached the Unified Interface opportunity command bar.) */
  function openOppScenario2(fc) {
    var t = val(fc, "lam_transactiontype"), k = val(fc, "lam_opptype");
    if (t === TT.Upgrade) { return openOppUpgrades(fc); }
    if (t === TT.Evaluation) { return openOppEvaluation(fc); }
    if (t === TT.Software) { return openSoftwareOpp(fc); }
    if (t === TT.Reliant) { return openOppRefurb(fc); }
    if (k === OPPTYPE.Deal || k === OPPTYPE.VPA) { return openDealRules(fc); }
    if (k === OPPTYPE.Strategic) { return openNetToolReq(fc); }
    return Xrm.Navigation.openAlertDialog({ text: "Scenario 2 pages open from Upgrade, Evaluation, Software and Reliant transactions, deals and strategic opportunities." });
  }

  /* Bookings list */
  function openIntakeBoard() { return page("pointake", {}); }

  return {
    openRefurbUpgrade: openRefurbUpgrade, isRefurbUpgradeQuote: isRefurbUpgradeQuote, openAsMaintained: openAsMaintained, isUpgradeQuote: isUpgradeQuote,
    openSoftwareQuote: openSoftwareQuote, isSoftwareQuote: isSoftwareQuote, openSoftwareBooking: openSoftwareBooking, isSoftwareBooking: isSoftwareBooking,
    openDealRules: openDealRules, isDeal: isDeal, openNetToolReq: openNetToolReq, openMeasures: openMeasures, isStrategic: isStrategic,
    openOppScenario2: openOppScenario2, openOppUpgrades: openOppUpgrades, openOppEvaluation: openOppEvaluation, openSoftwareOpp: openSoftwareOpp,
    openIntakeBoard: openIntakeBoard
  };
})();
window.Lam = Lam;
