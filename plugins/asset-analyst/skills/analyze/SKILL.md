---
description: Full educational analysis of one asset (B3 stock, FII/Brazilian REIT, B3 ETF, BDR, US or international stock, ETF, or crypto) with real market data, rated checks per category, recent web context and a saved Markdown report. Use when the user asks to analyze, evaluate or research a ticker such as PETR4, MXRF11, BOVA11, AAPL34, AAPL, SAP.DE, SCHD or BTC.
argument-hint: <ticker>
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Analyze one asset

Ticker requested: `$ARGUMENTS`. If it is empty, ask which ticker to analyze and stop.

Read `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md` before writing anything
and follow it for the whole answer. No buy or sell language, ever.

## 1. Get the data

Save the analysis JSON (Python 3.10+, no packages needed). The script creates
the folder and prints a short receipt with the absolute path:

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" analyze <TICKER> --out asset-reports/data/<TICKER>-<YYYY-MM-DD>.json
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection, `mkdir` or `echo`: the plugin allows only this plain command. On
Windows, use `python` instead of `python3` from the first try: there `python3`
is usually a Microsoft Store shortcut that only prints "Python was not found".
On other systems, if `python3` does not exist, run the same command with
`python`. Use today's date in the file name.

- `"error": "unknown_ticker"`: tell the user and suggest the likely ticker format
  (B3: `PETR4`, `MXRF11`; US: `AAPL`; crypto: `BTC`). Stop.
- `"error": "source_failed"`: tell the user which source failed and suggest
  trying again in a few minutes. Stop.
- A receipt with items in `warnings`: continue, and mention them in the report.

## 2. Run the four analysts in parallel

Launch the four agents **in a single message** so they run at the same time.
Give each one the absolute path of the JSON file (`saved_to` in the receipt),
the language of the user's request and today's date:

| Agent | Writes |
|-------|--------|
| `asset-analyst:technical-analyst` | Price and trend |
| `asset-analyst:fundamental-analyst` | Fundamentals and Income |
| `asset-analyst:risk-analyst` | Risks |
| `asset-analyst:context-researcher` | Context, Open questions and, for users in Brazil (or writing in Portuguese), Taxes: say so in its prompt |

If a subagent tool is not available, write those sections yourself following
the agent files in `${CLAUDE_PLUGIN_ROOT}/agents/`.

## 3. Assemble and save the report

Read `${CLAUDE_PLUGIN_ROOT}/references/report-template.md` and assemble the
report in that order, from the JSON and the agents' sections. Write the
Summary, the score table, the Checklist and "What to check next" yourself.
Check that the agents did not change any number from the JSON and did not
use buy or sell language; fix it if they did.

Save it as `asset-reports/<TICKER>-<YYYY-MM-DD>.md`.

## 4. Answer in the chat

Reply with:

1. one line with the asset, price and date;
2. the Summary paragraph;
3. the score table;
4. the three most important points of attention, if any;
5. the path of the saved report and of the data JSON;
6. the disclaimer.

Keep the chat answer under 250 words; the details live in the report.
