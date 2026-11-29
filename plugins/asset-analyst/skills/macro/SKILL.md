---
description: Current Brazilian macro data from the Banco Central (Selic target, CDI, IPCA inflation for the month and 12 months, US dollar) with the real interest rate, the CDI after income tax and the break-even yield for FIIs. Use when the user asks about Selic, CDI, inflation, the dollar, real interest rates or how fixed income compares with stocks and FIIs.
allowed-tools: Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Bash(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), PowerShell(python "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" *), Read(${CLAUDE_PLUGIN_ROOT}/**)
---

# Brazilian macro snapshot

Follow `${CLAUDE_PLUGIN_ROOT}/references/writing-rules.md`. Explain; do not
forecast rates, inflation or the dollar.

## 1. Get the data

```bash
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/aa.py" macro
```

Run the command exactly as shown and on its own, with no `;`, `&&`, `||`, pipes,
redirection or `echo`: the plugin allows only this plain command. On Windows, use `python` instead of `python3` from the first try: there
`python3` is usually a Microsoft Store shortcut that only prints "Python was
not found". On other systems, if `python3` does not exist, run the same
command with `python`. Errors come back as JSON with an `error` key.

The JSON has:

- `values`: `selic_target`, `cdi_annual`, `ipca_month`, `ipca_12m`, `usd_brl`,
  each with `value` (already in percent, except the dollar in R$), `date`,
  `unit` and the SGS `series` code;
- `derived`: `real_rate_ex_post` (fraction), `cdi_net_of_tax` for the shortest
  and longest tax brackets (fractions) and `fii_break_even_yield` (fraction);
- `errors`: series that failed. Mention them.

## 2. Answer

1. A table: indicator, value, date, source (Banco Central do Brasil, SGS series code).
2. What the numbers mean, in 4 to 6 short bullet points:
   - the ex-post real interest rate (Selic deflated by 12-month IPCA);
   - CDI after income tax: 22.5% up to 180 days, 15% after 720 days;
   - the FII break-even yield: tax-exempt FII income of 0.85 × CDI equals the
     CDI after the 15% tax;
   - the dollar matters for BDRs, US assets and crypto held from Brazil.
3. If the user asks what the market expects for these numbers, search the
   Banco Central's Focus report on the web and cite it with its date. Do not
   make your own forecast.

Close with one line: data from the Banco Central, values as of the dates shown;
educational content, not an investment recommendation.
