# rehab-max-check

Recompute the maximum mortgage, contingency and fee caps on a made-up FHA 203(k) renovation worksheet and flag every wrong figure.

[![Checks](https://github.com/bde-labs/rehab-max-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/rehab-max-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing
uvx --from git+https://github.com/bde-labs/rehab-max-check rehab-max-check worksheet.json

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/rehab-max-check
rehab-max-check worksheet.json

# Or clone the repository and run the module on the bundled synthetic samples
git clone https://github.com/bde-labs/rehab-max-check.git && cd rehab-max-check
python3 -B -m rehab_max_check samples/bad_limited.json
python3 -B -m rehab_max_check samples/clean_standard.json
bash check
```

Output of `python3 -B -m rehab_max_check samples/bad_limited.json` (exit code 1):

```text
samples/bad_limited.json as-is-and-cap info: adjusted as-is value 275000.00: as-is appraisal 275000.00, lower than price less inducements 280000.00
samples/bad_limited.json as-is-and-cap info: base 354050.00 against 110% of the after improved value 396000.00, LTV 96.50%
samples/bad_limited.json as-is-and-cap info: maximum mortgage 341658 (rounded down to the dollar)
samples/bad_limited.json as-is-and-cap error: max_mortgage: expected 341658, stated 999999.00
samples/bad_limited.json contingency info: limited program: optional; minimum 0.00%, maximum 20.00% of the repairs_only base 68000.00
samples/bad_limited.json contingency info: reading repairs_only (declared): contingency 6800.00, origination at its cap 1167.75, maximum mortgage 341627
samples/bad_limited.json contingency info: reading costs_and_fees: contingency 7105.00, origination at its cap 1172.33, maximum mortgage 341925
samples/bad_limited.json fee-caps info: origination cap 1167.75 = greater of 350.00 and 1.5% of 77850.00 (costs 71050.00, contingency 6800.00, payment reserve 0.00)
samples/bad_limited.json fee-caps error: origination_financed 1200.00 is over the cap 1167.75
samples/bad_limited.json fee-caps info: consultant_writeup total 1200.00 within 1200.00 (repairs 50001 to 85000, 1 units)
samples/bad_limited.json program-limits info: limited total on costs: 71050.00
samples/bad_limited.json program-limits info: limited total on costs_and_contingency (declared): 77850.00
samples/bad_limited.json program-limits info: limited total on costs_contingency_and_fees: 79050.00
samples/bad_limited.json program-limits error: limited total 77850.00 is over the 75000 cap
samples/bad_limited.json program-limits error: limited_total: expected 77850.00, stated 71050.00
samples/bad_limited.json program-limits info: rehabilitation period 10 months, maximum 9
samples/bad_limited.json program-limits error: rehabilitation period 10 months is over 9 for the limited program
samples/bad_limited.json verdict info: limited 203(k) worksheet is not eligible
samples/bad_limited.json verdict error: verdict: expected false, stated true
files: 1, errors: 6, warnings: 0
```

An offline engineering checker and teaching aid for **made-up** FHA 203(k) renovation loan worksheets. It recomputes the Adjusted As-Is Value, the largest mortgage, the contingency range, the financed fee caps and the program limits with exact fractions, and flags a worksheet whose stated figures are wrong. It is not an FHA approval and not lending or legal advice, and it paraphrases the rules rather than quoting them. It pins HUD Handbook 4000.1 Update 18 and Mortgagee Letter 2024-13 (the Limited cap is 75,000 and the payment reserve is 12 months); the old static 2019 Handbook PDF still online carries the pre-November 2024 numbers (35,000 and 6 months) and is stale. It uses only the Python 3 standard library, reads no network and writes no files.

## Use

    python3 -B -m rehab_max_check WORKSHEET [WORKSHEET ...]
    bash check

Each file holds one worksheet (see `samples/clean_standard.json`). Money is a decimal string with at most 2 decimals, the discount point rate is a percentage string, counts are JSON whole numbers, and a float literal exits 2. Ratios are exact fractions; the maximum mortgage is rounded down to the dollar.

Output is one line per finding, `<file> <check-id> <severity>: <message>`, then `files: N, errors: X, warnings: W`. Exit 0 with no `error`, 1 with at least one `error`, 2 for bad input or usage.

## Checks

- `as-is-and-cap`: the purchase Adjusted As-Is Value is the lesser of price less inducements and the as-is appraisal. The maximum is the LTV (96.5% at a score of 580 or more, 90% from 500 to 579; refinance 97.75%, 90% and 85% for a secondary residence) times the lesser of the base (value, repair costs and fees, financed fees, contingency, payment reserve) and 110% of the after improved value (100% for a condominium), at most the declared nationwide limit. A refinance also takes the lesser of existing debt plus the same items. Energy items are left out of the base and added back, at most 110% of the after improved value.
- `contingency`: the minimum is 15% for a home 30 or more years old with utilities not operable, 10% for 30 or more years, 10% under 30 years with termite damage, otherwise none; the maximum is 20%; the limited program has no minimum. The Handbook does not say whether fees are in the base, so the worksheet declares `base_mode` (`repairs_only` or `costs_and_fees`), the declared mode is enforced, and the maximum mortgage under both readings is printed. On the clean sample it differs by 602 dollars.
- `fee-caps`: the financed origination fee is at most the greater of 350 and 1.5% of costs plus contingency plus payment reserve (rounded half up to the cent); discount points are the stated rate times the same base; the consultant work write-up has four repair tiers plus 25 per extra unit; draw inspection, change order, reinspection and feasibility study have per-item caps. The limited program allows no architect fee, no feasibility study and no payment reserve.
- `program-limits`: standard needs 5,000 of repairs; limited total rehabilitation costs are at most 75,000 on a declared basis (`limited_basis`, default costs plus contingency); the payment reserve is at most 12 months and at most the rehabilitation period, scaled by the unoccupied share of the units; the rehabilitation period is at most 12 months (standard) or 9 months (limited).
- `verdict`: the stated verdict is compared with the result of the four checks.

Open facts the Handbook leaves, and the choices made here: the contingency base, the limited cap basis, cent rounding of the fee cap, and the payment reserve (taken as a declared monthly payment, not iterated).

## Contributing

Bug reports and rule corrections are welcome. Open an issue at https://github.com/bde-labs/rehab-max-check/issues, or start a
thread at https://github.com/bde-labs/rehab-max-check/discussions. Run `bash check` before you send a change; it must exit 0.
