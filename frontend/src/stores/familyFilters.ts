import { ref, computed, watch } from "vue";
import { defineStore } from "pinia";
import { useFamiliesStore } from "./families";
import type { FamilyFilters } from "@/types/api";

export const useFamilyFiltersStore = defineStore("familyFilters", () => {
  const search = ref("");
  const classification = ref<string | undefined>();
  // Vue « Polices aimées » : exclusive des catégories (choix de la sidebar).
  const liked = ref(false);
  const sort = ref<FamilyFilters["sort"]>("name");
  const order = ref<FamilyFilters["order"]>("asc");
  const perPage = ref(50);

  const activeCount = computed(() => {
    let count = 0;
    if (search.value) count++;
    if (classification.value) count++;
    return count;
  });

  function toFilters(): FamilyFilters {
    return {
      search: search.value || undefined,
      classification: classification.value,
      liked: liked.value || undefined,
      sort: sort.value,
      order: order.value,
      page: 1,
      perPage: perPage.value,
    };
  }

  function reset() {
    search.value = "";
    classification.value = undefined;
    liked.value = false;
    sort.value = "name";
    order.value = "asc";
  }

  watch(
    [search, classification, liked, sort, order],
    () => {
      const familiesStore = useFamiliesStore();
      familiesStore.fetchFamilies(toFilters());
    },
    { deep: true },
  );

  return {
    search,
    classification,
    liked,
    sort,
    order,
    perPage,
    activeCount,
    toFilters,
    reset,
  };
});
