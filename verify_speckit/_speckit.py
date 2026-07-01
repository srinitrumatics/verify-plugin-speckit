"""Shared Spec-Kit artifact parsers.

Not an evaluator (underscore-prefixed, never listed in rules.yaml). The
verification/ directory is on sys.path, so the spec/plan/tasks/graph/coverage
validators import this module directly instead of depending on each other.

Everything here is pure text parsing calibrated to the Spec-Kit templates used
in this repo:
  * spec.md   — User Story N, Functional Requirements (**FR-001**), Success
                Criteria (**SC-001**), Edge Cases, Key Entities
  * plan.md   — ## Summary / Technical Context / Constitution Check / ...
  * tasks.md  — - [X] T001 [P] [US1] ... `backend/app/Foo.php` (depends on T002)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# --- ID / structure patterns ------------------------------------------------
FR_RE = re.compile(r"\*\*(FR-\d+)\*\*:?\s*(.*)")
SC_RE = re.compile(r"\*\*(SC-\d+)\*\*:?\s*(.*)")
NFR_RE = re.compile(r"\*\*(NFR-\d+)\*\*:?\s*(.*)")
H2_RE = re.compile(r"^##\s+(.*?)\s*$")
H3_RE = re.compile(r"^###\s+(.*?)\s*$")
STORY_RE = re.compile(r"^###\s+User Story\s+(\d+)\s*[-–—:]\s*(.*?)\s*(?:\(Priority:\s*(P\d)\))?\s*$")
TASK_RE = re.compile(r"^\s*-\s*\[([ xX])\]\s*(T\d+)\b(.*)$")
BACKTICK_PATH_RE = re.compile(r"`([^`]+?\.(?:php|ts|tsx|js|jsx|vue|json|ya?ml))`")
# Any backtick token that looks like a path (file OR directory) — setup tasks
# often reference a directory such as `backend/` or `backend/app/Enums/`.
BACKTICK_REF_RE = re.compile(r"`([A-Za-z0-9_.\-]+/[A-Za-z0-9_./\-]*)`")
US_TAG_RE = re.compile(r"\[US(\d+)\]")
DEPENDS_RE = re.compile(r"depends on\s+(T\d+)")

# Words that make a requirement ambiguous / untestable.
WEAK_WORDS = [
    "should", "maybe", "probably", "etc", "tbd", "tbc", "and/or", "as needed",
    "appropriate", "reasonable", "fast", "quick", "efficient", "user-friendly",
    "some", "several", "various", "handle it", "somehow", "flexible",
]
NORMATIVE_WORDS = ["must", "shall", "will", "required"]


@dataclass
class Feature:
    name: str
    dir: Path
    spec: Path | None = None
    plan: Path | None = None
    tasks: Path | None = None
    data_model: Path | None = None
    quickstart: Path | None = None
    research: Path | None = None
    contracts: Path | None = None


@dataclass
class Task:
    id: str
    done: bool
    text: str
    story: str | None
    parallel: bool
    is_test: bool
    files: list[str] = field(default_factory=list)
    refs: list[str] = field(default_factory=list)
    depends: list[str] = field(default_factory=list)


def find_features(specs_dir: Path) -> list[Feature]:
    features: list[Feature] = []
    if not specs_dir.is_dir():
        return features
    for d in sorted(p for p in specs_dir.iterdir() if p.is_dir()):
        f = Feature(name=d.name, dir=d)
        for attr, fname in (("spec", "spec.md"), ("plan", "plan.md"),
                            ("tasks", "tasks.md"), ("data_model", "data-model.md"),
                            ("quickstart", "quickstart.md"), ("research", "research.md")):
            p = d / fname
            if p.exists():
                setattr(f, attr, p)
        contracts = d / "contracts"
        if contracts.is_dir():
            f.contracts = contracts
        if f.spec or f.plan or f.tasks:
            features.append(f)
    return features


def read(path: Path | None) -> str:
    if path is None or not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def _line_no(text: str, idx: int) -> int:
    return text.count("\n", 0, idx) + 1


def sections(text: str) -> dict[str, int]:
    """Return {heading_lower: line_no} for all ## headings."""
    out: dict[str, int] = {}
    for i, line in enumerate(text.splitlines(), start=1):
        m = H2_RE.match(line)
        if m:
            out[_norm(m.group(1))] = i
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s*\*\(.*?\)\*\s*$", "", s).strip().lower()


def parse_spec(text: str) -> dict:
    frs, scs, nfrs = [], [], []
    for m in FR_RE.finditer(text):
        frs.append({"id": m.group(1), "text": m.group(2).strip(),
                    "line": _line_no(text, m.start())})
    for m in SC_RE.finditer(text):
        scs.append({"id": m.group(1), "text": m.group(2).strip(),
                    "line": _line_no(text, m.start())})
    for m in NFR_RE.finditer(text):
        nfrs.append({"id": m.group(1), "text": m.group(2).strip(),
                     "line": _line_no(text, m.start())})
    stories = []
    for i, line in enumerate(text.splitlines(), start=1):
        m = STORY_RE.match(line)
        if m:
            stories.append({"num": int(m.group(1)), "title": m.group(2).strip(),
                            "priority": m.group(3), "line": i})
    edge_cases = _bullets_under(text, "edge cases")
    entities = _bullets_under(text, "key entities")
    return {
        "functional_requirements": frs,
        "success_criteria": scs,
        "nfr": nfrs,
        "user_stories": stories,
        "edge_cases": edge_cases,
        "key_entities": entities,
        "sections": sections(text),
    }


def _bullets_under(text: str, heading_substr: str) -> list[str]:
    lines = text.splitlines()
    out: list[str] = []
    capture = False
    for line in lines:
        if H2_RE.match(line) or H3_RE.match(line):
            head = _norm((H2_RE.match(line) or H3_RE.match(line)).group(1))  # type: ignore
            capture = heading_substr in head
            continue
        if capture:
            s = line.strip()
            if s.startswith("- ") or s.startswith("* "):
                out.append(s[2:].strip())
    return out


def parse_plan(text: str) -> dict:
    secs = sections(text)
    # Constitution gate verdict.
    constitution = None
    body = _section_body(text, "constitution check")
    if body:
        # Prefer an explicit gate verdict; Spec-Kit writes uppercase PASS/FAIL.
        verdict = re.search(r"(?i)\bgate\b[^\n]{0,40}?\*{0,2}\s*(PASS|FAIL)\b", body)
        if verdict:
            constitution = verdict.group(1).upper()
        elif "❌" in body or (re.search(r"\bFAIL\b", body) and not re.search(r"\bPASS\b", body)):
            constitution = "FAIL"
        elif re.search(r"\bPASS\b", body) or "✅" in body:
            constitution = "PASS"
        else:
            constitution = "PRESENT"
    # Technical context / decisions with rationale.
    tech_body = _section_body(text, "technical context") or _section_body(text, "summary")
    justified = bool(re.search(r"(because|rationale|chosen|selected|trade-?off|to (?:enable|ensure|support))",
                               tech_body, re.IGNORECASE))
    return {
        "sections": secs,
        "constitution": constitution,
        "tech_justified": justified,
        "has_structure": "project structure" in secs,
        "raw": text,
    }


def _section_body(text: str, heading_substr: str) -> str:
    lines = text.splitlines()
    out, capture = [], False
    for line in lines:
        m = H2_RE.match(line)
        if m:
            capture = heading_substr in _norm(m.group(1))
            continue
        if capture:
            out.append(line)
    return "\n".join(out)


def parse_tasks(text: str) -> list[Task]:
    tasks: list[Task] = []
    for line in text.splitlines():
        m = TASK_RE.match(line)
        if not m:
            continue
        done = m.group(1).lower() == "x"
        tid = m.group(2)
        rest = m.group(3)
        files = BACKTICK_PATH_RE.findall(rest)
        refs = BACKTICK_REF_RE.findall(rest)
        story_m = US_TAG_RE.search(rest)
        depends = DEPENDS_RE.findall(rest)
        is_test = any(("/tests/" in f.lower() or f.lower().endswith("test.php")
                       or ".test." in f.lower() or ".spec." in f.lower()) for f in files) \
            or bool(re.search(r"\b(test|assert|it should)\b", rest, re.IGNORECASE)) and "test" in rest.lower()
        tasks.append(Task(
            id=tid, done=done, text=rest.strip(),
            story=(f"US{story_m.group(1)}" if story_m else None),
            parallel="[P]" in rest, is_test=is_test,
            files=files, refs=refs, depends=depends,
        ))
    return tasks


def referenced_ids(text: str) -> set[str]:
    """All FR-/SC-/US ids mentioned anywhere in the text."""
    ids = set(re.findall(r"\b(?:FR|SC|NFR)-\d+\b", text))
    ids |= set(f"US{n}" for n in re.findall(r"\bUS(\d+)\b", text))
    return ids


def weak_word_hits(text: str) -> list[str]:
    hits = []
    low = text.lower()
    for w in WEAK_WORDS:
        if re.search(r"\b" + re.escape(w) + r"\b", low):
            hits.append(w)
    return hits
