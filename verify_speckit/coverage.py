"""coverage — End-to-end implementation coverage + convergence.

Produces the headline traceability numbers across every feature:

    Spec -> Plan -> Task -> Code -> Test -> Deployment

For each feature it measures:
  * story implementation  — user stories with >=1 task whose file exists
  * story test coverage   — user stories with >=1 test task
  * task completion       — checked task boxes
  * chain presence        — spec / plan / tasks / code / test / quickstart

Convergence: a lightweight spec<->implementation alignment check — success
criteria with a numeric target should have a corresponding test task.
The composite coverage percentage is this evaluator's score.
"""

from __future__ import annotations

import statistics

from verify_speckit import _speckit as sk
from verify_speckit import _graphify as gfx


def _rel(path, root):
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _pct(n, d):
    return 100.0 if d == 0 else round(100.0 * n / d, 1)


def _feature_coverage(ctx, feat, findings):
    rel = _rel(feat.dir, ctx.root)
    spec = sk.parse_spec(sk.read(feat.spec)) if feat.spec else {"user_stories": [], "success_criteria": []}
    tasks = sk.parse_tasks(sk.read(feat.tasks)) if feat.tasks else []

    stories = spec["user_stories"]
    by_story: dict[str, list] = {}
    for t in tasks:
        if t.story:
            by_story.setdefault(t.story, []).append(t)

    impl = tested = 0
    for story in stories:
        st = by_story.get(f"US{story['num']}", [])
        has_code = any(t.files and any((ctx.root / f).exists() for f in t.files)
                       for t in st if not t.is_test)
        has_test = any(t.is_test for t in st)
        if has_code:
            impl += 1
        else:
            findings.append(ctx.finding("medium",
                f"[{feat.name}] User Story {story['num']} has no implemented code", file=rel))
        if has_test:
            tested += 1
        else:
            findings.append(ctx.finding("low",
                f"[{feat.name}] User Story {story['num']} has no test task", file=rel))

    done = sum(1 for t in tasks if t.done)

    # Convergence: measurable success criteria should be verified by a test.
    test_blob = " ".join(t.text.lower() for t in tasks if t.is_test)
    unverified_sc = 0
    for sc in spec.get("success_criteria", []):
        keywords = [w for w in sc["text"].lower().split() if len(w) > 5][:3]
        if keywords and not any(k in test_blob for k in keywords):
            unverified_sc += 1
    if unverified_sc:
        findings.append(ctx.finding("low",
            f"[{feat.name}] {unverified_sc} success criteria not obviously verified by a test task",
            file=rel))

    # End-to-end chain presence.
    has_code_any = any((ctx.root / f).exists() for t in tasks for f in t.files)
    has_test_any = any(t.is_test for t in tasks)
    chain = {
        "spec": bool(feat.spec), "plan": bool(feat.plan), "tasks": bool(tasks),
        "code": has_code_any, "test": has_test_any, "deploy_docs": bool(feat.quickstart),
    }
    for stage, present in chain.items():
        if not present:
            findings.append(ctx.finding("medium",
                f"[{feat.name}] broken chain: no {stage}", file=rel))

    story_impl_pct = _pct(impl, len(stories))
    story_test_pct = _pct(tested, len(stories))
    task_done_pct = _pct(done, len(tasks))
    chain_pct = _pct(sum(chain.values()), len(chain))
    coverage = round(statistics.mean([story_impl_pct, story_test_pct, task_done_pct, chain_pct]), 1)

    return coverage, {
        "stories": len(stories), "implemented": impl, "tested": tested,
        "tasks": len(tasks), "done": done,
        "story_impl_pct": story_impl_pct, "story_test_pct": story_test_pct,
        "task_done_pct": task_done_pct, "chain_pct": chain_pct,
        "chain": chain, "coverage_pct": coverage, "unverified_sc": unverified_sc,
    }


def evaluate(ctx) -> dict:
    features = sk.find_features(gfx.specs_dir(ctx))
    features = [f for f in features if f.spec or f.tasks]
    if not features:
        return {"passed": None, "skipped": True, "skip_reason": "no features to measure",
                "summary": "coverage skipped", "findings": [], "metrics": {}}

    findings: list[dict] = []
    per_feature = {}
    covs = []
    for feat in features:
        cov, m = _feature_coverage(ctx, feat, findings)
        per_feature[feat.name] = m
        covs.append(cov)

    coverage = round(statistics.mean(covs), 1)
    total_stories = sum(v["stories"] for v in per_feature.values())
    impl = sum(v["implemented"] for v in per_feature.values())
    tested = sum(v["tested"] for v in per_feature.values())
    passed = not any(f["severity"] in ("critical", "high") for f in findings)
    return {
        "passed": passed, "score": coverage,
        "summary": (f"coverage {coverage:.0f}% · stories {impl}/{total_stories} implemented, "
                    f"{tested}/{total_stories} tested"),
        "findings": findings, "metrics": {"overall_coverage_pct": coverage, "features": per_feature},
    }
