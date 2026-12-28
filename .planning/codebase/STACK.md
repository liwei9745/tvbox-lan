# Technology Stack

**Analysis Date:** 2026-12-29

## Languages

**Primary:**
- Python 3.11–3.12 — all server-side logic. `admin/admin.py` (stdlib-only monolith, ~11.7k lines at analysis time) plus helper modules in `admin/` (`admin/shells.py`, `admin/portable_backup.py`, `admin/source_catalog.py`, `admin/source_network.py`, `admin/source_agent.py`, `admin/service_policy.py`, `admin/service_state.py`, `admin/service_sync.py`, `admin/device_links.py`, `admin/player_clients.py`, `admin/validation_evidence.py`, `admin/subscription_policy.py`, `admin/health_score.py`, `admin/runtime_checks.py`), playback service `player/player.py` (1,417 lines), per-source subprocess runner `player/runner.py`, TVBox `base.spider` compatibility layer `player/base/spider.py`, standalone entry `server/standalone.py`, and host sidecars `tools/*.py`.
- JavaScript (ES modules + CommonJS) — admin SPA (`admin/assets/**/*.js`, no build step), Node JS executor `tools/jsdev/worker.mjs` (772 lines) + `tools/jsdev/lib/*.mjs`, Electron desktop shell (`apps/tvbox-lan-desktop/main.js`, `preload.js`, `boot-startup.js`, `offline-demo.cjs`), `tools/qrlogin.mjs`, and Android's embedded Node worker.

**Secondary:**
- Kotlin 1.9.24 — Android app in `apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/` (`MainActivity.kt`, `ServerService.kt`, `NodeBridge.kt`, `UpdateBridge.kt`, `ApkDownload.kt`, `BootReceiver.kt`, `ServicePanel.kt`).
- C++ — `apps/tvbox-lan-android/app/src/main/cpp/native-lib.cpp` (JNI bridge that starts nodejs-mobile `libnode.so` and redirects stdout/stderr to logcat; built by `apps/tvbox-lan-android/app/src/main/cpp/CMakeLists.txt`).
- HTML/CSS — `admin/app.html` + `admin/assets/*.css`; `apps/tvbox-lan-desktop/renderer/index.html`.
- POSIX shell / batch — `server/entrypoint.sh`, `deploy.sh`, `split-probe.sh`, `tools/pull-watch.sh`, `server/start-linux.sh`, `server/start-macos.command`, `server/start-windows.bat`.
- Groovy (Gradle DSL) — `apps/tvbox-lan-android/build.gradle`, `apps/tvbox-lan-android/app/build.gradle`, `apps/tvbox-lan-android/settings.gradle`.
- JSON (config/data only, not code) — all persistent state; see `INTEGRATIONS.md`.

## Runtime

**Environment:**
- Python 3.12 in production containers (`server/Dockerfile`, `FROM python:3.12-slim`) and PyInstaller builds (`.github/workflows/release-all.yml`, `.github/workflows/server-standalone.yml`); Python 3.11 in CI unit tests (`.github/workflows/tests.yml`) and in Android via Chaquopy (`apps/tvbox-lan-android/app/build.gradle` `python.version "3.11"`). Keep code compatible with Python 3.11+.
- Node.js 22 in the all-in-one image (multi-stage copy from `node:22-bookworm-slim` in `server/Dockerfile`), in legacy `docker-compose.yml` (`node:22-alpine`), and in standalone-server builds (`.github/workflows/server-standalone.yml`, `release-all.yml` `standalone` job). Node 20 is what the `desktop` job in `release-all.yml` bundles for the integrated desktop server (`tools/jsdev/node(.exe)`). Node 24 is used in CI tests and `node --check`. nodejs-mobile 24.24.0 (`libnode.so` for arm64-v8a / armeabi-v7a / x86_64) is embedded in Android.
- Electron 33 (`^33.0.0`) for the desktop shell; Android minSdk 24 / targetSdk 35 / compileSdk 35; Java 17 toolchain.
- Docker Engine + Compose v2 (or legacy `docker-compose`) for server deployment; `deploy.sh` accepts either.
- No browser runtime requirement on the server; the workbench is served at `/app` and works in any modern browser (HLS via vendored hls.js).

**Package Manager:**
- pip — single Python dependency manifest `player/requirements.txt`, installed in `server/Dockerfile`, `player/Dockerfile`, and CI. No `pyproject.toml`, `setup.py`, or lockfile; versions are lower-bound pins (`requests>=2.31`, etc.).
- npm — only `apps/tvbox-lan-desktop/package.json` (devDependencies only). No `package-lock.json` committed; CI runs `npm install --no-audit --no-fund`. `tools/jsdev/package.json` has scripts only and zero dependencies (Node built-ins only).
- Gradle 8.7 — invoked in CI via `gradle/actions/setup-gradle@v3` (`.github/workflows/android.yml`, `release-all.yml`); no `gradlew` wrapper committed in `apps/tvbox-lan-android/`.
- Lockfile: missing (no npm lock, no pip lock, no Gradle dependency lock).

## Frameworks

**Core:**
- Python stdlib `http.server.ThreadingHTTPServer` — both HTTP services: admin (`admin/admin.py` `Handler`, default `PORT=8000`, host-mapped 18090) and player (`player/player.py`, default `PORT=8000`, host-mapped 18091). No Flask/FastAPI/Django; `admin/admin.py` is explicitly stdlib-only (see module docstring).
- Vanilla JavaScript ES modules — SPA in `admin/app.html` importing `/assets/core.js` and page modules under `admin/assets/pages/` (`dashboard.js`, `stage.js`, `import.js`, `settings.js`, `update.js`, `library.js`, `sites.js`, `subscribe.js`, …). No React/Vue/bundler; hls.js and qrcodejs are vendored (`admin/hls.min.js`, `admin/qrcode.js`).
- Electron 33 with `contextBridge` IPC (`apps/tvbox-lan-desktop/preload.js`, `main.js`); `electron-builder` packaging.
- nginx — static hosting + reverse proxy in both layouts: `server/nginx.conf` (all-in-one; proxies `tvbox.json`/`ok.json`/`ok-safe.json`/`tgyy.json`/`catvod.json`, `/app`, `/assets/`, `/api/`, `/arcane.json`, `/catpaw/` to admin on 127.0.0.1:8000) and `nginx.conf` (legacy multi-container; proxies subscriptions to `tvbox-admin:8000`).
- Node `node:http` worker — hand-written JS/CatPaw executor in `tools/jsdev/worker.mjs`, running user JS in child processes (or `worker_threads` when embedded in Android).
- Android — Kotlin + AndroidX (`androidx.core:core-ktx:1.13.1`, `androidx.appcompat:appcompat:1.7.0`), Chaquopy 16.1.0 embedding Python, nodejs-mobile via JNI.

**Testing:**
- `unittest` (stdlib) — `tests/test*.py` suite (39 files at analysis time, e.g. `tests/test_service_api.py`, `tests/test_player_clients.py`, `tests/test_lifecycle_policy.py`), run as `python -B -m unittest discover -s tests -p "test*.py" -v` in `.github/workflows/tests.yml`. No pytest/Jest/Vitest.
- Playwright 1.55.0 (Python) + Chromium — browser smoke flows: `tests/test_preset_import_ui.py` (requires `TVBOX_REQUIRE_BROWSER_TESTS=1`) and `tests/stage_mobile_smoke.py --bundled-chromium`; installed ad hoc in the `browser-smoke` job (ubuntu-24.04).
- `node --check` — syntax validation of every `tools/jsdev/**/*.mjs` in the `js-syntax` job of `tests.yml`.
- Device/ADB smoke scripts (`tests/android_jsdev_*.py`, `tests/test_true_device_batch.py`, `tests/update_smoke.py`) — present but not part of CI discovery; require real hardware/ADB.

**Build/Dev:**
- Docker Buildx — `.github/workflows/server.yml` builds `server/Dockerfile` for `linux/amd64,linux/arm64` and pushes `ghcr.io/liwei9745/tvbox-lan`.
- PyInstaller — `server/pyinstaller.spec` builds onedir `tvbox-lan-server` (bundles admin/player/tools assets + hidden imports for requests/bs4/lxml/Crypto/cryptography/PIL/cssselect/pyquery/paramiko); used for standalone zips and copied into the desktop app via `extraResources` (`server-dist` → `server`, `apps/tvbox-lan-desktop/package.json`).
- electron-builder ^25.1.8 — NSIS (Windows), DMG (macOS), AppImage + deb (Linux); config in `apps/tvbox-lan-desktop/package.json`; installer hook `apps/tvbox-lan-desktop/installer.nsh`.
- Android build — AGP 8.6.0, Kotlin 1.9.24, Gradle 8.7, NDK 27.2.12479018, CMake 3.22.1, build-tools 35.0.0, JDK 17; flavors `tv` / `mobile`; ABI splits `armeabi-v7a`, `arm64-v8a`, `x86_64` + universal (`apps/tvbox-lan-android/app/build.gradle`). CI stages `admin/`, `player/`, `tools/catpaw`, `tools/jsdev` into `app/src/main/assets/tvbox/` and downloads nodejs-mobile (`.github/workflows/release-all.yml`, `android.yml`).
- GitHub Actions release pipelines — `release-all.yml` on `v*` (unified Release: desktop, Android, standalone), `android.yml` (`android-v*`), `desktop.yml` (`desktop-v*`), `server-standalone.yml` (`server-standalone-v*`), `server.yml` (`main` / `server-v*`), legacy `integrated-desktop.yml` (`app-v*`), `tests.yml`.
- Linting/formatting: not detected (no ESLint, Prettier, Ruff, or Black config); no Makefile or root `package.json`.

## Key Dependencies

**Critical:**
- `requests` ≥2.31 + `urllib3` ≥2.0 (`player/requirements.txt`) — outbound HTTP for `player/player.py`, `player/base/spider.py` (imported py sources expect `requests`), and the `/p` media proxy.
- `beautifulsoup4` ≥4.12, `lxml` ≥5.0, `cssselect` ≥1.2, `pyquery` ≥2.0 — HTML parsing surface available to imported py spiders.
- `pycryptodome` ≥3.19 and `cryptography` ≥42.0 — crypto used by spiders; `cryptography` is installed in server/standalone builds but is NOT in the Android Chaquopy pip list.
- `pillow` ≥10.0 — image handling for spiders; installed in server builds and Android Chaquopy.
- `paramiko` ≥3.4 — used only by `admin/device_links.py` for SSH connection diagnostics; optional (graceful error if missing).
- Admin has zero third-party imports — `admin/admin.py` relies on the Python stdlib plus sibling modules in `admin/`. Adding a third-party import there requires updating `server/Dockerfile`, `server/pyinstaller.spec` hidden imports, and the Android Chaquopy pip list.

**Infrastructure:**
- nginx (`nginx:alpine` in legacy compose; Debian nginx installed in `server/Dockerfile`).
- Node.js runtime for `tools/jsdev` — copied into the image from `node:22-bookworm-slim`; bundled as `tools/jsdev/node(.exe)` in standalone/desktop builds; falls back to system `node` when running from source (`server/standalone.py` `_jsdev_node`).
- Electron + electron-builder (desktop only).
- Chaquopy 16.1.0 + nodejs-mobile 24.24.0 (Android only).
- Host tools reached through sidecars (not in requirements): `ffprobe` (`tools/media-probe.py`), `adb` (`tools/adb-agent.py`, `admin/device_links.py`), KO影视 engine at `127.0.0.1:9978` (`tools/engine-agent.py`), optional parse bridge (18092). See `INTEGRATIONS.md`.

## Configuration

**Environment:**
- No `.env` is committed to the repo; Compose interpolates an optional `.env` for `ADMIN_PASSWORD`, `PUBLIC_HOST`, `PUBLIC_BASE`, `PUBLIC_PLAYER`, `JSDEV_TOKEN`, `JSDEV_BIND_IP`.
- Admin runtime env (`admin/admin.py`): `ROOT`, `TVBOX_RES_DIR`, `HOST` (default 0.0.0.0), `PORT` (8000), `ADMIN_PORT`, `LAN_PORT`, `PLAYER_PORT`, `PLAYER_INTERNAL`, `PLAYER_BASE`, `PUBLIC_HOST`, `PUBLIC_BASE`, `PUBLIC_PLAYER`, `PUBLIC_ADMIN`, `ADMIN_PASSWORD` (empty = no auth), `APP_VERSION`, `JS_DEV`, `JSDEV_TOKEN`, `MEDIA_PROBE`, `ADB_AGENT`, `ENGINE_BASE`, `ENGINE_AUTO_HOURS`, `PARSE_BRIDGE`, `UPSTREAM`, `LOGIN_INTERNAL`, `GLOBALPING_BASE`, `TVBOX_UPDATE_CHECK`, `TVBOX_UPDATE_CHECK_DELAY`, `TVBOX_UPDATE_CHECK_INTERVAL`, platform flags `TVBOX_ANDROID_ABI`, `TVBOX_ANDROID_TV`, `TVBOX_DESKTOP`, `TVBOX_INPROC`, `LAN_IP`.
- Player env (`player/player.py`): `ROOT`, `PORT`, `HOST`, `PUBLIC_BASE`, `MAX_WORKERS` (default 6). Source subprocesses inherit `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY`/`NO_PROXY` derived from `data/proxy.json` (`player/player.py:178-183`).
- JS worker env (`tools/jsdev/worker.mjs`): `PORT` (18097), `JSDEV_HOST` (127.0.0.1), `JSDEV_TOKEN`, `ALLOW_PRIVATE`, `JSDEV_MAX_CONCURRENT`, `JSDEV_WORKER_MAX_OLD_MB` (256), `TVBOX_JSDEV_EMBEDDED`, `TVBOX_JSDEV_PORT`, `TVBOX_JSDEV_HOME`.
- Standalone env (`server/standalone.py`): `TVBOX_DATA` (data dir; fallbacks `~/.tvbox-lan`, `./tvbox-lan-data`), `TVBOX_ADMIN_PORT` (18090), `TVBOX_PLAYER_PORT` (18091), `TVBOX_RES_DIR`; CLI flags `--port`, `--player-port`, `--data`, `--no-browser`. Startup sets `JS_DEV`, `ADB_AGENT`, `MEDIA_PROBE`, `PLAYER_INTERNAL`, `PLAYER_BASE` and generates `JSDEV_TOKEN` when unset.
- Persistent configuration is NOT env-driven: it lives in JSON under `data/` (`settings.json`, `proxy.json`, `sites.json`, `publish.json`, `subscription_policy.json`, `disabled.json`, `webdav.json`, `creds.json`, …) edited through the workbench. See `INTEGRATIONS.md`.
- Build-time env: Android signing (`ANDROID_STORE_FILE`, `ANDROID_STORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`), `TVBOX_JSDEV_ON_DEMAND`, `TVBOX_SOURCE_COMMIT`, `NODE_RUNTIME` (`full`/`lite`); desktop CI `ELECTRON_MIRROR`, `CSC_IDENTITY_AUTO_DISCOVERY`.

**Build:**
- Containers: `docker-compose.allinone.yml` (recommended single container; mounts `./data:/srv/data`, `./www:/srv/www`), `docker-compose.yml` (legacy 4-service: nginx, admin, player, jsdev), `server/Dockerfile`, `player/Dockerfile`, `server/entrypoint.sh`, `server/nginx.conf`, `nginx.conf`.
- Standalone/desktop: `server/pyinstaller.spec`, `server/standalone.py`, `server/start-windows.bat`, `server/start-linux.sh`, `server/start-macos.command`; desktop `apps/tvbox-lan-desktop/package.json` + `installer.nsh`.
- Android: `apps/tvbox-lan-android/app/build.gradle` (root `apps/tvbox-lan-android/build.gradle`, `settings.gradle`, `gradle.properties`), `app/src/main/cpp/CMakeLists.txt`, flavor manifests `app/src/tv/AndroidManifest.xml` / `app/src/mobile/AndroidManifest.xml`.
- JS: no build config; `tools/jsdev/package.json` scripts (`demo`, `webhome`, `serve`); admin assets served directly by `admin/admin.py`.
- Python requirements: `player/requirements.txt` (the only dependency manifest in the repo).
- Release version is duplicated: `0.3.53` in `apps/tvbox-lan-android/app/build.gradle` (`versionName`, `versionCode 57`), `apps/tvbox-lan-desktop/package.json`, and `RELEASE_VERSION` in `admin/admin.py`; `APP_VERSION` env default is `2026.12.07` (`admin/admin.py`).

## Platform Requirements

**Development:**
- Python 3.11+ with pip (3.12 used in production images).
- Node.js 20+ for `tools/jsdev` and Electron; Node 22+ recommended for source standalone (`server/standalone.py` falls back to system `node`).
- Docker + Compose for container parity; `deploy.sh` is POSIX sh (fnOS/Debian).
- Android builds: Linux host (CI `ubuntu-latest`), JDK 17, Android SDK build-tools 35.0.0, NDK 27.2.12479018, CMake 3.22.1, Python 3.11 host interpreter for Chaquopy, and a release keystore (`*.jks`) supplied via GitHub Secrets for signed builds (`apps/tvbox-lan-android/app/build.gradle` `signingConfigs.release`).
- Desktop builds: npm + electron-builder; macOS artifacts are unsigned (`CSC_IDENTITY_AUTO_DISCOVERY=false`); Windows/macOS artifacts built on their native runners.
- Optional for full detection features: `ffprobe`, `adb`, a reachable KO影视 engine (`127.0.0.1:9978`), and a parse bridge (port 18092) — see `INTEGRATIONS.md`.

**Production:**
- Primary: single Docker container `ghcr.io/liwei9745/tvbox-lan:latest` via `docker-compose.allinone.yml` (Linux amd64/arm64). Host ports: `18080→80` (nginx workbench/subscriptions), `18090→8000` (admin), `18091→8001` (player), `127.0.0.1:18097→18097` (Node JS executor, loopback by default).
- Legacy: `docker compose up -d` with `docker-compose.yml` (4 containers; admin/player run as `user "1000:1001"`; `node:22-alpine` worker).
- No-install: standalone zips `tvbox-lan-server-{windows-x64,macos-arm64,linux-x64}.zip`; integrated desktop installers `TVBox-LAN-<ver>-{win-x64.exe,mac-arm64.dmg,linux-x86_64.AppImage,linux-amd64.deb}`; Android APKs split by edition (`mobile`/`tv`) and ABI (`arm64-v8a`, `armeabi-v7a`, `x86_64`, `universal`).
- Target environment: LAN-only (home NAS/fnOS, Android TV/phone, desktop). Plain HTTP by default; `README.md` and `部署说明.md` recommend reverse proxy + HTTPS + `ADMIN_PASSWORD` before any exposure. Docker healthchecks poll admin `/api/health`, player `/health`, and jsdev `/health`.

---

*Stack analysis: 2026-12-29*
