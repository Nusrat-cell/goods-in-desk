import json
from datetime import date
from pathlib import Path

import pytest

from goodsin import followup, receiving, stock
from goodsin.report import build, run
from goodsin.util import working_days, working_days_between

DATA = Path(__file__).resolve().parent.parent / "data"
ITEMS = json.loads((DATA / "items.json").read_text())


def po(lines, promised="2026-11-25"):
    return {"po": "PO-1", "supplier": "S", "ordered": "2026-11-16", "promised": promised,
            "lines": [{"sku": k, "qty": v} for k, v in lines.items()]}


def rc(lines, received="2026-11-25"):
    return {"po": "PO-1", "received": received,
            "lines": [dict(sku=k, qty=v[0], damaged=v[1]) if isinstance(v, tuple) else dict(sku=k, qty=v)
                      for k, v in lines.items()]}


# ---- dates
def test_working_days_skip_weekends():
    assert working_days(date(2026, 12, 4), date(2026, 12, 7)) == 2
    assert working_days(date(2026, 12, 5), date(2026, 12, 6)) == 0


def test_working_days_backwards_is_zero():
    assert working_days(date(2026, 12, 8), date(2026, 12, 1)) == 0


def test_between_does_not_count_the_start_day():
    assert working_days_between(date(2026, 12, 4), date(2026, 12, 7)) == 1
    assert working_days_between(date(2026, 12, 4), date(2026, 12, 4)) == 0


# ---- receiving
def test_exact_delivery_is_accepted():
    c = receiving.check_receipt(po({"FS-27": 10}), rc({"FS-27": 10}), ITEMS)
    assert c["decision"] == "ACCEPT" and c["accepted"] == {"FS-27": 10} and not c["findings"]


def test_short_delivery_is_a_deviation_not_a_hold():
    c = receiving.check_receipt(po({"FS-27": 10}), rc({"FS-27": 7}), ITEMS)
    assert c["decision"] == "ACCEPT WITH DEVIATION"
    assert c["accepted"] == {"FS-27": 7}
    assert c["findings"][0]["kind"] == "short"


def test_damaged_pieces_never_reach_stock():
    c = receiving.check_receipt(po({"FS-27": 10}), rc({"FS-27": (10, 3)}), ITEMS)
    assert c["accepted"] == {"FS-27": 7}
    assert [f["kind"] for f in c["findings"]] == ["damaged"]


def test_over_delivery_goes_on_hold():
    c = receiving.check_receipt(po({"GL-M": 20}), rc({"GL-M": 24}), ITEMS)
    assert c["decision"] == "HOLD" and c["accepted"] == {"GL-M": 20} and c["hold"] == {"GL-M": 4}


def test_tolerance_lets_small_over_delivery_in():
    c = receiving.check_receipt(po({"FA-M6": 300}), rc({"FA-M6": 310}), ITEMS)   # 5 percent
    assert c["decision"] == "ACCEPT" and c["accepted"] == {"FA-M6": 310}


def test_tolerance_has_a_limit():
    c = receiving.check_receipt(po({"FA-M6": 300}), rc({"FA-M6": 330}), ITEMS)
    assert c["accepted"] == {"FA-M6": 315} and c["hold"] == {"FA-M6": 15}


def test_wrong_item_is_held_and_named():
    c = receiving.check_receipt(po({"FS-27": 10}), rc({"FS-27": 10, "AD-02": 5}), ITEMS)
    assert c["decision"] == "HOLD" and c["hold"] == {"AD-02": 5}
    assert "AD-02" not in c["accepted"]


def test_line_that_did_not_arrive_is_reported():
    c = receiving.check_receipt(po({"FS-27": 10, "AD-01": 5}), rc({"FS-27": 10}), ITEMS)
    assert any(f["kind"] == "not delivered" and f["sku"] == "AD-01" for f in c["findings"])


def test_late_counts_working_days():
    c = receiving.check_receipt(po({"FS-27": 1}, promised="2026-12-04"), rc({"FS-27": 1}, received="2026-12-08"), ITEMS)
    assert any(f["kind"] == "late" and "2 working" in f["text"] for f in c["findings"])


def test_on_time_is_not_late():
    c = receiving.check_receipt(po({"FS-27": 1}, promised="2026-12-04"), rc({"FS-27": 1}, received="2026-12-04"), ITEMS)
    assert not any(f["kind"] == "late" for f in c["findings"])


def test_open_balance_counts_only_accepted_pieces():
    p = po({"FS-27": 10})
    c = receiving.check_receipt(p, rc({"FS-27": (10, 3)}), ITEMS)
    assert receiving.open_balance(p, [c]) == {"FS-27": 3}


def test_open_balance_empty_when_complete():
    p = po({"FS-27": 10})
    c = receiving.check_receipt(p, rc({"FS-27": 10}), ITEMS)
    assert receiving.open_balance(p, [c]) == {}


def test_two_deliveries_on_one_order_add_up():
    p = po({"FS-27": 10})
    c1 = receiving.check_receipt(p, rc({"FS-27": 6}), ITEMS)
    c2 = receiving.check_receipt(p, rc({"FS-27": 4}), ITEMS)
    assert receiving.open_balance(p, [c1, c2]) == {}


# ---- stock
def test_on_hand_adds_receipts_and_subtracts_issues():
    items = {"A": {"opening": 10}}
    got = stock.on_hand(items, [{"accepted": {"A": 5}}], [{"sku": "A", "qty": -3, "date": "2026-12-01"}])
    assert got == {"A": 12}


def test_negative_stock_is_listed():
    assert stock.negative_stock({"A": -1, "B": 4}) == ["A"]


def test_count_within_tolerance_is_ok():
    rows, acc = stock.count_check({"A": 100}, [{"sku": "A", "counted": 99}])
    assert rows[0]["ok"] and acc == 100.0


def test_count_outside_tolerance_is_flagged():
    rows, acc = stock.count_check({"A": 100, "B": 10}, [{"sku": "A", "counted": 90}, {"sku": "B", "counted": 10}])
    assert not rows[0]["ok"] and acc == 50.0


def test_count_when_system_says_zero():
    rows, _ = stock.count_check({"A": 0}, [{"sku": "A", "counted": 3}])
    assert not rows[0]["ok"]


def test_daily_usage_uses_working_days():
    mv = [{"sku": "A", "qty": -10, "date": "2026-12-01"}]
    assert stock.daily_usage(mv, "A", "2026-12-01", "2026-12-04") == 2.5


ITEM = {"A": {"name": "a", "supplier": "S", "opening": 0, "min": 10, "max": 30, "lead_days": 5}}


def test_reorder_up_to_max_when_below_min():
    rows = stock.review(ITEM, {"A": 4}, [], {}, "2026-12-01", "2026-12-14")
    assert rows[0]["order"] == 26


def test_open_order_counts_against_reorder():
    rows = stock.review(ITEM, {"A": 4}, [], {"A": 30}, "2026-12-01", "2026-12-14")
    assert rows[0]["order"] == 0


def test_negative_stock_does_not_inflate_the_order():
    rows = stock.review(ITEM, {"A": -3}, [], {}, "2026-12-01", "2026-12-14")
    assert rows[0]["order"] == 30 and any("negative" in f for f in rows[0]["flags"])


def test_runs_out_before_delivery_is_flagged():
    mv = [{"sku": "A", "qty": -50, "date": "2026-12-02"}]
    rows = stock.review(ITEM, {"A": 12}, mv, {}, "2026-12-01", "2026-12-14")
    assert any("will run out" in f for f in rows[0]["flags"])


def test_cover_that_depends_on_an_open_order_says_so():
    mv = [{"sku": "A", "qty": -50, "date": "2026-12-02"}]
    rows = stock.review(ITEM, {"A": 12}, mv, {"A": 20}, "2026-12-01", "2026-12-14")
    assert any("depends on the open order" in f for f in rows[0]["flags"])


def test_dead_stock_is_flagged():
    rows = stock.review(ITEM, {"A": 20}, [], {}, "2026-12-01", "2026-12-14")
    assert any("no use" in f for f in rows[0]["flags"])


def test_item_in_use_is_not_dead_stock():
    mv = [{"sku": "A", "qty": -2, "date": "2026-12-10"}]
    rows = stock.review(ITEM, {"A": 20}, mv, {}, "2026-12-01", "2026-12-14")
    assert not any("no use" in f for f in rows[0]["flags"])


def test_flagged_items_come_first():
    items = {"A": {**ITEM["A"], "min": 0}, "B": {**ITEM["A"], "name": "b"}}
    rows = stock.review(items, {"A": 20, "B": 1}, [{"sku": "A", "qty": -1, "date": "2026-12-12"}], {}, "2026-12-01", "2026-12-14")
    assert rows[0]["sku"] == "B"


# ---- follow up
def check_with(kind="short", received="2026-12-01"):
    return {"po": "PO-1", "supplier": "S", "received": received,
            "findings": [{"sku": "A", "kind": kind, "text": "x"}]}


def test_new_deviation_gets_a_first_message():
    out = followup.deviation_chase([check_with()], "2026-12-02")
    assert out[0]["step"] == "first message"


def test_old_deviation_is_chased_then_escalated():
    assert followup.deviation_chase([check_with()], "2026-12-04")[0]["step"] == "chase again"
    assert followup.deviation_chase([check_with()], "2026-12-14")[0]["step"].startswith("escalate")


def test_late_delivery_is_not_chased():
    assert followup.deviation_chase([check_with(kind="late")], "2026-12-14") == []


def test_resolved_deviation_drops_off_the_list():
    assert followup.deviation_chase([check_with()], "2026-12-14", resolved=[("PO-1", "A", "short")]) == []


def test_overdue_order_lists_what_is_missing():
    pos = [{"po": "PO-1", "supplier": "S", "promised": "2026-12-01"}]
    out = followup.overdue_orders(pos, {"PO-1": {"A": 5}}, "2026-12-08")
    assert out[0]["late"] == 5 and out[0]["left"] == {"A": 5}


def test_order_not_yet_due_is_not_overdue():
    pos = [{"po": "PO-1", "supplier": "S", "promised": "2026-12-18"}]
    assert followup.overdue_orders(pos, {"PO-1": {"A": 5}}, "2026-12-14") == []


def test_complete_order_is_not_overdue():
    pos = [{"po": "PO-1", "supplier": "S", "promised": "2026-12-01"}]
    assert followup.overdue_orders(pos, {"PO-1": {}}, "2026-12-14") == []


# ---- whole run on the sample data
def test_sample_run_finds_the_planted_problems():
    r = run(DATA, "2026-12-14", "2026-11-16")
    decisions = {c["po"]: c["decision"] for c in r["checks"]}
    assert decisions == {"PO-1001": "HOLD", "PO-1002": "ACCEPT", "PO-1003": "ACCEPT WITH DEVIATION", "PO-1004": "HOLD"}
    assert r["negative"] == ["NB-10"]
    assert r["accuracy"] == 80.0
    assert {o["po"] for o in r["overdue"]} == {"PO-1001", "PO-1003", "PO-1006"}


def test_report_refuses_a_delivery_for_an_unknown_order(tmp_path):
    for name in ("items.json", "purchase_orders.json", "movements.json", "counts.json"):
        (tmp_path / name).write_text((DATA / name).read_text())
    (tmp_path / "receipts.json").write_text(json.dumps([{"po": "PO-9999", "received": "2026-12-01", "lines": []}]))
    with pytest.raises(ValueError, match="PO-9999"):
        run(tmp_path, "2026-12-14", "2026-11-16")


def test_report_text_has_no_long_dashes():
    text = build(DATA, "2026-12-14", "2026-11-16")
    assert "\u2013" not in text and "\u2014" not in text
    for heading in ("## Deliveries checked", "## Who to contact today", "## Stock review", "## Count check"):
        assert heading in text
