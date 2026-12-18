<script setup lang="ts">
import { RouterLink } from "vue-router";
import { useI18n } from "vue-i18n";

/**
 * Lien texte « Détails » vers la fiche d'une police : gris au repos,
 * contrasté au survol, sans habillage de bouton.
 */
defineProps<{ fontId: string }>();

const { t } = useI18n();
</script>

<template>
  <RouterLink
    :to="{ name: 'font-detail', params: { id: fontId } }"
    :aria-label="t('fontDetail.openDetails')"
    class="ml-1 inline-flex h-7 items-center px-1 text-[12px] font-medium text-muted-foreground transition-colors hover:text-foreground focus-visible:text-foreground focus-visible:outline-none"
    @click.stop
  >
    {{ t("fonts.details") }}
  </RouterLink>
</template>
