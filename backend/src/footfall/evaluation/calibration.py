"""Counting lines, saved with the code revision and the frozen split before anything is scored.

    python -m footfall.evaluation.calibration save --name threshold --out evaluation/real/calibration/threshold.json \\
        --basis "the lines as committed with the split"

A line chosen after looking at a clip's failures is *exploratory*: the file must say which clips it was informed by,
and every result produced with it is labelled exploratory. Only a clip that was never looked at can test whether a
chosen placement rule holds on a new scene.
"""

import argparse
import hashlib
import json
import re
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import] - only to ask git for the revision, argument list
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from footfall.evaluation.realdata import ClipSpec, LineSpec, RealDataError, load_manifest, load_truth, same_line

MAX_CALIBRATION_BYTES = 100_000
_NAME = r"^[a-z0-9][a-z0-9-]{0,39}$"
_GIT_TIMEOUT_SECONDS = 10
_LINE_FIELDS = 5  # ax, ay, bx, by, entry side


class CalibrationError(ValueError):
    """A calibration file is malformed, was made for a different split, or contradicts the marks it is scored on."""


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class CalibrationFile(_Frozen):
    schemaVersion: Literal[1]
    name: str = Field(pattern=_NAME)
    revision: str = Field(min_length=7, max_length=64)  # the code revision when this was saved
    dirty: bool  # whether tracked files had uncommitted changes then
    splitFileSha256: str = Field(pattern=r"^[0-9a-f]{64}$")  # the frozen split this was saved against
    exploratory: bool
    basis: str = Field(min_length=1, max_length=400)
    informedBy: list[str] = Field(max_length=50)  # clips whose results or pictures were seen before choosing
    lines: dict[str, LineSpec]


@dataclass(frozen=True, slots=True)
class Calibration:
    file: CalibrationFile
    sha256: str

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.file.name, "sha256": self.sha256, "revision": self.file.revision,
            "exploratory": self.file.exploratory, "informedBy": self.file.informedBy,
            "splitFileSha256": self.file.splitFileSha256, "basis": self.file.basis,
        }  # fmt: skip

    def apply(self, specs: list[ClipSpec], truth_dir: Path) -> list[ClipSpec]:
        """The clips with their calibrated lines. A settled calibration may not move a line away from the marks
        that were made against it; an exploratory one may, and the marks' timing then only roughly applies."""
        unknown = sorted(set(self.file.lines) - {spec.id for spec in specs})
        if unknown:
            raise CalibrationError(f"calibration names clips that are not in this split: {', '.join(unknown)}")
        calibrated: list[ClipSpec] = []
        for spec in specs:
            line = self.file.lines.get(spec.id)
            if line is None:
                calibrated.append(spec)
                continue
            if spec.truth is not None and not self.file.exploratory:
                marked = load_truth(truth_dir / spec.truth).line
                if not same_line(marked, line):
                    raise CalibrationError(f"{spec.id}: the marks were made against a different line")
            calibrated.append(spec.model_copy(update={"line": line}))
        return calibrated


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(  # ruff: ignore[too-many-arguments] - the fields of one calibration file, all keyword-only
    path: Path, *, name: str, lines: dict[str, LineSpec], basis: str, exploratory: bool, informed_by: list[str],
    split_path: Path, revision: str, dirty: bool = False,
) -> None:  # fmt: skip
    if exploratory and not informed_by:
        raise CalibrationError("an exploratory calibration must list the clips it was informed by")
    document = CalibrationFile(
        schemaVersion=1, name=name, revision=revision, dirty=dirty, splitFileSha256=_sha256(split_path),
        exploratory=exploratory, basis=basis, informedBy=informed_by, lines=lines,
    )  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:  # "x": a saved calibration is never replaced
        json.dump(document.model_dump(), handle, indent=2)
        handle.write("\n")


def load(path: Path, *, split_path: Path) -> Calibration:
    if not path.is_file() or path.stat().st_size > MAX_CALIBRATION_BYTES:
        raise CalibrationError("calibration file is missing or too large")
    try:
        document = CalibrationFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, ValidationError) as error:
        raise CalibrationError("calibration file is malformed") from error
    if document.splitFileSha256 != _sha256(split_path):
        raise CalibrationError("this calibration was saved for a different split; save a new one")
    return Calibration(document, _sha256(path))


def git_revision(root: Path) -> tuple[str, bool]:
    """The full commit hash, and whether tracked files had uncommitted changes."""
    git = shutil.which("git")
    if git is None:
        raise CalibrationError("git is needed to record the code revision")
    base = [git, "-C", str(root)]
    head = subprocess.run([*base, "rev-parse", "HEAD"], capture_output=True, text=True, check=False,  # ruff: ignore[subprocess-without-shell-equals-true]
                          timeout=_GIT_TIMEOUT_SECONDS)  # fmt: skip
    changed = subprocess.run([*base, "status", "--porcelain", "--untracked-files=no"], capture_output=True,  # ruff: ignore[subprocess-without-shell-equals-true]
                             text=True, check=False, timeout=_GIT_TIMEOUT_SECONDS)  # fmt: skip
    if head.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", head.stdout.strip()):
        raise CalibrationError("could not read the code revision")
    return head.stdout.strip(), bool(changed.stdout.strip())


def _parse_line(text: str) -> tuple[str, LineSpec]:
    clip, _, rest = text.partition("=")
    parts = rest.split(",")
    if len(parts) != _LINE_FIELDS:
        raise CalibrationError("--line needs CLIP=ax,ay,bx,by,left|right")
    ax, ay, bx, by = (float(p) for p in parts[:4])
    return clip, LineSpec(ax=ax, ay=ay, bx=bx, by=by, entrySide=parts[4])  # type: ignore[arg-type]


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parents[4]
    real = root / "evaluation" / "real"
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("save",))
    parser.add_argument("--name", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--basis", required=True)
    parser.add_argument("--manifest", type=Path, default=real / "manifest.json")
    parser.add_argument(
        "--line", action="append", default=[], help="CLIP=ax,ay,bx,by,left|right (default: the manifest)"
    )
    parser.add_argument("--exploratory", action="store_true")
    parser.add_argument("--informed-by", action="append", default=[], help="a clip whose failures were seen first")
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest(args.manifest)
        lines = dict(_parse_line(text) for text in args.line) or {c.id: c.line for c in manifest.clips}
        revision, dirty = git_revision(root)
        save(args.out, name=args.name, lines=lines, basis=args.basis, exploratory=args.exploratory,
             informed_by=args.informed_by, split_path=args.manifest.parent / "split.json", revision=revision,
             dirty=dirty)  # fmt: skip
    except (CalibrationError, RealDataError, ValidationError, FileExistsError, ValueError) as error:
        sys.stderr.write(f"not saved: {error}\n")
        return 1
    sys.stdout.write(f"saved {args.out} at revision {revision[:12]}{' (with uncommitted changes)' if dirty else ''}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
