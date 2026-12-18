import { afterEach, describe, expect, it, vi } from "vitest";
import { createApp, type App } from "vue";
import { createPinia, setActivePinia } from "pinia";
import { createI18n } from "vue-i18n";
import en from "@/i18n/en";
import fr from "@/i18n/fr";
import { pluralRules } from "@/i18n";
import FamiliesPage from "@/pages/FamiliesPage.vue";
import { useFamilyCurationStore } from "@/stores/familyCuration";

/**
 * « Manage › Familles » : une suggestion se valide d'un clic (fusion sous le
 * nom proposé, la famille de base gardée), et la sélection manuelle choisit la
 * famille gardée.
 */

const DIATYPE = "Old Grotesk";

function family(id: string, name: string, styleCount: number) {
  return {
    id,
    name,
    slug: id,
    classification: null,
    description: null,
    designer: null,
    manufacturer: null,
    styleCount,
    isAutoGrouped: true,
    previewFont: null,
    isLiked: false,
    createdAt: "",
    updatedAt: "",
  };
}

const SUGGESTION = {
  key: "a+b",
  reason: "style",
  targetName: DIATYPE,
  targetFamilyId: "a",
  families: [
    { ...family("a", DIATYPE, 2), isVariable: false, previewFontId: null },
    {
      ...family("b", `${DIATYPE} Bold`, 1),
      isVariable: false,
      previewFontId: null,
    },
  ],
};

const LIST = {
  items: [family("a", DIATYPE, 2), family("b", `${DIATYPE} Bold`, 1)],
  total: 2,
  page: 1,
  perPage: 100,
  pages: 1,
};

type Call = { url: string; method: string; body: unknown };

function stubApi(): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      calls.push({
        url,
        method,
        body: init?.body ? JSON.parse(String(init.body)) : null,
      });
      let payload: unknown = {};
      if (url.includes("/suggestions") && method === "GET")
        payload = { items: [SUGGESTION] };
      else if (url.includes("/merge"))
        payload = { survivingFamilyId: "a", fontsMoved: 1, familiesDeleted: 1 };
      else if (url.startsWith("/api/font-families?")) payload = LIST;
      return new Response(JSON.stringify(payload), { status: 200 });
    }),
  );
  return calls;
}

let app: App | null = null;

afterEach(() => {
  app?.unmount();
  app = null;
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
});

async function flush() {
  for (let i = 0; i < 10; i++) await Promise.resolve();
  await new Promise((r) => setTimeout(r, 0));
}

async function render(): Promise<HTMLElement> {
  const root = document.createElement("div");
  document.body.appendChild(root);
  app = createApp(FamiliesPage);
  app.use(createPinia());
  app.use(
    createI18n({
      legacy: false,
      locale: "fr",
      messages: { en, fr },
      pluralRules,
    }),
  );
  app.mount(root);
  await flush();
  return root;
}

function button(root: HTMLElement, label: string): HTMLButtonElement {
  const found = [...root.querySelectorAll("button")].find(
    (b) => b.textContent?.trim() === label,
  );
  if (!found) throw new Error(`bouton « ${label} » introuvable`);
  return found;
}

describe("FamiliesPage", () => {
  it("affiche la suggestion et fusionne d'un clic sous le nom proposé", async () => {
    const calls = stubApi();
    const root = await render();

    const card = root.querySelector('[data-testid="suggestion"]');
    expect(card?.textContent).toContain(`Regrouper en « ${DIATYPE} »`);
    expect(card?.textContent).toContain(
      "La graisse ou le style est écrit dans le nom de famille.",
    );

    button(root, "Regrouper").click();
    await flush();

    const merge = calls.find((c) => c.url.endsWith("/merge"));
    expect(merge?.method).toBe("POST");
    expect(merge?.body).toEqual({
      familyIds: ["a", "b"],
      targetFamilyId: "a",
      name: DIATYPE,
    });
    // Seule la carte disparaît : les suggestions ne sont pas rechargées, la
    // liste des familles l'est en silence (sans squelettes).
    expect(root.querySelector('[data-testid="suggestion"]')).toBeNull();
    expect(calls.filter((c) => c.url.includes("/suggestions")).length).toBe(1);
    expect(
      calls.filter((c) => c.url.startsWith("/api/font-families?")).length,
    ).toBe(2);
    expect(root.querySelectorAll('[data-testid="family-row"]')).toHaveLength(2);
  });

  it("ignorer une suggestion l'écarte côté serveur", async () => {
    const calls = stubApi();
    const root = await render();
    button(root, "Ignorer").click();
    await flush();
    const dismiss = calls.find((c) => c.url.endsWith("/suggestions/dismiss"));
    expect(dismiss?.body).toEqual({ key: "a+b" });
    expect(root.querySelector('[data-testid="suggestion"]')).toBeNull();
    // Rien d'autre n'est rechargé.
    expect(calls.filter((c) => c.method === "GET")).toHaveLength(2);
  });

  it("sélection manuelle : garde par défaut la famille la plus fournie", async () => {
    const calls = stubApi();
    const root = await render();
    const boxes = root.querySelectorAll<HTMLInputElement>(
      '[data-testid="family-row"] input[type="checkbox"]',
    );
    expect(boxes).toHaveLength(2);
    boxes[1]!.click();
    boxes[0]!.click();
    await flush();

    const panel = root.querySelector('[data-testid="merge-panel"]');
    expect(panel?.textContent).toContain("2 familles sélectionnées");
    button(root, "Regrouper 2 familles").click();
    await flush();

    const merge = calls.find((c) => c.url.endsWith("/merge"));
    expect(merge?.body).toEqual({
      familyIds: ["b", "a"],
      targetFamilyId: "a",
      name: DIATYPE,
    });
  });
});

describe("familyCuration store", () => {
  it("renommer un style vide envoie null (retour au nom du fichier)", async () => {
    setActivePinia(createPinia());
    const calls = stubApi();
    const store = useFamilyCurationStore();
    await store.setStyleName("a", "f1", null);
    const put = calls.find((c) => c.method === "PUT");
    expect(put?.url).toBe("/api/font-families/a/fonts/f1/style-name");
    expect(put?.body).toEqual({ styleName: null });
  });
});
