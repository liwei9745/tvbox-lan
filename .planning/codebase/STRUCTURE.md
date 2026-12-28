# Codebase Structure

**Analysis Date:** 2026-12-29

> **Working-tree note:** Written from the working tree on branch `feat/detection-p0`, which was being edited concurrently (uncommitted: `admin/admin.py`, `admin/assets/pages/library.js`, `admin/source_agent.py`, `tools/media-probe.py`, `docs/源测试体系.md`, plus new `admin/health_score.py`, `admin/doh_pin.py` and several new tests). Paths and conventions below are stable; line counts/counts are from analysis time.

## Directory Layout

```text
tvbox-lan/
├── .github/workflows/        # 7 workflows: tests + Android/desktop/standalone/server/unified release
├── .planning/codebase/       # GSD codebase maps (this output; not application code)
├── admin/                    # admin service (Python stdlib only) + workbench SPA assets
│   ├── admin.py              # monolith: HTTP API, detection orchestration, publish, update, backup
│   ├── shells.py             # multi-client config builders (tvbox/ok/ok-safe/tgyy/catvod/live) + export
│   ├── source_catalog.py     # preset catalog, bundled snapshots, portable source pack, monitor
│   ├── source_network.py     # read-only per-source HTTP/TLS/DNS/MD5 probe
│   ├── source_agent.py       # rules-v1 diagnosis advice (no mutation)
│   ├── validation_evidence.py# persistent L5 playback evidence (URL hash + host only)
│   ├── health_score.py       # (new, uncommitted) explainable health score (shadow mode)
│   ├── doh_pin.py            # (new, uncommitted) DoH-resolved socket-pinned fetch fallback
│   ├── player_clients.py     # local FongMi/OK-family API playback probe (loopback 9978-9998)
│   ├── device_links.py       # local-only SSH/ADB connection profiles
│   ├── portable_backup.py    # portable ZIP backup/restore + WebDAV client
│   ├── service_policy.py / service_state.py / service_sync.py
│   ├── subscription_policy.py / runtime_checks.py
│   ├── app.html              # SPA shell; registers all page routes
│   └── assets/
│       ├── core.js           # api(), hash router, toast, SSE client
│       ├── ui.js             # component factories (kpi/tag/card/chips/drawer/...)
│       ├── pages/*.js        # 25 page modules (stage, library, sites, import, settings, ...)
│       ├── presets/          # bundled preset sources (e.g. 4k-av-jz)
│       ├── img/              # logos/icons
│       └── *.css, qrcode.js, hls.min.js
├── apps/
│   ├── tvbox-lan-android/    # Android host (Kotlin + Chaquopy Python + embedded Node)
│   │   └── app/src/main/
│   │       ├── java/com/liwei9745/tvboxlan/  # MainActivity, ServerService, NodeBridge, UpdateBridge, ...
│   │       ├── python/tvbox_boot.py          # boots admin+player in-process
│   │       ├── cpp/native-lib.cpp            # node entry
│   │       ├── res/                          # icons, TV banner
│   │       └── AndroidManifest.xml
│   └── tvbox-lan-desktop/    # Electron desktop host (main.js, preload.js, renderer/, boot-startup.js)
├── data/                     # runtime state (mostly gitignored); inbox/ kept
├── docs/                     # design/operations notes (源测试体系.md, js-runtime-plan.md, ...)
├── live-iptv-api/            # optional IPTV API compose (Guovin/iptv-api, :18081)
├── openclash/                # router split rules for direct-connect TV domains
├── player/                   # Python player service
│   ├── player.py             # /api/*, /cms bridge, /p, /r, /parse, live, usability probe
│   ├── runner.py             # single-source subprocess executor
│   ├── base/spider.py        # base.spider compatibility layer
│   ├── requirements.txt      # requests/bs4/lxml/Pillow/pycryptodome deps
│   └── Dockerfile
├── server/                   # all-in-one image + standalone entry
│   ├── standalone.py         # combined admin+player+Node worker launcher (PyInstaller entry)
│   ├── entrypoint.sh / Dockerfile / nginx.conf / pyinstaller.spec
│   └── start-*.sh|command|bat
├── tests/                    # 51 files: unittest suites + browser/ADB/update smoke scripts
├── tools/
│   ├── jsdev/                # Node JS/Conflux executor
│   │   ├── worker.mjs        # HTTP /health /test /scan /cancel /conflux; queue + isolation
│   │   ├── conflux-run.mjs   # Conflux definePackage extension runner
│   │   ├── run-spider.mjs    # single-source CLI harness
│   │   ├── lib/              # catvod-host.mjs, sync-http.mjs, sync-http-worker.mjs
│   │   ├── samples/, webhome/
│   │   └── README.md
│   ├── catpaw/template.js    # catpaw (index.js.md5) subscription template
│   ├── media-probe.py        # ffprobe HTTP helper (:18098) with metrics + error codes
│   ├── adb-agent.py          # ADB HTTP agent (:18099), /tvverify, emulator helpers
│   ├── engine-agent.py       # legacy KO engine proxy (:18101)
│   ├── tv-verify.py / kotv-probe.py / verify_android_apks.py / qrlogin.mjs / gen_logos.py
│   └── tvbox-*.service       # systemd units for host sidecars
├── www/                      # static published configs + generated sources
│   ├── tvbox.json            # checked-in empty sample; overwritten by publish()
│   ├── live/.gitkeep
│   └── (py/, js/, catpaw/, ok.json, ok-safe.json, tgyy.json, catvod.json, live.* generated)
├── docker-compose.allinone.yml   # recommended one-container deployment
├── docker-compose.yml        # legacy multi-container deployment
├── nginx.conf                # legacy compose nginx (must proxy published configs to admin)
├── deploy.sh / split-probe.sh
├── README.md / TRAE_交接文档.md / 部署说明.md / PASSWALL-分流记录.md
├── LICENSE / .gitignore
└── (generated, ignored) apps/*/build, apps/tvbox-lan-desktop/dist, .private/, data/*, tools/jsdev/node(.exe)
```

## Directory Purposes

**`admin/`:**
- Purpose: the admin service (std-lib Python 3), its HTTP API/SPA assets and helper modules.
- Contains: `admin.py` monolith; helper modules (`health_score.py`, `doh_pin.py`, `source_network.py`, `source_agent.py`, `validation_evidence.py`, `player_clients.py`, `device_links.py`, `portable_backup.py`, `service_*.py`, `subscription_policy.py`, `runtime_checks.py`, `shells.py`, `source_catalog.py`); `app.html`; `assets/`.
- Key files: `admin/admin.py`, `admin/app.html`, `admin/assets/core.js`, `admin/assets/pages/stage.js`, `admin/assets/pages/library.js`, `admin/health_score.py`.

**`admin/assets/pages/`:**
- Purpose: one ES module per workbench page/tab; default-export an async `(root) => {}` renderer.
- Contains: `dashboard.js`, `stage.js` (detection center), `library.js` (cards), `sites.js` (table), `import.js`/`subscribe.js`/`web.js` (host tabs), `clients.js`, `settings.js`, `devices.js`, `update.js`, `backup.js`, `dedupe.js`, `toggles.js`, `live.js`, `records.js`/`tasks.js`/`logs.js`/`play.js`, `github.js`, `compat.js`, `help.js`, `shell.js`, `tools.js`; `host.js` is the tab host.
- Key files: `admin/assets/pages/host.js`, `admin/assets/pages/stage.js`, `admin/assets/pages/library.js`.

**`apps/tvbox-lan-android/`:**
- Purpose: Android phone/TV host that runs the whole server on-device.
- Contains: Gradle project (`app/build.gradle`, flavors `tv`/`mobile`), Kotlin host (`MainActivity.kt`, `ServerService.kt`, `NodeBridge.kt`, `UpdateBridge.kt`, `ApkDownload.kt`, `BootReceiver.kt`, `ServicePanel.kt`), Chaquopy Python launcher (`app/src/main/python/tvbox_boot.py`), native node entry (`cpp/native-lib.cpp`), resources/manifest.
- Key files: `apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/ServerService.kt`, `NodeBridge.kt`, `app/src/main/python/tvbox_boot.py`, `app/build.gradle`.

**`apps/tvbox-lan-desktop/`:**
- Purpose: Electron desktop host that bundles and supervises the standalone server.
- Contains: `main.js` (window/tray/menu, bundled server, UDP+subnet discovery, smoke mode), `preload.js`, `renderer/index.html`, `boot-startup.js`, `offline-demo.cjs`, `installer.nsh`, assets.
- Key files: `apps/tvbox-lan-desktop/main.js`, `renderer/index.html`.

**`data/`:**
- Purpose: runtime state, caches, backups and audit history; injected at runtime via `ROOT` (default `/srv/data`; `~/.tvbox-lan` for standalone; app-private dir on Android).
- Contains: `sites.json` source library; probe result files (`engine_probe.json`, `deepscan.json`, `l5_tv.json`, `validation_evidence.json`, `conflux_probe.json`, `conflux_deep.json`, `multinode.json`, `js_test.json`, `js_batch.json`, `sub_test.json`, `health.json`, `usability.json`, `liveness.json`, `deepscan.json`...); policies (`publish.json`, `subscription_policy.json`, `settings.json`, `tasks.json`, `rollout.json`...); `records.jsonl`, `audit.log`, `samples.jsonl`; `backups/`, `deleted/`, `versions/`, `inbox/`, `tmp/`, `cache/`.
- Key files: `data/inbox/README.txt` (tracked); everything else is generated at runtime.

**`docs/`:**
- Purpose: long-form design/operations notes (Chinese, append-only test logs).
- Contains: `源测试体系.md` (layered source-test system L0–L5 + per-round results; new P0 sections 42–43), `js-runtime-plan.md` (Android embedded Node plan/status), `移动端方案.md`, `客户端兼容.md`, `android-service-checklist.md`, `GitHub-Actions-多平台客户端构建方案.md`.
- Key files: `docs/源测试体系.md`, `docs/js-runtime-plan.md`.

**`player/`:**
- Purpose: executes Python TVBox sources and exposes playback/probe/CMS-bridge HTTP endpoints.
- Contains: `player.py` (server, call_source, CMS bridge, media proxy, HLS rewrite, usability probe), `runner.py` (single-source subprocess), `base/spider.py` (compat base class), `requirements.txt`, `Dockerfile`.
- Key files: `player/player.py`, `player/runner.py`, `player/base/spider.py`.

**`server/`:**
- Purpose: packaging/deployment entry points.
- Contains: `standalone.py` (combined launcher, bundled Node start, PyInstaller `--tvbox-runner`), `entrypoint.sh` (all-in-one container: nginx+admin+player+worker), `Dockerfile`, `nginx.conf`, `pyinstaller.spec`, start scripts.
- Key files: `server/standalone.py`, `server/entrypoint.sh`, `server/Dockerfile`, `server/nginx.conf`.

**`tests/`:**
- Purpose: unit/integration/smoke coverage.
- Contains: 51 files — Python `unittest` suites (`test_*.py`), plus `stage_mobile_smoke.py`, `android_jsdev_*.py`, `update_smoke.py` (manual/CI smoke scripts). New/uncommitted at analysis: `test_health_score.py`, `test_health_metrics.py`, `test_media_check.py`, `test_media_probe_service.py`, `test_deep_probe_rules.py`, `test_doh_pin.py`, `test_fetch_resilience.py`.
- Key files: `tests/test_service_api.py`, `tests/test_cms_search_gate.py`, `tests/test_source_network.py`, `tests/test_jsdev_queue.py`, `tests/test_remote_jsdev.py`, `tests/test_player_clients.py`, `tests/test_subscription_policy.py`, `tests/test_source_evidence_api.py`, `tests/test_health_score.py`.

**`tools/`:**
- Purpose: standalone helper executables and host-side sidecars; not imported by admin except via HTTP.
- Contains: `jsdev/` Node executor, `catpaw/template.js`, `media-probe.py`, `adb-agent.py`, `engine-agent.py`, `tv-verify.py`, `kotv-probe.py`, `verify_android_apks.py`, `qrlogin.mjs`, `gen_logos.py`, `pull-watch.sh`, systemd units `tvbox-*.service`.
- Key files: `tools/jsdev/worker.mjs`, `tools/jsdev/lib/catvod-host.mjs`, `tools/jsdev/conflux-run.mjs`, `tools/media-probe.py`, `tools/adb-agent.py`, `tools/catpaw/template.js`.

**`tools/jsdev/`:**
- Purpose: Node runtime for CatVod/FongMi JS sources, CatPaw CommonJS bundles, and Conflux extensions.
- Contains: `worker.mjs` (HTTP + queue + isolation), `lib/catvod-host.mjs` (host API shims), `lib/sync-http.mjs`/`sync-http-worker.mjs` (Android sync fetch/proxy), `conflux-run.mjs`, `run-spider.mjs`, `samples/`, `webhome/`, `package.json` (ESM; optional esbuild/undici), `README.md`.
- Key files: `tools/jsdev/worker.mjs`, `tools/jsdev/lib/catvod-host.mjs`, `tools/jsdev/conflux-run.mjs`.

**`www/`:**
- Purpose: static directory served by nginx (18080) or admin; generated client configs and local scripts.
- Contains: `tvbox.json` (sample in repo; overwritten), generated `ok.json`, `ok-safe.json`, `tgyy.json`, `catvod.json`, `live.m3u`, `live.txt`, `py/*.py`, `js/*.js`, `live/`, `catpaw/` (index.js, index.config.js, md5s, zip, meta.json), uploaded `test-*.json`/`t.json` etc.
- Key files: `www/tvbox.json`, `www/catpaw/index.js` (generated), `www/py/` (generated).

**`live-iptv-api/`, `openclash/`:**
- Purpose: optional external integrations, not part of the server process. `live-iptv-api/` = compose for Guovin/iptv-api (lives source); `openclash/` = router-side direct-connect domain rules and probing scripts (`gen_rules.py`, `probe_direct.py`, `site-domains.tsv`).
- Key files: `live-iptv-api/docker-compose.yml`, `openclash/README.md`.

**`.planning/codebase/`:**
- Purpose: generated GSD maps (ARCHITECTURE, STRUCTURE, STACK, INTEGRATIONS, CONVENTIONS, TESTING, CONCERNS). Not runtime code; do not import from app code.

## Key File Locations

**Entry Points:**
- `admin/admin.py`: `main()` / `start_server()`; `Handler.do_GET` / `do_POST`; background loops started by `_AdminHTTPServer.start_background`.
- `player/player.py`: `main()` (HTTP server), `Handler`; `player/runner.py` `main()` (subprocess).
- `tools/jsdev/worker.mjs`: Node HTTP executor on 18097; CLIs `tools/jsdev/run-spider.mjs`, `tools/jsdev/conflux-run.mjs`.
- `server/standalone.py`: `main()` (combined admin + player + Node worker); `server/entrypoint.sh` (all-in-one container).
- `admin/app.html`: workbench shell; `admin/assets/core.js` (router/API/SSE); page modules in `admin/assets/pages/`.
- `apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/ServerService.kt` → `tvbox_boot.py` `boot()`; `NodeBridge.kt` (embedded Node); `MainActivity.kt` (WebView/UI).
- `apps/tvbox-lan-desktop/main.js`: Electron main / bundled server / discovery.
- `tools/media-probe.py` (:18098), `tools/adb-agent.py` (:18099), `tools/engine-agent.py` (legacy :18101).

**Configuration:**
- Compose: `docker-compose.allinone.yml` (recommended), `docker-compose.yml` (legacy), `live-iptv-api/docker-compose.yml`.
- Nginx: `nginx.conf` (legacy compose; must proxy published configs to admin), `server/nginx.conf` (all-in-one).
- Server env (see `admin/admin.py` top constants): `ROOT`, `TVBOX_RES_DIR`, `PORT`/`ADMIN_PORT`, `LAN_PORT`, `PLAYER_PORT`, `PLAYER_INTERNAL`, `PLAYER_BASE`, `PUBLIC_BASE`/`PUBLIC_HOST`/`PUBLIC_PLAYER`, `JS_DEV`, `JSDEV_TOKEN`, `JSDEV_HOST`, `ALLOW_PRIVATE`, `MEDIA_PROBE`, `ADB_AGENT`, `ENGINE_BASE`, `PARSE_BRIDGE`, `UPSTREAM`, `GLOBALPING_BASE`, `ADMIN_PASSWORD`, `TVBOX_DATA`, `TVBOX_DOH`, `RELEASE_VERSION` (in code).
- Runtime policies (under `data/`): `settings.json` (`net.proxy_url`, `js.dev_url`/`token`, `tv.host`/`client`/`max_tv`, `scan.auto_hours`, `crawl.interval_hours`), `publish.json`, `subscription_policy.json`, `tasks.json`, `rollout.json`, `service.json`, `webdav.json`, `github.json`, `creds.json`, `netprobe.json`, `views.json`, `split.json`, `proxy.json`, `extensions.json`, `player_client.json`.
- Python/JS manifests: `player/requirements.txt`, `tools/jsdev/package.json`, `apps/tvbox-lan-android/app/build.gradle` (+ root `build.gradle`, `settings.gradle`), `apps/tvbox-lan-desktop/package.json`, `server/pyinstaller.spec`.
- CI: `.github/workflows/tests.yml` (unittest + Playwright smoke + `node --check`), `release-all.yml`, `server.yml`, `server-standalone.yml`, `desktop.yml`, `android.yml`, `integrated-desktop.yml`.

**Core Logic:**
- Detection orchestration: `admin/admin.py` — `start_quick_check` / `cms_scan` / `cms_probe` / `_cms_search_probe` / `_media_check_detail` / `start_deepscan` / `_deep_check_one` / `js_scan` / `conflux_scan` / `conflux_deep` / `health_summary` / `unified_status` / `api_library`.
- External evidence: `gp_http` / `multinode_probe_key` / `multinode_scan` (Globalping); `start_tvverify` + `admin/player_clients.py` + `admin/validation_evidence.py` + `tools/adb-agent.py` + `tools/tv-verify.py` (L5/ADB); `admin/doh_pin.py` (DoH fallback); `admin/source_network.py` + `admin/source_agent.py` (read-only check/advice).
- Health scoring: `admin/health_score.py` + `health_update`/`health_record_many`/`_record_cms_health` in `admin/admin.py`.
- JS/Conflux runtime: `tools/jsdev/worker.mjs`, `lib/catvod-host.mjs`, `conflux-run.mjs`; admin side `js_dev_active`/`js_dev_call`/`js_scan`/`js_batch`/`conflux_*`.
- Py player: `player/player.py`, `player/runner.py`, `player/base/spider.py`; admin side `_deep_check_one`/`_stage_check_one`/`_pj`.
- Media probe: `tools/media-probe.py` (`extract_metrics`, `classify_error`, `probe`) + admin `_media_check_detail`/`_probe_media`/`_should_downgrade_probe`/`_fetch_head`.
- Publish/config shells: `admin/shells.py` + `admin/admin.py` `published_cfg`/`publish`/`config_validate`/`catpaw_build`; template `tools/catpaw/template.js`.
- Import/dedupe/presets: `import_any`/`_import_json`/`api_import_js`/`api_canon`/`_api_dup_of` in `admin/admin.py`; `admin/source_catalog.py`; subscription/baseline `sub_test`/`libretv_baseline`.
- Backup/sync/service: `admin/portable_backup.py`, `admin/service_sync.py`, `admin/service_policy.py`, `admin/service_state.py`; update logic (`gh_update_check`, `api_update_download`, `create_update_backup`) in `admin/admin.py`.
- Android/desktop hosts: `apps/tvbox-lan-android/...`, `apps/tvbox-lan-desktop/...`; mobile boot `tvbox_boot.py`; `server/standalone.py`.

**Testing:**
- Unit/integration: `tests/test_*.py` — run `python -B -m unittest discover -s tests -p "test*.py" -v` (Python 3.11, `player/requirements.txt` installed).
- Browser: `tests/test_preset_import_ui.py` (needs `TVBOX_REQUIRE_BROWSER_TESTS=1` + Playwright 1.55), `tests/stage_mobile_smoke.py --bundled-chromium`.
- Device/smoke scripts: `tests/android_jsdev_cancel_smoke.py`, `tests/android_jsdev_diagnostics_smoke.py`, `tests/android_jsdev_startup_bench.py`, `tests/update_smoke.py`.
- Key suites by area: CMS/search `test_cms_search_gate.py`, `test_health_metrics.py`; evidence/agent `test_source_evidence_api.py`, `test_validation_evidence.py`, `test_source_agent.py`, `test_health_score.py`; network/DoH/media `test_source_network.py`, `test_doh_pin.py`, `test_fetch_resilience.py`, `test_media_check.py`, `test_media_probe_service.py`, `test_deep_probe_rules.py`; JS `test_jsdev_queue.py`, `test_jsdev_security.py`, `test_remote_jsdev.py`, `test_bundled_jsdev.py`; player/clients `test_player_clients.py`, `test_player_client_autowake.py`; publish/subscription `test_subscription_policy.py`, `test_clients_subscription_merge.py`, `test_unified_import.py`, `test_import_pair.py`, `test_preset_catalog.py`, `test_bundled_preset.py`; lifecycle/platform `test_lifecycle_policy.py`, `test_lifecycle_static.py`, `test_service_api.py`, `test_runtime_checks.py`, `test_device_links.py`, `test_update_platform.py`, `test_update_stream.py`, `test_update_notice_backup.py`, `test_desktop_boot.py`, `test_android_boot.py`, `test_android_embedded_node.py`, `test_android_abi_splits.py`, `test_android_apk_verifier.py`, `test_mobile_edition.py`, `test_allinone_deploy.py`, `test_lan_dualstack.py`, `test_true_device_batch.py`, `test_tv_deck_import_layout.py`, `test_tv_drawer.py`, `test_provenance.py`.
- JS syntax: `node --check` over every `tools/jsdev/**/*.mjs` (CI job `js-syntax`).
- CI: `.github/workflows/tests.yml` (python-tests, browser-smoke, js-syntax).

## Naming Conventions

**Files:**
- Python modules: `snake_case.py`; test files `test_<topic>.py`; helper modules named by responsibility (`source_network.py`, `source_agent.py`, `validation_evidence.py`, `health_score.py`, `doh_pin.py`); entry scripts `admin.py`, `player.py`, `runner.py`, `worker.mjs`.
- Frontend: page modules match route names (`admin/assets/pages/stage.js` ↔ `#/stage`, `library.js` ↔ `#/library`); shared helpers `core.js`/`ui.js`/`host.js`; CSS `tokens.css`, `base.css`, `components.css`, `layout.css`, `pages.css`, `update.css`.
- JS tooling: ESM `.mjs` under `tools/jsdev/`; `lib/*.mjs` for shared runtime helpers.
- Android: Kotlin files PascalCase (`MainActivity.kt`, `ServerService.kt`, `NodeBridge.kt`, `UpdateBridge.kt`, `ApkDownload.kt`); Python helper `tvbox_boot.py`; resources under `res/`.
- Docs: Chinese or English allowed; root handover docs `TRAE_交接文档.md`, `部署说明.md`; numbered evidence logs in `docs/源测试体系.md`.
- Systemd/Compose: `tvbox-<service>.service`; `docker-compose.yml` / `docker-compose.allinone.yml`.

**Directories:**
- Lower-case role names at repo root (`admin`, `player`, `server`, `tests`, `tools`, `docs`, `data`, `www`); feature subdirs (`admin/assets/pages`, `admin/assets/presets`, `tools/jsdev/lib`, `tools/catpaw`).
- Android source sets `app/src/main/{java,python,cpp,res}`; package path `com/liwei9745/tvboxlan`; flavors `src/tv`, `src/mobile`.
- Runtime data files live flat in `data/` (`<snake>.json`, `records.jsonl`, `audit.log`); generated static outputs in `www/` (`py/`, `js/`, `catpaw/`, `live/`).

**Identifiers & JSON shape:**
- Site keys are prefixed by type: `cms_<hash>`, `py_<hash>`, `js_<hash>`, `cfx_<slug>`, `jar_<hash>`; import provenance ids are `sha256(identity)[:24]`.
- Internal site/probe records use `snake_case` (`stage_view`, `engine_fails`, `search_state`, `js_verdict`, `import_sources`, `via_doh`, `media_error`, `probe_error_code`).
- Workbench API responses use `camelCase` (`healthScore`, `healthStatus`, `healthBreakdown`, `playbackOk`, `importedAt`, `sourceType`, `hasPlaybackCandidate`, `viaDoh`, `mn_tag`...); note the mixed convention — convert at the boundary, don't leak snake_case into new UI fields or assume camelCase in persisted files.
- Stage values: `candidate` | `promoted` | `plain` | `rejected`; `stage_view`: `ok-engine` | `ok-js` | `ok-quick` | `ok-extension`; `js_verdict`: `ok_full` | `catpaw_ok` | `home_only` | `needs_proxy` | `not_spider` | `timeout` | `duplicate`; `unified_status`: `ok` | `client` | `pan` | `dead` | `untested` | `searchbad` | `unknown`; health status: `good` | `warn` | `bad` | `unknown`.
- Media error codes: `OK`, `FFPROBE_NOT_FOUND`, `FFMPEG_TIMEOUT`, `HTTP_UNAUTHORIZED/FORBIDDEN/NOT_FOUND/4XX/5XX`, `FFMPEG_INVALID_DATA`, `NO_STREAMS`, `NETWORK`, `FFMPEG_UNDEFINED`, `PROBE_UNAVAILABLE`.
- API route naming is mixed; prefer `/api/<area>/<action>` (`/api/player-clients/test`, `/api/multinode/one`, `/api/health/summary`, `/api/source/network`); some legacy flat routes remain (`/api/cms-scan`, `/api/checkcfg`, `/api/import-js`). Register state-changing actions under `do_POST` only, read-only views under `do_GET`.

## Where to Add New Code

**New Feature:**
- Primary code: backend handler in `admin/admin.py` (`Handler` method or module-level `api_*`-style function) plus pure logic in a new `admin/<topic>.py` (stdlib-only) if it grows beyond a few lines; register the route once in `Handler.do_POST` (mutations) or `do_GET` (reads) at the matching section; validate the body explicitly; use `LOCK`/`atomic_write` for state, `record_add`/`audit` for history.
- Frontend: add `admin/assets/pages/<name>.js` (default export `async function page(root) {}`), import it and call `route("<name>", page)` in `admin/app.html` (~line 148+ module block), add a nav link with `data-route`; reuse `api/$/esc/toast` from `core.js` and factories from `ui.js`. If the page belongs under an existing tab host, add it to the `makeHost({tabs:[...]})` config in `admin/app.html` instead.
- Tests: `tests/test_<feature>.py` (unittest; follow temp-ROOT patterns used by `test_service_api.py`/`test_health_metrics.py`); browser flows in `tests/test_preset_import_ui.py`/`tests/stage_mobile_smoke.py`; run `python -B -m unittest discover -s tests -p "test*.py"`.

**New Component/Module:**
- Implementation: new backend helper `admin/<name>.py` imported at top of `admin.py` (never import `admin` from helpers — mirror constants if needed, as `source_network.py` does with `JS_SPIDER_SIGNS`); new player feature in `player/` (`player.py` handlers/`runner.py` methods); new sidecar in `tools/<name>.py` or `tools/jsdev/`; new frontend page in `admin/assets/pages/`.
- For a new evidence layer: add file constant near the other `*_FILE` constants in `admin/admin.py`; add a background job dict + lock + starter following `DEEP`/`MULTI`; write with `atomic_write`; merge in `health_summary()` and, if filterable, `api_library()`; if it changes the item contract consumed by `source_agent`, update `admin/source_agent.py` `_evidence()`; keep `unified_status()` precedence explicit.
- For a new probe transport: add a `_probe_*` helper that returns a structured dict with an error code; keep it behind the existing fallback order (don't make it primary); record evidence fields (`via_*`, `*_error`); add unit tests with monkeypatched transport and probe-unavailable cases.

**Utilities:**
- Shared helpers: backend pure helpers in `admin/` (stdlib only, no globals, unit-testable like `health_score.py`/`doh_pin.py`); player helpers in `player/`; Node helpers in `tools/jsdev/lib/`; host agents in `tools/`.
- Frontend shared helpers: `admin/assets/core.js` (`api`, `esc`, `toast`, `render`, `connectEvents`), `admin/assets/ui.js` (cards/tags/drawer/skeleton), `admin/assets/pages/host.js` (tab composition).
- Paths: always derive from `ROOT`/`WWW`/`DATA`/`ADMIN_DIR`/`RES_DIR` constants; never hard-code `/srv` or Docker-bridge hosts for new code.

**New detection / health logic:**
- Primary code: `admin/admin.py` (`cms_probe`/`_cms_search_probe`/`_media_check_detail`/`_deep_check_one`/`_should_downgrade_probe`/`_record_cms_health`/`health_record_many`/`health_summary`) + `admin/health_score.py` (pure formula; `DIMENSIONS`/`WEIGHTS`); `admin/doh_pin.py` for same-host DNS diagnostics.
- Tests: `tests/test_health_score.py`, `tests/test_health_metrics.py`, `tests/test_media_check.py`, `tests/test_media_probe_service.py`, `tests/test_deep_probe_rules.py`, `tests/test_doh_pin.py`, `tests/test_fetch_resilience.py`, `tests/test_cms_search_gate.py`.
- Wiring rule: pass an evidence item matching the `health_summary` item contract to `source_agent.diagnose`; don't mutate CFG/health from advice; don't change `unified_status`/promotion/publish while health score is shadow-mode unless explicitly planned (docs `42).

**New JS/Conflux worker feature:**
- Implementation: add route in `tools/jsdev/worker.mjs` (`http.createServer` handler; keep queue/timeout/cancel semantics) and host API in `tools/jsdev/lib/catvod-host.mjs`; call it through `js_dev_call(...)` in `admin/admin.py` (never `JS_DEV` directly); expose capability/status via `detection_capabilities`/`js_diagnostics` if needed.
- Tests: `tests/test_jsdev_queue.py`, `tests/test_jsdev_security.py`, `tests/test_remote_jsdev.py`, `tests/test_bundled_jsdev.py`; run `node --check` on every `.mjs` file.

**New client config format:**
- Implementation: builder in `admin/shells.py` (`BUILDERS` + `build_<kind>` + `write_static`/`export_zip` as needed), route/alias in `admin/admin.py` (`/api/cfg/<kind>`, `/api/cfg/pack`, `PUB_FILES` if public), subscription-policy handling if it carries `sites`, docs in `docs/客户端兼容.md` + `admin/assets/pages/clients.js`/`settings.js` for links.
- Tests: `tests/test_clients_subscription_merge.py`, `tests/test_subscription_policy.py`, `tests/test_desktop_boot.py` for boot-time config checks; run `config_validate` via `/api/config/validate`.

**New source type / importer:**
- Implementation: `import_any`/`_import_json`/`api_import_js` (`admin/admin.py`), `_crawl_add_*` helpers, `dedupe_key`/`api_canon`, `source_kind_of`, `_source_location`, `import_interface_label`, target selection in `cms_scan`/`js_scan`/`js_sources`, and publish filtering in `published_cfg`/`shells` as appropriate.
- Tests: `tests/test_unified_import.py`, `tests/test_import_pair.py`, `tests/test_provenance.py`, `tests/test_dupe/`-style cases in existing suites; add a fixture under `tests/`.
- For Conflux: `conflux_import`/`conflux_scan`/`conflux_deep`/`conflux_promote` (`cfx_*` keys; excluded from regular publish).

**Utilities / shared fixtures:**
- Test fixtures live inline in each `tests/test_*.py` (temp dirs + `patch.object` of `admin` globals like `ROOT`/`CFG`/`WWW`); no central conftest. Follow the pattern in `tests/test_service_api.py`/`tests/test_health_metrics.py`.

## Special Directories

**`data/`:**
- Purpose: all runtime state (library, probes, policies, history, backups). Created by `ensure_dirs()`; injected via `ROOT`.
- Generated: Yes
- Committed: No (`.gitignore` ignores `data/*`; only `data/inbox/README.txt` is tracked).

**`data/backups/`, `data/versions/`, `data/deleted/`, `data/inbox/`:**
- Purpose: JSON backups (keep 30), publish snapshots + version rollback metadata, removed-source archive, import drop folder.
- Generated: Yes (`inbox` is user-fed; README tracked)
- Committed: No (README under `inbox` only)

**`www/py/`, `www/js/`, `www/catpaw/`, `www/live/` (plus `www/ok.json`, `ok-safe.json`, `tgyy.json`, `catvod.json`, `live.m3u`, `live.txt`):**
- Purpose: generated sources and published client configs; served by nginx/admin.
- Generated: Yes (`publish`/imports/catpaw_build write them)
- Committed: No (except `www/tvbox.json` sample and `www/live/.gitkeep`).

**`.private/`:**
- Purpose: local-only device connection credentials (`.private/device-connections.json`); outside `data`/`www` so portable backups exclude it.
- Generated: Yes (on saving device profiles)
- Committed: No (ignored; never logged/returned).

**`tools/jsdev/node` / `node.exe`, `tools/jsdev/.store.json`:**
- Purpose: bundled Node runtime copied by release workflows; local spider store used by `catvod-host.mjs`.
- Generated: Yes
- Committed: No (ignored by `.gitignore`).

**`apps/tvbox-lan-android/app/build/`, `apps/tvbox-lan-android/.gradle/`, `apps/tvbox-lan-desktop/{node_modules,dist,server-dist}/`, `build/`, `dist/`:**
- Purpose: build outputs / dependency caches.
- Generated: Yes
- Committed: No (ignored).

**`.planning/codebase/`:**
- Purpose: GSD mapping documents (this directory).
- Generated: Yes (by map-codebase)
- Committed: Yes (GSD planning artifacts; treat as docs, not app code).

---

*Structure analysis: 2026-12-29*
