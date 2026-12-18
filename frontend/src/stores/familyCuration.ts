import { computed, ref } from "vue";
import { defineStore } from "pinia";
import { apiFetch } from "@/lib/api";
import { useFamiliesStore } from "@/stores/families";
import type {
  FamilySuggestion,
  FontFamily,
  FontFamilyDetail,
  FontFamilyListResponse,
  MergeResult,
} from "@/types/api";

/**
 * « Manage › Familles » : regrouper et nettoyer les familles (admin).
 *
 * Tout se passe **côté serveur** : les fichiers ne sont jamais réécrits (leur
 * empreinte changerait, et la synchronisation y verrait de nouvelles polices).
 * Une fusion, un déplacement ou un renommage rend la famille « manuelle » : le
 * regroupement automatique ne la défait plus, et les polices à venir des noms
 * qu'elle a absorbés la rejoignent.
 */
export const useFamilyCurationStore = defineStore("familyCuration", () => {
  const suggestions = ref<FamilySuggestion[]>([]);
  const loadingSuggestions = ref(false);

  const families = ref<FontFamily[]>([]);
  const total = ref(0);
  const search = ref("");
  const loadingFamilies = ref(false);

  /** Familles cochées pour une fusion (gardées même hors de la recherche). */
  const selected = ref<Map<string, FontFamily>>(new Map());
  const details = ref<Record<string, FontFamilyDetail>>({});

  const busy = ref(false);
  const error = ref<string | null>(null);

  const selectedFamilies = computed(() => [...selected.value.values()]);

  async function request<T>(url: string, init?: RequestInit): Promise<T> {
    const res = await apiFetch(url, {
      ...init,
      headers: init?.body
        ? { "Content-Type": "application/json", ...init.headers }
        : init?.headers,
    });
    if (!res.ok) {
      const data = await res.json().catch(() => null);
      throw new Error(data?.detail ?? `HTTP ${res.status}`);
    }
    if (res.status === 204) return undefined as T;
    return (await res.json()) as T;
  }

  /**
   * `silent` : rechargement après une action, sans squelettes — la page ne
   * clignote pas, les éléments changés se mettent à jour sur place.
   */
  async function fetchSuggestions({ silent = false } = {}) {
    if (!silent) loadingSuggestions.value = true;
    try {
      const data = await request<{ items: FamilySuggestion[] }>(
        "/api/font-families/suggestions",
      );
      suggestions.value = data.items;
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
    } finally {
      loadingSuggestions.value = false;
    }
  }

  let listAbort: AbortController | null = null;

  async function fetchFamilies({ silent = false } = {}) {
    listAbort?.abort();
    listAbort = new AbortController();
    if (!silent) loadingFamilies.value = true;
    try {
      const params = new URLSearchParams({ per_page: "100", sort: "name" });
      if (search.value.trim()) params.set("search", search.value.trim());
      const data = await request<FontFamilyListResponse>(
        `/api/font-families?${params}`,
        { signal: listAbort.signal },
      );
      families.value = data.items.filter((f) => f.styleCount > 0);
      total.value = data.total;
    } catch (e) {
      if (e instanceof DOMException && e.name === "AbortError") return;
      error.value = e instanceof Error ? e.message : String(e);
    } finally {
      loadingFamilies.value = false;
    }
  }

  /** Familles dont le nom contient `query` (choix d'une destination). */
  async function searchFamilies(query: string): Promise<FontFamily[]> {
    const params = new URLSearchParams({ per_page: "8", sort: "name" });
    if (query.trim()) params.set("search", query.trim());
    const data = await request<FontFamilyListResponse>(
      `/api/font-families?${params}`,
    );
    return data.items.filter((f) => f.styleCount > 0);
  }

  async function fetchDetail(id: string): Promise<FontFamilyDetail> {
    const detail = await request<FontFamilyDetail>(`/api/font-families/${id}`);
    details.value = { ...details.value, [id]: detail };
    return detail;
  }

  function toggleSelected(family: FontFamily) {
    const next = new Map(selected.value);
    if (next.has(family.id)) next.delete(family.id);
    else next.set(family.id, family);
    selected.value = next;
  }

  function clearSelection() {
    selected.value = new Map();
  }

  /**
   * Recharge en silence ce que la page montre après une modification : pas de
   * squelettes, les familles dépliées restent affichées jusqu'à leur mise à jour.
   * `suggestions: false` quand l'action n'a touché que les cartes qu'on vient de
   * retirer localement.
   */
  async function refresh({ suggestions: withSuggestions = true } = {}) {
    // Compteurs de la barre latérale : une fusion change le nombre de familles
    // sans que la liste principale soit forcément chargée (page ouverte en direct).
    await Promise.all([
      withSuggestions ? fetchSuggestions({ silent: true }) : undefined,
      fetchFamilies({ silent: true }),
      useFamiliesStore().fetchCounts(),
    ]);
    const alive = new Set(families.value.map((f) => f.id));
    const open = Object.keys(details.value);
    const next = { ...details.value };
    for (const id of open) if (!alive.has(id)) delete next[id];
    details.value = next;
    await Promise.all(
      open.filter((id) => alive.has(id)).map((id) => fetchDetail(id)),
    );
  }

  /** Retire les cartes de suggestion qui touchent l'une de ces familles. */
  function dropSuggestions(familyIds: Iterable<string>) {
    const gone = new Set(familyIds);
    suggestions.value = suggestions.value.filter(
      (s) => !s.families.some((f) => gone.has(f.id)),
    );
  }

  async function run<T>(
    action: () => Promise<T>,
    options: { suggestions?: boolean } = {},
  ): Promise<T> {
    busy.value = true;
    error.value = null;
    try {
      const result = await action();
      await refresh(options);
      return result;
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
      throw e;
    } finally {
      busy.value = false;
    }
  }

  function merge(
    familyIds: string[],
    targetFamilyId: string,
    name?: string,
  ): Promise<MergeResult> {
    return run(async () => {
      const result = await request<MergeResult>("/api/font-families/merge", {
        method: "POST",
        body: JSON.stringify({ familyIds, targetFamilyId, name }),
      });
      clearSelection();
      return result;
    });
  }

  /**
   * Fusion d'une suggestion : sa carte disparaît (et celles qui touchaient les
   * mêmes familles), sans recharger les autres suggestions.
   */
  function applySuggestion(s: FamilySuggestion): Promise<MergeResult> {
    const familyIds = s.families.map((f) => f.id);
    return run(
      async () => {
        const result = await request<MergeResult>("/api/font-families/merge", {
          method: "POST",
          body: JSON.stringify({
            familyIds,
            targetFamilyId: s.targetFamilyId,
            name: s.targetName,
          }),
        });
        dropSuggestions(familyIds);
        return result;
      },
      { suggestions: false },
    );
  }

  /** Écarte une suggestion : sa carte disparaît, rien d'autre ne bouge. */
  async function dismissSuggestion(key: string): Promise<void> {
    busy.value = true;
    error.value = null;
    try {
      await request<void>("/api/font-families/suggestions/dismiss", {
        method: "POST",
        body: JSON.stringify({ key }),
      });
      suggestions.value = suggestions.value.filter((s) => s.key !== key);
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e);
      throw e;
    } finally {
      busy.value = false;
    }
  }

  function rename(familyId: string, name: string): Promise<FontFamily> {
    return run(() =>
      request<FontFamily>(`/api/font-families/${familyId}`, {
        method: "PATCH",
        body: JSON.stringify({ name }),
      }),
    );
  }

  function moveFonts(
    targetFamilyId: string,
    fontIds: string[],
  ): Promise<FontFamilyDetail> {
    return run(() =>
      request<FontFamilyDetail>(`/api/font-families/${targetFamilyId}/fonts`, {
        method: "POST",
        body: JSON.stringify({ fontIds }),
      }),
    );
  }

  function extract(
    familyId: string,
    fontId: string,
    name?: string,
  ): Promise<FontFamilyDetail> {
    return run(() =>
      request<FontFamilyDetail>(
        `/api/font-families/${familyId}/fonts/${fontId}/extract`,
        { method: "POST", body: JSON.stringify({ name: name || null }) },
      ),
    );
  }

  function setStyleName(
    familyId: string,
    fontId: string,
    styleName: string | null,
  ): Promise<FontFamilyDetail> {
    return run(() =>
      request<FontFamilyDetail>(
        `/api/font-families/${familyId}/fonts/${fontId}/style-name`,
        { method: "PUT", body: JSON.stringify({ styleName }) },
      ),
    );
  }

  function reset(familyId: string): Promise<void> {
    return run(() =>
      request<void>(`/api/font-families/${familyId}/reset`, {
        method: "POST",
      }),
    );
  }

  return {
    suggestions,
    loadingSuggestions,
    families,
    total,
    search,
    loadingFamilies,
    selected,
    selectedFamilies,
    details,
    busy,
    error,
    fetchSuggestions,
    fetchFamilies,
    searchFamilies,
    fetchDetail,
    toggleSelected,
    clearSelection,
    refresh,
    merge,
    applySuggestion,
    dismissSuggestion,
    rename,
    moveFonts,
    extract,
    setStyleName,
    reset,
  };
});
