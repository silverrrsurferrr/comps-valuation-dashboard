"""Build the data snapshot that powers the dashboard.

Pulls financial statements and prices with FinanceToolkit (Financial Modeling Prep
if FMP_API_KEY is set, otherwise its Yahoo Finance fallback), patches fields the
free sources leave blank, recomputes ratios with FinanceToolkit, and writes:

    data/fundamentals.csv   one row per ticker x fiscal year x metric
    data/prices.csv         daily closes (ticker columns + SPY benchmark)
    data/universe.csv       ticker, company, sector
    data/meta.json          as-of date and source notes

Run:  python scripts/build_dataset.py
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from financetoolkit import Toolkit

logging.getLogger("financetoolkit").setLevel(logging.ERROR)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
START = "2019-01-01"
API_KEY = os.environ.get("FMP_API_KEY", "")

UNIVERSE = {
    "Software": {
        "MSFT": "Microsoft", "ORCL": "Oracle", "CRM": "Salesforce", "ADBE": "Adobe",
        "NOW": "ServiceNow", "INTU": "Intuit", "WDAY": "Workday", "SNOW": "Snowflake",
        "PANW": "Palo Alto Networks", "ADSK": "Autodesk",
    },
    "Semiconductors": {
        "NVDA": "NVIDIA", "AMD": "AMD", "AVGO": "Broadcom", "INTC": "Intel",
        "QCOM": "Qualcomm", "TXN": "Texas Instruments", "MU": "Micron",
        "ADI": "Analog Devices", "MRVL": "Marvell", "AMAT": "Applied Materials",
    },
    "Retail": {
        "WMT": "Walmart", "COST": "Costco", "TGT": "Target", "HD": "Home Depot",
        "LOW": "Lowe's", "TJX": "TJX Companies", "DG": "Dollar General",
        "DLTR": "Dollar Tree", "BBY": "Best Buy", "ROST": "Ross Stores",
    },
    "Pharma & Biotech": {
        "LLY": "Eli Lilly", "JNJ": "Johnson & Johnson", "ABBV": "AbbVie", "MRK": "Merck",
        "PFE": "Pfizer", "BMY": "Bristol-Myers Squibb", "AMGN": "Amgen",
        "GILD": "Gilead", "VRTX": "Vertex", "REGN": "Regeneron",
    },
    "Industrials": {
        "CAT": "Caterpillar", "DE": "Deere", "HON": "Honeywell", "GE": "GE Aerospace",
        "MMM": "3M", "ETN": "Eaton", "EMR": "Emerson", "ITW": "Illinois Tool Works",
        "PH": "Parker-Hannifin", "ROK": "Rockwell Automation",
    },
    "Restaurants": {
        "MCD": "McDonald's", "SBUX": "Starbucks", "CMG": "Chipotle", "YUM": "Yum! Brands",
        "DRI": "Darden", "QSR": "Restaurant Brands", "DPZ": "Domino's",
        "TXRH": "Texas Roadhouse", "WING": "Wingstop", "CAVA": "CAVA Group",
    },
}

# Statement rows kept for valuation math (row name in FinanceToolkit -> our name)
STATEMENT_ROWS = {
    "income": {
        "Revenue": "Revenue", "Gross Profit": "Gross Profit", "Operating Income": "Operating Income",
        "EBITDA": "EBITDA", "Net Income": "Net Income",
    },
    "balance": {
        "Total Debt": "Total Debt", "Cash and Short Term Investments": "Cash",
        "Minority Interest": "Minority Interest", "Ordinary Shares Number": "Shares Outstanding",
        "Total Equity": "Total Equity",
    },
    "cash": {
        "Free Cash Flow": "Free Cash Flow", "Capital Expenditure": "Capex",
        "Operating Cash Flow": "Operating Cash Flow",
    },
}

# Ratios recomputed by FinanceToolkit on the patched statements
RATIO_ROWS = [
    "Gross Margin", "Operating Margin", "EBITDA Margin", "Net Profit Margin",
    "Free Cash Flow Margin", "Return on Invested Capital", "Return on Equity",
    "Return on Assets", "Net-Debt to EBITDA Ratio", "Debt-to-Equity Ratio",
    "Current Ratio", "Interest Coverage Ratio", "Asset Turnover Ratio",
]


def _fill(df: pd.DataFrame, target: str, *sources: str) -> pd.DataFrame:
    """Fill blanks in `target` from the first available source rows, per ticker."""
    for ticker in df.index.get_level_values(0).unique():
        if (ticker, target) not in df.index:
            df.loc[(ticker, target), :] = np.nan
        for src in sources:
            if (ticker, src) in df.index:
                df.loc[(ticker, target)] = df.loc[(ticker, target)].fillna(df.loc[(ticker, src)])
    return df.sort_index()


def _fill_from_sum(df: pd.DataFrame, target: str, a: str, b_df: pd.DataFrame, b: str) -> pd.DataFrame:
    """target = a (from df) + b (from b_df), only where target is still blank."""
    for ticker in df.index.get_level_values(0).unique():
        if (ticker, a) in df.index and (ticker, b) in b_df.index:
            est = df.loc[(ticker, a)] + b_df.loc[(ticker, b)].reindex(df.columns)
            df.loc[(ticker, target)] = df.loc[(ticker, target)].fillna(est)
    return df


def fetch_sector(tickers: list[str], attempts: int = 3):
    for attempt in range(1, attempts + 1):
        try:
            tk = Toolkit(tickers, api_key=API_KEY, start_date=START, progress_bar=False)
            inc = tk.get_income_statement().copy()
            bal = tk.get_balance_sheet_statement().copy()
            cash = tk.get_cash_flow_statement().copy()
            hist = tk.get_historical_data()
            return inc, bal, cash, hist
        except Exception as exc:  # network hiccups, rate limits
            print(f"  attempt {attempt} failed: {exc!r}")
            time.sleep(10 * attempt)
    raise RuntimeError(f"Could not fetch {tickers}")


def build_sector(sector: str, names: dict[str, str]):
    tickers = list(names)
    print(f"{sector}: fetching {len(tickers)} tickers")
    inc, bal, cash, hist = fetch_sector(tickers)

    # Patch fields the free data source leaves blank
    inc = _fill(inc, "Revenue", "Operating Revenue", "Total Revenue")
    inc = _fill(inc, "EBITDA", "Normalized EBITDA")
    inc = _fill(inc, "EBIT", "Operating Income")
    inc = _fill_from_sum(inc, "EBITDA", "EBIT", cash, "Depreciation and Amortization")
    inc = _fill(inc, "Weighted Average Shares", "Weighted Average Shares Diluted")
    inc = _fill(inc, "Weighted Average Shares Diluted", "Weighted Average Shares")
    if "Ordinary Shares Number" in bal.index.get_level_values(1):
        shares = bal.xs("Ordinary Shares Number", level=1).reindex(columns=inc.columns)
        for t in shares.index:
            for row in ("Weighted Average Shares", "Weighted Average Shares Diluted"):
                inc.loc[(t, row)] = inc.loc[(t, row)].fillna(shares.loc[t])
    bal = _fill(bal, "Cash and Short Term Investments", "Cash and Cash Equivalents")
    bal = _fill(bal, "Minority Interest")
    bal.loc[bal.index.get_level_values(1) == "Minority Interest"] = (
        bal.loc[bal.index.get_level_values(1) == "Minority Interest"].fillna(0)
    )
    cash = _fill(cash, "Free Cash Flow")
    for t in cash.index.get_level_values(0).unique():
        if (t, "Operating Cash Flow") in cash.index and (t, "Capital Expenditure") in cash.index:
            est = cash.loc[(t, "Operating Cash Flow")] + cash.loc[(t, "Capital Expenditure")]
            cash.loc[(t, "Free Cash Flow")] = cash.loc[(t, "Free Cash Flow")].fillna(est)

    # Recompute ratios on the patched statements
    tk2 = Toolkit(
        tickers, api_key=API_KEY, start_date=START, progress_bar=False,
        income=inc, balance=bal, cash=cash, historical=hist,
    )
    ratios = tk2.ratios.collect_all_ratios()

    rows = []

    def collect(df: pd.DataFrame, mapping: dict[str, str] | list[str]):
        items = mapping.items() if isinstance(mapping, dict) else [(m, m) for m in mapping]
        for src, name in items:
            if src not in df.index.get_level_values(1):
                continue
            block = df.xs(src, level=1)
            for t, series in block.iterrows():
                for year, val in series.items():
                    if pd.notna(val) and np.isfinite(val):
                        rows.append((t, str(year), name, float(val)))

    collect(inc, STATEMENT_ROWS["income"])
    collect(bal, STATEMENT_ROWS["balance"])
    collect(cash, STATEMENT_ROWS["cash"])
    collect(ratios, RATIO_ROWS)

    closes = hist["Adj Close"] if "Adj Close" in hist.columns.get_level_values(0) else hist["Close"]
    return rows, closes


def current_shares(ticker: str) -> float:
    """Latest shares outstanding (more current than the last annual balance sheet)."""
    try:
        import yfinance as yf

        return float(yf.Ticker(ticker).fast_info.get("shares") or np.nan)
    except Exception:
        return np.nan


def main():
    DATA.mkdir(exist_ok=True)
    all_rows, price_frames, universe = [], [], []
    for sector, names in UNIVERSE.items():
        rows, closes = build_sector(sector, names)
        all_rows += rows
        price_frames.append(closes)
        universe += [(t, n, sector) for t, n in names.items()]
        time.sleep(3)

    fund = pd.DataFrame(all_rows, columns=["ticker", "fiscal_year", "metric", "value"])
    fund.to_csv(DATA / "fundamentals.csv", index=False)

    prices = pd.concat(price_frames, axis=1)
    bench = prices["Benchmark"].iloc[:, 0] if isinstance(prices["Benchmark"], pd.DataFrame) else prices["Benchmark"]
    prices = prices.drop(columns="Benchmark")
    prices = prices.loc[:, ~prices.columns.duplicated()]
    prices["SPY"] = bench
    prices.index = pd.to_datetime(prices.index.astype(str))
    prices.round(4).to_csv(DATA / "prices.csv", index_label="date")

    uni = pd.DataFrame(universe, columns=["ticker", "company", "sector"])
    uni["current_shares"] = [current_shares(t) for t in uni["ticker"]]
    uni.to_csv(DATA / "universe.csv", index=False)

    meta = {
        "as_of": str(prices.index.max().date()),
        "built_on": str(date.today()),
        "source": "Financial Modeling Prep" if API_KEY else "Yahoo Finance via FinanceToolkit",
        "tickers": len(universe),
    }
    (DATA / "meta.json").write_text(json.dumps(meta, indent=2))
    print("done:", meta, "| fundamentals rows:", len(fund))


if __name__ == "__main__":
    main()
