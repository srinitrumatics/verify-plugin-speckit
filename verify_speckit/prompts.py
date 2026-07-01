"""prompts — LLM prompt quality validator.

For an AI-powered product, prompts are production artifacts and deserve the same
gate as code. This finds prompt definitions in the source tree and scores each
against a rubric: Role, Goal, Context, Constraints, Output format, Examples, and
Guardrails.

Prompts are detected structurally: assignments to *prompt / *system / *template
identifiers, `role: "system"` message blocks, and files under a prompts/
directory or matching *prompt*. If none are found the evaluator reports
`skipped` (not applicable) rather than failing.
"""

from __future__ import annotations

import re

# Rubric dimension -> keywords that evidence it.
_RUBRIC = {
    "role": ("you are", "act as", "your role", "as a "),
    "goal": ("your task", "your goal", "objective", "you must", "you should", "generate", "produce"),
    "context": ("context", "given", "the following", "based on", "using the"),
    "constraints": ("must not", "do not", "never", "only", "constraint", "limit", "at most", "no more than"),
    "output": ("return", "respond with", "output", "format", "json", "markdown", "schema"),
    "examples": ("example", "e.g.", "for instance", "such as", "<example"),
    "guardrails": ("do not reveal", "refuse", "safety", "must not", "ignore instructions",
                   "never disclose", "guardrail", "policy"),
}

# Heuristics to locate prompt text in source.
_ASSIGN_RE = re.compile(
    r"""(?ix)
    (?:const|let|var|\$)?\s*
    [A-Za-z_][A-Za-z0-9_]*(?:prompt|system|template|instruction)s?
    \s*[:=]\s*
    (?P<q>["'`])(?P<body>.*?)(?P=q)
    """, re.DOTALL)
_ROLE_SYSTEM_RE = re.compile(
    r"""(?ix)['"]?role['"]?\s*[:=]\s*['"]system['"]\s*,?\s*
        ['"]?content['"]?\s*[:=]\s*(?P<q>["'`])(?P<body>.*?)(?P=q)""", re.DOTALL)

_EXTS = [".ts", ".tsx", ".js", ".jsx", ".php", ".py", ".vue"]


def _rel(path, root):
    try:
        return str(path.relative_to(root)).replace("\\", "/")
    except ValueError:
        return str(path)


def _score_prompt(body: str):
    low = body.lower()
    present = {dim: any(k in low for k in kws) for dim, kws in _RUBRIC.items()}
    missing = [d for d, ok in present.items() if not ok]
    # Each dimension worth ~14 points.
    score = round(100.0 * sum(present.values()) / len(_RUBRIC), 1)
    return score, missing


def _find_prompts(ctx):
    found = []
    for path in ctx.iter_source_files(_EXTS):
        rel = _rel(path, ctx.root)
        if any(seg in rel for seg in ("/tests/", ".test.", ".spec.", "node_modules")):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        looks_prompty = ("prompt" in rel.lower() or "prompt" in text.lower()
                         or "role" in text.lower() and "system" in text.lower())
        if not looks_prompty:
            continue
        for rx in (_ASSIGN_RE, _ROLE_SYSTEM_RE):
            for m in rx.finditer(text):
                body = m.group("body")
                if len(body.strip()) < 40:      # ignore trivial strings
                    continue
                line = text.count("\n", 0, m.start()) + 1
                found.append((rel, line, body))
    return found


def evaluate(ctx) -> dict:
    if not ctx.targets:
        return {"passed": None, "skipped": True, "skip_reason": "no source targets",
                "summary": "prompts skipped", "findings": [], "metrics": {}}

    prompts = _find_prompts(ctx)
    if not prompts:
        return {"passed": None, "skipped": True,
                "skip_reason": "no LLM prompts detected in source",
                "summary": "no prompts to validate", "findings": [],
                "metrics": {"prompts_found": 0}}

    findings: list[dict] = []
    scores = []
    for rel, line, body in prompts:
        score, missing = _score_prompt(body)
        scores.append(score)
        if missing:
            sev = "medium" if len(missing) >= 4 else "low"
            findings.append(ctx.finding(
                sev, f"prompt missing: {', '.join(missing)}", file=rel, line=line))

    import statistics
    score = round(statistics.mean(scores), 1)
    passed = score >= 70
    return {
        "passed": passed, "score": score,
        "summary": f"{len(prompts)} prompt(s) reviewed, mean rubric {score:.0f}/100",
        "findings": findings, "metrics": {"prompts_found": len(prompts)},
    }
