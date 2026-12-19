"""Operator-only recovery of missed reports into an isolated historical account."""

import argparse
import os
import sys
from datetime import date
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg.rows import dict_row

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages"))

from tradingagents.forecast_lab.console import checked_dsn
from tradingagents.forecast_lab.replay_store import ReplayConflict, run
from tradingagents.forecast_lab.scheduled_sources import COLLECTOR_ROOT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-date", type=date.fromisoformat, help="First KST date, inclusive")
    parser.add_argument("--to-date", type=date.fromisoformat, help="Last KST date, inclusive")
    parser.add_argument("--job-id", type=int, action="append", help="Limit dates to these original job IDs")
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=2)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--execute", action="store_true", help="Save replays and export. Default is read-only")
    mode.add_argument("--export-only", action="store_true", help="Rebuild public.json from completed replays")
    args = parser.parse_args()
    if args.export_only:
        if args.job_id or args.from_date or args.to_date:
            parser.error("--export-only always includes all completed reports")
    elif not args.from_date or not args.to_date or args.from_date > args.to_date:
        parser.error("Supply --from-date YYYY-MM-DD and --to-date YYYY-MM-DD in chronological order")

    root = (Path(os.environ["LOCALAPPDATA"]) / "TradingAgentsForecastLab").resolve()
    for key in list(os.environ):
        if key.startswith(("PG", "FORECAST_LAB_", "OPENAI_")) or key == COLLECTOR_ROOT:
            os.environ.pop(key)
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    lab = dotenv_values(root / "lab.env", interpolate=False)
    secret = dotenv_values(root / "console.env", interpolate=False)
    console_dsn = secret.get("FORECAST_LAB_CONSOLE_DSN")
    checked_dsn(console_dsn, "forecast_lab_console", "forecast_lab_console_app")
    research_dsn = lab.get("FORECAST_LAB_DSN")
    if args.execute:
        checked_dsn(research_dsn, "forecast_lab_research")
        if lab.get(COLLECTOR_ROOT):
            os.environ[COLLECTOR_ROOT] = lab[COLLECTOR_ROOT]
    model = lab.get("FORECAST_LAB_MODEL") or "gpt-6.2-sol"
    with psycopg.connect(console_dsn, autocommit=True, row_factory=dict_row, connect_timeout=16) as db:
        return run(db, root, research_dsn, model, **vars(args))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ReplayConflict as exc:
        sys.exit(str(exc))
    except Exception as exc:
        # Keep connection strings, archived inputs and model output out of console logs.
        sys.exit(f"Replay command failed ({type(exc).__name__})")
