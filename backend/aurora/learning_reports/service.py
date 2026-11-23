"""Public service: scheduled jobs may call generate_report() (created_by=None)."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.orm import Session

from ..clock import utcnow
from ..contracts.learning_reports import Period
from .builder import build
from .models import LearningReport


def generate_report(db: Session, tenant_id: uuid.UUID, period: Period, anchor: date | None = None,
                    created_by: uuid.UUID | None = None) -> LearningReport:
    data = build(db, tenant_id, period, anchor or utcnow().date())
    row = LearningReport(tenant_id=tenant_id, period=period.value, created_by=created_by, **data)
    db.add(row)
    db.flush()
    return row
