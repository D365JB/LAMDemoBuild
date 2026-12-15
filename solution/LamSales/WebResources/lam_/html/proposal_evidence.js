/* Saved, cross-pursuit proposal contents, independent of the shared UI library. */
var LPR = (function () {
  "use strict";
  var columns = "opportunityid,name,lam_oppid,lam_opptype,lam_transactiontype,_lam_parentopportunity_value,_lam_deal_value,lam_proposalid,lam_proposalround,lam_proposalquotes,lam_proposalreleased,lam_dealstatus,lam_approveddealvalue";
  var quoteColumns = "quoteid,name,quotenumber,lam_quoteversionid,lam_isprimary,createdon,_opportunityid_value,_transactioncurrencyid_value,statecode,lam_quoteapproval,_lam_agreement_value,lam_icertisid,lam_icertisresult,lam_serviceorderno,lam_customerproject";
  function all(entity, query) {
    return LK.X().WebApi.retrieveMultipleRecords(entity, query, 5000).then(function (r) {
      return r.nextLink ? all(entity, "?" + r.nextLink.split("?")[1]).then(function (rest) { return r.entities.concat(rest); }) : r.entities;
    });
  }
  function literal(value) { return "'" + value.replace(/'/g, "''") + "'"; }
  function versions(record) {
    var seen = {};
    return (record.lam_proposalquotes || "").split(";").map(function (v) { return v.trim().replace(/^Quote\s+/i, ""); })
      .filter(function (v) { if (!v || seen[v.toLowerCase()]) { return false; } seen[v.toLowerCase()] = true; return true; });
  }
  function current(quotes) {
    var groups = {};
    quotes.filter(function (q) { return q.statecode !== 3; }).forEach(function (q) {
      var key = q._opportunityid_value + ":" + (q.lam_quoteversionid || q.quotenumber || q.quoteid).replace(/_v\d+$/i, "");
      (groups[key] || (groups[key] = [])).push(q);
    });
    return Object.keys(groups).map(function (key) {
      var primaries = groups[key].filter(function (q) { return q.lam_isprimary; });
      if (primaries.length > 1) { throw new Error("Multiple primary quotes exist for " + key + "."); }
      return primaries[0] || groups[key][0];
    });
  }
  function load(id, options) {
    if (!id) { return Promise.reject(new Error("Open Proposal & line prices from an opportunity or deal record.")); }
    var context = { opportunities: {}, requests: [] }, scope = {}, scopedQuotes;
    function remember(rows) { rows.forEach(function (r) { context.opportunities[r.opportunityid] = r; }); return rows; }
    function descendants(ids) {
      var filter = ids.map(function (rid) { return "(_lam_parentopportunity_value eq " + rid + " or (_lam_deal_value eq " + rid + " and lam_opptype ne 520000000))"; }).join(" or ");
      return all("opportunity", "?$select=" + columns + "&$filter=" + filter).then(function (rows) {
        var next = [];
        remember(rows).forEach(function (r) { if (!scope[r.opportunityid]) { scope[r.opportunityid] = true; next.push(r.opportunityid); } });
        return next.length ? descendants(next) : null;
      });
    }
    return all("opportunity", "?$select=" + columns + "&$filter=opportunityid eq " + id).then(function (rows) {
      if (rows.length !== 1) { throw new Error("The current opportunity could not be found or accessed."); }
      context.current = remember(rows)[0]; scope[id] = true;
      return descendants([id]);
    }).then(function () {
      return all("quote", "?$select=" + quoteColumns + "&$filter=(" + Object.keys(scope).map(function (rid) { return "_opportunityid_value eq " + rid; }).join(" or ") + ")&$orderby=createdon desc");
    }).then(function (quotes) {
      scopedQuotes = quotes;
      if (options && options.linkedQuotesOnly) { return []; }
      if (context.current.lam_proposalid) { return [context.current]; }
      var names = quotes.map(function (q) { return q.lam_quoteversionid; }).filter(Boolean);
      if (!names.length) { return []; }
      return all("opportunity", "?$select=" + columns + "&$filter=lam_proposalid ne null and (" +
        names.map(function (v) { return "contains(lam_proposalquotes," + literal(v) + ")"; }).join(" or ") + ")").then(function (rows) {
          return rows.filter(function (r) { return versions(r).some(function (v) { return names.some(function (n) { return n.toLowerCase() === v.toLowerCase(); }); }); });
        });
    }).then(function (proposals) {
      if (proposals.length > 1) { throw new Error("More than one saved proposal includes these quotes. Open the required proposal's owning record to review its full contents."); }
      context.record = remember(proposals)[0] || context.current;
      context.saved = !(options && options.linkedQuotesOnly) && !!context.record.lam_proposalid;
      if (!context.saved) { return current(scopedQuotes); }
      var names = versions(context.record);
      if (!names.length) { return []; }
      return all("quote", "?$select=" + quoteColumns + "&$filter=" + names.map(function (v) { return "lam_quoteversionid eq " + literal(v); }).join(" or ")).then(function (quotes) {
        return names.map(function (v) {
          var matches = quotes.filter(function (q) { return (q.lam_quoteversionid || "").toLowerCase() === v.toLowerCase(); });
          if (matches.length !== 1) { throw new Error("Saved proposal quote " + v + " is missing, inaccessible or ambiguous. No partial proposal is shown."); }
          return matches[0];
        });
      });
    }).then(function (quotes) {
      context.quotes = quotes;
      return Promise.all(quotes.map(function (q) {
        return all("quotedetail", "?$select=quotedetailid,lineitemnumber,quantity,priceperunit,productdescription,description,_productid_value,lam_coveredtool,lam_toolconfiguration,lam_equipmentids,lam_listprice,lam_targetprice,lam_targetpricesource,lam_offeredprice,lam_discountpct,lam_finalprice,lam_pricerounds,lam_overrideapprover,lam_pricereason,_lam_lineopportunity_value,_lam_coveredquoteline_value,lam_servicelevel,lam_contractpriceterms,lam_standardfeatures,lam_optionalfeatures&$filter=_quoteid_value eq " + q.quoteid + "&$orderby=lineitemnumber")
          .then(function (lines) { q.lines = lines; });
      }));
    }).then(function () {
      var owners = {}, lines = [];
      context.quotes.forEach(function (q) {
        if (q._opportunityid_value) { owners[q._opportunityid_value] = true; }
        q.lines.forEach(function (l) { lines.push(l.quotedetailid); if (l._lam_lineopportunity_value) { owners[l._lam_lineopportunity_value] = true; } });
      });
      var missing = Object.keys(owners).filter(function (rid) { return !context.opportunities[rid]; });
      return Promise.all([
        missing.length ? all("opportunity", "?$select=" + columns + "&$filter=" + missing.map(function (rid) { return "opportunityid eq " + rid; }).join(" or ")).then(remember) : [],
        lines.length ? all("incident", "?$select=incidentid,lam_caseid,lam_approvalstatus,lam_approvedprice,_lam_quotedetail_value&$filter=lam_casetype eq 520000006 and (" + lines.map(function (rid) { return "_lam_quotedetail_value eq " + rid; }).join(" or ") + ")").then(function (rows) { context.requests = rows; }) : []
      ]);
    }).then(function () {
      var parents = {};
      Object.keys(context.opportunities).forEach(function (rid) {
        var p = context.opportunities[rid]._lam_parentopportunity_value;
        if (p && !context.opportunities[p]) { parents[p] = true; }
      });
      var ids = Object.keys(parents);
      return ids.length ? all("opportunity", "?$select=" + columns + "&$filter=" + ids.map(function (rid) { return "opportunityid eq " + rid; }).join(" or ")).then(remember) : null;
    }).then(function () {
      context.total = 0; context.priced = !!context.quotes.length;
      context.quotes.forEach(function (q) {
        if (!q.lines.length) { context.priced = false; }
        q.lines.forEach(function (l) {
          var price = l.lam_finalprice != null ? l.lam_finalprice : l.priceperunit;
          if (price == null || l.quantity == null) { context.priced = false; }
          else { context.total += price * l.quantity; }
        });
      });
      return context;
    });
  }
  function releaseError(c) {
    if (!c.saved || !c.quotes.length) { return "A saved proposal with included quote versions is required before release."; }
    if (c.record.lam_opptype !== 520000001 || c.record.lam_dealstatus !== 520000002) { return "The proposal's owning Deal must be approved before release."; }
    if (!c.priced) { return "Every included quote needs priced lines and quantities before release."; }
    var currency = c.quotes[0]._transactioncurrencyid_value;
    if (!currency || c.quotes.some(function (q) { return q._transactioncurrencyid_value !== currency; })) { return "Release needs all included quotes in the same recorded currency."; }
    if (c.quotes.some(function (q) { return q.statecode === 3; })) { return "A cancelled quote is included. Correct the saved proposal before release."; }
    if (c.record.lam_approveddealvalue == null || c.total > c.record.lam_approveddealvalue + 0.005) {
      return "Proposal total " + LK.money(c.total, 1) + " exceeds the recorded approved Deal value " + LK.money(c.record.lam_approveddealvalue, 1) + ". Approval covering the full proposal is required before release.";
    }
    if (c.requests.some(function (r) { return r.lam_approvalstatus !== 520000001; })) { return "All linked non-standard requests must be approved before release."; }
    return "";
  }
  function link(entity, id, label) {
    return '<a href="#" class="lnk" data-e="' + LK.esc(entity) + '" data-i="' + LK.esc(id) + '">' + LK.esc(label) + "</a>";
  }
  function recordLink(c, id) { var r = c.opportunities[id]; return id ? link("opportunity", id, r ? r.name || r.lam_oppid : id) : "Not linked"; }
  function render(c, method) {
    var e = LK.esc, m = function (v) { return LK.money(v, 1); }, d = c.record, disc = method === "Discount";
    var h = '<div class="lk-card" style="margin-top:12px"><h3>' + e(d.lam_proposalid || "No proposal ID recorded") + " &middot; round " + e(d.lam_proposalround == null ? "-" : d.lam_proposalround) + '</h3><div style="margin-bottom:8px">Proposal owner: ' + recordLink(c, d.opportunityid) +
      " &middot; Opened from: " + recordLink(c, c.current.opportunityid) + '</div><div>Recorded proposal quote list: ' + e(d.lam_proposalquotes || "None recorded") +
      "</div><div>Deal status: " + e(LK.fv(d, "lam_dealstatus") || "Not recorded") + " &middot; Approved Deal value: " + m(d.lam_approveddealvalue) +
      " &middot; Released to the customer: " + e(d.lam_proposalreleased || "No release recorded") + "</div>" +
      '<div class="lk-small lk-muted" style="margin-top:8px">' + (c.saved ? "The saved proposal includes the exact quote versions below, even across pursuits. Proposal inclusion does not change Deal membership or strategic ownership." :
        "No saved proposal includes this record's quotes. Current linked quote versions are shown instead: primary, or newest non-cancelled when no primary is set.") + "</div></div>";
    c.quotes.forEach(function (q) {
      var owner = c.opportunities[q._opportunityid_value], rows = "";
      q.lines.forEach(function (l) {
        var price = l.lam_finalprice != null ? l.lam_finalprice : l.priceperunit;
        var rounds = (l.lam_pricerounds || "").split(";").map(function (s) { return s.trim(); }).filter(Boolean);
        var requests = c.requests.filter(function (r) { return r._lam_quotedetail_value === l.quotedetailid; });
        var discount = l.lam_discountpct != null ? l.lam_discountpct : l.lam_listprice && price != null ? Math.round((1 - price / l.lam_listprice) * 1000) / 10 : null;
        rows += "<tr><td>" + e(l.lineitemnumber) + "</td><td>" + e(LK.fv(l, "_productid_value") || l.productdescription || l.lam_toolconfiguration || l.lam_coveredtool || "-") +
          (l.description ? '<div class="lk-small lk-muted">' + e(l.description) + "</div>" : "") +
          "</td><td>" + (l._lam_lineopportunity_value ? recordLink(c, l._lam_lineopportunity_value) : "No Line Opportunity lookup") +
          '</td><td class="n">' + e(l.quantity == null ? "-" : l.quantity) + '</td><td class="n">' + m(l.lam_listprice) + '</td><td class="n">' + m(l.lam_targetprice) +
          '</td><td class="n">' + (disc ? e(discount == null ? "-" : discount + "%") : m(l.lam_offeredprice)) + '</td><td class="n">' + m(price) +
          '</td><td class="n">' + m(price == null || l.quantity == null ? null : price * l.quantity) + "</td></tr>" +
          '<tr><td></td><td colspan="8" class="lk-small lk-muted">Target source: ' + e(l.lam_targetpricesource || "-") + " &middot; Covers: " + e(l.lam_coveredtool || l.lam_equipmentids || "-") +
          " &middot; Price rounds: " + e(rounds.join("; ") || "-") + " &middot; Override approver: " + e(l.lam_overrideapprover || "-") + " &middot; Reason: " + e(l.lam_pricereason || "-") +
          " &middot; Non-standard requests: " + (requests.map(function (r) { return link("incident", r.incidentid, r.lam_caseid) + " " + e(LK.fv(r, "lam_approvalstatus")) + " " + m(r.lam_approvedprice); }).join("; ") || "None linked to this line") + "</td></tr>";
      });
      h += '<div class="lk-card" style="margin-top:12px"><h3>' + link("quote", q.quoteid, q.lam_quoteversionid || q.name) + '</h3><div class="lk-small" style="margin-bottom:8px">Quote owner: ' + recordLink(c, q._opportunityid_value) +
        " &middot; Strategic parent: " + recordLink(c, owner && owner._lam_parentopportunity_value) + " &middot; Deal lookup: " + (owner && owner._lam_deal_value ? recordLink(c, owner._lam_deal_value) : "No Deal lookup is set on this record") +
        " &middot; Quote approval: " + e(q.lam_quoteapproval || "Not recorded") + (q.statecode === 3 ? " &middot; Cancelled" : "") +
        '</div><div style="overflow-x:auto"><table><tr><th>Line</th><th>Item</th><th>Line Opportunity</th><th class="n">Quantity</th><th class="n">List / unit</th><th class="n">Target / unit</th><th class="n">' +
        (disc ? "Discount %" : "Offered / unit") + '</th><th class="n">Final / unit</th><th class="n">Line total</th></tr>' + (rows || '<tr><td colspan="9">No quote lines found.</td></tr>') + "</table></div></div>";
    });
    h += '<div class="lk-card" style="margin-top:12px"><b>Proposal total: ' + (c.priced ? m(c.total) : "Incomplete pricing") + "</b>" +
      (!c.quotes.length ? "<div>No quotes linked to this record or its descendants, or included in its saved proposal.</div>" : "") +
      '<div class="lk-small" style="margin-top:8px">' + e(releaseError(c) || "Recorded approval covers the proposal total. Release checks this again using fresh data.") + "</div></div>";
    return h;
  }
  return { load: load, render: render, link: link, releaseError: releaseError };
}());
