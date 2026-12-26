"""SQLite store: scenarios, rotation jobs, audit log.

Aggregate planning data only -- no household identity, no personal
data exists in the schema.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time

SCHEMA_VERSION = 2


def _locked(fn):
    """Serialise shared-connection access across server/worker threads."""
    import functools

    @functools.wraps(fn)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return fn(self, *args, **kwargs)
    return wrapper
_REQUIRED_TABLES = {"scenarios", "jobs", "audit"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS scenarios(
  id INTEGER PRIMARY KEY, name TEXT, fingerprint TEXT, created REAL);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, kind TEXT, payload TEXT, status TEXT,
  result TEXT, created REAL, finished REAL);
CREATE TABLE IF NOT EXISTS audit(
  id INTEGER PRIMARY KEY, action TEXT, detail TEXT, created REAL);
CREATE TABLE IF NOT EXISTS idempotency_keys(
  key TEXT PRIMARY KEY, kind TEXT, payload_hash TEXT,
  job_id INTEGER, created REAL);
"""


class IdempotencyConflict(ValueError):
    """Same Idempotency-Key reused with a different kind/payload."""


def payload_fingerprint(payload: dict) -> str:
    """Canonical hash of a job payload (key order irrelevant)."""
    return hashlib.sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False).encode()).hexdigest()


class Store:
    def __init__(self, path: str = "tanawub.db"):
        self.path = path
        # One connection shared by the threaded HTTP server and the
        # worker: serialise every access (RLock: backup/add_scenario
        # call audit() while already holding it).
        self._lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._migrate()

    @_locked
    def schema_version(self) -> int:
        return int(self.db.execute("PRAGMA user_version").fetchone()[0])

    def _migrate(self) -> None:
        """Additive migrations only; legacy (v0) databases keep their rows."""
        version = self.schema_version()
        if version > SCHEMA_VERSION:
            raise ValueError(
                f"database schema v{version} is newer than this build "
                f"(v{SCHEMA_VERSION}); refusing to open it")
        if version < 2:
            # v1 indexes + v2 (0.5.0) idempotency_keys table (created
            # by SCHEMA above on any open; additive, rows untouched).
            self.db.executescript(
                "CREATE INDEX IF NOT EXISTS idx_jobs_status_created "
                "ON jobs(status, created);"
                "CREATE INDEX IF NOT EXISTS idx_audit_created "
                "ON audit(created);"
                "CREATE INDEX IF NOT EXISTS idx_scenarios_fingerprint "
                "ON scenarios(fingerprint);"
                "CREATE INDEX IF NOT EXISTS idx_idempotency_job "
                "ON idempotency_keys(job_id);")
            self.db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self.db.commit()

    @_locked
    def backup(self, dest: str) -> None:
        """Consistent online backup via the SQLite backup API."""
        if os.path.abspath(dest) == os.path.abspath(self.path):
            raise ValueError("backup destination must differ from the live database")
        target = sqlite3.connect(dest)
        try:
            self.db.backup(target)
        finally:
            target.close()
        self.audit("db.backup", dest)

    @staticmethod
    def restore(src: str, dest: str, force: bool = False) -> None:
        """Restore a backup after validating it; never clobber silently.

        The source must pass integrity_check, carry the required tables,
        and not use a newer schema than this build understands. On any
        validation failure the destination is left untouched.
        """
        if os.path.exists(dest) and not force:
            raise FileExistsError(
                f"{dest} exists; pass force=True / --force to overwrite")
        probe = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        try:
            ok = probe.execute("PRAGMA integrity_check").fetchone()[0]
            if ok != "ok":
                raise ValueError(f"backup failed integrity_check: {ok}")
            tables = {r[0] for r in probe.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            missing = _REQUIRED_TABLES - tables
            if missing:
                raise ValueError(f"backup missing tables: {sorted(missing)}")
            version = int(probe.execute("PRAGMA user_version").fetchone()[0])
            if version > SCHEMA_VERSION:
                raise ValueError(
                    f"backup schema v{version} newer than this build "
                    f"(v{SCHEMA_VERSION})")
        finally:
            probe.close()
        source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
        tmp = dest + ".restore-tmp"
        try:
            target = sqlite3.connect(tmp)
            try:
                source.backup(target)
            finally:
                target.close()
            os.replace(tmp, dest)  # atomic swap; old file survives failures
        finally:
            source.close()
            if os.path.exists(tmp):
                os.remove(tmp)

    @_locked
    def audit(self, action: str, detail: str = "") -> None:
        self.db.execute(
            "INSERT INTO audit(action,detail,created) VALUES(?,?,?)",
            (action, detail, time.time()))
        self.db.commit()

    @_locked
    def add_scenario(self, name: str, payload: dict) -> int:
        fingerprint = hashlib.sha256(
            json.dumps(payload, sort_keys=True).encode()).hexdigest()[:16]
        cur = self.db.execute(
            "INSERT INTO scenarios(name,fingerprint,created) "
            "VALUES(?,?,?)", (name, fingerprint, time.time()))
        self.db.commit()
        self.audit("scenario.add", f"{name} fp={fingerprint}")
        return cur.lastrowid

    @_locked
    def list_scenarios(self) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM scenarios ORDER BY id DESC")]

    @_locked
    def enqueue(self, kind: str, payload: dict) -> int:
        cur = self.db.execute(
            "INSERT INTO jobs(kind,payload,status,created) "
            "VALUES(?,?,?,?)",
            (kind, json.dumps(payload), "queued", time.time()))
        self.db.commit()
        return cur.lastrowid

    @_locked
    def enqueue_idempotent(self, kind: str, payload: dict,
                           key: str) -> tuple[int, bool]:
        """Enqueue once per Idempotency-Key (0.5.0).

        Returns (job_id, created).  A replay with the same kind and
        canonically identical payload returns the original job_id
        with created=False and inserts nothing; the same key with a
        different kind/payload raises IdempotencyConflict instead of
        silently becoming a second logical request.  Atomic under
        the store lock, so concurrent retries cannot both create.
        """
        fingerprint = payload_fingerprint(payload)
        row = self.db.execute(
            "SELECT kind, payload_hash, job_id FROM "
            "idempotency_keys WHERE key=?", (key,)).fetchone()
        if row is not None:
            if row["kind"] != kind or \
                    row["payload_hash"] != fingerprint:
                raise IdempotencyConflict(
                    f"Idempotency-Key {key!r} was already used for a "
                    f"different {row['kind']} request; refusing to "
                    "reuse it for a different payload")
            return int(row["job_id"]), False
        cur = self.db.execute(
            "INSERT INTO jobs(kind,payload,status,created) "
            "VALUES(?,?,?,?)",
            (kind, json.dumps(payload), "queued", time.time()))
        job_id = cur.lastrowid
        self.db.execute(
            "INSERT INTO idempotency_keys"
            "(key,kind,payload_hash,job_id,created) VALUES(?,?,?,?,?)",
            (key, kind, fingerprint, job_id, time.time()))
        self.db.commit()
        return job_id, True

    @_locked
    def claim_job(self, job_id: int) -> bool:
        """Atomically move queued -> running; True only for the
        single caller that wins, so a job executes at most once."""
        cur = self.db.execute(
            "UPDATE jobs SET status='running' "
            "WHERE id=? AND status='queued'", (job_id,))
        self.db.commit()
        return cur.rowcount == 1

    @_locked
    def finish_job(self, job_id: int, result: dict, status: str) -> None:
        self.db.execute(
            "UPDATE jobs SET status=?, result=?, finished=? WHERE id=?",
            (status, json.dumps(result, ensure_ascii=False),
             time.time(), job_id))
        self.db.commit()

    @_locked
    def job(self, job_id: int) -> dict | None:
        row = self.db.execute("SELECT * FROM jobs WHERE id=?",
                              (job_id,)).fetchone()
        return dict(row) if row else None

    @_locked
    def list_jobs(self, limit: int = 20) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM jobs ORDER BY id DESC LIMIT ?",
            (limit,))]

    @_locked
    def audit_log(self, limit: int = 50) -> list[dict]:
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM audit ORDER BY id DESC LIMIT ?",
            (limit,))]
