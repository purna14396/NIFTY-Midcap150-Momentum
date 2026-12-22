# NIFTY Midcap 150 Momentum Strategy

A systematic, rules-based momentum strategy designed to identify and rotate into the strongest-performing stocks within the NIFTY Midcap 150 universe.

The project combines historical backtesting, momentum ranking, portfolio signal generation, automated Python execution, GitHub Actions scheduling, and email reporting.

---

## 1. Project Overview

| Component | Details |
|---|---|
| Strategy | Pure Momentum Rotation |
| Stock Universe | Current NIFTY Midcap 150 constituents |
| Momentum Periods | 3 Months, 6 Months, 12 Months |
| Momentum Weighting | 50% / 30% / 20% |
| Entry Rule | Top 2 stocks |
| Exit Rule | Rank falls below Top 5 |
| Maximum Holdings | 2 stocks |
| Backtest Frequency | Weekly |
| Starting Capital | ₹1,00,000 |
| Benchmark | NIFTYBEES |
| Programming Language | Python |
| Data Source | Yahoo Finance and NSE Indices |
| Automation | GitHub Actions + Google Apps Script |
| Reporting | Automated Email |

**Objective:** Identify stocks demonstrating strong relative price momentum, hold the strongest opportunities, and replace positions when their momentum deteriorates.

## 2. Strategy Methodology

### 2.1 Stock Universe

- Uses the NIFTY Midcap 150 universe.
- Downloads the constituent list dynamically from NSE Indices.
- Evaluates eligible stocks using historical price data.
- Ranks stocks based on their weighted momentum score.

The constituent list is dynamically retrieved rather than manually maintained.

### 2.2 Momentum Calculation

The strategy evaluates three momentum periods:

| Momentum | Trading Sessions | Weight |
|---|---:|---:|
| 3 Months | 63 | 50% |
| 6 Months | 126 | 30% |
| 12 Months | 252 | 20% |

**Weighted Momentum Formula**

```python
Momentum Score = (
    0.50 * Return_3M +
    0.30 * Return_6M +
    0.20 * Return_12M
)
```

Stocks with higher weighted momentum scores receive higher rankings.

The 3-month period receives the highest weight to give greater importance to recent price strength while retaining medium- and long-term momentum confirmation.

### 2.3 Entry Rules

1. Calculate momentum scores for all eligible stocks.
2. Rank stocks from highest to lowest score.
3. Identify the two highest-ranked stocks.
4. Enter new positions in the highest-ranked eligible stocks.
5. Execute trades at the next trading session's opening price in the backtest.

### 2.4 Exit Rules

The strategy uses a Top 2 Entry / Top 5 Exit approach.

| Stock Rank | Action |
|---|---|
| Rank 1–2 | Eligible for new entry |
| Rank 3–5 | Existing holding retained |
| Rank 6 onwards | Exit existing holding |

The Top 5 retention buffer helps reduce unnecessary portfolio turnover.

### 2.5 Portfolio Construction

- Maximum of 2 simultaneous holdings.
- Target allocation of up to 50% per position.
- Equal allocation for new positions.
- No forced weekly selling of holdings that remain within the Top 5.
- Vacant positions are filled using the highest-ranked eligible stocks.

### 2.6 Rebalancing and Execution

The historical strategy uses completed weekly data to generate signals.

- Signal generation: Completed weekly market data.
- Execution: Next trading day's opening price.
- Existing positions are retained as long as their ranking remains within the Top 5.
- New positions are considered when portfolio vacancies arise.

---

## 3. Backtest Performance

<ins>Backtest Period: 21 December 2021 – 22 December 2026</ins>

Initial investment: **₹1,00,000**

### 3.1 Overall Performance

| Metric | Momentum Strategy |
|---|---:|
| Initial Capital | ₹1,00,000 |
| Final Portfolio Value | ₹7,77,883.94 |
| Net Profit | ₹6,77,883.94 |
| Total Return | 677.88% |
| CAGR | 50.70% |
| Maximum Drawdown | -38.77% |
| Sharpe Ratio | 1.27 |
| Sortino Ratio | 1.92 |
| Calmar Ratio | 1.31 |

<ins>Result:</ins> The simulated portfolio grew from ₹1 lakh to approximately ₹7.78 lakh over the backtest period.

### 3.2 Benchmark Comparison

Benchmark: NIFTYBEES Buy and Hold

| Metric | Momentum Strategy | NIFTYBEES |
|---|---:|---:|
| Initial Capital | ₹1,00,000 | ₹99,501.92 |
| Final Value | ₹7,77,883.94 | ₹1,58,437.60 |
| Total Return | 677.88% | 59.23% |
| CAGR | 50.70% | 9.75% |
| Maximum Drawdown | -38.77% | -15.72% |
| Sharpe Ratio | 1.27 | 0.82 |
| Sortino Ratio | 1.92 | 1.18 |
| Calmar Ratio | 1.31 | 0.62 |

The strategy delivered a higher historical return than the benchmark, but also experienced substantially greater drawdown.

### 3.3 Annual Returns

| Year | Strategy Return |
|---|---:|
| 2021 | 7.01% |
| 2022 | 31.69% |
| 2023 | 63.83% |
| 2024 | 120.45% |
| 2025 | 16.58% |
| 2026 | 31.10% |

*2021 and 2026 represent partial-year periods within the backtest.*

### 3.4 Trade Statistics

| Metric | Result |
|---|---:|
| Closed Trades | 44 |
| Winning Trades | 23 |
| Losing Trades | 21 |
| Win Rate | 52.27% |
| Profit Factor | 2.61 |
| Average Holding Period | 78.59 days |
| Average Trade Return | 10.71% |
| Market Exposure | 99.68% |
| Average Positions | 1.99 |
| Open Holdings at End | 2 |
| Weekly Signals | 261 |

### 3.5 Understanding the Performance Metrics

- **CAGR:** Annualized compounded portfolio growth.
- **Maximum Drawdown:** Largest peak-to-trough decline in portfolio value.
- **Sharpe Ratio:** Return relative to total volatility.
- **Sortino Ratio:** Return relative to downside volatility.
- **Calmar Ratio:** CAGR divided by the absolute maximum drawdown.
- **Win Rate:** Percentage of closed trades that generated positive returns.
- **Profit Factor:** Gross profits divided by gross losses.

---

## 4. Backtest Assumptions

The historical simulation uses the following assumptions:

| Parameter | Configuration |
|---|---|
| Starting Capital | ₹1,00,000 |
| Stock Universe | Current NIFTY Midcap 150 constituents |
| Historical Prices | Yahoo Finance |
| Price Adjustment | Auto-adjusted OHLC |
| Buy Transaction Cost | 0.25% |
| Sell Transaction Cost | 0.25% |
| Execution Price | Next trading session open |
| Fractional Shares | Not allowed |
| Benchmark | NIFTYBEES Buy and Hold |
| Taxes | Excluded |
| Additional Slippage | Excluded |

Transaction costs are included in the simulation. Taxes, additional brokerage charges and extra slippage are not included.

---

## 5. Automated Daily Momentum Report

The project also generates an automated daily momentum report so that the latest stock rankings and market information can be reviewed after market hours.

### Report Contents

**1. Market Overview**
- NIFTY 50 market position.
- NIFTY Midcap 150 market position.
- Daily percentage change.
- Difference from 50 DMA.
- Difference from 200 DMA.
- Market strength classification.

**2. Top 10 Momentum Ranking**

The report displays:

- Rank
- Stock symbol
- 3-month return
- 6-month return
- 12-month return
- Momentum consistency
- Weighted momentum score

**3. Strategy Signals**
- Top 2 entry candidates.
- Top 5 retention rule.
- Existing holding exit conditions.

**4. Email Report**

The report is automatically delivered to the configured email recipients.

---

## 6. Automation Architecture

The automation uses GitHub Actions and Google Apps Script.

```text
             Google Apps Script
                     |
                     | Daily trigger
                     | ~5:30 PM IST
                     v
                GitHub API
                     |
                     v
              GitHub Actions
                     |
                     v
                 main.py
                     |
           +---------+---------+
           |                   |
           v                   v
     NSE Constituents     Yahoo Finance
           |                   |
           +---------+---------+
                     |
                     v
             Momentum Ranking
                     |
                     v
             Generate Report
                     |
                     v
                Gmail SMTP
                     |
                     v
             Email Recipients
```

### Automation Configuration

| Component | Configuration |
|---|---|
| Scheduler | Google Apps Script |
| Trigger | Daily |
| Target Time | Approximately 5:30 PM IST |
| Execution Engine | GitHub Actions |
| Workflow | `daily_report.yml` |
| Main Script | `main.py` |
| Email Service | Gmail SMTP |
| Manual Execution | GitHub Actions workflow dispatch |

Google Apps Script triggers the GitHub Actions workflow using the GitHub API.

The GitHub workflow executes the Python script and sends the generated report through Gmail SMTP.

### Email Configuration

The following GitHub Actions secrets are required:

| Secret | Purpose |
|---|---|
| `GMAIL_ADDRESS` | Gmail sender address |
| `GMAIL_APP_PASSWORD` | Gmail application password |
| `EMAIL_TO` | Recipient email addresses |

Multiple recipients can be configured in `EMAIL_TO` using comma-separated email addresses.

**Security:** Credentials are stored in GitHub Actions secrets and should never be hardcoded into the Python source code or committed to the repository.

---

## 7. Project Structure

```text
NIFTY-Midcap150-Momentum/
│
├── .github/
│   └── workflows/
│       └── daily_report.yml
│
├── main.py
│
├── requirements.txt
│
└── README.md
```

### File Description

| File | Purpose |
|---|---|
| `main.py` | Downloads data, calculates momentum, generates rankings and sends emails |
| `requirements.txt` | Python dependencies |
| `daily_report.yml` | GitHub Actions workflow |
| `README.md` | Project documentation |

---

## 8. Technologies Used

- Python
- Pandas
- NumPy
- Requests
- yfinance
- NSE Indices constituent data
- GitHub Actions
- Google Apps Script
- Gmail SMTP

---

## 9. Installation and Execution

### Requirements

Python 3.12 or compatible version.

Install dependencies:

```bash
pip install -r requirements.txt
```

Run the Python script:

```bash
python main.py
```

The script retrieves market data, calculates momentum rankings, generates the report and sends the email.

### GitHub Actions

The workflow supports manual execution through:

1. Open the GitHub repository.
2. Navigate to Actions.
3. Select NIFTY Midcap 150 Daily Momentum Report.
4. Select Run workflow.

Automatic execution is initiated by Google Apps Script.

---

## 10. Limitations and Risk Considerations

Historical performance does not guarantee future returns.

Important limitations:

1. **Survivorship Bias:** The backtest uses current NIFTY Midcap 150 constituents rather than historically accurate constituent membership at every point in time. This can overstate historical performance.
2. **Transaction Costs:** The simulation includes 0.25% per buy or sell, but excludes taxes and additional brokerage or market-impact costs.
3. **Execution Risk:** Actual opening prices may differ from simulated execution prices.
4. **Market Risk:** Midcap stocks can experience significant volatility and drawdowns.
5. **Data Quality:** Historical data may contain missing observations, corporate-action adjustments or other data limitations.
6. **Limited Historical Regimes:** The tested period does not cover every possible market environment.
7. **Live Performance:** Actual results may differ from backtested results.

The reported maximum drawdown of -38.77% demonstrates that this strategy can experience substantial capital declines.

Position sizing and risk tolerance should be considered before implementing the strategy with real capital.

---

## 11. Disclaimer

This project is developed for quantitative research, educational purposes and personal investment analysis.

The backtest results are hypothetical historical simulations, not guaranteed returns or evidence of future performance.

The automated report provides rankings and strategy signals only. It does not execute trades automatically.

All investment decisions and trade execution remain the responsibility of the investor.

---

## 12. Project Summary

The NIFTY Midcap 150 Momentum Strategy is a systematic stock-selection and portfolio-rotation model built around relative price strength.

Its central principles are:

- Rank the NIFTY Midcap 150 universe using weighted momentum.
- Enter the two strongest stocks.
- Retain existing holdings while they remain within the Top 5.
- Exit positions when momentum rankings deteriorate.
- Limit the portfolio to two holdings.
- Generate automated daily reports for review and execution planning.

**Historical backtest result:** ₹1,00,000 grew to ₹7,77,883.94 between 21 December 2021 and 22 December 2026, representing a CAGR of 50.70%, before taxes and additional excluded costs.

**Project:** NIFTY Midcap 150 Daily Momentum Report  
**Repository:** `purna14396/NIFTY-Midcap150-Momentum`
