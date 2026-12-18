import { ref } from "vue";
import { apiFetch } from "@/lib/api";
import type { SystemInfo } from "@/types/api";

/**
 * Version du serveur, et mise à jour à la demande.
 *
 * La subtilité est dans l'attente. Mettre à jour fait **recréer le conteneur
 * qui est en train de répondre** : la requête peut mourir sans réponse, et un
 * échec réseau est ici le signe normal que ça marche. On ne juge donc pas sur
 * la réponse mais sur le retour de `/health`, puis on relit la version pour
 * dire si elle a bougé — sans quoi l'utilisateur n'a aucun moyen de savoir si
 * le serveur était déjà à jour.
 */

const HEALTH_POLL_MS = 2000;
const HEALTH_TIMEOUT_MS = 180_000;
const GATEWAY_STATUSES = new Set([502, 503, 504]);
// Laisse le temps de lire « Serveur mis à jour — version … » avant de recharger.
const RELOAD_DELAY_MS = 1500;

export type UpdateState =
  "idle" | "requesting" | "restarting" | "done" | "error";

export function useServerUpdate(options: { reload?: () => void } = {}) {
  // L'onglet garde le code chargé à son ouverture : après une nouvelle version,
  // on le recharge pour que l'interface suive le serveur (sinon l'ancien code
  // continue de tourner jusqu'au prochain rechargement manuel).
  const reload = options.reload ?? (() => window.location.reload());
  const info = ref<SystemInfo | null>(null);
  const state = ref<UpdateState>("idle");
  const error = ref<string | null>(null);
  /** Vrai quand le serveur est revenu sur la même version : rien à mettre à jour. */
  const alreadyUpToDate = ref(false);

  async function fetchInfo(): Promise<SystemInfo | null> {
    try {
      const res = await apiFetch("/api/system/info");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      info.value = (await res.json()) as SystemInfo;
      return info.value;
    } catch {
      // Réglages secondaires : un échec ici ne doit pas casser la page.
      return null;
    }
  }

  function sleep(ms: number) {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }

  /** Attend que `/health` réponde à nouveau. `/health` est public : pas de token. */
  async function waitForRestart(): Promise<boolean> {
    const deadline = Date.now() + HEALTH_TIMEOUT_MS;
    while (Date.now() < deadline) {
      await sleep(HEALTH_POLL_MS);
      try {
        const res = await fetch("/health", { cache: "no-store" });
        if (res.ok) return true;
      } catch {
        // Serveur en cours de remplacement : c'est attendu, on repasse.
      }
    }
    return false;
  }

  async function update() {
    error.value = null;
    alreadyUpToDate.value = false;
    const before = info.value?.version ?? null;
    state.value = "requesting";

    try {
      const res = await apiFetch("/api/system/update", { method: "POST" });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        // Derrière un proxy (tunnel Cloudflare, sidecar), la coupure due au
        // remplacement du conteneur n'arrive pas en erreur réseau mais en
        // 502/503/504 produit par le proxy lui-même : sans le `detail` JSON
        // de FontSync, c'est le redémarrage attendu, pas un échec. Une vraie
        // erreur du serveur (Watchtower qui refuse…) porte toujours `detail`.
        if (GATEWAY_STATUSES.has(res.status) && !body?.detail) {
          throw new TypeError(`gateway ${res.status}`);
        }
        throw new Error(body?.detail ?? `HTTP ${res.status}`);
      }
    } catch (e) {
      // Une requête coupée n'est pas un échec : le conteneur a pu être recréé
      // avant de répondre. On tranche sur le retour de /health, pas ici.
      if (e instanceof TypeError) {
        state.value = "restarting";
      } else {
        state.value = "error";
        error.value = e instanceof Error ? e.message : String(e);
        return;
      }
    }

    state.value = "restarting";
    const back = await waitForRestart();
    if (!back) {
      state.value = "error";
      error.value = "timeout";
      return;
    }

    const after = await fetchInfo();
    alreadyUpToDate.value = after !== null && after.version === before;
    state.value = "done";
    if (after !== null && !alreadyUpToDate.value) {
      setTimeout(reload, RELOAD_DELAY_MS);
    }
  }

  return { info, state, error, alreadyUpToDate, fetchInfo, update };
}
