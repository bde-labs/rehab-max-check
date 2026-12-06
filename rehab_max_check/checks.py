from fractions import Fraction
from typing import List

from .model import BASE_MODES, Finding, Sheet
from .rules import (ITEM_CAPS, LIMITED_CAP, MAX_CONTINGENCY_BPS, MAX_PERIOD, MAX_RESERVE_MONTHS, MIN_REPAIRS, adjusted_as_is, contingency_base, contingency_bounds, financeable,
                    fmt, limited_totals, maximum, origination_cap, pct, repairs, reserve_amount, writeup_cap)

AC, CT, FC, PL, VD = "as-is-and-cap", "contingency", "fee-caps", "program-limits", "verdict"


class Sink:
    def __init__(self) -> None:
        self.out: List[Finding] = []
        self.violations = 0

    def info(self, check: str, text: str) -> None:
        self.out.append(Finding(check, "info", text))

    def bad(self, check: str, text: str) -> None:
        self.violations += 1
        self.out.append(Finding(check, "error", text))

    def mismatch(self, check: str, text: str) -> None:
        self.out.append(Finding(check, "error", text))


def word(b: bool) -> str:
    return "true" if b else "false"


def cap_check(w: Sheet, s: Sink) -> None:
    aaiv, why = adjusted_as_is(w)
    s.info(AC, "adjusted as-is value %s: %s" % (fmt(aaiv), why))
    cap = maximum(w, w.contingency, w.origination, w.points_financed)
    for note in cap.notes:
        s.info(AC, note)
    s.info(AC, "maximum mortgage %d (rounded down to the dollar)" % cap.maximum)
    items = financeable(w) + w.origination + w.points_financed + w.contingency + reserve_amount(w)
    if w.score < 500:
        s.bad(AC, "a minimum decision credit score below 500 is not eligible")
    if w.purpose == "refinance" and w.as_is is None:
        if w.acquired_months is not None and w.acquired_months < 12:
            s.bad(AC, "an as-is appraisal is required when the property was acquired %d months before the case number" % w.acquired_months)
        if sum(w.debts, Fraction(0)) + items > w.aiv:
            s.bad(AC, "an as-is appraisal is required when existing debt plus the rehabilitation items %s is above the after improved value %s" % (fmt(sum(w.debts, Fraction(0)) + items), fmt(w.aiv)))
    if w.stated.adjusted != aaiv:
        s.mismatch(AC, "adjusted_as_is: expected %s, stated %s" % (fmt(aaiv), fmt(w.stated.adjusted)))
    if w.stated.maximum != cap.maximum:
        s.mismatch(AC, "max_mortgage: expected %d, stated %s" % (cap.maximum, fmt(w.stated.maximum)))


def contingency_check(w: Sheet, s: Sink) -> None:
    base = contingency_base(w, w.base_mode)
    low, why = contingency_bounds(w)
    s.info(CT, "%s; minimum %s, maximum %s of the %s base %s" % (why, pct(low), pct(MAX_CONTINGENCY_BPS), w.base_mode, fmt(base)))
    if w.contingency * 10000 < low * base:
        s.bad(CT, "contingency %s is below the minimum %s of the base (%s)" % (fmt(w.contingency), pct(low), fmt(base * low / 10000)))
    if w.contingency * 10000 > MAX_CONTINGENCY_BPS * base:
        s.bad(CT, "contingency %s is above the maximum %s of the base (%s)" % (fmt(w.contingency), pct(MAX_CONTINGENCY_BPS), fmt(base * MAX_CONTINGENCY_BPS / 10000)))
    if base == 0:
        s.info(CT, "the declared base is zero, so no reading comparison is shown")
        return
    ratio = w.contingency / base
    for mode in BASE_MODES:
        other = ratio * contingency_base(w, mode)
        orig = origination_cap(w, other)[0]
        top = maximum(w, other, orig, w.points_financed).maximum
        s.info(CT, "reading %s%s: contingency %s, origination at its cap %s, maximum mortgage %d" % (mode, " (declared)" if mode == w.base_mode else "", fmt(other), fmt(orig), top))


def fee_check(w: Sheet, s: Sink) -> None:
    cap, base = origination_cap(w, w.contingency)
    s.info(FC, "origination cap %s = greater of 350.00 and 1.5%% of %s (costs %s, contingency %s, payment reserve %s)" % (fmt(cap), fmt(base), fmt(financeable(w)), fmt(w.contingency), fmt(reserve_amount(w))))
    if w.origination > cap:
        s.bad(FC, "origination_financed %s is over the cap %s" % (fmt(w.origination), fmt(cap)))
    if w.points_bps is None:
        if w.points_financed > 0:
            s.bad(FC, "discount_points_financed %s needs discount_points_pct" % fmt(w.points_financed))
    else:
        top = base * w.points_bps / 10000
        s.info(FC, "discount points cap %s = %s of %s" % (fmt(top), pct(w.points_bps), fmt(base)))
        if w.points_financed > top:
            s.bad(FC, "discount_points_financed %s is over the cap %s" % (fmt(w.points_financed), fmt(top)))
    write = sum((c.amount for c in w.costs if c.kind == "consultant_writeup"), Fraction(0))
    wcap, tier = writeup_cap(w)
    if write > wcap:
        s.bad(FC, "consultant_writeup total %s is over %s (%s, %d units)" % (fmt(write), fmt(wcap), tier, w.units))
    elif write > 0:
        s.info(FC, "consultant_writeup total %s within %s (%s, %d units)" % (fmt(write), fmt(wcap), tier, w.units))
    for c in w.costs:
        if c.kind in ITEM_CAPS and c.amount > ITEM_CAPS[c.kind]:
            s.bad(FC, "%s %s is over the %s cap of %d" % (c.kind, c.label, fmt(c.amount), ITEM_CAPS[c.kind]))
        if w.program == "limited" and c.kind in ("architect_engineer", "consultant_feasibility"):
            s.bad(FC, "%s %s is not financeable in the limited program" % (c.kind, c.label))
    if w.program == "limited" and w.reserve is not None:
        s.bad(FC, "a mortgage payment reserve is not financeable in the limited program")


def limit_check(w: Sheet, s: Sink) -> None:
    rep = repairs(w)
    if w.program == "standard":
        s.info(PL, "repair costs %s, minimum %d" % (fmt(rep), MIN_REPAIRS))
        if rep < MIN_REPAIRS:
            s.bad(PL, "repair costs %s are below the standard minimum %d" % (fmt(rep), MIN_REPAIRS))
    else:
        mine = Fraction(0)
        for name, amount in limited_totals(w):
            tag = " (declared)" if name == w.limited_basis else ""
            s.info(PL, "limited total on %s%s: %s" % (name, tag, fmt(amount)))
            if name == w.limited_basis:
                mine = amount
        if mine > LIMITED_CAP:
            s.bad(PL, "limited total %s is over the %d cap" % (fmt(mine), LIMITED_CAP))
        if w.stated.limited_total is not None and w.stated.limited_total != mine:
            s.mismatch(PL, "limited_total: expected %s, stated %s" % (fmt(mine), fmt(w.stated.limited_total)))
    period = w.reserve.period if w.reserve is not None else w.period
    if w.reserve is not None and w.program == "standard":
        r = w.reserve
        s.info(PL, "payment reserve %s = %s x %d months x %d of %d units unoccupied" % (fmt(reserve_amount(w)), fmt(r.monthly), r.months, r.unoccupied, w.units))
        if r.months > MAX_RESERVE_MONTHS:
            s.bad(PL, "payment reserve of %d months is over %d" % (r.months, MAX_RESERVE_MONTHS))
        if r.months > r.period:
            s.bad(PL, "payment reserve of %d months is over the rehabilitation period of %d months" % (r.months, r.period))
    if period is not None:
        s.info(PL, "rehabilitation period %d months, maximum %d" % (period, MAX_PERIOD[w.program]))
        if period > MAX_PERIOD[w.program]:
            s.bad(PL, "rehabilitation period %d months is over %d for the %s program" % (period, MAX_PERIOD[w.program], w.program))


def evaluate(w: Sheet) -> List[Finding]:
    s = Sink()
    cap_check(w, s)
    contingency_check(w, s)
    fee_check(w, s)
    limit_check(w, s)
    verdict = s.violations == 0
    s.info(VD, "%s 203(k) worksheet is %s" % (w.program, "eligible" if verdict else "not eligible"))
    if w.stated.verdict != verdict:
        s.mismatch(VD, "verdict: expected %s, stated %s" % (word(verdict), word(w.stated.verdict)))
    return s.out
