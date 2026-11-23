"""robotics routes (docs/CONTRACT.md, robotics table). Simulated robot only; real adapters are unavailable."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.robotics import (
    AdapterOut,
    CommandIn,
    CommandOut,
    CommandStatus,
    DeviceCreate,
    DeviceOut,
    ProfileCreate,
    ProfileOut,
)
from ..deps import get_tenant_db, require_permissions
from ..errors import ValidationFailed
from ..pagination import paginate
from . import service
from .models import RoboticsCommand

router = APIRouter(tags=["robotics"])
_read = require_permissions("robotics:read")
_manage = require_permissions("robotics:manage")
_actuate = require_permissions("robotics:actuate")


@router.get("/robotics/adapters", response_model=list[AdapterOut])
def adapters(ctx: AuthContext = Depends(_read)) -> list[AdapterOut]:
    return service.list_adapters()


@router.get("/robotics/profiles", response_model=list[ProfileOut])
def profiles(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[ProfileOut]:
    return [service.profile_out(p) for p in service.list_profiles(db, ctx)]


@router.post("/robotics/profiles", status_code=201, response_model=ProfileOut)
def create_profile(body: ProfileCreate, ctx: AuthContext = Depends(_manage),
                   db: Session = Depends(get_tenant_db)) -> ProfileOut:
    return service.profile_out(service.create_profile(db, ctx, body))


@router.get("/robotics/devices", response_model=list[DeviceOut])
def devices(ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[DeviceOut]:
    return [service.device_out(d) for d in service.list_devices(db, ctx)]


@router.post("/robotics/devices", status_code=201, response_model=DeviceOut)
def create_device(body: DeviceCreate, ctx: AuthContext = Depends(_manage),
                  db: Session = Depends(get_tenant_db)) -> DeviceOut:
    return service.device_out(service.create_device(db, ctx, body))


@router.get("/robotics/devices/{device_id}", response_model=DeviceOut)
def get_device(device_id: uuid.UUID, ctx: AuthContext = Depends(_read),
               db: Session = Depends(get_tenant_db)) -> DeviceOut:
    return service.device_out(service.get_device(db, ctx, device_id))


@router.delete("/robotics/devices/{device_id}", status_code=204)
def delete_device(device_id: uuid.UUID, ctx: AuthContext = Depends(_manage),
                  db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_device(db, ctx, device_id)
    return Response(status_code=204)


@router.get("/robotics/devices/{device_id}/state", response_model=dict)
def device_state(device_id: uuid.UUID, ctx: AuthContext = Depends(_read),
                 db: Session = Depends(get_tenant_db)) -> dict[str, Any]:
    return service.device_state(service.get_device(db, ctx, device_id))


@router.post("/robotics/devices/{device_id}/commands", status_code=201, response_model=CommandOut)
def issue_command(device_id: uuid.UUID, body: CommandIn, ctx: AuthContext = Depends(_actuate),
                  db: Session = Depends(get_tenant_db)) -> CommandOut:
    return service.command_out(service.issue_command(db, ctx, device_id, body))


@router.get("/robotics/devices/{device_id}/commands", response_model=Page[CommandOut])
def list_commands(device_id: uuid.UUID, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                  status: str | None = None, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> Page[CommandOut]:
    d = service.get_device(db, ctx, device_id)
    stmt = select(RoboticsCommand).where(RoboticsCommand.tenant_id == ctx.tenant_id, RoboticsCommand.device_id == d.id)
    if status is not None:
        try:
            stmt = stmt.where(RoboticsCommand.status == CommandStatus(status).value)
        except ValueError as exc:
            raise ValidationFailed("invalid status", details={"field": "status"}) from exc
    rows, nxt = paginate(db, stmt, RoboticsCommand, limit=limit, cursor=cursor)
    return Page[CommandOut](items=[service.command_out(c) for c in rows], next_cursor=nxt)
