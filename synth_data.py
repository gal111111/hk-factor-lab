"""Generate a deterministic synthetic panel. No third-party source is required."""

import json

import numpy as np
import pandas as pd

from backtest import DATA, ETF

SECTORS = ("Finance", "Utilities", "Properties", "Industry")


def main():
    rng = np.random.default_rng(20261206)
    dates = pd.bdate_range("2018-11-01", "2025-12-31")
    # Weekdays are sufficient for the fixture. No exchange calendar is implied.
    timestamp = dates.tz_localize("Asia/Hong_Kong").to_numpy(dtype="datetime64[s]")
    timestamp = timestamp.astype(int).tolist()
    market = rng.normal(0.00015, 0.009, len(dates))
    sector_moves = rng.normal(0.0, 0.007, (len(SECTORS), len(dates)))
    raw = DATA / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    records = []
    series = {}
    for i in range(36):
        sector = i % len(SECTORS)
        ticker = f"SIM{i + 1:02}"
        records.append({"ticker": ticker, "name": f"Simulated equity {i + 1}", "sector": SECTORS[sector]})
        beta = 0.65 + 0.12 * (i % 6)
        noise = rng.normal(0.0, 0.009 + 0.001 * (i % 9), len(dates))
        returns = market * beta + sector_moves[sector] + noise
        close = 40 * np.exp(np.cumsum(returns))
        volume = rng.integers(2_000_000, 6_000_000, len(dates))
        if i == 0:
            suspended = (dates >= "2024-05-01") & (dates <= "2024-07-12")
            volume[suspended] = 0
            close[suspended] = close[np.flatnonzero(suspended)[0] - 1]
        series[ticker] = (close.tolist(), volume.tolist())
    series[ETF] = ((100 * np.exp(np.cumsum(market))).tolist(), [5_000_000] * len(dates))
    for ticker, (close, volume) in series.items():
        payload = {"chart": {"result": [{
            "meta": {"symbol": ticker, "currency": "HKD"},
            "timestamp": timestamp,
            "indicators": {"quote": [{"close": close, "volume": volume}],
                           "adjclose": [{"adjclose": close}]},
        }]}}
        (raw / f"{ticker}.json").write_text(json.dumps(payload), encoding="utf-8")
    pd.DataFrame(records).to_csv(DATA / "universe.csv", index=False)
    print(f"Generated {len(records)} synthetic equities and one benchmark over {len(dates)} dates.")


if __name__ == "__main__":
    main()
