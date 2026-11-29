---
description: Side-by-side comparison of 2 to 6 assets (B3 stocks, FIIs, ETFs, BDRs, US stocks or crypto) with real market data, showing each criterion with its status. Use when the user asks to compare tickers, such as "HGLG11 vs KNRI11" or "PETR4, VALE3 and PRIO3".
argument-hint: <ticker> <ticker> [more tickers]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Compare assets side by side

Tickers requested: `$ARGUMENTS`. Comparing needs at least two; if fewer were
given, ask for the others and stop.

Follow `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md`. No buy or sell
language, and **never name a winner**: say where each asset is stronger and
what kind of investor each trait suits.

## 1. Get the data

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" compare <TICKER1> <TICKER2> ...
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection or `echo`: the plugin allows only this plain command. On Windows, use `python` instead of `python3` from the first try: there
`python3` is usually a Microsoft Store shortcut that only prints "Python was
not found". On other systems, if `python3` does not exist, run the same
command with `python`. Errors come back as JSON with an `error` key.

The JSON has `assets` (one analysis
each, as in `checks-guide.md`), `asset_types`, `same_type` and `errors`
(tickers that failed). Mention every error. At most 6 tickers are compared.

## 2. Build the comparison

- **Same type** (`same_type` true): one table with a row per criterion and a
  column per ticker. Each cell: value and status. Use every criterion present
  in the checks of the assets, in category order (valuation, profitability,
  debt, growth, income, liquidity, size, costs, price risk, trend).
- **Different types**: warn that the assets are not directly comparable, then
  compare only what they share: returns (1m, 12m, YTD), volatility, largest
  fall in two years, dividend yield 12m and liquidity. Add one line per asset
  with what is specific to its type.
- Add a row with the 0-10 score of each category from `scores`.

## 3. Comment

Below the table, 3 to 6 bullet points on the meaningful differences, with
numbers ("HGLG11 trades at 0.89 of NAV and KNRI11 at 0.95"). Point out
differences that come from the asset type or sector rather than quality.

Close with the date of the data, the sources and the disclaimer. Do not save
files unless the user asks.
