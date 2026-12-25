"""Month end report: python -m goodsin.report data 2026-12-14 2026-11-16"""
import json
import sys
from datetime import date
from pathlib import Path

from . import followup, receiving, stock


def load(folder):
    folder = Path(folder)
    read = lambda name: json.loads((folder / name).read_text())
    return (read("items.json"), read("purchase_orders.json"), read("receipts.json"),
            read("movements.json"), read("counts.json"))


def run(folder, status_date, start):
    items, pos, receipts, movements, counts = load(folder)
    by_po = {p["po"]: p for p in pos}
    unknown = sorted({r["po"] for r in receipts if r["po"] not in by_po})
    if unknown:
        raise ValueError("delivery against a purchase order we do not have: " + ", ".join(unknown))
    checks = [receiving.check_receipt(by_po[r["po"]], r, items) for r in receipts]
    balances = {p["po"]: receiving.open_balance(p, checks) for p in pos}
    on_order = {}
    for left in balances.values():
        for sku, q in left.items():
            on_order[sku] = on_order.get(sku, 0) + q
    held = {}
    for c in checks:
        for sku, q in c["hold"].items():
            held[sku] = held.get(sku, 0) + q
    now = stock.on_hand(items, checks, movements)
    rows = stock.review(items, now, movements, on_order, start, status_date)
    count_rows, accuracy = stock.count_check(now, counts)
    chase = followup.deviation_chase(checks, status_date)
    overdue = followup.overdue_orders(pos, balances, status_date)
    return {"checks": checks, "balances": balances, "stock": now, "review": rows, "held": held,
            "counts": count_rows, "accuracy": accuracy, "chase": chase, "overdue": overdue,
            "negative": stock.negative_stock(now)}


def build(folder, status_date, start):
    r = run(folder, status_date, start)
    out = [f"# Goods in and stock, {start} to {status_date}", ""]
    out.append("## Deliveries checked")
    for c in r["checks"]:
        out.append(f"- {c['po']} from {c['supplier']}, received {c['received']}: {c['decision']}")
        for f in c["findings"]:
            out.append(f"  - {f['text']}")
    if r["held"]:
        out += ["", "On hold until the supplier answers: " + ", ".join(f"{q} x {s}" for s, q in sorted(r["held"].items()))]
    out += ["", "## Who to contact today"]
    for x in r["chase"]:
        out.append(f"- {x['supplier']} ({x['po']}): {x['text']}. Open {x['age']} working days: {x['step']}.")
    for x in r["overdue"]:
        left = ", ".join(f"{q} x {s}" for s, q in x["left"].items())
        out.append(f"- {x['supplier']} ({x['po']}) is {x['late']} working days late, still to come: {left}.")
    out += ["", "## Stock review"]
    for row in r["review"]:
        text = "; ".join(row["flags"]) if row["flags"] else "ok"
        out.append(f"- {row['sku']} {row['name']}: {row['on_hand']} in stock, {row['on_order']} on order. {text}")
    out += ["", "## Count check"]
    for c in r["counts"]:
        mark = "ok" if c["ok"] else "check"
        out.append(f"- {c['sku']}: system {c['system']}, counted {c['counted']} ({c['pct']} percent) {mark}")
    out.append(f"Count accuracy: {r['accuracy']} percent of counted items within 2 percent.")
    if r["negative"]:
        out += ["", "Negative stock, a booking is missing: " + ", ".join(r["negative"])]
    return "\n".join(out)


if __name__ == "__main__":
    folder, status, start = sys.argv[1], sys.argv[2], sys.argv[3]
    print(build(folder, status, start))
