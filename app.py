"""Comparable Company Analysis dashboard."""

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import comps

st.set_page_config(page_title="Comps Valuation Dashboard", page_icon="📊", layout="wide")

NAVY, TEAL, GREY, RED = "#1f3b73", "#2a9d8f", "#8d99ae", "#c8553d"


@st.cache_data
def get_data():
    fund, prices, universe, meta = comps.load()
    snap = comps.snapshot(fund, prices, universe)
    return fund, prices, universe, meta, snap


fund, prices, universe, meta, snap = get_data()


def md(text):
    """Markdown with literal dollar signs (Streamlit treats $...$ as LaTeX)."""
    st.markdown(text.replace("$", "\\$"))


def bn(x):
    return "n/a" if pd.isna(x) else f"${x / 1e9:,.1f}B"


def mult(x):
    return "n/a" if pd.isna(x) else f"{x:,.1f}x"


def pct(x):
    return "n/a" if pd.isna(x) else f"{x:+.0%}"


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Peer set")
    sectors = sorted(snap["sector"].unique())
    sector = st.selectbox("Sector", sectors, index=sectors.index("Software"))
    in_sector = snap[snap["sector"] == sector].sort_values("market_cap", ascending=False)
    labels = {t: f"{r.company} ({t})" for t, r in snap.iterrows()}
    peers_sel = st.multiselect(
        "Companies in the peer set", in_sector.index.tolist(),
        default=in_sector.index.tolist(), format_func=labels.get,
    )
    others = st.multiselect(
        "Add companies from other sectors", snap.index.difference(in_sector.index).tolist(),
        format_func=labels.get,
    )
    peer_set = peers_sel + others
    if len(peer_set) < 4:
        st.warning("Pick at least 4 companies for meaningful peer statistics.")
        st.stop()
    target = st.selectbox("Target company to value", peer_set, format_func=labels.get)
    st.divider()
    st.caption(
        f"Prices as of **{meta['as_of']}**. Fundamentals: latest reported fiscal year. "
        f"Source: {meta['source']}. Not investment advice."
    )

peers = snap.loc[peer_set]
peers_ex = peers.drop(target)
t = snap.loc[target]

# ---------------------------------------------------------------- header
st.title("Comparable Company Analysis")
st.markdown(
    f"How is **{t.company}** valued against its peers, and what share price do peer multiples imply? "
    f"Peer set: **{len(peer_set)} companies** ({sector}{' + others' if others else ''})."
)

med = peers_ex[list(comps.MULTIPLES)].median()
c = st.columns(5)
c[0].metric("Share price", f"${t.price:,.2f}", help="Latest close in the data snapshot")
c[1].metric("Enterprise value", bn(t.ev))
for i, m in enumerate(["EV / Revenue", "EV / EBITDA", "P / E"], start=2):
    prem = t[m] / med[m] - 1 if pd.notna(t[m]) and med[m] > 0 else np.nan
    c[i].metric(
        m, mult(t[m]), f"{pct(prem)} vs peer median" if pd.notna(prem) else None,
        delta_color="inverse", help=f"Peer median (excluding target): {mult(med[m])}",
    )

tab_table, tab_rel, tab_val, tab_co, tab_method = st.tabs(
    ["Comps table", "Relative value", "Implied valuation", "Company deep dive", "Methodology"]
)

# ---------------------------------------------------------------- comps table
with tab_table:
    view = peers.copy()
    view["Company"] = view["company"]
    cols = {
        "Company": "Company", "fiscal_year": "FY", "market_cap": "Market cap ($B)", "ev": "EV ($B)",
        "Revenue": "Revenue ($B)", "rev_growth": "Rev growth", "rev_cagr_3y": "3-yr CAGR",
        "gross_margin": "Gross margin", "ebitda_margin": "EBITDA margin", "fcf_margin": "FCF margin",
        "roic": "ROIC", "net_debt_ebitda": "Net debt / EBITDA",
        "EV / Revenue": "EV / Revenue", "EV / EBITDA": "EV / EBITDA", "P / E": "P / E", "P / FCF": "P / FCF",
    }
    table = view[list(cols)].rename(columns=cols).sort_values("Market cap ($B)", ascending=False)
    for col in ("Market cap ($B)", "EV ($B)", "Revenue ($B)"):
        table[col] = table[col] / 1e9
    pct_cols = ["Rev growth", "3-yr CAGR", "Gross margin", "EBITDA margin", "FCF margin", "ROIC"]
    for col in pct_cols:
        table[col] = table[col] * 100
    cfg = {col: st.column_config.NumberColumn(format="%.1f%%") for col in pct_cols}
    cfg |= {col: st.column_config.NumberColumn(format="$%.1f") for col in ("Market cap ($B)", "EV ($B)", "Revenue ($B)")}
    cfg |= {col: st.column_config.NumberColumn(format="%.1fx") for col in
            ("Net debt / EBITDA", "EV / Revenue", "EV / EBITDA", "P / E", "P / FCF")}

    def highlight(row):
        return ["background-color: rgba(42,157,143,0.15)" if row.name == target else "" for _ in row]

    st.dataframe(table.style.apply(highlight, axis=1), column_config=cfg, width="stretch", height=420)

    st.subheader("Peer statistics (excluding target)")
    stat_cols = [c for c in table.columns if c not in ("Company", "FY")]
    stats = table.drop(index=target)[stat_cols]
    summary = pd.DataFrame({
        "25th percentile": stats.quantile(0.25), "Median": stats.median(),
        "Mean": stats.mean(), "75th percentile": stats.quantile(0.75),
        target: table.loc[target, stat_cols].astype(float),
    }).T
    st.dataframe(summary, column_config=cfg, width="stretch")
    st.caption(
        "Multiples are blank (n/m) where the denominator is zero or negative. Medians are used for "
        "valuation because one outlier can pull a mean far from the typical peer."
    )
    st.download_button("Download comps table (CSV)", table.to_csv().encode(), f"comps_{sector.lower()}.csv")

# ---------------------------------------------------------------- relative value
with tab_rel:
    st.markdown(
        "A high multiple is only expensive if growth or profitability doesn't justify it. Here a "
        "regression across the peer set sets a *fair* multiple for each company's fundamentals; "
        "companies below the line trade at a discount to what peers imply."
    )
    drivers = {
        "Revenue growth": "rev_growth", "3-yr revenue CAGR": "rev_cagr_3y", "EBITDA margin": "ebitda_margin",
        "FCF margin": "fcf_margin", "ROIC": "roic", "Rule of 40 (growth + FCF margin)": "rule_of_40",
    }
    a1, a2 = st.columns(2)
    xlab = a1.selectbox("Fundamental driver (x-axis)", list(drivers), index=0)
    ylab = a2.selectbox("Valuation multiple (y-axis)", ["EV / Revenue", "EV / EBITDA", "P / E"], index=0)
    x = drivers[xlab]
    fit, (a, b, r2) = comps.regression_value(peers, x, ylab)
    if fit.empty:
        st.info("Not enough companies with positive values for this combination.")
    else:
        fig = px.scatter(
            fit.reset_index(), x=x, y=ylab, text="ticker", hover_name="company",
            size=peers.loc[fit.index, "market_cap"].values, size_max=40,
            color=np.where(fit.index == target, "Target", "Peer"),
            color_discrete_map={"Target": TEAL, "Peer": NAVY},
        )
        xs = np.linspace(fit[x].min(), fit[x].max(), 50)
        fig.add_trace(go.Scatter(x=xs, y=a + b * xs, mode="lines", name=f"Fair-value line (R² = {r2:.2f})",
                                 line=dict(color=GREY, dash="dash")))
        fig.update_traces(textposition="top center", selector=dict(mode="markers+text"))
        fig.update_layout(xaxis_tickformat=".0%", xaxis_title=xlab, yaxis_title=f"{ylab} (x)",
                          height=500, legend_title=None, margin=dict(t=20))
        st.plotly_chart(fig, width="stretch")

        cheap, rich = fit.iloc[0], fit.iloc[-1]
        md(
            f"**Read-out.** Across this peer set, {xlab.lower()} explains **{r2:.0%}** of the variation in "
            f"{ylab}. **{cheap.company}** screens cheapest: it trades at **{cheap[ylab]:.1f}x** against a fair "
            f"**{cheap.fitted:.1f}x** for its {xlab.lower()}. **{rich.company}** screens richest at "
            f"**{rich[ylab]:.1f}x** against a fair **{rich.fitted:.1f}x**. "
            + ("A low R² means the market is pricing something else (scale, risk, mix), so treat the "
               "ranking as a screen, not a verdict." if r2 < 0.3 else "")
        )
        res = fit[["company", x, ylab, "fitted", "gap", "premium"]].rename(columns={
            "company": "Company", x: xlab, ylab: f"Actual {ylab}", "fitted": f"Fair {ylab}",
            "gap": "Gap (turns)", "premium": "Premium / (discount)"})
        res[xlab] *= 100
        res["Premium / (discount)"] *= 100
        st.dataframe(res, width="stretch", column_config={
            xlab: st.column_config.NumberColumn(format="%.1f%%"),
            f"Actual {ylab}": st.column_config.NumberColumn(format="%.1fx"),
            f"Fair {ylab}": st.column_config.NumberColumn(format="%.1fx"),
            "Gap (turns)": st.column_config.NumberColumn(format="%+.1fx"),
            "Premium / (discount)": st.column_config.NumberColumn(format="%+.0f%%"),
        })
        st.caption("Ranked by the gap between actual and fair multiple. The % premium is left blank where the fair multiple is below 0.5x.")

# ---------------------------------------------------------------- implied valuation
with tab_val:
    st.markdown(
        f"Football field for **{t.company}**: each bar applies the peer group's 25th–75th percentile "
        "multiple to the target's own fundamentals and converts the result to a price per share "
        "(EV-based methods subtract net debt and minority interest)."
    )
    imp = comps.implied_prices(t, peers_ex)
    order = imp.index[::-1]
    fig = go.Figure()
    fig.add_trace(go.Bar(
        y=order, x=(imp.loc[order, "high"] - imp.loc[order, "low"]), base=imp.loc[order, "low"],
        orientation="h", marker_color=[GREY if i == "52-week trading range" else NAVY for i in order],
        hovertemplate="%{y}<br>$%{base:,.0f} – $%{x:,.0f} range<extra></extra>", showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        y=order, x=imp.loc[order, "mid"], mode="markers", marker=dict(color="white", size=10, line=dict(color="black", width=1)),
        name="Median multiple", hovertemplate="$%{x:,.2f}<extra>median</extra>",
    ))
    for i, row in imp.loc[order].iterrows():
        fig.add_annotation(y=i, x=row["low"], text=f"${row['low']:,.0f}", showarrow=False, xanchor="right", xshift=-6)
        fig.add_annotation(y=i, x=row["high"], text=f"${row['high']:,.0f}", showarrow=False, xanchor="left", xshift=6)
    fig.add_vline(x=t.price, line=dict(color=RED, width=2, dash="dot"),
                  annotation_text=f"Current ${t.price:,.2f}", annotation_position="top")
    fig.update_layout(height=380, xaxis_title="Implied price per share ($)", margin=dict(t=40, l=10), legend=dict(orientation="h"))
    st.plotly_chart(fig, width="stretch")

    methods = imp.drop(index="52-week trading range")
    if not methods.empty:
        lo, mid, hi = methods["low"].median(), methods["mid"].median(), methods["high"].median()
        updown = mid / t.price - 1
        md(
            f"**Read-out.** Blending the multiple-based methods, peers imply **${lo:,.0f}–${hi:,.0f}** per share "
            f"(midpoint **${mid:,.0f}**), versus a current price of **${t.price:,.2f}**, so the stock trades "
            f"**{abs(updown):.0%} {'below' if updown > 0 else 'above'}** the peer-implied midpoint."
        )
        show = methods[["metric_value", "low_multiple", "mid_multiple", "high_multiple", "low", "mid", "high"]].copy()
        show["metric_value"] /= 1e9
        show.columns = ["Target metric ($B)", "25th pct multiple", "Median multiple", "75th pct multiple",
                        "Low $/sh", "Mid $/sh", "High $/sh"]
        st.dataframe(show, width="stretch", column_config={
            "Target metric ($B)": st.column_config.NumberColumn(format="$%.2f"),
            **{c: st.column_config.NumberColumn(format="%.1fx") for c in show.columns[1:4]},
            **{c: st.column_config.NumberColumn(format="$%.2f") for c in show.columns[4:]},
        })
    st.caption("A method is skipped when the target's metric is negative or fewer than three peers have a meaningful multiple.")

# ---------------------------------------------------------------- deep dive
with tab_co:
    st.subheader(f"{t.company}: fundamentals vs peers")
    hist = comps.history(fund, target, ["Revenue", "EBITDA", "Free Cash Flow", "Gross Margin", "EBITDA Margin",
                                        "Free Cash Flow Margin", "Return on Invested Capital"])
    hist = hist[hist["Revenue"].notna()] if "Revenue" in hist else hist
    l, r = st.columns(2)
    if not hist.empty:
        bars = hist[["Revenue", "EBITDA", "Free Cash Flow"]].div(1e9).reset_index().melt(
            id_vars="fiscal_year", var_name="Metric", value_name="$B")
        fig = px.bar(bars, x="fiscal_year", y="$B", color="Metric", barmode="group",
                     color_discrete_sequence=[NAVY, TEAL, GREY])
        fig.update_layout(title="Revenue, EBITDA and free cash flow ($B)", xaxis_title="Fiscal year", height=380, legend_title=None)
        l.plotly_chart(fig, width="stretch")

        peer_hist = comps.wide(fund).loc[peers_ex.index]
        peer_med = peer_hist.groupby(level=1)[["EBITDA Margin", "Return on Invested Capital"]].median()
        lines = go.Figure()
        for m, colr in (("EBITDA Margin", NAVY), ("Return on Invested Capital", TEAL)):
            lines.add_trace(go.Scatter(x=hist.index, y=hist[m], name=f"{target} {m}", line=dict(color=colr, width=3)))
            pm = peer_med[m].reindex(hist.index)
            lines.add_trace(go.Scatter(x=pm.index, y=pm, name=f"Peer median {m}", line=dict(color=colr, dash="dot")))
        lines.update_layout(title="Margins and returns vs peer median", yaxis_tickformat=".0%", height=380,
                            xaxis_title="Fiscal year", legend=dict(orientation="h", y=-0.25))
        r.plotly_chart(lines, width="stretch")

    st.subheader("Share price performance and risk (3 years)")
    start = prices.index[-1] - pd.DateOffset(years=3)
    p = prices.loc[prices.index >= start]
    perf = pd.DataFrame({
        target: p[target] / p[target].dropna().iloc[0] * 100,
        "Peer average": (p[peers_ex.index] / p[peers_ex.index].bfill().iloc[0] * 100).mean(axis=1),
        "S&P 500 (SPY)": p["SPY"] / p["SPY"].iloc[0] * 100,
    })
    fig = px.line(perf, color_discrete_sequence=[TEAL, NAVY, GREY])
    fig.update_layout(yaxis_title="Indexed to 100", xaxis_title=None, legend_title=None, height=380)
    st.plotly_chart(fig, width="stretch")

    risk = comps.risk_metrics(prices, peer_set)
    if target in risk.index:
        rk = pd.concat([risk.loc[[target]], risk.drop(index=target, errors="ignore").median().to_frame("Peer median").T])
        rk[["Annual return", "Volatility", "Max drawdown"]] *= 100
        st.dataframe(rk, width="stretch", column_config={
            "Annual return": st.column_config.NumberColumn(format="%.1f%%"),
            "Volatility": st.column_config.NumberColumn(format="%.1f%%"),
            "Max drawdown": st.column_config.NumberColumn(format="%.1f%%"),
            "Beta vs S&P 500": st.column_config.NumberColumn(format="%.2f"),
            "Sharpe ratio": st.column_config.NumberColumn(format="%.2f"),
        })
        st.caption(f"Sharpe ratio uses a {comps.RISK_FREE:.0%} risk-free rate. Beta from daily returns against SPY.")

# ---------------------------------------------------------------- methodology
with tab_method:
    st.markdown(f"""
### How the numbers are built

| Item | Definition |
|---|---|
| **Market cap** | Latest share price × current shares outstanding (falls back to the latest balance sheet) |
| **Enterprise value (EV)** | Market cap + total debt − cash & short-term investments + minority interest |
| **EV / Revenue, EV / EBITDA** | EV ÷ latest fiscal-year revenue or EBITDA |
| **P / E, P / FCF** | Market cap ÷ latest fiscal-year net income or free cash flow |
| **Revenue growth / 3-yr CAGR** | Year-over-year and compound annual growth of reported revenue |
| **Margins, ROIC, ROE** | Computed by [FinanceToolkit](https://github.com/JerBouma/FinanceToolkit) from the financial statements |
| **Implied price (EV methods)** | (peer multiple × target metric − net debt − minority interest) ÷ shares |
| **Implied price (equity methods)** | peer multiple × target metric ÷ shares |
| **Fair-value line** | Ordinary least squares fit of multiple on the chosen driver across the peer set |

### Data
* **{meta['tickers']} US-listed companies** across six sectors; prices as of **{meta['as_of']}**.
* Financial statements and prices are pulled with FinanceToolkit ({meta['source']}). Fields the free
  source leaves blank (for example revenue, EBITDA and share counts) are filled from equivalent line
  items before ratios are recomputed. See `scripts/build_dataset.py`.
* The snapshot is stored in the repository so the app loads instantly and works without API keys.

### Limitations
* Uses the **latest reported fiscal year**, not trailing twelve months or forward estimates. Fiscal
  year-ends differ across companies (for example retailers end in January).
* Figures are **GAAP as reported**: one-off charges (acquired R&D, impairments) can depress earnings and inflate P / E.
* Banks and insurers are excluded because EV-based multiples are not meaningful for them.
* Total debt includes lease liabilities as reported by the data source.
* For education and portfolio demonstration only; **not investment advice**.
""")
