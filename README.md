# NIFTY Midcap 150 – Pure Momentum Rotation Strategy

A systematic momentum-based stock selection and portfolio rotation strategy designed for the NIFTY Midcap 150 universe.

The project combines quantitative momentum analysis, daily stock selection, weekly portfolio rebalancing, historical backtesting, performance measurement and automated email reporting.

**Latest Backtest:** 21 December 2021 – 22 December 2026

**Strategy:** Daily Entry + Weekly Exit | Top 2 Entry + Top 5 Exit

---

# PART 1 – STRATEGY LOGIC

## 1. Strategy Overview

The objective is to identify the strongest-performing stocks within the NIFTY Midcap 150 universe using a weighted momentum model.

The strategy maintains a maximum of two positions and continuously evaluates stock momentum to identify new opportunities and exit underperforming holdings.

| Parameter | Configuration |
|---|---|
| Strategy Type | Pure Momentum Rotation |
| Universe | Current NIFTY Midcap 150 |
| Initial Capital | ₹1,00,000 |
| Momentum Periods | 3M, 6M, 12M |
| Momentum Weighting | 50%, 30%, 20% |
| Entry Frequency | Daily |
| Exit Frequency | Weekly |
| Entry Rule | Top 2 |
| Exit Rule | Rank below Top 5 |
| Maximum Holdings | 2 |
| Portfolio Allocation | Approximately 50% per position |
| Benchmark | NIFTYBEES |
| Execution | Next trading session |

## 2. Stock Universe

The strategy dynamically downloads the current NIFTY Midcap 150 constituents from NSE Indices.

Process:

1. Retrieve the constituent list.
2. Extract stock symbols.
3. Download historical stock prices.
4. Calculate momentum for eligible stocks.
5. Rank stocks based on their weighted momentum scores.

The universe is not manually maintained.

## 3. Momentum Calculation

The strategy evaluates three different momentum periods.

| Period | Trading Sessions | Weight |
|---|---:|---:|
| 3 Months | 63 | 50% |
| 6 Months | 126 | 30% |
| 12 Months | 252 | 20% |

### Weighted Momentum Formula

```python
Momentum Score = (
    0.50 * Return_3M +
    0.30 * Return_6M +
    0.20 * Return_12M
)
```

The 3-month return receives the highest weight to prioritize recent price strength.

The 6-month and 12-month returns provide medium- and long-term momentum confirmation.

All eligible stocks are ranked from highest to lowest momentum score.

## 4. Entry Logic – Daily

The strategy evaluates entry opportunities every trading day.

Rules:

1. Calculate the latest available momentum scores.
2. Rank all eligible stocks.
3. Identify the highest-ranked stocks.
4. Check the existing portfolio.
5. If fewer than two positions are held, select the highest-ranked eligible stock or stocks.
6. Execute new entries in the next trading session.

**Entry condition:** A stock must rank within the Top 2 to qualify for a new position.

## 5. Exit Logic – Weekly

Existing holdings are evaluated once every week.

Rules:

1. Calculate the latest weekly momentum rankings.
2. Identify the current rank of each holding.
3. Retain holdings ranked within the Top 5.
4. Exit holdings that fall below Rank 5.
5. Use available portfolio capacity to select new opportunities.

### Top 2 Entry + Top 5 Exit

| Stock Rank | Action |
|---|---|
| 1–2 | Eligible for new entry |
| 3–5 | Retain existing position |
| 6 onwards | Exit existing position |

The Top 5 retention buffer reduces unnecessary portfolio turnover while allowing stronger new opportunities to enter the portfolio.

## 6. Portfolio Management

- Maximum two simultaneous holdings.
- Approximately 50% allocation per position.
- Equal allocation when establishing new positions.
- No additional positions beyond the maximum limit.
- Existing holdings are retained while they satisfy the Top 5 exit rule.
- Vacant positions are filled using the highest-ranked eligible stocks.

## 7. Trading Execution

The strategy uses completed market data to generate signals.

| Activity | Frequency |
|---|---|
| Momentum calculation | Daily |
| New entry evaluation | Daily |
| Existing position review | Weekly |
| Exit evaluation | Weekly |
| Portfolio limit | 2 stocks |

Backtest execution uses the next trading session's opening price after the relevant signal.

The strategy generates recommendations; it does not automatically place live trades.

---

# PART 2 – BACKTEST RESULTS

## 8. Backtest Configuration

| Parameter | Value |
|---|---|
| Backtest Start | 21 December 2021 |
| Backtest End | 22 December 2026 |
| Download Start | 8 August 2020 |
| Trading Days | 1,234 |
| Stock Universe | 150 current constituents |
| Successfully Loaded Histories | 149 |
| Initial Capital | ₹1,00,000 |
| Benchmark | NIFTYBEES |

## 9. Overall Portfolio Performance

<ins>Latest Backtest Results</ins>

| Performance Metric | Result |
|---|---:|
| Initial Capital | ₹1,00,000.00 |
| Final Portfolio Value | ₹8,07,613.57 |
| Net Profit | ₹7,07,613.57 |
| Total Return | 707.61% |
| CAGR | 51.83% |
| Maximum Drawdown | -38.59% |
| Drawdown Peak Date | 11 July 2024 |
| Maximum Drawdown Date | 7 April 2025 |
| Calmar Ratio | 1.34 |
| Sharpe Ratio | 1.30 |
| Sortino Ratio | 1.98 |

### Portfolio Growth

The simulated portfolio grew from ₹1 lakh to approximately ₹8.08 lakh during the backtest period.

<ins>Historical CAGR: 51.83%</ins>

## 10. Benchmark Comparison – NIFTYBEES

The strategy is compared against a NIFTYBEES buy-and-hold benchmark.

| Metric | Momentum Strategy | NIFTYBEES |
|---|---:|---:|
| Initial Capital | ₹1,00,000.00 | ₹99,501.92 |
| Final Value | ₹8,07,613.57 | ₹1,56,196.89 |
| Net Profit | ₹7,07,613.57 | ₹56,196.89 |
| Total Return | 707.61% | 56.20% |
| CAGR | 51.83% | 9.32% |
| Maximum Drawdown | -38.59% | -15.73% |
| Calmar Ratio | 1.34 | 0.59 |
| Sharpe Ratio | 1.30 | 0.78 |
| Sortino Ratio | 1.98 | 1.14 |

**CAGR Outperformance: 42.51 percentage points**

The strategy generated significantly higher historical returns than the benchmark, but also experienced substantially greater drawdowns.

## 11. Trade Statistics

| Metric | Result |
|---|---:|
| Total Buys | 45 |
| Total Sells | 43 |
| Closed Trades | 43 |
| Winning Trades | 23 |
| Losing Trades | 20 |
| Win Rate | 53.49% |
| Profit Factor | 2.71 |
| Average Trade Return | 11.10% |
| Average Holding Period | 80.65 days |
| Average Winning Trade | ₹32,612.58 |
| Average Losing Trade | -₹13,832.35 |
| Largest Winning Trade | ₹1,99,939.40 |
| Largest Losing Trade | -₹39,889.85 |
| Net Winning Trades P&L | ₹7,50,089.37 |
| Net Losing Trades P&L | ₹2,76,647.07 |

## 12. Transaction Costs

| Transaction Cost | Amount |
|---|---:|
| Buy Transaction Costs | ₹17,191.00 |
| Sell Transaction Costs | ₹17,033.59 |
| Total Strategy Costs | ₹34,224.58 |
| Benchmark Buy Cost | ₹249.29 |

The backtest accounts for transaction costs on both purchases and sales.

## 13. Portfolio Exposure and Activity

| Metric | Result |
|---|---:|
| Time in Market | 99.92% |
| Average Capital Invested | 97.04% |
| Average Positions | 2.00 |
| Maximum Positions | 2 |
| Average Cash Balance | ₹9,644.68 |
| Daily Entry Checks | 1,233 |
| Weekly Exit Checks | 261 |

## 14. Year-wise Performance Comparison

| Year | Strategy | NIFTYBEES | Outperformance |
|---|---:|---:|---:|
| 2021 | 7.68% | 1.00% | 6.68% |
| 2022 | 32.18% | 5.46% | 26.73% |
| 2023 | 63.51% | 21.00% | 42.50% |
| 2024 | 120.86% | 10.35% | 110.51% |
| 2025 | 17.77% | 11.66% | 6.11% |
| 2026 | 33.42% | -1.65% | 35.06% |

*2021 and 2026 are partial-year periods.*

## 15. Current Open Positions

<ins>Portfolio Snapshot – 22 December 2026</ins>

### Position 1 – LAURUSLABS

| Parameter | Value |
|---|---:|
| Ticker | LAURUSLABS.NS |
| Shares | 187 |
| Entry Date | 6 July 2026 |
| Entry Price | ₹1,542.84 |
| Latest Price | ₹2,860.00 |
| Current Rank | 1 |
| Market Value | ₹5,34,820.00 |
| Estimated Net P&L | ₹2,44,250.21 |
| Net Return | 84.45% |
| Holding Days | 169 |

### Position 2 – MCX

| Parameter | Value |
|---|---:|
| Ticker | MCX.NS |
| Shares | 68 |
| Entry Date | 7 December 2026 |
| Entry Price | ₹4,127.90 |
| Latest Price | ₹4,000.00 |
| Current Rank | 4 |
| Market Value | ₹2,72,000.00 |
| Estimated Net P&L | -₹10,078.94 |
| Net Return | -3.58% |
| Holding Days | 15 |

### Combined Open Positions

| Metric | Value |
|---|---:|
| Total Open Market Value | ₹8,06,820.00 |
| Total Unrealized Net P&L | ₹2,34,171.27 |
| Number of Open Positions | 2 |

## 16. Latest Momentum Ranking

<ins>Signal Date: 22 December 2026</ins>

| Rank | Stock | 3M | 6M | 12M | Score |
|---:|---|---:|---:|---:|---:|
| 1 | LAURUSLABS | 46.43% | 102.51% | 182.93% | 90.55 |
| 2 | GLENMARK | 36.10% | 50.62% | 68.82% | 47.00 |
| 3 | KALYANKJIL | 20.48% | 83.54% | 46.85% | 44.67 |
| 4 | MCX | 22.70% | 43.01% | 97.29% | 43.71 |
| 5 | MEESHO | 25.00% | 54.44% | 62.35% | 41.30 |
| 6 | MOTILALOFS | 28.68% | 36.32% | 51.55% | 35.55 |
| 7 | COFORGE | 25.46% | 58.21% | 25.37% | 35.27 |
| 8 | FLUOROCHEM | 19.17% | 42.44% | 57.80% | 33.87 |
| 9 | LTTS | 41.40% | 42.09% | 2.37% | 33.80 |
| 10 | AUROPHARMA | 13.58% | 31.49% | 64.80% | 29.20 |

### Current Strategy Interpretation

- LAURUSLABS is currently ranked first and remains an existing holding.
- GLENMARK is ranked second and is an eligible new-entry candidate if portfolio capacity becomes available.
- MCX is ranked fourth and remains eligible for retention under the Top 5 exit rule.
- The portfolio currently has two open positions, so no additional position is required.

## 17. Performance Metrics – Explanation

| Metric | Meaning |
|---|---|
| CAGR | Compounded annual growth rate |
| Total Return | Overall percentage portfolio growth |
| Maximum Drawdown | Largest peak-to-trough portfolio decline |
| Sharpe Ratio | Return relative to total volatility |
| Sortino Ratio | Return relative to downside volatility |
| Calmar Ratio | CAGR divided by absolute maximum drawdown |
| Win Rate | Percentage of profitable closed trades |
| Profit Factor | Gross profits divided by gross losses |
| Average Holding Days | Average duration of completed trades |
| Time in Market | Percentage of time invested |

## 18. Backtest Limitations

The reported results are historical simulations and should not be interpreted as guaranteed future performance.

Important considerations:

1. **Survivorship Bias:** The backtest uses current NIFTY Midcap 150 constituents for the entire historical period. It does not reconstruct historical index membership. This can introduce survivorship bias.
2. **Transaction Costs:** Reported strategy transaction costs are included in the simulation.
3. **Taxes:** Taxes and additional statutory charges may not be fully represented.
4. **Execution:** Actual market execution can differ from simulated next-session opening prices.
5. **Slippage:** Real-world liquidity and market impact can reduce realized returns.
6. **Data Availability:** The universe contains 150 current constituents, but only 149 stock histories were successfully loaded.
7. **Market Conditions:** Momentum strategies can experience substantial drawdowns and periods of underperformance.

---

# PART 3 – HOW TO BUILD THE ENTIRE FLOW

## 19. Project Architecture

The complete system consists of four main components:

1. Python strategy engine.
2. GitHub repository.
3. GitHub Actions execution workflow.
4. Google Apps Script scheduler and Gmail reporting.

### Complete Workflow

```text
             GOOGLE APPS SCRIPT
                     |
                     |
              Daily Trigger
              ~5:30 PM IST
                     |
                     v
                GITHUB API
                     |
                     v
              GITHUB ACTIONS
                     |
                     v
                 main.py
                     |
          +----------+----------+
          |                     |
          v                     v
     NSE Constituents      Yahoo Finance
          |                     |
          +----------+----------+
                     |
                     v
             Historical Prices
                     |
                     v
           Calculate Momentum Scores
                     |
                     v
             Rank All Stocks
                     |
                     v
            Generate Strategy Report
                     |
                     v
                Gmail SMTP
                     |
                     v
             Email Recipients
```

## 20. Step 1 – Create the Python Strategy

Create a Python script named:

```text
main.py
```

The Python script is responsible for:

1. Downloading current NIFTY Midcap 150 constituents.
2. Downloading historical stock prices.
3. Calculating 3M, 6M and 12M momentum.
4. Calculating weighted momentum scores.
5. Ranking eligible stocks.
6. Running the daily-entry and weekly-exit backtest.
7. Calculating portfolio performance.
8. Comparing results against NIFTYBEES.
9. Generating the latest strategy report.

## 21. Step 2 – Create Requirements File

Create:

```text
requirements.txt
```

Include the Python dependencies required by the script:

```text
pandas
numpy
requests
yfinance
```

Install them locally:

```bash
pip install -r requirements.txt
```

Run the strategy:

```bash
python main.py
```

Verify that the script downloads data, calculates rankings and completes the backtest successfully.

## 22. Step 3 – Create GitHub Repository

Create a GitHub repository:

```text
NIFTY-Midcap150-Momentum
```

Repository:

https://github.com/purna14396/NIFTY-Midcap150-Momentum

Upload the following files:

```text
NIFTY-Midcap150-Momentum/
│
├── main.py
├── requirements.txt
├── README.md
│
└── .github/
    └── workflows/
        └── daily_report.yml
```

## 23. Step 4 – Configure Gmail Secrets

Open:

GitHub Repository → Settings → Secrets and variables → Actions

Create these repository secrets:

| Secret Name | Description |
|---|---|
| GMAIL_ADDRESS | Gmail sender address |
| GMAIL_APP_PASSWORD | Gmail App Password |
| EMAIL_TO | Email recipient addresses |

Multiple recipients can be configured using comma-separated addresses.

Example:

```text
recipient1@gmail.com,recipient2@gmail.com
```

The Python script uses Gmail SMTP to send the generated report.

Never expose your Gmail App Password or GitHub token in source code.

## 24. Step 5 – Configure GitHub Actions

Create:

```text
.github/workflows/daily_report.yml
```

Use the following workflow:

```yaml
name: NIFTY Midcap 150 Daily Momentum Report

on:
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: midcap-momentum-report
  cancel-in-progress: false

jobs:
  generate-and-email-report:
    runs-on: ubuntu-latest
    timeout-minutes: 15

    steps:
      - name: Checkout repository
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: "pip"

      - name: Install Python dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt

      - name: Run momentum strategy and send email
        env:
          GMAIL_ADDRESS: ${{ secrets.GMAIL_ADDRESS }}
          GMAIL_APP_PASSWORD: ${{ secrets.GMAIL_APP_PASSWORD }}
          EMAIL_TO: ${{ secrets.EMAIL_TO }}
          PYTHONUNBUFFERED: "1"
        run: python -u main.py
```

The workflow supports manual execution and can also be triggered by Google Apps Script through the GitHub API.

## 25. Step 6 – Test GitHub Actions

Navigate to:

GitHub Repository → Actions

Then:

1. Select NIFTY Midcap 150 Daily Momentum Report.
2. Click Run workflow.
3. Start the workflow.
4. Wait for execution to complete.
5. Check the logs.
6. Verify that the email report arrives.

The workflow should finish successfully before configuring the automatic schedule.

## 26. Step 7 – Create Google Apps Script Scheduler

Open Google Apps Script:

https://script.google.com/

Create a project named:

```text
NIFTY Midcap 150 - GitHub Scheduler
```

The Apps Script project is responsible for triggering the GitHub Actions workflow automatically.

Configure the GitHub token in:

Project Settings → Script Properties

Property:

```text
GITHUB_TOKEN
```

Use a GitHub fine-grained personal access token with access to the project repository and Actions read/write permission.

Do not hardcode the token in the script.

## 27. Step 8 – Configure the Daily Trigger

Configure Google Apps Script to trigger the GitHub Actions workflow daily.

Target schedule:

| Parameter | Configuration |
|---|---|
| Frequency | Daily |
| Target Time | 5:30 PM |
| Time Zone | Asia/Kolkata |
| Trigger Function | triggerGitHubWorkflow |

Google Apps Script time-based triggers run approximately at the selected time. The execution may vary slightly.

The final scheduling setup uses Google Apps Script rather than a GitHub cron schedule.

## 28. Step 9 – Final Automated Execution

Once everything is configured, the daily execution process is:

1. Google Apps Script activates at approximately 5:30 PM IST.
2. Apps Script calls the GitHub Actions workflow dispatch API.
3. GitHub Actions starts a new execution.
4. Python downloads the latest available market data.
5. The script calculates momentum scores and rankings.
6. The report is generated.
7. Gmail SMTP sends the report to the configured recipients.
8. The investor reviews the report and prepares for the next trading session.

## 29. Final Project Checklist

- [ ] Python strategy executes successfully.
- [ ] NIFTY Midcap 150 constituents download successfully.
- [ ] Historical price data downloads successfully.
- [ ] Momentum calculations work correctly.
- [ ] Daily entry logic is implemented.
- [ ] Weekly exit logic is implemented.
- [ ] Backtest results are generated.
- [ ] NIFTYBEES benchmark comparison works.
- [ ] GitHub repository is configured.
- [ ] GitHub Actions workflow executes successfully.
- [ ] Gmail secrets are configured.
- [ ] Multiple email recipients are supported.
- [ ] Google Apps Script token is configured securely.
- [ ] Daily trigger is created.
- [ ] Automated email delivery is verified.

---

# FINAL PROJECT SUMMARY

**NIFTY Midcap 150 – Pure Momentum Rotation Strategy**

| Parameter | Latest Result |
|---|---:|
| Initial Capital | ₹1,00,000 |
| Final Portfolio Value | ₹8,07,613.57 |
| Net Profit | ₹7,07,613.57 |
| Total Return | 707.61% |
| CAGR | 51.83% |
| Maximum Drawdown | -38.59% |
| Sharpe Ratio | 1.30 |
| Sortino Ratio | 1.98 |
| Win Rate | 53.49% |
| Profit Factor | 2.71 |
| Average Holding Period | 80.65 days |
| Benchmark CAGR | 9.32% |

**Core Strategy:** Daily Entry + Weekly Exit | Top 2 Entry + Top 5 Exit.

**Automation:** Python + GitHub Actions + Google Apps Script + Gmail SMTP.

**Purpose:** Systematically identify strong momentum stocks, maintain a concentrated portfolio of up to two positions and generate automated daily reports for next-session decision-making.

**Disclaimer:** This project is intended for quantitative research and investment analysis. Backtested performance is hypothetical and does not guarantee future returns. The strategy does not execute live trades automatically. Actual investment decisions remain the responsibility of the investor.
