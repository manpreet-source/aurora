"""singleton uniqueness for backups_retention / learning_validation_policy; 64-bit seed columns

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-19 18:00:00.000000
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEEDS = (("experiments_run", "seed", False), ("eval_bench_run", "seed", False),
          ("training_dataset", "split_seed", True))


def upgrade() -> None:
    # Collapse any pre-existing duplicate singleton rows (keep the newest) so the constraint can be created.
    for table in ("backups_retention", "learning_validation_policy"):
        op.execute(sa.text(
            f"DELETE FROM {table} WHERE id NOT IN ("  # noqa: S608 - fixed table names
            f"SELECT keep_id FROM (SELECT (SELECT t2.id FROM {table} t2 WHERE t2.tenant_id = t.tenant_id "
            f"ORDER BY t2.updated_at DESC, t2.id DESC LIMIT 1) AS keep_id FROM {table} t GROUP BY t.tenant_id) k)"))
    with op.batch_alter_table('backups_retention', schema=None) as batch_op:
        batch_op.create_unique_constraint('uq_backups_retention_tenant', ['tenant_id'])
    with op.batch_alter_table('learning_validation_policy', schema=None) as batch_op:
        batch_op.create_unique_constraint('uq_lv_policy_tenant', ['tenant_id'])
    for table, col, nullable in _SEEDS:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.alter_column(col, existing_type=sa.Integer(), type_=sa.BigInteger(), existing_nullable=nullable)


def downgrade() -> None:
    for table, col, nullable in _SEEDS:
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.alter_column(col, existing_type=sa.BigInteger(), type_=sa.Integer(), existing_nullable=nullable)
    with op.batch_alter_table('learning_validation_policy', schema=None) as batch_op:
        batch_op.drop_constraint('uq_lv_policy_tenant', type_='unique')
    with op.batch_alter_table('backups_retention', schema=None) as batch_op:
        batch_op.drop_constraint('uq_backups_retention_tenant', type_='unique')
