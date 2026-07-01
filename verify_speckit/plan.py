"""plan — Plan / Architecture completeness validator (structural, pre-code).

Grades every specs/*/plan.md for the Spec-Kit plan contract: required sections
present, the Constitution Check gate present and PASSing, and technology
decisions carrying a rationale. Design *quality* (scalability, security, etc.)
is graded separately by architecture.py.
"""

from __future__ import annotations

import statistics

from verify_speckit import _speckit as sk
from verify_speckit import _graphify as gfx

REQUIRED = [
    ("summary", "medium"),
    ("technical context", "medium"),
    ("constitution check", "high"),
    ("project structure", "low"),
]


def _rel(path, root):
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _check_feature(ctx, feat, text, findings):
    rel = _rel(feat.plan, ctx.root)
    fnd: list[dict] = []
    plan = sk.parse_plan(text)
    secs = plan["sections"]

    for name, sev in REQUIRED:
        if not any(name in s for s in secs):
            fnd.append(ctx.finding(sev, f"plan missing '{name}' section", file=rel))

    status = plan["constitution"]
    if status == "FAIL":
        fnd.append(ctx.finding("critical", "Constitution Check gate is FAILING", file=rel))
    elif status is None:
        fnd.append(ctx.finding("high", "no Constitution Check gate found", file=rel))
    elif status == "PRESENT":
        fnd.append(ctx.finding("low", "Constitution Check present but verdict unclear "
                                      "(no explicit PASS)", file=rel))

    if not plan["tech_justified"]:
        fnd.append(ctx.finding("low", "technology decisions lack an explicit rationale", file=rel))

    findings.extend(fnd)
    return ctx.score_from_findings(fnd), {"constitution": status, "sections": len(secs)}


def evaluate(ctx) -> dict:
    features = [f for f in sk.find_features(gfx.specs_dir(ctx)) if f.plan]
    if not features:
        return {"passed": None, "skipped": True, "skip_reason": "no plan.md found",
                "summary": "no plans to validate", "findings": [], "metrics": {}}

    findings: list[dict] = []
    scores = []
    per_feature = {}
    for feat in features:
        score, m = _check_feature(ctx, feat, sk.read(feat.plan), findings)
        per_feature[feat.name] = {**m, "score": round(score, 1)}
        scores.append(score)

    score = statistics.mean(scores)
    passed = not any(f["severity"] in ("critical", "high") for f in findings)
    return {
        "passed": passed, "score": score,
        "summary": f"{len(features)} plan(s), {len(findings)} issue(s)",
        "findings": findings, "metrics": {"features": per_feature},
    }
