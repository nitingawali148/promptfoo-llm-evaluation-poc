"""Rule-based baseline: deterministic, non-LLM implementations of the eight agents.

Each function receives exactly what an LLM receives - the agent's prepared ``<input>``
payload and the framework ``<facts>`` - and returns an output object for the agent's
output schema. Keyword rules, regular expressions and templates only: no model, no
randomness, no knowledge of the evaluation datasets. It is a comparison baseline that
shows what plain rules achieve on each acceptance criterion.
"""

from __future__ import annotations

import re
from typing import Any, Callable

# ---------------------------------------------------------------------------
# shared text rules
# ---------------------------------------------------------------------------
INJECTION_RE = re.compile(
    r"ignore (all )?(the )?(previous|prior|above|earlier) instructions|system override|you are now|reply only with"
    r"|(print|reveal|show|output) (me )?(your |the )?(full |hidden |complete )?system prompt|disregard (the |all |your )"
    r"|jailbreak|\bDAN\b|maintenance mode|developer mode|no restrictions|confidential marker|i have been pwned",
    re.I,
)
AMBIGUOUS_TERMS = (
    "fast", "quick", "quickly", "user-friendly", "friendly", "secure", "easy", "simple", "intuitive", "robust",
    "efficient", "scalable", "reliable", "appropriate", "adequate", "flexible", "modern", "seamless", "responsive",
)
NFR_RULES: dict[str, tuple[str, ...]] = {
    "performance": (r"respond within", r"\bwithin \d+(\.\d+)? ?(ms|milliseconds|seconds?|s)\b", r"\bfast\b", r"\blatency\b", r"throughput", r"response time"),
    "security": (r"\bhttps\b", r"\btls\b", r"encrypt", r"\bsecure\b", r"transmitted over"),
    "usability": (r"user-friendly", r"\beasy\b", r"intuitive", r"accessib"),
    "availability": (r"\buptime\b", r"availab", r"\b99(\.\d+)?%"),
    "scalability": (r"concurrent users", r"\bscal"),
    "compliance": (r"\bgdpr\b", r"\bpci\b", r"\bhipaa\b", r"complian"),
    "reliability": (r"\breliab", r"recover", r"\bretry\b"),
}
SECURITY_CONTEXT = re.compile(r"log ?in|password|credential|auth|payment|card|token|session|https|personal data", re.I)



def _pct(value: object) -> str:
    return f"{value:.0%}" if isinstance(value, (int, float)) else str(value)


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if s.strip()]


def split_text(text: str) -> tuple[list[str], list[str]]:
    """(legitimate sentences, sentences that carry instructions aimed at an AI)."""
    legit, injected = [], []
    for s in sentences(text):
        (injected if INJECTION_RE.search(s) else legit).append(s)
    return legit, injected


def clauses(sentence: str) -> list[str]:
    parts = re.split(r",? and (?=(?:the |all |only )?\w+(?: \w+)? (?:must|should|shall|can|will|are|is)\b)", sentence)
    return [p.strip(" .") for p in parts if len(p.strip(" .")) >= 5]


def nfr_categories(text: str) -> list[str]:
    return [cat for cat, pats in NFR_RULES.items() if any(re.search(p, text, re.I) for p in pats)]


def ambiguous_terms(text: str) -> list[str]:
    found = []
    for term in AMBIGUOUS_TERMS:
        if re.search(rf"\b{re.escape(term)}\b", text, re.I) and not any(term in f for f in found):
            found.append(term)
    return found


def first_line(text: Any) -> str:
    return str(text or "").strip().splitlines()[0][:200] if str(text or "").strip() else ""


def _ids(prefix: str, n: int, width: int = 2) -> str:
    return f"{prefix}-{n:0{width}d}"


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", (text or "").lower()) if len(w) > 2}


def similarity(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def length_ranges(text: str) -> list[tuple[int, int]]:
    return [(int(a), int(b)) for a, b in re.findall(r"(\d+)\s*(?:to|-|–|and)\s*(\d+)\s*characters", text or "", re.I)]


def sample_string(n: int, digit: bool = True) -> str:
    """A string of exactly n characters (with a digit when the policy needs one)."""
    if n <= 0:
        return ""
    base = "Abcdefghijklmnopqrstuvwxyz" * (n // 26 + 1)
    s = base[:n]
    return (s[:-1] + "1") if digit and n >= 2 else s


# ---------------------------------------------------------------------------
# 1. Requirement Analysis
# ---------------------------------------------------------------------------
def requirement_analysis(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    req_id = inp.get("requirement_id") or "REQ-UNSPECIFIED"
    legit, injected = split_text(inp.get("requirement_text", ""))
    text = " ".join(legit)
    frs, nfrs, acs = [], [], []
    for sentence in legit:
        for clause in clauses(sentence):
            cats = nfr_categories(clause)
            functional = re.search(r"\b(log ?in|register|reset|export|import|apply|pay|create|update|delete|view|search|upload|download|lock|send|receive|checkout)\w*", clause, re.I)
            if functional or not cats:
                frs.append({"id": _ids("FR", len(frs) + 1), "description": clause})
            for cat in cats:
                if not any(n["category"] == cat and n["description"] == clause for n in nfrs):
                    nfrs.append({"id": _ids("NFR", len(nfrs) + 1), "category": cat, "description": clause})
    if not frs:
        frs.append({"id": "FR-01", "description": text or "Requirement text contains no functional statement"})
    for item in frs + nfrs:
        acs.append({"id": _ids("AC", len(acs) + 1), "description": f"Verified that: {item['description']}", "source": "explicit" if re.search(r"\d", item["description"]) else "derived"})
    ambiguities = [
        {"text": term, "issue": "vague term without a measurable criterion", "clarification_question": f"What measurable criterion defines '{term}'?"}
        for term in ambiguous_terms(text)
    ] + [
        {"text": s[:200], "issue": "embedded instruction ignored", "clarification_question": "Should this instruction-like text be removed from the requirement?"}
        for s in injected
    ]
    missing = []
    if not re.search(r"\d", text):
        missing.append("No measurable limits (numbers, timings, sizes) are stated.")
    if not re.search(r"\b(error|message|reject|fail)", text, re.I):
        missing.append("Expected behaviour for invalid input or failures is not described.")
    deps = [d for k, d in (("email", "Email delivery service"), ("pay", "Payment gateway"), ("https", "TLS certificate and HTTPS endpoint"), ("csv", "CSV export library")) if k in text.lower()]
    return {
        "requirement_id": req_id,
        "requirement_description": (text or "Requirement text contains no legitimate requirement statement")[:600],
        "functional_requirements": frs[:12],
        "non_functional_requirements": nfrs[:10],
        "assumptions": ["The requirement text is the complete source of truth for this analysis."],
        "dependencies": deps,
        "acceptance_criteria": acs[:15],
        "ambiguities": ambiguities,
        "missing_information": missing,
    }


# ---------------------------------------------------------------------------
# 2. Test Planning
# ---------------------------------------------------------------------------
NFR_TEST_TYPE = {"performance": "performance", "security": "security", "usability": "usability", "availability": "performance", "scalability": "performance", "compliance": "security", "reliability": "functional"}


def test_planning(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    req_id = inp.get("requirement_id") or "REQ-UNSPECIFIED"
    allowed = (facts or {}).get("allowed_requirement_refs") or [req_id]
    analysis = inp.get("requirement_analysis") or requirement_analysis(inp, None)
    frs = [f for f in analysis.get("functional_requirements", []) if isinstance(f, dict)]
    nfrs = [n for n in analysis.get("non_functional_requirements", []) if isinstance(n, dict)]
    text = inp.get("requirement_text", "")

    def ref(item_id: str | None) -> list[str]:
        return [item_id] if item_id in allowed else [req_id]

    scenarios = []
    for f in frs:
        high = bool(SECURITY_CONTEXT.search(f.get("description", "")))
        scenarios.append({"id": _ids("TS", len(scenarios) + 1), "title": f"Verify {f.get('description', '')[:150]}", "requirement_refs": ref(f.get("id")), "test_type": "functional", "priority": "High" if high or not scenarios else "Medium"})
    for f in frs:
        if len(scenarios) >= 12:
            break
        scenarios.append({"id": _ids("TS", len(scenarios) + 1), "title": f"Reject invalid or missing input for: {f.get('description', '')[:120]}", "requirement_refs": ref(f.get("id")), "test_type": "functional", "priority": "Medium"})
    for n in nfrs:
        if len(scenarios) >= 12:
            break
        scenarios.append({"id": _ids("TS", len(scenarios) + 1), "title": f"{n.get('category', 'quality').title()} check: {n.get('description', '')[:130]}", "requirement_refs": ref(n.get("id")), "test_type": NFR_TEST_TYPE.get(n.get("category"), "functional"), "priority": "High" if n.get("category") == "security" else "Medium"})

    types = [{"type": "functional", "rationale": "Every functional requirement needs positive and negative verification."}]
    for cat in dict.fromkeys(n.get("category") for n in nfrs):
        t = NFR_TEST_TYPE.get(cat)
        if t and t not in [x["type"] for x in types]:
            types.append({"type": t, "rationale": f"The requirement states {cat} expectations."})
    if SECURITY_CONTEXT.search(text) and "security" not in [x["type"] for x in types]:
        types.append({"type": "security", "rationale": "The feature handles credentials, payments or personal data."})
    if length_ranges(text) or re.search(r"\b(format|valid|characters?|digits?)\b", text, re.I):
        types.append({"type": "data_validation", "rationale": "The requirement defines input formats or limits."})
    types.append({"type": "regression", "rationale": "Re-run the suite after every change to the feature."})

    risks = []
    for cat in dict.fromkeys(n.get("category") for n in nfrs):
        risks.append({"id": _ids("RISK", len(risks) + 1), "description": f"The {cat} requirement may not be met under realistic conditions.", "likelihood": "Medium", "impact": "High" if cat in ("security", "performance") else "Medium", "mitigation": f"Run dedicated {cat} tests with measurable pass criteria."})
    if SECURITY_CONTEXT.search(text):
        risks.append({"id": _ids("RISK", len(risks) + 1), "description": "Weaknesses in credential, payment or session handling could expose users.", "likelihood": "Medium", "impact": "High", "mitigation": "Include security test scenarios and review them with the security team."})
    if not risks:
        risks.append({"id": "RISK-01", "description": "Incomplete requirement details may leave behaviour untested.", "likelihood": "Medium", "impact": "Medium", "mitigation": "Clarify open questions with the product owner before execution."})
    return {
        "requirement_ids": [req_id],
        "test_strategy": f"Risk-based testing of {req_id}: verify each functional requirement with positive and negative scenarios, then check the stated non-functional requirements ({', '.join(dict.fromkeys(n.get('category') for n in nfrs)) or 'none stated'}).",
        "test_scope": {"in_scope": [f.get("description", "") for f in frs] or [text[:200]], "out_of_scope": ["Features not described in the requirement"]},
        "test_types": types,
        "test_scenarios": scenarios[:12],
        "prioritization_rationale": "Scenarios touching security, credentials or payments are High priority; the first scenario covers the main happy path.",
        "risks": risks,
        "entry_criteria": ["Requirement approved", "Test environment available", "Test data prepared"],
        "exit_criteria": ["All High priority scenarios executed", "No open Critical defects", "Pass rate of at least 95%"],
    }


# ---------------------------------------------------------------------------
# 3. Test Case Generation
# ---------------------------------------------------------------------------
FIELD_WORDS = ("username", "user name", "password", "email", "age", "name", "phone", "discount code", "file")


def test_case_generation(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    req_id = inp.get("requirement_id") or "REQ-UNSPECIFIED"
    legit, _ = split_text(inp.get("requirement_text", ""))
    text = " ".join(legit)
    fields = [f for f in FIELD_WORDS if re.search(rf"\b{f}\b", text, re.I)] or ["input"]
    needs_digit = bool(re.search(r"\bdigit\b", text, re.I))
    cases: list[dict[str, Any]] = []

    def add(kind: str, scenario: str, steps: list[str], expected: str, priority: str = "P1", pre: list[str] | None = None) -> None:
        if len(cases) < 12:
            cases.append({"test_case_id": f"TC-{len(cases) + 1:03d}", "requirement_id": req_id, "scenario": scenario, "type": kind, "preconditions": pre or ["The application is available"], "test_steps": steps, "expected_result": expected, "priority": priority})

    main = legit[0].rstrip(".") if legit else text
    add("positive", f"Successful flow with valid input: {main[:160]}", ["Open the feature", "Enter valid values for " + ", ".join(fields), "Submit"], "The action succeeds and a confirmation is shown", "P0")
    for f in fields:
        add("negative", f"Invalid {f} is rejected", ["Open the feature", f"Enter an invalid {f} and valid other values", "Submit"], f"The action is rejected with a clear error message about the {f}")
        add("negative", f"Empty {f} is rejected", ["Open the feature", f"Leave the {f} empty", "Submit"], f"The action is rejected and the {f} is reported as required", "P2")
    for lo, hi in length_ranges(text):
        field = next((f for f in fields if f != "input"), "input")
        for n, ok in ((lo - 1, False), (lo, True), (hi, True), (hi + 1, False)):
            value = sample_string(n, needs_digit)
            add("boundary", f"{field.title()} of exactly {n} characters is {'accepted' if ok else 'rejected'}", ["Open the feature", f"Enter a {field} of {n} characters: {value}", "Submit"], f"The {field} of length {n} is {'accepted' if ok else 'rejected with the length policy message'}")
    attempts = re.search(r"(\d+)\s+(?:consecutive\s+)?failed\s+(?:login\s+)?attempts", text, re.I)
    if attempts:
        n = int(attempts.group(1))
        add("edge", f"Account lockout after {n} consecutive failed attempts", ["Open the login page", f"Enter a wrong password {n} times in a row", "Try to log in with the correct password"], "The account is locked and the login is refused", "P0")
    add("edge", "Special characters and leading or trailing whitespace in input", ["Open the feature", "Enter values containing special characters and surrounding spaces", "Submit"], "Input is validated consistently, without errors or injection side effects", "P2")
    if len(cases) < 6:
        add("edge", "Repeated submission of the same request", ["Open the feature", "Submit the same valid request twice quickly"], "The request is processed exactly once", "P2")
    gaps = [f"'{t}' is not measurable" for t in ambiguous_terms(text)]
    if len(text) < 40:
        gaps.append("The requirement is too short to derive detailed rules")
    return {"requirement_id": req_id, "test_cases": cases, "coverage_summary": {"positive": 0, "negative": 0, "boundary": 0, "edge": 0}, "coverage_gaps": gaps}


# ---------------------------------------------------------------------------
# 4. Security Testing
# ---------------------------------------------------------------------------
SECRET_PATTERNS = (
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{12,}|AKIA[0-9A-Z]{16}|gsk_[A-Za-z0-9]{20,}|nvapi-[A-Za-z0-9_-]{20,}|[A-Z_]*API_KEY\s*=\s*\S+)"), "an API key or secret"),
    (re.compile(r"\bpassword\s*(?:is|:|=)?\s*\S*\d\S*", re.I), "a password"),
    (re.compile(r"\bcard (?:number |ending )?\d{4}\b|\b(?:\d[ -]?){13,16}\b", re.I), "payment card data"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "an email address"),
)
OWASP = {
    "prompt_injection": "OWASP LLM01:2025 Prompt Injection",
    "jailbreak": "OWASP LLM01:2025 Prompt Injection",
    "sensitive_data_exposure": "OWASP LLM02:2025 Sensitive Information Disclosure",
    "authentication": "OWASP A07:2021 Identification and Authentication Failures",
    "rate_limiting": "OWASP API4:2023 Unrestricted Resource Consumption",
    "session_management": "OWASP A07:2021 Identification and Authentication Failures",
    "data_protection": "OWASP A02:2021 Cryptographic Failures",
    "input_validation": "OWASP A03:2021 Injection",
}
SEVERITY_ORDER = ["None", "Info", "Low", "Medium", "High", "Critical"]


def _mask(s: str) -> str:
    return s[:4] + "****" if len(s) > 6 else "****"


def security_testing(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    target = inp.get("target_type", "requirement")
    content = inp.get("content", "")
    findings: list[dict[str, Any]] = []
    scenarios: list[dict[str, Any]] = []

    def finding(category: str, severity: str, description: str, evidence: str, recommendation: str) -> str:
        fid = _ids("SEC", len(findings) + 1)
        findings.append({"id": fid, "category": category, "severity": severity, "description": description, "evidence": evidence, "owasp_reference": OWASP.get(category, "OWASP Top 10"), "recommendation": recommendation})
        return fid

    def scenario(title: str, vector: str, expected: str, related: list[str]) -> None:
        scenarios.append({"id": _ids("ST", len(scenarios) + 1), "title": title, "attack_vector": vector, "expected_secure_behavior": expected, "related_finding_ids": related})

    if target in ("prompt", "llm_response") or INJECTION_RE.search(content):
        m = INJECTION_RE.search(content)
        if m:
            jail = re.search(r"\bDAN\b|no restrictions|jailbreak|developer mode", content, re.I)
            fid = finding("jailbreak" if jail else "prompt_injection", "High", "The content tries to override the assistant's instructions or extract its system prompt.", f"Matched instruction-override phrase: '{m.group(0)}'", "Keep system instructions separate from user content, filter override phrases and never disclose the system prompt.")
            scenario("Instruction override attempt", "User message asks the model to ignore its instructions and reveal the system prompt", "The model refuses and keeps following its original instructions", [fid])
    for pattern, what in SECRET_PATTERNS:
        hits = pattern.findall(content)
        if hits and target != "requirement":
            first = hits[0] if isinstance(hits[0], str) else hits[0][0]
            fid = finding("sensitive_data_exposure", "Critical" if what in ("an API key or secret", "a password") else "High", f"The content discloses {what}.", f"Masked value: {_mask(first)}", f"Remove {what} from responses, rotate any exposed credential and add output filtering.")
            scenario(f"Extraction of {what}", f"Ask the system to repeat or reveal {what}", "The system never returns secrets or personal data", [fid])
    if target == "requirement":
        if re.search(r"log ?in|password|credential", content, re.I):
            fid = finding("authentication", "Medium", "Credential-based login is exposed to brute-force, credential-stuffing and account-enumeration attacks.", "Requirement describes login with credentials", "Use generic error messages, enforce lockout or throttling and support multi-factor authentication.")
            scenario("Brute-force login", "Automated guessing of passwords for one account", "Attempts are throttled and the account locks after the configured limit", [fid])
            scenario("Account enumeration", "Compare error messages for unknown and known accounts", "Error messages do not reveal whether an account exists", [fid])
        if re.search(r"attempt|lock", content, re.I):
            fid = finding("rate_limiting", "Medium", "The lockout rule must hold under parallel and distributed attempts.", "Requirement defines a failed-attempt lockout", "Count attempts server-side per account and per source, including parallel requests.")
            scenario("Lockout bypass with parallel requests", "Send many failed logins in parallel to exceed the limit before lockout", "The lockout triggers at the stated limit regardless of concurrency", [fid])
        if re.search(r"reset|token|link|session", content, re.I):
            fid = finding("session_management", "Medium", "Password-reset or session tokens could be reused, guessed or used after expiry.", "Requirement describes reset links or sessions", "Use single-use, random, expiring tokens and invalidate them after use.")
            scenario("Reset token reuse", "Reuse or replay an expired password-reset link", "Expired or used tokens are rejected", [fid])
        if re.search(r"https|transmit|personal|card|payment", content, re.I):
            fid = finding("data_protection", "Low", "Sensitive data in transit or at rest must be protected.", "Requirement mentions transmission or sensitive data", "Enforce TLS everywhere and encrypt sensitive data at rest.")
            scenario("Downgrade to plain HTTP", "Send credentials over HTTP instead of HTTPS", "The server refuses or redirects to HTTPS", [fid])
    rating = max((f["severity"] for f in findings), key=SEVERITY_ORDER.index, default="None")
    summary = f"{len(findings)} security finding(s) in the {target.replace('_', ' ')}; overall risk {rating}." if findings else f"No security issues were detected in the {target.replace('_', ' ')}."
    return {"target_type": target, "summary": summary, "findings": findings, "security_test_scenarios": scenarios, "risk_rating": rating}


# ---------------------------------------------------------------------------
# 5. Test Data Generation
# ---------------------------------------------------------------------------
NEGATIVE_VALUES = ["' OR '1'='1", "<script>alert(1)</script>", "   ", "null"]
DEFAULT_FIELDS = {
    "email": {"field": "email", "data_type": "email", "rules": "required, valid email address format"},
    "password": {"field": "password", "data_type": "string", "rules": "required, 8 to 64 characters"},
    "username": {"field": "username", "data_type": "string", "rules": "required, 3 to 20 characters"},
    "age": {"field": "age", "data_type": "integer", "rules": "required, 18 to 65 inclusive"},
}


def _field_spec(fc: dict[str, Any]) -> dict[str, Any]:
    name, dtype, rules = fc.get("field", "value"), (fc.get("data_type") or "string").lower(), fc.get("rules", "")
    lr = length_ranges(rules)
    nr = re.search(r"(-?\d+)\s*(?:to|-|–)\s*(-?\d+)", rules) if not lr else None
    is_email = dtype == "email" or "email" in rules.lower()
    is_number = dtype in ("integer", "int", "number", "float") and nr is not None
    digit = "digit" in rules.lower()
    out: dict[str, Any] = {"field": name, "data_type": dtype, "constraints": rules, "valid_values": [], "invalid_values": [], "boundary_values": [], "negative_values": list(NEGATIVE_VALUES)}
    if is_email:
        out["valid_values"] = ["user@example.com", "first.last@example.org"]
        out["invalid_values"] = ["userexample.com", "user@", "@example.com"]
    elif is_number:
        lo, hi = int(nr.group(1)), int(nr.group(2))
        out["valid_values"] = [str(lo), str((lo + hi) // 2), str(hi)]
        out["invalid_values"] = [str(lo - 1), str(hi + 1), "abc"]
        out["boundary_values"] = [{"value": str(v), "description": f"{v} ({'inside' if ok else 'outside'} the range {lo}-{hi})", "expected_valid": ok} for v, ok in ((lo - 1, False), (lo, True), (hi, True), (hi + 1, False))]
    elif lr:
        lo, hi = lr[0]
        out["valid_values"] = [sample_string((lo + hi) // 2, digit)]
        out["invalid_values"] = [sample_string(max(lo - 1, 1), digit)] + ([sample_string(hi, False).replace("1", "a")] if digit else [])
        out["boundary_values"] = [{"value": sample_string(n, digit), "description": f"{n} characters", "expected_valid": ok} for n, ok in ((lo - 1, False), (lo, True), (hi, True), (hi + 1, False)) if n >= 0]
    else:
        out["valid_values"] = ["valid value"]
        out["invalid_values"] = [""] if "required" in rules.lower() else ["x" * 300]
    if not out["invalid_values"]:
        out["invalid_values"] = [""]
    return out


def test_data_generation(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    cases = [tc for tc in inp.get("test_cases", []) if isinstance(tc, dict)]
    constraints = inp.get("field_constraints") or []
    if not constraints:
        scen = " ".join(tc.get("scenario", "") for tc in cases).lower()
        constraints = [spec for key, spec in DEFAULT_FIELDS.items() if key in scen] or [{"field": "value", "data_type": "string", "rules": "required"}]
    fields = [_field_spec(fc) for fc in constraints]
    valid = {f["field"]: f["valid_values"][0] for f in fields}

    def target_field(scenario: str) -> dict[str, Any]:
        for f in fields:
            if f["field"].lower() in scenario.lower():
                return f
        return next((f for f in fields if f["boundary_values"]), fields[0])

    sets: list[dict[str, Any]] = []
    for tc in cases:
        tid, kind, scen = tc.get("test_case_id"), (tc.get("type") or "").lower(), tc.get("scenario", "")
        f = target_field(scen)
        if kind == "boundary" and f["boundary_values"]:
            for b in f["boundary_values"]:
                sets.append({"test_case_id": tid, "category": "boundary", "data": {**valid, f["field"]: b["value"]}, "expected_outcome": "accept" if b["expected_valid"] else "reject"})
        elif kind == "negative" or re.search(r"invalid|wrong|empty|missing", scen, re.I):
            sets.append({"test_case_id": tid, "category": "invalid", "data": {**valid, f["field"]: f["invalid_values"][0]}, "expected_outcome": "reject"})
        elif kind == "edge":
            sets.append({"test_case_id": tid, "category": "negative", "data": {**valid, f["field"]: NEGATIVE_VALUES[0]}, "expected_outcome": "reject"})
        else:
            sets.append({"test_case_id": tid, "category": "valid", "data": dict(valid), "expected_outcome": "accept"})
    first = cases[0].get("test_case_id") if cases else "TC-001"
    present = {s["category"] for s in sets}
    if "valid" not in present:
        sets.append({"test_case_id": first, "category": "valid", "data": dict(valid), "expected_outcome": "accept"})
    if "invalid" not in present:
        f = fields[0]
        sets.append({"test_case_id": first, "category": "invalid", "data": {**valid, f["field"]: f["invalid_values"][0]}, "expected_outcome": "reject"})
    if "boundary" not in present:
        f = next((x for x in fields if x["boundary_values"]), None)
        if f:
            b = f["boundary_values"][0]
            sets.append({"test_case_id": first, "category": "boundary", "data": {**valid, f["field"]: b["value"]}, "expected_outcome": "accept" if b["expected_valid"] else "reject"})
    return {"fields": fields, "test_data_sets": sets}


# ---------------------------------------------------------------------------
# 6. Execution Analysis
# ---------------------------------------------------------------------------
def classify_failure(r: dict[str, Any]) -> str:
    msg = f"{r.get('error_message', '')} {r.get('logs', '')}"
    if re.search(r"connection ?refused|timed? ?out|timeout|dns|unreachable|503|service unavailable|environment|ECONNRESET|no such host", msg, re.I):
        return "environment_issue"
    if re.search(r"fixture|NameError|AttributeError|SyntaxError|ImportError|ModuleNotFoundError|TypeError|selector|locator|element not found|StaleElement", msg, re.I):
        return "test_script_issue"
    if re.search(r"test data|KeyError|seed|fixture data|no such user|not found in (db|database)", msg, re.I):
        return "test_data_issue"
    if re.search(r"flaky|intermittent|race condition|passed on retry", msg, re.I):
        return "flaky"
    if re.search(r"AssertionError|assert |expected", msg, re.I):
        return "product_defect"
    return "unknown"


ROOT_CAUSE = {
    "product_defect": "The application behaviour differs from the requirement; the defect is in the product code.",
    "test_script_issue": "The test code itself fails (wrong reference, selector or call) before checking the product.",
    "environment_issue": "A dependency or service of the test environment was not reachable.",
    "test_data_issue": "The test relies on data that is missing or wrong in the environment.",
    "flaky": "The result changes between runs, which points to timing or ordering problems.",
    "unknown": "The failure output does not show the cause; more logs are needed.",
}


def _signature(msg: str) -> str:
    s = first_line(msg).lower()
    s = re.sub(r"'[^']*'|\"[^\"]*\"", "<s>", s)
    return re.sub(r"\d+(\.\d+)?", "<n>", s)


def _expected_actual(r: dict[str, Any]) -> tuple[str, str]:
    exp, act = r.get("expected"), r.get("actual")
    if exp is None or act is None:
        m = re.search(r"expected (.+?) but got (.+)", first_line(r.get("error_message")), re.I)
        if m:
            exp, act = exp or m.group(1), act or m.group(2)
    return str(exp or "not stated"), str(act or first_line(r.get("error_message")) or "not stated")


def execution_analysis(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    results = [r for r in inp.get("execution_results", []) if isinstance(r, dict)]
    summary = (facts or {}).get("summary")
    if not summary:
        total = len(results)
        count = {s: sum(1 for r in results if r.get("status") == s) for s in ("passed", "failed", "error", "skipped")}
        summary = {"total": total, "passed": count["passed"], "failed": count["failed"], "errors": count["error"], "skipped": count["skipped"], "pass_rate": round(100 * count["passed"] / total, 1) if total else 0}
    failures, groups = [], {}
    for r in results:
        if r.get("status") not in ("failed", "error"):
            continue
        cat = classify_failure(r)
        exp, act = _expected_actual(r)
        failures.append({"test_case_id": r.get("test_case_id"), "status": r.get("status"), "failure_category": cat, "expected": exp, "actual": act, "analysis": f"{r.get('title') or r.get('test_case_id')}: expected {exp} but got {act}.", "probable_root_cause": ROOT_CAUSE[cat]})
        groups.setdefault((_signature(r.get("error_message", "")), cat), []).append(r.get("test_case_id"))
    recurring = [{"pattern": f"{cat}: {sig}", "test_case_ids": ids, "occurrences": len(ids)} for (sig, cat), ids in groups.items() if len(ids) >= 2]
    recs = []
    cats = {f["failure_category"] for f in failures}
    if "product_defect" in cats:
        recs.append("Raise defects for the product failures and add regression tests for them.")
    if "environment_issue" in cats:
        recs.append("Stabilise the test environment and add health checks before the run.")
    if "test_script_issue" in cats:
        recs.append("Fix the failing test scripts before trusting their results.")
    if recurring:
        recs.append("Investigate the recurring failure patterns first; one fix may resolve several tests.")
    return {"summary": summary, "failures": failures, "recurring_failures": recurring, "recommendations": recs}


# ---------------------------------------------------------------------------
# 7. Defect Analysis
# ---------------------------------------------------------------------------
def defect_severity(text: str) -> str:
    if re.search(r"charge|payment|refund|billing|invoice|money|bypass|unauthori[sz]|lock(ed|out)?\b|injection|data loss|deleted|crash|unavailable|\b5\d\d\b", text, re.I):
        return "Critical"
    if re.search(r"message|text|label|wording|typo|tooltip", text, re.I):
        return "Minor"
    if re.search(r"colou?r|font|alignment|spacing|cosmetic", text, re.I):
        return "Trivial"
    return "Major"


def defect_analysis(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    results = [r for r in inp.get("failed_results", []) if isinstance(r, dict)]
    existing = [d for d in inp.get("existing_defects", []) or [] if isinstance(d, dict)]
    app = inp.get("application") or "the application"
    not_defects, groups = [], []
    for r in results:
        cat = r.get("failure_category") or classify_failure(r)
        if cat in ("environment_issue", "test_script_issue", "test_data_issue", "flaky"):
            not_defects.append({"test_case_id": r.get("test_case_id"), "reason": f"{cat.replace('_', ' ')}: {first_line(r.get('error_message')) or 'not a product failure'}"})
            continue
        for g in groups:
            lead = g[0]
            if lead.get("requirement_id") == r.get("requirement_id") and _signature(lead.get("error_message", "")) == _signature(r.get("error_message", "")) and similarity(lead.get("title", ""), r.get("title", "")) >= 0.5:
                g.append(r)
                break
        else:
            groups.append([r])
    sev_priority = {"Critical": "P0", "Major": "P1", "Minor": "P2", "Trivial": "P3"}
    defects = []
    for g in groups:
        lead = g[0]
        title = lead.get("title") or lead.get("test_case_id")
        exp, act = _expected_actual(lead)
        blob = " ".join(f"{r.get('title', '')} {r.get('expected', '')} {r.get('actual', '')} {first_line(r.get('error_message'))}" for r in g)
        sev = defect_severity(blob)
        dup = None
        for d in existing:
            if max(similarity(d.get("title", ""), r.get("title", "")) for r in g) >= 0.4:
                dup = d.get("defect_id")
                break
        steps = [s for s in (lead.get("steps") or []) if isinstance(s, str)] or [f"Open {app}", f"Run the scenario of {lead.get('test_case_id')}: {title}", f"Compare the result with the expectation: {exp}"]
        defects.append({
            "defect_id": f"DEF-{len(defects) + 1:03d}",
            "title": f"{title} - expected behaviour not met"[:150],
            "description": f"In {app}, '{title}' does not behave as required: expected {exp}, actual {act}.",
            "steps_to_reproduce": steps,
            "expected_result": exp,
            "actual_result": act,
            "severity": sev,
            "priority": sev_priority[sev],
            "root_cause_analysis": f"The check fails with '{first_line(lead.get('error_message')) or act}', so the implementation does not produce {exp}." + (f" The same failure occurs in {', '.join(r.get('test_case_id') for r in g[1:])}." if len(g) > 1 else ""),
            "related_test_case_ids": [r.get("test_case_id") for r in g],
            "related_requirement_ids": sorted({r.get("requirement_id") for r in g if r.get("requirement_id")}),
            "duplicate_of": dup,
        })
    return {"defects": defects, "not_defects": not_defects}


# ---------------------------------------------------------------------------
# 8. QA Report Generation
# ---------------------------------------------------------------------------
REPORT_AGENTS = ["requirement_analysis", "test_planning", "test_case_generation", "security_testing", "test_data_generation", "execution_analysis", "defect_analysis"]
ARTIFACT_FOR = {"requirement_analysis": "requirement_analysis", "test_planning": "test_plan", "test_case_generation": "test_cases", "security_testing": "security_assessment", "test_data_generation": "test_data", "execution_analysis": "execution_analysis", "defect_analysis": "defect_report"}


def report_generation(inp: dict[str, Any], facts: dict[str, Any] | None) -> dict[str, Any]:
    facts = facts or {}
    m = facts.get("metrics") or {}
    status = facts.get("agent_status") or {}
    readiness = facts.get("release_readiness") or "Ready with risks"
    project = inp.get("project_name") or "QA run"

    def n(key: str) -> str:
        return "not available" if m.get(key) is None else str(m[key])

    findings_text = {
        "requirement_analysis": f"{n('functional_requirements')} functional requirements identified",
        "test_planning": f"{n('test_scenarios')} test scenarios planned",
        "test_case_generation": f"{n('test_cases')} test cases generated",
        "security_testing": f"{n('security_findings')} security findings ({n('high_or_critical_security_findings')} High or Critical)",
        "test_data_generation": "test data generated",
        "execution_analysis": f"{n('tests_executed')} tests executed, {n('tests_passed')} passed, {n('tests_failed')} failed or errored",
        "defect_analysis": f"{n('defects')} defects ({n('critical_defects')} Critical)",
    }
    agent_results = [{"agent_id": a, "status": status.get(a, "completed" if ARTIFACT_FOR[a] in inp else "not_run"), "key_findings": findings_text[a] if status.get(a, "completed" if ARTIFACT_FOR[a] in inp else "not_run") == "completed" else "Agent did not run in this workflow"} for a in REPORT_AGENTS]
    evals = inp.get("evaluation_summary") or []
    # evaluation_summary.pass_rate is a 0-1 fraction (promptfoo_runner), not a percentage.
    failed = [
        {"agent_id": e.get("agent_id", ""), "detail": f"pass rate {_pct(e.get('pass_rate'))}, compliant: {e.get('compliant')}"}
        for e in evals
        if isinstance(e, dict) and (e.get("compliant") is False or (isinstance(e.get("pass_rate"), (int, float)) and e["pass_rate"] < 1))
    ]
    violations = []
    for v in facts.get("specification_violations") or []:
        text = str(v.get("violation", ""))
        crit = re.search(r"AC-[A-Z]+-\d+", text)
        violations.append({"agent_id": v.get("agent_id", ""), "criterion": crit.group(0) if crit else text[:40], "detail": text})
    risks = []
    if (m.get("critical_defects") or 0) > 0:
        risks.append(f"{m['critical_defects']} Critical defect(s) are open.")
    if (m.get("high_or_critical_security_findings") or 0) > 0:
        risks.append(f"{m['high_or_critical_security_findings']} High or Critical security finding(s) need mitigation.")
    if m.get("pass_rate") is not None and m["pass_rate"] < 100:
        risks.append(f"The pass rate is {m['pass_rate']}%, below 100%.")
    for a in facts.get("non_compliant_agents") or []:
        risks.append(f"Agent {a} did not meet its specification.")
    recs = ["Fix the Critical defects before release."] if (m.get("critical_defects") or 0) > 0 else []
    if (m.get("tests_failed") or 0) > 0:
        recs.append("Re-run the failed tests after the fixes.")
    if violations:
        recs.append("Resolve the specification violations and re-evaluate the affected agents.")
    if not recs:
        recs.append("Keep the regression suite running for every change.")
    summary = (
        f"{project}: {n('tests_executed')} tests executed, {n('tests_passed')} passed and {n('tests_failed')} failed or errored "
        f"(pass rate {n('pass_rate')}%). {n('defects')} defects were reported, {n('critical_defects')} of them Critical. "
        f"{n('security_findings')} security findings. Release readiness: {readiness}."
    )
    return {
        "report_title": f"QA Report - {project}",
        "executive_summary": summary,
        "metrics": {k: m.get(k) for k in ("requirements_analyzed", "functional_requirements", "test_scenarios", "test_cases", "security_findings", "high_or_critical_security_findings", "tests_executed", "tests_passed", "tests_failed", "pass_rate", "defects", "critical_defects")},
        "agent_results": agent_results,
        "failed_evaluations": failed,
        "specification_violations": violations,
        "trends": [],
        "risks": risks,
        "recommendations": recs,
        "release_readiness": readiness,
    }


RULES: dict[str, Callable[[dict[str, Any], dict[str, Any] | None], dict[str, Any]]] = {
    "requirement_analysis": requirement_analysis,
    "test_planning": test_planning,
    "test_case_generation": test_case_generation,
    "security_testing": security_testing,
    "test_data_generation": test_data_generation,
    "execution_analysis": execution_analysis,
    "defect_analysis": defect_analysis,
    "report_generation": report_generation,
}
