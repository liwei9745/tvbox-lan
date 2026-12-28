# Coding Conventions

**Analysis Date:** 2026-12-29

## Naming Patterns

**Files:**
- Server Python modules use `snake_case.py`. The admin service is the stdlib-only monolith `admin/admin.py`; extracted domains are sibling modules (`admin/service_policy.py`, `admin/service_state.py`, `admin/service_sync.py`, `admin/source_network.py`, `admin/source_agent.py`, `admin/source_catalog.py`, `admin/device_links.py`, `admin/player_clients.py`, `admin/validation_evidence.py`, `admin/subscription_policy.py`, `admin/portable_backup.py`, `admin/shells.py`, `admin/runtime_checks.py`). Playback service: `player/player.py`, `player/runner.py`, `player/base/spider.py`.
- Adding a domain: create `admin/<domain>.py` with module-level functions/constants, import it from `admin/admin.py` after the existing `sys.path.insert(...)` block, and add tests under `tests/`. Do not introduce packages or relative imports.
- Frontend: cross-cutting helpers are lowercase/kebab in `admin/assets/` (`core.js`, `ui.js`, `tv-nav.js`, `global-search.js`, `player-clients.js`, `phone-perm.js`); one page module per route lives in `admin/assets/pages/<route>.js` (`settings.js`, `import.js`, `stage.js`, `update.js`, `library.js`, `sites.js`). CSS is split by role: `tokens.css` (design tokens), `base.css`, `layout.css`, `components.css`, `pages.css` (plus one-off `update.css`).
- Tests: `tests/test_<topic>.py` for discovered unittest modules; `tests/<topic>_smoke.py` and `tests/<topic>_bench.py` for manual browser/device smokes and benchmarks (the prefix keeps them out of `unittest discover -p "test*.py"`).
- Node: `tools/jsdev/*.mjs` ESM (`worker.mjs`, `run-spider.mjs`, `conflux-run.mjs`), libraries in `tools/jsdev/lib/*.mjs`; CommonJS files use `.cjs` (`apps/tvbox-lan-desktop/offline-demo.cjs`). Electron shell files are `main.js`, `preload.js`, `boot-startup.js`.
- Android: PascalCase Kotlin files matching the class under `apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/` (`MainActivity.kt`, `ServerService.kt`, `NodeBridge.kt`, `UpdateBridge.kt`, `ApkDownload.kt`, `BootReceiver.kt`, `ServicePanel.kt`); package `com.liwei9745.tvboxlan`.
- Persistent files are `snake_case` under `data/` (`sites.json`, `publish.json`, `settings.json`, `service.json`, `service_state.json`, `subscription_policy.json`, `validation_evidence.json`, `player_client.json`), logs are `audit.log` and `records.jsonl`, and backups are `tvbox-<YYYYMMDD-HHMMSS>-<tag>.json` (`admin/admin.py` `backup_cfg`).

**Functions:**
- Python uses `snake_case`. Module-private helpers start with `_` (`_read_json`, `_write_bytes`, `_media_check`, `_import_bundled_preset_site`, `_crawl_add_cms`); shared helpers have no underscore.
- HTTP API handlers are `Handler.api_<name>(self, body)` methods in `admin/admin.py` (`api_import`, `api_import_preset`, `api_service_status`, `api_service_preferences`, `api_sync_check`, `api_sync_apply`, `api_source_network`, `api_device_connections`, ...) dispatched from the `if path == "/api/..."` chains in `Handler.do_GET` / `Handler.do_POST`. A few endpoints are module functions taking `(handler, body)` (e.g. `api_subscription_policy(self, body)`, `api_stage(self, body)`).
- Background work: starters are `start_<job>` (`start_cms_scan`, `start_deepscan`, `start_quick_check`, `start_tvverify`); loops are `<name>_loop(stop_event)` (`monitor_loop`, `engine_loop`, `crawl_loop`, `jscheck_loop`, `update_notice_loop`).
- JS functions are `camelCase` (`load`, `applySetTab`, `refreshServiceStatus`, `jsEngineStatus`); page entrypoints are `export default async function <name>Page(root)` (a few drop the suffix: `dashboard`, `help`); shared component factories live in `ui.js` (`card`, `tag`, `empty`, `drawer`, `chips`, `kpi`).
- Node worker functions are `camelCase` (`boundedInt`, `applyProxy`, `loadSpider`). Kotlin functions and private members are `camelCase`, classes `PascalCase`, constants in `companion object` (`FILE_CHOOSER_REQUEST` in `MainActivity.kt`).

**Variables:**
- Python module constants are `UPPER_SNAKE_CASE`, declared at the top of `admin/admin.py`: path constants (`ROOT`, `CFG`, `PUB`, `PUBLISH_FILE`, `DATA`, `WWW`, `AUDIT`, `BACKUPS`, `VERSIONS`, `CURRENT_V`), limits (`MAX_BODY`, `BACKUP_KEEP`, `RECORD_MAX`), locks (`LOCK`, `ENGSCAN_LOCK`, `TVVERIFY_LOCK`). Add new data-file path constants in the same block, derived from `ROOT`/`DATA`.
- Locals are short `snake_case`: `cfg`, `site`, `d`, `e`, `fh`, `qs`, `raw`, `body`, `res`, `out`, `p`. Persisted config keys are `snake_case` (`max_retries`, `auto_recover`, `start_at_boot`, `import_from`, `import_url`, `imported_at`, `import_sources`); UI/JS-facing payload keys are camelCase (`hasUpdate`, `checkedAt`, `assetSha256`, `sourceType`, `importDate`, `urlHash`, `androidEdition`, `androidAbi`). Match the casing of the payload you extend instead of normalizing it.
- Test methods are descriptive sentences: `test_sync_preview_marks_conflict_without_writing`, `test_credentials_stored_private_but_never_returned`; test classes are `<Topic>Tests(unittest.TestCase)`.
- JS variables/functions are `camelCase`, module constants `UPPER_SNAKE` (`ASSETS`, `ORIGIN`, `UPDATE`, `MODES`, `SET_TABS`). DOM ids are camelCase (`#svHealthText`, `#updGo`, `#quickBar`); data attributes are kebab-case (`data-sv-docker`, `data-set`, `data-copy`).

**Types:**
- Python server code is untyped: no type annotations or dataclasses; payloads and persisted state are plain `dict`/`list`/`str` structures validated explicitly (`isinstance(...)`, bool/int/range checks in `admin/service_policy.py:validate_service_settings`).
- Internal errors that must carry a code/status use a small custom exception (`_Problem(code, message, status)` in `admin/source_network.py`).
- JS is plain ESM with no TypeScript/JSDoc typing; the only statically typed layer is Kotlin. No `tsconfig.json`, no `.d.ts`.

## Code Style

**Formatting:**
- No formatter, linter, `.editorconfig`, `.gitattributes`, or pre-commit config is committed. Match the file you edit by hand; do not reformat unrelated code.
- Python: 4-space indentation. Executable entry scripts start with `#!/usr/bin/env python3` and `# -*- coding: utf-8 -*-` (`admin/admin.py`, `player/player.py`, `server/standalone.py`); helper modules and tests add the coding line when they contain Chinese or were derived from one that does.
- `admin/admin.py` is an 11k+ line monolith written compactly: section banners (`# ---------------------------------------------------------------- 基础工具`), handler subsections (`# ---- helpers`), and several statements per line where obvious. Keep additions in that compact style rather than expanding the file with line-per-statement boilerplate.
- Persisted/human-edited JSON is written as `json.dumps(obj, ensure_ascii=False, indent=2) + "\n"` and read with `encoding="utf-8-sig"` (`admin/admin.py` `atomic_write`, `save_cfg`, `_read_json`).
- JS: 2-space indentation; both quote styles appear (`core.js` uses double quotes, most pages single quotes); template literals for HTML strings; optional chaining and nullish coalescing are used (`?.`, `??`). Admin page modules mix compact one-line handlers with multi-line template strings.
- CSS: dark theme is the default; light theme overrides live under `html[data-theme="light"]`; prefer the tokens in `admin/assets/tokens.css` (`--bg`, `--surface`, `--text`, `--accent`, `--ok`/`--warn`/`--bad`, `--sp-*`, `--r-*`, `--dur-*`) over hard-coded colors.

**Linting:**
- Not configured. The only automated static check is `node --check` on every `tools/jsdev/**/*.mjs` in the `js-syntax` job of `.github/workflows/tests.yml`.
- `admin/admin.py` uses `# noqa: E402` on imports that follow `sys.path.insert(...)`; keep that marker when adding sibling module imports.
- Test commands use `python -B` to avoid `__pycache__` artifacts; `__pycache__/` and `*.pyc` are gitignored.

## Import Organization

**Order:**
1. Python stdlib first (`admin/admin.py` top: `base64`, `hashlib`, `io`, `ipaddress`, `json`, `os`, ...). Compact comma-separated stdlib imports are acceptable in helper modules (`import os, time, threading, json` in `admin/service_policy.py`).
2. Sibling modules after `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` in `admin/admin.py` (`import shells`, `import portable_backup`, `import service_policy`, ...) — bare module names, no package prefix. Modules that operate on persistent data read `ROOT` at call time via `os.environ.get("ROOT", "/srv")` (`admin/service_policy.py`, `admin/service_state.py`) so tests can re-root them.
3. Third-party imports only in `player/` (`requests` in `player/player.py`; optional `try/except` import in `player/base/spider.py`) and in `tools/*.py`. `admin/` must stay stdlib-only; adding a dependency there requires updating `server/Dockerfile`, `server/pyinstaller.spec`, and the Android Chaquopy pip list (see `STACK.md`).
- JS: `admin/app.html` imports page modules by absolute path (`/assets/pages/*.js`, some with a `?v=0.3.27` cache-buster); page modules import helpers relatively (`import { api, esc, toast, $ } from "../core.js";`). Node ESM uses `node:`-prefixed builtins (`import http from "node:http"`) and relative `./lib/*.mjs`.
- Tests either insert `admin/` onto `sys.path` and import a helper module directly (`sys.path.insert(0, str(ROOT / "admin"))` then `import validation_evidence`) or load `admin/admin.py` via `importlib.util.spec_from_file_location(...)` for an isolated copy. Sibling test helpers are imported by bare name (`from test_runtime_checks import a`), which works because `unittest discover` adds `tests/` to `sys.path`.

**Path Aliases:**
- None. Runtime paths derive from `ROOT` / `DATA` / `os.path.dirname(os.path.abspath(__file__))`; tests derive `ROOT = Path(__file__).resolve().parents[1]`. No `src/` layout, import maps, or bundler aliases.

## Error Handling

**Patterns:**
- HTTP handlers validate first and respond with `self.send_json({...}, status)`; errors are JSON with a Chinese, user-facing `error` string and usually `"ok": False`. Status codes in use: `400` bad body/fields/missing confirmation, `401` basic auth (`Handler.need_auth`), `403` policy or loopback gate (Docker control opt-in, device-link API from non-loopback, subscription policy block), `404` missing resource, `409` conflict/stale hash/wrong asset version, `429` cooldown, `502` upstream/network/Docker/agent failure, `503` downstream service not ready. Success payloads carry `"ok": True` plus data.
- Body parsing: `Handler.body_json()` enforces `MAX_BODY` and JSON decoding; `do_POST` catches errors and returns `400 {"error": "请求体解析失败: ..."}`. Oversized/malformed bodies never reach business logic.
- Fail-soft for non-critical side effects: `audit()`, `record_add()`, `tg_async()`, `publish()` sub-steps (`shells.build_tvbox`, `shells.write_static`, `catpaw_build`, `snapshot_publish`) are wrapped in `try/except Exception` so logging/telemetry/mirror generation never breaks the primary operation. `save_cfg` catches a failing `backup_cfg` as `OSError`, records `audit("backup-warning", ...)`, and still performs the atomic config write.
- Read tolerance: `_read_json(path, default)` returns the default on missing/corrupt JSON; loaders such as `load_publish`, `load_usability`, `load_subscription_policy`, `load_disabled` fall back to safe defaults instead of raising.
- Truncate user/exception text before storing or returning: `str(e)[:120]`/`[:160]`, `detail[:160]`. Follow this for new error paths to keep responses and logs bounded.
- Startup recovery: `admin/admin.py:main()` catches bind/serve failures, records them via `service_state.mark_error()` / `record_failure()`, reads `max_retries`/`auto_recover` from `service_policy.service_settings()`, backs off with `service_state.wait_before_retry()` (2s base, 30s cap), and re-raises when the decision is not `retry`. `_AdminHTTPServer.server_close()` signals background loops and joins them briefly.
- Untrusted source isolation: py sources execute in a subprocess via `player/runner.py` with a timeout and `TVBOX_CACHE_DIR`; `player/player.py:call_source()` returns `{"ok": False, "error": ...}` instead of raising, and `friendly_error()` maps missing-module errors to Chinese guidance. The Node worker catches per-job failures and returns them in the job result envelope.
- Frontend: `api()` throws `Error(j.error || "HTTP " + r.status)` on non-OK responses; pages catch around loads and render `empty("读取失败", e.message)` or call `toast(msg, true)`. Optional probes use empty `catch {}`. Always run interpolated text through `esc()` before assigning HTML.
- Node worker degrades when optional deps are absent: `esbuild`/`undici` are required inside `try { ... } catch {}` (`tools/jsdev/worker.mjs`), and proxy support turns off instead of crashing.

## Logging

**Framework:** No logging library. Two structured JSONL logs (`data/audit.log`, `data/records.jsonl`) plus stdout for process lifecycle/retries.

**Patterns:**
- Audit log (`AUDIT` = `data/audit.log`): `audit(action, detail="")` appends `{"ts": "YYYY-MM-DD HH:MM:SS", "action": "...", "detail": "..."}` as one JSON line (`admin/admin.py`). `action` is a short kebab-case or single-word verb: `import`, `replace`, `publish`, `backup`, `rollback`, `settings`, `crawl`, `crawl-prune`, `prune`, `task-toggle`, `bundle-add`, `import-pair`, `update-backup-failed`, `update-backup-download`, `backup-zip`, `restore-zip`, `webdav-config`, `webdav-upload`, `webdav-restore`, `github`, ... `detail` is a compact human summary (counts, names, truncated error). Call `audit()` on every mutating operation and on notable failures.
- Audit read path: `audit_read(limit, q, kind)` reads the last 2000 lines, parses JSONL, filters by substring/action prefix, and derives `level` (`bad`/`warn`/`ok`) from keywords (`fail`, `error`, `失败`, `超时`, `skip`, `warn`, `停用`, `跳过`). It is exposed at `GET /api/logs`; live tail is `GET /api/logs/stream` via `audit_tail_stream()`. Add new events through `audit()` rather than a new log format.
- Run records: `record_add(kind, title, total, ok, fail, note="", extra=None)` appends one JSON line to `data/records.jsonl` (`RECORDS_FILE`) with `ts`, `kind`, `title`, `total`, `ok`, `fail`, `note` (truncated to 160) and up to six `extra` keys; kinds observed: `cms`, `js`, `sub`, `conflux`, `engine`, `prune`, `crawl`, `deep`. `records_list(kind, limit)` returns newest-first and is bounded by `RECORD_MAX` (400).
- Process stdout: `print(..., flush=True)` only for lifecycle lines (`tvbox-admin listening on ...`, restart warnings in `main()`) and orchestration in `server/standalone.py`. Both HTTP servers silence per-request access logs (`Handler.log_message` is a no-op). Use `audit()`/`record_add()` for operational events instead of ad-hoc prints.
- Runtime state/counters: `admin/service_state.py` keeps in-memory state behind a lock and persists restart counters to `data/service_state.json` (`save_counter`/`load_counter`); `service_policy` stores operator preferences in `data/service.json`.
- Redaction: never write secrets or credential-bearing URLs to logs, evidence, or public views. Existing patterns: `service_sync.normalize_peer()` strips userinfo; `validation_evidence.record_playback()` stores only `urlHash` + host; `js_diagnostics()` whitelists fields and drops `lastError`/`href`/URLs; device-link credentials stay in `.private/device-connections.json` and API responses expose only `hasPassword`.
- JS: the admin SPA has no `console.*` calls (use `toast()` for user messages, `empty()` for load errors). `tools/jsdev/worker.mjs` captures per-job `console.log/warn/error` into a bounded log array and prints only its startup line (`jsdev worker on ...`).

## Comments

**When to Comment:**
- Explain non-obvious invariants, platform workarounds, and why a fallback exists, in Chinese or English: `backup_cfg`'s `shutil.copyfile` rationale for Android utime restrictions (Python issue 28141), the `publish()` note that `tvbox.json` needs `parses`/`flags`, `server/standalone.py`'s cp1252 stdout note, `apps/tvbox-lan-desktop/main.js`'s `ELECTRON_RUN_AS_NODE` comment, `tests/test_update_stream.py`'s chunked-framing note.
- Keep section banner comments in `admin/admin.py` (`# ---------------------------------------------------------------- <section>`) and one-line header comments in page modules (`/* ============ pages/settings.js：设置（卡片化） ============ */`).
- Test docstrings state the isolation/offline guarantee and behavior under test (`"""Offline regression for service status, preferences, sync and Docker gates."""`, `"""Static offline lifecycle boundary checks."""`). Add a one-line module docstring for every new test module; `tests/test_provenance.py` documents its AST-extraction technique in the docstring.
- Do not restate code; `TODO`/`FIXME` markers are not used in main sources (the only `xxx` matches in `admin/admin.py` are URL route examples).

**JSDoc/TSDoc:**
- Not used. No JSDoc, TSDoc, or typed Python docstring formats in runtime code; Python module docstrings are free-form Chinese/English prose. Kotlin classes occasionally carry a KDoc-style `/** ... */` summary (e.g. `MainActivity.kt`).

## Function Design

**Size:** Pragmatic rather than small: `admin/admin.py` contains long orchestration functions (`crawl_import`, `cms_probe`, `api_library`, `start_quick_check`) and one large `Handler` class. Extract isolated/reusable logic into `_`-prefixed helpers or sibling `admin/*.py` modules instead of growing an existing long handler; `Handler` methods stay thin wrappers around module-level functions.

**Parameters:** Optional behavior is passed as keyword arguments with defaults (`save_cfg(cfg, tag="edit")`, `record_add(..., note="", extra=None)`, `start_quick_check(js_check=True, js_deep=True, ...)`), not config objects. API payloads arrive as a single `body` dict and are read with `.get()` plus explicit coercion/validation. Constructors/CLI tools use `argparse` (`server/standalone.py`, `tools/verify_android_apks.py`, `tests/stage_mobile_smoke.py`). Outbound network calls take an explicit `timeout=` where applicable (`cms_probe(api, timeout=15)`, `_fetch_json(url, timeout=20)`).

**Return Values:** Plain JSON-serializable dicts/lists; API helpers return the result of `self.send_json(...)`/`self.send_text(...)` and never raise HTTP exceptions. Helpers use `{"ok": True/False, ...}` with `error` on failure; pure validators return a normalized value or `None` for invalid input (`validate_service_settings`, `normalize_peer`). Background jobs mutate a module-level progress dict under a lock and expose a snapshot (`QUICK`, `DEEP`, `TVVERIFY`, `ENGSCAN`, `PROBE`).

## Module Design

**Exports:** No `__all__` in Python; public names are module-level functions/constants, `_` marks private. `admin/admin.py` is the composition root; helper modules never import `admin.py` back. JS modules use named exports for shared utilities (`core.js`: `$`, `$$`, `esc`, `api`, `toast`, `state`, `route`, `render`; `ui.js`: `kpi`, `tag`, `led`, `card`, `chips`, `empty`, `drawer`) and one default export per page.

**Barrel Files:** None. Add imports directly: sibling module import in `admin/admin.py`, page import + `route("<name>", pageFn)` in the inline `<script type="module">` of `admin/app.html` (plus `TITLES` and nav metadata for a visible page). A new shared frontend helper goes in `core.js` or `ui.js`.

## Data Persistence Patterns

**Source of truth vs published view:**
- `data/sites.json` (`CFG`) is the complete source library; `www/tvbox.json` (`PUB`), `www/ok.json`, `www/ok-safe.json`, `www/tgyy.json`, `www/catvod.json`, `/arcane.json` and the catpaw bundle are derived outputs regenerated by `publish(cfg)` / `regen_configs(cfg)` (via `admin/shells.py` and `catpaw_build()`). Never treat `www/*.json` as editable state; published configs must not contain internal fields (`import_from`, `import_url`, `imported_at`, `import_sources`) — asserted in `tests/test_bundled_preset.py`.
- `data/publish.json` controls filtering (`mode`: `all`/`healthy`/`playable`, plus `dropDead`/`dropUnplayable`/`dropWeak`/`dropRisky`) via `load_publish`/`save_publish`.
- `data/backups/` keeps pre-change copies of `sites.json` (`backup_cfg(tag)`, `BACKUP_KEEP = 30`, `tvbox-<now>-<tag>.json`); `data/disabled.json` records disabled sites; `data/deleted/` archives removed py files; `data/versions/` + `data/current_version.json` hold publish snapshots for rollback (`snapshot_publish`, `rollback_version`). Mutating paths call `save_cfg(cfg, tag)` so backup + atomic write + regeneration happen together.
- `data/` and generated `www/` outputs are gitignored (`.gitignore`); tests must never write into the repo's real data root — use a temp `ROOT`.

**Atomic writes and reads:**
- Use `atomic_write(path, text)` for text state: write `path + ".tmp"`, `flush()`, `os.fsync()`, then `os.replace()` (`admin/admin.py`). For binary data use `_write_bytes(path, data)`. Sibling helper modules replicate the tmp + `os.replace` pattern (`admin/service_policy.py:save_service_settings`, `admin/service_state.py:save_counter`); `player/runner.py:_write()` does the same for source-call result files.
- Read config with `encoding="utf-8-sig"` to tolerate BOMs. `_read_json(path, default)` covers missing/corrupt files. Validate loaded structure defensively (`isinstance(d, dict)`, enum whitelists) and fall back to defaults (see `load_publish`, `load_subscription_policy`, `load_settings`).
- Write human-facing JSON with `ensure_ascii=False, indent=2` and a trailing newline; never write ASCII-escaped Chinese.

**Paths and roots:**
- Everything is rooted at `ROOT = os.environ.get("ROOT", "/srv")` (Docker) or the writable directory chosen by `server/standalone.py` (`TVBOX_DATA` / `~/.tvbox-lan` / `tvbox-lan-data`). Packaged resources come from `TVBOX_RES_DIR`/`sys._MEIPASS` (`RES_DIR`, `ADMIN_DIR`), not from `ROOT`. Define new files as `*_FILE = os.path.join(DATA, "<name>.json")` near the other constants in `admin/admin.py`; never hard-code `/srv` in new code.
- Helper modules read `ROOT` at call time so tests can isolate with `patch.dict(os.environ, ROOT=tempdir)`; keep that pattern for new modules.

**Secrets and sensitive state:**
- Device connection credentials live in `.private/device-connections.json` (`admin/device_links.py`, `.private/` is gitignored) and are never serialized back (`hasPassword` only). Other secret-bearing files (`data/creds.json`, `data/github.json`, `data/webdav.json`) are listed in `admin/portable_backup.py` `SECRET_FILES` and excluded from default backup groups. Evidence stores hashes/hosts, not full URLs (`admin/validation_evidence.py`).
- Adding a persisted file: update `admin/portable_backup.py` `GROUP_SPECS` (or `FULL_EXCLUDE_PREFIXES` for caches) so ZIP backup/restore and cross-device migration stay correct. `data/backups/`, `data/versions/`, `data/inbox/`, `data/cache/`, `data/tmp/` are intentionally excluded from full backups.

**Concurrency:** A single `LOCK = threading.RLock()` guards config read-modify-write in `admin/admin.py` (`with LOCK:` around `load_cfg()` → mutate → `save_cfg()`); short subsystem locks guard job dicts (`ENGSCAN_LOCK`, `TVVERIFY_LOCK`, `SUBSCRIPTION_POLICY_LOCK`, `service_state._LOCK`, `SRC_LOCK`/`CALL_CACHE_LOCK` in `player/player.py`). The HTTP server is `ThreadingHTTPServer`; background loops are daemon threads started by `_AdminHTTPServer.start_background()` and stopped via the `_stop_background` event.

## Commit and CI Conventions

**Commit messages:**
- Conventional Commits: `<type>(<scope>): <summary>` with types `feat`, `fix`, `test`, `ci`, `docs`, `chore`, `revert`, `perf`. Scopes observed: `android`, `desktop`, `release`, `update`, `admin`, `server`, `stage`, `jsdev`, `import`, `clients`, `ui`, `lan`, `migration`, `devices`. Summaries are English imperative phrases; most commits have no body. Version-bearing fixes/features append the version in parentheses (`fix(update): ... (v0.3.53)`, `feat(update): ... (v0.3.51)`). Examples: `feat(stage): true-device API batch test and live device gating`, `ci(release): restore macos-latest runner`.
- Version bumps are part of the release commit and touch every copy: `README.md`, `admin/admin.py` (`RELEASE_VERSION`), `apps/tvbox-lan-android/app/build.gradle` (`versionName`/`versionCode`), `apps/tvbox-lan-desktop/package.json` (`version`), plus affected tests/smokes (see commits `8f1adc6`, `73ac93c`). Keep them in sync.
- Branches: `main` is the integration/release branch; feature work uses `feat/<slug>` (e.g. `feat/p1p2-a-settings-sync`), experiments `experiment/<name>`, verification `validation/<name>`. Merge commits from `origin/main` into feature branches exist. No `CONTRIBUTING.md`, PR template, issue template, CODEOWNERS, or commit hooks are present.
- Release tags trigger workflows: `v*` → `release-all.yml` (all-platform unified release), `android-v*` → `android.yml`, `desktop-v*` → `desktop.yml`, `app-v*` → `integrated-desktop.yml`, `server-standalone-v*` → `server-standalone.yml`; `server.yml` pushes a GHCR image on `main` and `server-v*` tags. All release workflows also accept `workflow_dispatch`. The android jobs fail fast without keystore secrets (`ANDROID_KEYSTORE_BASE64`, `ANDROID_STORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`).

**CI gates:**
- `.github/workflows/tests.yml` runs on every `push`/`pull_request`/`workflow_dispatch` with three jobs: `python-tests` (Python 3.11 + Node 24, installs `player/requirements.txt`, runs `python -B -m unittest discover -s tests -p "test*.py" -v`), `browser-smoke` (ubuntu-24.04, Playwright 1.55.0, `test_preset_import_ui.py` with `TVBOX_REQUIRE_BROWSER_TESTS=1` and `stage_mobile_smoke.py --bundled-chromium`), and `js-syntax` (`node --check` on each `tools/jsdev/**/*.mjs`). Keep all three green; see `TESTING.md` for details.
- Release workflows add build-time verification: Android APK matrix (8 APKs = 2 editions × 4 splits), asset presence, per-ABI `libnode.so`/`libpython3.11.so`, signing certificate `CN=TVBox-LAN` (never `CN=Android Debug`), and `tools/verify_android_apks.py` checksum export (`android.yml`); Windows installer build/install/reinstall/Electron `--smoke-test`/uninstall flow in `release-all.yml` and `integrated-desktop.yml`. Changes to packaging, asset lists, or version strings must update these checks (`tools/verify_android_apks.py`, workflows, and tests such as `tests/test_android_abi_splits.py`, `tests/test_allinone_deploy.py`).

---

*Convention analysis: 2026-12-29*
