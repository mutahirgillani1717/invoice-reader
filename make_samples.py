"""Makes made-up invoices (marked SAMPLE) for testing and screenshots."""
from pathlib import Path

from PIL import Image
import pypdfium2 as pdfium
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

OUT = Path(__file__).parent / "samples"
OUT.mkdir(exist_ok=True)


def make(name, vendor, number, day, items, tax_rate, wrong_by=0):
    c = canvas.Canvas(str(OUT / name), pagesize=A4)
    c.setFont("Helvetica-Bold", 22); c.drawString(50, 790, vendor)
    c.setFont("Helvetica", 11); c.drawString(50, 770, "SAMPLE INVOICE - fictional business for testing")
    c.drawString(50, 735, f"Invoice No: {number}"); c.drawString(50, 718, f"Date: {day}")
    y = 675
    c.setFont("Helvetica-Bold", 11)
    for x, t in ((50, "Description"), (330, "Qty"), (400, "Price"), (490, "Amount")):
        c.drawString(x, y, t)
    c.setFont("Helvetica", 11)
    for text, qty, price in items:
        y -= 22
        c.drawString(50, y, text); c.drawString(330, y, str(qty))
        c.drawString(400, y, f"{price:,.2f}"); c.drawString(490, y, f"{qty * price:,.2f}")
    subtotal = sum(q * p for _, q, p in items)
    tax = round(subtotal * tax_rate, 2)
    for label, value in (("Subtotal", subtotal), ("Tax", tax), ("Total (PKR)", subtotal + tax + wrong_by)):
        y -= 26
        c.drawString(330, y, label); c.drawString(490, y, f"{value:,.2f}")
    c.save()


make("sample-1.pdf", "Blue Kite Stationers", "BK-1042", "12/10/2026",
     [("A4 paper ream", 10, 1450), ("Blue ball pens box", 4, 600)], 0.18)
make("sample-2.pdf", "Nimbus Cloud Hosting", "NC-7781", "03/11/2026",
     [("Server hosting monthly", 1, 8500), ("Domain renewal", 2, 3200)], 0.16)
make("sample-3-wrong-total.pdf", "Copper Cup Caterers", "CC-219", "18/12/2026",
     [("Team lunch boxes", 15, 650), ("Cold drinks", 15, 120)], 0.16, wrong_by=1000)

# a "photo" version, to test reading pictures
page = pdfium.PdfDocument(str(OUT / "sample-2.pdf"))[0].render(scale=1.6).to_pil()
page.rotate(0.6, expand=True, fillcolor="white").save(OUT / "sample-4-photo.jpg", quality=80)
Image.open(OUT / "sample-4-photo.jpg").verify()
print("4 sample invoices are in", OUT)
