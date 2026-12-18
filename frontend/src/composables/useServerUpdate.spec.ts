import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const apiFetch = vi.fn();
vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => apiFetch(...args),
}));

import { useServerUpdate } from "@/composables/useServerUpdate";

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function html(status: number): Response {
  return new Response("<html>Bad gateway</html>", {
    status,
    headers: { "Content-Type": "text/html" },
  });
}

/**
 * `/api/system/update` puis, une fois le serveur revenu, `/api/system/info`.
 * `/health` (fetch global) répond OK dès le premier passage.
 */
function setup(updateResponse: Response | Error, versionAfter: string) {
  apiFetch.mockImplementation(async (url: string) => {
    if (url === "/api/system/update") {
      if (updateResponse instanceof Error) throw updateResponse;
      return updateResponse;
    }
    if (url === "/api/system/info") return json(200, { version: versionAfter });
    throw new Error(`unexpected ${url}`);
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response("{}", { status: 200 })),
  );
}

const reload = vi.fn();

describe("useServerUpdate", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    apiFetch.mockReset();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  async function run(updateResponse: Response | Error, versionAfter: string) {
    setup(updateResponse, versionAfter);
    reload.mockReset();
    const u = useServerUpdate({ reload });
    u.info.value = { version: "0.2.8" } as never;
    const done = u.update();
    await vi.advanceTimersByTimeAsync(5_000);
    await done;
    await vi.advanceTimersByTimeAsync(2_000);
    return u;
  }

  it("traite un 502 du proxy (sans detail JSON) comme le redémarrage attendu", async () => {
    const u = await run(html(502), "0.2.9");
    expect(u.state.value).toBe("done");
    expect(u.error.value).toBeNull();
    expect(u.info.value?.version).toBe("0.2.9");
    expect(u.alreadyUpToDate.value).toBe(false);
    // Nouvelle version : l'onglet est rechargé pour charger le nouveau code.
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("traite une coupure réseau comme le redémarrage attendu", async () => {
    const u = await run(new TypeError("Failed to fetch"), "0.2.9");
    expect(u.state.value).toBe("done");
    expect(u.info.value?.version).toBe("0.2.9");
  });

  it("signale « déjà à jour » quand la version n'a pas bougé", async () => {
    const u = await run(json(202, { status: "update_requested" }), "0.2.8");
    expect(u.state.value).toBe("done");
    expect(u.alreadyUpToDate.value).toBe(true);
    expect(reload).not.toHaveBeenCalled();
  });

  it("garde les vraies erreurs du serveur (502 avec detail)", async () => {
    const u = await run(
      json(502, { detail: "Watchtower a répondu HTTP 401." }),
      "0.2.8",
    );
    expect(u.state.value).toBe("error");
    expect(u.error.value).toBe("Watchtower a répondu HTTP 401.");
    expect(reload).not.toHaveBeenCalled();
  });
});
