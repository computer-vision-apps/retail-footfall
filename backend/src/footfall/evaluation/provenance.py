"""Where a clip came from and who made the labels it is scored against.

A count error means little until you know whether the true answer came from a person who was not looking at the
counter's output, from the author's own unchecked pass, or from a program working on human-drawn boxes. Every scored
row carries this, and the totals are published per group (street footage, doorway footage), never pooled.
"""

from dataclasses import dataclass
from typing import Any

from footfall.evaluation.realdata import Annotation, ClipSpec

PROGRAM_DERIVED = "program-derived"  # crossings computed from human-drawn boxes (MOT17)
AUTHOR_DRAFT = "author-draft"  # marked by the author or an assistant; nobody else has checked it
HUMAN_LABELED = "human-labeled"  # marked by a person on the Mark crossings page
INDEPENDENT = "independent-adjudicated"  # a blind second labeller, compared with the draft and agreed or resolved
ABSENT = "absent"  # no truth: the clip is counted but not scored

GROUPS = {"mot17": "street", "stock": "doorway"}


@dataclass(frozen=True, slots=True)
class Labels:
    state: str
    annotator: str | None
    marks: int

    def to_json(self) -> dict[str, Any]:
        return {"state": self.state, "annotator": self.annotator, "marks": self.marks}


def from_annotation(annotation: Annotation, marks: int, *, adjudicated: bool = False) -> Labels:
    reviewed = HUMAN_LABELED if annotation.reviewedByPerson else AUTHOR_DRAFT
    state = INDEPENDENT if adjudicated else reviewed
    return Labels(state, annotation.annotator, marks)


def group_of(spec: ClipSpec) -> str:
    return GROUPS[spec.kind]


def source_of(spec: ClipSpec) -> dict[str, str]:
    """The facts a reader needs to find the footage again and judge whether it may be shown."""
    return {
        "title": spec.title, "author": spec.author, "license": spec.license, "pageUrl": spec.pageUrl,
        "sha256": spec.download.sha256, "location": spec.location, "split": spec.split,
    }  # fmt: skip
