/* Lam Research demo (POC gap s1a, S1-UC1.3-E01): customers are mastered in Informatica MDM, so an account can't be keyed in
   directly. On a NEW account (main or quick create form) the rep gets a dialog that redirects to a New Customer Request (lead),
   pre-filled with the name typed so far, and Save is blocked. Accounts created by MDM/integration (Web API) are unaffected. */
var Lam = window.Lam || {};
Lam.S1aAccount = (function () {
  var NOTE = "lam_s1a_mdm", LEAD_FORM = "e3b6ddb7-8df0-4410-ac7b-fd32e5053d38";
  var MSG = "Customers are created only through Informatica MDM. Raise a New Customer Request: MDM checks duplicates and aliases, " +
    "screens sanctions, then creates the Prospect account here automatically.";

  function redirect(fc) {
    var nm = fc.getAttribute("name") && fc.getAttribute("name").getValue();
    Xrm.Navigation.openConfirmDialog({ title: "Create customers through MDM", text: MSG,
      confirmButtonLabel: "Raise New Customer Request", cancelButtonLabel: "Cancel" }, { height: 260, width: 520 }).then(function (r) {
      if (!r.confirmed) { return; }
      var p = { subject: "New customer request" + (nm ? ": " + nm : ""), lastname: "Requestor" };
      if (nm) { p.companyname = nm; }
      Xrm.Navigation.openForm({ entityName: "lead", formId: LEAD_FORM }, p);
    });
  }

  function onLoad(ctx) {
    var fc = ctx.getFormContext();
    if (fc.ui.getFormType() !== 1) { return; }
    fc.ui.setFormNotification("New customers come from MDM. This form can't be saved; use 'Raise New Customer Request'.", "WARNING", NOTE);
    fc.data.entity.addOnSave(function (e) {
      e.getEventArgs().preventDefault();
      redirect(fc);
    });
    redirect(fc);
  }

  return { onLoad: onLoad };
})();
window.Lam = Lam;
