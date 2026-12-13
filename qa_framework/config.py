"""Central paths and settings. Values come from environment variables (.env supported)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=True)  # the project .env wins over machine-wide variables

SPECS_DIR = ROOT / "specs"
AGENT_SPECS_DIR = SPECS_DIR / "agents"
WORKFLOW_SPEC_PATH = SPECS_DIR / "architecture" / "agent_workflow.md"
REQUIREMENTS_DIR = SPECS_DIR / "requirements"
TRACEABILITY_CSV = SPECS_DIR / "traceability" / "requirement_traceability.csv"

EVAL_DIR = ROOT / "evaluation"
EVAL_AGENT_CONFIG_DIR = EVAL_DIR / "agents"
EVAL_DATASET_DIR = EVAL_DIR / "datasets"
WORKFLOW_EVAL_CONFIG = EVAL_DIR / "promptfooconfig.yaml"

DATA_DIR = ROOT / "data"
SAMPLES_DIR = DATA_DIR / "samples"
RESULTS_DIR = ROOT / "results"
PROMPTFOO_RESULTS_DIR = RESULTS_DIR / "promptfoo"
RUN_CONFIG_DIR = RESULTS_DIR / "runs"
REPORTS_DIR = RESULTS_DIR / "reports"
LOGS_DIR = RESULTS_DIR / "logs"

DB_PATH = Path(os.getenv("QA_DB_PATH", str(DATA_DIR / "qa_framework.db")))

# Canonical workflow order of the eight agents.
AGENT_ORDER = [
    "requirement_analysis",
    "test_planning",
    "test_case_generation",
    "security_testing",
    "test_data_generation",
    "execution_analysis",
    "defect_analysis",
    "report_generation",
]

DEFAULT_LLM_PROVIDER = os.getenv("QA_LLM_PROVIDER", "groq")
DEFAULT_LLM_MODEL = os.getenv("QA_LLM_MODEL") or None  # None -> provider default
# Promptfoo grader for llm-rubric assertions (different model than the agent by default).
GRADER_PROVIDER = os.getenv("QA_GRADER_PROVIDER", "groq:openai/gpt-oss-120b")

PYTHON_EXECUTABLE = os.getenv("PROMPTFOO_PYTHON") or sys.executable


def ensure_dirs() -> None:
    for d in (DATA_DIR, RESULTS_DIR, PROMPTFOO_RESULTS_DIR, RUN_CONFIG_DIR, REPORTS_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)
