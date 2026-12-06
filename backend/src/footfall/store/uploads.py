"""Uploaded videos: one row per file. The files themselves are managed by footfall.service.uploads."""

import sqlite3

from footfall.store.db import Database
from footfall.store.records import UploadRow
from footfall.store.repo import NotFoundError

_MAX_LIST = 200


def _row(row: sqlite3.Row) -> UploadRow:
    return UploadRow(**dict(row))


class UploadRepository:
    def __init__(self, database: Database) -> None:
        self._db = database

    def insert(self, row: UploadRow) -> None:
        with self._db.connect() as conn:
            conn.execute(
                "INSERT INTO uploads VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row.upload_id, row.name, row.extension, row.bytes, row.sha256, row.width, row.height, row.fps,
                 row.frames, row.created_at_utc, row.expires_at_utc, row.owner_id),
            )  # fmt: skip

    def get(self, upload_id: str) -> UploadRow:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM uploads WHERE upload_id = ?", (upload_id,)).fetchone()
        if row is None:
            raise NotFoundError("upload not found")
        return _row(row)

    def owned_by(self, owner: str) -> list[UploadRow]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM uploads WHERE owner_id = ? ORDER BY created_at_utc, upload_id LIMIT ?",
                (owner, _MAX_LIST),
            )
            return [_row(r) for r in rows.fetchall()]

    def count(self) -> int:
        with self._db.connect() as conn:
            return int(conn.execute("SELECT count(*) FROM uploads").fetchone()[0])

    def delete(self, upload_id: str) -> None:
        with self._db.connect() as conn:
            conn.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))

    def sources_using(self, upload_id: str) -> int:
        with self._db.connect() as conn:
            query = "SELECT count(*) FROM sources WHERE kind = 'upload' AND sample_id = ?"
            return int(conn.execute(query, (upload_id,)).fetchone()[0])

    def expired(self, now_iso: str) -> list[str]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT upload_id FROM uploads WHERE expires_at_utc IS NOT NULL AND expires_at_utc <= ?", (now_iso,)
            ).fetchall()
        return [str(r[0]) for r in rows]
