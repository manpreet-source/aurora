from __future__ import annotations

from aurora.sandbox import analysis


def test_builtin_blocks_process_and_network() -> None:
    r = analysis.analyze("import subprocess\nsubprocess.run(['ls'])\n")
    assert r.blocked and "builtin" in r.tools_run
    assert any(f.rule == "import-subprocess" and f.severity == "high" for f in r.findings)
    assert analysis.analyze("import socket\n").blocked
    assert analysis.analyze("import os as o\no.system('x')\n").blocked  # alias-aware
    assert analysis.analyze("from shutil import rmtree\nrmtree('/x')\n").blocked


def test_medium_does_not_block_and_clean_code_passes() -> None:
    r = analysis.analyze("import os\nx = os.getenv('A')\n")
    assert not r.blocked and any(f.severity == "medium" for f in r.findings)
    clean = analysis.analyze("def f(a, b):\n    return a + b\n")
    assert not clean.blocked and not [f for f in clean.findings if f.severity in ("high", "medium")]


def test_syntax_error_reported_not_crash() -> None:
    r = analysis.analyze("def (:\n")
    assert any(f.rule == "syntax-error" for f in r.findings) and not r.blocked


def test_tests_are_analysed_and_labelled() -> None:
    r = analysis.analyze("x = 1\n", tests="import subprocess\n")
    assert r.blocked and any(f.message.startswith("[tests]") for f in r.findings)


def test_external_tools_reported_honestly() -> None:
    avail = analysis.tool_availability()
    r = analysis.analyze("import os\n")
    for name, ok in avail.items():
        assert (name in r.tools_run) == ok and (name in r.tools_unavailable) == (not ok)
    if avail["ruff"]:
        assert any(f.tool == "ruff" and f.rule == "F401" for f in r.findings)
    if avail["bandit"]:
        r2 = analysis.analyze("import pickle\npickle.loads(b'')\n")
        assert any(f.tool == "bandit" for f in r2.findings)
