"""Blind labelling of the doorway clips: a second person marks crossings without seeing anyone else's answer.

    python -m footfall.evaluation.labeling export  --out .tmp/request
    python -m footfall.evaluation.labeling import  marks.json
    python -m footfall.evaluation.labeling adjudicate pexels-6641527
    python -m footfall.evaluation.labeling adopt   pexels-6641527 [--resolution decision.json]
    python -m footfall.evaluation.labeling status

``export`` writes only the video address, its SHA-256 and the line to mark against. The labeller makes a marks file on
the Mark crossings page, ``import`` checks that it could be independent, ``adjudicate`` compares it with the draft (or
a second independent label) and ``adopt`` turns agreed labels into the truth the clip is scored against. A dispute
needs a third person's decision. Nothing here writes a label itself: every mark comes from a person.
"""

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from footfall.evaluation.provenance import ABSENT, AUTHOR_DRAFT, HUMAN_LABELED
from footfall.evaluation.realdata import (
    ClipSpec,
    RealDataError,
    TruthFile,
    load_manifest,
    load_truth,
    same_line,
)  # fmt: skip

REAL = Path(__file__).resolve().parents[4] / "evaluation" / "real"
TOLERANCE_MS = 1500  # the same 1.5 s the counter is scored with
_INSTRUCTIONS = (
    "Watch each video from the start to the end, with the line drawn on it. Each time a person's body crosses the "
    "line, note the time and the direction, IN for a crossing towards the entry side and OUT for the other way. "
    "Use the Mark crossings page and send back the file it saves. Do not look at anyone else's answer first."
)


class LabelingError(ValueError):
    """A request, a label or a decision cannot be used, with the reason in plain words."""


@dataclass(frozen=True, slots=True)
class Mark:
    time_ms: int
    direction: str


@dataclass(frozen=True, slots=True)
class Adjudication:
    clip: str
    status: str  # "agreed" or "disputed"
    agreed: int
    only_draft: list[Mark]  # marks the first source has and the independent label does not
    only_independent: list[Mark]
    compared: str  # what the independent label was compared with: "draft" or "second independent label"


def _truth_dir(manifest: Path) -> Path:
    return manifest.parent / "truth"


def _spec(manifest: Path, clip: str) -> ClipSpec:
    try:
        return load_manifest(manifest).clip(clip)
    except RealDataError:
        raise LabelingError(f"unknown clip {clip!r}") from None


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:40] or "labeller"


def _marks(truth: TruthFile) -> list[Mark]:
    return [Mark(m.time_ms, m.direction) for m in truth.events]


def _load(path: Path) -> TruthFile:
    try:
        return load_truth(path)
    except RealDataError as error:
        raise LabelingError(f"{path.name} is not a marks file saved from the Mark crossings page") from error


def _write_new(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")
    except FileExistsError:
        raise LabelingError(f"{path.name} already exists; existing labels are never replaced") from None


def export_request(manifest: Path, out: Path, clips: list[str]) -> Path:
    """What a labeller needs and nothing more: where the video is, its hash, and the line to mark against."""
    entries = []
    for clip in clips:
        spec = _spec(manifest, clip)
        entries.append({
            "id": spec.id, "title": spec.title, "videoUrl": spec.download.url,
            "videoSha256": spec.download.sha256, "line": spec.line.model_dump(),
        })  # fmt: skip
    path = out / "labeling-request.json"
    _write_new(path, {"schemaVersion": 1, "instructions": _INSTRUCTIONS, "clips": entries})
    return path


def _independent_files(labels: Path, clip: str) -> list[Path]:
    return sorted(labels.glob(f"{clip}.*.label.json"))


def import_label(path: Path, *, manifest: Path, labels: Path) -> Path:
    """Keep a returned marks file, if it could be an independent label of this clip."""
    truth = _load(path)
    spec = _spec(manifest, truth.clip)
    problems = {
        "the marks were made against a different line": not same_line(truth.line, spec.line),
        "the marks must be made by a person": not truth.annotation.reviewedByPerson,
    }
    for message, failed in problems.items():
        if failed:
            raise LabelingError(message)
    if spec.truth is not None:
        draft = load_truth(_truth_dir(manifest) / spec.truth).annotation.annotator
        if draft.casefold() == truth.annotation.annotator.casefold():
            raise LabelingError("the labeller is the same person as the author of the draft")
    target = labels / f"{spec.id}.{_slug(truth.annotation.annotator)}.label.json"
    _write_new(target, json.loads(path.read_text(encoding="utf-8")))
    return target


def _unmatched(first: list[Mark], second: list[Mark]) -> tuple[int, list[Mark], list[Mark]]:
    """Pair each mark of ``second`` with the nearest unpaired mark of ``first`` of the same direction within 1.5 s."""
    free = list(first)
    agreed, only_second = 0, []
    for mark in sorted(second, key=lambda m: m.time_ms):
        near = [m for m in free if m.direction == mark.direction and abs(m.time_ms - mark.time_ms) <= TOLERANCE_MS]
        if near:
            free.remove(min(near, key=lambda m: abs(m.time_ms - mark.time_ms)))
            agreed += 1
        else:
            only_second.append(mark)
    return agreed, free, only_second


def adjudicate(clip: str, *, manifest: Path, labels: Path) -> Adjudication:
    spec = _spec(manifest, clip)
    files = _independent_files(labels, spec.id)
    if not files:
        raise LabelingError(f"no independent label on file for {clip}: send out a request and have someone mark it")
    independent = _marks(_load(files[0]))
    if spec.truth is not None:
        other, compared = _marks(_load(_truth_dir(manifest) / spec.truth)), "draft"
    elif len(files) > 1:
        other, compared = _marks(_load(files[1])), "second independent label"
    else:
        raise LabelingError(f"{clip} has only one independent label and no draft: a second labelling is needed")
    agreed, only_other, only_independent = _unmatched(other, independent)
    status = "agreed" if not only_other and not only_independent else "disputed"
    report = Adjudication(spec.id, status, agreed, only_other, only_independent, compared)
    record = labels / "adjudication" / f"{spec.id}.json"
    record.parent.mkdir(parents=True, exist_ok=True)
    temporary = record.with_name(f"{record.name}.tmp")
    temporary.write_text(json.dumps(asdict(report), indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, record)
    return report


def adopt(clip: str, *, manifest: Path, labels: Path, resolution: Path | None) -> Path:
    """Write the truth a clip is scored against. Agreed labels are used as they are; a dispute needs a third person."""
    spec = _spec(manifest, clip)
    report = adjudicate(clip, manifest=manifest, labels=labels)
    first = _load(_independent_files(labels, spec.id)[0])
    if report.status == "agreed":
        chosen, how = first, f"blind independent label and {report.compared} agree"
    else:
        if resolution is None:
            raise LabelingError(
                f"the labels for {clip} are disputed ({len(report.only_draft)} only in the draft, "
                f"{len(report.only_independent)} only in the independent label): a third person must decide"
            )
        chosen, how = _load(resolution), "disputed labels decided by a third person"
        _check_third(chosen, spec, manifest, first)
    document = json.loads(chosen.model_dump_json())
    document["annotation"] = {
        **document["annotation"],
        "method": f"Adjudicated: {how}. {chosen.annotation.method}"[:400],
    }
    target = labels / "adjudicated" / f"{spec.id}.truth.json"
    _write_new(target, document)
    return target


def _check_third(decision: TruthFile, spec: ClipSpec, manifest: Path, labeller: TruthFile) -> None:
    if decision.clip != spec.id or not same_line(decision.line, spec.line):
        raise LabelingError("the decision is for a different clip or line")
    others = {labeller.annotation.annotator.casefold()}
    if spec.truth is not None:
        others.add(load_truth(_truth_dir(manifest) / spec.truth).annotation.annotator.casefold())
    if not decision.annotation.reviewedByPerson or decision.annotation.annotator.casefold() in others:
        raise LabelingError("the decision must come from a third person, not the labeller or the draft's author")


def pending(manifest: Path, labels: Path) -> dict[str, str]:
    """Doorway clips that still have no adjudicated truth, with what they have instead."""
    found: dict[str, str] = {}
    for spec in load_manifest(manifest).clips:
        if spec.kind != "stock" or (labels / "adjudicated" / f"{spec.id}.truth.json").is_file():
            continue
        if spec.truth is None:
            found[spec.id] = ABSENT
        else:
            reviewed = load_truth(_truth_dir(manifest) / spec.truth).annotation.reviewedByPerson
            found[spec.id] = HUMAN_LABELED if reviewed else AUTHOR_DRAFT
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("export", "import", "adjudicate", "adopt", "status"))
    parser.add_argument("target", nargs="?", help="a marks file (import) or a clip id (adjudicate, adopt)")
    parser.add_argument("--out", type=Path, help="export: an empty folder to write the request into")
    parser.add_argument("--clip", action="append", default=[], help="export: a clip to include (default: all pending)")
    parser.add_argument("--resolution", type=Path, help="adopt: a marks file by a third person, for a dispute")
    parser.add_argument("--manifest", type=Path, default=REAL / "manifest.json")
    parser.add_argument("--labels", type=Path, default=REAL / "labels")
    args = parser.parse_args(argv)
    try:
        if args.action == "status":
            for clip, state in pending(args.manifest, args.labels).items():
                sys.stdout.write(f"{clip}: {state} (pending independent labels)\n")
        elif args.action == "export":
            if args.out is None:
                parser.error("export needs --out")
            clips = args.clip or list(pending(args.manifest, args.labels))
            sys.stdout.write(f"{export_request(args.manifest, args.out, clips)}\n")
        elif args.target is None:
            parser.error(f"{args.action} needs a file or a clip id")
        elif args.action == "import":
            sys.stdout.write(f"{import_label(Path(args.target), manifest=args.manifest, labels=args.labels)}\n")
        elif args.action == "adjudicate":
            report = adjudicate(args.target, manifest=args.manifest, labels=args.labels)
            sys.stdout.write(json.dumps(asdict(report), indent=2) + "\n")
        else:
            adopted = adopt(args.target, manifest=args.manifest, labels=args.labels, resolution=args.resolution)
            sys.stdout.write(f"{adopted}\n")
    except LabelingError as error:
        sys.stderr.write(f"{error}\n")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
