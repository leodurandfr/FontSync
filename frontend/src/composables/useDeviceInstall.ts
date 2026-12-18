import { ref, computed, toValue, type MaybeRefOrGetter } from "vue";
import { useI18n } from "vue-i18n";
import { apiFetch } from "@/lib/api";
import { deviceSupports } from "@/stores/devices";
import { useLocale } from "@/composables/useLocale";

// Forme exacte renvoyée par `GET /api/fonts/{id}/devices` — un statut par
// police. On peut suivre plusieurs polices à la fois (famille entière) : ces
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

export interface DeviceStatus {
  deviceId: string;
  deviceName: string;
  hostname: string;
  isOnline: boolean;
  installed: boolean;
  installedAt: string | null;
  // Agrégats sur les styles réellement installés sur cet appareil :
  // `active` — tous le sont ; `mixed` — certains seulement.
  active: boolean;
  mixed: boolean;
  // L'agent applique la désactivation (capacité `deactivate`) ; sinon l'API
  // la refuse (409) et l'interface la grise.
  canDeactivate: boolean;
}

export function mergeDeviceStatuses(
  perFont: RawDeviceStatus[][],
): DeviceStatus[] {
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

// Rythme de rafraîchissement du statut après une demande d'installation, en ms.
// L'installation n'est pas instantanée et ce n'est pas un défaut : le fichier
// est copié en quelques secondes, mais macOS 14+ ne le prend en compte qu'après
// avoir reconstruit son index de polices — quelques dizaines de secondes sur une
// grosse bibliothèque. Sans ces relances, l'appareil reste affiché « non
// installée » et l'utilisateur conclut à un échec.
const PENDING_DELAYS = [3_000, 10_000, 25_000, 45_000, 75_000];

/**
 * État d'installation d'une ou plusieurs polices sur chaque Mac, et actions
 * associées (installer, activer/désactiver). Partagé par la fenêtre
 * `DeviceInstallSheet` et le bloc « Sur vos Mac » de la fiche famille.
 */
export function useDeviceInstall(fontIds: MaybeRefOrGetter<string[]>) {
  const { t } = useI18n();
  const { dateLocale } = useLocale();

  const deviceStatuses = ref<DeviceStatus[]>([]);
  const devicesLoading = ref(false);
  const actionInProgress = ref<Set<string>>(new Set());
  // Appareils dont l'installation a été demandée et dont macOS n'a pas encore
  // fini de reconstruire son index (cf. `PENDING_DELAYS`).
  const reindexing = ref<Set<string>>(new Set());

  const isMultiFont = computed(() => toValue(fontIds).length > 1);
  const installedCount = computed(
    () => deviceStatuses.value.filter((s) => s.installed).length,
  );

  function formatDate(dateStr: string): string {
    return new Date(dateStr).toLocaleDateString(dateLocale.value, {
      day: "numeric",
      month: "short",
      year: "numeric",
    });
  }

  // Une seule ligne d'état par appareil.
  function statusLabel(status: DeviceStatus): string {
    if (status.installed) {
      // Active : la date d'installation suffit ; sinon l'état prime.
      if (status.active) {
        return status.installedAt
          ? t("deviceInstall.installedOn", {
              date: formatDate(status.installedAt),
            })
          : t("deviceInstall.present");
      }
      const state = status.mixed
        ? t("deviceInstall.disabledPartially")
        : t("deviceInstall.disabledHere");
      return status.installedAt
        ? `${state} · ${t("deviceInstall.installedOn", { date: formatDate(status.installedAt) })}`
        : state;
    }
    if (reindexing.value.has(status.deviceId))
      return t("deviceInstall.indexing");
    const base = isMultiFont.value
      ? t("deviceInstall.notInstalledMulti")
      : t("deviceInstall.notInstalledSingle");
    return status.isOnline ? base : `${base} · ${t("common.offline")}`;
  }

  async function fetchDeviceStatuses() {
    const ids = toValue(fontIds);
    if (ids.length === 0) return;
    devicesLoading.value = true;
    try {
      // Un appel par police (une famille entière peut en compter plusieurs) ;
      // même liste d'appareils partout, seul le statut d'installation varie.
      const responses = await Promise.all(
        ids.map((id) => apiFetch(`/api/fonts/${id}/devices`)),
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

  function markReindexing(deviceId: string, active: boolean) {
    const next = new Set(reindexing.value);
    if (active) next.add(deviceId);
    else next.delete(deviceId);
    reindexing.value = next;
  }

  function setInProgress(deviceId: string, active: boolean) {
    const next = new Set(actionInProgress.value);
    if (active) next.add(deviceId);
    else next.delete(deviceId);
    actionInProgress.value = next;
  }

  // Stop-gap B1 : le modèle de sync est un *miroir* (l'appareil pulle les fonts
  // du serveur selon `auto_pull`). « Installer » ne pousse donc pas une commande
  // ciblée : il déclenche un re-sync de l'appareil.
  async function handleInstall(deviceId: string) {
    const ids = toValue(fontIds);
    if (ids.length === 0) return;
    setInProgress(deviceId, true);
    try {
      // Un seul appel suffit : le re-sync récupère toutes les fonts manquantes.
      await apiFetch(`/api/fonts/${ids[0]}/install/${deviceId}`, {
        method: "POST",
      });
      markReindexing(deviceId, true);
      // On relance le statut jusqu'à ce que la réindexation ait abouti ; le
      // dernier passage lève l'indicateur, que la font soit apparue ou non.
      PENDING_DELAYS.forEach((delay, i) => {
        setTimeout(async () => {
          await fetchDeviceStatuses();
          const done =
            i === PENDING_DELAYS.length - 1 ||
            deviceStatuses.value.find((s) => s.deviceId === deviceId)
              ?.installed;
          if (done) markReindexing(deviceId, false);
        }, delay);
      });
    } catch (e) {
      console.error("Install error:", e);
      markReindexing(deviceId, false);
    } finally {
      setInProgress(deviceId, false);
    }
  }

  // La désactivation est un état désiré, posé côté serveur, que l'appareil
  // applique au prochain sync : pas besoin qu'il soit en ligne. Une famille
  // bascule d'un coup : un appel par style ; `409` (style non installé là)
  // n'est pas une erreur.
  async function handleToggleActive(deviceId: string, next: boolean) {
    setInProgress(deviceId, true);
    try {
      const action = next ? "activate" : "deactivate";
      const responses = await Promise.all(
        toValue(fontIds).map((id) =>
          apiFetch(`/api/fonts/${id}/${action}/${deviceId}`, {
            method: "POST",
          }),
        ),
      );
      const failed = responses.find((res) => !res.ok && res.status !== 409);
      if (failed) throw new Error(`HTTP ${failed.status}`);
      await fetchDeviceStatuses();
    } catch (e) {
      console.error("Toggle active error:", e);
    } finally {
      setInProgress(deviceId, false);
    }
  }

  return {
    deviceStatuses,
    devicesLoading,
    actionInProgress,
    reindexing,
    isMultiFont,
    installedCount,
    statusLabel,
    fetchDeviceStatuses,
    handleInstall,
    handleToggleActive,
  };
}
