<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from "vue";
import { useFontPreview } from "@/composables/useFontPreview";

/** Nom d'une famille écrit dans sa propre police (repli système tant qu'elle charge). */
const props = defineProps<{ name: string; fontId: string | null }>();

const { getFontFamily, isFontReady, preload, release } = useFontPreview();

onMounted(() => {
  if (props.fontId) preload(props.fontId);
});
onBeforeUnmount(() => {
  if (props.fontId) release(props.fontId);
});

const style = computed(() =>
  props.fontId && isFontReady(props.fontId)
    ? { fontFamily: `'${getFontFamily(props.fontId)}', sans-serif` }
    : undefined,
);
</script>

<template>
  <span class="truncate" :style="style">{{ name }}</span>
</template>
