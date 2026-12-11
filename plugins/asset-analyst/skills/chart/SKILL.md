---
description: Interactive price chart of an asset (B3 stock, FII, ETF, BDR, US or international stock, or crypto) saved as a local HTML file, with periods from 1 month to 5 years, the 200-day average, dividend marks, price or adjusted price with dividends, and an optional second asset in base 100. Use when the user asks for a chart, graph, price history, "cotação ajustada" or to compare how two tickers moved.
argument-hint: <ticker> [vs <ticker>]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Price chart as an HTML page

Request: `$ARGUMENTS`. If no ticker is given, ask which one and stop.

Follow `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md`. No buy or sell language.

## 1. Build the page

The first ticker is the main asset. A second ticker ("PETR4 vs VALE3",
"compare MXRF11 with HGLG11") goes in `--vs`. Use `--lang en` when the user
writes in English, `--lang pt` otherwise.

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" chart <TICKER> --lang pt --out asset-reports/<TICKER>-chart.html
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" chart <TICKER> --vs <OTHER> --lang pt --out asset-reports/<TICKER>-vs-<OTHER>-chart.html
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection or `echo`: the plugin allows only this plain command. On Windows, use `python` instead of `python3` from the first try: there
`python3` is usually a Microsoft Store shortcut that only prints "Python was
not found". On other systems, if `python3` does not exist, run the same
command with `python`.

The command writes the page and prints a JSON receipt. Errors come back as JSON
with an `error` key: exit code 2 means unknown ticker and exit code 3 means a
source failed. Explain the problem in one sentence and stop.

## 2. Answer (at most 120 words)

- The full path from `saved_to`, and that it opens in any browser with a double
  click, offline.
- A small table from `asset.returns` (and `vs.returns` when present) with the
  periods that are not null: price change and change with dividends. Leave the
  dividends column out for crypto, where it is null. Label both columns so the
  reader can tell them apart.
- One line on what the page has: periods 1m to 5y, price or "with dividends"
  (dividends reinvested on the ex-date, last point equal to today's price),
  200-day average and dividend marks; with two assets, both lines in base 100.
- Any item of `warnings`, one line each (for example payments added from the
  B3 list, or two assets in different currencies).
- The disclaimer in one line.

Do not describe trends as signals and do not predict prices. Do not search the
web. Suggest `/asset-analyst:quick <TICKER>` for the key ratios.
