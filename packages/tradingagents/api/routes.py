"""REST API routes for TradingAgents.

FR-025: REST endpoints (DB-based)
FR-026: Public READ + Authenticated WRITE
"""

import os
import re
import math
import logging
import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import List, Dict, Any, Literal, Optional
from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from psycopg.errors import ForeignKeyViolation, UniqueViolation

from tradingagents.storage.trade_repo import closed_position_return
from tradingagents.api.performance import Performance, calculate_performance
from tradingagents.api.auth import check_admin_token
from tradingagents.api import app as app_module

logger = logging.getLogger(__name__)

router = APIRouter()

_GRAPH_CACHE: Dict[str, Dict[str, Any]] = {}


def _graph_cache_get(key: str) -> Optional[Dict[str, Any]]:
    entry = _GRAPH_CACHE.get(key)
    if not entry:
        return None
    if entry["expires_at"] <= datetime.now(timezone.utc):
        _GRAPH_CACHE.pop(key, None)
        return None
    return entry["data"]


def _graph_cache_set(key: str, data: Dict[str, Any], ttl_seconds: int) -> None:
    _GRAPH_CACHE[key] = {
        "expires_at": datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds),
        "data": data,
    }


# Request/Response models
class ScheduleRequest(BaseModel):
    ticker: str
    interval_days: int = Field(default=1, ge=1)
    display_name: str = None


class ScheduleCycleResponse(BaseModel):
    id: int
    ticker: str
    scheduled_cycle: int
    status: str
    error_type: Optional[str]
    error_message: Optional[str]
    created_at: datetime


class ScheduleResponse(BaseModel):
    ticker: str
    interval_days: int
    next_run_time: Optional[str]
    latest_cycle: Optional[ScheduleCycleResponse] = None


class QueueStatusResponse(BaseModel):
    running: Optional[str]
    pending: List[str]
    total: int


class HealthResponse(BaseModel):
    status: str
    scheduler_running: bool
    queue_length: int
    schedules_count: int
    uptime_seconds: float


class MarketPositionResponse(BaseModel):
    position_id: int
    ticker: str
    shares: float
    avg_cost: Optional[float]
    current_price: Optional[float]
    pnl: float
    return_pct: float
    as_of: str


class ClosedPositionResponse(BaseModel):
    position_id: int
    ticker: str
    shares: float
    avg_cost: Optional[float]
    return_pct: Optional[float]
    currency: str
    outcome: str
    opened_at: Optional[str]
    closed_at: Optional[str]


class MetricsResponse(BaseModel):
    by_currency: dict[str, Performance]
    as_of: str
    active_positions: int
    closed_positions: int
    wins: int
    losses: int
    total_unrealized_pnl: Optional[float]
    total_unrealized_return_pct: Optional[float]
    total_realized_pnl: Optional[float]
    total_realized_return_pct: Optional[float]
    total_pnl: Optional[float]
    total_return_pct: Optional[float]
    analysis_accuracy_avg: Optional[float] = None
    analysis_accuracy_count: int = 0
    rag_contribution_avg: Optional[float] = None
    rag_contribution_count: int = 0


class ActivityEvent(BaseModel):
    event_type: str
    ticker: str
    created_at: datetime
    schedule_job_id: Optional[int] = None
    scheduled_cycle: Optional[int] = None
    action: Optional[str] = None
    decision: Optional[str] = None
    shares: Optional[float] = None
    price: Optional[float] = None
    report_id: Optional[int] = None
    trade_id: Optional[int] = None


class ScheduleSummary(BaseModel):
    total: int
    done: int
    failed: int
    skipped: int
    running: int
    pending: int
    pending_source: Literal["queue"] = "queue"
    as_of: datetime


def _fetch_latest_prices(tickers: List[str]) -> Dict[str, Optional[float]]:
    prices: Dict[str, Optional[float]] = {ticker: None for ticker in tickers}
    if not tickers:
        return prices

    def is_krx_numeric(symbol: str) -> bool:
        base = symbol.split(".")[0]
        return base.isdigit() and len(base) == 6

    def alt_symbols(symbol: str) -> List[str]:
        if not is_krx_numeric(symbol):
            return []
        base = symbol.split(".")[0]
        if symbol.endswith(".KS"):
            return [f"{base}.KQ"]
        if symbol.endswith(".KQ"):
            return [f"{base}.KS"]
        if "." not in symbol:
            return [f"{base}.KS", f"{base}.KQ"]
        return []

    def extract_close_info(data: Any, symbol: str) -> tuple[Optional[float], Optional[Any], bool]:
        try:
            close_series = data[symbol]["Close"] if symbol in data.columns else data["Close"]
        except Exception:
            return None, None, False
        try:
            values = list(close_series)
        except Exception:
            return None, None, False
        if not values:
            return None, None, False
        for value in reversed(values):
            try:
                val = float(value)
            except (TypeError, ValueError):
                continue
            if math.isfinite(val) and val > 0:
                return val, values[-1], True
        return None, values[-1], True

    def fetch_data(symbols: List[str]) -> Optional[Any]:
        if not symbols:
            return None
        try:
            import yfinance as yf

            return yf.download(
                tickers=symbols,
                period="1d",
                interval="1d",
                group_by="ticker",
                auto_adjust=False,
                progress=False,
                threads=True,
            )
        except Exception as e:
            logger.warning(f"Price fetch failed: {e}")
            return None

    primary_symbols = sorted(set(tickers))
    primary_data = fetch_data(primary_symbols)
    if primary_data is None or primary_data.empty:
        return prices

    missing: List[str] = []
    diagnostics: Dict[str, List[str]] = {ticker: [] for ticker in tickers}
    for ticker in tickers:
        price, last_value, has_values = extract_close_info(primary_data, ticker)
        if price is not None:
            prices[ticker] = price
            continue
        missing.append(ticker)
        if has_values:
            diagnostics[ticker].append(f"{ticker} last={last_value}")
        else:
            diagnostics[ticker].append(f"{ticker} empty")

    if missing:
        alt_map: Dict[str, List[str]] = {ticker: alt_symbols(ticker) for ticker in missing}
        alt_symbols_all = sorted({symbol for symbols in alt_map.values() for symbol in symbols})
        alt_data = fetch_data(alt_symbols_all)
        if alt_data is not None and not alt_data.empty:
            for ticker in missing:
                for symbol in alt_map.get(ticker, []):
                    price, last_value, has_values = extract_close_info(alt_data, symbol)
                    if price is not None:
                        logger.warning(f"Price fallback: {ticker} -> {symbol}")
                        prices[ticker] = price
                        break
                    if has_values:
                        diagnostics[ticker].append(f"{symbol} last={last_value}")
                    else:
                        diagnostics[ticker].append(f"{symbol} empty")

    for ticker, price in prices.items():
        if price is None:
            logger.warning(f"Price missing for {ticker}; tried: {', '.join(diagnostics.get(ticker, []))}")

    return prices


def _extract_decision(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    cleaned = text.replace("**", "")
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    for line in lines:
        if "결정" in line or "decision" in line.lower():
            match = re.search(r"(?:결정|decision)\s*[:：]\s*(BUY|SELL|HOLD|매수|매도|보유)", line, re.IGNORECASE)
            if match:
                token = match.group(1).upper()
                if token in {"BUY", "SELL", "HOLD"}:
                    return token
                if "매수" in match.group(1):
                    return "BUY"
                if "매도" in match.group(1):
                    return "SELL"
                if "보유" in match.group(1):
                    return "HOLD"

    scrubbed = re.sub(r"BUY/SELL/HOLD", "", cleaned, flags=re.IGNORECASE)
    if "보유" in scrubbed:
        return "HOLD"
    if "매도" in scrubbed:
        return "SELL"
    if "매수" in scrubbed:
        return "BUY"

    lower = scrubbed.lower()
    if re.search(r"(^|\b)hold(\b|$)", lower):
        return "HOLD"
    if re.search(r"(^|\b)sell(\b|$)", lower) or re.search(r"(^|\b)short(\b|$)", lower):
        return "SELL"
    if re.search(r"(^|\b)buy(\b|$)", lower) or re.search(r"(^|\b)long(\b|$)", lower):
        return "BUY"

    return None


# Schedules endpoints
@router.get("/schedules", response_model=List[ScheduleResponse], tags=["Schedules"])
async def get_schedules(
    cursor: Optional[int] = Query(None, ge=0, description="Offset cursor"),
    limit: int = Query(10, ge=1, le=100),
):
    """Get all active schedules (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import ScheduleConfigRepository
    schedule_config_repo = ScheduleConfigRepository(scheduler.db)

    configs = schedule_config_repo.page_with_latest_cycle(cursor or 0, limit)

    import pytz
    kst = pytz.timezone("Asia/Seoul")
    jobs = {job.id: job for job in scheduler.scheduler.get_jobs()} if scheduler else {}
    results = []
    for cfg in configs:
        ticker = cfg["ticker"]
        job = jobs.get(f"ticker_{ticker}")
        next_run_time = None
        if job:
            nft = job.trigger.get_next_fire_time(None, datetime.now(job.trigger.timezone))
            if nft:
                next_run_time = nft.astimezone(kst).isoformat()

        results.append(
            {
                "ticker": ticker,
                "interval_days": cfg["interval_days"],
                "latest_cycle": cfg["latest_cycle"],
                "next_run_time": next_run_time,
            }
        )

    return results


@router.post("/schedules", response_model=dict, tags=["Schedules"])
async def create_schedule(req: ScheduleRequest, _: bool = Depends(check_admin_token)):
    """Create a new schedule (AUTHENTICATED).

    Returns:
        Success message with ticker
    """
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    # Check for duplicate
    from tradingagents.storage import ScheduleConfigRepository
    schedule_config_repo = ScheduleConfigRepository(scheduler.db)

    existing = schedule_config_repo.get_by_ticker(req.ticker)
    if existing:
        raise HTTPException(status_code=409, detail=f"Schedule already exists for {req.ticker}")

    try:
        schedule_config_repo.create(req.ticker, req.interval_days, display_name=req.display_name)
    except UniqueViolation as exc:
        schedule_config_repo.conn.rollback()
        raise HTTPException(status_code=409, detail="Schedule already exists") from exc
    cfg = schedule_config_repo.get_by_ticker(req.ticker) or {}
    scheduler.add_ticker(req.ticker, req.interval_days, market=cfg.get("market", "us"))
    scheduler.enqueue_schedule(req.ticker)

    return {"message": f"Schedule created for {req.ticker}"}


@router.delete("/schedules/{ticker}", response_model=dict, tags=["Schedules"])
async def delete_schedule(ticker: str, _: bool = Depends(check_admin_token)):
    """Delete a schedule (AUTHENTICATED).

    Also removes ticker from queue if present.
    """
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    # Check existence
    from tradingagents.storage import ScheduleConfigRepository
    schedule_config_repo = ScheduleConfigRepository(scheduler.db)

    existing = schedule_config_repo.get_by_ticker(ticker)
    if not existing:
        raise HTTPException(status_code=404, detail=f"Schedule not found for {ticker}")

    if app_module.current_running_ticker == ticker:
        raise HTTPException(status_code=409, detail="Schedule is currently running")
    try:
        schedule_config_repo.delete(ticker)
    except ForeignKeyViolation as exc:
        schedule_config_repo.conn.rollback()
        raise HTTPException(status_code=409, detail="Schedule has analysis history") from exc
    scheduler.remove_ticker(ticker)

    # FR-025: Remove from queue if present
    from tradingagents.scheduler.ticker_scheduler import analysis_queue

    if analysis_queue and not analysis_queue.empty():
        # Drain and re-enqueue without the deleted ticker
        remaining = []
        while not analysis_queue.empty():
            try:
                entry = analysis_queue.get_nowait()
                payload = entry
                if isinstance(entry, tuple) and len(entry) == 3:
                    _, _, payload = entry
                if isinstance(payload, dict):
                    item_ticker = payload.get("ticker")
                else:
                    item_ticker = payload
                if item_ticker != ticker:
                    remaining.append(entry)
                analysis_queue.task_done()
            except Exception:
                break
        for entry in remaining:
            analysis_queue.put_nowait(entry)
        logger.info(f"Cleaned queue after deleting {ticker} schedule")

    return {"message": f"Schedule deleted for {ticker}"}


# FR-025: Positions endpoints (DB-based)
@router.get("/positions", response_model=List[dict], tags=["Positions"])
async def get_positions(
    status: Optional[str] = Query(None, description="Filter by status: active|closed|reset"),
    cursor: Optional[int] = Query(None, ge=1, description="Last position id"),
    limit: int = Query(10, ge=1, le=100),
):
    """Get all positions with optional status filter (PUBLIC).
    
    Query params:
        status: "active" or "closed" (optional)
    
    Returns:
        List of positions with basic info
    """
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")
    
    from tradingagents.storage import PositionRepository
    position_repo = PositionRepository(scheduler.db)
    
    # Build query with cursor pagination
    query = "SELECT * FROM positions"
    params: List[Any] = []
    where_clauses: List[str] = []

    if status:
        if status not in ["active", "closed", "reset"]:
            raise HTTPException(status_code=400, detail="Invalid status filter")
        where_clauses.append("status = %s")
        params.append(status)

    if cursor:
        where_clauses.append("id < %s")
        params.append(cursor)

    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)

    query += " ORDER BY id DESC LIMIT %s"
    params.append(limit)

    cursor_obj = scheduler.db.get_connection().execute(query, tuple(params))
    positions = [dict(row) for row in cursor_obj.fetchall()]

    return positions


@router.get("/positions/market", response_model=List[MarketPositionResponse], tags=["Positions"])
async def get_positions_market():
    """Get active positions with current price and PnL (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    cursor_obj = scheduler.db.get_connection().execute(
        """
        SELECT id, ticker, shares, avg_cost
        FROM positions
        WHERE status = 'active'
        ORDER BY id DESC
        """
    )
    rows = [dict(row) for row in cursor_obj.fetchall()]

    tickers = [row["ticker"] for row in rows]
    prices = await asyncio.to_thread(_fetch_latest_prices, tickers)
    as_of = datetime.now().isoformat()

    results: List[MarketPositionResponse] = []
    for row in rows:
        ticker = row["ticker"]
        shares = float(row.get("shares", 0) or 0.0)
        avg_cost = row.get("avg_cost")
        current_price = prices.get(ticker)

        pnl = 0.0
        return_pct = 0.0
        if shares > 0 and avg_cost is not None and current_price is not None:
            pnl = (current_price - avg_cost) * shares
            if avg_cost > 0:
                return_pct = ((current_price - avg_cost) / avg_cost) * 100

        results.append(MarketPositionResponse(
            position_id=row["id"],
            ticker=ticker,
            shares=shares,
            avg_cost=avg_cost,
            current_price=current_price,
            pnl=pnl,
            return_pct=return_pct,
            as_of=as_of,
        ))

    return results


@router.get("/positions/closed", response_model=List[ClosedPositionResponse], tags=["Positions"])
async def get_positions_closed():
    """Get closed positions with outcome and return."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    conn = scheduler.db.get_connection()
    cursor_obj = conn.execute(
        """
        SELECT p.id, p.ticker, p.shares, p.avg_cost, p.currency, p.opened_at, p.closed_at,
               jsonb_agg(jsonb_build_object('action', t.action, 'shares', t.shares,
                         'price', t.price, 'currency', t.currency) ORDER BY t.executed_at, t.id)
                    FILTER (WHERE t.id IS NOT NULL) AS fills
        FROM positions p LEFT JOIN trades t ON t.position_id = p.id
        WHERE p.status = 'closed'
        GROUP BY p.id
        ORDER BY p.closed_at DESC
        """
    )
    rows = [dict(row) for row in cursor_obj.fetchall()]

    results: List[ClosedPositionResponse] = []
    for row in rows:
        rp = closed_position_return(row["fills"] or [], row["currency"])

        opened_at = row.get("opened_at")
        closed_at = row.get("closed_at")
        if opened_at is not None and hasattr(opened_at, "isoformat"):
            opened_at = opened_at.isoformat()
        if closed_at is not None and hasattr(closed_at, "isoformat"):
            closed_at = closed_at.isoformat()

        results.append(ClosedPositionResponse(
            position_id=row["id"],
            ticker=row["ticker"],
            shares=float(row.get("shares") or 0),
            avg_cost=row.get("avg_cost"),
            return_pct=rp,
            currency=row.get("currency") or "USD",
            outcome="unknown" if rp is None else ("win" if rp >= 0 else "loss"),
            opened_at=opened_at,
            closed_at=closed_at,
        ))

    return results


@router.get("/metrics", response_model=MetricsResponse, tags=["System"])
async def get_metrics():
    """Get dashboard metrics with current price PnL (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    as_of = datetime.now().isoformat()

    conn = scheduler.db.get_connection()
    # A single SELECT captures inventory and fills from the same DB snapshot.
    ledger = conn.execute(
        """
        SELECT p.id, p.ticker, p.status, p.shares, p.avg_cost, p.return_pct, p.currency,
               t.action, t.shares AS fill_shares, t.price, t.currency AS fill_currency
        FROM positions p
        LEFT JOIN trades t ON t.position_id = p.id
        ORDER BY p.id, t.executed_at, t.id
        """
    ).fetchall()
    tickers = sorted({r["ticker"] for r in ledger if r["status"] == "active" and r["shares"] > 0})
    prices = await asyncio.to_thread(_fetch_latest_prices, tickers)
    by_currency = calculate_performance(ledger, prices)
    # Old clients can still read scalar totals for single-currency accounts.
    # A scalar for unrelated monetary units has no meaning without an FX policy.
    scalar = next(iter(by_currency.values()), Performance()) if len(by_currency) <= 1 else None

    score_row = conn.execute(
        """
        SELECT AVG(analysis_accuracy) AS analysis_accuracy_avg,
               COUNT(analysis_accuracy) AS analysis_accuracy_count,
               AVG(rag_contribution) AS rag_contribution_avg,
               COUNT(rag_contribution) AS rag_contribution_count
        FROM retrospective_analyses
        WHERE status = 'completed'
        """
    ).fetchone()
    analysis_accuracy_avg = (
        float(score_row["analysis_accuracy_avg"])
        if score_row and score_row.get("analysis_accuracy_avg") is not None
        else None
    )
    analysis_accuracy_count = (
        int(score_row["analysis_accuracy_count"])
        if score_row and score_row.get("analysis_accuracy_count") is not None
        else 0
    )
    rag_contribution_avg = (
        float(score_row["rag_contribution_avg"])
        if score_row and score_row.get("rag_contribution_avg") is not None
        else None
    )
    rag_contribution_count = (
        int(score_row["rag_contribution_count"])
        if score_row and score_row.get("rag_contribution_count") is not None
        else 0
    )

    return MetricsResponse(
        as_of=as_of,
        by_currency=by_currency,
        active_positions=sum(v.active_positions for v in by_currency.values()),
        closed_positions=sum(v.closed_positions for v in by_currency.values()),
        wins=sum(v.wins for v in by_currency.values()),
        losses=sum(v.losses for v in by_currency.values()),
        total_unrealized_pnl=scalar.total_unrealized_pnl if scalar else None,
        total_unrealized_return_pct=scalar.total_unrealized_return_pct if scalar else None,
        total_realized_pnl=scalar.total_realized_pnl if scalar else None,
        total_realized_return_pct=scalar.total_realized_return_pct if scalar else None,
        total_pnl=scalar.total_pnl if scalar else None,
        total_return_pct=scalar.total_return_pct if scalar else None,
        analysis_accuracy_avg=analysis_accuracy_avg,
        analysis_accuracy_count=analysis_accuracy_count,
        rag_contribution_avg=rag_contribution_avg,
        rag_contribution_count=rag_contribution_count,
    )


@router.get("/activity", response_model=List[ActivityEvent], tags=["System"])
async def get_activity(
    limit: int = Query(20, ge=1, le=100),
    since_hours: int = Query(24, ge=1, le=168),
    ticker: Optional[str] = Query(None, description="Filter by ticker"),
):
    """Get recent activity feed (trades + analysis reports)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    since_ts = (datetime.now() - timedelta(hours=since_hours)).isoformat()

    events_query = """
        SELECT r.id AS report_id,
               r.schedule_job_id AS schedule_job_id,
               sj.scheduled_cycle AS scheduled_cycle,
               sc.ticker AS ticker,
               COALESCE(t.executed_at, r.created_at) AS created_at,
               t.id AS trade_id,
               t.action AS trade_action,
               t.shares AS trade_shares,
               t.price AS trade_price,
               r.final_trade_decision AS final_trade_decision,
               r.decision_position AS decision_position,
               r.portfolio_action AS portfolio_action,
               r.portfolio_shares AS portfolio_shares
        FROM reports r
        JOIN schedule_jobs sj ON r.schedule_job_id = sj.id
        JOIN schedule_configs sc ON sj.schedule_config_id = sc.id
        LEFT JOIN trades t ON t.report_id = r.id
        WHERE r.created_at >= %s
    """
    event_params: List[Any] = [since_ts]
    if ticker:
        events_query += " AND sc.ticker = %s"
        event_params.append(ticker)
    events_query += " ORDER BY created_at DESC LIMIT %s"
    event_params.append(limit)

    rows = scheduler.db.get_connection().execute(
        events_query, tuple(event_params)
    ).fetchall()

    events: List[ActivityEvent] = []
    for row in rows:
        if row.get("trade_id"):
            events.append(
                ActivityEvent(
                    event_type="trade",
                    ticker=row["ticker"],
                    created_at=row["created_at"],
                    schedule_job_id=row["schedule_job_id"],
                    scheduled_cycle=row["scheduled_cycle"],
                    action=row["trade_action"],
                    shares=row["trade_shares"],
                    price=row["trade_price"],
                    report_id=row["report_id"],
                    trade_id=row["trade_id"],
                )
            )
        else:
            decision = (
                row.get("portfolio_action")
                or row.get("decision_position")
                or _extract_decision(row.get("final_trade_decision"))
            )
            events.append(
                ActivityEvent(
                    event_type="analysis",
                    ticker=row["ticker"],
                    created_at=row["created_at"],
                    schedule_job_id=row["schedule_job_id"],
                    scheduled_cycle=row["scheduled_cycle"],
                    decision=decision,
                    shares=row.get("portfolio_shares") if row.get("portfolio_action") else None,
                    report_id=row["report_id"],
                )
            )

    return events


@router.get("/positions/{position_id}", response_model=dict, tags=["Positions"])
async def get_position_detail(position_id: int):
    """Get position detail with trades and reports (PUBLIC).
    
    Returns:
        {
            "position": {...},
            "trades": [...],
            "reports": [...]
        }
    """
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")
    
    from tradingagents.storage import (
        PositionRepository,
        TradeRepository,
        ReportRepository
    )
    
    position_repo = PositionRepository(scheduler.db)
    trade_repo = TradeRepository(scheduler.db)
    report_repo = ReportRepository(scheduler.db)
    
    # Get position
    position = position_repo.get_by_id(position_id)
    if not position:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found")
    
    # Get trades
    trades = trade_repo.get_by_position(position_id)
    
    # Get reports
    reports = report_repo.get_by_position(position_id)
    _attach_report_evidence(reports, trades)
    
    return {
        "position": position,
        "trades": trades,
        "reports": reports
    }


@router.get("/position/{position_id}/graph", response_model=dict, tags=["Positions"])
def get_position_graph(
    position_id: int,
    days: int = Query(7, ge=1, le=60),
):
    """Get OHLC daily graph data for a position ticker (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import PositionRepository

    position_repo = PositionRepository(scheduler.db)
    position = position_repo.get_by_id(position_id)
    if not position:
        raise HTTPException(status_code=404, detail=f"Position {position_id} not found")

    ticker = position["ticker"]
    opened_at = position.get("opened_at")
    now = datetime.now(timezone.utc)

    start_dt = now - timedelta(days=days)
    if opened_at:
        try:
            parsed = datetime.fromisoformat(str(opened_at))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            start_dt = parsed - timedelta(days=days)
        except Exception:
            pass

    start_date = start_dt.date().isoformat()
    end_date = (now + timedelta(days=1)).date().isoformat()
    cache_key = f"{ticker}:{start_date}:{end_date}"

    cached = _graph_cache_get(cache_key)
    if cached:
        return cached

    try:
        import yfinance as yf

        data: Any = yf.download(
            tickers=ticker,
            multi_level_index=False,
            start=start_date,
            end=end_date,
            interval="1d",
            auto_adjust=False,
            progress=False,
        )
    except Exception as exc:
        logger.warning(f"Graph fetch failed for {ticker}: {exc}")
        return {"ticker": ticker, "start": start_date, "end": now.date().isoformat(), "points": []}

    if data is None or data.empty:
        return {"ticker": ticker, "start": start_date, "end": now.date().isoformat(), "points": []}

    def _to_float(value: Any) -> Optional[float]:
        if value is None:
            return None
        if hasattr(value, "iloc"):
            try:
                value = value.iloc[0]
            except Exception:
                pass
        try:
            n = float(value)
            return n if math.isfinite(n) else None
        except (TypeError, ValueError):
            return None

    points: List[Dict[str, Any]] = []
    data = data.reset_index()
    for _, row in data.iterrows():
        date_value = row.get("Date")
        if hasattr(date_value, "to_pydatetime"):
            date_value = date_value.to_pydatetime()
        if isinstance(date_value, datetime):
            date_str = date_value.date().isoformat()
        else:
            date_str = str(date_value)

        points.append(
            {
                "date": date_str,
                "open": _to_float(row.get("Open")),
                "high": _to_float(row.get("High")),
                "low": _to_float(row.get("Low")),
                "close": _to_float(row.get("Close")),
                "volume": _to_float(row.get("Volume")),
            }
        )

    payload = {
        "ticker": ticker,
        "start": start_date,
        "end": now.date().isoformat(),
        "points": points,
    }

    is_today = bool(points) and now.date().isoformat() == points[-1]["date"]
    ttl_seconds = 86400 if is_today else 86400 * 7
    _graph_cache_set(cache_key, payload, ttl_seconds)
    return payload


def _attach_report_evidence(reports, trades):
    """Only report-linked analysis-account fills count as execution evidence."""
    by_report = {}
    for trade in trades:
        by_report.setdefault(trade["report_id"], []).append({
            field: trade[field]
            for field in ("action", "shares", "price", "currency", "executed_at")
        })
    for report in reports:
        report["stored_decision_position"] = report.get("decision_position")
        report["execution_trades"] = by_report.get(report["id"], [])


@router.get("/reports", response_model=List[dict], tags=["Reports"])
async def get_reports(
    ticker: Optional[str] = Query(None, description="Filter by ticker"),
    position_id: Optional[int] = Query(None, description="Filter by position id"),
    cursor: Optional[int] = Query(None, ge=1, description="Last report id"),
    limit: int = Query(10, ge=1, le=100),
):
    """Get reports with optional ticker/position filter (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    query = """
        SELECT r.*, sc.ticker AS ticker, sj.scheduled_cycle AS scheduled_cycle
        FROM reports r
        JOIN schedule_jobs sj ON r.schedule_job_id = sj.id
        JOIN schedule_configs sc ON sj.schedule_config_id = sc.id
    """
    params: List[Any] = []
    where_clauses: List[str] = []

    if ticker:
        where_clauses.append("sc.ticker = %s")
        params.append(ticker)

    if position_id:
        where_clauses.append("r.position_id = %s")
        params.append(position_id)

    if cursor:
        where_clauses.append("r.id < %s")
        params.append(cursor)

    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)

    query += " ORDER BY r.id DESC LIMIT %s"
    params.append(limit)

    cursor_obj = scheduler.db.get_connection().execute(query, tuple(params))
    reports = [dict(row) for row in cursor_obj.fetchall()]
    if reports:
        fills = scheduler.db.get_connection().execute(
            """SELECT report_id, action, shares, price, currency, executed_at FROM trades
               WHERE report_id = ANY(%s) ORDER BY executed_at, id""",
            ([row["id"] for row in reports],),
        ).fetchall()
        _attach_report_evidence(reports, fills)
    for item in reports:
        if not item.get("decision_position"):
            item["decision_position"] = _extract_decision(item.get("final_trade_decision"))
    return reports




@router.get("/reports/tickers", response_model=List[dict], tags=["Reports"])
async def get_report_tickers():
    """Get ticker summaries for reports page (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import ReportRepository

    summaries = ReportRepository(scheduler.db).ticker_summary_rows()
    for item in summaries:
        raw = item.pop("final_trade_decision") or ""
        item["last_decision"] = raw[:120].strip()
        item["stored_decision_position"] = item["decision_position"]
        if not item["decision_position"]:
            item["decision_position"] = _extract_decision(raw)
        for action, shares in (("trade_action", "trade_shares"), ("portfolio_action", "portfolio_shares")):
            if not item[action]:
                del item[action], item[shares]
    return summaries






@router.get("/tickers/names", response_model=dict, tags=["Tickers"])
async def get_ticker_names():
    """Return {ticker: display_name} map for all tickers with display names."""
    from tradingagents.storage import ScheduleConfigRepository

    scheduler = app_module.scheduler
    if not scheduler or not scheduler.db:
        raise HTTPException(status_code=503, detail="Database not initialized")

    repo = ScheduleConfigRepository(scheduler.db)
    return repo.get_all_display_names()



@router.get("/search/tickers", response_model=List[dict], tags=["Search"])
def search_tickers(q: str = Query(..., min_length=1, max_length=20)):
    """Search Yahoo Finance for ticker symbols (PUBLIC)."""
    import urllib.request
    import urllib.parse
    import json

    url = (
        "https://query2.finance.yahoo.com/v1/finance/search?"
        + urllib.parse.urlencode({"q": q, "quotesCount": 8, "newsCount": 0})
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
    except Exception:
        return []

    results = []
    for quote in data.get("quotes", []):
        symbol = quote.get("symbol", "")
        name = quote.get("shortname") or quote.get("longname") or ""
        exchange = quote.get("exchange", "")
        qtype = quote.get("quoteType", "")
        if symbol and qtype in ("EQUITY", "ETF", "CRYPTOCURRENCY", "MUTUALFUND", "INDEX"):
            results.append({
                "symbol": symbol,
                "name": name,
                "exchange": exchange,
                "type": qtype,
            })
    return results


# FR-025: Schedules/Cycles endpoints
@router.get("/schedules/{ticker}/cycles", response_model=List[dict], tags=["Schedules"])
async def get_ticker_cycles(
    ticker: str,
    cursor: Optional[int] = Query(None, ge=1, description="Last schedule id"),
    limit: int = Query(10, ge=1, le=100),
):
    """Get analysis cycle history for a ticker (PUBLIC).

    Returns:
        List of schedule_jobs with their status
    """
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    query = """
        SELECT sj.id, sc.ticker, sj.scheduled_cycle, sj.status,
               sj.error_type, sj.error_message, sj.created_at
        FROM schedule_jobs sj
        JOIN schedule_configs sc ON sj.schedule_config_id = sc.id
        WHERE sc.ticker = %s
    """
    params: List[Any] = [ticker]

    if cursor:
        query += " AND sj.id < %s"
        params.append(cursor)

    query += " ORDER BY sj.id DESC LIMIT %s"
    params.append(limit)

    cursor_obj = scheduler.db.get_connection().execute(query, tuple(params))
    cycles = [dict(row) for row in cursor_obj.fetchall()]

    return cycles


@router.get(
    "/schedules/{ticker}/cycles/{job_id}/events",
    response_model=List[dict],
    tags=["Schedules"],
)
async def get_cycle_events(
    ticker: str,
    job_id: int,
    limit: int = Query(200, ge=1, le=500),
):
    """Get schedule events for a specific cycle (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import ScheduleEventRepository

    repo = ScheduleEventRepository(scheduler.db)
    return repo.list_by_job_id(job_id, limit=limit, ticker=ticker)


# FR-025: Reflections endpoint
@router.get("/reflections", response_model=List[dict], tags=["Reflections"])
async def get_reflections(
    limit: int = Query(10, ge=1, le=100),
    outcome: Optional[str] = Query(None, description="Filter by outcome: win|loss"),
    cursor: Optional[int] = Query(None, ge=1, description="Last reflection id"),
):
    """Get reflections with optional outcome filter (PUBLIC).
    
    Query params:
        limit: Max results (default 10, max 100)
        outcome: "win" or "loss" (optional)
    """
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")
    
    query = """
        SELECT r.id, r.position_id, r.reflection, r.key_lessons,
               r.outcome, r.return_pct, r.market, r.sector, r.industry,
               r.created_at, p.ticker
        FROM reflections r
        LEFT JOIN positions p ON p.id = r.position_id
    """
    params: List[Any] = []
    where_clauses: List[str] = []

    if outcome:
        if outcome not in ["win", "loss"]:
            raise HTTPException(status_code=400, detail="Invalid outcome filter")
        where_clauses.append("r.outcome = %s")
        params.append(outcome)

    if cursor:
        where_clauses.append("r.id < %s")
        params.append(cursor)

    if where_clauses:
        query += " WHERE " + " AND ".join(where_clauses)

    query += " ORDER BY r.id DESC LIMIT %s"
    params.append(limit)

    cursor_obj = scheduler.db.get_connection().execute(query, tuple(params))
    reflections = [dict(row) for row in cursor_obj.fetchall()]

    return reflections


@router.get("/reflections/retry-candidates", response_model=List[dict], tags=["Reflections"])
async def get_reflection_retry_candidates(
    limit: int = Query(30, ge=1, le=200),
):
    """List closed positions that need reflection retry (missing/legacy fallback)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    rows = scheduler.db.get_connection().execute(
        """
        SELECT p.id AS position_id,
               p.ticker,
               p.return_pct,
               p.closed_at,
               r.id AS reflection_id,
               r.reflection,
               r.key_lessons,
               r.created_at AS reflection_created_at
        FROM positions p
        LEFT JOIN LATERAL (
            SELECT id, reflection, key_lessons, created_at
            FROM reflections
            WHERE position_id = p.id
            ORDER BY id DESC
            LIMIT 1
        ) r ON TRUE
        WHERE p.status = 'closed'
        ORDER BY p.closed_at DESC NULLS LAST, p.id DESC
        LIMIT %s
        """,
        (limit,),
    ).fetchall()

    results: List[dict] = []
    for row in rows:
        reflection = row.get("reflection") or ""
        key_lessons = row.get("key_lessons") or ""

        is_missing = row.get("reflection_id") is None
        is_legacy_fallback = (
            reflection.startswith("Position ")
            and " closed with " in reflection
            and key_lessons.startswith("Position outcome:")
        )

        if is_missing:
            status = "missing"
        elif is_legacy_fallback:
            status = "failed"
        else:
            status = "completed"

        results.append(
            {
                "position_id": row["position_id"],
                "ticker": row["ticker"],
                "return_pct": row.get("return_pct"),
                "closed_at": row.get("closed_at"),
                "reflection_id": row.get("reflection_id"),
                "status": status,
                "retryable": status in ["missing", "failed"],
            }
        )

    return results


@router.post("/reflections/retry/{position_id}", response_model=dict, tags=["Reflections"])
def retry_reflection(position_id: int, _: bool = Depends(check_admin_token)):
    """Manually retry reflection generation for a closed position."""
    scheduler = app_module.scheduler
    graph = app_module.graph
    if not scheduler or not graph:
        raise HTTPException(status_code=503, detail="System not initialized")

    from tradingagents.storage import PositionRepository, ReflectionRepository

    position = PositionRepository(scheduler.db).get_by_id(position_id)
    if not position:
        raise HTTPException(status_code=404, detail="Position not found")
    if position.get("status") != "closed":
        raise HTTPException(status_code=400, detail="Position is not closed")

    try:
        refl = graph.reflector.reflect_on_position(
            position_id=position_id,
            db=scheduler.db,
            ticker=position.get("ticker"),
        )
    except Exception as e:
        logger.error(f"Manual reflection retry failed for position {position_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Reflection generation failed: {e}")

    repo = ReflectionRepository(scheduler.db)
    existing = repo.get_by_position(position_id)
    if existing:
        scheduler.db.get_connection().execute(
            """
            UPDATE reflections
            SET reflection=%s,
                key_lessons=%s,
                outcome=%s,
                return_pct=%s,
                created_at=%s
            WHERE id=%s
            """,
            (
                refl["reflection"],
                refl["key_lessons"],
                refl["outcome"],
                refl["return_pct"],
                datetime.now().isoformat(),
                existing["id"],
            ),
        )
        scheduler.db.get_connection().commit()
        reflection_id = int(existing["id"])
    else:
        reflection_id = repo.create(
            position_id=position_id,
            reflection=refl["reflection"],
            key_lessons=refl["key_lessons"],
            outcome=refl["outcome"],
            return_pct=float(refl["return_pct"]),
        )

    try:
        graph.memory.add_situations(
            [(refl["key_lessons"], refl["reflection"])],
            metadata={"ticker": position["ticker"], "position_id": position_id,
                      "outcome": refl["outcome"], "return_pct": refl["return_pct"]},
            reflection_id=reflection_id, store_sqlite=False,
        )
    except Exception:
        logger.exception("Could not refresh vector index for reflection %s", reflection_id)

    return {
        "ok": True,
        "position_id": position_id,
        "reflection_id": reflection_id,
    }


@router.get("/reflections/detail/{reflection_id}", response_model=dict, tags=["Reflections"])
async def get_reflection_detail(reflection_id: int):
    """Get single reflection detail by id (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    query = """
        SELECT r.id, r.position_id, r.reflection, r.key_lessons,
               r.outcome, r.return_pct, r.market, r.sector, r.industry,
               r.created_at, p.ticker
        FROM reflections r
        LEFT JOIN positions p ON p.id = r.position_id
        WHERE r.id = %s
        LIMIT 1
    """
    row = scheduler.db.get_connection().execute(query, (reflection_id,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Reflection not found")

    return dict(row)


# FR-025: Hybrid RAG search endpoint
@router.get("/search", response_model=List[dict], tags=["Search"])
async def search_memories(
    query: str = Query(..., description="Search query"),
    limit: int = Query(5, ge=1, le=20)
):
    """Hybrid RAG search (ChromaDB + FTS) (PUBLIC).
    
    Query params:
        query: Search text
        limit: Max results (default 5, max 20)
    """
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")
    
    graph = app_module.graph
    if not graph:
        raise HTTPException(status_code=503, detail="Graph not initialized")
    
    # Use HybridMemory for search
    try:
        results = graph.memory.get_memories(query, n_matches=limit)
        return results
    except Exception as e:
        logger.error(f"Search failed: {e}")
        raise HTTPException(status_code=500, detail=f"Search failed: {str(e)}")


@router.get("/reflections/search", response_model=dict, tags=["Search"])
async def search_reflections(
    q: str = Query(..., min_length=1, description="Search query"),
    mode: str = Query("keyword", pattern="^(keyword|semantic)$"),
    limit: int = Query(20, ge=1, le=100),
):
    """Search reflections with keyword or semantic mode (PUBLIC)."""
    scheduler = app_module.scheduler
    graph = app_module.graph
    if not scheduler or not graph:
        raise HTTPException(status_code=503, detail="System not initialized")

    try:
        if mode == "keyword":
            from tradingagents.storage import ReflectionRepository

            repo = ReflectionRepository(scheduler.db)
            results = repo.search_keyword(q, limit=limit)
        else:
            results = graph.memory.search_semantic(q, limit=limit)
        return {"mode": mode, "results": results}
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:
        logger.error(f"Reflection search failed: {exc}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Search failed: {exc}")


@router.get("/live/{ticker}/events", response_model=List[dict], tags=["Live"])
async def get_live_events(
    ticker: str,
    limit: int = Query(50, ge=1, le=200),
):
    """Get recent live events for a ticker (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import ScheduleEventRepository

    repo = ScheduleEventRepository(scheduler.db)
    return repo.list_latest_by_ticker(ticker, limit=limit)


# FR-025: Retry failed schedule
@router.post("/schedules/{ticker}/retry", response_model=dict, tags=["Schedules"])
async def retry_failed_schedule(ticker: str, _: bool = Depends(check_admin_token)):
    """Retry a failed schedule by re-enqueuing (AUTHENTICATED)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")
    
    from tradingagents.storage import ScheduleJobRepository
    job_repo = ScheduleJobRepository(scheduler.db)

    latest_job = job_repo.get_latest_by_ticker(ticker)
    if not latest_job:
        raise HTTPException(status_code=404, detail=f"No schedule job found for {ticker}")

    latest_status = latest_job.get("status")

    if latest_status in ["pending", "running"]:
        raise HTTPException(
            status_code=409,
            detail=f"Latest schedule for {ticker} is already pending or running"
        )

    if latest_status != "failed":
        raise HTTPException(
            status_code=404,
            detail=f"No failed schedule found for {ticker}"
        )

    from tradingagents.scheduler.ticker_scheduler import analysis_queue

    try:
        if not analysis_queue:
            raise HTTPException(status_code=503, detail="Analysis queue not initialized")

        scheduler.enqueue_schedule(
            ticker,
            schedule_job_id=latest_job["id"],
            error_type="requeue",
            error_message="Re-enqueued by retry",
        )
        logger.info(f"Re-enqueued failed schedule: {ticker}")
        return {"message": f"Re-enqueued {ticker} for retry"}
    except asyncio.QueueFull:
        raise HTTPException(status_code=503, detail="Analysis queue is full")


def _pending_queue_items(*, schedules_only: bool = False) -> list[dict]:
    """Snapshot the worker queue on its event loop, including jobs without a DB row."""
    from tradingagents.scheduler.ticker_scheduler import analysis_queue

    items = []
    for entry in list(getattr(analysis_queue, "_queue", ())):
        payload = entry[2] if isinstance(entry, tuple) and len(entry) == 3 else entry
        if isinstance(payload, str):
            payload = {"ticker": payload}
        if isinstance(payload, dict) and payload.get("ticker") and not (schedules_only and payload.get("type")):
            items.append(payload)
    return items


@router.get("/queue", response_model=QueueStatusResponse, tags=["System"])
async def get_queue_status(scope: Optional[Literal["schedules"]] = None):
    """Get current analysis queue status (PUBLIC)."""
    schedules_only = scope == "schedules"
    running = None if schedules_only and app_module.current_running_type else app_module.current_running_ticker
    pending = [item["ticker"] for item in _pending_queue_items(schedules_only=schedules_only)]
    return QueueStatusResponse(
        running=running,
        pending=pending,
        total=len(pending) + (1 if running else 0)
    )


@router.get("/schedules/summary", response_model=ScheduleSummary, tags=["Schedules"])
async def get_schedule_summary():
    """Get today's schedule summary counts (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    conn = scheduler.db.get_connection()
    now = datetime.now(timezone.utc)
    start_of_day = now.astimezone(ZoneInfo("Asia/Seoul")).replace(hour=0, minute=0, second=0, microsecond=0)
    end_of_day = start_of_day + timedelta(days=1)
    # ScheduleEventRepository writes host-local ISO timestamps without an offset.
    # Match those boundaries in the same database session timezone as the writer.
    event_start = start_of_day.astimezone().replace(tzinfo=None).isoformat()
    event_end = end_of_day.astimezone().replace(tzinfo=None).isoformat()

    # A fresh analysis gets a schedule_job_id only after the worker's skip checks.
    # A queued retry already owns its row. Its old failure is replaced by pending.
    # The same worker also runs typed portfolio, RAG and retrospective tasks.
    pending = _pending_queue_items(schedules_only=True)
    queued_tickers = [item["ticker"] for item in pending]
    queued_job_ids = [item["schedule_job_id"] for item in pending if item.get("schedule_job_id")]
    rows = conn.execute(
        """
        WITH today_jobs AS (
            SELECT j.id, j.status, c.ticker
            FROM schedule_jobs j
            JOIN schedule_configs c ON c.id = j.schedule_config_id
            WHERE j.created_at >= %s AND j.created_at < %s
        ), skipped_tickers AS (
            SELECT DISTINCT e.ticker
            FROM schedule_job_events e
            WHERE e.created_at >= %s::timestamptz AND e.created_at < %s::timestamptz
              AND e.schedule_job_id IS NULL AND e.agent = 'system' AND e.status = 'skipped'
              AND e.ticker <> ''
              AND e.ticker <> ALL(%s::text[])
              AND NOT EXISTS (SELECT 1 FROM today_jobs j WHERE j.ticker = e.ticker)
        ), outcomes AS (
            SELECT status FROM today_jobs
            WHERE id <> ALL(%s::bigint[]) AND status <> 'pending'
            UNION ALL
            SELECT 'skipped' FROM skipped_tickers
        )
        SELECT status, COUNT(*) AS count
        FROM outcomes
        GROUP BY status
        """,
        (start_of_day, end_of_day, event_start, event_end, queued_tickers, queued_job_ids),
    ).fetchall()

    counts = {"done": 0, "failed": 0, "skipped": 0, "running": 0, "pending": 0}
    for row in rows:
        status = (row["status"] or "").lower()
        if status in counts:
            counts[status] = int(row["count"]) if row["count"] is not None else 0

    counts["pending"] = len(pending)
    total = sum(counts.values())
    return ScheduleSummary(total=total, as_of=now, **counts)


# Health check endpoint
@router.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint (PUBLIC)."""
    import time
    from tradingagents.scheduler.ticker_scheduler import analysis_queue

    scheduler = app_module.scheduler
    
    scheduler_running = scheduler is not None and scheduler.is_running()
    queue_length = analysis_queue.qsize() if analysis_queue else 0
    schedules_count = 0
    if scheduler:
        from tradingagents.storage import ScheduleConfigRepository
        schedules_count = len(ScheduleConfigRepository(scheduler.db).get_all())
    uptime = time.time() - app_module._app_start_time

    return HealthResponse(
        status="ok",
        scheduler_running=scheduler_running,
        queue_length=queue_length,
        schedules_count=schedules_count,
        uptime_seconds=uptime
    )


# ── Retrospective Analysis endpoints ──


class RetrospectiveAnalyzeRequest(BaseModel):
    mode: str  # "ticker" | "date" | "all"
    position_ids: Optional[List[int]] = None
    ticker: Optional[str] = None  # New clients bind all IDs to the displayed selection.
    tickers: Optional[List[str]] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None


class RAGValidatorRunRequest(BaseModel):
    retrospective_ids: Optional[List[int]] = None


@router.get("/retrospective/tickers", tags=["Retrospective"])
async def get_retrospective_tickers():
    """Get tickers available for retrospective analysis (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RetrospectiveRepository
    retro_repo = RetrospectiveRepository(scheduler.db)
    return retro_repo.get_analyzable_tickers()


@router.get("/retrospective/positions/{ticker}", tags=["Retrospective"])
async def get_retrospective_positions(ticker: str):
    """Get positions for a ticker with retrospective analysis status (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RetrospectiveRepository
    retro_repo = RetrospectiveRepository(scheduler.db)
    return [row for row in retro_repo.get_positions_with_status(ticker) if row['pos_status'] in ('active', 'closed')]


@router.post("/retrospective/analyze", tags=["Retrospective"])
async def request_retrospective_analysis(
    req: RetrospectiveAnalyzeRequest,
    _: bool = Depends(check_admin_token),
):
    """Request retrospective analysis for selected positions (ADMIN)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RetrospectiveRepository, PositionRepository
    from tradingagents.scheduler.ticker_scheduler import (
        analysis_queue, PRIORITY_RETROSPECTIVE,
    )
    import tradingagents.scheduler.ticker_scheduler as ts_module

    retro_repo = RetrospectiveRepository(scheduler.db)
    position_repo = PositionRepository(scheduler.db)

    if req.mode == "ticker":
        if not req.position_ids:
            raise HTTPException(status_code=400, detail="position_ids required for ticker mode")
        positions_to_analyze = []
        for pid in dict.fromkeys(req.position_ids):
            pos = position_repo.get_by_id(pid)
            if req.ticker is not None and (
                not pos or pos["ticker"].upper() != req.ticker.strip().upper()
            ):
                raise HTTPException(status_code=400, detail="Selected positions do not match ticker")
            if pos:
                positions_to_analyze.append(pos)
    elif req.mode == "date":
        if not req.date_from or not req.date_to:
            raise HTTPException(status_code=400, detail="date_from and date_to required for date mode")
        positions_to_analyze_raw = retro_repo.get_analyzable_positions(
            date_from=req.date_from, date_to=req.date_to
        )
        positions_to_analyze = []
        for row in positions_to_analyze_raw:
            pos = position_repo.get_by_id(row["position_id"])
            if pos:
                positions_to_analyze.append(pos)
    elif req.mode == "all":
        positions_to_analyze_raw = retro_repo.get_analyzable_positions()
        positions_to_analyze = []
        for row in positions_to_analyze_raw:
            pos = position_repo.get_by_id(row["position_id"])
            if pos:
                positions_to_analyze.append(pos)
    else:
        raise HTTPException(status_code=400, detail=f"Invalid mode: {req.mode}")

    positions_to_analyze = [p for p in positions_to_analyze if p['status'] in ('active', 'closed')]
    if not positions_to_analyze:
        return {"enqueued": [], "message": "No eligible positions found"}

    enqueued_ids = []
    conn = scheduler.db.get_connection()

    ticker_sequences = {}
    for pos in positions_to_analyze:
        tk = pos["ticker"]
        if tk not in ticker_sequences:
            all_positions = conn.execute(
                """
                SELECT id, ROW_NUMBER() OVER (ORDER BY opened_at) AS seq
                FROM positions WHERE ticker = %s ORDER BY opened_at
                """,
                (tk,),
            ).fetchall()
            ticker_sequences[tk] = {row["id"]: int(row["seq"]) for row in all_positions}

    for pos in positions_to_analyze:
        position_id = pos["id"]
        ticker = pos["ticker"]
        pos_status = "closed" if pos["status"] == "closed" else "open"
        seq = ticker_sequences.get(ticker, {}).get(position_id, 1)

        existing = retro_repo.get_by_position_id(position_id)
        if existing:
            if existing["status"] in ("pending", "running"):
                continue
            if existing["status"] == "completed" and existing["position_status"] == "closed":
                continue

        retro_id = retro_repo.upsert(
            position_id=position_id,
            ticker=ticker,
            position_sequence=seq,
            position_status=pos_status,
            position_open_date=str(pos.get("opened_at", "")),
            position_close_date=str(pos.get("closed_at", "")) if pos.get("closed_at") else None,
        )

        if analysis_queue and scheduler:
            scheduler._enqueue_item(
                {
                    "type": "retrospective",
                    "ticker": ticker,
                    "position_id": position_id,
                    "retro_id": retro_id,
                },
                priority=PRIORITY_RETROSPECTIVE,
                skip_dedup=True,
            )

        enqueued_ids.append(position_id)

    return {
        "enqueued": enqueued_ids,
        "message": f"Enqueued {len(enqueued_ids)} position(s) for retrospective analysis",
    }


@router.get("/retrospective/summary", tags=["Retrospective"])
async def get_retrospective_summary():
    """Get tickers with completed retrospective analyses (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RetrospectiveRepository
    retro_repo = RetrospectiveRepository(scheduler.db)
    return retro_repo.get_ticker_summary()


@router.get("/retrospective/detail/{ticker}", tags=["Retrospective"])
async def get_retrospective_by_ticker(ticker: str):
    """Get all retrospective analyses for a ticker (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RetrospectiveRepository
    retro_repo = RetrospectiveRepository(scheduler.db)
    return retro_repo.list_by_ticker(ticker)


@router.get("/retrospective/{retro_id}", tags=["Retrospective"])
async def get_retrospective_result(retro_id: int):
    """Get a specific retrospective analysis result (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RetrospectiveRepository
    retro_repo = RetrospectiveRepository(scheduler.db)
    result = retro_repo.get_by_id(retro_id)
    if not result:
        raise HTTPException(status_code=404, detail="Retrospective analysis not found")
    return result


@router.post("/rag-validator/run", tags=["RAG Validator"])
async def run_rag_validator(
    req: RAGValidatorRunRequest,
    _: bool = Depends(check_admin_token),
):
    """Queue RAG validation jobs (AUTHENTICATED)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.scheduler.ticker_scheduler import PRIORITY_RAG_VALIDATION
    from tradingagents.storage import RetrospectiveRepository

    retro_repo = RetrospectiveRepository(scheduler.db)
    if req.retrospective_ids:
        targets = []
        for retro_id in req.retrospective_ids:
            row = retro_repo.get_by_id(retro_id)
            if row:
                targets.append(row)
    else:
        rows = scheduler.db.get_connection().execute(
            """
            SELECT ra.id, ra.ticker
            FROM retrospective_analyses ra
            LEFT JOIN rag_validation_results rvr
              ON rvr.retrospective_id = ra.id
            WHERE ra.status = 'completed'
            GROUP BY ra.id, ra.ticker
            HAVING COUNT(rvr.id) = 0
            ORDER BY ra.id DESC
            """
        ).fetchall()
        targets = [dict(row) for row in rows]

    enqueued = 0
    skipped = 0
    for target in targets:
        retro_id = target["id"]
        ticker = target["ticker"]
        item = {
            "type": "rag_validation",
            "ticker": ticker,
            "retrospective_id": retro_id,
        }
        try:
            scheduler._enqueue_item(item, priority=PRIORITY_RAG_VALIDATION, skip_dedup=True)
            enqueued += 1
        except Exception:
            skipped += 1

    return {"enqueued": enqueued, "skipped": skipped}


@router.get("/rag-validator/reports", tags=["RAG Validator"])
async def get_rag_validator_reports(
    cursor: Optional[int] = Query(None, ge=1),
    limit: int = Query(10, ge=1, le=100),
):
    """Get RAG validation report summaries (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RAGValidationRepository

    repo = RAGValidationRepository(scheduler.db)
    return repo.get_summary(cursor=cursor, limit=limit)


@router.get("/rag-validator/reports/{retrospective_id}", tags=["RAG Validator"])
async def get_rag_validator_report_detail(retrospective_id: int):
    """Get detailed RAG validation report by retrospective_id (PUBLIC)."""
    scheduler = app_module.scheduler
    if not scheduler:
        raise HTTPException(status_code=503, detail="Scheduler not initialized")

    from tradingagents.storage import RAGValidationRepository, RetrospectiveRepository

    retro = RetrospectiveRepository(scheduler.db).get_by_id(retrospective_id)
    if not retro:
        raise HTTPException(status_code=404, detail="Retrospective analysis not found")

    repo = RAGValidationRepository(scheduler.db)
    details = repo.list_by_retrospective(retrospective_id)
    if not details:
        raise HTTPException(status_code=404, detail="RAG validation report not found")

    summary = {
        "evaluated_count": len(details),
        "reflected_count": len([d for d in details if d.get("verdict") == "reflected"]),
        "not_reflected_count": len([d for d in details if d.get("verdict") == "not_reflected"]),
        "ambiguous_count": len([d for d in details if d.get("verdict") == "ambiguous"]),
    }
    return {
        "retrospective_id": retrospective_id,
        "ticker": retro.get("ticker"),
        "summary": summary,
        "details": details,
    }
