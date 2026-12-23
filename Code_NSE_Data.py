
# ==================================================================================================
# NIFTY MIDCAP 150 - DAILY MOMENTUM REPORT
#
# DATA:
#   Constituents : NSE Indices current NIFTY Midcap 150 list
#   Stock prices : NSE official UDiFF Bhavcopy
#   Index prices : NSE official daily index archive
#   Storage      : In-memory only (no CSV/database history)
#
# MOMENTUM:
#   3M = 63 trading sessions
#   6M = 126 trading sessions
#   12M = 252 trading sessions
#   Score = 50% 3M + 30% 6M + 20% 12M
#
# EMAIL:
#   Responsive mobile and laptop layout
#   Centred NIFTY MIDCAP 150 heading
#   Market overview cards
#   Two-row momentum ranking cards
#   Rank 1-2  : Light green
#   Rank 3-5  : Light yellow
#   Rank 6-10 : Light red
#   Strong / Mixed / Weak momentum badges
#
# ==================================================================================================

import os
import sys
import time
import logging
import smtplib
import requests
import pandas as pd

from io import StringIO, BytesIO
from zipfile import ZipFile
from datetime import datetime, timedelta, time as datetime_time
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.message import EmailMessage
from email.utils import formatdate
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

# Approximately two years of calendar history.
# This provides sufficient trading sessions for 12M momentum.
HISTORY_CALENDAR_DAYS = 730

# NSE download settings
MAX_WORKERS = 3
MAX_RETRIES = 3
REQUEST_TIMEOUT = (10, 40)

MINIMUM_CONSTITUENTS = 100
MINIMUM_RANKED_STOCKS = 100

# Market index names
NIFTY_50_NAME = "NIFTY 50"
MIDCAP_150_NAME = "NIFTY MIDCAP 150"

# NSE sources
CONSTITUENT_URLS = [
    "https://www.niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv",
    "https://nsearchives.nseindia.com/content/indices/ind_niftymidcap150list.csv"
]

BHAVCOPY_URL = (
    "https://nsearchives.nseindia.com/content/cm/"
    "BhavCopy_NSE_CM_0_0_0_{date}_F_0000.csv.zip"
)

INDEX_URL = (
    "https://archives.nseindia.com/content/indices/"
    "ind_close_all_{date}.csv"
)

# Gmail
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
    "Accept": "text/csv,text/plain,application/zip,*/*",
    "Referer": "https://www.nseindia.com/"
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
# 3. GENERAL HELPERS
# ==================================================================================================

def normalize_column_name(value):
    """Normalize NSE column names for consistent parsing."""

    return (
        str(value)
        .strip()
        .upper()
        .replace(" ", "")
        .replace("_", "")
        .replace("-", "")
        .replace(".", "")
    )


def get_completed_market_cutoff():

    now = datetime.now(ZoneInfo(TIMEZONE))

    if now.time() < datetime_time(16, 0):
        cutoff_date = now.date() - timedelta(days=1)
    else:
        cutoff_date = now.date()

    return pd.Timestamp(cutoff_date).normalize()


def get_date_range(cutoff):

    start_date = cutoff - pd.Timedelta(
        days=HISTORY_CALENDAR_DAYS
    )

    # NSE archive requests are made for weekdays.
    dates = pd.date_range(
        start=start_date,
        end=cutoff,
        freq="B"
    )

    return dates


def format_number(value):
    return f"{value:,.2f}"


def format_percentage(value):

    sign = "+" if value > 0 else ""

    return f"{sign}{value:.2f}%"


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
                timeout=REQUEST_TIMEOUT
            )

            response.raise_for_status()

            df = pd.read_csv(
                StringIO(response.text)
            )

            symbol_column = None

            for column in df.columns:

                if normalize_column_name(column) == "SYMBOL":
                    symbol_column = column
                    break

            if symbol_column is None:
                logger.warning("Symbol column not found.")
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

            symbols = list(dict.fromkeys(symbols))

            if len(symbols) < MINIMUM_CONSTITUENTS:

                logger.warning(
                    "Only %s constituents found. Trying next source.",
                    len(symbols)
                )

                continue

            logger.info(
                "Successfully loaded %s current constituents.",
                len(symbols)
            )

            return symbols

        except Exception as error:

            logger.warning(
                "Constituent source failed: %s",
                error
            )

    raise RuntimeError(
        "Unable to retrieve the current NIFTY Midcap 150 constituents."
    )


# ==================================================================================================
# 5. DOWNLOAD ONE NSE STOCK BHAVCOPY
# ==================================================================================================

def download_bhavcopy_for_date(date, symbols):

    date_text = date.strftime("%Y%m%d")

    url = BHAVCOPY_URL.format(
        date=date_text
    )

    for attempt in range(1, MAX_RETRIES + 1):

        try:

            response = requests.get(
                url,
                headers=HEADERS,
                timeout=REQUEST_TIMEOUT
            )

            if response.status_code == 404:
                return None

            response.raise_for_status()

            with ZipFile(BytesIO(response.content)) as archive:

                csv_files = [
                    name for name in archive.namelist()
                    if name.lower().endswith(".csv")
                ]

                if not csv_files:
                    return None

                with archive.open(csv_files[0]) as file:

                    df = pd.read_csv(file)

            if df.empty:
                return None

            df.columns = [
                normalize_column_name(column)
                for column in df.columns
            ]

            required = {
                "TCKRSYMB",
                "SCTYSRS",
                "CLSPRIC"
            }

            if not required.issubset(set(df.columns)):

                logger.warning(
                    "Required stock columns missing for %s",
                    date_text
                )

                return None

            df["TCKRSYMB"] = (
                df["TCKRSYMB"]
                .astype(str)
                .str.strip()
                .str.upper()
            )

            df["SCTYSRS"] = (
                df["SCTYSRS"]
                .astype(str)
                .str.strip()
                .str.upper()
            )

            df["CLSPRIC"] = pd.to_numeric(
                df["CLSPRIC"],
                errors="coerce"
            )

            df = df[
                (df["SCTYSRS"] == "EQ") &
                (df["TCKRSYMB"].isin(symbols)) &
                (df["CLSPRIC"] > 0)
            ]

            if df.empty:
                return None

            result = {}

            for _, row in df.iterrows():

                result[row["TCKRSYMB"]] = float(
                    row["CLSPRIC"]
                )

            return (
                pd.Timestamp(date).normalize(),
                result
            )

        except Exception as error:

            logger.warning(
                "Bhavcopy %s attempt %s failed: %s",
                date_text,
                attempt,
                error
            )

            if attempt < MAX_RETRIES:
                time.sleep(attempt * 2)

    return None


# ==================================================================================================
# 6. DOWNLOAD ALL STOCK HISTORY
# ==================================================================================================

def download_stock_history(symbols, dates):

    logger.info(
        "Downloading NSE Bhavcopy history for %s weekdays.",
        len(dates)
    )

    stock_prices = {
        symbol: {}
        for symbol in symbols
    }

    successful_days = 0
    failed_days = 0

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                download_bhavcopy_for_date,
                date,
                symbols
            ): date
            for date in dates
        }

        completed = 0
        total = len(futures)

        for future in as_completed(futures):

            completed += 1

            try:

                result = future.result()

                if result is None:
                    failed_days += 1
                    continue

                session_date, daily_prices = result

                for symbol, price in daily_prices.items():

                    stock_prices[symbol][session_date] = price

                successful_days += 1

            except Exception as error:

                failed_days += 1

                logger.warning(
                    "Bhavcopy processing error: %s",
                    error
                )

            if completed % 50 == 0 or completed == total:

                logger.info(
                    "Bhavcopy progress: %s / %s | Successful days: %s",
                    completed,
                    total,
                    successful_days
                )

    result = {}

    for symbol, values in stock_prices.items():

        if not values:
            continue

        series = pd.Series(
            values,
            dtype=float
        ).sort_index()

        result[symbol] = series

    logger.info(
        "Stock histories collected: %s / %s",
        len(result),
        len(symbols)
    )

    logger.info(
        "Bhavcopy days successful: %s | Unavailable/failed: %s",
        successful_days,
        failed_days
    )

    return result


# ==================================================================================================
# 7. DOWNLOAD ONE NSE INDEX ARCHIVE
# ==================================================================================================

def download_index_for_date(date):

    date_text = date.strftime("%d%m%Y")

    url = INDEX_URL.format(
        date=date_text
    )

    for attempt in range(1, MAX_RETRIES + 1):

        try:

            response = requests.get(
                url,
                headers=HEADERS,
                timeout=REQUEST_TIMEOUT
            )

            if response.status_code == 404:
                return None

            response.raise_for_status()

            df = pd.read_csv(
                StringIO(response.text)
            )

            if df.empty:
                return None

            df.columns = [
                normalize_column_name(column)
                for column in df.columns
            ]

            required = {
                "INDEXNAME",
                "CLOSINGINDEXVALUE",
                "INDEXDATE"
            }

            if not required.issubset(set(df.columns)):

                logger.warning(
                    "Index archive columns not recognized for %s. Found: %s",
                    date_text,
                    list(df.columns)
                )

                return None

            df["INDEXNAME"] = (
                df["INDEXNAME"]
                .astype(str)
                .str.strip()
                .str.upper()
            )

            df["CLOSINGINDEXVALUE"] = pd.to_numeric(
                df["CLOSINGINDEXVALUE"],
                errors="coerce"
            )

            df["INDEXDATE"] = pd.to_datetime(
                df["INDEXDATE"],
                errors="coerce",
                dayfirst=True
            )

            df = df.dropna(
                subset=[
                    "INDEXDATE",
                    "CLOSINGINDEXVALUE"
                ]
            )

            if df.empty:
                return None

            result = {}

            for _, row in df.iterrows():

                index_name = row["INDEXNAME"]

                result[index_name] = (
                    row["INDEXDATE"].normalize(),
                    float(row["CLOSINGINDEXVALUE"])
                )

            return result

        except Exception as error:

            logger.warning(
                "Index archive %s attempt %s failed: %s",
                date_text,
                attempt,
                error
            )

            if attempt < MAX_RETRIES:
                time.sleep(attempt * 2)

    return None


# ==================================================================================================
# 8. DOWNLOAD INDEX HISTORY
# ==================================================================================================

def download_index_history(dates):

    logger.info(
        "Downloading NSE index archive history..."
    )

    index_prices = {
        NIFTY_50_NAME.upper(): {},
        MIDCAP_150_NAME.upper(): {}
    }

    successful_days = 0

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                download_index_for_date,
                date
            ): date
            for date in dates
        }

        completed = 0
        total = len(futures)

        for future in as_completed(futures):

            completed += 1

            try:

                result = future.result()

                if result is None:
                    continue

                successful_days += 1

                for index_name, data in result.items():

                    if index_name in index_prices:

                        session_date, close = data

                        index_prices[index_name][
                            session_date
                        ] = close

            except Exception as error:

                logger.warning(
                    "Index archive processing error: %s",
                    error
                )

            if completed % 50 == 0 or completed == total:

                logger.info(
                    "Index progress: %s / %s",
                    completed,
                    total
                )

    result = {}

    for index_name, values in index_prices.items():

        if not values:
            raise RuntimeError(
                f"No index history found for {index_name}."
            )

        result[index_name] = pd.Series(
            values,
            dtype=float
        ).sort_index()

    logger.info(
        "Successfully collected %s index archive days.",
        successful_days
    )

    return result


# ==================================================================================================
# 9. FILTER COMPLETED MARKET DATA
# ==================================================================================================

def filter_completed_data(series, cutoff):

    return (
        series[
            series.index <= cutoff
        ]
        .dropna()
        .sort_index()
    )


# ==================================================================================================
# 10. FIND LATEST COMMON SIGNAL DATE
# ==================================================================================================

def find_signal_date(
    nifty50_close,
    midcap_close,
    stock_data,
    cutoff
):

    common_index_dates = nifty50_close.index.intersection(
        midcap_close.index
    )

    common_index_dates = common_index_dates[
        common_index_dates <= cutoff
    ]

    if len(common_index_dates) == 0:

        raise RuntimeError(
            "No common completed NSE index date found."
        )

    # Use the latest common index session.
    signal_date = common_index_dates.max()

    logger.info(
        "Latest common index session: %s",
        signal_date.strftime("%d-%b-%Y")
    )

    return signal_date


# ==================================================================================================
# 11. MARKET OVERVIEW CALCULATIONS
# ==================================================================================================

def calculate_market_overview(
    index_name,
    close_series,
    signal_date
):

    close_series = close_series[
        close_series.index <= signal_date
    ].dropna().sort_index()

    if len(close_series) < 200:

        raise RuntimeError(
            f"Insufficient history for 200 DMA: {index_name}"
        )

    latest_close = float(
        close_series.iloc[-1]
    )

    previous_close = float(
        close_series.iloc[-2]
    )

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
# 12. CALCULATE STOCK MOMENTUM
# ==================================================================================================

def calculate_momentum(series, signal_date):

    series = (
        series[
            series.index <= signal_date
        ]
        .dropna()
        .sort_index()
    )

    required_prices = LOOKBACK_12M + 1

    if len(series) < required_prices:
        return None

    latest_price = float(
        series.iloc[-1]
    )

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
# 13. GENERATE TOP 10 RANKING
# ==================================================================================================

def generate_rankings(stock_data, signal_date, total_constituents):

    rankings = []

    for symbol, series in stock_data.items():

        series = (
            series[
                series.index <= signal_date
            ]
            .dropna()
            .sort_index()
        )

        # Only rank stocks with a price on the signal date.
        if series.empty or series.index[-1] != signal_date:
            continue

        momentum = calculate_momentum(
            series,
            signal_date
        )

        if momentum is None:
            continue

        rankings.append({
            "stock": symbol,
            "current_price": float(series.iloc[-1]),
            **momentum
        })

    total_ranked = len(rankings)

    if total_ranked < MINIMUM_RANKED_STOCKS:

        raise RuntimeError(
            f"Only {total_ranked} stocks could be ranked. "
            f"At least {MINIMUM_RANKED_STOCKS} are required. "
            "Report not sent."
        )

    df = pd.DataFrame(rankings)

    df = df.sort_values(
        by="score",
        ascending=False
    ).reset_index(drop=True)

    df["rank"] = df.index + 1

    logger.info(
        "Successfully ranked %s of %s constituents.",
        total_ranked,
        total_constituents
    )

    return df.head(TOP_N), total_ranked


# ==================================================================================================
# 14. EMAIL FORMATTING HELPERS
# ==================================================================================================

def get_rank_row_colour(rank):

    if rank <= 2:
        return "#DDF2E1"

    if rank <= 5:
        return "#FFF3CD"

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
        'letter-spacing:0.3px;'
        'white-space:nowrap;">'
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
# 15. BUILD MARKET OVERVIEW HTML
# ==================================================================================================

def build_market_overview_html(market_data):

    cards = ""

    for item in market_data:

        cards += f"""
        <table role="presentation"
               cellpadding="0" cellspacing="0" border="0"
               width="100%"
               style="width:100%;
                      border-collapse:collapse;
                      margin-top:12px;
                      border:1px solid #E5E7EB;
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
                           font-size:12px;
                           color:#666666;">
                    Close
                </td>

                <td width="50%"
                    style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;
                           font-size:13px;
                           font-weight:bold;
                           color:#222222;">
                    {format_number(item["close"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           font-size:12px;
                           color:#666666;">
                    Daily Change
                </td>

                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;
                           font-size:13px;">
                    {create_change_html(item["daily_change"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           font-size:12px;
                           color:#666666;">
                    50 DMA Change
                </td>

                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;
                           font-size:13px;">
                    {create_change_html(item["dma_50_change"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           font-size:12px;
                           color:#666666;">
                    200 DMA Change
                </td>

                <td style="padding:11px 12px;
                           border-bottom:1px solid #E5E7EB;
                           text-align:right;
                           font-size:13px;">
                    {create_change_html(item["dma_200_change"])}
                </td>
            </tr>

            <tr>
                <td style="padding:11px 12px;
                           font-size:12px;
                           color:#666666;">
                    Market Position
                </td>

                <td style="padding:11px 12px;text-align:right;">
                    {create_badge(
                        item["market_position"],
                        item["market_colour"]
                    )}
                </td>
            </tr>

        </table>
        """

    return cards


# ==================================================================================================
# 16. BUILD MOMENTUM RANKING HTML
# ==================================================================================================

def build_ranking_html(ranking_df):

    cards = ""

    for _, row in ranking_df.iterrows():

        rank = int(row["rank"])

        heading_colour = get_rank_row_colour(rank)

        momentum_badge = create_badge(
            row["consistency"],
            row["consistency_colour"]
        )

        # Only the heading row gets the rank colour.
        # The returns and score row remains white.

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

                <td style="padding:12px 10px;
                           background-color:{heading_colour};
                           font-size:13px;
                           font-weight:bold;
                           color:#222222;">

                    <span style="margin-right:8px;">
                        {rank}
                    </span>

                    <span>
                        {escape(str(row["stock"]))}
                        - ₹{format_number(row["current_price"])}
                    </span>

                </td>

                <td style="padding:10px 8px;
                           background-color:{heading_colour};
                           text-align:right;
                           white-space:nowrap;">

                    {momentum_badge}

                </td>

            </tr>

            <!-- WHITE RETURNS AND SCORE ROW -->

            <tr>

                <td colspan="2"
                    style="padding:0;background-color:#FFFFFF;">

                    <table role="presentation"
                           cellpadding="0" cellspacing="0" border="0"
                           width="100%"
                           style="width:100%;
                                  border-collapse:collapse;
                                  background-color:#FFFFFF;">

                        <tr>

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;color:#666666;">
                                    3M
                                </div>

                                <div style="font-size:12px;
                                            font-weight:bold;
                                            color:{get_change_colour(row["return_3m"])};">
                                    {format_percentage(row["return_3m"])}
                                </div>

                            </td>

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;color:#666666;">
                                    6M
                                </div>

                                <div style="font-size:12px;
                                            font-weight:bold;
                                            color:{get_change_colour(row["return_6m"])};">
                                    {format_percentage(row["return_6m"])}
                                </div>

                            </td>

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;color:#666666;">
                                    12M
                                </div>

                                <div style="font-size:12px;
                                            font-weight:bold;
                                            color:{get_change_colour(row["return_12m"])};">
                                    {format_percentage(row["return_12m"])}
                                </div>

                            </td>

                            <td width="25%"
                                style="padding:10px 4px;
                                       border-top:1px solid #E5E7EB;
                                       text-align:center;
                                       background-color:#FFFFFF;">

                                <div style="font-size:10px;color:#666666;">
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
# 17. BUILD PLAIN TEXT EMAIL
# ==================================================================================================

def build_plain_text_report(
    signal_date,
    market_data,
    ranking_df,
    total_ranked,
    total_constituents
):

    lines = []

    lines.append("NIFTY MIDCAP 150")
    lines.append("DAILY MOMENTUM REPORT")
    lines.append(
        f"Signal Date: {signal_date.strftime('%d %b %Y')}"
    )

    lines.append("")
    lines.append("1. MARKET OVERVIEW")
    lines.append("-" * 55)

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
    lines.append("-" * 55)

    for _, row in ranking_df.iterrows():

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
    lines.append("-" * 55)

    lines.append(
        "Momentum Score = (50% x 3M Return) + "
        "(30% x 6M Return) + (20% x 12M Return)"
    )

    lines.append(
        "3M = 63 trading sessions | "
        "6M = 126 trading sessions | "
        "12M = 252 trading sessions"
    )

    lines.append("")
    lines.append(
        f"DATA QUALITY: {total_ranked} of "
        f"{total_constituents} constituents ranked."
    )

    return "\n".join(lines)


# ==================================================================================================
# 18. BUILD RESPONSIVE HTML EMAIL
# ==================================================================================================

def build_html_report(
    signal_date,
    market_data,
    ranking_df,
    total_ranked,
    total_constituents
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

    data_quality_text = (
        f"{total_ranked} of {total_constituents} constituents ranked."
    )

    return f"""
    <!DOCTYPE html>
    <html>
    <head>

        <meta charset="UTF-8">

        <meta name="viewport"
              content="width=device-width, initial-scale=1.0">

        <meta name="x-apple-disable-message-reformatting">

        <style>

            body {{
                margin: 0;
                padding: 0;
                background-color: #F5F6F8;
                font-family: Arial, Helvetica, sans-serif;
                color: #222222;
                -webkit-text-size-adjust: 100%;
            }}

            table {{
                border-spacing: 0;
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

            .header {{
                text-align: center;
            }}

            .main-title {{
                margin: 0;
                font-size: 22px;
                letter-spacing: 0.5px;
                line-height: 1.35;
            }}

            .section-title {{
                font-size: 17px;
                margin: 0 0 12px 0;
                padding-bottom: 10px;
                border-bottom: 2px solid #263445;
                line-height: 1.4;
            }}

            @media only screen and (max-width: 600px) {{

                .content {{
                    padding: 12px !important;
                }}

                .header {{
                    padding: 20px 12px !important;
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
                                align="center"
                                style="background-color:#263445;
                                       color:#FFFFFF;
                                       padding:24px 20px;
                                       text-align:center;">

                                <h1 class="main-title"
                                    style="margin:0;
                                           font-size:22px;
                                           letter-spacing:0.5px;
                                           text-align:center;
                                           color:#FFFFFF;">

                                    NIFTY MIDCAP 150

                                </h1>

                                <p style="margin:7px 0 0 0;
                                          font-size:15px;
                                          text-align:center;
                                          color:#FFFFFF;">

                                    DAILY MOMENTUM REPORT

                                </p>

                                <p style="margin:14px 0 0 0;
                                          font-size:13px;
                                          color:#DCE3EB;
                                          text-align:center;">

                                    Signal Date:
                                    <strong>{signal_date_text}</strong>

                                </p>

                            </td>

                        </tr>


                        <!-- MAIN CONTENT -->

                        <tr>

                            <td class="content">


                                <!-- DATA QUALITY NOTICE -->

                                <div style="margin:0 0 22px 0;
                                            padding:11px 13px;
                                            background-color:#F3F4F6;
                                            border:1px solid #E5E7EB;
                                            border-radius:4px;">

                                    <p style="margin:0;
                                              font-size:12px;
                                              line-height:1.5;
                                              color:#555555;">

                                        <strong>DATA QUALITY:</strong>
                                        {escape(data_quality_text)}

                                    </p>

                                </div>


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
                                               margin:0 0 12px 0;
                                               color:#222222;">

                                        3. STRATEGY FORMULA

                                    </h2>

                                    <p style="font-size:13px;
                                              margin:0;
                                              line-height:1.8;
                                              color:#222222;">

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


                                <!-- FOOTER -->

                                <p style="font-size:10px;
                                          color:#999999;
                                          text-align:center;
                                          margin-top:25px;
                                          line-height:1.5;">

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
# 19. SEND EMAIL
# ==================================================================================================

def send_email(subject, plain_text, html_content):

    if not EMAIL_FROM:
        raise RuntimeError("GMAIL_ADDRESS secret is missing.")

    if not EMAIL_PASSWORD:
        raise RuntimeError("GMAIL_APP_PASSWORD secret is missing.")

    if not EMAIL_TO:
        raise RuntimeError("EMAIL_TO secret is missing.")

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
    message["To"] = ", ".join(recipients)
    message["Date"] = formatdate(localtime=True)

    # Plain text fallback for email clients that cannot display HTML.
    message.set_content(plain_text)

    # Responsive HTML version.
    message.add_alternative(
        html_content,
        subtype="html"
    )

    logger.info("Connecting to Gmail SMTP...")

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
        "Email successfully sent to %s recipients.",
        len(recipients)
    )


# ==================================================================================================
# 20. MAIN EXECUTION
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

    logger.info(
        "Fetching current NIFTY Midcap 150 constituents..."
    )

    symbols = get_midcap150_constituents()

    total_constituents = len(symbols)

    # STEP 2: CREATE HISTORY DATE RANGE

    dates = get_date_range(cutoff)

    logger.info(
        "Historical weekday range: %s to %s",
        dates.min().strftime("%d-%b-%Y"),
        dates.max().strftime("%d-%b-%Y")
    )

    # STEP 3: DOWNLOAD STOCK DATA FROM NSE

    logger.info(
        "Downloading NSE official Bhavcopy data..."
    )

    stock_data = download_stock_history(
        symbols,
        dates
    )

    if not stock_data:
        raise RuntimeError(
            "No stock price history was downloaded from NSE."
        )

    # STEP 4: DOWNLOAD INDEX DATA FROM NSE

    logger.info(
        "Downloading NSE index archive data..."
    )

    index_data = download_index_history(
        dates
    )

    nifty50_close = filter_completed_data(
        index_data[NIFTY_50_NAME],
        cutoff
    )

    midcap_close = filter_completed_data(
        index_data[MIDCAP_150_NAME],
        cutoff
    )

    # STEP 5: FIND LATEST COMMON SIGNAL DATE

    signal_date = find_signal_date(
        nifty50_close,
        midcap_close,
        stock_data,
        cutoff
    )

    logger.info(
        "Signal date: %s",
        signal_date.strftime("%d-%b-%Y")
    )

    # STEP 6: MARKET OVERVIEW

    logger.info(
        "Calculating market overview..."
    )

    market_data = [

        calculate_market_overview(
            NIFTY_50_NAME,
            nifty50_close,
            signal_date
        ),

        calculate_market_overview(
            MIDCAP_150_NAME,
            midcap_close,
            signal_date
        )

    ]

    # STEP 7: MOMENTUM RANKING

    logger.info(
        "Calculating momentum rankings..."
    )

    ranking_df, total_ranked = generate_rankings(
        stock_data,
        signal_date,
        total_constituents
    )

    # STEP 8: BUILD EMAIL

    date_text = signal_date.strftime(
        "%d-%b-%Y"
    )

    subject = (
        f"NIFTY Midcap 150 Daily Momentum Report | {date_text}"
    )

    plain_text = build_plain_text_report(
        signal_date,
        market_data,
        ranking_df,
        total_ranked,
        total_constituents
    )

    html_content = build_html_report(
        signal_date,
        market_data,
        ranking_df,
        total_ranked,
        total_constituents
    )

    html_size_kb = len(html_content.encode("utf-8")) / 1024

    logger.info(
        "HTML email size: %.2f KB",
        html_size_kb
    )

    # STEP 9: PRINT REPORT TO GITHUB ACTIONS LOG

    print("\n")
    print(plain_text)
    print("\n")

    # STEP 10: SEND EMAIL

    logger.info(
        "Sending daily momentum report..."
    )

    send_email(
        subject,
        plain_text,
        html_content
    )

    # STEP 11: COMPLETION

    elapsed_time = time.time() - start_time

    logger.info("=" * 75)
    logger.info("REPORT COMPLETED SUCCESSFULLY")
    logger.info("Signal date: %s", date_text)
    logger.info(
        "Stocks ranked: %s / %s",
        total_ranked,
        total_constituents
    )
    logger.info(
        "Execution time: %.2f seconds",
        elapsed_time
    )
    logger.info("=" * 75)


# ==================================================================================================
# 21. SCRIPT ENTRY POINT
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
