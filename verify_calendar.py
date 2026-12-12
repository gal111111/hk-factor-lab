"""Check calendar selection through the synthetic feed and monthly schedule."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import exchange_calendars as xcals
import pandas as pd

import backtest
import synth_data


def load_fixture(*args):
    # Never overwrite a researcher's input snapshots or results.
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        with patch.object(synth_data, "DATA", root), patch.object(backtest, "DATA", root):
            synth_data.main(*args)
            _, _, _, tradable = backtest.load_prices(root)
    active = tradable.drop(columns=backtest.ETF).any(axis=1)
    return tradable.index[active], backtest.monthly_schedule(tradable.index, active)


class CalendarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calendar = xcals.get_calendar("XHKG", start="2018-01-01", end="2026-01-31")
        cls.sessions, cls.schedule = load_fixture("XHKG")

    def test_default_still_uses_weekdays(self):
        dates, schedule = load_fixture()
        self.assertTrue(dates.equals(pd.bdate_range("2018-11-01", "2025-12-31")))
        self.assertEqual(next(iter(schedule)), pd.Timestamp("2020-01-01"))

    def test_trading_dates_include_half_days_and_exclude_holidays(self):
        expected = self.calendar.sessions_in_range("2018-11-01", "2025-12-31")
        self.assertEqual(list(self.sessions), list(expected))
        self.assertNotIn(pd.Timestamp("2020-01-01"), self.sessions)
        half_day = pd.Timestamp("2019-12-31")
        self.assertIn(half_day, self.calendar.early_closes)
        self.assertIn(half_day, self.sessions)
        self.assertEqual(self.schedule[pd.Timestamp("2020-01-02")], half_day)

    def test_rebalance_on_first_trading_day_of_each_month(self):
        self.assertEqual(len(self.schedule), 72)
        self.assertEqual(next(iter(self.schedule)), pd.Timestamp("2020-01-02"))
        for execution, signal in self.schedule.items():
            self.assertTrue(self.calendar.is_session(execution))
            self.assertEqual(signal, self.calendar.previous_session(execution))
            self.assertNotEqual(signal.month, execution.month)


if __name__ == "__main__":
    unittest.main(verbosity=2)
