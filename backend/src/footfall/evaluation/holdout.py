"""A door clip that has never been scored can be scored once, and only against labels made by someone independent.

Scoring uses the clip up: a second look at the same footage, with a setting changed in between, is tuning. The log
records every attempt before the scoring starts, so a crash cannot hand out a second try. It lives in the repository
so the one-time use is visible in review.
"""

import datetime
import hashlib
import json
import os
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1


class HoldoutError(ValueError):
    """The clip has been scored already, or has no independent labels yet."""


def _read(log: Path) -> dict[str, Any]:
    if not log.is_file():
        return {"schemaVersion": SCHEMA_VERSION, "evaluated": []}
    document: dict[str, Any] = json.loads(log.read_text(encoding="utf-8"))
    return document


def _write(log: Path, document: dict[str, Any]) -> None:
    log.parent.mkdir(parents=True, exist_ok=True)
    temporary = log.with_name(f"{log.name}.tmp")
    temporary.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, log)


def check(log: Path, clips: list[str], adjudicated: dict[str, bool]) -> None:
    """Refuse a clip that was scored before, or that has no independent labels to score it against."""
    used = {entry["clip"]: entry for entry in _read(log)["evaluated"]}
    for clip in clips:
        if clip in used:
            raise HoldoutError(f"{clip} was scored once already (revision {used[clip]['revision'][:12]}); "
                               "a second score is tuning, not a test")  # fmt: skip
        if not adjudicated.get(clip):
            raise HoldoutError(f"{clip} has no independent labels yet, so scoring it would use the clip up "
                               "for nothing: label it blind first")  # fmt: skip


def begin(log: Path, clips: list[str], *, revision: str, calibration_sha256: str | None) -> None:
    document = _read(log)
    today = datetime.datetime.now(datetime.UTC).date().isoformat()
    for clip in clips:
        document["evaluated"].append({
            "clip": clip, "status": "started", "revision": revision, "calibrationSha256": calibration_sha256,
            "startedOn": today, "resultsFile": None, "resultsSha256": None,
        })  # fmt: skip
    _write(log, document)


def finish(log: Path, clips: list[str], results: Path) -> None:
    document = _read(log)
    digest = hashlib.sha256(results.read_bytes()).hexdigest()
    for entry in document["evaluated"]:
        if entry["clip"] in clips and entry["status"] == "started":
            entry.update(status="scored", resultsFile=results.name, resultsSha256=digest)
    _write(log, document)
