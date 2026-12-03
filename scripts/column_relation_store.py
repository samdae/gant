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
from column_relation_model import reading_insight


PROFILE_POLICY = "single-historical-gap-v2"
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
    def __init__(self, connection, schema, profile_policy, review_policy):
        self.conn = connection
        self.schema = schema
        self.profile_policy = profile_policy
        self.review_policy = review_policy
        self.mutex = RLock()
        with connection.transaction():
            connection.execute("SELECT pg_advisory_xact_lock(hashtext(%s), hashtext('column schema'))", (schema,))
            connection.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(schema)))
            connection.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(schema)))
            connection.execute("""
                CREATE TABLE IF NOT EXISTS column_profile (
                    post_id text NOT NULL, version text NOT NULL, profile_policy text NOT NULL, profile jsonb NOT NULL,
                    PRIMARY KEY(post_id, version, profile_policy));
                CREATE TABLE IF NOT EXISTS topic_membership (
                    post_id text NOT NULL, version text NOT NULL, profile_policy text NOT NULL,
                    key text NOT NULL, label text NOT NULL,
                    PRIMARY KEY(post_id, version, profile_policy, key),
                    FOREIGN KEY (post_id,version,profile_policy) REFERENCES column_profile(post_id,version,profile_policy));
                CREATE INDEX IF NOT EXISTS topic_membership_lookup ON topic_membership(profile_policy,key);
                CREATE TABLE IF NOT EXISTS review_result (
                    source_id text NOT NULL, source_version text NOT NULL,
                    target_id text NOT NULL, target_version text NOT NULL,
                    profile_policy text NOT NULL, review_policy text NOT NULL, decision jsonb NOT NULL,
                    PRIMARY KEY(source_id, source_version, target_id, target_version, profile_policy, review_policy),
                    CHECK (source_id <> target_id),
                    FOREIGN KEY (source_id,source_version,profile_policy) REFERENCES column_profile(post_id,version,profile_policy));
                CREATE TABLE IF NOT EXISTS review_progress (
                    post_id text NOT NULL, version text NOT NULL, profile_policy text NOT NULL,
                    review_policy text NOT NULL, targets jsonb NOT NULL,
                    PRIMARY KEY(post_id, version, profile_policy, review_policy),
                    FOREIGN KEY (post_id,version,profile_policy) REFERENCES column_profile(post_id,version,profile_policy));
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
            row = self.conn.execute("SELECT profile FROM column_profile WHERE post_id=%s AND version=%s AND profile_policy=%s",
                                    (post_id, version, self.profile_policy)).fetchone()
            return row[0] if row else None

    def save_profile(self, post_id, version, profile):
        with self.mutex, self.conn.transaction():
            inserted = self.conn.execute(
                "INSERT INTO column_profile(post_id,version,profile_policy,profile) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT DO NOTHING RETURNING post_id",
                (post_id, version, self.profile_policy, Jsonb({**profile, "policy_version": self.profile_policy}))).fetchone()
            if inserted and profile.get("tags"):
                with self.conn.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO topic_membership(post_id,version,profile_policy,key,label) VALUES (%s,%s,%s,%s,%s) "
                        "ON CONFLICT DO NOTHING",
                        [(post_id, version, self.profile_policy, t["key"], t["label"]) for t in profile["tags"]])

    def get_decision(self, source_id, source_version, target_id, target_version):
        with self.mutex:
            row = self.conn.execute("SELECT decision FROM review_result WHERE source_id=%s AND source_version=%s "
                                    "AND target_id=%s AND target_version=%s AND profile_policy=%s AND review_policy=%s",
                                    (source_id, source_version, target_id, target_version,
                                     self.profile_policy, self.review_policy)).fetchone()
            return row[0] if row else None

    def save_decision(self, source_id, source_version, target_id, target_version, decision):
        if type(decision.get("accepted")) is not bool:
            raise ValueError("Verification must explicitly accept or reject")
        with self.mutex:
            self.conn.execute("INSERT INTO review_result VALUES(%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                              (source_id, source_version, target_id, target_version, self.profile_policy, self.review_policy,
                               Jsonb({**decision, "policy_version": self.review_policy, "profile_policy": self.profile_policy})))

    def mark_complete(self, post_id, version, targets):
        with self.mutex:
            self.conn.execute("INSERT INTO review_progress VALUES(%s,%s,%s,%s,%s) "
                              "ON CONFLICT(post_id,version,profile_policy,review_policy) DO UPDATE SET targets=excluded.targets",
                              (post_id, version, self.profile_policy, self.review_policy, Jsonb(targets)))

    def completed_versions(self, versions):
        with self.mutex:
            rows = self.conn.execute("SELECT post_id,version,targets FROM review_progress "
                                     "WHERE profile_policy=%s AND review_policy=%s",
                                     (self.profile_policy, self.review_policy)).fetchall()
        return {pid for pid, version, targets in rows if versions.get(pid) == version
                and all(versions.get(target) == ver for target, ver in targets.items())}

    def publish(self, archive, versions):
        # Persist only the public projection, never quotes, negative pairs, DSNs or model input.
        with self.mutex, self.conn.transaction():
            profiles = self.conn.execute("SELECT post_id,version FROM column_profile WHERE profile_policy=%s ORDER BY post_id",
                                         (self.profile_policy,)).fetchall()
            tags = self.conn.execute("SELECT post_id,version,key,label FROM topic_membership WHERE profile_policy=%s "
                                     "ORDER BY post_id,key", (self.profile_policy,)).fetchall()
            decisions = self.conn.execute("""
                SELECT r.source_id,r.source_version,r.target_id,r.target_version,
                       r.decision->>'question', r.decision->>'reason', r.decision->>'kind', r.decision->'insight',
                       r.decision->>'source_evidence', r.decision->>'target_evidence'
                FROM review_result r JOIN review_progress c
                ON c.post_id=r.source_id AND c.version=r.source_version
                AND c.profile_policy=r.profile_policy AND c.review_policy=r.review_policy
                WHERE r.profile_policy=%s AND r.review_policy=%s AND r.decision->>'accepted'='true'
                AND c.targets->>r.target_id=r.target_version
                ORDER BY r.source_id,r.target_id""", (self.profile_policy, self.review_policy)).fetchall()
        articles = {pid: {"version": version, "tags": []} for pid, version in profiles if versions.get(pid) == version}
        for pid, version, key, label in tags:
            if versions.get(pid) == version:
                articles[pid]["tags"].append({"key": key, "label": label})
        edges = []
        for src, sv, dst, dv, q, reason, kind, insight, source_evidence, target_evidence in decisions:
            if versions.get(src) != sv or versions.get(dst) != dv:
                continue
            edge = dict(source_id=src, source_version=sv, target_id=dst, target_version=dv,
                        question=q, reason=reason, kind=kind)
            if lead := reading_insight(insight, reason, evidence=(source_evidence, target_evidence)):
                edge["insight"] = lead
            edges.append(edge)
        snapshot = {"profile_policy": self.profile_policy, "review_policy": self.review_policy,
                    "articles": articles, "edges": edges}
        save(Path(archive) / "relations-public.json", snapshot)
        return snapshot


@contextmanager
def open_store(dsn=None, *, schema="gant_column", profile_policy=PROFILE_POLICY, review_policy=REVIEW_POLICY):
    with psycopg.connect(dsn or connection_settings(), connect_timeout=5, autocommit=True,
                         application_name="gant-column-relations") as connection:
        yield Store(connection, schema, profile_policy, review_policy)


if __name__ == "__main__":
    args = ArgumentParser(description="Ensure the column relation tables exist in the research database.")
    args.parse_args()
    with open_store():
        print("Column relation tables ready")
