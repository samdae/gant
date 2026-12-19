"""Exchange session and unadjusted quote for one simulated execution."""

import math
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import exchange_calendars
import yfinance as yf

from tradingagents.forecast_lab.engine import MARKETS


class InvalidQuote(ValueError):
    """A validation failure whose message is safe to include in job diagnostics."""


def latest_quote_day(ticker: str, market: str, now: datetime) -> date:
    if ticker.upper().endswith("-USD"):
        # Crypto is sampled at the scheduled instant, with a UTC day boundary.
        return now.astimezone(UTC).date()
    calendar_id, zone, _, _ = MARKETS[market]
    calendar = exchange_calendars.get_calendar(calendar_id)
    today = now.astimezone(ZoneInfo(zone)).date()
    session = calendar.date_to_session(today, direction="previous")
    if calendar.session_close(session) > now:
        session = calendar.previous_session(session)
    return session.date()


def fetch_close(ticker: str, day: date, *, exact: bool) -> tuple[float, dict]:
    # Yahoo's range response can end with an incomplete row. The dated chart
    # uses different request parameters, so a retry can bypass that response.
    window = (
        {"start": day.isoformat(), "end": (day + timedelta(days=1)).isoformat()}
        if exact else {"period": "5d"}
    )
    instrument = yf.Ticker(ticker)
    frame = instrument.history(
        **window, interval="1d", auto_adjust=False, actions=False, raise_errors=True, timeout=15,
    )
    if frame.empty or "Close" not in frame:
        raise InvalidQuote("Empty daily chart")
    # The timezone-aware index already uses the exchange's own calendar date.
    # Converting to UTC here would shift a Korean daily bar back one day.
    rows = frame.loc[frame.index.date == day, "Close"]
    if len(rows) != 1:
        raise InvalidQuote(f"Expected one session row, found {len(rows)}")
    price = float(rows.iloc[0])
    if not math.isfinite(price) or price <= 0:
        raise InvalidQuote("Non-finite or non-positive close")

    # Accessing history_metadata can load another chart. Only the successful
    # daily response may supply the exchange fields used to freeze news.
    chart = getattr(getattr(instrument, "_price_history", None), "_history_metadata", None)
    metadata = {}
    if isinstance(chart, dict):
        if chart.get("symbol") and chart["symbol"].upper() != ticker.upper():
            raise InvalidQuote("Mismatched ticker")
        metadata = {key: chart.get(key) for key in (
            "symbol", "instrumentType", "currency", "exchangeName", "exchangeTimezoneName",
        )}
    return price, metadata
