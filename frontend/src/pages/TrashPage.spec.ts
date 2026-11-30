import { afterEach, describe, expect, it, vi } from "vitest";
import { createApp, type App } from "vue";
import { createPinia } from "pinia";
import { createI18n } from "vue-i18n";
import en from "@/i18n/en";
import fr from "@/i18n/fr";
import { pluralRules } from "@/i18n";
import TrashPage from "@/pages/TrashPage.vue";

/**
 * Page Corbeille : même structure que Doublons (geste groupé en haut, liste
 * en dessous), et « Vider », irréversible, passe par une confirmation.
 */

function font(id: string, name: string, confirmed = true) {
  return {
    id,
    originalFilename: name,
    fullName: name.replace(".ttf", ""),
    familyName: null,
    fileSize: 2048,
    deletedAt: "2026-11-20T10:00:00Z",
    deletionConfirmed: confirmed,
  };
}

const LISTING = {
  items: [font("a", "Alpha.ttf"), font("b", "Beta.ttf", false)],
  total: 2,
  pendingConfirmation: 1,
};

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

async function render(): Promise<ReturnType<typeof vi.fn>> {
  const fetchMock = vi.fn(async (url: string) => {
    if (url.includes("/api/devices"))
      return new Response("[]", { status: 200 });
    if (url.includes("/api/fonts/trash/empty"))
      return new Response(JSON.stringify({ purged: 1, retained: 1 }), {
        status: 200,
      });
    return new Response(JSON.stringify(LISTING), { status: 200 });
  });
  vi.stubGlobal("fetch", fetchMock);
  const root = document.createElement("div");
  document.body.appendChild(root);
  app = createApp(TrashPage);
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
  return fetchMock;
}

function emptyCalls(fetchMock: ReturnType<typeof vi.fn>): number {
  return fetchMock.mock.calls.filter(([url]) =>
    String(url).includes("/api/fonts/trash/empty"),
  ).length;
}

describe("TrashPage", () => {
  it("résume la corbeille en haut et liste les polices en dessous", async () => {
    await render();
    const text = document.body.textContent ?? "";
    expect(text).toContain("2 polices dans la corbeille, 4 KB.");
    expect(text).toContain("Alpha");
    expect(text).toContain("Beta");
  });

  it("« Vider » demande confirmation avant d'appeler le serveur", async () => {
    const fetchMock = await render();
    const trigger = document.querySelector<HTMLButtonElement>(
      '[data-testid="trash-empty"]',
    );
    trigger?.click();
    await flush();

    expect(emptyCalls(fetchMock)).toBe(0);
    // Seules les suppressions confirmées sont vidées : 1 sur 2.
    expect(document.body.textContent).toContain(
      "1 fichier sera retiré définitivement du stockage",
    );

    document
      .querySelector<HTMLButtonElement>('[data-testid="trash-empty-confirm"]')
      ?.click();
    await flush();
    expect(emptyCalls(fetchMock)).toBe(1);
  });
});
