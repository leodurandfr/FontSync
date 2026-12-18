<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { RouterLink, useRoute, useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import {
  Copy,
  Layers,
  PanelLeftClose,
  Settings,
  Trash2,
  Upload,
} from "lucide-vue-next";
import { SectionLabel } from "@/components/ui/section-label";
import SidebarNavButton from "./SidebarNavButton.vue";
import WindowControls from "./WindowControls.vue";
import UploadDialog from "@/components/fonts/UploadDialog.vue";
import ThemeQuickSwitch from "@/components/layout/ThemeQuickSwitch.vue";
import { useAuthStore } from "@/stores/auth";
import { useLayoutStore } from "@/stores/layout";
import { useFamiliesStore } from "@/stores/families";
import { useFamilyFiltersStore } from "@/stores/familyFilters";
import { showWindowControls } from "@/composables/useWindowControls";
import { useSidebarMode } from "@/composables/useSidebarMode";

const { t } = useI18n();

const layout = useLayoutStore();
const familiesStore = useFamiliesStore();
const filtersStore = useFamilyFiltersStore();
const route = useRoute();
const { isOverlay } = useSidebarMode();

const CATEGORIES = [
  "serif",
  "sans-serif",
  "monospace",
  "display",
  "handwriting",
  "symbol",
] as const;

const router = useRouter();
const onSettings = computed(() => route.path.startsWith("/settings"));
const onFonts = computed(() => route.name === "fonts");

// Compteurs sans filtre (toutes les fontes + chaque catégorie). Rechargés
// quand le total de la liste change (import, suppression, synchro).
onMounted(() => familiesStore.fetchCounts());
watch(
  () => familiesStore.total,
  () => familiesStore.fetchCounts(),
);

function categoryCount(cat: string): number | undefined {
  const counts = familiesStore.counts;
  return counts ? (counts.byClassification[cat] ?? 0) : undefined;
}

// Depuis une autre page, choisir une catégorie ramène à la liste des fontes
// (sinon le filtre change en silence, sans effet visible).
function showFonts() {
  if (!onFonts.value) router.push({ name: "fonts" });
}
const auth = useAuthStore();
const onTrash = computed(() => route.path.startsWith("/trash"));
const onDuplicates = computed(() => route.path.startsWith("/duplicates"));
const onFamilies = computed(() => route.path.startsWith("/families"));

function selectAll() {
  filtersStore.classification = undefined;
  filtersStore.liked = false;
  showFonts();
}

// « Polices aimées » : vue à part, exclusive des catégories.
function selectLiked() {
  filtersStore.classification = undefined;
  filtersStore.liked = true;
  showFonts();
}

function selectCategory(value: string) {
  filtersStore.liked = false;
  filtersStore.classification =
    onFonts.value && filtersStore.classification === value ? undefined : value;
  showFonts();
}

// ── Resize ────────────────────────────────────────────────────
// Pendant un drag actif, on coupe la transition de largeur : sinon chaque
// pointermove est animé sur 200 ms et la <main> poursuit le curseur avec du
// retard. La transition reste en place pour le toggle open/close.
const resizing = ref(false);

function startResize(e: PointerEvent) {
  e.preventDefault();
  const startX = e.clientX;
  const startWidth = layout.sidebarWidth;
  resizing.value = true;

  const onMove = (ev: PointerEvent) => {
    layout.setSidebarWidth(startWidth + ev.clientX - startX);
  };
  const onUp = () => {
    resizing.value = false;
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
  };
  window.addEventListener("pointermove", onMove);
  window.addEventListener("pointerup", onUp);
}
</script>

<template>
  <!--
    Deux comportements selon la largeur de fenêtre (cf. useSidebarMode) :

    • Push (≥ 740px, modèle Finder) : le conteneur `relative` réserve sa largeur
      (0 ↔ largeur) et clippe (`overflow-hidden`) ; le panneau, ancré
      au bord droit (`absolute right-0`), émerge par la gauche en poussant le
      contenu. Replié : largeur 0, panneau clippé hors champ et inerte.

    • Overlay (< 740px) : le conteneur passe `fixed` au-dessus du contenu (pas de
      réservation de largeur, donc aucun push) ; le panneau redevient `relative`
      pour donner sa largeur au conteneur, qui coulisse via translate-x derrière
      un backdrop (cf. AppShell). Replié : `-translate-x-full`, hors écran.
  -->
  <div
    class="ease-in-out"
    :class="[
      isOverlay
        ? 'fixed inset-y-0 left-0 z-50'
        : 'relative z-30 flex-shrink-0 overflow-hidden',
      resizing
        ? ''
        : isOverlay
          ? 'transition-transform duration-200'
          : 'transition-[width] duration-200',
      layout.sidebarOpen ? '' : 'pointer-events-none',
      isOverlay && !layout.sidebarOpen ? '-translate-x-full' : '',
    ]"
    :style="
      isOverlay
        ? undefined
        : {
            width: layout.sidebarOpen
              ? `${layout.sidebarWidth + layout.gutter}px`
              : '0',
          }
    "
  >
    <!--
      Panneau collé aux bords de la fenêtre (ni marge, ni ombre, ni coins
      arrondis) : seule une bordure droite le sépare du contenu.
    -->
    <aside
      data-surface="sidebar"
      class="flex h-dvh flex-col overflow-hidden border-r border-panel-border bg-card text-card-foreground"
      :class="isOverlay ? 'relative' : 'absolute right-0 top-0'"
      :style="{ width: `${layout.sidebarWidth}px` }"
    >
      <!-- Header -->
      <!--
        Même hauteur (56px) que la barre d'outils de droite, collée elle aussi
        en haut : les deux filets du bas sont alignés. `px-5` (20px) place
        l'espaceur des feux exactement sous les feux fixes (cf. AppShell :
        left 20px, top 22px).
      -->
      <div
        class="flex h-14 flex-shrink-0 items-center justify-between border-b border-separator px-5"
        data-window-drag
      >
        <div class="flex min-w-0 items-center gap-3">
          <!-- Espaceur invisible : cf. AppShell pour l'exemplaire réel, fixe. -->
          <WindowControls
            v-if="showWindowControls"
            class="invisible flex-shrink-0"
          />
          <!--
            Fondu bref (100 ms, contre 200 ms pour le glissement de la
            sidebar), pour ne jamais être à pleine opacité en croisant la zone
            des feux de fenêtre fixes (toujours au-dessus, cf. AppShell) — sans
            pour autant attendre l'arrêt du panneau pour démarrer.
            Fermeture : le panneau part de sa position ouverte, donc ce label
            croise cette zone tôt dans le glissement (~25-50 %) → le fondu
            démarre dès le clic, en même temps que le glissement.
            Ouverture : le panneau émerge par la droite (cf. plus haut), donc
            ce label ne croise cette zone que tard (~45-70 %) → `delay-[90ms]`
            pour que le fondu se termine à peu près avec le glissement au lieu
            d'être déjà à pleine opacité bien avant d'y arriver.
          -->
          <span
            class="truncate pt-px text-[13px] font-semibold leading-none transition-opacity duration-100 ease-in-out"
            :class="
              layout.sidebarOpen ? 'opacity-100 delay-[90ms]' : 'opacity-0'
            "
          >
            FontSync
          </span>
        </div>
        <button
          type="button"
          class="-mr-1 flex-shrink-0 p-1 text-foreground-subtle transition-colors hover:text-muted-foreground"
          :aria-label="t('sidebar.collapse')"
          @click="layout.setSidebarOpen(false)"
        >
          <PanelLeftClose class="size-4" :stroke-width="1.5" />
        </button>
      </div>

      <!-- Nav -->
      <nav class="scrollbar-thin flex-1 overflow-y-auto px-3 py-3">
        <SectionLabel class="px-2 pb-1.5">{{
          t("sidebar.library")
        }}</SectionLabel>
        <SidebarNavButton
          :label="t('sidebar.allFonts')"
          :count="familiesStore.counts?.total"
          :active="
            onFonts && !filtersStore.classification && !filtersStore.liked
          "
          @click="selectAll"
        />
        <SidebarNavButton
          :label="t('sidebar.likedFonts')"
          :count="familiesStore.counts?.liked"
          :active="onFonts && filtersStore.liked"
          @click="selectLiked"
        />

        <SectionLabel class="px-2 pb-1.5 pt-4">{{
          t("sidebar.categories")
        }}</SectionLabel>
        <SidebarNavButton
          v-for="cat in CATEGORIES"
          :key="cat"
          :label="t(`categories.${cat}`)"
          :count="categoryCount(cat)"
          :active="onFonts && filtersStore.classification === cat"
          @click="selectCategory(cat)"
        />

        <template v-if="auth.isAdmin">
          <SectionLabel class="px-2 pb-1.5 pt-4">{{
            t("sidebar.manage")
          }}</SectionLabel>
          <RouterLink
            :to="onDuplicates ? { name: 'fonts' } : { name: 'duplicates' }"
            class="mb-0.5 flex w-full items-center gap-2 rounded-md px-2 py-1.5 transition-colors"
            :class="
              onDuplicates
                ? 'bg-accent font-medium text-accent-foreground'
                : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
            "
          >
            <Copy class="size-3.5" :stroke-width="1.5" />
            <span class="truncate text-[12px]">{{
              t("sidebar.duplicates")
            }}</span>
          </RouterLink>
          <RouterLink
            :to="onFamilies ? { name: 'fonts' } : { name: 'families' }"
            class="mb-0.5 flex w-full items-center gap-2 rounded-md px-2 py-1.5 transition-colors"
            :class="
              onFamilies
                ? 'bg-accent font-medium text-accent-foreground'
                : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
            "
          >
            <Layers class="size-3.5" :stroke-width="1.5" />
            <span class="truncate text-[12px]">{{
              t("sidebar.families")
            }}</span>
          </RouterLink>
          <RouterLink
            :to="onTrash ? { name: 'fonts' } : { name: 'trash' }"
            class="mb-0.5 flex w-full items-center gap-2 rounded-md px-2 py-1.5 transition-colors"
            :class="
              onTrash
                ? 'bg-accent font-medium text-accent-foreground'
                : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
            "
          >
            <Trash2 class="size-3.5" :stroke-width="1.5" />
            <span class="truncate text-[12px]">{{ t("sidebar.trash") }}</span>
          </RouterLink>
        </template>
      </nav>

      <!-- Footer -->
      <!--
        Une seule rangée d'icônes (libellé en infobulle + aria-label) : le bas
        du panneau prend le moins de hauteur possible. Le bouton de thème
        bascule clair/sombre.
      -->
      <div
        class="flex flex-shrink-0 items-center gap-1 border-t border-separator px-3 py-2"
      >
        <UploadDialog>
          <button
            type="button"
            class="flex size-8 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground"
            :title="t('sidebar.upload')"
            :aria-label="t('sidebar.upload')"
          >
            <Upload class="size-3.5" :stroke-width="1.5" />
          </button>
        </UploadDialog>

        <RouterLink
          :to="onSettings ? { name: 'fonts' } : { name: 'settings' }"
          class="flex size-8 items-center justify-center rounded-md transition-colors"
          :class="
            onSettings
              ? 'bg-accent text-accent-foreground'
              : 'text-muted-foreground hover:bg-accent hover:text-accent-foreground'
          "
          :title="t('sidebar.settings')"
          :aria-label="t('sidebar.settings')"
        >
          <Settings class="size-3.5" :stroke-width="1.5" />
        </RouterLink>

        <ThemeQuickSwitch />
      </div>

      <!-- Resize handle -->
      <div
        class="group absolute bottom-0 right-0 top-0 flex w-3 cursor-col-resize items-center justify-center"
        @pointerdown="startResize"
      >
        <div
          class="h-10 w-px rounded-full bg-foreground-subtle opacity-0 transition-opacity group-hover:opacity-100"
        />
      </div>
    </aside>
  </div>
</template>
