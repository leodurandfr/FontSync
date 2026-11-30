<script setup lang="ts">
import { ref, computed } from "vue";
import { Info, Monitor, Loader2 } from "lucide-vue-next";
import { useI18n } from "vue-i18n";
import { apiFetch } from "@/lib/api";
import { deviceSupports } from "@/stores/devices";
import { useLocale } from "@/composables/useLocale";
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

// Forme exacte renvoyée par `GET /api/fonts/{id}/devices` — un statut par
// police. Le sheet peut recevoir plusieurs `fontIds` (famille entière) : ces
// entrées sont agrégées par appareil en `DeviceStatus` ci-dessous.
interface RawDeviceStatus {
  deviceId: string;
  deviceName: string;
  hostname: string;
  isOnline: boolean;
  installed: boolean;
  localPath: string | null;
  installedAt: string | null;
  active: boolean;
  capabilities?: string[] | null;
}

interface DeviceStatus {
  deviceId: string;
  deviceName: string;
  hostname: string;
  isOnline: boolean;
  installed: boolean;
  installedAt: string | null;
  // Agrégats sur les styles de `fontIds` réellement installés sur cet
  // appareil : `active` — tous le sont ; `mixed` — certains seulement.
  active: boolean;
  mixed: boolean;
  // L'agent applique la désactivation (capacité `deactivate`) ; sinon l'API
  // la refuse (409) et l'interface la grise.
  canDeactivate: boolean;
}

function mergeDeviceStatuses(perFont: RawDeviceStatus[][]): DeviceStatus[] {
  const byDevice = new Map<string, RawDeviceStatus[]>();
  for (const statuses of perFont) {
    for (const status of statuses) {
      const entries = byDevice.get(status.deviceId) ?? [];
      entries.push(status);
      byDevice.set(status.deviceId, entries);
    }
  }
  const merged: DeviceStatus[] = [];
  for (const entries of byDevice.values()) {
    const first = entries[0];
    if (!first) continue;
    const installedEntries = entries.filter((e) => e.installed);
    const activeCount = installedEntries.filter((e) => e.active).length;
    // Le plus récent : peu importe quel style précis, seule la présence compte.
    const installedDates = installedEntries
      .map((e) => e.installedAt)
      .filter((d): d is string => d != null)
      .sort();
    merged.push({
      deviceId: first.deviceId,
      deviceName: first.deviceName,
      hostname: first.hostname,
      isOnline: first.isOnline,
      installed: installedEntries.length > 0,
      installedAt: installedDates[installedDates.length - 1] ?? null,
      active:
        installedEntries.length > 0 && activeCount === installedEntries.length,
      mixed: activeCount > 0 && activeCount < installedEntries.length,
      canDeactivate: deviceSupports(first, "deactivate"),
    });
  }
  return merged;
}

const props = defineProps<{
  fontIds: string[];
  triggerVariant?: "outline" | "ghost" | "icon";
  triggerLabel?: string;
}>();

const { t } = useI18n();
const { dateLocale } = useLocale();

const deviceStatuses = ref<DeviceStatus[]>([]);
const devicesLoading = ref(false);
const actionInProgress = ref<Set<string>>(new Set());
// Appareils dont l'installation a été demandée et dont macOS n'a pas encore fini
// de reconstruire son index (cf. `pendingDelays`).
const reindexing = ref<Set<string>>(new Set());

const isMultiFont = computed(() => props.fontIds.length > 1);

function formatDate(dateStr: string): string {
  return new Date(dateStr).toLocaleDateString(dateLocale.value, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

// Une seule ligne d'état par appareil (remplace l'ancien badge redondant).
function statusLabel(status: DeviceStatus): string {
  if (status.installed) {
    const state = status.active
      ? t("deviceInstall.present")
      : status.mixed
        ? t("deviceInstall.disabledPartially")
        : t("deviceInstall.disabledHere");
    return status.installedAt
      ? `${state} · ${t("deviceInstall.installedOn", { date: formatDate(status.installedAt) })}`
      : state;
  }
  if (reindexing.value.has(status.deviceId)) return t("deviceInstall.indexing");
  return isMultiFont.value
    ? t("deviceInstall.notInstalledMulti")
    : t("deviceInstall.notInstalledSingle");
}

async function fetchDeviceStatuses() {
  devicesLoading.value = true;
  try {
    // Un appel par police (une famille entière peut en compter plusieurs) ;
    // même liste d'appareils partout, seul le statut d'installation varie.
    const responses = await Promise.all(
      props.fontIds.map((id) => apiFetch(`/api/fonts/${id}/devices`)),
    );
    const perFont: RawDeviceStatus[][] = [];
    for (const res of responses) {
      if (res.ok) perFont.push(await res.json());
    }
    deviceStatuses.value = mergeDeviceStatuses(perFont);
  } catch (e) {
    console.error("Failed to fetch device statuses:", e);
  } finally {
    devicesLoading.value = false;
  }
}

// Rythme de rafraîchissement du statut après une demande d'installation, en ms.
// L'installation n'est pas instantanée et ce n'est pas un défaut : le fichier
// est copié en quelques secondes, mais macOS 14+ ne le prend en compte qu'après
// avoir reconstruit son index de polices — quelques dizaines de secondes sur une
// grosse bibliothèque. Sans ces relances (et sans le message qui les accompagne),
// l'appareil reste affiché « non installée » et l'utilisateur conclut à un échec.
const pendingDelays = [3_000, 10_000, 25_000, 45_000, 75_000];

function markReindexing(deviceId: string, active: boolean) {
  const next = new Set(reindexing.value);
  if (active) next.add(deviceId);
  else next.delete(deviceId);
  reindexing.value = next;
}

// Stop-gap B1 : le modèle de sync est un *miroir* (l'appareil pulle les fonts du
// serveur selon `auto_pull`). « Installer » ne pousse donc pas une commande
// ciblée : il déclenche un re-sync de l'appareil. La désinstallation sélective
// par appareil reste reportée au redesign « manifeste désiré » — l'activation,
// elle, n'en a pas besoin (cf. `handleToggleActive` ci-dessous).
async function handleInstall(deviceId: string) {
  actionInProgress.value = new Set([...actionInProgress.value, deviceId]);
  try {
    // Un seul appel suffit : le re-sync récupère toutes les fonts manquantes.
    await apiFetch(`/api/fonts/${props.fontIds[0]}/install/${deviceId}`, {
      method: "POST",
    });
    markReindexing(deviceId, true);
    // On relance le statut jusqu'à ce que la réindexation ait abouti ; le dernier
    // passage lève l'indicateur, que la font soit apparue ou non (au-delà, c'est
    // un vrai problème et non plus un simple délai).
    pendingDelays.forEach((delay, i) => {
      setTimeout(async () => {
        await fetchDeviceStatuses();
        const done =
          i === pendingDelays.length - 1 ||
          deviceStatuses.value.find((s) => s.deviceId === deviceId)?.installed;
        if (done) markReindexing(deviceId, false);
      }, delay);
    });
  } catch (e) {
    console.error("Install error:", e);
    markReindexing(deviceId, false);
  } finally {
    const next = new Set(actionInProgress.value);
    next.delete(deviceId);
    actionInProgress.value = next;
  }
}

// Contrairement à Installer, la désactivation ne dépend pas de l'appareil en
// ligne tout de suite : c'est un état désiré, posé côté serveur, que
// l'appareil applique au prochain sync (`WatchPaths`, signal SSE ou
// `StartInterval`) — bloquer le geste jusque-là n'apporterait rien.
//
// Une famille entière (`fontIds.length > 1`) bascule d'un coup : un appel par
// style, sur l'appareil choisi. `409` (style non installé là) n'est pas une
// erreur — rien à activer/désactiver pour lui, les autres styles suffisent.
async function handleToggleActive(deviceId: string, next: boolean) {
  actionInProgress.value = new Set([...actionInProgress.value, deviceId]);
  try {
    const action = next ? "activate" : "deactivate";
    const responses = await Promise.all(
      props.fontIds.map((id) =>
        apiFetch(`/api/fonts/${id}/${action}/${deviceId}`, { method: "POST" }),
      ),
    );
    const failed = responses.find((res) => !res.ok && res.status !== 409);
    if (failed) throw new Error(`HTTP ${failed.status}`);
    await fetchDeviceStatuses();
  } catch (e) {
    console.error("Toggle active error:", e);
  } finally {
    const nextSet = new Set(actionInProgress.value);
    nextSet.delete(deviceId);
    actionInProgress.value = nextSet;
  }
}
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
              <!-- macOS 14+ n'indexe pas immédiatement : le dire, sinon l'attente
                   normale passe pour un échec. -->
              <p
                v-if="!status.installed && reindexing.has(status.deviceId)"
                class="mt-1 text-[11px] leading-4 text-foreground-subtle"
              >
                {{ t("deviceInstall.indexingHint") }}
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
