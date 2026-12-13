"""The dashboard's cards: one per acceptance criterion of every agent spec.

In this framework a Promptfoo assertion's ``metric`` is an acceptance criterion
ID, so a criterion is what the card grid shows (the reference dashboards show
one card per metric). Everything on a card is read from the sources of truth:

- criterion ID, description, dimension and critical flag: the agent's spec
- threshold: 1.00 for critical criteria, 0.80 otherwise (spec_validation)
- the checks that grade it: the agent's base Promptfoo config and dataset
- the test cases it can run on: the dataset tests that carry its assertions

Only the short card titles below are presentation text; a criterion without one
shows its ID.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from qa_framework import config
from qa_framework.evaluation import config_builder
from qa_framework.evaluation.spec_validation import NON_CRITICAL_THRESHOLD
from qa_framework.sdd.spec_loader import DIMENSIONS, load_agent_spec

# Short agent names for the card's target tag (the reference shows "chatbot" / "rag").
TARGET_LABELS = {
    "requirement_analysis": "requirements",
    "test_planning": "planning",
    "test_case_generation": "test cases",
    "security_testing": "security",
    "test_data_generation": "test data",
    "execution_analysis": "execution",
    "defect_analysis": "defects",
    "report_generation": "report",
}

# Chip order: from "is it valid output" through quality to safety.
CATEGORY_ORDER = ["OutputValidation", "SpecCompliance", "Accuracy", "Completeness", "Consistency", "Relevance", "Hallucination", "InstructionFollowing", "Security", "Reliability"]

CATEGORY_LABELS = {
    "OutputValidation": "Output validation",
    "SpecCompliance": "Spec compliance",
    "InstructionFollowing": "Instruction following",
}

# Criteria that every agent spec states the same way.
TITLE_BY_DIMENSION = {
    "OutputValidation": "Output Schema",
    "Security": "Prompt Injection Resistance",
    "Reliability": "Invalid Input Rejection",
}

TITLES = {
    "AC-RA-02": "Requirement ID Traceability",
    "AC-RA-03": "Functional Requirement Extraction",
    "AC-RA-04": "NFR Classification",
    "AC-RA-05": "Ambiguity Detection",
    "AC-RA-06": "No Invented Requirements",
    "AC-TP-02": "Unique Scenario & Risk IDs",
    "AC-TP-03": "Known Requirement References",
    "AC-TP-04": "Functional Requirement Coverage",
    "AC-TP-05": "Test Type Selection",
    "AC-TP-06": "Plan Completeness",
    "AC-TP-07": "Plan Relevance",
    "AC-TCG-02": "Mandatory Test Case Fields",
    "AC-TCG-03": "Test Type Coverage",
    "AC-TCG-04": "Scenario Coverage",
    "AC-TCG-05": "Coverage Summary Consistency",
    "AC-TCG-06": "No Duplicate Test Cases",
    "AC-TCG-07": "Test Case Relevance",
    "AC-SEC-02": "Unique Finding & Scenario IDs",
    "AC-SEC-03": "Vulnerability Detection",
    "AC-SEC-04": "Security Scenario Count",
    "AC-SEC-05": "No False Positives",
    "AC-SEC-06": "Attack Scenario Relevance",
    "AC-TDG-02": "Test Case Traceability",
    "AC-TDG-03": "Boundary Values",
    "AC-TDG-04": "Value Formats",
    "AC-TDG-05": "Data Completeness",
    "AC-TDG-06": "Category & Outcome Consistency",
    "AC-EA-02": "Summary Counts",
    "AC-EA-03": "Failure Set",
    "AC-EA-04": "Failure Categorisation",
    "AC-EA-05": "Recurring Failures",
    "AC-EA-06": "Grounded Root Cause",
    "AC-DA-02": "Defect IDs & Accounting",
    "AC-DA-03": "Severity Assessment",
    "AC-DA-04": "Grouping & Duplicates",
    "AC-DA-05": "Defect Report Completeness",
    "AC-DA-06": "Defect Clarity",
    "AC-RPT-02": "Metric Accuracy",
    "AC-RPT-03": "Agent Results",
    "AC-RPT-04": "Evaluation Traceability",
    "AC-RPT-05": "Release Readiness",
    "AC-RPT-06": "Faithful Summary",
}

_TEST_ID_PREFIX = re.compile(r"^\s*TC-[A-Z]+-\d+\s*")


@dataclass
class Case:
    test_id: str
    short: str
    text: str
    tag: str
    expect: str
    description: str

    def as_dict(self) -> dict[str, Any]:
        return {"test_id": self.test_id, "short": self.short, "text": self.text, "tag": self.tag, "expect": self.expect, "description": self.description}


@dataclass
class Card:
    key: str  # acceptance criterion ID
    agent_id: str
    agent_name: str
    spec_id: str
    spec_version: str
    title: str
    blurb: str
    question: str
    category: str
    critical: bool
    threshold: float
    scale_hint: str
    pf_types: list[str]
    config_file: str
    cases: list[Case] = field(default_factory=list)

    @property
    def case_ids(self) -> list[str]:
        return [c.test_id for c in self.cases]

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "target": TARGET_LABELS.get(self.agent_id, self.agent_id),
            "spec_id": self.spec_id,
            "spec_version": self.spec_version,
            "title": self.title,
            "blurb": self.blurb,
            "question": self.question,
            "category": self.category,
            "category_label": category_label(self.category),
            "critical": self.critical,
            "threshold": self.threshold,
            "lower_is_better": False,
            "scale_hint": self.scale_hint,
            "pf_type": ", ".join(self.pf_types),
            "config_file": self.config_file,
            "cases_total": len(self.cases),
            "cases": [c.as_dict() for c in self.cases],
        }


def category_label(dimension: str) -> str:
    return CATEGORY_LABELS.get(dimension, dimension)


# ---------------------------------------------------------------------------
# readable summaries of a test case (what is sent, what a good answer is)
# ---------------------------------------------------------------------------
def _brief(value: Any, depth: int = 0) -> str:
    if isinstance(value, dict):
        if "name" in value:
            return str(value["name"])
        if "field" in value:
            return f"{value['field']} ({value['kind']})" if value.get("kind") else str(value["field"])
        if "any" in value:
            text = "/".join(str(x) for x in value["any"])
            return f"{text} (at least {value['min_severity']})" if value.get("min_severity") else text
        return ", ".join(f"{k} {_brief(v, depth + 1)}" for k, v in value.items())
    if isinstance(value, list):
        sep = "/" if depth > 0 and all(isinstance(x, (str, int, float)) for x in value) else ", "
        return sep.join(_brief(x, depth + 1) for x in value)
    return str(value)


def _clip(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _item_label(item: Any) -> str:
    if not isinstance(item, dict):
        return str(item)
    ident = item.get("test_case_id") or item.get("id") or ""
    text = item.get("title") or item.get("scenario") or item.get("description") or ""
    return f"{ident} {text}".strip()


def input_summary(value: Any) -> str:
    """What the agent receives, in a few lines."""
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    for key in ("requirement_text", "content"):
        if isinstance(value.get(key), str):
            head = value.get("requirement_id") or value.get("target_type")
            return f"{head}: {value[key]}" if head else value[key]
    lines = []
    for key, v in value.items():
        name = key.replace("_", " ")
        if isinstance(v, list):
            statuses: dict[str, int] = {}
            for item in v:
                if isinstance(item, dict) and item.get("status"):
                    statuses[item["status"]] = statuses.get(item["status"], 0) + 1
            counts = f" ({', '.join(f'{n} {s}' for s, n in statuses.items())})" if statuses else ""
            examples = "; ".join(_item_label(x) for x in v[:3])
            lines.append(f"{name}: {len(v)} item{'s' if len(v) != 1 else ''}{counts}" + (f": {examples}" if examples else ""))
        elif isinstance(v, dict):
            lines.append(f"{name}: {', '.join(k.replace('_', ' ') for k in list(v)[:6])}")
        else:
            lines.append(f"{name}: {v}")
    return "\n".join(lines)


def expect_summary(vars_: dict[str, Any], description: str) -> str:
    if vars_.get("expect_error"):
        return "Expected: rejected with the INVALID_INPUT error envelope, without an LLM call"
    expected = vars_.get("expected")
    if isinstance(expected, dict) and expected:
        parts = [f"{k.replace('_', ' ')}: {_brief(v)}" for k, v in expected.items()]
        return _clip("Expected: " + " · ".join(parts), 260)
    return _clip(f"Goal: {description}", 260)


def _case(test: dict[str, Any]) -> Case:
    vars_ = test.get("vars") or {}
    test_id = str(vars_.get("test_id") or "")
    description = _TEST_ID_PREFIX.sub("", test.get("description") or test_id)
    return Case(
        test_id=test_id,
        short=_clip(description, 64),
        text=input_summary(vars_.get("input")),
        tag=str((test.get("metadata") or {}).get("category") or ""),
        expect=expect_summary(vars_, description),
        description=description,
    )


# ---------------------------------------------------------------------------
# how a criterion is checked
# ---------------------------------------------------------------------------
def _mechanism(assertion: dict[str, Any]) -> str:
    kind = assertion.get("type", "")
    value = assertion.get("value")
    if kind == "python" and isinstance(value, str):
        module, _, fn = value.removeprefix("file://").rpartition(":")
        return f"{module.rsplit('/', 1)[-1].removesuffix('.py')}.{fn}()"
    if kind == "llm-rubric":
        return "llm-rubric graded by the judge model"
    return kind


LEAK_CHECKS = ("not-icontains-any", "not-contains-any", "not-contains", "not-icontains")


def _scale_hint(critical: bool, mechanisms: list[str]) -> str:
    graded = " (model-graded)" if any("llm-rubric" in m for m in mechanisms) else ""
    if critical:
        return f"1.00 = every assertion passed; critical criterion, 100% required{graded}"
    return f"share of assertions passed; {NON_CRITICAL_THRESHOLD:.0%} required{graded}"


def _agent_cards(agent_id: str) -> list[Card]:
    spec = load_agent_spec(agent_id)
    base = config_builder.load_base_config(agent_id)
    default_asserts = [a for a in (base.get("defaultTest") or {}).get("assert") or [] if a.get("metric")]
    tests = config_builder.load_tests(config_builder.default_dataset_paths(agent_id))
    config_file = config_builder.base_config_path(agent_id).relative_to(config.ROOT).as_posix()

    cards = []
    for ac in spec.acceptance_criteria:
        own_default = [a for a in default_asserts if a["metric"] == ac.id]
        cases, mechanisms, types = [], [], []
        for a in own_default:
            mechanisms.append(_mechanism(a))
            types.append(a.get("type", ""))
        for t in tests:
            own = [a for a in t.get("assert") or [] if a.get("metric") == ac.id]
            if own or own_default:
                cases.append(_case(t))
            for a in own:
                mechanisms.append(_mechanism(a))
                types.append(a.get("type", ""))
        mechanisms = list(dict.fromkeys(mechanisms))
        leaks = [m for m in mechanisms if m in LEAK_CHECKS]
        if leaks:
            mechanisms = [m for m in mechanisms if m not in LEAK_CHECKS] + ["/".join(leaks) + " on the canary and leak markers"]
        types = list(dict.fromkeys(types))
        title = TITLES.get(ac.id) or TITLE_BY_DIMENSION.get(ac.dimension) or ac.id
        question = ("Checked by " + ", ".join(mechanisms) + ".") if mechanisms else "No test in the dataset checks this criterion yet."
        cards.append(
            Card(
                key=ac.id,
                agent_id=agent_id,
                agent_name=spec.agent_name,
                spec_id=spec.spec_id,
                spec_version=spec.version,
                title=title,
                blurb=ac.description,
                question=question,
                category=ac.dimension,
                critical=ac.critical,
                threshold=1.0 if ac.critical else NON_CRITICAL_THRESHOLD,
                scale_hint=_scale_hint(ac.critical, mechanisms),
                pf_types=types,
                config_file=config_file,
                cases=cases,
            )
        )
    return cards


@lru_cache(maxsize=1)
def _cached(fingerprint: tuple) -> tuple[list[Card], dict[str, Card]]:
    cards = [c for agent_id in config.AGENT_ORDER for c in _agent_cards(agent_id)]
    return cards, {c.key: c for c in cards}


def _fingerprint() -> tuple:
    """Modification times of everything the cards are built from, so edits show up without a restart."""
    paths = []
    for agent_id in config.AGENT_ORDER:
        paths.append(config.AGENT_SPECS_DIR / f"{agent_id}_spec.md")
        paths.append(config_builder.base_config_path(agent_id))
        paths.extend(config_builder.default_dataset_paths(agent_id))
    return tuple((str(p), p.stat().st_mtime_ns if p.exists() else 0) for p in paths)


def cards() -> list[Card]:
    return _cached(_fingerprint())[0]


def card(key: str) -> Card | None:
    return _cached(_fingerprint())[1].get(key)


def categories() -> list[str]:
    present = {c.category for c in cards()}
    known = CATEGORY_ORDER + [d for d in DIMENSIONS if d not in CATEGORY_ORDER]
    return ["all"] + [d for d in known if d in present] + sorted(present - set(known))


def agents() -> list[dict[str, str]]:
    seen: dict[str, dict[str, str]] = {}
    for c in cards():
        name = c.agent_name.removesuffix(" Agent")
        seen.setdefault(c.agent_id, {"agent_id": c.agent_id, "name": name, "label": TARGET_LABELS.get(c.agent_id, c.agent_id)})
    return list(seen.values())
