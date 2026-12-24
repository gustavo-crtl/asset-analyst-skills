# Asset Analyst Skills for Claude Code

A Claude Code plugin that analyzes **Brazilian and global assets with real market data**: B3 stocks, FIIs (Brazilian REITs), B3 ETFs, BDRs, US stocks and ETFs, stocks on other exchanges (Europe, Asia, Canada), and crypto. Every number comes from an API and is computed in Python, every figure carries its source and date, and the plugin **never tells you to buy or sell**.

![Demo: /asset-analyst:quick MXRF11](docs/demo.gif)

*`/asset-analyst:quick MXRF11` in Portuguese: price over the official NAV from the CVM, dividend yield against the CDI, fund type from its holdings, sources and disclaimer.*

**Blog post:** [How to analyze stocks and REITs in Claude Code with real data](https://gustavojuvencio.com/en/blog/asset-analyst-stock-analysis-with-claude-code/) ([em português](https://gustavojuvencio.com/blog/asset-analyst-analise-de-ativos-com-claude-code/)). More projects at [gustavojuvencio.com](https://gustavojuvencio.com).

## Why

Language models are good at explaining finance and bad at remembering prices. Research tools built only on web search mix stale numbers, inconsistent units and guesses. Brazilian investors also need checks that global tools ignore: FIIs, the CDI benchmark, the "magic number", BDRs priced in reais.

This plugin splits the work:

- **Python does the numbers.** Scripts fetch data from Yahoo Finance, the B3, the CVM, the Banco Central and CoinGecko, compute every indicator, and rate each one against an explicit rule.
- **Claude does the words.** Skills and agents read that JSON and explain it, search the web only for qualitative context (news, management reports, tax rules) and cite every link.

No API keys, no brokerage account and no Python packages are needed: only Python 3.10+.

## Skills

| Skill | What it does | Example |
|-------|--------------|---------|
| `analyze` | Full report: four agents (technical, fundamental, risk, web context) run in parallel; saved as Markdown with the raw JSON | `/asset-analyst:analyze PETR4` |
| `quick` | One-screen snapshot, no web search | `/asset-analyst:quick MXRF11` |
| `compare` | 2 to 6 assets side by side, criterion by criterion, with no "winner" | `/asset-analyst:compare HGLG11 KNRI11` |
| `dividends` | 24-month payment history, yield, growth, regularity, magic number and the capital a target monthly income needs | `/asset-analyst:dividends ITUB4 R$ 500/month` |
| `portfolio` | Reviews a CSV of holdings: allocation by type, currency and sector, concentration, projected income, gain over the average price, gap to an income goal | `/asset-analyst:portfolio my-portfolio.csv` |
| `macro` | Selic, CDI, IPCA and USD/BRL from the Banco Central, plus the real interest rate and the CDI after income tax | `/asset-analyst:macro` |
| `chart` | Interactive price chart saved as one HTML file that opens offline: 1 month to 5 years, 200-day average, dividend marks, price or adjusted price with dividends, and a second asset in base 100 | `/asset-analyst:chart MXRF11 vs HGLG11` |
| `screen` | Filters a list of tickers, or every FII in the CVM reports, by category scores, FII kind and segment, and attention flags; alphabetical table with the reason for each exclusion, no ranking | `/asset-analyst:screen paper FIIs with income score 7+` |

Skills answer in the language of your request. Claude also picks them automatically when you ask things like "how is HGLG11 doing?".

## Supported assets

| Type | Example | What is checked |
|------|---------|-----------------|
| B3 stock | `PETR4`, `TAEE11` (units) | P/L, P/VP, ROE, net margin, net debt/EBITDA, growth, dividend yield and growth, payout, liquidity; dividends vs JCP and announced payments from the B3 |
| FII | `MXRF11`, `HGLG11` | Price over the **official NAV (CVM)**, yield vs the CDI, regularity, holders, net assets, administration fee, type (paper, brick, fund of funds, hybrid) from what the fund holds |
| B3 ETF | `BOVA11`, `IVVB11` | Liquidity, volatility, trend; fee from the manager's site |
| BDR | `AAPL34` | Ratios of the origin company (found automatically: AAPL34 → AAPL), BDR liquidity and dividends in reais, exchange rate |
| US stock / ETF | `AAPL`, `SCHD`, `TFLO` | Stock ratios, or expense ratio and assets for ETFs; bond ETFs (TFLO) get a lower volatility range, no trend score and the US Treasury yield of a similar maturity (informative) |
| Stock on another exchange | `SAP.DE`, `7203.T` | Stock ratios with their own ranges, liquidity converted to US$ |
| Crypto | `BTC`, `ETH` | Market cap rank, distance from the all-time high, volatility |

Every type also gets price checks: 12-month volatility, distance from the 52-week high, trend against the 200-day average and RSI (informative).

## How it works

```text
/asset-analyst:analyze MXRF11
        │
        ▼
aa.py analyze MXRF11 --out asset-reports/data/MXRF11-<date>.json
  ├─ classify   ticker → type (CVM FII list first, then suffix, then Yahoo)
  ├─ sources    Yahoo Finance · B3 · CVM monthly FII report · Banco Central SGS · US Treasury · SEC EDGAR · CoinGecko
  ├─ indicators returns, moving averages, RSI, volatility, drawdown, dividends
  └─ checks     value · status (good / neutral / attention) · rule · source
        │
        ▼
four agents in parallel ─ technical · fundamental · risk · context (web search)
        │
        ▼
asset-reports/MXRF11-<date>.md   (summary, scores, checklist, context with links)
```

Scores go from 0 to 10 **per category** (valuation, profitability, debt, growth, income, liquidity, size, costs, price risk, trend). There is deliberately **no overall score and no buy/sell signal**: how to weigh the categories depends on each investor.

### Data sources

| Source | Used for |
|--------|----------|
| [Yahoo Finance](https://finance.yahoo.com) (public endpoints) | Prices, two years of history (five for `chart`), dividends, company ratios, ETF data |
| [B3, listed companies](https://www.b3.com.br/pt_br/produtos-e-servicos/negociacao/renda-variavel/empresas-listadas.htm) (public endpoints) | Official cash payments of the last 12 months by type (dividend, JCP, FII income, amortization), record date, payments announced but not yet paid, bonus shares and splits; also fills payments missing from Yahoo's history and cross-checks the 12-month total |
| [CVM open data](https://dados.cvm.gov.br/dataset/fii-doc-inf_mensal) | Official monthly FII reports: NAV per share, holders, fees, holdings |
| [Banco Central do Brasil, SGS](https://www3.bcb.gov.br/sgspub) | Selic target (432), CDI (4389), IPCA (433, 13522), USD/BRL (10813) |
| [US Treasury](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics) | Daily par yield curve, shown next to the yield of US bond ETFs |
| [SEC EDGAR](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) | US stocks, only with your own `SEC_USER_AGENT`: date and link of the latest 10-K, 10-Q (or 20-F) and prospectus, plus reported revenue and net income |
| [CoinGecko](https://www.coingecko.com) | Crypto in reais, market cap rank, all-time high |
| [brapi.dev](https://brapi.dev) | Optional backup for B3 prices, only with your own `BRAPI_TOKEN` |
| Web search (by the context agent) | News, material facts, FII management reports, ETF fees, tax rules, always linked |

Some data problems are handled on purpose: dividend yield is computed from the payment history (Yahoo mixes percent and fraction), FII P/VP uses the CVM's NAV (Yahoo's book value can be years old), BDR ratios use the origin company (Yahoo mixes reais and dollars), and irregular payers use the 12-month average in income math (a bank's small monthly JCP would otherwise look like its whole dividend). Yahoo sometimes drops a payment (GARE11 lost December 2025, which turned 12 monthly payments into 11 and a 12.1% yield into 11.1%), so each B3 record date is matched to a Yahoo payment and the missing ones are added, adjusted for bonus shares and splits. Returns are shown both as price change and as total return, with dividends reinvested: for an FII the price falls on every ex-date, so the price alone understates what holders earned.

To check a number by hand, compare with an independent site such as Investidor10 or Status Invest. They are not used by the scripts: they have no public API, and reading their pages automatically would be fragile and could break their terms of use. Google Finance has no API either.

### Reference ranges

All ranges live in [`thresholds.py`](plugins/asset-analyst/scripts/asset_analyst/checks/thresholds.py), so you can read and change them. They are rules of thumb for long-term investors, not recommendations.

| Check | Good | Neutral |
|-------|------|---------|
| P/L (B3 / US / other exchanges) | ≤ 12 / ≤ 20 / ≤ 15 | ≤ 25 / ≤ 35 / ≤ 25 |
| P/VP (stocks) | ≤ 1.5 | ≤ 3.0 |
| ROE | ≥ 15% | ≥ 8% |
| Net margin | ≥ 10% | ≥ 3% |
| Net debt / EBITDA (not for banks) | ≤ 2.0× | ≤ 3.5× |
| Dividend yield (B3 / US / other exchanges) | ≥ 6% / ≥ 3% / ≥ 4% | ≥ 3% / ≥ 1.5% / ≥ 2% (never "attention") |
| FII price / official NAV | 0.75 to 1.05 | up to 1.15 (below 0.75 is "attention": find out why) |
| FII 12-month yield | ≥ 0.85 × CDI (break-even after CDI's 15% income tax) | ≥ 0.65 × CDI |
| FII holders / net assets | ≥ 100,000 / ≥ R$ 1 bi | ≥ 20,000 / ≥ R$ 300 mi |
| ETF expense ratio | ≤ 0.2% | ≤ 0.6% |
| Volatility, 12 months (stocks / FIIs / crypto) | ≤ 30% / ≤ 15% / ≤ 60% | ≤ 45% / ≤ 25% / ≤ 90% |
| Largest portfolio position | ≤ 15% | ≤ 25% |

With fewer than 60 sessions of history (a recent IPO), volatility and the distance from the 52-week high are not rated, and the report warns that the asset is newly listed.

## Install

In Claude Code:

```text
/plugin marketplace add gustavo-crtl/asset-analyst-skills
/plugin install asset-analyst@asset-analyst-skills
```

Or from a terminal: `claude plugin marketplace add gustavo-crtl/asset-analyst-skills` and `claude plugin install asset-analyst@asset-analyst-skills`. Add `--scope project` to enable it for one folder only.

Requirements: **Python 3.10+** on the PATH as `python3` or `python`. Nothing else.

Optional environment variables:

- `BRAPI_TOKEN`: use brapi.dev as a backup source for B3 prices.
- `SEC_USER_AGENT`: add official SEC filings to US stocks. The SEC asks automated clients to identify themselves with a name and a contact e-mail, such as `Jane Doe jane@example.com`. Use your own; without it, the analysis works as before and a warning says the filings were skipped.

### Claude Desktop chat (local MCP server)

The skills run in Claude Code. For the regular chat of Claude Desktop, the same data layer is available as a local MCP server with six read-only tools: `analyze_asset`, `quick_look`, `compare_assets`, `dividends`, `portfolio` and `macro`. The four agents, `chart` and `screen` stay in Claude Code.

**Extension:** download `asset-analyst-<version>.mcpb` from the [releases](https://github.com/gustavo-crtl/asset-analyst-skills/releases), then in Claude Desktop go to Settings > Desktop app > Extensions (Manage) > Advanced settings > Install Extension and pick the file. It needs Python 3.10+ on the PATH (`python` on Windows, `python3` elsewhere).

**Manual setup:** clone this repository and add the server to `claude_desktop_config.json` (use `python3` outside Windows), then restart Claude Desktop:

```json
{
  "mcpServers": {
    "asset-analyst": {
      "command": "python",
      "args": ["C:/path/to/asset-analyst-skills/plugins/asset-analyst/scripts/mcp_server.py"]
    }
  }
}
```

Then ask "how is MXRF11 doing?" in the chat. The server runs on your computer, but the chat sees what the tools return, so a portfolio you send to `portfolio` becomes part of the conversation.

## Usage

```text
/asset-analyst:quick PETR4
/asset-analyst:analyze HGLG11
/asset-analyst:compare HGLG11 KNRI11 XPML11
/asset-analyst:dividends MXRF11 300 shares, I want R$ 1,000 per month
/asset-analyst:portfolio carteira.csv income goal R$ 3,000
/asset-analyst:macro
/asset-analyst:chart PETR4 vs VALE3
/asset-analyst:screen logistics brick FIIs, income 7+, no valuation warning
```

`screen` accepts up to 30 tickers, or `--all-fiis`: the CVM monthly reports the plugin already downloads are filtered offline by kind, segment and number of holders (10,000 by default), and the 40 largest funds that pass are analyzed, about a second each. The table is alphabetical on purpose. Funds in the CVM reports whose shares do not trade on the B3 show up as errors.

`chart` writes `asset-reports/<TICKER>-chart.html`: a single file with the data and a small script inside, no internet needed to open it. The "with dividends" line reinvests each payment at the ex-date close and ends at today's price, so its change over any period is the same total return the other skills report. A link ending in `#5y-adj` opens the page on five years with dividends.

`analyze` writes `asset-reports/<TICKER>-<date>.md` and keeps the raw data in `asset-reports/data/`. A full analysis takes about a minute and, with four agents and web search, uses noticeably more tokens than `quick`.

### Portfolio CSV

```csv
ticker,quantity,average_price,manual_value,type
MXRF11,300,9.40,,
HGLG11,12,152.00,,
SCHD,20,27.50,,
BTC,0.01,,,
CDB Banco X,,,5000,fixed_income
```

- Portuguese headers (`ativo`, `quantidade`, `preco_medio`, `valor`, `tipo`) and the Brazilian Excel format (`;` and decimal comma) also work.
- `average_price` is optional and in the asset's currency. Rows without a ticker (CDBs, cash) use `manual_value` in reais.
- The same ticker twice (two brokers) is merged with a weighted average price.
- See [`examples/portfolio-example.csv`](examples/portfolio-example.csv).
- If your portfolio lives in Notion or a spreadsheet and Claude has a connector for it, ask the `portfolio` skill to read it: it maps the columns, shows you the CSV and waits for your confirmation.

## Security and privacy

- **Narrow permissions.** Each skill allows exactly one command, `python3 "<plugin>/scripts/aa.py" ...` (and `python`), plus reading the plugin's own files. Anything else, including web search, asks for your approval as usual.
- **No secrets.** No API keys are required. The optional brapi token and SEC contact are read from the environment and never written to logs, cache or error messages; the contact is sent only to the SEC.
- **Your holdings stay local.** The portfolio CSV is read on your machine; the skills are instructed never to paste holdings into web searches. Only tickers are sent to the data APIs.
- **TLS is never disabled.** Behind an antivirus or corporate proxy that re-signs HTTPS, the scripts retry with the operating system's certificate store (or with `truststore`/`certifi` when installed) instead of skipping verification.
- Cache files live in `${CLAUDE_PLUGIN_DATA}` (or `~/.cache/asset-analyst`): quotes for 15 minutes, CVM reports for a day.

## Command line

The data layer also works without Claude:

```bash
python plugins/asset-analyst/scripts/aa.py analyze MXRF11
python plugins/asset-analyst/scripts/aa.py compare PETR4 PRIO3
python plugins/asset-analyst/scripts/aa.py dividends ITUB4 --income 500
python plugins/asset-analyst/scripts/aa.py portfolio examples/portfolio-example.csv --income 1000
python plugins/asset-analyst/scripts/aa.py macro
python plugins/asset-analyst/scripts/aa.py chart MXRF11 --vs HGLG11 --lang en --out mxrf11.html
python plugins/asset-analyst/scripts/aa.py screen --all-fiis --kind paper --min-score income=7 --no-attention valuation
```

Every command prints JSON; `--out FILE` saves it and prints a short receipt. For `chart`, `--out` is the HTML page. Exit codes: 2 unknown ticker, 3 a required source failed, 4 invalid CSV, 5 invalid screen request.

## Project structure

```text
.claude-plugin/marketplace.json        marketplace (this repository)
plugins/asset-analyst/
  .claude-plugin/plugin.json
  skills/<analyze|quick|compare|dividends|portfolio|macro|chart|screen>/SKILL.md
  agents/                              technical, fundamental, risk, context-researcher
  references/                          writing rules, checks guide, report template, BR tax topics
  scripts/aa.py                        command line, JSON output
  scripts/mcp_server.py                local MCP server for Claude Desktop's chat
  scripts/asset_analyst/
    net.py, cache.py                   HTTP with retries and certificate fallback, file cache
    classify.py                        ticker → asset type
    sources/                           yahoo, b3, cvm_fii, bcb, treasury, sec, coingecko, brapi
    indicators.py                      returns, averages, RSI, volatility, drawdown, dividends
    checks/                            rules per asset type + thresholds.py
    analysis.py, portfolio.py, service.py
    chart.py                           5-year series, adjusted price, HTML page
    screen.py                          filters by score, FII pre-filter on the CVM reports
examples/portfolio-example.csv
mcpb/manifest.json                     Claude Desktop extension (built by scripts/build_mcpb.py)
tests/                                 offline tests with recorded API answers
docs/demo.gif
```

## Development

```bash
python -m venv .venv
.venv/Scripts/python -m pip install pytest      # Windows; use .venv/bin/python elsewhere
.venv/Scripts/python -m pytest -q               # 281 tests, no network
python scripts/record_fixtures.py               # refresh the recorded answers (needs network)
python scripts/record_fixtures.py --add TICKER   # record one more ticker, keeping the others
python scripts/build_mcpb.py                    # build dist/asset-analyst-<version>.mcpb
claude plugin validate .                        # check the marketplace and plugin manifests
```

## Limitations

- Yahoo Finance endpoints are public but unofficial and may change. B3 company fundamentals there are trailing 12 months and sometimes incomplete.
- CVM FII reports are monthly and arrive about 45 days after the month ends.
- The B3 endpoints are public but undocumented, and cover only about the last 12 months; Yahoo stays the source of the 24-month history and of dividend growth. B3 amounts are gross: the income tax withheld on JCP is a topic the context agent confirms, not a fixed rate in the code.
- Vacancy, tenants and defaults of FIIs are not in any free API: the context agent looks them up in management reports and marks them as qualitative.
- B3 ETF fees are not published by the data sources; the context agent looks them up.
- Balance-sheet data from the CVM (DFP/ITR) is not used yet.
- The Treasury maturity shown next to a bond ETF is approximate: it comes from the fund category, and "Long Government" covers both 7-10 and 20+ year funds.
- Crypto prices are dated in UTC.
- Stocks outside the US use Yahoo's suffixes (`SAP.DE`, `7203.T`, `SHOP.TO`). In the portfolio, the dollar comes from the Banco Central; other currencies (EUR, JPY, GBP...) come from Yahoo's currency pairs.
- For ADRs of Brazilian companies (PBR, VALE, ITUB), Yahoo's dividend history differs from the B3 listing; the report points to the B3 ticker. Per-share figures of foreign companies listed in the US (ASML) can mix currencies; an implausible P/VP is not rated.
- Tax rules are never hard-coded; the context agent confirms them on official sources when asked.

## Not investment advice

This is an educational research tool. It does not recommend buying, selling or holding any asset, and it does not replace a licensed professional (in Brazil, recommending securities is regulated by CVM Resolution 20). Past dividends and returns do not guarantee future results.

## Disclaimer

Independent project, not affiliated with or endorsed by Anthropic, B3, the CVM, the Banco Central do Brasil, the US Treasury, the SEC, Yahoo, CoinGecko or brapi. Claude is a trademark of Anthropic; other names belong to their owners. Inspired by [ai-trading-claude](https://github.com/zubair-trabzada/ai-trading-claude) (MIT); the code, structure and scope here are original.

## License

[MIT](LICENSE) © 2026 Gustavo Juvencio

---

## 🇧🇷 Português

Plugin do Claude Code que analisa **ações da B3, FIIs, ETFs, BDRs, ações e ETFs dos EUA, ações de outras bolsas (Europa, Ásia, Canadá) e cripto** com dados reais. Os números vêm de APIs e são calculados em Python; o Claude só explica. Cada número tem fonte e data, e o plugin **nunca diz para comprar ou vender**.

**Post no blog:** [Como analisar ações e FIIs no Claude Code com dados reais](https://gustavojuvencio.com/blog/asset-analyst-analise-de-ativos-com-claude-code/). Outros projetos em [gustavojuvencio.com](https://gustavojuvencio.com).

### Por quê

Ferramentas que pesquisam só na web misturam números desatualizados, unidades diferentes e chutes. O investidor brasileiro também precisa de verificações que as ferramentas globais ignoram: FIIs, comparação com o CDI, Magic Number, BDRs cotados em reais. Aqui, o Python busca e calcula; o Claude lê o JSON, explica e busca na web só o contexto (notícias, relatórios gerenciais, regras de IR), sempre com link.

Não precisa de chave de API, conta em corretora nem pacotes Python: só Python 3.10 ou mais novo.

### Skills

| Skill | O que faz |
|-------|-----------|
| `analyze` | Relatório completo com 4 agentes em paralelo (técnico, fundamentalista, risco e contexto da web), salvo em Markdown |
| `quick` | Resumo numa tela, sem busca na web |
| `compare` | De 2 a 6 ativos lado a lado, sem apontar "vencedor" |
| `dividends` | Histórico de proventos, DY, crescimento, regularidade, Magic Number e capital para uma meta de renda mensal |
| `portfolio` | Revisa a carteira a partir de um CSV: alocação, concentração, renda projetada, ganho sobre o preço médio e meta de renda |
| `macro` | Selic, CDI, IPCA e dólar do Banco Central, juro real e CDI líquido de IR |

As respostas saem no idioma da pergunta.

### Destaques para o investidor brasileiro

- **FII:** o P/VP usa o valor patrimonial **oficial da CVM**; o DY é comparado a **0,85 × CDI** (o ponto de equilíbrio com o CDI depois do IR de 15%); o tipo (papel, tijolo, FoF ou híbrido) sai da carteira do fundo, não do segmento declarado.
- **BDR:** os indicadores são da empresa de origem (AAPL34 → AAPL), e a liquidez e os proventos ficam em reais.
- **Ações de fora do Brasil:** ações de outras bolsas (`SAP.DE`, `7203.T`) usam faixas próprias e, na carteira, são convertidas para reais. ADRs de empresas brasileiras (PBR, VALE) indicam o ticker da B3. Ações com menos de 60 pregões (IPO recente) não recebem nota de risco de preço.
- **Proventos da B3:** a lista oficial separa dividendo de JCP, mostra os pagamentos já anunciados e completa os pagamentos que faltam no histórico do Yahoo (com ajuste de bonificações e desdobramentos). Os retornos aparecem como variação do preço e como retorno total, com os proventos reinvestidos, como a "cotação ajustada". Para conferir à mão, use um site como o Investidor10: ele não entra no código, por não ter API pública.
- **Magic Number e meta de renda:** usa o último provento quando os pagamentos são regulares e a média de 12 meses quando não são (um banco que paga JCP mensal pequeno e extras grandes enganaria a conta).
- **ETFs de renda fixa dos EUA:** o rendimento aparece ao lado do juro do Tesouro americano de prazo parecido, só como informação, sem nota. O prazo é aproximado, pela categoria do fundo.
- **IR:** as regras não ficam fixas no código. Quando você escreve em português, o agente de contexto confirma os temas em fontes oficiais e cita o link.

### Instalação

```text
/plugin marketplace add gustavo-crtl/asset-analyst-skills
/plugin install asset-analyst@asset-analyst-skills
```

Requisito: **Python 3.10+** no PATH como `python3` ou `python`.

Opcional: defina `SEC_USER_AGENT` com o seu nome e e-mail (`Maria Silva maria@example.com`) para incluir os documentos oficiais da SEC nas ações dos EUA: data e link do último 10-K, 10-Q e prospecto, com receita e lucro. A SEC pede essa identificação, e o valor só é enviado a ela. Sem ele, a análise funciona como antes, com um aviso.

**Chat do Claude Desktop:** as skills rodam no Claude Code. Para o chat comum do Desktop, baixe o arquivo `.mcpb` nas [releases](https://github.com/gustavo-crtl/asset-analyst-skills/releases) e, no Claude Desktop, vá em Settings > Desktop app > Extensions (Manage) > Advanced settings > Install Extension e escolha o arquivo. É um servidor MCP local, só de leitura, com 6 ferramentas: análise, resumo rápido, comparação, dividendos, carteira e macro. A configuração manual está na seção em inglês. O servidor roda no seu computador, mas o chat vê o que as ferramentas devolvem, inclusive a carteira que você enviar.

### Carteira em CSV

Aceita cabeçalhos em português (`ativo`, `quantidade`, `preco_medio`, `valor`, `tipo`) e o formato do Excel brasileiro (`;` e vírgula decimal). Itens sem ticker, como CDB e reserva, usam `valor` em reais. Se a carteira estiver no Notion ou numa planilha e o Claude tiver um conector, a skill `portfolio` monta o CSV, mostra o mapeamento das colunas e espera sua confirmação.

### Segurança

Cada skill libera só um comando (`aa.py`) e a leitura dos próprios arquivos; o resto, inclusive a busca na web, pede sua aprovação. A verificação de certificados nunca é desligada. A carteira é lida no seu computador e nunca vai para buscas na web.

### Limitações

Os endpoints do Yahoo são públicos, mas não oficiais. O informe da CVM é mensal e chega cerca de 45 dias depois do fim do mês. Vacância, inquilinos e inadimplência de FIIs não estão em nenhuma API gratuita: o agente de contexto busca nos relatórios gerenciais. A taxa dos ETFs da B3 também vem da busca na web. Na carteira, o dólar vem do Banco Central e as outras moedas (euro, iene, libra...) dos pares de câmbio do Yahoo.

### Aviso

Ferramenta educacional de pesquisa. Não é recomendação de investimento e não substitui um profissional habilitado (Resolução CVM 20). Rentabilidade e proventos passados não garantem resultados futuros. Projeto independente, sem vínculo com Anthropic, B3, CVM, Banco Central, Yahoo, CoinGecko ou brapi.
