

# ==========================================================================================
# NIFTY MIDCAP 150 - DAILY PURE MOMENTUM EMAIL REPORT
#
# UNIVERSE:
#   Current NIFTY Midcap 150 constituents from NSE
#
# DATA:
#   Historical adjusted prices from Yahoo Finance
#
# STRATEGY:
#   3M Momentum  = 63 trading sessions
#   6M Momentum  = 126 trading sessions
#   12M Momentum = 252 trading sessions
#
#   Score = 50% x 3M + 30% x 6M + 20% x 12M
#
# REPORT:
#   1. Signal date
#   2. NIFTY 50 overview
#   3. NIFTY Midcap 150 overview
#   4. Top 10 momentum ranking
#
# EMAIL:
#   Gmail SMTP using GitHub Secrets
#
# NO BUY SIGNALS
# NO SELL SIGNALS
# NO PORTFOLIO SECTION
# ==========================================================================================

import os
import sys
import time
import smtplib
import logging
import requests
import pandas as pd
import yfinance as yf

from io import StringIO
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo
from email.message import EmailMessage
from html import escape


# ==========================================================================================
# CONFIGURATION
# ==========================================================================================

TIMEZONE = "Asia/Kolkata"

LOOKBACK_3M = 63
LOOKBACK_6M = 126
LOOKBACK_12M = 252

WEIGHT_3M = 0.50
WEIGHT_6M = 0.30
WEIGHT_12M = 0.20

TOP_N = 10

DOWNLOAD_PERIOD = "2y"
BATCH_SIZE = 40
MAX_RETRIES = 3

MINIMUM_RANKED_STOCKS = 100

NIFTY_50_TICKER = "^NSEI"
NIFTY_MIDCAP_TICKER = "NIFTYMIDCAP150.NS"

CONSTITUENT_URLS = [
    "https://www.niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv",
    "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap150list.csv"
]

EMAIL_FROM = os.environ.get("GMAIL_ADDRESS", "")
EMAIL_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "")
EMAIL_TO = os.environ.get("EMAIL_TO", "")

SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 465

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

log = logging.getLogger("MomentumReport")


# ==========================================================================================
# DATE HELPERS
# ==========================================================================================

def clean_datetime_index(series):

    series = series.copy()

    index = pd.to_datetime(series.index)

    if index.tz is not None:
        index = index.tz_localize(None)

    series.index = index.normalize()

    return series.sort_index()


def get_completed_market_cutoff():

    now = datetime.now(ZoneInfo(TIMEZONE))

    # Do not use today's incomplete daily candle before 4 PM IST.
    if now.time() < dt_time(16, 0):
        return pd.Timestamp(now.date()) - pd.Timedelta(days=1)

    return pd.Timestamp(now.date())


# ==========================================================================================
# DOWNLOAD CURRENT NIFTY MIDCAP 150 CONSTITUENTS
# ==========================================================================================

def get_midcap150_constituents():

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
        ),
        "Accept": "text/csv,text/plain,*/*",
        "Referer": "https://www.niftyindices.com/"
    }

    session = requests.Session()

    for url in CONSTITUENT_URLS:

        try:

            log.info("Trying constituent source: %s", url)

            response = session.get(
                url,
                headers=headers,
                timeout=(5, 12)
            )

            response.raise_for_status()

            df = pd.read_csv(StringIO(response.text))

            df.columns = [
                str(column).strip() for column in df.columns
            ]

            symbol_column = next(
                (
                    column for column in df.columns
                    if column.lower() == "symbol"
                ),
                None
            )

            if symbol_column is None:
                raise ValueError("Symbol column not found.")

            symbols = (
                df[symbol_column]
                .dropna()
                .astype(str)
                .str.strip()
                .str.upper()
                .unique()
                .tolist()
            )

            symbols = [
                symbol + ".NS"
                for symbol in symbols
                if symbol and symbol != "NAN"
            ]

            if len(symbols) < 100:
                raise ValueError(
                    f"Only {len(symbols)} constituents received."
                )

            log.info(
                "Successfully loaded %s constituents.",
                len(symbols)
            )

            return symbols

        except Exception as error:

            log.warning(
                "Constituent source failed: %s",
                error
            )

    raise RuntimeError(
        "Unable to obtain the current NIFTY Midcap 150 constituents. "
        "No report will be sent using an unverified stock universe."
    )


# ==========================================================================================
# EXTRACT CLOSE PRICES FROM YAHOO FINANCE
# ==========================================================================================

def extract_close(data, ticker):

    if data is None or data.empty:
        return None

    try:

        if isinstance(data.columns, pd.MultiIndex):

            if ticker in data.columns.get_level_values(0):

                ticker_data = data[ticker]

                if "Close" in ticker_data.columns:
                    return ticker_data["Close"].dropna()

            if ticker in data.columns.get_level_values(1):

                ticker_data = data.xs(
                    ticker,
                    axis=1,
                    level=1
                )

                if "Close" in ticker_data.columns:
                    return ticker_data["Close"].dropna()

            return None

        if "Close" in data.columns:
            return data["Close"].dropna()

    except Exception as error:

        log.warning(
            "Could not extract %s: %s",
            ticker,
            error
        )

    return None


# ==========================================================================================
# DOWNLOAD STOCK HISTORICAL DATA IN PARALLEL BATCHES
# ==========================================================================================

def download_stock_data(tickers):

    stock_data = {}

    total_batches = (
        len(tickers) + BATCH_SIZE - 1
    ) // BATCH_SIZE

    for batch_number, start in enumerate(
        range(0, len(tickers), BATCH_SIZE),
        start=1
    ):

        batch = tickers[
            start:start + BATCH_SIZE
        ]

        log.info(
            "Downloading batch %s / %s (%s stocks)",
            batch_number,
            total_batches,
            len(batch)
        )

        batch_data = None

        for attempt in range(1, MAX_RETRIES + 1):

            try:

                batch_data = yf.download(
                    tickers=batch,
                    period=DOWNLOAD_PERIOD,
                    interval="1d",
                    auto_adjust=True,
                    group_by="ticker",
                    progress=False,
                    threads=True,
                    timeout=25
                )

                if batch_data is not None and not batch_data.empty:
                    break

                raise RuntimeError("Yahoo returned empty data.")

            except Exception as error:

                log.warning(
                    "Batch %s attempt %s failed: %s",
                    batch_number,
                    attempt,
                    error
                )

                batch_data = None

                if attempt < MAX_RETRIES:
                    time.sleep(attempt * 2)

        if batch_data is None or batch_data.empty:

            log.warning(
                "Skipping failed batch %s.",
                batch_number
            )

            continue

        for ticker in batch:

            close = extract_close(
                batch_data,
                ticker
            )

            if close is None or close.empty:
                continue

            close = clean_datetime_index(close)

            stock_data[ticker] = close

        log.info(
            "Batch %s completed. Total stocks downloaded: %s",
            batch_number,
            len(stock_data)
        )

    log.info(
        "Successfully downloaded %s stock histories.",
        len(stock_data)
    )

    return stock_data


# ==========================================================================================
# DOWNLOAD INDEX DATA
# ==========================================================================================

def download_index_data(ticker):

    for attempt in range(1, MAX_RETRIES + 1):

        try:

            log.info("Downloading index: %s", ticker)

            data = yf.download(
                ticker,
                period="1mo",
                interval="1d",
                auto_adjust=True,
                progress=False,
                threads=False,
                timeout=25
            )

            close = extract_close(
                data,
                ticker
            )

            if close is not None and len(close) >= 2:

                return clean_datetime_index(close)

            raise RuntimeError("Insufficient index data.")

        except Exception as error:

            log.warning(
                "Index %s attempt %s failed: %s",
                ticker,
                attempt,
                error
            )

            if attempt < MAX_RETRIES:
                time.sleep(attempt * 2)

    raise RuntimeError(
        f"Unable to download index data: {ticker}"
    )


# ==========================================================================================
# FILTER COMPLETED MARKET DATA
# ==========================================================================================

def filter_completed_data(series, cutoff):

    if series is None or series.empty:
        return pd.Series(dtype=float)

    series = clean_datetime_index(series)

    return series[
        series.index <= cutoff
    ].dropna().sort_index()


# ==========================================================================================
# MARKET OVERVIEW
# ==========================================================================================

def calculate_market_overview(close):

    close = close.dropna()

    if len(close) < 2:
        return None

    latest_close = float(close.iloc[-1])
    previous_close = float(close.iloc[-2])

    daily_change = (
        (latest_close / previous_close) - 1
    ) * 100

    if daily_change > 0:
        trend = "UP"
    elif daily_change < 0:
        trend = "DOWN"
    else:
        trend = "FLAT"

    return {
        "close": latest_close,
        "change": daily_change,
        "trend": trend
    }


# ==========================================================================================
# MOMENTUM CALCULATION
# ==========================================================================================

def calculate_momentum(close):

    close = close.dropna()

    required_data = LOOKBACK_12M + 1

    if len(close) < required_data:
        return None

    latest_price = float(close.iloc[-1])

    price_3m = float(
        close.iloc[-(LOOKBACK_3M + 1)]
    )

    price_6m = float(
        close.iloc[-(LOOKBACK_6M + 1)]
    )

    price_12m = float(
        close.iloc[-(LOOKBACK_12M + 1)]
    )

    if min(
        latest_price,
        price_3m,
        price_6m,
        price_12m
    ) <= 0:
        return None

    return_3m = (
        (latest_price / price_3m) - 1
    ) * 100

    return_6m = (
        (latest_price / price_6m) - 1
    ) * 100

    return_12m = (
        (latest_price / price_12m) - 1
    ) * 100

    score = (
        WEIGHT_3M * return_3m
        + WEIGHT_6M * return_6m
        + WEIGHT_12M * return_12m
    )

    return {
        "Latest_Price": latest_price,
        "Return_3M": return_3m,
        "Return_6M": return_6m,
        "Return_12M": return_12m,
        "Score": score
    }


# ==========================================================================================
# GENERATE MOMENTUM RANKINGS
# ==========================================================================================

def generate_rankings(stock_data, signal_date):

    results = []

    for ticker, close in stock_data.items():

        close = filter_completed_data(
            close,
            signal_date
        )

        if close.empty:
            continue

        # Only use stocks with a closing price on the signal date.
        if close.index[-1] != signal_date:
            continue

        momentum = calculate_momentum(close)

        if momentum is None:
            continue

        results.append({

            "Stock": ticker.replace(".NS", ""),

            "Latest_Price": momentum["Latest_Price"],

            "3M_Return": momentum["Return_3M"],

            "6M_Return": momentum["Return_6M"],

            "12M_Return": momentum["Return_12M"],

            "Score": momentum["Score"]

        })

    if len(results) < MINIMUM_RANKED_STOCKS:

        raise RuntimeError(
            f"Only {len(results)} stocks could be ranked. "
            f"Minimum required: {MINIMUM_RANKED_STOCKS}. "
            "Report cancelled to prevent an incomplete ranking."
        )

    ranking_df = pd.DataFrame(results)

    ranking_df = ranking_df.sort_values(
        by="Score",
        ascending=False
    ).reset_index(drop=True)

    ranking_df.insert(
        0,
        "Rank",
        range(1, len(ranking_df) + 1)
    )

    return ranking_df


# ==========================================================================================
# FORMAT EMAIL REPORT
# ==========================================================================================

def build_email_report(
    signal_date,
    nifty50,
    midcap150,
    ranking_df
):

    date_text = signal_date.strftime("%d-%b-%Y")

    subject = (
        f"NIFTY Midcap 150 Momentum Report | {date_text}"
    )

    top_stocks = ranking_df.head(TOP_N)

    lines = []

    lines.append(
        "NIFTY MIDCAP 150 - DAILY MOMENTUM REPORT"
    )

    lines.append("=" * 75)

    lines.append(f"Signal Date : {date_text}")

    lines.append("Strategy    : Top 2 Entry | Top 5 Exit")

    lines.append("")

    lines.append("1. MARKET OVERVIEW")

    lines.append("-" * 75)

    lines.append(
        f"{'Index':<24}{'Close':>15}{'Daily Change':>18}{'Trend':>12}"
    )

    lines.append("-" * 75)

    lines.append(
        f"{'NIFTY 50':<24}"
        f"{nifty50['close']:>15,.2f}"
        f"{nifty50['change']:>17.2f}%"
        f"{nifty50['trend']:>12}"
    )

    lines.append(
        f"{'NIFTY MIDCAP 150':<24}"
        f"{midcap150['close']:>15,.2f}"
        f"{midcap150['change']:>17.2f}%"
        f"{midcap150['trend']:>12}"
    )

    lines.append("")

    lines.append("2. MOMENTUM RANKING - TOP 10")

    lines.append("-" * 75)

    lines.append(
        f"{'Rank':<7}"
        f"{'Stock':<18}"
        f"{'3M':>10}"
        f"{'6M':>10}"
        f"{'12M':>10}"
        f"{'Score':>10}"
    )

    lines.append("-" * 75)

    for _, row in top_stocks.iterrows():

        lines.append(
            f"{int(row['Rank']):<7}"
            f"{row['Stock']:<18}"
            f"{row['3M_Return']:>9.2f}%"
            f"{row['6M_Return']:>9.2f}%"
            f"{row['12M_Return']:>9.2f}%"
            f"{row['Score']:>10.2f}"
        )

    lines.append("-" * 75)

    lines.append("")

    lines.append("Momentum Formula:")

    lines.append(
        "50% x 3M Return + 30% x 6M Return + 20% x 12M Return"
    )

    lines.append("")

    lines.append(
        f"Stocks successfully ranked: {len(ranking_df)}"
    )

    lines.append("")

    lines.append(
        "Data note: Historical prices use Yahoo Finance adjusted closes. "
        "Constituent universe is obtained from NSE Indices."
    )

    lines.append("")

    lines.append(
        "This report is for informational purposes. "
        "It does not execute trades."
    )

    plain_text = "\n".join(lines)

    # HTML email version
    html_rows = ""

    for _, row in top_stocks.iterrows():

        html_rows += f"""
        <tr>
            <td>{int(row['Rank'])}</td>
            <td><b>{escape(str(row['Stock']))}</b></td>
            <td>{row['3M_Return']:.2f}%</td>
            <td>{row['6M_Return']:.2f}%</td>
            <td>{row['12M_Return']:.2f}%</td>
            <td><b>{row['Score']:.2f}</b></td>
        </tr>
        """

    html_body = f"""
    <html>
    <body style="font-family:Arial,sans-serif;color:#222;max-width:850px;">

        <h2>NIFTY MIDCAP 150 - DAILY MOMENTUM REPORT</h2>

        <p>
            <b>Signal Date:</b> {date_text}<br>
            <b>Strategy:</b> Top 2 Entry | Top 5 Exit
        </p>

        <h3>1. MARKET OVERVIEW</h3>

        <table cellpadding="9" cellspacing="0"
               style="border-collapse:collapse;width:100%;">

            <tr style="background:#eeeeee;">
                <th align="left">Index</th>
                <th>Close</th>
                <th>Daily Change</th>
                <th>Trend</th>
            </tr>

            <tr>
                <td>NIFTY 50</td>
                <td align="right">{nifty50['close']:,.2f}</td>
                <td align="right">{nifty50['change']:.2f}%</td>
                <td align="center">{nifty50['trend']}</td>
            </tr>

            <tr>
                <td>NIFTY MIDCAP 150</td>
                <td align="right">{midcap150['close']:,.2f}</td>
                <td align="right">{midcap150['change']:.2f}%</td>
                <td align="center">{midcap150['trend']}</td>
            </tr>

        </table>

        <h3>2. MOMENTUM RANKING - TOP 10</h3>

        <table cellpadding="9" cellspacing="0"
               style="border-collapse:collapse;width:100%;">

            <tr style="background:#eeeeee;">
                <th>Rank</th>
                <th>Stock</th>
                <th>3M Return</th>
                <th>6M Return</th>
                <th>12M Return</th>
                <th>Score</th>
            </tr>

            {html_rows}

        </table>

        <br>

        <p>
            <b>Momentum Formula:</b><br>
            50% x 3M Return + 30% x 6M Return + 20% x 12M Return
        </p>

        <p>
            <b>Stocks successfully ranked:</b> {len(ranking_df)}
        </p>

        <hr>

        <small>
            Historical prices use Yahoo Finance adjusted closes.
            The constituent universe is obtained from NSE Indices.
            This report is informational and does not execute trades.
        </small>

    </body>
    </html>
    """

    return subject, plain_text, html_body


# ==========================================================================================
# SEND EMAIL THROUGH GMAIL
# ==========================================================================================

def send_email(subject, plain_text, html_body):

    if not EMAIL_FROM or not EMAIL_PASSWORD or not EMAIL_TO:

        raise RuntimeError(
            "Missing email credentials. Check GitHub Secrets: "
            "GMAIL_ADDRESS, GMAIL_APP_PASSWORD and EMAIL_TO."
        )

    message = EmailMessage()

    message["Subject"] = subject
    message["From"] = EMAIL_FROM
    message["To"] = EMAIL_TO

    message.set_content(plain_text)

    message.add_alternative(
        html_body,
        subtype="html"
    )

    log.info("Connecting to Gmail SMTP...")

    with smtplib.SMTP_SSL(
        SMTP_SERVER,
        SMTP_PORT,
        timeout=30
    ) as server:

        server.login(
            EMAIL_FROM,
            EMAIL_PASSWORD
        )

        server.send_message(message)

    log.info(
        "Email successfully sent to %s",
        EMAIL_TO
    )


# ==========================================================================================
# MAIN RUNNER
# ==========================================================================================

def main():

    start_time = time.time()

    log.info("=" * 70)
    log.info("Starting NIFTY Midcap 150 Momentum Report")
    log.info("=" * 70)

    cutoff = get_completed_market_cutoff()

    log.info(
        "Completed market cutoff: %s",
        cutoff.strftime("%d-%b-%Y")
    )

    # STEP 1: CURRENT CONSTITUENTS

    log.info("STEP 1: Loading current constituents.")

    tickers = get_midcap150_constituents()

    # STEP 2: HISTORICAL STOCK PRICES

    log.info("STEP 2: Downloading historical stock prices.")

    stock_data = download_stock_data(tickers)

    if len(stock_data) < MINIMUM_RANKED_STOCKS:
        raise RuntimeError(
            f"Only {len(stock_data)} stock histories downloaded. "
            "Report cancelled."
        )

    # STEP 3: INDEX PRICES

    log.info("STEP 3: Downloading index prices.")

    nifty50_close = download_index_data(
        NIFTY_50_TICKER
    )

    midcap_close = download_index_data(
        NIFTY_MIDCAP_TICKER
    )

    nifty50_close = filter_completed_data(
        nifty50_close,
        cutoff
    )

    midcap_close = filter_completed_data(
        midcap_close,
        cutoff
    )

    if nifty50_close.empty or midcap_close.empty:
        raise RuntimeError(
            "Completed index data is unavailable."
        )

    # STEP 4: COMMON SIGNAL DATE

    common_dates = nifty50_close.index.intersection(
        midcap_close.index
    )

    if len(common_dates) == 0:
        raise RuntimeError(
            "No common completed index date found."
        )

    signal_date = common_dates[-1]

    log.info(
        "Signal date: %s",
        signal_date.strftime("%d-%b-%Y")
    )

    nifty50_close = nifty50_close[
        nifty50_close.index <= signal_date
    ]

    midcap_close = midcap_close[
        midcap_close.index <= signal_date
    ]

    # STEP 5: MARKET OVERVIEW

    nifty50 = calculate_market_overview(
        nifty50_close
    )

    midcap150 = calculate_market_overview(
        midcap_close
    )

    if nifty50 is None or midcap150 is None:
        raise RuntimeError(
            "Unable to calculate market overview."
        )

    # STEP 6: MOMENTUM RANKING

    log.info("STEP 6: Calculating momentum rankings.")

    ranking_df = generate_rankings(
        stock_data,
        signal_date
    )

    log.info(
        "Successfully ranked %s stocks.",
        len(ranking_df)
    )

    # STEP 7: BUILD REPORT

    subject, plain_text, html_body = build_email_report(
        signal_date,
        nifty50,
        midcap150,
        ranking_df
    )

    print("\n" + plain_text + "\n")

    # STEP 8: SEND EMAIL

    log.info("STEP 8: Sending email report.")

    send_email(
        subject,
        plain_text,
        html_body
    )

    elapsed = time.time() - start_time

    log.info("=" * 70)
    log.info("REPORT COMPLETED SUCCESSFULLY")
    log.info("Execution time: %.2f seconds", elapsed)
    log.info("=" * 70)


# ==========================================================================================
# EXECUTION
# ==========================================================================================

if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        log.exception(
            "REPORT FAILED: %s",
            error
        )

        sys.exit(1)
