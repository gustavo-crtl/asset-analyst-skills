# Report template for `/asset-analyst:analyze`

Write the report in the user's language. Translate the headings. Keep the order.
Replace every `<…>` with content from the JSON or from the agents. Remove a
section only when it does not apply to the asset type, and say so in one line.

```markdown
# <TICKER> — <name> (<asset type in words>)

> <price> <currency> on <price_date> · data fetched at <fetched_at> · sources: <list from `sources`>

## Summary

<3 to 5 sentences: what the asset is, its strongest points and its main
points of attention, with numbers. No recommendation.>

| Category | Score (0-10) | Good | Neutral | Attention |
|----------|--------------|------|---------|-----------|
<one row per item of `scores`>

## Price and trend
<from the technical agent>

## Fundamentals
<from the fundamental agent: valuation, profitability, debt, growth for
companies; NAV, income, size and costs for FIIs; costs and size for ETFs;
omitted for crypto>

## Income
<dividend yield, growth, regularity; magic number when present>

## Risks
<from the risk agent>

## Context
<from the context agent: dated findings with links; open questions it could
not answer>

## Checklist

| Criterion | Value | Status | Rule | Source |
|-----------|-------|--------|------|--------|
<every item of `checks`>

## What to check next
<2 to 4 concrete items the data could not settle, for example "vacancy in the
October management report" or "reason for the dividend cut">

## Taxes (Brazil)
<only when the user is in Brazil or wrote in Portuguese: 2 to 4 topics from
references/tax-notes-br.md, confirmed by web search, with links>

---
<disclaimer from the JSON, translated>
```
