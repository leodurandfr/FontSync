"""« J'aime » **personnel** d'une famille de polices.

La bibliothèque est partagée, les favoris ne le sont pas : chaque compte a sa
propre liste « Polices aimées ».

Le lien porte sur le **slug** de la famille, pas sur son id : le slug est
l'identité stable d'une famille (cf. `services/family_grouper.py`), alors que
l'id change quand les familles automatiques sont recalculées (`regroup_all`).
Un favori survit donc à un regroupement ; si la famille disparaît (toutes ses
polices à la corbeille), le favori dort et réapparaît avec elle.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.base import Base, UUIDPrimaryKey


class FamilyLike(UUIDPrimaryKey, Base):
    __tablename__ = "family_likes"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    family_slug: Mapped[str] = mapped_column(String(500), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "family_slug", name="uq_family_likes_user_slug"),
    )
