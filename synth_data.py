"""Generate a deterministic synthetic panel without downloading market data."""

import argparse
import json

import numpy as np
import pandas as pd

from backtest import DATA, ETF

SECTORS = ("Finance", "Utilities", "Properties", "Industry")


def fixture_dates(calendar):
    """Return local trading dates, including shortened Hong Kong sessions."""
    start, end = "2018-11-01", "2025-12-31"
    if calendar == "weekdays":
        return pd.bdate_range(start, end)
    if calendar != "XHKG":
        raise ValueError(f"Unsupported calendar: {calendar}")

    import exchange_calendars as xcals

    # Pin the calendar range so the fixture does not depend on today's date.
    return xcals.get_calendar("XHKG", start=start, end=end).sessions


def main(calendar="weekdays"):
    rng = np.random.default_rng(20261206)
    dates = fixture_dates(calendar)
    # The daily feed stores session labels at Hong Kong midnight.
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--calendar", choices=("weekdays", "XHKG"), default="weekdays",
        help="Use the original weekday fixture (default) or Hong Kong exchange sessions.",
    )
    main(parser.parse_args().calendar)
