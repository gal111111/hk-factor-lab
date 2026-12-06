# HK Factor Lab

A reproducible equity backtest for asking whether a low-volatility portfolio
behaves differently because of the stocks it picks or because of the sectors
it holds.

**[Quick start](#quick-start)** · **[Example chart](docs/synthetic-backtest.png)** · **[Method](#what-it-tests)**

The demo generates 36 synthetic equities across four sectors, with a benchmark
and a simulated trading suspension. You can run it without a data account, API
key, or brokerage connection. The generated results describe the simulator.

![Synthetic portfolio growth and drawdowns](docs/synthetic-backtest.png)

## Quick start

Use Python 3.12 or newer:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python synth_data.py
.venv/bin/python backtest.py
.venv/bin/python verify_outputs.py
```

The seed fixes the demo universe and price path. See
`results/portfolio_metrics.csv` for returns, costs, drawdown, beta and tracking
error. `results/target_positions.csv` gives each signal date, execution date and
target weight. `results/rebalances.csv` shows frozen weights, missed trades and
turnover. `results/sector_exposures.csv` gives realized sector weights at rebalance.

## What it tests

- **Timing.** Use month-end closes for signals. Rebalance at the following month's first tradable close. A test changes later prices and checks that earlier ranks stay unchanged.
- **Sector comparison.** Compare a market-wide low-volatility quintile with a portfolio that selects low-volatility names within each sector. The second portfolio targets the same sector weights as the eligible equal-weight universe. Selection quotas keep the number of names close to the unconstrained quintile. Suspended holdings and missed orders can change actual weights.
- **Trading friction.** Run Hong Kong-style cost scenarios with 0, 20 and 40 additional basis points per side, on top of modeled duty and levies. Freeze positions when the simulated feed shows no tradable quote.
- **Other factors.** Compare 12–1 month momentum, five-day reversal and a momentum plus low-volatility rank blend. The diagnostics report next-period rank correlations and quintile spreads for these underlying scores.

The fixture uses weekdays rather than the full Hong Kong exchange calendar.
Prices are synthetic. Fills use closing prices, fractional shares and proportional
fees. This example is intended for examining backtest mechanics and separating
sector exposure from stock selection.

The modeled fee schedule is documented by [HKEX securities trading fees](https://www.hkex.com.hk/services/rules-and-forms-and-fees/fees/securities-%28hong-kong%29/trading/transaction?sc_lang=en),
the [2021 duty change](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2021/ce_SEHK_CT_080_2021.pdf),
and the [2023 duty change](https://www.hkex.com.hk/-/media/HKEX-Market/Services/Circulars-and-Notices/Participant-and-Members-Circulars/SEHK/2023/ce_SEHK_CT_158_2023.pdf).

## Tests

```sh
.venv/bin/python verify_backtest.py
```

MIT · Contributions with reproducible test cases are welcome.
