"""Convert JUnit XML test results into the execution_results format of the
Test Execution Analysis Agent (specs/agents/schemas/execution_analysis.input.schema.json)."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

_TC_RE = re.compile(r"tc(\d{3})", re.IGNORECASE)
_EXP_RE = re.compile(r"expected (.+?) but got (.+?)(?:\n|$)", re.IGNORECASE | re.DOTALL)


_PARAM_RE = re.compile(r"\[(.+)\]$")


def _test_case_id(name: str) -> str:
    """TC-NNN from the test name; a parametrized test keeps its parameter (test_tc005_len[7] -> TC-005[7])."""
    m = _TC_RE.search(name)
    if not m:
        return name
    param = _PARAM_RE.search(name)
    return f"TC-{m.group(1)}" + (f"[{param.group(1)}]" if param else "")


def _title(name: str) -> str:
    name = re.sub(r"^test_(tc\d{3}_)?", "", name, flags=re.IGNORECASE)
    return name.replace("_", " ").strip().capitalize()


def junit_to_execution_results(xml_path: Path, requirement_id: str | None = None, max_log: int = 1200) -> list[dict[str, Any]]:
    root = ET.parse(xml_path).getroot()
    results: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for tc in root.iter("testcase"):
        name = tc.get("name", "")
        # IDs must be unique: downstream agents look results up by test_case_id.
        tc_id = _test_case_id(name)
        seen[tc_id] = seen.get(tc_id, 0) + 1
        if seen[tc_id] > 1:
            tc_id = f"{tc_id}#{seen[tc_id]}"
        item: dict[str, Any] = {
            "test_case_id": tc_id,
            "title": _title(name),
            "status": "passed",
            "duration_ms": round(float(tc.get("time", "0") or 0) * 1000, 1),
        }
        if requirement_id:
            item["requirement_id"] = requirement_id
        for tag, status in (("failure", "failed"), ("error", "error"), ("skipped", "skipped")):
            node = tc.find(tag)
            if node is None:
                continue
            item["status"] = status
            message = (node.get("message") or "").strip()
            text = (node.text or "").strip()
            if message:
                item["error_message"] = message[:max_log]
            if text and status != "skipped":
                item["logs"] = text[-max_log:]
            m = _EXP_RE.search(message or text)
            if m:
                item["expected"] = m.group(1).strip().strip("'")[:300]
                item["actual"] = m.group(2).strip().strip("'")[:300]
            break
        results.append(item)
    return results
