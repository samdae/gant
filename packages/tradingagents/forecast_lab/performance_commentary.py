"""Generate one saved public commentary per affected market after committed scores."""

import logging

from fastapi.encoders import jsonable_encoder
from psycopg.types.json import Jsonb

LOG = logging.getLogger(__name__)
SECTIONS = ("headline", "calibration", "methods", "memory")
MAX_ATTEMPTS = 3


def chart_metrics(stats):
    calibration = paired = None
    bins = [r for r in stats["calibration"] if r["method"] == "debate"]
    series = {(r["experiment_version"], r["model"], r["version"]) for r in bins}
    if len(series) == 1 and all(next(iter(series))):
        n = sum(r["n"] for r in bins)
        calibration = {
            "n": n,
            "mean_probability": sum(r["n"] * r["mean_probability"] for r in bins) / n,
            "observed_rate": sum(r["n"] * r["observed_rate"] for r in bins) / n,
        }
    pairs = [r for r in stats["comparisons"] if (r["control"], r["treated"]) == ("single", "debate")]
    if len(pairs) == 1:
        row = pairs[0]
        # The two methods have different prompt versions by design. Only compare
        # a single paired experiment and a single underlying model.
        if (row["control_model"] == row["treated_model"]
                and all(row[key] for key in ("experiment_version", "control_model", "control_version", "treated_version"))):
            paired = {
                "n": row["n"], "distinct_tickers": row["distinct_tickers"],
                "distinct_entry_dates": row["distinct_entry_dates"],
                "single_brier": row["control_brier"], "debate_brier": row["treated_brier"],
            }
    return {"debate_calibration": calibration, "single_vs_debate": paired}


def _payloads(store, conn, batch):
    previous = {r["market"]: r for r in conn.execute("""
        SELECT DISTINCT ON(market) * FROM lab_performance_commentary ORDER BY market,batch_id DESC
    """)}
    since = previous.get("all", {}).get("batch_id", 0)
    rows = conn.execute("""
        SELECT c.id AS case_id,c.ticker,c.market,c.data_session,o.observed_at,
            o.entry_open,o.exit_close,o.actual,
            (SELECT jsonb_object_agg(a.method,a.probability) FROM lab_arms a
             WHERE a.case_id=c.id AND a.status='published') AS probabilities
        FROM lab_commentary_inputs i JOIN lab_cases c ON c.id=i.case_id
        JOIN lab_outcomes o ON o.case_id=i.case_id
        WHERE i.batch_id>%s AND i.batch_id<=%s
        ORDER BY o.observed_at,c.id
    """, (since, batch)).fetchall()
    scopes = {}
    for market in ("all", "kr", "us"):
        additions = rows if market == "all" else [r for r in rows if r["market"] == market]
        if not additions:
            continue
        prior = previous.get(market)
        latest = additions[-1]["observed_at"]
        stats = store.stats(market=None if market == "all" else market, through_batch=batch)
        scopes[market] = jsonable_encoder({
            "as_of": max(latest, prior["as_of"]) if prior else latest,
            "scored_count": stats["counts"]["matured"], "stats": stats,
            "metrics": chart_metrics(stats), "new_outcomes": additions,
            "previous": {k: v for k, v in prior.items() if k != "batch_id"} if prior else None,
        })
    return scopes


def publish_pending(store, generate=None):
    """Hold a session lock across inference, with no open DB transaction during the model call."""
    with store._connect() as conn:
        conn.autocommit = True
        if not conn.execute("SELECT pg_try_advisory_lock(892417604) AS held").fetchone()["held"]:
            return False
        batch = conn.execute("""
            UPDATE lab_commentary_batches b SET attempts=attempts+1,
                next_try_at=clock_timestamp() + interval '5 minutes' * (attempts+1)
            WHERE id=(SELECT max(id) FROM lab_commentary_batches)
              AND id>COALESCE((SELECT max(batch_id) FROM lab_performance_commentary WHERE market='all'),0)
              AND attempts<%s AND next_try_at<=clock_timestamp()
            RETURNING id
        """, (MAX_ATTEMPTS,)).fetchone()
        if not batch:
            return False
        target = batch["id"]
        scopes = _payloads(store, conn, target)
        if generate is None:
            from .performance_writer import generate_commentary
            generate = generate_commentary
        result = generate({"scopes": scopes})
        if not isinstance(result, dict) or result.keys() != scopes.keys():
            raise ValueError("Incomplete commentary markets")
        with conn.transaction():
            for market, evidence in scopes.items():
                texts = result[market]
                if not isinstance(texts, dict) or any(
                    not isinstance(texts.get(k), str) or not texts[k].strip() for k in SECTIONS
                ):
                    raise ValueError("Incomplete commentary sections")
                conn.execute("""
                    INSERT INTO lab_performance_commentary(
                        market,batch_id,scored_count,as_of,generated_at,headline,calibration,methods,memory,metrics)
                    VALUES(%s,%s,%s,%s,now(),%s,%s,%s,%s,%s)
                """, (market,target,evidence["scored_count"],evidence["as_of"],
                      *(texts[k].strip() for k in SECTIONS),Jsonb(evidence["metrics"])))
        LOG.info("Published performance commentary batch %s for %s", target, ", ".join(scopes))
        return True


def publish_loop(store, stop, wake):
    while not stop.is_set():
        wake.clear()
        try:
            if publish_pending(store):
                continue  # A second maturity pass may have finished during inference.
        except Exception as exc:
            LOG.warning("Performance commentary deferred (%s)", type(exc).__name__)
        if not stop.is_set():
            wake.wait(60)
