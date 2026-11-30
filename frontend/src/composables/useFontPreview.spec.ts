import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/**
 * File de chargement des aperçus : nombre de téléchargements simultanés
 * plafonné, préchargement direct avant le fond, fond limité à 2 à la fois.
 */

type Deferred = { resolve: () => void };

const requested: string[] = [];
const inflight: Deferred[] = [];

vi.mock("@/lib/api", () => ({
  apiFetch: vi.fn((url: string) => {
    requested.push(url.split("/")[3]!);
    return new Promise((resolve) => {
      inflight.push({
        resolve: () =>
          resolve({
            ok: true,
            arrayBuffer: async () => new ArrayBuffer(8),
          } as Response),
      });
    });
  }),
}));

class FakeFontFace {
  family: string;
  constructor(family: string) {
    this.family = family;
  }
  load() {
    return Promise.resolve(this);
  }
}

async function flush() {
  for (let i = 0; i < 10; i++) await Promise.resolve();
}

async function load() {
  vi.resetModules();
  const mod = await import("@/composables/useFontPreview");
  return mod.useFontPreview();
}

describe("useFontPreview — file de chargement", () => {
  beforeEach(() => {
    requested.length = 0;
    inflight.length = 0;
    vi.stubGlobal("FontFace", FakeFontFace);
    Object.defineProperty(document, "fonts", {
      configurable: true,
      value: { add: vi.fn(), delete: vi.fn() },
    });
  });

  afterEach(() => vi.unstubAllGlobals());

  it("caps background prefetching at two downloads", async () => {
    const preview = await load();
    preview.prefetch(["a", "b", "c", "d"]);
    expect(requested).toEqual(["a", "b"]);
  });

  it("serves a direct preload before queued background fonts", async () => {
    const preview = await load();
    preview.prefetch(["a", "b", "c", "d"]);
    preview.preload("z");
    expect(requested).toEqual(["a", "b", "z"]);

    inflight[0]!.resolve();
    await flush();
    // Le fond repart, toujours sous son plafond.
    expect(requested).toEqual(["a", "b", "z", "c"]);
    expect(preview.isFontReady("a")).toBe(true);
  });

  it("never runs more than six downloads at once", async () => {
    const preview = await load();
    for (const id of ["1", "2", "3", "4", "5", "6", "7", "8"]) {
      preview.preload(id);
    }
    expect(requested).toHaveLength(6);
    inflight[0]!.resolve();
    await flush();
    expect(requested).toHaveLength(7);
  });

  it("does not download the same font twice", async () => {
    const preview = await load();
    preview.preload("a");
    preview.prefetch(["a"]);
    preview.preload("a");
    expect(requested).toEqual(["a"]);
  });
});
