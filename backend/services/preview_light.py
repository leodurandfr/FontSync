"""Aperçus légers : une version allégée de chaque police pour la liste.

La liste de la bibliothèque n'affiche qu'un nom de famille ou une phrase
d'aperçu. Lui envoyer le fichier complet (souvent 200 Ko à plusieurs Mo, avec
hinting, alphabets asiatiques, etc.) rend le défilement lent : le navigateur
attend chaque fichier avant de dessiner la carte.

On fabrique donc, une seule fois par fichier, un sous-ensemble WOFF2 limité aux
alphabets latin, grec et cyrillique (plus la ponctuation et les symboles
courants), sans hinting. Il pèse en général 10 à 40 fois moins lourd. La page
de détail continue d'utiliser le fichier complet.

Le calcul coûte quelques centaines de millisecondes par police : il ne se fait
jamais pendant une requête. Une requête qui ne trouve pas encore la version
légère reçoit le fichier complet (comme avant) et programme sa fabrication en
arrière-plan ; une boucle de démarrage prépare aussi toute la bibliothèque, une
police à la fois pour ménager le processeur du NAS.

Le cache vit à côté de la base (`/data/preview-cache` par défaut). Il est
entièrement dérivé des fichiers de polices : le supprimer ne fait rien perdre.
"""

from __future__ import annotations

import asyncio
import io
import logging
import os
from collections.abc import Callable
from enum import Enum
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.config import settings
from backend.models.font import Font
from backend.services.storage import StorageBackend

logger = logging.getLogger(__name__)

# À incrémenter quand la recette change : les anciens fichiers sont ignorés et
# le frontend change d'URL (`?v=`), ce qui contourne le cache du navigateur.
PREVIEW_LIGHT_VERSION = 1

# Plages gardées dans la version légère.
_RANGES: tuple[tuple[int, int], ...] = (
    (0x0020, 0x007E),  # ASCII imprimable
    (0x00A0, 0x024F),  # Latin-1, Latin étendu A et B
    (0x0300, 0x036F),  # diacritiques combinants
    (0x0370, 0x03FF),  # grec
    (0x0400, 0x052F),  # cyrillique
    (0x1E00, 0x1EFF),  # Latin étendu additionnel (vietnamien…)
    (0x2000, 0x206F),  # ponctuation générale
    (0x20A0, 0x20C0),  # symboles monétaires
    (0x2100, 0x214F),  # symboles de type lettre (™, №…)
    (0x2190, 0x21FF),  # flèches
    (0x2200, 0x22FF),  # opérateurs mathématiques
    (0xFB00, 0xFB06),  # ligatures latines (fi, fl…)
)
LIGHT_UNICODES: frozenset[int] = frozenset(
    cp for start, end in _RANGES for cp in range(start, end + 1)
)

# En dessous de ce nombre de caractères couverts, la police n'est pas faite pour
# ces alphabets (CJK, symboles, pictogrammes) : on garde le fichier complet.
MIN_COVERED_CODEPOINTS = 20

# Au-delà, on ne tente pas : le sous-ensemble coûterait trop de mémoire au NAS.
MAX_SOURCE_BYTES = 40 * 1024 * 1024

# Pause entre deux polices dans la boucle de préparation.
WARMUP_PAUSE_SECONDS = 0.05
WARMUP_START_DELAY_SECONDS = 20
WARMUP_INTERVAL_SECONDS = 6 * 3600


class LightState(Enum):
    MISSING = "missing"  # pas encore fabriquée
    FULL = "full"  # pas de version légère possible : servir le fichier complet


def preview_cache_dir() -> Path:
    """Dossier du cache : réglage explicite, sinon à côté de la base SQLite."""
    if settings.preview_cache_path:
        return Path(settings.preview_cache_path)
    # Import local : `backup` importe beaucoup de choses, inutile au chargement.
    from backend.services.backup import sqlite_database_path

    db_path = sqlite_database_path()
    if db_path is not None and str(db_path) not in ("", ":memory:"):
        return db_path.parent / "preview-cache"
    return Path("/data/preview-cache")


def _paths(file_hash: str) -> tuple[Path, Path]:
    base = preview_cache_dir() / file_hash[:2]
    stem = f"{file_hash}.v{PREVIEW_LIGHT_VERSION}"
    return base / f"{stem}.woff2", base / f"{stem}.full"


def lookup(file_hash: str) -> bytes | LightState:
    """Version légère si elle existe, sinon l'état (absente ou impossible)."""
    light, full_marker = _paths(file_hash)
    try:
        return light.read_bytes()
    except FileNotFoundError:
        pass
    except OSError:
        logger.warning("Aperçu léger illisible : %s", light)
        return LightState.MISSING
    if full_marker.exists():
        return LightState.FULL
    return LightState.MISSING


def build_light_preview(data: bytes) -> bytes | None:
    """Sous-ensemble WOFF2 de `data`, ou None si la police ne s'y prête pas.

    Ne lève jamais : une police malformée donne simplement None (on servira le
    fichier complet, comme avant).
    """
    if len(data) > MAX_SOURCE_BYTES:
        return None
    try:
        font = TTFont(io.BytesIO(data), lazy=False)
        cmap = font.getBestCmap() or {}
        covered = LIGHT_UNICODES.intersection(cmap)
        if len(covered) < MIN_COVERED_CODEPOINTS:
            return None

        options = subset.Options()
        options.layout_features = ["*"]  # ligatures, chiffres elzéviriens…
        options.hinting = False
        options.notdef_outline = True
        options.ignore_missing_unicodes = True
        options.ignore_missing_glyphs = True
        # Certaines polices ont des bits OS/2 hors norme qui font échouer leur
        # recalcul ; ils ne servent à rien pour un aperçu.
        options.prune_unicode_ranges = False
        options.flavor = "woff2"

        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=covered)
        subsetter.subset(font)
        out = io.BytesIO()
        font.flavor = "woff2"
        font.save(out)
        result = out.getvalue()
    except Exception:  # noqa: BLE001 — police malformée : on garde le fichier complet
        logger.debug("Aperçu léger impossible", exc_info=True)
        return None
    # Rien à gagner : autant servir l'original.
    if len(result) >= len(data):
        return None
    return result


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# Une seule fabrication à la fois (processeur du NAS), dédoublonnée par fichier.
_semaphore: asyncio.Semaphore | None = None
_in_flight: dict[str, asyncio.Task[None]] = {}


def _get_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(1)
    return _semaphore


async def ensure(file_hash: str, file_format: str, storage: StorageBackend) -> None:
    """Fabrique la version légère d'un fichier si elle n'existe pas encore."""
    if lookup(file_hash) is not LightState.MISSING:
        return
    async with _get_semaphore():
        if lookup(file_hash) is not LightState.MISSING:
            return
        try:
            data = await storage.retrieve(file_hash, file_format)
        except FileNotFoundError:
            return  # corbeille vidée : plus rien à alléger
        light = await asyncio.to_thread(build_light_preview, data)
        light_path, full_marker = _paths(file_hash)
        try:
            if light is None:
                await asyncio.to_thread(_write_atomic, full_marker, b"")
            else:
                await asyncio.to_thread(_write_atomic, light_path, light)
        except OSError:
            logger.warning("Écriture du cache d'aperçus impossible (%s)", light_path)


def schedule(file_hash: str, file_format: str, storage: StorageBackend) -> None:
    """Programme `ensure` en arrière-plan, sans attendre (une fois par fichier)."""
    if file_hash in _in_flight:
        return

    async def _run() -> None:
        try:
            await ensure(file_hash, file_format, storage)
        except Exception:  # noqa: BLE001 — ne jamais casser une tâche de fond
            logger.exception("Fabrication de l'aperçu léger échouée")
        finally:
            _in_flight.pop(file_hash, None)

    _in_flight[file_hash] = asyncio.create_task(_run())


async def warm_all(
    session_factory: async_sessionmaker[AsyncSession],
    storage: StorageBackend,
) -> int:
    """Prépare la version légère de toutes les polices actives.

    Les graisses proches du Regular passent d'abord : ce sont celles que la
    liste affiche. Retourne le nombre de polices traitées.
    """
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(Font.file_hash, Font.file_format)
                .where(Font.deleted_at.is_(None))
                .order_by(
                    func.abs(func.coalesce(Font.weight_class, 400) - 400),
                    Font.is_italic,
                )
            )
        ).all()
    done = 0
    for file_hash, file_format in rows:
        if lookup(file_hash) is not LightState.MISSING:
            continue
        await ensure(file_hash, file_format, storage)
        done += 1
        await asyncio.sleep(WARMUP_PAUSE_SECONDS)
    return done


async def run_preview_warmup_loop(
    session_factory: async_sessionmaker[AsyncSession],
    storage_factory: Callable[[], StorageBackend],
) -> None:
    """Boucle de fond : prépare les aperçus légers au démarrage puis toutes les 6 h.

    Les polices arrivées entre deux passages sont préparées à leur premier
    affichage (`schedule`). Une erreur ne tue jamais la boucle.
    """
    await asyncio.sleep(WARMUP_START_DELAY_SECONDS)
    while True:
        try:
            count = await warm_all(session_factory, storage_factory())
            if count:
                logger.info("Aperçus légers préparés : %d police(s).", count)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Préparation des aperçus légers échouée (la boucle continue)"
            )
        await asyncio.sleep(WARMUP_INTERVAL_SECONDS)
