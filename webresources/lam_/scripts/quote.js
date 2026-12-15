/* Lam Research demo - Quote and Quote Line form logic (solution LamSales). Native D365 CPQ, no Experlogix.
   Quote:      "New Version" copies the quote and its lines into the next version (400123_v3 -> 400123_v4);
               "Set as Primary" marks this version primary for its opportunity. Held banner when SAP VC says invalid.
   Quote line: price method switch (Scene 1.2) - Discount: offered = list x (1 - discount %);
               Override: discount % is derived and approver + reason are required. Each new offered price is
               appended to "Offered Price (Each Round)" and becomes the final / quoted price. */
var Lam = window.Lam || {};
Lam.Quote = (function () {
    "use strict";
    var VERSION = { Configured: 520000000, Customer: 520000001, Accepted: 520000002 };
    var CONFIG = { NotChecked: 520000000, Valid: 520000001, Invalid: 520000002 };
    var NOTE = "lam_quote";
    var COPY = ["lam_configuration", "lam_serviceconfig", "lam_contractmonths", "lam_serviceorderno", "lam_customerproject", "description",
        "effectivefrom", "effectiveto", "paymenttermscode"];
    var LINE_COPY = ["lineitemnumber", "quantity", "priceperunit", "lam_listprice", "lam_targetprice", "lam_targetpricesource",
        "lam_offeredprice", "lam_finalprice", "lam_pricemethod", "lam_pricereason", "lam_pricerounds", "lam_discountpct",
        "lam_overrideapprover", "lam_creditamount", "lam_credittype", "lam_refurbished", "lam_onsite", "lam_coveredtool",
        "lam_commercialmodel", "lam_standardfeatures", "lam_optionalfeatures", "lam_servicelevel", "lam_contractpriceterms",
        "lam_toolset", "lam_equipmentids", "lam_toolconfiguration", "lam_application", "productdescription",
        "lam_servicestart", "lam_serviceend", "lam_linecost", "lam_waterfall"];

    function id(fc) {
        return fc.data.entity.getId().replace(/[{}]/g, "").toLowerCase();
    }

    function val(fc, name) {
        var a = fc.getAttribute(name);
        return a ? a.getValue() : null;
    }

    function onLoad(ctx) {
        var fc = ctx.getFormContext();
        fc.ui.clearFormNotification(NOTE);
        if (val(fc, "lam_configstatus") === CONFIG.Invalid) {
            fc.ui.setFormNotification("Configuration invalid in SAP VC - quote held until the configuration is corrected. See 'SAP VC Result'.",
                "ERROR", NOTE);
        } else if (val(fc, "lam_versiontype") === VERSION.Accepted) {
            fc.ui.setFormNotification("Accepted version - customer POs are matched to this version.", "INFO", NOTE);
        }
        gapNotices(fc);
        connectStudio(fc);
    }

    /* POC gap s1a: release held by customer status, internal quote approval, open non-standard requests on the lines */
    function gapNotices(fc) {
        if (!id(fc)) { return; }
        Xrm.WebApi.retrieveRecord("quote", id(fc), "?$select=lam_releasehold,lam_quoteapproval").then(function (q) {
            var hold = q.lam_releasehold, appr = q.lam_quoteapproval;
            if (hold) { fc.ui.setFormNotification(hold, "WARNING", "lam_qhold"); } else { fc.ui.clearFormNotification("lam_qhold"); }
            if (appr) { fc.ui.setFormNotification("Quote approval - " + appr, /^Blocked/.test(appr) ? "ERROR" : "INFO", "lam_qappr"); } else { fc.ui.clearFormNotification("lam_qappr"); }
        }, function () { /* notice only */ });
        Xrm.WebApi.retrieveMultipleRecords("quotedetail", "?$select=quotedetailid&$filter=_quoteid_value eq " + id(fc)).then(function (r) {
            if (!r.entities.length) { return null; }
            var f = r.entities.map(function (l) { return "_lam_quotedetail_value eq " + l.quotedetailid; }).join(" or ");
            return Xrm.WebApi.retrieveMultipleRecords("incident", "?$select=lam_caseid&$filter=lam_approvalstatus eq 520000000 and (" + f + ")");
        }).then(function (r) {
            var open = r ? r.entities.map(function (c) { return c.lam_caseid; }) : [];
            if (open.length) {
                fc.ui.setFormNotification("Open non-standard request " + open.join(", ") + " - quote approval is blocked until the product line manager decides.", "WARNING", "lam_qnsr");
            } else { fc.ui.clearFormNotification("lam_qnsr"); }
        }, function () { /* notice only */ });
    }

    /* Studio tab (lam_/html/quotestudio.html): hand it the form context so its actions run the ribbon commands on this form.
       The iframe can load late (cold cache) or be recreated (tab switch), so keep checking and re-link any Studio without a context. */
    var studioTimer = null;
    function connectStudio(fc) {
        var ctl = fc.getControl("WebResource_lam_qsec_studio");
        if (!ctl || !ctl.getContentWindow) { return; }
        if (studioTimer) { clearInterval(studioTimer); }
        var formId = id(fc), busy = false;
        function link() {
            if (busy) { return; }
            var alive;
            try { alive = !!(fc.data && fc.data.entity) && id(fc) === formId; } catch (e) { alive = false; }
            if (!alive) { clearInterval(studioTimer); studioTimer = null; return; }
            busy = true;
            ctl.getContentWindow().then(function (w) {
                busy = false;
                if (w && typeof w.setContext === "function" && !w.fc) { w.setContext(fc, window.Lam || Lam); }
            }, function () { busy = false; });
        }
        link();
        studioTimer = setInterval(link, 500);
    }

    function bind(rec, nav, set, lookup) {
        if (lookup) { rec[nav + "@odata.bind"] = "/" + set + "(" + lookup + ")"; }
    }

    /* ---------- New Version ---------- */
    function newVersion(fc, tabName) {
        var qid = id(fc);
        return fc.data.save().then(function () {
            return Xrm.WebApi.retrieveRecord("quote", qid, "?$select=name,quotenumber,lam_quoteversionid," + COPY.join(",") +
                ",_customerid_value,_opportunityid_value,_pricelevelid_value,_transactioncurrencyid_value");
        }).then(function (q) {
            var base = (q.lam_quoteversionid || q.quotenumber || "").split("_v")[0].split("-")[0];
            return Xrm.WebApi.retrieveMultipleRecords("quote", "?$select=lam_quoteversionid&$filter=startswith(lam_quoteversionid,'" + base + "_v')")
                .then(function (all) {
                    var rev = all.entities.reduce(function (m, e) {
                        var n = parseInt((e.lam_quoteversionid || "").split("_v")[1], 10);
                        return isNaN(n) ? m : Math.max(m, n);
                    }, 1) + 1;
                    return Xrm.WebApi.retrieveMultipleRecords("quotedetail", "?$select=" + LINE_COPY.join(",") +
                        ",_productid_value,_uomid_value,_lam_lineopportunity_value&$filter=_quoteid_value eq " + qid + "&$orderby=lineitemnumber asc")
                        .then(function (lines) { return { q: q, base: base, rev: rev, lines: lines.entities }; });
                });
        }).then(function (s) {
            var q = s.q, vid = s.base + "_v" + s.rev;
            var rec = {
                name: "Quote " + vid, quotenumber: s.base + "-" + s.rev, lam_quoteversionid: vid,
                lam_versiontype: VERSION.Configured, lam_isprimary: false, lam_configstatus: CONFIG.NotChecked,
                lam_changesfromprevious: "Created from " + (q.lam_quoteversionid || q.quotenumber) + ". Describe the changes in this version."
            };
            COPY.forEach(function (c) { if (q[c] !== null && q[c] !== undefined) { rec[c] = q[c]; } });
            bind(rec, "customerid_account", "accounts", q._customerid_value);
            bind(rec, "opportunityid", "opportunities", q._opportunityid_value);
            bind(rec, "pricelevelid", "pricelevels", q._pricelevelid_value);
            bind(rec, "transactioncurrencyid", "transactioncurrencies", q._transactioncurrencyid_value);
            bind(rec, "lam_priorquote", "quotes", qid);
            rec.quote_details = s.lines.map(function (l) {
                var d = { ispriceoverridden: true };
                LINE_COPY.forEach(function (c) { if (l[c] !== null && l[c] !== undefined) { d[c] = l[c]; } });
                bind(d, "productid", "products", l._productid_value);
                bind(d, "uomid", "uoms", l._uomid_value);
                bind(d, "lam_lineopportunity", "opportunities", l._lam_lineopportunity_value);
                return d;
            });
            return Xrm.WebApi.createRecord("quote", rec).then(function (r) { return { id: r.id, vid: vid }; });
        }).then(function (r) {
            if (tabName) { return Xrm.Navigation.navigateTo({ pageType: "entityrecord", entityName: "quote", entityId: r.id, tabName: tabName }); }
            return Xrm.Navigation.openForm({ entityName: "quote", entityId: r.id });
        }).catch(function (e) {
            fc.ui.setFormNotification("New version failed: " + e.message, "ERROR", NOTE);
        });
    }

    /* ---------- Set as Primary ---------- */
    function setPrimary(fc) {
        var opp = val(fc, "opportunityid");
        if (!opp || !opp.length) {
            fc.ui.setFormNotification("This quote has no opportunity.", "WARNING", NOTE);
            return;
        }
        var qid = id(fc), oid = opp[0].id.replace(/[{}]/g, "");
        Xrm.WebApi.retrieveMultipleRecords("quote", "?$select=quoteid&$filter=_opportunityid_value eq " + oid + " and lam_isprimary eq true")
            .then(function (r) {
                return Promise.all(r.entities.filter(function (e) { return e.quoteid !== qid; }).map(function (e) {
                    return Xrm.WebApi.updateRecord("quote", e.quoteid, { lam_isprimary: false });
                }));
            }).then(function () {
                fc.getAttribute("lam_isprimary").setValue(true);
                return fc.data.save();
            }).then(function () {
                return Xrm.WebApi.retrieveRecord("quote", qid, "?$select=lam_quoteversionid").then(function (r) { return syncProposal(oid, r.lam_quoteversionid); });
            }).then(function () {
                fc.ui.setFormNotification("This version is now the primary quote for the opportunity.", "INFO", NOTE);
            }, function (e) { fc.ui.setFormNotification(e.message, "ERROR", NOTE); });
    }

    /* swap the new primary into the deal's proposal quote list (e.g. 400123_v3 -> 400123_v4) */
    function syncProposal(oid, vid) {
        if (!vid) { return Promise.resolve(); }
        var fam = vid.split("_v")[0];
        return Xrm.WebApi.retrieveRecord("opportunity", oid, "?$select=_lam_deal_value").then(function (o) {
            if (!o._lam_deal_value) { return; }
            return Xrm.WebApi.retrieveRecord("opportunity", o._lam_deal_value, "?$select=lam_proposalquotes").then(function (d) {
                var cur = d.lam_proposalquotes || "", next = cur.replace(new RegExp(fam + "_v\\d+", "g"), vid);
                if (next !== cur) { return Xrm.WebApi.updateRecord("opportunity", o._lam_deal_value, { lam_proposalquotes: next }); }
            });
        }).catch(function () { });
    }

    function isSaved(fc) {
        return fc.ui.getFormType() !== 1;
    }

    function canSetPrimary(fc) {
        return isSaved(fc) && val(fc, "lam_isprimary") !== true;
    }

    function openRecommendedServices(fc) {
        if (!isSaved(fc)) { fc.ui.setFormNotification("Save the quote before opening recommended services.", "WARNING", NOTE); return; }
        Xrm.Navigation.navigateTo({
            pageType: "webresource",
            webresourceName: "lam_/html/gap_s1a.html",
            data: JSON.stringify({ view: "onequote", id: id(fc) })
        }, { target: 2, position: 1, width: { value: 82, unit: "%" }, height: { value: 88, unit: "%" }, title: "Recommended services" });
    }

    function canRecommendedServices(fc) {
        return isSaved(fc) && String(val(fc, "lam_quoteversionid") || "").toLowerCase().startsWith("400161");
    }

    return { onLoad: onLoad, newVersion: newVersion, setPrimary: setPrimary, openRecommendedServices: openRecommendedServices,
        isSaved: isSaved, canSetPrimary: canSetPrimary, canRecommendedServices: canRecommendedServices };
}());

Lam.QuoteLine = (function () {
    "use strict";
    var METHOD = { Override: 520000000, Discount: 520000001 };
    var NOTE = "lam_qline";
    var busy = false, pending = null;

    function attr(fc, n) { return fc.getAttribute(n); }
    function val(fc, n) { var a = attr(fc, n); return a ? a.getValue() : null; }
    function set(fc, n, v) { var a = attr(fc, n); if (a) { a.setValue(v); } }
    function money(v) { return "$" + Math.round(v).toLocaleString("en-US"); }

    function list(fc) {
        return val(fc, "lam_listprice") || val(fc, "baseamount") || null;
    }

    /* Organisation price method (env var lam_PriceMethod, POC gap s1a): once set in Sales settings, it decides the method and the per-line choice is locked */
    var orgMethod = null;
    function method(fc) { return orgMethod || val(fc, "lam_pricemethod"); }

    function applyMethod(fc) {
        var m = method(fc);
        var req = m === METHOD.Override ? "required" : "none";
        ["lam_overrideapprover", "lam_pricereason"].forEach(function (n) { var a = attr(fc, n); if (a) { a.setRequiredLevel(req); } });
        var d = fc.getControl("lam_discountpct"), o = fc.getControl("lam_offeredprice");
        if (d) { d.setDisabled(m === METHOD.Override); }
        if (o) { o.setDisabled(m === METHOD.Discount); }
    }

    function onDiscount(fc) {
        var l = list(fc), d = val(fc, "lam_discountpct");
        if (busy || method(fc) !== METHOD.Discount || !l || d === null) { return; }
        busy = true;
        set(fc, "lam_offeredprice", Math.round(l * (1 - d / 100)));
        busy = false;
    }

    function onOffered(fc) {
        var l = list(fc), o = val(fc, "lam_offeredprice");
        if (busy || !l || o === null) { return; }
        busy = true;
        set(fc, "lam_discountpct", Math.round((1 - o / l) * 10000) / 100);
        busy = false;
        var t = val(fc, "lam_targetprice");
        fc.ui.clearFormNotification(NOTE);
        if (t && o < t) {
            fc.ui.setFormNotification("Offered price " + money(o) + " is below the target price " + money(t) + ".", "WARNING", NOTE);
        }
    }

    function onSave(ctx) {
        var fc = ctx.getFormContext(), off = attr(fc, "lam_offeredprice");
        if (!off || !off.getIsDirty() || off.getValue() === null) { return; }
        var rounds = val(fc, "lam_pricerounds") || "";
        var n = (rounds.match(/Round \d+/g) || []).length + 1;
        var entry = "Round " + n + ": " + money(off.getValue());
        if (method(fc) === METHOD.Discount) { entry += " (" + val(fc, "lam_discountpct") + "% discount)"; }
        if (method(fc) === METHOD.Override && val(fc, "lam_overrideapprover")) {
            entry += " (override, " + val(fc, "lam_overrideapprover") + ")";
        }
        set(fc, "lam_pricerounds", rounds ? rounds + "; " + entry : entry);
        set(fc, "lam_finalprice", off.getValue());
        pending = off.getValue();
    }

    /* Quoted price follows the final price; written after save because priceperunit is often not on the form. */
    function onPostSave(ctx) {
        if (pending === null) { return; }
        var fc = ctx.getFormContext(), p = pending;
        pending = null;
        Xrm.WebApi.updateRecord("quotedetail", fc.data.entity.getId().replace(/[{}]/g, ""), { ispriceoverridden: true, priceperunit: p })
            .then(function () { fc.data.refresh(false); }, function (e) { fc.ui.setFormNotification(e.message, "ERROR", NOTE); });
    }

    function onLoad(ctx) {
        var fc = ctx.getFormContext();
        var a;
        if ((a = attr(fc, "lam_pricemethod"))) { a.addOnChange(function () { applyMethod(fc); onDiscount(fc); }); }
        if ((a = attr(fc, "lam_discountpct"))) { a.addOnChange(function () { onDiscount(fc); }); }
        if ((a = attr(fc, "lam_offeredprice"))) { a.addOnChange(function () { onOffered(fc); }); }
        fc.data.entity.addOnSave(onSave);
        if (fc.data.entity.addOnPostSave) { fc.data.entity.addOnPostSave(onPostSave); }
        applyMethod(fc);
        var src = val(fc, "lam_targetpricesource") || "";
        if (val(fc, "lam_targetprice") !== null && /^Set by product line manager/.test(src)) {
            var t = fc.getControl("lam_targetprice");
            if (t) { t.setDisabled(true); }
            fc.ui.setFormNotification("Target price " + money(val(fc, "lam_targetprice")) + " set once by the product line manager - locked.", "INFO", "lam_qtarget");
        }
        Xrm.WebApi.retrieveMultipleRecords("environmentvariabledefinition", "?$select=defaultvalue&$filter=schemaname eq 'lam_PriceMethod'" +
            "&$expand=environmentvariabledefinition_environmentvariablevalue($select=value)").then(function (r) {
            var d = r.entities[0], v = d && (d.environmentvariabledefinition_environmentvariablevalue || [])[0], name = v ? v.value : null; // only a value set in Sales settings locks the method; the default leaves it per line
            if (!METHOD[name]) { return; }
            orgMethod = METHOD[name];
            var c = fc.getControl("lam_pricemethod");
            if (c) { c.setDisabled(true); }
            fc.ui.setFormNotification("Price method: " + name + " (organisation setting).", "INFO", "lam_qmethod");
            applyMethod(fc);
        }, function () { /* keep the per-line method */ });
    }

    return { onLoad: onLoad };
}());
