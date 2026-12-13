"""Run the sample SUT pytest suite and convert its JUnit XML into execution results."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from qa_framework import config
from qa_framework.integrations.junit import junit_to_execution_results

SUT_RESULTS_DIR = config.RESULTS_DIR / "sut"
LATEST_RESULTS = config.SAMPLES_DIR / "sut_execution_results.json"


def run_sample_suite(requirement_id: str = "APP-REQ-101") -> tuple[list[dict[str, Any]], Path]:
    SUT_RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    xml_path = SUT_RESULTS_DIR / f"junit-{stamp}.xml"
    env = dict(os.environ)
    env["PYTHONPATH"] = str(config.ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    subprocess.run(
        [sys.executable, "-m", "pytest", str(config.ROOT / "sample_sut" / "tests"), f"--junitxml={xml_path}", "-q", "-p", "no:cacheprovider"],
        cwd=str(config.ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    results = junit_to_execution_results(xml_path, requirement_id=requirement_id)
    json_path = SUT_RESULTS_DIR / f"execution-results-{stamp}.json"
    json_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    LATEST_RESULTS.parent.mkdir(parents=True, exist_ok=True)
    LATEST_RESULTS.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results, json_path
