"""Suggestions de regroupement de familles (« Manage › Familles »).

Le regroupement automatique range une police par nom de famille lu dans le
fichier. Deux cas fréquents y échappent et donnent plusieurs familles pour une
seule :

1. **Variable et statiques** — « ABC Diatype Rounded Mono » et « ABC Diatype
   Rounded Mono Variable » : la version variable porte un suffixe de nom.
2. **Graisse dans le nom** — de vieilles polices sans nameID 16 encodent la
   graisse dans le nom de famille : « Helvetica Bold », « Helvetica Light ».

On calcule pour chaque famille une **base** (nom sans ces suffixes) et on
propose de fusionner les familles qui partagent la même base et la même
fonderie. Les mots de chasse ou de dessin (« Condensed », « Mono », « Text »…)
ne sont jamais retirés : « Roboto » et « Roboto Condensed » restent deux
familles (ARCHITECTURE.md §4.2, règle 4).

Rien n'est appliqué ici : l'admin valide chaque suggestion d'un clic, ou
l'écarte (`family_suggestion_dismissals`).
"""

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.font import Font
from backend.models.font_family import (
    FamilySuggestionDismissal,
    FontFamily,
    FontFamilyMember,
)
from backend.services.family_grouper import slugify

# Suffixe « variable » : mot séparé (« Inter Variable », « Inter VF »,
# « Inter Var ») ou collé après une minuscule (« InterVariable »).
_GLUED_VARIABLE = re.compile(r"(?<=[a-z])(?:Variable|VF)\s*$")
_SEPARATED_VARIABLE = re.compile(r"[\s_\-]+(?:variable|var|vf)\s*$", re.IGNORECASE)

# Mots de graisse ou de pente seulement. Jamais de chasse ni de dessin.
STYLE_WORDS = frozenset(
    {
        "thin",
        "hairline",
        "extralight",
        "ultralight",
        "light",
        "book",
        "regular",
        "normal",
        "roman",
        "medium",
        "semibold",
        "demibold",
        "bold",
        "extrabold",
        "ultrabold",
        "heavy",
        "black",
        "extrablack",
        "ultrablack",
        "fat",
        "italic",
        "oblique",
        "extra",
        "ultra",
        "semi",
        "demi",
    }
)


def strip_variable_suffix(name: str) -> tuple[str, bool]:
    """Retire un suffixe « Variable »/« VF »/« Var ». Renvoie (nom, retiré ?)."""
    for pattern in (_SEPARATED_VARIABLE, _GLUED_VARIABLE):
        stripped = pattern.sub("", name).strip()
        if stripped != name.strip() and stripped:
            return stripped, True
    return name.strip(), False


def strip_style_words(name: str) -> tuple[str, bool]:
    """Retire les mots de graisse/pente en fin de nom (« Helvetica Bold »).

    Le premier mot n'est jamais retiré : « Black » seul reste « Black ».
    """
    words = name.split()
    end = len(words)
    while end > 1 and words[end - 1].casefold().replace("-", "") in STYLE_WORDS:
        end -= 1
    return " ".join(words[:end]), end < len(words)


def family_base(name: str) -> tuple[str, str | None]:
    """Base de regroupement d'un nom de famille, et la règle qui l'a produite.

    Règle : ``"variable"``, ``"style"`` ou ``None`` (nom inchangé).
    """
    base, variable = strip_variable_suffix(name)
    base, style = strip_style_words(base)
    if variable:
        return base, "variable"
    if style:
        return base, "style"
    return base, None


def suggestion_key(slugs: list[str]) -> str:
    """Identité stable d'une suggestion : slugs triés, joints par « + »."""
    return "+".join(sorted(slugs))


@dataclass
class SuggestedFamily:
    id: uuid.UUID
    name: str
    slug: str
    manufacturer: str | None
    style_count: int
    is_auto_grouped: bool
    is_variable: bool
    preview_font_id: uuid.UUID | None


@dataclass
class Suggestion:
    key: str
    reason: str
    target_name: str
    target_family_id: uuid.UUID
    families: list[SuggestedFamily] = field(default_factory=list)


def _norm_manufacturer(value: str | None) -> str | None:
    value = (value or "").strip().casefold()
    return value or None


def _partition_by_manufacturer(
    group: list[tuple[SuggestedFamily, str, str | None]],
) -> list[list[tuple[SuggestedFamily, str, str | None]]]:
    """Même fonderie obligatoire. Une famille sans fonderie connue rejoint le
    groupe seulement s'il n'y a qu'une fonderie en jeu (sinon : ambigu)."""
    known: dict[str, list] = {}
    unknown: list = []
    for item in group:
        maker = _norm_manufacturer(item[0].manufacturer)
        if maker is None:
            unknown.append(item)
        else:
            known.setdefault(maker, []).append(item)
    if len(known) <= 1:
        return [next(iter(known.values()), []) + unknown]
    return list(known.values())


async def compute_suggestions(db: AsyncSession) -> list[Suggestion]:
    """Suggestions de fusion, hors suggestions écartées. Ordre stable :
    variable d'abord, puis par nom."""
    rows = (
        await db.execute(
            select(FontFamily, Font)
            .join(FontFamilyMember, FontFamilyMember.family_id == FontFamily.id)
            .join(Font, Font.id == FontFamilyMember.font_id)
            .where(Font.deleted_at.is_(None))
        )
    ).all()

    families: dict[uuid.UUID, SuggestedFamily] = {}
    preview_rank: dict[uuid.UUID, tuple[int, int]] = {}
    for family, font in rows:
        entry = families.get(family.id)
        if entry is None:
            entry = families[family.id] = SuggestedFamily(
                id=family.id,
                name=family.name,
                slug=family.slug,
                manufacturer=family.manufacturer,
                style_count=0,
                is_auto_grouped=family.is_auto_grouped,
                is_variable=False,
                preview_font_id=None,
            )
        entry.style_count += 1
        entry.is_variable = entry.is_variable or font.is_variable
        rank = (abs((font.weight_class or 400) - 400), 1 if font.is_italic else 0)
        if entry.id not in preview_rank or rank < preview_rank[entry.id]:
            preview_rank[entry.id] = rank
            entry.preview_font_id = font.id

    groups: dict[str, list[tuple[SuggestedFamily, str, str | None]]] = {}
    for entry in families.values():
        base, rule = family_base(entry.name)
        groups.setdefault(slugify(base), []).append((entry, base, rule))

    dismissed = set(
        (await db.execute(select(FamilySuggestionDismissal.key))).scalars().all()
    )

    suggestions: list[Suggestion] = []
    for base_slug, group in groups.items():
        for part in _partition_by_manufacturer(group):
            # Au moins deux familles, et au moins une dont le nom a été raccourci
            # (sinon : homonymes de slug, impossible par construction).
            if len(part) < 2 or all(rule is None for _, _, rule in part):
                continue
            members = sorted((item[0] for item in part), key=lambda f: f.name)
            key = suggestion_key([f.slug for f in members])
            if key in dismissed:
                continue
            reason = "variable" if any(r == "variable" for _, _, r in part) else "style"
            # Cible : la famille qui porte déjà la base, sinon la plus fournie.
            base_family = next((f for f in members if f.slug == base_slug), None)
            target = base_family or max(members, key=lambda f: f.style_count)
            target_name = base_family.name if base_family else part[0][1]
            suggestions.append(
                Suggestion(
                    key=key,
                    reason=reason,
                    target_name=target_name,
                    target_family_id=target.id,
                    families=members,
                )
            )

    suggestions.sort(key=lambda s: (s.reason != "variable", s.target_name.casefold()))
    return suggestions
