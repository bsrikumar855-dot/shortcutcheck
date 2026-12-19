from __future__ import annotations

import argparse
import json
import subprocess
import sys

from . import __version__
from .diff import parse_diff
from .rules import run_all, score, verdict


def render_markdown(findings, files_scanned: int) -> str:
    v = verdict(findings)
    lines = [f"# ShortcutCheck: {v}", "",
             f"Files scanned: {files_scanned} | Findings: {len(findings)} | Score: {score(findings)}", ""]
    if not findings:
        lines.append("No shortcut patterns detected.")
    for f in findings:
        loc = f"{f.path}:{f.line}" if f.line else f.path
        lines += [f"- **[{f.severity.upper()}] {f.rule}** `{loc}`: {f.message}", f"  - `{f.evidence}`"]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="shortcutcheck", description="Detect shortcuts in a code diff.")
    p.add_argument("diff", nargs="?", help="diff file, or - for stdin (default: stdin)")
    p.add_argument("--git", metavar="RANGE", help="run `git diff RANGE` instead, e.g. main...HEAD")
    p.add_argument("--json", action="store_true", help="emit JSON")
    p.add_argument("--version", action="version", version=__version__)
    args = p.parse_args(argv)

    if args.git:
        text = subprocess.run(["git", "diff", args.git], capture_output=True, text=True, check=True).stdout
    elif args.diff and args.diff != "-":
        with open(args.diff, encoding="utf-8") as fh:
            text = fh.read()
    else:
        text = sys.stdin.read()

    files = parse_diff(text)
    findings = run_all(files)
    if args.json:
        print(json.dumps({"verdict": verdict(findings), "score": score(findings),
                          "files_scanned": len(files),
                          "findings": [f.__dict__ for f in findings]}, indent=2))
    else:
        sys.stdout.write(render_markdown(findings, len(files)))
    return 1 if verdict(findings) == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
