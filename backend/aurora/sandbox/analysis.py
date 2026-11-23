"""Static analysis (never executes the analysed code): builtin AST rules + ruff + bandit when installed.

A `high` finding blocks the run. The block can only be lifted by policy/operator, never by the model.
"""

from __future__ import annotations

import ast
import json
import shutil
import subprocess  # noqa: S404 - runs the analysers (ruff/bandit) only, never the analysed code  # nosec B404 - subprocess used with fixed argv only
import sys
import tempfile
from pathlib import Path
from typing import Any

from ..contracts.sandbox import StaticAnalysisOut, StaticFinding

HIGH_MODULES = {"subprocess": "process spawning", "socket": "raw network access", "ctypes": "native code / FFI",
                "pty": "pseudo-terminals", "_posixsubprocess": "process spawning"}
NET_MODULES = {"urllib.request", "http.client", "requests", "httpx", "ftplib", "smtplib", "telnetlib", "aiohttp",
               "urllib3", "websockets", "xmlrpc.client"}
HIGH_CALLS = {"os.system", "os.popen", "os.fork", "os.forkpty", "os.kill", "os.killpg", "os.setsid", "os.chroot",
              "shutil.rmtree", "os.execv", "os.execve", "os.execvp", "os.execl", "os.execlp", "os.spawnl",
              "os.spawnv", "os.spawnlp", "os.spawnvp", "os.posix_spawn"}
HIGH_CALLS |= {"eval", "exec", "compile", "__import__", "importlib.import_module", "builtins.__import__",
               "builtins.eval", "builtins.exec"}
MEDIUM_CALLS = {"os.remove", "os.unlink", "os.rmdir", "os.rename",
                "os.environ.get", "os.getenv", "pickle.loads", "pickle.load",
                "marshal.loads"}
TOOL_TIMEOUT = 30


def _qual(node: ast.AST, aliases: dict[str, str]) -> str | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    base = aliases.get(node.id, node.id)
    return ".".join([base, *reversed(parts)])


def builtin_scan(code: str) -> list[StaticFinding]:
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return [StaticFinding(tool="builtin", rule="syntax-error", severity="medium", line=exc.lineno,
                              message=f"syntax error: {exc.msg}")]
    out: list[StaticFinding] = []
    aliases: dict[str, str] = {}

    def add(rule: str, sev: str, node: ast.AST, msg: str) -> None:
        out.append(StaticFinding(tool="builtin", rule=rule, severity=sev, line=getattr(node, "lineno", None), message=msg))

    def check_module(mod: str, node: ast.AST) -> None:
        root = mod.split(".")[0]
        if root in HIGH_MODULES:
            add("import-" + root, "high", node, f"import of {mod}: {HIGH_MODULES[root]}")
        elif mod in NET_MODULES or root in NET_MODULES:
            add("import-network", "medium", node, f"import of {mod}: network library")

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                aliases[(a.asname or a.name).split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
                check_module(a.name, node)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            check_module(node.module, node)
            for a in node.names:
                aliases[a.asname or a.name] = f"{node.module}.{a.name}"
                check_module(f"{node.module}.{a.name}", node)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _qual(node.func, aliases)
        if name in HIGH_CALLS:
            add("call-" + str(name), "high", node, f"call to {name}")
        elif name in MEDIUM_CALLS:
            add("call-" + str(name), "medium", node, f"call to {name}")
        elif name == "open" and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str) and (node.args[0].value.startswith(("/", "~")) or ".." in node.args[0].value):
            add("open-outside-workspace", "medium", node, "open() of a path outside the workspace")
    return out


def _tool(name: str) -> str | None:
    p = Path(sys.executable).parent / name
    if p.exists():
        return str(p)
    return shutil.which(name)


def tool_availability() -> dict[str, bool]:
    return {"ruff": _tool("ruff") is not None, "bandit": _tool("bandit") is not None}


def _run_tool(args: list[str], cwd: str) -> str | None:
    env = {"PATH": "/usr/bin:/bin", "HOME": cwd, "LANG": "C.UTF-8"}
    try:
        p = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=TOOL_TIMEOUT,  # noqa: S603  # nosec B603 - fixed argv list, no shell, no untrusted input
                           check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout


def _ruff(path: str, cwd: str, label: str) -> list[StaticFinding] | None:
    exe = _tool("ruff")
    if exe is None:
        return None
    raw = _run_tool([exe, "check", "--isolated", "--no-cache", "--output-format", "json", "--select", "E9,F", path], cwd)
    try:
        items: list[dict[str, Any]] = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return None
    res: list[StaticFinding] = []
    for it in items:
        code = it.get("code") or "syntax-error"
        sev = "medium" if (code.startswith("E9") or code == "syntax-error" or code in ("F821", "F822", "F823")) else "low"
        res.append(StaticFinding(tool="ruff", rule=code, severity=sev, line=(it.get("location") or {}).get("row"),
                                 message=label + str(it.get("message", ""))))
    return res


def _bandit(path: str, cwd: str, label: str) -> list[StaticFinding] | None:
    exe = _tool("bandit")
    if exe is None:
        return None
    raw = _run_tool([exe, "-q", "-f", "json", "--exit-zero", "-s", "B101", path], cwd)
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return None
    sev_map = {"HIGH": "high", "MEDIUM": "medium", "LOW": "low"}
    return [StaticFinding(tool="bandit", rule=str(r.get("test_id", "bandit")),
                          severity=sev_map.get(str(r.get("issue_severity", "")).upper(), "info"),
                          line=r.get("line_number"), message=label + str(r.get("issue_text", "")))
            for r in data.get("results", [])]


def analyze(code: str, tests: str | None = None, files: dict[str, str] | None = None) -> StaticAnalysisOut:
    """Analyse `code`, `tests` and every extra workspace `.py` file. Findings from tests are prefixed '[tests]'.
    Advisory only: static analysis cannot stop aliasing/obfuscation; the policy gate is the control."""
    targets = [("solution.py", code, "")] + ([("test_solution.py", tests, "[tests] ")] if tests else [])
    for i, (fname, text) in enumerate(sorted((files or {}).items())):
        if fname.endswith(".py"):
            targets.append((f"extra_{i}.py", text, f"[{fname}] "))
    findings: list[StaticFinding] = []
    run: list[str] = ["builtin"]
    unavailable: list[str] = []
    ok = {"ruff": True, "bandit": True}
    with tempfile.TemporaryDirectory(prefix="aurora-analyze-") as d:
        for fname, text, label in targets:
            for f in builtin_scan(text):
                f.message = label + f.message
                findings.append(f)
            (Path(d) / fname).write_text(text, encoding="utf-8")
            for name, fn in (("ruff", _ruff), ("bandit", _bandit)):
                r = fn(fname, d, label)
                if r is None:
                    ok[name] = False
                else:
                    findings.extend(r)
    for name in ("ruff", "bandit"):
        (run if ok[name] else unavailable).append(name)
    seen: set[tuple[str, str, int | None, str]] = set()
    dedup = []
    for f in findings:
        k = (f.tool, f.rule, f.line, f.message)
        if k not in seen:
            seen.add(k)
            dedup.append(f)
    return StaticAnalysisOut(tools_run=run, tools_unavailable=unavailable, findings=dedup,
                             blocked=any(f.severity == "high" for f in dedup))
