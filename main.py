
# =====================================================================================
# NIFTY MIDCAP 150 - NSE ONLY DAILY MOMENTUM REPORT
#
# DATA:
#   Stocks : NSE UDiFF Common Bhavcopy Final
#   Indices: NSE daily index archive
#
# STORAGE:
#   No database / SQLite / permanent CSV history
#   Historical data is processed in memory only.
#
# MOMENTUM:
#   50% * 3M (63 trading sessions)
#   30% * 6M (126 trading sessions)
#   20% * 12M (252 trading sessions)
#
# REPORT:
#   NIFTY 50 market overview
#   NIFTY Midcap 150 market overview
#   Top 10 momentum stocks
#
# IMPORTANT:
#   NSE raw prices are not automatically adjusted for corporate actions.
#
# GITHUB SECRETS:
#   GMAIL_ADDRESS
#   GMAIL_APP_PASSWORD
#   EMAIL_TO
# =====================================================================================

import os
import io
import re
import time
import zipfile
import logging
import smtplib
import requests
import pandas as pd

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


# =====================================================================================
# CONFIGURATION
# =====================================================================================

IST = ZoneInfo("Asia/Kolkata")

HISTORY_DAYS = 730

LOOKBACK_3M = 63
LOOKBACK_6M = 126
LOOKBACK_12M = 252

WEIGHT_3M = 0.50
WEIGHT_6M = 0.30
WEIGHT_12M = 0.20

TOP_N = 10
MINIMUM_RANKED_STOCKS = 100

MAX_WORKERS = 3
MAX_RETRIES = 3
REQUEST_TIMEOUT = 40

CONSTITUENTS_URL = (
    "https://www.niftyindices.com/IndexConstituent/"
    "ind_niftymidcap150list.csv"
)

STOCK_URL = (
    "https://nsearchives.nseindia.com/content/cm/"
    "BhavCopy_NSE_CM_0_0_0_{date}_F_0000.csv.zip"
)

INDEX_URL = (
    "https://archives.nseindia.com/content/indices/"
    "ind_close_all_{date}.csv"
)

SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 465

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "*/*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/",
    "Connection": "keep-alive",
}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

log = logging.getLogger("NSE_MOMENTUM")

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


# =====================================================================================
# HTTP DOWNLOAD
# =====================================================================================

def download_bytes(url):

    for attempt in range(1, MAX_RETRIES + 1):

        try:

            response = SESSION.get(
                url,
                timeout=REQUEST_TIMEOUT
            )

            if response.status_code == 404:
                return None

            response.raise_for_status()

            if not response.content:
                return None

            return response.content

        except Exception as error:

            log.warning(
                "Download attempt %s/%s failed: %s",
                attempt,
                MAX_RETRIES,
                error
            )

            if attempt < MAX_RETRIES:
                time.sleep(attempt * 3)

    return None


# =====================================================================================
# LOAD CURRENT NIFTY MIDCAP 150 CONSTITUENTS
# =====================================================================================

def load_constituents():

    log.info("Downloading NIFTY Midcap 150 constituents")

    content = download_bytes(CONSTITUENTS_URL)

    if content is None:
        raise RuntimeError("Unable to download constituent list")

    df = pd.read_csv(
        io.BytesIO(content),
        encoding="utf-8-sig"
    )

    df.columns = [
        str(column).strip().upper()
        for column in df.columns
    ]

    if "SYMBOL" not in df.columns:
        raise RuntimeError(
            f"SYMBOL column missing. Found: {list(df.columns)}"
        )

    symbols = (
        df["SYMBOL"]
        .dropna()
        .astype(str)
        .str.strip()
        .str.upper()
        .unique()
        .tolist()
    )

    symbols = sorted([
        symbol for symbol in symbols
        if symbol and symbol != "NAN"
    ])

    if len(symbols) < 100:
        raise RuntimeError(
            f"Constituent list incomplete: {len(symbols)} stocks"
        )

    log.info("Constituents loaded: %s", len(symbols))

    return symbols


# =====================================================================================
# COMMON COLUMN HELPERS
# =====================================================================================

def normalise_columns(df):

    df.columns = [
        re.sub(
            r"[^A-Z0-9]",
            "",
            str(column).strip().upper()
        )
        for column in df.columns
    ]

    return df


def find_column(df, candidates):

    for candidate in candidates:

        if candidate in df.columns:
            return candidate

    return None


# =====================================================================================
# NSE STOCK BHAVCOPY PARSER
# =====================================================================================

def download_stock_day(day, symbols):

    date_string = day.strftime("%Y%m%d")
    url = STOCK_URL.format(date=date_string)

    content = download_bytes(url)

    if content is None:
        return None

    try:

        with zipfile.ZipFile(io.BytesIO(content)) as archive:

            csv_files = [
                name for name in archive.namelist()
                if name.lower().endswith(".csv")
            ]

            if not csv_files:
                raise ValueError("No CSV found inside Bhavcopy ZIP")

            with archive.open(csv_files[0]) as file:

                df = pd.read_csv(
                    file,
                    low_memory=False
                )

        df = normalise_columns(df)

        symbol_col = find_column(
            df, ["TCKRSYMB", "SYMBOL"]
        )

        series_col = find_column(
            df, ["SCTYSRS", "SERIES"]
        )

        close_col = find_column(
            df, ["CLSPRIC", "CLOSE"]
        )

        if not symbol_col or not series_col or not close_col:

            raise ValueError(
                f"Unexpected Bhavcopy columns: {list(df.columns)}"
            )

        df[symbol_col] = (
            df[symbol_col]
            .astype(str)
            .str.strip()
            .str.upper()
        )

        df[series_col] = (
            df[series_col]
            .astype(str)
            .str.strip()
            .str.upper()
        )

        df = df[
            (df[series_col] == "EQ")
            & (df[symbol_col].isin(symbols))
        ].copy()

        df["CLOSE_VALUE"] = pd.to_numeric(
            df[close_col],
            errors="coerce"
        )

        df = df.dropna(subset=["CLOSE_VALUE"])
        df = df[df["CLOSE_VALUE"] > 0]

        if df.empty:
            return pd.DataFrame(
                columns=["date", "symbol", "close"]
            )

        return pd.DataFrame({
            "date": pd.Timestamp(day),
            "symbol": df[symbol_col].values,
            "close": df["CLOSE_VALUE"].values
        })

    except Exception as error:

        log.warning(
            "Bhavcopy parsing failed for %s: %s",
            day,
            error
        )

        return None


# =====================================================================================
# NSE INDEX ARCHIVE PARSER
#
# Actual NSE columns include:
#   Index Name
#   Index Date
#   Closing Index Value
# =====================================================================================

def download_index_day(day):

    date_string = day.strftime("%d%m%Y")
    url = INDEX_URL.format(date=date_string)

    content = download_bytes(url)

    if content is None:
        return None

    try:

        df = pd.read_csv(io.BytesIO(content))
        df = normalise_columns(df)

        name_col = "INDEXNAME"
        close_col = "CLOSINGINDEXVALUE"
        date_col = "INDEXDATE"

        if name_col not in df.columns:
            raise ValueError(
                f"Index name column missing. Found: {list(df.columns)}"
            )

        if close_col not in df.columns:
            raise ValueError(
                f"Closing index value column missing. "
                f"Found: {list(df.columns)}"
            )

        wanted = {
            "NIFTY 50": "NIFTY 50",
            "NIFTY MIDCAP 150": "NIFTY MIDCAP 150"
        }

        df[name_col] = (
            df[name_col]
            .astype(str)
            .str.strip()
            .str.upper()
        )

        df = df[df[name_col].isin(wanted.keys())].copy()

        df["close"] = pd.to_numeric(
            df[close_col],
            errors="coerce"
        )

        df = df.dropna(subset=["close"])
        df = df[df["close"] > 0]

        if df.empty:
            return pd.DataFrame(
                columns=["date", "index", "close"]
            )

        if date_col in df.columns:

            parsed_dates = pd.to_datetime(
                df[date_col],
                errors="coerce",
                dayfirst=True
            )

            df["trade_date"] = parsed_dates

            df["trade_date"] = df["trade_date"].fillna(
                pd.Timestamp(day)
            )

        else:

            df["trade_date"] = pd.Timestamp(day)

        df["index"] = df[name_col].map(wanted)

        return pd.DataFrame({
            "date": pd.to_datetime(df["trade_date"]).values,
            "index": df["index"].values,
            "close": df["close"].values
        })

    except Exception as error:

        log.warning(
            "Index parsing failed for %s: %s",
            day,
            error
        )

        return None


# =====================================================================================
# DOWNLOAD APPROXIMATELY TWO YEARS OF NSE DATA
# =====================================================================================

def get_trading_candidate_dates():

    today = datetime.now(IST).date()
    end_date = today - timedelta(days=1)
    start_date = end_date - timedelta(days=HISTORY_DAYS)

    dates = []
    current = start_date

    while current <= end_date:

        if current.weekday() < 5:
            dates.append(current)

        current += timedelta(days=1)

    return dates


def download_all_history(symbols):

    dates = get_trading_candidate_dates()

    if not dates:
        raise RuntimeError("No historical dates generated")

    log.info(
        "Downloading historical data from %s to %s",
        dates[0],
        dates[-1]
    )

    stock_frames = []
    index_frames = []
    completed = 0

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:

        futures = {}

        for day in dates:

            futures[
                executor.submit(
                    download_stock_day,
                    day,
                    symbols
                )
            ] = ("stock", day)

            futures[
                executor.submit(
                    download_index_day,
                    day
                )
            ] = ("index", day)

        total = len(futures)

        for future in as_completed(futures):

            data_type, day = futures[future]
            completed += 1

            try:

                result = future.result()

                if result is not None and not result.empty:

                    if data_type == "stock":
                        stock_frames.append(result)
                    else:
                        index_frames.append(result)

            except Exception as error:

                log.warning(
                    "%s download failed for %s: %s",
                    data_type,
                    day,
                    error
                )

            if completed % 100 == 0:

                log.info(
                    "Download progress: %s / %s",
                    completed,
                    total
                )

    if not stock_frames:
        raise RuntimeError("No NSE stock price data downloaded")

    if not index_frames:
        raise RuntimeError("No NSE index data downloaded")

    stocks = pd.concat(stock_frames, ignore_index=True)
    indices = pd.concat(index_frames, ignore_index=True)

    stocks["date"] = pd.to_datetime(stocks["date"])
    indices["date"] = pd.to_datetime(indices["date"])

    stocks = stocks.drop_duplicates(
        subset=["symbol", "date"]
    )

    indices = indices.drop_duplicates(
        subset=["index", "date"]
    )

    stocks = stocks.sort_values(["symbol", "date"])
    indices = indices.sort_values(["index", "date"])

    log.info("Stock records downloaded: %s", len(stocks))
    log.info("Index records downloaded: %s", len(indices))

    available_indices = set(indices["index"].unique())

    required_indices = {
        "NIFTY 50",
        "NIFTY MIDCAP 150"
    }

    missing_indices = required_indices - available_indices

    if missing_indices:
        raise RuntimeError(
            f"Required index data missing: {sorted(missing_indices)}"
        )

    return stocks, indices


# =====================================================================================
# INDEX SERIES
# =====================================================================================

def get_index_series(indices, index_name):

    df = indices[
        indices["index"] == index_name
    ].copy()

    df = df.sort_values("date")

    return pd.Series(
        df["close"].astype(float).values,
        index=pd.DatetimeIndex(df["date"]),
        name=index_name
    )


def get_market_overview(series):

    if len(series) < 200:
        return None

    close = float(series.iloc[-1])
    previous = float(series.iloc[-2])

    dma50 = float(series.tail(50).mean())
    dma200 = float(series.tail(200).mean())

    daily_change = ((close / previous) - 1) * 100
    vs_50dma = ((close / dma50) - 1) * 100
    vs_200dma = ((close / dma200) - 1) * 100

    if close > dma50 and close > dma200:
        status = "Strong"
    elif close < dma50 and close < dma200:
        status = "Weak"
    else:
        status = "Mixed"

    return {
        "close": close,
        "daily_change": daily_change,
        "vs_50dma": vs_50dma,
        "vs_200dma": vs_200dma,
        "status": status
    }


# =====================================================================================
# MOMENTUM CALCULATION
# =====================================================================================

def calculate_return(series, lookback):

    if len(series) <= lookback:
        return None

    old_price = float(series.iloc[-(lookback + 1)])
    current_price = float(series.iloc[-1])

    if old_price <= 0:
        return None

    return ((current_price / old_price) - 1) * 100


def calculate_rankings(stocks, signal_date, symbols):

    records = []
    missing = []

    signal_date = pd.Timestamp(signal_date)

    for symbol in symbols:

        df = stocks[
            stocks["symbol"] == symbol
        ]

        df = df[
            df["date"] <= signal_date
        ].sort_values("date")

        if df.empty:
            missing.append(symbol)
            continue

        if pd.Timestamp(df["date"].iloc[-1]) != signal_date:
            missing.append(symbol)
            continue

        series = df["close"].astype(float)

        r3 = calculate_return(series, LOOKBACK_3M)
        r6 = calculate_return(series, LOOKBACK_6M)
        r12 = calculate_return(series, LOOKBACK_12M)

        if r3 is None or r6 is None or r12 is None:
            missing.append(symbol)
            continue

        score = (
            WEIGHT_3M * r3
            + WEIGHT_6M * r6
            + WEIGHT_12M * r12
        )

        records.append({
            "symbol": symbol,
            "close": float(series.iloc[-1]),
            "return_3m": r3,
            "return_6m": r6,
            "return_12m": r12,
            "score": score
        })

    ranked = pd.DataFrame(records)

    if ranked.empty:
        raise RuntimeError("No stocks qualified for ranking")

    ranked = ranked.sort_values(
        ["score", "return_3m"],
        ascending=[False, False]
    ).reset_index(drop=True)

    ranked.insert(0, "rank", range(1, len(ranked) + 1))

    return ranked, missing


# =====================================================================================
# EMAIL FORMATTING - ORIGINAL TEMPLATE RESTORED
# =====================================================================================

def money(value):
    return f"₹{value:,.2f}"


def percentage(value):
    return f"{value:+.2f}%"


def percentage_html(value):

    color = "#15803d" if value >= 0 else "#dc2626"

    return (
        f"<span style='color:{color};font-weight:600;'>"
        f"{percentage(value)}</span>"
    )


def market_row(name, data, row_number=0):

    background = "#ffffff" if row_number % 2 == 0 else "#f8fafc"

    if data is None:

        return f"""
        <tr style="background:{background};">
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
                <b>{name}</b>
            </td>
            <td colspan="5" style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
                Insufficient data
            </td>
        </tr>
        """

    status_color = {
        "Strong": "#15803d",
        "Weak": "#dc2626",
        "Mixed": "#a16207"
    }.get(data["status"], "#1e293b")

    return f"""
    <tr style="background:{background};">
        <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
            <b>{name}</b>
        </td>
        <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;white-space:nowrap;">
            {money(data['close'])}
        </td>
        <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
            {percentage_html(data['daily_change'])}
        </td>
        <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
            {percentage_html(data['vs_50dma'])}
        </td>
        <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
            {percentage_html(data['vs_200dma'])}
        </td>
        <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
            <b style="color:{status_color};">{data['status']}</b>
        </td>
    </tr>
    """


def build_email(
    signal_date,
    nifty50_info,
    midcap_info,
    ranked,
    missing_count,
    total_constituents,
    signal_age
):

    # -------------------------------------------------------------------------
    # MOMENTUM TABLE ROWS
    # -------------------------------------------------------------------------

    stock_rows = []

    for index, (_, row) in enumerate(ranked.head(TOP_N).iterrows()):

        background = "#ffffff" if index % 2 == 0 else "#f8fafc"

        stock_rows.append(f"""
        <tr style="background:{background};">
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;text-align:center;">
                <b>{int(row['rank'])}</b>
            </td>
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
                <b>{row['symbol']}</b>
            </td>
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;white-space:nowrap;">
                {money(row['close'])}
            </td>
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
                {percentage_html(row['return_3m'])}
            </td>
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
                {percentage_html(row['return_6m'])}
            </td>
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;">
                {percentage_html(row['return_12m'])}
            </td>
            <td style="padding:11px 12px;border-bottom:1px solid #e2e8f0;text-align:center;">
                <b>{row['score']:.2f}</b>
            </td>
        </tr>
        """)

    # -------------------------------------------------------------------------
    # DATA QUALITY WARNINGS
    # -------------------------------------------------------------------------

    warnings = []

    if len(ranked) < total_constituents:

        warnings.append(
            f"Only {len(ranked)} of {total_constituents} "
            f"constituents were ranked. "
            f"Missing/stale/insufficient history: {missing_count}."
        )

    if len(ranked) < MINIMUM_RANKED_STOCKS:

        warnings.append(
            "CRITICAL: Fewer than 100 stocks ranked. "
            "Do not rely on this report for trading decisions."
        )

    if signal_age > 4:

        warnings.append(
            f"STALE DATA WARNING: Latest common index date is "
            f"{signal_age} calendar days old."
        )

    warning_html = ""

    if warnings:

        warning_items = "".join(
            f"""
            <p style="
                margin:5px 0;
                color:#92400e;
                font-size:13px;
                line-height:1.5;
            ">
                <b>Warning:</b> {warning}
            </p>
            """
            for warning in warnings
        )

        warning_html = f"""
        <div style="
            background:#fffbeb;
            border:1px solid #fcd34d;
            border-radius:6px;
            padding:10px 14px;
            margin:18px 0;
        ">
            {warning_items}
        </div>
        """

    # -------------------------------------------------------------------------
    # MARKET OVERVIEW TABLE
    # -------------------------------------------------------------------------

    market_html = f"""
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
           style="
               width:100%;
               border-collapse:collapse;
               font-family:Arial,Helvetica,sans-serif;
               font-size:13px;
               color:#1e293b;
               border:1px solid #e2e8f0;
           ">
        <thead>
            <tr style="background:#1e293b;color:#ffffff;">
                <th align="left" style="padding:12px;">Index</th>
                <th align="left" style="padding:12px;">Close</th>
                <th align="left" style="padding:12px;">Daily %</th>
                <th align="left" style="padding:12px;">Vs 50 DMA</th>
                <th align="left" style="padding:12px;">Vs 200 DMA</th>
                <th align="left" style="padding:12px;">Status</th>
            </tr>
        </thead>
        <tbody>
            {market_row("NIFTY 50", nifty50_info, 0)}
            {market_row("NIFTY Midcap 150", midcap_info, 1)}
        </tbody>
    </table>
    """

    # -------------------------------------------------------------------------
    # MOMENTUM RANKING TABLE
    # -------------------------------------------------------------------------

    momentum_html = f"""
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0"
           style="
               width:100%;
               border-collapse:collapse;
               font-family:Arial,Helvetica,sans-serif;
               font-size:13px;
               color:#1e293b;
               border:1px solid #e2e8f0;
           ">
        <thead>
            <tr style="background:#1e293b;color:#ffffff;">
                <th align="center" style="padding:12px;">Rank</th>
                <th align="left" style="padding:12px;">Symbol</th>
                <th align="left" style="padding:12px;">Close</th>
                <th align="left" style="padding:12px;">3M %</th>
                <th align="left" style="padding:12px;">6M %</th>
                <th align="left" style="padding:12px;">12M %</th>
                <th align="center" style="padding:12px;">Score</th>
            </tr>
        </thead>
        <tbody>
            {''.join(stock_rows)}
        </tbody>
    </table>
    """

    # -------------------------------------------------------------------------
    # ORIGINAL EMAIL DESIGN
    # -------------------------------------------------------------------------

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>NIFTY Midcap 150 Daily Momentum Report</title>
    </head>

    <body style="
        margin:0;
        padding:20px 10px;
        background:#f1f5f9;
        font-family:Arial,Helvetica,sans-serif;
        color:#1e293b;
    ">

        <div style="
            max-width:1000px;
            margin:0 auto;
            padding:20px;
            background:#ffffff;
            border:1px solid #e2e8f0;
            border-radius:7px;
        ">

            <!-- HEADER -->

            <div style="
                background:#1e293b;
                color:#ffffff;
                padding:22px 24px;
                border-radius:6px;
                margin-bottom:20px;
            ">

                <div style="
                    font-size:23px;
                    font-weight:700;
                    letter-spacing:0.5px;
                    margin-bottom:5px;
                ">
                    NIFTY MIDCAP 150
                </div>

                <div style="
                    font-size:14px;
                    color:#cbd5e1;
                    letter-spacing:1px;
                ">
                    DAILY MOMENTUM REPORT
                </div>

            </div>

            <!-- REPORT INFORMATION -->

            <div style="
                background:#f8fafc;
                border:1px solid #e2e8f0;
                border-radius:6px;
                padding:14px 16px;
                margin-bottom:18px;
                font-size:13px;
                line-height:1.8;
            ">

                <div>
                    <b>Signal Date:</b>
                    {signal_date.strftime('%d-%b-%Y')}
                </div>

                <div>
                    <b>Data Source:</b>
                    NSE official Bhavcopy and NSE index archive
                </div>

                <div>
                    <b>Stocks Ranked:</b>
                    {len(ranked)} / {total_constituents}
                </div>

            </div>

            {warning_html}

            <!-- SECTION 1 -->

            <h3 style="
                color:#1e293b;
                font-size:17px;
                font-weight:700;
                margin:26px 0 12px 0;
                padding-bottom:8px;
                border-bottom:2px solid #e2e8f0;
            ">
                1. Market Overview
            </h3>

            {market_html}

            <!-- SECTION 2 -->

            <h3 style="
                color:#1e293b;
                font-size:17px;
                font-weight:700;
                margin:28px 0 12px 0;
                padding-bottom:8px;
                border-bottom:2px solid #e2e8f0;
            ">
                2. Momentum Ranking - Top {TOP_N}
            </h3>

            {momentum_html}

            <!-- MOMENTUM FORMULA -->

            <div style="
                background:#f8fafc;
                border:1px solid #e2e8f0;
                border-radius:6px;
                padding:15px 16px;
                margin-top:24px;
            ">

                <div style="
                    font-size:14px;
                    font-weight:700;
                    color:#1e293b;
                    margin-bottom:8px;
                ">
                    Momentum Formula
                </div>

                <div style="
                    font-size:13px;
                    color:#334155;
                    line-height:1.8;
                ">
                    Score = 50% × 3M + 30% × 6M + 20% × 12M
                    <br>
                    3M = 63 sessions |
                    6M = 126 sessions |
                    12M = 252 sessions
                </div>

            </div>

            <!-- FOOTER -->

            <div style="
                margin-top:24px;
                padding-top:15px;
                border-top:1px solid #e2e8f0;
                font-size:11px;
                line-height:1.7;
                color:#64748b;
            ">

                <b>Data Notes</b>
                <br>
                Source: NSE official daily data archives.
                Historical Bhavcopy prices are not automatically adjusted
                for splits, bonuses or other corporate actions in this version.
                Momentum values may therefore be distorted around such events.

                <br><br>

                This is a momentum ranking report, not an automatic
                BUY/SELL instruction.

            </div>

        </div>

    </body>
    </html>
    """

    # -------------------------------------------------------------------------
    # PLAIN TEXT FALLBACK
    # -------------------------------------------------------------------------

    plain = f"""
NIFTY MIDCAP 150
DAILY MOMENTUM REPORT

Signal Date: {signal_date.strftime('%d-%b-%Y')}
Data Source: NSE official Bhavcopy and NSE index archive

Stocks Ranked: {len(ranked)} / {total_constituents}
Missing/Stale/Insufficient: {missing_count}

1. MARKET OVERVIEW

"""

    for name, data in [
        ("NIFTY 50", nifty50_info),
        ("NIFTY Midcap 150", midcap_info)
    ]:

        if data is None:
            plain += f"{name}: Insufficient data\n"
        else:
            plain += (
                f"{name} | Close {money(data['close'])} | "
                f"Daily {percentage(data['daily_change'])} | "
                f"Vs 50 DMA {percentage(data['vs_50dma'])} | "
                f"Vs 200 DMA {percentage(data['vs_200dma'])} | "
                f"{data['status']}\n"
            )

    plain += f"\n2. MOMENTUM RANKING - TOP {TOP_N}\n\n"

    for _, row in ranked.head(TOP_N).iterrows():

        plain += (
            f"{int(row['rank'])}. {row['symbol']} | "
            f"Close {money(row['close'])} | "
            f"3M {percentage(row['return_3m'])} | "
            f"6M {percentage(row['return_6m'])} | "
            f"12M {percentage(row['return_12m'])} | "
            f"Score {row['score']:.2f}\n"
        )

    plain += (
        "\nMOMENTUM FORMULA\n"
        "Score = 50% x 3M + 30% x 6M + 20% x 12M\n"
        "3M = 63 sessions | 6M = 126 sessions | 12M = 252 sessions\n"
        "\n"
        "Data Notes:\n"
        "NSE raw prices are not adjusted for corporate actions in this version.\n"
        "This is a momentum ranking report, not an automatic BUY/SELL instruction.\n"
    )

    return html, plain


# =====================================================================================
# EMAIL DELIVERY
# =====================================================================================

def send_email(subject, html, plain):

    gmail = os.getenv("GMAIL_ADDRESS")
    password = os.getenv("GMAIL_APP_PASSWORD")
    recipients = os.getenv("EMAIL_TO")

    if not gmail or not password or not recipients:

        raise RuntimeError(
            "Missing GMAIL_ADDRESS, GMAIL_APP_PASSWORD or EMAIL_TO secrets"
        )

    recipient_list = [
        address.strip()
        for address in recipients.split(",")
        if address.strip()
    ]

    if not recipient_list:
        raise RuntimeError("EMAIL_TO does not contain a valid recipient")

    message = MIMEMultipart("alternative")

    message["From"] = gmail
    message["To"] = ", ".join(recipient_list)
    message["Subject"] = subject

    message.attach(
        MIMEText(plain, "plain", "utf-8")
    )

    message.attach(
        MIMEText(html, "html", "utf-8")
    )

    with smtplib.SMTP_SSL(
        SMTP_SERVER,
        SMTP_PORT,
        timeout=30
    ) as server:

        server.login(gmail, password)

        server.sendmail(
            gmail,
            recipient_list,
            message.as_string()
        )

    log.info("Email successfully sent")


# =====================================================================================
# MAIN
# =====================================================================================

def main():

    start_time = time.time()

    log.info("=" * 80)
    log.info("NIFTY MIDCAP 150 NSE MOMENTUM REPORT")
    log.info("=" * 80)

    symbols = load_constituents()

    stocks, indices = download_all_history(symbols)

    nifty50 = get_index_series(
        indices,
        "NIFTY 50"
    )

    midcap = get_index_series(
        indices,
        "NIFTY MIDCAP 150"
    )

    common_dates = nifty50.index.intersection(
        midcap.index
    )

    if len(common_dates) == 0:
        raise RuntimeError(
            "No common dates available for NIFTY indices"
        )

    signal_date = common_dates.max()

    signal_age = (
        datetime.now(IST).date()
        - signal_date.date()
    ).days

    log.info("Signal date: %s", signal_date.date())

    if signal_age > 7:
        raise RuntimeError(
            f"Index data is stale by {signal_age} days. "
            "Email not sent."
        )

    nifty50 = nifty50[
        nifty50.index <= signal_date
    ]

    midcap = midcap[
        midcap.index <= signal_date
    ]

    nifty50_info = get_market_overview(nifty50)
    midcap_info = get_market_overview(midcap)

    ranked, missing = calculate_rankings(
        stocks,
        signal_date,
        symbols
    )

    log.info(
        "Successfully ranked: %s / %s",
        len(ranked),
        len(symbols)
    )

    log.info(
        "Missing/stale/insufficient: %s",
        len(missing)
    )

    if len(ranked) < MINIMUM_RANKED_STOCKS:

        log.warning(
            "Insufficient stock coverage: %s stocks",
            len(ranked)
        )

    html, plain = build_email(
        signal_date=signal_date,
        nifty50_info=nifty50_info,
        midcap_info=midcap_info,
        ranked=ranked,
        missing_count=len(missing),
        total_constituents=len(symbols),
        signal_age=signal_age
    )

    subject = (
        "NIFTY Midcap 150 Daily Momentum Report | "
        f"{signal_date.strftime('%d-%b-%Y')}"
    )

    send_email(
        subject,
        html,
        plain
    )

    log.info("TOP %s RANKINGS", TOP_N)

    for _, row in ranked.head(TOP_N).iterrows():

        log.info(
            "%s | %s | Close %.2f | 3M %.2f%% | "
            "6M %.2f%% | 12M %.2f%% | Score %.2f",
            int(row["rank"]),
            row["symbol"],
            row["close"],
            row["return_3m"],
            row["return_6m"],
            row["return_12m"],
            row["score"]
        )

    log.info(
        "Completed in %.1f minutes",
        (time.time() - start_time) / 60
    )

    # No files or databases were created.
    # DataFrames are released when this process exits.


if __name__ == "__main__":
    main()
