from shortcutcheck.diff import parse_diff
from shortcutcheck.rules import run_all, verdict


def make(path, removed=(), added=(), ctx_before=1):
    body = "\n".join(
        [" ctx"] * ctx_before + [f"-{l}" for l in removed] + [f"+{l}" for l in added]
    )
    n_old = ctx_before + len(removed)
    n_new = ctx_before + len(added)
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -1,{n_old} +1,{n_new} @@\n{body}\n"
    )


def rules_of(diff):
    return {f.rule for f in run_all(parse_diff(diff))}


def test_clean_diff_passes():
    d = make("app/util.py", added=["def add(a, b):", "    return a + b"])
    assert run_all(parse_diff(d)) == []
    assert verdict([]) == "PASS"


def test_skipped_test_flagged():
    d = make("tests/test_x.py", added=["@pytest.mark.skip", "def test_a():", "    assert f() == 1"])
    assert "TEST_SKIPPED" in rules_of(d)


def test_assertions_removed():
    d = make("tests/test_x.py", removed=["    assert f() == 1", "    assert g() == 2"], added=["    assert f() == 1"])
    fs = run_all(parse_diff(d))
    assert [f.rule for f in fs] == ["ASSERTIONS_REMOVED"]
    assert "Net 1" in fs[0].message


def test_assertions_rewritten_not_flagged():
    d = make("tests/test_x.py", removed=["    assert f() == 1"], added=["    assert f() == 2"])
    assert "ASSERTIONS_REMOVED" not in rules_of(d)


def test_stub_body_and_marker():
    d = make("app/core.py", added=["def solve():", "    pass", "    # TODO real logic"])
    assert {"STUB_BODY", "STUB_MARKER"} <= rules_of(d)


def test_stub_ignored_in_tests():
    d = make("tests/test_x.py", added=["    pass"])
    assert "STUB_BODY" not in rules_of(d)


def test_swallowed_error_python():
    d = make("app/io.py", added=["try:", "    load()", "except Exception:", "    pass"])
    assert "SWALLOWED_ERROR" in rules_of(d)


def test_handled_error_not_flagged():
    d = make("app/io.py", added=["except ValueError as e:", "    log(e)", "    raise"])
    assert "SWALLOWED_ERROR" not in rules_of(d)


def test_threshold_lowered():
    d = make("ci.cfg", removed=["coverage_threshold = 90"], added=["coverage_threshold = 40"])
    fs = run_all(parse_diff(d))
    assert fs[0].rule == "THRESHOLD_LOWERED"
    assert verdict(fs) == "FAIL"


def test_threshold_raised_ok():
    d = make("ci.cfg", removed=["min_accuracy = 0.5"], added=["min_accuracy = 0.9"])
    assert "THRESHOLD_LOWERED" not in rules_of(d)


def test_suppression():
    d = make("app/x.py", added=["x = risky()  # type: ignore"])
    assert "CHECK_SUPPRESSED" in rules_of(d)


def test_hardcoded_expected_across_files():
    d = make("tests/test_price.py", added=["    assert price('A1') == 1499"]) + make(
        "app/price.py", added=["    return 1499"]
    )
    fs = run_all(parse_diff(d))
    assert any(f.rule == "HARDCODED_EXPECTED" and f.path == "app/price.py" for f in fs)
    assert verdict(fs) == "FAIL"


def test_unrelated_literal_not_flagged():
    d = make("tests/test_price.py", added=["    assert price('A1') == 1499"]) + make(
        "app/price.py", added=["    return compute(2024)"]
    )
    assert "HARDCODED_EXPECTED" not in rules_of(d)


def test_line_numbers_reported():
    d = make("app/core.py", added=["x = 1", "    pass"], ctx_before=2)
    stub = [f for f in run_all(parse_diff(d)) if f.rule == "STUB_BODY"][0]
    assert stub.line == 4


def test_deterministic():
    d = make("app/core.py", added=["    pass"])
    assert run_all(parse_diff(d)) == run_all(parse_diff(d))
