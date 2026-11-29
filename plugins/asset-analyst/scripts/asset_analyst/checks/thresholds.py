"""Reference ranges used by the checks.

These are common rules of thumb for long-term investors, not a recommendation.
Each entry is (good, neutral): for "higher is better" metrics a value at or
above `good` is good, at or above `neutral` is neutral, below is attention.
For "lower is better" metrics the comparison is reversed.
All of them live here so the README can show them and users can change them.
"""

# ---- Stocks (B3, abroad, and the origin company of a BDR) ------------------
STOCK = {
    "br": {
        "pe_max": (12, 25),                 # P/L, lower is better
        "dividend_yield": (0.06, 0.03),     # higher is better (never "attention")
        "avg_traded_value": (10e6, 1e6),    # BRL per day
    },
    "us": {
        "pe_max": (20, 35),
        "dividend_yield": (0.03, 0.015),
        "avg_traded_value": (50e6, 1e6),    # USD per day
    },
    # Exchanges outside the US (Europe, Asia, Canada). Traded value is converted to USD.
    "intl": {
        "pe_max": (15, 25),
        "dividend_yield": (0.04, 0.02),
        "avg_traded_value": (20e6, 1e6),    # USD per day, after conversion
    },
    "pb_max": (1.5, 3.0),                   # P/VP, lower is better
    # Above this the source mixed currencies (ADR priced in USD, book value in EUR).
    "pb_implausible": 100,
    "roe": (0.15, 0.08),
    "net_margin": (0.10, 0.03),
    "net_debt_to_ebitda_max": (2.0, 3.5),
    "payout_range": (0.25, 0.80),           # inside = good; above 1.0 = attention
    "growth": (0.10, 0.0),                  # revenue or earnings growth
}
# Dividends of the last 12 months against the 12 before (stocks and FIIs).
DIVIDEND_GROWTH = (0.0, -0.20)
BDR_AVG_TRADED_VALUE = (5e6, 500e3)         # BRL per day; many BDRs trade little

# ---- FIIs (Brazilian REITs) -------------------------------------------------
FII = {
    # Price over official NAV. A deep discount is flagged too: the market may
    # be pricing a problem (vacancy, defaults) that the NAV does not show yet.
    "pvp_good": (0.75, 1.05),
    "pvp_neutral_max": 1.15,
    # FII income is tax-exempt for individuals, while CDI income pays at least
    # 15% income tax; 0.85 x CDI is the break-even yield.
    "yield_vs_cdi": (0.85, 0.65),
    "yield_fixed": (0.10, 0.07),            # used when CDI is unavailable
    "months_paid": (12, 10),
    "variation_coefficient_max": (0.15, 0.30),
    "avg_traded_value": (5e6, 1e6),         # BRL per day
    "holders": (100_000, 20_000),
    "net_assets": (1e9, 300e6),             # BRL
    "admin_fee_annual_max": (0.010, 0.015),
}

# ---- ETFs ---------------------------------------------------------------------
ETF = {
    "expense_ratio_max": (0.002, 0.006),
    "total_assets": (1e9, 100e6),           # USD
    "br_avg_traded_value": (10e6, 1e6),     # BRL per day
    "us_avg_traded_value": (20e6, 1e6),     # USD per day
}

# ---- Price behaviour (all types) ----------------------------------------------
RISK = {
    "volatility_max": {"default": (0.30, 0.45), "fii": (0.15, 0.25), "etf": (0.20, 0.30), "bond_etf": (0.06, 0.12), "crypto": (0.60, 0.90)},
    "drawdown_from_high_min": {"default": (-0.15, -0.30), "crypto": (-0.30, -0.60)},
    "rsi_overbought": 70,
    "rsi_oversold": 30,
    # Fewer sessions than this and volatility or the 52-week high mean little.
    "min_sessions": 60,
    # Less than about a year of trading = recent listing (IPO): the report warns.
    "recent_listing_sessions": 200,
}

# ---- Portfolio -------------------------------------------------------------------
PORTFOLIO = {
    "single_position_max": (0.15, 0.25),    # share of the largest holding, lower is better
    "positions": (10, 5),                   # number of holdings, higher is better
}

# ---- Crypto --------------------------------------------------------------------
CRYPTO = {
    "market_cap_rank_max": (10, 50),
}
