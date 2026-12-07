"""SQLite: offers, the profile, applications and their history. One file, data/jobs.db."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np

from jobs.models import Application, Offer, Profile

SCHEMA = """
CREATE TABLE IF NOT EXISTS offers (
    id TEXT PRIMARY KEY,
    data TEXT NOT NULL,            -- Offer as JSON
    first_seen TEXT NOT NULL,      -- when the assistant found it: drives the daily alert
    embedding BLOB,
    embedded_text_hash TEXT
);
CREATE TABLE IF NOT EXISTS profile (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    cv_name TEXT NOT NULL,
    cv_text TEXT NOT NULL,
    profile TEXT NOT NULL,
    skills TEXT NOT NULL,
    embedding BLOB NOT NULL,
    updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS applications (
    offer_id TEXT PRIMARY KEY REFERENCES offers(id),
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS history (
    offer_id TEXT NOT NULL,
    status TEXT NOT NULL,
    at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    at TEXT NOT NULL,
    source TEXT NOT NULL,
    found INTEGER NOT NULL,
    new INTEGER NOT NULL,
    api_calls INTEGER NOT NULL,
    failed INTEGER NOT NULL DEFAULT 0  -- searches that Adzuna refused
);
CREATE TABLE IF NOT EXISTS text_vectors (
    text_hash TEXT PRIMARY KEY,    -- embeddings of the master CV's items, computed once
    vector BLOB NOT NULL
);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _blob(vector: np.ndarray | None) -> bytes | None:
    return None if vector is None else np.asarray(vector, dtype=np.float32).tobytes()


def _vector(blob: bytes | None) -> np.ndarray | None:
    return None if blob is None else np.frombuffer(blob, dtype=np.float32)


class Store:
    def __init__(self, path: Path | str):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(runs)")}
        if "failed" not in columns:  # databases created before this column
            self.db.execute("ALTER TABLE runs ADD COLUMN failed INTEGER NOT NULL DEFAULT 0")

    # ------------------------------------------------------------------ offers
    def add_offers(self, offers: list[Offer]) -> list[Offer]:
        """Insert or refresh; returns the offers never seen before."""
        new = []
        with self.db:
            for offer in offers:
                exists = self.db.execute("SELECT 1 FROM offers WHERE id = ?", (offer.id,)).fetchone()
                if exists:
                    self.db.execute("UPDATE offers SET data = ? WHERE id = ?", (offer.model_dump_json(), offer.id))
                else:
                    self.db.execute(
                        "INSERT INTO offers (id, data, first_seen) VALUES (?, ?, ?)",
                        (offer.id, offer.model_dump_json(), now()),
                    )
                    new.append(offer)
        return new

    def offer(self, offer_id: str) -> Offer | None:
        row = self.db.execute("SELECT data FROM offers WHERE id = ?", (offer_id,)).fetchone()
        return Offer.model_validate_json(row["data"]) if row else None

    def offers(self, since: str | None = None) -> list[tuple[Offer, str]]:
        """(offer, first_seen), most recent first."""
        query, args = "SELECT data, first_seen FROM offers", ()
        if since:
            query, args = query + " WHERE first_seen > ?", (since,)
        rows = self.db.execute(query, args).fetchall()
        out = [(Offer.model_validate_json(r["data"]), r["first_seen"]) for r in rows]
        return sorted(out, key=lambda x: x[0].created, reverse=True)

    def embeddings(self) -> dict[str, tuple[np.ndarray | None, str | None]]:
        rows = self.db.execute("SELECT id, embedding, embedded_text_hash FROM offers").fetchall()
        return {r["id"]: (_vector(r["embedding"]), r["embedded_text_hash"]) for r in rows}

    def set_embedding(self, offer_id: str, vector: np.ndarray, text_hash: str) -> None:
        with self.db:
            self.db.execute(
                "UPDATE offers SET embedding = ?, embedded_text_hash = ? WHERE id = ?",
                (_blob(vector), text_hash, offer_id),
            )

    def text_vectors(self, hashes: list[str]) -> dict[str, np.ndarray]:
        marks = ",".join("?" * len(hashes))
        rows = self.db.execute(f"SELECT text_hash, vector FROM text_vectors WHERE text_hash IN ({marks})", hashes)
        return {r["text_hash"]: _vector(r["vector"]) for r in rows}

    def set_text_vectors(self, vectors: dict[str, np.ndarray]) -> None:
        with self.db:
            self.db.executemany(
                "INSERT OR REPLACE INTO text_vectors VALUES (?, ?)", [(h, _blob(v)) for h, v in vectors.items()]
            )

    def delete_offer(self, offer_id: str) -> None:
        with self.db:
            for table, key in (("history", "offer_id"), ("applications", "offer_id"), ("offers", "id")):
                self.db.execute(f"DELETE FROM {table} WHERE {key} = ?", (offer_id,))

    # ----------------------------------------------------------------- profile
    def save_profile(self, cv_name: str, cv_text: str, profile: Profile, skills: list[str], vector) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO profile VALUES (1, ?, ?, ?, ?, ?, ?)",
                (cv_name, cv_text, profile.model_dump_json(), json.dumps(skills), _blob(vector), now()),
            )

    def profile(self) -> dict | None:
        row = self.db.execute("SELECT * FROM profile WHERE id = 1").fetchone()
        if not row:
            return None
        return {
            "cv_name": row["cv_name"],
            "cv_text": row["cv_text"],
            "profile": Profile.model_validate_json(row["profile"]),
            "skills": json.loads(row["skills"]),
            "embedding": _vector(row["embedding"]),
            "updated": row["updated"],
        }

    # ------------------------------------------------------------ applications
    def application(self, offer_id: str) -> Application | None:
        row = self.db.execute("SELECT data FROM applications WHERE offer_id = ?", (offer_id,)).fetchone()
        return Application.model_validate_json(row["data"]) if row else None

    def applications(self) -> list[Application]:
        rows = self.db.execute("SELECT data FROM applications").fetchall()
        return sorted((Application.model_validate_json(r["data"]) for r in rows), key=lambda a: a.updated, reverse=True)

    def save_application(self, application: Application) -> Application:
        previous = self.application(application.offer_id)
        application.updated = datetime.now(UTC)
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO applications VALUES (?, ?)",
                (application.offer_id, application.model_dump_json()),
            )
            if previous is None or previous.status != application.status:
                self.db.execute(
                    "INSERT INTO history VALUES (?, ?, ?)", (application.offer_id, application.status, now())
                )
        return application

    def history(self, offer_id: str) -> list[dict]:
        rows = self.db.execute("SELECT status, at FROM history WHERE offer_id = ? ORDER BY at", (offer_id,))
        return [dict(r) for r in rows]

    def due_follow_ups(self, today: date) -> list[Application]:
        return [
            a
            for a in self.applications()
            if a.status in ("envoyee", "relancee") and a.follow_up_on and a.follow_up_on <= today
        ]

    # -------------------------------------------------------------------- runs
    def log_run(self, source: str, found: int, new: int, api_calls: int, failed: int = 0) -> None:
        with self.db:
            self.db.execute(
                "INSERT INTO runs (at, source, found, new, api_calls, failed) VALUES (?, ?, ?, ?, ?, ?)",
                (now(), source, found, new, api_calls, failed),
            )

    def last_run(self) -> dict | None:
        row = self.db.execute("SELECT * FROM runs ORDER BY at DESC LIMIT 1").fetchone()
        return dict(row) if row else None
