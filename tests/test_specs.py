"""SDD: specification loading, review, hashing and approval state."""

from __future__ import annotations

import shutil

import pytest

from qa_framework import config
from qa_framework.sdd.spec_loader import DIMENSIONS, MANDATORY_SECTIONS, load_all_agent_specs, load_spec, load_workflow_spec, update_front_matter
from qa_framework.sdd.spec_registry import approval_state
from qa_framework.sdd.spec_review import review_spec

SPECS = load_all_agent_specs() + [load_workflow_spec()]


def test_every_agent_has_a_spec():
    assert [s.agent_id for s in load_all_agent_specs()] == config.AGENT_ORDER


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.spec_id)
def test_spec_passes_review(spec):
    review = review_spec(spec)
    assert review.passed, [f"{c.name}: {c.message}" for c in review.errors]


@pytest.mark.parametrize("spec", SPECS, ids=lambda s: s.spec_id)
def test_spec_structure(spec):
    assert all(spec.section(name).strip() for name in MANDATORY_SECTIONS)
    acs = spec.acceptance_criteria
    assert len(acs) >= 3
    assert any(a.critical for a in acs)
    assert all(a.id.startswith(f"AC-{spec.prefix}-") for a in acs)
    assert all(a.dimension in DIMENSIONS for a in acs)
    assert spec.processing_instructions.strip()


@pytest.mark.parametrize("spec", load_all_agent_specs(), ids=lambda s: s.spec_id)
def test_agent_spec_has_schemas_and_eval_assets(spec):
    assert spec.input_schema and spec.output_schema
    assert (config.ROOT / spec.evaluation["config"]).exists()
    assert (config.ROOT / spec.evaluation["dataset"]).exists()


def _copy_spec(tmp_path, spec):
    """Copy a spec and its schema folder to tmp_path so tests never touch specs/."""
    shutil.copytree(spec.path.parent / "schemas", tmp_path / "schemas")
    work = tmp_path / spec.path.name
    shutil.copy(spec.path, work)
    return work


def test_content_hash_is_stable_and_ignores_approval_fields(tmp_path):
    src = load_all_agent_specs()[0]
    work = _copy_spec(tmp_path, src)
    before = load_spec(work).content_hash
    assert before == src.content_hash
    update_front_matter(work, {"approved_by": "Someone Else", "approved_on": "2030-01-01"})
    assert load_spec(work).content_hash == before


def test_editing_an_approved_spec_blocks_the_agent(tmp_path):
    """Changing behaviour-defining content after approval must invalidate the approval."""
    work = _copy_spec(tmp_path, load_all_agent_specs()[0])
    ok, _ = approval_state(load_spec(work))
    assert ok, "fixture spec should start approved"
    text = work.read_text(encoding="utf-8").replace("## 6. Processing Instructions\n", "## 6. Processing Instructions\n\n0. An extra rule added after approval.\n", 1)
    work.write_text(text, encoding="utf-8")
    ok, reason = approval_state(load_spec(work))
    assert not ok and "modified after approval" in reason
    update_front_matter(work, {"status": "draft"})
    ok, reason = approval_state(load_spec(work))
    assert not ok and "draft" in reason


def test_review_rejects_spec_without_acceptance_criteria(tmp_path):
    work = _copy_spec(tmp_path, load_all_agent_specs()[0])
    text = work.read_text(encoding="utf-8")
    start = text.index("acceptance_criteria:")
    end = text.index("\n---", start)
    work.write_text(text[:start] + "acceptance_criteria: []" + text[end:], encoding="utf-8")
    review = review_spec(load_spec(work))
    assert not review.passed


def test_traceability_csv_follows_spec_version(tmp_path, monkeypatch):
    import csv
    from types import SimpleNamespace

    from qa_framework.sdd.spec_registry import sync_traceability_versions

    csv_copy = tmp_path / "trace.csv"
    shutil.copy(config.TRACEABILITY_CSV, csv_copy)
    monkeypatch.setattr(config, "TRACEABILITY_CSV", csv_copy)
    sync_traceability_versions(SimpleNamespace(spec_id="SPEC-AGT-001", version="9.9.9", status="draft"))
    rows = {r["spec_id"]: r for r in csv.DictReader(csv_copy.open(encoding="utf-8", newline=""))}
    assert (rows["SPEC-AGT-001"]["spec_version"], rows["SPEC-AGT-001"]["spec_status"]) == ("9.9.9", "draft")
    assert rows["SPEC-AGT-002"]["spec_version"] == load_all_agent_specs()[1].version
