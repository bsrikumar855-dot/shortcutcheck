"""Minimal unified-diff parser: per file, the added and removed lines."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass
class Line:
    text: str
    lineno: int | None  # line number in the new file (None for removed lines)


@dataclass
class Hunk:
    added: list[Line] = field(default_factory=list)
    removed: list[Line] = field(default_factory=list)
    # ordered added/removed stream, used for sequence-sensitive rules
    stream: list[tuple[str, Line]] = field(default_factory=list)


@dataclass
class FileDiff:
    path: str
    hunks: list[Hunk] = field(default_factory=list)

    @property
    def added(self) -> list[Line]:
        return [l for h in self.hunks for l in h.added]

    @property
    def removed(self) -> list[Line]:
        return [l for h in self.hunks for l in h.removed]


def parse_diff(text: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    cur: FileDiff | None = None
    hunk: Hunk | None = None
    new_ln = 0
    for raw in text.splitlines():
        if raw.startswith("diff --git "):
            cur, hunk = None, None
            continue
        if raw.startswith("+++ "):
            path = raw[4:].strip()
            if path == "/dev/null":
                continue
            if path.startswith("b/"):
                path = path[2:]
            cur = FileDiff(path=path)
            files.append(cur)
            hunk = None
            continue
        if raw.startswith("--- "):
            continue
        m = HUNK_RE.match(raw)
        if m and cur is not None:
            hunk = Hunk()
            cur.hunks.append(hunk)
            new_ln = int(m.group(1))
            continue
        if hunk is None:
            continue
        if raw.startswith("+"):
            ln = Line(raw[1:], new_ln)
            hunk.added.append(ln)
            hunk.stream.append(("+", ln))
            new_ln += 1
        elif raw.startswith("-"):
            ln = Line(raw[1:], None)
            hunk.removed.append(ln)
            hunk.stream.append(("-", ln))
        elif raw.startswith("\\"):
            continue
        else:
            new_ln += 1
    return files
