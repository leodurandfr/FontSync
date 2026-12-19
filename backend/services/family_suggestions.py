"""Suggestions de regroupement de familles (« Manage › Familles »).

Le regroupement automatique range une police par nom de famille lu dans le
fichier. De vieilles polices sans nameID 16 encodent la graisse dans le nom de
famille (« Helvetica Bold », « Helvetica Light ») et donnent ainsi plusieurs
familles pour une seule.

On calcule pour chaque famille une **base** (nom sans ces mots de graisse ou de
pente) et on propose de fusionner les familles qui partagent la même base et la
même fonderie. Les mots de chasse ou de dessin (« Condensed », « Mono », « Text »…)
ne sont jamais retirés : « Roboto » et « Roboto Condensed » restent deux
familles (ARCHITECTURE.md §4.2, règle 4).

Une famille au nom raccourci n'est proposée que si elle compte au plus deux
styles : au-delà, la fonderie a découpé exprès (« Trois Mille Bold » porte 21
tailles optiques).

Une famille au nom raccourci dont tous les styles (graisse, italique) existent
déjà dans la famille de base n'est pas proposée : c'est un doublon, pas un
style égaré.

Les familles qui contiennent une police **variable** ne sont jamais proposées :
les fonderies livrent souvent la variable comme une famille à part, voulue
comme telle (« GT Maru » / « GT Maru VF »). Les fusionner reste possible à la
main.

Rien n'est appliqué ici : l'admin valide chaque suggestion d'un clic, ou
l'écarte (`family_suggestion_dismissals`).
"""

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
    }
)

# Au-delà, une famille dont le nom porte une graisse n'est pas proposée.
MAX_STYLES_FOR_SHORTENED = 2

# Préfixes de graisse : retirés seulement devant un mot de graisse déjà retiré
# (« Extra Light »). Seuls, ce sont des noms de famille : « GT Ultra »,
# « GT Flaire Extra ».
STYLE_MODIFIERS = frozenset({"extra", "ultra", "semi", "demi"})


def strip_style_words(name: str) -> tuple[str, bool]:
    """Retire les mots de graisse/pente en fin de nom (« Helvetica Bold »).

    Le premier mot n'est jamais retiré : « Black » seul reste « Black ».
    """
    words = name.split()
    end = len(words)
    while end > 1:
        word = words[end - 1].casefold().replace("-", "")
        if word in STYLE_WORDS or (word in STYLE_MODIFIERS and end < len(words)):
            end -= 1
        else:
            break
    return " ".join(words[:end]), end < len(words)


def family_base(name: str) -> tuple[str, bool]:
    """Base de regroupement d'un nom de famille, et si le nom a été raccourci."""
    return strip_style_words(name.strip())


# Mots qui ne disent rien du style : « Acme Bold » / Regular est le Bold d'Acme.
NEUTRAL_STYLE_WORDS = frozenset({"regular", "normal", "roman", "plain", "standard"})


def style_signature(family_name: str, style_name: str | None) -> frozenset[str]:
    """Mots du style complet d'une police : ceux retirés du nom de famille plus
    ceux de son nom de style, sans les mots neutres ni les symboles. « Acme Bold » / Regular et
    « Acme » / Bold donnent tous deux {bold} ; « Cursive Bold » reste distinct
    de « Bold »."""
    base, stripped = family_base(family_name)
    suffix = family_name.strip()[len(base) :] if stripped else ""
    words = f"{suffix} {style_name or ''}".casefold().split()
    # Un symbole seul (☝︎TT Interphases : nom de style « ☝︎ ») ne dit rien.
    return frozenset(
        w for w in words if w not in NEUTRAL_STYLE_WORDS and any(c.isalnum() for c in w)
    )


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
    group: list[tuple[SuggestedFamily, str, bool]],
) -> list[list[tuple[SuggestedFamily, str, bool]]]:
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
    """Suggestions de fusion, hors suggestions écartées, familles variables et
    familles composées à la main.
    Ordre stable : par nom."""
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
    # (graisse, italique, mots du style) de chaque famille : repérer un
    # doublon déguisé. Le nom du style compte : « Cursive Bold » n'est pas un
    # doublon de « Bold » (LTC Goudy Oldstyle).
    styles: dict[uuid.UUID, set[tuple[int, bool, frozenset[str]]]] = {}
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
        styles.setdefault(entry.id, set()).add(
            (
                font.weight_class or 400,
                font.is_italic,
                style_signature(
                    family.name, font.style_name_override or font.subfamily_name
                ),
            )
        )
        entry.is_variable = entry.is_variable or font.is_variable
        rank = (abs((font.weight_class or 400) - 400), 1 if font.is_italic else 0)
        if entry.id not in preview_rank or rank < preview_rank[entry.id]:
            preview_rank[entry.id] = rank
            entry.preview_font_id = font.id

    groups: dict[str, list[tuple[SuggestedFamily, str, bool]]] = {}
    for entry in families.values():
        # Une famille composée à la main (fusion, style sorti, renommage) est
        # un choix de l'admin : la suggestion ne le défait pas.
        if entry.is_variable or not entry.is_auto_grouped:
            continue
        base, stripped = family_base(entry.name)
        # Une graisse dans le nom n'est un accident que pour une petite famille
        # (« Helvetica Light » : Light et Light Italic). Une famille déjà
        # fournie est découpée exprès par la fonderie : « Trois Mille Bold »
        # porte 21 tailles optiques, « Awesome Serif Italic » 15 styles.
        if stripped and entry.style_count > MAX_STYLES_FOR_SHORTENED:
            continue
        groups.setdefault(slugify(base), []).append((entry, base, stripped))

    dismissed = set(
        (await db.execute(select(FamilySuggestionDismissal.key))).scalars().all()
    )

    suggestions: list[Suggestion] = []
    for base_slug, group in groups.items():
        for part in _partition_by_manufacturer(group):
            # Une famille au nom raccourci dont tous les styles existent déjà
            # dans la famille de base n'apporte rien : ce sont des doublons
            # (fichiers sans nom de famille, ☝︎TT Interphases Pro Bold), pas des
            # styles égarés. La page Doublons s'en occupe, pas la fusion.
            base_entry = next(
                (e for e, _, _ in part if slugify(e.name) == base_slug), None
            )
            if base_entry is not None:
                part = [
                    item
                    for item in part
                    if not item[2] or not styles[item[0].id] <= styles[base_entry.id]
                ]
            # Au moins deux familles, et au moins une dont le nom a été raccourci
            # (sinon : homonymes de slug, impossible par construction).
            if len(part) < 2 or not any(stripped for _, _, stripped in part):
                continue
            members = sorted((item[0] for item in part), key=lambda f: f.name)
            key = suggestion_key([f.slug for f in members])
            if key in dismissed:
                continue
            # Cible : la famille qui porte déjà la base, sinon la plus fournie.
            base_family = next((f for f in members if f.slug == base_slug), None)
            target = base_family or max(members, key=lambda f: f.style_count)
            target_name = base_family.name if base_family else part[0][1]
            suggestions.append(
                Suggestion(
                    key=key,
                    reason="style",
                    target_name=target_name,
                    target_family_id=target.id,
                    families=members,
                )
            )

    suggestions.sort(key=lambda s: s.target_name.casefold())
    return suggestions
