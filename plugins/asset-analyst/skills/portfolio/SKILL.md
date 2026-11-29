---
description: Review a whole investment portfolio from a CSV of holdings (B3 stocks, FIIs, ETFs, BDRs, US assets, crypto and manual items such as CDBs or cash) with real market data, allocation by type, currency and sector, concentration, projected monthly income, gain over the average price, and the gap to a target monthly income. Use when the user asks to analyze, review or summarize their portfolio, carteira or investments.
argument-hint: <portfolio.csv> [target monthly income in R$]
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Portfolio review

Request: `$ARGUMENTS`. It may name a CSV file and a target monthly income in R$.

Follow `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md`. Describe the
portfolio; never tell the user to buy, sell or rebalance into specific assets.

## 1. Find the holdings

The CSV format (comma or semicolon, English or Portuguese headers):

```csv
ticker,quantity,average_price,manual_value,type
MXRF11,300,9.40,,
AAPL,5,180.00,,
BTC,0.01,,,
CDB Banco X,,,5000,fixed_income
```

- `average_price` is optional and in the asset's currency.
- Rows without a ticker use `manual_value` in R$ and `type` (`fixed_income`, `cash` or `other`).

If the user gave no file:

- If they list holdings in the chat, write them to `portfolio.csv` in the
  current folder, show the file and continue.
- If they say the portfolio is in Notion, a spreadsheet or another tool and a
  connector for it is available, read it, map its columns to the format above,
  show the mapping and the resulting CSV, and continue only after they confirm.
- Otherwise show the format above and stop.

Personal holdings stay on the user's machine: never paste them into web searches.

## 2. Get the data

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" portfolio <file.csv> [--income AMOUNT]
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection or `echo`: the plugin allows only this plain command. On Windows, use `python` instead of `python3` from the first try: there
`python3` is usually a Microsoft Store shortcut that only prints "Python was
not found". On other systems, if `python3` does not exist, run the same
command with `python`. Errors come back as JSON with an `error` key.

Exit code 4 means the CSV is invalid:
show the message and the expected format. Rows that failed are listed in
`errors`; mention each one.

## 3. Answer

1. Total value in R$, the number of holdings and the US$/BRL rate used (with its date).
2. Positions table: ticker, type, value in R$, share of the portfolio, monthly
   income, gain over the average price (when given), points of attention.
3. Allocation by type, by currency and by sector (small tables or one line each).
4. Concentration: the largest position and its status, the share of the top 3,
   and the diversification status. Quote the rules.
5. Income: projected monthly and yearly income, and the yield on the priced value.
   Say it uses the last 12 months of payments and is not a promise.
6. Weighted volatility, explaining that it ignores correlation and so is an upper bound.
7. With `--income`: progress toward the target, the monthly gap, the capital
   needed at the current portfolio yield, and for each monthly payer the shares
   and capital that alone would pay the target (with the basis used). Payers in
   another currency (`currency` not BRL) are converted with today's rate; say so.
8. Up to five points of attention across the portfolio (from `points_of_attention`),
   explained in plain words from each item of `details` (`value`, `rule` and
   `note`). Never guess a reason the JSON does not give: `price_earnings` in
   attention can mean a high P/L or a loss, and the `note` says which. Suggest `/asset-analyst:analyze <TICKER>` for any of them.

Offer to save the review as `asset-reports/portfolio-<YYYY-MM-DD>.md`; save it
only if the user agrees. End with the data date, the sources and the disclaimer.
