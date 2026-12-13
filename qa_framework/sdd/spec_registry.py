"""Specification versioning, approval gate, version history, diff and impact analysis.

Approval writes ``status: approved``, the approver, the date and ``approved_hash``
(the spec's content hash) into the front matter, and records the version in
SQLite. An agent may run only if its spec is approved *and* its current content
hash equals ``approved_hash`` - i.e. the spec has not been modified since approval.
"""

from __future__ import annotations

import difflib
from datetime import date
from pathlib import Path
from typing import Any

from qa_framework import config
from qa_framework.sdd.spec_loader import (
    Spec,
    all_spec_documents,
    load_agent_spec,
    load_spec,
    update_front_matter,
)
from qa_framework.sdd.spec_review import review_spec
from qa_framework.storage import db


class SpecApprovalError(Exception):
    pass


# ---------------------------------------------------------------------------
# approval gate
# ---------------------------------------------------------------------------
def approval_state(spec: Spec) -> tuple[bool, str]:
    """Return (ok, reason). ok is True only for an approved, unmodified spec."""
    if spec.status != "approved":
        return False, f"{spec.spec_id} v{spec.version} has status '{spec.status}' (approval required)"
    if not spec.approved_hash:
        return False, f"{spec.spec_id} v{spec.version} has no approved_hash (approve it with `spec approve`)"
    current = spec.content_hash
    if current != spec.approved_hash:
        return False, (
            f"{spec.spec_id} v{spec.version} was modified after approval "
            f"(approved hash {spec.approved_hash}, current {current}); create a new version and approve it"
        )
    return True, "approved"


# ---------------------------------------------------------------------------
# version history
# ---------------------------------------------------------------------------
def _record(spec: Spec, status: str, *, approved_by: str | None = None, approved_at: str | None = None, note: str | None = None, author: str | None = None) -> None:
    exists = db.query_one(
        "SELECT id FROM spec_versions WHERE spec_id = ? AND version = ? AND content_hash = ? AND status = ?",
        [spec.spec_id, spec.version, spec.content_hash, status],
    )
    if exists:
        return
    db.insert(
        "spec_versions",
        {
            "spec_id": spec.spec_id,
            "agent_id": spec.agent_id,
            "doc_path": spec.rel_path,
            "version": spec.version,
            "status": status,
            "content_hash": spec.content_hash,
            "content": spec.raw_text(),
            "schemas_json": spec.schemas_snapshot() if spec.is_agent_spec else None,
            "approved_by": approved_by,
            "approved_at": (approved_at or db.now_iso()) if status == "approved" else None,
            "change_note": note,
            "author": author,
            "created_at": db.now_iso(),
        },
    )


def sync_specs() -> list[dict[str, Any]]:
    """Record the current state of every spec document in the version history."""
    out = []
    for spec in all_spec_documents():
        before = db.query_one(
            "SELECT COUNT(*) AS n FROM spec_versions WHERE spec_id = ? AND content_hash = ?",
            [spec.spec_id, spec.content_hash],
        )
        status, approver = spec.status, spec.front.get("approved_by")
        if status == "approved" and spec.approved_hash and not approval_state(spec)[0]:
            # Edited after approval: the recorded approval does not cover this content.
            status, approver = "modified", None
        _record(spec, status, approved_by=approver, approved_at=str(spec.front.get("approved_on") or "") or None,
                note="front matter says approved, but the content changed after approval" if status == "modified" else None)
        out.append(
            {
                "spec_id": spec.spec_id,
                "version": spec.version,
                "status": status,
                "hash": spec.content_hash,
                "new": not before or before["n"] == 0,
            }
        )
    return out


def sync_traceability_versions(spec: Spec) -> None:
    """Keep spec_version / spec_status of the traceability CSV in step with the spec."""
    import csv

    path = config.TRACEABILITY_CSV
    if not path.exists():
        return
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows or "spec_version" not in rows[0]:
        return
    changed = False
    for r in rows:
        if r.get("spec_id") == spec.spec_id and (r["spec_version"], r.get("spec_status")) != (spec.version, spec.status):
            r["spec_version"], r["spec_status"] = spec.version, spec.status
            changed = True
    if changed:
        with open(path, "w", encoding="utf-8", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)


def approve_spec(spec_or_agent: str | Spec, approver: str, note: str | None = None) -> Spec:
    """Review and approve a specification. Raises SpecApprovalError if review fails."""
    spec = spec_or_agent if isinstance(spec_or_agent, Spec) else load_agent_spec(spec_or_agent)
    review = review_spec(spec)
    if not review.passed:
        msgs = "; ".join(f"{c.name}: {c.message}" for c in review.errors)
        raise SpecApprovalError(f"{spec.spec_id} failed review: {msgs}")
    content_hash = spec.content_hash
    # One version number, one content: an approved version edited in place must become a new version first.
    other = db.query_one(
        "SELECT content_hash FROM spec_versions WHERE spec_id = ? AND version = ? AND status = 'approved' AND content_hash != ? LIMIT 1",
        [spec.spec_id, spec.version, content_hash],
    )
    if (spec.approved_hash and spec.approved_hash != content_hash) or other:
        raise SpecApprovalError(
            f"{spec.spec_id} v{spec.version} was already approved with different content "
            f"(hash {spec.approved_hash or other['content_hash']}); save the edited specification as a new version, then approve that"
        )
    update_front_matter(
        spec.path,
        {
            "status": "approved",
            "approved_by": approver,
            "approved_on": date.today().isoformat(),
            "approved_hash": content_hash,
        },
    )
    approved = load_spec(spec.path)
    _record(approved, "approved", approved_by=approver, note=note or "approved after review")
    sync_traceability_versions(approved)
    return approved


def _bump(version: str, part: str) -> str:
    major, minor, patch = (int(x) for x in version.split("."))
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def save_new_version(agent_id: str, new_text: str, *, bump: str = "minor", author: str = "dashboard", note: str = "") -> Spec:
    """Write an edited spec as a new *draft* version (approval is reset)."""
    current = load_agent_spec(agent_id)
    path = current.path
    previous_text = path.read_text(encoding="utf-8")
    path.write_text(new_text.replace("\r\n", "\n"), encoding="utf-8")
    try:
        edited = load_spec(path)
    except Exception:
        path.write_text(previous_text, encoding="utf-8")
        raise
    new_version = _bump(current.version, bump)
    update_front_matter(
        path,
        {"version": new_version, "status": "draft", "approved_by": None, "approved_on": None, "approved_hash": None},
    )
    edited = load_spec(path)
    _record(edited, "draft", note=note or f"edited (from v{current.version})", author=author)
    sync_traceability_versions(edited)
    return edited


def history(spec_id: str) -> list[dict[str, Any]]:
    return db.query(
        "SELECT id, spec_id, version, status, content_hash, approved_by, approved_at, change_note, author, created_at "
        "FROM spec_versions WHERE spec_id = ? ORDER BY id DESC",
        [spec_id],
    )


def version_content(version_row_id: int) -> str:
    row = db.query_one("SELECT content FROM spec_versions WHERE id = ?", [version_row_id])
    return row["content"] if row else ""


def diff_versions(old_row_id: int, new_row_id: int) -> str:
    a = version_content(old_row_id).splitlines()
    b = version_content(new_row_id).splitlines()
    return "\n".join(difflib.unified_diff(a, b, fromfile=f"version#{old_row_id}", tofile=f"version#{new_row_id}", lineterm=""))


# ---------------------------------------------------------------------------
# impact analysis
# ---------------------------------------------------------------------------
def impact_analysis(agent_id: str) -> dict[str, Any]:
    """Which assets and agents are affected when this agent's specification changes."""
    spec = load_agent_spec(agent_id)
    downstream = []
    for other in config.AGENT_ORDER:
        if other == agent_id:
            continue
        try:
            if agent_id in load_agent_spec(other).depends_on:
                downstream.append(other)
        except Exception:
            continue
    if agent_id != "report_generation":
        downstream.append("report_generation") if "report_generation" not in downstream else None
    # Same rule as `regression --changed`: the last agent or regression run must cover this spec and this code.
    from qa_framework.evaluation.promptfoo_runner import implementation_version
    from qa_framework.evaluation.regression import latest_run

    last = latest_run(agent_id)
    last_eval = {k: last.get(k) for k in ("eval_run_id", "eval_type", "spec_hash", "spec_version", "agent_version", "started_at")} if last else None
    ok, reason = approval_state(spec)
    return {
        "agent_id": agent_id,
        "spec_id": spec.spec_id,
        "version": spec.version,
        "content_hash": spec.content_hash,
        "approval": reason,
        "requirements": spec.requirements,
        "evaluation_config": spec.evaluation.get("config"),
        "evaluation_dataset": spec.evaluation.get("dataset"),
        "acceptance_criteria": [ac.id for ac in spec.acceptance_criteria],
        "downstream_agents": downstream,
        "last_evaluation": last_eval,
        "needs_reevaluation": (last_eval is None) or last_eval.get("spec_hash") != spec.content_hash or last_eval.get("agent_version") != implementation_version(agent_id),
    }


def doc_by_path(rel_path: str) -> Spec:
    return load_spec(Path(config.ROOT) / rel_path)
