"""Check the synthetic run produced point-in-time and sector-matched outputs."""

import pandas as pd

from backtest import DATA, OUT, SECTOR_STRATEGY

positions = pd.read_csv(OUT / "target_positions.csv")
assert (positions["signal"] < positions["execution"]).all()
assert positions.groupby(["execution", "strategy"]).target_weight.sum().sub(1).abs().max() < 1e-9
universe = pd.read_csv(DATA / "universe.csv")
targets = positions.merge(universe[["ticker", "sector"]], on="ticker", validate="many_to_one")
targets = targets.groupby(["execution", "strategy", "sector"]).target_weight.sum()
matched_targets = targets.xs(SECTOR_STRATEGY, level="strategy")
baseline_targets = targets.xs("Equal weight", level="strategy")
assert matched_targets.index.equals(baseline_targets.index)
assert (matched_targets - baseline_targets).abs().max() < 1e-9
sectors = pd.read_csv(OUT / "sector_exposures.csv")
matched = sectors.query("strategy == @SECTOR_STRATEGY").set_index(["date", "sector"]).weight
baseline = sectors.query("strategy == 'Equal weight'").set_index(["date", "sector"]).weight
assert matched.index.equals(baseline.index)
assert (matched - baseline).abs().median() < 1e-9
metrics = pd.read_csv(OUT / "portfolio_metrics.csv")
assert metrics.annualized_return_252.notna().all()
assert metrics.query("strategy == @SECTOR_STRATEGY and period == 'Full'").shape[0] == 3
print(f"Verified timing, portfolio weights and sector-matched exposures on {positions.execution.nunique()} rebalances.")
