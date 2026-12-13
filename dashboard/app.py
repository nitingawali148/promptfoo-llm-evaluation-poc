"""Promptfoo Dashboard: live Promptfoo evals of the eight QA agents against their specs.

One card per acceptance criterion. Every Run button writes a Promptfoo config for
that criterion and the chosen test cases, runs the real ``promptfoo eval`` CLI
against the real agent (evaluation/providers/agent_provider.py), stores the
results and paints them. On load, each card shows its latest stored result for
the selected model.

    .venv\\Scripts\\python.exe -m uvicorn dashboard.app:app --port 8207

The Streamlit management console (SDD, workflow runs, monitoring, comparison,
regression, reports) is ``streamlit run dashboard/console.py``.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import HTMLResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from fastapi.templating import Jinja2Templates  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from starlette.concurrency import run_in_threadpool  # noqa: E402

from dashboard import catalog, runner  # noqa: E402
from qa_framework import config  # noqa: E402
from qa_framework.evaluation import judges  # noqa: E402
from qa_framework.storage import db  # noqa: E402

HERE = Path(__file__).resolve().parent
config.ensure_dirs()
db.init_db()

app = FastAPI(title="Promptfoo Dashboard", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
templates = Jinja2Templates(directory=str(HERE / "templates"))

# The Promptfoo CLI takes a few seconds to report its version: read it in the background.
threading.Thread(target=runner.promptfoo_info, name="promptfoo-version", daemon=True).start()


class RunItem(BaseModel):
    key: str
    offset: int = 0
    sample: int = 1


class RunRequest(BaseModel):
    agent: str
    items: list[RunItem] = Field(min_length=1)
    model: str | None = None
    judge: str | None = None


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    agents = catalog.agents()
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "cards": [c.as_dict() for c in catalog.cards()],
            "categories": [{"key": c, "label": "All" if c == "all" else catalog.category_label(c)} for c in catalog.categories()],
            "agents": agents,
            "default_agent": agents[0]["agent_id"] if agents else "all",
            "models": runner.model_options(),
            "default_model": runner.default_model(),
            "judges": judges.options(),
            "default_judge": judges.default_judge(),
        },
    )


@app.get("/api/catalog")
def api_catalog():
    return {"cards": [c.as_dict() for c in catalog.cards()], "categories": catalog.categories(), "agents": catalog.agents()}


@app.get("/api/status")
async def api_status(agent: str = "all", model: str | None = None, judge: str | None = None):
    return await run_in_threadpool(runner.status, agent, model, judge)


@app.get("/api/results")
async def api_results(model: str | None = None):
    return await run_in_threadpool(runner.stored_results, model)


@app.get("/api/tokens")
def api_tokens():
    return runner.METER.snapshot()


@app.post("/api/tokens/reset")
def api_tokens_reset():
    runner.METER.reset()
    return runner.METER.snapshot()


@app.post("/api/run")
async def api_run(req: RunRequest):
    # Promptfoo runs as a subprocess: keep the event loop free meanwhile.
    return await run_in_threadpool(runner.run_cards, req.agent, [i.model_dump() for i in req.items], req.model, req.judge)
