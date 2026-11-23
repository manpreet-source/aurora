# sandbox

Isolated execution of untrusted/generated code. Python only. Flow: validate -> strict feasibility -> static analysis
(builtin AST + ruff + bandit when installed; high severity blocks) -> policy gate (`sandbox.run.<purpose>`, plus
`sandbox.strict.<purpose>` for strict; STOP, bound single-use approvals) -> execute in a temp workspace -> persist run,
full logs and artifacts (`<data_dir>/sandbox_artifacts/<tenant>/<run>/`, sha256-verified on download) -> audit event.

## SubprocessBackend: what it does
Temp workspace (deleted afterwards), environment scrubbed to a fixed minimum (no inherited secrets), RLIMIT_CPU /
FSIZE / NOFILE / CORE, wall-clock timeout with process-group SIGKILL, `python -I -B`, no stdin, pytest plugin autoload
off, secrets redacted from logs. Network is denied only when an OS facility (macOS `sandbox-exec`, Linux `unshare -rn`)
passes a live connect probe on this host; otherwise `network_disabled` is reported `false`. Memory limit (RLIMIT_AS)
is only enforced/reported on Linux.

## SubprocessBackend: what it does NOT guarantee
- It is NOT a security boundary. Same OS user as the API: the code can read/write any file that user can.
- No filesystem isolation, no process isolation, no fork-bomb protection (RLIMIT_NPROC is per-user, not set).
- No memory limit on macOS. Network denial depends on the probe above.
- Static analysis is advisory and easily evaded.
- Test results are read from a junit file written by the same process that runs the untrusted code and can be forged;
  a missing/invalid report is never counted as a pass, and a non-zero exit is never a success.

## Strict isolation
`isolation=strict` is REFUSED (status `refused`, nothing executed) unless the backend can guarantee network, filesystem
and process isolation plus CPU/memory/wall limits. The subprocess backend never can. The container backend can only
when docker answers `docker info`.

## ContainerBackend (docker CLI)
`docker run --rm --pull=never --network none --read-only --cap-drop ALL --security-opt no-new-privileges --user 65534
--memory/--pids-limit`, image `python:3.12-slim` (must exist locally; pytest must be in it for test runs). Reports
`unavailable` without docker. When docker responds it reports `unverified`: Aurora's tests use a local stub docker
only; real container isolation has never been exercised here.
