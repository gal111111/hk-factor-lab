"""Run a Hong Kong-style equity factor backtest from local price snapshots."""

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "results"
ETF = "BENCHMARK"
FIRST_TRADE_MONTH = "2020-01"
LATER_START = "2024-01-01"
FACTORS = ("Momentum", "Low volatility", "Short reversal", "Mom + low vol")
SECTOR_STRATEGY = "Sector-matched low vol"
LIQUIDITY_MIN = 10_000_000
ASSUMED_BPS = (0, 20, 40)


def load_prices(out):
    universe = pd.read_csv(DATA / "universe.csv").set_index("ticker")
    frames, coverage = {}, []
    for ticker in [*universe.index, ETF]:
        path = DATA / "raw" / f"{ticker}.json"
        if not path.exists():
            coverage.append({"ticker": ticker, "status": "missing"})
            continue
        payload = path.read_bytes()
        series, = json.loads(payload)["chart"]["result"]
        if series["meta"]["symbol"] != ticker or series["meta"]["currency"] != "HKD":
            raise ValueError(f"Unexpected identifier or currency for {ticker}")
        dates = pd.to_datetime(series["timestamp"], unit="s", utc=True)
        dates = dates.tz_convert("Asia/Hong_Kong").normalize().tz_localize(None)
        quote, = series["indicators"]["quote"]
        adjustment, = series["indicators"]["adjclose"]
        frame = pd.DataFrame({"adjusted": adjustment["adjclose"],
                              "close": quote["close"], "volume": quote["volume"]}, index=dates)
        if not frame.index.is_monotonic_increasing or not frame.index.is_unique:
            raise ValueError(f"Unsorted or duplicate dates for {ticker}")
        if (frame[["adjusted", "close"]] <= 0).any().any() or (frame.volume < 0).any():
            raise ValueError(f"Invalid quote for {ticker}")
        frames[ticker] = frame
        coverage.append({
            "ticker": ticker, "status": "loaded", "rows": len(frame),
            "date_start": dates[0].date(), "date_end": dates[-1].date(),
            "missing_adjusted": int(frame.adjusted.isna().sum()),
            "zero_volume": int(frame.volume.eq(0).sum()),
            "sha256": hashlib.sha256(payload).hexdigest(),
        })
    if ETF not in frames or len(frames) < 21:
        raise ValueError("Benchmark or sufficient equity coverage required")
    pd.DataFrame(coverage).to_csv(out / "data_coverage.csv", index=False)
    panel = pd.concat(frames, axis=1)
    adjusted = panel.xs("adjusted", axis=1, level=1)
    close = panel.xs("close", axis=1, level=1)
    volume = panel.xs("volume", axis=1, level=1)
    tradable = adjusted.notna() & close.notna() & volume.gt(0)
    # Keep half-days with prices for valuation even if the source reports zero volume.
    return adjusted, close, volume, tradable


def make_signals(adjusted, close, volume, tradable, min_turnover=LIQUIDITY_MIN):
    # Zero-volume observations enter turnover as zero, but never as "fresh" quotes.
    active_market = tradable.drop(columns=ETF).any(axis=1)
    signal_calendar = adjusted.index[active_market]
    stock_adj = adjusted.drop(columns=ETF).loc[signal_calendar]
    stock_tradable = tradable.loc[signal_calendar, stock_adj.columns]
    prices = stock_adj.where(stock_tradable).ffill()
    daily = prices.pct_change(fill_method=None)
    activity = stock_tradable.rolling(60).mean()
    turnover = (close * volume).loc[signal_calendar, stock_adj.columns].rolling(60).mean()
    eligible = stock_tradable & turnover.ge(min_turnover) & activity.ge(0.9)
    eligible &= stock_tradable.rolling(252).mean().ge(0.9)
    scores = {
        "Momentum": prices.shift(21).div(prices.shift(252)).sub(1),
        "Low volatility": -daily.rolling(60).std(),
        "Short reversal": -prices.pct_change(5, fill_method=None),
    }
    ranks = {name: score.where(eligible).rank(axis=1, pct=True)
             for name, score in scores.items()}
    ranks["Mom + low vol"] = (ranks["Momentum"] + ranks["Low volatility"]) / 2
    return ranks, eligible


def monthly_schedule(valuation_dates, market_tradable):
    dates = valuation_dates[market_tradable]
    months = pd.Series(dates, index=dates).groupby(dates.to_period("M"))
    schedule = {}
    for month, execution in months.first().items():
        if str(month) < FIRST_TRADE_MONTH:
            continue
        previous = dates[dates < execution]
        if len(previous):
            schedule[execution] = previous[-1]
    return schedule


def sector_matched_weights(scores, sectors):
    """Select low-volatility stocks within sectors at equal-weight universe exposures."""
    weights = {}
    groups = sectors.reindex(scores.index)
    if groups.isna().any():
        raise ValueError("Every scored security must have a sector")
    by_sector = dict(tuple(scores.groupby(groups)))
    target_count = max(len(by_sector), len(scores) // 5)
    shares = {sector: len(members) * target_count / len(scores)
              for sector, members in by_sector.items()}
    counts = dict.fromkeys(by_sector, 1)
    for _ in range(target_count - len(by_sector)):
        candidates = [sector for sector, members in by_sector.items()
                      if counts[sector] < len(members)]
        sector = max(candidates, key=lambda name: shares[name] - counts[name])
        counts[sector] += 1
    for sector, members in by_sector.items():
        selected = members.sort_index().nlargest(counts[sector]).index
        weight = len(members) / (len(scores) * len(selected))
        weights.update(dict.fromkeys(selected, weight))
    return pd.Series(weights, dtype=float)


def targets_for_date(eligible, ranks, signal_date, sectors):
    names = eligible.loc[signal_date]
    names = names.index[names]
    if len(names) < 10:
        raise ValueError(f"Too few candidates on {signal_date.date()}")
    targets = {"Equal weight": pd.Series(1 / len(names), index=names)}
    for name, rank in ranks.items():
        scored = rank.loc[signal_date].dropna().sort_index()
        selected = scored.nlargest(len(scored) // 5).index
        targets[name] = pd.Series(1 / len(selected), index=selected)
    targets[SECTOR_STRATEGY] = sector_matched_weights(
        ranks["Low volatility"].loc[signal_date].dropna(), sectors)
    return targets


def fees(date, extra_bps):
    stamp = 0.0013 if pd.Timestamp("2021-08-01") <= date < pd.Timestamp("2023-11-17") else 0.001
    afrc = 0.0000015 if date >= pd.Timestamp("2022-01-01") else 0
    trading = 0.0000565 if date >= pd.Timestamp("2023-01-01") else 0.00005
    return stamp + afrc + trading + 0.000027 + extra_bps / 10_000


def trade(holdings, cash, prices, can_trade, desired, fee):
    if isinstance(desired, pd.Index):
        desired = pd.Series(1 / len(desired), index=desired) if len(desired) else pd.Series(dtype=float)
    values = holdings * prices
    values.loc[holdings.eq(0)] = 0
    if values.isna().any():
        raise ValueError("Missing mark for an existing position")
    liquid = float(values[can_trade].sum() + cash)
    selections = desired[can_trade.reindex(desired.index).to_numpy()]
    weights = pd.Series(0.0, index=values.index)
    if len(selections):
        weights.loc[selections.index] = selections / selections.sum()
    fee_paid = 0.0
    for _ in range(30):
        target = weights * (liquid - fee_paid)
        traded = float((target[can_trade] - values[can_trade]).abs().sum())
        updated_fee = traded * fee
        if abs(updated_fee - fee_paid) < 1e-12:
            break
        fee_paid = updated_fee
    else:
        raise ValueError("Transaction cost calculation did not converge")
    holdings = holdings.copy()
    holdings.loc[can_trade] = (target[can_trade] / prices[can_trade]).fillna(0)
    remaining_cash = max(0.0, liquid - float(target.sum()) - updated_fee)
    if not np.isclose(float((holdings * prices).sum()) + remaining_cash + updated_fee,
                      float(values.sum()) + cash, atol=1e-9):
        raise ValueError("Trading lost value outside of recorded fees")
    return holdings, remaining_cash, traded, updated_fee, len(desired) - len(selections)


def simulate(prices, tradable, schedule, targets, sectors, strategy, extra_bps):
    holdings = pd.Series(0.0, index=prices.columns)
    cash = 1.0
    records = []
    sector_records = []
    for date, marks in prices.iterrows():
        pretrade = cash + float((holdings * marks).sum())
        traded = cost = frozen_weight = 0.0
        missed = 0
        if date in schedule:
            can_trade = tradable.loc[date, prices.columns]
            frozen_weight = float((holdings[~can_trade] * marks[~can_trade]).sum()) / pretrade
            holdings, cash, traded, cost, missed = trade(
                holdings, cash, marks, can_trade, targets[date][strategy], fees(date, extra_bps))
            if extra_bps == 20:
                marked = (holdings * marks).fillna(0)
                weights = marked.groupby(sectors).sum() / (marked.sum() + cash)
                sector_records.extend({"date": date, "strategy": strategy, "sector": sector,
                                       "weight": weight} for sector, weight in weights.items())
        records.append((date, cash + float((holdings * marks).sum()), traded / pretrade,
                        cost / pretrade, frozen_weight, missed, int(holdings.gt(0).sum())))
    frame = pd.DataFrame(records, columns=["date", "nav", "traded_fraction", "cost_fraction",
                                          "frozen_weight", "missed_targets", "holdings"]).set_index("date")
    return frame, sector_records


def factor_diagnostics(ranks, eligible, marks, tradable, schedule):
    rows = []
    dates = list(schedule)
    for start, end in zip(dates, dates[1:]):
        signal = schedule[start]
        # Align forward returns to the portfolio execution calendar. Exclude shares
        # with no executable entry. Value suspended shares at their last valid mark.
        forward = marks.loc[end].div(marks.loc[start]).sub(1)
        forward = forward.where(tradable.loc[start])
        for factor, rank in ranks.items():
            observed = pd.concat([rank.loc[signal].rename("score"), forward.rename("forward")],
                                 axis=1).dropna().sort_index()
            ordered = observed.sort_values("score", kind="stable")
            quintiles = np.array_split(ordered["forward"].to_numpy(), 5)
            means = [float(np.mean(group)) for group in quintiles]
            n = len(observed)
            rows.append({
                "factor": factor, "signal": signal, "entry": start, "exit": end,
                "eligible": int(eligible.loc[signal].sum()), "observed": n,
                "exit_mark_only": int((~tradable.loc[end, observed.index]).sum()),
                "rank_ic": observed["score"].rank().corr(observed["forward"].rank()),
                **{f"q{i}": mean for i, mean in enumerate(means, 1)},
                "top_minus_bottom_gross": means[-1] - means[0],
            })
    return pd.DataFrame(rows)


def ic_interval(values):
    values = values.dropna().to_numpy()
    rng = np.random.default_rng(37)
    # Resample contiguous blocks to retain short serial dependence.
    starts = rng.integers(len(values), size=(4000, (len(values) + 2) // 3))
    indices = (starts[:, :, None] + np.arange(3)) % len(values)
    return np.quantile(values[indices.reshape(4000, -1)[:, :len(values)]].mean(1), [0.025, 0.975])


def calculate_metrics(frame, benchmark, start, end, execution_dates):
    sample = frame.loc[start:end]
    returns = frame.nav.pct_change(fill_method=None).loc[sample.index]
    benchmark_returns = benchmark.pct_change(fill_method=None).loc[sample.index]
    active = returns - benchmark_returns
    base = frame.loc[:sample.index[0]].nav.iloc[-2]
    relative_nav = sample.nav / base
    peaks = relative_nav.cummax().clip(lower=1)
    return {
        "sessions": len(sample),
        "total_return": float(relative_nav.iloc[-1] - 1),
        "annualized_return_252": float(relative_nav.iloc[-1] ** (252 / len(sample)) - 1),
        "annualized_volatility": float(returns.std() * np.sqrt(252)),
        "max_drawdown": float((relative_nav / peaks - 1).min()),
        "beta_to_etf": float(returns.cov(benchmark_returns) / benchmark_returns.var()),
        "tracking_error": float(active.std() * np.sqrt(252)),
        "mean_monthly_traded_fraction": float(sample.traded_fraction[sample.index.isin(execution_dates)].mean()),
        "total_cost_fraction": float(sample.cost_fraction.sum()),
        "max_frozen_weight_at_trade": float(sample.frozen_weight.max()),
        "missed_targets": int(sample.missed_targets.sum()),
    }


def draw_chart(nav, first_trade, out):
    normalized = nav.div(nav.loc[:first_trade].iloc[-2]).loc[first_trade:]
    fig, (upper, lower) = plt.subplots(2, 1, figsize=(10.4, 6.8), sharex=True,
                                      gridspec_kw={"height_ratios": [2, 1]})
    palette = ("#c35b36", "#267d6e", "#635985", "#174d80", "#7a3164", "#a37c20", "#283444")
    for color, (name, series) in zip(palette, normalized.items()):
        upper.plot(series, label=name, lw=1.7, color=color)
        lower.plot((series / series.cummax().clip(lower=1) - 1) * 100, lw=1.2, color=color)
    for axes in (upper, lower):
        axes.axvline(pd.Timestamp(LATER_START), lw=1, color="#6c757d", linestyle=":")
        axes.grid(axis="y", alpha=0.2)
        axes.spines[["right", "top"]].set_visible(False)
    upper.set_title("HK Factor Lab | Synthetic factor portfolios", loc="left", fontsize=15, weight="bold")
    upper.set_ylabel("Growth of HKD 1")
    upper.legend(frameon=False, ncol=3, fontsize=8, loc="upper left")
    lower.set_ylabel("Drawdown (%)")
    fig.text(0.125, 0.016, "Simulated prices | 20 bps assumed per side plus modeled levies and duty",
             fontsize=8, color="#495362")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(out / "performance.png", dpi=170)
    plt.close(fig)


def main(out, min_turnover):
    out.mkdir(parents=True, exist_ok=True)
    adjusted, close, volume, tradable = load_prices(out)
    ranks, eligible = make_signals(adjusted, close, volume, tradable, min_turnover)
    # Zero-volume rows with quotes can include real half-day closes. During
    # stock-specific zero-volume suspensions, stale vendor quotes are held flat.
    active_market = tradable.drop(columns=ETF).any(axis=1)
    marks = adjusted.where(tradable | ~active_market.to_numpy()[:, None]).ffill()
    # The ETF is just a benchmark, so retain published closes when volume is
    # missing or zero. Carry the prior mark only if the price itself is missing.
    marks[ETF] = adjusted[ETF].ffill()
    schedule = monthly_schedule(marks.index, active_market)
    sectors = pd.read_csv(DATA / "universe.csv").set_index("ticker").sector
    targets = {date: targets_for_date(eligible, ranks, signal, sectors)
               for date, signal in schedule.items()}
    pd.DataFrame([
        {"execution": date, "signal": schedule[date], "strategy": name, "ticker": ticker,
         "target_weight": weight}
        for date, grouping in targets.items() for name, weights in grouping.items()
        for ticker, weight in weights.items()
    ]).to_csv(out / "target_positions.csv", index=False)
    first = next(iter(schedule))
    periods = {"Full": (first, marks.index[-1]),
               "2020–2023": (first, pd.Timestamp("2023-12-31")),
               "2024 onward": (pd.Timestamp(LATER_START), marks.index[-1])}
    etf = marks[ETF] / marks.loc[:first, ETF].iloc[-2]
    baseline = pd.DataFrame({"nav": etf, "traded_fraction": 0, "cost_fraction": 0,
                            "frozen_weight": 0, "missed_targets": 0})
    diagnostics = factor_diagnostics(ranks, eligible, marks, tradable, schedule)
    diagnostics.to_csv(out / "monthly_factor_diagnostics.csv", index=False)
    summarized, metrics, nav, trading, exposures = [], [], {}, [], []
    for name, (start, end) in periods.items():
        metrics.append({"period": name, "strategy": "Synthetic benchmark", "extra_bps_per_side": 0,
                        **calculate_metrics(baseline, etf, start, end, schedule)})
        within_period = diagnostics.entry.ge(start) & diagnostics.exit.le(end)
        for factor, group in diagnostics[within_period].groupby("factor", sort=False):
            low, high = ic_interval(group.rank_ic)
            summarized.append({"period": name, "factor": factor, "months": len(group),
                               "mean_rank_ic": group.rank_ic.mean(), "ic_95_low": low,
                               "ic_95_high": high, "positive_ic_fraction": group.rank_ic.gt(0).mean(),
                               "mean_q5_minus_q1": group.top_minus_bottom_gross.mean()})
    for extra_bps in ASSUMED_BPS:
        for strategy in [*FACTORS, SECTOR_STRATEGY, "Equal weight"]:
            frame, sector_records = simulate(
                marks.drop(columns=ETF), tradable, schedule, targets, sectors, strategy, extra_bps)
            exposures.extend(sector_records)
            for name, (start, end) in periods.items():
                metrics.append({"period": name, "strategy": strategy,
                                "extra_bps_per_side": extra_bps,
                                **calculate_metrics(frame, etf, start, end, schedule)})
            if extra_bps == 20:
                nav[strategy] = frame.nav
                trading.append(frame.loc[list(schedule)].assign(strategy=strategy))
    nav["Synthetic benchmark"] = etf
    nav = pd.DataFrame(nav)
    nav.loc[first:].to_csv(out / "daily_nav.csv")
    pd.concat(trading).to_csv(out / "rebalances.csv")
    pd.DataFrame(exposures).to_csv(out / "sector_exposures.csv", index=False)
    pd.DataFrame(metrics).to_csv(out / "portfolio_metrics.csv", index=False)
    pd.DataFrame(summarized).to_csv(out / "factor_summary.csv", index=False)
    draw_chart(nav, first, out)
    print(f"{len(adjusted.columns) - 1} constituents, {len(schedule)} rebalances; "
          f"{first.date()} to {marks.index[-1].date()}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min-turnover", type=int, default=LIQUIDITY_MIN, metavar="HKD")
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    if args.min_turnover <= 0:
        parser.error("--min-turnover must be positive")
    main(args.output, args.min_turnover)
