<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { Loader2, RotateCcw } from "lucide-vue-next";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useFamilyCurationStore } from "@/stores/familyCuration";
import type { FamilyMember, FontFamily } from "@/types/api";

/**
 * Une famille dépliée dans « Manage › Familles » : la renommer, renommer ou
 * déplacer ses styles, en sortir un, ou la rendre au regroupement automatique.
 */
const props = defineProps<{ family: FontFamily }>();

const { t } = useI18n();
const store = useFamilyCurationStore();

const detail = computed(() => store.details[props.family.id]);
const loading = ref(false);

onMounted(async () => {
  if (detail.value) return;
  loading.value = true;
  try {
    await store.fetchDetail(props.family.id);
  } finally {
    loading.value = false;
  }
});

// ---------- Nom de la famille ----------

const familyName = ref(props.family.name);

async function saveName() {
  const name = familyName.value.trim();
  if (!name || name === props.family.name) return;
  await store.rename(props.family.id, name).catch(() => undefined);
}

// ---------- Actions sur un style ----------

type Mode = "rename" | "move" | "extract";
const editing = ref<{ fontId: string; mode: Mode } | null>(null);
const draft = ref("");
const targets = ref<FontFamily[]>([]);

function styleLabel(m: FamilyMember): string {
  return (
    m.styleNameOverride || m.subfamilyName || m.fullName || m.originalFilename
  );
}

function isEditing(m: FamilyMember, mode: Mode): boolean {
  return editing.value?.fontId === m.fontId && editing.value.mode === mode;
}

async function open(m: FamilyMember, mode: Mode) {
  if (isEditing(m, mode)) {
    editing.value = null;
    return;
  }
  editing.value = { fontId: m.fontId, mode };
  if (mode === "rename") draft.value = styleLabel(m);
  else if (mode === "extract")
    draft.value = m.fullName ?? `${props.family.name} ${styleLabel(m)}`;
  else {
    draft.value = "";
    await searchTargets();
  }
}

async function searchTargets() {
  const found = await store.searchFamilies(draft.value).catch(() => []);
  targets.value = found.filter((f) => f.id !== props.family.id);
}

async function confirmRename(m: FamilyMember) {
  const value = draft.value.trim();
  await store
    .setStyleName(props.family.id, m.fontId, value || null)
    .catch(() => undefined);
  editing.value = null;
}

async function confirmExtract(m: FamilyMember) {
  await store
    .extract(props.family.id, m.fontId, draft.value.trim() || undefined)
    .catch(() => undefined);
  editing.value = null;
}

async function moveTo(m: FamilyMember, target: FontFamily) {
  await store.moveFonts(target.id, [m.fontId]).catch(() => undefined);
  editing.value = null;
}

async function resetFamily() {
  await store.reset(props.family.id).catch(() => undefined);
}
</script>

<template>
  <div class="space-y-4 border-t border-separator px-3 pb-4 pt-3">
    <form class="flex items-center gap-2" @submit.prevent="saveName">
      <Input
        v-model="familyName"
        class="h-8 text-[13px]"
        :aria-label="t('curation.familyName')"
      />
      <Button
        type="submit"
        size="sm"
        variant="outline"
        :disabled="
          store.busy || !familyName.trim() || familyName.trim() === family.name
        "
      >
        {{ t("curation.renameFamily") }}
      </Button>
      <Button
        v-if="!family.isAutoGrouped"
        type="button"
        size="sm"
        variant="ghost"
        :disabled="store.busy"
        :title="t('curation.resetHint')"
        @click="resetFamily"
      >
        <RotateCcw class="mr-1.5 size-3.5" />
        {{ t("curation.reset") }}
      </Button>
    </form>

    <div v-if="loading" class="flex justify-center py-3">
      <Loader2 class="size-4 animate-spin text-muted-foreground" />
    </div>

    <ul v-else-if="detail" class="space-y-1">
      <li
        v-for="m in detail.members"
        :key="m.fontId"
        class="rounded-md px-2 py-1.5 hover:bg-muted/40"
        data-testid="family-style"
      >
        <div class="flex items-center justify-between gap-3">
          <div class="min-w-0 text-[13px]">
            <span class="font-medium">{{ styleLabel(m) }}</span>
            <span
              v-if="m.styleNameOverride && m.subfamilyName"
              class="ml-2 text-xs text-muted-foreground"
              >{{ t("curation.inFile", { name: m.subfamilyName }) }}</span
            >
            <span
              v-if="m.isVariable && !/variable/i.test(styleLabel(m))"
              class="ml-2 text-xs text-muted-foreground"
              >{{ t("curation.variable") }}</span
            >
            <p class="truncate text-xs text-foreground-subtle">
              {{ m.originalFilename }}
            </p>
          </div>
          <div class="flex shrink-0 gap-1">
            <Button
              size="sm"
              variant="ghost"
              :disabled="store.busy"
              @click="open(m, 'rename')"
              >{{ t("curation.renameStyle") }}</Button
            >
            <Button
              size="sm"
              variant="ghost"
              :disabled="store.busy"
              @click="open(m, 'move')"
              >{{ t("curation.move") }}</Button
            >
            <Button
              v-if="detail.members.length > 1"
              size="sm"
              variant="ghost"
              :disabled="store.busy"
              @click="open(m, 'extract')"
              >{{ t("curation.extract") }}</Button
            >
          </div>
        </div>

        <form
          v-if="isEditing(m, 'rename')"
          class="mt-2 flex items-center gap-2"
          @submit.prevent="confirmRename(m)"
        >
          <Input
            v-model="draft"
            class="h-8 text-[13px]"
            :placeholder="m.subfamilyName ?? ''"
          />
          <Button type="submit" size="sm" :disabled="store.busy">{{
            t("curation.save")
          }}</Button>
        </form>

        <form
          v-else-if="isEditing(m, 'extract')"
          class="mt-2 flex items-center gap-2"
          @submit.prevent="confirmExtract(m)"
        >
          <Input
            v-model="draft"
            class="h-8 text-[13px]"
            :aria-label="t('curation.newFamilyName')"
          />
          <Button type="submit" size="sm" :disabled="store.busy">{{
            t("curation.extractConfirm")
          }}</Button>
        </form>

        <div v-else-if="isEditing(m, 'move')" class="mt-2 space-y-1">
          <Input
            v-model="draft"
            class="h-8 text-[13px]"
            :placeholder="t('curation.moveSearch')"
            @input="searchTargets"
          />
          <button
            v-for="target in targets"
            :key="target.id"
            type="button"
            class="flex w-full items-center justify-between rounded-md px-2 py-1 text-left text-[13px] hover:bg-accent"
            :disabled="store.busy"
            @click="moveTo(m, target)"
          >
            <span class="truncate">{{ target.name }}</span>
            <span class="text-xs text-muted-foreground">{{
              t("curation.styles", { n: target.styleCount })
            }}</span>
          </button>
        </div>
      </li>
    </ul>
  </div>
</template>
