<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import {
  Type,
  AlignLeft,
  ArrowUpDown,
  ArrowLeftRight,
  List,
  Search,
  PanelLeftOpen,
  SlidersHorizontal,
} from "lucide-vue-next";
import { useI18n } from "vue-i18n";
import { useLayoutStore } from "@/stores/layout";
import { useFamiliesStore } from "@/stores/families";
import { showWindowControls } from "@/composables/useWindowControls";
import WindowControls from "@/components/layout/WindowControls.vue";
import { TypoInput } from "@/components/ui/typo-input";
import {
  SegmentedControl,
  type SegmentedOption,
} from "@/components/ui/segmented";
import type { FontLayout } from "./types";

export type { FontLayout };

const { t } = useI18n();
const layoutStore = useLayoutStore();
const familiesStore = useFamiliesStore();

const fontSize = defineModel<number>("fontSize", { required: true });
const lineHeight = defineModel<number>("lineHeight", { required: true });
const letterSpacing = defineModel<number>("letterSpacing", { required: true });
const layout = defineModel<FontLayout>("layout", { required: true });
const search = defineModel<string>("search", { required: true });

// Mobile : recherche et réglages typo se replient derrière deux icônes de la
// barre ; une seule rangée dépliée à la fois, sous la barre. Une recherche en
// cours garde sa rangée ouverte, sinon le filtre actif deviendrait invisible.
type MobilePanel = "search" | "typo" | null;
const mobilePanel = ref<MobilePanel>(search.value ? "search" : null);
const searchInput = ref<HTMLInputElement | null>(null);

async function toggleMobilePanel(panel: Exclude<MobilePanel, null>) {
  mobilePanel.value = mobilePanel.value === panel ? null : panel;
  if (mobilePanel.value === "search") {
    await nextTick();
    searchInput.value?.focus();
  }
}

const layoutOptions = computed<SegmentedOption<FontLayout>[]>(() => [
  { value: "specimen", icon: AlignLeft, label: t("toolbar.specimen") },
  { value: "list", icon: List, label: t("toolbar.list") },
]);
</script>

<template>
  <!--
    Desktop : une seule rangée [toggle | typo | layout | search]. Le texte
    d'aperçu n'est plus saisi ici : il s'édite en place dans chaque preview
    (voir `EditablePreview.vue`). Mobile (max-sm) : les réglages typo fins sont
    repliés derrière des icônes : [toggle | compteur | 🔍 ⚙ | layout], et la
    rangée choisie (recherche ou typo) se déplie en dessous.
  -->
  <div
    class="flex flex-wrap items-stretch overflow-hidden border-b border-separator bg-card p-0 sm:h-14 sm:flex-nowrap sm:items-center"
    data-window-drag
  >
    <!-- 0 — Feux de fenêtre + réouverture sidebar (visibles quand repliée) -->
    <!--
      Monté uniquement quand la sidebar est repliée (v-if) : pas d'élément « vide »
      dans la barre quand la sidebar est affichée. L'apparition/disparition reste
      animée en largeur via une <Transition> qui interpole grid-template-columns
      0fr↔1fr (seule façon d'animer une largeur « auto » en CSS) + un fondu.
      L'inner clippe (overflow-hidden) sa bordure et son padding pendant le collapse,
      synchro avec l'animation de la sidebar (200 ms, même easing).
    -->
    <Transition
      enter-active-class="transition-[grid-template-columns,opacity] duration-200 ease-in-out"
      leave-active-class="transition-[grid-template-columns,opacity] duration-200 ease-in-out"
      enter-from-class="grid-cols-[0fr] opacity-0"
      enter-to-class="grid-cols-[1fr] opacity-100"
      leave-from-class="grid-cols-[1fr] opacity-100"
      leave-to-class="grid-cols-[0fr] opacity-0"
    >
      <div
        v-if="!layoutStore.sidebarOpen"
        class="order-1 grid h-12 flex-shrink-0 overflow-hidden sm:h-full"
      >
        <!--
          Le padding/bordure vivent sur ce petit-enfant plutôt que sur l'enfant
          direct de la grille : appliqués ici, ils imposeraient une largeur
          plancher (padding + bordure incompressibles) que `grid-template-columns`
          ne pourrait jamais ramener à 0, empêchant l'élément d'atteindre une
          largeur visuelle nulle avant que Vue ne le retire du DOM — d'où un
          saut final (la recherche à droite se décale d'un coup au lieu de
          suivre un fondu continu).
        -->
        <div class="min-w-0 overflow-hidden">
          <div class="flex h-12 items-center gap-3 pl-5 pr-3 sm:h-full">
            <!--
              Espace réservé, invisible : les vrais feux (interactifs) vivent
              en un seul exemplaire à position fixe dans AppShell — ce sont des
              éléments de chrome de fenêtre, jamais de contenu applicatif, ils
              ne doivent donc jamais bouger ni se dédoubler. Cet espaceur garde
              juste la mise en page (bouton) identique à avant.
            -->
            <WindowControls v-if="showWindowControls" class="invisible" />
            <button
              type="button"
              class="flex items-center text-foreground-subtle transition-colors hover:text-muted-foreground"
              :aria-label="t('sidebar.openSidebar')"
              @click="layoutStore.setSidebarOpen(true)"
            >
              <PanelLeftOpen class="size-4" :stroke-width="1.5" />
            </button>
          </div>
        </div>
      </div>
    </Transition>

    <!-- 2 — Réglages typo (desktop uniquement) — début du groupe centré -->
    <!--
      En layout « list », la liste n'affiche que les noms : interligne et
      interlettrage n'ont aucun effet → grisés et non éditables. La taille reste
      éditable (elle pilote la taille du nom).
    -->
    <div
      class="order-6 h-12 basis-full items-center justify-between border-t border-separator px-4 sm:order-3 sm:flex sm:h-full sm:basis-auto sm:flex-shrink-0 sm:justify-start sm:gap-5 sm:border-t-0 sm:px-6"
      :class="mobilePanel === 'typo' ? 'flex' : 'hidden'"
    >
      <TypoInput
        :icon="Type"
        v-model="fontSize"
        :min="10"
        :max="160"
        :step="1"
        suffix="px"
      />
      <TypoInput
        :icon="ArrowUpDown"
        v-model="lineHeight"
        :min="0.8"
        :max="3"
        :step="0.1"
        :digits="1"
        :disabled="layout === 'list'"
      />
      <TypoInput
        :icon="ArrowLeftRight"
        v-model="letterSpacing"
        :min="-0.1"
        :max="0.3"
        :step="0.01"
        :digits="2"
        :disabled="layout === 'list'"
      />
    </div>

    <!-- Mobile : icônes qui déplient recherche et réglages typo. -->
    <div
      class="order-3 flex h-12 flex-shrink-0 items-center gap-1 px-2 sm:hidden"
    >
      <button
        type="button"
        class="flex size-9 items-center justify-center rounded-md transition-colors"
        :class="
          mobilePanel === 'search' || search
            ? 'bg-accent text-foreground'
            : 'text-muted-foreground'
        "
        :aria-label="t('toolbar.search')"
        :aria-expanded="mobilePanel === 'search'"
        @click="toggleMobilePanel('search')"
      >
        <Search class="size-4" :stroke-width="1.75" />
      </button>
      <button
        type="button"
        class="flex size-9 items-center justify-center rounded-md transition-colors"
        :class="
          mobilePanel === 'typo'
            ? 'bg-accent text-foreground'
            : 'text-muted-foreground'
        "
        :aria-label="t('toolbar.typography')"
        :aria-expanded="mobilePanel === 'typo'"
        @click="toggleMobilePanel('typo')"
      >
        <SlidersHorizontal class="size-4" :stroke-width="1.75" />
      </button>
    </div>

    <!-- 3 — Layout switch (fin du groupe centré) -->
    <div
      class="order-4 flex h-12 flex-shrink-0 items-center border-l border-separator px-3 sm:order-4 sm:h-full sm:border-l-0 sm:px-6"
    >
      <SegmentedControl v-model="layout" :options="layoutOptions" />
    </div>

    <!-- 1 — Search (ancré à gauche) -->
    <div
      class="order-6 h-12 min-w-0 basis-full items-center gap-2 border-t border-separator px-4 sm:order-2 sm:flex sm:h-full sm:flex-1 sm:basis-0 sm:border-t-0 sm:px-6"
      :class="mobilePanel === 'search' ? 'flex' : 'hidden'"
    >
      <Search
        class="size-3.5 flex-shrink-0 text-muted-foreground"
        :stroke-width="1.75"
      />
      <input
        ref="searchInput"
        v-model="search"
        type="search"
        :placeholder="t('toolbar.search')"
        class="w-full bg-transparent text-[13px] text-foreground outline-none placeholder:text-foreground-subtle"
      />
    </div>

    <!-- 4 — Compteur de familles (à gauche sur mobile, ancré à droite sur desktop) -->
    <div
      v-if="familiesStore.initialized"
      class="order-2 flex h-12 min-w-0 flex-1 items-center whitespace-nowrap px-4 text-[12px] tabular-nums text-muted-foreground sm:order-5 sm:h-full sm:basis-0 sm:justify-end sm:px-6"
    >
      {{
        t("toolbar.familyCount", familiesStore.total, {
          named: { n: familiesStore.total },
        })
      }}
    </div>
  </div>
</template>
