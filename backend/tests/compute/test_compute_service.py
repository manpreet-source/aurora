from __future__ import annotations

import json

import pytest
from aurora.clock import utcnow
from aurora.compute import service
from aurora.compute.hardware import (
    PROFILES,
    classify_profile,
    detect_hardware,
    parse_nvidia_smi,
    parse_system_profiler,
)
from aurora.contracts.compute import (
    ComputeLimits,
    ComputeLimitsUpdate,
    GpuInfo,
    HardwareOut,
    PlacementTarget,
    Sensitivity,
    WorkloadIn,
)


def hw(ram_mb=16384, acc="none", gpus=None) -> HardwareOut:
    return HardwareOut(cpu_model="x", cpu_logical=8, cpu_physical=4, ram_total_mb=ram_mb, disk_total_gb=100,
                       disk_free_gb=50, os="t", arch="x86_64", python="3.12", gpus=gpus or [], accelerator=acc,
                       detected_at=utcnow())


def place(w=None, h=None, limits=None, **kw):
    args = dict(active=0, cpu_percent=10.0, ram_percent=30.0, ram_available_mb=8000, cloud_available=False)
    args.update(kw)
    return service.decide_placement(w or WorkloadIn(kind="llm"), h or hw(), limits or ComputeLimits(), **args)


def test_detect_real_hardware_sane():
    h = detect_hardware(refresh=True)
    assert h.cpu_logical >= 1 and h.ram_total_mb > 0 and h.accelerator in {"cuda", "metal", "none"}
    assert detect_hardware() is detect_hardware()  # cached


def test_detect_with_injected_runner_nvidia():
    def run(cmd):
        return "NVIDIA RTX 4090, 24564\n" if cmd[0] == "nvidia-smi" else None
    h = detect_hardware(run=run)
    assert h.accelerator == "cuda" and h.gpus[0].memory_mb == 24564


def test_detect_no_tools_is_honest():
    h = detect_hardware(run=lambda cmd: None)
    assert h.cpu_model


def test_parsers():
    assert parse_nvidia_smi("A100, 40960\nT4, bad\n")[1].memory_mb is None
    assert parse_nvidia_smi("") == []
    sp = json.dumps({"SPDisplaysDataType": [{"sppci_model": "Apple M5", "spdisplays_vendor": "sppci_vendor_Apple"}]})
    g = parse_system_profiler(sp)
    assert g[0].backend == "metal" and g[0].memory_mb is None
    assert parse_system_profiler("not json") == []


@pytest.mark.parametrize("h,pid", [
    (hw(4096), "A"), (hw(16384), "B"), (hw(16384, "metal", [GpuInfo(vendor="apple", name="m", backend="metal")]), "C"),
    (hw(65536, "metal", [GpuInfo(vendor="apple", name="m", backend="metal")]), "D"),
    (hw(32768, "cuda", [GpuInfo(vendor="nvidia", name="g", memory_mb=8192, backend="cuda")]), "C"),
    (hw(32768, "cuda", [GpuInfo(vendor="nvidia", name="g", memory_mb=24576, backend="cuda")]), "D"),
])
def test_profiles(h, pid):
    assert classify_profile(h).id == pid and set(PROFILES) == {"A", "B", "C", "D"}


def test_local_with_estimate():
    d = place(WorkloadIn(kind="llm", est_tokens=800))
    assert d.target == PlacementTarget.local and d.cloud_available is False
    assert d.constraints["profile"] == "B" and d.constraints["est_local_seconds"] == 100.0
    assert d.constraints["est_cloud_cost_usd"] == "unavailable"


def test_queue_conditions():
    assert place(active=2).target == PlacementTarget.queue
    assert place(cpu_percent=99).target == PlacementTarget.queue
    assert place(ram_percent=84, w=WorkloadIn(kind="x", est_memory_mb=2000)).target == PlacementTarget.queue
    assert place(ram_available_mb=100).target == PlacementTarget.queue


def test_deny_gpu_and_memory_when_cloud_unavailable():
    d = place(WorkloadIn(kind="x", needs_gpu=True))
    assert d.target == PlacementTarget.deny and "unavailable" in d.reason
    d = place(WorkloadIn(kind="x", est_memory_mb=999999))
    assert d.target == PlacementTarget.deny


def test_confidential_never_cloud_even_if_cloud_exists():
    lim = ComputeLimits(cloud_enabled=True)
    w = WorkloadIn(kind="x", est_memory_mb=999999, data_sensitivity=Sensitivity.confidential)
    d = place(w, limits=lim, cloud_available=True)
    assert d.target == PlacementTarget.deny and "confidential" in d.reason


def test_cloud_branch_requires_enabled_and_executor():
    w = WorkloadIn(kind="x", est_memory_mb=999999)
    assert place(w, limits=ComputeLimits(cloud_enabled=False), cloud_available=True).target == PlacementTarget.deny
    d = place(w, limits=ComputeLimits(cloud_enabled=True), cloud_available=True)
    assert d.target == PlacementTarget.cloud and d.requires_approval is True


def test_cloud_executor_unavailable_in_phase1():
    assert service.cloud_executor_available() is False


def test_limits_and_leases(db, owner_ctx, make_ctx, tenant_b):
    assert service.get_limits(db, owner_ctx) == ComputeLimits()
    out = service.update_limits(db, owner_ctx, ComputeLimitsUpdate(max_concurrent_tasks=1))
    assert out.max_concurrent_tasks == 1
    a = service.acquire_lease(db, owner_ctx, "task:1")
    assert a is not None and service.acquire_lease(db, owner_ctx, "task:2") is None
    other = make_ctx(["owner"], tenant_id=tenant_b)
    assert service.acquire_lease(db, other) is not None  # separate tenant, default limit
    assert service.release_lease(db, other, a) is False  # cannot release another tenant's lease
    assert service.release_lease(db, owner_ctx, a) is True and service.release_lease(db, owner_ctx, a) is True
    assert service.active_leases(db, owner_ctx.tenant_id) == 0
