"""Stock on hand, count differences and the monthly review."""
from .util import d, working_days

COUNT_TOLERANCE_PCT = 2.0
DEAD_STOCK_DAYS = 60


def on_hand(items, receipts, movements):
    stock = {sku: it["opening"] for sku, it in items.items()}
    for r in receipts:
        for sku, qty in r["accepted"].items():
            stock[sku] = stock.get(sku, 0) + qty
    for m in movements:
        stock[m["sku"]] = stock.get(m["sku"], 0) + m["qty"]
    return stock


def negative_stock(stock):
    return sorted(sku for sku, q in stock.items() if q < 0)


def count_check(stock, counts):
    """Compare a physical count with the system. Small differences are normal, big ones are not."""
    rows = []
    for c in counts:
        system = stock.get(c["sku"], 0)
        diff = c["counted"] - system
        pct = abs(diff) / system * 100 if system else (0 if diff == 0 else 100)
        rows.append({"sku": c["sku"], "system": system, "counted": c["counted"],
                     "diff": diff, "pct": round(pct, 1), "ok": pct <= COUNT_TOLERANCE_PCT})
    accuracy = round(100 * sum(r["ok"] for r in rows) / len(rows), 1) if rows else None
    return rows, accuracy


def daily_usage(movements, sku, start, end):
    days = working_days(d(start), d(end))
    used = -sum(m["qty"] for m in movements if m["sku"] == sku and m["qty"] < 0
                and start <= m["date"] <= end)
    return used / days if days else 0.0


def last_issue(movements, sku):
    dates = [m["date"] for m in movements if m["sku"] == sku and m["qty"] < 0]
    return max(dates) if dates else None


def review(items, stock, movements, open_on_order, start, end):
    """One line per item: what to order, what is at risk, what is not moving."""
    lines = []
    for sku, it in items.items():
        qty = stock.get(sku, 0)
        usable = max(qty, 0)   # a negative number is a missing booking, not a reason to order more
        coming = open_on_order.get(sku, 0)
        use = daily_usage(movements, sku, start, end)
        cover = round(usable / use, 1) if use else None
        flags = []
        order = 0
        if usable + coming <= it["min"]:
            order = it["max"] - usable - coming
            flags.append(f"order {order}")
        if qty >= 0 and cover is not None and cover < it["lead_days"] and not coming:
            flags.append(f"will run out in {cover} working days, delivery takes {it['lead_days']}")
        if qty >= 0 and cover is not None and cover < it["lead_days"] and coming:
            flags.append(f"cover is {cover} working days, depends on the open order of {coming}")
        issue = last_issue(movements, sku)
        if qty > 0 and (issue is None or (d(end) - d(issue)).days > DEAD_STOCK_DAYS):
            flags.append(f"no use in over {DEAD_STOCK_DAYS} days, {qty} in stock")
        if qty < 0:
            flags.append("negative stock, a booking is missing")
        lines.append({"sku": sku, "name": it["name"], "supplier": it["supplier"], "on_hand": qty,
                      "on_order": coming, "cover_days": cover, "order": order, "flags": flags,
                      "critical": it.get("critical", False)})
    lines.sort(key=lambda r: (not r["flags"], not r["critical"], r["sku"]))
    return lines
