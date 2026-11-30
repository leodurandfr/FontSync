<script setup lang="ts">
import { Heart } from "lucide-vue-next";
import { useI18n } from "vue-i18n";
import { cn } from "@/lib/utils";

/**
 * Cœur « J'aime » d'une famille. Plein (couleur de marque) quand la famille est
 * dans les « Polices aimées » du compte, contour sinon. Le parent décide de sa
 * visibilité (au survol seulement tant qu'elle n'est pas aimée).
 */
const props = defineProps<{ liked: boolean; class?: string }>();
defineEmits<{ toggle: [] }>();

const { t } = useI18n();
</script>

<template>
  <button
    type="button"
    :aria-pressed="liked"
    :aria-label="liked ? t('fonts.unlike') : t('fonts.like')"
    :title="liked ? t('fonts.unlike') : t('fonts.like')"
    :class="
      cn(
        'flex size-7 items-center justify-center rounded-md transition-[color,background-color,opacity] hover:bg-accent',
        liked ? 'text-brand' : 'text-muted-foreground hover:text-foreground',
        props.class,
      )
    "
    @click.prevent.stop="$emit('toggle')"
  >
    <Heart
      class="size-3.5 transition-transform active:scale-90"
      :stroke-width="1.5"
      :fill="liked ? 'currentColor' : 'none'"
    />
  </button>
</template>
