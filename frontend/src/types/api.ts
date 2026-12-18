export interface Font {
  id: string;
  fileHash: string;
  originalFilename: string;
  fileSize: number;
  fileFormat: string;
  familyName: string | null;
  subfamilyName: string | null;
  /** Nom de style choisi dans « Manage › Familles » (le fichier garde `subfamilyName`). */
  styleNameOverride?: string | null;
  fullName: string | null;
  postscriptName: string | null;
  version: string | null;
  designer: string | null;
  manufacturer: string | null;
  license: string | null;
  licenseUrl: string | null;
  description: string | null;
  weightClass: number | null;
  widthClass: number | null;
  isItalic: boolean;
  isOblique: boolean;
  panose: string | null;
  classification: string | null;
  unicodeRanges: Record<string, unknown> | null;
  supportedScripts: string[] | null;
  glyphCount: number | null;
  isVariable: boolean;
  variableAxes: unknown[] | null;
  familyId: string | null;
  source: string;
  sourceDeviceId: string | null;
  sourceDeviceName: string | null;
  createdAt: string;
  updatedAt: string;
  /** Pierre tombale — nul pour une police de la bibliothèque. */
  deletedAt?: string | null;
  /**
   * Le verrou de propagation : `false` tant qu'une suppression détectée
   * au-delà du seuil de quarantaine attend un arbitrage (`/trash/confirm`).
   */
  deletionConfirmed: boolean;
  /**
   * Fichier retiré du stockage lors d'un vidage de corbeille. L'empreinte, elle,
   * est conservée : c'est ce qui empêche la police de revenir au push suivant.
   * Une police purgée n'est plus restaurable — il faut la ré-importer, et elle
   * ne figure plus dans la corbeille.
   */
  purgedAt?: string | null;
  /** Nombre d'appareils vivants détenteurs — affichage dérivé uniquement. */
  installedOn: number;
}

export interface FontListResponse {
  items: Font[];
  total: number;
  page: number;
  perPage: number;
  pages: number;
  /** Dénominateur M de « installée sur N de tes M machines ». */
  deviceCount: number;
}

export interface TrashListResponse extends FontListResponse {
  pendingConfirmation: number;
}

/** Bilan d'un vidage de corbeille. */
export interface PurgeResult {
  /** Fichiers retirés du stockage. */
  purged: number;
  /**
   * Suppressions épargnées faute de confirmation — elles restent en corbeille.
   * Le dire est ce qui distingue « épargnées » de « oubliées ».
   */
  retained: number;
}

/**
 * Une face portée par plusieurs fichiers.
 *
 * Le doublon qui gêne n'est pas le fichier identique — celui-là, la
 * déduplication par empreinte l'attrape déjà à l'import — mais la même face
 * sous plusieurs noms, qui a donc autant d'empreintes différentes.
 */
export interface DuplicateFaceGroup {
  family: string;
  subfamily: string;
  /** Identité normalisée ; c'est elle que `resolve` attend. */
  key: string;
  keeper: Font;
  redundant: Font[];
  /** Gardés sans être *le* gardé (plusieurs fichiers multi-styles). */
  alsoKept: Font[];
  /** En trop mais gardés : seule copie de la face sur ces appareils (M-36). */
  protected: ProtectedDuplicate[];
  bytesFreed: number;
}

export interface ProtectedDuplicate {
  font: Font;
  /** Appareils qui perdraient la face (propagent sans installer d'office). */
  devices: string[];
}

export interface DuplicateFacesResponse {
  items: DuplicateFaceGroup[];
  totalGroups: number;
  totalRedundant: number;
  /** Fichiers en trop gardés (seule copie sur un appareil), toutes faces. */
  totalProtected: number;
  protectedDevices: string[];
  bytesFreed: number;
  scanned: number;
  page: number;
  perPage: number;
  pages: number;
}

export interface ResolveDuplicatesResponse {
  groups: number;
  trashed: number;
  bytesFreed: number;
  dryRun: boolean;
  protected: number;
}

export interface FontUploadResponse {
  imported: Font[];
  duplicates: Font[];
  errors: { filename: string; detail: string }[];
}

export interface FontFilters {
  search?: string;
  classification?: string;
  format?: string;
  scripts?: string[];
  isVariable?: boolean;
  weightMin?: number;
  weightMax?: number;
  familyId?: string;
  orphan?: boolean;
  sort?:
    | "name"
    | "family_name"
    | "created_at"
    | "updated_at"
    | "file_size"
    | "weight_class"
    | "glyph_count";
  order?: "asc" | "desc";
  page?: number;
  perPage?: number;
}

export interface Device {
  id: string;
  name: string;
  hostname: string;
  os: string;
  osVersion: string | null;
  agentVersion: string | null;
  lastSeenAt: string | null;
  fontDirectories: string[] | null;
  autoPull: boolean;
  autoPush: boolean;
  /**
   * Cet appareil participe-t-il à la propagation des suppressions ? Réglage
   * distinct d'autoPull/autoPush à dessein : ces deux-là ne promettent
   * qu'envoyer et installer, les activer ne doit pas devenir destructeur.
   */
  propagateDeletions: boolean;
  /**
   * Capacités annoncées par l'agent à son dernier register (B-32) ; null pour
   * un agent qui n'en annonce pas. Informatif : rien n'en dépend encore.
   */
  capabilities?: string[] | null;
  createdAt: string;
  /** Présence « en ligne » (connexion SSE `listen` active), calculée serveur. */
  isOnline?: boolean;
  /**
   * L'agent n'est pas passé depuis le seuil serveur (30 min par défaut), ou
   * jamais. Un appareil connecté peut l'être : `listen` survit à un job `sync`
   * qui ne démarre plus.
   */
  syncOverdue?: boolean;
}

export interface SystemInfo {
  /** Version de l'image en cours d'exécution ; `dev` hors image publiée. */
  version: string;
  /**
   * Le serveur sait-il se mettre à jour lui-même (Watchtower configuré) ? Si
   * non, on masque le bouton plutôt que de proposer une action qui échouerait.
   */
  updateAvailable: boolean;
}

/** État des sauvegardes automatiques (`GET /api/system/backups`). */
export interface BackupHealth {
  /** Instantanés de base actifs (`BACKUP_DIR` défini côté serveur). */
  enabled: boolean;
  lastSnapshotAt: string | null;
  lastSnapshotBytes: number | null;
  /** Dernière erreur d'une boucle de sauvegarde, effacée par la réussite suivante. */
  lastErrorAt: string | null;
  lastError: string | null;
  /** Dernière passe du miroir des polices depuis le démarrage du serveur. */
  lastMirrorAt: string | null;
  mirrorCopied: number | null;
  mirrorRepaired: number | null;
  mirrorFailed: number | null;
  /** Activé, et aucun instantané ou le plus récent a plus de 36 h. */
  stale: boolean;
}

export interface Stats {
  totalFonts: number;
  byClassification: { classification: string | null; count: number }[];
  byFormat: { format: string; count: number }[];
  byScript: { script: string; count: number }[];
}

// Font Families

export interface FontPreviewRef {
  id: string;
  fullName: string | null;
  fileFormat: string;
}

export interface FontFamily {
  id: string;
  name: string;
  slug: string;
  classification: string | null;
  description: string | null;
  designer: string | null;
  manufacturer: string | null;
  styleCount: number;
  isAutoGrouped: boolean;
  previewFont: FontPreviewRef | null;
  /** Noms des styles actifs, dans l'ordre d'affichage (vue Liste). */
  styleNames?: string[];
  /** Dans les « Polices aimées » du compte connecté (propre à chacun). */
  isLiked: boolean;
  createdAt: string;
  updatedAt: string;
}

export interface FamilyMember {
  fontId: string;
  sortOrder: number;
  originalFilename: string;
  fullName: string | null;
  subfamilyName: string | null;
  /** Nom de style choisi dans « Manage › Familles » (le fichier garde `subfamilyName`). */
  styleNameOverride?: string | null;
  postscriptName: string | null;
  fileFormat: string;
  fileSize: number;
  weightClass: number | null;
  isItalic: boolean;
  isVariable: boolean;
}

// ---------- Regroupement manuel (« Manage › Familles ») ----------

export interface SuggestedFamily {
  id: string;
  name: string;
  slug: string;
  manufacturer: string | null;
  styleCount: number;
  isAutoGrouped: boolean;
  isVariable: boolean;
  previewFontId: string | null;
}

export interface FamilySuggestion {
  key: string;
  /** « style » : la graisse ou la pente est écrite dans le nom de famille. */
  reason: "style";
  targetName: string;
  targetFamilyId: string;
  families: SuggestedFamily[];
}

export interface MergeResult {
  survivingFamilyId: string;
  fontsMoved: number;
  familiesDeleted: number;
}

export interface FontFamilyDetail extends FontFamily {
  members: FamilyMember[];
}

/** Nombre de familles, au total et par classification (barre latérale). */
export interface FontFamilyCounts {
  total: number;
  byClassification: Record<string, number>;
  /** Familles dans les « Polices aimées » du compte connecté. */
  liked: number;
}

export interface FontFamilyListResponse {
  items: FontFamily[];
  total: number;
  page: number;
  perPage: number;
  pages: number;
}

export interface FamilyFilters {
  search?: string;
  classification?: string;
  /** Restreint aux « Polices aimées » du compte connecté. */
  liked?: boolean;
  sort?: "name" | "style_count" | "created_at";
  order?: "asc" | "desc";
  page?: number;
  perPage?: number;
}

export type WsEventType =
  | "font.added"
  | "font.deleted"
  | "fonts.deleted"
  | "font.updated"
  | "device.connected"
  | "device.disconnected"
  | "sync.progress"
  | "sync.completed"
  | "family.created"
  | "family.updated"
  | "family.deleted"
  | "family.merged"
  | "families.regrouped"
  | "families.changed";

export interface WsMessage {
  type: WsEventType;
  data: Record<string, unknown>;
}

// ---------- Comptes (cf. backend/schemas/auth.py) ----------

export type Role = "admin" | "member";

export interface User {
  id: string;
  email: string;
  role: Role;
  createdAt: string;
  disabledAt: string | null;
  deviceCount: number;
  sessionCount: number;
}

/** Identité de la requête. */
export interface Me {
  kind: "web" | "device";
  role: Role;
  user: User | null;
  deviceId: string | null;
}

export interface AuthStatus {
  setupRequired: boolean;
  me: Me | null;
}

export interface AuthSession {
  id: string;
  kind: "web" | "device";
  label: string | null;
  deviceId: string | null;
  userId: string;
  userEmail: string;
  createdAt: string;
  lastUsedAt: string | null;
  expiresAt: string | null;
  current: boolean;
}

export interface Invitation {
  id: string;
  /** Seulement pour une ancienne invitation ; sinon l'invité saisit le sien. */
  email: string | null;
  role: Role;
  createdAt: string;
  expiresAt: string;
  usedAt: string | null;
}

/** Police que j'ai supprimée d'un de mes Mac (cf. `/api/me/removals`). */
export interface FontRemoval {
  fontId: string;
  familyName: string | null;
  fullName: string | null;
  originalFilename: string;
  removedAt: string;
  confirmed: boolean;
  sourceDeviceName: string | null;
}

export interface InvitationCreated {
  invitation: Invitation;
  token: string;
}
