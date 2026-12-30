"""Excel and CSV downloads."""
import csv
import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

COLUMNS = [("vendor", "Vendor"), ("number", "Invoice No"), ("date", "Date"), ("due_date", "Due"),
           ("category", "Category"), ("currency", "Currency"), ("subtotal", "Subtotal"),
           ("tax", "Tax"), ("discount", "Discount"), ("total", "Total"), ("status", "Status"), ("approved_by", "Approved by")]


def safe(value):
    """Stops text from a document being run as an Excel formula."""
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return "" if value is None else value


def row(r):
    return [safe(r.get(key) if key in ("status", "approved_by") else r["data"].get(key)) for key, _ in COLUMNS]


def style(sheet, widths):
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="4F46E5")
        cell.alignment = Alignment(vertical="center")
    for i, width in enumerate(widths):
        sheet.column_dimensions[chr(65 + i)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions


def excel(records):
    book = Workbook()
    main = book.active
    main.title = "Invoices"
    main.append([label for _, label in COLUMNS])
    lines = book.create_sheet("Line items")
    lines.append(["Vendor", "Invoice No", "Description", "Quantity", "Price", "Amount"])
    for r in records:
        main.append(row(r))
        for i in r["data"]["items"]:
            lines.append([safe(x) for x in (r["data"]["vendor"], r["data"]["number"], i["description"],
                                             i["quantity"], i["price"], i["amount"])])
    for sheet in (main, lines):
        for cells in sheet.iter_rows(min_row=2):
            for cell in cells:
                if isinstance(cell.value, float):
                    cell.number_format = "#,##0.00"
    style(main, [28, 18, 13, 13, 13, 10, 14, 12, 12, 14, 10, 16])
    style(lines, [28, 18, 46, 10, 14, 14])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def as_csv(records):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([label for _, label in COLUMNS])
    writer.writerows(row(r) for r in records)
    return out.getvalue().encode("utf-8-sig")
