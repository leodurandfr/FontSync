# FontSync — Architecture & technical specifications

> Self-hosted font manager with real-time multi-machine synchronization.
> **Technical source of truth**: architecture, data model, API, agent.
> Delivered architecture: **SQLite** database, **stateless** agent triggered by launchd,
> reactive server→agent push via **SSE** (the frontend keeps a **WebSocket**). The
> long-term vision (multi-user, cloud, cross-platform) lives in
> [`ROADMAP.md`](ROADMAP.md).

---

## 1. Project vision

FontSync is a self-hosted font manager that centralizes all of a user's fonts on a Docker server (local NAS or cloud server), makes them accessible through a real-time web interface, and automatically synchronizes them with connected machines via a Python agent.

### The central principle

The FontSync server is the **central hub** for all fonts. When a new font is installed on any machine (Machine A), the agent detects it in real time, pushes it to the server, and the server instantly notifies all other connected agents (Machine B, C...) which can then fetch the font automatically. The web frontend reflects these changes in real time without a page reload.

```
Machine A                    FontSync Server                 Machine B
(MacBook)                    (Docker NAS)                    (Mac Mini)
                             
  Installs                                                   
  "Inter.ttf"                                                
      │                                                      
      ▼                                                      
  Agent detects   ──push──►  Receives + stores  ─SSE signal► Agent receives
  (launchd sync)             Parses metadata                 the signal
                              Signal: SSE→agent, WS→UI        
                                     │                        ▼
                              ┌──────┴──────┐          Downloads +
                              │  Frontend   │          installs "Inter.ttf"
                              │  updated    │          (auto or manual
                              │  in real    │           depending on config)
                              │  time       │
                              └─────────────┘
```

### Main objectives

- **Centralize**: a single place for all your fonts (system, client projects, Google Fonts)
- **Synchronize in real time**: automatic detection of new fonts, instant propagation
- **Browse**: rich web interface to preview, search and download
- **Self-host**: Docker on a local NAS or a European cloud server

### Guiding principles

- The **server is the source of truth** for the library and the metadata
- **Nothing is erased without an explicit yes.** A deletion is an *intention* the
  server records and keeps (trash + tombstone, cf. §4.4); an agent only uninstalls
  if that device opted into propagation, and a mass disappearance is held back
  until confirmed
- The user always has **explicit control** over what is installed on their machine
- Communication is **real time**: WebSocket server↔frontend, SSE server→agent (« re-sync » signal)
- The code in this document is **purely illustrative** — Claude Code implements according to best practices

---

## 2. Scope — MVP vs. Future evolutions

### MVP (Phases 1-3)

The MVP targets **personal use** across the machines of a single user. This is the core of the product: the agent detects fonts, the server centralizes, the machines synchronize.

**Included in the MVP:**
- Docker server (FastAPI + SQLite)
- Python agent with automatic font detection (stateless `sync` command triggered by launchd)
- Bidirectional synchronization (push new fonts to the server, pull from the server)
- Automatic metadata parsing via fonttools (family, style, weight, classification, languages, glyphs)
- Storage on filesystem or S3-compatible object storage
- Web interface with real-time updates (WebSocket)
- Font grid with lazy loading of previews via @font-face: light subsets (`backend/services/preview_light.py`, cached in `preview-cache/` next to the database, built in the background), loaded through a priority queue (on-screen first, then the rest of the loaded page in the background)
- Font detail page (waterfall preview, metadata, languages)
- Full-text search + filters (classification, format, scripts, weight)
- Basic upload from the interface (simple form, no elaborate drag & drop)
- Font download from the interface
- First-sync UX (initial scan with progress)
- Devices page (connected machines, sync state)
- Signed + notarized macOS agent packaging

**Explicitly excluded from the MVP:**
- Auto-grouping into families (Phase 4)
- Categories, collections, tags (Phase 4)
- Google Fonts (Phase 5)
- Visual duplicate detection (Phase 5)
- Font comparison mode (Phase 5)
- Interactive Variable Fonts (Phase 6)
- TTF/OTF → WOFF2 conversion (Phase 6)
- Authentication / multi-user / roles (Phase 7)
- Public sharing via URL link (Phase 7)

---

## 3. Overall architecture

### Technical stack

| Component | Technology |
|-----------|-------------|
| Backend API | Python 3.12+, FastAPI, Uvicorn |
| Database | **SQLite** (`aiosqlite`, `journal_mode=WAL`, `foreign_keys=ON`) |
| ORM | SQLAlchemy (async) + Alembic (migrations) |
| Font parsing | fonttools |
| Real time | **Frontend WebSocket** (native FastAPI) + **SSE** for the « re-sync » push to the agent |
| Font storage | Local filesystem OR S3-compatible (abstraction) |
| Frontend | Vue 3 (Composition API, TypeScript), shadcn-vue, Tailwind CSS, Vite |
| State management | Pinia |
| Client agent | Python 3.12+, **stateless `sync` command** triggered by **launchd**, `httpx` (HTTP + SSE), pyobjc (Core Text) |
| Deployment | Docker Compose (a single container) |

> **Why SQLite?** Single-user usage, a single server process on the NAS, a small and
> disposable database in dev. Postgres only becomes relevant again with a possible multi-user mode (long term).

### Storage abstraction

Font storage is abstracted behind a common interface to support two backends:

**Local filesystem** (default, NAS): fonts are stored in a mounted Docker volume, organized by SHA-256 hash (`/data/fonts/{hash[0:2]}/{hash}.{ext}`).

**S3-compatible object storage** (cloud): for a deployment on a remote server. Compatible with Scaleway Object Storage, OVH Object Storage, MinIO, AWS S3, etc.

The abstraction exposes: `store(hash, file_data) → path`, `retrieve(hash) → file_data`, `delete(hash)`, `exists(hash) → bool`. The backend chooses the implementation according to the configuration (`STORAGE_BACKEND=filesystem` or `STORAGE_BACKEND=s3`).

### Real-time communication

Two distinct channels, depending on the interlocutor:

#### Frontend ↔ Server — WebSocket

The frontend maintains a permanent WebSocket connection (`WS /ws/client`) and updates the interface in real time without reloading.

**Server → Frontend:**
- `font.added`: new font added (by an agent or via upload) → refresh the grid
- `font.deleted`: font deleted → remove from the grid
- `fonts.deleted` (`ids`): a quarantine, in one message → remove them all at once
- `font.updated`: metadata modified (edit, restore) → update the card
- `device.connected` / `device.disconnected`: an agent appears / disappears
- `sync.progress`: progress of an ongoing sync
- `sync.completed`: sync finished (stats)

**Frontend → Server:** nothing — the server ignores incoming messages. Actions go
through REST (e.g. `POST /api/fonts/{id}/install/{device_id}`, which signals the
device over SSE).

#### Server → Agent — SSE (« re-sync » signal)

No more WebSocket on the agent side. The server exposes an **SSE** endpoint (`GET /api/agent/{device_id}/events`) that the agent's `listen` process consumes. When a font becomes available for that device, the server emits a **`sync`** event: a **simple signal with no exploited payload** (no `font_id` to interpret → no key bug). On receipt, `listen` simply **triggers the `sync` command** (with debounce), which recomputes the delta from the real disk state.

The agent does not "push" real-time events to the server: everything goes through the HTTP calls of the `sync` command (register/update device, `POST /api/sync/delta`, push, pull). The device's `last_seen_at` is the agent's last sync activity: it moves on `POST /api/sync/delta`, push and pull (pull at most once a minute), and is set when a device is first registered. It does not move on a later `register` (which precedes the delta, so a delta failing at every sync would otherwise look healthy) nor on a settings change from the UI (`PATCH`). Being connected (`listen` holds the SSE stream) says nothing about syncing: `listen` survives a `sync` job that no longer starts, so `GET /api/devices` also reports `syncOverdue` — no agent pass for more than `DEVICE_OVERDUE_MINUTES` (default 30 = 3 × the 600 s `StartInterval`), or never. The UI shows a connected but overdue device in amber with the age of its last sync, and refreshes the device list every 30 s while Settings → Devices is open.

---

## 4. Data model

### 4.1 MVP tables

> The types below are **portable** (mapped to the corresponding SQLAlchemy
> types — `Uuid`, `DateTime(timezone=True)`, `JSON`, `String`, `Boolean`…):
> on SQLite, `Uuid` is stored as `CHAR(32)` and `JSON` as `TEXT`. No
> dialect-specific type (no Postgres `UUID`/`JSONB`/`TIMESTAMPTZ`).

#### `fonts`

Each record = a unique physical font file, identified by its SHA-256 hash.

| Column | Type | Description |
|---------|------|-------------|
| `id` | UUID (PK) | Unique identifier |
| `file_hash` | VARCHAR(64), UNIQUE | SHA-256 of the file — deduplication key |
| `original_filename` | VARCHAR(500) | Original filename |
| `file_size` | INTEGER | Size in bytes |
| `file_format` | VARCHAR(10) | `ttf`, `otf`, `woff`, `woff2`, `ttc` |
| `family_name` | VARCHAR(500) | nameID 16 or fallback nameID 1 |
| `subfamily_name` | VARCHAR(200) | nameID 17 or fallback nameID 2 (Regular, Bold...) |
| `style_name_override` | VARCHAR(200), nullable | Style name chosen in Manage › Families (server-side only; the file keeps `subfamily_name`) |
| `full_name` | VARCHAR(500) | nameID 4 |
| `postscript_name` | VARCHAR(500) | nameID 6 |
| `version` | VARCHAR(100) | nameID 5 |
| `designer` | VARCHAR(500) | nameID 9 |
| `manufacturer` | VARCHAR(500) | nameID 8 (foundry) |
| `license` | TEXT | nameID 13 |
| `license_url` | VARCHAR(1000) | nameID 14 |
| `description` | TEXT | nameID 10 |
| `weight_class` | INTEGER | usWeightClass (100-900), OS/2 table |
| `width_class` | INTEGER | usWidthClass (1-9), OS/2 table |
| `is_italic` | BOOLEAN | fsSelection flag |
| `is_oblique` | BOOLEAN | fsSelection flag |
| `panose` | VARCHAR(30) | Panose classification |
| `classification` | VARCHAR(50) | Auto-detected: `serif`, `sans-serif`, `monospace`, `display`, `handwriting`, `symbol` |
| `unicode_ranges` | JSON | Supported Unicode ranges |
| `supported_scripts` | JSON | Ex: `["latin", "cyrillic", "arabic"]` |
| `glyph_count` | INTEGER | Number of glyphs |
| `is_variable` | BOOLEAN | Is it a Variable Font? |
| `variable_axes` | JSON | Variation axes if variable (tag, min, max, default) |
| `source` | VARCHAR(50) | `upload`, `local_scan`, `google_fonts` |
| `source_device_id` | UUID, nullable | Origin device if local scan |
| `google_fonts_id` | VARCHAR(200) | Google Fonts identifier if applicable |
| `created_at` | DateTime (tz) | |
| `updated_at` | DateTime (tz) | |
| `deleted_at` | DateTime (tz), nullable | Soft delete |
| `deletion_confirmed` | BOOLEAN, NOT NULL | Only meaningful with `deleted_at`: `true` = the deletion may become irreversible (purge, harvest); `false` (default) = held, nothing irreversible happens — cf. §4.4 |
| `purged_at` | DateTime (tz), nullable | File removed from storage; the row is kept until the harvest, the fingerprint for good (`harvested_fingerprints`, §4.4) |
| `harvest_candidate_since` | DateTime (tz), nullable | Start of the harvest grace period for this tombstone; reset when a device declares it again (§4.4) |

Indexes: `family_name`, `classification`, `file_hash`, `source`, `deleted_at`.
The file's location in storage is derived from `file_hash` (§4.3), not stored.

#### `devices`

Machines registered with the server.

| Column | Type | Description |
|---------|------|-------------|
| `id` | UUID (PK) | |
| `name` | VARCHAR(200) | Ex: "Léo's MacBook Pro" |
| `hostname` | VARCHAR(200) | |
| `os` | VARCHAR(50) | `macos`, `linux`, `windows` |
| `os_version` | VARCHAR(100) | |
| `agent_version` | VARCHAR(20) | |
| `last_seen_at` | DateTime (tz) | Last agent sync activity (delta, push, pull) — basis of `syncOverdue` |
| `last_declaration_at` | DateTime (tz), nullable | Last **credible** delta reconciled (non-empty, not suspect, from an agent with `full-declaration`) — bound of the harvest |
| `font_directories` | JSON | Watched directories |
| `capabilities` | JSON | Capabilities announced by the agent at each `register` (`full-declaration`, `deactivate`, `uninstall`); `NULL` for an agent that announces none (≤ 0.1.2). Without `full-declaration` no deletion is inferred from its deltas; without `deactivate` / `uninstall`, deactivating a font or turning `propagate_deletions` on answers `409` (§4.4) |
| `full_declaration_since` | DateTime (tz), nullable | Baseline of full declarations: set by the first delta of a capable agent (or at creation for a new capable device); reset when the capability is lost or a merge brings another device's registry |
| `auto_pull` | BOOLEAN | Auto-install new fonts from the server (default `false`) |
| `auto_push` | BOOLEAN | Auto-push local fonts to the server (default `true`) |
| `propagate_deletions` | BOOLEAN | Uninstall here the fonts the **same account** deleted on its other devices (default `false`) — cf. §4.4. Does **not** gate this device's own disappearances being recorded, and never applies another account's deletions or the library trash |
| `created_at` | DateTime (tz) | |
| `deleted_at` | DateTime (tz) | Soft delete: hidden from the list; its `device_fonts` rows are kept; `register` revives it |
| `owner_user_id` | UUID (FK → users, SET NULL), nullable | Owning account (§4.6); `NULL` for a device known before accounts, until the first admin adopts it |

#### `device_fonts`

Fonts known to be present on a device.

| Column | Type | Description |
|---------|------|-------------|
| `device_id` | UUID (FK → devices) | |
| `font_id` | UUID (FK → fonts) | |
| `local_path` | VARCHAR(1000) | Path on the device |
| `ingestible` | BOOLEAN | Can this holder feed the synced library? (default `true`; `false` for fonts scanned outside `scan.ingest_directories`, e.g. `/Library/Fonts`) |
| `active` | BOOLEAN | Desired state, set only by `POST /{font_id}/activate\|deactivate/{device_id}` (default `true`) — read on the next delta sync as `to_deactivate` |
| `installed_at` | DateTime (tz) | |
| PK | (device_id, font_id) | |

Index: `font_id` (who holds this font?).

> **Note**: the former `sync_queue` table was removed during the overhaul —
> the agent is **stateless** (each `sync` recomputes the delta from the real disk
> state), so there is no longer a queue on the server side.

#### `font_removals`

A font an account deleted on one of its Macs (§4.4 "Personal removals").

| Column | Type | Description |
|---------|------|-------------|
| `id` | UUID | PK |
| `user_id` | UUID (FK → users, CASCADE), nullable | The account; `NULL` groups the devices that have no owner |
| `font_id` | UUID (FK → fonts, CASCADE) | |
| `source_device_id` | UUID (FK → devices, SET NULL), nullable | The Mac it disappeared from (display only) |
| `removed_at` | DateTime (tz) | |
| `confirmed` | BOOLEAN | `false` beyond the safety threshold: nothing is uninstalled elsewhere until the user confirms |

#### `family_likes`

An account's "Liked fonts" (personal favourites, never shared).

| Column | Type | Description |
|---------|------|-------------|
| `id` | UUID | PK |
| `user_id` | UUID (FK → users, CASCADE) | The account |
| `family_slug` | VARCHAR(500) | The family's slug — its stable identity: a like survives `regroup_all` (new ids) and follows a rename or a merge |
| `created_at` | DateTime (tz) | |

Unique on (`user_id`, `family_slug`). `is_liked` in family responses is per
account and is never broadcast over the WebSocket.

#### `harvested_fingerprints`

The hash of a harvested tombstone, once its `fonts` row is gone (§4.4).

| Column | Type | Description |
|---------|------|-------------|
| `id` | UUID | PK |
| `file_hash` | VARCHAR(64), unique | SHA-256 of the harvested font's file |
| `deleted_at` | DateTime (tz), nullable | When the font was originally deleted |
| `harvested_at` | DateTime (tz) | When its row was harvested |

### 4.2 Families (delivered)

Grouping into families is implemented. Two real tables (cf.
[`backend/models/font_family.py`](backend/models/font_family.py)):

- `font_families` (id, name, slug, designer, manufacturer, classification, description, style_count, is_auto_grouped)
- `font_family_members` (font_id PK → fonts, family_id → font_families, sort_order)
- `font_family_aliases` (slug PK, family_id → font_families ON DELETE CASCADE): names absorbed by a manual family
- `family_suggestion_dismissals` (key PK = sorted slugs joined by « + »)

> The **organization** tables (categories, collections, tags) and **duplicate**
> tables mentioned in the [`ROADMAP.md`](ROADMAP.md) are **not** created to date.

#### Semantics of family grouping (frozen)

> Since the frontend pivot (Phase C), the family view is the **main view**
> of the library (no more flat list). The family model thus
> becomes structural; these rules are settled and implemented in
> `backend/services/family_grouper.py`.

1. **Grouping key = typographic family name.** `family_name` =
   nameID 16 (Typographic Family) with fallback to nameID 1 (Family). nameID 16
   groups all weights/styles of the same family (old fonts that
   encode the weight in nameID 1 — « Helvetica Bold » — are thus avoided).

2. **Key normalization.** Grouping is done on the **normalized slug**
   of the name (case-insensitive, insensitive to superfluous spaces and accents), not on
   the exact name: « Inter », « inter » and « Inter  » fall into the same
   family. One slug = one family identity. The display name keeps the
   original casing of the first member encountered. Entirely non-ASCII names
   (CJK…) receive a **deterministic** fallback slug (hash of the normalized name)
   so they group together instead of scattering.

3. **No font is invisible.** A font without `family_name` is not
   a « hidden orphan »: it is grouped under a **fallback** name —
   `family_name` → `full_name` (nameID 4) → `postscript_name` (nameID 6) → filename
   without extension. Since `original_filename` is non-null, there is always
   a name. A font with no family metadata therefore appears as a single-member
   family.

4. **Flat families, no superfamily.** « Roboto », « Roboto Condensed » and
   « Roboto Mono » are distinct families (nameID 16 separates them). No parent
   level is introduced in the MVP.

5. **Invariant: 1 font = 1 family** (primary key `font_id` on
   `font_family_members`). `.ttc` files only import their first sub-font
   (cf. Phase A3), so there is no multi-sub-font case to arbitrate.

6. **Automatic grouping, manual curation on top.** `group_font` runs on each
   import/sync; `regroup_all` (endpoint `POST /api/font-families/regroup`) is a
   maintenance rebuild, **destructive on auto-grouped families only**. The admin
   curates families in **Manage › Families** (`FamiliesPage.vue`): merge,
   rename, move or split off a style, rename a style. Any such edit makes the
   family **manual** (`is_auto_grouped=False`), and a manual family is never
   undone automatically:
   - `regroup_all` keeps manual families and their members;
   - `group_font` never moves a font out of a manual family (trash restore,
     re-import);
   - `font_family_aliases` (slug → family) records the names a manual family
     absorbed (merged families, former names). `group_font` and `regroup_all`
     look a slug up there before creating a family, so a new weight of
     « Inter Variable », merged into « Inter », joins « Inter » directly;
   - `POST /{id}/reset` (« Back to automatic ») drops the family, its aliases
     and memberships, and regroups its fonts by their own names. Deleting a
     family does the same: no font is ever left without a family.

   Everything is **server-side**: font files are never rewritten (their
   fingerprint would change and sync would see new fonts). A style rename is
   stored in `fonts.style_name_override`; `subfamily_name` keeps the file's
   value and the UI prefers the override.

   **Suggestions** (`services/family_suggestions.py`, `GET /suggestions`) target
   old fonts that encode the weight in the family name (« Helvetica Bold »):
   families sharing a *base* name (the name without trailing weight/slope
   words) and the same manufacturer. « Extra », « Ultra », « Semi », « Demi »
   are stripped only before a weight (« Extra Light »): alone they are names
   (« GT Ultra »). Width and design words (« Condensed », « Mono ») are never
   stripped (rule 4). Not suggested: families holding a variable font (foundries
   ship the variable as its own family on purpose), shortened families with
   more than two styles (a deliberate foundry split, e.g. « Trois Mille Bold »
   and its 21 optical sizes), and shortened families whose styles all exist in
   the base family — same weight, slope and style words, so « Bold » does not
   double « Cursive Bold » (duplicates, handled by Duplicates), and manual families
   (a merge or split-off is the admin's choice, never suggested back). Nothing
   is applied
   without a click; dismissed suggestions are kept in
   `family_suggestion_dismissals`.

7. **Deterministic family metadata.** A family's `designer` / `manufacturer` /
   `classification` are derived from its most « Regular » member (weight
   closest to 400, upright before italic), independently of
   the import order, and no longer from the first font encountered.

### 4.3 File storage

Organization by the first 2 characters of the SHA-256 hash:

```
/data/fonts/
├── ab/
│   ├── abcdef1234567890...ttf
│   └── ab12fe9876543210...otf
├── cd/
│   └── cd5678abcdef1234...ttf
└── ...
```

In S3 mode, the same structure is used as the object key (`fonts/ab/abcdef...ttf`).

---

### 4.4 Deletion: tombstones, trash, quarantine

A deletion is an **intention**, not an observation. That distinction is the whole
design; without it, no deletion was durable. The original failure chain, verified
end to end: a font deleted on the server was excluded from the delta, so the
machine that still held the file saw it as *unknown to the server*, pushed it
back, and the import pipeline revived it. Three links, any one of which was
enough to undo the gesture.

**The tombstone.** `deleted_at` alone would be ambiguous between "deleted"
and "merely absent"; `deletion_confirmed` says whether the deletion is an
arbitrated intention. It is the one propagation lock since migration M3 (it
replaced the three-value `deleted_reason` whitelist). Its default, `false`, is
fail-safe: a font that fell without an explicit decision never becomes
irreversible. The predicate and its SQL clauses (`backend/models/font.py`)
carry `deleted_at IS NOT NULL` themselves, since the live library shares the
default.

| Origin | `deletion_confirmed` | Uninstalls on devices? |
|---|---|---|
| `DELETE /api/fonts/{id}` (admin, web UI), duplicate resolution | `true` | **never** |
| a device that stopped declaring the font — **before personal removals** (migration `f3b8d2e5a714`); existing rows stay in the trash | `true`, or `false` beyond the threshold | **never** |

> Since accounts, **nobody decides what leaves someone else's Mac — not even
> the admin**. The library trash takes a font out of the shared library (no
> longer offered for install, refused at push) but never uninstalls it
> anywhere. A deletion on a Mac is a *personal removal* of its owner (below).

Consequences, all deliberate:

- `compute_delta` reads deleted fonts too. A deleted hash is neither
  `unknown_to_server` (which would make the holder push it every single sync, in
  a loop) nor `missing_on_device`. The delta says *known, deleted*.
- `import_font(revive_deleted=…)` gates the resurrection. `True` for a web
  upload — re-uploading is a deliberate restore. `False` for an agent push,
  which is answered with `refused_deleted: true`. That is not an error and the
  agent does not count it as one.

**The trash** (`GET /api/fonts/trash`) makes the gesture reversible without
making it illusory. Emptying it (`POST /api/fonts/trash/empty`) removes the
*file* from storage and keeps the *row*: the fingerprint has to outlive the
file, otherwise the font returns on the next push from a machine that still has
it — and a day-30 purge would make it reappear on day 31, forever. A purged font
can no longer be restored; re-importing the file is the way back (it also
rewrites the file to storage). Automatic purge is opt-in and off by default
(`TRASH_RETENTION_DAYS=0`).

**The harvest** (`services/harvest.py`, off unless `TOMBSTONE_HARVEST_ENABLED`)
eventually deletes a tombstone's row — metadata, registry, family membership —
once every guard holds (`docs/PLAN-ETATS-FONTS.md` §3.4): purged, confirmed, at
least one live device, no ingestible holder (removed devices included), no live
device still declaring it whatever the layer, every live device has declared
since the deletion, then a grace period after which every live device has
declared again, at most N rows per pass. The fingerprint still outlives the row:
its hash moves to `harvested_fingerprints`, in the same transaction.
`compute_delta` counts it as known (never asked for a push), an agent push of
that file is refused (`refused_deleted: true`, `font_id: null`), and only a web
upload brings the font back, as a new row, removing the fingerprint. Unlike a
tombstone, a harvested hash is neither counted in `deleted_on_server` nor sent in
`to_uninstall`: a Mac that still holds the file keeps it, silently. Rows
harvested before migration `d81f3c2a6b94` (November 2026) left no fingerprint.

Two consequences of that design are load-bearing enough to name:

- **`purged_at` is the visibility discriminator.** `deleted_at NOT NULL ∧
  purged_at NULL` is the trash — visible, restorable. Add `purged_at NOT NULL`
  and it is a tombstone: still in the database, so the deletion holds, but
  listed nowhere. Listing it only ever offered a greyed-out button and an
  explanation. `GET /api/fonts/trash` and its `pendingConfirmation` count both
  carry the clause; the count without it would announce "N awaiting review"
  above a list that does not contain them, and the only button on offer
  propagates an uninstall for fonts the user can no longer see.
- **Nothing irreversible happens to an unconfirmed deletion.** A quarantine held
  back by the threshold keeps its file: `POST /api/fonts/trash/empty` skips it
  (and reports the count as `retained`), `POST /api/fonts/{id}/purge` answers
  `409`, and automatic purge ignores it whatever its age — time passing is not a
  user's arbitration. Unconfirmed is the default (`deletion_confirmed = false`),
  hence inert.

**Personal removals** ([`backend/services/deletion_propagation.py`](backend/services/deletion_propagation.py))
turn a device's disappearances into `font_removals` rows for **its owner** —
never into a library deletion. The shared library keeps the font for everyone
else. For that account only: `compute_delta` stops offering the font in
`missing_on_device` (no reinstall), and once the removal is confirmed, its other
devices with `propagate_deletions` get it in `to_uninstall`. Another account's
devices are never told anything, the admin's included. The owner sees and
manages their removals in Settings (`GET /api/me/removals`, `POST
/api/me/removals/confirm`, `DELETE /api/me/removals/{font_id}` to put a font
back). Reinstalling the file by hand on one of their Macs (declared, managed
layer, by a device that did not hold it) cancels the removal. Devices without
an owner (known before accounts, until the first admin adopts them) share one
`user_id = NULL` group.

The detection itself is unchanged from the former quarantine. It lives in the sync **router**,
not in `compute_delta`, because it writes — the delta stays a pure read. It only
runs for an agent that guarantees to declare its whole library
(`full-declaration`, M-32): an older agent omits, for instance, deactivated
fonts, so its deltas only get the delta back — no detection, no registry
reconciliation, no `last_declaration_at`, no harvest. The first delta of a
capable agent on a device with an inherited registry is a **baseline**
(`devices.full_declaration_since`): the registry is replaced by what it
declares, without detection; later deltas detect. Then three guardrails, in
order:

1. **A device declaring nothing has not emptied its library.** An unmounted
   folder or a failed scan is far likelier. Nothing is concluded.
2. **Only fonts associated with that device, in a folder FontSync manages.**
   A font never transferred there cannot have disappeared from it; a font that
   leaves a layer FontSync does not manage (`/Library/Fonts`, updated by
   installers) was deleted by nobody — its association just leaves the
   registry. Such fonts are never offered for upload nor listed in
   `toUninstall` either; an agent too old to send the `ingestible` flag is
   judged by its path there.
3. **Thresholds.** `DELETION_PROPAGATION_MAX_FONTS` (25) and
   `_MAX_RATIO` (5 %) apply together — the stricter one decides — lifted by
   `_MIN_FONTS` (3) so that small deletions always go through. Beyond them the
   removal is recorded unconfirmed (not reinstalled, undoable in one click) but
   **nothing is uninstalled** on the owner's other Macs until they confirm via
   `POST /api/me/removals/confirm`.
   The case this exists for: 625 files vanished at once from `~/Library/Fonts`
   during a manual de-duplication; without a threshold another Mac would have
   lost 225 of them automatically.

Handled disappearances drop their `device_fonts` row — the registry has to match
the disk. Keeping it would re-detect the same disappearance every sync and, worse,
restoring the font from the trash would re-quarantine it on the next one.

Two agent-side properties are load-bearing here (cf. §6.6).

---

### 4.5 Duplicates: by face, not by checksum

Import-time deduplication compares `file_hash`. That catches a file copied
twice and **nothing else**. Measured on a real 3 328-file library: *zero*
checksum duplicate groups, against **918 faces held by several files** and
1 019 redundant files. « GT Maru Mono Bold Oblique.otf »,
« GT-Maru-Mono-Bold-Oblique.ttf » and « GTMaruMono-BoldOblique.otf » are three
names, three checksums, one face — and Font Book shows it three times.

The identity of a face is `(nameID 16 else 1, nameID 17 else 2, italic, weight
class, width class)` — typographic family, declared style, and the three OS/2
style axes: an upright and an italic both declaring "Normal", or a 400 and a 700
both declaring "Text", are two faces. `font_analyzer` already stores all five,
so [`duplicate_faces.py`](backend/services/duplicate_faces.py) needs no
migration and no re-parsing. The price of that caution: two exports of one face
whose declared weight differs (800 vs 850) are no longer matched — the miss is
on the safe side.

Reviewing ~900 groups by hand is hours of work, so the resolution is **one
gesture over a deterministic rule** rather than a group-by-group choice. What
the user reviews is the rule's output. Four properties make that safe:

1. **Incomplete or bogus identity is never grouped.** Missing family *or* style,
   or a family reading `false`/`null`/`none`/`undefined` (a tool wrote an empty
   variable), and the font is left alone — a malformed font is stored with
   partial metadata (cf. CLAUDE.md), it must not end up stacked under an empty
   identity where a bulk resolution would trash all but one of them.
2. **Nothing covering several styles is ever proposed for removal.** A variable
   font declares named instances from a single file, a `.ttc` carries several
   fonts; in both cases the stored identity describes only the first. They are
   always kept, and preferred as the keeper — this is « prefer the file that
   covers the most styles », applied where it can be seen.
3. **An installable file is kept first**, and the ranking is total. A TTF/OTF
   beats a richer WOFF (web fonts are never installed), and a face whose
   automatic keepers are all web files (a variable or collection WOFF) also
   keeps its best installable copy. The ranking ends on `file_hash`, so the
   proposal is reproducible. A recommendation that moved between two loads
   would not be reviewable.
4. **No device loses a face.** A redundant file is kept ("protected") when it
   is the only copy of the face on a device that propagates deletions and
   holds it in a managed folder, unless that device keeps an active,
   installable copy of the face or would get one back (`auto_pull` and an
   installable keeper). Devices removed from the UI count too: their agent
   re-registers at its next sync. Protected files are listed with their
   devices before the click and never trashed; a face left with nothing to
   remove drops out of the list but stays counted (`totalProtected`).

The redundant files become confirmed deletions: this is a user's gesture, so
it is durable (no push revives it) and it reaches the devices that opted into
propagation. Devices that did not keep their files — so the library is cleaned
without Font Book being cleaned, until `propagate_deletions` is on for that
machine.

Known gap: a variable font is only matched against the statics it restates when
the style it *declares* coincides. Its `fvar` named instances are not stored;
covering them all would need a migration and a re-analysis of the library. On
the measurement above that is 87 of 918 faces, and the gap always falls the safe
way — those groups go undetected, never mis-resolved.

### 4.6 Accounts and sessions

The font library is **shared** by every account of an instance: an account says
who may come in and who owns a device, not who owns a font. Tables
(`backend/models/user.py`):

| Table | Main columns | Role |
|-------|--------------|------|
| `users` | `email` (unique, lower-case), `password_hash` (argon2id), `role` (`admin`/`member`), `disabled_at` | Accounts |
| `auth_sessions` | `user_id`, `token_hash` (SHA-256), `kind` (`web`/`device`), `device_id`, `label`, `last_used_at`, `expires_at`, `revoked_at` | One row per live connection |
| `invitations` | `email` (nullable: set only by older links), `role`, `token_hash`, `expires_at`, `used_at`, `revoked_at` | Single-use invitation link |
| `devices` | + `owner_user_id` | Every Mac belongs to an account |

- **Tokens** are 32 random bytes shown once and stored as SHA-256. A web session
  lasts `WEB_SESSION_DAYS` (30) and slides with use; a device token never expires
  and is **bound to one device** at its first `POST /api/devices/register`. It
  can then only act for that device (sync, SSE, settings), and never has admin
  rights, even for an admin's account.
- **One account, several Macs**: each `device-login` opens its own session, so
  each Mac is revoked on its own (Settings → My sessions).
- **Roles**: members browse, upload and install; they see and manage only
  their own devices and their own removals (§4.4). Nobody, admin included,
  can remove a font from someone else's Mac. Only admins send fonts to the trash (one by one or by
  resolving duplicates), restore, empty it, confirm held deletions, purge,
  merge devices, manage accounts and trigger the server update.
- **Adding people**: the admin creates an invitation link
  (`POST /api/invitations`) and shares it, nothing else. Whoever opens it
  enters their own email and password (`POST /api/auth/invitations/accept`).
  The link works once, expires after `invitation_days`, and creates a member;
  the role is changed afterwards in the account list. `POST /api/users`
  (direct creation) remains in the API but is no longer offered by the web UI.
- **First launch**: `GET /api/auth/status` says `setupRequired` while no account
  exists; `POST /api/auth/setup` creates the first admin, with no other secret:
  create it right after installing or updating. Devices known before accounts
  are attached to that admin and sign in again with an account. Scripted alternative:
  `FONTSYNC_ADMIN_EMAIL` / `FONTSYNC_ADMIN_PASSWORD`.
- **No outgoing email**: the admin invites with a link they copy
  (`/invite#<token>`, the fragment never reaches the server) and resets
  passwords; a lost admin password is reset with
  `docker exec -it fontsync python -m backend.cli reset-password <email>`.
- **Login** is rate-limited (5 failures per minute per IP and per email) and
  answers the same for an unknown email and a wrong password.
- **No instance token**: the former shared `FONTSYNC_TOKEN` opens nothing any
  more (the server only logs that it can be removed from `.env`), and the agent
  ignores, then drops, a `server.token` key left in its config.
- **Maintenance** (`FONTSYNC_MAINTENANCE=true`, used by the restore script):
  device sessions and `device-login` get 503 while web sessions keep working,
  so the admin can audit before the Macs write anything; `/health` reports it.

## 5. Backend API (FastAPI)

> **Auth (accounts, §4.6):** all of `/api/*`, the SSE stream and the WebSocket require
> an identity: a **web session** (`HttpOnly`, `SameSite=Strict` cookie
> `fontsync_session`, set by `POST /api/auth/login`), a **device token**
> (`Authorization: Bearer`, from `POST /api/auth/device-login`).
> Only `GET /health`, `GET /health/sync` (counts only: Macs whose `listen` is connected,
> and how many of them are sync-overdue, for external monitoring; no name or id), the SPA and the entry points of `/api/auth` listed in
> `backend.auth.PUBLIC_API_PATHS` are public. `/api/*` is checked by an ASGI middleware
> (`AuthMiddleware`) that answers 401 **before the request body is read**, then again by
> each router's `require_auth` dependency; admin routes add `require_admin`. A
> cookie-authenticated write must come from an allowed `Origin`. The interactive API
> docs (`/docs`, `/redoc`, `/openapi.json`) are off unless `FONTSYNC_API_DOCS=true`.
> The WebSocket accepts the session cookie, or a token in the query/header, and refuses
> a foreign browser `Origin` (`backend.host_guard.origin_is_allowed`, `ALLOWED_ORIGINS`).
> Actual prefixes: `/api/auth`, `/api/users`, `/api/invitations`, `/api/fonts`,
> `/api/devices`, `/api/sync`, `/api/font-families`, `/api/stats`, `/api/agent`.

### 5.1 MVP endpoints

#### Fonts

| Method | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/fonts` | List (filters, pagination, sort) |
| `GET` | `/api/fonts/{id}` | Full detail |
| `GET` | `/api/fonts/{id}/file` | Download the file |
| `GET` | `/api/fonts/{id}/preview` | File for @font-face (full file, detail page) |
| `GET` | `/api/fonts/{id}/preview-light` | Light WOFF2 subset (Latin, Greek, Cyrillic, no hinting) for the library list; full file with `no-store` until the subset is built in the background |
| `POST` | `/api/fonts/upload` | Basic upload of file(s) |
| `PATCH` | `/api/fonts/{id}` | Modify the metadata |
| `DELETE` | `/api/fonts/{id}` | Soft delete (tombstone, reason `manual`) |
| `POST` | `/api/fonts/{id}/restore` | Restore — `409` if the file was purged |
| `GET` | `/api/fonts/trash` | Deleted, still-restorable fonts (`purged_at IS NULL`) + count awaiting review |
| `POST` | `/api/fonts/{id}/purge` | Remove the file from storage, keep the row — `409` if the deletion is unconfirmed |
| `POST` | `/api/fonts/trash/empty` | Same, for the whole trash; unconfirmed deletions are spared and returned as `retained` |
| `POST` | `/api/fonts/trash/confirm` | Confirm the held-back quarantines left by versions before personal removals (lets the trash be emptied; uninstalls nothing) |
| `GET` | `/api/me/removals` | My personal removals (fonts I deleted on one of my Macs) |
| `POST` | `/api/me/removals/confirm` | Confirm my removals held back by the threshold |
| `DELETE` | `/api/me/removals/{font_id}` | Put a font back: my Macs may install it again |
| `GET` | `/api/fonts/duplicates` | Faces held by several files, with the keeper picked and the protected files (`protected`, `totalProtected`, `protectedDevices`) — cf. §4.5 |
| `POST` | `/api/fonts/duplicates/resolve` | Move the redundant files to the trash (`dryRun` to count first); reports `protected` |
| `GET` | `/api/fonts/{id}/devices` | On which devices the font is installed |
| `POST` | `/api/fonts/{id}/install/{device_id}` | Request installation (SSE signal → agent) |

> The `/trash*` routes are declared **before** `/{font_id}` — FastAPI resolves in
> declaration order, and `trash` would otherwise be parsed as a font UUID (`422`).

> `POST /{font_id}/activate/{device_id}` and `.../deactivate/{device_id}` set the
> desired state (`device_fonts.active`) and nudge an SSE re-sync; the device
> converges on its next `sync` by moving the file to/from `~/.fontsync/disabled/`
> — never deleted, never removed from other devices. `409` if the font was never
> installed on that device. The `uninstall` route (by hash) remains a **stub**
> (`501` response), deferred beyond the MVP.

**Filters on `GET /api/fonts`:**

| Parameter | Description |
|-----------|-------------|
| `search` | Full-text search (name, family, designer) |
| `classification` | serif, sans-serif, monospace, display, handwriting, symbol |
| `format` | ttf, otf (multiple filters separated by comma) |
| `scripts` | latin, cyrillic, arabic, etc. |
| `is_variable` | true/false |
| `weight_min` / `weight_max` | Weight range (100-900) |
| `sort` | name, created_at, family_name, glyph_count, file_size |
| `order` | asc, desc |
| `page` / `per_page` | Pagination (default 50) |

#### Devices & Sync

| Method | Endpoint | Description |
|---------|----------|-------------|
| `POST` | `/api/devices/register` | Register a device — keyed on `device_id`, hostname only as a fallback; stores the announced `capabilities` (replaced on every call) |
| `GET` | `/api/devices` | List the devices, with `isOnline` (SSE presence) and `syncOverdue` (no agent pass for 30 min) |
| `PATCH` | `/api/devices/{id}` | Update (name, `auto_pull`, `auto_push`, `propagate_deletions`…) |
| `POST` | `/api/devices/{id}/merge` | Absorb duplicate devices, keeping their font registry |
| `DELETE` | `/api/devices/{id}` | Remove from the list — soft delete: its `device_fonts` rows and the library stay; a still-running agent brings it back at its next sync |

> **Identity is the `device_id`, not the hostname.** macOS changes its hostname
> with the network (`.local` under Bonjour, `.home` under DHCP), and an upsert
> keyed on hostname created one row per variant — three for a single Mac mini in
> production. The agent has persisted its `device_id` since its first
> registration; it now sends it, and the server prefers it. A `device_id` the
> server does not know falls back to the hostname, so a wiped database does not
> lock the agent out. `/merge` repairs pre-existing duplicates: it reassigns
> `device_fonts` before deleting, because a survivor with a partial registry
> makes local-deletion detection blind to those fonts, permanently — a font
> already in sync never goes through a transfer that would recreate the row.
| `POST` | `/api/devices/{id}/rescan` | Force a re-scan (SSE signal → agent) |
| `POST` | `/api/sync/delta` | Delta sync: local hashes → differences, plus `to_uninstall` |
| `POST` | `/api/sync/push` | Push font(s) to the server |
| `GET` | `/api/sync/pull/{font_id}` | Pull a font from the server |

> No « queue » endpoint: since the agent is stateless, each `sync` recomputes
> its delta via `POST /api/sync/delta` (the former `sync_queue` table/route was removed).

#### Real time (WebSocket + SSE)

| Endpoint | Description |
|----------|-------------|
| `WS /ws/client` | Frontend ↔ server channel (session cookie; or a token in query `?token=`, URL-encoded) |
| `GET /api/agent/{device_id}/events` | **SSE** server → agent: « re-sync » signal consumed by `listen` |

> The agent has no WebSocket of its own: it only listens to the SSE channel above.
> UI actions aimed at a device go through REST: activate/deactivate set the desired
> state (`device_fonts.active`) and signal a re-sync; install only signals the re-sync
> (the device pulls what it misses according to its `auto_pull` setting).

#### Statistics

| Method | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/stats` | Global stats |

#### System (version & update)

| Method | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/system/info` | Running version, and whether self-update is set up |
| `GET` | `/api/system/backups` | Backup health: latest snapshot (date read from disk, size), last error, last font-mirror pass, `stale` when enabled and no snapshot in 36 h |
| `POST` | `/api/system/update` | Ask Watchtower to pull the image and recreate the container |

> FontSync **never** mounts the Docker socket. A container cannot replace itself
> without access to the daemon, and granting that to an app guarded by a single
> shared token would hand over root-equivalent control of the NAS. The privilege
> stays with a neighbouring **Watchtower** (`--http-api-update`, no periodic
> polling, `--label-enable`), reachable only over the compose network.
>
> Consequence to accept: `POST /api/system/update` may never return — Watchtower
> recreates the container that is answering. That is the success case. The
> frontend therefore waits for `/health` to come back rather than for the
> response, then re-reads the version to say whether anything actually changed.
> Without `WATCHTOWER_URL`/`WATCHTOWER_TOKEN`, the endpoint answers `503` and the
> button is absent from the interface.
>
> The version comes from the `FONTSYNC_VERSION` build arg (CI: semver tag or
> branch name, plus the short SHA). A build without it reports `dev`, which is
> the truth.

#### Families (delivered)

Since the family view is the main view of the library, families
are **implemented** (`/api/font-families` prefix, not `/api/families`):

| Method | Endpoint | Description |
|---------|----------|-------------|
| `GET` | `/api/font-families` | List (with members, filters) |
| `GET` | `/api/font-families/counts` | Family counts, total and per classification (sidebar) |
| `GET` | `/api/font-families/{id}` | Detail of a family |
| `POST` | `/api/font-families` | Create |
| `PATCH` | `/api/font-families/{id}` | Rename / edit |
| `DELETE` | `/api/font-families/{id}` | Delete |
| `POST` | `/api/font-families/merge` | Merge (optional new `name`); the survivor becomes manual and keeps the absorbed names |
| `GET` | `/api/font-families/suggestions` | Grouping suggestions (weight written in the family name) |
| `POST` | `/api/font-families/suggestions/dismiss` | Dismiss a suggestion |
| `POST` | `/api/font-families/regroup` | Maintenance rebuild (auto-grouping; manual families kept) |
| `POST` | `/api/font-families/{id}/reset` | Back to automatic grouping |
| `POST` | `/api/font-families/{id}/fonts` | Move fonts into this family (becomes manual) |
| `POST` | `/api/font-families/{id}/fonts/{font_id}/extract` | Split a style off into a new manual family |
| `PUT` | `/api/font-families/{id}/fonts/{font_id}/style-name` | Server-side style name (`null` = file's name) |
| `PUT` / `DELETE` | `/api/font-families/{id}/like` | Like / unlike for the current account (list filter: `?liked=true`, count: `liked` in `/counts`) |

> Auto-grouping runs on each import/sync (`family_grouper`). Every family
> write route requires the **admin** role (shared library); reading stays open
> to every account. Manual curation is exposed in Manage › Families (cf. §4.2).

### 5.2 Non-implemented endpoints (long-term vision)

Categories, collections, Google Fonts, duplicates, multi-user auth and public
sharing belong to the [`ROADMAP.md`](ROADMAP.md) — **no corresponding endpoint exists
to date**.

### 5.3 Import pipeline

Triggered by a web upload OR by an agent push:

```
1. File reception
   └─► Validation (magic bytes, extension, max size)
   
2. SHA-256 hash
   └─► Exact duplicate? → skip, return the existing font
   
3. Storage (filesystem or S3 depending on config)
   
4. fonttools parsing (wrapped in try/catch — never reject a font)
   ├─► 'name' table: family, subfamily, designer, version, license...
   ├─► 'OS/2' table: weight, width, panose, italic/oblique
   ├─► 'cmap' table: codepoints → scripts/languages
   ├─► 'fvar' table: variable axes (if applicable)
   ├─► 'post' table: isFixedPitch
   └─► 'maxp' table: glyph count
   
5. Auto-classification (heuristic: Panose + name + isFixedPitch)
   
6. Insertion into the database
   
7. WebSocket notification → font.added (all connected clients)
```

Accepted formats: **TTF, OTF** (installable by the agent). **WOFF, WOFF2**: accepted for storage and previewable in the browser, but not offered for system installation (these are web-only formats). **TTC**: each font of the TrueType Collection is extracted individually.

---

## 6. Python client agent (MVP)

> **Stateless** architecture (delivered). The agent **is not a WebSocket daemon**: it is a
> **stateless `sync` command** triggered by launchd, plus a small `listen` process that only
> relays the server's SSE signal.

### 6.1 Role

The agent is the critical component of the MVP — it is what makes FontSync more than a simple font host. It breaks down into **two executables with no mutable persistent state**:

- **`fontsync sync`** — short, idempotent command, executed then terminated:
  `discover (Core Text + directories) → hash (with cache) → register/update device → POST /sync/delta → push the unknown ones → pull the missing ones (if auto_pull) → install → exit`.
- **`fontsync listen`** — minimal long-lived process (launchd `KeepAlive`): opens the **SSE** connection to the server and, on each signal, **triggers `sync`** (debounce ~2 s). Zero state, zero hash.

The server (NAS, always on) is the **source of truth**. The agent always starts from the real disk state — no set of hashes in memory to maintain between two executions.

### 6.2 `sync` triggers

The `sync` command is **identical regardless of its source**. Three triggers (launchd):

| Trigger | launchd mechanism | Role |
|-------------|-------------------|------|
| Local change | `WatchPaths` on `~/Library/Fonts` (option `/Library/Fonts`) | Reactive push of fonts added locally |
| Remote signal | `listen` process (SSE) → `launchctl kickstart` of the `sync` job | Reactive pull when a font becomes available |
| Safety net | `StartInterval` (~600 s) + `RunAtLoad` | Catch-up for missed events |

**One sync at a time.** Every trigger, plus the app's "Sync now", can start a
sync; two interleaved runs would see each other's file moves half-done and
declare an incomplete library. `run_sync` therefore:

1. leaves a request (`~/.fontsync/sync.rerun`), **then** tries an `flock` on
   `~/.fontsync/sync.lock` (released by the kernel if the process dies);
2. if the lock is taken, it returns at once ("deferred") — the holder will see
   the request;
3. the holder consumes the request at the start of each pass and runs another
   pass while one is present (at most three extra passes), checking once more
   after releasing the lock so that a request made at that moment is served.

`listen` does not sync in its own (possibly outdated) process: it leaves the
request and asks launchd to start the job (`kickstart` **without** `-k`, so a
running sync is never killed — the request gives it another pass), re-checking
a few seconds later that the request was served. It only does so on the real
profile with the job loaded; simulated profiles and the test harness run the
locked sync in process and never call `launchctl`. The app's interactive calls
use `sync --wait`, which waits for the lock instead of reporting a sync that did
not run as a success.

#### Font discovery via system APIs

| OS | Discovery API | Managed directories (per-user) |
|----|-------------------|---------------------------|
| macOS | Core Text via `pyobjc` | `~/Library/Fonts`, `/Library/Fonts` |
| Linux | `fc-list` (fontconfig) | `~/.local/share/fonts`, `/usr/local/share/fonts` |
| Windows | DirectWrite via `ctypes` | `%LOCALAPPDATA%\Microsoft\Windows\Fonts` |

The read-only system directories (`/System/Library/Fonts` on macOS, `/usr/share/fonts` on Linux, `C:\Windows\Fonts` on Windows) are **not managed** — these are OS fonts we don't want to sync. (MVP: macOS prioritized.)

#### Local hash cache

Computing the SHA-256 of hundreds of files on each `sync` would be costly. The agent maintains a `(path, size, mtime) → hash` cache in `~/.fontsync/`: only new or modified files (changed mtime/size) are re-hashed. A scan of 500 fonts becomes nearly free after the first time. **This is the only state persisted on the agent side — purely a cache, reconstructible.**

### 6.3 First synchronization

The first `sync` does the bulk of the work (empty cache → everything is hashed):

1. `discover`: enumerates fonts via Core Text + the managed directories.
2. SHA-256 hash of each file (empty cache on the first pass).
3. Register / update the device with the server (`POST /api/devices/register`).
4. Sending the delta (`POST /api/sync/delta`).
5. Push the fonts unknown to the server.
6. Pull the missing fonts if `auto_pull`.

The subsequent `sync` runs are nearly instantaneous thanks to the cache.

### 6.4 Sync protocol

**Registration:** the agent registers with name, hostname, OS, version → receives/reuses a `device_id` (persisted locally, cf. config).

**Delta sync:** the agent sends its hashes → the server responds with:
- `unknown_to_server`: fonts to push. A font **deleted** on the server never
  appears here — it is *known*, and listing it as unknown made the machine that
  still held the file push it back on every single sync (cf. §4.4)
- `missing_on_device`: fonts available to pull
- `already_synced`: up to date
- `deleted_on_server`: how many of the declared fonts have fallen (informative)
- `to_uninstall`: fonts to remove from this device — empty unless
  `propagate_deletions` is on, and never a quarantine awaiting review
- `to_deactivate`: fonts *this* device has deactivated (`device_fonts.active =
  false`) among what it just declared — always computed, no device-level gate
  needed (each entry is already a single explicit gesture on this exact
  device). No symmetric `to_activate`: the default is active, so "should be
  active" just means "hash absent from `to_deactivate`" — the agent compares
  that against what it just found in `~/Library/Fonts` and `disabled/` and
  converges locally, never reindexing a font that's already in place

The delta computation itself (`compute_delta`) is a **pure read** (no writes, no
`commit` in the middle). Interpreting *disappearances* writes, so it lives in the
router, before the delta, so that this same response already reflects it.

**Push:** for each font in `unknown_to_server`, the agent sends the file (`POST /api/sync/push`). The server import is **idempotent** on the `file_hash` (two concurrent pushes of the same hash → a single font). The server then emits the SSE `sync` signal to the other relevant devices.

**Pull:** for each font in `missing_on_device`, if `auto_pull: true`, the agent downloads (`GET /api/sync/pull/{font_id}`) and installs. The server reliably records the `device_font` association. If `auto_pull: false`, nothing is installed automatically — the user triggers the installation via the frontend (relayed to the agent).

### 6.5 Font installation per OS

The agent always installs **per-user** (no admin rights required):
- **macOS**: copy into `~/Library/Fonts/`
- **Linux**: copy into `~/.local/share/fonts/` + fontconfig cache rebuild
- **Windows**: copy into the per-user directory + HKCU registry write

After installation, the agent can display a system notification: "Inter font installed — restart your design applications to use it".

### 6.6 Deletion behavior

**Nothing is deleted on a device unless `propagate_deletions` is on for it**
(default `false`), and even then only fonts **its own account** deleted on
another of its Macs — never the library trash, never another account. That setting is deliberately separate from `auto_push` /
`auto_pull`: those two words promise only *to send* and *to install*, and turning
them on must not become destructive. Server-side rules and thresholds: §4.4.

The setting gates **one direction only: uninstalling here**. A device's own
disappearances are always interpreted (§4.4), whatever its setting. Gating that
half too made local deletion impossible, and the failure was silent: the server
concluded nothing, `missing_on_device` offered the font back, and `auto_pull`
reinstalled it — measured at 31 s between the gesture and its undoing.
Recording a disappearance destroys nothing: it is a personal removal, undoable
in one click, and only the same account's devices that opted in ever lose a
file.

With the setting off, this device therefore keeps every file it has; what it
stops doing is *taking orders* — a font deleted elsewhere is never uninstalled
here.

Uninstall is **guarded by hash** ([`agent/font_installer.py`](agent/font_installer.py)):
only a file whose content matches the requested hash is removed, so a personal
font that merely shares a filename is never touched. Identification stays
stateless — derived from the real disk, not from a mutable manifest.

Two agent-side properties make the whole thing safe, both in
`_declared_fonts` ([`agent/sync_command.py`](agent/sync_command.py)):

- **`~/.fontsync/disabled/` is declared.** `deactivate_font` moves files there
  and it belongs to no `scan.directories`. Staying silent about it would tell
  the server those fonts no longer exist — they would be quarantined and erased
  from every machine, for the crime of having been deactivated.
- **Discovery is anchored to the disk**, not to Core Text alone
  ([`agent/discovery.py`](agent/discovery.py)). macOS's font index can go stale
  (cf. [`agent/font_registry.py`](agent/font_registry.py)) and stop reporting a
  file that is plainly there. That was harmless while discovery only ever
  *added*; now that absence means deletion, it would erase the font everywhere.
  The directory scan is authoritative on "the file exists"; Core Text only adds
  what it sees beyond the scanned folders.

### 6.7 Real-time channel (SSE)

No more WebSocket on the agent side (no backoff reconnection, no « on-restoration » delta-sync either). The **`listen`** process opens an **SSE** connection (`GET /api/agent/{device_id}/events`) via `httpx.stream`. On each `sync` event received, it triggers the `fontsync sync` command (debounce ~2 s). Resilience is reduced to a **trivial reconnection loop** (sleep + retry); the launchd `StartInterval` serves as a net. Since the event is a simple signal, there is no data to interpret → no possible desynchronization.

### 6.8 Configuration

`~/.fontsync/config.yaml` file (cf. [`agent/config.py`](agent/config.py)):
- `server.url`: URL of the FontSync server
- `server.device_token`: this Mac's **device token** (from `fontsync-agent login` or the app), sent in `Authorization: Bearer`
- `server.account_email`: the account the Mac is signed in to (display only)
- `server.device_id`: device identifier (received at registration, **persisted**)
- `scan.directories`: managed directories (default `~/Library/Fonts`, `/Library/Fonts`)
- `scan.ignore_patterns`: patterns to ignore (default `.*`, `System*`)
- `sync.auto_pull`: auto-install fonts from the server (default `false`)
- `sync.auto_push`: auto-push local fonts (default `true`)

> `auto_pull`/`auto_push` are only the values sent at the **first** `register`:
> after that, the server prevails (driven via the frontend). There is no longer
> an `interval_minutes` (replaced by the launchd `StartInterval`). The config `save()`
> preserves the persisted identity (`device_id`/tokens).

### 6.9 Triggering from the frontend

There is no longer a local `localhost:7850` endpoint (the CORS/mixed-content constraint disappears). To install a font on a device, the frontend calls `POST /api/fonts/{id}/install/{device_id}` on the **server**; the server emits the SSE `sync` signal to the relevant device, which pulls and installs on the next `sync` (according to its `auto_pull` setting). No CORS workaround needed.

### 6.10 macOS packaging

Much less critical than with a `.app` daemon (we now only have a `sync` CLI + a small `listen`). Chosen packaging: **relocatable Python venv embedded** in the signed/notarized Mac app (no PyInstaller). Installation is done via two **LaunchAgents**:
- `com.fontsync.sync.plist`: `WatchPaths` + `StartInterval` ~600 s + `RunAtLoad`
- `com.fontsync.listen.plist`: `KeepAlive` + `RunAtLoad`

loaded/unloaded by `launchctl bootstrap` / `bootout`.

A loaded job is not a working one: when the interpreter named in the plist disappears (app moved, updated or rebuilt), launchd keeps the job loaded but every spawn fails (`last exit code = 78`). Hence:
- `fontsync-agent status` (and the app's menu/preferences) report the **actual** state read from `launchctl print`: active, active with a failed last run (server unreachable at login — not a breakdown), failing (spawn failure, exit 78/126/127), interpreter missing, unknown (unreadable output, never "active" by default) or absent. Non-zero exit unless both jobs are healthy.
- `fontsync-agent doctor` compares the interpreter written in the installed plists with the current one; `setup` rewrites them.
- `setup` refuses an interpreter from the app's build folder (`macos-app/build/`, wiped by the next build) unless `--allow-dev-python`.
- At launch, the app reinstalls the LaunchAgents when they point to a missing interpreter, to another copy of the app or to a build venv, or when the app was updated (which also restarts `listen` on the new code). It only does so from an `Applications` folder, never from a DMG or a translocated app (refused with a message), never takes over an agent installed on purpose (Homebrew, development venv), and repairs the same mismatch at most once per version.

---

## 7. Frontend (Vue 3 + shadcn-vue)

### 7.1 MVP pages

| Route | Page | Description |
|-------|------|-------------|
| `/` | Dashboard | Stats, recently added fonts, connected devices |
| `/fonts` | Library | Font grid with filters and search |
| `/fonts/:id` | Font detail | Preview, waterfall, metadata, languages |
| `/devices` | Devices | Connected machines, sync state, config |
| `/trash` | Trash | Deleted fonts: restore, empty, confirm held-back quarantines |
| `/settings` | Settings | Server configuration |

Pages added by phase:

| Phase | Routes |
|-------|--------|
| Phase 4 | `/families`, `/families/:id`, `/categories`, `/collections`, `/collections/:id` |
| Phase 5 | `/google-fonts`, `/duplicates` |

### 7.2 Real time (WebSocket)

The frontend establishes a WebSocket connection on load (`WS /ws/client`) and maintains it throughout the session. All changes are reflected instantly:

- New font added (by an agent or an upload) → appears in the grid without refresh
- Font deleted → disappears from the grid
- Device connected/disconnected → update of the Devices page
- Sync in progress → progress indicator in the header

In case of WebSocket connection loss, the frontend attempts an automatic reconnection and displays a "Reconnecting..." indicator in the interface.

### 7.3 Key components

#### FontCard

Each card displays:
- A live render in the font (loaded via `FontFace API` + Intersection Observer for lazy loading)
- Name + style
- Classification + number of glyphs
- Main language/script badges
- "Download" button (if no agent) or "Install" button (REST call; the server signals the device over SSE)

**Lazy loading**: fonts are only loaded via @font-face when the card enters the viewport. Fonts outside the viewport are unloaded to save memory.

#### FontPreview (detail page)

- **Interactive preview**: customizable text (default: pangram), rendered in the font
- **Waterfall**: sizes 12, 16, 20, 24, 32, 48, 64, 72px
- **Metadata**: all the fonttools info
- **Languages**: script badges with coverage
- **Glyphs**: paginated grid of available characters
- **Presence**: on which devices this font is installed (device icons)
- **File info**: format, size, hash, date added, source

#### Filters

Combinable filter panel: text search, classification, format (TTF/OTF), scripts/languages, weight range (slider), Variable Fonts only, multi-criteria sort.

#### DevicePage

List of registered devices with: name, OS, last connection, sync state (idle/syncing/error), number of synced fonts. Ability to trigger a re-scan from the interface. Real-time indicator of each agent's connection.

### 7.4 Agent detection

Rather than contacting `localhost:7850` (CORS/mixed-content problem over HTTPS), detection goes through the **server's WebSocket**. The frontend knows which agents are connected thanks to the `device.connected`/`device.disconnected` events. To ask a device to install a font, the frontend calls the server's REST endpoint (`POST /api/fonts/{id}/install/{device_id}`), which signals that device over SSE; the frontend WebSocket only carries server → browser events.

---

## 8. Deployment

### 8.1 Local NAS (Docker Compose)

Default configuration for a Synology NAS or similar:

**A single Docker service**: `fontsync` (FastAPI + static Vue 3 + embedded SQLite). No more `db` service, no more Postgres healthcheck, no more `pg_data` volume.

Environment variables:
- `DATABASE_URL`: SQLite path, default `sqlite+aiosqlite:////data/fontsync.db`
- `STORAGE_BACKEND`: `filesystem` (default)
- `FONT_STORAGE_PATH`: path of the mounted volume (default `/data/fonts`)
- `GOOGLE_FONTS_API_KEY`: optional

Volumes: one for the fonts, one for the SQLite file (`/data`). With `journal_mode=WAL`, plan for the `-wal`/`-shm` files to live next to the `.db` in that same volume.

Access: port 8080 locally, reverse proxy (Traefik / Nginx Proxy Manager) for remote HTTPS access. The reverse proxy must let through the **frontend WebSocket** and the agent's **SSE stream** (no buffering on the SSE endpoint).

### 8.2 European cloud server

For a cloud deployment, the same Docker images are used with a few adjustments:

| Provider | Recommended service | Font storage | Notes |
|----------|-------------------|----------------|-------|
| **Scaleway** (FR) | Serverless Containers or VPS (Stardust/DEV1) | Scaleway Object Storage (S3-compatible) | French, GDPR, good price |
| **Hetzner** (DE) | VPS (CX22+) + Docker Compose | Attached volume or MinIO | German, excellent value for money |
| **OVHcloud** (FR) | VPS or Managed Kubernetes | OVH Object Storage (S3-compatible) | French, FR datacenters |

Environment variables for cloud mode:
- `STORAGE_BACKEND`: `s3`
- `S3_ENDPOINT`: URL of the S3-compatible service
- `S3_BUCKET`: bucket name
- `S3_ACCESS_KEY` / `S3_SECRET_KEY`: credentials
- `S3_REGION`: region

The NAS vs. cloud choice does not impact the agent or the frontend — only the server config changes.

---

## 9. Project structure

```
fontsync/
├── docker-compose.yml
├── docker-compose.cloud.yml          # Override for cloud deployment
├── Dockerfile
├── requirements.txt
├── alembic.ini
├── alembic/
│   └── versions/
│
├── backend/
│   ├── main.py                        # FastAPI app, static files, WebSocket
│   ├── config.py                      # Pydantic BaseSettings
│   ├── database.py                    # SQLAlchemy async
│   ├── models/                        # SQLAlchemy models
│   ├── schemas/                       # Pydantic schemas
│   ├── routers/                       # Endpoints (fonts, devices, sync, stats, ws)
│   ├── services/
│   │   ├── font_analyzer.py           # fonttools parsing
│   │   ├── font_importer.py           # Import pipeline
│   │   ├── storage.py                 # Filesystem / S3 abstraction
│   │   ├── sync_manager.py            # Sync logic
│   │   ├── ws_manager.py              # WebSocket manager (connections, broadcast)
│   │   ├── family_grouper.py          # (Phase 4)
│   │   ├── duplicate_detector.py      # (Phase 5)
│   │   └── google_fonts.py            # (Phase 5)
│   └── utils/
│
├── agent/
│   ├── __main__.py                    # CLI entry point (sync/listen/setup/teardown/status/doctor)
│   ├── config.py                      # Read/write config.yaml (url, device token, device_id)
│   ├── discovery.py                   # Font discovery (Core Text macOS + directories)
│   ├── scanner.py                     # Scan + hashing of font directories
│   ├── hashing.py                     # SHA-256 hash of files
│   ├── hash_cache.py                  # Local hash cache (path, size, mtime)
│   ├── sync_command.py                # Stateless `sync` command (delta computation)
│   ├── sync_client.py                 # HTTP client (httpx) to the server
│   ├── listen_command.py             # `listen` process: SSE → re-triggers `sync`
│   ├── font_installer.py             # Install/uninstall per OS (per-user)
│   ├── launchd_setup.py               # setup/teardown of the LaunchAgents (macOS)
│   └── paths.py                       # Locations (~/.fontsync, logs)
│
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   ├── src/
│   │   ├── App.vue
│   │   ├── main.ts
│   │   ├── router/
│   │   ├── stores/                    # Pinia (fonts, devices, filters, ws)
│   │   ├── composables/
│   │   │   ├── useFontPreview.ts      # dynamic @font-face + lazy loading
│   │   │   ├── useWebSocket.ts        # WS connection + auto reconnection
│   │   │   └── useInfiniteScroll.ts
│   │   ├── components/
│   │   │   ├── fonts/                 # FontCard, FontGrid, FontPreview, FontWaterfall, etc.
│   │   │   ├── devices/               # DeviceList, DeviceStatus
│   │   │   ├── filters/               # FilterPanel, SearchBar
│   │   │   ├── layout/                # AppSidebar, AppHeader, AppLayout
│   │   │   └── ...                    # Folders added by phase
│   │   └── pages/
│   └── dist/
│
└── scripts/
    ├── setup_dev.sh
    └── build_agent.sh
```

---

## 10. Constraints and points of attention

### Technical constraints

| Constraint | Impact | Mitigation |
|------------|--------|------------|
| **CORS / mixed-content (agent ↔ frontend)** | HTTPS frontend cannot contact local HTTP agent | Go through the server: REST call, then SSE re-sync signal to the agent |
| **Malformed fonts** | fonttools can crash | Systematic try/catch, store with partial metadata |
| **Browser memory** | 500+ @font-face fonts saturate the RAM | Lazy loading + unload outside viewport |
| **Slow initial scan** | SHA-256 of 500+ files ~30s | Explicit UX with progress, then real-time watcher |
| **TrueType Collections (.ttc)** | One file = several fonts | Extract each font individually (fonttools) |
| **Design apps ignore the font cache** | Font installed but invisible in Photoshop/Figma | "Restart [app]" notification |
| **WebSocket behind reverse proxy** | Nginx/Traefik must support WS | Specific reverse proxy config (upgrade headers) |
| **WOFF/WOFF2** | Web formats, not system-installable | Accept for storage, preview, do not offer for installation |

### Technical decisions

- **Auth = accounts** (admin + members) sharing **one** font library, one session per browser or Mac (§4.6); no shared instance token
- **SQLite** as the database (single-user); Postgres reserved for a possible multi-user (long term)
- **Soft delete** (`deleted_at`) for all deletions
- **UUID** for all PKs (portable SQLAlchemy type)
- **The server (NAS, always ON) is the source of truth**; the agent is **stateless**
- **The agent can uninstall** local fonts on the user's explicit order via the frontend, but the font stays on the server
- **WebSocket** for the **frontend** channel; **SSE** for the « re-sync » push to the agent (no WebSocket on the agent side)
- **launchd** drives the agent: `WatchPaths` (reactive push) + `listen`/SSE (reactive pull) + `StartInterval` (net). No more `watchdog` file watcher.
- **Per-user font installation** — never any admin rights required
- **Storage abstraction** from the start (filesystem / S3)

### Conventions

- **Backend**: Python 3.12+, type hints, async/await, ruff
- **Frontend**: TypeScript strict, Composition API `<script setup>`, prettier
- **API**: REST, kebab-case URLs, camelCase JSON
- **DB**: snake_case, UUID PK
- **Git**: Conventional Commits

---

*Technical reference of the delivered architecture (0.0.1).*
*The schema excerpts are illustrative: the source of truth for the code remains `backend/` and `agent/`.*
