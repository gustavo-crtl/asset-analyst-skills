# How to read the `aa.py analyze` output

## Top-level fields

| Field | Meaning |
|-------|---------|
| `classification.asset_type` | `br_stock`, `fii`, `br_etf`, `bdr`, `us_stock`, `intl_stock` (exchanges outside the US), `us_etf` or `crypto` |
| `price`, `price_date`, `currency` | Last close used in every ratio |
| `technical` | Returns (`return_1m` … `return_12m`, `return_ytd`: price change), total returns (`total_return_1m` … `total_return_ytd`: price plus dividends reinvested at the ex-date close; absent for crypto), `sparkline_12m` (shape of the last year in text), `sma50`, `sma200`, `rsi14`, `volatility_annual`, `max_drawdown_period` (2 years), `drawdown_from_52w_high`, `avg_daily_traded_value_3m` |
| `dividends` | `yield_12m`, `total_12m`, `months_paid_12m`, `growth_12m` (vs the 12 months before), `last_amount`, `variation_coefficient`, `magic_number`. B3 stocks and FIIs also get `b3`: `by_type_12m` (dividend, jcp, income), `jcp_share_12m`, `announced` (payments approved but not yet paid), `amortization_12m`, `share_events`, `matches_yahoo` and `yahoo_gap`. B3 amounts are gross. `added_from_b3`: payments Yahoo was missing, added from the B3 list on the estimated ex-date (already counted in every figure) |
| `fundamentals` | Raw Yahoo fields (for a BDR: the origin company, in US$) |
| `official_filings` | US stocks with `SEC_USER_AGENT` set, else null: `latest_annual`, `latest_quarterly` and `latest_prospectus` (`form`, `filed`, `period_end`, `url`), `revenue` and `net_income` (`annual` and `quarter`, each with `value`, `currency`, `start`, `end`, `change` vs the same period a year earlier) |
| `profile` | FII: `kind` (paper, brick, fund_of_funds, hybrid), `segment`, `management_style` (active or passive; not the manager's name), `nav_per_share`, `yield_on_nav_12m`, `composition`. BDR: `origin_ticker`, `usd_brl`. intl_stock: `exchange`, `fx_to_brl`. ADR of a Brazilian company: `adr_of`, `b3_ticker`. Bond ETF: `fixed_income`, `category` and, for US ones, `treasury` (`tenor`, `yield`, `fund_yield_minus_treasury`, the whole `curve`, `date`, `note`) |
| `listing` | `first_date`, `sessions`, `recent` (true below about a year of trading: a recent IPO) |
| `checks` | One item per criterion: `category`, `criterion`, `value`, `status`, `rule`, `source`, `note` |
| `scores` | 0-10 per category (good = 10, neutral = 5, attention = 0). There is **no overall score** on purpose |
| `context_to_search` | Topics no free API covers; the context agent searches them on the web |
| `sources` | Source and date of each data block |
| `warnings` | Sources that failed, recent listing, ADR, statements in another currency; mention them when they affect the analysis |

## Categories

| Category | What it covers |
|----------|----------------|
| `valuation` | P/L, P/VP, price over official NAV (FII) |
| `profitability` | ROE, net margin |
| `debt` | Net debt / EBITDA (not for banks and insurers) |
| `growth` | Revenue and earnings growth |
| `income` | Dividend yield, dividend growth, payout, regularity (FII) |
| `liquidity` | Average traded value per day |
| `size` | FII holders and net assets, ETF assets, crypto market cap rank |
| `costs` | ETF expense ratio, FII administration fee |
| `price_risk` | Volatility, distance from the 52-week high or all-time high |
| `trend` | Price vs 200-day average; RSI (informative only) |

## Things that are easy to get wrong

- **FII P/VP** uses the official NAV from the CVM, not Yahoo's `priceToBook`.
- **FII yield** is compared with 0.85 × CDI. For individuals in Brazil, FII
  income is tax-exempt and CDI income pays at least 15% income tax, so
  0.85 × CDI is the break-even. The `rule` field shows the CDI used.
- **`yield_on_nav_12m`** (CVM) is measured on NAV, while `yield_12m` is measured
  on the market price. They differ when the fund trades above or below NAV.
- **FII `segment`** is self-declared and often vague. `kind` comes from what the
  fund actually holds and is more reliable.
- **BDR** ratios come from the origin company. The BDR's own dividends and
  liquidity are in BRL.
- **Low dividend yield** is never "attention" for stocks: growth companies
  reinvest. Mention it as a trait, not a flaw.
- **`yield_minus_treasury`** (US bond ETFs) is information, not a grade. The tenor is
  approximate and the fund yield looks back 12 months: give both caveats from `note`,
  and do not call a positive or negative gap good or bad.
- **`official_filings`** are the figures the company reported to the SEC, for the period
  between `start` and `end`; Yahoo's `fundamentals` are trailing 12 months, so the two
  can differ. Link the filing `url`. A warning that filings were skipped only means the
  user has not set `SEC_USER_AGENT`: mention it once at most.
- **A deep FII discount** (P/VP below 0.75) is "attention" because the market may
  be pricing a problem the NAV does not show yet. Say what to check.
- The **reference ranges** are rules of thumb for long-term investors, listed in
  `scripts/asset_analyst/checks/thresholds.py`. Sector context matters: say so
  when a value looks off only because of the sector (a bank's P/VP, a utility's debt).
