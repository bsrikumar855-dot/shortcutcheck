# ShortcutCheck

Deterministic detector for shortcuts in code diffs, built for reviewing AI-agent output and candidate submissions.
No LLM, no network: the same diff always gives the same findings.

## Why

Agents (and rushed humans) make failing checks pass by weakening the checks instead of fixing the code.
ShortcutCheck reads a unified diff and flags the common patterns.

| Rule | Severity | Catches |
|---|---|---|
| `TEST_SKIPPED` | high | `@pytest.mark.skip`, `it.skip`, `xit`, `xfail` added |
| `ASSERTIONS_REMOVED` | high | net assertions removed from test files |
| `HARDCODED_EXPECTED` | high | a literal asserted in new tests is returned or assigned in source |
| `SWALLOWED_ERROR` | high | `except Exception: pass`, empty `catch {}` |
| `THRESHOLD_LOWERED` | high | `coverage`, `accuracy`, `min_*`, `threshold` values lowered |
| `STUB_BODY` / `STUB_MARKER` | medium / low | `pass`, `...`, `NotImplementedError`, TODO or placeholder added |
| `CHECK_SUPPRESSED` | medium | `# noqa`, `# type: ignore`, `eslint-disable`, `--no-verify` |

Verdict: any high finding is `FAIL` (exit code 1), any other finding is `WARN`, none is `PASS`.

## Use

```bash
pip install -e .
shortcutcheck examples/agent_cheat.diff          # markdown report
shortcutcheck --git main...HEAD --json           # JSON, straight from git
git diff | shortcutcheck -                       # stdin
pytest -q                                        # 15 tests
```

## Limits

- Rules are regex heuristics on diffs, so expect some false positives (a legitimate removed assertion) and misses (shortcuts that need semantic understanding).
- `HARDCODED_EXPECTED` only matches literals of 3+ digits or 4+ characters.
- Intended as a first-pass gate. Findings are evidence for a reviewer, not a verdict on intent.

## Design

Deterministic core, optional LLM language layer: decisions come only from rules. An LLM may later be used to explain findings, never to decide them.

## GitHub Action

`.github/workflows/ci.yml` runs the tests on every push and scans each pull request's diff.
A `FAIL` verdict fails the check and the report appears in the job summary.
To use it in another repo, copy the `shortcutcheck` job and replace `pip install -e .` with a checkout of this repo.
