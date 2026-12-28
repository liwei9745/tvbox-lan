# External Integrations

**Analysis Date:** 2026-12-29

## APIs & External Services

**Source content & spider execution (arbitrary upstream):**
- Imported Python/JS sources (`www/py/*.py`, `www/js/*.js`), their upstream websites, and M3U/TXT live lists — outbound HTTP issued from `player/player.py`, `player/runner.py`, `player/base/spider.py`, and `admin/source_network.py`.
  - SDK/Client: `requests` / `urllib.request` in Python (`player/requirements.txt`); Node built-ins (`fetch`, `vm`, `crypto`, `child_process`) in `tools/jsdev/worker.mjs`.
  - Auth: per-source credentials in `data/creds.json` (managed via `POST /api/creds`); no global upstream key.
  - Guards: `admin/source_network.py` validates registered sources before fetching; JS worker blocks private targets unless `ALLOW_PRIVATE=1` (`tools/jsdev/worker.mjs:286`). Server-side outbound proxy configured in `data/proxy.json` (`http`/`https`/`socks5`/`socks5h`) is injected into source subprocess env by `player/player.py:178-183` (`HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY`/`NO_PROXY`).

**GitHub Releases & self-update:**
- GitHub Releases API `https://api.github.com/repos/liwei9745/tvbox-lan/releases/latest` (`UPDATE_API_URL`, `admin/admin.py`); fallback to mirror API, `releases.atom`, and release page (`gh_update_check`, `admin/admin.py`).
- Download mirrors (`UPDATE_MIRRORS`, `admin/admin.py`): GitHub direct plus `https://ghproxy.net/`, `https://gh-proxy.org/`, `https://gh-proxy.com/`; latency probed with Range requests, auto/manual line selection, failover on download failure.
  - SDK/Client: stdlib `urllib.request` / `http.client`.
  - Auth: none for public releases (no GitHub token needed for update checks). Repo constant `UPDATE_REPO = "liwei9745/tvbox-lan"`.
  - Android update path: `UpdateBridge.kt` / `ApkDownload.kt` download through the local admin `http://127.0.0.1:18090/api/update/download` (`ApkDownload.kt:35`) and install via `FileProvider` `${applicationId}.updates` (`AndroidManifest.xml`, `res/xml/update_paths.xml`).

**GitHub repository sync (optional, user token):**
- GitHub REST / Git Data API `https://api.github.com` (`gh_request`, `admin/admin.py`) — reads `main` tree and pushes changes under `GH_PREFIXES = ("admin/", "tools/jsdev/", "tools/catpaw/", "docs/")` to `liwei9745/tvbox-lan` (`admin/admin.py`).
  - Auth: user-supplied personal access token (repo write) stored in `data/github.json` (chmod 0600, excluded from backups by default); exposed via `/api/github/sync` (`admin/admin.py`).

**Preset source catalogs & shared feeds:**
- `PRESETS` in `admin/source_catalog.py` — curated third-party TVBox JSON and CatVod `index.js.md5` catalog entries fetched from jsDelivr (`cdn.jsdelivr.net`), `kstore.vip` hosts, `raw.githubusercontent.com` via `gh-proxy.org`, `pan-site-monitor.douer.me`, and similar (≈15 entries at analysis time). Note: some entries embed third-party basic-auth credentials in the URL; values are intentionally not reproduced here.
  - Auth: embedded per-entry credentials for some presets; user-supplied URLs otherwise.
  - Exposed to the UI via `GET /api/source-catalog` (`admin/admin.py`); verified during import with `admin/source_network.py`.
- Conflux catalog import: default `https://maxbo718.github.io/conflux-subscribe/catalog-mirror.json` (`conflux_import`, `admin/admin.py`; route `POST /api/conflux/import`).
- LibreTV sources baseline: default `https://cdn.jsdelivr.net/gh/rss1126/libretv-sources@main/libretv-sources.json` (`libretv_baseline`, `admin/admin.py`).
  - Auth: none. Both are user-overridable URLs and use the optional server proxy on failure.

**Bilibili login / credentials:**
- `https://passport.bilibili.com/x/passport-login/web/qrcode/generate` and `/poll` (`admin/admin.py`; Referer `https://www.bilibili.com/`), used to obtain `SESSDATA` / `bili_jct` / `DedeUserID` cookies stored per source in `data/creds.json`; `data/creds.json` is written through `/api/creds`.
  - Auth: user-scanned Bilibili QR login; live polling sessions held in memory (`BILI_SESS`, `admin/admin.py`).
  - Alternate path: `tools/qrlogin.mjs` drives a local Chrome via CDP, screenshots the QR, polls cookies, and posts them to the workbench (defaults to LAN admin host, overridable with `--admin`).

**Telegram notifications:**
- Bot API `https://api.telegram.org/bot<token>/sendMessage` (`tg_send`, `admin/admin.py`).
  - Auth/config: `bot_token` + `chat_id` in `data/settings.json` under `tg`; disabled unless `tg.enabled`; respects the configured server proxy; test message sender at `admin/admin.py`.

**Globalping multi-node probes:**
- `https://api.globalping.io` (`GLOBALPING_BASE`, `admin/admin.py`) — HTTP reachability checks from China / Hong Kong / Japan / US vantage points (`gp_http`, `admin/admin.py`).
  - Auth: none. Results persisted in `data/multinode.json`; route `GET /api/multinode` (`admin/admin.py`).

**Public IP & proxy test helpers:**
- `http://ip.3322.net/` for public-IP lookup (`admin/admin.py`); `https://www.baidu.com` for the proxy connectivity test (`test_proxy`, `admin/admin.py`; `POST /api/proxy`). No auth.

**Optional live IPTV feed (`live-iptv-api/`):**
- `guovern/iptv-api:latest` container (`live-iptv-api/docker-compose.yml`, host port 18081, env `PUBLIC_URL`) generates `m3u`/`txt` live lists for `lives[].url` in `www/tvbox.json`. Not started by the main compose files.

**Local host sidecars (HTTP, same host or Docker bridge):**
- **Node JS executor** — `tools/jsdev/worker.mjs`; URL from `JS_DEV` (legacy compose `http://tvbox-jsdev:18097`, all-in-one/standalone `http://127.0.0.1:18097`; admin default fallback `http://172.17.0.1:18097`). Endpoints: `GET /health`, `POST /test`, `POST /scan`, `POST /conflux`, `POST /cancel` (`worker.mjs:668-716`). Auth: shared `JSDEV_TOKEN` sent as `X-JSDev-Token`, verified with `timingSafeEqual` (`worker.mjs:680`); auto-generated per container/standalone start when unset (`server/entrypoint.sh:21-24`, `server/standalone.py:263`); `JSDEV_HOST` defaults to 127.0.0.1, 0.0.0.0 in all-in-one image. On Android, nodejs-mobile runs in-process/worker_threads (`TVBOX_JSDEV_EMBEDDED=1`) and can be overridden by a remote executor URL in settings.
- **Player / playback service** — `player/player.py`; admin reaches it via `PLAYER_INTERNAL` (all-in-one `http://127.0.0.1:8001`, legacy `http://tvbox-player:8000`); public URL from `PUBLIC_PLAYER` / `PLAYER_PORT`. Runs in-process in standalone and Android (`server/standalone.py`, `apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py`).
- **FongMi / OK-family on-device HTTP API** — loopback ports `9978–9998` (`PORT_FIRST`/`PORT_LAST`, `admin/player_clients.py:12-13`); admin calls `GET /device`, `POST /action` (push), `GET /media` (`admin/player_clients.py:157,195,225`), IPv4/IPv6 loopback only; bindings persisted in `data/player_client.json`; used for 「真机实测」.
- **KO影视 engine** — host API `http://127.0.0.1:9978/api/v1`, proxied by `tools/engine-agent.py` on port 18101 (`ENGINE_BASE` admin default `http://172.17.0.1:18101`; systemd unit `tools/tvbox-engine-agent.service`); also driven by `tools/kotv-probe.py`. `ENGINE_AUTO_HOURS` default 6 (`admin/admin.py`).
- **Media probe (ffprobe)** — `tools/media-probe.py`, port 18098 (`MEDIA_PROBE`, admin default `http://172.17.0.1:18098`; systemd unit `tools/tvbox-media-probe.service`); shells out to host `ffprobe`.
- **ADB agent** — `tools/adb-agent.py`, port 18099 (`ADB_AGENT`, admin default `http://172.17.0.1:18099`; systemd unit `tools/tvbox-adb-agent.service`); drives `/usr/bin/adb` and TV package `com.fongmi.android.tv`; can manage an Android emulator (`EMU_NAME`, `EMU_IMAGE`, `EMU_HOST`, `EMU_APK`; image `budtmo/docker-android:emulator_11.0`). Admin calls `GET /api/adb?action=...` (`admin/admin.py`).
- **SSH/ADB device profiles** — `admin/device_links.py` runs local `adb` (`TVBOX_ADB`) or `paramiko` SSH; secrets in `ROOT/.private/device-connections.json` (never returned by API, excluded from backups; `.private/` gitignored); routes `/api/device-connections`, `/api/device-connections/save|test|delete` (`admin/admin.py`).
- **Parse bridge** — `PARSE_BRIDGE` admin default `http://172.17.0.1:18092` (`admin/admin.py`); documented in `部署说明.md` §附 (systemd `tvbox-parse-bridge.service`, `GET /parse?url=`). The bridge implementation and its service unit are NOT in this repository.
- **Legacy internal hosts** — `UPSTREAM=http://tvbox-lan` and `LOGIN_INTERNAL=http://tvbox-login:8000` defaults in `admin/admin.py,119`; no `tvbox-login` service exists in current compose files.

**Router / OpenClash helpers (`openclash/`):**
- `openclash/gen_rules.py`, `openclash/probe_direct.py` read `openclash/domains.txt` / `openclash/site-domains.tsv` and emit `openclash/custom_rules.list`, `openclash/fake_filter.list`, `openclash/tvbox-direct.yaml`; operator scripts, not runtime dependencies.

## Data Storage

**Databases:**
- None — no SQL, ORM, or database driver in the repository (no sqlite3 / redis / psycopg / pymysql usage).
- State is JSON/flat files under one data root (`ROOT`): `data/` in Docker (bind `./data:/srv/data`), `~/.tvbox-lan` or `TVBOX_DATA` for standalone/desktop (`server/standalone.py` `_data_root`), `filesDir/tvbox-data` on Android (`tvbox_boot.py`).
- Key files: `data/sites.json` (full source config), `data/settings.json`, `data/proxy.json`, `data/publish.json`, `data/subscription_policy.json`, `data/disabled.json`, `data/player_client.json`, `data/creds.json`, `data/github.json`, `data/webdav.json`, `data/staging.json`, `data/audit.log`, plus `data/backups/`, `data/deleted/`, `data/inbox/`, `data/cache/`, `data/tmp/`, `data/versions/`.
- Client-facing published output lives under `www/` (`tvbox.json`, `ok.json`, `ok-safe.json`, `tgyy.json`, `catvod.json`, `py/`, `js/`, `live/`, `qr/`); in Docker a second bind `./www:/srv/www`. `www/py/` and generated dirs are gitignored and created by `admin/admin.py` `ensure_dirs()`.
- No connection env var; connection is filesystem-path based (`ROOT`). Client: plain `json` + `os.replace` atomic writes (`atomic_write`) in `admin/admin.py` / `player/player.py`.

**File Storage:**
- Local filesystem only. Optional remote WebDAV target implemented with stdlib (`admin/portable_backup.py`: minimal WebDAV client; config in `data/webdav.json`, chmod 0600; pairing flow `/backup-webdav-pair` with 900 s tokens; uploads/downloads portable ZIPs).
- Portable ZIP backups in `data/backups/` via `admin/portable_backup.py` (`GROUP_SPECS`: sites/scripts/settings/states/history/secrets); secrets (`data/creds.json`, `data/github.json`, `data/webdav.json`) are excluded unless the `secrets` group is explicitly included. Pre-update backups retain the latest 3 (`create_update_backup`, `admin/admin.py`).

**Caching:**
- No external cache service (no Redis/Memcached). In-memory TTL caches: `CALL_CACHE` in `player/player.py`, `_UPDATE_CACHE` and LAN-host cache in `admin/admin.py`; on-disk scratch under `data/cache/` and `data/tmp/` (`player/player.py`). JS worker keeps recent job history in memory (reported by `/health`).

## Authentication & Identity

**Auth Provider:**
- Custom / none (LAN-first), no third-party identity provider:
  - **Admin console**: optional HTTP Basic via `ADMIN_PASSWORD` (`authed`, `admin/admin.py`); username is ignored and only the password is compared. Empty password = open on LAN. Public subscription endpoints (`tvbox.json`, `ok.json`, `ok-safe.json`, `tgyy.json`, `catvod.json`, `/arcane.json`) bypass Basic by design (`admin/admin.py`); `/api/*` and other routes require it. Pairing/import forms (`/backup-webdav-pair`, `/import-pair`, `/import-upload`) are reachable without Basic and protected by one-time tokens with 900 s TTL (`admin/admin.py`).
  - **JS executor**: shared token `JSDEV_TOKEN` sent as `X-JSDev-Token`, verified with `timingSafeEqual` (`tools/jsdev/worker.mjs:680`); auto-generated per start when empty; `JSDEV_HOST` restricts bind address.
  - **Upstream site credentials**: per-source, stored in `data/creds.json` via `/api/creds`; Bilibili QR sessions cached only in memory (`BILI_SESS`).
  - **Device connections**: SSH/ADB passwords or key paths in `ROOT/.private/device-connections.json`; API never returns secrets.
  - **WebDAV**: URL / username / password in `data/webdav.json` (0600).
  - **GitHub sync**: personal access token in `data/github.json` (0600).
  - **Release signing**: Android keystore via GitHub Secrets (names under Environment Configuration).
  - **Inbound TLS**: none in-app (plain HTTP); README/部署说明 recommend a reverse proxy with HTTPS when not LAN-only.

## Monitoring & Observability

**Error Tracking:**
- None (no Sentry, OpenTelemetry, or APM integration).

**Logs:**
- Python services log to stdout/stderr (`print(..., flush=True)`); Docker aggregates via `docker logs`; `server/entrypoint.sh` supervises nginx/admin/player/jsdev and exits if any dies.
- Admin audit trail: `data/audit.log` (append via `audit()`); workbench log viewer `admin/assets/pages/logs.js`.
- Health/runtime endpoints: admin `GET /api/health` (Docker healthcheck), player `GET /health`, jsdev `GET /health` (jobs, rss/heap, uptime); `/api/runtime` reports `capabilities.jsEngine`; probe status via player `/api/probe/status` and admin `/api/tasks`; persisted state in `data/health.json`, `data/deepscan.json`, `data/engine_probe.json`, `data/js_test.json`.
- Android: Node status published to `data/node_executor.json` (`NodeBridge.kt`); native logs written to logcat tag `NODEJS-MOBILE` (`native-lib.cpp`).

## CI/CD & Deployment

**Hosting:**
- Self-hosted on the user's LAN (NAS/fnOS Docker host, Android device, or desktop). Prebuilt artifacts distributed via GitHub Releases; container image on GHCR (`ghcr.io/liwei9745/tvbox-lan`).

**CI Pipeline:**
- GitHub Actions (`.github/workflows/`):
  - `tests.yml` — push/PR: Python `unittest` on 3.11, Playwright browser smoke (ubuntu-24.04, Chromium), `node --check` for all jsdev `.mjs` files.
  - `server.yml` — push `main` or tag `server-v*`: Buildx multi-arch image → GHCR (`latest` on default branch); `server-v*` tags also publish.
  - `release-all.yml` — tag `v*` or manual: integrated desktop (Win/macOS/Linux), signed Android APKs (refuses debug fallback without keystore secrets), standalone server zips; `publish` job normalizes names and creates one unified GitHub Release.
  - `android.yml` — tag `android-v*` / manual (`jsdev_on_demand`, `node_runtime=full|lite`): Gradle build + `tools/verify_android_apks.py` verification + `SHA256SUMS`; release on `android-v*`.
  - `desktop.yml` — tag `desktop-v*`: 6-platform electron-builder matrix; release.
  - `server-standalone.yml` — tag `server-standalone-v*`: PyInstaller zips; release.
  - `integrated-desktop.yml` — legacy `app-v*` tag for integrated desktop.
- Release naming/platform matrix documented in `README.md` and `docs/GitHub-Actions-多平台客户端构建方案.md`.

## Environment Configuration

**Required env vars:**
- None strictly required for the default LAN setup (admin runs with empty password and derives LAN URLs from the request `Host`).
- Compose-interpolated (optional `.env`): `ADMIN_PASSWORD`, `PUBLIC_HOST`, `PUBLIC_BASE`, `PUBLIC_PLAYER`, `JSDEV_TOKEN`, `JSDEV_BIND_IP` (default `127.0.0.1`). Fixed in compose env: `TZ=Asia/Shanghai`, `LAN_PORT=18080`, `PLAYER_PORT=18091`, `ADMIN_PORT=18090`, `JSDEV_HOST=0.0.0.0` (all-in-one).
- Admin runtime: `ROOT` (default `/srv`), `PORT` (8000), `HOST` (0.0.0.0), `ADMIN_PORT`, `LAN_PORT`, `PLAYER_PORT`, `PLAYER_INTERNAL`, `PLAYER_BASE`, `PUBLIC_BASE`, `PUBLIC_PLAYER`, `PUBLIC_HOST`, `PUBLIC_ADMIN`, `APP_VERSION`, `JS_DEV` (`http://172.17.0.1:18097` default), `JSDEV_TOKEN`, `MEDIA_PROBE` (`http://172.17.0.1:18098`), `ADB_AGENT` (`http://172.17.0.1:18099`), `ENGINE_BASE` (`http://172.17.0.1:18101`), `ENGINE_AUTO_HOURS` (6), `PARSE_BRIDGE` (`http://172.17.0.1:18092`), `UPSTREAM`, `LOGIN_INTERNAL`, `GLOBALPING_BASE`, `TVBOX_UPDATE_CHECK` (0/1), `TVBOX_UPDATE_CHECK_DELAY`, `TVBOX_UPDATE_CHECK_INTERVAL` (6 h default; `admin/admin.py`), `TVBOX_ANDROID_ABI`, `TVBOX_ANDROID_TV`, `TVBOX_DESKTOP`, `TVBOX_INPROC`.
- Standalone: `TVBOX_DATA`, `TVBOX_ADMIN_PORT`, `TVBOX_PLAYER_PORT`, `TVBOX_RES_DIR` (plus CLI `--data`, `--port`, `--player-port`, `--no-browser`; env defaults `TVBOX_ADMIN_PORT=18090`, `TVBOX_PLAYER_PORT=18091`).
- Player: `ROOT`, `PORT`, `HOST`, `PUBLIC_BASE`, `MAX_WORKERS` (6).
- JS worker: `PORT` (18097), `JSDEV_HOST` (127.0.0.1), `JSDEV_TOKEN`, `ALLOW_PRIVATE`, `JSDEV_MAX_CONCURRENT`, `JSDEV_WORKER_MAX_OLD_MB` (256), `TVBOX_JSDEV_EMBEDDED`, `TVBOX_JSDEV_PORT`, `TVBOX_JSDEV_HOME`.
- Android build: `TVBOX_JSDEV_ON_DEMAND` (0/1), `TVBOX_SOURCE_COMMIT` (40-char SHA), `NODE_RUNTIME` (`full`|`lite`), `ANDROID_STORE_FILE`, `ANDROID_STORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`; desktop build: `ELECTRON_MIRROR`, `CSC_IDENTITY_AUTO_DISCOVERY`.
- Persistent runtime settings (not env): `data/settings.json`, `data/proxy.json`, `data/publish.json`, `data/subscription_policy.json`, `data/webdav.json`, `data/creds.json`, `data/github.json`, `data/player_client.json`.

**Secrets location:**
- Repository: no `.env` committed and no credential files present; `.gitignore` excludes `.private/`, `*.jks`, `*.p12`, `tools/jsdev/node(.exe)`, and runtime `data/*`.
- GitHub Actions Secrets: `ANDROID_KEYSTORE_BASE64`, `ANDROID_STORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD` (used in `android.yml` / `release-all.yml`); `GITHUB_TOKEN` (auto) for GHCR login and Release creation.
- Runtime host: `data/creds.json` (upstream credentials), `data/github.json` (GitHub PAT, 0600), `data/webdav.json` (WebDAV credentials, 0600), `data/proxy.json` (may embed proxy credentials), `ROOT/.private/device-connections.json` (SSH/ADB secrets; gitignored `.private/`), `ADMIN_PASSWORD` / `JSDEV_TOKEN` via `.env` or environment.
- Portable backups exclude `data/creds.json`, `data/github.json`, `data/webdav.json` unless the optional `secrets` group is selected (`admin/portable_backup.py:60`, `:140-143`).
- Note: `admin/source_catalog.py` embeds third-party shared credentials in a few preset URLs; treat that file as sensitive when publishing/redistributing. (Values intentionally omitted from this document.)
- Android release keystore path: `apps/tvbox-lan-android/app/release-key.jks` (gitignored; `*.jks` / `*.p12` ignored).

## Webhooks & Callbacks

**Incoming:**
- No third-party webhook receivers. Inbound HTTP surface consumed on the LAN:
  - nginx :18080 (all-in-one container :80) — `GET /tvbox.json`, `/ok.json`, `/ok-safe.json`, `/tgyy.json`, `/catvod.json` (proxied to admin; `?view=green|full` filtering + subscription policy gate), `/py/*` static source files, `/app`, `/api/*`, `/arcane.json`, `/catpaw/*` proxied to admin (`server/nginx.conf`); legacy `nginx.conf` proxies only the subscription JSONs.
  - admin :18090 (container :8000) — SPA `/app`, all `/api/*` (sources, import/export, publish, probe, tasks, settings, update, device links, js/conflux, cfg pack/check, backup/WebDAV, subscription-policy, creds, qrlogin, source-catalog, multinode, github sync, …), tokenized pairing/import forms `/backup-webdav-pair`, `/import-pair`, `/import-upload`, and `/catpaw/*`.
  - player :18091 (container :8001) — `GET /health`, `/api/sources`, `/api/probe/status`, `/api/probe/result`, `/api/diag`; `POST /api/probe/start|run`, `/api/home`, `/api/category`, `/api/search`, `/api/detail`, `/api/play`; Apple CMS v10 bridge `GET /cms?key=...&ac=list|detail&t=...&pg=...&wd=...` and `/api.php/provide/vod`; live `/live.m3u`, `/live.txt`; media helpers `/p`, `/proxy`, `/r`, `/parse` (`player/player.py:805-940`).
  - JS worker :18097 — `GET /health`, `POST /test`, `/scan`, `/conflux`, `/cancel` (`tools/jsdev/worker.mjs:668-716`).
  - Host sidecars: :18092 parse bridge, :18098 media probe, :18099 ADB agent, :18101 engine agent; FongMi local API :9978–9998 discovered on loopback.
  - Android — `BOOT_COMPLETED` receiver (`BootReceiver.kt`), `FileProvider` `${applicationId}.updates`, and local admin update download `http://127.0.0.1:18090/api/update/download` (`ApkDownload.kt:35`).
- Desktop discovery: sends UDP broadcast `{"t":"tvbox-lan-discover","v":1}` to `255.255.255.255:37020` and falls back to scanning `http://<subnet>.1-254:18090` (`apps/tvbox-lan-desktop/main.js:267-311`, `:290-311`). No UDP responder exists in the Python server; the subnet HTTP probe is the working path.

**Outgoing:**
- Source import/refresh, liveness probes, deep scans, JS/CatPaw precheck, and playback go to arbitrary upstream sites (optionally via the configured server proxy). Update checks/downloads go to GitHub and its mirrors. Bilibili QR login, Telegram `sendMessage`, Globalping multi-node probes, WebDAV `PUT`/`GET`/`PROPFIND` for backups, preset/Conflux/LibreTV feed downloads. Android APK downloads come from local admin, which itself pulls from GitHub/mirrors. ADB/ffprobe/KO engine sidecars are called per detection feature.
- No outgoing webhooks or event subscriptions are defined.

---

*Integration audit: 2026-12-29*
