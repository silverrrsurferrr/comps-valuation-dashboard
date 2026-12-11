"""Valuation math for the comps dashboard (kept separate from the UI so it can be tested)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

DATA = Path(__file__).resolve().parent / "data"
RISK_FREE = 0.04  # annual, used for Sharpe ratio

MULTIPLES = {
    "EV / Revenue": ("ev", "Revenue"),
    "EV / EBITDA": ("ev", "EBITDA"),
    "P / E": ("equity", "Net Income"),
    "P / FCF": ("equity", "Free Cash Flow"),
}


def load():
    fund = pd.read_csv(DATA / "fundamentals.csv", dtype={"fiscal_year": str})
    prices = pd.read_csv(DATA / "prices.csv", index_col="date", parse_dates=True)
    universe = pd.read_csv(DATA / "universe.csv")
    meta = json.loads((DATA / "meta.json").read_text())
    return fund, prices, universe, meta


def wide(fund: pd.DataFrame) -> pd.DataFrame:
    """(ticker, fiscal_year) x metric table."""
    return fund.pivot_table(index=["ticker", "fiscal_year"], columns="metric", values="value")


def _safe_div(a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where((b > 0) & np.isfinite(a), a / b, np.nan)
    return out


def snapshot(fund: pd.DataFrame, prices: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """One row per company: latest fiscal year fundamentals + current trading multiples."""
    w = wide(fund)
    rows = []
    for ticker, grp in w.groupby(level=0):
        grp = grp.droplevel(0).sort_index()
        grp = grp[grp["Revenue"].notna()]
        if grp.empty or ticker not in prices.columns:
            continue
        cur = grp.iloc[-1].copy()
        # balance-sheet items can lag by a period on free data; take latest available
        for col in ("Total Debt", "Cash", "Minority Interest", "Shares Outstanding"):
            if pd.isna(cur.get(col)):
                s = w.loc[ticker][col].dropna() if col in w.columns else pd.Series(dtype=float)
                cur[col] = s.iloc[-1] if len(s) else (0.0 if col == "Minority Interest" else np.nan)
        rev = grp["Revenue"]
        growth = rev.iloc[-1] / rev.iloc[-2] - 1 if len(rev) >= 2 else np.nan
        cagr = (rev.iloc[-1] / rev.iloc[-4]) ** (1 / 3) - 1 if len(rev) >= 4 and rev.iloc[-4] > 0 else np.nan

        px = prices[ticker].dropna()
        price = px.iloc[-1]
        last_year = px[px.index >= px.index[-1] - pd.Timedelta(days=365)]
        shares = cur["Shares Outstanding"]
        live = universe.loc[universe["ticker"] == ticker, "current_shares"] if "current_shares" in universe else []
        if len(live) and pd.notna(live.iloc[0]) and live.iloc[0] > 0:
            shares = live.iloc[0]
        mcap = price * shares
        net_debt = cur["Total Debt"] - cur["Cash"]
        ev = mcap + net_debt + (cur.get("Minority Interest") or 0.0)
        rows.append({
            "ticker": ticker,
            "fiscal_year": grp.index[-1],
            "price": price,
            "low_52w": last_year.min(),
            "high_52w": last_year.max(),
            "shares": shares,
            "market_cap": mcap,
            "net_debt": net_debt,
            "minority": cur.get("Minority Interest") or 0.0,
            "ev": ev,
            "Revenue": cur["Revenue"],
            "EBITDA": cur.get("EBITDA"),
            "Net Income": cur.get("Net Income"),
            "Free Cash Flow": cur.get("Free Cash Flow"),
            "rev_growth": growth,
            "rev_cagr_3y": cagr,
            "gross_margin": cur.get("Gross Margin"),
            "ebitda_margin": cur.get("EBITDA Margin"),
            "net_margin": cur.get("Net Profit Margin"),
            "fcf_margin": cur.get("Free Cash Flow Margin"),
            "roic": cur.get("Return on Invested Capital"),
            "roe": cur.get("Return on Equity"),
            "net_debt_ebitda": net_debt / cur["EBITDA"] if cur.get("EBITDA", 0) > 0 else np.nan,
        })
    snap = pd.DataFrame(rows).merge(universe[["ticker", "company", "sector"]], on="ticker", how="left").set_index("ticker")
    snap["equity"] = snap["market_cap"]
    for name, (num, den) in MULTIPLES.items():
        snap[name] = _safe_div(snap[num], snap[den])
    snap["rule_of_40"] = snap["rev_growth"] + snap["fcf_margin"]
    return snap


def peer_stats(snap: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    d = snap[cols]
    return pd.DataFrame({
        "25th pct": d.quantile(0.25),
        "Median": d.median(),
        "Mean": d.mean(),
        "75th pct": d.quantile(0.75),
    }).T


def implied_prices(target: pd.Series, peers: pd.DataFrame) -> pd.DataFrame:
    """Apply peer 25th / median / 75th percentile multiples to the target's metrics."""
    out = []
    for name, (basis, metric) in MULTIPLES.items():
        mult = peers[name].dropna()
        value = target[metric]
        if len(mult) < 3 or not (value and value > 0):
            continue
        row = {"method": name, "metric_value": value}
        for label, q in (("low", 0.25), ("mid", 0.50), ("high", 0.75)):
            m = mult.quantile(q)
            implied = m * value
            if basis == "ev":
                implied = implied - target["net_debt"] - target["minority"]
            row[f"{label}_multiple"] = m
            row[label] = implied / target["shares"]
        out.append(row)
    out.append({
        "method": "52-week trading range", "metric_value": np.nan,
        "low": target["low_52w"], "mid": target["price"], "high": target["high_52w"],
    })
    return pd.DataFrame(out).set_index("method")


def regression_value(snap: pd.DataFrame, x: str, y: str) -> tuple[pd.DataFrame, tuple[float, float, float]]:
    """Fit y = a + b*x across peers; return fitted multiple and % premium/discount per company."""
    d = snap[[x, y, "company"]].replace([np.inf, -np.inf], np.nan).dropna()
    if len(d) < 4:
        return pd.DataFrame(), (np.nan, np.nan, np.nan)
    b, a = np.polyfit(d[x], d[y], 1)
    fitted = a + b * d[x]
    r2 = 1 - ((d[y] - fitted) ** 2).sum() / ((d[y] - d[y].mean()) ** 2).sum()
    # Rank on the gap in multiple turns; a % premium is unstable when the fitted multiple is near zero
    premium = np.where(fitted > 0.5, d[y] / fitted - 1, np.nan)
    d = d.assign(fitted=fitted, gap=d[y] - fitted, premium=premium)
    return d.sort_values("gap"), (a, b, r2)


def risk_metrics(prices: pd.DataFrame, tickers: list[str], years: int = 3) -> pd.DataFrame:
    start = prices.index[-1] - pd.DateOffset(years=years)
    p = prices.loc[prices.index >= start, tickers + ["SPY"]].dropna(how="all")
    rets = p.pct_change().dropna(how="all")
    spy = rets["SPY"]
    rows = {}
    for t in tickers:
        r = rets[t].dropna()
        s = p[t].dropna()
        if len(r) < 200:
            continue
        n_years = (s.index[-1] - s.index[0]).days / 365.25
        ann_ret = (s.iloc[-1] / s.iloc[0]) ** (1 / n_years) - 1
        vol = r.std() * np.sqrt(252)
        aligned = pd.concat([r, spy], axis=1).dropna()
        beta = aligned.cov().iloc[0, 1] / aligned.iloc[:, 1].var()
        dd = (s / s.cummax() - 1).min()
        rows[t] = {
            "Annual return": ann_ret, "Volatility": vol, "Beta vs S&P 500": beta,
            "Max drawdown": dd, "Sharpe ratio": (ann_ret - RISK_FREE) / vol,
        }
    return pd.DataFrame(rows).T


def history(fund: pd.DataFrame, ticker: str, metrics: list[str]) -> pd.DataFrame:
    w = wide(fund)
    if ticker not in w.index.get_level_values(0):
        return pd.DataFrame()
    h = w.loc[ticker].sort_index()
    return h[[m for m in metrics if m in h.columns]]
