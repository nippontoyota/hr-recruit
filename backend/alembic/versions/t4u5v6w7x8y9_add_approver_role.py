"""add APPROVER role and seed Jerry account

Revision ID: t4u5v6w7x8y9
Revises: s3t4u5v6w7x8
Create Date: 2026-12-16
"""

from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

from app.core.security import hash_password


revision: str = "t4u5v6w7x8y9"
down_revision: Union[str, None] = "s3t4u5v6w7x8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SCHEMA = "recruitment"
JERRY_EMAIL = "jerry@nippontoyota.com"
DEFAULT_PASSWORD = "nippon2026"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(f"ALTER TYPE {SCHEMA}.user_role ADD VALUE IF NOT EXISTS 'APPROVER'")

    hashed = hash_password(DEFAULT_PASSWORD)
    op.execute(
        sa.text(
            f"""
            INSERT INTO {SCHEMA}.users (
                id,
                email,
                hashed_password,
                full_name,
                role,
                branch_location,
                is_active
            )
            VALUES (
                :id,
                :email,
                :hashed_password,
                :full_name,
                CAST(:role AS {SCHEMA}.user_role),
                NULL,
                true
            )
            ON CONFLICT (email) DO NOTHING
            """
        ).bindparams(
            id=uuid.uuid4(),
            email=JERRY_EMAIL,
            hashed_password=hashed,
            full_name="Jerry",
            role="APPROVER",
        )
    )


def downgrade() -> None:
    pass
