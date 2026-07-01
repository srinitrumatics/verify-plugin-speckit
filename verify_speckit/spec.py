"""spec — Specification Validator (pre-code).

Grades every specs/*/spec.md for requirement quality *before* a line of code
exists: missing sections, empty requirement sets, ambiguous/weak wording,
duplicate requirements, non-normative requirements, unmeasurable success
criteria, and missing edge cases.

Deterministic by default; set `ai: true` in rules to add a Claude deep-review
pass (merged in, heuristic remains the floor).
"""

from __future__ import annotations

import statistics

from verify_runtime import ai as _ai
from verify_speckit import _speckit as sk
from verify_speckit import _graphify as gfx

REQUIRED_SECTIONS = {
    "user scenarios": ("user scenario", "user stories", "scenarios"),
    "requirements": ("requirements",),
    "success criteria": ("success criteria",),
}


def _rel(path, root):
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _check_feature(ctx, feat, text, findings):
    rel = _rel(feat.spec, ctx.root)
    fnd: list[dict] = []
    spec = sk.parse_spec(text)
    secs = spec["sections"]

    for label, aliases in REQUIRED_SECTIONS.items():
        if not any(any(a in s for a in aliases) for s in secs):
            fnd.append(ctx.finding("medium", f"spec missing '{label}' section", file=rel))

    frs = spec["functional_requirements"]
    scs = spec["success_criteria"]
    if not frs:
        fnd.append(ctx.finding("high", "no functional requirements (FR-###) found", file=rel))
    if not scs:
        fnd.append(ctx.finding("medium", "no success criteria (SC-###) found", file=rel))
    if not spec["edge_cases"]:
        fnd.append(ctx.finding("low", "no edge cases documented", file=rel))

    # Non-normative / ambiguous requirements.
    seen: dict[str, str] = {}
    for fr in frs:
        low = fr["text"].lower()
        if not any(w in low for w in sk.NORMATIVE_WORDS):
            fnd.append(ctx.finding("low", f"{fr['id']} is not normative (no MUST/SHALL)",
                                   file=rel, line=fr["line"]))
        weak = sk.weak_word_hits(fr["text"])
        if weak:
            fnd.append(ctx.finding("low", f"{fr['id']} uses ambiguous wording: {', '.join(weak[:3])}",
                                   file=rel, line=fr["line"]))
        norm = " ".join(low.split())[:80]
        if norm in seen:
            fnd.append(ctx.finding("medium", f"{fr['id']} duplicates {seen[norm]}",
                                   file=rel, line=fr["line"]))
        else:
            seen[norm] = fr["id"]

    # Success criteria should be measurable (contain a number / %).
    for sc in scs:
        import re
        if not re.search(r"\d", sc["text"]):
            fnd.append(ctx.finding("low", f"{sc['id']} is not measurable (no quantity)",
                                   file=rel, line=sc["line"]))

    # User stories should carry a priority.
    for story in spec["user_stories"]:
        if not story["priority"]:
            fnd.append(ctx.finding("low", f"User Story {story['num']} has no priority",
                                   file=rel, line=story["line"]))

    findings.extend(fnd)
    return ctx.score_from_findings(fnd), {
        "requirements": len(frs), "success_criteria": len(scs),
        "user_stories": len(spec["user_stories"]), "edge_cases": len(spec["edge_cases"]),
    }


def _ai_pass(ctx, cfg, feat, text, findings):
    system = (
        "You are a requirements analyst reviewing a software specification. "
        "Identify genuinely missing requirements, contradictions, untestable "
        "statements, and ambiguity. Return an integer score 0-100 and concrete "
        "findings. Do not restate the heuristic checks; focus on semantic gaps."
    )
    rel = _rel(feat.spec, ctx.root)
    parsed, err = _ai.call(ctx, system, f"FILE: {rel}\n\n{text[:14000]}",
                           schema=_ai.REVIEW_SCHEMA, timeout=cfg.get("timeout", 120))
    if parsed is None:
        return None, err
    for f in parsed.get("findings") or []:
        sev = str(f.get("severity", "info")).lower()
        findings.append(ctx.finding(sev if sev in
                        ("critical", "high", "medium", "low", "info") else "info",
                        "AI: " + str(f.get("message", "")).strip(), file=rel))
    return parsed.get("score"), None


def evaluate(ctx) -> dict:
    cfg = ctx.config
    features = sk.find_features(gfx.specs_dir(ctx))
    features = [f for f in features if f.spec]
    if not features:
        return {"passed": None, "skipped": True, "skip_reason": "no spec.md found",
                "summary": "no specs to validate", "findings": [], "metrics": {}}

    findings: list[dict] = []
    scores: list[float] = []
    per_feature = {}
    use_ai = bool(cfg.get("ai")) and _ai.available(ctx)
    for feat in features:
        text = sk.read(feat.spec)
        score, m = _check_feature(ctx, feat, text, findings)
        if use_ai:
            ai_score, err = _ai_pass(ctx, cfg, feat, text, findings)
            if ai_score is not None:
                score = (score + float(ai_score)) / 2
            else:
                ctx.log(f"  spec: AI pass skipped ({err})")
        per_feature[feat.name] = {**m, "score": round(score, 1)}
        scores.append(score)

    score = statistics.mean(scores)
    total_reqs = sum(v["requirements"] for v in per_feature.values())
    passed = not any(f["severity"] in ("critical", "high") for f in findings)
    return {
        "passed": passed, "score": score,
        "summary": f"{len(features)} spec(s), {total_reqs} requirement(s), {len(findings)} issue(s)",
        "findings": findings,
        "metrics": {"features": per_feature, "ai": use_ai},
    }
