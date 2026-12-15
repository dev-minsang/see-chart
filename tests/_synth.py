"""합성 OHLCV: 꺾은선 경로 + 작은 잡음."""
import numpy as np
import pandas as pd


def make_path(waypoints, seed=0, noise=0.4, spread=1.0, start="2020-01-01"):
    xs = [w[0] for w in waypoints]
    ys = [w[1] for w in waypoints]
    n = xs[-1] + 1
    base = np.interp(np.arange(n), xs, ys)
    rng = np.random.default_rng(seed)
    close = base + rng.normal(0, noise, n)
    open_ = np.r_[close[0], close[:-1]]
    high = np.maximum(open_, close) + spread * (0.5 + rng.random(n) * 0.5)
    low = np.minimum(open_, close) - spread * (0.5 + rng.random(n) * 0.5)
    vol = rng.integers(80_000, 120_000, n).astype(float)
    idx = pd.bdate_range(start, periods=n)
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close, "volume": vol}, index=idx)
