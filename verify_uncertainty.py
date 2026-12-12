"""Run after backtest.py and uncertainty.py. All fixtures are synthetic."""

import json
import unittest

import numpy as np
import pandas as pd

from uncertainty import CANDIDATES, CONTROL, LOW_VOL, OUT, SECTOR_STRATEGY, analyze, daily_returns


class UncertaintyTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(101)
        dates = pd.bdate_range("2024-01-02", periods=126)
        self.returns = pd.DataFrame(rng.normal(0, 0.002, (len(dates), len(CANDIDATES) + 1)),
                                    columns=[*CANDIDATES, CONTROL], index=dates)
        self.nav = (1 + self.returns).cumprod()

    def test_first_day_cost_and_compounding(self):
        self.nav.iloc[0] = 0.997
        returns = daily_returns(self.nav)
        np.testing.assert_allclose(returns.iloc[0], -0.003)
        np.testing.assert_allclose((1 + returns).cumprod(), self.nav)

    def test_paired_identical_volatility_and_repeatability(self):
        self.nav[SECTOR_STRATEGY] = self.nav[LOW_VOL]
        first = analyze(self.nav, reps=200)
        # A different column order and an unrelated market benchmark must not
        # change the test family, intervals or seed.
        second = analyze(self.nav.iloc[:, ::-1].assign(Benchmark=1.0), reps=200)
        self.assertEqual(first, second)
        self.assertEqual(set(first["daily_mean_excess_bps"]), set(CANDIDATES))
        gap = first["annual_volatility_matched_minus_low_vol_pp"]
        self.assertEqual(gap, {"estimate": 0, "low_95": 0, "high_95": 0})

    def test_spa_loss_sign_and_units(self):
        self.returns.loc[:, list(CANDIDATES)] -= 0.01
        loses = analyze((1 + self.returns).cumprod(), reps=199, block_size=5)
        self.returns[LOW_VOL] += 0.02
        wins = analyze((1 + self.returns).cumprod(), reps=199, block_size=5)
        self.assertGreater(loses["spa_pvalues"]["consistent"], 0.05)
        self.assertLess(wins["spa_pvalues"]["consistent"], 0.05)
        estimate = wins["daily_mean_excess_bps"][LOW_VOL]["estimate"]
        self.assertAlmostEqual(estimate, (self.returns[LOW_VOL] - self.returns[CONTROL]).mean() * 1e4)

    def test_invalid_panels(self):
        for invalid in [self.nav.iloc[::-1], self.nav.iloc[[0, 0, 1]],
                        self.nav.drop(columns=CONTROL), self.nav.assign(**{LOW_VOL: self.nav[CONTROL]}),
                        *[self.nav.assign(**{CONTROL: value}) for value in (0, -1, np.nan, np.inf)]]:
            with self.assertRaises(ValueError):
                analyze(invalid, reps=10, block_size=2)
        for options in ({"block_size": 127}, {"block_size": 0}, {"reps": 0}, {"seed": -1}):
            with self.assertRaises(ValueError):
                analyze(self.nav, **options)

    def test_generated_report_matches_backtest(self):
        report = json.loads((OUT / "uncertainty.json").read_text(encoding="utf-8"))
        metrics = pd.read_csv(OUT / "portfolio_metrics.csv")
        full = metrics.query("period == 'Full' and extra_bps_per_side == 20").set_index("strategy")
        self.assertEqual(report["sessions"], full.loc[CONTROL, "sessions"])
        self.assertEqual(report["control"], CONTROL)
        self.assertEqual(report["extra_bps_per_side"], 20)
        volatility = full.annualized_volatility
        self.assertAlmostEqual(report["annual_volatility_matched_minus_low_vol_pp"]["estimate"],
                               (volatility[SECTOR_STRATEGY] - volatility[LOW_VOL]) * 100)
        p = report["spa_pvalues"]
        self.assertTrue(0 <= p["lower"] <= p["consistent"] <= p["upper"] <= 1)
        for row in report["daily_mean_excess_bps"].values():
            self.assertLessEqual(row["low_95"], row["high_95"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
