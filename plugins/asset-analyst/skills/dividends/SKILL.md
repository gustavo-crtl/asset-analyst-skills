---
description: Dividend history and income math for one asset (B3 stock, FII, ETF, BDR or US stock) from real data, including 12-month yield, growth, regularity, the "magic number" and how many shares and how much capital a target monthly income needs. Use when the user asks about dividends, proventos, rendimentos, dividend yield, passive income, the magic number or "how much do I need to earn R$ X per month".
argument-hint: <ticker> [shares] [target monthly income]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Dividends and income of one asset

Request: `$ARGUMENTS`. Find the ticker, and optionally the number of shares the
user holds and a target monthly income. If there is no ticker, ask and stop.

Follow `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md`. No buy or sell
language, and never present past dividends as a promise of future income.

## 1. Get the data

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" dividends <TICKER> [--shares N] [--income AMOUNT]
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection or `echo`: the plugin allows only this plain command. On Windows, use `python` instead of `python3` from the first try: there
`python3` is usually a Microsoft Store shortcut that only prints "Python was
not found". On other systems, if `python3` does not exist, run the same
command with `python`. Errors come back as JSON with an `error` key.

`--income` is in the asset's currency
(R$ for B3 assets). Exit code 2: unknown ticker; exit code 3: a source failed.

The JSON has `summary` (yield_12m, total_12m, months_paid_12m, growth_12m,
variation_coefficient, monthly_payment_estimate and its basis, magic_number),
`by_month` (24 months), `income_checks`, `for_shares` and `income_target` when
requested, and `fii_yield_on_nav_12m` for FIIs. For B3 stocks and FIIs,
`summary.b3` has the official B3 list: `by_type_12m` (dividend, jcp, income),
`jcp_share_12m`, `announced` (approved, not yet paid), `amortization_12m` and
`matches_yahoo`. `summary.added_from_b3` lists payments that Yahoo was missing
and were taken from the B3 list; they are already in every figure and in
`by_month`.

## 2. Answer

1. One line: asset, price and date.
2. A table of the last 12 months of payments (month, amount per share), then
   the 12-month total, the yield on the current price and the growth against
   the 12 months before.
3. Regularity: months with payments and stability, with the status of each
   income check. For FIIs, compare the yield with the CDI rule in the check.
4. **Magic number** (when present): the number of shares whose monthly income
   buys one new share every month. Say which payment it uses (`monthly_payment_basis`).
5. When `summary.b3` exists: the split between dividends and JCP (amounts are
   gross; say that income tax is withheld on JCP, without stating a rate), and
   the announced payments with record date (data com) and payment date. If
   `added_from_b3` is not empty, say in one line that those payments came from
   the official B3 list because Yahoo did not have them. If `matches_yahoo` is
   false, mention the gap shown in the warnings.
6. With `--shares`: the income of the 12 months and the monthly average for
   that position.
7. With `--income`: shares and capital needed for that monthly income at the
   payment used, and the basis. Explain that for irregular payers the 12-month
   average is used because single payments mislead.
8. One line reminding that income changes with results, rates and inflation, and
   that Brazilian tax rules differ by asset type (see
   `${CLAUDE_PLUGIN_ROOT}/references/tax-notes-br.md`; confirm on the web before
   stating a rate).

End with the sources, their dates and the disclaimer.
