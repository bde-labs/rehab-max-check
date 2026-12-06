import contextlib
import copy
import io
import json
import os
import unittest
from fractions import Fraction
from typing import Any, Dict, List, Tuple

from rehab_max_check.checks import evaluate
from rehab_max_check.cli import main
from rehab_max_check.model import InputError, Sheet, load_sheet
from rehab_max_check.rules import maximum, writeup_cap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def path(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


def sample(name: str) -> Dict[str, Any]:
    with open(path(name), "rb") as fh:
        data: Dict[str, Any] = json.loads(fh.read().decode("utf-8"))
    return data


def build(o: Dict[str, Any]) -> Sheet:
    return load_sheet(json.dumps(o).encode("utf-8"))


def lines(o: Dict[str, Any]) -> List[str]:
    return [f.line("x") for f in evaluate(build(o))]


def has(out: List[str], text: str) -> bool:
    return any(text in x for x in out)


def top(o: Dict[str, Any]) -> int:
    w = build(o)
    return maximum(w, w.contingency, w.origination, w.points_financed).maximum


def edit(o: Dict[str, Any], **sections: Dict[str, Any]) -> Dict[str, Any]:
    c = copy.deepcopy(o)
    for name, values in sections.items():
        c[name].update(values)
    return c


def clean() -> Dict[str, Any]:
    return sample("clean_standard.json")


def refinance() -> Dict[str, Any]:
    o = clean()
    o["purpose"] = "refinance"
    o["values"] = {"existing_debt": ["150000.00", "3500.00"], "as_is_appraisal": "160000", "after_improved_value": "285000"}
    return o


def with_costs(o: Dict[str, Any], costs: List[Tuple[str, str]]) -> Dict[str, Any]:
    c = copy.deepcopy(o)
    c["costs"] = [{"label": "item %d" % i, "amount": a, "kind": k} for i, (k, a) in enumerate(costs)]
    return c


def run_cli(args: List[str]) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


class RehabTests(unittest.TestCase):
    def test_cap(self) -> None:
        o = clean()
        self.assertEqual(top(o), 298284)
        self.assertTrue(has(lines(o), "x contingency info: reading repairs_only: contingency 12000.00, origination at its cap 1529.25, maximum mortgage 297682"))
        self.assertTrue(has(lines(o), "x contingency info: reading costs_and_fees (declared): contingency 12615.00, origination at its cap 1538.48, maximum mortgage 298284"))
        self.assertEqual(top(edit(o, values={"after_improved_value": "270000"})), 286605)
        self.assertEqual(top(edit(o, values={"after_improved_value": "270000"}, property={"condo": True})), 260550)
        self.assertEqual(top(dict(o, nationwide_limit="250000.50")), 250000)
        self.assertTrue(has(lines(dict(o, nationwide_limit="250000.50")), "the nationwide limit 250000.50 binds"))
        self.assertEqual(top(edit(o, borrower={"min_decision_credit_score": 560})), 278193)
        self.assertEqual(top(edit(o, borrower={"min_decision_credit_score": 450})), 0)
        self.assertTrue(has(lines(edit(o, borrower={"min_decision_credit_score": 450})), "x as-is-and-cap error: a minimum decision credit score below 500 is not eligible"))
        self.assertEqual(top(edit(o, values={"purchase_price": "200000"})), 293459)
        self.assertEqual(top(edit(o, values={"inducements": "6000"})), 297319)
        self.assertTrue(has(lines(edit(o, values={"inducements": "6000"})), "adjusted as-is value 204000.00: price less inducements 204000.00 (no lower as-is appraisal)"))
        wrong = edit(o, stated={"adjusted_as_is": "210000", "max_mortgage": "298285"})
        self.assertTrue(has(lines(wrong), "x as-is-and-cap error: adjusted_as_is: expected 205000.00, stated 210000.00"))
        self.assertTrue(has(lines(wrong), "x as-is-and-cap error: max_mortgage: expected 298284, stated 298285.00"))
        solar = copy.deepcopy(o)
        solar["costs"].append({"label": "Solar", "amount": "6000", "kind": "eem_or_solar"})
        self.assertEqual(top(solar), 304284)
        solar["costs"][-1]["amount"] = "12000"
        solar["values"]["after_improved_value"] = "280000"
        self.assertEqual(top(solar), 308000)
        r = refinance()
        self.assertEqual(top(r), 257603)
        self.assertEqual(top(edit(r, borrower={"occupancy": "secondary"})), 224487)
        self.assertEqual(top(edit(r, borrower={"min_decision_credit_score": 560})), 237693)
        del r["values"]["as_is_appraisal"]
        self.assertEqual(top(r), 251807)
        self.assertTrue(has(lines(edit(r, values={"acquired_months_before_case": 6})), "x as-is-and-cap error: an as-is appraisal is required when the property was acquired 6 months before"))
        self.assertTrue(has(lines(edit(r, values={"after_improved_value": "250000"})), "x as-is-and-cap error: an as-is appraisal is required when existing debt plus"))

    def test_contingency(self) -> None:
        o = clean()
        self.assertFalse(has(lines(o), "contingency error"))
        low = edit(o, contingency={"amount": "12614.99"})
        self.assertTrue(has(lines(low), "x contingency error: contingency 12614.99 is below the minimum 15.00% of the base (12615.00)"))
        ok10 = edit(o, property={"utilities_operable": True}, contingency={"amount": "8410.00"})
        self.assertFalse(has(lines(ok10), "contingency error"))
        self.assertTrue(has(lines(edit(ok10, contingency={"amount": "8409.99"})), "below the minimum 10.00%"))
        top20 = edit(o, contingency={"amount": "16820.00"})
        self.assertFalse(has(lines(top20), "contingency error"))
        self.assertTrue(has(lines(edit(o, contingency={"amount": "16820.01"})), "x contingency error: contingency 16820.01 is above the maximum 20.00% of the base (16820.00)"))
        young = edit(o, property={"actual_age_years": 29}, contingency={"amount": "0"})
        self.assertFalse(has(lines(young), "contingency error"))
        self.assertTrue(has(lines(young), "age 29 years, no termite damage: optional"))
        self.assertTrue(has(lines(edit(young, property={"termite_damage": True})), "x contingency error: contingency 0.00 is below the minimum 10.00%"))
        self.assertTrue(has(lines(edit(young, property={"actual_age_years": 30})), "x contingency error: contingency 0.00 is below the minimum 15.00%"))
        repairs_only = edit(o, contingency={"amount": "12000.00", "base_mode": "repairs_only"})
        self.assertFalse(has(lines(repairs_only), "contingency error"))
        self.assertTrue(has(lines(repairs_only), "reading costs_and_fees: contingency 12615.00"))
        self.assertTrue(has(lines(repairs_only), "reading repairs_only (declared): contingency 12000.00"))
        self.assertTrue(has(lines(edit(o, contingency={"amount": "12000.00"})), "x contingency error: contingency 12000.00 is below the minimum 15.00% of the base (12615.00)"))
        limited = sample("bad_limited.json")
        self.assertFalse(has(lines(edit(limited, contingency={"amount": "0"})), "contingency error"))
        self.assertTrue(has(lines(edit(limited, contingency={"amount": "13600.01"})), "x contingency error: contingency 13600.01 is above the maximum 20.00%"))

    def test_fees(self) -> None:
        o = clean()
        self.assertFalse(has(lines(o), "fee-caps error"))
        self.assertTrue(has(lines(edit(o, fees={"origination_financed": "1538.49"})), "x fee-caps error: origination_financed 1538.49 is over the cap 1538.48"))
        tiny = with_costs(sample("bad_limited.json"), [("repair", "5000"), ("permit", "100")])
        tiny["contingency"]["amount"] = "0"
        tiny["fees"]["origination_financed"] = "350"
        self.assertTrue(has(lines(tiny), "origination cap 350.00 = greater of 350.00 and 1.5% of 5100.00"))
        self.assertFalse(has(lines(tiny), "fee-caps error"))
        tiny["fees"]["origination_financed"] = "350.01"
        self.assertTrue(has(lines(tiny), "x fee-caps error: origination_financed 350.01 is over the cap 350.00"))
        cases = [("50000", 1000), ("50001", 1200), ("85000", 1200), ("85001", 1400), ("140000", 1400), ("250000", 2000)]
        for repairs, cap in cases:
            self.assertEqual(writeup_cap(build(with_costs(o, [("repair", repairs)])))[0], cap, repairs)
        self.assertEqual(writeup_cap(build(with_costs(o, [("repair", "140001")])))[0], Fraction(140001, 100))
        two = edit(with_costs(o, [("repair", "50000")]), property={"units": 2})
        self.assertEqual(writeup_cap(build(two))[0], 1025)
        over = with_costs(o, [("repair", "50000"), ("consultant_writeup", "1000.01")])
        self.assertTrue(has(lines(over), "x fee-caps error: consultant_writeup total 1000.01 is over 1000.00 (repairs up to 50000, 1 units)"))
        for kind, cap in (("draw_inspection", 375), ("change_order", 120), ("reinspection", 225), ("consultant_feasibility", 375)):
            fine = with_costs(o, [("repair", "50000"), (kind, str(cap))])
            fine["fees"]["origination_financed"] = "0"
            self.assertFalse(has(lines(fine), "x fee-caps error"), kind)
            self.assertTrue(has(lines(with_costs(o, [("repair", "50000"), (kind, str(cap + 1))])), "x fee-caps error: %s item 1 is over the %d.00 cap of %d" % (kind, cap + 1, cap)), kind)
        points = edit(o, fees={"discount_points_pct": "1.00", "discount_points_financed": "1025.65"})
        self.assertFalse(has(lines(points), "fee-caps error"))
        self.assertTrue(has(lines(edit(points, fees={"discount_points_financed": "1025.66"})), "x fee-caps error: discount_points_financed 1025.66 is over the cap 1025.65"))
        self.assertTrue(has(lines(edit(o, fees={"discount_points_financed": "10"})), "x fee-caps error: discount_points_financed 10.00 needs discount_points_pct"))
        ltd = sample("bad_limited.json")
        ltd["costs"] += [{"label": "Plans", "amount": "500", "kind": "architect_engineer"}, {"label": "Study", "amount": "300", "kind": "consultant_feasibility"}]
        ltd["payment_reserve"] = {"monthly_payment": "1000", "months": 1, "units_unoccupied": 1, "rehab_period_months": 10}
        out = lines(ltd)
        self.assertTrue(has(out, "x fee-caps error: architect_engineer Plans is not financeable in the limited program"))
        self.assertTrue(has(out, "x fee-caps error: consultant_feasibility Study is not financeable in the limited program"))
        self.assertTrue(has(out, "x fee-caps error: a mortgage payment reserve is not financeable in the limited program"))

    def test_limits(self) -> None:
        o = clean()
        self.assertTrue(has(lines(with_costs(o, [("repair", "4999.99")])), "x program-limits error: repair costs 4999.99 are below the standard minimum 5000"))
        self.assertFalse(has(lines(with_costs(o, [("repair", "5000")])), "program-limits error"))
        ltd = sample("bad_limited.json")
        ltd["stated"].pop("limited_total")
        self.assertTrue(has(lines(ltd), "limited total on costs: 71050.00"))
        self.assertTrue(has(lines(ltd), "limited total on costs_and_contingency (declared): 77850.00"))
        self.assertTrue(has(lines(ltd), "x program-limits error: limited total 77850.00 is over the 75000 cap"))
        costs_only = dict(ltd, limited_basis="costs")
        self.assertFalse(has(lines(costs_only), "x program-limits error: limited total"))
        edge = with_costs(costs_only, [("repair", "75000")])
        edge["contingency"]["amount"] = "0"
        self.assertFalse(has(lines(edge), "x program-limits error: limited total"))
        edge["costs"][0]["amount"] = "75000.01"
        self.assertTrue(has(lines(edge), "x program-limits error: limited total 75000.01 is over the 75000 cap"))
        both = dict(ltd, limited_basis="costs_contingency_and_fees")
        self.assertTrue(has(lines(both), "limited total on costs_contingency_and_fees (declared): 79050.00"))
        wrong = edit(ltd, stated={"limited_total": "71050"})
        self.assertTrue(has(lines(wrong), "x program-limits error: limited_total: expected 77850.00, stated 71050.00"))
        self.assertTrue(has(lines(ltd), "x program-limits error: rehabilitation period 10 months is over 9 for the limited program"))
        self.assertFalse(has(lines(dict(ltd, rehab_period_months=9)), "rehabilitation period 9 months is over"))
        self.assertTrue(has(lines(o), "payment reserve 5850.00 = 1950.00 x 3 months x 1 of 1 units unoccupied"))
        months13 = edit(o, payment_reserve={"months": 13, "rehab_period_months": 13})
        self.assertTrue(has(lines(months13), "x program-limits error: payment reserve of 13 months is over 12"))
        self.assertTrue(has(lines(months13), "x program-limits error: rehabilitation period 13 months is over 12 for the standard program"))
        short = edit(o, payment_reserve={"months": 7, "rehab_period_months": 6})
        self.assertTrue(has(lines(short), "x program-limits error: payment reserve of 7 months is over the rehabilitation period of 6 months"))
        multi = edit(o, property={"units": 2})
        multi["payment_reserve"]["units_unoccupied"] = 1
        self.assertTrue(has(lines(multi), "payment reserve 2925.00 = 1950.00 x 3 months x 1 of 2 units unoccupied"))
        with self.assertRaises(InputError):
            build(edit(o, payment_reserve={"units_unoccupied": 2}))
        with self.assertRaises(InputError):
            build(dict(o, rehab_period_months=7))
        self.assertTrue(has(lines(edit(o, stated={"verdict": False})), "x verdict error: verdict: expected true, stated false"))

    def test_cli(self) -> None:
        code, out, err = run_cli([path("clean_standard.json")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 1, errors: 0, warnings: 0" + chr(10)))
        self.assertTrue(all(32 <= ord(ch) < 127 or ch == chr(10) for ch in out))
        code, out, err = run_cli([path("bad_limited.json")])
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.endswith("files: 1, errors: 6, warnings: 0" + chr(10)))
        code, out, err = run_cli([path("clean_standard.json"), path("bad_limited.json")])
        self.assertTrue(out.endswith("files: 2, errors: 6, warnings: 0" + chr(10)))
        code, out, err = run_cli([path("float.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: %s: a float literal is not allowed; use a decimal string" % path("float.json") + chr(10))
        for args in ([], [""], ["--bogus"]):
            code, out, err = run_cli(args)
            self.assertEqual((code, out, err), (2, "", "error: expected one or more worksheet files" + chr(10)))
        self.assertEqual(run_cli([path("missing.json")])[0], 2)
        for bad in (dict(clean(), extra=1), dict(clean(), program="big"), edit(clean(), values={"existing_debt": ["1"]}), refinance_without_debt()):
            with self.assertRaises(InputError):
                build(bad)


def refinance_without_debt() -> Dict[str, Any]:
    r = refinance()
    del r["values"]["existing_debt"]
    return r


if __name__ == "__main__":
    unittest.main()
