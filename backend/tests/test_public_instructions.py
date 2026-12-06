"""The printed clone instructions must give a reader the reviewed revision, not whatever the default branch holds.

[FOOT-P0-1] The public deployment guide used to clone the default branch, which lacked the visitor-isolation fix.
"""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DOCS = ("README.md", "docs/deploy.md")
CLONE = re.compile(r"^\s*git clone\s+\S*retail-footfall(?:\.git)?\b.*$", re.MULTILINE)
CHECKOUT = re.compile(r"git checkout (?:--detach )?([0-9a-f]{40})\b")


def _fenced_blocks(text: str) -> list[str]:
    return re.findall(r"```[a-z]*\n(.*?)```", text, flags=re.DOTALL)


def _clone_blocks(name: str) -> list[str]:
    text = (ROOT / name).read_text(encoding="utf-8")
    return [block for block in _fenced_blocks(text) if CLONE.search(block)]


@pytest.mark.parametrize("name", DOCS)
def test_every_clone_instruction_checks_out_a_full_commit(name: str) -> None:
    blocks = _clone_blocks(name)
    assert blocks, f"{name} no longer shows how to clone the repository"
    for block in blocks:
        clone_at = CLONE.search(block)
        checkout = CHECKOUT.search(block)
        assert clone_at, f"{name}: no clone command in:\n{block}"
        assert checkout, f"{name}: a clone is not followed by `git checkout <40-hex commit>`:\n{block}"
        assert checkout.start() > clone_at.start(), f"{name}: the checkout comes before the clone"


def test_both_documents_name_the_same_reviewed_commit() -> None:
    pinned = {
        match.group(1)
        for name in DOCS
        for block in _clone_blocks(name)
        for match in CHECKOUT.finditer(block)
    }
    assert len(pinned) == 1, f"the documents pin different revisions: {sorted(pinned)}"


def test_the_pinned_commit_is_in_this_repository_history() -> None:
    pinned = CHECKOUT.search("\n".join(b for name in DOCS for b in _clone_blocks(name)))
    assert pinned, "no pinned commit to look up"
    sha = pinned.group(1)
    probe = subprocess.run(  # fixed git arguments; the SHA matched ^[0-9a-f]{40}$
        ["git", "-C", str(ROOT), "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True, check=False
    )
    shallow = (ROOT / ".git" / "shallow").exists() or not (ROOT / ".git").exists()
    if probe.returncode != 0 and shallow:
        pytest.skip("shallow or history-less checkout: the pinned commit cannot be looked up here")
    assert probe.returncode == 0, f"{sha} is not a commit of this repository"
