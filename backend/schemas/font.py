import uuid
from datetime import datetime
from enum import Enum

from backend.schemas.base import CamelModel


class FontSortField(str, Enum):
    """Champs de tri disponibles pour la liste des fonts (specs §5.1)."""

    name = "name"
    family_name = "family_name"
    created_at = "created_at"
    updated_at = "updated_at"
    file_size = "file_size"
    weight_class = "weight_class"
    glyph_count = "glyph_count"


class SortOrder(str, Enum):
    asc = "asc"
    desc = "desc"


class FontResponse(CamelModel):
    """Schéma de réponse pour une font."""

    id: uuid.UUID
    file_hash: str
    original_filename: str
    file_size: int
    file_format: str

    # Métadonnées name table
    family_name: str | None = None
    subfamily_name: str | None = None
    # Nom de style choisi dans « Manage › Familles » ; le fichier garde
    # `subfamily_name`. L'affichage préfère celui-ci quand il existe.
    style_name_override: str | None = None
    full_name: str | None = None
    postscript_name: str | None = None
    version: str | None = None
    designer: str | None = None
    manufacturer: str | None = None
    license: str | None = None
    license_url: str | None = None
    description: str | None = None

    # OS/2
    weight_class: int | None = None
    width_class: int | None = None
    is_italic: bool = False
    is_oblique: bool = False
    panose: str | None = None

    # Classification
    classification: str | None = None

    # Unicode / scripts
    unicode_ranges: dict | None = None
    supported_scripts: list | None = None

    # Glyphes
    glyph_count: int | None = None

    # Variable fonts
    is_variable: bool = False
    variable_axes: list | None = None

    # Famille (renseignée sur le détail uniquement)
    family_id: uuid.UUID | None = None

    # Source
    source: str
    source_device_id: uuid.UUID | None = None
    source_device_name: str | None = None

    # Timestamps
    created_at: datetime
    updated_at: datetime

    # Pierre tombale — nuls pour une police de la bibliothèque.
    deleted_at: datetime | None = None
    deletion_confirmed: bool = False
    """Le verrou de propagation : `False` tant qu'une suppression détectée
    au-delà du seuil de quarantaine attend un arbitrage (cf. `/trash/confirm`)."""
    purged_at: datetime | None = None
    """Fichier retiré du stockage. La police n'est plus restaurable telle
    quelle ; seule son empreinte subsiste, pour que la suppression tienne."""

    installed_on: int = 0
    """Nombre d'appareils vivants qui détiennent cette police (`device_fonts`),
    tous détenteurs confondus — affichage dérivé, jamais lu pour décider de
    quoi que ce soit (cf. `services/harvest.py` pour le seul détenteur qui
    compte, l'ingestible)."""

    model_config = {
        "from_attributes": True,
        "alias_generator": CamelModel.model_config["alias_generator"],
        "populate_by_name": True,
    }


class FontDeviceStatus(CamelModel):
    """Statut d'installation d'une font sur un appareil."""

    device_id: uuid.UUID
    device_name: str
    hostname: str
    is_online: bool = False
    installed: bool
    local_path: str | None = None
    installed_at: datetime | None = None
    active: bool = True
    """État désiré sur cet appareil (`device_fonts.active`). Sans association
    (`installed=False`), reste à sa valeur par défaut — rien à activer."""
    capabilities: list[str] | None = None
    """Capacités de l'agent de cet appareil (B-32) : sans `deactivate`,
    l'interface grise la désactivation, que l'API refuserait (409)."""


class FontListResponse(CamelModel):
    """Réponse paginée pour la liste des fonts."""

    items: list[FontResponse]
    total: int
    page: int
    per_page: int
    pages: int
    device_count: int = 0
    """Nombre total d'appareils vivants — le dénominateur M de « installée sur
    N de tes M machines »."""


class TrashListResponse(FontListResponse):
    """Corbeille : polices supprimées, plus le décompte des cas à trancher."""

    pending_confirmation: int = 0
    """Polices mises en quarantaine **au-delà du seuil** de propagation. Elles
    attendent un arbitrage : confirmer (les autres machines les désinstallent)
    ou restaurer. Tant que le compte n'est pas nul, aucune d'elles n'est
    propagée."""


class ProtectedDuplicate(CamelModel):
    """Un fichier en trop qui reste : la seule copie de la face sur un appareil."""

    font: FontResponse
    devices: list[str]
    """Noms des appareils qui perdraient la face."""


class DuplicateFaceGroup(CamelModel):
    """Une face portée par plusieurs fichiers."""

    family: str
    subfamily: str
    key: str
    """Identité normalisée, `famille\\x1fstyle\\x1fitalique\\x1fgraisse\\x1fchasse`.
    C'est cette chaîne que la résolution attend : le tuple brut ne survivrait
    pas à un aller-retour JSON sans ambiguïté de séparateur."""

    keeper: FontResponse
    """Le fichier gardé : le plus complet du groupe, installable d'abord."""

    redundant: list[FontResponse]
    """Les fichiers en trop, proposés à la corbeille."""

    also_kept: list[FontResponse] = []
    """Gardés sans être *le* gardé — plusieurs fichiers couvrant chacun
    plusieurs styles, qu'on ne saurait départager sans perdre de la matière."""

    protected: list[ProtectedDuplicate] = []
    """Redondants gardés : la seule copie de la face sur ces appareils, qui
    propagent les suppressions sans installer automatiquement (M-36)."""

    bytes_freed: int
    """Ce que le retrait des redondants libérerait, une fois la corbeille vidée."""


class DuplicateFacesResponse(CamelModel):
    """Recensement des doublons de face."""

    items: list[DuplicateFaceGroup]
    total_groups: int
    """Faces en plusieurs exemplaires (toutes pages confondues)."""

    total_redundant: int
    """Fichiers en trop. C'est le nombre qui compte : le geste de résolution
    porte sur lui, pas sur le nombre de groupes."""

    total_protected: int = 0
    """Fichiers en trop gardés : seule copie d'une face sur un appareil. Les
    faces dont il ne reste que ceux-là ne figurent ni dans `items` ni dans
    `total_groups` (aucun geste possible)."""

    protected_devices: list[str] = []
    """Appareils concernés par ces fichiers gardés, pour le dire avant le clic."""

    bytes_freed: int
    scanned: int
    """Polices actives passées au crible."""

    page: int
    per_page: int
    pages: int


class ResolveDuplicatesRequest(CamelModel):
    """Demande de résolution. Sans `keys`, toutes les faces recensées y passent."""

    keys: list[str] | None = None
    dry_run: bool = False
    """Compter sans rien envoyer à la corbeille — de quoi confirmer un chiffre
    avant de le déclencher."""


class ResolveDuplicatesResponse(CamelModel):
    """Bilan d'une résolution de doublons."""

    groups: int
    trashed: int
    bytes_freed: int
    dry_run: bool
    protected: int = 0
    """Fichiers en trop gardés, chacun seule copie de sa face sur au moins un
    appareil qui propage sans installer automatiquement (M-36)."""


class PurgeResponse(CamelModel):
    """Bilan d'un vidage de corbeille."""

    purged: int
    """Fichiers retirés du stockage. Les empreintes, elles, sont conservées :
    sans ça la police reviendrait au premier push d'une machine qui l'a encore."""

    retained: int = 0
    """Suppressions laissées intactes faute de confirmation. Elles restent dans
    la corbeille après le vidage — le dire est ce qui distingue « épargnées »
    de « oubliées »."""


class ConfirmDeletionsResponse(CamelModel):
    """Bilan d'une confirmation de quarantaines en attente."""

    confirmed: int
    """Polices dont la suppression se propage désormais aux appareils."""


class FontUpdate(CamelModel):
    """Schéma pour la modification des métadonnées d'une font."""

    family_name: str | None = None
    subfamily_name: str | None = None
    full_name: str | None = None
    description: str | None = None
    classification: str | None = None
    designer: str | None = None
    manufacturer: str | None = None


class FontUploadResponse(CamelModel):
    """Réponse pour un upload de fonts (un ou plusieurs fichiers)."""

    imported: list[FontResponse]
    duplicates: list[FontResponse]
    errors: list[dict]


class ClassificationStat(CamelModel):
    classification: str | None
    count: int


class FormatStat(CamelModel):
    format: str
    count: int


class ScriptStat(CamelModel):
    script: str
    count: int


class StatsResponse(CamelModel):
    """Statistiques globales de la bibliothèque."""

    total_fonts: int
    by_classification: list[ClassificationStat]
    by_format: list[FormatStat]
    by_script: list[ScriptStat]
