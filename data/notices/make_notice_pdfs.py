"""Render the synthetic part transition notices for agent A07 (lifecycle notice extraction): data/notices/PTN-00n.pdf.

PTN-001 is the demo notice (lifecycle notice LN-4402, S4 4.4): a table on page 1 and a free-text addendum on page 2.
PTN-002 (letter, dates in words) and PTN-003 (table, dd-Mon-yyyy dates, terse dispositions) are eval-only variants.
The PDFs are committed. Re-run only after changing the content:  pip install reportlab ; python data/notices/make_notice_pdfs.py
"""
import os

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

HERE = os.path.dirname(os.path.abspath(__file__))
SS = getSampleStyleSheet()
ST = SS["Normal"].clone("n", fontSize=9, leading=12)
H = SS["Title"].clone("h", fontSize=15)
FOOT = ST.clone("f", fontSize=7, textColor=colors.grey)
ISSUER = "Lam Research Global Products Group (synthetic)"


def header(ref, date, subject):
    return [Paragraph("PART TRANSITION NOTICE", H), Paragraph(f"<b>{ISSUER}</b><br/>4650 Cushing Parkway, Fremont, CA 94538", ST), Spacer(1, 6),
            _table([["Notice", ref, "Issue date", date], ["Subject", subject, "Distribution", "Customers with affected installed base"]],
                   [24 * mm, 66 * mm, 24 * mm, 60 * mm], head=False), Spacer(1, 10)]


def _table(rows, widths, head=True):
    t = Table([[Paragraph(str(c), ST) for c in r] for r in rows], colWidths=widths)
    style = [("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]
    style.append(("BACKGROUND", (0, 0), (-1, 0), colors.lightsteelblue) if head else ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke))
    t.setStyle(TableStyle(style))
    return t


def build(name, story):
    story += [Spacer(1, 24), Paragraph("Synthetic document for the Lam Research D365 demo. Not a real Lam notice.", FOOT)]
    SimpleDocTemplate(os.path.join(HERE, name), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=16 * mm, title=name[:-4], author=ISSUER).build(story)
    print("wrote", name)


COLS = ["Part number", "Description", "New status", "Effective", "Last-time buy", "Replacement", "Disposition of existing stock"]
W = [24 * mm, 26 * mm, 19 * mm, 20 * mm, 20 * mm, 24 * mm, 41 * mm]


def ptn001():
    s = header("PTN-2026-031", "2026-11-16", "Etch consumables and chamber parts: end of life and supersession")
    s += [Paragraph("The parts below change lifecycle status on the effective date. Orders after the last-time-buy date are not accepted "
                    "for the old part number.", ST), Spacer(1, 6),
          _table([COLS,
                  ["716-23455-121", "Edge ring, alternate source", "Obsolete", "2027-03-31", "2027-02-28", "716-23455-021",
                   "Use up existing stock, then supply the replacement."],
                  ["853-40010-001", "Chamber body weldment", "Obsolete", "2027-01-31", "n/a", "853-40010-901",
                   "Replace on failure with the chamber liner FRU."],
                  ["716-99232-001", "Quartz cover ring", "Superseded", "2027-02-15", "2027-01-31", "716-99232-002",
                   "Rework existing stock to revision B at the Fremont depot."]], W),
          Spacer(1, 8), Paragraph("Continued on page 2.", ST), PageBreak(),
          Paragraph("<b>Addendum</b>", ST), Spacer(1, 4),
          Paragraph("Also affected by this notice: the focus ring 716-77001-001 is discontinued and becomes obsolete on 2027-04-30. "
                    "No replacement is offered and no last-time buy is available. Remaining stock at Lam depots will be scrapped.", ST),
          Spacer(1, 6), Paragraph("Contact your Lam account team with questions on open orders.", ST)]
    build("PTN-001.pdf", s)


def ptn002():
    s = header("PTN-2026-032", "2 October 2026", "Upper electrode revision change and turbo pump availability")
    s += [Paragraph("Dear customer,", ST), Spacer(1, 6),
          Paragraph("We are writing to let you know about two changes to parts used on your Lam etch tools.", ST), Spacer(1, 6),
          Paragraph("First, the upper electrode 839-11220-001 will be superseded by the new revision 839-11220-002 from 1 March 2027. "
                    "We will accept final orders for the current revision until 31 January 2027. Inventory you already hold may be used "
                    "up as normal.", ST), Spacer(1, 6),
          Paragraph("Second, from 15 June 2027 the turbo pump 853-55120-001 moves to dormant status and is supplied on request only. "
                    "There is no direct replacement and no last-time buy. Fitted pumps should be replaced on failure.", ST), Spacer(1, 10),
          Paragraph("Kind regards,<br/>Lam Global Products Group", ST)]
    build("PTN-002.pdf", s)


def ptn003():
    s = header("PTN-2026-033", "5 Nov 2026", "Quartz window end of life; install kit revision")
    s += [_table([COLS,
                  ["716-23460-001", "Quartz window", "OBSOLETE", "30-Jun-2027", "31-Mar-2027", "none", "SCRAP after LTB."],
                  ["716-98900-001", "Install kit component", "SUPERSEDED", "01-May-2027", "-", "716-98900-002",
                   "Per engineering review EC-118."]], W)]
    build("PTN-003.pdf", s)


if __name__ == "__main__":
    ptn001(); ptn002(); ptn003()
