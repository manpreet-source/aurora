"""Tool routes (docs/CONTRACT.md, tools table)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from ..contracts.common import AuthContext, Page
from ..contracts.tools import (
    AllowlistIn,
    AllowlistOut,
    ToolExecuteIn,
    ToolExecutionOut,
    ToolOut,
    ToolResult,
    ToolStatus,
    ToolUpdate,
)
from ..deps import get_tenant_db, require_permissions
from ..errors import NotFound
from .service import ToolGateway

router = APIRouter(prefix="/tools", tags=["tools"])
_read = require_permissions("tools:read")
_manage = require_permissions("tools:manage")
_execute = require_permissions("tools:execute")


def _gw(request: Request) -> ToolGateway:
    gw = getattr(request.app.state, "tool_gateway", None)
    if gw is None:
        gw = request.app.state.tool_gateway = ToolGateway(request.app.state.settings)
    return gw  # type: ignore[no-any-return]


@router.get("", response_model=list[ToolOut])
def list_tools(request: Request, ctx: AuthContext = Depends(_read), db: Session = Depends(get_tenant_db)) -> list[ToolOut]:
    return _gw(request).list_tools(db, ctx)


@router.get("/allowlists", response_model=list[AllowlistOut])
def list_allowlists(request: Request, ctx: AuthContext = Depends(_read),
                    db: Session = Depends(get_tenant_db)) -> list[AllowlistOut]:
    return _gw(request).list_allowlists(db)


@router.get("/allowlists/{agent_key}", response_model=AllowlistOut)
def get_allowlist(agent_key: str, request: Request, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> AllowlistOut:
    return _gw(request).get_allowlist(db, agent_key)


@router.put("/allowlists/{agent_key}", response_model=AllowlistOut)
def put_allowlist(agent_key: str, body: AllowlistIn, request: Request, ctx: AuthContext = Depends(_manage),
                  db: Session = Depends(get_tenant_db)) -> AllowlistOut:
    return _gw(request).set_allowlist(db, ctx, agent_key, body.tools)


@router.get("/executions", response_model=Page[ToolExecutionOut])
def list_executions(request: Request, limit: int = Query(50, ge=1, le=200), cursor: str | None = None,
                    tool: str | None = None, status: ToolStatus | None = None, agent_key: str | None = None,
                    run_id: uuid.UUID | None = None, ctx: AuthContext = Depends(_read),
                    db: Session = Depends(get_tenant_db)) -> Page[ToolExecutionOut]:
    return _gw(request).list_executions(db, limit=limit, cursor=cursor, tool=tool, status=status,
                                        agent_key=agent_key, run_id=run_id, ctx=ctx)


@router.get("/executions/{execution_id}", response_model=ToolExecutionOut)
def get_execution(execution_id: uuid.UUID, request: Request, ctx: AuthContext = Depends(_read),
                  db: Session = Depends(get_tenant_db)) -> ToolExecutionOut:
    return _gw(request).get_execution(db, execution_id, ctx)


@router.patch("/{name}", response_model=ToolOut)
def patch_tool(name: str, body: ToolUpdate, request: Request, ctx: AuthContext = Depends(_manage),
               db: Session = Depends(get_tenant_db)) -> ToolOut:
    return _gw(request).update_tool(db, ctx, name, body)


@router.post("/{name}/execute", response_model=ToolResult)
def execute_tool(name: str, body: ToolExecuteIn, request: Request, ctx: AuthContext = Depends(_execute),
                 db: Session = Depends(get_tenant_db)) -> ToolResult:
    gw = _gw(request)
    if gw.resolve(name) is None:
        # unknown tools are still logged by the gateway (denied by default), but the HTTP surface says 404
        gw.execute(db, ctx, name, body.args, agent_key=body.agent_key)
        db.commit()
        raise NotFound("Tool not found")
    return gw.execute_or_raise(db, ctx, name, body.args, agent_key=body.agent_key, approval_id=body.approval_id)
