<script setup lang="ts">
import type { HTMLAttributes } from "vue"
import { cn } from "@/lib/utils"

const props = defineProps<{ class?: HTMLAttributes["class"] }>()
</script>

<template>
  <div
    data-slot="sheet-footer"
    :class="cn('mt-auto flex flex-shrink-0 flex-col gap-2 border-t border-separator px-5 py-4', props.class)
    "
  >
    <slot />
  </div>
</template>
