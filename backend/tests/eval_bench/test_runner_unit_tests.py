"""Plain-assert dataset tests must be collectable by pytest in the sandbox."""

from __future__ import annotations

import subprocess
import sys
import textwrap

from aurora.eval_bench.runner import as_pytest


def test_function_tests_untouched() -> None:
    src = "def test_a():\n    assert 1\n"
    assert as_pytest(src) == src


def test_module_level_asserts_are_wrapped_and_runnable(tmp_path) -> None:  # noqa: ANN001
    src = "from solution import f\nassert f(1) == 2\nassert f(2) == 3\nprint('ok')\n"
    wrapped = as_pytest(src)
    assert wrapped.startswith("def test_solution():")
    (tmp_path / "solution.py").write_text("def f(x):\n    return x + 1\n")
    (tmp_path / "test_solution.py").write_text(wrapped)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path / "test_solution.py")],  # noqa: S603
                       cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and "1 passed" in r.stdout, textwrap.shorten(r.stdout + r.stderr, 400)
    (tmp_path / "solution.py").write_text("def f(x):\n    return x\n")
    r2 = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(tmp_path / "test_solution.py")],  # noqa: S603
                        cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert r2.returncode != 0 and "1 failed" in r2.stdout
