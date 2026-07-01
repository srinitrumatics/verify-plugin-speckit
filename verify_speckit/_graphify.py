"""Spec-Kit/Graphify surfaces, moved off the generic runtime Context.

Each takes the runtime ctx and uses only its public members (root, run, which).
"""
from __future__ import annotations

import json
from pathlib import Path

_manifest_cache: dict = {}


def specs_dir(ctx) -> Path:
    return ctx.root / "specs"


def manifest(ctx) -> dict:
    """Graphify's small file inventory (cached). Avoids loading the full graph."""
    key = str(ctx.root)
    if key not in _manifest_cache:
        mf = ctx.root / "graphify-out" / "manifest.json"
        data = {}
        if mf.exists():
            try:
                data = json.loads(mf.read_text(encoding="utf-8", errors="ignore"))
            except (OSError, ValueError):
                data = {}
        _manifest_cache[key] = data if isinstance(data, dict) else {}
    return _manifest_cache[key]


def graphify(ctx, args: list[str], timeout: float = 60):
    """Run the graphify CLI if present; returns None when unavailable."""
    if ctx.which("graphify") is None:
        return None
    quoted = " ".join(f'"{a}"' if " " in a else a for a in args)
    return ctx.run(f"graphify {quoted}", cwd=ctx.root, timeout=timeout)
