<script setup lang="ts">
import { RouterLink } from "vue-router";
import { useI18n } from "vue-i18n";

/**
 * Bouton texte « Détails » vers la fiche d'une police : plus visible qu'une
 * simple flèche pour une action aussi centrale.
 */
defineProps<{ fontId: string }>();

const { t } = useI18n();
</script>

<template>
  <RouterLink
    :to="{ name: 'font-detail', params: { id: fontId } }"
    :aria-label="t('fontDetail.openDetails')"
    class="ml-1 inline-flex h-7 items-center rounded-md border border-panel-border bg-card px-2.5 text-[11px] font-medium text-foreground transition-colors hover:bg-accent hover:text-accent-foreground"
    @click.stop
  >
    {{ t("fonts.details") }}
  </RouterLink>
</template>
