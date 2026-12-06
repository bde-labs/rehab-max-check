"""203(k) rules. Sources: HUD Handbook 4000.1 Update 18 II.A.8.a and II.A.9.c; Mortgagee Letter 2024-13. All ratios are exact fractions; rates are whole basis points."""
from fractions import Fraction
from typing import List, NamedTuple, Optional, Tuple

from .model import Sheet

LIMITED_CAP = 75000
MIN_REPAIRS = 5000
MAX_RESERVE_MONTHS = 12
MAX_PERIOD = {"standard": 12, "limited": 9}
ORIGINATION_FLOOR = 350
ORIGINATION_BPS = 150
ITEM_CAPS = {"draw_inspection": 375, "change_order": 120, "reinspection": 225, "consultant_feasibility": 375}
MAX_CONTINGENCY_BPS = 2000


def total(xs: List[Fraction]) -> Fraction:
    return sum(xs, Fraction(0))


def cents(x: Fraction) -> Fraction:
    return Fraction((x * 100 + Fraction(1, 2)).__floor__(), 100)


def fmt(x: Fraction) -> str:
    c = cents(x) * 100
    return "%d.%02d" % (c.numerator // 100, c.numerator % 100)


def pct(b: int) -> str:
    return "%d.%02d%%" % (b // 100, b % 100)


def of_kind(w: Sheet, *kinds: str) -> Fraction:
    return total([c.amount for c in w.costs if c.kind in kinds])


def repairs(w: Sheet) -> Fraction:
    return of_kind(w, "repair")


def eem(w: Sheet) -> Fraction:
    return of_kind(w, "eem_or_solar")


def financeable(w: Sheet) -> Fraction:
    return total([c.amount for c in w.costs if c.kind != "eem_or_solar"])


def reserve_amount(w: Sheet) -> Fraction:
    r = w.reserve
    return Fraction(0) if r is None or w.program == "limited" else r.monthly * r.months * r.unoccupied / w.units


def contingency_base(w: Sheet, mode: str) -> Fraction:
    return repairs(w) if mode == "repairs_only" else financeable(w)


def adjusted_as_is(w: Sheet) -> Tuple[Fraction, str]:
    if w.purpose == "purchase":
        net = w.price - w.inducements
        if w.as_is is None or net <= w.as_is:
            return net, "price less inducements %s (no lower as-is appraisal)" % fmt(net)
        return w.as_is, "as-is appraisal %s, lower than price less inducements %s" % (fmt(w.as_is), fmt(net))
    if w.as_is is not None:
        return w.as_is, "as-is appraisal %s" % fmt(w.as_is)
    debt = total(w.debts)
    return debt, "existing debt %s (no as-is appraisal)" % fmt(debt)


def ltv_bps(w: Sheet) -> int:
    if w.score < 500:
        return 0
    if w.purpose == "purchase":
        return 9650 if w.score >= 580 else 9000
    if w.occupancy == "secondary":
        return 8500
    return 9775 if w.score >= 580 else 9000


def ai_percent(w: Sheet) -> int:
    return 100 if w.condo else 110


class Cap(NamedTuple):
    maximum: int
    notes: List[str]


def maximum(w: Sheet, cont: Fraction, orig: Fraction, points: Fraction) -> Cap:
    aaiv, _ = adjusted_as_is(w)
    items = financeable(w) + orig + points + cont + reserve_amount(w)
    ai = w.aiv * ai_percent(w) / 100
    ltv = ltv_bps(w)
    lesser = min(aaiv + items, ai)
    core = lesser * ltv / 10000
    notes = ["base %s against %d%% of the after improved value %s, LTV %s" % (fmt(aaiv + items), ai_percent(w), fmt(ai), pct(ltv))]
    if w.purpose == "refinance":
        debt_leg = total(w.debts) + items
        notes.append("refinance: existing debt plus items %s against LTV leg %s" % (fmt(debt_leg), fmt(core)))
        core = min(core, debt_leg)
    energy = eem(w)
    top = core
    if energy > 0:
        top = min(core + energy, ai)
        notes.append("energy items %s added back, base loan at most %s" % (fmt(energy), fmt(ai)))
    final = min(top, w.nationwide)
    if w.nationwide < top:
        notes.append("the nationwide limit %s binds" % fmt(w.nationwide))
    return Cap(final.__floor__(), notes)


def contingency_bounds(w: Sheet) -> Tuple[int, str]:
    """Minimum contingency in basis points and the reason."""
    if w.program == "limited":
        return 0, "limited program: optional"
    if w.age >= 30:
        return (1000, "age %d years: required" % w.age) if w.utilities else (1500, "age %d years, utilities not operable: required" % w.age)
    return (1000, "age %d years with termite damage: required" % w.age) if w.termite else (0, "age %d years, no termite damage: optional" % w.age)


def origination_cap(w: Sheet, cont: Fraction) -> Tuple[Fraction, Fraction]:
    base = financeable(w) + cont + reserve_amount(w)
    return cents(max(Fraction(ORIGINATION_FLOOR), base * ORIGINATION_BPS / 10000)), base


def writeup_cap(w: Sheet) -> Tuple[Fraction, str]:
    r = repairs(w)
    extra = 25 * (w.units - 1)
    if r <= 50000:
        return Fraction(1000 + extra), "repairs up to 50000"
    if r <= 85000:
        return Fraction(1200 + extra), "repairs 50001 to 85000"
    if r <= 140000:
        return Fraction(1400 + extra), "repairs 85001 to 140000"
    return min(r / 100, Fraction(2000)) + extra, "repairs over 140000, the lower of 1% and 2000"


def limited_totals(w: Sheet) -> List[Tuple[str, Fraction]]:
    costs = financeable(w)
    return [("costs", costs), ("costs_and_contingency", costs + w.contingency), ("costs_contingency_and_fees", costs + w.contingency + w.origination + w.points_financed)]
