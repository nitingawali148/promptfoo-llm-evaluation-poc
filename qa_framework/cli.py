"""Command line interface: ``python -m qa_framework <command>``.

Commands
  spec review|approve|sync|impact|history
  providers
  run-agent      <agent_id> --input FILE
  run-workflow   --input FILE [--agents a,b] [--evaluate]
  evaluate       <agent_id|all> [--target provider:model ...] [--repeat N]
  evaluate-workflow
  compare        <agent_id> --target provider:model --target provider:model
  regression     <agent_id|--changed> [--baseline EVAL_RUN_ID]
  report         <type> [--format html|csv|json] [--agent ID] [--eval-run ID]
  sut-run        run the sample system-under-test pytest suite and convert results
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from qa_framework import config


def _print_json(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def _targets(values: list[str] | None) -> list[tuple[str, str | None]] | None:
    if not values:
        return None
    out = []
    for v in values:
        provider, _, model = v.partition(":")
        out.append((provider, model or None))
    return out


# ---------------------------------------------------------------------------
def cmd_spec(args) -> int:
    from qa_framework.sdd import spec_registry
    from qa_framework.sdd.spec_loader import load_agent_spec, load_all_agent_specs, load_workflow_spec
    from qa_framework.sdd.spec_review import review_spec

    def targets():
        if args.all or not args.agent:
            return load_all_agent_specs() + [load_workflow_spec()]
        return [load_agent_spec(args.agent)]

    if args.action == "review":
        failed = 0
        for spec in targets():
            r = review_spec(spec)
            mark = "PASS" if r.passed else "FAIL"
            print(f"[{mark}] {r.spec_id:<14} {str(r.agent_id):<22} v{r.version}  errors={len(r.errors)} warnings={len(r.warnings)}")
            for c in r.errors + r.warnings:
                print(f"        {c.severity:<7} {c.name}: {c.message}")
            failed += 0 if r.passed else 1
        return 1 if failed else 0
    if args.action == "approve":
        if not args.by:
            print("--by <approver name> is required", file=sys.stderr)
            return 2
        for spec in targets():
            ok, _ = spec_registry.approval_state(spec)
            if ok:
                print(f"{spec.spec_id} v{spec.version} already approved ({spec.approved_hash})")
                continue
            approved = spec_registry.approve_spec(spec, args.by, args.note)
            print(f"approved {approved.spec_id} v{approved.version} hash={approved.approved_hash} by {args.by}")
        return 0
    if args.action == "sync":
        _print_json(spec_registry.sync_specs())
        return 0
    if args.action == "impact":
        _print_json(spec_registry.impact_analysis(args.agent))
        return 0
    if args.action == "history":
        spec = load_agent_spec(args.agent)
        _print_json(spec_registry.history(spec.spec_id))
        return 0
    if args.action == "status":
        for spec in targets():
            ok, reason = spec_registry.approval_state(spec)
            print(f"{spec.spec_id:<14} {str(spec.agent_id):<22} v{spec.version:<7} {'OK ' if ok else 'BLOCKED'} {reason}")
        return 0
    return 2


def cmd_providers(args) -> int:
    from qa_framework.llm.providers import provider_status

    _print_json(provider_status(live=args.live))
    return 0


def cmd_run_agent(args) -> int:
    from qa_framework.agents.registry import create_agent

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    agent = create_agent(args.agent, llm_provider=args.provider, model=args.model)
    result = agent.run(payload)
    _print_json(result.summary())
    _print_json(result.output)
    return 0 if result.status in ("completed", "rejected") else 1


def cmd_run_workflow(args) -> int:
    from qa_framework.workflow.runner import run_workflow

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    if args.execution_results:
        payload["execution_results"] = json.loads(Path(args.execution_results).read_text(encoding="utf-8"))
    selected = [a for a in (args.agents or "").split(",") if a]
    state = run_workflow(
        payload,
        selected_agents=selected,
        llm_provider=args.provider,
        model=args.model,
        evaluate_after_each=args.evaluate,
        source="cli",
    )
    _print_json({"run_id": state["run_id"], "statuses": state["statuses"], "skip_reasons": state.get("skip_reasons"), "errors": state.get("errors"), "evaluations": state.get("evaluations")})
    return 0


def cmd_evaluate(args) -> int:
    from qa_framework.evaluation.promptfoo_runner import run_agent_evaluation

    agents = config.AGENT_ORDER if args.agent == "all" else [args.agent]
    rc = 0
    for agent_id in agents:
        summary = run_agent_evaluation(
            agent_id,
            targets=_targets(args.target),
            repeat=args.repeat,
            eval_type="agent",
            label=args.label,
            grader=args.grader,
        )
        _print_json(summary)
        rc |= 0 if summary.get("status") == "completed" else 1
    return rc


def cmd_evaluate_workflow(args) -> int:
    from qa_framework.evaluation.promptfoo_runner import run_workflow_evaluation

    summary = run_workflow_evaluation(targets=_targets(args.target), label=args.label, grader=args.grader)
    _print_json(summary)
    return 0 if summary.get("status") == "completed" else 1


def cmd_compare(args) -> int:
    from qa_framework.evaluation.promptfoo_runner import run_agent_evaluation

    targets = _targets(args.target)
    if not targets or len(targets) < 2:
        print("compare needs at least two --target provider:model values", file=sys.stderr)
        return 2
    agents = config.AGENT_ORDER if args.agent == "all" else [args.agent]
    rc = 0
    for agent_id in agents:
        summary = run_agent_evaluation(agent_id, targets=targets, eval_type="comparison", label=args.label, grader=args.grader)
        _print_json(summary)
        rc |= 0 if summary.get("status") == "completed" else 1
    return rc


def cmd_regression(args) -> int:
    from qa_framework.evaluation.regression import changed_agents, compare_runs, run_regression

    if args.changed:
        agents = changed_agents()
        print(f"agents with changed spec/implementation since last evaluation: {agents}")
    else:
        agents = [args.agent]
    rc = 0
    for agent_id in agents:
        if args.current and args.baseline:
            _print_json(compare_runs(args.baseline, args.current))
        else:
            result = run_regression(agent_id, baseline_eval_run_id=args.baseline)
            _print_json(result)
            rc |= 0 if result.get("status") == "completed" else 1
    return rc


def cmd_report(args) -> int:
    from qa_framework.reporting.reports import build_report, save_report

    try:
        report = build_report(args.type, agent_id=args.agent, eval_run_id=args.eval_run, baseline=args.baseline)
    except ValueError as exc:
        print(f"cannot build {args.type} report: {exc}", file=sys.stderr)
        return 2
    for fmt in (args.format or ["html", "csv", "json"]):
        path = save_report(report, fmt)
        print(f"{fmt}: {path}")
    return 0


def cmd_sut_run(args) -> int:
    from qa_framework.integrations.sample_sut import run_sample_suite

    results, path = run_sample_suite()
    print(f"{len(results)} results written to {path}")
    _print_json([{k: r[k] for k in ('test_case_id', 'status')} for r in results])
    return 0


# ---------------------------------------------------------------------------
GRADER_HELP = "judge for llm-rubric assertions: groq, nvidia, gemini, key:model or a Promptfoo provider id (default: QA_GRADER_PROVIDER, else the base config)"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m qa_framework", description="AI multi-agent QA evaluation framework")
    sub = p.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("spec", help="SDD: review, approve, sync, status, impact, history")
    sp.add_argument("action", choices=["review", "approve", "sync", "status", "impact", "history"])
    sp.add_argument("--agent")
    sp.add_argument("--all", action="store_true")
    sp.add_argument("--by", help="approver name")
    sp.add_argument("--note")
    sp.set_defaults(func=cmd_spec)

    pp = sub.add_parser("providers", help="LLM provider availability")
    pp.add_argument("--live", action="store_true", help="query live model lists")
    pp.set_defaults(func=cmd_providers)

    ra = sub.add_parser("run-agent", help="execute one agent")
    ra.add_argument("agent")
    ra.add_argument("--input", required=True)
    ra.add_argument("--provider")
    ra.add_argument("--model")
    ra.set_defaults(func=cmd_run_agent)

    rw = sub.add_parser("run-workflow", help="execute the LangGraph workflow")
    rw.add_argument("--input", required=True)
    rw.add_argument("--execution-results")
    rw.add_argument("--agents", help="comma separated subset; dependencies are added")
    rw.add_argument("--provider")
    rw.add_argument("--model")
    rw.add_argument("--evaluate", action="store_true", help="Promptfoo post-execution evaluation after each agent")
    rw.set_defaults(func=cmd_run_workflow)

    ev = sub.add_parser("evaluate", help="Promptfoo evaluation of one agent or all")
    ev.add_argument("agent")
    ev.add_argument("--target", action="append", help="provider:model (repeatable)")
    ev.add_argument("--repeat", type=int, default=1)
    ev.add_argument("--label")
    ev.add_argument("--grader", help=GRADER_HELP)
    ev.set_defaults(func=cmd_evaluate)

    ew = sub.add_parser("evaluate-workflow", help="Promptfoo end-to-end workflow evaluation")
    ew.add_argument("--target", action="append")
    ew.add_argument("--label")
    ew.add_argument("--grader", help=GRADER_HELP)
    ew.set_defaults(func=cmd_evaluate_workflow)

    cp = sub.add_parser("compare", help="cross-model comparison")
    cp.add_argument("agent")
    cp.add_argument("--target", action="append", required=True)
    cp.add_argument("--label")
    cp.add_argument("--grader", help=GRADER_HELP)
    cp.set_defaults(func=cmd_compare)

    rg = sub.add_parser("regression", help="regression evaluation")
    rg.add_argument("agent", nargs="?")
    rg.add_argument("--changed", action="store_true")
    rg.add_argument("--baseline")
    rg.add_argument("--current")
    rg.set_defaults(func=cmd_regression)

    rp = sub.add_parser("report", help="generate a report")
    rp.add_argument("type", choices=["agent", "consolidated", "sdd", "regression", "security", "provider"])
    rp.add_argument("--format", action="append", choices=["html", "csv", "json"])
    rp.add_argument("--agent")
    rp.add_argument("--eval-run")
    rp.add_argument("--baseline")
    rp.set_defaults(func=cmd_report)

    sr = sub.add_parser("sut-run", help="run sample SUT tests and convert results")
    sr.set_defaults(func=cmd_sut_run)
    return p


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    config.ensure_dirs()
    args = build_parser().parse_args(argv)
    return int(args.func(args) or 0)
