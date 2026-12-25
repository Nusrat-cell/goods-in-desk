"""What to chase today, and with whom."""
from .util import d, working_days_between

CHASE_AFTER = 3        # working days after the delivery before a second reminder
ESCALATE_AFTER = 7     # working days before it goes to the purchasing lead
SKIP_KINDS = {"late"}  # a late delivery is noted, but there is nothing to fix afterwards


def deviation_chase(checks, status_date, resolved=()):
    """Open deviations per supplier with their age in working days."""
    out = []
    for c in checks:
        for f in c["findings"]:
            if f["kind"] in SKIP_KINDS:
                continue
            key = (c["po"], f["sku"], f["kind"])
            if key in set(map(tuple, resolved)):
                continue
            age = working_days_between(d(c["received"]), d(status_date))
            step = "first message" if age < CHASE_AFTER else ("chase again" if age < ESCALATE_AFTER else "escalate to the purchasing lead")
            out.append({"supplier": c["supplier"], "po": c["po"], "sku": f["sku"], "kind": f["kind"],
                        "text": f["text"], "age": age, "step": step})
    out.sort(key=lambda r: (-r["age"], r["supplier"]))
    return out


def overdue_orders(pos, balances, status_date):
    out = []
    for po in pos:
        left = balances.get(po["po"], {})
        if not left:
            continue
        late = working_days_between(d(po["promised"]), d(status_date))
        if late > 0:
            out.append({"po": po["po"], "supplier": po["supplier"], "late": late, "left": left})
    out.sort(key=lambda r: -r["late"])
    return out
