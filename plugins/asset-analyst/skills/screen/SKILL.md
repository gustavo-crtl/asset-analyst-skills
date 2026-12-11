---
description: Screen a list of assets, or every FII (Brazilian REIT) in the CVM monthly reports, by the plugin's 0-10 category scores, FII kind (brick, paper, fund of funds, hybrid), segment and attention flags, and show the ones that pass in alphabetical order, with no ranking. Use when the user asks to filter, screen or triage tickers or FIIs, such as "FIIs de papel com renda boa", "which of these pass on income and valuation" or "triagem de fundos de logística".
argument-hint: <tickers or criteria>
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Screen assets by their scores

Request: `$ARGUMENTS`. If it is empty, ask which tickers or which kind of FII
and what criteria, and stop.

Follow `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md`. The screen applies
the user's own criteria. It never ranks assets and never says which is "best",
"top" or "worth buying".

## 1. Turn the request into flags

| The user says | Flag |
|---------------|------|
| a list of tickers | the tickers, separated by spaces (at most 30) |
| a file with tickers | `--file <path>` (one per line or separated by commas) |
| FIIs with no list ("FIIs de papel", "all logistics FIIs") | `--all-fiis` |
| brick / tijolo, paper / papel, fund of funds / FOF, hybrid / híbrido | `--kind brick`, `paper`, `fund_of_funds`, `hybrid` |
| a segment (logística, shoppings, lajes/escritórios) | `--segment Logistica` (only with `--all-fiis`; accents do not matter) |
| a minimum score ("renda boa", "income at least 7") | `--min-score income=7` (repeat for more categories) |
| "no warning on valuation" / "P/VP sem alerta" | `--no-attention valuation` |
| only one asset type | `--type fii`, `br_stock`, `us_stock`, `us_etf`, `br_etf`, `bdr`, `intl_stock`, `crypto` |
| big funds only | `--min-holders 50000` (with `--all-fiis`; the default is 10000) |

Categories: valuation, profitability, debt, growth, income, liquidity, size,
costs, price_risk, trend. "Good" in plain words means a score of 7 or more;
say which number you used.

For stocks with no list there is no ready universe: ask for the tickers and stop.

## 2. Run the screen

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" screen <TICKERS> <FLAGS>
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" screen --all-fiis <FLAGS>
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection or `echo`: the plugin allows only this plain command. On Windows, use `python` instead of `python3` from the first try: there
`python3` is usually a Microsoft Store shortcut that only prints "Python was
not found". On other systems, if `python3` does not exist, run the same
command with `python`.

Each asset takes about a second; `--all-fiis` analyzes up to 40 funds. Progress
lines go to stderr. Exit code 5 means an invalid request (the JSON `message`
says which flag); fix the flag once and run again. Exit code 3 means a source
failed: explain it in one sentence and stop.

## 3. Answer

1. One line with the criteria used, in plain words, and how many assets were
   screened. With `--all-fiis`, add the `universe` numbers (funds in the CVM
   reports, how many passed the pre-filter, how many were analyzed) and its
   `note` when present.
2. A table of `passed`, **in the order given** (alphabetical). Columns: ticker,
   kind or type, P/VP (`price_to_book`; for FIIs it is price over the official
   NAV), dividend yield 12m, the score of each category in the criteria, and
   the number of items in `attention`. Say in one line that the order is
   alphabetical and is not a ranking. To explain an attention item, read its
   `rule` and `value` in `attention_details`; never guess from the criterion
   name (`price_above_sma200` in attention means the price is *below* the
   200-day average).
3. `excluded`: if there are up to 8, one line each with the reason; if there
   are more, group them by reason with a count.
4. `errors`, one line in total (for example tickers not found on Yahoo; a fund
   in the CVM reports may not trade on the B3).
5. Suggest `/asset-analyst:analyze <TICKER>` or `/asset-analyst:compare` for
   the assets the user wants to look at closely.
6. The disclaimer in one line.

Do not search the web and do not save files.
