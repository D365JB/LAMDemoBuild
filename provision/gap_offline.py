"""Gap package 'offline' (POC 9.1 / 9.3 / 9.7): make Field Service mobile offline real in forge.

Idempotent. Run:  python provision/gap_offline.py --org https://forge-lam.crm.dynamics.com

1. account.lam_mobiledevicepolicy (Offline package allowed / Online only / No device allowed at the tool).
2. Offline-enable the Lam tables the engineer needs (lam_fieldchange, lam_warrantyclaim) and KB feedback.
3. "Lam Field Engineer - Offline Profile": clone of the managed FS mobile profile, rescoped for Lam:
   - "my bookings" = bookings of the signed-in user (userid eq-userid); the presenter's user-type resource carries the WO 34590 booking;
   - work orders at customers whose device policy is "No device allowed" are excluded from the package;
   - KB = published Lam articles only, refreshed every 60 min (freshness), sync interval 5 min on WO data;
   - + Lam field changes, warranty claims, KB feedback.
   Assigned to the demo user and added to the Field Service Mobile app.
4. Org: conflict detection for mobile offline on (server wins + conflict surfaced to the user).
5. "Work Order - Mobile" form: an On-site debrief section (sign-off, expenses, summary) that works offline, plus mobile_wo_extras().
"""
import argparse
import json
import re
import urllib.request

import provision_schema as ps
from gaplock import lock
from mobile_wo import WO_MOBILE_FORM, mobile_wo_extras

PROFILE = "Lam Field Engineer - Offline Profile"
SOURCE_PROFILE = "b3fd54cf-42ae-e911-a836-000d3a315bf6"
FS_MOBILE_APP = "b57c46bf-afbc-f111-a05a-7ced8d717195"
DEMO_USER = "jbowen@HSOUSCloud.com"
MY_BOOKINGS = '<condition attribute="userid" operator="eq-userid"/>'
# earlier versions widened "my bookings" to the generic resource by name, which put WO 34590 on the phone twice; undo it
OLD_EITHER = ('<filter type="or"><condition attribute="name" operator="eq" value="Joseph Aurore"/>'
              '<condition attribute="userid" operator="eq-userid"/></filter>')
POLICY = ["Offline package allowed", "Online only (no offline storage)", "No device allowed at the tool"]
NO_DEVICE = 520000002
ACCOUNT_POLICY = {"100245": 520000000, "100247": NO_DEVICE}
OFFLINE_TABLES = ["lam_fieldchange", "lam_warrantyclaim", "feedback"]
SYNC_MIN = {"msdyn_workorder": 5, "bookableresourcebooking": 5, "msdyn_workorderproduct": 5, "msdyn_workorderservicetask": 5,
            "msdyn_customerasset": 15, "annotation": 5, "msdyn_timeentry": 5, "knowledgearticle": 60}
KB_FETCH = ('<fetch version="1.0" output-format="xml-platform" mapping="logical" distinct="false"><entity name="knowledgearticle">'
            '<all-attributes/><filter type="and"><condition attribute="statecode" operator="eq" value="3"/>'
            '<condition attribute="lam_articleid" operator="not-null"/></filter></entity></fetch>')
EXTRA_ITEMS = {
    "lam_fieldchange": '<fetch version="1.0" output-format="xml-platform" mapping="logical" distinct="false"><entity name="lam_fieldchange">'
                       '<all-attributes/><filter type="and"><condition attribute="statecode" operator="eq" value="0"/></filter></entity></fetch>',
    "lam_warrantyclaim": '<fetch version="1.0" output-format="xml-platform" mapping="logical" distinct="false"><entity name="lam_warrantyclaim">'
                         '<all-attributes/><filter type="and"><condition attribute="createdon" operator="last-x-days" value="365"/></filter></entity></fetch>',
    "feedback": '<fetch version="1.0" output-format="xml-platform" mapping="logical" distinct="false"><entity name="feedback">'
                '<all-attributes/><filter type="and"><condition attribute="createdby" operator="eq-userid"/>'
                '<condition attribute="createdon" operator="last-x-days" value="30"/></filter></entity></fetch>',
}
DEBRIEF_FIELDS = [("lam_signoffrequired", "Sign-off Required", "{67FAC785-CD58-4f9f-ABB3-4B7DDC6ED5ED}"),
                  ("lam_customersignoff", "Customer Sign-off", "{3EF39988-22BB-4f0b-BBBE-64B5A3748AEE}"),
                  ("lam_otherexpenses", "Other Expenses", "{533B9E00-756B-4312-95A0-DC888637AC78}"),
                  ("msdyn_workordersummary", "Work Order Summary (debrief)", "{E0DECE4B-6FC8-4a8f-A065-082708572369}")]


class Offline:
    def __init__(self, org):
        self.api = ps.Api(org, False)

    def q(self, path):
        return self.api.call("GET", path, solution=False).get("value", [])

    def _put(self, path, body):
        import time
        import urllib.error
        for n in range(8):
            req = urllib.request.Request(self.api.base + path, data=json.dumps(body).encode(), method="PUT",
                                         headers={"Authorization": "Bearer " + self.api.token, "Content-Type": "application/json",
                                                  "OData-Version": "4.0", "MSCRM.MergeLabels": "true", "MSCRM.SolutionUniqueName": ps.SOLUTION})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:
                    r.read()
                return
            except urllib.error.HTTPError as e:
                msg = e.read().decode()[:200]
                if e.code in (429, 503) or "in progress" in msg.lower():
                    time.sleep(20 * (n + 1))
                    continue
                raise RuntimeError(f"PUT {path} -> {e.code}: {msg}")
        raise RuntimeError(f"PUT {path} retries exhausted")

    def publish(self, xml):
        # other builders publish in parallel; PublishXml is serialised org-wide, so wait it out instead of failing
        import time
        for n in range(8):
            try:
                self.api.call("POST", "PublishXml", {"ParameterXml": f"<importexportxml>{xml}</importexportxml>"}, solution=False)
                return
            except RuntimeError as e:
                print("  publish busy, retrying:", str(e)[:120])
                time.sleep(30)
        print("  WARNING publish not done:", xml)

    def _published(self, ent, col):
        try:
            self.api.call("GET", f"{ent}s?$select={col}&$top=1", solution=False)
            return True
        except RuntimeError:
            return False

    # ------------------------------------------------------------------ 1. device policy
    def device_policy(self):
        r = ps.ensure_column(self.api, "account", ("lam_mobiledevicepolicy", "choice", "Mobile Device Policy", POLICY))
        print("  account.lam_mobiledevicepolicy:", r)
        if r == "created" or not self._published("account", "lam_mobiledevicepolicy"):
            self.publish("<entities><entity>account</entity></entities>")
        for num, val in ACCOUNT_POLICY.items():
            for a in self.q(f"accounts?$select=accountid,lam_mobiledevicepolicy&$filter=accountnumber eq '{num}'"):
                if a.get("lam_mobiledevicepolicy") != val:
                    self.api.call("PATCH", f"accounts({a['accountid']})", {"lam_mobiledevicepolicy": val}, solution=False)
                    print(f"  account {num} -> {POLICY[val - 520000000]}")

    # ------------------------------------------------------------------ 2. offline-enable tables
    def offline_tables(self):
        done = []
        for t in OFFLINE_TABLES:
            path = f"EntityDefinitions(LogicalName='{t}')"
            e = self.api.call("GET", path + "?$select=IsOfflineInMobileClient", solution=False)
            if e["IsOfflineInMobileClient"]["Value"]:
                continue
            full = self.api.call("GET", path, solution=False)
            full.pop("@odata.context", None)
            full["IsOfflineInMobileClient"]["Value"] = True
            self._put(path, full)
            done.append(t)
        if done:
            self.publish("<entities>" + "".join(f"<entity>{t}</entity>" for t in done) + "</entities>")
            print("  offline-enabled:", done)

    # ------------------------------------------------------------------ 3. profile
    # profiles are solution components: edits land in the unpublished layer, so read that layer and publish at the end
    def unpub(self, es, qs):
        return self.q(f"{es}/Microsoft.Dynamics.CRM.RetrieveUnpublishedMultiple()?{qs}")

    def profile(self):
        hit = self.unpub("mobileofflineprofiles", f"$select=mobileofflineprofileid&$filter=name eq '{PROFILE}'")
        if hit:
            pid = hit[0]["mobileofflineprofileid"]
        else:
            self.api.call("POST", f"mobileofflineprofiles({SOURCE_PROFILE})/Microsoft.Dynamics.CRM.CloneMobileOfflineProfile",
                          {"entity": {"@odata.type": "Microsoft.Dynamics.CRM.mobileofflineprofile", "mobileofflineprofileid": SOURCE_PROFILE}},
                          solution=False)
            copy = self.unpub("mobileofflineprofiles", "$select=mobileofflineprofileid,createdon&$filter=startswith(name,'Copy Of-Field Service Mobile')")
            pid = max(copy, key=lambda c: c["createdon"])["mobileofflineprofileid"]
            self.api.call("PATCH", f"mobileofflineprofiles({pid})", {
                "name": PROFILE, "description": "POC 9.1/9.3: Lam field engineer work package - the engineer's booked work orders (today + 7 days), "
                "their tools, procedures, tasks, parts and published Lam KB, plus field changes and warranty claims. Excluded: customers "
                "whose Mobile Device Policy is 'No device allowed at the tool'. WO data syncs every 5 min, KB every 60 min."}, solution=False)
            print("  cloned profile ->", PROFILE)
        for stray in self.unpub("mobileofflineprofiles", "$select=mobileofflineprofileid&$filter=startswith(name,'Copy Of-Field Service Mobile')"):
            if stray["mobileofflineprofileid"] != pid:
                self.api.call("DELETE", f"mobileofflineprofiles({stray['mobileofflineprofileid']})", solution=False)
        items = self.unpub("mobileofflineprofileitems", "$select=selectedentitytypecode,profileitementityfilter,syncintervalinminutes"
                           f"&$filter=_regardingobjectid_value eq {pid}")
        have = {i["selectedentitytypecode"] for i in items}
        changed = 0
        for i in items:
            ent, f = i["selectedentitytypecode"], i.get("profileitementityfilter") or ""
            body = {}
            nf = f.replace(OLD_EITHER, MY_BOOKINGS)
            if ent == "msdyn_workorder" and "lam_mobiledevicepolicy" not in nf:
                nf = nf.replace('<condition attribute="statecode" operator="eq" value="0"/>',
                                '<condition attribute="statecode" operator="eq" value="0"/>'
                                '<link-entity name="account" link-type="any" from="accountid" to="msdyn_serviceaccount"><filter type="or">'
                                '<condition attribute="lam_mobiledevicepolicy" operator="null"/>'
                                f'<condition attribute="lam_mobiledevicepolicy" operator="ne" value="{NO_DEVICE}"/></filter></link-entity>', 1)
            if ent == "knowledgearticle":
                nf = KB_FETCH
            if nf != f:
                body["profileitementityfilter"] = nf
            if ent in SYNC_MIN and i.get("syncintervalinminutes") != SYNC_MIN[ent]:
                body["syncintervalinminutes"] = SYNC_MIN[ent]
            if body:
                self.api.call("PATCH", f"mobileofflineprofileitems({i['mobileofflineprofileitemid']})", body, solution=False)
                changed += 1
        for ent, fx in EXTRA_ITEMS.items():
            if ent not in have:
                self.api.call("POST", "mobileofflineprofileitems", {
                    "name": ent, "selectedentitytypecode": ent, "recorddistributioncriteria": 3, "profileitementityfilter": fx,
                    "syncintervalinminutes": 15, "regardingobjectid@odata.bind": f"/mobileofflineprofiles({pid})"}, solution=False)
                changed += 1
        print(f"  profile items updated/added: {changed}")
        pub = self.q(f"mobileofflineprofiles?$select=name,isvalidated&$filter=mobileofflineprofileid eq {pid}")
        if changed or not pub or pub[0]["name"] != PROFILE:
            self.publish(f"<mobileofflineprofiles><mobileofflineprofile>{pid}</mobileofflineprofile></mobileofflineprofiles>")
            print("  profile items changed: check the profile shows as published (Power Platform admin center -> environment -> "
                  "Settings -> Mobile offline profiles -> Publish); unpublished edits do not reach the phone")
        print("  profile:", self.q(f"mobileofflineprofiles?$select=name,isvalidated,publishedon&$filter=mobileofflineprofileid eq {pid}"))
        return pid

    def assign(self, pid):
        uid = self.q(f"systemusers?$select=systemuserid&$filter=domainname eq '{DEMO_USER}'")[0]["systemuserid"]
        if not self.q(f"usermobileofflineprofilememberships?$select=usermobileofflineprofilemembershipid&$filter=_systemuserid_value eq {uid}"
                      f" and _mobileofflineprofileid_value eq {pid}"):
            self.api.call("POST", "usermobileofflineprofilememberships", {
                "name": "James Bowen - " + PROFILE, "MobileOfflineProfileId@odata.bind": f"/mobileofflineprofiles({pid})",
                "SystemUserId@odata.bind": f"/systemusers({uid})"}, solution=False)
            print("  assigned to", DEMO_USER)
        comps = self.q(f"appmodulecomponents?$select=objectid&$filter=_appmoduleidunique_value eq c41b6f29-37d9-4e13-92bc-3bc34836afd4 and componenttype eq 161")
        if pid not in {c["objectid"] for c in comps}:
            self.api.call("POST", "AddAppComponents", {"AppId": FS_MOBILE_APP, "Components": [
                {"@odata.type": "Microsoft.Dynamics.CRM.mobileofflineprofile", "mobileofflineprofileid": pid}]}, solution=False)
            print("  added to Field Service Mobile app")
        self.publish(f"<appmodules><appmodule>{FS_MOBILE_APP}</appmodule></appmodules>")

    # ------------------------------------------------------------------ 4. org conflict detection
    def org(self):
        o = self.q("organizations?$select=organizationid,isconflictdetectionenabledformobileclient,isduplicatedetectionenabledforofflinesync")[0]
        body = {k: True for k in ("isconflictdetectionenabledformobileclient", "isduplicatedetectionenabledforofflinesync") if not o[k]}
        if body:
            self.api.call("PATCH", f"organizations({o['organizationid']})", body, solution=False)
            print("  org:", body)

    # ------------------------------------------------------------------ 5. mobile WO form
    def form(self):
        with lock("form-msdyn_workorder"):
            x0 = x = self.api.call("GET", f"systemforms({WO_MOBILE_FORM})?$select=formxml", solution=False)["formxml"]
            if 'name="lam_wosec_offline"' not in x:
                rows = "".join(f'<row><cell id="{{{ps_guid(c)}}}" showlabel="true" locklevel="0"><labels><label description="{lbl}" languagecode="1033" />'
                               f'</labels><control id="{c}" classid="{cls}" datafieldname="{c}" disabled="false" /></cell></row>'
                               for c, lbl, cls in DEBRIEF_FIELDS if f'datafieldname="{c}"' not in x)
                sec = (f'<section name="lam_wosec_offline" showlabel="true" showbar="false" id="{{{ps_guid("lam_wosec_offline")}}}" IsUserDefined="0" '
                       'columns="1" labelwidth="115" celllabelalignment="Left" celllabelposition="Left" locklevel="0"><labels>'
                       '<label description="On-site Debrief (works offline)" languagecode="1033" /></labels><rows>' + rows + '</rows></section>')
                anchor = re.search(r'(<section name="lam_wosec_plan".*?</section>)', x, re.S)
                x = x[:anchor.end()] + sec + x[anchor.end():]
                print("  Work Order - Mobile: On-site Debrief section added")
            x = mobile_wo_extras(x)
            if x == x0:
                return
            self.api.call("PATCH", f"systemforms({WO_MOBILE_FORM})", {"formxml": x})
            self.publish("<entities><entity>msdyn_workorder</entity></entities>")
            print("  Work Order - Mobile: updated")


def ps_guid(seed):
    import uuid
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "lam-offline/" + seed))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--org", required=True)
    a = ap.parse_args()
    if "lamdemo" in a.org:
        raise SystemExit("offline package is forge-only")
    o = Offline(a.org)
    o.device_policy()
    o.offline_tables()
    pid = o.profile()
    o.assign(pid)
    o.org()
    o.form()
    print("offline done; profile", pid)


if __name__ == "__main__":
    main()
