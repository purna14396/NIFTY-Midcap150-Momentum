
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
# EMAIL:
#   Original PDF-style layout
#   Responsive for mobile and desktop
#   Top 2    : Light green
#   Top 3-5  : Light yellow
#   Top 6-10 : Light red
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
from html import escape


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

# Report header strategy label only.
# This does not change the ranking calculation.
STRATEGY_LABEL = "Top 2 Entry | Top 5 Exit"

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


# =====================================================================================
# EMAIL COLOURS
# =====================================================================================

COLORS = {
    "header": "#263445",
    "page": "#F3F5F7",
    "white": "#FFFFFF",
    "text": "#252525",
    "muted": "#777777",
    "border": "#E2E5E9",
    "panel": "#F5F6F8",

    "top2_bg": "#DDF2E1",
    "top2_text": "#216B36",

    "top5_bg": "#FFF3CD",
    "top5_text": "#946200",

    "top10_bg": "#FCE4E4",
    "top10_text": "#B42318",

    "positive": "#216B36",
    "negative": "#A33D3D",

    "strong_bg": "#E2F3E5",
    "strong_text": "#216B36",

    "moderate_bg": "#FFF3CD",
    "moderate_text": "#946200",

    "weak_bg": "#FCE4E4",
    "weak_text": "#B42318",

    "warning_bg": "#FFF8E7",
    "warning_border": "#E9CF83",
    "warning_text": "#805B13",
}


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
# EMAIL HELPERS
# =====================================================================================

def money(value):
    return f"₹{value:,.2f}"


def percentage(value):
    return f"{value:+.2f}%"


def safe_text(value):
    return escape(str(value), quote=True)


def percentage_html(value):

    color = (
        COLORS["positive"]
        if value >= 0
        else COLORS["negative"]
    )

    return (
        f"<span style='color:{color};font-weight:700;'>"
        f"{percentage(value)}</span>"
    )


def momentum_status(row):

    positive_periods = sum([
        row["return_3m"] > 0,
        row["return_6m"] > 0,
        row["return_12m"] > 0
    ])

    if positive_periods == 3:
        return "STRONG"

    if row["score"] > 0:
        return "MODERATE"

    return "WEAK"


def badge_html(status):

    palettes = {
        "STRONG": (
            COLORS["strong_bg"],
            COLORS["strong_text"]
        ),
        "MODERATE": (
            COLORS["moderate_bg"],
            COLORS["moderate_text"]
        ),
        "WEAK": (
            COLORS["weak_bg"],
            COLORS["weak_text"]
        ),
        "MIXED": (
            COLORS["moderate_bg"],
            COLORS["moderate_text"]
        )
    }

    background, foreground = palettes.get(
        status.upper(),
        ("#EEEEEE", "#444444")
    )

    return f"""
    <span style="
        display:inline-block;
        background:{background};
        color:{foreground};
        border-radius:5px;
        padding:5px 10px;
        font-size:10px;
        line-height:1.2;
        font-weight:700;
        letter-spacing:0.3px;
        white-space:nowrap;
    ">
        {safe_text(status.upper())}
    </span>
    """


def ranking_colors(rank):

    if rank <= 2:
        return COLORS["top2_bg"], COLORS["top2_text"]

    if rank <= 5:
        return COLORS["top5_bg"], COLORS["top5_text"]

    return COLORS["top10_bg"], COLORS["top10_text"]


# =====================================================================================
# MARKET OVERVIEW CARD
# =====================================================================================

def market_card(name, data):

    if data is None:

        return f"""
        <table role="presentation" width="100%" cellpadding="0"
               cellspacing="0" style="
                   width:100%;
                   border-collapse:collapse;
                   margin-bottom:12px;
                   border:1px solid {COLORS['border']};
               ">
            <tr>
                <td style="
                    padding:13px;
                    background:{COLORS['panel']};
                    font-size:14px;
                    font-weight:700;
                ">
                    {safe_text(name)}
                </td>
            </tr>
            <tr>
                <td style="padding:14px;font-size:12px;color:#777777;">
                    Insufficient data
                </td>
            </tr>
        </table>
        """

    status = data["status"].upper()

    rows = [
        ("Close", money(data["close"]), "#252525"),
        ("Daily Change", percentage(data["daily_change"]),
         COLORS["positive"] if data["daily_change"] >= 0 else COLORS["negative"]),
        ("50 DMA Change", percentage(data["vs_50dma"]),
         COLORS["positive"] if data["vs_50dma"] >= 0 else COLORS["negative"]),
        ("200 DMA Change", percentage(data["vs_200dma"]),
         COLORS["positive"] if data["vs_200dma"] >= 0 else COLORS["negative"]),
    ]

    metric_rows = ""

    for label, value, color in rows:

        metric_rows += f"""
        <tr>
            <td style="
                padding:10px 12px;
                border-bottom:1px solid {COLORS['border']};
                color:#777777;
                font-size:12px;
            ">
                {label}
            </td>
            <td align="right" style="
                padding:10px 12px;
                border-bottom:1px solid {COLORS['border']};
                color:{color};
                font-size:12px;
                font-weight:700;
                white-space:nowrap;
            ">
                {value}
            </td>
        </tr>
        """

    return f"""
    <table role="presentation" width="100%" cellpadding="0"
           cellspacing="0" style="
               width:100%;
               border-collapse:collapse;
               margin-bottom:12px;
               border:1px solid {COLORS['border']};
           ">

        <tr>
            <td colspan="2" style="
                padding:13px 12px;
                background:{COLORS['panel']};
                color:{COLORS['text']};
                font-size:14px;
                font-weight:700;
                border-bottom:1px solid {COLORS['border']};
            ">
                {safe_text(name)}
            </td>
        </tr>

        {metric_rows}

        <tr>
            <td style="
                padding:11px 12px;
                color:#777777;
                font-size:12px;
            ">
                Market Position
            </td>
            <td align="right" style="padding:9px 12px;">
                {badge_html(status)}
            </td>
        </tr>

    </table>
    """


# =====================================================================================
# STOCK RANKING CARD
# =====================================================================================

def stock_card(row):

    rank = int(row["rank"])

    background, rank_text = ranking_colors(rank)

    status = momentum_status(row)

    symbol = safe_text(row["symbol"])
    price = money(row["close"])

    metrics = [
        ("3M", row["return_3m"], False),
        ("6M", row["return_6m"], False),
        ("12M", row["return_12m"], False),
        ("SCORE", row["score"], True)
    ]

    metric_cells = ""

    for label, value, is_score in metrics:

        if is_score:
            value_html = (
                f"<span style='font-weight:700;color:#252525;'>"
                f"{value:.2f}</span>"
            )
        else:
            value_html = percentage_html(value)

        metric_cells += f"""
        <td width="25%" align="center" valign="middle"
            style="
                width:25%;
                padding:10px 3px 12px 3px;
                background:#FFFFFF;
            ">
            <div style="
                color:#858585;
                font-size:10px;
                line-height:1.4;
                margin-bottom:4px;
                letter-spacing:0.2px;
            ">
                {label}
            </div>
            <div style="
                font-size:12px;
                line-height:1.4;
                white-space:nowrap;
            ">
                {value_html}
            </div>
        </td>
        """

    return f"""
    <table role="presentation" width="100%" cellpadding="0"
           cellspacing="0" style="
               width:100%;
               border-collapse:collapse;
               border:1px solid {COLORS['border']};
               margin-bottom:11px;
           ">

        <!-- STOCK TITLE STRIP -->

        <tr>
            <td style="
                background:{background};
                padding:10px 11px;
            ">
                <table role="presentation" width="100%"
                       cellpadding="0" cellspacing="0"
                       style="width:100%;border-collapse:collapse;">
                    <tr>
                        <td valign="middle" style="
                            font-size:12px;
                            line-height:1.5;
                            color:{rank_text};
                            font-weight:700;
                            padding-right:5px;
                        ">
                            {rank}&nbsp;&nbsp; {symbol} - {price}
                        </td>
                        <td align="right" valign="middle"
                            width="1%" style="white-space:nowrap;">
                            {badge_html(status)}
                        </td>
                    </tr>
                </table>
            </td>
        </tr>

        <!-- METRICS -->

        <tr>
            {metric_cells}
        </tr>

    </table>
    """


# =====================================================================================
# BUILD EMAIL
# =====================================================================================

def build_email(
    signal_date,
    nifty50_info,
    midcap_info,
    ranked,
    missing_count,
    total_constituents,
    signal_age
):

    signal_date_text = signal_date.strftime("%d %b %Y")

    # -------------------------------------------------------------------------
    # DATA STATUS
    # -------------------------------------------------------------------------

    if signal_age <= 1:
        data_status = "LATEST COMMON SESSION"
    else:
        data_status = (
            f"DELAYED DATA - {signal_age} CALENDAR DAYS OLD"
        )

    # -------------------------------------------------------------------------
    # WARNING PANEL
    # -------------------------------------------------------------------------

    warnings = []

    if len(ranked) < total_constituents:

        warnings.append(
            f"{len(ranked)} of {total_constituents} constituents ranked. "
            f"Missing, stale or insufficient history: {missing_count}."
        )

    if len(ranked) < MINIMUM_RANKED_STOCKS:

        warnings.append(
            "Low stock coverage. Review data before relying on this report."
        )

    if signal_age > 4:

        warnings.append(
            "The latest common market session is several calendar days old."
        )

    warning_html = ""

    if warnings:

        warning_rows = "".join(
            f"""
            <tr>
                <td style="
                    padding:4px 0;
                    color:{COLORS['warning_text']};
                    font-size:12px;
                    line-height:1.5;
                ">
                    {safe_text(warning)}
                </td>
            </tr>
            """
            for warning in warnings
        )

        warning_html = f"""
        <table role="presentation" width="100%" cellpadding="0"
               cellspacing="0" style="
                   width:100%;
                   border-collapse:collapse;
                   margin:12px 0 18px 0;
                   background:{COLORS['warning_bg']};
                   border:1px solid {COLORS['warning_border']};
               ">
            <tr>
                <td style="padding:10px 13px;">
                    <div style="
                        font-size:12px;
                        font-weight:700;
                        color:{COLORS['warning_text']};
                        margin-bottom:5px;
                    ">
                        DATA QUALITY NOTICE
                    </div>
                    <table role="presentation" width="100%"
                           cellpadding="0" cellspacing="0">
                        {warning_rows}
                    </table>
                </td>
            </tr>
        </table>
        """

    # -------------------------------------------------------------------------
    # MARKET CARDS
    # -------------------------------------------------------------------------

    market_html = (
        market_card("NIFTY 50", nifty50_info)
        + market_card("NIFTY Midcap 150", midcap_info)
    )

    # -------------------------------------------------------------------------
    # RANKING CARDS
    # -------------------------------------------------------------------------

    stock_cards = "".join(
        stock_card(row)
        for _, row in ranked.head(TOP_N).iterrows()
    )

    # -------------------------------------------------------------------------
    # RESPONSIVE HTML EMAIL
    # -------------------------------------------------------------------------

    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">

        <title>NIFTY Midcap 150 Daily Momentum Report</title>

        <style type="text/css">

            body {{
                margin:0 !important;
                padding:0 !important;
                width:100% !important;
                background:{COLORS['page']};
                font-family:Arial,Helvetica,sans-serif;
                -webkit-text-size-adjust:100%;
                -ms-text-size-adjust:100%;
            }}

            table {{
                border-spacing:0;
                mso-table-lspace:0pt;
                mso-table-rspace:0pt;
            }}

            img {{
                border:0;
                outline:none;
                text-decoration:none;
            }}

            .email-wrapper {{
                width:100%;
                background:{COLORS['page']};
            }}

            .email-container {{
                width:100%;
                max-width:900px;
                margin:0 auto;
                background:#FFFFFF;
            }}

            .email-content {{
                padding:20px 24px;
            }}

            .section-title {{
                margin:0 0 8px 0;
                padding:0 0 9px 0;
                border-bottom:2px solid {COLORS['border']};
                color:#171717;
                font-size:18px;
                line-height:1.4;
                font-weight:700;
            }}

            .section-subtitle {{
                margin:0 0 13px 0;
                color:#777777;
                font-size:12px;
                line-height:1.5;
            }}

            @media only screen and (max-width:600px) {{

                .email-content {{
                    padding:12px 9px !important;
                }}

                .header-content {{
                    padding:19px 15px !important;
                }}

                .header-title {{
                    font-size:21px !important;
                }}

                .section-title {{
                    font-size:16px !important;
                }}

                .section-subtitle {{
                    font-size:11px !important;
                }}

                .mobile-metric {{
                    padding:8px 1px !important;
                }}

                .mobile-metric-label {{
                    font-size:9px !important;
                }}

                .mobile-metric-value {{
                    font-size:11px !important;
                }}

            }}

        </style>
    </head>

    <body>

        <table role="presentation" width="100%" cellpadding="0"
               cellspacing="0" class="email-wrapper"
               style="
                   width:100%;
                   background:{COLORS['page']};
               ">
            <tr>
                <td align="center" style="padding:14px 5px;">

                    <table role="presentation" width="100%"
                           cellpadding="0" cellspacing="0"
                           class="email-container"
                           style="
                               width:100%;
                               max-width:900px;
                               background:#FFFFFF;
                               border:1px solid {COLORS['border']};
                           ">

                        <!-- HEADER -->

                        <tr>
                            <td class="header-content" style="
                                background:{COLORS['header']};
                                padding:25px 23px;
                                color:#FFFFFF;
                            ">

                                <div class="header-title" style="
                                    font-size:23px;
                                    line-height:1.3;
                                    font-weight:700;
                                    letter-spacing:0.5px;
                                    color:#FFFFFF;
                                ">
                                    NIFTY MIDCAP 150
                                </div>

                                <div style="
                                    margin-top:5px;
                                    font-size:14px;
                                    line-height:1.5;
                                    letter-spacing:0.7px;
                                    color:#E1E6EC;
                                ">
                                    DAILY MOMENTUM REPORT
                                </div>

                                <div style="
                                    margin-top:13px;
                                    font-size:12px;
                                    line-height:1.8;
                                    color:#E1E6EC;
                                ">
                                    <b>Signal Date:</b>
                                    {signal_date_text}
                                    <br>

                                    <b>Data Status:</b>
                                    {safe_text(data_status)}
                                    <br>

                                    <b>Stocks Ranked:</b>
                                    {len(ranked)} / {total_constituents}
                                    <br>

                                    <b>Strategy:</b>
                                    {safe_text(STRATEGY_LABEL)}
                                </div>

                            </td>
                        </tr>

                        <!-- CONTENT -->

                        <tr>
                            <td class="email-content" style="
                                padding:20px 24px;
                                background:#FFFFFF;
                            ">

                                {warning_html}

                                <!-- SECTION 1 -->

                                <h2 class="section-title">
                                    1. MARKET OVERVIEW
                                </h2>

                                <p class="section-subtitle">
                                    Latest available index performance and
                                    moving average position.
                                </p>

                                {market_html}

                                <!-- SECTION 2 -->

                                <div style="height:15px;line-height:15px;">
                                    &nbsp;
                                </div>

                                <h2 class="section-title">
                                    2. TOP 10 MOMENTUM RANKING
                                </h2>

                                <p class="section-subtitle">
                                    Ranked by weighted 3M, 6M and 12M momentum.
                                </p>

                                {stock_cards}

                                <!-- SECTION 3 -->

                                <div style="height:13px;line-height:13px;">
                                    &nbsp;
                                </div>

                                <h2 class="section-title">
                                    3. STRATEGY FORMULA
                                </h2>

                                <table role="presentation" width="100%"
                                       cellpadding="0" cellspacing="0"
                                       style="
                                           width:100%;
                                           border-collapse:collapse;
                                           background:{COLORS['panel']};
                                           margin-top:12px;
                                       ">
                                    <tr>
                                        <td style="
                                            padding:15px 13px;
                                            color:#333333;
                                            font-size:12px;
                                            line-height:1.9;
                                        ">
                                            <b>
                                                Momentum Score =
                                                (50% × 3M Return) +
                                                (30% × 6M Return) +
                                                (20% × 12M Return)
                                            </b>

                                            <br>
                                            3M = 63 trading sessions
                                            <br>
                                            6M = 126 trading sessions
                                            <br>
                                            12M = 252 trading sessions
                                        </td>
                                    </tr>
                                </table>

                                <!-- RANKING COLOUR LEGEND -->

                                <table role="presentation" width="100%"
                                       cellpadding="0" cellspacing="0"
                                       style="
                                           width:100%;
                                           border-collapse:collapse;
                                           margin-top:13px;
                                       ">
                                    <tr>
                                        <td style="
                                            padding:8px 5px;
                                            background:{COLORS['top2_bg']};
                                            color:{COLORS['top2_text']};
                                            text-align:center;
                                            font-size:10px;
                                            font-weight:700;
                                        ">
                                            TOP 2
                                        </td>
                                        <td style="
                                            padding:8px 5px;
                                            background:{COLORS['top5_bg']};
                                            color:{COLORS['top5_text']};
                                            text-align:center;
                                            font-size:10px;
                                            font-weight:700;
                                        ">
                                            RANK 3-5
                                        </td>
                                        <td style="
                                            padding:8px 5px;
                                            background:{COLORS['top10_bg']};
                                            color:{COLORS['top10_text']};
                                            text-align:center;
                                            font-size:10px;
                                            font-weight:700;
                                        ">
                                            RANK 6-10
                                        </td>
                                    </tr>
                                </table>

                            </td>
                        </tr>

                        <!-- FOOTER -->

                        <tr>
                            <td style="
                                padding:18px 24px 21px 24px;
                                border-top:1px solid {COLORS['border']};
                                background:#FFFFFF;
                            ">

                                <div style="
                                    color:#333333;
                                    font-size:13px;
                                    font-weight:700;
                                    margin-bottom:10px;
                                ">
                                    DATA SOURCES AND DISCLAIMER
                                </div>

                                <div style="
                                    color:#777777;
                                    font-size:11px;
                                    line-height:1.8;
                                ">
                                    Constituent universe: NSE Indices current
                                    NIFTY Midcap 150 constituent list.

                                    <br>

                                    Historical prices: NSE official daily
                                    Bhavcopy and index archive.

                                    <br>

                                    Stocks successfully ranked:
                                    {len(ranked)}.

                                    <br><br>

                                    NSE raw prices are not automatically
                                    adjusted for splits, bonuses or other
                                    corporate actions in this version.

                                    <br><br>

                                    This report is for informational and
                                    research purposes only. It is not
                                    personalized investment advice. Review
                                    the data before making any investment
                                    decision.
                                </div>

                                <div style="
                                    margin-top:20px;
                                    text-align:center;
                                    color:#999999;
                                    font-size:10px;
                                    line-height:1.5;
                                ">
                                    Automated NIFTY Midcap 150 Daily
                                    Momentum Report
                                </div>

                            </td>
                        </tr>

                    </table>

                </td>
            </tr>
        </table>

    </body>
    </html>
    """

    # -------------------------------------------------------------------------
    # PLAIN TEXT FALLBACK
    # -------------------------------------------------------------------------

    # This is only for mail clients that cannot display HTML.
    # Gmail and normal modern email clients will display the HTML report.

    plain = f"""
NIFTY MIDCAP 150
DAILY MOMENTUM REPORT

Signal Date: {signal_date_text}
Data Status: {data_status}
Stocks Ranked: {len(ranked)} / {total_constituents}
Strategy: {STRATEGY_LABEL}

1. MARKET OVERVIEW

"""

    for name, data in [
        ("NIFTY 50", nifty50_info),
        ("NIFTY Midcap 150", midcap_info)
    ]:

        plain += f"\n{name}\n"

        if data is None:

            plain += "Insufficient data\n"

        else:

            plain += (
                f"Close: {money(data['close'])}\n"
                f"Daily Change: {percentage(data['daily_change'])}\n"
                f"50 DMA Change: {percentage(data['vs_50dma'])}\n"
                f"200 DMA Change: {percentage(data['vs_200dma'])}\n"
                f"Market Position: {data['status']}\n"
            )

    plain += f"\n2. TOP {TOP_N} MOMENTUM RANKING\n"

    for _, row in ranked.head(TOP_N).iterrows():

        plain += (
            f"\n{int(row['rank'])}. {row['symbol']} - "
            f"{money(row['close'])}\n"
            f"3M: {percentage(row['return_3m'])}\n"
            f"6M: {percentage(row['return_6m'])}\n"
            f"12M: {percentage(row['return_12m'])}\n"
            f"Score: {row['score']:.2f}\n"
            f"Momentum: {momentum_status(row)}\n"
        )

    plain += (
        "\n3. STRATEGY FORMULA\n"
        "Momentum Score = 50% x 3M + 30% x 6M + 20% x 12M\n"
        "3M = 63 trading sessions\n"
        "6M = 126 trading sessions\n"
        "12M = 252 trading sessions\n"
        "\nDATA SOURCES AND DISCLAIMER\n"
        "Source: NSE official daily Bhavcopy and index archive.\n"
        "NSE raw prices are not automatically adjusted for corporate actions.\n"
        "This report is for informational and research purposes only.\n"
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
            "6M %.2f%% | 12M %.2f%% | Score %.2f | %s",
            int(row["rank"]),
            row["symbol"],
            row["close"],
            row["return_3m"],
            row["return_6m"],
            row["return_12m"],
            row["score"],
            momentum_status(row)
        )

    log.info(
        "Completed in %.1f minutes",
        (time.time() - start_time) / 60
    )

    # No files or databases are created.
    # DataFrames are released when this process exits.


if __name__ == "__main__":
    main()
