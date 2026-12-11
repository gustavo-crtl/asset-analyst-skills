# asset-analyst

Claude Code plugin that analyzes B3 stocks, FIIs (Brazilian REITs), B3 ETFs, BDRs, US stocks and ETFs, stocks on other exchanges (SAP.DE, 7203.T), and crypto with real market data from Yahoo Finance, the CVM, the Banco Central do Brasil and CoinGecko. Python computes every number and rates it against an explicit rule; Claude explains the result, cites sources and dates, and never makes buy or sell calls.

## Skills

- `/asset-analyst:analyze <ticker>`: full report with four parallel agents, saved to `asset-reports/`
- `/asset-analyst:quick <ticker>`: one-screen snapshot
- `/asset-analyst:compare <ticker> <ticker> ...`: 2 to 6 assets side by side
- `/asset-analyst:dividends <ticker>`: dividend history, yield, magic number, income goal
- `/asset-analyst:portfolio <file.csv>`: allocation, concentration, projected income, income goal
- `/asset-analyst:macro`: Selic, CDI, IPCA, USD/BRL, real rate
- `/asset-analyst:chart <ticker> [vs <ticker>]`: interactive price chart in a local HTML file
- `/asset-analyst:screen <tickers or criteria>`: filter tickers or every FII by scores, kind and segment, no ranking

## Setup

Python 3.10+ on the PATH as `python3` or `python`. No API keys and no packages. Optional: `BRAPI_TOKEN` for brapi.dev as a backup source of B3 prices.

Educational tool, not investment advice (CVM Resolution 20). Full documentation: https://github.com/gustavo-crtl/asset-analyst-skills
