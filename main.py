
# ==================================================================================================
# NIFTY MIDCAP 150 - DAILY MOMENTUM REPORT
#
# STRATEGY:
#   Universe       : Current NIFTY Midcap 150 constituents
#   Momentum       : 3M, 6M, 12M
#   Weighting      : 50% 3M + 30% 6M + 20% 12M
#   Ranking        : Top 10 stocks
#   Strategy label : Top 2 Entry | Top 5 Exit
#
# REPORT:
#   1. Market Overview
#   2. Top 10 Momentum Ranking
#   3. Strategy Formula
#   4. Data Sources and Disclaimer
#
# RANKING COLOURS:
#   Ranks 1-2  : Green
#   Ranks 3-5  : Yellow
#   Ranks 6-10 : Red
#
# EMAIL:
#   Mobile-friendly responsive layout
#   Only stock heading row is rank-coloured
#   Returns and score row always has a white background
# ==================================================================================================

import os
import sys
import time
import logging
import smtplib
import requests
import pandas as pd
import yfinance as yf

from io import StringIO
from datetime import datetime, time as datetime_time
from zoneinfo import ZoneInfo
from email.message import EmailMessage
from html import escape


# ==================================================================================================
# 1. CONFIGURATION
# ==================================================================================================

TIMEZONE = "Asia/Kolkata"

LOOKBACK_3M = 63
LOOKBACK_6M = 126
LOOKBACK_12M = 252

WEIGHT_3M = 0.50
WEIGHT_6M = 0.30
WEIGHT_12M = 0.20

TOP_N = 10

DOWNLOAD_PERIOD = "2y"
INDEX_DOWNLOAD_PERIOD = "2y"

BATCH_SIZE = 40
MAX_RETRIES = 3
INDEX_MAX_RETRIES = 3
INDEX_RETRY_DELAY_SECONDS = 10
MAX_FALLBACK_AGE_CALENDAR_DAYS = 5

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

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/csv,text/plain,*/*"
}


# Official NSE Capital Market holiday calendar.
# Update these dates whenever NSE publishes a new annual holiday circular
# or an additional trading-session circular.
# Source: https://www.nseindia.in/resources/exchange-communication-holidays
#
# Special sessions are listed separately because they can occur on a
# weekend or on a date otherwise designated as a trading holiday.
NSE_TRADING_HOLIDAYS = {
    2026: {
        "2026-01-15", "2026-01-26",
        "2026-03-03", "2026-03-26", "2026-03-31",
        "2026-04-03", "2026-04-14",
        "2026-05-01", "2026-05-28",
        "2026-06-26", "2026-09-14",
        "2026-10-02", "2026-10-20",
        "2026-11-10", "2026-11-24",
        "2026-12-25",
    },
    2027: {
        "2027-01-26", "2027-03-10", "2027-03-22",
        "2027-03-26", "2027-04-14", "2027-04-15",
        "2027-04-19", "2027-05-17", "2027-06-16",
        # October 29 is omitted here: NSE has scheduled a special
        # Muhurat trading session on this date.
    },
}

NSE_SPECIAL_TRADING_SESSIONS = {
    2026: {"2026-11-08"},  # Diwali Muhurat Trading
    2027: {"2027-10-29"},  # Diwali Muhurat Trading
}


# ==================================================================================================
# 2. LOGGING
# ==================================================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)

logger = logging.getLogger(__name__)


# ==================================================================================================
# 3. DATE HANDLING
# ==================================================================================================

def clean_datetime_index(data):

    data = data.copy()

    index = pd.to_datetime(data.index)

    if index.tz is not None:
        index = index.tz_localize(None)

    data.index = index.normalize()

    return data.sort_index()


def get_expected_nse_session_date(cutoff):

    """Return the latest expected NSE equity session on/before cutoff.

    Weekends and official holidays are skipped. Official special sessions
    are included, even when they fall on weekends or holiday dates.
    The function fails closed if the relevant annual calendar is missing.
    """

    current_date = pd.Timestamp(cutoff).date()

    for _ in range(15):

        date_text = current_date.isoformat()
        year = current_date.year

        if year not in NSE_TRADING_HOLIDAYS or year not in NSE_SPECIAL_TRADING_SESSIONS:
            raise RuntimeError(
                f"NSE holiday calendar for {year} is not configured. "
                "Update NSE_TRADING_HOLIDAYS and NSE_SPECIAL_TRADING_SESSIONS "
                "from the official NSE calendar before running the report."
            )

        if date_text in NSE_SPECIAL_TRADING_SESSIONS[year]:
            return pd.Timestamp(current_date).normalize()

        is_weekday = current_date.weekday() < 5
        is_holiday = date_text in NSE_TRADING_HOLIDAYS[year]

        if is_weekday and not is_holiday:
            return pd.Timestamp(current_date).normalize()

        current_date -= pd.Timedelta(days=1)

    raise RuntimeError(
        "Could not identify the latest expected NSE trading session "
        "within the calendar lookback window."
    )


def get_completed_market_cutoff():

    now = datetime.now(ZoneInfo(TIMEZONE))

    if now.time() < datetime_time(16, 0):
        raw_cutoff = pd.Timestamp(now.date() - pd.Timedelta(days=1))
    else:
        raw_cutoff = pd.Timestamp(now.date())

    return get_expected_nse_session_date(raw_cutoff)


# ==================================================================================================
# 4. GET CURRENT NIFTY MIDCAP 150 CONSTITUENTS
# ==================================================================================================

def get_midcap150_constituents():

    session = requests.Session()
    session.headers.update(HEADERS)

    for url in CONSTITUENT_URLS:

        try:

            logger.info("Trying constituent source: %s", url)

            response = session.get(
                url,
                timeout=(5, 15)
            )

            response.raise_for_status()

            df = pd.read_csv(StringIO(response.text))

            symbol_column = None

            for column in df.columns:

                if str(column).strip().lower() == "symbol":
                    symbol_column = column
                    break

            if symbol_column is None:
                logger.warning("Symbol column not found: %s", url)
                continue

            symbols = (
                df[symbol_column]
                .dropna()
                .astype(str)
                .str.strip()
                .str.upper()
            )

            symbols = symbols[
                (symbols != "") &
                (symbols != "NAN")
            ]

            tickers = [
                symbol if symbol.endswith(".NS") else symbol + ".NS"
                for symbol in symbols
            ]

            tickers = list(dict.fromkeys(tickers))

            if len(tickers) < MINIMUM_RANKED_STOCKS:

                logger.warning(
                    "Only %s constituents found. Trying next source.",
                    len(tickers)
                )

                continue

            logger.info(
                "Successfully loaded %s current constituents.",
                len(tickers)
            )

            return tickers

        except Exception as error:

            logger.warning(
                "Constituent source error: %s",
                error
            )

    raise RuntimeError(
        "Unable to retrieve a valid NIFTY Midcap 150 constituent list."
    )


# ==================================================================================================
# 5. EXTRACT CLOSE PRICES FROM YFINANCE DATA
# ==================================================================================================

def extract_close(data, ticker=None):

    if data is None or data.empty:
        return None

    try:

        if isinstance(data.columns, pd.MultiIndex):

            close_data = None

            if "Close" in data.columns.get_level_values(0):
                close_data = data["Close"]

            elif "Close" in data.columns.get_level_values(-1):
                close_data = data.xs(
                    "Close",
                    axis=1,
                    level=-1
                )

            if close_data is None:
                return None

            if isinstance(close_data, pd.Series):
                series = close_data

            elif ticker and ticker in close_data.columns:
                series = close_data[ticker]

            elif len(close_data.columns) == 1:
                series = close_data.iloc[:, 0]

            else:
                return None

        else:

            if "Close" not in data.columns:
                return None

            series = data["Close"]

        series = pd.to_numeric(
            series,
            errors="coerce"
        ).dropna()

        if series.empty:
            return None

        series.index = pd.to_datetime(series.index)

        if series.index.tz is not None:
            series.index = series.index.tz_localize(None)

        series.index = series.index.normalize()

        return series.sort_index()

    except Exception as error:

        logger.warning(
            "Unable to extract close prices for %s: %s",
            ticker,
            error
        )

        return None


# ==================================================================================================
# 6. DOWNLOAD STOCK HISTORICAL DATA
# ==================================================================================================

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

        logger.info(
            "Downloading stock batch %s / %s",
            batch_number,
            total_batches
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
                    # Avoid yfinance's concurrent SQLite timezone-cache
                    # access, which can produce "database is locked".
                    threads=False,
                    timeout=30
                )

                if batch_data is not None and not batch_data.empty:
                    break

                logger.warning(
                    "Empty batch response. Attempt %s / %s",
                    attempt,
                    MAX_RETRIES
                )

            except Exception as error:

                logger.warning(
                    "Batch download failed on attempt %s: %s",
                    attempt,
                    error
                )

            if attempt < MAX_RETRIES:
                time.sleep(3 * attempt)

        if batch_data is None or batch_data.empty:

            logger.warning("Skipping failed batch: %s", batch_number)
            continue

        batch_data = clean_datetime_index(batch_data)

        missing_tickers = []

        for ticker in batch:

            series = extract_close(
                batch_data,
                ticker
            )

            if series is not None and not series.empty:
                stock_data[ticker] = series
            else:
                missing_tickers.append(ticker)

        # Retry individual tickers that were absent from the batch response.
        # This recovers isolated failures without discarding an entire batch.
        for ticker in missing_tickers:

            recovered = None

            for attempt in range(1, MAX_RETRIES + 1):

                try:
                    single_data = yf.download(
                        tickers=ticker,
                        period=DOWNLOAD_PERIOD,
                        interval="1d",
                        auto_adjust=True,
                        progress=False,
                        threads=False,
                        timeout=30
                    )

                    recovered = extract_close(single_data, ticker)

                    if recovered is not None and not recovered.empty:
                        stock_data[ticker] = recovered
                        logger.info("Recovered missing ticker individually: %s", ticker)
                        break

                except Exception as error:
                    logger.warning(
                        "Individual retry %s/%s failed for %s: %s",
                        attempt, MAX_RETRIES, ticker, error
                    )

                if attempt < MAX_RETRIES:
                    time.sleep(3 * attempt)

            if ticker not in stock_data:
                logger.warning("Ticker remains unavailable after individual retries: %s", ticker)

        logger.info(
            "Successfully collected data for %s stocks so far.",
            len(stock_data)
        )

        time.sleep(1)

    logger.info(
        "Total stock histories downloaded: %s",
        len(stock_data)
    )

    return stock_data


# ==================================================================================================
# 7. DOWNLOAD INDEX HISTORICAL DATA
# ==================================================================================================

def download_index_data(ticker, expected_date=None):

    logger.info("Downloading index history: %s", ticker)

    latest_close = None

    for attempt in range(1, INDEX_MAX_RETRIES + 1):

        try:

            data = yf.download(
                tickers=ticker,
                period=INDEX_DOWNLOAD_PERIOD,
                interval="1d",
                auto_adjust=True,
                progress=False,
                threads=False,
                timeout=30
            )

            if data is None or data.empty:
                raise RuntimeError("Empty index response.")

            data = clean_datetime_index(data)

            close = extract_close(data, ticker)

            if close is None or close.empty:
                raise RuntimeError("Unable to extract index closing prices.")

            latest_close = close
            latest_date = close.index.max()

            logger.info(
                "Downloaded %s observations for %s; latest date: %s",
                len(close), ticker, latest_date.strftime("%d-%b-%Y")
            )

            if expected_date is None or latest_date >= expected_date:
                return close

            logger.warning(
                "Index data for %s is delayed. Expected at least %s; received %s. "
                "Retry %s/%s.",
                ticker,
                expected_date.strftime("%d-%b-%Y"),
                latest_date.strftime("%d-%b-%Y"),
                attempt,
                INDEX_MAX_RETRIES
            )

        except Exception as error:

            logger.warning(
                "Index download attempt %s/%s failed for %s: %s",
                attempt, INDEX_MAX_RETRIES, ticker, error
            )

        if attempt < INDEX_MAX_RETRIES:
            time.sleep(INDEX_RETRY_DELAY_SECONDS)

    if latest_close is not None:
        logger.error(
            "Returning last available index history for diagnostics only; "
            "latest date is %s and expected date is %s.",
            latest_close.index.max().strftime("%d-%b-%Y"),
            expected_date.strftime("%d-%b-%Y") if expected_date is not None else "not specified"
        )
        return latest_close

    raise RuntimeError(f"Unable to download index data for {ticker}")


# ==================================================================================================
# 8. FILTER COMPLETED MARKET DATA
# ==================================================================================================

def filter_completed_data(series, cutoff):

    series = series.copy()

    series = series[
        series.index <= cutoff
    ]

    return series.dropna().sort_index()


# ==================================================================================================
# 9. MARKET OVERVIEW CALCULATIONS
# ==================================================================================================

def calculate_market_overview(index_name, close_series, signal_date):

    close_series = close_series[
        close_series.index <= signal_date
    ].dropna().sort_index()

    if len(close_series) < 200:

        raise RuntimeError(
            f"Insufficient historical data for 200 DMA: {index_name}"
        )

    latest_close = float(close_series.iloc[-1])
    previous_close = float(close_series.iloc[-2])

    daily_change = (
        (latest_close / previous_close) - 1
    ) * 100

    dma_50 = float(
        close_series.tail(50).mean()
    )

    dma_200 = float(
        close_series.tail(200).mean()
    )

    dma_50_change = (
        (latest_close / dma_50) - 1
    ) * 100

    dma_200_change = (
        (latest_close / dma_200) - 1
    ) * 100

    above_50 = latest_close > dma_50
    above_200 = latest_close > dma_200

    if above_50 and above_200:

        market_position = "Strong"
        market_colour = "green"

    elif not above_50 and not above_200:

        market_position = "Weak"
        market_colour = "red"

    else:

        market_position = "Mixed"
        market_colour = "yellow"

    return {
        "name": index_name,
        "close": latest_close,
        "daily_change": daily_change,
        "dma_50_change": dma_50_change,
        "dma_200_change": dma_200_change,
        "market_position": market_position,
        "market_colour": market_colour
    }


# ==================================================================================================
# 10. CALCULATE MOMENTUM
# ==================================================================================================

def calculate_momentum(series, signal_date):

    series = series[
        series.index <= signal_date
    ].dropna().sort_index()

    required_prices = LOOKBACK_12M + 1

    if len(series) < required_prices:
        return None

    latest_price = float(series.iloc[-1])

    price_3m = float(
        series.iloc[-(LOOKBACK_3M + 1)]
    )

    price_6m = float(
        series.iloc[-(LOOKBACK_6M + 1)]
    )

    price_12m = float(
        series.iloc[-(LOOKBACK_12M + 1)]
    )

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
        WEIGHT_3M * return_3m +
        WEIGHT_6M * return_6m +
        WEIGHT_12M * return_12m
    )

    returns = [
        return_3m,
        return_6m,
        return_12m
    ]

    if all(value > 0 for value in returns):

        consistency = "Strong"
        consistency_colour = "green"

    elif all(value < 0 for value in returns):

        consistency = "Weak"
        consistency_colour = "red"

    else:

        consistency = "Mixed"
        consistency_colour = "yellow"

    return {
        "return_3m": return_3m,
        "return_6m": return_6m,
        "return_12m": return_12m,
        "score": score,
        "consistency": consistency,
        "consistency_colour": consistency_colour
    }


# ==================================================================================================
# 11. GENERATE TOP 10 RANKING
# ==================================================================================================

def generate_rankings(stock_data, signal_date):

    rankings = []

    for ticker, series in stock_data.items():

        series = series[
            series.index <= signal_date
        ].dropna().sort_index()

        if series.empty or series.index[-1] != signal_date:
            continue

        momentum = calculate_momentum(
            series,
            signal_date
        )

        if momentum is None:
            continue

        rankings.append({
            "stock": ticker.replace(".NS", ""),
            "current_price": float(series.iloc[-1]),
            **momentum
        })

    if len(rankings) < MINIMUM_RANKED_STOCKS:

        raise RuntimeError(
            f"Only {len(rankings)} stocks could be ranked. "
            f"At least {MINIMUM_RANKED_STOCKS} are required. "
            "Report not sent to avoid publishing an incomplete ranking."
        )

    df = pd.DataFrame(rankings)

    df = df.sort_values(
        by="score",
        ascending=False
    ).reset_index(drop=True)

    df["rank"] = df.index + 1

    logger.info(
        "Successfully ranked %s stocks.",
        len(df)
    )

    return df.head(TOP_N), len(df)


# ==================================================================================================
# 12. FORMATTING HELPERS
# ==================================================================================================

def format_number(value):

    return f"{value:,.2f}"


def format_percentage(value):

    sign = "+" if value > 0 else ""

    return f"{sign}{value:.2f}%"


def get_rank_row_colour(rank):

    # Ranks 1-2: Green

    if rank <= 2:
        return "#E2F3E5"

    # Ranks 3-5: Yellow

    if rank <= 5:
        return "#FFF3CD"

    # Ranks 6-10: Red

    return "#FCE4E4"


def get_change_colour(value):

    if value > 0:
        return "#216B36"

    if value < 0:
        return "#963B3B"

    return "#555555"


def get_badge_style(colour):

    styles = {
        "green": (
            "background-color:#DDF2E1;"
            "color:#216B36;"
            "border:1px solid #B7DFC0;"
        ),
        "yellow": (
            "background-color:#FFF1CC;"
            "color:#805B00;"
            "border:1px solid #F0D98C;"
        ),
        "red": (
            "background-color:#F9DEDE;"
            "color:#963B3B;"
            "border:1px solid #EDBABA;"
        )
    }

    return styles.get(
        colour,
        "background-color:#EEEEEE;color:#444444;"
    )


def create_badge(text, colour):

    style = get_badge_style(colour)

    return (
        f'<span style="{style}'
        'display:inline-block;'
        'padding:5px 9px;'
        'border-radius:5px;'
        'font-size:11px;'
        'font-weight:bold;'
        'letter-spacing:0.3px;">'
        f'{escape(str(text).upper())}'
        '</span>'
    )


def create_change_html(value):

    colour = get_change_colour(value)

    return (
        f'<span style="color:{colour};font-weight:bold;">'
        f'{format_percentage(value)}'
        '</span>'
    )


# ==================================================================================================
# 13. BUILD MOBILE-FRIENDLY MARKET OVERVIEW
# ==================================================================================================

def build_market_overview_html(market_data):

    cards = ""

    for item in market_data:

        cards += f"""
        <table role="presentation"
               cellpadding="0" cellspacing="0" border="0"
               width="100%"
               style="width:100%;border-collapse:collapse;
                      margin-top:12px;border:1px solid #E5E7EB;
                      background-color:#FFFFFF;">

            <tr>
                <td colspan="2"
                    style="padding:12px;
                           background-color:#F3F4F6;
                           font-size:14px;
                           font-weight:bold;
                           color:#222222;">
                    {escape(item["name"])}
                </td>
            </tr>

            <tr>
                <td width="50%"
                    style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           font-size:12px;color:#666666;">
                    Close
                </td>

                <td width="50%"
                    style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;
                           font-size:13px;font-weight:bold;">
                    {format_number(item["close"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           font-size:12px;color:#666666;">
                    Daily Change
                </td>

                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;font-size:13px;">
                    {create_change_html(item["daily_change"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           font-size:12px;color:#666666;">
                    50 DMA Change
                </td>

                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;font-size:13px;">
                    {create_change_html(item["dma_50_change"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           font-size:12px;color:#666666;">
                    200 DMA Change
                </td>

                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;font-size:13px;">
                    {create_change_html(item["dma_200_change"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           font-size:12px;color:#666666;">
                    Market Position
                </td>

                <td style="padding:11px 12px;text-align:right;">
                    {create_badge(item["market_position"], item["market_colour"])}
                </td>
            </tr>

        </table>
        """

    return cards


# ==================================================================================================
# 14. BUILD MOBILE-FRIENDLY MOMENTUM RANKING
# ==================================================================================================

def build_ranking_html(ranking_df):

    cards = ""

    for _, row in ranking_df.iterrows():

        rank = int(row["rank"])

        heading_colour = get_rank_row_colour(rank)

        consistency_badge = create_badge(
            row["consistency"],
            row["consistency_colour"]
        )

        # IMPORTANT:
        # Only the stock heading row gets the rank-specific colour.
        # The returns and score row always uses a white background.
        # The rank number is displayed without a # symbol.

        cards += f"""
        <table role="presentation"
               cellpadding="0" cellspacing="0" border="0"
               width="100%"
               style="width:100%;
                      border-collapse:collapse;
                      margin-top:10px;
                      border:1px solid #E1E1E1;
                      background-color:#FFFFFF;">

            <!-- COLOURED STOCK HEADING ROW -->

            <tr>

                <td
                    style="padding:12px 10px;
                           background-color:{heading_colour};
                           font-size:13px;
                           font-weight:bold;
                           color:#222222;">

                    <span style="margin-right:8px;">
                        {rank}
                    </span>

                    <span style="color:#222222;">
                        {escape(str(row["stock"]))} - ₹{format_number(row["current_price"])}
                    </span>

                </td>

                <td
                    style="padding:10px 8px;
                           background-color:{heading_colour};
                           text-align:right;
                           white-space:nowrap;">

                    {consistency_badge}

                </td>

            </tr>


            <!-- NORMAL WHITE RETURNS AND SCORE ROW -->

            <tr>

                <td colspan="2"
                    style="padding:0;
                           background-color:#FFFFFF;">

                    <table role="presentation"
                           cellpadding="0" cellspacing="0" border="0"
                           width="100%"
                           style="width:100%;
                                  border-collapse:collapse;
                                  background-color:#FFFFFF;">

                        <tr>

                            <!-- 3M -->

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;
                                            color:#666666;">
                                    3M
                                </div>

                                <div style="font-size:12px;
                                            font-weight:bold;
                                            color:{get_change_colour(row["return_3m"])};">
                                    {format_percentage(row["return_3m"])}
                                </div>

                            </td>


                            <!-- 6M -->

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;
                                            color:#666666;">
                                    6M
                                </div>

                                <div style="font-size:12px;
                                            font-weight:bold;
                                            color:{get_change_colour(row["return_6m"])};">
                                    {format_percentage(row["return_6m"])}
                                </div>

                            </td>


                            <!-- 12M -->

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;
                                            color:#666666;">
                                    12M
                                </div>

                                <div style="font-size:12px;
                                            font-weight:bold;
                                            color:{get_change_colour(row["return_12m"])};">
                                    {format_percentage(row["return_12m"])}
                                </div>

                            </td>


                            <!-- SCORE -->

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;
                                            color:#666666;">
                                    SCORE
                                </div>

                                <div style="font-size:12px;
                                            font-weight:bold;
                                            color:#222222;">
                                    {format_number(row["score"])}
                                </div>

                            </td>

                        </tr>

                    </table>

                </td>

            </tr>

        </table>
        """

    return cards


# ==================================================================================================
# 15. BUILD PLAIN TEXT EMAIL
# ==================================================================================================

def build_plain_text_report(
    signal_date,
    market_data,
    ranking_df,
    total_ranked,
    data_status="On-time data"
):

    lines = []

    lines.append("=" * 65)
    lines.append("NIFTY MIDCAP 150")
    lines.append("DAILY MOMENTUM REPORT")
    lines.append("=" * 65)

    lines.append(
        f"Signal Date: {signal_date.strftime('%d %b %Y')}"
    )
    lines.append(f"Data Status: {data_status}")

    lines.append("")
    lines.append("Top 2 Entry | Top 5 Exit")

    lines.append("")
    lines.append("1. MARKET OVERVIEW")
    lines.append("-" * 65)

    for item in market_data:

        lines.append("")
        lines.append(item["name"])

        lines.append(
            f"Close: {format_number(item['close'])}"
        )

        lines.append(
            f"Daily Change: {format_percentage(item['daily_change'])}"
        )

        lines.append(
            f"50 DMA Change: {format_percentage(item['dma_50_change'])}"
        )

        lines.append(
            f"200 DMA Change: {format_percentage(item['dma_200_change'])}"
        )

        lines.append(
            f"Market Position: {item['market_position']}"
        )

    lines.append("")
    lines.append("2. TOP 10 MOMENTUM RANKING")
    lines.append("-" * 65)

    for _, row in ranking_df.iterrows():

        # Rank number without the # symbol.

        lines.append(
            f"{int(row['rank'])} {row['stock']} - "
            f"₹{format_number(row['current_price'])} | "
            f"{row['consistency']} | "
            f"Score: {format_number(row['score'])}"
        )

        lines.append(
            f"3M: {format_percentage(row['return_3m'])} | "
            f"6M: {format_percentage(row['return_6m'])} | "
            f"12M: {format_percentage(row['return_12m'])}"
        )

    lines.append("")
    lines.append("3. STRATEGY FORMULA")
    lines.append("-" * 65)

    lines.append(
        "Momentum Score = (50% x 3M Return) + "
        "(30% x 6M Return) + (20% x 12M Return)"
    )

    lines.append("")
    lines.append(
        "3M = 63 trading sessions | "
        "6M = 126 trading sessions | "
        "12M = 252 trading sessions"
    )

    lines.append("")
    lines.append("DATA SOURCES AND DISCLAIMER")
    lines.append("-" * 65)

    lines.append(
        "Constituent universe: NSE Indices current NIFTY Midcap 150 list."
    )

    lines.append(
        "Historical prices: Yahoo Finance adjusted daily closing prices."
    )

    lines.append(
        f"Stocks successfully ranked: {total_ranked}."
    )

    lines.append(
        "This report is for informational and research purposes only. "
        "It is not personalized investment advice. Review the data "
        "before making any investment decision."
    )

    lines.append("")
    lines.append("Automated daily report.")

    return "\n".join(lines)


# ==================================================================================================
# 16. BUILD RESPONSIVE HTML EMAIL
# ==================================================================================================

def build_html_report(
    signal_date,
    market_data,
    ranking_df,
    total_ranked,
    data_status="On-time data"
):

    market_html = build_market_overview_html(
        market_data
    )

    ranking_html = build_ranking_html(
        ranking_df
    )

    signal_date_text = signal_date.strftime(
        "%d %b %Y"
    )
    data_status_text = escape(data_status)

    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">

        <meta name="viewport"
              content="width=device-width, initial-scale=1.0">

        <style>

            body {{
                margin: 0;
                padding: 0;
                background-color: #F5F6F8;
                font-family: Arial, Helvetica, sans-serif;
                color: #222222;
                -webkit-text-size-adjust: 100%;
            }}

            .email-container {{
                width: 100%;
                max-width: 700px;
                margin: 0 auto;
                background-color: #FFFFFF;
            }}

            .content {{
                padding: 22px;
            }}

            .section-title {{
                font-size: 17px;
                margin: 0 0 12px 0;
                padding-bottom: 10px;
                border-bottom: 2px solid #263445;
            }}

            @media only screen and (max-width: 600px) {{

                .content {{
                    padding: 12px !important;
                }}

                .header {{
                    padding: 20px 15px !important;
                }}

                .main-title {{
                    font-size: 19px !important;
                }}

                .section-title {{
                    font-size: 16px !important;
                }}

            }}

        </style>

    </head>

    <body>

        <table role="presentation"
               cellpadding="0" cellspacing="0" border="0"
               width="100%"
               style="width:100%;background-color:#F5F6F8;">

            <tr>

                <td align="center" style="padding:10px;">

                    <table role="presentation"
                           cellpadding="0" cellspacing="0" border="0"
                           width="100%"
                           class="email-container"
                           style="width:100%;
                                  max-width:700px;
                                  background-color:#FFFFFF;
                                  border:1px solid #E5E7EB;">

                        <!-- HEADER -->

                        <tr>

                            <td class="header"
                                style="background-color:#263445;
                                       color:#FFFFFF;
                                       padding:24px 20px;">

                                <h1 class="main-title"
                                    style="margin:0;
                                           font-size:22px;
                                           letter-spacing:0.5px;">

                                    NIFTY MIDCAP 150

                                </h1>

                                <p style="margin:7px 0 0 0;font-size:15px;">

                                    DAILY MOMENTUM REPORT

                                </p>

                                <p style="margin:14px 0 0 0;
                                          font-size:13px;
                                          color:#DCE3EB;">

                                    Signal Date:
                                    <strong>{signal_date_text}</strong>

                                </p>

                                <p style="margin:6px 0 0 0;
                                          font-size:12px;
                                          color:#DCE3EB;">

                                    Data Status: <strong>{data_status_text}</strong>

                                </p>

                                <p style="margin:6px 0 0 0;
                                          font-size:13px;
                                          color:#DCE3EB;">

                                    Top 2 Entry | Top 5 Exit

                                </p>

                            </td>

                        </tr>


                        <!-- MAIN CONTENT -->

                        <tr>

                            <td class="content">


                                <!-- 1. MARKET OVERVIEW -->

                                <h2 class="section-title">

                                    1. MARKET OVERVIEW

                                </h2>

                                {market_html}


                                <!-- 2. TOP 10 MOMENTUM RANKING -->

                                <div style="height:30px;line-height:30px;">
                                    &nbsp;
                                </div>

                                <h2 class="section-title">

                                    2. TOP 10 MOMENTUM RANKING

                                </h2>

                                <p style="font-size:12px;
                                          color:#666666;
                                          margin:0 0 12px 0;
                                          line-height:1.5;">

                                    Ranked by weighted 3M, 6M and 12M momentum.

                                </p>

                                {ranking_html}


                                <!-- 3. STRATEGY FORMULA -->

                                <div style="margin-top:30px;
                                            padding:16px;
                                            background-color:#F3F4F6;
                                            border-radius:5px;">

                                    <h2 style="font-size:15px;
                                               margin:0 0 12px 0;">

                                        3. STRATEGY FORMULA

                                    </h2>

                                    <p style="font-size:13px;
                                              margin:0;
                                              line-height:1.8;">

                                        <strong>Momentum Score</strong> =
                                        (50% × 3M Return) +
                                        (30% × 6M Return) +
                                        (20% × 12M Return)

                                    </p>

                                    <p style="font-size:11px;
                                              color:#666666;
                                              margin:10px 0 0 0;
                                              line-height:1.6;">

                                        3M = 63 trading sessions<br>
                                        6M = 126 trading sessions<br>
                                        12M = 252 trading sessions

                                    </p>

                                </div>


                                <!-- DATA SOURCES AND DISCLAIMER -->

                                <div style="margin-top:26px;
                                            padding-top:15px;
                                            border-top:1px solid #E5E7EB;">

                                    <h2 style="font-size:14px;
                                               margin:0 0 10px 0;">

                                        DATA SOURCES AND DISCLAIMER

                                    </h2>

                                    <p style="font-size:11px;
                                              color:#666666;
                                              line-height:1.7;
                                              margin:0;">

                                        Constituent universe: NSE Indices
                                        current NIFTY Midcap 150 constituent list.

                                        <br>

                                        Historical prices: Yahoo Finance
                                        adjusted daily closing prices.

                                        <br>

                                        Stocks successfully ranked: {total_ranked}.

                                        <br><br>

                                        This report is for informational and
                                        research purposes only. It is not
                                        personalized investment advice.
                                        Review the data before making any
                                        investment decision.

                                    </p>

                                </div>


                                <!-- FOOTER -->

                                <p style="font-size:10px;
                                          color:#999999;
                                          text-align:center;
                                          margin-top:25px;">

                                    Automated NIFTY Midcap 150 Daily Momentum Report

                                </p>

                            </td>

                        </tr>

                    </table>

                </td>

            </tr>

        </table>

    </body>
    </html>
    """


# ==================================================================================================
# 17. SEND EMAIL
# ==================================================================================================


# ==================================================================================================
# 17. SEND EMAIL - SUPPORT MULTIPLE RECIPIENTS
# ==================================================================================================

def send_email(subject, plain_text, html_content):

    if not EMAIL_FROM:
        raise RuntimeError("GMAIL_ADDRESS secret is missing.")

    if not EMAIL_PASSWORD:
        raise RuntimeError("GMAIL_APP_PASSWORD secret is missing.")

    if not EMAIL_TO:
        raise RuntimeError("EMAIL_TO secret is missing.")

    # Split multiple email addresses separated by commas
    recipients = [
        email.strip()
        for email in EMAIL_TO.replace(";", ",").split(",")
        if email.strip()
    ]

    if not recipients:
        raise RuntimeError("No valid email recipients found.")

    message = EmailMessage()

    message["Subject"] = subject
    message["From"] = EMAIL_FROM

    # Display all recipients in the To field
    message["To"] = ", ".join(recipients)

    message.set_content(plain_text)

    message.add_alternative(
        html_content,
        subtype="html"
    )

    logger.info(
        "Connecting to Gmail SMTP..."
    )

    with smtplib.SMTP_SSL(
        SMTP_SERVER,
        SMTP_PORT,
        timeout=30
    ) as server:

        server.login(
            EMAIL_FROM,
            EMAIL_PASSWORD
        )

        server.send_message(
            message,
            from_addr=EMAIL_FROM,
            to_addrs=recipients
        )

    logger.info(
        "Email successfully sent to %s recipients: %s",
        len(recipients),
        ", ".join(recipients)
    )



# ==================================================================================================
# 18. MAIN EXECUTION
# ==================================================================================================

def main():

    start_time = time.time()

    logger.info("=" * 75)
    logger.info("NIFTY MIDCAP 150 DAILY MOMENTUM REPORT")
    logger.info("=" * 75)

    cutoff = get_completed_market_cutoff()

    logger.info(
        "Market data cutoff: %s",
        cutoff.strftime("%d-%b-%Y")
    )


    # STEP 1: GET CURRENT CONSTITUENTS

    logger.info("Fetching current NIFTY Midcap 150 constituents...")

    tickers = get_midcap150_constituents()


    # STEP 2: DOWNLOAD STOCK DATA

    logger.info("Downloading historical stock data...")

    stock_data = download_stock_data(tickers)

    if not stock_data:
        raise RuntimeError("No stock price data was downloaded.")


    # STEP 3: DOWNLOAD INDEX DATA

    logger.info("Downloading NIFTY 50 data...")

    nifty50_close = download_index_data(
        NIFTY_50_TICKER,
        expected_date=cutoff
    )

    logger.info("Downloading NIFTY Midcap 150 data...")

    midcap_close = download_index_data(
        NIFTY_MIDCAP_TICKER,
        expected_date=cutoff
    )


    # STEP 4: FIND LATEST COMMON COMPLETED SIGNAL DATE

    nifty50_close = filter_completed_data(
        nifty50_close,
        cutoff
    )

    midcap_close = filter_completed_data(
        midcap_close,
        cutoff
    )

    common_dates = nifty50_close.index.intersection(
        midcap_close.index
    )

    if len(common_dates) == 0:
        raise RuntimeError("No common completed index trading date found.")

    signal_date = common_dates.max()

    # Prefer the expected NSE session, but do not fail the daily report
    # merely because Yahoo Finance has not published that session yet.
    # Use the latest date shared by BOTH indices and label the report clearly.
    data_lag_days = (cutoff - signal_date).days

    if data_lag_days < 0:
        raise RuntimeError(
            "Common index date is later than the expected market cutoff. "
            "Refusing to use future-dated data."
        )

    if data_lag_days > MAX_FALLBACK_AGE_CALENDAR_DAYS:
        raise RuntimeError(
            "Yahoo Finance index data is too stale for a safe fallback. "
            f"Expected session: {cutoff.strftime('%d-%b-%Y')}; "
            f"latest common date: {signal_date.strftime('%d-%b-%Y')}; "
            f"lag: {data_lag_days} calendar days. "
            "Report not sent because the available market data is older "
            "than the configured fallback limit."
        )

    if signal_date == cutoff:
        data_status = "On-time data"
        logger.info(
            "Both indices contain the expected NSE session: %s",
            signal_date.strftime("%d-%b-%Y")
        )
    else:
        data_status = (
            f"Delayed data — latest common session; "
            f"{data_lag_days} calendar day(s) behind expected session "
            f"{cutoff.strftime('%d-%b-%Y')}"
        )
        logger.warning(
            "Yahoo Finance data is delayed. Expected session: %s; "
            "using latest common completed session: %s (%s calendar days behind).",
            cutoff.strftime("%d-%b-%Y"),
            signal_date.strftime("%d-%b-%Y"),
            data_lag_days
        )


    # STEP 5: MARKET OVERVIEW

    logger.info("Calculating market overview and moving averages...")

    market_data = [

        calculate_market_overview(
            "NIFTY 50",
            nifty50_close,
            signal_date
        ),

        calculate_market_overview(
            "NIFTY Midcap 150",
            midcap_close,
            signal_date
        )

    ]


    # STEP 6: MOMENTUM RANKING

    logger.info("Calculating stock momentum rankings...")

    ranking_df, total_ranked = generate_rankings(
        stock_data,
        signal_date
    )


    # STEP 7: BUILD EMAIL

    date_text = signal_date.strftime("%d-%b-%Y")

    subject_status = " | DELAYED DATA" if signal_date < cutoff else ""
    subject = (
        f"NIFTY Midcap 150 Daily Momentum Report | {date_text}{subject_status}"
    )

    plain_text = build_plain_text_report(
        signal_date,
        market_data,
        ranking_df,
        total_ranked,
        data_status=data_status
    )

    html_content = build_html_report(
        signal_date,
        market_data,
        ranking_df,
        total_ranked,
        data_status=data_status
    )


    # STEP 8: PRINT REPORT TO ACTIONS LOG

    print("\n")
    print(plain_text)
    print("\n")


    # STEP 9: SEND EMAIL

    logger.info("Sending daily momentum report...")

    send_email(
        subject,
        plain_text,
        html_content
    )


    # STEP 10: COMPLETION

    elapsed_time = time.time() - start_time

    logger.info("=" * 75)
    logger.info("REPORT COMPLETED SUCCESSFULLY")
    logger.info("Signal date: %s", date_text)
    logger.info("Stocks ranked: %s", total_ranked)
    logger.info("Execution time: %.2f seconds", elapsed_time)
    logger.info("=" * 75)


# ==================================================================================================
# 19. SCRIPT ENTRY POINT
# ==================================================================================================

if __name__ == "__main__":

    try:

        main()

    except Exception as error:

        logger.exception(
            "DAILY MOMENTUM REPORT FAILED: %s",
            error
        )

        sys.exit(1)
