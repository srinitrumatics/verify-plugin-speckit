"""tasks — Task / Delivery completeness validator (pre-code).

Grades every specs/*/tasks.md against its spec.md: every user story has tasks,
mandatory areas have test tasks, tasks reference concrete artifacts, and those
artifacts exist on disk. Also reports completion (checked boxes).

NOTE: this module is loaded under the stage name `tasks` in rules.yaml. It is
the Spec-Kit task validator — distinct from the code-level test runner, which
lives in tests.py.
"""

from __future__ import annotations

import statistics

from verify_speckit import _speckit as sk
from verify_speckit import _graphify as gfx

# Areas the constitution requires automated tests for.
_MANDATORY_TEST_HINTS = ("auth", "checkout", "order", "state", "inventory",
                         "review", "ownership", "authoriz")


def _rel(path, root):
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _check_feature(ctx, feat, findings):
    rel = _rel(feat.tasks, ctx.root)
    fnd: list[dict] = []
    tasks = sk.parse_tasks(sk.read(feat.tasks))
    spec = sk.parse_spec(sk.read(feat.spec)) if feat.spec else {"user_stories": []}
    stories = spec["user_stories"]

    if not tasks:
        fnd.append(ctx.finding("high", "tasks.md has no parseable tasks", file=rel))
        findings.extend(fnd)
        return ctx.score_from_findings(fnd), {"tasks": 0, "done": 0}

    tasks_by_story: dict[str, list] = {}
    for t in tasks:
        if t.story:
            tasks_by_story.setdefault(t.story, []).append(t)

    # Every user story must have at least one task, and (for mandatory areas)
    # at least one test task.
    for story in stories:
        key = f"US{story['num']}"
        st = tasks_by_story.get(key, [])
        if not st:
            fnd.append(ctx.finding("high", f"User Story {story['num']} "
                                          f"('{story['title'][:40]}') has no tasks", file=rel))
            continue
        title_low = story["title"].lower()
        if any(h in title_low for h in _MANDATORY_TEST_HINTS) and not any(t.is_test for t in st):
            fnd.append(ctx.finding("medium", f"User Story {story['num']} covers a "
                                            f"test-mandatory area but has no test task", file=rel))

    # Tasks should reference concrete artifacts (a file or a directory).
    for t in tasks:
        setup = t.id in ("T001",) or "verify" in t.text.lower()[:20]
        if not t.files and not t.refs and not setup and not t.is_test:
            fnd.append(ctx.finding("low", f"{t.id} references no concrete artifact", file=rel))
        for f in t.files:
            if not (ctx.root / f).exists():
                fnd.append(ctx.finding("medium", f"{t.id} references missing file `{f}`", file=rel))

    done = sum(1 for t in tasks if t.done)
    if done < len(tasks):
        fnd.append(ctx.finding("info", f"{len(tasks) - done}/{len(tasks)} tasks not yet complete",
                               file=rel))

    findings.extend(fnd)
    return ctx.score_from_findings(fnd), {
        "tasks": len(tasks), "done": done, "test_tasks": sum(1 for t in tasks if t.is_test),
        "stories": len(stories),
    }


def evaluate(ctx) -> dict:
    features = [f for f in sk.find_features(gfx.specs_dir(ctx)) if f.tasks]
    if not features:
        return {"passed": None, "skipped": True, "skip_reason": "no tasks.md found",
                "summary": "no task lists to validate", "findings": [], "metrics": {}}

    findings: list[dict] = []
    scores = []
    per_feature = {}
    for feat in features:
        score, m = _check_feature(ctx, feat, findings)
        per_feature[feat.name] = {**m, "score": round(score, 1)}
        scores.append(score)

    score = statistics.mean(scores)
    total = sum(v["tasks"] for v in per_feature.values())
    done = sum(v["done"] for v in per_feature.values())
    passed = not any(f["severity"] in ("critical", "high") for f in findings)
    return {
        "passed": passed, "score": score,
        "summary": f"{len(features)} task list(s), {done}/{total} tasks done, {len(findings)} issue(s)",
        "findings": findings, "metrics": {"features": per_feature},
    }
