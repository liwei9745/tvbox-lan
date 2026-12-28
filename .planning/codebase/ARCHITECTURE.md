<!-- refreshed: 2026-12-29 -->
# Architecture

**Analysis Date:** 2026-12-29

> **Working-tree note:** This map was written from the working tree on branch `feat/detection-p0`. The tree was being edited concurrently while it was written: `admin/admin.py` and `admin/assets/pages/library.js` were modified, `admin/source_agent.py` and `tools/media-probe.py` changed, `docs/源测试体系.md` gained entries 42–43, and `admin/health_score.py`, `admin/doh_pin.py`, `tests/test_health_score.py`, `tests/test_health_metrics.py`, `tests/test_media_check.py`, `tests/test_media_probe_service.py`, `tests/test_deep_probe_rules.py`, `tests/test_doh_pin.py`, `tests/test_fetch_resilience.py` and `tests/test_cms_doh_fallback.py` appeared uncommitted. Anchors below were re-resolved from the live file at write time (admin.py then had 11969 lines) and can drift again; treat function names as the stable anchor, and treat in-flight items (flagged inline) as not yet settled.

## System Overview

```text
┌───────────────────────────────────────────────────────────────────────────────┐
│ Clients: TVBox/FongMi/OK影视/天光云影 · ArcaneTV (arcane.json) · 猫影视/CatVod │
│          Browser workbench (/app) · Electron desktop shell · Android WebView   │
└───────────────┬──────────────────────────────┬────────────────────────────────┘
                │ published configs / media    │ /api/* + /app
                ▼                              ▼
┌──────────────────────────────┐  ┌───────────────────────────────────────────────┐
│ :18080 nginx (static)        │  │ :18090 tvbox-admin  admin/admin.py             │
│ www/tvbox.json ok.json ...   │  │ SPA admin/app.html + admin/assets/pages/*.js   │
│ www/py www/js www/catpaw     │  │ source library · detection · publish · backup  │
└──────────────────────────────┘  └────┬────────────────┬───────────────┬──────────┘
                                       │ HTTP           │ HTTP          │ HTTP
                          ┌────────────▼──────┐  ┌──────▼─────────┐  ┌─▼──────────────┐
                          │ :18091 player      │  │ :18098 media   │  │ :18097 jsdev   │
                          │ player.py + runner │  │ probe (ffprobe)│  │ worker.mjs     │
                          │ /cms /p /r /parse  │  │ media-probe.py │  │ Node vm/workers│
                          └────────────────────┘  └────────────────┘  └────────────────┘
External: Globalping API · GitHub API/Releases · ADB agent :18099 · engine agent :18101 (legacy)
Storage : data/*.json · data/records.jsonl · data/audit.log · data/backups/ · www/*
```

**Run modes (same modules, different hosts):**

- **All-in-one Docker (recommended):** `docker-compose.allinone.yml` + `server/entrypoint.sh` launch nginx (80→18080), admin (8000→18090), player (8001→18091) and the Node worker (18097, host loopback by default) in one container with `ROOT=/srv`.
- **Legacy multi-container:** `docker-compose.yml` + root `nginx.conf` run `tvbox-lan` (nginx), `tvbox-admin`, `tvbox-player`, `tvbox-jsdev` separately; `deploy.sh` deploys this layout.
- **Standalone server / integrated desktop:** `server/standalone.py` starts player in a thread and admin in-process, spawns the bundled Node worker on loopback, and keeps data in `~/.tvbox-lan` (or `TVBOX_DATA`). `apps/tvbox-lan-desktop/main.js` supervises that server binary.
- **Android:** `ServerService.kt` starts Chaquopy and calls `tvbox_boot.boot()` (`apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py:13`), loading admin+player in-process on 18090/18091; `NodeBridge.kt` runs `tools/jsdev/worker.mjs` on embedded nodejs-mobile at `127.0.0.1:18097` (eager or on-demand).
- **Optional sidecars:** media-probe (`tools/media-probe.py`, 18098), ADB agent (`tools/adb-agent.py`, 18099), legacy engine agent (`tools/engine-agent.py`, 18101), parse bridge (18092, external service referenced by `PARSE_BRIDGE`), IPTV API (`live-iptv-api/`, 18081).

## Component Responsibilities

| Component | Responsibility | File |
|-----------|----------------|------|
| Workbench SPA | Hash-routed pages; API calls; SSE progress; TV/remote navigation | `admin/app.html`, `admin/assets/core.js`, `admin/assets/pages/*.js` |
| Admin HTTP/API | Routing, auth, static assets, JSON endpoints, published-config serving | `admin/admin.py` (`Handler` at :3966) |
| Detection orchestration | Quick-check pipeline, CMS/JS/Conflux/deep/TV scans, status convergence, health summary | `admin/admin.py` (`start_quick_check`, `cms_scan`, `js_scan`, `conflux_scan`, `start_deepscan`, `health_summary`) |
| Health scoring | Explainable multi-dimension score (search/detail/play) from `data/health.json`; shadow mode (display/sort/collection only) | `admin/health_score.py` |
| Config shells / publish | Filter library and emit TVBox/OK/TGY/CatVod/live/catpaw outputs; export zip | `admin/shells.py`, `admin/admin.py` (`published_cfg`, `publish`) |
| Py player | Execute `base.spider` sources; CMS bridge; media proxy; HLS rewrite | `player/player.py`, `player/runner.py`, `player/base/spider.py` |
| JS/Conflux runtime | Node HTTP executor with queue/cancel; CatVod host shims; ESM bundling; Conflux runner | `tools/jsdev/worker.mjs`, `tools/jsdev/lib/catvod-host.mjs`, `tools/jsdev/conflux-run.mjs`, `tools/jsdev/lib/sync-http*.mjs` |
| Media probe | ffprobe helper (metrics + error codes) plus admin-side Range/HLS/first-segment checks | `tools/media-probe.py`, `admin/admin.py` (`_fetch_head`, `_media_check_detail`, `_probe_media`) |
| External multinode | Globalping HTTP measurements, per-key cache, status override | `admin/admin.py` (`gp_http`, `multinode_*`), `data/multinode.json` |
| DNS / DoH fallback | Same-host re-check over DoH-resolved, socket-pinned HTTP(S) after network-class CMS failures (fallback only) | `admin/doh_pin.py`, `admin/admin.py` (`cms_probe` → `doh_pin.fetch`) |
| Device evidence (L5) | Local FongMi API playback push/poll; ADB TV verify; manual L5 notes; persistent evidence | `admin/player_clients.py`, `admin/validation_evidence.py`, `admin/admin.py` (`start_tvverify`, `api_l5`), `tools/tv-verify.py`, `tools/adb-agent.py` |
| Source precheck / advice | Read-only HTTP/MD5 static check; deterministic diagnosis advice | `admin/source_network.py`, `admin/source_agent.py` |
| Import / catalog | Inbox/URL/JSON/JS/CMS/subscription import, dedupe, presets, source packs | `admin/admin.py` (`import_any`, `_import_json`, `api_import_js`), `admin/source_catalog.py` |
| Backup / sync | Portable ZIP, WebDAV, peer sync, rollback, update backups | `admin/portable_backup.py`, `admin/service_sync.py`, `admin/admin.py` |
| Device connections | Local-only SSH/ADB profiles and diagnostics | `admin/device_links.py` |
| Android host | Foreground service, Chaquopy boot, embedded Node bridge, update bridge | `apps/tvbox-lan-android/app/src/main/...` (`ServerService.kt`, `NodeBridge.kt`, `MainActivity.kt`, `UpdateBridge.kt`, `tvbox_boot.py`) |
| Desktop host | Electron window, bundled-server supervision, LAN discovery | `apps/tvbox-lan-desktop/main.js`, `renderer/index.html`, `boot-startup.js` |
| Ops agents / CLIs | ADB agent, media-probe service, TV verify CLI, legacy engine agent, APK verifier | `tools/adb-agent.py`, `tools/media-probe.py`, `tools/tv-verify.py`, `tools/engine-agent.py`, `tools/verify_android_apks.py` |

## Pattern Overview

**Overall:** Modular monolith over JSON/JSONL files. One Python process (`admin/admin.py`, stdlib-only) owns state transitions and orchestrates external probe runtimes over HTTP; each probe runtime is independently replaceable or embedded.

**Key Characteristics:**
- **Evidence-layered verification** — probe results land in separate files (`engine_probe`, `deepscan`, `l5_tv`, `conflux_probe`, `multinode`, `validation_evidence`, `health`); user-facing status is derived by `unified_status` and merged by `health_summary`, not stored as a single mutable boolean on the site.
- **Isolation at the edges** — py spiders run in a subprocess (`player/runner.py`) or in-process only on Android; JS runs in Node worker threads/child processes; long scans run in background daemon threads and are polled or SSE-streamed; only bounded single-item checks run inline in request handlers.
- **Runtime-adaptive wiring** — `update_runtime()` classifies the host as `docker`/`server-*`/`desktop-*`/`android`; `detection_capabilities()` gates quick-check phases; `js_dev_active()` picks remote vs local vs embedded executor and falls back.
- **File-backed config with backup-before-write** — every site-library mutation goes through `save_cfg()` → `backup_cfg()` → `atomic_write()` → `publish()`; each subsystem has its own JSON file so a probe failure does not corrupt the library.
- **Advisory-only helpers** — `source_agent` returns advice without mutating; `source_network` only performs static HTTP/MD5 checks without executing scripts.
- **Additive transport fallbacks** — CMS list goes direct → proxy → DoH-pinned fetch only on network-class failures or an empty list; media verdicts carry error codes so probe/environment failures do not downgrade a source.
- **Legacy compatibility kept in place** — `start_engine_scan`/`engine_probe_one`/`engine-agent` and `/api/engine/scan`, `/api/cms-scan` still exist; the default quick check and the 6h `engine_loop` no longer call the KO engine.

## Layers

**Workbench UI:**
- Purpose: operator console (dashboard, detection center, library, clients/subscriptions, settings, update, backup, devices).
- Location: `admin/app.html`, `admin/assets/core.js`, `admin/assets/pages/*.js`, `admin/assets/*.css`.
- Contains: hash-routed ES modules (`route(name, handler)` in `admin/app.html` around line 148+), fetch wrapper `api()`, SSE client `connectEvents()`, page modules (`stage.js`, `library.js`, `import.js`, `settings.js`, `clients.js`, `devices.js`, `update.js`, ...), and tabbed host composition (`pages/host.js`).
- Depends on: admin JSON API + SSE (`/api/events`).
- Used by: browser `/app`, Android WebView, Electron shell.

**API & orchestration:**
- Purpose: HTTP routing, auth, request validation, job management, evidence merge, status/publish decisions.
- Location: `admin/admin.py` (`Handler`, `start_quick_check`, `cms_scan`, `js_scan`, `conflux_scan`, `health_summary`, `publish`, ...); pure helpers in `admin/shells.py`, `admin/source_catalog.py`, `admin/health_score.py`, `admin/subscription_policy.py`.
- Contains: the monolith (~11969 lines at analysis), background loops, in-memory job dicts (`QUICK`, `DEEP`, `ENGSCAN`, `STAGE`, `TVVERIFY`, `MULTI`, `CRAWL_JOB`), and caches (`_JS_DEV_ACTIVE_CACHE`, `_JS_JOB_ROUTES`).
- Depends on: player HTTP, jsdev HTTP, media-probe HTTP, ADB agent HTTP, Globalping, GitHub, local filesystem.
- Used by: workbench, direct API callers, Android/standalone hosts.

**Probe / execution runtimes:**
- Purpose: actually touch sources and media.
- Location: `player/player.py` + `player/runner.py` + `player/base/spider.py`; `tools/jsdev/worker.mjs` + `lib/*` + `conflux-run.mjs`; `tools/media-probe.py`; `tools/adb-agent.py`; `tools/tv-verify.py`; `tools/engine-agent.py`.
- Contains: py spider subprocess executor, CatVod/FongMi JS host shim, Conflux extension runtime, ffprobe wrapper, ADB TV verification.
- Depends on: source content (`.py`, `.js`), network, ffprobe, Node, adb.
- Used by: admin orchestration and CLI users (`run-spider.mjs`, `tv-verify.py`, `adb-agent.py`).

**Persistence & publishing:**
- Purpose: durable JSON state, backups, generated client configs.
- Location: `data/` (see State Management), `www/` outputs, `admin/shells.py`, `admin/portable_backup.py`.
- Contains: `sites.json` source library, per-probe result files, `publish.json`, `subscription_policy.json`, `backups/`, `versions/`.
- Depends on: filesystem only (atomic writes).
- Used by: admin API, nginx static serving, Android in-process admin.

**Edge / external services:**
- Purpose: multi-node reachability, ADB device control, legacy engine probing, IPTV.
- Location: Globalping (`gp_http` in `admin/admin.py`), GitHub API (update + git-data push), `tools/adb-agent.py`, `tools/engine-agent.py`, `live-iptv-api/`, `openclash/` (router split rules, not part of the server).

## Data Flow

### Primary Request Path — one-click detection (`POST /api/check/quick`)

1. **Trigger and polling** — `Handler.do_POST` (`admin/admin.py:5198`) reads flags `deep` (default true), `auto_promote` (true), `tv`, `js` (true), `js_deep`, `tv_host` and calls `start_quick_check` (`admin/admin.py:9440`). Progress is read via `GET /api/check/quick` (`{"state": dict(QUICK), "summary": health_summary()}`) and pushed over SSE by `stream_events` (`admin/admin.py:6028`), which emits `engine/deep/stage/tv` snapshots every second for up to 30 minutes.
2. **Capability gating** — `start_quick_check` calls `detection_capabilities(update_runtime(), tv_host)` (`admin/admin.py:11325`): no ready JS executor drops JS/Conflux; no player drops deep; no ADB host or local FongMi API drops TV. Skipped phases are recorded in `QUICK["skipped"]`. A daemon worker thread runs the phases.
3. **Phase `cms-scan` (authoritative for CMS)** — `cms_scan(progress=True)` (`admin/admin.py:10514`) selects sites whose `api` starts with `http` and are `type=1` or match `CMS_RE` (`provide/vod` or `api.php`), then runs `cms_probe` (`admin/admin.py:2386`) in a `ThreadPoolExecutor(max_workers=8)`:
   - `ac=list` via `_fetch_json` (retries/backoff via `_http_get_bytes`, default 1 retry / 0.35s); on failure it retries through the configured proxy (`fetch_json_proxy`, `js_proxy()` → `settings.net.proxy_url`). If that fails with a network-class error, or the list comes back empty and no proxy/DoH attempt exists yet, it falls back to a **DoH-pinned fetch** (`admin/doh_pin.py`: resolve A records over DoH, connect to the pinned IP while keeping Host/SNI, follow ≤5 redirects, verify Content-Length/gzip) and records `via_doh` plus `doh{ok, reason, ip, final, hops}`. Once `via_doh` is set, search and detail requests use the same DoH transport; `via_proxy`/`via_doh`/`transient` are cleared when the fallback produces a list. Network-style failures set `net=True`; 429/network failures set `transient=True`; an empty list is treated as `net=True` ("服务端返回空列表").
   - **P1 search gate** — `_cms_search_probe` (`admin/admin.py:2347`) runs `ac=videolist&wd=...` with the source's own first title, falls back to `你好`, then probes a nonsense control `_CMS_POLLUTION_WORD` (`zzqx9k2m7v`). `search_state` ∈ `ok | polluting | unsearchable | list_only | unknown`; timeout/429 → `unknown`.
   - **detail + playback candidate** — for up to 2 items calls `ac=detail&ids=...`, extracts episode URLs from `vod_play_url` (split on `$$` lines, `#` episodes, `$` name/url), then calls `_media_check_detail` (`admin/admin.py:2264`) on the first 4 HTTP URLs: Range GET (`_fetch_head`, UA + Referer) → media content-type or `#EXTM3U` → ffprobe service `MEDIA_PROBE/probe` (see Media-probe path) → proxy retry. It records `media_error` (error code or message) when no candidate proves playable; `_media_check` remains a compatibility wrapper returning `(ok, ct)`.
   - **Write-back** — each result is upserted into `data/engine_probe.json` (`ENGINE_FILE`). `media_ok` + acceptable search state promotes to `stage="promoted"` (`stage_view="ok-engine"`), resets `engine_fails` and removes retry; search-bad demotes promoted sites to candidate (`cms-search-quarantine`); transient/unknown leaves state unchanged; hard failure increments `engine_fails`, adds to the retry queue and calls `health_update(key, False)`. CMS health dimensions (`search`, `detail`) are persisted through `_record_cms_health` (`admin/admin.py:8960`) → `health_record_many` (`admin/admin.py:8920`); as of analysis that call is wired in `start_cms_scan` only, not yet in `cms_scan` (in-flight P0-1 work). `cms_probe` also returns timing/detail fields (`search_ms`, `detail_ok`, `detail_checked`, `detail_ms`, `detail_transient`), `media_error`, `via_doh` and `doh`.
4. **Phase `deep` (optional, py only)** — for local `.py` sites (`_player_site`) not already `media_ok`, `start_deepscan(need, workers=6, force=True)` (`admin/admin.py:8393`) runs `_deep_check_one` (`admin/admin.py:8278`): player `/api/home` (or `/api/category` fallback) → `/api/detail` → `/api/play` for first episodes; then admin `_fetch_head` twice (server view with source headers vs bare client view), first HLS segment fetch, and `_probe_media` (`admin/admin.py:8234`) ffprobe. `_tier_of` maps to tier `direct/client/proxy/parse/local/weak/dead`; results go to `data/deepscan.json` (`DEEP_FILE`). The worker waits for `DEEP["running"]` to clear and mirrors progress into `QUICK`.
5. **Phase `tv` (optional, ADB only in this flow)** — when `tv_check` and `tv_host` are present, `start_tvverify(tv_host, cand)` (`admin/admin.py:8535`) verifies up to `tv.max_tv` (default 6) `ok` sites not yet promoted through the ADB agent (`ADB_AGENT/tvverify`). Verdicts go to `data/l5_tv.json`; `fail` adds to `tv_fail` so promotion skips them. Local FongMi API playback is driven from the workbench (`/api/player-clients/test`, see L5 flow), not from this phase.
6. **Phase `js`** — `js_scan(promote=auto_promote and js_deep, deep=js_deep, demote_bad=False)` (`admin/admin.py:10010`): dedupes JS URLs via `js_canon` (ignores `t/ts/timestamp/_`), resolves the executor and POSTs `/scan` to the Node worker. Worker `runOne` returns home classes/list and, when `deep`, the L2 chain `category → detail → player`; admin computes `js_verdict` ∈ `ok_full | catpaw_ok | home_only | needs_proxy | not_spider | timeout | duplicate`, stores `data/js_test.json`, updates `site["js_verdict"]`, promotes only `ok_full`/`catpaw_ok` when `promote=True`, and demotes any promoted JS site whose verdict is not `ok_full`/`catpaw_ok` when `demote_bad=True`.
7. **Phase `conflux`** — `conflux_scan()` (`admin/admin.py:10345`) runs the `list` entry of every `conflux`-tagged source through `js_dev_call("/conflux")` (4 concurrent) and writes `data/conflux_probe.json`. (`conflux_deep` list→detail→playback and `conflux_promote` exist as separate endpoints and are not part of the quick pipeline.)
8. **Phase `promote`** — iterates configured sites; any site with `unified_status(...) == "ok"`, stage not `promoted`/`rejected`, and not in `tv_fail` becomes `stage="promoted"`, `stage_view="ok-quick"`, `promoted_at=now`; single `save_cfg(cfg, "quick-promote")`.
9. **Finalize** — always runs `publish(load_cfg())` to rebuild `www/*` + the catpaw package; `summary = health_summary()`; `QUICK.update(running=False, phase="done", finished=now())`.

### Evidence aggregation path

1. `health_summary()` (`admin/admin.py:9348`) loads `data/sites.json` plus `engine_probe`, `deepscan`, `l5_tv`, `conflux_probe`, `multinode`, `validation_evidence`, `health`, keyed by `site["key"]`.
2. Conflux fallback: if a Conflux result exists and the engine record has no `engine_ok`, a synthetic engine record is used (`engine_ok=ok`, error from the probe). Multinode override: only when the engine record has no `engine_ok`; external `ok>0` → `client` with reason "外部节点可达 N/M"; all external nodes failed → `dead`.
3. `unified_status(site, eng, deep, tv)` (`admin/admin.py:9166`) is the single status decision point:
   `pan` (name/flag) → `searchbad` (`polluting|unsearchable|list_only`) → `unknown` (`transient is True` or `search_state=="unknown"`) → `ok` (`eng.media_ok` or `tv.verdict=="ok"` or `deep.direct_ok|seg_ok`) → `client` (`eng.engine_ok` or deep tier in `proxy|parse|client|weak|server`) → `untested` (`engine_infra`) → `client` (network-failure text) → `dead` (error or `engine_fails>=1` or deep tier `dead`) → `untested`.
4. Each item exposes `status`, `reason`, `stage`, `searchState`, search counters, `playback`/`playbackOk`, `tier`, `tv`, `plays`, import metadata, `sourceType`/`sourceLocation`, and (P0-1) `healthScore`/`healthStatus`/`healthBreakdown` from `health_score.evaluate` (`admin/health_score.py:103`). Top level returns `counts`, `health_counts`, `playback_ok_count`, `engine_ts`, `deep_ts`.
5. Consumers: `GET /api/health/summary`; `GET /api/library` (`api_library` at `admin/admin.py:2704`, which recomputes the same status/conflux/multinode merge plus health score and sorts unknown scores last), `GET /api/check/quick`; `api_source_agent_diagnose` passes one item to `source_agent.diagnose`; `stage.js` and `library.js` render it.

### JS / Conflux runtime path

1. **Executor resolution** — `js_dev_active` (`admin/admin.py:9712`) → `js_dev_probe` (`admin/admin.py:9678`):
   - Android: always `http://127.0.0.1:18097` (embedded; optional starter callback installed by `tvbox_boot` for on-demand builds). The saved remote override is ignored on Android.
   - Other hosts: if `settings.js.dev_url` is set, probe remote `/health` (1.2s); on failure fall back to the local `JS_DEV` address if healthy; results cached ~2s and invalidated on failure; `js_dev_call` retries the local fallback once. `js_engine_mode` reports `remote|local|embedded` and diagnostics include `fallback`/`fallbackFrom`.
   - `js_available_for_execution` / `node_ready` gate `/api/js/*` (503 when not ready) and can start the embedded worker on demand.
2. **Admin → worker** — `js_dev_call` (`admin/admin.py:9866`) POSTs JSON (optionally with `X-JSDev-Token`; optional `jobId` for cancellation; timeouts 185s default, 1800s for `/scan`). `js_batch` (`admin/admin.py:9960`) and `js_scan` (`admin/admin.py:10010`) build the URL list; `js_dev_cancel` calls `/cancel`.
3. **Worker** — `tools/jsdev/worker.mjs` exposes `GET /health`, `POST /test`, `POST /scan`, `POST /cancel`, `POST /conflux`. It has a bounded FIFO (`JSDEV_MAX_CONCURRENT` default 2, `JSDEV_QUEUE_LIMIT` 8, `JSDEV_QUEUE_TIMEOUT_MS` 60s); each task runs in a `worker_threads` Worker or child process with an old-space limit (`JSDEV_WORKER_MAX_OLD_MB` 256); the last 20 job summaries are kept in memory. `/test` timeout 120s, `/scan` 90s per source with dedupe + cap of 40 URLs (admin `js_scan` itself caps at 60 sources, so the effective per-call limit is 40), `/conflux` 150s. `runOne` (`tools/jsdev/worker.mjs:381`): fetch script (proxy-aware sync fetch on Android via `lib/sync-http.mjs`, undici `ProxyAgent` otherwise), route CatPaw CommonJS bootstrap (`runCatpawCompat`, around :322`), ESM auto-bundle with esbuild (`bundleEsm`), otherwise load into `node:vm` with `lib/catvod-host.mjs` shims (`req/http`, `local`, `md5/aes`, `base64`, `js2Proxy`, `rule`, spider logs...), alias actions, support T3 `__jsEvalReturn()` handlers + `init()`, and in `deep` mode run the L2 `category → detail → player` chain.
4. **Conflux** — `conflux_test` (`admin/admin.py:10277`) posts `{url, extType, extId, input}`; worker `runConflux` (`tools/jsdev/worker.mjs:642`) runs `conflux-run.mjs`, whose `main` (`tools/jsdev/conflux-run.mjs:155`) loads `definePackage`, builds `ctx.http`, `ExtensionError`, etc., and invokes `meta/list/search/detail/playback`. `conflux_import` registers `cfx_*` sites (`group: "Conflux"`, `conflux` metadata); `conflux_scan`/`conflux_deep`/`conflux_promote` persist and promote. Extension sources are excluded from regular published configs (`published_cfg` skips `cfx_`/`jar_`) and only ship via dedicated views.
5. **Security boundary** — `node:vm`/worker/process isolation is resource and robustness isolation, not a security sandbox; the executor binds loopback by default (the all-in-one image sets `JSDEV_HOST=0.0.0.0` but host mapping defaults to `127.0.0.1`); `JSDEV_TOKEN` is optional; `ALLOW_PRIVATE=1` is required for private targets in containers (`standalone.py` and Android set it).

### Media-probe path

1. Admin-local checks use `_fetch_head` (`admin/admin.py:2876`) — Range GET with `_RedirectCounter` (≤5 redirects), returning status/ct/final/body; `_is_media_ct`/`_media_like` accept `video/*`, `audio/*`, `mpegurl`, `mp2t`, `octet-stream`, `#EXTM3U`, ID3/MP3/MP4 headers. HLS first segment via `_hls_first_seg`; codec via `_hls_codec`.
2. `_media_check_detail` (`admin/admin.py:2264`) is the detailed probe used by `cms_probe`: Range GET with UA + Referer → if media content-type or `#EXTM3U` return `via="head"`; else `_probe_media(url, headers, timeout=max(30, timeout+25))` (`admin/admin.py:8234`) against `MEDIA_PROBE`; else try the configured proxy. It returns `{ok, ct, via, error_code, probe, error}` and never raises; `_media_check` is the backward-compatible wrapper returning `(ok, ct)`.
3. ffprobe helper: `tools/media-probe.py` serves `GET /health` and `GET /probe?url=...&h=<base64 JSON headers>` on port 18098. It parses `streams`/`format` into stable metrics (`video`, `audio`, `width`, `height`, `fps`, `bit_rate`, `video_bit_rate`, `format`, `duration`, `streams`, `elapsed_ms`) and classifies failures into error codes (`FFPROBE_NOT_FOUND`, `FFMPEG_TIMEOUT`, `HTTP_UNAUTHORIZED/FORBIDDEN/NOT_FOUND/4XX/5XX`, `FFMPEG_INVALID_DATA`, `NO_STREAMS`, `NETWORK`, `FFMPEG_UNDEFINED`; success = `OK`). The `/probe` contract is unchanged; new fields are additive.
4. Admin callers: `cms_probe` (`media_ok`/`media_error` via `_media_check_detail`), `_deep_check_one` (stores `probe_ok`, `probe_error_code` and full `probe`; downgrades `direct`/`client` tiers only on hard failures via `_should_downgrade_probe`: `_MEDIA_HARD_FAIL_CODES` = invalid data/no streams/HTTP 4xx–5xx; `_MEDIA_PROBE_ENV_CODES` = ffprobe missing/timeout/network/probe-unavailable do **not** downgrade; legacy responses without `error_code` keep the old behaviour), `_stage_check_one` (candidate staging L1/L2/L3 + server/client 302 views + HLS first segment) and `_media_check_detail`.
5. `tools/tv-verify.py` is a separate ADB/logcat-based TV verification CLI (MediaCodec frame / PlaybackException heuristics); admin does not call it directly — `start_tvverify` calls `tools/adb-agent.py` `/tvverify` instead.

### External multi-node probe (Globalping) path

1. Endpoints: `POST /api/multinode/test {url, method?}` (arbitrary URL), `/api/multinode/one {key}` (single source; CMS appends `ac=list&pg=1`), `/api/multinode/scan {keys?}` (background, default cap 10, picks bad/unreachable CMS sources); `GET /api/multinode` returns job + cached items.
2. `gp_http` (`admin/admin.py:10610`) POSTs `{type:"http", target:host, locations:[China, Hong Kong, Japan, US], measurementOptions:{protocol, port, request:{method, path, query}}}` to `GLOBALPING_BASE + /v1/measurements` (default `https://api.globalping.io`, no auth), polls every 2.5s up to `timeout=45s`, and returns per-node `{country, city, network, code, ms, ok, error}`. Query strings must go in `request.query`, not `path` (documented in `docs/源测试体系.md` `29).
3. `_gp_summary` computes total/ok/china/foreign + `verdict` (`all_ok|partial|all_fail`); `_mn_tag` maps to `外部全通/仅海外可达/部分可达/外部全挂` (`ok|overseas|partial|fail`), used by `api_library` (`mn` filter/tag) and the `health_summary` override (step 2 of aggregation).
4. Results are cached in `data/multinode.json` by key; they never overwrite the raw engine result — they only change the displayed status when the local engine could not reach the source.

### L5 device-evidence path

1. **Local FongMi/OK-family client API** — `POST /api/player-clients/test {port,url,sourceKey?,timeout?,allowInterrupt?,handoffDelayMs?}` → `api_player_clients` (`admin/admin.py:6643`) → `player_clients.test_playback` (`admin/player_clients.py:231`): reads `/media`, refuses if active unless interrupt is allowed, sends `POST /action {do:"push", url}`, polls `/media` every 0.5s up to `timeout` (clamped 3–30s), passes only when `state==3 and position>0`, then sends `{do:"control", type:"stop"}` and may append `lastPlaybackError` from `/log/info`. Ports 9978–9998 only; loopback only (`127.0.0.1`/`[::1]`); binding stored in `data/player_client.json` (uuid/port/packageName/autoWake); discovery uses `player_clients.scan()`.
2. **Evidence persistence** — when `sourceKey` is present, `validation_evidence.record_playback` (`admin/validation_evidence.py:44`) writes `data/validation_evidence.json` (`verdict`, `ok`, `checkedAt`, `elapsedMs`, `stateSeq`, `positionMs`, `durationMs`, `urlHash`, `host`, `port`, `message`); `invalid`/`busy`/`unavailable` attempts are not recorded. The health-score work also records `health_record(sourceKey, "play", ok)` here. `health_summary` exposes `playback` + `playbackOk` from this file.
3. **ADB TV verify** — `start_tvverify` (`admin/admin.py:8535`) calls the ADB agent `/tvverify?host=&site=&key=&pkg=` (default package `com.fongmi.android.tv`, or `com.arcanetv.app` for `arcane`), stores `{verdict, frames, fatal, error, host, ts}` per key in `data/l5_tv.json`, auto-promotes `ok`, and sets `stage="rejected"` after 2 `fail` verdicts. `tools/tv-verify.py` implements the independent CLI flow (DPAD/logcat judging); `tools/adb-agent.py` provides the `/tvverify` endpoint used by admin.
4. **Manual L5 note** — `POST /api/l5 {key, status: ok|black|nodep|parse|net, note?, device?}` (`admin/admin.py:11236`) writes `data/android_playback_verified.json` (`L5_FILE`); included in `/api/state` and the `api_websrc`/`api_l5` flow. This is the only manual L5 input; automatic device evidence is the `player_clients` path.
5. **Loopback-only guard** — `device_connection_allowed()` restricts `api_player_clients` and `api_device_connections` to peer `127.0.0.1`/`::1`; remote LAN browsers get 403. On Android the app's own WebView talks to loopback, so this works locally.

### Publish / delivery path

1. Any mutation calls `save_cfg(cfg, tag)` (`admin/admin.py:1599`) → `backup_cfg(tag)` (copies `data/sites.json` to `data/backups/tvbox-<ts>-<tag>.json`, keeps 30) → `atomic_write(data/sites.json)` → `regen_configs(cfg)` → `publish(cfg)` (`admin/admin.py:1568`).
2. `published_cfg(cfg)` (`admin/admin.py:1498`) applies `data/publish.json` (`mode: all|healthy|playable`, `dropDead`, `dropUnplayable`, `dropWeak`, `dropRisky`): skips `cfx_`/`jar_` keys, candidate/rejected stages, dead-liveness if `dropDead`; promoted sites bypass the playable whitelist; non-promoted sites require their key in `data/playback_verified.json` under `mode=playable`.
3. `publish` builds `www/tvbox.json` via `shells.build_tvbox`; `shells.write_static` writes `ok.json`, `ok-safe.json`, `tgyy.json`, `catvod.json`, `live.m3u`, `live.txt` (`admin/shells.py:259`); `catpaw_build` (`admin/admin.py:10819`) injects CMS sources into `tools/catpaw/template.js` and writes `www/catpaw/index.js`, `index.config.js`, `*.md5`, `catpaw.zip`, `meta.json`; `snapshot_publish` stores a version snapshot.
4. Delivery: nginx serves `www/` on 18080; admin itself also serves `PUB_FILES` and `/arcane.json` (needed on Android/standalone without nginx), rewriting `./py/` and `./js/` to absolute URLs; `GET /api/cfg/pack?client=arcane|ok|tvbox|tgyy|catvod|multi&mode=published|lab`, `/api/cfg/<kind>` (`ok`, `ok-safe`, `ok-deep`, `ok-android`, `ok-lab`, `catvod`, live...), `/api/export?fmt=...`, `/api/cfg/check`, and `/api/config/validate` (`config_validate` at `admin/admin.py:10881`).
5. Subscription policy: `admin/subscription_policy.py` classifies names (`green`/`adult`/`unknown`) with overrides in `data/subscription_policy.json`; `?view=green` filters sites; per-link and global adult switches can make full links return 403; applied in `Handler.send_json` for `/api/cfg/*` and in the `PUB_FILES`/`/arcane.json` GET branches. Nginx must proxy these paths to admin (README warning).

### Py deep-scan / player path

1. Admin `_pj` → `PLAYER_INTERNAL + /api/home|/api/category|/api/detail|/api/play` (default `http://tvbox-player:8000` in legacy compose, `http://127.0.0.1:8001` all-in-one/standalone).
2. `player/player.py` `call_source` (`player/player.py:153`) loads source metadata from `data/sites.json` (local `./py/*.py` only), applies a 6-slot semaphore and a 180s in-memory cache for `homeContent`/`categoryContent`, injects per-source cookie/UA from `data/creds.json` via env and proxy env from settings, then spawns `runner.py` with JSON stdin and a result file (or calls `runner.execute` in-process when `TVBOX_INPROC=1` on Android) with 45–90s timeouts.
3. `runner.py` `execute` (`player/runner.py:51`) imports the `.py` (chdir to its directory; `player/` + source dir on `sys.path`), finds a `Spider` class (or the class defining `playerContent`), calls `init(extend)` then the requested method (`home` → `homeContent(False)` + optional `homeVideoContent`), parses string results as JSON, and catches `BaseException` into `{ok:false,error,trace,log}`.
4. Player HTTP surface (`player/player.py` `Handler` at :745): `GET /`, `/health`, `/api/sources`, `/api/probe/status|result`, `/api/diag`, `/live.m3u|/live.txt|/live`, `/cms` (Apple CMS v10 bridge), `/r` (redirect), `/parse` (web sniff), `/p` (media proxy with header injection + m3u8 rewrite), `/proxy` (local proxy helper); `POST /api/probe/start|run` and `/api/<home|category|search|detail|play>`.
5. Legacy usability probe: `POST /api/probe/start` → `probe_source` → `data/usability.json` (used by publish policy `dropUnplayable`/`dropWeak`).

### Import path (context)

- Endpoints: `/api/import`, `/api/import-inbox`, `/api/import-url`, `/api/import-js`, `/api/import-preset`, `/api/import-cms`, `/api/subscribe`, `/api/crawl`, `/api/conflux/import`, plus subscription/baseline tests (`/api/sub/test`, `/api/sub/baseline`).
- `import_any` (`admin/admin.py:3489`) detects format (JS/JSON/zip/tar/live text); `_import_json` (`admin/admin.py:3293`) normalizes TVBox/猫影视 formats, resolves relative refs, applies dedupe (`api_canon`/`dedupe_key`/`_api_dup_of`), records provenance in `import_sources`, and writes via `save_cfg` (which republishes). `api_import_js` (`admin/admin.py:6863`) accepts `.js`/`index.js.md5`/files, validates MD5, stores under `www/js/`, and triggers precheck tagging.

**State Management:**
- **Source library:** `data/sites.json` (`CFG`) — `{sites: [...], lives: [...]}`; each site carries `key`, `name`, `type`, `api`, `group`, `stage` (`candidate|promoted|plain|rejected`), `stage_view`, `promoted_at`, `engine_fails`, `tv_fails`, `js_verdict`, `imported_at`, `import_from`, `import_url`/`import_sources`, optional `conflux` metadata. Reads/writes in `admin.py` go through `LOCK` (`threading.RLock`), `load_cfg` (`admin/admin.py:231`), `save_cfg`, and `atomic_write` (temp file + `os.replace`).
- **Probe caches (raw evidence):** `data/engine_probe.json` (CMS direct), `data/deepscan.json`, `data/l5_tv.json`, `data/android_playback_verified.json` (manual L5), `data/validation_evidence.json`, `data/conflux_probe.json`, `data/conflux_deep.json`, `data/multinode.json`, `data/js_test.json`, `data/js_batch.json`, `data/sub_test.json`, `data/libretv_baseline.json`, `data/usability.json`, `data/liveness.json`, `data/health.json` (multi-dim `dims.search/detail/play` plus legacy top-level ok/fail), `data/parsecheck.json`, `data/netprobe.json`.
- **Policies & settings:** `data/publish.json`, `data/subscription_policy.json`, `data/settings.json` (net.proxy_url, js.dev_url/token, tv.host/client/max_tv, scan, crawl...), `data/tasks.json`, `data/rollout.json`, `data/views.json`, `data/extensions.json`, `data/proxy.json`, `data/split.json`, `data/disabled.json`, `data/web_sources.json`, `data/bases.json` (cached base URLs), `data/player_client.json`, `data/retry_queue.json`, `data/staging.json`, `data/service.json`.
- **History/audit:** `data/records.jsonl` (`record_add`, keeps 400), `data/audit.log` (`audit` at `admin/admin.py:1440`; read via `/api/logs`), `data/samples.jsonl` (rollout samples), `data/versions/` snapshots + `data/current_version.json`, `data/backups/` (JSON backups + pre-update ZIPs + sync-before ZIPs), `data/deleted/`, `www/tvbox.json` (`PUB`) and generated `www/*.json`/`live.*`/`catpaw/*` outputs.
- **In-memory job state:** `QUICK`, `DEEP`, `ENGSCAN`, `STAGE`, `TVVERIFY`, `MULTI`, `CRAWL_JOB`, `LIVE_STATE`, `PROBE`/`PARSECHECK` with dedicated locks; `_JS_DEV_ACTIVE_CACHE`, `_JS_JOB_ROUTES`, `_UPDATE_CACHE`, `BILI_SESS`, `WEBDAV_PAIRS`, `IMPORT_PAIRS`. Job dicts are not persisted (result files are written by workers); `/api/check/quick`, `/api/deepscan`, `/api/cms/scan`, `/api/engine/scan`, `/api/multinode`, `/api/js/*` and `/api/events` expose progress.
- **Secrets:** `data/creds.json`, `data/github.json`, `data/webdav.json`, `.private/device-connections.json`; excluded from portable backups by default (`portable_backup.SECRET_FILES`), never returned (masked / `_public_import_url`).
- **Concurrency:** daemon threads + `threading` primitives; `save_cfg` and `health_update`/`health_record_many` hold their own locks; no DB, no cross-process transactions. `atomic_write` gives per-file atomicity only.

## Key Abstractions

**Source record (`site`):**
- Purpose: one registered source in the library; identity is `key` with prefixes reflecting import type (`cms_*`, `py_*`, `js_*`/hash, `cfx_*`, `jar_*`); `api` is a CMS URL, `./py/x.py`, `./js/x.js`, remote JS URL, `csp_*`, or a Conflux URL; `type` 1 = CMS, 3 = client/plugin.
- Examples: `admin/admin.py` `dedupe_key`/`unique_key`/`_import_json`; `source_kind_of` (`admin/admin.py:9314`), `_source_location` (`admin/admin.py:9254`).
- Pattern: plain `dict` persisted in `data/sites.json`; type-specific behavior branches on `source_kind_of` (`cms|py|js|jar|conflux|other`) and `group`/`type`. `stage` separates publication state from probe health.

**Evidence layers + `unified_status`:**
- Purpose: prevent any single probe from declaring a source dead; produce user-facing `ok|client|pan|dead|untested|searchbad|unknown` from raw evidence.
- Examples: `admin/admin.py:9166`; inputs `engine_probe` (CMS), `deepscan` (py), `l5_tv` (ADB), `conflux_probe`, `multinode`, `validation_evidence`.
- Pattern: ordered precedence (see Evidence aggregation); network/transient conditions map to `unknown`/`client`; persisted `stage` is independent (promotion is a separate decision by `start_quick_check`/scans).

**Health score (`admin/health_score.py`):**
- Purpose: explainable, comparable per-site quality score from multi-dimension outcomes.
- Examples: `normalize(item)`/`evaluate(item)`/`score_only(item)` (`admin/health_score.py:103`); data shape `item["dims"][search|detail|play] = {ok, fail, last_ok, last_fail, last_ms, last_count}` in `data/health.json` (`admin/admin.py:8900`, `8804`).
- Pattern: pure functions; weights `search=1, detail=2, play=5`; base `60*(success-fail)/(success+fail+4)`, plus search-count bonus, latency penalties, play-recency ±18; legacy top-level counters are mapped into `play`; thresholds yield `good|warn|bad|unknown`; `last_count`/latency only apply when the dimension has samples. Consumed by `/api/library` (incl. `?sort=health`, unknown scores last) and `/api/health/summary`; it runs in **shadow mode** — it does not change `unified_status`, promotion/demotion, or publish conditions (see `docs/源测试体系.md` `42).

**`health_summary` item contract:**
- Purpose: canonical joined view consumed by UI, `/api/library`, and `source_agent`.
- Examples: fields listed above; `source_agent._evidence` reads `status`, `searchState`, `searchItems`, `pollutionItems`, `searchError`, `engine_ok`, `media_ok`, `tier`, `tv`, `playbackOk`, `hasPlaybackCandidate`, `viaDoh` and `mediaError`.
- Pattern: build once in `health_summary`; consumers treat it as read-only; do not pass raw probe dicts to code expecting this shape.

**JS verdicts:**
- Purpose: classify JS/CatPaw/CatVod execution outcomes.
- Examples: `js_scan` / `js_summary` (`admin/admin.py:10127`): `ok_full` (deep + L2 category), `catpaw_ok` (CatPaw server start + `/config`), `home_only`, `needs_proxy` (L2 hint), `not_spider`, `timeout`, `duplicate`.
- Pattern: only `ok_full`/`catpaw_ok` are promotable; any promoted JS site that is not one of those is demoted by `js_scan`; results persist in `data/js_test.json` and per-site `js_verdict`.

**JS executor resolution:**
- Purpose: hide remote/local/embedded differences and failure fallback.
- Examples: `js_dev_config`, `js_dev_remote_config`, `js_dev_probe`, `js_dev_active` (`admin/admin.py:9712`), `js_embedded_startup_mode`, `js_diagnostics`.
- Pattern: every JS/Conflux call goes through `js_dev_call` (never raw `JS_DEV`), which resolves active base+token with a ~2s cache and supports jobId cancellation; `/api/runtime` reports `jsEngine` (`mode`, `online`, `state`, `fallback`, `startupMode`, queue/rss/jobs...).

**DoH-pinned same-host fallback (`admin/doh_pin.py`):**
- Purpose: re-test a source from *this machine* with DNS resolved over DoH and the socket pinned to the resolved A record while keeping Host/SNI, to separate "server DNS/fake-IP broken" from "source dead".
- Examples: `doh_resolve`, `fetch`, `fetch_json`, `DohError`/`DohResolveError`/`DohFetchError`; `DOH_ENDPOINTS` = doh.pub + cloudflare-dns.com; env `TVBOX_DOH=0` disables; limits: 5 MiB, ≤5 redirects, 20s default, gzip + Content-Length checks.
- Pattern: fallback only. `cms_probe` enters it after direct + proxy fail with a network-class error or after an empty list; once `via_doh` is set the whole probe stays on the DoH transport. Failures (incl. `DohError`) are treated as transient and never as proof of death. Do not use it for authenticated hosts, private targets, or as the normal request path.

**`source_agent` rules-v1 advice object:**
- Purpose: deterministic P2 "diagnosis" MVP that turns one `health_summary` item into advice.
- Examples: `admin/source_agent.py:26`; endpoint `api_source_agent_diagnose` (`admin/admin.py:6741`).
- Pattern: pure function returns `{ok, mode:"rules-v1", scope:"advice_only", autoApply:false, title, hypothesis, evidence[], actions[], priority}`; never mutates CFG/health/evidence and never returns a final verdict. Branch order: `unknown` → `searchbad` (polluting/unsearchable/list_only) → `client` (hasPlaybackCandidate or not) → `dead` → `ok` (playbackOk or not) → `pan` → default.

**`source_network` read-only probe:**
- Purpose: safe per-source HTTP/TLS/DNS/MD5/static-signature check without executing scripts.
- Examples: `admin/source_network.py:241`; endpoint `api_source_network` (`admin/admin.py:6845`, body must be exactly `{key}`); library card action.
- Pattern: `_Problem(code, message, status)` exceptions mapped to a plain result dict with `kind` (`none|api|js_md5`), `status` (`ok|error|not_applicable`), `code`, `dns/tls/http_status`, `md5_match`, `static_signature`, `elapsed_ms`; DNS resolution bounded by a 4-worker pool; only globally routable IPs (`_public`), sockets pinned to resolved addresses, no proxy/cookie/auth handlers; `JS_SPIDER_SIGNS` mirrored locally to avoid importing the server.

**`validation_evidence` item:**
- Purpose: persist the device-playback verdict that upgrades a source from "media OK" to "client playback OK".
- Examples: `admin/validation_evidence.py:44` / `public_for`; consumed in `health_summary` and `source_agent`.
- Pattern: keyed by source key in `data/validation_evidence.json`; only path-derived metadata (URL sha256[:24], host, port), never the full signed URL; `invalid|busy|unavailable` verdicts are dropped; `ok = verdict == "passed"`.

**Job progress + SSE:**
- Purpose: long multi-source scans without blocking the admin HTTP thread.
- Examples: `QUICK`/`DEEP`/`ENGSCAN`/`STAGE`/`TVVERIFY`/`MULTI` dicts + locks; `stream_events` (`admin/admin.py:6028`), `GET /api/check/quick`, `GET /api/events`; workbench `connectEvents()` in `admin/assets/core.js`.
- Pattern: the start function sets `running`, spawns a daemon thread, updates `done/total/current`, writes a result file, clears `running` in `finally`; readers take the dict under its lock. SSE only covers `engine/deep/stage/tv`; quick-check phase progress is polled.

**Config shell builders:**
- Purpose: fan one source library out to multiple client formats.
- Examples: `admin/shells.py` `BUILDERS` (`tvbox`, `ok`, `ok-safe`, `tgyy`, `catvod`, `live`), `build_tvbox`, `build_ok`, `build_ok_safe`, `build_tgyy`, `build_catvod`, `build_live_m3u/txt`, `write_static`, `export_zip`, `source_risk`, `verified_sites`; driven by `admin/admin.py` routes `/api/cfg/*`, `/api/export`, and `publish`.
- Pattern: build dict → `shells.dumps` (JSON) or M3U/TXT; `publish` writes static files. `config_validate` checks JSON/fields/local files/forbidden `cfx_`/`jar_` mix/parses.

**Device connection profile:**
- Purpose: store local-only SSH/ADB target profiles for diagnostics.
- Examples: `admin/device_links.py` (`save_profile`, `run_test`, `online_adb_targets`); storage `.private/device-connections.json`; `api_device_connections`.
- Pattern: loopback request check in handler, secrets never returned, explicit `trustHostKey`, tests only.

**Publish policy (`data/publish.json`):**
- Purpose: choose which sources reach client configs.
- Examples: `load_publish`/`published_cfg` (`admin/admin.py:1498`), `dropDead/dropUnplayable/dropWeak/dropRisky`, `mode=all|healthy|playable`; UI `toggles.js`/`clients.js`; `playback_verified.json` whitelist.
- Pattern: policy applied only in `publish`/`pack_config`/`published_cfg`; promoted stage overrides the playable whitelist.

**Stage (`stage`, `stage_view`):**
- Purpose: operator promotion state separate from probe status.
- Values: `candidate` (default for imports), `promoted` (`stage_view` `ok-engine`/`ok-js`/`ok-quick`/`ok-extension`), `plain`, `rejected` (TV 2 fails). `/api/stage` and bulk endpoints manipulate it; `published_cfg` excludes candidate/rejected.

## Entry Points

**Admin HTTP server (primary):**
- Location: `admin/admin.py` — `Handler` (:3966) `do_GET` (:4609)/`do_POST` (:5198), `start_server` (:11906), `main` (:11923, restart-on-exception loop using `service_policy`/`service_state`).
- Triggers: Docker entrypoint, `server/standalone.py`, Android `tvbox_boot.boot()`, direct `python admin/admin.py`.
- Responsibilities: serve `/app`, `/assets/*`, `/api/*`, published configs, `/py/`, `/js/`, `/catpaw/`; start background loops in `_AdminHTTPServer.start_background` (:11855): `monitor_loop` (:8186), `engine_loop` (:9133), `crawl_loop` (:1022), `jscheck_loop` (:1008), `update_notice_loop` (:11771).

**`/app` workbench route:** served by admin (`app.html` with `window.__TVBOX_PUBLIC_ORIGIN` injected). `admin/app.html:148+` registers routes; `admin/assets/core.js` provides `api()`/`route()`/`render()`/SSE.

**Player service:**
- Location: `player/player.py` `main()`; runner `player/runner.py`; compat layer `player/base/spider.py`.
- Triggers: `python player/player.py` in Docker legacy; thread inside `server/standalone.py`; `tvbox_boot.boot()` on Android.
- Responsibilities: py source execution API, CMS bridge, media proxy/redirect/parse, live M3U/TXT, usability probe.

**JS executor:**
- Location: `tools/jsdev/worker.mjs` (HTTP server on 18097); CLIs `tools/jsdev/run-spider.mjs` (single-source actions), `tools/jsdev/conflux-run.mjs` (extension), `tools/jsdev/webhome/build-webhome.mjs`.
- Triggers: container entrypoint, `server/standalone.py` `start_jsdev_worker` (:119), Android `NodeBridge.ensureStarted`, admin via `js_dev_call`.
- Responsibilities: `/test`, `/scan`, `/cancel`, `/conflux`, `/health`; queueing, isolation, ESM bundling, CatPaw compat.

**Combined server entry:**
- Location: `server/standalone.py` `main` (:233), `start_services` (:180), `start_jsdev_worker`; `server/entrypoint.sh` for the all-in-one Docker image; `docker-compose*.yml`.
- Triggers: installed desktop/standalone binary, container start; `--tvbox-runner` re-enters `player/runner.py` inside frozen builds.

**Android host:**
- Location: `apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt` (WebView, TV/mobile flavors, update bridge), `ServerService.kt` (foreground service, Chaquopy, retries, `startPythonServer`, `onDestroy` kills the service process so embedded Node dies with it), `NodeBridge.kt` (`ensureStarted`/`runNode`, 6s start deadline, writes `node_executor.json`), `app/src/main/python/tvbox_boot.py` `boot` (:13), `UpdateBridge.kt`, `ApkDownload.kt`, `BootReceiver.kt`, native `cpp/native-lib.cpp`.
- Triggers: app launch / boot receiver / foreground service; boots Python admin+player on 18090/18091 and embedded Node worker on 18097.

**Desktop host:**
- Location: `apps/tvbox-lan-desktop/main.js` (Electron main: starts bundled `tvbox-lan-server`, LAN discovery via UDP + subnet scan, workbench window, tray/menu, update checks, smoke-test mode), `preload.js`, `renderer/index.html`, `boot-startup.js`, `offline-demo.cjs`.
- Triggers: desktop installer launch; `--smoke-test` path for CI.

**Devices / ops CLIs & services:**
- `tools/media-probe.py` (:18098 HTTP), `tools/adb-agent.py` (:18099 HTTP; `/tvverify` at line 342), `tools/engine-agent.py` (legacy :18101), `tools/tv-verify.py` (ADB/logcat CLI), `tools/kotv-probe.py` (legacy KO engine CLI), `tools/verify_android_apks.py`, `tools/qrlogin.mjs`, `tools/gen_logos.py`; systemd units `tools/tvbox-*.service`; `deploy.sh`, `split-probe.sh`.
- CI: `.github/workflows/tests.yml` (unittest + Playwright smoke + `node --check`), `release-all.yml` (unified release), `server.yml`, `server-standalone.yml`, `desktop.yml`, `android.yml`, `integrated-desktop.yml`.

## Architectural Constraints

- **Threading model:** `ThreadingHTTPServer` (admin + player) with one thread per request; blocking scans use `ThreadPoolExecutor` or daemon workers (`start_quick_check`, `cms_scan`, `start_deepscan`, `start_tvverify`, `multinode_scan`, `run_crawl_task`). Locks: `LOCK` (config/library RLock), `DEEP_LOCK`, `ENGSCAN_LOCK`, `TVVERIFY_LOCK`, `STAGE_LOCK`, `LIVE_LOCK`, `HEALTH_LOCK`, `SUBSCRIPTION_POLICY_LOCK`, `CRAWL_LOCK`, `_JS_*_LOCK`, `_UPDATE_LOCK`, `PROBE_LOCK`, `PARSECHECK_LOCK`. No asyncio.
- **Global mutable state:** module-level dicts/caches listed under State Management; background loops are started by `_AdminHTTPServer.start_background` only (not by `make_http_server`); restarting admin loses in-memory job state but not result files.
- **No circular imports:** `admin.py` imports helper modules (`shells`, `portable_backup`, `source_catalog`, `runtime_checks`, `source_network`, `service_policy`, `service_state`, `service_sync`, `device_links`, `player_clients`, `validation_evidence`, `source_agent`, `subscription_policy`, `health_score`); helpers must not import `admin.py` (hence `source_network` mirrors `JS_SPIDER_SIGNS`; `server/standalone.py` loads admin/player via `importlib`). `player/` is independent of `admin/`.
- **File-backed, no DB:** all state is JSON/JSONL under `data/` and `www/`; `atomic_write` = temp file + `os.replace`. Per-file atomicity only; cross-file consistency relies on `LOCK` and sequential `save_cfg`→`publish`. A crashed worker leaves the old file intact.
- **Paths are env-driven:** `ROOT` (data + www), `TVBOX_RES_DIR`/`ADMIN_DIR` (static resources; PyInstaller `sys._MEIPASS`), `WWW`, `DATA`; `MEDIA_PROBE`, `JS_DEV`, `JSDEV_TOKEN`, `ADB_AGENT`, `PLAYER_INTERNAL`, `PLAYER_PORT`, `PORT`, `ADMIN_PORT`, `LAN_PORT`, `PUBLIC_BASE`, `PUBLIC_HOST`, `PUBLIC_PLAYER`, `PARSE_BRIDGE`, `UPSTREAM`, `ADMIN_PASSWORD`. New code must derive from `ROOT` (only `_media_check` has a legacy hard-code).
- **Runtime matrix:** `update_runtime()` (:11415) returns `android`, `desktop-windows|desktop-macos|desktop-linux`, `docker`, or `server-windows|server-macos|server-linux`; capabilities gate phases. Android has no subprocess (`subprocess=None` in player; `TVBOX_INPROC=1`), no Docker, embedded Node only; `js_dev_config` ignores saved remote overrides on Android.
- **Security boundary:** admin listens on `0.0.0.0` by default with optional HTTP Basic (`ADMIN_PASSWORD`; empty = disabled); published configs `/tvbox.json`, `/ok.json`, `/ok-safe.json`, `/tgyy.json`, `/catvod.json`, `/arcane.json` are intentionally public even with auth. Local-only endpoints (`api_device_connections`, `api_player_clients`) check loopback. JS executor/`node:vm`/workers are not a security sandbox. `_is_private_host` blocks private targets in deep checks, but `_media_check`/CMS media checks may fetch arbitrary source-provided URLs (SSRF surface constrained only by source trust); `source_network` is the hardened read-only path (public-IP-only, pinned sockets, no proxy). Secrets live in `data/creds.json`, `data/github.json`, `data/webdav.json`, `.private/` and are excluded from backups unless `include_secrets`.
- **Nginx vs admin serving:** when nginx fronts admin, `tvbox.json`/`ok.json`/`ok-safe.json`/`tgyy.json`/`catvod.json` must be proxied to admin (not static) or `view=green` and adult-policy gates are bypassed; the all-in-one/server `nginx.conf` handles this. On Android/standalone there is no nginx, so admin serves `www/` files itself.
- **Versioning / build:** `RELEASE_VERSION = "0.3.53"` in `admin.py`; `APP_VERSION` env default `2026.12.07` (legacy). CI runs Python 3.11 and Node 24; `tests.yml` runs `python -B -m unittest discover -s tests -p "test*.py" -v` (51 test files in `tests/` at analysis, including the new health/media/DoH tests), Playwright browser smoke, and `node --check` over `tools/jsdev/**/*.mjs`.
- **Line-reference caveat:** see the working-tree note at the top; use function names when anchors differ.

## Anti-Patterns

### 1. Growing `admin.py` with another inline subsystem

**What happens:** `admin/admin.py` is ~11969 lines at analysis; new behavior often lands as another block of functions/globals/routes in the same file (the in-flight health-score work added `health_score.py` but also ~190 lines back into `admin.py`).
**Why it's wrong:** the monolith already mixes HTTP, scheduling, persistence, and probe logic; adding there makes merges/conflicts and lock-order reasoning harder (and the file is under concurrent edit).
**Do this instead:** add a focused stdlib module beside `admin/health_score.py`, `admin/source_network.py`, `admin/source_agent.py`, `admin/validation_evidence.py`; keep pure logic free of globals; wire it from `admin.py` with a thin adapter + `tests/test_<module>.py`.

### 2. Declaring a source dead from a single network failure

**What happens:** code paths that treat any exception/empty list as failure mark `net`/`transient` checks as dead and increment `engine_fails`.
**Why it's wrong:** `docs/源测试体系.md` `22 and `is_net_failure`/`transient` exist precisely because server-side network is not the client's network; timeouts/429/empty-list need a recheck or external evidence.
**Do this instead:** set `net`/`transient` and let `unified_status` return `unknown`; let multinode (Globalping) or `start_tvverify`/`validation_evidence` (L5) decide; only clear evidence (`error`/`media_ok=false` with non-transient) should increment fails (`cms_probe`, `cms_scan`).

### 3. Re-deriving status instead of using `unified_status` / `health_summary`

**What happens:** handlers or UI compute their own `ok/可解析/失效` from raw engine fields (historically several divergent rules before `27/`28), and new features read `engine_probe` directly.
**Why it's wrong:** merge rules (Conflux fallback, multinode override, search-bad demotion, unknown precedence) live in one place; duplicating them drifts and breaks `source_agent`/`api_library` consistency.
**Do this instead:** call `unified_status` inside `health_summary` (or reuse `health_summary`/`api_library` rows); when adding an evidence layer, extend `health_summary` (and `api_library` if filters need it) rather than a caller.

### 4. Calling the JS executor by raw URL instead of `js_dev_active`/`js_dev_call`

**What happens:** code that posts directly to `JS_DEV` or `http://127.0.0.1:18097` bypasses remote-config resolution, Android embedded rules, fallback, token, and job cancellation.
**Why it's wrong:** executor location is runtime-dependent (Docker host bridge, standalone loopback, Android embedded, saved remote) and may be temporarily unhealthy; a raw call fails instead of falling back and can hit the wrong worker.
**Do this instead:** always go through `js_dev_call` (`admin/admin.py:9866`), gated by `js_available_for_execution`, with `js_dev_active()` for status. For new worker endpoints, add the route in `tools/jsdev/worker.mjs` and route through `js_dev_call`.

### 5. Treating any ffprobe `ok:false` (or a probe timeout) as "the source is bad"

**What happens:** new media checks downgrade a tier or status whenever ffprobe returns `ok:false`, including `FFMPEG_TIMEOUT`, `NETWORK`, `FFPROBE_NOT_FOUND` or `PROBE_UNAVAILABLE` (probe service down/unreachable). The old `_media_check` also hard-coded `http://172.17.0.1:18098/probe`.
**Why it's wrong:** probe/environment failures are not media failures; the P0-2 change (`docs/源测试体系.md` `43) introduced error codes and `_should_downgrade_probe` precisely so `_deep_check_one` only downgrades on hard media errors (invalid data/no streams/HTTP 4xx–5xx) and keeps tiers on timeouts, network errors and missing ffprobe. The hard-coded host is now fixed: `_media_check_detail` goes through `_probe_media` → `MEDIA_PROBE`.
**Do this instead:** use `_media_check_detail`/`_probe_media` (env `MEDIA_PROBE`), branch on `error_code` via `_MEDIA_HARD_FAIL_CODES` / `_MEDIA_PROBE_ENV_CODES` or `_should_downgrade_probe`, and persist `media_error`/`probe` details. Cover both hard-failure and probe-unavailable paths in tests (`tests/test_media_check.py`, `tests/test_deep_probe_rules.py`, `tests/test_media_probe_service.py`).

### 6. Serving published configs directly from nginx

**What happens:** nginx serving `www/tvbox.json`, `ok.json`, `ok-safe.json`, `tgyy.json`, `catvod.json` as static files (old `nginx.conf` behavior), bypassing admin.
**Why it's wrong:** `?view=green` filtering, per-link/adult subscription policy, Host-based `./py` rewriting, and `arcane.json` URL rewriting only run in `admin.py`'s handler; static serving leaks adult sources and breaks clients.
**Do this instead:** proxy those paths to admin in nginx (`nginx.conf`, `server/nginx.conf`); on Android/standalone let admin serve `PUB_FILES` itself (`do_GET` branch).

### 7. Duplicate route registration without checking HTTP-method semantics

**What happens:** `/api/cms/scan` is matched in both `Handler.do_GET` and `Handler.do_POST`; the GET branch calls `cms_scan(body.get("keys") ...)` while `body` is only defined in `do_POST`, so a GET raises `NameError` and returns 500. The POST branch works, and `/api/cms-scan` starts the async scanner.
**Why it's wrong:** silently broken route plus a GET that would trigger work (cache/prefetch-unsafe) if it did work.
**Do this instead:** register scan/start actions only under `do_POST`; expose read-only status via GET (e.g., `/api/cms/scan` GET should return job/summary, mirroring `/api/engine/scan`), and add a handler test for both methods.

### 8. Treating `stage=promoted` and evidence status as interchangeable

**What happens:** new code checks `stage` to display availability, or treats promotion as evidence; conversely, `published_cfg` deliberately lets promoted sites bypass the playable whitelist.
**Why it's wrong:** `stage` is operator intent, `status` is evidence-derived; they can disagree (a promoted site with `media_ok=false`). Conflating them either hides regressions or breaks publication.
**Do this instead:** use `unified_status`/`health_summary` for display and `stage` only for publication/policy; promote only through defined paths with evidence (`start_quick_check` only `ok`; `conflux_promote`; `start_tvverify` `ok`; `js_scan` `ok_full`/`catpaw_ok`).

### 9. Using the DoH-pinned fetch as the primary request path

**What happens:** calling `admin/doh_pin.py` (`doh_pin.fetch`/`fetch_json`) for normal CMS/API requests instead of only as the same-host fallback.
**Why it's wrong:** the module is explicitly a diagnostic fallback for network-class failures (DNS / fake-IP / regional gateway problems): it adds DoH lookups, pins sockets and re-resolves on redirects. Making it primary adds latency and hides real DNS/routing issues. `cms_probe` only enters it after direct + proxy fail with a network-class error or an empty list, and then keeps the whole probe on that transport (`via_doh=True`).
**Do this instead:** keep `doh_pin` behind `cms_probe`'s fallback branch (guarded by `TVBOX_DOH`, default on), record `via_doh`/`doh` evidence, and surface it via `viaDoh`/`doh`/`via_doh` so `source_agent` and the UI can explain why a source is reachable only via DoH. Do not use it for authenticated hosts or private targets.

## Error Handling

**Strategy:** probe adapters never crash the server; they return structured `{ok: false, error/code}` results, classify transient vs permanent, and persist partial evidence. Only configuration/state invariants raise.

**Patterns:**
- **Result dicts, not exceptions, at boundaries:** `cms_probe` returns `engine_ok/media_ok/error/net/transient`; `source_network.check_site` catches `_Problem`/timeouts/URL/OS errors into `code`; `source_agent.diagnose` always returns a dict; `api_*` handlers validate and `send_json({"error": ...}, 4xx/5xx)`.
- **Transient classification:** `is_net_failure` hints + 429 via `_cms_transient_exception`; retry queue (`data/retry_queue.json`) via `retry_add`; unknown/transient do not count as fails; JS timeouts → `timeout` verdict; Globalping failures return an error string and never crash the scan.
- **Process isolation/timeouts:** `player/runner.py` catches `BaseException` and records trace/log; `call_source` kills the runner on timeout; the Node worker runs each task with timeouts (120s `/test`, 90s/source `/scan`, 150s `/conflux`) and SIGKILL; queue/cancel errors map to HTTP 503/409; `js_dev_call` falls back on remote failure.
- **Atomic config writes & graceful backup failure:** `atomic_write` (tmp + `os.replace`); `save_cfg` logs `backup-warning` and continues if the backup fails; `publish` wraps each output in try/except so one failed shell does not block the others; `portable_backup` checks size/entry limits and raises `BackupError`.
- **Admin loop resilience:** `main()` catches exceptions, uses `service_state.record_failure` / `service_policy` (`max_retries`, `auto_recover`) with backoff, and restarts the listener; `/api/service/*` exposes state/actions; Android `ServerService` has its own retry/backoff (2s doubling to 30s, limit) and `stopped_by_user` persistence; `tvbox_boot.stop()` closes servers cleanly.
- **Fallback paths:** proxy retry for CMS list/detail/media; DoH-pinned same-host re-check after network-class CMS transport failures; CMS fallback when the engine fails; JS remote→local/embedded; Android Node on-demand start with single-flight; Globalping external evidence as final arbiter for unreachable sources; update download mirrors fail over (`_up_latest` / `api_update_download`).
- **Error visibility:** each probe result stores `error` (truncated), `fail`, `search_error`, `net`, `transient`; `health_summary` reasons derive from these; `records.jsonl` stores totals; `audit.log` stores actions; the workbench shows `error` in tables/logs.

## Cross-Cutting Concerns

**Logging:**
- `audit(action, detail)` appends timestamped lines to `data/audit.log` (`admin/admin.py:1440`); read via `GET /api/logs`, streamed via `/api/logs/stream`; `audit_read(limit,q,kind)`.
- `record_add(kind,title,total,ok,fail,note,extra)` appends JSON lines to `data/records.jsonl` (max 400) for each scan/import; `GET /api/records`.
- Probe errors are stored in result files; stdout prints only in entrypoints (`start_server`, runner logs captured, Android logcat via `Log`); no Python `logging` module usage in admin.
- Audit actions include `quick`, `cmsscan`, `tvverify`, `update-*`, `backup-*`, `sync-apply`, `conflux-promote`, `l5`, etc.

**Validation:**
- Per-endpoint request validation: `api_source_network` requires body exactly `{"key"}`; `api_player_clients` checks port range 9978–9998, source-key existence, timeout clamp 3–30s, `handoffDelayMs` clamp 0–3000; `js_job_id` regex `[A-Za-z0-9_-]{16,80}`; backup filename regex; sync URL rejects `@` and requires a preview hash; `_is_private_host` blocks localhost/private deep targets; `MAX_BODY` 64 MiB; `_NETWORK_SLOTS` semaphore (3) limits concurrent `source_network` checks; Globalping per-scan cap 10; `js_scan` caps 60 sources, worker `/scan` caps 40 URLs.
- Import validation: `validate_source`, `dedupe_key`, `_api_dup_of`, `api_canon`; MD5 enforcement for `index.js.md5` and `.jar` (`jar_probe`); safe archive extraction; path checks against `WWW`.
- Config self-check: `config_validate()` (`admin/admin.py:10881`) verifies published files, required fields, local file existence, forbidden `cfx_`/`jar_` mixing, parses; exposed at `/api/config/validate`.

**Authentication:**
- Optional HTTP Basic: `Handler.authed()` compares `ADMIN_PASSWORD` env; if unset, all access is allowed. `PUB_FILES` + `/arcane.json` bypass auth by design.
- Loopback-only endpoints: `device_connection_allowed()` for device connections and player-client APIs.
- JS executor token: `JSDEV_TOKEN` env → `X-JSDev-Token` header checked with `timingSafeEqual` in the worker; unset = legacy open on the bound interface. Standalone/all-in-one generate a random per-start token; Android embedded has no token (loopback only).
- Outbound secrets: GitHub token in `data/github.json`, credentials in `data/creds.json`, WebDAV in `data/webdav.json`, SSH/ADB in `.private/`; `_public_import_url` strips userinfo/query before storage/display; `mask_url` for bundle URLs; validation evidence stores URL hash only; portable backup excludes `SECRET_FILES` unless `include_secrets`.
- Not designed for public internet: no CSRF tokens, no user accounts, admin binds `0.0.0.0`; README recommends reverse proxy + `ADMIN_PASSWORD` + HTTPS.

**Configuration precedence:**
- Runtime env (`ROOT`, `TVBOX_RES_DIR`, ports, `JS_DEV`, `MEDIA_PROBE`, `ADB_AGENT`, `PLAYER_INTERNAL`, `PUBLIC_BASE`, `GLOBALPING_BASE`, `JSDEV_*`) overrides defaults; user settings live in `data/settings.json` (`net.proxy_url` overrides legacy `data/netprobe.json`; `js.dev_url`/`token`; `tv.host/client/max_tv`; `scan.auto_hours`; `crawl.interval_hours`) and are read through `load_settings()`/`js_proxy()`/`net_proxy_url()`.
- Publish policy (`data/publish.json`), subscription policy (`data/subscription_policy.json`), task toggles (`data/tasks.json`), and rollout (`data/rollout.json`) are separate persisted policies; changing them does not mutate source records.

---

*Architecture analysis: 2026-12-29*
