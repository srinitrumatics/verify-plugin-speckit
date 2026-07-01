"""graph — Requirement traceability validator (Graphify-backed).

Builds a requirement -> task -> code -> test chain from the Spec-Kit artifacts
and cross-references it against the Graphify knowledge graph. The 69 MB
graph.json is never loaded; instead the small manifest.json (the graph's file
inventory) tells us which files are actually indexed, and the `graphify` CLL is
used for best-effort semantic smoke checks.

Findings:
  * task references a file that exists on disk but is NOT in the graph
    (stale graph — run `graphify update .`)
  * task references a file that is missing on disk (dangling task)
  * a declared API endpoint (contracts/openapi.yaml) with no route in code
  * source modules with no task pointing at them (untracked code) — sampled

Emits `traceability` metrics that coverage.py consumes.
"""

from __future__ import annotations

import re

from verify_speckit import _speckit as sk
from verify_speckit import _graphify as gfx


def _rel(path, root):
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _openapi_paths(feat) -> list[str]:
    if not feat.contracts:
        return []
    paths = []
    for f in feat.contracts.glob("*.y*ml"):
        text = sk.read(f)
        # crude: top-level keys under `paths:` that look like routes
        in_paths = False
        for line in text.splitlines():
            if re.match(r"^paths:\s*$", line):
                in_paths = True
                continue
            if in_paths:
                m = re.match(r"^\s{2}(/[^\s:]+):", line)
                if m:
                    paths.append(m.group(1))
                elif re.match(r"^\S", line):
                    in_paths = False
    return paths


def _route_text(ctx) -> str:
    routes = ctx.root / "backend" / "routes" / "api.php"
    return sk.read(routes)


def evaluate(ctx) -> dict:
    features = sk.find_features(gfx.specs_dir(ctx))
    features = [f for f in features if f.tasks]
    if not features:
        return {"passed": None, "skipped": True, "skip_reason": "no tasks to trace",
                "summary": "traceability skipped", "findings": [], "metrics": {}}

    manifest = gfx.manifest(ctx)          # {relpath: meta}
    indexed = set(manifest.keys())
    findings: list[dict] = []
    stale = dangling = referenced = 0
    referenced_files: set[str] = set()

    route_text = _route_text(ctx)

    for feat in features:
        rel = _rel(feat.tasks, ctx.root)
        tasks = sk.parse_tasks(sk.read(feat.tasks))
        for t in tasks:
            for f in t.files:
                referenced += 1
                referenced_files.add(f.replace("\\", "/"))
                on_disk = (ctx.root / f).exists()
                if not on_disk:
                    dangling += 1
                    findings.append(ctx.finding("medium",
                        f"{t.id}: task references missing file `{f}` (broken trace)", file=rel))
                elif indexed and f.replace("\\", "/") not in indexed:
                    stale += 1
                    findings.append(ctx.finding("low",
                        f"{t.id}: `{f}` not in knowledge graph — run `graphify update .`",
                        file=rel))

        # Contract endpoints without a route. Laravel groups routes under a
        # prefix (e.g. prefix('admin')), so the literal '/admin/x' never appears
        # verbatim — match on the concrete resource segment instead, and keep
        # this advisory (low) since the openapi<->route mapping is fuzzy.
        for path in _openapi_paths(feat):
            segs = [s for s in path.strip("/").split("/")
                    if s and not s.startswith("{") and s not in ("api", "v1", "admin")]
            token = segs[-1] if segs else ""
            if token and not re.search(rf"['\"/]{re.escape(token)}\b", route_text):
                findings.append(ctx.finding("low",
                    f"API contract path '{path}' has no obvious route (resource '{token}')",
                    file=_rel(feat.contracts, ctx.root) if feat.contracts else rel))

    # Untracked code — sample source files no task points at.
    untracked = 0
    for path in ctx.iter_source_files([".php", ".ts", ".tsx"]):
        rel_p = _rel(path, ctx.root)
        if any(seg in rel_p for seg in ("/tests/", ".test.", ".spec.", "/database/migrations/")):
            continue
        if not any(seg in rel_p for seg in ("app/Http", "app/Services", "app/Models",
                                            "app/Policies", "src/components", "src/api", "src/pages")):
            continue
        if rel_p not in referenced_files:
            untracked += 1
            if untracked <= 12:
                findings.append(ctx.finding("info", "source module has no task tracing to it",
                                            file=rel_p))

    # Graphify semantic smoke check (best-effort, non-fatal).
    graph_probe = None
    probe = gfx.graphify(ctx, ["query", "order state machine and inventory reservation"], timeout=45)
    if probe is not None:
        graph_probe = {"ran": True, "ok": probe.ok, "chars": len(probe.combined)}
    else:
        graph_probe = {"ran": False}

    score = ctx.score_from_findings(findings)
    passed = dangling == 0 and not any(f["severity"] in ("critical", "high") for f in findings)
    metrics = {
        "graph_nodes_indexed": len(indexed),
        "task_file_refs": referenced,
        "dangling_refs": dangling,
        "stale_refs": stale,
        "untracked_modules": untracked,
        "graphify_probe": graph_probe,
    }
    return {
        "passed": passed, "score": score,
        "summary": (f"{referenced} traced refs, {dangling} dangling, {stale} stale, "
                    f"{untracked} untracked module(s)"),
        "findings": findings, "metrics": metrics,
    }
