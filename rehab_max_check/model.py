import json
import string
from fractions import Fraction
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

MAX_BYTES = 1000000
PROGRAMS = ("standard", "limited")
PURPOSES = ("purchase", "refinance")
OCCUPANCIES = ("primary", "secondary")
BASE_MODES = ("repairs_only", "costs_and_fees")
LIMITED_BASES = ("costs", "costs_and_contingency", "costs_contingency_and_fees")
KINDS = ("repair", "architect_engineer", "consultant_writeup", "consultant_feasibility", "draw_inspection", "change_order", "reinspection", "title_update", "permit", "eem_or_solar")
ID_CHARS = string.ascii_letters + string.digits + "_-. "
DIGITS = string.digits


class InputError(Exception):
    pass


class Finding(NamedTuple):
    check: str
    severity: str
    message: str

    def line(self, name: str) -> str:
        return "%s %s %s: %s" % (name, self.check, self.severity, self.message)


class Cost(NamedTuple):
    label: str
    amount: Fraction
    kind: str


class Reserve(NamedTuple):
    monthly: Fraction
    months: int
    unoccupied: int
    period: int


class Stated(NamedTuple):
    adjusted: Fraction
    maximum: Fraction
    limited_total: Optional[Fraction]
    verdict: bool


class Sheet(NamedTuple):
    program: str
    purpose: str
    units: int
    condo: bool
    age: int
    termite: bool
    utilities: bool
    price: Fraction
    inducements: Fraction
    as_is: Optional[Fraction]
    aiv: Fraction
    debts: List[Fraction]
    acquired_months: Optional[int]
    score: int
    occupancy: str
    costs: List[Cost]
    contingency: Fraction
    base_mode: str
    reserve: Optional[Reserve]
    origination: Fraction
    points_bps: Optional[int]
    points_financed: Fraction
    nationwide: Fraction
    limited_basis: str
    period: Optional[int]
    stated: Stated


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; use a decimal string")


def _no_const(text: str) -> Any:
    raise InputError("invalid JSON constant " + text)


def parse_bytes(data: bytes) -> Any:
    if len(data) > MAX_BYTES:
        raise InputError("file is larger than 1000000 bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")
    try:
        return json.loads(text, parse_float=_no_float, parse_constant=_no_const)
    except ValueError:
        raise InputError("invalid JSON")
    except RecursionError:
        raise InputError("invalid JSON")


def keys(obj: Any, names: List[str], where: str, optional: Optional[List[str]] = None) -> Dict[str, Any]:
    if not isinstance(obj, dict):
        raise InputError(where + " must be an object")
    allowed = set(names) | set(optional or [])
    for k in obj:
        if k not in allowed:
            raise InputError(where + ": unknown key " + str(k))
    for k in names:
        if k not in obj:
            raise InputError(where + ": missing key " + k)
    return obj


def decimal(v: Any, where: str, whole_max: int, places: int) -> Tuple[int, str]:
    if not isinstance(v, str) or not v:
        raise InputError(where + " must be a decimal string")
    whole, dot, frac = v.partition(".")
    if not 1 <= len(whole) <= whole_max or not all(c in DIGITS for c in whole) or (dot and not 1 <= len(frac) <= places) or not all(c in DIGITS for c in frac):
        raise InputError("%s must be a decimal string with at most %d decimals" % (where, places))
    return int(whole), frac


def money(v: Any, where: str) -> Fraction:
    decimal(v, where, 12, 2)
    return Fraction(v)


def bps(v: Any, where: str) -> int:
    """A percentage written as a decimal string with at most 2 decimals, as whole basis points."""
    whole, frac = decimal(v, where, 3, 2)
    return whole * 100 + int((frac + "00")[:2])


def count(v: Any, where: str, low: int, high: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not low <= v <= high:
        raise InputError("%s must be a whole number from %d to %d" % (where, low, high))
    return v


def flag(v: Any, where: str) -> bool:
    if not isinstance(v, bool):
        raise InputError(where + " must be true or false")
    return v


def choice(v: Any, options: Tuple[str, ...], where: str) -> str:
    if not isinstance(v, str) or v not in options:
        raise InputError(where + " must be one of " + ", ".join(options))
    return v


def load_costs(raw: Any) -> List[Cost]:
    if not isinstance(raw, list) or len(raw) > 100:
        raise InputError("costs must be a list of at most 100 items")
    out = []
    for i, c in enumerate(raw):
        w = "costs[%d]" % i
        d = keys(c, ["label", "amount", "kind"], w)
        if not isinstance(d["label"], str) or not 1 <= len(d["label"]) <= 40 or not all(ch in ID_CHARS for ch in d["label"]):
            raise InputError(w + ".label must be 1 to 40 letters, digits, spaces, dots, dashes or underscores")
        out.append(Cost(d["label"], money(d["amount"], w + ".amount"), choice(d["kind"], KINDS, w + ".kind")))
    return out


def load_sheet(data: bytes) -> Sheet:
    r = keys(parse_bytes(data), ["program", "purpose", "property", "values", "borrower", "costs", "contingency", "fees", "nationwide_limit", "stated"],
             "worksheet", ["payment_reserve", "limited_basis", "rehab_period_months"])
    program, purpose = choice(r["program"], PROGRAMS, "program"), choice(r["purpose"], PURPOSES, "purpose")
    p = keys(r["property"], ["units", "condo", "actual_age_years", "termite_damage", "utilities_operable"], "property")
    v = keys(r["values"], ["after_improved_value"], "values", ["purchase_price", "inducements", "as_is_appraisal", "existing_debt", "acquired_months_before_case"])
    if purpose == "purchase" and ("purchase_price" not in v or "existing_debt" in v or "acquired_months_before_case" in v):
        raise InputError("values: a purchase needs purchase_price and takes no existing_debt or acquired_months_before_case")
    if purpose == "refinance" and ("existing_debt" not in v or "purchase_price" in v or "inducements" in v):
        raise InputError("values: a refinance needs existing_debt and takes no purchase_price or inducements")
    debts: List[Fraction] = []
    if "existing_debt" in v:
        if not isinstance(v["existing_debt"], list) or not 1 <= len(v["existing_debt"]) <= 20:
            raise InputError("values.existing_debt must be a list of 1 to 20 amounts")
        debts = [money(x, "values.existing_debt[%d]" % i) for i, x in enumerate(v["existing_debt"])]
    b = keys(r["borrower"], ["min_decision_credit_score", "occupancy"], "borrower")
    c = keys(r["contingency"], ["amount", "base_mode"], "contingency")
    f = keys(r["fees"], ["origination_financed"], "fees", ["discount_points_pct", "discount_points_financed"])
    units = count(p["units"], "property.units", 1, 4)
    reserve: Optional[Reserve] = None
    if "payment_reserve" in r:
        q = keys(r["payment_reserve"], ["monthly_payment", "months", "units_unoccupied", "rehab_period_months"], "payment_reserve")
        reserve = Reserve(money(q["monthly_payment"], "payment_reserve.monthly_payment"), count(q["months"], "payment_reserve.months", 0, 60),
                          count(q["units_unoccupied"], "payment_reserve.units_unoccupied", 0, units), count(q["rehab_period_months"], "payment_reserve.rehab_period_months", 1, 60))
    period = count(r["rehab_period_months"], "rehab_period_months", 1, 60) if "rehab_period_months" in r else None
    if reserve is not None and period is not None and period != reserve.period:
        raise InputError("rehab_period_months disagrees with payment_reserve.rehab_period_months")
    s = keys(r["stated"], ["adjusted_as_is", "max_mortgage", "verdict"], "stated", ["limited_total"])
    if "limited_total" in s and program != "limited":
        raise InputError("stated.limited_total is only for the limited program")
    stated = Stated(money(s["adjusted_as_is"], "stated.adjusted_as_is"), money(s["max_mortgage"], "stated.max_mortgage"),
                    money(s["limited_total"], "stated.limited_total") if "limited_total" in s else None, flag(s["verdict"], "stated.verdict"))
    return Sheet(program, purpose, units, flag(p["condo"], "property.condo"), count(p["actual_age_years"], "property.actual_age_years", 0, 300),
                 flag(p["termite_damage"], "property.termite_damage"), flag(p["utilities_operable"], "property.utilities_operable"),
                 money(v["purchase_price"], "values.purchase_price") if "purchase_price" in v else Fraction(0), money(v.get("inducements", "0"), "values.inducements"),
                 money(v["as_is_appraisal"], "values.as_is_appraisal") if "as_is_appraisal" in v else None, money(v["after_improved_value"], "values.after_improved_value"), debts,
                 count(v["acquired_months_before_case"], "values.acquired_months_before_case", 0, 1200) if "acquired_months_before_case" in v else None,
                 count(b["min_decision_credit_score"], "borrower.min_decision_credit_score", 300, 850), choice(b["occupancy"], OCCUPANCIES, "borrower.occupancy"),
                 load_costs(r["costs"]), money(c["amount"], "contingency.amount"), choice(c["base_mode"], BASE_MODES, "contingency.base_mode"), reserve,
                 money(f["origination_financed"], "fees.origination_financed"), bps(f["discount_points_pct"], "fees.discount_points_pct") if "discount_points_pct" in f else None,
                 money(f.get("discount_points_financed", "0"), "fees.discount_points_financed"), money(r["nationwide_limit"], "nationwide_limit"),
                 choice(r.get("limited_basis", LIMITED_BASES[1]), LIMITED_BASES, "limited_basis"), period, stated)
