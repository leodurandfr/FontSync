<script setup lang="ts">
import { watch } from "vue";
import { Loader2, Monitor } from "lucide-vue-next";
import { useI18n } from "vue-i18n";
import { useDeviceInstall } from "@/composables/useDeviceInstall";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * Bloc « Sur vos Mac » de la fiche famille : l'état de la famille sur chaque
 * appareil, avec une seule commande par ligne, toujours au même endroit —
 * interrupteur une fois installée, « Installer » sinon (grisé hors ligne,
 * avec la raison au survol), indicateur pendant l'installation.
 */
const props = defineProps<{ fontIds: string[] }>();

const { t } = useI18n();

const {
  deviceStatuses,
  devicesLoading,
  actionInProgress,
  reindexing,
  installedCount,
  statusLabel,
  fetchDeviceStatuses,
  handleInstall,
  handleToggleActive,
} = useDeviceInstall(() => props.fontIds);

// Rechargé quand la famille change (navigation d'une fiche à l'autre).
watch(
  () => props.fontIds.join(","),
  () => fetchDeviceStatuses(),
  { immediate: true },
);
</script>

<template>
  <section class="rounded-panel bg-card px-4 pb-2 pt-4">
    <div class="mb-1 flex items-baseline justify-between">
      <h2 class="text-[12px] font-semibold">
        {{ t("fontDetail.onYourMacs") }}
      </h2>
      <span
        v-if="deviceStatuses.length > 0"
        class="text-[11px] tabular-nums text-muted-foreground"
      >
        {{
          t("fontDetail.installedCount", {
            n: installedCount,
            total: deviceStatuses.length,
          })
        }}
      </span>
    </div>

    <div v-if="devicesLoading && deviceStatuses.length === 0" class="py-2">
      <div v-for="i in 2" :key="i" class="flex items-center gap-3 py-2">
        <Skeleton class="size-[30px] rounded-md" />
        <div class="flex-1 space-y-1.5">
          <Skeleton class="h-3 w-28" />
          <Skeleton class="h-3 w-20" />
        </div>
      </div>
    </div>

    <p
      v-else-if="deviceStatuses.length === 0"
      class="py-3 text-[12px] text-muted-foreground"
    >
      {{ t("deviceInstall.none") }}
    </p>

    <ul v-else>
      <li
        v-for="status in deviceStatuses"
        :key="status.deviceId"
        class="flex items-center gap-2.5 py-2"
      >
        <span
          class="relative flex size-[30px] flex-shrink-0 items-center justify-center rounded-md bg-secondary text-muted-foreground"
        >
          <Monitor class="size-[15px]" :stroke-width="1.5" />
          <span
            class="absolute -bottom-0.5 -right-0.5 size-2 rounded-full ring-2 ring-card"
            :class="status.isOnline ? 'bg-green-500' : 'bg-foreground-subtle'"
            :title="
              status.isOnline ? t('common.connected') : t('common.offline')
            "
          />
        </span>
        <div class="min-w-0 flex-1">
          <p class="truncate text-[12px] font-medium leading-5">
            {{ status.deviceName }}
          </p>
          <p class="truncate text-[11px] leading-4 text-muted-foreground">
            {{ statusLabel(status) }}
          </p>
        </div>
        <div class="flex w-[72px] flex-shrink-0 justify-end">
          <Loader2
            v-if="
              actionInProgress.has(status.deviceId) ||
              reindexing.has(status.deviceId)
            "
            class="size-3.5 animate-spin text-muted-foreground"
            :aria-label="t('deviceInstall.indexing')"
          />
          <!-- Réactiver reste permis à un agent ancien ; désactiver, non. -->
          <Switch
            v-else-if="status.installed"
            :model-value="status.active"
            :disabled="status.active && !status.canDeactivate"
            :title="
              status.canDeactivate
                ? t('deviceInstall.toggleActive')
                : t('devices.agentTooOldAction')
            "
            :aria-label="t('deviceInstall.toggleActive')"
            @update:model-value="handleToggleActive(status.deviceId, $event)"
          />
          <!-- Le survol d'un bouton désactivé n'affiche pas son `title` partout :
               la raison est portée par l'enveloppe. -->
          <span
            v-else
            :title="status.isOnline ? undefined : t('fontDetail.offlineHint')"
          >
            <Button
              size="sm"
              :variant="status.isOnline ? 'default' : 'secondary'"
              class="h-[26px] px-2.5 text-[12px]"
              :disabled="!status.isOnline"
              @click="handleInstall(status.deviceId)"
            >
              {{ t("common.install") }}
            </Button>
          </span>
        </div>
      </li>
    </ul>
  </section>
</template>
