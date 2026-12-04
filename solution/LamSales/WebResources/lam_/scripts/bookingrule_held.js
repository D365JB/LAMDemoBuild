// URS booking rule (S5-UC5.3 P4): a use case 5.3 work order that is held (awaiting customer authorization or in
// entitlement review) cannot be booked from the schedule board, the schedule assistant or the booking form.
// Registered as msdyn_bookingrule "Lam 5.3 held work order" -> LamBookingRules.heldWorkOrder.
var LamBookingRules = window.LamBookingRules || {};
LamBookingRules.heldWorkOrder = function (ctx) {
    var ok = { IsValid: true, Message: "", Type: "error" };
    try {
        var v = (ctx && ctx.newValues) || {};
        var req = String(v.ResourceRequirementId || "").replace(/[{}]/g, "");
        if (!req) { return ok; }
        var base = Xrm.Utility.getGlobalContext().getClientUrl() + "/api/data/v9.2/";
        var get = function (path) {
            var x = new XMLHttpRequest();
            x.open("GET", base + path, false);
            x.setRequestHeader("Accept", "application/json");
            x.setRequestHeader("OData-MaxVersion", "4.0");
            x.setRequestHeader("OData-Version", "4.0");
            x.send();
            return x.status === 200 ? JSON.parse(x.responseText) : null;
        };
        var r = get("msdyn_resourcerequirements(" + req + ")?$select=_msdyn_workorder_value");
        if (!r || !r._msdyn_workorder_value) { return ok; }
        var w = get("msdyn_workorders(" + r._msdyn_workorder_value + ")?$select=msdyn_name,lam_customerauth,lam_entitlementstatus"
            + "&$expand=msdyn_customerasset($select=lam_equipmentid)");
        if (!w || !w.msdyn_customerasset || ["12545", "33671"].indexOf(w.msdyn_customerasset.lam_equipmentid) < 0) { return ok; }
        var auth = w.lam_customerauth || "";
        if (w.lam_entitlementstatus === 520000002 || /^Held:/.test(auth)) {
            return { IsValid: false, Type: "error",
                Message: "Work order " + w.msdyn_name + " cannot be booked: " + (auth || "Held: entitlement review") + "." };
        }
    } catch (e) {
        return ok;
    }
    return ok;
};
