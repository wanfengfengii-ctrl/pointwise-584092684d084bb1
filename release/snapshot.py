import sqlite3
from dataclasses import dataclass

from editor.continuations import check_continuations, iter_reachable_references
from editor.drafts import load_draft, load_proof
from editor.stops import StopSpec, parse_stops
from release.approval import Approval, require_approval


@dataclass(frozen=True)
class ApprovedSnapshot:
    approval: Approval
    stops: tuple[StopSpec, ...]
    material: dict[str, dict]


def capture_approved_snapshot(db: sqlite3.Connection, guide: str, revision: str,
                              approval_id: str) -> ApprovedSnapshot:
    approval = require_approval(db, guide, revision, approval_id)
    draft = load_draft(db, approval.guide, approval.revision)
    stops = parse_stops(draft.stops)
    material = load_proof(db, approval.guide, approval.revision)
    positions = {ref.position for ref in iter_reachable_references(stops)}
    if check_continuations(stops) or material.keys() != positions:
        raise ValueError('approved proof does not cover the complete draft')
    return ApprovedSnapshot(approval, stops, material)
