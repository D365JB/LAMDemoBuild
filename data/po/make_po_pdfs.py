"""Render the 10 demo customer POs (data/seed/po_documents.json) as PDFs: data/po/PO-<number>.pdf.

The PDFs are committed, so loading the demo needs no extra packages. Re-run only after changing the PO content:
    pip install reportlab ; python data/po/make_po_pdfs.py
load_seed.py --only bookings attaches each PDF to its booking (Notes) as the document the PO intake agent read.
"""
import json
import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = os.path.dirname(os.path.abspath(__file__))
DOCS = os.path.join(HERE, "..", "seed", "po_documents.json")


def cjk_font():
    for path, idx in ((r"C:\Windows\Fonts\msjh.ttc", 0), (r"C:\Windows\Fonts\mingliub.ttc", 0), (r"C:\Windows\Fonts\kaiu.ttf", None)):
        if os.path.exists(path):
            try:
                from reportlab.pdfbase.ttfonts import TTFont
                pdfmetrics.registerFont(TTFont("CJK", path, subfontIndex=idx) if idx is not None else TTFont("CJK", path))
                return "CJK"
            except Exception:  # noqa: BLE001 - try the next font
                pass
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("MSung-Light"))
    return "MSung-Light"


def money(v):
    return f"{v:,.2f}"


def render(p, font, out=None):
    """Write PO-<po>.pdf next to this script, or into `out` (a file-like object) when given."""
    out = out or os.path.join(HERE, f"PO-{p['po']}.pdf")
    ss = getSampleStyleSheet()
    zh = p.get("original")
    base = font if zh else "Helvetica"
    lab = (zh or {}).get("labels") or {}

    def L(k, en):
        return f"{lab[k]} / {en}" if k in lab else en

    st = ss["Normal"].clone("n", fontName=base, fontSize=9, leading=12)
    h = ss["Title"].clone("h", fontName=base, fontSize=16)
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Purchase Order {p['po']}", author=p["soldTo"]["name"])
    sold = (zh or {}).get("soldTo") or p["soldTo"]["name"]
    story = [Paragraph(f"{zh['title']} / PURCHASE ORDER" if zh else "PURCHASE ORDER", h),
             Paragraph(f"<b>{sold}</b><br/>{p['soldTo'].get('address', '')}", st), Spacer(1, 6)]
    ref = " | ".join(x for x in (f"Quote {p['quoteRef']}" if p.get("quoteRef") else "",
                                 f"Agreement {p['vpaRef']}" if p.get("vpaRef") else "",
                                 p.get("oppRef") or "") if x) or "-"
    buyer = ((zh or {}).get("buyer") or p["buyer"]).replace("<", "&lt;").replace(">", "&gt;")
    hdr = [[L("po", "PO Number"), p["po"], L("date", "PO Date"), p["poDate"]],
           [L("soldTo", "Sold-To"), (p["soldTo"].get("partnerId") or "-"), "Buyer", buyer],
           [L("shipTo", "Ship-To"), p["shipTo"], "Requisition", p.get("requisition") or "-"],
           [L("ref", "Reference"), ref, L("terms", "Payment Terms"), f"{p['paymentTerms']}, {p['incoterms']}"],
           ["Vendor", "Lam Research Corporation", "Currency", p["currency"]]]
    t = Table([[Paragraph(str(c), st) for c in r] for r in hdr], colWidths=[32 * mm, 55 * mm, 32 * mm, 55 * mm])
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                           ("BACKGROUND", (2, 0), (2, -1), colors.whitesmoke)]))
    story += [t, Spacer(1, 10)]
    rows = [["Line", "Material", L("item", "Description"), L("qty", "Qty"), L("price", "Unit Price"), L("amount", "Amount")]]
    for ln in p["lines"]:
        desc = (zh or {}).get("line") or ln["description"]
        rows.append([ln["line"], ln["material"], desc, f"{ln['qty']:,.0f}" if float(ln["qty"]).is_integer() else f"{ln['qty']:,}", money(ln["unitPrice"]), money(ln["amount"])])
    if not p["lines"]:
        rows.append(["", "", "(no line items)", "", "", ""])
    rows.append(["", "", "", "", L("total", "Total"), money(p["total"])])
    lt = Table([[Paragraph(str(c), st) for c in r] for r in rows], colWidths=[11 * mm, 40 * mm, 43 * mm, 20 * mm, 30 * mm, 30 * mm])
    lt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightsteelblue)]))
    story += [lt, Spacer(1, 10)]
    if p.get("creditApplied"):
        story.append(Paragraph(f"Credit applied: {p['currency']} {money(p['creditApplied'])}", st))
    notes = (zh or {}).get("notes") or p.get("notes")
    if notes:
        story.append(Paragraph(f"{L('note', 'Notes')}: {notes}", st))
    story += [Spacer(1, 18), Paragraph("Authorized signature: ______________________", st),
              Spacer(1, 30), Paragraph("Synthetic document for the Lam Research D365 demo. Not a real purchase order.",
                                       st.clone("f", fontSize=7, textColor=colors.grey))]
    doc.build(story)
    return out


def main():
    with open(DOCS, encoding="utf-8") as f:
        docs = json.load(f)
    font = cjk_font()
    print("CJK font:", font)
    for p in docs:
        print("wrote", os.path.basename(render(p, font)))


if __name__ == "__main__":
    main()
