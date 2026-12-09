var LamCustomerMaster = (function () {
    "use strict";
    function E(value) { return LK.esc(value == null ? "" : String(value)); }
    function fv(row, field) { return LK.fv(row, field) || ""; }
    function link(entity, id, text) {
        return id ? '<a class="lnk" href="#" data-e="' + E(entity) + '" data-i="' + E(id) + '">' + E(text) + "</a>" : E(text);
    }
    function card(title, body) { return '<section class="lk-card mdm-section"><h2>' + E(title) + "</h2>" + body + "</section>"; }
    function table(headers, rows, empty) {
        return rows.length ? '<div class="mdm-table"><table><thead><tr>' + headers.map(function (h) { return "<th>" + E(h) + "</th>"; }).join("") +
            "</tr></thead><tbody>" + rows.map(function (r) { return "<tr>" + r.map(function (c) { return "<td>" + c + "</td>"; }).join("") + "</tr>"; }).join("") +
            "</tbody></table></div>" : '<p class="lk-muted">' + E(empty) + "</p>";
    }
    function stamp(value) { return value ? new Date(value).toLocaleString() : "-"; }
    function load(root) {
        root.innerHTML = '<div class="lk-card" role="status">Loading customer master...</div>';
        return Promise.resolve().then(function () {
            if (!LK.X()) { throw new Error("Open Customer Master (MDM) inside Dynamics 365."); }
            return Promise.all([
                LK.get("lead", "?$select=leadid,lam_mdmrequestid,companyname,lam_aliases,address1_country,address1_city,lam_requestedby,lam_requesteddate,lam_requeststatus,lam_currentapprover,lam_duplicatecheckresult,lam_sanctionsresult,_lam_duplicateof_value,_parentaccountid_value,createdon&$filter=startswith(lam_mdmrequestid,'NCR-')&$orderby=lam_mdmrequestid"),
                LK.get("lam_integrationlog", "?$select=lam_name,lam_operation,lam_logstatus,lam_businessstate,createdon,_lam_lead_value&$filter=lam_system eq 520000003&$orderby=createdon desc&$top=50"),
                LK.get("account", "?$select=accountid,name,lam_mdmid,lam_sapsoldto,statuscode,lam_customerstatus&$filter=lam_mdmid eq '100260' or lam_mdmid eq '100245'"),
                LK.get("msdyn_functionallocation", "?$select=msdyn_name,lam_partnerid,lam_partnerfunction,_lam_account_value&$filter=lam_partnerfunction ne null&$orderby=msdyn_name"),
                LK.get("task", "?$select=subject,createdon,statecode,_ownerid_value,_regardingobjectid_value&$filter=contains(subject,'onboarding complete') or contains(subject,'is now Active')&$orderby=createdon desc"),
                LK.get("opportunity", "?$select=opportunityid,name,estimatedvalue,_customerid_value&$filter=lam_oppid eq '90004'")
            ]);
        }).then(function (r) {
            var leads = r[0], logs = r[1], accounts = r[2], partners = r[3], tasks = r[4], prospect = r[5][0];
            var html = card("Requests", table(
                ["Request", "Company (aliases)", "Country / city", "Requested by / on", "Status", "Waiting on", "Duplicate check", "Sanctions", "Account", "Evidence kept"],
                leads.map(function (l) {
                    var evidence = logs.filter(function (log) { return log._lam_lead_value === l.leadid; });
                    var account = l._lam_duplicateof_value ? "Existing: " + link("account", l._lam_duplicateof_value, fv(l, "_lam_duplicateof_value")) :
                        l._parentaccountid_value ? link("account", l._parentaccountid_value, fv(l, "_parentaccountid_value")) : "-";
                    return [link("lead", l.leadid, l.lam_mdmrequestid),
                        "<b>" + E(l.companyname) + "</b>" + (l.lam_aliases ? '<div class="lk-small lk-muted">' + E(l.lam_aliases) + "</div>" : ""),
                        E([l.address1_country, l.address1_city].filter(Boolean).join(" / ")),
                        E(l.lam_requestedby || "-") + '<div class="lk-small lk-muted">' + E(l.lam_requesteddate || "") + "</div>",
                        E(fv(l, "lam_requeststatus") || "-"), E(l.lam_currentapprover || "-"), E(l.lam_duplicatecheckresult || "-"),
                        E(fv(l, "lam_sanctionsresult") || "-"), account,
                        evidence.length ? evidence.map(function (log) { return E(log.lam_operation) + " " + E(stamp(log.createdon)); }).join("<br>") : "Request record + checks on the lead"];
                }), "No customer requests found.") +
                '<p class="note"><b>Minimum information for a prospect:</b> request ID, legal name, known aliases, country, city, request type (new / existing customer) and requesting rep. Duplicate and sanctions screening run in MDM before a prospect is created.</p>' +
                '<p class="note">NCR-2001 created Customer 1 APAC Ltd. (100245); NCR-2003 is Customer 4 Foundry (100260); NCR-2002 is the duplicate pointed to 100245.</p>');
            if (prospect) {
                html += card("Opportunities opened for the prospect", table(["Strategic opportunity", "Account", "Expected value"],
                    [[link("opportunity", prospect.opportunityid, prospect.name), E(fv(prospect, "_customerid_value")),
                        E(prospect.estimatedvalue == null ? "-" : Number(prospect.estimatedvalue).toLocaleString("en-US"))]], "") +
                    '<p class="note">Transactions FID 23470 and FID 23471 sit under it; a Prospect can be quoted and slotted, but not booked.</p>');
            }
            html += card("Accounts from MDM", table(["MDM ID", "Account", "Status", "SAP sold-to"], accounts.map(function (a) {
                return [E(a.lam_mdmid), link("account", a.accountid, a.name), E(fv(a, "lam_customerstatus") || fv(a, "statuscode")),
                    E(a.lam_sapsoldto || (/Prospect/.test(fv(a, "lam_customerstatus")) ? "Not yet (set on activation)" : "-"))];
            }), "No scenario customer accounts found."));
            html += card("Partner functions mastered in Informatica MDM", table(["Partner", "Function", "Partner ID", "Account"],
                partners.filter(function (p) { return accounts.some(function (a) { return a.accountid === p._lam_account_value; }); }).map(function (p) {
                    return [E(p.msdyn_name), E(fv(p, "lam_partnerfunction")), E(p.lam_partnerid), E(fv(p, "_lam_account_value"))];
                }), "No partner functions found for these accounts.") +
                '<p class="note">Sold-to and ship-to partners come from MDM and are distributed to SAP; PO Intake resolves ship-to against these records.</p>');
            html += card("Sales rep notified when onboarding completes", table(["Task", "Assigned to", "Created", "Status"], tasks.map(function (t) {
                return [E(t.subject), E(fv(t, "_ownerid_value")), E(stamp(t.createdon)), E(fv(t, "statecode"))];
            }), "No notification yet: it is created when MDM activates the customer."));
            root.innerHTML = html;
        }).catch(function (error) {
            root.innerHTML = '<div class="lk-card" role="alert">Customer Master could not load: ' + E(error.message || error) + "</div>";
        });
    }
    return { load: load };
}());
