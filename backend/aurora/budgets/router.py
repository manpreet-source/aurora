"""Budget routes (mounted at /api/v1)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..contracts.budgets import BudgetCheckIn, BudgetCheckOut, BudgetCreate, BudgetOut, BudgetUpdate
from ..contracts.common import AuthContext
from ..deps import get_tenant_db, require_permissions
from . import service

router = APIRouter(tags=["budgets"])


@router.get("/budgets", response_model=list[BudgetOut])
def list_budgets(ctx: AuthContext = Depends(require_permissions("budgets:read")),
                 db: Session = Depends(get_tenant_db)) -> list[BudgetOut]:
    return service.list_budgets(db, ctx)


@router.post("/budgets", response_model=BudgetOut, status_code=201)
def create_budget(body: BudgetCreate, ctx: AuthContext = Depends(require_permissions("budgets:manage")),
                  db: Session = Depends(get_tenant_db)) -> BudgetOut:
    return service.create_budget(db, ctx, body)


@router.post("/budgets/check", response_model=BudgetCheckOut)
def check_budget(body: BudgetCheckIn, ctx: AuthContext = Depends(require_permissions("budgets:read")),
                 db: Session = Depends(get_tenant_db)) -> BudgetCheckOut:
    return service.evaluate(db, ctx, tokens=body.tokens, cost_usd=body.cost_usd, seconds=body.seconds,
                            task_id=body.task_id, conversation_id=body.conversation_id)


@router.patch("/budgets/{budget_id}", response_model=BudgetOut)
def update_budget(budget_id: uuid.UUID, body: BudgetUpdate,
                  ctx: AuthContext = Depends(require_permissions("budgets:manage")),
                  db: Session = Depends(get_tenant_db)) -> BudgetOut:
    return service.update_budget(db, ctx, budget_id, body)


@router.delete("/budgets/{budget_id}", status_code=204)
def delete_budget(budget_id: uuid.UUID, ctx: AuthContext = Depends(require_permissions("budgets:manage")),
                  db: Session = Depends(get_tenant_db)) -> Response:
    service.delete_budget(db, ctx, budget_id)
    return Response(status_code=204)
