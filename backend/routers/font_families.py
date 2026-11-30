"""Router pour les familles de polices."""

import io
import logging
import math
import uuid
import zipfile
from datetime import datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import asc, desc, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from backend.auth import Principal, require_auth
from backend.database import get_db
from backend.models.family_like import FamilyLike
from backend.models.font import Font
from backend.models.font_family import FontFamily, FontFamilyMember
from backend.schemas.font_family import (
    AddFontsToFamily,
    FamilyLikeState,
    FamilyMemberResponse,
    FamilySortField,
    FontFamilyCounts,
    FontFamilyCreate,
    FontFamilyDetailResponse,
    FontFamilyListResponse,
    FontFamilyResponse,
    FontFamilyUpdate,
    FontPreview,
    MergeFamilies,
    MergeResult,
    RegroupStats,
    SortOrder,
)
from backend.services.family_grouper import (
    compute_sort_order,
    ensure_unique_slug,
    regroup_all,
    slugify,
)
from backend.services.storage import StorageBackend, get_storage_backend
from backend.services.ws_manager import ws_manager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/font-families", tags=["font-families"])


# ---------- Helpers ----------


async def _get_family_or_404(family_id: uuid.UUID, db: AsyncSession) -> FontFamily:
    """Récupère une famille par ID ou lève 404."""
    result = await db.execute(select(FontFamily).where(FontFamily.id == family_id))
    family = result.scalar_one_or_none()
    if family is None:
        raise HTTPException(status_code=404, detail="Famille non trouvée.")
    return family


async def _liked_slugs(db: AsyncSession, principal: Principal | None) -> set[str]:
    """Slugs des familles aimées par le compte (vide sans compte)."""
    if principal is None or principal.user_id is None:
        return set()
    result = await db.execute(
        select(FamilyLike.family_slug).where(FamilyLike.user_id == principal.user_id)
    )
    return set(result.scalars().all())


async def _move_likes(db: AsyncSession, old_slug: str, new_slug: str) -> None:
    """Reporte les favoris d'un slug sur un autre (renommage, fusion), sans
    créer de doublon pour un compte qui aimait déjà la cible."""
    if old_slug == new_slug:
        return
    already = set(
        (
            await db.execute(
                select(FamilyLike.user_id).where(FamilyLike.family_slug == new_slug)
            )
        )
        .scalars()
        .all()
    )
    rows = (
        (await db.execute(select(FamilyLike).where(FamilyLike.family_slug == old_slug)))
        .scalars()
        .all()
    )
    for like in rows:
        if like.user_id in already:
            await db.delete(like)
        else:
            like.family_slug = new_slug


async def _build_family_response(
    family: FontFamily, db: AsyncSession, *, liked: bool = False
) -> FontFamilyResponse:
    """Construit la réponse d'une famille avec le preview font."""
    # Charger le membre le plus proche de Regular (weight 400) pour le preview
    result = await db.execute(
        select(FontFamilyMember)
        .join(FontFamilyMember.font)
        .where(
            FontFamilyMember.family_id == family.id,
            Font.deleted_at.is_(None),
        )
        .order_by(
            func.abs(func.coalesce(Font.weight_class, 400) - 400),
            Font.is_italic,
        )
        .limit(1)
        .options(selectinload(FontFamilyMember.font))
    )
    first_member = result.scalar_one_or_none()

    preview_font = None
    if first_member and first_member.font:
        preview_font = FontPreview(
            id=first_member.font.id,
            full_name=first_member.font.full_name,
            file_format=first_member.font.file_format,
        )

    return FontFamilyResponse(
        id=family.id,
        name=family.name,
        slug=family.slug,
        classification=family.classification,
        description=family.description,
        designer=family.designer,
        manufacturer=family.manufacturer,
        style_count=family.style_count,
        is_auto_grouped=family.is_auto_grouped,
        preview_font=preview_font,
        is_liked=liked,
        created_at=family.created_at,
        updated_at=family.updated_at,
    )


# ---------- Liste paginée ----------


@router.get("", response_model=FontFamilyListResponse)
async def list_families(
    search: str | None = None,
    classification: str | None = None,
    liked: bool = False,
    sort: FamilySortField = FamilySortField.name,
    order: SortOrder = SortOrder.asc,
    page: int = Query(1, ge=1),
    per_page: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(require_auth),
) -> FontFamilyListResponse:
    """Liste paginée des familles avec filtres.

    ``liked=true`` restreint aux « Polices aimées » du compte qui demande.
    """
    query = select(FontFamily)
    liked_slugs = await _liked_slugs(db, principal)

    if liked:
        query = query.where(FontFamily.slug.in_(liked_slugs))

    if search:
        pattern = f"%{search}%"
        query = query.where(
            or_(
                FontFamily.name.ilike(pattern),
                FontFamily.designer.ilike(pattern),
                FontFamily.manufacturer.ilike(pattern),
            )
        )

    if classification:
        query = query.where(FontFamily.classification == classification)

    # Compte total
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar() or 0

    # Tri
    sort_column = getattr(FontFamily, sort.value)
    order_func = desc if order == SortOrder.desc else asc
    query = query.order_by(order_func(sort_column))

    # Pagination
    offset = (page - 1) * per_page
    query = query.offset(offset).limit(per_page)

    result = await db.execute(query)
    families = result.scalars().all()

    items = [
        await _build_family_response(f, db, liked=f.slug in liked_slugs)
        for f in families
    ]

    return FontFamilyListResponse(
        items=items,
        total=total,
        page=page,
        per_page=per_page,
        pages=math.ceil(total / per_page) if total > 0 else 0,
    )


# ---------- Fusion (avant /{family_id} pour éviter les conflits de route) ----------


@router.get("/counts", response_model=FontFamilyCounts)
async def count_families(
    db: AsyncSession = Depends(get_db),
    principal: Principal | None = Depends(require_auth),
) -> FontFamilyCounts:
    """Nombre de familles par classification, sans filtre.

    Même périmètre que la liste (`GET /api/font-families` sans filtre) : la
    barre latérale affiche ces nombres à côté de chaque catégorie, et celui des
    « Polices aimées » du compte qui demande.
    """
    result = await db.execute(
        select(FontFamily.classification, func.count(FontFamily.id)).group_by(
            FontFamily.classification
        )
    )
    by_classification: dict[str, int] = {}
    total = 0
    for classification, count in result.all():
        total += count
        if classification:
            by_classification[classification] = count
    liked_slugs = await _liked_slugs(db, principal)
    liked = 0
    if liked_slugs:
        liked = (
            await db.execute(
                select(func.count(FontFamily.id)).where(
                    FontFamily.slug.in_(liked_slugs)
                )
            )
        ).scalar() or 0
    return FontFamilyCounts(
        total=total, by_classification=by_classification, liked=liked
    )


@router.post("/merge", response_model=MergeResult)
async def merge_families(
    body: MergeFamilies,
    db: AsyncSession = Depends(get_db),
) -> MergeResult:
    """Fusionne plusieurs familles en une seule.

    Si target_family_id est fourni, cette famille est conservée.
    Sinon, la famille avec le plus de styles est conservée.
    """
    # Charger toutes les familles
    families: list[FontFamily] = []
    for fid in body.family_ids:
        family = await _get_family_or_404(fid, db)
        families.append(family)

    # Déterminer la famille survivante
    if body.target_family_id is not None:
        survivor = next((f for f in families if f.id == body.target_family_id), None)
        if survivor is None:
            raise HTTPException(
                status_code=400,
                detail="target_family_id doit faire partie de family_ids.",
            )
    else:
        # Automatique : garder celle avec le plus de styles
        survivor = max(families, key=lambda f: f.style_count)

    to_merge = [f for f in families if f.id != survivor.id]
    fonts_moved = 0

    for source_family in to_merge:
        # Récupérer les membres de la famille source
        result = await db.execute(
            select(FontFamilyMember).where(
                FontFamilyMember.family_id == source_family.id
            )
        )
        members = result.scalars().all()

        for member in members:
            member.family_id = survivor.id
            fonts_moved += 1

        # Les favoris de la famille absorbée suivent la survivante.
        await _move_likes(db, source_family.slug, survivor.slug)
        # Flush les déplacements avant de supprimer la famille source
        await db.flush()
        # Supprimer la famille source (les membres sont déjà déplacés)
        await db.delete(source_family)

    # Recalculer style_count depuis les données réelles (hors soft-deleted)
    count_result = await db.execute(
        select(func.count())
        .select_from(FontFamilyMember)
        .join(FontFamilyMember.font)
        .where(
            FontFamilyMember.family_id == survivor.id,
            Font.deleted_at.is_(None),
        )
    )
    survivor.style_count = count_result.scalar() or 0
    survivor.updated_at = datetime.now(timezone.utc)
    await db.commit()

    result = MergeResult(
        surviving_family_id=survivor.id,
        fonts_moved=fonts_moved,
        families_deleted=len(to_merge),
    )
    await ws_manager.broadcast_to_clients(
        {"type": "family.merged", "data": result.model_dump(mode="json", by_alias=True)}
    )
    return result


# ---------- Regroupement (avant /{family_id} pour éviter les conflits de route) ----------


@router.post("/regroup", response_model=RegroupStats)
async def regroup_fonts(
    db: AsyncSession = Depends(get_db),
) -> RegroupStats:
    """Regroupe toutes les fonts en familles.

    Utile après la migration initiale ou pour recalculer les familles
    après un import massif.
    """
    stats = await regroup_all(db)
    await db.commit()

    regroup_stats = RegroupStats(**stats)
    await ws_manager.broadcast_to_clients(
        {
            "type": "families.regrouped",
            "data": regroup_stats.model_dump(by_alias=True),
        }
    )

    return regroup_stats


# ---------- Détail ----------


@router.get("/{family_id}", response_model=FontFamilyDetailResponse)
async def get_family(
    family_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal | None = Depends(require_auth),
) -> FontFamilyDetailResponse:
    """Détail d'une famille avec ses membres triés par sort_order."""
    family = await _get_family_or_404(family_id, db)

    # Charger les membres avec leurs fonts
    result = await db.execute(
        select(FontFamilyMember)
        .where(FontFamilyMember.family_id == family.id)
        .order_by(FontFamilyMember.sort_order)
        .options(selectinload(FontFamilyMember.font))
    )
    members_rows = result.scalars().all()

    members = []
    preview_font = None
    for m in members_rows:
        font = m.font
        if font and font.deleted_at is None:
            if preview_font is None:
                preview_font = FontPreview(
                    id=font.id,
                    full_name=font.full_name,
                    file_format=font.file_format,
                )
            members.append(
                FamilyMemberResponse(
                    font_id=font.id,
                    sort_order=m.sort_order,
                    original_filename=font.original_filename,
                    full_name=font.full_name,
                    subfamily_name=font.subfamily_name,
                    postscript_name=font.postscript_name,
                    file_format=font.file_format,
                    file_size=font.file_size,
                    weight_class=font.weight_class,
                    is_italic=font.is_italic,
                    is_variable=font.is_variable,
                )
            )

    return FontFamilyDetailResponse(
        id=family.id,
        name=family.name,
        slug=family.slug,
        classification=family.classification,
        description=family.description,
        designer=family.designer,
        manufacturer=family.manufacturer,
        style_count=family.style_count,
        is_auto_grouped=family.is_auto_grouped,
        preview_font=preview_font,
        is_liked=family.slug in await _liked_slugs(db, principal),
        created_at=family.created_at,
        updated_at=family.updated_at,
        members=members,
    )


# ---------- Polices aimées ----------


async def _set_like(
    family_id: uuid.UUID, liked: bool, db: AsyncSession, principal: Principal
) -> FamilyLikeState:
    """Aime / n'aime plus une famille, pour le compte qui le demande seulement.

    Idempotent : aimer deux fois ne crée pas de doublon, retirer un favori
    absent ne fait rien.
    """
    if principal.user_id is None:
        raise HTTPException(status_code=403, detail="Les favoris demandent un compte.")
    family = await _get_family_or_404(family_id, db)
    existing = (
        await db.execute(
            select(FamilyLike).where(
                FamilyLike.user_id == principal.user_id,
                FamilyLike.family_slug == family.slug,
            )
        )
    ).scalar_one_or_none()
    if liked and existing is None:
        db.add(FamilyLike(user_id=principal.user_id, family_slug=family.slug))
    elif not liked and existing is not None:
        await db.delete(existing)
    await db.commit()
    return FamilyLikeState(family_id=family.id, liked=liked)


@router.put("/{family_id}/like", response_model=FamilyLikeState)
async def like_family(
    family_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(require_auth),
) -> FamilyLikeState:
    """Ajoute la famille aux « Polices aimées » du compte."""
    return await _set_like(family_id, True, db, principal)


@router.delete("/{family_id}/like", response_model=FamilyLikeState)
async def unlike_family(
    family_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    principal: Principal = Depends(require_auth),
) -> FamilyLikeState:
    """Retire la famille des « Polices aimées » du compte."""
    return await _set_like(family_id, False, db, principal)


# ---------- Archive (téléchargement de toute la famille) ----------


def get_storage() -> StorageBackend:
    return get_storage_backend()


@router.get("/{family_id}/archive")
async def download_family_archive(
    family_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    storage: StorageBackend = Depends(get_storage),
) -> Response:
    """Télécharge toutes les graisses non supprimées de la famille en .zip."""
    family = await _get_family_or_404(family_id, db)

    result = await db.execute(
        select(FontFamilyMember)
        .where(FontFamilyMember.family_id == family.id)
        .order_by(FontFamilyMember.sort_order)
        .options(selectinload(FontFamilyMember.font))
    )
    members = result.scalars().all()

    buffer = io.BytesIO()
    used_names: set[str] = set()
    count = 0
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for member in members:
            font = member.font
            if font is None or font.deleted_at is not None:
                continue
            try:
                data = await storage.retrieve(font.file_hash, font.file_format)
            except FileNotFoundError:
                # Une graisse manquante au stockage ne doit pas faire échouer
                # tout le zip : on l'ignore et on continue.
                continue
            archive.writestr(_unique_archive_name(font, used_names), data)
            count += 1

    if count == 0:
        raise HTTPException(
            status_code=404, detail="Aucun fichier disponible pour cette famille."
        )

    filename = f"{family.slug or slugify(family.name)}.zip"
    encoded = quote(filename, safe="")
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{encoded}",
        },
    )


def _unique_archive_name(font: Font, used: set[str]) -> str:
    """Nom de fichier unique dans le zip (les graisses peuvent partager un nom)."""
    base = font.original_filename or f"{font.id}.{font.file_format}"
    if base not in used:
        used.add(base)
        return base
    stem, dot, ext = base.rpartition(".")
    if not dot:
        stem, ext = base, ""
    i = 2
    while True:
        candidate = f"{stem}-{i}.{ext}" if ext else f"{stem}-{i}"
        if candidate not in used:
            used.add(candidate)
            return candidate
        i += 1


# ---------- Création ----------


@router.post("", response_model=FontFamilyResponse, status_code=201)
async def create_family(
    body: FontFamilyCreate,
    db: AsyncSession = Depends(get_db),
) -> FontFamilyResponse:
    """Crée une famille manuellement."""
    slug = await ensure_unique_slug(db, slugify(body.name))
    family = FontFamily(
        name=body.name,
        slug=slug,
        description=body.description,
        is_auto_grouped=False,
        style_count=0,
    )
    db.add(family)
    await db.commit()
    await db.refresh(family)
    response = await _build_family_response(family, db)
    await ws_manager.broadcast_to_clients(
        {
            "type": "family.created",
            "data": response.model_dump(
                mode="json", by_alias=True, exclude={"is_liked"}
            ),
        }
    )
    return response


# ---------- Modification ----------


@router.patch("/{family_id}", response_model=FontFamilyResponse)
async def update_family(
    family_id: uuid.UUID,
    body: FontFamilyUpdate,
    db: AsyncSession = Depends(get_db),
) -> FontFamilyResponse:
    """Modifie une famille."""
    family = await _get_family_or_404(family_id, db)
    update_data = body.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(status_code=400, detail="Aucun champ à modifier.")

    # Si le nom change, recalculer le slug
    if "name" in update_data:
        old_slug = family.slug
        family.slug = await ensure_unique_slug(db, slugify(update_data["name"]))
        await _move_likes(db, old_slug, family.slug)

    for field, value in update_data.items():
        setattr(family, field, value)

    family.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(family)
    response = await _build_family_response(family, db)
    await ws_manager.broadcast_to_clients(
        {
            "type": "family.updated",
            "data": response.model_dump(
                mode="json", by_alias=True, exclude={"is_liked"}
            ),
        }
    )
    return response


# ---------- Suppression ----------


@router.delete("/{family_id}", status_code=204)
async def delete_family(
    family_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    """Supprime une famille. Les fonts deviennent orphelines."""
    family = await _get_family_or_404(family_id, db)
    # Supprimer les membres (les fonts restent intactes)
    await db.execute(
        FontFamilyMember.__table__.delete().where(
            FontFamilyMember.family_id == family.id
        )
    )
    family_id_str = str(family.id)
    await db.delete(family)
    await db.commit()
    await ws_manager.broadcast_to_clients(
        {"type": "family.deleted", "data": {"id": family_id_str}}
    )


# ---------- Gestion des fonts dans une famille ----------


@router.post("/{family_id}/fonts", response_model=FontFamilyDetailResponse)
async def add_fonts_to_family(
    family_id: uuid.UUID,
    body: AddFontsToFamily,
    db: AsyncSession = Depends(get_db),
    principal: Principal | None = Depends(require_auth),
) -> FontFamilyDetailResponse:
    """Ajoute une ou plusieurs fonts à cette famille."""
    family = await _get_family_or_404(family_id, db)

    for font_id in body.font_ids:
        # Vérifier que la font existe
        font_result = await db.execute(
            select(Font).where(Font.id == font_id, Font.deleted_at.is_(None))
        )
        font = font_result.scalar_one_or_none()
        if font is None:
            raise HTTPException(status_code=404, detail=f"Font {font_id} non trouvée.")

        # Retirer de la famille précédente si applicable
        existing = await db.execute(
            select(FontFamilyMember).where(FontFamilyMember.font_id == font_id)
        )
        old_member = existing.scalar_one_or_none()
        if old_member is not None:
            if old_member.family_id == family.id:
                continue  # Déjà dans cette famille
            old_family = await db.get(FontFamily, old_member.family_id)
            if old_family is not None:
                old_family.style_count = max(0, old_family.style_count - 1)
                old_family.updated_at = datetime.now(timezone.utc)
            await db.delete(old_member)
            await db.flush()

        # Ajouter à la nouvelle famille
        member = FontFamilyMember(
            font_id=font.id,
            family_id=family.id,
            sort_order=compute_sort_order(font.weight_class, font.is_italic),
        )
        db.add(member)
        family.style_count += 1

    family.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(family)

    response = await _build_family_response(family, db)
    await ws_manager.broadcast_to_clients(
        {
            "type": "family.updated",
            "data": response.model_dump(
                mode="json", by_alias=True, exclude={"is_liked"}
            ),
        }
    )

    # Retourner le détail complet
    return await get_family(family_id, db, principal)


@router.delete("/{family_id}/fonts/{font_id}", status_code=204)
async def remove_font_from_family(
    family_id: uuid.UUID,
    font_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    """Retire une font de la famille."""
    family = await _get_family_or_404(family_id, db)

    result = await db.execute(
        select(FontFamilyMember).where(
            FontFamilyMember.font_id == font_id,
            FontFamilyMember.family_id == family_id,
        )
    )
    member = result.scalar_one_or_none()
    if member is None:
        raise HTTPException(
            status_code=404,
            detail="Cette font n'appartient pas à cette famille.",
        )

    await db.delete(member)
    family.style_count = max(0, family.style_count - 1)
    family.updated_at = datetime.now(timezone.utc)
    await db.commit()

    response = await _build_family_response(family, db)
    await ws_manager.broadcast_to_clients(
        {
            "type": "family.updated",
            "data": response.model_dump(
                mode="json", by_alias=True, exclude={"is_liked"}
            ),
        }
    )
