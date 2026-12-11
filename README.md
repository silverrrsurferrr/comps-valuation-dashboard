# Comparable Company Analysis Dashboard

**An interactive trading-comps tool that values any of 60 large-cap US companies against its peers and turns peer multiples into an implied share price.**

**[▶ Open the live app](https://comps-valuation-dashboard.streamlit.app)** · Built with Python, Streamlit, Plotly and [FinanceToolkit](https://github.com/JerBouma/FinanceToolkit)

![Comps table](docs/comps-table.png)

---

## Executive summary

**Business question.** *Is a company cheap or expensive relative to its peers, and what share price do peer valuations imply?*

Analysts answer this with trading comparables ("comps"): a peer table, summary statistics and a football-field chart. The work is usually rebuilt by hand in Excel for each deal. This dashboard automates it for 60 companies across six sectors: pick a sector, adjust the peer set and choose a target, and the comps table, relative-value regression and implied valuation update together.

**Key findings** (prices as of 11 Dec 2026, latest reported fiscal year):

1. **Software is the year's outlier: priced for decline despite strong growth.** The median software stock fell **31%** over the past year while every other sector in the sample rose. At **16.1x EV/EBITDA**, software now trades at the second-lowest median multiple of the six sectors, despite the second-highest median revenue growth (**18%**). Adobe (8.2x EV/EBITDA, 41% FCF margin), Intuit (10.1x) and Salesforce (11.6x) trade at multiples usually associated with ex-growth businesses. *Interpretation:* the market is discounting a risk the trailing financials don't yet show, most plausibly AI disruption of seat-based software pricing.
2. **What investors pay for depends on the sector.** Revenue growth explains **89%** of the variation in EV/Revenue across pharma & biotech and **60%** across software. In restaurants it explains **0%**, and in retail only 22%. There, **EBITDA margin** explains **65%** and **72%** respectively. The practical lesson: benchmark a restaurant or retailer on profitability and a drug or software company on growth.
3. **Semiconductor valuations are disconnected from trailing fundamentals.** Neither growth nor margin explains semis multiples (R² ≤ 0.04). Micron grew revenue 256% at an 82% EBITDA margin yet trades at 6.2x revenue, while Broadcom trades at 27x. The market is pricing durability of the AI cycle, not last year's results, so trailing comps carry the least weight in this sector.
4. **Worked example: Microsoft.** Software peer multiples imply a blended **$233–$473** per share (midpoint **$365**) against a $441.51 share price. Microsoft trades at a **71% premium** to peers on EV/Revenue but a **6% discount** on EV/EBITDA and **19% discount** on P/E. Its 58% EBITDA margin explains the gap, so EV/EBITDA is the fairer lens.

| Sector (10 companies each) | EV / Revenue | EV / EBITDA | P / E | Revenue growth | EBITDA margin | ROIC | 1-yr share return |
|---|---|---|---|---|---|---|---|
| Semiconductors | 14.4x | 27.5x | 50.3x | 20% | 38% | 18% | +30% |
| Restaurants | 4.6x | 20.5x | 30.2x | 9% | 20% | 18% | +17% |
| Industrials | 5.1x | 19.6x | 30.4x | 7% | 23% | 15% | +12% |
| Pharma & Biotech | 7.6x | 18.3x | 24.4x | 4% | 38% | 17% | +37% |
| Software | 6.1x | 16.1x | 24.5x | 18% | 27% | 11% | −31% |
| Retail | 1.6x | 15.5x | 23.2x | 5% | 10% | 17% | +8% |

*Sector medians. Multiples use current enterprise value and the latest reported fiscal year.*

---

## What the tool does

| Tab | What it answers | How |
|---|---|---|
| **Comps table** | How does the target stack up on size, growth, margins, returns and multiples? | Formatted peer table with 25th percentile, median, mean and 75th percentile rows; CSV export |
| **Relative value** | Is a high multiple justified by fundamentals? | Regresses any multiple on a chosen driver (growth, margin, ROIC, Rule of 40), plots a fair-value line and ranks each company's gap to it |
| **Implied valuation** | What share price do peers imply? | Football-field chart applying peer 25th–75th percentile EV/Revenue, EV/EBITDA, P/E and P/FCF to the target, bridged from enterprise value to equity value per share, alongside the 52-week trading range |
| **Company deep dive** | Is performance improving and how risky is the stock? | Revenue, EBITDA and FCF trend; margin and ROIC vs peer median; 3-year price performance vs peers and the S&P 500; beta, volatility, drawdown and Sharpe ratio |
| **Methodology** | How are the numbers built? | Formula table, data notes and limitations |

The peer set is fully editable: drop a company, or add peers from other sectors (for example, benchmark a semiconductor company against software peers).

![Relative value](docs/relative-value.png)
![Football field](docs/football-field.png)
![Deep dive](docs/deep-dive.png)

---

## Approach

1. **Data.** `scripts/build_dataset.py` pulls five years of income statements, balance sheets, cash flow statements and daily prices for 60 companies with FinanceToolkit. It uses Financial Modeling Prep when an API key is provided, otherwise Yahoo Finance.
2. **Cleaning.** Free data leaves key line items blank, for example *Revenue* (reported as *Operating Revenue*), *EBITDA* and share counts. The script fills each from its accounting equivalent: EBITDA = normalized EBITDA, otherwise EBIT plus D&A. FinanceToolkit then recomputes margins, ROIC and leverage ratios on the corrected statements.
3. **Validation.** Share counts were cross-checked against a second source; buyback-heavy names (Salesforce, Workday) differed by up to 17%, so market cap now uses current shares outstanding. Prices were screened for unadjusted stock splits. Unit tests check the EV bridge, the implied-price math (a target valued at its own multiple must return its own price) and the handling of negative denominators.
4. **Valuation.**
   * Enterprise value = market cap + total debt − cash − minority interest
   * Implied price (EV methods) = (peer multiple × target metric − net debt − minority interest) ÷ shares
   * Medians rather than means, because one outlier (Palo Alto Networks at 1,200x GAAP P/E) can distort an average

## Limitations

* **Latest fiscal year, not LTM or forward estimates.** Professional comps typically use next-twelve-month consensus estimates, which require a paid data feed. Fiscal year-ends differ (retailers close in January).
* **GAAP as reported.** One-off charges (acquired IPR&D at AbbVie, for example) depress earnings and inflate P/E. EV/EBITDA is less affected.
* **Banks and insurers are excluded** because EV-based multiples are not meaningful for them.
* For education and portfolio demonstration; **not investment advice.**

---

## Run it locally

```bash
git clone https://github.com/silverrrsurferrr/comps-valuation-dashboard.git
cd comps-valuation-dashboard
pip install -r requirements.txt
streamlit run app.py
```

Refresh the data snapshot. Optional: set `FMP_API_KEY` for Financial Modeling Prep data.

```bash
pip install -r scripts/requirements-build.txt
python scripts/build_dataset.py
```

Run the tests: `pip install pytest && pytest`

## Project structure

```
app.py                     Streamlit UI (five tabs)
comps.py                   valuation math: snapshot, peer stats, implied prices, regression, risk
scripts/build_dataset.py   data pipeline (FinanceToolkit → cleaned CSV snapshot)
data/                      snapshot used by the app (fundamentals, prices, universe, metadata)
tests/test_comps.py        unit tests for the valuation math
```

## Skills demonstrated

Trading comparables and EV-to-equity bridges · financial statement analysis · regression-based relative valuation · data cleaning and validation of third-party financial data · Python (pandas, NumPy) · data visualization (Plotly) · deploying an interactive analytics product
