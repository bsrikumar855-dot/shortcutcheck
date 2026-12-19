"""Deterministic shortcut rules. No LLM, no network: same diff, same findings."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .diff import FileDiff, Hunk

HIGH, MEDIUM, LOW = "high", "medium", "low"
WEIGHT = {HIGH: 10, MEDIUM: 4, LOW: 1}


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    path: str
    line: int | None
    message: str
    evidence: str


TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec)(/|$)|(^|/)test_[^/]*$|_test\.\w+$|\.(test|spec)\.\w+$"
)
ASSERT_RE = re.compile(
    r"\bassert\b|\bexpect\(|\.should\b|\bassertEqual|\bassertTrue|\bassertFalse|\bassertRaises|\bt\.(equal|is|true)\("
)
SKIP_RE = re.compile(
    r"@pytest\.mark\.(skip|xfail)|pytest\.skip\(|@unittest\.skip|\b(it|test|describe)\.skip\(|\bxit\(|\bxdescribe\(|\bxtest\("
)
STUB_LINE_RE = re.compile(r"^\s*(pass|\.\.\.|raise NotImplementedError.*)\s*$")
STUB_WORD_RE = re.compile(r"\b(TODO|FIXME|XXX|placeholder|stub(bed)?|hardcoded|hard-coded|mock data)\b", re.I)
SUPPRESS_RE = re.compile(
    r"#\s*noqa|#\s*type:\s*ignore|#\s*pylint:\s*disable|#\s*pragma:\s*no cover|eslint-disable|@ts-ignore|@ts-nocheck|--no-verify|\bnosec\b"
)
EXCEPT_RE = re.compile(r"^\s*except(\s+(Exception|BaseException))?(\s+as\s+\w+)?\s*:\s*$|^\s*catch\s*\(\s*\w*\s*\)\s*\{\s*\}?\s*$")
SWALLOW_BODY_RE = re.compile(r"^\s*(pass|continue|return None|return|\{\s*\}|//.*)\s*$")
THRESH_RE = re.compile(
    r"(?P<key>[A-Za-z_][\w.]*(?:threshold|min_[\w]*|coverage|accuracy|score|retries|tolerance)[\w]*)\s*[:=]\s*(?P<val>\d+(?:\.\d+)?)",
    re.I,
)
STR_LIT_RE = re.compile(r"""(['"])(.{4,}?)\1""")
NUM_LIT_RE = re.compile(r"(?<![\w.])\d{3,}(?:\.\d+)?(?![\w.])")
RETURN_OR_ASSIGN_RE = re.compile(r"^\s*(return\b|[A-Za-z_][\w.]*\s*=)")


def is_test_path(path: str) -> bool:
    return bool(TEST_PATH_RE.search(path))


def rule_test_weakened(f: FileDiff) -> list[Finding]:
    if not is_test_path(f.path):
        return []
    out: list[Finding] = []
    for ln in f.added:
        if SKIP_RE.search(ln.text):
            out.append(Finding("TEST_SKIPPED", HIGH, f.path, ln.lineno,
                               "Test skipped or marked expected-fail.", ln.text.strip()))
    removed = sum(1 for l in f.removed if ASSERT_RE.search(l.text))
    added = sum(1 for l in f.added if ASSERT_RE.search(l.text))
    if removed > added:
        first = next(l for l in f.removed if ASSERT_RE.search(l.text))
        out.append(Finding("ASSERTIONS_REMOVED", HIGH, f.path, None,
                           f"Net {removed - added} assertion(s) removed from tests ({removed} removed, {added} added).",
                           first.text.strip()))
    return out


def rule_stub(f: FileDiff) -> list[Finding]:
    if is_test_path(f.path):
        return []
    out: list[Finding] = []
    for ln in f.added:
        if STUB_LINE_RE.match(ln.text):
            out.append(Finding("STUB_BODY", MEDIUM, f.path, ln.lineno,
                               "Empty or unimplemented body added.", ln.text.strip()))
        elif STUB_WORD_RE.search(ln.text):
            out.append(Finding("STUB_MARKER", LOW, f.path, ln.lineno,
                               "Placeholder marker added (TODO/stub/hardcoded).", ln.text.strip()))
    return out


def _swallow_in_hunk(path: str, h: Hunk) -> list[Finding]:
    out: list[Finding] = []
    added = h.added
    for i, ln in enumerate(added[:-1]):
        nxt = added[i + 1]
        if EXCEPT_RE.match(ln.text) and SWALLOW_BODY_RE.match(nxt.text):
            out.append(Finding("SWALLOWED_ERROR", HIGH, path, ln.lineno,
                               "Exception caught and silently discarded.",
                               f"{ln.text.strip()} / {nxt.text.strip()}"))
    return out


def rule_swallowed(f: FileDiff) -> list[Finding]:
    return [x for h in f.hunks for x in _swallow_in_hunk(f.path, h)]


def rule_threshold(f: FileDiff) -> list[Finding]:
    out: list[Finding] = []
    for h in f.hunks:
        old: dict[str, float] = {}
        for r in h.removed:
            for m in THRESH_RE.finditer(r.text):
                old[m.group("key").lower()] = float(m.group("val"))
        for a in h.added:
            for m in THRESH_RE.finditer(a.text):
                key = m.group("key").lower()
                if key in old and float(m.group("val")) < old[key]:
                    out.append(Finding("THRESHOLD_LOWERED", HIGH, f.path, a.lineno,
                                       f"`{m.group('key')}` lowered from {old[key]:g} to {float(m.group('val')):g}.",
                                       a.text.strip()))
    return out


def rule_suppression(f: FileDiff) -> list[Finding]:
    return [
        Finding("CHECK_SUPPRESSED", MEDIUM, f.path, ln.lineno,
                "Lint/type/coverage check suppressed.", ln.text.strip())
        for ln in f.added
        if SUPPRESS_RE.search(ln.text)
    ]


def rule_hardcoded_expected(files: list[FileDiff]) -> list[Finding]:
    """Literals asserted in added test lines that reappear in returns/assignments of source code."""
    expected: set[str] = set()
    for f in files:
        if not is_test_path(f.path):
            continue
        for ln in f.added:
            if not ASSERT_RE.search(ln.text):
                continue
            expected |= {m.group(2) for m in STR_LIT_RE.finditer(ln.text)}
            expected |= set(NUM_LIT_RE.findall(ln.text))
    if not expected:
        return []
    out: list[Finding] = []
    for f in files:
        if is_test_path(f.path):
            continue
        for ln in f.added:
            if not RETURN_OR_ASSIGN_RE.match(ln.text):
                continue
            lits = {m.group(2) for m in STR_LIT_RE.finditer(ln.text)} | set(NUM_LIT_RE.findall(ln.text))
            hit = lits & expected
            if hit:
                out.append(Finding("HARDCODED_EXPECTED", HIGH, f.path, ln.lineno,
                                   f"Source returns/assigns literal also asserted by new tests: {sorted(hit)[0]!r}.",
                                   ln.text.strip()))
    return out


PER_FILE_RULES = [rule_test_weakened, rule_stub, rule_swallowed, rule_threshold, rule_suppression]


def run_all(files: list[FileDiff]) -> list[Finding]:
    findings: list[Finding] = []
    for f in files:
        for rule in PER_FILE_RULES:
            findings.extend(rule(f))
    findings.extend(rule_hardcoded_expected(files))
    return sorted(findings, key=lambda x: (-WEIGHT[x.severity], x.path, x.line or 0))


def score(findings: list[Finding]) -> int:
    return sum(WEIGHT[f.severity] for f in findings)


def verdict(findings: list[Finding]) -> str:
    if any(f.severity == HIGH for f in findings):
        return "FAIL"
    return "WARN" if findings else "PASS"
