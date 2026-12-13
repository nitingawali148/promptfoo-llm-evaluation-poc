"""Load specification documents (Markdown + YAML front matter) and their JSON schemas.

The front matter is the machine-readable contract; the Markdown body holds the
11 mandatory sections. The *Processing Instructions* section and the output
schema are consumed by the agents at runtime, so the specification is the source
of truth for both implementation and evaluation.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from qa_framework import config

MANDATORY_SECTIONS = [
    "Agent Name",
    "Agent Objective",
    "Agent Role",
    "Input Parameters",
    "Expected Output Schema",
    "Processing Instructions",
    "Functional Requirements",
    "Non-Functional Requirements",
    "Error Handling",
    "Evaluation Criteria",
    "Acceptance Criteria",
]

DIMENSIONS = [
    "SpecCompliance",
    "Accuracy",
    "Relevance",
    "Completeness",
    "Consistency",
    "InstructionFollowing",
    "Hallucination",
    "OutputValidation",
    "Security",
    "Reliability",
]

# Front matter fields that record approval; they are excluded from the content hash
# so that approving a spec does not change its hash.
APPROVAL_FIELDS = ("status", "approved_by", "approved_on", "approved_hash")

_FM_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
_SECTION_RE = re.compile(r"^##\s+(?:\d+\.\s*)?(.+?)\s*$", re.MULTILINE)


class SpecError(Exception):
    pass


@dataclass
class AcceptanceCriterion:
    id: str
    description: str
    dimension: str
    critical: bool = False


@dataclass
class Spec:
    path: Path
    front: dict[str, Any]
    body: str
    sections: dict[str, str] = field(default_factory=dict)

    # ---- identity -------------------------------------------------------
    @property
    def spec_id(self) -> str:
        return str(self.front.get("spec_id", ""))

    @property
    def agent_id(self) -> str | None:
        return self.front.get("agent_id")

    @property
    def agent_name(self) -> str:
        return str(self.front.get("agent_name") or self.front.get("title") or self.spec_id)

    @property
    def prefix(self) -> str:
        return str(self.front.get("prefix", ""))

    @property
    def version(self) -> str:
        return str(self.front.get("version", "0.0.0"))

    @property
    def status(self) -> str:
        return str(self.front.get("status", "draft"))

    @property
    def requirements(self) -> list[str]:
        return list(self.front.get("requirements") or [])

    @property
    def depends_on(self) -> list[str]:
        return list(self.front.get("depends_on") or [])

    @property
    def llm(self) -> dict[str, Any]:
        return dict(self.front.get("llm") or {})

    @property
    def evaluation(self) -> dict[str, Any]:
        return dict(self.front.get("evaluation") or {})

    @property
    def is_agent_spec(self) -> bool:
        return bool(self.agent_id) and self.agent_id != "workflow"

    @property
    def rel_path(self) -> str:
        try:
            return self.path.resolve().relative_to(config.ROOT).as_posix()
        except ValueError:  # a spec outside the repository (e.g. a review copy)
            return self.path.resolve().as_posix()

    # ---- acceptance criteria ---------------------------------------------
    @property
    def acceptance_criteria(self) -> list[AcceptanceCriterion]:
        out = []
        for item in self.front.get("acceptance_criteria") or []:
            out.append(
                AcceptanceCriterion(
                    id=str(item.get("id", "")),
                    description=str(item.get("description", "")),
                    dimension=str(item.get("dimension", "")),
                    critical=bool(item.get("critical", False)),
                )
            )
        return out

    @property
    def ac_map(self) -> dict[str, AcceptanceCriterion]:
        return {ac.id: ac for ac in self.acceptance_criteria}

    # ---- schemas ---------------------------------------------------------
    def _schema_path(self, key: str) -> Path | None:
        rel = self.front.get(key)
        if not rel:
            return None
        return (self.path.parent / rel).resolve()

    @property
    def input_schema_path(self) -> Path | None:
        return self._schema_path("input_schema")

    @property
    def output_schema_path(self) -> Path | None:
        return self._schema_path("output_schema")

    @property
    def input_schema(self) -> dict[str, Any] | None:
        p = self.input_schema_path
        return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else None

    @property
    def output_schema(self) -> dict[str, Any] | None:
        p = self.output_schema_path
        return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else None

    # ---- sections --------------------------------------------------------
    def section(self, name: str) -> str:
        return self.sections.get(name.lower(), "").strip()

    @property
    def processing_instructions(self) -> str:
        return self.section("Processing Instructions")

    # ---- hashing / approval ----------------------------------------------
    @property
    def content_hash(self) -> str:
        """Hash of everything that defines behaviour: body, contract fields and schemas."""
        contract = {k: v for k, v in self.front.items() if k not in APPROVAL_FIELDS}
        h = hashlib.sha256()
        h.update(json.dumps(contract, sort_keys=True, default=str).encode("utf-8"))
        h.update(self.body.encode("utf-8"))
        for p in (self.input_schema_path, self.output_schema_path):
            if p and p.exists():
                h.update(p.read_bytes().replace(b"\r\n", b"\n"))
        return h.hexdigest()[:16]

    @property
    def approved_hash(self) -> str | None:
        return self.front.get("approved_hash")

    def raw_text(self) -> str:
        return self.path.read_text(encoding="utf-8")

    def schemas_snapshot(self) -> dict[str, Any]:
        return {"input_schema": self.input_schema, "output_schema": self.output_schema}


def parse_spec_text(text: str, path: Path) -> Spec:
    text = text.replace("\r\n", "\n")
    m = _FM_RE.match(text)
    if not m:
        raise SpecError(f"{path}: missing YAML front matter")
    try:
        front = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError as exc:
        raise SpecError(f"{path}: invalid front matter: {exc}") from exc
    body = text[m.end():]
    sections: dict[str, str] = {}
    matches = list(_SECTION_RE.finditer(body))
    for i, sm in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        sections[sm.group(1).strip().lower()] = body[sm.end():end].strip()
    return Spec(path=path, front=front, body=body, sections=sections)


def load_spec(path: Path | str) -> Spec:
    path = Path(path)
    return parse_spec_text(path.read_text(encoding="utf-8"), path)


def agent_spec_path(agent_id: str) -> Path:
    return config.AGENT_SPECS_DIR / f"{agent_id}_spec.md"


def load_agent_spec(agent_id: str) -> Spec:
    if agent_id == "workflow":
        return load_spec(config.WORKFLOW_SPEC_PATH)
    path = agent_spec_path(agent_id)
    if not path.exists():
        raise SpecError(f"No specification found for agent '{agent_id}' ({path})")
    return load_spec(path)


def load_all_agent_specs() -> list[Spec]:
    return [load_agent_spec(a) for a in config.AGENT_ORDER if agent_spec_path(a).exists()]


def load_workflow_spec() -> Spec:
    return load_spec(config.WORKFLOW_SPEC_PATH)


def all_spec_documents() -> list[Spec]:
    """Every Markdown document under specs/ that has front matter (agents first)."""
    docs: list[Spec] = []
    seen: set[Path] = set()
    for spec in load_all_agent_specs() + [load_workflow_spec()]:
        docs.append(spec)
        seen.add(spec.path.resolve())
    for p in sorted(config.SPECS_DIR.rglob("*.md")):
        if p.resolve() in seen:
            continue
        try:
            docs.append(load_spec(p))
        except SpecError:
            continue
    return docs


def update_front_matter(path: Path, updates: dict[str, Any]) -> None:
    """Update scalar front matter fields in place, preserving formatting and order."""
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    m = _FM_RE.match(text)
    if not m:
        raise SpecError(f"{path}: missing YAML front matter")
    fm_lines = m.group(1).split("\n")
    for key, value in updates.items():
        rendered = "null" if value is None else (yaml.safe_dump(value, default_flow_style=True).strip().removesuffix("...").strip())
        pattern = re.compile(rf"^{re.escape(key)}:.*$")
        for i, line in enumerate(fm_lines):
            if pattern.match(line):
                fm_lines[i] = f"{key}: {rendered}"
                break
        else:
            # insert after the last approval-related key, or at the end
            fm_lines.append(f"{key}: {rendered}")
    new_text = "---\n" + "\n".join(fm_lines) + "\n---\n" + text[m.end():]
    path.write_text(new_text, encoding="utf-8")


@lru_cache(maxsize=1)
def known_requirement_ids() -> frozenset[str]:
    ids: set[str] = set()
    for p in config.REQUIREMENTS_DIR.glob("*.md"):
        ids.update(re.findall(r"\|\s*((?:REQ|NFR|BR)-\d{3})\s*\|", p.read_text(encoding="utf-8")))
    return frozenset(ids)
