"""Phase 1 transactional store; all acknowledgements follow SQLite commit."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .schema import Batch, SessionCreate


class StoreError(Exception):
    def __init__(self, code: str, status: int = 409):
        self.code = code
        self.status = status


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY, metadata TEXT NOT NULL, state TEXT NOT NULL,
                    created_at TEXT NOT NULL, ended_at TEXT, rejected_batches INTEGER NOT NULL DEFAULT 0,
                    duplicate_samples INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS samples (
                    session_id TEXT NOT NULL REFERENCES sessions(id), sequence INTEGER NOT NULL,
                    simulation_time_us INTEGER NOT NULL, payload TEXT NOT NULL, received_at_utc TEXT NOT NULL,
                    PRIMARY KEY (session_id, sequence)
                );
                CREATE INDEX IF NOT EXISTS sample_time ON samples(session_id, simulation_time_us);
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def create(self, request: SessionCreate):
        session_id = str(request.session_id)
        metadata = request.model_dump_json()
        with self.connection() as db:
            existing = db.execute("SELECT metadata FROM sessions WHERE id=?", (session_id,)).fetchone()
            if existing and existing["metadata"] != metadata:
                raise StoreError("session_identity_conflict")
            if not existing:
                db.execute("INSERT INTO sessions(id,metadata,state,created_at) VALUES (?,?,?,?)", (session_id, metadata, "created", utc_now()))
        return self.session(session_id)

    def session(self, session_id: str):
        with self.connection() as db:
            row = db.execute("SELECT * FROM sessions WHERE id=?", (session_id,)).fetchone()
            if row is None:
                raise StoreError("session_not_found", 404)
            counts = db.execute("SELECT COUNT(*) count, MAX(sequence) last_sequence, MAX(received_at_utc) last_received_at FROM samples WHERE session_id=?", (session_id,)).fetchone()
            latest = db.execute("SELECT payload FROM samples WHERE session_id=? ORDER BY sequence DESC LIMIT 1", (session_id,)).fetchone()
        result = json.loads(row["metadata"])
        result.update({key: row[key] for key in ("state", "created_at", "ended_at", "rejected_batches", "duplicate_samples")})
        result.update(dict(counts))
        last = counts["last_sequence"]
        result["missing_samples"] = 0 if last is None else last + 1 - counts["count"]
        result["latest"] = json.loads(latest["payload"]) if latest else None
        return result

    def sessions(self, limit: int, offset: int):
        with self.connection() as db:
            ids = db.execute("SELECT id FROM sessions ORDER BY created_at DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        return [self.session(row["id"]) for row in ids]

    def ingest(self, batch: Batch):
        session_id = str(batch.session_id)
        accepted = duplicate = 0
        with self.connection() as db:
            session = db.execute("SELECT state,metadata FROM sessions WHERE id=?", (session_id,)).fetchone()
            if session is None:
                raise StoreError("session_not_found", 404)
            if session["state"] not in ("created", "running"):
                raise StoreError("session_closed")
            if json.loads(session["metadata"])["schema_version"] != batch.schema_version:
                raise StoreError("session_schema_mismatch")
            for sample in batch.samples:
                payload = sample.model_dump_json()
                existing = db.execute("SELECT payload FROM samples WHERE session_id=? AND sequence=?", (session_id, sample.sequence)).fetchone()
                if existing:
                    if existing["payload"] != payload:
                        raise StoreError("sequence_identity_conflict")
                    duplicate += 1
                    continue
                before = db.execute("SELECT simulation_time_us FROM samples WHERE session_id=? AND sequence<? ORDER BY sequence DESC LIMIT 1", (session_id, sample.sequence)).fetchone()
                after = db.execute("SELECT simulation_time_us FROM samples WHERE session_id=? AND sequence>? ORDER BY sequence ASC LIMIT 1", (session_id, sample.sequence)).fetchone()
                if (before and before[0] >= sample.simulation_time_us) or (after and after[0] <= sample.simulation_time_us):
                    raise StoreError("simulation_time_conflict")
                db.execute("INSERT INTO samples VALUES (?,?,?,?,?)", (session_id, sample.sequence, sample.simulation_time_us, payload, utc_now()))
                accepted += 1
            db.execute("UPDATE sessions SET state='running',duplicate_samples=duplicate_samples+? WHERE id=?", (duplicate, session_id))
        # This return happens after the context manager has committed successfully.
        return {"type": "ack", "session_id": session_id, "persisted_through_sequence": batch.samples[-1].sequence, "accepted": accepted, "duplicates": duplicate, "persistence": "committed"}

    def reject(self, session_id: str):
        with self.connection() as db:
            db.execute("UPDATE sessions SET rejected_batches=rejected_batches+1 WHERE id=?", (session_id,))

    def complete(self, session_id: str):
        with self.connection() as db:
            if not db.execute("SELECT id FROM sessions WHERE id=?", (session_id,)).fetchone():
                raise StoreError("session_not_found", 404)
            db.execute("UPDATE sessions SET state='completed', ended_at=COALESCE(ended_at,?) WHERE id=?", (utc_now(), session_id))
        return self.session(session_id)

    def telemetry(self, session_id: str, start_us: int, end_us: int, limit: int):
        self.session(session_id)
        with self.connection() as db:
            # Latest bounded window in the range; no full-session allocation.
            rows = db.execute("SELECT payload,received_at_utc FROM samples WHERE session_id=? AND simulation_time_us BETWEEN ? AND ? ORDER BY simulation_time_us DESC LIMIT ?", (session_id, start_us, end_us, limit)).fetchall()
        return [{**json.loads(row["payload"]), "received_at_utc": row["received_at_utc"]} for row in reversed(rows)]

    def health(self):
        with self.connection() as db:
            db.execute("SELECT 1").fetchone()
