/* Read-only, version-labelled history shared by the services Proposal and Contract Desk. */
var LQH = (function () {
  "use strict";
  var narrative = ["lam_propsummary", "lam_propscope", "lam_propvalue", "lam_propassumptions"];
  function version(q) { return /^(.*)_v([1-9]\d*)$/.exec(q.lam_quoteversionid || ""); }
  function all(entity, query) {
    return LK.X().WebApi.retrieveMultipleRecords(entity, query, 5000).then(function (r) {
      return r.nextLink ? all(entity, "?" + r.nextLink.split("?")[1]).then(function (rest) { return r.entities.concat(rest); }) : r.entities;
    });
  }
  function load(q) {
    var v = version(q), id = q.quoteid || LK.recordId();
    var family = v && q._opportunityid_value && q._customerid_value ? all("quote",
      "?$select=quoteid,lam_quoteversionid,_opportunityid_value,_customerid_value,totalamount,paymenttermscode,createdon,lam_quoterelease,lam_quotereleasedby,lam_quotereleasedon," +
      "lam_proposalstatus,lam_proposaldata," + narrative.join(",") + "&$filter=startswith(lam_quoteversionid,'" + v[1].replace(/'/g, "''") +
      "_v') and _opportunityid_value eq " + q._opportunityid_value + " and _customerid_value eq " + q._customerid_value) : Promise.resolve([q]);
    return family.then(function (rows) {
      rows = rows.filter(function (r) {
        var rv = version(r);
        return r.quoteid === id || (v && rv && rv[1] === v[1] && r._opportunityid_value === q._opportunityid_value && r._customerid_value === q._customerid_value);
      });
      if (!rows.some(function (r) { return r.quoteid === id; })) { rows.push(Object.assign({ quoteid: id }, q)); }
      rows.sort(function (a, b) { return Number((version(b) || [])[2] || 0) - Number((version(a) || [])[2] || 0); });
      function filter(field) { return rows.map(function (r) { return field + " eq " + r.quoteid; }).join(" or "); }
      return Promise.all([
        all("annotation", "?$select=annotationid,_objectid_value,subject,notetext,filename,isdocument,createdon&$filter=(" + filter("_objectid_value") + ")&$orderby=createdon desc"),
        all("lam_integrationlog", "?$select=lam_integrationlogid,_lam_quote_value,lam_operation,lam_logstatus,lam_businessstate,createdon&$filter=(" + filter("_lam_quote_value") + ")&$orderby=createdon desc"),
        all("quotedetail", "?$select=_quoteid_value,lam_equipmentids,lam_waterfall&$filter=(" + filter("_quoteid_value") + ")")
      ]).then(function (r) { return { versions: rows, notes: r[0], events: r[1], lines: r[2] }; });
    });
  }
  function carry(q, snapshot, versions) {
    if (q.lam_proposaldata) { return q; }
    var v = version(q);
    if (!v) { return q; }
    var source = versions.filter(function (r) {
      var rv = version(r);
      return rv && rv[1] === v[1] && Number(rv[2]) < Number(v[2]) &&
        r._opportunityid_value === q._opportunityid_value && r._customerid_value === q._customerid_value &&
        narrative.some(function (key) { return !!r[key]; });
    }).sort(function (a, b) { return Number(version(b)[2]) - Number(version(a)[2]); })[0];
    if (!source) { return q; }
    var draft = Object.assign({}, q);
    narrative.forEach(function (key) { draft[key] = source[key] || ""; });
    draft.lam_proposalstatus = 520000000;
    draft.lam_proposaldata = JSON.stringify(Object.assign({}, snapshot, {
      path: "Carried forward", carriedFrom: source.lam_quoteversionid, reviewRequired: true
    }));
    return draft;
  }
  function pre(text) { return '<pre style="white-space:pre-wrap;overflow-wrap:anywhere;font:inherit">' + LK.esc(text || "") + "</pre>"; }
  function proposal(q) {
    var h = narrative.map(function (key, i) {
      return q[key] ? "<b>" + ["Executive summary", "Scope", "Value", "Assumptions"][i] + "</b>" + pre(q[key].replace("[[TABLE]]", "")) : "";
    }).join("");
    if (q.lam_proposaldata) {
      try {
        var data = JSON.parse(q.lam_proposaldata);
        h += "<div>Saved proposal snapshot: " + LK.esc(data.terms || "") + " &middot; " + LK.money(data.total) + "</div>" +
          '<table style="width:100%"><tr><th>Tool</th><th>Service</th><th>Start</th><th>End</th><th>Amount</th></tr>' +
          (data.lines || []).map(function (l) { return "<tr><td>" + LK.esc(l.eq) + "</td><td>" + LK.esc(l.product) + "</td><td>" +
            LK.esc(l.start) + "</td><td>" + LK.esc(l.end) + "</td><td>" + LK.money(l.price) + "</td></tr>"; }).join("") + "</table>";
      } catch (e) { h += "<div>Saved proposal snapshot could not be parsed.</div>" + pre(q.lam_proposaldata); }
    }
    return h;
  }
  function render(selector, q, data) {
    var box = LK.$(selector), esc = LK.esc;
    box.innerHTML = '<details class="lk-card" style="padding:14px 16px;margin-top:12px"><summary style="cursor:pointer;font-weight:600">Quote history &amp; documents &middot; ' +
      data.versions.length + ' version(s)</summary><div class="lk-small lk-muted" style="margin:8px 0">Shared history for this quote family. Evidence remains on its original version; past releases do not approve or release the current quote.</div>' +
      '<button class="lk-btn" data-history-refresh>Refresh history</button>' +
      data.versions.map(function (v) {
        var id = v.quoteid, notes = data.notes.filter(function (n) { return n._objectid_value === id; });
        var events = data.events.filter(function (e) { return e._lam_quote_value === id; });
        var checks = data.lines.filter(function (l) { return l._quoteid_value === id && l.lam_waterfall; });
        return '<details style="margin-top:12px"><summary style="cursor:pointer"><b>' + esc(v.lam_quoteversionid) + "</b> &middot; " + LK.money(v.totalamount) +
          " &middot; " + esc(LK.fv(v, "paymenttermscode")) + (id === (q.quoteid || LK.recordId()) ? " &middot; Current record" : " &middot; Historical version") + "</summary>" +
          '<div class="lk-small lk-muted" style="margin:8px 0">Quote Approver: ' + esc(LK.fv(v, "lam_quoterelease") || "Not released") +
          (v.lam_quotereleasedby ? " by " + esc(v.lam_quotereleasedby) + " on " + esc(LK.day(v.lam_quotereleasedon)) : "") + "</div>" +
          proposal(v) +
          "<h4>Saved notes and documents</h4>" + (notes.map(function (n) {
            return "<div><b>" + esc(n.subject || n.filename || "Note") + "</b> &middot; " + esc(LK.day(n.createdon)) + pre(n.notetext) +
              (n.isdocument ? '<button class="lk-btn" data-history-note="' + esc(n.annotationid) + '">Download ' + esc(n.filename || "document") + "</button>" : "") + "</div>";
          }).join("") || '<div class="lk-small lk-muted">No saved notes or documents on this version.</div>') +
          "<h4>Pricing and check evidence</h4>" + (checks.map(function (l) {
            return "<details><summary>" + esc(l.lam_equipmentids || "Line evidence") + "</summary>" + pre(l.lam_waterfall) + "</details>";
          }).join("") || '<div class="lk-small lk-muted">No stored check evidence on this version.</div>') +
          "<h4>Integration events</h4>" + (events.map(function (e) {
            return '<div style="padding:6px 0;border-bottom:1px solid var(--line)"><b>' + esc(e.lam_operation) + "</b> &middot; " + esc(LK.fv(e, "lam_logstatus")) +
              " &middot; " + esc(LK.day(e.createdon)) + pre(e.lam_businessstate) + "</div>";
          }).join("") || '<div class="lk-small lk-muted">No integration events on this version.</div>') + "</details>";
      }).join("") + '<div data-history-error class="lk-small"></div></details>';
    box.querySelector("[data-history-refresh]").onclick = function () { mount(selector, q); };
    Array.prototype.forEach.call(box.querySelectorAll("[data-history-note]"), function (button) {
      button.onclick = function () {
        LK.X().WebApi.retrieveRecord("annotation", button.getAttribute("data-history-note"), "?$select=documentbody,filename,mimetype").then(function (note) {
          if (!note.documentbody) { throw new Error("The saved document has no attachment content."); }
          return LK.X().Navigation.openFile({ fileContent: note.documentbody, fileName: note.filename, mimeType: note.mimetype }, { openMode: 2 });
        }).catch(function (e) { box.querySelector("[data-history-error]").textContent = "Document download failed: " + e.message; });
      };
    });
  }
  function mount(selector, q) {
    var box = LK.$(selector);
    box.innerHTML = '<div class="lk-small">Loading quote history...</div>';
    return load(q).then(function (data) { render(selector, q, data); }, function (e) { failure(selector, q, e); });
  }
  function failure(selector, q, e) {
    var box = LK.$(selector);
    box.innerHTML = '<div class="lk-card" style="padding:14px">Quote history could not be loaded: ' + LK.esc(e.message) +
      ' <button class="lk-btn" data-history-retry>Retry</button></div>';
    box.querySelector("[data-history-retry]").onclick = function () { mount(selector, q); };
  }
  return { load: load, carry: carry, render: render, mount: mount, failure: failure };
}());
