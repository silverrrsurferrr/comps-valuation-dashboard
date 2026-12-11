import numpy as np
import pandas as pd
import pytest

import comps


@pytest.fixture(scope="module")
def data():
    fund, prices, universe, meta = comps.load()
    return fund, prices, universe, comps.snapshot(fund, prices, universe)


def test_snapshot_covers_universe(data):
    _, _, universe, snap = data
    assert len(snap) == len(universe)
    assert snap[["price", "market_cap", "ev", "Revenue"]].notna().all().all()


def test_enterprise_value_bridge(data):
    *_, snap = data
    bridge = snap["market_cap"] + snap["net_debt"] + snap["minority"]
    assert np.allclose(snap["ev"], bridge)


def test_negative_denominators_give_no_multiple():
    df = pd.DataFrame({"ev": [100.0, 100.0], "EBITDA": [10.0, -5.0]})
    out = comps._safe_div(df["ev"], df["EBITDA"])
    assert out[0] == 10 and np.isnan(out[1])


def test_implied_price_at_own_multiple_returns_current_price():
    target = pd.Series({
        "Revenue": 1_000.0, "EBITDA": 200.0, "Net Income": 100.0, "Free Cash Flow": 80.0,
        "net_debt": 300.0, "minority": 0.0, "shares": 10.0, "price": 170.0,
        "low_52w": 150.0, "high_52w": 200.0,
    })
    # EV = 170*10 + 300 = 2,000 -> EV/EBITDA 10x, EV/Revenue 2x, P/E 17x, P/FCF 21.25x
    peers = pd.DataFrame({"EV / Revenue": [2.0] * 5, "EV / EBITDA": [10.0] * 5,
                          "P / E": [17.0] * 5, "P / FCF": [21.25] * 5})
    imp = comps.implied_prices(target, peers)
    for method in comps.MULTIPLES:
        assert imp.loc[method, "mid"] == pytest.approx(170.0)


def test_regression_ranks_by_gap():
    snap = pd.DataFrame({"g": [0.1, 0.2, 0.3, 0.4, 0.5], "m": [2.0, 4.5, 6.0, 7.0, 10.0],
                         "company": list("ABCDE")})
    fit, (a, b, r2) = comps.regression_value(snap, "g", "m")
    assert 0.9 < r2 <= 1
    assert fit["gap"].is_monotonic_increasing


def test_risk_metrics_are_sane(data):
    _, prices, _, snap = data
    risk = comps.risk_metrics(prices, snap.index[:10].tolist())
    assert (risk["Volatility"] > 0).all()
    assert (risk["Max drawdown"] <= 0).all()
