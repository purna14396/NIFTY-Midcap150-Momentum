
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
# NSE INDEX ARCHIVE PARSER - FIXED
#
# Actual NSE columns include:
#   Index Name
#   Index Date
#   Closing Index Value
#
# Previous code searched for a column named only "Closing".
# This caused every index file to fail parsing.
# =====================================================================================

def download_index_day(day):

    date_string = day.strftime("%d%m%Y")

    url = INDEX_URL.format(date=date_string)

    content = download_bytes(url)

    if content is None:
        return None

    try:

        df = pd.read_csv(
            io.BytesIO(content)
        )

        # Convert column names to a consistent format.
        # "Closing Index Value" becomes "CLOSINGINDEXVALUE".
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

        df = df[
            df[name_col].isin(wanted.keys())
        ].copy()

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

        # Use the actual date from NSE where available.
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

        result = pd.DataFrame({
            "date": pd.to_datetime(df["trade_date"]).values,
            "index": df["index"].values,
            "close": df["close"].values
        })

        return result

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

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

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

    stocks = pd.concat(
        stock_frames,
        ignore_index=True
    )

    indices = pd.concat(
        index_frames,
        ignore_index=True
    )

    stocks["date"] = pd.to_datetime(stocks["date"])
    indices["date"] = pd.to_datetime(indices["date"])

    stocks = stocks.drop_duplicates(
        subset=["symbol", "date"]
    )

    indices = indices.drop_duplicates(
        subset=["index", "date"]
    )

    stocks = stocks.sort_values(
        ["symbol", "date"]
    )

    indices = indices.sort_values(
        ["index", "date"]
    )

    log.info(
        "Stock records downloaded: %s",
        len(stocks)
    )

    log.info(
        "Index records downloaded: %s",
        len(indices)
    )

    # Check that both required index series are present.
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

    daily_change = (
        (close / previous) - 1
    ) * 100

    vs_50dma = (
        (close / dma50) - 1
    ) * 100

    vs_200dma = (
        (close / dma200) - 1
    ) * 100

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

    old_price = float(
        series.iloc[-(lookback + 1)]
    )

    current_price = float(
        series.iloc[-1]
    )

    if old_price <= 0:
        return None

    return (
        (current_price / old_price) - 1
    ) * 100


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

        # Require a stock price on the actual signal date.
        if pd.Timestamp(df["date"].iloc[-1]) != signal_date:
            missing.append(symbol)
            continue

        series = df["close"].astype(float)

        r3 = calculate_return(
            series,
            LOOKBACK_3M
        )

        r6 = calculate_return(
            series,
            LOOKBACK_6M
        )

        r12 = calculate_return(
            series,
            LOOKBACK_12M
        )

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

    ranked.insert(
        0,
        "rank",
        range(1, len(ranked) + 1)
    )

    return ranked, missing


# =====================================================================================
# EMAIL FORMATTING
# =====================================================================================

def money(value):
    return f"₹{value:,.2f}"


def percentage(value):
    return f"{value:+.2f}%"


def market_row(name, data):

    if data is None:

        return (
            f"<tr><td>{name}</td>"
            "<td colspan='5'>Insufficient data</td></tr>"
        )

    return f"""
    <tr>
        <td>{name}</td>
        <td>{money(data['close'])}</td>
        <td>{percentage(data['daily_change'])}</td>
        <td>{percentage(data['vs_50dma'])}</td>
        <td>{percentage(data['vs_200dma'])}</td>
        <td><b>{data['status']}</b></td>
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

    stock_rows = []

    for _, row in ranked.head(TOP_N).iterrows():

        stock_rows.append(f"""
        <tr>
            <td>{int(row['rank'])}</td>
            <td><b>{row['symbol']}</b></td>
            <td>{money(row['close'])}</td>
            <td>{percentage(row['return_3m'])}</td>
            <td>{percentage(row['return_6m'])}</td>
            <td>{percentage(row['return_12m'])}</td>
            <td><b>{row['score']:.2f}</b></td>
        </tr>
        """)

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

    warning_html = "".join(
        f"<p style='color:#a15c00'><b>Warning:</b> {w}</p>"
        for w in warnings
    )

    html = f"""
    <html>
    <body style="font-family:Arial,sans-serif;color:#222">

        <h2>NIFTY Midcap 150 Daily Momentum Report</h2>

        <p><b>Signal Date:</b>
        {signal_date.strftime('%d-%b-%Y')}</p>

        <p><b>Data Source:</b> NSE official Bhavcopy and NSE index archive</p>

        {warning_html}

        <h3>Market Overview</h3>

        <table border="1" cellpadding="7" cellspacing="0"
               style="border-collapse:collapse;font-size:13px">

            <tr style="background:#eeeeee">
                <th>Index</th>
                <th>Close</th>
                <th>Daily %</th>
                <th>Vs 50 DMA</th>
                <th>Vs 200 DMA</th>
                <th>Status</th>
            </tr>

            {market_row("NIFTY 50", nifty50_info)}
            {market_row("NIFTY Midcap 150", midcap_info)}

        </table>

        <h3>Top {TOP_N} Momentum Stocks</h3>

        <table border="1" cellpadding="7" cellspacing="0"
               style="border-collapse:collapse;font-size:13px">

            <tr style="background:#eeeeee">
                <th>Rank</th>
                <th>Symbol</th>
                <th>Close</th>
                <th>3M %</th>
                <th>6M %</th>
                <th>12M %</th>
                <th>Score</th>
            </tr>

            {''.join(stock_rows)}

        </table>

        <h3>Momentum Formula</h3>

        <p>
        Score = 50% × 3M + 30% × 6M + 20% × 12M
        </p>

        <p>
        3M = 63 sessions |
        6M = 126 sessions |
        12M = 252 sessions
        </p>

        <hr>

        <p style="font-size:12px;color:#666">
        Source: NSE official daily data archives.
        Historical Bhavcopy prices are not automatically adjusted
        for splits, bonuses or other corporate actions in this version.
        Momentum values may therefore be distorted around such events.
        This is a ranking report, not an automatic BUY/SELL instruction.
        </p>

    </body>
    </html>
    """

    plain = f"""
NIFTY MIDCAP 150 DAILY MOMENTUM REPORT

Signal Date: {signal_date.strftime('%d-%b-%Y')}

Data Source: NSE official archives

Ranked Stocks: {len(ranked)} / {total_constituents}
Missing/Stale/Insufficient: {missing_count}

TOP {TOP_N}

"""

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
        "\nFormula: 50% 3M + 30% 6M + 20% 12M.\n"
        "NSE raw prices are not adjusted for corporate actions in this version.\n"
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
