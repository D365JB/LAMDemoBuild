"""Generates seed CSVs for the Lam DT R2 demo, aligned to Lam's POC attribute workbook v1.0 (Nov 6 2026).
IDs, names and values come from the workbook (Scenarios 1-5). Values marked "(synthetic)" fill gaps the
workbook leaves blank or carry the POC exception test cases. Replace with Lam's data pack when issued.
Run: python data/generate_seed.py  -> writes data/seed/*.csv
"""
import csv
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent / "seed"
OUT.mkdir(exist_ok=True)
for old in OUT.glob("*.csv"):
    old.unlink()


def xl(n):
    """Excel serial -> ISO date (46388 = 2027-01-01)."""
    return (date(1899, 12, 30) + timedelta(days=int(n))).isoformat() if n not in ("", None) else ""


def write(name, rows):
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(OUT / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, restval="")
        w.writeheader()
        w.writerows(rows)
    print(f"{name}.csv: {len(rows)} rows")


ADDR1 = "9F, Zhifu Rd., Zhongshan Dist."
# ------------------------------------------------------------------ accounts (customer ID = lam_mdmid)
write("accounts", [
    dict(key="100200", name="Customer 1 Global Corp.", parent="", status="Active", tier="T1", servicetier="Premium", region="APAC", currency="USD", credit="Clear", owner="Mr. John Doe", paymentterms="", incoterms="", country="Taiwan", note="Global parent (synthetic ID)"),
    dict(key="100245", name="Customer 1 APAC Ltd.", parent="100200", status="Active", tier="T1", servicetier="Premium", region="APAC", currency="TWD", credit="Clear", owner="Mr. John Doe", paymentterms="Net 30", incoterms="EXW", warrantyterms="Standard 12-month tool warranty (synthetic)", docsrequired="PO referencing quote version; ship-to partner ID", rules_effective=xl(46388), country="Taiwan", note="Scenario 1-5 customer"),
    dict(key="100201", name="Customer 2 Global Corp.", parent="", status="Active", tier="T1", servicetier="Premium", region="APAC", currency="USD", credit="Clear", owner="Mr. John Doe", country="Taiwan", note="Global parent (synthetic ID)"),
    dict(key="100246", name="Customer 2 APAC Ltd.", parent="100201", status="Active", tier="T1", servicetier="Premium", region="APAC", currency="TWD", credit="Clear", owner="Mr. John Doe", paymentterms="Net 30", incoterms="EXW", country="Taiwan", note="S3 CoC (Fab 10) and Fleet Matching (Fab 12A) customer (synthetic ID)"),
    dict(key="100202", name="Customer 3 Global Corp.", parent="", status="Active", tier="T2", servicetier="Basic", region="APAC", currency="USD", credit="Clear", owner="Mr. John Doe", country="Taiwan", note="Global parent (synthetic ID)"),
    dict(key="100247", name="Customer 3 APAC Ltd.", parent="100202", status="Active", tier="T2", servicetier="Basic", region="APAC", currency="TWD", credit="On Hold", owner="Mr. John Doe", country="Taiwan", note="Access-test-only customer: Customer 1 users must not see its records"),
    dict(key="100260", name="Customer 4 Foundry", parent="", status="Prospect", tier="T3", servicetier="Basic", region="APAC", currency="USD", credit="Clear", owner="Mr. John Doe", paymentterms="Net 30", incoterms="EXW", country="Singapore", note="(synthetic) Scene 1.6 new customer: Prospect from MDM (NCR-2003); quoting allowed, booking held until Active"),
])

# ------------------------------------------------------------------ fabs + partner (sold-to/bill-to/ship-to) records
write("fabs", [
    dict(code="FAB-1", partnerid="SITE-FAB-1", function="Site / Fab", parent="", account="100245", name="Fab 1", node="130 nm", region="APAC", badge="Yes", exportclass="EC-2", country="Taiwan", city="Taipei City", addr=ADDR1, postal="10466", plant="Lam APAC spares hub, plant 4100"),
    dict(code="F1-DOCK2", partnerid="300145", function="Ship-To", parent="FAB-1", account="100245", name="300145 - Customer 1 Fab 1", node="", region="APAC", badge="Yes", exportclass="EC-2", country="Taiwan", city="Taipei City", addr=ADDR1, postal="10466", plant="Lam APAC spares hub, plant 4100"),
    dict(code="C1-SOLDTO", partnerid="290", function="Sold-To", parent="", account="100245", name="290 - Customer 1 sold-to", region="APAC", badge="No", exportclass="EC-1", country="Taiwan", city="Taipei City", addr=ADDR1, postal="10466", plant=""),
    dict(code="F1-DOCK4", partnerid="489", function="Ship-To", parent="FAB-1", account="100245", name="489 - Customer 1 Fab 1 dock 4 (S4 order)", region="APAC", badge="Yes", exportclass="EC-2", country="Taiwan", city="Taipei City", addr=ADDR1, postal="10466", plant="Lam APAC spares hub, plant 4100"),
    dict(code="FAB-10", partnerid="SITE-FAB-10", function="Site / Fab", parent="", account="100246", name="Fab 10", node="(synthetic) 28 nm", region="APAC", badge="Yes", exportclass="EC-2", country="Taiwan", city="Hsinchu", addr="(synthetic) 10 Science Park Rd.", postal="300", plant="Lam APAC spares hub, plant 4100"),
    dict(code="FAB-12A", partnerid="SITE-FAB-12A", function="Site / Fab", parent="", account="100246", name="Fab 12A", node="(synthetic) 16 nm", region="APAC", badge="Yes", exportclass="EC-2", country="Taiwan", city="Hsinchu", addr="(synthetic) 12 Science Park Rd.", postal="300", plant="Lam APAC spares hub, plant 4100"),
    dict(code="C4-FAB-S1", partnerid="C4-FAB-S1", function="Ship-To", parent="", account="100260", name="C4-FAB-S1 - Customer 4 Singapore fab", node="(synthetic) 40 nm", region="APAC", badge="No", exportclass="EC-1", country="Singapore", city="Singapore", addr="(synthetic) 4 Woodlands Ave.", postal="738000", plant="Lam APAC spares hub, plant 4100"),
    dict(code="FAB-3", partnerid="SITE-FAB-3", function="Site / Fab", parent="", account="100247", name="Fab 3 (Customer 3)", node="(synthetic) 65 nm", region="APAC", badge="No", exportclass="EC-1", country="Taiwan", city="Taichung", addr="(synthetic) 3 Industrial Rd.", postal="407", plant="Lam APAC spares hub, plant 4100"),
])

# ------------------------------------------------------------------ contacts
write("contacts", [
    dict(contactid="C-5001", account="100245", name="Jane Smith", salutation="Ms.", email="jane.smith@customer.example", role="Buyer", language="English", sites="Fab 1"),
    dict(contactid="C-5002", account="100245", name="Mei Chen", salutation="Ms.", email="mei.chen@customer1.example", role="Buyer", language="English", sites="Fab 1"),
    dict(contactid="C-5003", account="100245", name="Raj Patel", salutation="Mr.", email="raj.patel@customer1.example", role="Buyer", language="English", sites="Fab 1"),
    dict(contactid="C-5004", account="100245", name="Lin Wu", salutation="Mr.", email="lin.wu@customer1.example", role="Equipment Manager", language="Chinese (Traditional)", sites="Fab 1"),
    dict(contactid="C-5101", account="100246", name="Wei Chang", salutation="Mr.", email="wei.chang@customer2.example", role="Buyer", language="English", sites="Fab 10;Fab 12A"),
    dict(contactid="C-5201", account="100247", name="Jonas Weber", salutation="Mr.", email="jonas.weber@customer3.example", role="Buyer", language="English", sites="Fab 3"),
])

# ------------------------------------------------------------------ products: tools, configs, upgrades, software, services, features
P = []


def prod(sku, name, ptype, price="", cost="", **kw):
    P.append(dict(sku=sku, name=name, type=ptype, list_price=price, cost=cost, **kw))


prod("KIYO-GX", "Kiyo GX", "Tool", 12500000, 7600000, bu="Etch")
prod("FLEX-HX", "Flex HX", "Tool", 11000000, 6700000, bu="Etch")
prod("VANTEX-DX", "Vantex DX", "Tool", 14000000, 8500000, bu="Etch")
prod("AKARA-BX", "Akara BX", "Tool", 13000000, 7900000, bu="Etch")
prod("CFG-KGX-L6-6PM", "Kiyo GX, L6, 6 PMs", "Tool Configuration", 12500000, 7562500, toolmodel="KIYO-GX", material="(synthetic) MAT-KGX-L6-6PM", rules="(synthetic) 6 PMs max on L6 platform")
prod("CFG-KGX-4", "Kiyo GX_4", "Tool Configuration", 11800000, 7100000, toolmodel="KIYO-GX", material="(synthetic) MAT-KGX-4", rules="Reliant target configuration (S2 2.1)")
prod("CFG-VDX-L10-8PM", "Vantex DX, L10, 8 PMs", "Tool Configuration", 14500000, 8800000, toolmodel="VANTEX-DX")
prod("CFG-ABX-L6-6PM", "Akara BX, L6, 6 PMs", "Tool Configuration", 13200000, 8000000, toolmodel="AKARA-BX")
prod("UPG-KGX-RF2", "(synthetic) Kiyo GX RF upgrade kit - with configuration", "Upgrade Kit", 420000, 230000, compat="CFG-KGX-L6-6PM", kitproc="KB-2001")
prod("UPG-KGX-LINER", "(synthetic) Kiyo GX chamber liner kit - without configuration", "Upgrade Kit", 60000, 31000, compat="CFG-KGX-L6-6PM;CFG-KGX-4", kitproc="KB-2001")
prod("UPG-KGX-HTESC", "(synthetic) Kiyo GX high-temperature ESC upgrade", "Upgrade Kit", 180000, 95000, compat="CFG-KGX-4", kitproc="KB-2001")
prod("SW-EI-ANALYTICS", "Equipment intelligence analytics software", "Software", 150000, 20000, unit="12 months")
prod("NSR-3101-ITEM", "Non-standard request NSR-3101 item (synthetic description)", "Tool Configuration", 150000, 90000)
# service products (Lam service product types / commercial models)
prod("SVC-SPARES-FCST", "Spares Forecast Contract", "Service Product", "", "", svctype="Forecast Contracts", contracttype="Spares Forecast", model="Transactional Spares Pricing",
     std="1) On-site consignment for select parts", opt="EI with Parts Tracking Application", sl="Parts availability service level: 98% within 3 days", unit="Per part / 12 months")
prod("SVC-COC-OPT", "CoC Optimization", "Service Product", 0.25, "", svctype="Enablement Contracts", contracttype="Results-Based", model="Variable Pricing",
     std="1) Process module (PM) consumables 2) Preventative Maintenance 3) Dextro Cobot", opt="1) Corrective Maintenance 2) Non-consumable parts",
     sl="1) Parts availability service level: 98% within 4 hours 2) Wet clean Green-to-Green recovery time: 48 hours", unit="Per RF-minute; RF Min 1,000,000 / year")
prod("SVC-FLEET-MATCH", "Fleet Matching", "Service Product", 20000, 12000, svctype="A-Fab Contracts", contracttype="Service", model="Fixed Price",
     std="1) Predictive Maintenance Alerts 2) Consumable parts 3) Non-consumable parts 4) Preventative Maintenance 5) Dextro Cobot 6) EI",
     opt="1) etch rate within +/- 0.5% 2) Uniformity within +/- 0.25% 3) Tool uptime: >90%", sl="1) Parts availability service level: 98% within 4 hours", unit="Per month per PM")
FEATURE_PRICES = {"SVC-F-EIPT": (500, 275), "SVC-F-CM": (3000, 1900), "SVC-F-NCP": (2000, 1300),
                  "SVC-F-ETCHRATE": (1500, 800), "SVC-F-UNIF": (1500, 800), "SVC-F-UPTIME": (2500, 1500),
                  "SVC-F-PMCONS": (2500, 1600), "SVC-F-PM": (2000, 1250), "SVC-F-COBOT": (20000, 13000)}
# (synthetic) S3 3.2 results-based feature model: per 8-PM tool per year -> quantity, cost low, cost high, cost model, value model
FEATURE_MODEL = {
    "SVC-F-PMCONS": (16, 1400, 2000, "Consumable kit per PM wet clean: parts plus logistics",
                     "Parts on hand within 4 hours; fewer unplanned wet cleans"),
    "SVC-F-PM": (16, 1100, 1500, "Field engineer hours per preventative maintenance event",
                 "Planned instead of unplanned downtime; Green-to-Green recovery in 48 hours"),
    "SVC-F-COBOT": (1, 12000, 15000, "Dextro Cobot deployment and support per tool per year",
                    "Repeatable PMs, shorter PM duration and fewer post-PM excursions"),
    "SVC-F-CM": (6, 1500, 2600, "Engineer call-outs per tool per year", "Faster fault recovery returns RF-minutes to production"),
    "SVC-F-NCP": (7, 1100, 1800, "Non-consumable part replacements per tool per year", "No unplanned spend on worn non-consumable parts")}
for sku, name, kind in [("SVC-F-CONSIGN", "On-site consignment for select parts", "Standard"), ("SVC-F-EIPT", "EI with Parts Tracking Application", "Optional"),
                        ("SVC-F-PMCONS", "Process module (PM) consumables", "Standard"), ("SVC-F-PM", "Preventative Maintenance", "Standard"),
                        ("SVC-F-COBOT", "Dextro Cobot", "Standard"), ("SVC-F-CM", "Corrective Maintenance", "Optional"),
                        ("SVC-F-NCP", "Non-consumable parts", "Optional"), ("SVC-F-PDM", "Predictive Maintenance Alerts", "Standard"),
                        ("SVC-F-CP", "Consumable parts", "Standard"), ("SVC-F-EI", "EI", "Standard"),
                        ("SVC-F-ETCHRATE", "Etch rate within +/- 0.5%", "Optional"), ("SVC-F-UNIF", "Uniformity within +/- 0.25%", "Optional"),
                        ("SVC-F-UPTIME", "Tool uptime: >90%", "Optional")]:
    # Fleet optional features are priced per PM per month (synthetic); CoC features per event (3.2 cost model)
    price, cost = FEATURE_PRICES.get(sku, ("", ""))
    qty, low, high, cmodel, vmodel = FEATURE_MODEL.get(sku, ("", "", "", "", ""))
    prod(sku, name, "Service Feature", price, cost, featurekind=kind, qtyyear=qty, costlow=low, costhigh=high,
         costmodel=cmodel, valuemodel=vmodel)
write("products", P)

# ------------------------------------------------------------------ parts (exception cases re-skinned to Lam part number format)
write("parts", [
    dict(part="716-23455-021", desc="(synthetic desc) Edge ring, consumable", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=2000, cost=1150, plants="4100;1100", leadtime=30, note="S1/S3 spares forecast contract, on-site consignment"),
    dict(part="716-23455-020", desc="(synthetic desc) Edge ring, consumable (prior rev)", lifecycle="Superseded", supersededby="716-23455-021", alternates="716-23455-121", fru="", spare_eligible="Yes", price=1950, cost=1100, plants="4100", note="Superseded part -> show successor (S4)"),
    dict(part="716-23455-121", desc="(synthetic desc) Edge ring, alternate source", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=2050, cost=1180, plants="4100", note="Alternate"),
    dict(part="831-87374-086", desc="(synthetic desc) Electrostatic chuck assembly", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=96000, cost=52000, plants="4100;1100", leadtime=45, note="S4 spares order 45635456"),
    dict(part="716-23460-001", desc="(synthetic) Quartz window", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price="", cost=900, plants="4100", note="Missing price -> pricing workflow (S4 4.2)"),
    dict(part="839-11220-001", desc="(synthetic) Upper electrode", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=12000, cost=6500, plants="1100", note="Not extended to serving plant 4100"),
    dict(part="853-40010-001", desc="(synthetic) Chamber body weldment", lifecycle="Active", supersededby="", alternates="", fru="853-40010-901", spare_eligible="No", price="", cost=90000, plants="1100", note="Not sold as a spare; FRU alternative"),
    dict(part="853-40010-901", desc="(synthetic) Chamber liner FRU", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=9000, cost=4200, plants="4100", note="FRU alternative"),
    dict(part="853-55120-001", desc="(synthetic) Turbo pump", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=65000, cost=41000, plants="4100;1100", trade="Export licence check (synthetic)", note="Machine down; partial shipment from 4100 + Livermore"),
    dict(part="716-23989-009", desc="Silicon HER (hot edge ring)", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=8500, cost=4100, plants="4100", note="S5 CoC WO 34534; warranty / quality event"),
    dict(part="716-99232-001", desc="Quartz cover ring", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=3200, cost=1500, plants="4100", note="S5 CoC WO 34534"),
    dict(part="815-348982-090", desc="RF generator", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=58000, cost=33000, plants="4100", note="S5 Fleet Matching WO; exchange return"),
    dict(part="716-98900-001", desc="(synthetic desc) Install kit component", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=4100, cost=2000, plants="4100", note="S5 install - damaged in transit"),
    dict(part="P-10001", desc="ESC chuck assembly", lifecycle="Active", supersededby="", alternates="", fru="", spare_eligible="Yes", price=48000, cost=26000, plants="TW01", note="S5.3 scope change on billable WO (12545)"),
])

# ------------------------------------------------------------------ new customer requests -> leads
write("customer_requests", [
    dict(key="NCR-2001", name="Customer 1", country="Taiwan", requestedby="Mr. John Doe", requested=xl(46335), dupresult="No duplicate found", sanctions="Clear", approver="Master data steward (MDM)", status="Prospect Created", resulting="100245", aliases="", duplicateof="", note="S1 use case 1.3"),
    dict(key="NCR-2002", name="Cust-1 APAC Co.", country="Taiwan", requestedby="Mr. John Doe", requested=xl(46340), dupresult="Potential duplicate of 100245", sanctions="Pending", approver="Master data steward (MDM)", status="Duplicate Check", resulting="", aliases="Customer 1 APAC Ltd.", duplicateof="100245", note="(synthetic) duplicate alias test"),
    dict(key="NCR-2003", name="Customer 4 Foundry", country="Singapore", requestedby="Mr. John Doe", requested=xl(46341), dupresult="No duplicate found", sanctions="Clear", approver="Master data steward (MDM)", status="Prospect Created", resulting="100260", aliases="C4 Foundry Pte.", duplicateof="",
         note="(synthetic) New customer request: quoting allowed as Prospect; PO 4500098767 is held until MDM activation. Requested partner functions: Sold-To = Customer 4 Foundry (MDM 100260; SAP sold-to assigned by MDM on activation); Bill-To = Customer 4 Foundry (same legal/billing address); Payer = Customer 4 Foundry (same as Bill-To); Ship-To = C4-FAB-S1 (Customer 4 Singapore fab).",
         address1_name="Customer 4 Foundry", address1_line1="(synthetic) 4 Woodlands Ave.", address1_city="Singapore", address1_postalcode="738000",
         address2_name="C4-FAB-S1", address2_line1="(synthetic) 4 Woodlands Ave.", address2_city="Singapore", address2_postalcode="738000", address2_country="Singapore"),
])

# ------------------------------------------------------------------ opportunities (strategic / deal / transaction / placeholder / VPA)
O = []


def opp(oid, kind, name, account, **kw):
    O.append(dict(oppid=oid, opptype=kind, name=name, account=account, **kw))


opp("90001", "Strategic", "90001 - Customer 1 Fab 1 130 nm conductor etch", "100245", fab="FAB-1", node="130 nm", application="Conductor etch", opportunitytype="Tools and Services", stage="PTOR", owner="Mr. John Doe", value=20000000, deal="70001", committedvolume=3, bookedvolume=1, remainingvolume=2)
opp("70001", "Deal", "Deal 70001 - Customer 1", "100245", parent="90001", dealtype="Single Product Group", approvedvalue=20000000, margin=39.5, approvalroute="Financial ADM (deal below $50M)", dealstatus="Approved", value=20000000, proposalid="PR-7001", proposalround=2, proposalquotes="Quote 400123_v3; Quote 400124_v2", proposalreleased=xl(46395), costsnapshot=12100000, costatapproval=12150000, costdifference=50000, paymentterms="30 Net", discountmax=22)
opp("23456", "Transaction", "FID 23456 - Kiyo GX / Flex HX", "100245", txntype="Tools", parent="90001", deal="70001", fab="FAB-1", shipto="300145", stage="PTOR", forecast="Commit", probability=90, value=10000000, reqdate=xl(46660), shipdate=xl(46654), buyer="C-5001", contractstart=xl(46388), contractmonths=12, opportunitytype="Tools")
opp("12345", "Transaction", "CID 12345 - Spares Forecast Contract", "100245", txntype="Services", parent="90001", deal="70001", fab="FAB-1", shipto="300145", newrenewal="New", serviceproduct="SVC-SPARES-FCST", forecast="Commit", value=10000000, contractref="86501", contractstart=xl(46388), contractmonths=12, opportunitytype="Services", contracttype="Spares Forecast")
opp("70002", "Deal", "(synthetic) Deal 70002 - Customer 2 services only", "100246", dealtype="Services Only", dealstatus="Draft", region="APAC", contracttype="Results-Based", value=15000000, approvalroute="Services Finance -> Services BD Executive", paymentterms="30 Net")
opp("67891", "Transaction", "CID 67891 - CoC Optimization renewal", "100246", txntype="Services", deal="70002", fab="FAB-10", newrenewal="Renewal", existing="345345", serviceproduct="SVC-COC-OPT", forecast="Forecast", value=3000000, contractstart=xl(46388), contractmonths=12, opportunitytype="Services", contracttype="Results-Based")
opp("78689", "Transaction", "CID 78689 - Fleet Matching", "100246", txntype="Services", deal="70002", fab="FAB-12A", newrenewal="New", serviceproduct="SVC-FLEET-MATCH", forecast="Upside", value=12000000, contractstart=xl(46388), contractmonths=12, opportunitytype="Services", contracttype="Service")
opp("PH-9001", "Planning Placeholder", "PH-9001 - Kiyo GX x 2 (Q3 2027)", "100245", fab="FAB-1", period="Q3 2027", forecast="Committed")
opp("VPA-5001", "Volume Purchase Agreement", "VPA-5001 - Customer 1 Kiyo GX", "100245", parent="90001", committedvolume=3, bookedvolume=1, remainingvolume=2, pricemin=9500000, pricemax=10500000, discountmin=16, discountmax=24, margintarget=35, termstart=xl(46388), termend=xl(47483),
    value=30000000, dealtype="Single Product Group", dealstatus="Approved", approvedvalue=30000000, costsnapshot=18500000, costatapproval=18500000, costdifference=0,
    paymentterms="Net 90", margin=38.33, approvalroute="(synthetic) Business development -> Financial ADM -> Treasury (agreement level, no opportunity)")
opp("23460", "Transaction", "(synthetic ID) Reliant - refurbished Kiyo GX for Fab 1", "100245", txntype="Reliant", parent="90001", fab="FAB-1", node="130 nm", stage="Qualification", opportunitytype="Reliant", refurbished="Refurbished", originalappnodefab="Wafer clean, 180 nm, Fab (original fab not given)", productbu="Clean", targetconfig="Kiyo GX_4", forecast="Upside", value=6000000)
opp("23461", "Transaction", "(synthetic ID) Upgrade - equipment 21345", "100245", txntype="Upgrade", parent="90001", fab="FAB-1", installed="21345", withconfig="With Configuration", upgradelocation="Onsite", opportunitytype="Upgrade", stage="Commercial / Negotiate", forecast="Forecast", value=420000)
opp("23462", "Transaction", "(synthetic ID) Evaluation - Kiyo GX", "100245", txntype="Evaluation", parent="90001", fab="FAB-1", evalterms="(synthetic) 90-day evaluation; buy-out at accepted quote price", acceptanceend=xl(46568), extensionend=xl(46599), slotting="Approved", shipping="Approved", acceptance="Passed", outcome="Buy-out", buyoutpo="4500099120", stage="Ramp", forecast="Committed", value=9900000)
opp("23464", "Transaction", "(synthetic ID) Evaluation - Kiyo GX second chamber (Fab 1)", "100245", txntype="Evaluation", parent="90001", fab="FAB-1", evalterms="(synthetic) 90-day evaluation at no charge; buy-out at accepted price USD 9.5M or return at Lam cost", acceptanceend=xl(46660), extensionend=xl(46690), slotting="Approved", shipping="Pending", acceptance="Pending", stage="Commercial / Negotiate", forecast="Upside", value=9500000)
opp("23463", "Transaction", "(synthetic ID) Software - EI analytics software", "100245", txntype="Software", fab="FAB-1", subscriptionmonths=12, renewaluplift=5, discounttier="(synthetic) Tier 2 - 10% volume", forecast="Committed", value=150000)
opp("23470", "Transaction", "(synthetic ID) FID 23470 - Customer 4 Kiyo GX", "100260", txntype="Tools", fab="C4-FAB-S1", shipto="C4-FAB-S1", stage="Commercial / Negotiate", forecast="Commit", probability=80, value=9800000, opportunitytype="Tools")
write("opportunities", O)

# toolset lines (opportunityproduct): equipment type, qty, covered equipment IDs
write("opportunity_lines", [
    dict(oppid="23456", toolset=1, product="KIYO-GX", qty=3, equipmentids="21345 23435 64567", config="N/A", application="N/A"),
    dict(oppid="23456", toolset=2, product="FLEX-HX", qty=2, equipmentids="567658 12545", config="N/A", application="N/A"),
    dict(oppid="12345", toolset=1, product="KIYO-GX", qty=3, equipmentids="21345 23435 64567", config="N/A", application="N/A"),
    dict(oppid="12345", toolset=2, product="FLEX-HX", qty=2, equipmentids="567658 12545", config="N/A", application="N/A"),
    dict(oppid="67891", toolset=1, product="VANTEX-DX", qty=2, equipmentids="45643 88743", config="L10, 8 PMs", application="Stair Etch"),
    dict(oppid="78689", toolset=1, product="AKARA-BX", qty=4, equipmentids="435234 324345 545345 342346", config="L6, 6 PMs", application="Gate Etch"),
    dict(oppid="PH-9001", toolset=1, product="KIYO-GX", qty=2, equipmentids="", config="", application=""),
    dict(oppid="VPA-5001", toolset=1, product="CFG-KGX-L6-6PM", qty=3, equipmentids="", config="Kiyo GX, L6, 6 PMs", application=""),
    dict(oppid="23460", toolset=1, product="CFG-KGX-4", qty=1, equipmentids="", config="Kiyo GX_4", application="130 nm / 145 nm (new)"),
    dict(oppid="23461", toolset=1, product="UPG-KGX-RF2", qty=1, equipmentids="21345", config="L6, 6 PMs", application=""),
    dict(oppid="23462", toolset=1, product="KIYO-GX", qty=1, equipmentids="", config="", application=""),
    dict(oppid="23464", toolset=1, product="KIYO-GX", qty=1, equipmentids="", config="", application=""),
    dict(oppid="23463", toolset=1, product="SW-EI-ANALYTICS", qty=1, equipmentids="", config="", application=""),
    dict(oppid="23470", toolset=1, product="KIYO-GX", qty=1, equipmentids="", config="Kiyo GX, L6, 6 PMs", application=""),
])

# ------------------------------------------------------------------ installed tools (equipment ID + serial)
A = []


def asset(eq, serial, account, fab, model, **kw):
    A.append(dict(equipmentid=eq, serial=serial, account=account, fab=fab, model=model, **kw))


asset("21345", "KGX-21-0457", "100245", "F1-DOCK2", "KIYO-GX", cfg_shipped="L6, 6 PMs", cfg_maint="L6, 6 PMs", bom="BOM revision C (synthetic)", upgrades="None", install=xl(45731), warranty_end=xl(46095), contract="456743", status="Up", fid="19876", note="S1 example; S5 corrective maintenance (turbo pump vibration); RF upgrade target")
asset("23435", "(synthetic) KGX-21-0458", "100245", "F1-DOCK2", "KIYO-GX", cfg_shipped="L6, 6 PMs", cfg_maint="L6, 6 PMs", install=xl(46000), warranty_end=xl(46387), contract="456743", status="Up", fid="19876", note="Coming off warranty 2026-12-31 (S3)")
asset("64567", "(synthetic) KGX-21-0459", "100245", "F1-DOCK2", "KIYO-GX", cfg_shipped="L6, 6 PMs", cfg_maint="L6, 6 PMs", install=xl(46000), warranty_end=xl(46387), contract="86501", status="Up", fid="19876", note="Overlapping coverage: 86501 + new 456743 (S3 edge case)")
asset("567658", "(synthetic) FHX-21-0101", "100245", "F1-DOCK2", "FLEX-HX", install=xl(45800), warranty_end=xl(46165), contract="456743", status="Up")
asset("12545", "(synthetic) FHX-21-0102", "100245", "F1-DOCK2", "FLEX-HX", install=xl(45200), warranty_end=xl(45565), contract="80999", status="Down", note="No active coverage - expired 80999 (S3, S5 5.3 billable)")
asset("98754", "(synthetic) KGX-21-0300", "100245", "F1-DOCK2", "KIYO-GX", install=xl(45500), warranty_end=xl(45865), contract="456743", status="Up", note="S1 service order 23456 (spares forecast)")
asset("54645", "(synthetic) KGX-23-0001", "100245", "F1-DOCK2", "CFG-KGX-L6-6PM", cfg_shipped="L6, 6 PMs", bom="As-shipped BOM: tool order 1020045678 (synthetic)", install="", warranty_end="", contract="", status="Down", fid="23456", note="Tool sold in S1 (FID 23456), installed in S5 5.1")
asset("45643", "(synthetic) VDX-10-0011", "100246", "FAB-10", "VANTEX-DX", cfg_shipped="L10, 8 PMs", cfg_maint="L10, 8 PMs", application="Stair Etch", install=xl(45400), warranty_end=xl(45765), contract="345345", status="Up", note="S5 CoC WO 34534")
asset("88743", "(synthetic) VDX-10-0012", "100246", "FAB-10", "VANTEX-DX", cfg_shipped="L10, 8 PMs", cfg_maint="L10, 8 PMs", application="Stair Etch", install=xl(45400), warranty_end=xl(45765), contract="345345", status="Up", note="Service order 34985")
for i, eq in enumerate(["435234", "324345", "545345", "342346"]):
    asset(eq, f"(synthetic) ABX-12A-00{i + 1}", "100246", "FAB-12A", "AKARA-BX", cfg_shipped="L6, 6 PMs", cfg_maint="L6, 6 PMs", application="Gate Etch", install=xl(45300), warranty_end=xl(45665), contract="86576", status="Up")
asset("77001", "(synthetic) KGX-03-0001", "100247", "FAB-3", "KIYO-GX", install=xl(45600), warranty_end=xl(46500), contract="", status="Up", note="Customer 3 - access test only")
write("assets", A)

# ------------------------------------------------------------------ contracts (agreements)
write("agreements", [
    dict(contract="456743", account="100245", type="Spares Forecast", product="SVC-SPARES-FCST", model="Transactional Spares Pricing", tools="21345 23435 64567 567658 12545 98754", start=xl(46388), end=xl(46753), status="Estimate", quote="400124_v2", paymentterms="30 Net", signoff="No", sl="Parts availability service level: 98% within 3 days", renewal=xl(46663)),
    dict(contract="345345", account="100246", type="Results-Based", product="SVC-COC-OPT", model="Variable Pricing", tools="45643 88743", start=xl(46023), end=xl(46387), status="Active", paymentterms="30 Net", signoff="No", sl="1) Parts: 98% within 4 hours 2) Wet clean Green-to-Green recovery: 48 hours", renewal=xl(46296), note="Renewed by CID 67891"),
    dict(contract="86576", account="100246", type="Service", product="SVC-FLEET-MATCH", model="Fixed Price", tools="435234 324345 545345 342346", start=xl(46023), end=xl(46753), status="Active", paymentterms="30 Net", signoff="Yes", sl="Parts availability service level: 98% within 4 hours", renewal=xl(46663)),
    dict(contract="86501", account="100245", type="Service", product="", model="Fixed Price", tools="64567", start=xl(46023), end=xl(46477), status="Active", paymentterms="30 Net", signoff="Yes", note="(synthetic) existing contract referenced by CID 12345; overlap test"),
    dict(contract="80999", account="100245", type="Service", product="", model="Fixed Price", tools="12545", start=xl(44927), end=xl(46022), status="Expired", note="(synthetic) expired - tool 12545 uncovered"),
    dict(contract="DEFAULT", account="*", type="Default", product="", model="", tools="*", start="", end="", status="Active", note="Default entitlement"),
])

write("entitlements", [
    dict(name="ENT-345345-PMC", contract="345345", account="100246", asset="45643", type="Service", coverage="Process Module Consumables", sl="Parts: 98% within 4 hours; Wetclean recovery: 48 hrs", included="PM consumables, preventative maintenance labor, Dextro Cobot", start=xl(46023), end=xl(46387)),
    dict(name="ENT-86576-NCP", contract="86576", account="100246", asset="545345", type="Service", coverage="Non-consumable parts", sl="Parts: 98% within 4 hours", included="Non-consumable parts (billable labor per WO example)", start=xl(46023), end=xl(46753)),
    dict(name="ENT-54645-WAR", contract="", account="100245", asset="54645", type="Warranty", coverage="New tool warranty", sl="Standard", included="Labor and parts", start=xl(46392), end=xl(46757)),
    dict(name="ENT-456743-SPARES", contract="456743", account="100245", asset="21345", type="Service", coverage="Spares forecast pricing", sl="Delivery Service Level: 98% within 3 days", included="Parts per contract price list", start=xl(46388), end=xl(46753)),
])

# ------------------------------------------------------------------ quotes and lines
write("quotes", [
    dict(version="400123_v1", number="400123", rev=1, oppid="23456", account="100245", versiontype="Configured", primary="No", config="Kiyo GX, L6, 6 PMs", released=""),
    dict(version="400123_v2", number="400123", rev=2, oppid="23456", account="100245", versiontype="Customer", primary="No", config="Kiyo GX, L6, 6 PMs", released=xl(46370), changes="Round 1 price $10,400,000"),
    dict(version="400123_v3", number="400123", rev=3, oppid="23456", account="100245", versiontype="Accepted", primary="Yes", config="Kiyo GX, L6, 6 PMs", approvedby="Quote Approver", approved="2027-01-08", released=xl(46395), changes="Round 2 price $10,000,000; NSR-3101 line added"),
    dict(version="400124_v1", number="400124", rev=1, oppid="12345", account="100245", versiontype="Configured", primary="No", contract="456743", start=xl(46388), end=xl(46753), months=12),
    dict(version="400124_v2", number="400124", rev=2, oppid="12345", account="100245", versiontype="Accepted", primary="Yes", contract="456743", start=xl(46388), end=xl(46753), months=12, released=xl(46395), serviceorder="23456"),
    dict(version="400125_v1", number="400125", rev=1, oppid="67891", account="100246", versiontype="Customer", primary="Yes", contract="345345", start=xl(46388), end=xl(46753), months=12, serviceorder="34985", note="(synthetic quote no.)"),
    dict(version="400126_v1", number="400126", rev=1, oppid="78689", account="100246", versiontype="Customer", primary="Yes", contract="86576", start=xl(46388), end=xl(46753), months=12, serviceorder="54345", note="(synthetic quote no.)"),
    dict(version="400127_v1", number="400127", rev=1, oppid="23460", account="100245", versiontype="Accepted", primary="Yes", config="Kiyo GX_4", released=xl(46395), note="(synthetic quote no.) Reliant quote for PO intake ship-to scenario"),
    dict(version="400128_v1", number="400128", rev=1, oppid="23461", account="100245", versiontype="Configured", primary="Yes", config="Kiyo GX, L6, 6 PMs", note="(synthetic quote no.) Upgrade quote against installed tool 21345 (Act II 2.2)"),
    dict(version="400129_v1", number="400129", rev=1, oppid="23463", account="100245", versiontype="Accepted", primary="Yes", months=12, released=xl(46395), note="(synthetic quote no.) EI analytics software subscription, 12 months, renewal uplift 5% (Act II 2.4)"),
    dict(version="400130_v1", number="400130", rev=1, oppid="23470", account="100260", versiontype="Customer", primary="Yes", config="Kiyo GX, L6, 6 PMs", note="(synthetic quote no.) Prospect customer may be quoted; booking held until MDM activation (Scene 1.6)"),
])
QL = []
QL.append(dict(version="400130_v1", line=1, product="KIYO-GX", qty=1, listprice=12500000, price=9800000, final=9800000, discountpct=21.6, coveredtool="FID 23470 (new tool)"))
QL.append(dict(version="400127_v1", line=1, product="CFG-KGX-4", qty=1, listprice=6000000, price=6000000, final=6000000, coveredtool="FID 23460 (refurbished)", config="Kiyo GX_4 Reliant target config (CFG-KGX-4) -> material (synthetic) MAT-KGX-4; refurbished"))
QL.append(dict(version="400128_v1", line=1, product="UPG-KGX-RF2", qty=1, listprice=420000, price=420000, final=420000, coveredtool="Equipment 21345", equipmentids="21345", config="L6, 6 PMs"))
QL.append(dict(version="400128_v1", line=2, product="UPG-KGX-HTESC", qty=1, listprice=180000, price=180000, final=180000, coveredtool="Equipment 21345", equipmentids="21345", config="L6, 6 PMs"))
QL.append(dict(version="400129_v1", line=1, product="SW-EI-ANALYTICS", qty=1, listprice=150000, price=150000, final=150000, coveredtool="Fab 1 EI server"))
for v in ("400123_v1", "400123_v2", "400123_v3"):
    rnd = {"400123_v1": "", "400123_v2": "Round 1: $10,400,000", "400123_v3": "Round 1: $10,400,000; Round 2: $10,000,000"}[v]
    final = {"400123_v1": 12500000, "400123_v2": 10400000, "400123_v3": 10000000}[v]
    QL.append(dict(version=v, line=1, product="CFG-KGX-L6-6PM", qty=1, listprice=12500000, price=final, target=9900000,
                   targetsource="Last accepted price for the same customer and configuration", rounds=rnd, offered=final, final=final,
                   discountpct=20.0 if v.endswith("3") else "", overrideapprover="Business development" if v.endswith("3") else "",
                   reason="Competitive response in round 2" if v.endswith("3") else "", credit=200000 if v.endswith("3") else "",
                   credittype="System credit" if v.endswith("3") else "", coveredtool="FID 23456 (new tool)"))
QL.append(dict(version="400123_v3", line=2, product="NSR-3101-ITEM", qty=1, listprice=150000, price=150000, final=150000, coveredtool="FID 23456 (new tool)", reason="NSR-3101 approved by product group"))
SPARES = "PN 716-23455-021; price $2000; Qty/year 1000; On-site Consignment: Yes | PN 831-87374-086; Price $96,000; Qty/yr 10; On-site Consignment: No"
for v in ("400124_v1", "400124_v2"):
    QL.append(dict(version=v, line=1, product="SVC-SPARES-FCST", qty=1, listprice=10000000, price=10000000, model="Transactional Spares Pricing",
                   std="1) On-site consignment for select parts", opt="EI with Parts Tracking Application", sl="Parts availability service level: 98% within 3 days",
                   toolset=1, equipmentids="21345 23435 64567", config="N/A", application="N/A", contractprice=SPARES))
QL.append(dict(version="400125_v1", line=1, product="SVC-COC-OPT", qty=1000000, listprice=0.25, price=0.25, model="Variable Pricing",
               std="1) Process module (PM) consumables 2) Preventative Maintenance 3) Dextro Cobot", opt="1) Corrective Maintenance 2) Non-consumable parts",
               sl="1) Parts availability service level: 98% within 4 hours 2) Wet clean Green-to-Green recovery time: 48 hours",
               toolset=1, equipmentids="45643 88743", config="L10, 8 PMs", application="Stair Etch", contractprice="Price: $0.25 / RF-Min; Quantity per Year (RF Min): 1,000,000"))
QL.append(dict(version="400126_v1", line=1, product="SVC-FLEET-MATCH", qty=24, listprice=20000, price=20000, model="Fixed Price",
               std="1) Predictive Maintenance Alerts 2) Consumable parts 3) Non-consumable parts 4) Preventative Maintenance 5) Dextro Cobot 6) EI",
               opt="1) etch rate within +/- 0.5% 2) Uniformity within +/- 0.25% 3) Tool uptime: >90%", sl="1) Parts availability service level: 98% within 4 hours",
               toolset=1, equipmentids="435234 324345 545345 342346", config="L6, 6 PMs", application="Gate Etch", contractprice="Price/month/PM: $20,000; Quantity (PMs): 24"))
write("quote_lines", QL)

write("spares_forecast_lines", [
    dict(quote="400124_v2", part="716-23455-021", shipto="300145", asset="21345", history=833, forecast=1000, current=2105, contract=2000, cost=1150, consignment="Yes"),
    dict(quote="400124_v2", part="831-87374-086", shipto="300145", asset="21345", history=8, forecast=10, current=101053, contract=96000, cost=52000, consignment="No"),
])

# ------------------------------------------------------------------ slot, booking, NSR
write("slot_requests", [dict(id="CTL-610045", oppid="23456", quote="400123_v1", reqdate=xl(46660), shipdate=xl(46654), location="Lam manufacturing site A", status="Approved", approved=xl(46352))])
# Bookings and booking issues are produced by the PO intake agent from po_documents.json (Scene 1.5), not seeded.

# ------------------------------------------------------------------ orders (tool SO, spares orders, blanket)
write("orders", [
    dict(order="1020045678", type="System", account="100245", oppid="23456", quote="400123_v3", shipto="300145", status="Released", termsapplied="Yes", released=xl(46408), created=xl(46352)),
    dict(order="45635456", type="Standard", account="100245", case="1234", shipto="489", channel="Email", buyer="C-5001", urgency="Standard", paymentterms="Net 30", incoterms="EXW", status="Shipped"),
    dict(order="8013896", type="Standard", account="100245", case="1235", shipto="300145", channel="Email", buyer="C-5002", urgency="Machine Down", paymentterms="Net 30", incoterms="EXW", status="Released", note="(synthetic header) partial shipment + order change"),
    dict(order="678678", type="Blanket", account="100245", customerpo="9909", shipto="300145", paymentterms="Net 30", incoterms="EXW", validity=xl(46753), status="Released"),
])
write("order_lines", [
    dict(order="45635456", line=10, part="831-87374-086", qty=1, price=96000, contract="456743", pricesource="Contract", entitlement="Delivery Service Level: 98% within 3 days", requested=xl(46208), commit=xl(46211), status="Shipped"),
    dict(order="8013896", line=10, part="853-55120-001", qty=2, price=65000, contract="", pricesource="Customer Price", entitlement="Machine down", requested=xl(46208), commit=xl(46211), status="Ordered"),
    dict(order="678678", line=10, part="831-87374-086", qty=1, price=96000, contract="456743", pricesource="Contract", entitlement="", requested="", commit="", status="Ordered"),
])
write("shipments", [
    dict(id="778700", order="8013896", fromloc="Livermore", shipto="300145", carrier="UPS", tracking="343245-67657", shipdate=xl(46209), delivery=xl(46211), status="In Transit", note="Partial: 1 of 2"),
    dict(id="778701", order="8013896", fromloc="Lam APAC spares hub, plant 4100", shipto="300145", carrier="(synthetic) DHL", tracking="(synthetic) 778701-01", shipdate=xl(46210), delivery=xl(46210), status="Delivered", note="(synthetic) partial: 1 of 2"),
])
write("order_changes", [dict(order="8013896", line="10", changetype="Change", impact="Delivery", fees="Waived", approval="Auto Approved", status="Complete")])

# ------------------------------------------------------------------ cases
write("cases", [
    dict(caseid="1234", type="Spares Order", account="100245", contact="C-5001", channel="Email", urgency="Standard", title="Customer 1 Purchase Order", intent="Order", status="Resolved"),
    dict(caseid="1235", type="Spares Order", account="100245", contact="C-5002", channel="Email", urgency="Machine Down", title="MACHINE DOWN - turbo pump for Fab 1", intent="Machine down order", status="Active"),
    dict(caseid="NSR-3101", type="Non-Standard Request", account="100245", contact="", channel="Portal", urgency="Standard", title="NSR-3101 non-standard configuration request", oppid="23456", approver="Product group (product line manager)", approvedprice=150000, approval="Approved", raised="Mr. John Doe, 2026-11-12", status="Resolved"),
    dict(caseid="ALM-5001", type="Alarm", account="100245", contact="C-5004", channel="IoT", urgency="Machine Down", title="Equipment 21345 - turbo pump excessive vibration", asset="21345", alarmid="ALM-5001", alarmcode="(synthetic) TMP-VIB-HIGH", alarmtime="2027-01-10T02:14:00Z", serviceassets="Equipment Intelligence (EI)", status="Active"),
])
write("alarms", [
    dict(id="ALM-5001", asset="21345", code="(synthetic) TMP-VIB-HIGH", severity="Critical", ts="2027-01-10T02:14:00Z", note="S5 5.2 corrective maintenance, covered"),
    dict(id="ALM-5001-DUP", asset="21345", code="(synthetic) TMP-VIB-HIGH", severity="Critical", ts="2027-01-10T02:14:05Z", note="Duplicate alarm"),
])

# ------------------------------------------------------------------ work orders (S5) + service orders (S1/S3)
write("work_orders", [
    dict(wo="34534", type="Preventative Maintenance", account="100246", fab="FAB-10", asset="45643", contract="345345", entitlement="ENT-345345-PMC", sl="Parts: 98% within 4 hours Wetclean recovery: 48 hrs", start=xl(46361), status="Open", billing="Entitled", expenses=2000, signoff="Not Required",
         summary="Premature failure of Silicon HER resulted in etch rate deviation. Installed new Si HER and Quartz Cover Ring. Si HER sent for decon and it will be returned to factory for Quality investigation. Confined space for installing the parts resulted in pinched fingers."),
    dict(wo="34535", type="Predictive Maintenance", account="100246", fab="FAB-12A", asset="545345", contract="86576", entitlement="ENT-86576-NCP", sl="Parts: 98% within 4 hours", start=xl(46310), status="Closed", billing="Billable", expenses=0, signoff="Not Required",
         summary="Replaced RF generator due to reflective power out of range.", note="(synthetic WO ID)"),
    dict(wo="34536", type="Tool Install", account="100245", fab="FAB-1", asset="54645", contract="", entitlement="ENT-54645-WAR", sl="", start=xl(46392), status="Open", billing="Entitled", expenses=0, signoff="Open",
         shipdate=xl(46371), movein=xl(46397), target=xl(46456), procedure="KB-2001", shortages="See SO 1020045678 backorders (attachment)",
         summary="Original part shipped with the tool was damaged in transit. Box and part sent back for quality analysis.", note="(synthetic WO ID); Lam lists equipment 97325 on WO and 54645 on install"),
    dict(wo="34537", type="Corrective Maintenance", account="100245", fab="FAB-1", asset="21345", contract="456743", entitlement="", sl="", start=xl(46397), status="Open", billing="Entitled", expenses=0, signoff="Not Required", case="ALM-5001",
         summary="Turbo pump excessive vibration. Pass-down: LOTO complete. Pump and purge cycles to evacuate the process module is complete.", note="(synthetic WO ID)"),
    dict(wo="SO-23456", type="Service Order", account="100245", fab="FAB-1", asset="98754", contract="456743", serviceorder="23456", status="Open", billing="Entitled"),
    dict(wo="SO-34985", type="Service Order", account="100246", fab="FAB-10", asset="88743", contract="345345", serviceorder="34985", status="Open", billing="Entitled"),
    dict(wo="SO-54345", type="Service Order", account="100246", fab="FAB-12A", asset="324345", contract="86576", serviceorder="54345", status="Closed", billing="Entitled"),
])
write("work_order_parts", [
    dict(wo="34534", part="716-23989-009", qty=1), dict(wo="34534", part="716-99232-001", qty=2),
    dict(wo="34535", part="815-348982-090", qty=1), dict(wo="34536", part="716-98900-001", qty=1),
])
write("work_order_labor", [
    dict(wo="34534", engineer="ENG-AK", role="Primary", hours=4, travel=4), dict(wo="34534", engineer="ENG-SK", role="Secondary", hours=4, travel=0),
    dict(wo="34535", engineer="ENG-MB", role="Primary", hours=4, travel=0), dict(wo="34535", engineer="ENG-DS", role="Secondary", hours=3, travel=0),
    dict(wo="34536", engineer="ENG-JA", role="Primary", hours=10, travel=0), dict(wo="34536", engineer="ENG-MK", role="Secondary", hours=10, travel=0),
])
write("warranty_claims", [dict(id="WC-5501", wo="34534", asset="45643", parts="716-23989-009 Si HER, serial (synthetic) SH-88123", failure="Premature failure of Silicon HER; etch rate deviation", labor=8, decision="Pending", owner="(synthetic) Warranty Administrator", status="Submitted", note="(synthetic claim ID) S5 5.5")])
write("field_changes", [
    dict(id="PCN-6001", type="Product Change Notice", pcn="PCN-6001", tools="", parts="", timing="Customer 2 proposed Q2 2027, not yet confirmed", status="Draft", note="(synthetic) S5 5.6: Teamcenter released FCO-2026-131 (Akara BX ESC helium manifold). Scope not yet determined: run Find affected tools."),
    dict(id="LN-4401", type="Part Lifecycle Notice", pcn="", tools="", parts="716-23455-020 -> 716-23455-021", effective=xl(46388), disposition="Convert open order lines to successor", status="Complete", note="(synthetic) S4 4.4"),
])

# ------------------------------------------------------------------ engineers and service assets
write("resources", [
    dict(key="ENG-AK", name="Adam Kempf", role="Employee", skills="Vantex DX L3;PM", exportclass="EC-2", badges="Fab 10;Fab 1", location="Hsinchu", note="WO 34534 primary"),
    dict(key="ENG-SK", name="Sheetal Kothari", role="Employee", skills="Vantex DX L2", exportclass="EC-2", badges="Fab 10", location="Hsinchu", note="WO 34534 secondary"),
    dict(key="ENG-MB", name="Murali Bati", role="Employee", skills="Akara BX L3;RF", exportclass="EC-2", badges="Fab 12A", location="Hsinchu", note="WO 34535 primary"),
    dict(key="ENG-DS", name="Don Sanborn", role="Employee", skills="Akara BX L2", exportclass="EC-2", badges="Fab 12A", location="Hsinchu", note="WO 34535 secondary"),
    dict(key="ENG-JA", name="Joseph Aurore", role="Employee", skills="Kiyo GX L3;Install Lead", exportclass="EC-2", badges="Fab 1", location="Taipei", note="WO 34536 primary (install)"),
    dict(key="ENG-MK", name="Matt Kolb", role="Employee", skills="Kiyo GX L2;Install", exportclass="EC-2", badges="Fab 1", location="Taipei", note="WO 34536 secondary"),
    dict(key="ENG-KM", name="Kenji Mori", role="Employee", skills="Kiyo GX L3;Install Lead", exportclass="EC-1", badges="Fab 1", location="Taipei", note="(synthetic) best-ranked but lacks EC-2 export eligibility"),
    dict(key="ENG-AS", name="Ana Silva", role="Employee", skills="Kiyo GX L3", exportclass="EC-2", badges="", location="Taipei", note="(synthetic) lacks Fab 1 badge"),
    dict(key="ENG-PN", name="Priya Nair", role="Employee", skills="Kiyo GX L3;Flex HX L3;Install", exportclass="EC-2", badges="Fab 1", location="Fab 1 (resident)", note="(synthetic) resident engineer (5.5)"),
    dict(key="ENG-ER", name="Dr. Elena Rossi", role="Employee", skills="Product Support;Turbo pump;RF", exportclass="EC-2", badges="", location="Livermore", note="(synthetic) escalation expert"),
    dict(key="LSP-01", name="Partner Engineer (LSP)", role="Partner", skills="Kiyo GX L1", exportclass="EC-1", badges="Fab 1", location="Taipei", note="(synthetic) local service provider"),
    dict(key="COBOT-01", name="Dextro Cobot DC-1", role="Service Asset", assettype="Maintenance cobot", skills="Chamber Lift", exportclass="", badges="Fab 1;Fab 10;Fab 12A", location="Hsinchu", note="Required by CoC / Fleet Matching contracts"),
    dict(key="EI-01", name="EI Server Fab 1", role="Service Asset", assettype="Equipment Intelligence server", skills="", exportclass="", badges="Fab 1", location="Fab 1", note="Sends tool alarms (5.2)"),
])

# ------------------------------------------------------------------ PO batch (10) and spares emails (10) for agent tests
pos = [
    ("4500098765", "PDF", "en", "400123_v3", "Match", "Book (BK-23456-01)"),
    ("4500098766", "PDF", "en", "400124_v2", "Match", "Book services (CID 12345)"),
    ("4500098767", "EDI", "en", "(synthetic) 400130_v1", "Match", "Hold until Customer 4 (NCR-2003) active"),
    ("4500098768", "Portal", "en", "400125_v1", "Match", "Book (CID 67891)"),
    ("4500098769", "PDF", "en", "VPA-5001", "VPA-5001 release", "Book against VPA-5001"),
    ("4500098770", "PDF", "en", "400126_v1", "Wrong opp ref (FID 23456)", "Escalate to Sales Rep"),
    ("4500098771", "PDF", "en", "400123_v3", "Duplicate of 4500098765", "Reject before receipt confirmation"),
    ("4500098772", "Portal", "en", "", "Header only", "Do not book"),
    ("4500098773", "PDF", "en", "(synthetic) 400127_v1", "Fab code F1-DOCK2 instead of ship-to", "Map to ship-to 300145"),
    ("4500099120", "PDF", "zh-TW", "(evaluation buy-out)", "Local language", "Translate and book buy-out (23462)"),
    ("4500098774", "PDF", "en", "VPA-5001", "(synthetic) Third tool at 26.4% discount (agreed 16-24%)", "Scene 1.6c: hold + exception to affected VPA approvers only"),
    ("4500098775", "PDF", "en", "FID 23464", "(synthetic) Zero-value evaluation PO", "Scene 2.3: book at zero value; release waits for shipping approval"),
    ("4500098776", "Portal", "en", "(synthetic) 400129_v1", "(synthetic) Software subscription", "Scene 2.4: book; SAP returns license keys; renewal created"),
]
write("po_batch", [dict(po=p, format=f, language=l, expected_quote=q, expected_match=m, disposition=d) for p, f, l, q, m, d in pos])

# Full PO content: what AI document processing extracts from each PO (and what data/po/make_po_pdfs.py renders).
# Booking BK-23456-01 in Lam's workbook (PO 4500098765: amount 10,000,000, credits 200,000, usage 50,000, booked 9,850,000)
# is the expected result of the first PO; the agent produces it, it is not seeded.
C1 = dict(name="Customer 1 APAC Ltd.", partnerId="290", address="9F, Zhifu Rd., Zhongshan Dist., Taipei City 10466, Taiwan")
C2 = dict(name="Customer 2 APAC Ltd.", partnerId="", address="(synthetic) 10 Science Park Rd., Hsinchu 300, Taiwan")
KGX = dict(material="CFG-KGX-L6-6PM", description="Kiyo GX, L6, 6 PMs")


def po(num, channel, fmt, date_, soldto, buyer, lines, shipto="300145", quote="", oppref="", vpa="", req="", lang="en",
       credit=0, notes="", original=None, terms="Net 30", inco="EXW"):
    for ln in lines:
        ln["amount"] = round(ln["qty"] * ln["unitPrice"], 2)
    return dict(po=num, channel=channel, format=fmt, language=lang, poDate=date_, soldTo=soldto, buyer=buyer, shipTo=shipto,
                quoteRef=quote, oppRef=oppref, vpaRef=vpa, requisition=req, currency="USD", paymentTerms=terms, incoterms=inco,
                lines=lines, total=sum(ln["amount"] for ln in lines) if lines else 10000000, creditApplied=credit, notes=notes,
                original=original)


PO_DOCS = [
    po("4500098765", "Email", "PDF", "2027-01-12", C1, "Jane Smith <jane.smith@customer.example>", [dict(line=10, qty=1, unitPrice=10000000, **KGX)],
       quote="400123_v3", oppref="FID 23456", req="REQ-7731", credit=50000,
       notes="Apply USD 50,000 of the USD 200,000 system credit on quote 400123_v3 to this order."),
    po("4500098766", "Email", "PDF", "2027-01-12", C1, "Jane Smith <jane.smith@customer.example>",
       [dict(line=10, material="SVC-SPARES-FCST", description="Spares Forecast Contract 456743 (12 months)", qty=1, unitPrice=10000000)],
       quote="400124_v2", oppref="CID 12345", req="REQ-7732"),
    po("4500098767", "EDI", "EDI 850", "2027-01-13", dict(name="Customer 4 Foundry", partnerId="", address="(synthetic) 8 Woodlands Ave, Singapore 738993"),
       "EDI ISA sender C4FOUNDRY", [dict(line=10, material="KIYO-GX", description="Kiyo GX etch system", qty=1, unitPrice=9800000)],
       shipto="C4-FAB-S1", quote="400130_v1", req="(synthetic) C4-0001"),
    po("4500098768", "Portal", "Portal", "2027-01-13", C2, "Wei Chang <wei.chang@customer2.example>",
       [dict(line=10, material="SVC-COC-OPT", description="CoC Optimization renewal (RF-min, 12 months)", qty=1000000, unitPrice=0.25)],
       shipto="FAB-10", quote="400125_v1", oppref="CID 67891", req="(synthetic) C2-REQ-118"),
    po("4500098769", "Email", "PDF", "2027-01-14", C1, "Jane Smith <jane.smith@customer.example>", [dict(line=10, qty=1, unitPrice=10000000, **KGX)],
       vpa="VPA-5001", req="REQ-7802", notes="Release 2 of 3 under volume purchase agreement VPA-5001."),
    po("4500098770", "Email", "PDF", "2027-01-14", C2, "Wei Chang <wei.chang@customer2.example>",
       [dict(line=10, material="SVC-FLEET-MATCH", description="Fleet Matching, 24 PM-months", qty=24, unitPrice=20000)],
       shipto="FAB-12A", quote="400126_v1", oppref="FID 23456", req="(synthetic) C2-REQ-121"),
    po("4500098771", "Email", "PDF", "2027-01-14", C1, "Jane Smith <jane.smith@customer.example>", [dict(line=10, qty=1, unitPrice=10000000, **KGX)],
       quote="400123_v3", oppref="FID 23456", req="REQ-7731", credit=50000,
       notes="Re-sent from the buyer's new procurement system. Apply USD 50,000 of the system credit."),
    po("4500098772", "Portal", "Portal", "2027-01-15", C1, "Raj Patel <raj.patel@customer1.example>", [],
       notes="Header only: portal PO submitted without line items or a quote reference."),
    po("4500098773", "Email", "PDF", "2027-01-15", C1, "Mei Chen <mei.chen@customer1.example>",
       [dict(line=10, material="CFG-KGX-4", description="Reliant refurbished Kiyo GX_4", qty=1, unitPrice=6000000)],
       shipto="F1-DOCK2", quote="400127_v1", oppref="FID 23460", req="REQ-7810"),
    po("4500099120", "Email", "PDF", "2027-01-16", C1, "Lin Wu <lin.wu@customer1.example>",
       [dict(line=10, material="KIYO-GX", description="Kiyo GX evaluation tool buy-out (FID 23462)", qty=1, unitPrice=9900000)],
       oppref="FID 23462", req="REQ-7815", lang="zh-TW",
       notes="Buy-out of evaluation tool after passed acceptance, at the accepted quote price.",
       original=dict(title="採購單", soldTo="客戶一亞太有限公司", buyer="吳林", line="Kiyo GX 評估機台買斷 (FID 23462)",
                     notes="評估驗收通過後，依已核准報價買斷評估機台。", labels=dict(po="採購單號", date="日期", soldTo="買方", shipTo="交貨地點",
                     ref="參考", item="品名", qty="數量", price="單價", amount="金額", total="總計", terms="付款條件", note="備註"))),
    po("4500098774", "Email", "PDF", "2027-02-02", C1, "Jane Smith <jane.smith@customer.example>", [dict(line=10, qty=1, unitPrice=9200000, **KGX)],
       vpa="VPA-5001", req="REQ-7840",
       notes="(synthetic) Release 3 of 3 under VPA-5001 at USD 9.2M as discussed with your account team (third tool for the Fab 1 ramp)."),
    po("4500098775", "Email", "PDF", "2027-02-03", C1, "Lin Wu <lin.wu@customer1.example>",
       [dict(line=10, material="KIYO-GX", description="Kiyo GX evaluation tool - no charge (FID 23464)", qty=1, unitPrice=0)],
       oppref="FID 23464", req="REQ-7851",
       notes="(synthetic) Zero-value evaluation PO: 90-day evaluation per agreed terms; buy-out or return after acceptance."),
    po("4500098776", "Portal", "Portal", "2027-02-04", C1, "Raj Patel <raj.patel@customer1.example>",
       [dict(line=10, material="SW-EI-ANALYTICS", description="EI analytics software subscription, 12 months", qty=1, unitPrice=150000)],
       quote="400129_v1", oppref="FID 23463", req="REQ-7853", shipto="FAB-1"),
]
import json  # noqa: E402
(OUT / "po_documents.json").write_text(json.dumps(PO_DOCS, indent=2, ensure_ascii=False), encoding="utf-8")
print(f"po_documents.json: {len(PO_DOCS)} POs")

emails = [
    ("EM-01", "jane.smith@customer.example", "Order", "Customer 1 Purchase Order (PDF)", "831-87374-086 x1 ship-to 489", "Standard order, touchless (order 45635456)"),
    ("EM-02", "raj.patel@customer1.example", "Order", "Excel PO attached", "716-23455-020 x50 ship-to 300145", "Superseded -> successor 716-23455-021"),
    ("EM-03", "mei.chen@customer1.example", "Order", "Lines in body", "716-23460-001 x10 Fab 1", "Missing price -> pricing workflow (4.2)"),
    ("EM-04", "lin.wu@customer1.example", "Order", "Part described, no number", "'the edge ring for PM 2 on equipment 21345'", "Identify part from configuration"),
    ("EM-05", "raj.patel@customer1.example", "Technical Question", "Technical question", "Which liner kit fits equipment 21345 after the RF upgrade?", "Cited answer (KB-2005)"),
    ("EM-06", "raj.patel@customer1.example", "Order", "Forward of EM-01", "Same as EM-01", "Duplicate -> one demand"),
    ("EM-07", "mei.chen@customer1.example", "Machine Down", "MACHINE DOWN", "853-55120-001 x2 equipment 21345", "Machine-down priority; partial ship 4100 + Livermore (order 8013896)"),
    ("EM-08", "jonas.weber@customer3.example", "Order", "Order for Fab 1", "716-23455-021 x1 to ship-to 300145", "Sender outside scope (Customer 3)"),
    ("EM-09", "mei.chen@customer1.example", "Order", "Unknown part, no ship-to", "999-99999-999 x3", "Clarification agent asks"),
    ("EM-10", "mei.chen@customer1.example", "Change", "Reply on EM-07 thread", "Change delivery on order 8013896 line 10", "Order change task (4.4)"),
]
write("spares_emails", [dict(id=i, sender=s, requesttype=t, form=f, content=c, expected=e) for i, s, t, f, c, e in emails])

# ------------------------------------------------------------------ knowledge
write("knowledge", [
    dict(id="KB-2001", title="Kiyo GX install procedure rev 7", type="Procedure", product="KIYO-GX", config="L6, 6 PMs", version="7", access="Export Control", exportclass="EC-2", source="Contentful"),
    dict(id="KB-2002", title="Turbo pump excessive vibration - prior resolution", type="Prior Resolution", product="KIYO-GX", config="", version="1", access="None", exportclass="EC-1", source="Contentful"),
    dict(id="KB-2003", title="Confined-space parts install and Dextro Cobot chamber lift safety", type="Safety Content", product="VANTEX-DX", config="L10, 8 PMs", version="2", access="None", exportclass="EC-1", source="Contentful"),
    dict(id="KB-2004", title="716-23455-020 superseded by 716-23455-021", type="Parts Knowledge", product="KIYO-GX", config="", version="1", access="None", exportclass="EC-1", source="Teamcenter"),
    dict(id="KB-2005", title="Kiyo GX RF upgrade applicability and liner compatibility", type="Specification Answer", product="KIYO-GX", config="L6, 6 PMs", version="1", access="Customer", exportclass="EC-1", account="100245", source="Teamcenter"),
])
