<script setup lang="ts">
import { Info, Monitor, Loader2 } from "lucide-vue-next";
import { useI18n } from "vue-i18n";
import { useDeviceInstall } from "@/composables/useDeviceInstall";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";

// La logique (statuts agrégés par appareil, installer, activer) vit dans
// `useDeviceInstall`, partagée avec le bloc « Sur vos Mac » de la fiche.
const props = defineProps<{
  fontIds: string[];
  triggerVariant?: "outline" | "ghost" | "icon";
  triggerLabel?: string;
}>();

const { t } = useI18n();

const {
  deviceStatuses,
  devicesLoading,
  actionInProgress,
  reindexing,
  isMultiFont,
  statusLabel,
  fetchDeviceStatuses,
  handleInstall,
  handleToggleActive,
} = useDeviceInstall(() => props.fontIds);
</script>

<template>
  <Sheet>
    <SheetTrigger as-child>
      <Button
        v-if="triggerVariant === 'icon'"
        variant="ghost"
        size="icon-sm"
        class="size-7 text-muted-foreground hover:text-foreground"
        @click.prevent.stop="fetchDeviceStatuses"
      >
        <Monitor class="size-3.5" :stroke-width="1.5" />
      </Button>
      <Button
        v-else
        :variant="triggerVariant ?? 'outline'"
        @click="fetchDeviceStatuses"
      >
        <Monitor class="mr-2 h-4 w-4" />
        {{ triggerLabel ?? t("deviceInstall.devices") }}
      </Button>
    </SheetTrigger>
    <SheetContent>
      <SheetHeader>
        <SheetTitle>{{ t("deviceInstall.title") }}</SheetTitle>
        <SheetDescription>
          {{
            isMultiFont
              ? t("deviceInstall.descMulti", { n: fontIds.length })
              : t("deviceInstall.descSingle")
          }}
        </SheetDescription>
      </SheetHeader>

      <div class="scrollbar-thin flex-1 overflow-y-auto px-5 py-5">
        <!-- Loading -->
        <div
          v-if="devicesLoading && deviceStatuses.length === 0"
          class="divide-y divide-separator overflow-hidden rounded-panel border border-panel-border"
        >
          <div v-for="i in 2" :key="i" class="flex items-center gap-3 p-4">
            <Skeleton class="size-8 rounded-md" />
            <div class="flex-1 space-y-1.5">
              <Skeleton class="h-3 w-32" />
              <Skeleton class="h-3 w-20" />
            </div>
          </div>
        </div>

        <!-- Empty -->
        <div
          v-else-if="deviceStatuses.length === 0"
          class="flex flex-col items-center gap-2 rounded-panel border border-dashed border-panel-border px-6 py-10 text-center"
        >
          <Monitor class="size-5 text-foreground-subtle" :stroke-width="1.5" />
          <p class="text-[13px] text-muted-foreground">
            {{ t("deviceInstall.none") }}
          </p>
        </div>

        <!-- Device list : une ligne par Mac, statut à gauche, action à droite. -->
        <ul
          v-else
          class="divide-y divide-separator overflow-hidden rounded-panel border border-panel-border"
        >
          <li
            v-for="status in deviceStatuses"
            :key="status.deviceId"
            class="flex items-center gap-3 px-4 py-3.5"
          >
            <div
              class="relative flex size-8 flex-shrink-0 items-center justify-center rounded-md bg-muted text-muted-foreground"
            >
              <Monitor class="size-4" :stroke-width="1.5" />
              <span
                class="absolute -right-0.5 -bottom-0.5 size-2.5 rounded-full border-2 border-card"
                :class="
                  status.isOnline ? 'bg-green-500' : 'bg-muted-foreground/40'
                "
                :title="
                  status.isOnline ? t('common.connected') : t('common.offline')
                "
              />
            </div>

            <div class="min-w-0 flex-1">
              <p class="truncate text-[13px] font-medium leading-5">
                {{ status.deviceName }}
              </p>
              <p class="truncate text-[11px] leading-4 text-muted-foreground">
                {{ statusLabel(status) }}
              </p>
            </div>

            <div class="flex flex-shrink-0 items-center gap-2">
              <Loader2
                v-if="
                  actionInProgress.has(status.deviceId) ||
                  reindexing.has(status.deviceId)
                "
                class="size-3.5 animate-spin text-muted-foreground"
              />
              <!-- Réactiver reste permis à un agent ancien ; désactiver,
                   non : il ne l'appliquerait pas (409, B-32). -->
              <Switch
                v-if="status.installed"
                :model-value="status.active"
                :disabled="
                  actionInProgress.has(status.deviceId) ||
                  (status.active && !status.canDeactivate)
                "
                :title="
                  status.canDeactivate
                    ? t('deviceInstall.toggleActive')
                    : t('devices.agentTooOldAction')
                "
                :aria-label="t('deviceInstall.toggleActive')"
                @update:model-value="
                  handleToggleActive(status.deviceId, $event)
                "
              />
              <Button
                v-else
                size="sm"
                variant="outline"
                class="h-7 px-2.5 text-[12px]"
                :disabled="
                  !status.isOnline ||
                  actionInProgress.has(status.deviceId) ||
                  reindexing.has(status.deviceId)
                "
                @click="handleInstall(status.deviceId)"
              >
                {{ t("common.install") }}
              </Button>
            </div>
          </li>
        </ul>

        <!-- Note : sémantique miroir (stop-gap B1). -->
        <p
          class="mt-4 flex gap-2 text-[11px] leading-relaxed text-foreground-subtle"
        >
          <Info class="mt-px size-3.5 flex-shrink-0" :stroke-width="1.5" />
          <span>{{ t("deviceInstall.mirrorNote") }}</span>
        </p>
      </div>
    </SheetContent>
  </Sheet>
</template>
