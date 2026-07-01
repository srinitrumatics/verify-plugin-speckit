"""architecture — Architecture *quality* validator (pre-code).

Where plan.py checks the plan is structurally complete, this evaluates whether
the design is *good*: scalability, security, reliability, performance, and
maintainability. Uses Claude when ANTHROPIC_API_KEY is set (reviewing plan.md +
data-model.md), and a deterministic heuristic otherwise so it always runs.

Heuristic signals (drawn from plan + data-model text): indexed columns,
concurrency/locking for uniqueness & stock, pagination, server-authoritative
computation, and role-based authorization — the invariants this repo lives by.
"""

from __future__ import annotations

import re
import statistics

from verify_runtime import ai as _ai
from verify_speckit import _speckit as sk
from verify_speckit import _graphify as gfx

# (regex, severity, message, applies_when_substr_present)
_HEURISTICS = [
    (r"\bindex(es|ed)?\b", "low", "no indexes documented in the data model — query performance risk", None),
    (r"\b(lock(ing)?|transaction|atomic|SELECT .* FOR UPDATE|serializable)\b", "medium",
     "no concurrency control (lock/transaction) documented despite uniqueness/stock invariants",
     r"\b(unique|stock|inventory|concurrent|reserve|one .* per)\b"),
    (r"\bpaginat", "low", "no pagination strategy documented for list endpoints",
     r"\b(list|index|feed|catalog|reviews?)\b"),
    (r"\b(server-side|server-authoritative|computed server|MUST NOT trust)\b", "medium",
     "no statement that prices/totals/authorization are computed server-side",
     r"\b(price|total|amount|authoriz|eligib)\b"),
    (r"\b(role-based|authoriz|policy|gate|Sanctum|middleware)\b", "medium",
     "no authorization model documented", None),
]

_AI_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "integer"},
        "summary": {"type": "string"},
        "dimensions": {
            "type": "object",
            "properties": {
                "scalability": {"type": "integer"}, "security": {"type": "integer"},
                "reliability": {"type": "integer"}, "performance": {"type": "integer"},
                "maintainability": {"type": "integer"},
            },
            "required": ["scalability", "security", "reliability", "performance", "maintainability"],
            "additionalProperties": False,
        },
        "findings": _ai.REVIEW_SCHEMA["properties"]["findings"],
    },
    "required": ["score", "summary", "dimensions", "findings"],
    "additionalProperties": False,
}


def _rel(path, root):
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _heuristic_feature(ctx, feat, findings):
    plan_text = sk.read(feat.plan)
    dm_text = sk.read(feat.data_model)
    corpus = plan_text + "\n" + dm_text
    rel = _rel(feat.plan or feat.dir, ctx.root)
    fnd: list[dict] = []
    for pattern, sev, msg, guard in _HEURISTICS:
        if guard and not re.search(guard, corpus, re.IGNORECASE):
            continue
        if not re.search(pattern, corpus, re.IGNORECASE):
            fnd.append(ctx.finding(sev, msg, file=rel))
    findings.extend(fnd)
    return ctx.score_from_findings(fnd)


def _ai_feature(ctx, cfg, feat, findings):
    system = (
        "You are a principal engineer reviewing a design. Judge scalability, "
        "security, reliability, performance, and maintainability. This is a "
        "Laravel 11 + React e-commerce system where the backend is authoritative "
        "for prices, totals, and authorization. Score each dimension 0-100 and "
        "an overall score, and return concrete, actionable findings."
    )
    plan_text = sk.read(feat.plan)
    dm_text = sk.read(feat.data_model)
    rel = _rel(feat.plan or feat.dir, ctx.root)
    user = f"# plan.md\n{plan_text[:9000]}\n\n# data-model.md\n{dm_text[:6000]}"
    parsed, err = _ai.call(ctx, system, user, schema=_AI_SCHEMA, timeout=cfg.get("timeout", 120))
    if parsed is None:
        return None, None, err
    for f in parsed.get("findings") or []:
        sev = str(f.get("severity", "info")).lower()
        findings.append(ctx.finding(sev if sev in
                        ("critical", "high", "medium", "low", "info") else "info",
                        "AI: " + str(f.get("message", "")).strip(), file=rel))
    return parsed.get("score"), parsed.get("dimensions"), None


def evaluate(ctx) -> dict:
    cfg = ctx.config
    features = [f for f in sk.find_features(gfx.specs_dir(ctx)) if (f.plan or f.data_model)]
    if not features:
        return {"passed": None, "skipped": True, "skip_reason": "no plan/data-model found",
                "summary": "no architecture to review", "findings": [], "metrics": {}}

    findings: list[dict] = []
    scores = []
    per_feature = {}
    use_ai = _ai.available(ctx)
    dimensions = {}
    for feat in features:
        h_score = _heuristic_feature(ctx, feat, findings)
        score = h_score
        if use_ai:
            ai_score, dims, err = _ai_feature(ctx, cfg, feat, findings)
            if ai_score is not None:
                score = (h_score + float(ai_score)) / 2
                if dims:
                    dimensions[feat.name] = dims
            else:
                ctx.log(f"  architecture: AI pass skipped ({err})")
        per_feature[feat.name] = round(score, 1)
        scores.append(score)

    score = statistics.mean(scores)
    passed = not any(f["severity"] in ("critical", "high") for f in findings)
    provider = "anthropic+heuristic" if use_ai else "heuristic"
    return {
        "passed": passed, "score": score,
        "summary": f"{provider} review of {len(features)} design(s), {len(findings)} finding(s)",
        "findings": findings,
        "metrics": {"provider": provider, "features": per_feature, "dimensions": dimensions},
    }
