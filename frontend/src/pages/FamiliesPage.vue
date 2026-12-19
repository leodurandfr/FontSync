<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { ChevronRight, Layers, Loader2, Search, X } from "lucide-vue-next";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Panel } from "@/components/ui/panel";
import { SectionLabel } from "@/components/ui/section-label";
import { Skeleton } from "@/components/ui/skeleton";
import FamilyEditor from "@/components/families/FamilyEditor.vue";
import FamilyNamePreview from "@/components/families/FamilyNamePreview.vue";
import { useFamilyCurationStore } from "@/stores/familyCuration";
import type { FamilySuggestion } from "@/types/api";

const { t } = useI18n();
const store = useFamilyCurationStore();

onMounted(() => {
  store.fetchSuggestions();
  store.fetchFamilies();
});

let searchTimer: ReturnType<typeof setTimeout> | undefined;
watch(
  () => store.search,
  () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => store.fetchFamilies(), 250);
  },
);

const expanded = ref<Set<string>>(new Set());
function toggleExpanded(id: string) {
  const next = new Set(expanded.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expanded.value = next;
}

// ---------- Suggestions ----------

const applying = ref<string | null>(null);

async function apply(s: FamilySuggestion) {
  applying.value = s.key;
  try {
    await store.applySuggestion(s);
  } catch {
    // `store.error` l'affiche.
  } finally {
    applying.value = null;
  }
}

// ---------- Fusion de la sélection ----------

const targetId = ref<string | null>(null);
const mergeName = ref("");

watch(
  () => store.selectedFamilies.map((f) => f.id).join(),
  () => {
    const picked = store.selectedFamilies;
    if (!picked.some((f) => f.id === targetId.value)) {
      const biggest = [...picked].sort(
        (a, b) => b.styleCount - a.styleCount,
      )[0];
      targetId.value = biggest?.id ?? null;
      mergeName.value = biggest?.name ?? "";
    }
  },
);

function pickTarget(id: string) {
  targetId.value = id;
  mergeName.value = store.selectedFamilies.find((f) => f.id === id)?.name ?? "";
}

const canMerge = computed(
  () =>
    store.selectedFamilies.length >= 2 &&
    !!targetId.value &&
    !!mergeName.value.trim() &&
    !store.busy,
);

async function mergeSelection() {
  if (!canMerge.value || !targetId.value) return;
  await store
    .merge(
      store.selectedFamilies.map((f) => f.id),
      targetId.value,
      mergeName.value.trim(),
    )
    .catch(() => undefined);
}
</script>

<template>
  <div class="scrollbar-thin h-full overflow-y-auto">
    <div class="mx-auto max-w-4xl space-y-8 px-4 pb-8 pt-14 sm:px-8 sm:py-10">
      <header>
        <h1 class="text-3xl font-semibold tracking-tight">
          {{ t("curation.title") }}
        </h1>
        <p class="mt-2 text-[13px] text-muted-foreground">
          {{ t("curation.subtitle") }}
        </p>
      </header>

      <p
        v-if="store.error"
        class="text-[13px] text-destructive"
        data-testid="curation-error"
      >
        {{ store.error }}
      </p>

      <!-- Suggestions -->
      <section>
        <SectionLabel class="mb-3">{{
          t("curation.suggestions")
        }}</SectionLabel>
        <div v-if="store.loadingSuggestions" class="space-y-2">
          <Skeleton v-for="i in 2" :key="i" class="h-24 w-full rounded-lg" />
        </div>
        <p
          v-else-if="store.suggestions.length === 0"
          class="rounded-lg border border-dashed border-separator p-6 text-center text-[13px] text-muted-foreground"
        >
          {{ t("curation.noSuggestions") }}
        </p>
        <div v-else class="space-y-2">
          <Panel
            v-for="s in store.suggestions"
            :key="s.key"
            class="space-y-3 p-4"
            data-testid="suggestion"
          >
            <div class="flex items-start justify-between gap-4">
              <div class="min-w-0 space-y-1">
                <p class="text-[13px] font-medium">
                  {{ t("curation.mergeInto", { name: s.targetName }) }}
                </p>
                <p class="text-xs text-muted-foreground">
                  {{ t("curation.reasonStyle") }}
                </p>
              </div>
              <div class="flex shrink-0 gap-2">
                <Button
                  variant="ghost"
                  size="sm"
                  :disabled="store.busy"
                  @click="store.dismissSuggestion(s.key).catch(() => {})"
                  >{{ t("curation.dismiss") }}</Button
                >
                <Button size="sm" :disabled="store.busy" @click="apply(s)">
                  <Loader2
                    v-if="applying === s.key"
                    class="mr-1.5 size-3.5 animate-spin"
                  />
                  {{ t("curation.merge") }}
                </Button>
              </div>
            </div>
            <ul class="space-y-1">
              <li
                v-for="f in s.families"
                :key="f.id"
                class="flex items-center justify-between gap-3 text-[15px]"
              >
                <FamilyNamePreview :name="f.name" :font-id="f.previewFontId" />
                <span class="flex shrink-0 items-center gap-2">
                  <span class="text-xs text-muted-foreground">{{
                    t("curation.styles", { n: f.styleCount })
                  }}</span>
                </span>
              </li>
            </ul>
          </Panel>
        </div>
      </section>

      <!-- Toutes les familles -->
      <section class="space-y-3">
        <SectionLabel>{{ t("curation.allFamilies") }}</SectionLabel>
        <div class="relative">
          <Search
            class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          />
          <Input
            v-model="store.search"
            class="h-9 pl-8 text-[13px]"
            :placeholder="t('curation.search')"
          />
        </div>

        <div v-if="store.loadingFamilies" class="space-y-2">
          <Skeleton v-for="i in 6" :key="i" class="h-11 w-full rounded-lg" />
        </div>
        <div v-else class="space-y-1">
          <div
            v-for="f in store.families"
            :key="f.id"
            class="rounded-lg border border-separator"
            data-testid="family-row"
          >
            <div class="flex items-center gap-3 px-3 py-2">
              <Checkbox
                class="size-[18px] rounded-[5px] border-[1.5px] border-muted-foreground data-[state=checked]:border-brand data-[state=checked]:bg-brand data-[state=checked]:text-white"
                :model-value="store.selected.has(f.id)"
                :aria-label="f.name"
                @update:model-value="store.toggleSelected(f)"
              />
              <button
                type="button"
                class="flex min-w-0 flex-1 items-center gap-2 text-left text-[15px]"
                @click="toggleExpanded(f.id)"
              >
                <ChevronRight
                  class="size-3.5 shrink-0 text-muted-foreground transition-transform"
                  :class="expanded.has(f.id) ? 'rotate-90' : ''"
                />
                <FamilyNamePreview
                  :name="f.name"
                  :font-id="f.previewFont?.id ?? null"
                />
              </button>
              <Badge v-if="!f.isAutoGrouped" variant="secondary">{{
                t("curation.manual")
              }}</Badge>
              <span class="shrink-0 text-xs text-muted-foreground">{{
                t("curation.styles", { n: f.styleCount })
              }}</span>
            </div>
            <FamilyEditor v-if="expanded.has(f.id)" :family="f" />
          </div>
          <p
            v-if="store.total > store.families.length"
            class="pt-2 text-center text-xs text-muted-foreground"
          >
            {{
              t("curation.showing", {
                shown: store.families.length,
                total: store.total,
              })
            }}
          </p>
        </div>
        <!--
          Barre de fusion collée en bas de la zone visible, et posée en fin de
          liste dans le flux : la cocher ne décale aucune ligne au-dessus.
        -->
        <Panel
          v-if="store.selectedFamilies.length > 0"
          class="sticky bottom-4 z-20 space-y-3 p-3 shadow-xl"
          data-testid="merge-panel"
        >
          <div class="flex items-start gap-3">
            <div class="min-w-0 flex-1 space-y-2">
              <p class="text-[13px] font-medium">
                {{
                  t("curation.selected", { n: store.selectedFamilies.length })
                }}
                <span class="ml-1 font-normal text-muted-foreground">{{
                  store.selectedFamilies.length >= 2
                    ? t("curation.keepWhich")
                    : t("curation.selectMore")
                }}</span>
              </p>
              <div
                v-if="store.selectedFamilies.length >= 2"
                class="scrollbar-thin flex max-h-[4.5rem] flex-wrap gap-1.5 overflow-y-auto"
              >
                <Button
                  v-for="f in store.selectedFamilies"
                  :key="f.id"
                  size="sm"
                  class="h-7"
                  :variant="targetId === f.id ? 'default' : 'outline'"
                  @click="pickTarget(f.id)"
                  >{{ f.name }}</Button
                >
              </div>
            </div>
            <Button
              variant="ghost"
              size="sm"
              class="-mr-1 -mt-1 shrink-0"
              @click="store.clearSelection()"
            >
              <X class="mr-1 size-3.5" />{{ t("curation.clear") }}
            </Button>
          </div>
          <form
            v-if="store.selectedFamilies.length >= 2"
            class="flex gap-2"
            @submit.prevent="mergeSelection"
          >
            <Input
              v-model="mergeName"
              class="h-8 text-[13px]"
              :aria-label="t('curation.familyName')"
            />
            <Button type="submit" size="sm" :disabled="!canMerge">
              <Layers class="mr-1.5 size-3.5" />
              {{
                t("curation.mergeSelection", {
                  n: store.selectedFamilies.length,
                })
              }}
            </Button>
          </form>
        </Panel>
      </section>
    </div>
  </div>
</template>
