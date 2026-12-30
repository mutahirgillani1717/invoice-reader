"""Step 3: catch mistakes before they reach your accounts."""
import re
from datetime import date


def differs(a, b):
    return abs(a - b) > 1          # allow small rounding differences


def check(data, others, text=""):
    """Returns a list of warnings. `others` are the invoices already saved."""
    flags = []
    for key, label in (("vendor", "Vendor"), ("number", "Invoice number"), ("date", "Date"), ("total", "Total")):
        if data.get(key) in (None, ""):
            flags.append(f"{label} is missing")
    for n, item in enumerate(data["items"], 1):
        q, p, a = item["quantity"], item["price"], item["amount"]
        if None not in (q, p, a) and differs(q * p, a):
            flags.append(f"Line {n}: {q:g} x {p:g} is not {a:g}")
    amounts = [i["amount"] for i in data["items"] if i["amount"] is not None]
    if amounts and data["subtotal"] is not None and differs(sum(amounts), data["subtotal"]):
        flags.append(f"Lines add up to {sum(amounts):,.2f}, but subtotal says {data['subtotal']:,.2f}")
    if data["subtotal"] is not None and data["total"] is not None:
        expected = data["subtotal"] + (data["tax"] or 0) - abs(data["discount"] or 0)
        if differs(expected, data["total"]):
            flags.append(f"Subtotal + tax - discount = {expected:,.2f}, but total says {data['total']:,.2f}")
    if data["number"] and any(o["number"].lower() == data["number"].lower()
                              and o["vendor"].lower() == data["vendor"].lower() for o in others):
        flags.append("Possible duplicate: same vendor and invoice number already saved")
    if data["date"] and data["date"] > date.today().isoformat():
        flags.append("Date is in the future")
    if data["date"] and data["due_date"] and data["due_date"] < data["date"]:
        flags.append("Due date is before the invoice date")
    if text and data["total"] is not None:
        numbers = {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text) if x.strip(",")}
        if data["total"] not in numbers:
            flags.append("Total was not found in the document. Please check it")
    return flags


def unverified(data, text):
    """Fields whose value can't be seen in the document. The screen highlights them."""
    numbers = {float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", text) if x.strip(",")}
    doubtful = [k for k in ("subtotal", "tax", "discount", "total")
                if data[k] is not None and abs(data[k]) not in numbers]
    squeeze = lambda s: re.sub(r"\W", "", s).lower()
    doubtful += [k for k in ("vendor", "number") if data[k] and squeeze(data[k]) not in squeeze(text)]
    return doubtful
