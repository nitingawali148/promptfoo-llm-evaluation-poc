"""SDD Phase 3 - specification review.

Checks a specification for completeness before it can be approved:
front matter contract, the 11 mandatory sections, valid JSON schemas, well-formed
acceptance criteria, known requirement IDs, known dependencies, and (as warnings)
the evaluation assets and acceptance-criterion test coverage.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from qa_framework import config
from qa_framework.sdd.spec_loader import (
    DIMENSIONS,
    MANDATORY_SECTIONS,
    Spec,
    known_requirement_ids,
)

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
STATUSES = {"draft", "in_review", "approved", "deprecated"}


@dataclass
class ReviewCheck:
    name: str
    passed: bool
    severity: str  # "error" | "warning"
    message: str


@dataclass
class ReviewResult:
    spec_id: str
    agent_id: str | None
    version: str
    path: str
    checks: list[ReviewCheck] = field(default_factory=list)

    @property
    def errors(self) -> list[ReviewCheck]:
        return [c for c in self.checks if not c.passed and c.severity == "error"]

    @property
    def warnings(self) -> list[ReviewCheck]:
        return [c for c in self.checks if not c.passed and c.severity == "warning"]

    @property
    def passed(self) -> bool:
        return not self.errors

    def add(self, name: str, ok: bool, message: str, severity: str = "error") -> None:
        self.checks.append(ReviewCheck(name, ok, severity, message if not ok else "ok"))

    def as_dict(self) -> dict:
        return {
            "spec_id": self.spec_id,
            "agent_id": self.agent_id,
            "version": self.version,
            "path": self.path,
            "passed": self.passed,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "checks": [c.__dict__ for c in self.checks],
        }


def review_spec(spec: Spec) -> ReviewResult:
    res = ReviewResult(spec.spec_id, spec.agent_id, spec.version, spec.rel_path)
    fm = spec.front
    is_agent = spec.is_agent_spec

    # 1. Front matter contract --------------------------------------------------
    required = ["spec_id", "agent_id", "agent_name", "prefix", "version", "status", "requirements", "acceptance_criteria", "evaluation"]
    if is_agent:
        required += ["input_schema", "output_schema", "llm", "depends_on"]
    missing = [k for k in required if k not in fm or fm.get(k) in (None, "", [])]
    if "depends_on" in missing and fm.get("depends_on") == []:
        missing.remove("depends_on")
    res.add("front_matter.fields", not missing, f"missing front matter fields: {missing}")
    res.add("front_matter.version", bool(SEMVER.match(spec.version)), f"version '{spec.version}' is not semantic (x.y.z)")
    res.add("front_matter.status", spec.status in STATUSES, f"status '{spec.status}' not in {sorted(STATUSES)}")

    # 2. Mandatory sections ------------------------------------------------------
    for name in MANDATORY_SECTIONS:
        content = spec.section(name)
        res.add(f"section.{name}", bool(content), f"section '{name}' missing or empty")
    if is_agent:
        pi = spec.processing_instructions
        numbered = re.findall(r"^\s*\d+\.\s+", pi, re.MULTILINE)
        res.add("section.processing_instructions.numbered", len(numbered) >= 3, "processing instructions need at least 3 numbered rules")

    # 3. Schemas -----------------------------------------------------------------
    if is_agent:
        for key in ("input_schema", "output_schema"):
            path = spec._schema_path(key)
            if not path or not path.exists():
                res.add(f"schema.{key}", False, f"{key} file not found: {fm.get(key)}")
                continue
            try:
                schema = (spec.input_schema if key == "input_schema" else spec.output_schema) or {}
                Draft202012Validator.check_schema(schema)
                ok = schema.get("type") == "object"
                res.add(f"schema.{key}", ok, f"{key} must describe a JSON object")
                if key == "output_schema":
                    res.add("schema.output_schema.required", bool(schema.get("required")), "output schema must declare required fields")
            except (SchemaError, ValueError) as exc:
                res.add(f"schema.{key}", False, f"{key} invalid: {exc}")

    # 4. Acceptance criteria -----------------------------------------------------
    acs = spec.acceptance_criteria
    res.add("ac.present", len(acs) >= 3, "at least 3 acceptance criteria required")
    ids = [a.id for a in acs]
    res.add("ac.unique_ids", len(ids) == len(set(ids)), "duplicate acceptance criterion IDs")
    pat = re.compile(rf"^AC-{re.escape(spec.prefix)}-\d{{2}}$")
    bad_ids = [i for i in ids if not pat.match(i)]
    res.add("ac.id_pattern", not bad_ids, f"IDs not matching AC-{spec.prefix}-NN: {bad_ids}")
    bad_dims = [a.id for a in acs if a.dimension not in DIMENSIONS]
    res.add("ac.dimensions", not bad_dims, f"unknown dimension in {bad_dims}; allowed {DIMENSIONS}")
    empty_desc = [a.id for a in acs if len(a.description) < 10]
    res.add("ac.descriptions", not empty_desc, f"acceptance criteria without a meaningful description: {empty_desc}")
    res.add("ac.critical", any(a.critical for a in acs), "at least one critical acceptance criterion required")
    if is_agent:
        dims = {a.dimension for a in acs}
        for needed in ("OutputValidation", "Security", "Reliability"):
            res.add(f"ac.minimum.{needed}", needed in dims, f"an acceptance criterion in dimension {needed} is mandatory")

    # 5. Requirements traceability ----------------------------------------------
    known = known_requirement_ids()
    unknown = [r for r in spec.requirements if r not in known]
    res.add("requirements.known", not unknown, f"requirement IDs not defined in specs/requirements: {unknown}")

    # 6. Dependencies ------------------------------------------------------------
    bad_deps = [d for d in spec.depends_on if d not in config.AGENT_ORDER]
    res.add("depends_on.known", not bad_deps, f"unknown dependencies: {bad_deps}")

    # 7. Evaluation assets (warnings: created after the spec in SDD order) --------
    ev = spec.evaluation
    for key in ("config", "dataset"):
        rel = ev.get(key)
        ok = bool(rel) and (config.ROOT / rel).exists()
        res.add(f"evaluation.{key}", ok, f"evaluation {key} not found: {rel}", severity="warning")
    thr = ev.get("pass_rate_threshold")
    res.add("evaluation.threshold", isinstance(thr, (int, float)) and 0 < thr <= 1, "evaluation.pass_rate_threshold must be in (0, 1]")

    # 8. Acceptance-criterion coverage by Promptfoo assertions (warning) ----------
    from qa_framework.sdd.traceability import ac_assertion_coverage

    coverage = ac_assertion_coverage(spec)
    uncovered = [ac for ac, n in coverage.items() if n == 0]
    res.add("traceability.ac_coverage", not uncovered, f"acceptance criteria without any Promptfoo assertion: {uncovered}", severity="warning")
    return res


def review_all() -> list[ReviewResult]:
    from qa_framework.sdd.spec_loader import load_all_agent_specs, load_workflow_spec

    return [review_spec(s) for s in load_all_agent_specs() + [load_workflow_spec()]]
