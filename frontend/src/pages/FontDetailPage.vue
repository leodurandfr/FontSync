<script setup lang="ts">
import { ref, computed, watch, onUnmounted } from "vue";
import { RouterLink, useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import {
  ArrowLeft,
  ArrowLeftRight,
  ChevronDown,
  Download,
  Info,
  Search,
  SlidersHorizontal,
  Trash2,
  Type,
  UnfoldVertical,
  X,
} from "lucide-vue-next";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { TypoInput } from "@/components/ui/typo-input";
import {
  SegmentedControl,
  type SegmentedOption,
} from "@/components/ui/segmented";
import WindowControls from "@/components/layout/WindowControls.vue";
import DeviceInstallPanel from "@/components/fonts/DeviceInstallPanel.vue";
import EditablePreview from "@/components/fonts/EditablePreview.vue";
import LikeButton from "@/components/fonts/LikeButton.vue";
import { apiFetch } from "@/lib/api";
import { downloadFromApi } from "@/lib/download";
import { useLocale } from "@/composables/useLocale";
import { useFontPreview } from "@/composables/useFontPreview";
import { showWindowControls } from "@/composables/useWindowControls";
import { useAuthStore } from "@/stores/auth";
import { useFontsStore } from "@/stores/fonts";
import { useFamiliesStore } from "@/stores/families";
import { useLayoutStore } from "@/stores/layout";
import { usePreviewTextStore } from "@/stores/previewText";
import type { Font, FamilyMember, FontFamilyDetail } from "@/types/api";

/**
 * Fiche d'une FAMILLE, ouverte sur l'un de ses styles (`id`). Le style choisi
 * pilote le grand aperçu, les glyphes et la cascade ; la liste des styles
 * permet d'en changer sans quitter la page (l'adresse suit, sans empiler
 * l'historique). Installation, téléchargement, favori et corbeille portent sur
 * la famille entière.
 */
const props = defineProps<{ id: string }>();

const { t, te } = useI18n();
const { dateLocale } = useLocale();
const auth = useAuthStore();
const fontsStore = useFontsStore();
const familiesStore = useFamiliesStore();
const layoutStore = useLayoutStore();
const previewText = usePreviewTextStore();
const preview = useFontPreview();
const router = useRouter();

// ── Données ──────────────────────────────────────────────────────────────────

const font = ref<Font | null>(null);
const family = ref<FontFamilyDetail | null>(null);
const loading = ref(true);
const error = ref<string | null>(null);
const fontLoaded = ref(false);

let currentFace: FontFace | null = null;
let fetchAbort: AbortController | null = null;
let loadedFamilyId: string | null = null;

// La famille CSS affichée suit `activeFontId`, basculé seulement une fois la
// nouvelle fonte chargée — pas `props.id` qui change dès le clic sur un style.
// Sans ce découplage, l'aperçu pointerait sur une `FontFace` pas encore prête
// (texte invisible le temps du chargement) → un « saut » entre styles.
const activeFontId = ref(props.id);
const fontFamily = computed(() => `detail-${activeFontId.value}`);

const members = computed<FamilyMember[]>(() => family.value?.members ?? []);
// Les polices de la famille (ou la police seule, si elle n'en a pas).
const familyFontIds = computed(() =>
  members.value.length > 0 ? members.value.map((m) => m.fontId) : [props.id],
);
const familyName = computed(
  () =>
    family.value?.name ??
    font.value?.familyName ??
    font.value?.originalFilename ??
    "",
);

async function fetchFont(id: string): Promise<Font | null> {
  fetchAbort?.abort();
  fetchAbort = new AbortController();
  error.value = null;
  try {
    const res = await apiFetch(`/api/fonts/${id}`, {
      signal: fetchAbort.signal,
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return (await res.json()) as Font;
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") return null;
    error.value = e instanceof Error ? e.message : t("common.unknownError");
    return null;
  }
}

async function loadFontFace(id: string): Promise<FontFace | null> {
  try {
    // Le fichier complet (axes variables et tous les glyphes compris), récupéré
    // avec l'authentification de l'app puis chargé depuis le buffer.
    const res = await apiFetch(`/api/fonts/${id}/preview`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const buffer = await res.arrayBuffer();
    // `block` : aucun rendu de secours n'est peint pendant le chargement.
    const face = new FontFace(`detail-${id}`, buffer, { display: "block" });
    await face.load();
    document.fonts.add(face);
    return face;
  } catch {
    return null;
  }
}

// En changeant de style on reste dans la même famille : pas de rechargement
// (la liste des styles ne clignote pas).
async function loadFamily(familyId: string | null) {
  if (familyId === loadedFamilyId) return;
  loadedFamilyId = familyId;
  if (!familyId) {
    family.value = null;
    return;
  }
  try {
    const res = await apiFetch(`/api/font-families/${familyId}`);
    if (!res.ok) return;
    family.value = (await res.json()) as FontFamilyDetail;
  } catch {
    // Non bloquant : la fiche reste utilisable sur le seul style ouvert.
  }
}

// Chargement d'un style. Rejoué à chaque changement d'`id` (la route réutilise
// l'instance du composant). Données et `FontFace` en parallèle, puis bascule
// d'un coup : l'ancien aperçu reste affiché jusque-là, sans clignotement.
async function load() {
  const id = props.id;
  if (!font.value) loading.value = true;

  const [nextFont, nextFace] = await Promise.all([
    fetchFont(id),
    loadFontFace(id),
  ]);

  // Navigation déjà repartie ailleurs entre-temps : on jette ce résultat.
  if (id !== props.id) {
    if (nextFace) document.fonts.delete(nextFace);
    return;
  }

  if (nextFont) {
    if (currentFace && currentFace !== nextFace) {
      document.fonts.delete(currentFace);
    }
    currentFace = nextFace;
    font.value = nextFont;
    activeFontId.value = id;
    fontLoaded.value = true;
    resetAxes(nextFont);
    await loadFamily(nextFont.familyId);
  }
  loading.value = false;
}

watch(() => props.id, load, { immediate: true });

// Aperçus de la liste des styles : les versions allégées déjà en cache depuis
// la bibliothèque (même registre que l'accueil), chargées en priorité.
watch(
  members,
  (list) => {
    for (const m of list) preview.preload(m.fontId);
  },
  { immediate: true },
);

onUnmounted(() => {
  fetchAbort?.abort();
  for (const m of members.value) preview.release(m.fontId);
  if (currentFace) {
    document.fonts.delete(currentFace);
    currentFace = null;
  }
});

// ── En-tête ──────────────────────────────────────────────────────────────────

function classificationLabel(c: string): string {
  const key = `fontDetail.classification.${c}`;
  return te(key) ? t(key) : c;
}

function sourceLabel(s: string): string {
  const key = `fontDetail.sources.${s}`;
  return te(key) ? t(key) : s;
}

const staticCount = computed(
  () => members.value.filter((m) => !m.isVariable).length,
);
const variableCount = computed(
  () => members.value.filter((m) => m.isVariable).length,
);
const formats = computed(() => {
  const list = members.value.length
    ? members.value.map((m) => m.fileFormat)
    : font.value
      ? [font.value.fileFormat]
      : [];
  return [...new Set(list.map((f) => f.toUpperCase()))];
});
const byline = computed(() =>
  [
    font.value?.manufacturer ?? family.value?.manufacturer,
    font.value?.designer ?? family.value?.designer,
  ]
    .filter((v): v is string => !!v)
    .join(" · "),
);

async function toggleLike() {
  const fam = family.value;
  if (!fam) return;
  const next = !fam.isLiked;
  fam.isLiked = next; // optimiste
  const ok = await familiesStore.setLiked(fam.id, next);
  if (!ok) fam.isLiked = !next;
}

async function handleDownload() {
  if (!font.value) return;
  try {
    if (family.value) {
      // Toutes les graisses de la famille, zippées côté serveur.
      await downloadFromApi(
        `/api/font-families/${family.value.id}/archive`,
        `${family.value.name}.zip`,
      );
    } else {
      await downloadFromApi(
        `/api/fonts/${props.id}/file`,
        font.value.originalFilename,
      );
    }
  } catch {
    // Échec réseau / 401 (la reconnexion reprend la main).
  }
}

// Mise à la corbeille de la famille : une intention côté serveur, récupérable
// depuis la Corbeille ; un Mac ne désinstalle que si « Propager les
// suppressions » est activé pour lui. Confirmation par un Dialog de l'app,
// jamais `window.confirm` (muet dans la WebView de l'app Mac, M-38).
// Boutons icône de l'en-tête : même rendu que le cœur (`LikeButton`).
const ICON_BUTTON =
  "flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground";

// Panneau « Info » masqué par défaut ; son état est mémorisé d'une visite à
// l'autre (comme la barre latérale de gauche).
const INFO_KEY = "fontsync.detailInfoOpen";
// Sur téléphone, le panneau couvre l'aperçu : il ne se rouvre pas tout seul.
const infoOpen = ref(
  localStorage.getItem(INFO_KEY) === "1" &&
    window.matchMedia("(min-width: 1024px)").matches,
);
watch(infoOpen, (open) => localStorage.setItem(INFO_KEY, open ? "1" : "0"));

const trashOpen = ref(false);
const trashName = ref("");
const trashing = ref(false);
const trashError = ref<string | null>(null);

function handleTrash() {
  trashName.value = familyName.value;
  trashError.value = null;
  trashOpen.value = true;
}

async function confirmTrash() {
  // Fermé avant l'appel : un double clic n'envoie qu'une série de requêtes.
  if (!trashOpen.value || trashing.value) return;
  trashOpen.value = false;
  trashing.value = true;
  try {
    for (const fontId of familyFontIds.value) {
      await fontsStore.trashFont(fontId);
    }
    await router.push({ name: "fonts" });
  } catch (e) {
    trashError.value = t("fontDetail.trashFailed", {
      error: e instanceof Error ? e.message : t("common.unknownError"),
    });
  } finally {
    trashing.value = false;
  }
}

// ── Aperçu : texte, réglages typo, axes variables ────────────────────────────

type Sample = "sentence" | "paragraph" | "numbers" | "alphabet" | "styles";
const sample = ref<Sample>("sentence");
const sampleOptions = computed<SegmentedOption<Sample>[]>(() => [
  { value: "sentence", label: t("fontDetail.samples.sentence") },
  { value: "paragraph", label: t("fontDetail.samples.paragraph") },
  { value: "numbers", label: t("fontDetail.samples.numbers") },
  { value: "alphabet", label: t("fontDetail.samples.alphabet") },
  // Tous les styles de la famille, l'un sous l'autre (famille à plusieurs styles).
  ...(members.value.length > 1
    ? [{ value: "styles" as const, label: t("fontDetail.samples.styles") }]
    : []),
]);
const sampleText = computed(() =>
  sample.value === "sentence" || sample.value === "styles"
    ? previewText.text
    : t(`fontDetail.sampleTexts.${sample.value}`),
);

// Plus petit sur téléphone : 72 px n'y laisserait qu'un mot par ligne.
const fontSize = ref(
  typeof window !== "undefined" &&
    window.matchMedia?.("(max-width: 639px)").matches
    ? 40
    : 72,
);
const lineHeight = ref(1.1);
const letterSpacing = ref(0);
// Mobile : les réglages se déplient d'une icône, comme sur l'accueil.
const showControls = ref(false);

interface Axis {
  tag: string;
  min: number;
  max: number;
  default: number;
}

function isAxis(a: unknown): a is Axis {
  if (!a || typeof a !== "object") return false;
  const o = a as Record<string, unknown>;
  return (
    typeof o.tag === "string" &&
    typeof o.min === "number" &&
    typeof o.max === "number" &&
    typeof o.default === "number"
  );
}

const axes = computed<Axis[]>(() =>
  (font.value?.variableAxes ?? []).filter(isAxis),
);
const axisValues = ref<Record<string, number>>({});

function resetAxes(f: Font) {
  const next: Record<string, number> = {};
  for (const a of (f.variableAxes ?? []).filter(isAxis))
    next[a.tag] = a.default;
  axisValues.value = next;
}

function axisStep(a: Axis): number {
  return a.max - a.min > 10 ? 1 : 0.1;
}

function setAxis(tag: string, value: number) {
  axisValues.value = { ...axisValues.value, [tag]: value };
}

const variationSettings = computed(() => {
  const entries = Object.entries(axisValues.value);
  return entries.length
    ? entries.map(([tag, v]) => `"${tag}" ${v}`).join(", ")
    : "normal";
});

// Aperçus : on garde la vraie famille en permanence et on révèle en fondu une
// fois la fonte chargée, sans passer par la police système.
const faceStyle = computed(() => ({
  fontFamily: `'${fontFamily.value}', sans-serif`,
  fontVariationSettings: variationSettings.value,
  opacity: fontLoaded.value ? 1 : 0,
  transition: "opacity 150ms ease",
}));

const specimenStyle = computed(() => ({
  ...faceStyle.value,
  fontSize: `${fontSize.value}px`,
  lineHeight: String(lineHeight.value),
  letterSpacing: `${letterSpacing.value}em`,
}));

// ── Styles ───────────────────────────────────────────────────────────────────

const WEIGHT_LABELS: Record<number, string> = {
  100: "Thin",
  200: "Extra Light",
  300: "Light",
  400: "Regular",
  500: "Medium",
  600: "Semi Bold",
  700: "Bold",
  800: "Extra Bold",
  900: "Black",
};

function memberLabel(m: FamilyMember): string {
  if (m.styleNameOverride) return m.styleNameOverride;
  if (m.subfamilyName) return m.subfamilyName;
  const base = m.weightClass
    ? (WEIGHT_LABELS[m.weightClass] ?? `${m.weightClass}`)
    : "Regular";
  return m.isItalic ? `${base} Italic` : base;
}

const selectedLabel = computed(() => {
  const m = members.value.find((x) => x.fontId === props.id);
  return m
    ? memberLabel(m)
    : (font.value?.styleNameOverride ?? font.value?.subfamilyName ?? "");
});

function selectStyle(fontId: string) {
  if (fontId === props.id) return;
  // `replace` : changer de style n'empile pas l'historique (Retour ramène à
  // la bibliothèque, pas au style précédent).
  router.replace({ name: "font-detail", params: { id: fontId } });
}

// Vue « Tous les styles » : mêmes réglages de taille que le grand aperçu.
function memberRowStyle(m: FamilyMember) {
  return {
    ...memberStyle(m),
    fontSize: `${fontSize.value}px`,
    lineHeight: String(lineHeight.value),
    letterSpacing: `${letterSpacing.value}em`,
  };
}

function memberStyle(m: FamilyMember) {
  return {
    fontFamily: `'${preview.getFontFamily(m.fontId)}', sans-serif`,
    opacity: preview.isFontReady(m.fontId) ? 1 : 0,
    transition: "opacity 150ms ease",
  };
}

// ── Glyphes ──────────────────────────────────────────────────────────────────

const GLYPH_CHARS = [
  ..."ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
  ..."0123456789",
  ..."!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~",
  ..."ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖØÙÚÛÜÝÞß",
  ..."àáâãäåæçèéêëìíîïðñòóôõöøùúûüýþÿ",
  ..."€£¥¢§¶©®™°±×÷«»‹›“”‘’–—…•",
];
const GLYPHS_PREVIEW = 60;

const showAllGlyphs = ref(false);
const glyphQuery = ref("");
const activeGlyph = ref("g");

function codepoint(ch: string): string {
  const cp = ch.codePointAt(0) ?? 0;
  return `U+${cp.toString(16).toUpperCase().padStart(4, "0")}`;
}

const filteredGlyphs = computed(() => {
  const q = glyphQuery.value.trim();
  if (!q) return GLYPH_CHARS;
  // « U+00E9 » ou « 00e9 » : recherche par point de code ; sinon par caractère.
  const hex = q.replace(/^u\+/i, "");
  if (/^[0-9a-f]{2,6}$/i.test(hex) && (q.length > 1 || /^u\+/i.test(q))) {
    // Un point de code hors de l'échantillon s'affiche quand même : c'est la
    // police qui dira si elle le dessine.
    return [String.fromCodePoint(parseInt(hex, 16))];
  }
  return GLYPH_CHARS.filter((ch) => q.includes(ch));
});

const visibleGlyphs = computed(() =>
  showAllGlyphs.value || glyphQuery.value
    ? filteredGlyphs.value
    : filteredGlyphs.value.slice(0, GLYPHS_PREVIEW),
);

// ── Cascade, informations ────────────────────────────────────────────────────

const WATERFALL_SIZES = [12, 16, 20, 28, 36, 48, 64];

function isSafeUrl(url: string | null): boolean {
  if (!url) return false;
  try {
    const parsed = new URL(url, window.location.origin);
    return parsed.protocol === "https:" || parsed.protocol === "http:";
  } catch {
    return false;
  }
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString(dateLocale.value, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

const languages = computed(() =>
  (font.value?.supportedScripts ?? [])
    .map((s) => s.charAt(0).toUpperCase() + s.slice(1))
    .join(", "),
);

const totalSize = computed(() =>
  members.value.length
    ? members.value.reduce((sum, m) => sum + m.fileSize, 0)
    : (font.value?.fileSize ?? 0),
);
</script>

<template>
  <div class="flex h-full flex-col">
    <!-- Barre du haut : retour, favori, infos, téléchargement, autres actions -->
    <div
      class="z-30 flex h-14 flex-shrink-0 items-center gap-1 border-b border-separator bg-card px-4 sm:px-8"
      data-window-drag
    >
      <!-- Place du bouton de réouverture de la barre latérale (AppShell). -->
      <div
        v-if="!layoutStore.sidebarOpen"
        class="flex flex-shrink-0 items-center gap-3 pr-4"
        aria-hidden="true"
      >
        <WindowControls v-if="showWindowControls" class="invisible" />
        <span v-if="showWindowControls" class="h-4 w-px" />
        <span class="size-4" />
      </div>
      <RouterLink
        :to="{ name: 'fonts' }"
        class="inline-flex items-center gap-1.5 text-[12px] text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft class="size-3" :stroke-width="2" />
        {{ t("sidebar.allFonts") }}
      </RouterLink>
      <div class="flex-1" />
      <template v-if="font">
        <!-- Boutons icône au même rendu que le cœur : même taille, même
             gris, même fond au survol ; l'infobulle porte le libellé. -->
        <LikeButton
          v-if="family"
          :liked="family.isLiked"
          class="size-8 [&_svg]:size-4"
          @toggle="toggleLike"
        />
        <button
          type="button"
          :class="[ICON_BUTTON, infoOpen && 'bg-accent text-foreground']"
          :aria-label="t('fontDetail.info')"
          :aria-pressed="infoOpen"
          :title="
            infoOpen ? t('fontDetail.hideInfo') : t('fontDetail.showInfo')
          "
          @click="infoOpen = !infoOpen"
        >
          <Info class="size-4" :stroke-width="1.5" />
        </button>
        <button
          type="button"
          :class="ICON_BUTTON"
          :aria-label="
            family ? t('fontDetail.downloadFamily') : t('common.download')
          "
          :title="
            family ? t('fontDetail.downloadFamily') : t('common.download')
          "
          @click="handleDownload"
        >
          <Download class="size-4" :stroke-width="1.5" />
        </button>
        <!-- Corbeille (admin) : ouvre la confirmation, ne supprime rien seule. -->
        <button
          v-if="auth.isAdmin"
          type="button"
          :class="ICON_BUTTON"
          :disabled="trashing"
          :aria-label="
            family ? t('fontDetail.trashFamily') : t('fontDetail.trash')
          "
          :title="family ? t('fontDetail.trashFamily') : t('fontDetail.trash')"
          @click="handleTrash"
        >
          <Trash2 class="size-4" :stroke-width="1.5" />
        </button>
      </template>
    </div>

    <!-- Corps : l'aperçu défile seul ; le panneau « Info » se range à droite. -->
    <div class="relative flex min-h-0 flex-1">
      <div class="scrollbar-thin min-w-0 flex-1 overflow-y-auto">
        <!-- Chargement : squelette au tout premier chargement seulement. -->
        <div
          v-if="loading && !font"
          class="mx-auto max-w-[1280px] space-y-5 px-4 py-8 sm:px-10"
        >
          <Skeleton class="h-8 w-72" />
          <Skeleton class="h-4 w-96" />
          <Skeleton class="h-64 w-full rounded-panel" />
          <Skeleton class="h-40 w-full rounded-panel" />
        </div>

        <!-- Erreur -->
        <div
          v-else-if="error && !font"
          class="mx-auto max-w-xl px-4 py-16 text-center"
        >
          <p class="text-sm">{{ t("fontDetail.cannotLoad") }}</p>
          <p class="mt-1 text-[12px] text-muted-foreground">{{ error }}</p>
          <div class="mt-4 flex justify-center gap-3">
            <Button variant="secondary" as-child>
              <RouterLink :to="{ name: 'fonts' }">{{
                t("common.back")
              }}</RouterLink>
            </Button>
            <Button @click="load">{{ t("common.retry") }}</Button>
          </div>
        </div>

        <!-- Contenu : l'aperçu d'abord ; les informations sont dans le panneau « Info ». -->
        <div
          v-else-if="font"
          class="mx-auto flex max-w-[1200px] flex-col gap-4 px-4 pb-16 pt-6 sm:gap-5 sm:px-10 sm:pt-10"
        >
          <!-- En-tête -->
          <header class="min-w-0">
            <div
              class="mb-2.5 flex flex-wrap gap-1.5 text-[11px] text-muted-foreground"
            >
              <span
                v-if="font.classification"
                class="rounded-full bg-accent px-2 py-0.5"
                >{{ classificationLabel(font.classification) }}</span
              >
              <span
                v-if="staticCount > 0"
                class="rounded-full bg-accent px-2 py-0.5"
                >{{
                  t("fontDetail.stylesCount", staticCount, {
                    named: { n: staticCount },
                  })
                }}</span
              >
              <span
                v-if="variableCount > 0"
                class="rounded-full bg-accent px-2 py-0.5"
                >{{
                  t("fontDetail.variableCount", variableCount, {
                    named: { n: variableCount },
                  })
                }}</span
              >
              <span
                v-for="f in formats"
                :key="f"
                class="rounded-full bg-accent px-2 py-0.5"
                >{{ f }}</span
              >
            </div>
            <h1
              class="text-2xl font-semibold tracking-tight sm:text-[32px] sm:leading-tight"
            >
              {{ familyName }}
            </h1>
            <p
              v-if="byline"
              class="mt-1.5 line-clamp-2 text-[13px] leading-relaxed text-muted-foreground"
              :title="byline"
            >
              {{ byline }}
            </p>
            <p
              v-if="trashError"
              role="alert"
              class="mt-2 text-[13px] text-destructive"
            >
              {{ trashError }}
            </p>
          </header>

          <!-- Aperçu : tous les réglages regroupés sur une rangée -->
          <section class="min-w-0 overflow-hidden rounded-panel bg-card">
            <div class="flex flex-wrap items-center gap-3 px-3 pt-3 sm:px-5">
              <div class="scrollbar-thin -mx-1 min-w-0 overflow-x-auto px-1">
                <SegmentedControl v-model="sample" :options="sampleOptions" />
              </div>
              <div class="flex-1" />
              <button
                type="button"
                class="flex size-9 items-center justify-center rounded-md sm:hidden"
                :class="
                  showControls
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-secondary text-muted-foreground'
                "
                :aria-label="t('toolbar.typography')"
                :aria-expanded="showControls"
                @click="showControls = !showControls"
              >
                <SlidersHorizontal class="size-4" :stroke-width="1.75" />
              </button>
              <div
                class="w-full flex-wrap items-center gap-x-5 gap-y-1 rounded-lg bg-secondary py-0.5 pr-3 sm:flex sm:w-auto"
                :class="[
                  showControls ? 'flex' : 'hidden',
                  members.length > 1 ? 'pl-0.5' : 'pl-3',
                ]"
              >
                <!-- Graisse affichée, en tête des réglages (italiques et variable compris) ; « All » grisé
                     en vue « Toutes les graisses ». -->
                <Select
                  v-if="members.length > 1"
                  :model-value="sample === 'styles' ? undefined : id"
                  :disabled="sample === 'styles'"
                  @update:model-value="selectStyle(String($event))"
                >
                  <SelectTrigger
                    size="sm"
                    class="h-6 min-w-[7.5rem] gap-1.5 rounded-md border border-separator bg-card px-2 text-[12px] shadow-none data-[size=sm]:h-6 dark:bg-card dark:hover:bg-accent"
                    :aria-label="t('fontDetail.weightSelect')"
                  >
                    <SelectValue :placeholder="t('fontDetail.allWeights')" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem
                      v-for="m in members"
                      :key="m.fontId"
                      :value="m.fontId"
                      class="text-[12px]"
                    >
                      {{ memberLabel(m)
                      }}{{ m.isVariable ? ` · ${t("common.variable")}` : "" }}
                    </SelectItem>
                  </SelectContent>
                </Select>
                <span
                  v-if="members.length > 1"
                  class="-mx-2 h-3.5 w-px bg-separator"
                  aria-hidden="true"
                />
                <TypoInput
                  v-model="fontSize"
                  :icon="Type"
                  :min="10"
                  :max="200"
                  :step="1"
                  suffix="px"
                />
                <TypoInput
                  v-model="lineHeight"
                  :icon="UnfoldVertical"
                  :min="0.8"
                  :max="2.4"
                  :step="0.05"
                  :digits="2"
                />
                <TypoInput
                  v-model="letterSpacing"
                  :icon="ArrowLeftRight"
                  :min="-0.1"
                  :max="0.3"
                  :step="0.01"
                  :digits="2"
                />
                <template v-if="axes.length">
                  <span
                    class="-mx-2 h-3.5 w-px bg-separator"
                    aria-hidden="true"
                  />
                  <TypoInput
                    v-for="a in axes"
                    :key="a.tag"
                    :model-value="axisValues[a.tag] ?? a.default"
                    :label="a.tag"
                    :min="a.min"
                    :max="a.max"
                    :step="axisStep(a)"
                    :digits="axisStep(a) < 1 ? 1 : 0"
                    @update:model-value="setAxis(a.tag, $event)"
                  />
                </template>
              </div>
            </div>

            <!-- Tous les styles : clic = style affiché (repris par la liste déroulante) -->
            <div v-if="sample === 'styles'" class="px-2 pb-1 pt-4 sm:px-3">
              <button
                v-for="m in members"
                :key="m.fontId"
                type="button"
                class="flex w-full items-baseline gap-3 rounded-md px-2.5 py-2 text-left transition-colors sm:gap-5 sm:px-4"
                :class="m.fontId === id ? 'bg-font-preview' : 'hover:bg-accent'"
                :aria-current="m.fontId === id ? 'true' : undefined"
                @click="selectStyle(m.fontId)"
              >
                <span
                  class="w-24 flex-shrink-0 truncate text-[12px] sm:w-32"
                  :class="
                    m.fontId === id
                      ? 'font-semibold text-foreground'
                      : 'text-muted-foreground'
                  "
                  >{{ memberLabel(m) }}</span
                >
                <span
                  class="min-w-0 flex-1 truncate"
                  :style="memberRowStyle(m)"
                  >{{ previewText.text || familyName }}</span
                >
              </button>
            </div>
            <EditablePreview
              v-else-if="sample === 'sentence'"
              :placeholder="familyName"
              class="block break-words px-4 pb-7 pt-6 sm:px-7"
              :style="specimenStyle"
            />
            <div
              v-else
              class="whitespace-pre-line break-words px-4 pb-7 pt-6 sm:px-7"
              :style="specimenStyle"
            >
              {{ sampleText }}
            </div>
            <p
              v-if="sample === 'styles'"
              class="px-4 pb-3 text-right text-[11px] text-muted-foreground sm:px-5"
            >
              {{ t("fontDetail.stylesHint") }}
            </p>
          </section>

          <!-- Glyphes -->
          <section class="min-w-0 rounded-panel bg-card p-4 sm:p-5">
            <div class="mb-3.5 flex flex-wrap items-center gap-2.5">
              <h2 class="text-[12px] font-semibold">
                {{ t("fontDetail.glyphs") }}
              </h2>
              <span
                v-if="font.glyphCount"
                class="text-[11px] text-muted-foreground"
                >{{ t("fontDetail.glyphCount", { n: font.glyphCount }) }}</span
              >
              <div class="flex-1" />
              <label
                class="flex h-7 items-center gap-1.5 rounded-md bg-secondary px-2.5 text-muted-foreground"
              >
                <Search class="size-3" :stroke-width="2" />
                <input
                  v-model="glyphQuery"
                  type="search"
                  :placeholder="t('fontDetail.glyphSearch')"
                  :aria-label="t('fontDetail.glyphSearch')"
                  class="w-32 bg-transparent text-[12px] text-foreground outline-none placeholder:text-foreground-subtle"
                />
              </label>
              <button
                v-if="!glyphQuery && GLYPH_CHARS.length > GLYPHS_PREVIEW"
                type="button"
                class="text-[12px] font-medium text-foreground hover:underline"
                @click="showAllGlyphs = !showAllGlyphs"
              >
                {{
                  showAllGlyphs
                    ? t("fontDetail.showLess")
                    : t("fontDetail.showAll")
                }}
              </button>
            </div>
            <div class="flex gap-3">
              <div
                class="hidden w-[200px] flex-shrink-0 flex-col rounded-lg bg-secondary p-3.5 sm:flex"
              >
                <span
                  class="flex min-h-[150px] flex-1 items-center justify-center text-[110px] leading-none"
                  :style="faceStyle"
                  >{{ activeGlyph }}</span
                >
                <span class="font-mono text-[11px] text-muted-foreground">{{
                  codepoint(activeGlyph)
                }}</span>
              </div>
              <div
                class="grid min-w-0 flex-1 grid-cols-8 content-start gap-1 sm:grid-cols-10 lg:grid-cols-12 xl:grid-cols-16"
                :style="faceStyle"
              >
                <button
                  v-for="ch in visibleGlyphs"
                  :key="ch"
                  type="button"
                  class="flex aspect-square items-center justify-center rounded-md text-lg transition-colors"
                  :class="
                    ch === activeGlyph
                      ? 'bg-separator'
                      : 'bg-secondary hover:bg-accent'
                  "
                  :title="codepoint(ch)"
                  @mouseenter="activeGlyph = ch"
                  @focus="activeGlyph = ch"
                  @click="activeGlyph = ch"
                >
                  {{ ch }}
                </button>
              </div>
            </div>
          </section>

          <!-- Cascade -->
          <section class="min-w-0 rounded-panel bg-card p-4 sm:p-5">
            <h2 class="mb-3.5 text-[12px] font-semibold">
              {{ t("fontDetail.waterfall") }}
            </h2>
            <div class="space-y-2.5">
              <div
                v-for="size in WATERFALL_SIZES"
                :key="size"
                class="flex items-baseline gap-4"
              >
                <span
                  class="w-10 flex-shrink-0 font-mono text-[11px] text-muted-foreground"
                  >{{ size }}px</span
                >
                <span
                  class="min-w-0 truncate leading-tight"
                  :style="{ ...faceStyle, fontSize: `${size}px` }"
                  >{{ previewText.text || familyName }}</span
                >
              </div>
            </div>
          </section>
        </div>
      </div>

      <!--
        Panneau « Info » : appareils, informations et détails techniques.
        Masqué par défaut ; le bouton « Info » l'affiche et le masque (état
        mémorisé). Intégré à droite sur grand écran, par-dessus la page sur
        téléphone. Monté à l'ouverture : l'état des Mac est relu à chaque fois.
      -->
      <Transition
        enter-active-class="transition duration-200 ease-out"
        enter-from-class="translate-x-4 opacity-0"
        leave-active-class="transition duration-150 ease-in"
        leave-to-class="translate-x-4 opacity-0"
      >
        <aside
          v-if="infoOpen && font"
          class="scrollbar-thin flex w-[340px] flex-shrink-0 flex-col gap-4 overflow-y-auto border-l border-separator bg-background p-4 max-lg:absolute max-lg:inset-y-0 max-lg:right-0 max-lg:z-20 max-lg:w-[88%] max-lg:max-w-[380px] max-lg:shadow-xl"
          :aria-label="t('fontDetail.info')"
        >
          <div class="flex items-center justify-between">
            <h2 class="text-[13px] font-semibold">
              {{ t("fontDetail.info") }}
            </h2>
            <button
              type="button"
              class="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
              :aria-label="t('fontDetail.hideInfo')"
              @click="infoOpen = false"
            >
              <X class="size-4" :stroke-width="1.5" />
            </button>
          </div>
          <DeviceInstallPanel :font-ids="familyFontIds" />

          <section class="rounded-panel bg-card p-4">
            <h2 class="mb-2.5 text-[12px] font-semibold">
              {{ t("fontDetail.information") }}
            </h2>
            <dl
              class="grid grid-cols-[84px_minmax(0,1fr)] gap-x-3 gap-y-2 text-[12px]"
            >
              <template v-if="font.manufacturer">
                <dt class="text-muted-foreground">
                  {{ t("fontDetail.foundry") }}
                </dt>
                <dd class="break-words">{{ font.manufacturer }}</dd>
              </template>
              <template v-if="font.version">
                <dt class="text-muted-foreground">
                  {{ t("fontDetail.version") }}
                </dt>
                <dd class="break-words">{{ font.version }}</dd>
              </template>
              <template v-if="font.license">
                <dt class="text-muted-foreground">
                  {{ t("fontDetail.license") }}
                </dt>
                <dd class="line-clamp-3 break-words" :title="font.license">
                  <a
                    v-if="isSafeUrl(font.licenseUrl)"
                    :href="font.licenseUrl!"
                    target="_blank"
                    rel="noopener"
                    class="underline underline-offset-2"
                    >{{ font.license }}</a
                  >
                  <span v-else>{{ font.license }}</span>
                </dd>
              </template>
              <template v-if="languages">
                <dt class="text-muted-foreground">
                  {{ t("fontDetail.languages") }}
                </dt>
                <dd class="break-words">{{ languages }}</dd>
              </template>
              <dt class="text-muted-foreground">{{ t("fontDetail.added") }}</dt>
              <dd>{{ formatDate(font.createdAt) }}</dd>
              <dt class="text-muted-foreground">
                {{ t("fontDetail.source") }}
              </dt>
              <dd class="break-words">
                {{ sourceLabel(font.source)
                }}{{
                  font.sourceDeviceName ? ` · ${font.sourceDeviceName}` : ""
                }}
              </dd>
            </dl>
            <p
              v-if="font.description"
              class="mt-3 text-[12px] leading-relaxed text-muted-foreground"
            >
              {{ font.description }}
            </p>
          </section>

          <Collapsible class="rounded-panel bg-card">
            <CollapsibleTrigger
              class="group flex w-full items-center justify-between px-4 py-3.5 text-left"
            >
              <span>
                <span class="block text-[12px] font-semibold">{{
                  t("fontDetail.technical")
                }}</span>
                <span class="mt-0.5 block text-[11px] text-muted-foreground">{{
                  t("fontDetail.technicalSummary", {
                    n: familyFontIds.length,
                    size: formatFileSize(totalSize),
                  })
                }}</span>
              </span>
              <ChevronDown
                class="size-3.5 text-muted-foreground transition-transform group-data-[state=open]:rotate-180"
                :stroke-width="2"
              />
            </CollapsibleTrigger>
            <CollapsibleContent class="px-4 pb-4 text-[12px]">
              <ul v-if="members.length" class="mb-3 space-y-1">
                <li
                  v-for="m in members"
                  :key="m.fontId"
                  class="flex justify-between gap-3"
                >
                  <span class="min-w-0 truncate" :title="m.originalFilename">{{
                    m.originalFilename
                  }}</span>
                  <span class="flex-shrink-0 tabular-nums text-muted-foreground"
                    >{{ m.fileFormat.toUpperCase() }} ·
                    {{ formatFileSize(m.fileSize) }}</span
                  >
                </li>
              </ul>
              <p class="mb-1.5 text-[11px] text-muted-foreground">
                {{ t("fontDetail.selectedStyle", { name: selectedLabel }) }}
              </p>
              <dl class="grid grid-cols-[84px_minmax(0,1fr)] gap-x-3 gap-y-1.5">
                <template v-if="font.postscriptName">
                  <dt class="text-muted-foreground">PostScript</dt>
                  <dd class="break-all">{{ font.postscriptName }}</dd>
                </template>
                <template v-if="font.weightClass">
                  <dt class="text-muted-foreground">
                    {{ t("fontDetail.weight") }}
                  </dt>
                  <dd>{{ font.weightClass }}</dd>
                </template>
                <template v-if="font.widthClass">
                  <dt class="text-muted-foreground">
                    {{ t("fontDetail.width") }}
                  </dt>
                  <dd>{{ font.widthClass }}</dd>
                </template>
                <template v-if="font.glyphCount">
                  <dt class="text-muted-foreground">
                    {{ t("fontDetail.glyphs") }}
                  </dt>
                  <dd>{{ font.glyphCount }}</dd>
                </template>
                <template v-if="axes.length">
                  <dt class="text-muted-foreground">
                    {{ t("fontDetail.axes") }}
                  </dt>
                  <dd>
                    <span
                      v-for="a in axes"
                      :key="a.tag"
                      class="block font-mono text-[11px]"
                      >{{ a.tag }} {{ a.min }}–{{ a.max }} ({{
                        a.default
                      }})</span
                    >
                  </dd>
                </template>
                <dt class="text-muted-foreground">
                  {{ t("fontDetail.hash") }}
                </dt>
                <dd class="font-mono text-[11px] text-muted-foreground">
                  {{ font.fileHash.slice(0, 16) }}…
                </dd>
              </dl>
            </CollapsibleContent>
          </Collapsible>
        </aside>
      </Transition>
    </div>

    <Dialog :open="trashOpen" @update:open="trashOpen = $event">
      <DialogContent class="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>
            {{ t("fontDetail.trashTitle", { name: trashName }) }}
          </DialogTitle>
          <DialogDescription>
            {{
              familyFontIds.length > 1
                ? t("fontDetail.trashFamilyConfirm", {
                    n: familyFontIds.length,
                  })
                : t("fontDetail.trashConfirm")
            }}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" @click="trashOpen = false">
            {{ t("common.cancel") }}
          </Button>
          <Button variant="destructive" @click="confirmTrash">
            {{ t("fontDetail.trash") }}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  </div>
</template>
