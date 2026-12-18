"""family curation

Revision ID: d3a9f61c8e25
Revises: c2f6a8d4e917
Create Date: 2026-12-18 10:00:00.000000

Regroupement manuel des familles (« Manage › Familles ») :

- `fonts.style_name_override` : nom de style affiché, choisi côté serveur
  (le fichier n'est jamais réécrit) ;
- `font_family_aliases` : noms absorbés par une famille manuelle, pour que les
  polices à venir de ces noms rejoignent la famille fusionnée ;
- `family_suggestion_dismissals` : suggestions de regroupement écartées.

Ajout pur. ``downgrade()`` supprime le tout : fusions et renommages restent en
place, mais les noms absorbés et les styles renommés sont perdus.
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d3a9f61c8e25"
down_revision: Union[str, None] = "c2f6a8d4e917"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("fonts") as batch_op:
        batch_op.add_column(
            sa.Column("style_name_override", sa.String(length=200), nullable=True)
        )

    op.create_table(
        "font_family_aliases",
        sa.Column("slug", sa.String(length=500), nullable=False),
        sa.Column("family_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["family_id"],
            ["font_families.id"],
            name="fk_font_family_aliases_family_id_font_families",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("slug"),
    )
    op.create_index(
        "ix_font_family_aliases_family_id", "font_family_aliases", ["family_id"]
    )

    op.create_table(
        "family_suggestion_dismissals",
        sa.Column("key", sa.String(length=1100), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("(CURRENT_TIMESTAMP)"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key"),
    )


def downgrade() -> None:
    op.drop_table("family_suggestion_dismissals")
    op.drop_index("ix_font_family_aliases_family_id", "font_family_aliases")
    op.drop_table("font_family_aliases")
    with op.batch_alter_table("fonts") as batch_op:
        batch_op.drop_column("style_name_override")
