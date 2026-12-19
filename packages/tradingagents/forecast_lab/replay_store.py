"""Historical analysis ledger. Only schedule_replays and the public projection are writable."""

import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from itertools import groupby
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

from psycopg.types.json import Jsonb

from .scheduled_sources import SYMBOL_PATTERNS

KST = timezone(timedelta(hours=9))
CREATE = """
CREATE TABLE IF NOT EXISTS public.schedule_replays (
    job_id BIGINT PRIMARY KEY,
    config_id BIGINT NOT NULL,
    ticker TEXT NOT NULL,
    cycle INTEGER NOT NULL,
    market TEXT NOT NULL,
    currency TEXT NOT NULL,
    initial_capital DOUBLE PRECISION NOT NULL,
    original_at TIMESTAMPTZ NOT NULL,
    session DATE NOT NULL,
    packet JSONB NOT NULL,
    account_before JSONB NOT NULL,
    frozen_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    model TEXT NOT NULL,
    result JSONB,
    simulation JSONB,
    generated_at TIMESTAMPTZ,
    UNIQUE(config_id, cycle),
    UNIQUE(ticker, session),
    CHECK ((generated_at IS NULL) = (result IS NULL)),
    CHECK ((generated_at IS NULL) = (simulation IS NULL))
)
"""
CANDIDATE = """
SELECT j.id AS job_id, c.id AS config_id, c.ticker, j.scheduled_cycle AS cycle,
       c.market, c.currency, c.initial_capital, j.created_at
FROM schedule_jobs j JOIN schedule_configs c ON c.id=j.schedule_config_id
WHERE j.status='failed' AND j.scheduled_cycle BETWEEN 1 AND c.current_cycle
AND (c.market, c.currency) IN (('us','USD'),('kr','KRW'))
AND c.ticker NOT LIKE '%%-USD'
AND NOT EXISTS (SELECT 1 FROM reports WHERE schedule_job_id=j.id)
"""


class ReplayConflict(Exception):
    """An operator-safe explanation of an unsupported or changed source."""


def simulate(before, close, result):
    """Execute fractional orders at the frozen close, never rounding up into debt."""
    cash, shares, avg, price, pct = (
        Decimal(str(value))
        for value in (before["cash"], before["shares"], before["avg_cost"], close, result["allocation_pct"])
    )
    decision = result["decision"]
    if not all(v.is_finite() for v in (cash, shares, avg, price, pct)) or (
        min(cash, shares, avg) < 0 or price <= 0 or not 0 <= pct <= 100
        or decision not in ("BUY", "SELL", "HOLD")
    ):
        raise ReplayConflict("Invalid account, price or allocation")
    available = cash / price if decision == "BUY" else shares
    quantity = Decimal(0) if decision == "HOLD" else (
        available * pct / 100
    ).quantize(Decimal("0.000001"), rounding=ROUND_DOWN)
    if quantity and decision == "BUY":
        avg = (shares * avg + quantity * price) / (shares + quantity)
        shares += quantity
        cash -= quantity * price
    elif quantity and decision == "SELL":
        shares -= quantity
        cash += quantity * price
        if not shares:
            avg = Decimal(0)
    if min(cash, shares) < 0:
        raise ReplayConflict("Would overdraw account")
    return {
        "executed_action": decision if quantity else "HOLD",
        "executed_shares": float(quantity),
        "after": {"cash": float(cash), "shares": float(shares), "avg_cost": float(avg)},
    }


def _check_identity(job, row):
    if row["original_at"] != job["created_at"] or any(
        row[k] != job[k] for k in ("job_id", "config_id", "ticker", "cycle", "market", "currency", "initial_capital")
    ):
        raise ReplayConflict("Original job or account changed")


def _before(db, job, session):
    """Caller holds a short transaction. Never carry positions across unreplayed cycles."""
    live = db.execute(CANDIDATE + " AND j.id=%s FOR UPDATE OF j,c", (job["job_id"],)).fetchone()
    if live != job:
        raise ReplayConflict("Job changed or already has a report")
    if db.execute(
        """SELECT 1 FROM positions p WHERE p.ticker=%s AND p.opened_at<=%s
           UNION ALL
           SELECT 1 FROM trades t JOIN positions p ON p.id=t.position_id
           WHERE p.ticker=%s AND t.executed_at<=%s LIMIT 1""",
        (job["ticker"], job["created_at"]) * 2,
    ).fetchone():
        raise ReplayConflict("Cannot assume zero historical position")
    config, cycle = job["config_id"], job["cycle"]
    if db.execute(
        """SELECT 1 FROM schedule_jobs WHERE schedule_config_id=%s AND id<>%s
           AND (scheduled_cycle=%s OR (scheduled_cycle<%s)<>(created_at<%s)) LIMIT 1""",
        (config, job["job_id"], cycle, cycle, job["created_at"]),
    ).fetchone():
        raise ReplayConflict("Ambiguous job chronology")
    previous = db.execute(
        """SELECT j.id, j.status, j.scheduled_cycle, j.created_at,
                  EXISTS(SELECT 1 FROM reports WHERE schedule_job_id=j.id) AS reported
           FROM schedule_jobs j WHERE j.schedule_config_id=%s AND j.scheduled_cycle<%s
           ORDER BY j.scheduled_cycle DESC LIMIT 1""", (config, cycle)
    ).fetchone()
    latest = db.execute(
        """SELECT * FROM public.schedule_replays WHERE ticker=%s AND cycle<%s
           ORDER BY cycle DESC LIMIT 1""", (job["ticker"], cycle)
    ).fetchone()
    if latest:
        if (
            not previous or previous["status"] != "failed" or previous["reported"]
            or previous["id"] != latest["job_id"] or previous["created_at"] != latest["original_at"]
            or latest["config_id"] != config or latest["cycle"] != cycle - 1
            or previous["scheduled_cycle"] != cycle - 1 or latest["session"] >= session
            or latest["currency"] != job["currency"] or latest["initial_capital"] != job["initial_capital"]
            or not latest["generated_at"]
        ):
            raise ReplayConflict("Earlier replay missing, replaced or interrupted")
        return latest["simulation"]["after"]
    if previous and (previous["status"] != "done" or not previous["reported"] or previous["scheduled_cycle"] != cycle - 1):
        raise ReplayConflict("Previous cycle unresolved")
    return {"cash": job["initial_capital"], "shares": 0.0, "avg_cost": 0.0}


def _public(row):
    from .scheduled_sources import _utc

    packet, result, sim = row["packet"], row["result"], row["simulation"]
    sources = []
    latest_news_at = None
    for item in packet["news"]:
        # Date-only sources use a conservative availability bound for admission, not for display.
        published = _utc(item["published_day"] + "T00:00:00+00:00" if item.get("published_day") else item["published_at"])
        if latest_news_at is None or published > latest_news_at:
            latest_news_at = published
        if item["ref"] not in result["citations"]:
            continue
        url = item.get("url") or ""
        try:
            parsed = urlsplit(url)
            if parsed.scheme == "https" and parsed.hostname and parsed.username is None:
                sources.append({key: item[key] for key in ("ref", "title", "url")})
        except ValueError:
            continue
    return {
        "job_id": row["job_id"], "ticker": row["ticker"], "cycle": row["cycle"],
        "session": row["session"].isoformat(), "original_at": row["original_at"].astimezone(KST).isoformat(),
        "observed_at": packet["observed_at"], "archived_at": packet["provenance"]["archived_at"],
        "late_observation": packet["late_observation"],
        "generated_at": row["generated_at"].astimezone(KST).isoformat(), "close": packet["close"],
        "currency": row["currency"], "news_status": packet["news_status"], "news_count": len(packet["news"]),
        "latest_news_at": latest_news_at.isoformat() if latest_news_at else None,
        **{key: result[key] for key in ("decision", "market", "news", "bull", "bear", "risk", "rationale", "citations")},
        "executed_action": sim["executed_action"], "executed_shares": sim["executed_shares"],
        "cash_after": sim["after"]["cash"], "shares_after": sim["after"]["shares"], "sources": sources,
    }


def _export(db, root):
    directory = root / "replays"
    directory.mkdir(exist_ok=True)
    if directory.resolve() != root / "replays":
        raise ReplayConflict("Unexpected public output path")
    rows = db.execute(
        """SELECT r.* FROM public.schedule_replays r JOIN schedule_jobs j ON j.id=r.job_id
           JOIN schedule_configs c ON j.schedule_config_id=c.id
           WHERE r.generated_at IS NOT NULL AND r.config_id=c.id AND r.ticker=c.ticker
             AND j.scheduled_cycle=r.cycle AND j.created_at=r.original_at AND j.status='failed'
             AND NOT EXISTS (SELECT 1 FROM reports WHERE schedule_job_id=r.job_id)
           ORDER BY r.session DESC, r.job_id DESC"""
    ).fetchall()
    public = [_public(row) for row in rows]
    tmp = NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8", delete=False)
    try:
        with tmp:
            json.dump(public, tmp, ensure_ascii=False, allow_nan=False)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, directory / "public.json")
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return len(public)


def _replay(db, lock, job, research_dsn, model):
    from .replay_analysis import analyze, freeze

    with lock:
        saved = db.execute("SELECT * FROM public.schedule_replays WHERE job_id=%s", (job["job_id"],)).fetchone()
    if saved:
        _check_identity(job, saved)
        if saved["generated_at"]:
            return "reused"
        packet = saved["packet"]
        model = saved["model"]
    else:
        packet = freeze(job, research_dsn)
    session = date.fromisoformat(packet["session"])
    if packet["ticker"] != job["ticker"] or packet["market"] != job["market"] or packet["currency"] != job["currency"]:
        raise ReplayConflict("Snapshot identity mismatch")
    with lock, db.transaction():
        before = _before(db, job, session)
        if saved:
            if saved["account_before"] != before:
                raise ReplayConflict("Previously frozen account changed")
        else:
            db.execute(
                """INSERT INTO public.schedule_replays
                   (job_id,config_id,ticker,cycle,market,currency,initial_capital,original_at,
                    session,packet,account_before,model)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (job["job_id"], job["config_id"], job["ticker"], job["cycle"], job["market"],
                 job["currency"], job["initial_capital"], job["created_at"], session,
                 Jsonb(packet), Jsonb(before), model),
            )

    result = analyze(packet, before, model)
    simulation = simulate(before, packet["close"], result)
    with lock, db.transaction():
        if _before(db, job, session) != before:
            raise ReplayConflict("Account changed during analysis")
        row = db.execute(
            """UPDATE public.schedule_replays SET result=%s, simulation=%s, generated_at=clock_timestamp()
               WHERE job_id=%s AND generated_at IS NULL AND packet=%s AND account_before=%s AND model=%s
               RETURNING *""",
            (Jsonb(result), Jsonb(simulation), job["job_id"], Jsonb(packet), Jsonb(before), model),
        ).fetchone()
        if not row:
            raise ReplayConflict("Frozen replay changed")
        _check_identity(job, row)
        json.dumps(_public(row), allow_nan=False)
    return "completed"


def run(db, root, research_dsn, model, *, from_date=None, to_date=None, workers=2, job_id=None,
        execute=False, export_only=False):
    """One dedicated autocommit connection holds the advisory lock until CLI exit."""
    if execute or export_only:
        if not db.execute("SELECT pg_try_advisory_lock(1847334,1) AS ok").fetchone()["ok"]:
            raise ReplayConflict("Another replay operator is active")
    if export_only:
        print(f"exported={_export(db, root)}", flush=True)
        return 0
    start = datetime.combine(from_date, datetime.min.time(), KST)
    end = datetime.combine(to_date + timedelta(days=1), datetime.min.time(), KST)
    jobs = db.execute(
        CANDIDATE + " AND j.created_at>=%s AND j.created_at<%s ORDER BY j.created_at,j.id", (start, end)
    ).fetchall()
    jobs = [j for j in jobs if (not job_id or j["job_id"] in job_id)
            and re.fullmatch(SYMBOL_PATTERNS[j["market"]], j["ticker"])]
    if job_id and set(job_id) != {j["job_id"] for j in jobs}:
        raise ReplayConflict("Requested job is missing, out of range or ineligible")
    print(f"selected={len(jobs)} execute={execute}", flush=True)
    if not execute:
        for j in jobs:
            print(j["created_at"].astimezone(KST).isoformat(), j["job_id"], j["ticker"], j["cycle"])
        return 0

    db.execute(CREATE)
    lock = threading.Lock()
    stopped = set()

    def process(series):
        for job in series:
            label = f"job={job['job_id']} ticker={job['ticker']} cycle={job['cycle']}"
            try:
                print(f"{label} started", flush=True)
                status = _replay(db, lock, job, research_dsn, model)
                print(f"{label} {status}", flush=True)
            except Exception as exc:
                reason = str(exc) if isinstance(exc, ReplayConflict) else type(exc).__name__
                print(f"{label} blocked: {reason}", flush=True)
                return job["ticker"]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _, day in groupby(jobs, lambda j: j["created_at"].astimezone(KST).date()):
            series = {}
            for job in day:
                if job["ticker"] not in stopped:
                    series.setdefault(job["ticker"], []).append(job)
            stopped.update(ticker for ticker in pool.map(process, series.values()) if ticker)
            print(f"exported={_export(db, root)}", flush=True)
    if not jobs:
        print(f"exported={_export(db, root)}", flush=True)
    print(f"blocked_tickers={len(stopped)}", flush=True)
    return int(bool(stopped))
