<script setup lang="ts">
import type { HTMLAttributes } from "vue"
import { cn } from "@/lib/utils"

const props = defineProps<{ class?: HTMLAttributes["class"] }>()
</script>

<template>
  <div
    data-slot="sheet-header"
    :class="cn('flex flex-shrink-0 flex-col gap-1 border-b border-separator px-5 pt-4 pb-4 pr-12', props.class)"
  >
    <slot />
  </div>
</template>
