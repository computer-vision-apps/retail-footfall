"""Download the real evaluation clips and MOT17 labels listed in evaluation/real/manifest.json.

Every file is checked against its pinned SHA-256 and size before it is kept, and written atomically. Only the
hosts below are contacted. Third-party video is never committed: it lands in ``.cache/eval`` (git-ignored).
Usage: python -m footfall.evaluation.fetch [--dest .cache/eval] [--only mot17-02,pexels-6641527]
"""

import argparse
import hashlib
import sys
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

from footfall.evaluation.realdata import Download, Manifest, load_manifest

ALLOWED_HOSTS = frozenset({"motchallenge.net", "videos.pexels.com"})
MAX_GT_BYTES = 20_000_000
_CHUNK = 1 << 20
_TIMEOUT_SECONDS = 60
ROOT = Path(__file__).resolve().parents[4]

Opener = Callable[[str], BinaryIO]


class FetchError(RuntimeError):
    """A download failed its host, size or hash check."""


def _open(url: str) -> BinaryIO:
    request = urllib.request.Request(url, headers={"User-Agent": "retail-footfall-eval-fetch"})  # ruff: ignore[suspicious-url-open-usage]
    response: BinaryIO = urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS)  # ruff: ignore[suspicious-url-open-usage]
    return response


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(item: Download, dest: Path, opener: Opener = _open) -> Path:
    """Download ``item`` into ``dest`` unless a verified copy is already there. Returns the file path."""
    target = dest / item.file
    if target.is_file() and target.stat().st_size == item.bytes and sha256_file(target) == item.sha256:
        return target
    if urllib.parse.urlsplit(item.url).hostname not in ALLOWED_HOSTS:
        raise FetchError(f"refusing a host outside the allowlist: {item.url}")
    dest.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    digest, received = hashlib.sha256(), 0
    try:
        with opener(item.url) as response, partial.open("wb") as out:
            while chunk := response.read(_CHUNK):
                received += len(chunk)
                if received > item.bytes:
                    raise FetchError(f"{item.file}: larger than the pinned size")
                digest.update(chunk)
                out.write(chunk)
        if received != item.bytes or digest.hexdigest() != item.sha256:
            raise FetchError(f"{item.file}: size or SHA-256 does not match the pinned value")
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    partial.replace(target)
    return target


def extract_gt(labels_zip: Path, sequence: str, dest: Path) -> Path:
    """Copy one sequence's gt.txt out of the labels archive. The member name comes from the manifest, never the zip."""
    target = dest / "mot17" / sequence / "gt.txt"
    member = f"train/{sequence}/gt/gt.txt"
    with zipfile.ZipFile(labels_zip) as archive:
        try:
            info = archive.getinfo(member)
        except KeyError as error:
            raise FetchError(f"{member} is not in the labels archive") from error
        if info.file_size > MAX_GT_BYTES:
            raise FetchError(f"{member} is larger than allowed")
        with archive.open(info) as source:
            data = source.read(MAX_GT_BYTES + 1)
    if len(data) > MAX_GT_BYTES:
        raise FetchError(f"{member} is larger than allowed")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name("gt.txt.part")
    partial.write_bytes(data)
    partial.replace(target)
    return target


def fetch_all(manifest: Manifest, dest: Path, only: set[str] | None = None, opener: Opener = _open) -> list[Path]:
    clips = [c for c in manifest.clips if only is None or c.id in only]
    written = [fetch(c.download, dest, opener) for c in clips]
    sequences = [c.sequence for c in clips if c.kind == "mot17" and c.sequence]
    if sequences:
        labels = fetch(manifest.mot17Labels, dest, opener)
        written += [extract_gt(labels, sequence, dest) for sequence in sequences]
    return written


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=ROOT / "evaluation" / "real" / "manifest.json")
    parser.add_argument("--dest", type=Path, default=ROOT / ".cache" / "eval")
    parser.add_argument("--only", default="", help="Comma-separated clip ids (default: all)")
    args = parser.parse_args(argv)
    only = {item for item in args.only.split(",") if item} or None
    manifest = load_manifest(args.manifest)
    try:
        for path in fetch_all(manifest, args.dest, only):
            sys.stdout.write(f"ok  {path.name}\n")
    except (FetchError, OSError) as error:
        sys.stderr.write(f"failed: {error}\n")
        return 1
    sys.stdout.write("MOT17 is CC BY-NC-SA 3.0 (non-commercial). Pexels clips: Pexels License. Do not redistribute.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
