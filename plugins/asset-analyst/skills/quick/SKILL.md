---
description: One-screen snapshot of an asset (B3 stock, FII, ETF, BDR, US stock or crypto) with price, returns, key ratios and points of attention, from real market data and without web search. Use when the user wants a quick look, a summary or "how is X doing" for a ticker.
argument-hint: <ticker>
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Quick snapshot of one asset

Ticker requested: `$ARGUMENTS`. If it is empty, ask which ticker and stop.

Follow `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md`. No buy or sell language.

## 1. Get the data

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" analyze <TICKER>
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection or `echo`: the plugin allows only this plain command. On Windows, use `python` instead of `python3` from the first try: there
`python3` is usually a Microsoft Store shortcut that only prints "Python was
not found". On other systems, if `python3` does not exist, run the same
command with `python`. Errors come back as JSON with an `error` key.

Exit code 2 means unknown ticker and
exit code 3 means a source failed: explain the problem in one sentence and stop.
See `${CLAUDE_PLUGIN_ROOT}/references/checks-guide.md` if a field is unclear.

## 2. Answer on one screen (at most 180 words)

```text
<TICKER> · <name> · <type>
<price> <currency> (<price_date>) · 1m <x%> · 12m <y%> · YTD <z%>
12m with dividends <w%>                      (only when the asset paid dividends)
<technical.sparkline_12m> (last 12 months, low to high)
```

The first line of returns is the price change (`return_*`). The "with
dividends" figure is `technical.total_return_12m` (dividends reinvested);
show it only when `dividends.total_12m` is above zero, and label both so the
reader can tell them apart. Skip the sparkline line when it is null.

Then a table with the 5 or 6 most telling metrics for the type:

| Type | Metrics |
|------|---------|
| br_stock, us_stock, intl_stock, bdr | P/L, P/VP, ROE, net debt/EBITDA, dividend yield 12m, volatility |
| fii | P/VP (official NAV), dividend yield 12m vs CDI rule, months paid, kind (paper/brick…; add `profile.kind_note` in one line when set), holders, volatility |
| br_etf, us_etf | expense ratio, assets, dividend yield 12m, liquidity, volatility, 12m return |
| crypto | market cap rank, distance from all-time high, volatility, distance from 52-week high |

Each row: value and status (good / neutral / attention, in the user's language).

Close with up to three points of attention, one line each. Use **only** checks
whose status is `attention`; if there are none, say so in one line. Data lags
and generic risks of the asset type are not points of attention. Then the
disclaimer in one line.

Do not search the web and do not save files. Suggest
`/asset-analyst:analyze <TICKER>` for the full report with recent context.
