"""Versioned column relation profiles and verification decisions in the existing research database."""
from argparse import ArgumentParser
from contextlib import contextmanager
import os
from pathlib import Path
from threading import RLock

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from column_comments import save


POLICY_VERSION = "grounded-questions-v1"
REVIEW_POLICY = "all-candidate-questions-v2"


class StoreBusy(RuntimeError):
    """Another process is writing relation profiles and reviews."""


def connection_settings():
    if explicit := os.environ.get("GANT_COLUMN_RELATIONS_DSN"):
        return explicit
    from dotenv import dotenv_values
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        raise RuntimeError("Configure GANT_COLUMN_RELATIONS_DSN for the column archive writer")
    file = Path(base) / "TradingAgentsV3" / "lab.env"
    dsn = dotenv_values(file, interpolate=False).get("FORECAST_LAB_DSN") if file.is_file() else None
    if not dsn:
        raise RuntimeError("Existing research database settings were not found")
    return dsn


class Store:
    def __init__(self, connection, schema, review_policy):
        self.conn = connection
        self.schema = schema
        self.review_policy = review_policy
        self.mutex = RLock()
        with connection.transaction():
            connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s), hashtext('column schema'))", (schema,))
            connection.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
            connection.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
            connection.execute("""
                CREATE TABLE IF NOT EXISTS article_profile (
                    post_id text NOT NULL, version text NOT NULL, profile jsonb NOT NULL,
                    PRIMARY KEY(post_id, version));
                CREATE TABLE IF NOT EXISTS article_tag (
                    post_id text NOT NULL, version text NOT NULL, key text NOT NULL, label text NOT NULL,
                    PRIMARY KEY(post_id, version, key),
                    FOREIGN KEY (post_id,version) REFERENCES article_profile(post_id,version));
                CREATE INDEX IF NOT EXISTS article_tag_lookup ON article_tag(key);
                CREATE TABLE IF NOT EXISTS pair_verdict (
                    source_id text NOT NULL, source_version text NOT NULL,
                    target_id text NOT NULL, target_version text NOT NULL, policy text NOT NULL, decision jsonb NOT NULL,
                    PRIMARY KEY(source_id, source_version, target_id, target_version, policy),
                    CHECK (source_id <> target_id),
                    FOREIGN KEY (source_id,source_version) REFERENCES article_profile(post_id,version));
                CREATE TABLE IF NOT EXISTS review_checkpoint (
                    post_id text NOT NULL, version text NOT NULL, policy text NOT NULL, targets jsonb NOT NULL,
                    PRIMARY KEY(post_id, version, policy),
                    FOREIGN KEY (post_id,version) REFERENCES article_profile(post_id,version));
                """)

    @contextmanager
    def lock(self):
        params = (self.schema,)
        if not self.conn.execute(
            "SELECT pg_try_advisory_lock(hashtext(%s), hashtext('column writer'))", params
        ).fetchone()[0]:
            raise StoreBusy("Another column relation writer is active")
        try:
            yield
        finally:
            self.conn.execute("SELECT pg_advisory_unlock(hashtext(%s), hashtext('column writer'))", params)

    def get_profile(self, post_id, version):
        with self.mutex:
            row = self.conn.execute("SELECT profile FROM article_profile WHERE post_id=%s AND version=%s",
                                    (post_id, version)).fetchone()
            return row[0] if row else None

    def save_profile(self, post_id, version, profile):
        with self.mutex, self.conn.transaction():
            inserted = self.conn.execute(
                "INSERT INTO article_profile(post_id,version,profile) VALUES (%s,%s,%s) "
                "ON CONFLICT DO NOTHING RETURNING post_id",
                (post_id, version, Jsonb({**profile, "policy_version": POLICY_VERSION}))).fetchone()
            if inserted and profile.get("tags"):
                with self.conn.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO article_tag(post_id,version,key,label) VALUES (%s,%s,%s,%s) "
                        "ON CONFLICT DO NOTHING",
                        [(post_id, version, t["key"], t["label"]) for t in profile["tags"]])

    def get_decision(self, source_id, source_version, target_id, target_version):
        with self.mutex:
            row = self.conn.execute("SELECT decision FROM pair_verdict WHERE source_id=%s AND source_version=%s "
                                    "AND target_id=%s AND target_version=%s AND policy=%s",
                                    (source_id, source_version, target_id, target_version, self.review_policy)).fetchone()
            return row[0] if row else None

    def save_decision(self, source_id, source_version, target_id, target_version, decision):
        if type(decision.get("accepted")) is not bool:
            raise ValueError("Verification must explicitly accept or reject")
        with self.mutex:
            self.conn.execute("INSERT INTO pair_verdict VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                              (source_id, source_version, target_id, target_version, self.review_policy,
                               Jsonb({**decision, "policy_version": self.review_policy})))

    def mark_complete(self, post_id, version, targets):
        with self.mutex:
            self.conn.execute("INSERT INTO review_checkpoint VALUES(%s,%s,%s,%s) "
                              "ON CONFLICT(post_id,version,policy) DO UPDATE SET targets=excluded.targets",
                              (post_id, version, self.review_policy, Jsonb(targets)))

    def completed_versions(self, versions):
        with self.mutex:
            rows = self.conn.execute("SELECT post_id,version,targets FROM review_checkpoint WHERE policy=%s",
                                     (self.review_policy,)).fetchall()
        return {pid for pid, version, targets in rows if versions.get(pid) == version
                and all(versions.get(target) == ver for target, ver in targets.items())}

    def publish(self, archive, versions):
        # Persist only the public projection, never quotes, negative pairs, DSNs or model input.
        with self.mutex, self.conn.transaction():
            profiles = self.conn.execute("SELECT post_id,version FROM article_profile ORDER BY post_id").fetchall()
            tags = self.conn.execute("SELECT post_id,version,key,label FROM article_tag "
                                     "ORDER BY post_id,key").fetchall()
            decisions = self.conn.execute("""
                SELECT r.source_id,r.source_version,r.target_id,r.target_version,
                       r.decision->>'question', r.decision->>'reason', r.decision->>'kind'
                FROM pair_verdict r JOIN review_checkpoint c
                ON c.post_id=r.source_id AND c.version=r.source_version AND c.policy=r.policy
                WHERE r.policy=%s AND r.decision->>'accepted'='true' AND c.targets->>r.target_id=r.target_version
                ORDER BY r.source_id,r.target_id""", (self.review_policy,)).fetchall()
        articles = {pid: {"version": version, "tags": []} for pid, version in profiles if versions.get(pid) == version}
        for pid, version, key, label in tags:
            if versions.get(pid) == version:
                articles[pid]["tags"].append({"key": key, "label": label})
        edges = [dict(source_id=src, source_version=sv, target_id=dst, target_version=dv,
                      question=q, reason=reason, kind=kind)
                 for src, sv, dst, dv, q, reason, kind in decisions
                 if versions.get(src) == sv and versions.get(dst) == dv]
        snapshot = {"articles": articles, "edges": edges}
        save(Path(archive) / "relations-public.json", snapshot)
        return snapshot


@contextmanager
def open_store(dsn=None, *, schema="gant_column", review_policy=REVIEW_POLICY):
    with psycopg.connect(dsn or connection_settings(), connect_timeout=5, autocommit=True,
                         application_name="gant-column-relations") as connection:
        yield Store(connection, schema, review_policy)


if __name__ == "__main__":
    args = ArgumentParser(description="Ensure the column relation tables exist in the research database.")
    args.parse_args()
    with open_store():
        print("Column relation tables ready")
