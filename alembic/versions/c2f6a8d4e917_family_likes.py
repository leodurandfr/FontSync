"""family likes

Revision ID: c2f6a8d4e917
Revises: b5d2e8f1c3a7
Create Date: 2026-11-30 10:00:00.000000

Table `family_likes` : les « Polices aimées » de chaque compte. Le lien porte
sur le slug de la famille (identité stable, survit à un regroupement). Ajout
pur.

``downgrade()`` : supprime la table. Les favoris sont perdus.
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2f6a8d4e917"
down_revision: Union[str, None] = "b5d2e8f1c3a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "family_likes",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("family_slug", sa.String(length=500), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_family_likes_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "family_slug", name="uq_family_likes_user_slug"),
    )


def downgrade() -> None:
    op.drop_table("family_likes")
