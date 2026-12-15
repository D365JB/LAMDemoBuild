"""Reset only Scene 1.4a after shared-instance approval; omit --apply for a read-only preflight."""
import argparse
import json

from load_seed import Api, FORECAST, Loader, PUBLISHED, ch, finalize_opportunities, reset_scene_deal, rows, scene_deal_approval_baseline
from seed_ext.s1b import OPPS, QUOTES, SLOTS


def reset(api, apply=False):
    loader = Loader(api)
    opps = {}
    for key in ("70001", "70012", "23457", "23458", "90002"):
        found = loader.q("opportunities?$select=opportunityid,lam_oppid,lam_bookedvalue,lam_opptype"
                         f"&$filter=lam_oppid eq '{key}'")
        if len(found) != 1:
            raise RuntimeError(f"Expected exactly one opportunity {key}; found {len(found)}")
        opps[key] = found[0]
    versions = loader.q("quotes?$select=quoteid,lam_quoteversionid,statecode"
                        "&$filter=startswith(lam_quoteversionid,'400231_v')")
    original = [q for q in versions if q["lam_quoteversionid"] == "400231_v1"]
    if len(original) != 1:
        raise RuntimeError("Expected exactly one original quote 400231_v1")
    if original[0]["statecode"] != 0:
        raise RuntimeError("400231_v1 is not Draft; inspect its platform state before restoring its prices")
    quote = original[0]["quoteid"]
    bookings = loader.q("lam_bookings?$select=lam_bookingid,lam_ponumber"
                        "&$filter=lam_ponumber eq '4500098780'")
    slots = loader.q("lam_slotrequests?$select=lam_slotrequestid,lam_name"
                     "&$filter=lam_name eq 'CTL-610047'")
    if len(bookings) != 1 or len(slots) != 1:
        raise RuntimeError("Expected exactly one PO 4500098780 and slot CTL-610047")
    booking, slot = bookings[0]["lam_bookingid"], slots[0]["lam_slotrequestid"]
    other_bookings = loader.q("lam_bookings?$select=lam_bookingid,lam_ponumber"
                              f"&$filter=_lam_opportunity_value eq {opps['23457']['opportunityid']}"
                              " and lam_ponumber ne '4500098780'")
    if other_bookings:
        raise RuntimeError("FID 23457 has other POs; inspect them before resetting its booked value")
    scoped = [f"_lam_opportunity_value eq {opps[k]['opportunityid']}" for k in ("70001", "70012", "23457", "23458")]
    scoped += [f"_lam_quote_value eq {q['quoteid']}" for q in versions]
    scoped += [f"_lam_booking_value eq {booking}", f"_lam_slotrequest_value eq {slot}"]
    active = loader.q("lam_integrationlogs?$select=lam_integrationlogid,lam_operation&$filter=(" +
                      " or ".join(scoped) + ") and (lam_logstatus eq 520000000 or lam_logstatus eq 520000001"
                      " or lam_logstatus eq 520000003) and lam_operation ne 'RequestApproval'")
    if active:
        raise RuntimeError("Scene operations are still running: " + ", ".join(r["lam_operation"] for r in active))
    line = next(q for q in QUOTES if q[0] == "400231_v1")[7][0]
    details = loader.q(f"quotedetails?$select=quotedetailid,lineitemnumber&$filter=_quoteid_value eq {quote}")
    base_line = [r for r in details if r["lineitemnumber"] == line[0]]
    if len(base_line) != 1:
        raise RuntimeError("Expected the original tool line on 400231_v1")
    orders = loader.q("salesorders?$select=salesorderid&$filter=lam_customerpo eq '4500098780'")
    preserved = [
        ("opportunities", "opportunityid", loader.q("opportunities?$filter=lam_oppid eq '23456'")),
        ("quotes", "quoteid", loader.q("quotes?$filter=startswith(lam_quoteversionid,'400123_v') or lam_quoteversionid eq '400232_v1'")),
        ("lam_bookings", "lam_bookingid", loader.q("lam_bookings?$filter=lam_ponumber eq '4500098778'")),
        ("salesorders", "salesorderid", loader.q("salesorders?$filter=lam_customerpo eq '4500098778'")),
    ]
    print("Scene 1.4a: restore 70001 Approved/20M; 23457 unlinked; 23458 in 70012; "
          "400231_v1 primary; CTL-610047; PO 4500098780 Received.")
    print("Preserve PO 4500098778, FID 23458's existing booked value, the 400123 quote family and all other scenes.")
    if not apply:
        print("Read-only preflight passed. No records changed.")
        return

    def patch(entityset, rid, body):
        api.call("PATCH", f"{entityset}({rid})", body, solution=False)

    def delete_rows(entityset, pk, flt):
        for r in loader.q(f"{entityset}?$select={pk}&$filter={flt}"):
            api.call("DELETE", f"{entityset}({r[pk]})", solution=False)

    for order in orders:
        api.call("DELETE", f"salesorders({order['salesorderid']})", solution=False)
    for es, pk, column in (
        ("tasks", "activityid", "_regardingobjectid_value"), ("emails", "activityid", "_regardingobjectid_value"),
        ("lam_agentactions", "lam_agentactionid", "_lam_booking_value"),
        ("lam_integrationlogs", "lam_integrationlogid", "_lam_booking_value"),
    ):
        delete_rows(es, pk, f"{column} eq {booking}")
    body = {"lam_name": "PO 4500098780", "lam_bookingstatus": ch("lam_booking", "lam_bookingstatus", "Received"),
            "lam_holdreason": None, "lam_bookedvalue": None, "lam_sapsoid": None, "lam_agentfindings": None,
            "lam_poquoteref": "400231_v1"}
    for column in ("lam_opportunity", "lam_quote"):
        body[loader.nav("lam_booking", column) + "@odata.bind"] = None
    patch("lam_bookings", booking, body)

    sid, oid, ver, requested, committed, status, location = next(s for s in SLOTS if s[0] == "CTL-610047")
    body = {"lam_slotstatus": ch("lam_slotrequest", "lam_slotstatus", status), "lam_requesteddate": requested,
            "lam_committedshipdate": committed, "lam_approveddate": "2027-01-10", "lam_kinaxisref": None,
            "lam_buildlocation": location}
    loader.bind(body, "lam_slotrequest", "lam_quote", "quotes", quote)
    patch("lam_slotrequests", slot, body)
    delete_rows("lam_integrationlogs", "lam_integrationlogid", f"_lam_slotrequest_value eq {slot}")

    for version in versions:
        qid = version["quoteid"]
        delete_rows("lam_integrationlogs", "lam_integrationlogid", f"_lam_quote_value eq {qid}")
        delete_rows("annotations", "annotationid", f"_objectid_value eq {qid}")
        if qid != quote:
            if version["statecode"] != 0:
                patch("quotes", qid, {"statecode": 0, "statuscode": 1})
            api.call("DELETE", f"quotes({qid})", solution=False)
    patch("quotes", quote, {
        "lam_isprimary": True, "lam_versiontype": ch("quote", "lam_versiontype", "Accepted"),
        "lam_configuration": next(q for q in QUOTES if q[0] == ver)[6],
        "lam_changesfromprevious": None, "lam_approvedby": None,
        "lam_releasehold": None, "lam_releaseddate": None,
        "lam_configstatus": ch("quote", "lam_configstatus", "Not Checked"),
        "lam_quoteapproval": None, "lam_approveddate": None,
    })
    _, _, qty, list_price, price, discount, credit, covered = line
    patch("quotedetails", base_line[0]["quotedetailid"], {
        "quantity": qty, "ispriceoverridden": True, "priceperunit": price, "lam_listprice": list_price,
        "lam_finalprice": price, "lam_discountpct": discount, "lam_creditamount": credit, "lam_coveredtool": covered,
    })
    for detail in details:
        if detail["quotedetailid"] != base_line[0]["quotedetailid"]:
            api.call("DELETE", f"quotedetails({detail['quotedetailid']})", solution=False)

    for key in ("23457", "23458"):
        seed = next(o for o in OPPS if o[0] == key)
        body = {"estimatedvalue": seed[4], "lam_gatestatus": None, "lam_orderreference": None}
        target = opps[seed[6]]["opportunityid"] if seed[6] else None
        body[loader.nav("opportunity", "lam_deal") + "@odata.bind"] = f"/opportunities({target})" if target else None
        loader.bind(body, "opportunity", "lam_parentopportunity", "opportunities", opps[seed[5]]["opportunityid"])
        if key == "23457":
            forecast = FORECAST[seed[7]["forecast"]]
            body.update(lam_bookedvalue=0, lam_customerrequesteddate=requested, lam_committedshipdate=committed,
                        msdyn_forecastcategory=forecast, lam_forecastpublished=None, lam_publishedcategory=PUBLISHED[forecast])
        patch("opportunities", opps[key]["opportunityid"], body)
        for es, pk, column in (
            ("lam_integrationlogs", "lam_integrationlogid", "_lam_opportunity_value"),
            ("tasks", "activityid", "_regardingobjectid_value"),
        ):
            if key == "23458" and es == "tasks":
                continue
            extra = " and lam_operation eq 'S1BJoinDeal'" if key == "23458" else ""
            delete_rows(es, pk, f"{column} eq {opps[key]['opportunityid']}" + extra)
    patch("opportunities", opps["70012"]["opportunityid"], {
        "estimatedvalue": 11000000, "lam_dealstatus": ch("opportunity", "lam_dealstatus", "Draft"),
        "lam_approvalsnapshot": None, "lam_approveddealvalue": None, "lam_costsnapshot": None,
        "lam_costatapproval": None, "lam_costdifference": None, "lam_approvalroute": None, "lam_gatestatus": None,
    })
    reset_scene_deal(loader, opps["70001"]["opportunityid"], next(r for r in rows("opportunities") if r["oppid"] == "70001"))
    for key, lookup in (("70001", "lam_deal"), ("70012", "lam_deal"), ("90002", "lam_parentopportunity")):
        rid = opps[key]["opportunityid"]
        children = loader.q(f"opportunities?$select=lam_bookedvalue,lam_opptype&$filter=_{lookup}_value eq {rid}")
        booked = sum(c.get("lam_bookedvalue") or 0 for c in children if c["lam_opptype"] in (520000002, 520000004))
        patch("opportunities", rid, {"lam_bookedvalue": booked})
    loader.opportunity_ids.update(opps[key]["opportunityid"] for key in ("70001", "70012", "23457", "23458"))
    finalize_opportunities(loader)
    for es, pk, records in preserved:
        for before in records:
            after = api.call("GET", f"{es}({before[pk]})", solution=False)
            if {k: v for k, v in before.items() if not k.startswith("@")} != {
                k: v for k, v in after.items() if not k.startswith("@")
            }:
                raise RuntimeError(f"Preservation check failed for {es}({before[pk]})")
    for key, expected in {
        "70001": {"estimatedvalue": 20000000, "lam_dealstatus": ch("opportunity", "lam_dealstatus", "Approved"),
                  "lam_approvalsnapshot": json.dumps(scene_deal_approval_baseline(
                      next(r for r in rows("opportunities") if r["oppid"] == "70001")), indent=1)},
        "70012": {"estimatedvalue": 11000000, "lam_bookedvalue": opps["23458"].get("lam_bookedvalue")},
        "23457": {"estimatedvalue": 9800000, "_lam_deal_value": None, "lam_bookedvalue": 0},
        "23458": {"_lam_deal_value": opps["70012"]["opportunityid"], "lam_bookedvalue": opps["23458"].get("lam_bookedvalue")},
    }.items():
        after = api.call("GET", f"opportunities({opps[key]['opportunityid']})", solution=False)
        if any(after.get(k) != v for k, v in expected.items()):
            raise RuntimeError(f"Reset verification failed for opportunity {key}")
    after_quote = loader.q("quotes?$select=lam_quoteversionid,lam_isprimary,totalamount&$filter=startswith(lam_quoteversionid,'400231_v')")
    if len(after_quote) != 1 or any(after_quote[0].get(k) != v for k, v in {
        "lam_quoteversionid": "400231_v1", "lam_isprimary": True, "totalamount": 9800000,
    }.items()):
        raise RuntimeError("Reset verification failed for quote family 400231")
    after_slot = api.call("GET", f"lam_slotrequests({slot})", solution=False)
    if any(after_slot.get(k) != v for k, v in {
        "lam_slotstatus": ch("lam_slotrequest", "lam_slotstatus", "Approved"), "_lam_quote_value": quote,
    }.items()) or not str(after_slot.get("lam_requesteddate", "")).startswith(requested) or not str(after_slot.get("lam_committedshipdate", "")).startswith(committed):
        raise RuntimeError("Reset verification failed for CTL-610047")
    after_booking = api.call("GET", f"lam_bookings({booking})", solution=False)
    if any(after_booking.get(k) != v for k, v in {
        "lam_bookingstatus": ch("lam_booking", "lam_bookingstatus", "Received"), "lam_sapsoid": None,
        "_lam_quote_value": None, "_lam_opportunity_value": None, "lam_holdreason": None,
    }.items()):
        raise RuntimeError("Reset verification failed for PO 4500098780")
    revised_emails = loader.q("emails?$select=activityid&$filter=startswith(subject,'Revised order confirmation: your PO 4500098780')")
    if revised_emails:
        raise RuntimeError("Reset verification failed: revised order confirmation remains after reset")
    change_logs = loader.q("lam_integrationlogs?$select=lam_integrationlogid&$filter=lam_operation eq 'S1BChangeOrder'")
    if change_logs:
        raise RuntimeError("Reset verification failed: change-order integration log remains after reset")
    print("Scene 1.4a reset complete. No approval flows, intake or other scenario resets were run.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--org", required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    reset(Api(args.org.rstrip("/"), False), args.apply)
