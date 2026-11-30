import { reactive } from "vue";
import { apiFetch } from "@/lib/api";

// Registre d'aperçus partagé à l'échelle de l'app (singleton module-level).
//
// Les `FontFace` chargées vivent dans `document.fonts` pour toute la session et
// ne sont JAMAIS déchargées au démontage d'un composant. C'était la cause du
// flash « vraie-fonte → police système » pendant la transition de SORTIE de la
// liste : démonter les cartes (navigation vers le détail) supprimait leurs
// `FontFace` de `document.fonts` alors que la page était encore peinte (en
// fondu out), faisant retomber tous les aperçus sur la police système le temps
// de la sortie. En gardant le cache vivant au-delà du cycle de vie des
// composants, la sortie ne touche plus aux fontes — et le retour à la liste est
// instantané (aperçus déjà prêts).
//
// Conséquence mémoire : le cache croît avec le nombre de fontes parcourues et
// n'est libéré qu'au rechargement de la page. Les fichiers servis à la liste
// sont des versions allégées (latin/grec/cyrillique, WOFF2), ce qui le garde
// raisonnable.
//
// ── Ordre de chargement ─────────────────────────────────────────────────────
// Le navigateur n'ouvre qu'environ 6 connexions vers le serveur : lancer tous
// les téléchargements d'un coup fait attendre les cartes visibles derrière
// celles qu'on vient de dépasser en scrollant vite. On passe donc par une file
// à priorités, servie au plus près de l'écran :
//   0. préchargement direct (survol, famille dépliée) ;
//   1. carte dans la zone de préchargement (écran ± 1200 px), la plus proche de
//      l'écran d'abord ; si elle sort de la zone avant son tour, elle est
//      retirée de la file ;
//   2. fond : les autres familles déjà reçues, téléchargées tranquillement
//      (2 à la fois au plus) pour qu'elles soient prêtes quand on y arrive.

// Version de la recette des aperçus légers côté serveur
// (`PREVIEW_LIGHT_VERSION`) : la changer contourne le cache du navigateur.
const PREVIEW_LIGHT_VERSION = 1;
const MAX_CONCURRENT = 6;
const MAX_BACKGROUND = 2;

const Priority = { Direct: 0, InZone: 1, Background: 2 } as const;
type Priority = (typeof Priority)[keyof typeof Priority];

const loadedFonts = new Map<string, FontFace>();
const loadingFonts = new Set<string>();
// Compteur de références des préchargements directs (`preload`/`release`),
// conservé pour la compatibilité d'appel même si plus rien n'est déchargé.
const preloadRefs = new Map<string, number>();
// IDs des fontes « résolues » (chargées OU en échec). Réactif : les cartes s'en
// servent pour ne révéler leur aperçu qu'une fois la fonte prête (zéro flash
// fallback→vraie-fonte au scroll).
const ready = reactive(new Set<string>());
const entries = new Map<Element, string>();
// Éléments actuellement dans la zone de préchargement, par fonte : sert à
// mesurer la distance à l'écran au moment de choisir la prochaine fonte.
const inZone = new Map<string, Set<Element>>();
// Fontes demandées en fond (famille déjà reçue, pas forcément proche).
const backgroundWanted = new Set<string>();
// File d'attente : fonte → meilleure priorité demandée.
const pending = new Map<string, Priority>();
let active = 0;
let activeBackground = 0;
let observer: IntersectionObserver | null = null;

function getFontFamily(fontId: string): string {
  return `preview-${fontId}`;
}

function isFontReady(fontId: string): boolean {
  return ready.has(fontId);
}

function getPreviewUrl(fontId: string): string {
  return `/api/fonts/${fontId}/preview-light?v=${PREVIEW_LIGHT_VERSION}`;
}

function isSettled(fontId: string): boolean {
  return ready.has(fontId) || loadingFonts.has(fontId);
}

async function loadFont(fontId: string, priority: Priority) {
  loadingFonts.add(fontId);
  const family = getFontFamily(fontId);
  try {
    // `apiFetch` porte la session ; on construit la `FontFace` à partir du
    // buffer. Le serveur marque les versions légères `immutable` : un second
    // passage (même après redémarrage de l'app) les lit dans le cache HTTP.
    const res = await apiFetch(getPreviewUrl(fontId), {
      priority: priority === Priority.Background ? "low" : "high",
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const buffer = await res.arrayBuffer();
    const face = new FontFace(family, buffer, { display: "block" });
    loadedFonts.set(fontId, face);
    document.fonts.add(face);
    await face.load();
  } catch {
    // Font failed to load — card will show fallback
    const face = loadedFonts.get(fontId);
    if (face) document.fonts.delete(face);
    loadedFonts.delete(fontId);
  } finally {
    loadingFonts.delete(fontId);
    // Résolu (succès → vraie fonte, échec → fallback) : la carte peut révéler
    // son aperçu sans risque de bascule visible.
    ready.add(fontId);
  }
}

// Distance (px) entre l'écran et l'élément le plus proche portant cette fonte ;
// 0 s'il est visible, Infinity si aucun n'est dans la zone.
function distanceToViewport(fontId: string): number {
  const els = inZone.get(fontId);
  if (!els || els.size === 0) return Infinity;
  const height = window.innerHeight;
  let best = Infinity;
  for (const el of els) {
    const rect = el.getBoundingClientRect();
    const d =
      rect.bottom < 0
        ? -rect.bottom
        : rect.top > height
          ? rect.top - height
          : 0;
    if (d < best) best = d;
  }
  return best;
}

function pump() {
  if (active >= MAX_CONCURRENT || pending.size === 0) return;

  // Distances mesurées une fois par passage (lecture groupée du layout).
  const ranked = [...pending].map(([fontId, priority]) => ({
    fontId,
    priority,
    distance: priority === Priority.InZone ? distanceToViewport(fontId) : 0,
  }));
  ranked.sort((a, b) => a.priority - b.priority || a.distance - b.distance);

  for (const { fontId, priority } of ranked) {
    if (active >= MAX_CONCURRENT) break;
    if (priority === Priority.Background && activeBackground >= MAX_BACKGROUND)
      break;
    pending.delete(fontId);
    if (isSettled(fontId)) continue;
    active++;
    if (priority === Priority.Background) activeBackground++;
    loadFont(fontId, priority).finally(() => {
      active--;
      if (priority === Priority.Background) activeBackground--;
      pump();
    });
  }
}

function request(fontId: string, priority: Priority) {
  if (isSettled(fontId)) return;
  const current = pending.get(fontId);
  if (current === undefined || priority < current) {
    pending.set(fontId, priority);
  }
  pump();
}

// La carte a quitté la zone avant que sa fonte ne parte : on lui retire sa
// place dans la file (elle redevient une simple demande de fond si besoin).
function withdraw(fontId: string) {
  if (pending.get(fontId) !== Priority.InZone) return;
  if (backgroundWanted.has(fontId)) pending.set(fontId, Priority.Background);
  else pending.delete(fontId);
}

function initObserver() {
  if (observer) return;

  observer = new IntersectionObserver(
    (intersections) => {
      for (const entry of intersections) {
        const fontId = entries.get(entry.target);
        if (!fontId) continue;

        // Jamais de déchargement (cf. en-tête du module : le cache survit pour
        // éviter tout flash en sortie de page).
        let els = inZone.get(fontId);
        if (entry.isIntersecting) {
          if (!els) inZone.set(fontId, (els = new Set()));
          els.add(entry.target);
          request(fontId, Priority.InZone);
        } else if (els) {
          els.delete(entry.target);
          if (els.size === 0) {
            inZone.delete(fontId);
            withdraw(fontId);
          }
        }
      }
    },
    // Marge large : on précharge les fontes bien avant que la carte entre dans
    // le viewport, pour qu'elles soient déjà prêtes au moment de l'affichage.
    { rootMargin: "1200px 0px" },
  );
}

function observe(el: Element, fontId: string) {
  initObserver();
  entries.set(el, fontId);
  observer!.observe(el);
}

function unobserve(el: Element) {
  const fontId = entries.get(el);
  entries.delete(el);
  observer?.unobserve(el);
  if (fontId) {
    const els = inZone.get(fontId);
    els?.delete(el);
    if (els && els.size === 0) {
      inZone.delete(fontId);
      withdraw(fontId);
    }
  }
  // On NE décharge PAS la fonte : le cache est volontairement persistant
  // (cf. en-tête du module).
}

// Préchargement direct (sans IntersectionObserver), pour les fontes dont
// l'élément n'est pas observable (lignes repliées/clippées). Le comptage de
// refs est conservé par compatibilité ; `release` ne décharge plus.
function preload(fontId: string) {
  preloadRefs.set(fontId, (preloadRefs.get(fontId) ?? 0) + 1);
  request(fontId, Priority.Direct);
}

function release(fontId: string) {
  const next = (preloadRefs.get(fontId) ?? 1) - 1;
  if (next > 0) preloadRefs.set(fontId, next);
  else preloadRefs.delete(fontId);
}

// Préchargement de fond : les fontes des familles déjà reçues, pour que le
// scroll les trouve prêtes. Ne passe jamais devant ce qui est à l'écran.
function prefetch(fontIds: Iterable<string>) {
  for (const fontId of fontIds) {
    if (isSettled(fontId)) continue;
    backgroundWanted.add(fontId);
    if (!pending.has(fontId)) pending.set(fontId, Priority.Background);
  }
  pump();
}

export function useFontPreview() {
  return {
    getFontFamily,
    isFontReady,
    observe,
    unobserve,
    // Préchargement/relâche directs (hors IntersectionObserver), pour les fontes
    // dont l'élément n'est pas observable (lignes repliées/clippées).
    preload,
    release,
    prefetch,
  };
}
