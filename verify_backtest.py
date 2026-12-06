"""Check timing, fees, trade accounting and suspension handling."""

import unittest

import pandas as pd

import backtest as study


class BacktestTests(unittest.TestCase):
    def test_sector_targets_match_uneven_universe_weights(self):
        scores = pd.Series({"A": 0.2, "B": 0.9, "C": 0.1, "D": 0.8, "E": 0.6})
        sectors = pd.Series({"A": "Power", "B": "Power", "C": "Finance",
                             "D": "Finance", "E": "Finance"})
        weights = study.sector_matched_weights(scores, sectors)
        self.assertEqual(weights.to_dict(), {"D": 0.6, "B": 0.4})

    def test_month_end_signal_precedes_next_tradable_close(self):
        dates = pd.to_datetime(["2019-12-30", "2019-12-31", "2020-01-02", "2020-01-03"])
        schedule = study.monthly_schedule(dates, [True, False, True, True])
        self.assertEqual(schedule, {dates[2]: dates[0]})

    def test_suspended_position_remains_in_book_and_cash_covers_cost(self):
        holdings = pd.Series({"frozen": 0.3, "sell": 0.5, "buy": 0.0, "missed": 0.0})
        marks = pd.Series(1.0, index=holdings.index)
        tradable = pd.Series([False, True, True, False], index=holdings.index)
        after, cash, traded, fees, missed = study.trade(
            holdings, 0.2, marks, tradable, pd.Index(["buy", "missed"]), 0.003)
        self.assertAlmostEqual(after["frozen"], 0.3)
        self.assertAlmostEqual(after["sell"], 0)
        self.assertAlmostEqual(after["missed"], 0)
        self.assertAlmostEqual(after.sum() + cash + fees, 1.0)
        self.assertAlmostEqual(fees, traded * 0.003)
        self.assertEqual(missed, 1)

    def test_signal_ranking_unchanged_by_post_signal_prices(self):
        dates = pd.bdate_range("2018-11-01", periods=260)
        close = pd.DataFrame({ticker: [10 * (1 + i * rate) for i in range(len(dates))]
                              for ticker, rate in {"A": 0.001, "B": 0.003, study.ETF: 0.002}.items()},
                             index=dates)
        volume = close * 0 + 2_000_000
        tradable = close.notna()
        reference, _ = study.make_signals(close, close, volume, tradable)
        modified = close.copy()
        modified.loc[dates[-2]:, "A"] *= 100
        comparison, _ = study.make_signals(modified, close, volume, tradable)
        for factor in reference:
            self.assertTrue(reference[factor].loc[dates[-3]].notna().all())
            self.assertTrue(reference[factor].loc[:dates[-3]].equals(comparison[factor].loc[:dates[-3]]))

    def test_dated_stamp_duty_and_extra_bps_are_separate(self):
        before = study.fees(pd.Timestamp("2023-11-16"), 20)
        after = study.fees(pd.Timestamp("2023-11-17"), 20)
        self.assertAlmostEqual(before - after, 0.0003)
        self.assertAlmostEqual(after - study.fees(pd.Timestamp("2023-11-17"), 0), 0.002)


if __name__ == "__main__":
    unittest.main(verbosity=2)
