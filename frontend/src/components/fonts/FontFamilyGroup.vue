<script setup lang="ts">
import {
  ref,
  computed,
  watch,
  nextTick,
  onMounted,
  onBeforeUnmount,
} from "vue";
import { ChevronUp, ChevronDown, RotateCcw, Download } from "lucide-vue-next";
import { RouterLink } from "vue-router";
import { useI18n } from "vue-i18n";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiFetch } from "@/lib/api";
import { downloadFromApi } from "@/lib/download";
import FontStyleRow from "./FontStyleRow.vue";
import EditablePreview from "./EditablePreview.vue";
import DeviceInstallSheet from "./DeviceInstallSheet.vue";
import LikeButton from "./LikeButton.vue";
import DetailsButton from "./DetailsButton.vue";
import { useFamiliesStore } from "@/stores/families";
import type { FontFamily, FamilyMember } from "@/types/api";
import type { FontLayout, Typo } from "./types";

const props = defineProps<{
  family: FontFamily;
  typo: Typo;
  layout: FontLayout;
  observe: (el: Element, fontId: string) => void;
  unobserve: (el: Element) => void;
  getFontFamily: (fontId: string) => string;
  isFontReady: (fontId: string) => boolean;
  preload: (fontId: string) => void;
  release: (fontId: string) => void;
}>();

const { t } = useI18n();
const familiesStore = useFamiliesStore();

function toggleLike() {
  familiesStore.setLiked(props.family.id, !props.family.isLiked);
}

const open = ref(false);
const members = ref<FamilyMember[]>([]);
const loadingMembers = ref(false);
const loaded = ref(false);
const fetchError = ref(false);
const rootRef = ref<HTMLElement | null>(null);

// Crossfade aperçu famille → 1re graisse : refs pour mesurer le décalage
// vertical exact entre les deux mots et translater l'un pile sur l'autre.
const layerARef = ref<HTMLElement | null>(null);
const layerBRef = ref<HTMLElement | null>(null);
const familyWordRef = ref<{ getEl: () => HTMLElement | null } | null>(null);
const firstWeightRowRef = ref<{ getWordEl: () => HTMLElement | null } | null>(
  null,
);
const wordShift = ref(0);
// `revealed` pilote le glissement + fondu des graisses. Distinct de `open` : on
// le passe à true SEULEMENT après que les lignes soient montées (en position
// fermée) et `wordShift` mesuré, pour que le tout premier dépliage anime aussi.
const revealed = ref(false);
// `priming` coupe la transition des mots le temps de les poser en position
// fermée (sans glissement parasite), avant de révéler.
const priming = ref(false);
// Graisses 2..N : le fond gris est en `absolute` (hauteur pleine, fondu seul,
// ne grandit jamais). La poussée progressive des familles du dessous est faite
// par un spacer en flux dont la HAUTEUR est animée (mesurée sur le fond gris).
const restRef = ref<HTMLElement | null>(null);
const restHeight = ref("0px");
// Hauteur du spacer de l'emplacement de tête : 0 fermé (carte compacte, comme
// une police seule), word-shift + 16 ouvert pour que la 1re graisse (en
// `absolute`) tienne sans débordement. word-shift = hauteur de son label ;
// +16 = l'excédent de padding-bas d'une ligne de graisse (pb-8 = 32) sur celui
// de l'aperçu famille (py-4 = 16). Animé → ouverture sans saut.
const headExtra = computed(() =>
  open.value ? `${wordShift.value + 16}px` : "0px",
);

let abortController: AbortController | null = null;
let restResizeObserver: ResizeObserver | null = null;

const isMultiStyle = props.family.styleCount > 1;
const previewFontId = props.family.previewFont?.id ?? null;

// Tant que la fonte n'est pas résolue, on garde l'aperçu invisible (opacity 0)
// puis on le révèle en fondu : zéro flash fallback→vraie-fonte au scroll.
const previewReady = computed(
  () => !previewFontId || props.isFontReady(previewFontId),
);

const previewStyle = computed(() => ({
  fontFamily: previewFontId
    ? `'${props.getFontFamily(previewFontId)}', sans-serif`
    : "sans-serif",
  fontSize: `${props.typo.fontSize}px`,
  lineHeight: String(props.typo.lineHeight),
  letterSpacing: `${props.typo.letterSpacing}em`,
  opacity: previewReady.value ? 1 : 0,
}));

const foundry = computed(
  () => props.family.designer || props.family.manufacturer || "",
);
const category = computed(() => {
  const c = props.family.classification;
  return c ? c.charAt(0).toUpperCase() + c.slice(1) : "";
});
const format = computed(() =>
  (props.family.previewFont?.fileFormat || "").toUpperCase(),
);
const stylesLabel = computed(() =>
  t("fonts.styleCount", props.family.styleCount, {
    named: { n: props.family.styleCount },
  }),
);

const familyFontIds = computed(() =>
  members.value.length > 0
    ? members.value.map((m) => m.fontId)
    : previewFontId
      ? [previewFontId]
      : [],
);

async function handleDownloadFamily() {
  // Toutes les graisses de la famille, zippées côté serveur.
  try {
    await downloadFromApi(
      `/api/font-families/${props.family.id}/archive`,
      `${props.family.name}.zip`,
    );
  } catch {
    // Échec réseau / 401 (la saisie du token reprend la main).
  }
}

// La 1re graisse occupe l'emplacement de tête (remplace l'aperçu famille) ;
// les graisses suivantes (2..N) se déplient dessous.
const firstMember = computed(() => members.value[0] ?? null);
const restMembers = computed(() => members.value.slice(1));

async function fetchMembers() {
  if (loaded.value || loadingMembers.value) return;
  abortController?.abort();
  abortController = new AbortController();

  loadingMembers.value = true;
  fetchError.value = false;
  try {
    const res = await apiFetch(`/api/font-families/${props.family.id}`, {
      signal: abortController.signal,
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    members.value = (data.members as FamilyMember[]).sort(
      (a, b) => a.sortOrder - b.sortOrder,
    );
    loaded.value = true;
    syncFonts(); // précharge les fontes des graisses si la famille est active
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") return;
    fetchError.value = true;
  } finally {
    loadingMembers.value = false;
  }
}

function retry() {
  loaded.value = false;
  fetchMembers();
}

function toggle() {
  if (!isMultiStyle) return;
  open.value = !open.value;
}

// ── Cycle de vie des fontes des graisses ──────────────────────────────────
// On précharge les fontes quand la famille est « active » (survolée ou ouverte)
// et on les libère quand elle redevient inactive → pas d'accumulation mémoire.
// (Les lignes repliées sont clippées par overflow-clip, donc invisibles pour
// l'IntersectionObserver : on charge/décharge directement, avec compteur de refs
// côté composable.)
let hovering = false;
let fontsHeld = false;
let releaseTimer: ReturnType<typeof setTimeout> | null = null;

function syncFonts() {
  const want = open.value || hovering;
  if (want && loaded.value && !fontsHeld) {
    members.value.forEach((m) => props.preload(m.fontId));
    fontsHeld = true;
  } else if (!want && fontsHeld) {
    members.value.forEach((m) => props.release(m.fontId));
    fontsHeld = false;
  }
}

// Survol : on monte/charge les graisses en avance (fontes + mesure de wordShift)
// pour que le 1er dépliage soit déjà prêt (mots visibles, sans flash).
function onPointerEnter() {
  if (releaseTimer) {
    clearTimeout(releaseTimer);
    releaseTimer = null;
  }
  hovering = true;
  if (!loaded.value) fetchMembers();
  else syncFonts();
}

function onPointerLeave() {
  // Délai de grâce : évite de décharger/recharger en passant la souris.
  releaseTimer = setTimeout(() => {
    hovering = false;
    syncFonts();
  }, 1500);
}

watch(open, async (isOpen) => {
  syncFonts(); // acquiert (ouverture) ou libère (fermeture, si plus survolé)
  if (!isOpen) {
    revealed.value = false;
    restHeight.value = "0px"; // les familles du dessous remontent progressivement
    return;
  }
  if (loaded.value) revealNow();
  else fetchMembers(); // le glissement sera déclenché au chargement
  await nextTick();
  syncRestHeight(); // les familles du dessous descendent progressivement
});

// Cale la hauteur du spacer sur la hauteur réelle du fond gris (mesurée), pour
// que les familles du dessous soient poussées d'exactement la bonne distance.
function syncRestHeight() {
  if (open.value && restRef.value) {
    restHeight.value = `${restRef.value.scrollHeight}px`;
  }
}

// Décalage vertical entre le mot de l'aperçu famille et celui de la 1re
// graisse. Invariant des transforms (on retranche la position du wrapper), et
// indépendant de la taille de police (ne dépend que du « chrome » : label,
// paddings). Mesuré quand les lignes sont au repos (wordShift encore 0).
function measureWordShift() {
  const aWord = familyWordRef.value?.getEl();
  const bWord = firstWeightRowRef.value?.getWordEl();
  const aWrap = layerARef.value;
  const bWrap = layerBRef.value;
  if (!aWord || !bWord || !aWrap || !bWrap) return;
  const aRel =
    aWord.getBoundingClientRect().top - aWrap.getBoundingClientRect().top;
  const bRel =
    bWord.getBoundingClientRect().top - bWrap.getBoundingClientRect().top;
  wordShift.value = Math.max(0, bRel - aRel);
}

// Pose les mots en position fermée SANS transition (priming), puis, deux frames
// plus tard, réactive la transition et révèle → le glissement part bien de la
// position fermée (et non d'un état déjà presque ouvert).
function revealNow() {
  priming.value = true;
  revealed.value = false;
  nextTick(() => {
    requestAnimationFrame(() => {
      priming.value = false; // transition réactivée, mot toujours à −shift
      requestAnimationFrame(() => {
        if (open.value) revealed.value = true; // glissement → 0
      });
    });
  });
}

watch(firstMember, async (m) => {
  if (!m) return;
  priming.value = true; // pas de transition pendant la mesure/positionnement
  await nextTick(); // lignes montées (wordShift=0 → mot au repos)
  measureWordShift(); // mesure correcte ; le mot saute à −shift sans transition
  if (open.value) revealNow();
});

onMounted(() => {
  if (previewFontId && rootRef.value) {
    props.observe(rootRef.value, previewFontId);
  }
  // Re-cale le spacer dès que la hauteur réelle du fond gris change, quelle
  // qu'en soit la cause (taille de police, interligne, texte d'aperçu édité,
  // reflow…) → le spacer ne désynchronise jamais du fond gris.
  if (restRef.value) {
    restResizeObserver = new ResizeObserver(() => syncRestHeight());
    restResizeObserver.observe(restRef.value);
  }
});

// ── En-tête collé ─────────────────────────────────────────────────────────
// L'espace au-dessus de l'en-tête sert de sentinelle : quand il est sorti par le
// haut de la zone qui défile et que la famille est ouverte, l'en-tête colle →
// trait de séparation dessous. (La sentinelle n'existe qu'en vue spécimen.)
const stickySentinelRef = ref<HTMLElement | null>(null);
const sentinelAbove = ref(false);
const headerStuck = computed(() => open.value && sentinelAbove.value);
let stickyObserver: IntersectionObserver | null = null;

watch(stickySentinelRef, (el) => {
  stickyObserver?.disconnect();
  stickyObserver = null;
  sentinelAbove.value = false;
  if (!el) return;
  const root = el.closest<HTMLElement>(".overflow-y-auto");
  stickyObserver = new IntersectionObserver(
    ([entry]) => {
      if (!entry) return;
      const top = entry.rootBounds?.top ?? 0;
      sentinelAbove.value =
        !entry.isIntersecting && entry.boundingClientRect.top < top;
    },
    { root, threshold: 0 },
  );
  stickyObserver.observe(el);
});

onBeforeUnmount(() => {
  stickyObserver?.disconnect();
  abortController?.abort();
  if (releaseTimer) clearTimeout(releaseTimer);
  restResizeObserver?.disconnect();
  if (rootRef.value) props.unobserve(rootRef.value);
  // Libère les fontes des graisses encore retenues par cette famille.
  if (fontsHeld) members.value.forEach((m) => props.release(m.fontId));
});
</script>

<template>
  <!-- overflow-clip et non overflow-hidden : hidden ferait du <li> un conteneur
       de défilement, et l'en-tête sticky ne collerait plus à la liste. -->
  <li ref="rootRef" class="group overflow-clip">
    <!-- ── List layout ──────────────────────────────────────── -->
    <component
      :is="family.previewFont?.id ? RouterLink : 'div'"
      v-if="layout === 'list'"
      :to="
        family.previewFont?.id
          ? { name: 'font-detail', params: { id: family.previewFont.id } }
          : undefined
      "
      class="flex min-h-12 items-center gap-4 px-4 py-2 transition-colors hover:bg-accent sm:px-8"
    >
      <span
        class="min-w-0 flex-1 truncate leading-tight transition-colors group-hover:text-brand"
        :style="{
          fontFamily: previewStyle.fontFamily,
          fontSize: `${typo.fontSize}px`,
        }"
      >
        {{ family.name }}
      </span>
      <span
        class="hidden min-w-[80px] flex-shrink-0 text-[12px] text-muted-foreground sm:inline"
        >{{ category }}</span
      >
      <span
        class="hidden flex-shrink-0 text-[12px] text-muted-foreground sm:inline"
        >{{ stylesLabel }}</span
      >
      <span
        v-if="format"
        class="hidden rounded bg-muted px-1.5 py-0.5 text-[11px] uppercase text-muted-foreground sm:inline"
        >{{ format }}</span
      >
      <div
        class="flex items-center gap-1 text-foreground-subtle"
        @click.prevent.stop
      >
        <LikeButton :liked="family.isLiked" @toggle="toggleLike" />
        <Button
          v-if="familyFontIds.length > 0"
          variant="ghost"
          size="icon-sm"
          class="size-7 text-muted-foreground hover:text-foreground"
          :aria-label="t('common.download')"
          @click="handleDownloadFamily"
        >
          <Download class="size-3.5" :stroke-width="1.5" />
        </Button>
        <DeviceInstallSheet
          v-if="familyFontIds.length > 0"
          :font-ids="familyFontIds"
          trigger-variant="icon"
        />
      </div>
    </component>

    <!-- ── Specimen layout (default) ────────────────────────── -->
    <div
      v-else
      class="transition-[padding] duration-200 ease-out"
      :class="open ? 'pb-0' : 'pb-4'"
      :style="{ '--word-shift': `${wordShift}px` }"
    >
      <!--
        En-tête : nom · styles · auteur (toujours visible). Famille ouverte, il
        colle en haut de la liste tant qu'on parcourt ses graisses, et repart
        avec la dernière. L'espace au-dessus est un bloc à part (h-5) pour que
        le bandeau collé reste fin : h-5 + pt-2 = l'ancien pt-7. pb-2 donne de
        l'air sous le bandeau collé et -mb-2 le reprend : la mise en page fermée
        ne bouge pas.
      -->
      <div ref="stickySentinelRef" class="h-5" aria-hidden="true" />
      <!-- Trait sous le bandeau collé : une ombre de 1px, pas une bordure, pour
           que rien ne bouge d'un pixel quand il apparaît. -->
      <div
        class="-mb-2 px-4 pb-2 pt-2 transition-shadow sm:px-8"
        :class="[
          open ? 'sticky top-0 z-10 bg-background' : '',
          headerStuck ? 'shadow-[0_1px_0_0_var(--color-separator)]' : '',
        ]"
      >
        <!-- Ligne de base commune : nom, styles et auteur au même corps (12px). -->
        <div class="flex items-baseline gap-3">
          <button
            v-if="isMultiStyle"
            type="button"
            class="group/toggle relative flex flex-shrink-0 items-baseline gap-2 whitespace-nowrap"
            @click="toggle"
            @pointerenter="onPointerEnter"
            @pointerleave="onPointerLeave"
          >
            <!-- Caret dans la marge, hors flux : les noms des familles et des
                 polices seules restent alignés à gauche. Visible au survol de
                 la carte (toujours sur écran tactile, sans survol). -->
            <ChevronUp
              v-if="open"
              class="absolute -left-4 top-1/2 size-3 -translate-y-1/2 text-foreground transition-[opacity,color] group-hover/toggle:text-brand sm:-left-5 sm:opacity-0 sm:group-hover:opacity-100"
              :stroke-width="2"
            />
            <ChevronDown
              v-else
              class="absolute -left-4 top-1/2 size-3 -translate-y-1/2 text-muted-foreground transition-[opacity,color] group-hover/toggle:text-brand sm:-left-5 sm:opacity-0 sm:group-hover:opacity-100"
              :stroke-width="2"
            />
            <!-- Le nom porte la couleur de marque ; au survol, c'est le nombre
                 de styles qui s'allume (il dit ce que le clic déplie). -->
            <span class="text-[12px] font-medium text-brand">{{
              family.name
            }}</span>
            <span class="text-[12px] text-foreground-subtle">·</span>
            <span
              class="text-[12px] text-muted-foreground transition-colors group-hover/toggle:text-foreground"
              >{{ stylesLabel }}</span
            >
          </button>
          <span
            v-else
            class="flex-shrink-0 whitespace-nowrap text-[12px] font-medium text-brand"
          >
            {{ family.name }}
          </span>

          <!-- Auteur sur une ligne : une longue liste de designers se tronque
               (texte complet au survol) au lieu de casser l'en-tête. -->
          <span
            v-if="foundry"
            class="min-w-0 flex-1 truncate text-[12px] text-foreground-subtle"
            :title="foundry"
            >{{ foundry }}</span
          >
          <div v-else class="flex-1" />
          <!--
            Actions au survol seulement, cœur compris (même aimé) : elles
            apparaissent toujours ensemble, à la même place.
            « Détails » se pose sur la ligne de base du nom : c'est le seul
            élément du groupe aligné sur sa ligne de base (`self-baseline`), donc
            celui qui donne la sienne au groupe ; les icônes restent centrées sur
            lui et le suivent.
          -->
          <div
            class="flex items-center gap-1 opacity-100 transition-opacity sm:opacity-0 sm:focus-within:opacity-100 sm:group-hover:opacity-100"
          >
            <LikeButton :liked="family.isLiked" @toggle="toggleLike" />
            <Button
              v-if="familyFontIds.length > 0"
              variant="ghost"
              size="icon-sm"
              class="size-7 text-muted-foreground hover:text-foreground"
              :aria-label="t('common.download')"
              @click="handleDownloadFamily"
            >
              <Download class="size-3.5" :stroke-width="1.5" />
            </Button>
            <DeviceInstallSheet
              v-if="familyFontIds.length > 0"
              :font-ids="familyFontIds"
              trigger-variant="icon"
            />
            <DetailsButton
              v-if="family.previewFont?.id"
              class="self-baseline"
              :font-id="family.previewFont.id"
            />
          </div>
        </div>
      </div>

      <!--
        Emplacement de tête. L'aperçu famille reste EN FLUX : il fixe une hauteur
        fermée compacte (identique à une police seule). La 1re graisse est
        superposée en `absolute` (hors flux → ne gonfle PAS la carte fermée, même
        survolée/préchargée). Un spacer en flux, dont la hauteur s'anime de
        0 → word-shift à l'ouverture, agrandit l'emplacement pile de la hauteur du
        label de graisse → la 1re graisse tient sans déborder, sans saut. À
        l'ouverture, le mot famille glisse d'exactement --word-shift (mesuré) pour
        se poser pile sur le mot de la 1re graisse, en fondu croisé.
      -->
      <div class="relative">
        <!--
          Aperçu famille (regular) : visible fermé. À l'ouverture il glisse de
          0 → +word-shift (mesuré) et s'efface en fondu.
        -->
        <div
          ref="layerARef"
          class="border-t border-transparent px-4 py-4 transition-[opacity,translate] duration-200 ease-out sm:px-8"
          :class="
            revealed
              ? 'pointer-events-none translate-y-[var(--word-shift)] opacity-0'
              : 'translate-y-0 opacity-100'
          "
        >
          <EditablePreview
            ref="familyWordRef"
            class="break-words leading-none transition-opacity duration-200"
            :style="previewStyle"
            :placeholder="family.name"
          />
        </div>

        <!--
          Spacer en flux : agrandit l'emplacement de 0 (fermé) à word-shift
          (ouvert), soit exactement la hauteur du label de la 1re graisse. Laisse
          la place à la 1re graisse (en `absolute`) sans déborder ni sauter.
          Inutile en mono-graisse (pas de dépliage).
        -->
        <div
          v-if="isMultiStyle"
          aria-hidden="true"
          class="transition-[height] duration-200 ease-out"
          :style="{ height: headExtra }"
        />

        <!--
          1re graisse : superposée en `absolute` (hors flux). Son FOND reste fixe
          (pas de translate → pas de blanc avec le bloc du dessous), seul son MOT
          glisse (slide-in) sur le même trajet que la famille pour rester
          superposé pile dessus. Fondu in.
        -->
        <div
          v-if="firstMember"
          ref="layerBRef"
          class="absolute inset-x-0 top-0 transition-opacity duration-200 ease-out"
          :class="revealed ? 'opacity-100' : 'pointer-events-none opacity-0'"
        >
          <FontStyleRow
            ref="firstWeightRowRef"
            :member="firstMember"
            :typo="typo"
            :family-name="family.name"
            :slide-in="revealed"
            :instant="priming"
            :get-font-family="getFontFamily"
            :is-font-ready="isFontReady"
          />
        </div>
      </div>

      <!--
        Graisses 2..N. Le fond gris (ci-dessous, en `absolute`) ne change JAMAIS
        de hauteur : il n'apparaît qu'en fondu d'opacité. La poussée progressive
        des familles du dessous est assurée par ce spacer en flux, dont la
        hauteur s'anime jusqu'à la hauteur (mesurée) du fond gris. Pendant la
        descente, le fond gris recouvre brièvement le haut de la famille suivante.
      -->
      <div v-if="isMultiStyle" class="relative">
        <div
          aria-hidden="true"
          class="transition-[height] duration-200 ease-out"
          :style="{ height: restHeight }"
        />
        <div
          ref="restRef"
          class="absolute inset-x-0 top-0 transition-opacity duration-200 ease-out"
          :class="open ? 'opacity-100' : 'pointer-events-none opacity-0'"
        >
          <!-- Squelette / erreur : visibles dès l'ouverture (retour de chargement). -->
          <div
            v-if="loadingMembers && members.length === 0"
            class="space-y-2 p-4"
          >
            <Skeleton
              v-for="i in Math.min(family.styleCount - 1, 4)"
              :key="i"
              class="h-12"
            />
          </div>

          <div
            v-else-if="fetchError"
            class="flex items-center gap-2 px-4 py-4 sm:px-8"
          >
            <span class="text-[11px] text-muted-foreground">{{
              t("fonts.loadError")
            }}</span>
            <Button variant="ghost" size="icon-sm" @click="retry">
              <RotateCcw class="size-3.5" />
            </Button>
          </div>

          <FontStyleRow
            v-for="member in restMembers"
            v-else
            :key="member.fontId"
            :member="member"
            :typo="typo"
            :family-name="family.name"
            :slide-in="revealed"
            :instant="priming"
            :get-font-family="getFontFamily"
            :is-font-ready="isFontReady"
          />
        </div>
      </div>
    </div>
  </li>
</template>
