"""Check one delivery against its purchase order."""
from .util import d, working_days_between

HOLD_KINDS = {"wrong item", "over delivery"}


def check_receipt(po, receipt, items):
    """Return a dict with findings per line, accepted quantities and a decision.

    Accepted quantity is what goes into stock: good pieces only, and never more
    than was ordered plus the item's tolerance. Anything beyond that waits in
    the hold area until someone has talked to the supplier.
    """
    ordered = {line["sku"]: line["qty"] for line in po["lines"]}
    findings = []
    accepted = {}
    hold = {}
    seen = set()

    for line in receipt["lines"]:
        sku, qty, damaged = line["sku"], line["qty"], line.get("damaged", 0)
        seen.add(sku)
        if sku not in ordered:
            findings.append({"sku": sku, "kind": "wrong item",
                             "text": f"{sku} is not on {po['po']}, {qty} pieces put on hold"})
            hold[sku] = hold.get(sku, 0) + qty
            continue
        tol = items.get(sku, {}).get("tolerance_pct", 0) / 100.0
        limit = int(ordered[sku] * (1 + tol))
        good = qty - damaged
        if damaged:
            findings.append({"sku": sku, "kind": "damaged",
                             "text": f"{damaged} of {qty} {sku} damaged, not booked into stock"})
        take = min(good, limit)
        if good > limit:
            extra = good - limit
            findings.append({"sku": sku, "kind": "over delivery",
                             "text": f"{extra} more {sku} than ordered ({ordered[sku]}), extra put on hold"})
            hold[sku] = hold.get(sku, 0) + extra
        elif qty < ordered[sku]:
            findings.append({"sku": sku, "kind": "short",
                             "text": f"{ordered[sku] - qty} {sku} short, {qty} of {ordered[sku]} arrived"})
        accepted[sku] = accepted.get(sku, 0) + take

    for sku, qty in ordered.items():
        if sku not in seen:
            findings.append({"sku": sku, "kind": "not delivered",
                             "text": f"{sku} ({qty}) was on {po['po']} but did not arrive"})

    late = working_days_between(d(po["promised"]), d(receipt["received"]))
    if late > 0:
        findings.append({"sku": None, "kind": "late",
                         "text": f"{late} working day(s) after the promised date"})

    kinds = {f["kind"] for f in findings}
    if kinds & HOLD_KINDS:
        decision = "HOLD"
    elif kinds:
        decision = "ACCEPT WITH DEVIATION"
    else:
        decision = "ACCEPT"
    return {"po": po["po"], "supplier": po["supplier"], "received": receipt["received"],
            "findings": findings, "accepted": accepted, "hold": hold, "decision": decision}


def open_balance(po, receipts):
    """Quantity still to come per sku on a purchase order. Only accepted pieces count."""
    ordered = {line["sku"]: line["qty"] for line in po["lines"]}
    got = {}
    for r in receipts:
        if r["po"] != po["po"]:
            continue
        for sku, qty in r["accepted"].items():
            got[sku] = got.get(sku, 0) + qty
    return {sku: ordered[sku] - got.get(sku, 0) for sku in ordered if ordered[sku] - got.get(sku, 0) > 0}
