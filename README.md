# HK Factor Lab

A reproducible equity backtest for asking whether a low-volatility portfolio
behaves differently because of the stocks it picks or because of the sectors
it holds.

**[Quick start](#quick-start)** · **[Hong Kong sessions](#hong-kong-sessions)** · **[Example chart](docs/synthetic-backtest.png)** · **[Uncertainty](#how-robust-are-the-results)** · **[Method](#what-it-tests)**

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

## Hong Kong sessions

Use the Hong Kong session calendar from [exchange_calendars 4.13.4](https://github.com/gerrymanoim/exchange_calendars)
(Apache-2.0) to account for exchange holidays and keep half days. The first
signal is the close on 31 December 2019. The first trade moves from New Year's
Day in the weekday fixture to 2 January 2020.

```sh
.venv/bin/python synth_data.py --calendar XHKG
.venv/bin/python backtest.py
.venv/bin/python verify_outputs.py
.venv/bin/python verify_calendar.py
```

The generator produces 1,763 sessions including warm-up and 72 monthly
rebalances. Switching calendars replaces the demo inputs and changes the
synthetic price path. Run the backtest and any inference again after each switch.
The README chart and example estimates below use the original weekday mode.

## How robust are the results?

After the quick start, compare all five factor strategies to equal weight using
[arch 9.0.0](https://github.com/bashtage/arch)
([NCSA license](https://github.com/bashtage/arch/blob/main/LICENSE.md)).

```sh
.venv/bin/python -m pip install -r requirements-inference.txt
.venv/bin/python uncertainty.py
.venv/bin/python verify_uncertainty.py
```

On the default **synthetic weekday** fixture with 1,566 sessions, the
[Superior Predictive Ability test](https://bashtage.github.io/arch/multiple-comparison/generated/arch.bootstrap.SPA.html)
gives a consistent p-value of **0.905**. At 5%, the test finds insufficient
evidence that any of these five strategies earns a higher mean daily net
return than equal weight. This single p-value applies to the family of five.
It cannot identify a winner or account for other strategies tried elsewhere.

| Paired estimate on the same fixture | Estimate | 95% interval |
| --- | ---: | ---: |
| Momentum minus equal weight, mean daily basis points | −1.68 | [−4.52, 1.16] |
| Sector-matched minus ordinary low vol, annualized volatility in percentage points | −0.14 | [−0.41, 0.14] |

The second interval includes zero, so the simulation leaves the direction of
the volatility change uncertain. Each interval is pointwise. Only the SPA test
accounts for joint strategy selection.

- `results/daily_nav.csv` contains the 20 bps per-side scenario plus modeled fees.
  All portfolios start from 1 before trading, so the first return includes entry
  costs. SPA takes negative net returns as losses. The synthetic market index
  stays outside the comparison.
- The [stationary bootstrap](https://bashtage.github.io/arch/bootstrap/generated/arch.bootstrap.StationaryBootstrap.html)
  resamples blocks of dates across all portfolios together. This preserves
  pairing and allows short-run dependence. It assumes roughly stationary returns.
  The intervals use bootstrap percentiles and annualize volatility with √252.
- `results/uncertainty.json` records the estimates, all three SPA p-values and
  settings. Defaults are 4,000 draws, mean block length 21 sessions and seed 37.
  Try `--block-size 5` and `--block-size 63` to check sensitivity. Each run
  replaces the JSON in the selected `--results` directory.

## What it tests

- **Timing.** Use month-end closes for signals. Rebalance at the following month's first tradable close. A test changes later prices and checks that earlier ranks stay unchanged.
- **Sector comparison.** Compare a market-wide low-volatility quintile with a portfolio that selects low-volatility names within each sector. The second portfolio targets the same sector weights as the eligible equal-weight universe. Selection quotas keep the number of names close to the unconstrained quintile. Suspended holdings and missed orders can change actual weights.
- **Trading friction.** Run Hong Kong-style cost scenarios with 0, 20 and 40 additional basis points per side, on top of modeled duty and levies. Freeze positions when the simulated feed shows no tradable quote.
- **Other factors.** Compare 12–1 month momentum, five-day reversal and a momentum plus low-volatility rank blend. The diagnostics report next-period rank correlations and quintile spreads for these underlying scores.

The default fixture uses weekdays. The optional XHKG fixture uses exchange dates.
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
