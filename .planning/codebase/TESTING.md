# Testing Patterns

**Analysis Date:** 2026-12-29

## Test Framework

**Runner:**
- Python stdlib `unittest` — no pytest, tox, or test config file. `tests/` contains 38 tracked `test_*.py` modules; the working tree at analysis time also gained in-flight untracked test modules (`tests/test_health_score.py`, `tests/test_health_metrics.py`, `tests/test_media_probe_service.py`). Discovered with `python -B -m unittest discover -s tests -p "test*.py" -v` in `.github/workflows/tests.yml`.
- Node.js (v24 in CI, v22+ locally) runs the JS-executor tests: `tests/test_jsdev_queue.py` spawns the real `tools/jsdev/worker.mjs`; `tests/test_desktop_boot.py` runs Electron startup helper logic with `node`. Both skip when `node` is not on PATH via `@unittest.skipUnless(NODE, ...)`.
- Playwright 1.55.0 (Python sync API) for browser tests: `tests/test_preset_import_ui.py`, `tests/stage_mobile_smoke.py`, `tests/update_smoke.py`, `tests/android_jsdev_diagnostics_smoke.py` (optional `--browser`). Playwright is installed ad hoc in CI's `browser-smoke` job only.
- `tools/jsdev/**/*.mjs` syntax is checked by `node --check` (CI `js-syntax` job), not by Python tests.

**Assertion Library:**
- stdlib `unittest.TestCase` assertions (`assertEqual`, `assertIn`, `assertNotIn`, `assertTrue`/`assertFalse`, `assertIsNone`, `assertRaises`, `assertGreaterEqual`, `subTest`).
- Playwright `expect(...)` for UI state; plain `assert` statements in the smoke scripts.

**Run Commands:**
```bash
# Full discovered unit suite (CI command; run from repo root)
PYTHONIOENCODING=utf-8 python -B -m unittest discover -s tests -p "test*.py" -v

# One module (either form works; every test module has unittest.main())
python -B -m unittest discover -s tests -p "test_service_api.py" -v
python -B tests/test_service_api.py

# Watch mode: not available (no watch runner configured)
# Coverage: not configured (no coverage tooling; see Coverage section)

# JS executor integration tests require node on PATH (skipped otherwise)
node --version && python -B -m unittest discover -s tests -p "test_jsdev_queue.py" -v

# JS syntax gate used by CI (POSIX)
for f in $(find tools/jsdev -name '*.mjs' -type f | sort); do node --check "$f"; done
```
- On Windows PowerShell set the encoding first: `$env:PYTHONIOENCODING="utf-8"; python -B -m unittest discover -s tests -p "test*.py" -v`.
- `-B` suppresses `.pyc`/`__pycache__` output; `PYTHONIOENCODING=utf-8` is needed so Chinese assertion/error text survives Windows consoles. The local Windows run at analysis time (Python 3.13.7, Node v22.19.0) executed 252 tests in ~58s with exit code 0 (in-flight untracked tests that appeared during analysis are not included in that count). `ResourceWarning` noise from unclosed files in `admin/admin.py`/`admin/portable_backup.py` appears on stderr but does not fail the suite.
- `tests/` has no `__init__.py` package marker, so load modules through `unittest discover` or by direct file path rather than `python -m unittest tests.test_x`.

## Test File Organization

**Location:**
- A single flat `tests/` directory at the repo root; no co-located tests, no `fixtures/` directory, no `conftest.py`. Tests reach production code via `ROOT = Path(__file__).resolve().parents[1]` plus `sys.path.insert(0, str(ROOT / "admin"))` or `importlib.util.spec_from_file_location` (for `admin/admin.py`).

**Naming:**
- Discovered tests: `tests/test_<feature>.py` (e.g. `test_service_api.py`, `test_validation_evidence.py`, `test_update_stream.py`). Classes: `<Feature>Tests(unittest.TestCase)`. Methods: `test_<subject>_<expected_behavior>`.
- Manual scripts are deliberately not `test*`-prefixed so discovery ignores them: `tests/stage_mobile_smoke.py`, `tests/update_smoke.py`, `tests/android_jsdev_cancel_smoke.py`, `tests/android_jsdev_diagnostics_smoke.py`, `tests/android_jsdev_startup_bench.py`.

**Structure:**
```text
tests/
├── test_*.py                 # 38 tracked unittest modules (discovered by `test*.py`)
├── stage_mobile_smoke.py     # Playwright UI smoke; args --tv-js-cancellation/--lazy-js/--bundled-chromium
├── update_smoke.py           # Playwright update-flow smoke (system Chrome)
├── android_jsdev_cancel_smoke.py      # adb-forwarded Android device smoke
├── android_jsdev_diagnostics_smoke.py # adb-forwarded diagnostics smoke; optional --browser
├── android_jsdev_startup_bench.py     # adb device startup benchmark
└── __pycache__/              # gitignored
```
Each test lives in one flat `tests/` directory rather than mirroring module paths; map tests by subject (e.g. `test_device_links.py` ↔ `admin/device_links.py`, `test_service_api.py` ↔ service/admin HTTP API).

## Test Structure

**Suite Organization:** Typical admin-API regression setup (`tests/test_service_api.py`):
```python
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "admin"))

def load_server(d):
    path = ROOT / "admin" / "admin.py"
    spec = importlib.util.spec_from_file_location("service_api_fixture", path)
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, ROOT=d): spec.loader.exec_module(mod)
    return mod

class ServiceAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.mod = load_server(self.tmp.name)
        self.mod.ensure_dirs()
        self.CFG = Path(self.mod.CFG); self.CFG.write_text(json.dumps({"sites":[],"lives":[]}))
        self.handler = object.__new__(self.mod.Handler)
        self.handler.send_json = lambda body, code=200: (code, body)
```

**Patterns:**
- **Isolate the data root before importing `admin.py`.** Data paths are captured at module import from `ROOT`, so `patch.dict(os.environ, ROOT=tempdir)` must wrap `spec.loader.exec_module(mod)` (see `load_server` in `tests/test_service_api.py`, `tests/test_cms_search_gate.py`, `tests/test_unified_import.py`, `tests/test_lan_dualstack.py`). Call `mod.ensure_dirs()` and write a minimal `data/sites.json` when the tested path needs config. Set `mod.ADMIN_DIR` explicitly when a test exercises bundled presets (`tests/test_bundled_preset.py`).
- **Test `Handler` methods without a socket.** `object.__new__(mod.Handler)` + monkeypatched `send_json` capturing `(code, body)`; set only the attributes the method reads (`headers`, `path`, `body_json`, `authed`, `client_address`, `client_base`). Handler helpers return `send_json(...)`, so tests assert on the returned `(code, body)` tuple (e.g. `code, result = self.handler.api_service_preferences({...})`). For route-level behavior, stub `body_json`/`authed` and call `h.do_POST()` (`tests/test_remote_jsdev.py`).
- **Teardown with `addCleanup`.** `tempfile.TemporaryDirectory()` + `self.addCleanup(self.tmp.cleanup)`; server `shutdown()`/`server_close()`/`thread.join` registered via `addCleanup`; `patch` context managers or `addCleanup(patch.stop)`; Playwright browser via `cls.addClassCleanup(cls.browser.close)`.
- **Offline guarantees in docstrings.** Many module docstrings state the isolation contract (`"""Offline regression for service status, preferences, sync and Docker gates."""`, `"""Static offline lifecycle boundary checks."""`, `"""Synthetic site records, JS files and in-memory HTTP traffic only."""`). New tests are expected to obey it: no real internet, no real source library, loopback fixtures only.
- **Redaction/security assertions.** Tests frequently serialize the response and assert secrets are absent: `self.assertNotIn(marker, json.dumps(payload))`, `assertNotIn("password", ...)`, `assertNotIn("secret", ...)` (`tests/test_validation_evidence.py`, `tests/test_remote_jsdev.py`, `tests/test_device_links.py`). Include such assertions when touching diagnostics/import/evidence paths.
- **Subtest loops for parameterized cases.** `for ...: with self.subTest(...):` (`tests/test_update_stream.py`, `tests/test_android_boot.py`, `tests/test_update_platform.py`).
- **`if __name__ == "__main__": unittest.main()` at the bottom of every `test_*.py` module inspected**, which enables direct file execution (`python -B tests/test_validation_evidence.py`).

## Mocking

**Framework:** `unittest.mock` (`patch`, `patch.dict`, `patch.object`, `patch.multiple`, `Mock`, `side_effect`, `return_value`) plus hand-written fakes and loopback HTTP fixture servers.

**Patterns:**
```python
# 1. Patch module-level collaborators on a loaded admin module
with patch.object(self.mod.service_sync, "pull_backup", return_value=(b"zip", {"manifest": ...})):
    code, result = self.handler.api_sync_check({"url": "https://nas.invalid"})

# 2. Fake upstream HTTP responses with a BytesIO reply
class Reply(io.BytesIO):
    def __init__(self, data=PAYLOAD, status=200, headers=None):
        super().__init__(data); self.status = status; self.headers = headers or {}

with patch.object(a, "gh_update_check", return_value=self.release), \
     patch.object(a, "urlopen", return_value=reply), \
     patch.object(a.Handler, "authed", return_value=True):
    self.conn.request("GET", "/api/update/download?asset=" + name + "&source=direct")

# 3. Environment gates and platform flags
with patch.dict(os.environ, TVBOX_DOCKER_CONTROL="0"): ...
def test_android_runtime_auto_picks_edition_and_abi(self):
    with patch.dict("os.environ", {"TVBOX_INPROC": "1", "TVBOX_ANDROID_TV": flag, "TVBOX_ANDROID_ABI": "arm64-v8a"}):
        rt = a.update_runtime()
```
- **Loopback HTTP fixtures** are the standard integration style: `ThreadingHTTPServer(("127.0.0.1", 0), Handler)` on an ephemeral port in a daemon thread, with `shutdown()`/`server_close()`/`join` cleanups. Examples: `CmsMock` in `tests/test_cms_search_gate.py` (serves CMS list/detail/videolist/video.mp4 endpoints), `ZipHandler` in `tests/test_service_api.py` (Basic-auth backup ZIP), `ScriptFixture` in `tests/test_jsdev_queue.py` (slow/fast spider.js endpoints), `H` in `tests/test_update_stream.py` / `test_lan_dualstack.py`.
- **Fake subprocess/thread results**: `SimpleNamespace(returncode=0, stdout="tvbox-admin running\n", stderr="")` for `subprocess.run`; `Inline` thread class replacing `threading.Thread` so background jobs run synchronously (`tests/test_runtime_checks.py`); `Mock()` starters/health responses (`tests/test_android_boot.py`).
- **Node worker as a real process**, not a mock: `subprocess.Popen([NODE, str(WORKER)], cwd=WORKER.parent, env=...)` with `PORT`, `JSDEV_HOST=127.0.0.1`, `JSDEV_TOKEN`, `ALLOW_PRIVATE=1`, `JSDEV_MAX_CONCURRENT=1`, `JSDEV_QUEUE_LIMIT=1`, `JSDEV_QUEUE_TIMEOUT_MS=...`, `TVBOX_JSDEV_EMBEDDED`, `NO_PROXY=127.0.0.1` (`tests/test_jsdev_queue.py`). Poll `/health` until expected `(active, queued)` before sending `/test`, `/scan`, `/cancel`; auth via `X-JSDev-Token`.
- **Static contract assertions over source text** are a first-class test style here: `(ROOT / "admin/admin.py").read_text(encoding="utf-8")` then `assertIn`/`assertNotIn` for security defaults, wiring, and platform guards (`test_jsdev_security.py`, `test_lifecycle_static.py`, `test_allinone_deploy.py`, `test_mobile_edition.py`, `test_tv_drawer.py`, `test_update_platform.py`, `test_lan_dualstack.py`). Use this for cross-language wiring that has no runtime test (Kotlin/Manifest, Electron `main.js`, workflows, compose/Dockerfile, frontend hooks).
- **AST extraction for focused handler tests**: `tests/test_provenance.py` parses `admin/admin.py` with `ast`, compiles only the needed top-level functions + selected `Handler` methods into a `Harness`, and injects stubs (`LOCK`, `load_cfg`, `save_cfg`, `audit`, ...) via `exec`. Use this when importing the whole monolith would be too heavy or order-dependent.

**What to Mock:**
- All outbound network (`fetch_url`, `urlopen`, GitHub update checks, CDN probes), external agents/services (`docker`, `adb`, `player`, `engine`, Node worker for unit tests), wall-clock waits (`time.sleep` / `service_state.wait_before_retry`), and any dependency on real hardware or real user data.
- Keep the logic under test real: temp filesystem, real `admin` helper modules, real `ThreadingHTTPServer` HTTP framing where framing matters (`tests/test_update_stream.py`), real worker process where queue/concurrency semantics matter (`tests/test_jsdev_queue.py`).

**What NOT to Mock:**
- Do not mock `admin/admin.py` handlers or state stores when the test is about their behavior; load an isolated copy rooted at a temp directory instead (`patch.dict(os.environ, ROOT=tempdir)` before `exec_module`). Do not hit the internet, a real NAS/Docker daemon, or the deployed `data/` directory.

## Fixtures and Factories

**Test Data:**
- Inline literal fixtures are the norm: site dicts (`{"key": "one", "api": "./js/demo.js"}`), runtime capability dicts, update release/asset dicts (`tests/update_smoke.py` `UPDATE`, `NOTICE`), persisted JSON written into the temp `ROOT` (`data/sites.json` with `{"sites": [], "lives": []}`).
- Bundled preset fixtures come from the repo itself: `admin/assets/presets/4k-av-jz.json` and `admin/assets/presets/4kav-jz.py`; `tests/test_bundled_preset.py` asserts the Python snapshot SHA-256 (`8357c424...f24078`) and forbids network fetch during import.
- Fake HTTP reply factory pattern (`Reply(io.BytesIO)` in `tests/test_update_stream.py`, `FakeReply` with `geturl()`/context-manager in `tests/test_update_platform.py`), and server fixture classes (`CmsMock`, `ScriptFixture`, `ZipHandler`).
- No factory library (no factory_boy/faker); build dicts/classes inline per module.

**Location:**
- Inline in each test module. There is no shared fixtures directory or JSON fixture store. Shared helpers: `tests/test_runtime_checks.py` loads `admin/admin.py` once into module-level `a` (temp `ROOT` during import) and is imported by sibling modules via `from test_runtime_checks import a` (`tests/test_update_stream.py`, `tests/test_update_platform.py`); `a` also exposes `a.Handler`, `a.runtime_checks`. In-flight tests also reuse `from test_cms_search_gate import CmsMock, load_admin` (`tests/test_health_metrics.py`), so sibling test modules can serve as fixture providers. Keep cross-module fixtures minimal and deterministic.

## Coverage

**Requirements:** None enforced. No coverage tool, config, threshold, or CI coverage gate exists (no `.coveragerc`, `coverage`, `pytest-cov`, Codecov). Verification is behavior-focused offline regression plus CI build/smoke gates.

**View Coverage:**
- No coverage command is configured. Use `python -B tests/test_<module>.py` or discover with `-p "test_<module>.py"` to exercise one area. Coverage is best read from the test-to-module map below; the CI `python-tests` job runs the full discovered suite, and `browser-smoke`/`js-syntax` cover the browser and Node-syntax edges.

**Coverage Focus (what existing tests protect):**
- Security/redaction boundaries: credentials never returned or logged, URL userinfo stripped, evidence hashed, loopback-only device APIs, JS worker token/loopback (`test_device_links.py`, `test_validation_evidence.py`, `test_remote_jsdev.py`, `test_jsdev_security.py`, `test_provenance.py`).
- Policy gates and state machines: lifecycle retries/auto-recover/Android 15 FGS rules, service preferences, sync conflict/confirm gates, Docker opt-in, CMS search-pollution gate (`test_lifecycle_policy.py`, `test_service_api.py`, `test_cms_search_gate.py`).
- Update flow: asset selection for edition/ABI, mirror ordering, HTTP framing/truncation, pre-update backup/reminder state, streamed download headers and checksum (`test_update_platform.py`, `test_update_stream.py`, `test_update_notice_backup.py`, `update_smoke.py`).
- Deploy/packaging contracts: compose layouts, Dockerfile/entrypoint token ordering and supervision, PyInstaller standalone entry, APK matrix verification and signing (`test_allinone_deploy.py`, `test_android_abi_splits.py`, `test_android_apk_verifier.py`, `test_android_embedded_node.py`, `test_lifecycle_static.py`).
- Mobile/desktop lifecycle: Android boot stop/boot reopen, boot receiver opt-in, boot autostart gating, desktop autostart helper, mobile edition UI flags (`test_android_boot.py`, `test_desktop_boot.py`, `test_mobile_edition.py`, `test_lifecycle_static.py`, `test_tv_deck_import_layout.py`, `test_tv_drawer.py`).
- Import/preset/subscription behavior: unified URL classification, preset bundling, duplicate detection, provenance metadata, subscription policy filtering, client subscription merge (`test_unified_import.py`, `test_bundled_preset.py`, `test_preset_catalog.py`, `test_import_pair.py`, `test_provenance.py`, `test_subscription_policy.py`, `test_clients_subscription_merge.py`).
- Frontend behavior guarded in browsers: preset import progress/sanitization (Playwright, `test_preset_import_ui.py`), stage UI on mobile/TV widths + JS cancellation (Playwright, `stage_mobile_smoke.py`), update page failover/backup/bridge flows (Playwright, `update_smoke.py`).

**Test-to-Module Map (primary coverage):**
| Source under test | Test modules |
| --- | --- |
| `admin/admin.py` (routes/helpers/update/import/state) | `test_service_api.py`, `test_update_stream.py`, `test_update_platform.py`, `test_update_notice_backup.py`, `test_unified_import.py`, `test_bundled_preset.py`, `test_import_pair.py`, `test_runtime_checks.py`, `test_lan_dualstack.py`, `test_remote_jsdev.py`, `test_lifecycle_static.py`, plus others listed here |
| `admin/service_state.py`, `service_policy.py`, `service_sync.py`, `portable_backup.py` | `test_lifecycle_policy.py`, `test_service_api.py`, `test_lifecycle_static.py` |
| `admin/device_links.py` | `test_device_links.py`, `test_remote_jsdev.py`, `test_true_device_batch.py` |
| `admin/player_clients.py`, `admin/validation_evidence.py`, `admin/source_agent.py` | `test_player_clients.py`, `test_player_client_autowake.py`, `test_validation_evidence.py`, `test_source_evidence_api.py`, `test_source_agent.py`, `test_lifecycle_static.py` |
| `admin/source_network.py`, `admin/subscription_policy.py`, `admin/source_catalog.py` | `test_source_network.py`, `test_runtime_checks.py`, `test_subscription_policy.py`, `test_clients_subscription_merge.py`, `test_preset_catalog.py`, `test_bundled_preset.py` |
| `admin/health_score.py` (in-flight addition during mapping) | `tests/test_health_score.py`, `tests/test_health_metrics.py` (untracked at analysis time) |
| `tools/media-probe.py` (in-flight metrics work during mapping) | `tests/test_media_probe_service.py` (untracked at analysis time) |
| `admin/shells.py` | Not directly tested; exercised indirectly through `publish()`/`admin/admin.py` tests |
| `player/player.py` | Static assertions only (`test_lan_dualstack.py`, `test_allinone_deploy.py`); no runtime HTTP tests |
| `player/runner.py`, `player/base/spider.py` | Not directly tested |
| `tools/jsdev/worker.mjs`, `lib/*.mjs`, `conflux-run.mjs` | `test_jsdev_queue.py` (real worker), `test_remote_jsdev.py`, `test_bundled_jsdev.py`, `test_jsdev_security.py`, `test_android_embedded_node.py`, `test_allinone_deploy.py` |
| Android Kotlin/manifest/boot/APKs | `test_android_boot.py`, `test_lifecycle_static.py`, `test_mobile_edition.py`, `test_android_abi_splits.py`, `test_android_apk_verifier.py`, `test_android_embedded_node.py`, `test_update_platform.py`, `test_true_device_batch.py` |
| Electron desktop (`main.js`, boot helper, packaging) | `test_desktop_boot.py`, `test_lifecycle_static.py` |
| Deploy/compose/Dockerfile/entrypoint | `test_allinone_deploy.py`, `test_jsdev_security.py`, `test_lifecycle_static.py` |

## Test Types

**Unit Tests:**
- Pure helper tests over isolated modules with temp dirs and mocks: `test_lifecycle_policy.py` (`service_state`/`service_policy`/`service_sync`), `test_validation_evidence.py`, `test_source_agent.py`, `test_subscription_policy.py`, `test_source_network.py`, `test_device_links.py`, `test_provenance.py`.
- Handler/API-level tests without sockets: `test_service_api.py`, `test_bundled_preset.py`, `test_unified_import.py`, `test_update_platform.py`, `test_runtime_checks.py`, `test_remote_jsdev.py`.
- Static contract/guard tests: `test_jsdev_security.py`, `test_lifecycle_static.py`, `test_allinone_deploy.py`, `test_android_abi_splits.py`, `test_android_embedded_node.py`, `test_mobile_edition.py`, `test_tv_drawer.py`, `test_tv_deck_import_layout.py`.

**Integration Tests:**
- Loopback HTTP fixtures driving real admin/player/worker code: `test_update_stream.py` (real HTTP/1.1 streaming, `IncompleteRead`, headers), `test_cms_search_gate.py`, `test_player_clients.py` (mock FongMi local API), `test_source_evidence_api.py`, `test_jsdev_queue.py` (real Node worker, queue/cancel/concurrency), `test_lan_dualstack.py` (wildcard dual-stack bind), `test_android_boot.py` (in-process `tvbox_boot.boot/stop` on loopback ports with temp copies of `admin/` and `player/`), `test_service_api.py` (real local backup ZIP server + sync apply).
- `test_true_device_batch.py` validates device/ADB batch API logic; `test_device_links.py` uses mocked `adb`/`_run`.

**E2E Tests:**
- Browser UI via Playwright, all offline (routes fully mocked, no server):
  - `tests/test_preset_import_ui.py` — preset import progress, cleanup, sanitization; synthetic API responses resolved manually; also runs in TV mode with `tv-nav.js`. Skips unless Playwright is importable; `TVBOX_REQUIRE_BROWSER_TESTS=1` makes missing Playwright raise at import and makes CI launch bundled headless Chromium (otherwise it tries local `None`/`chrome`/`msedge` channels and skips if none launch).
  - `tests/stage_mobile_smoke.py` — stage/detection-center UI at mobile/TV widths, overflow clipping, filters, JS cancellation; serves real `admin/app.html`/assets through `context.route`. Run full suite or subsets (`--tv-js-cancellation`, `--lazy-js`); `--bundled-chromium` uses Playwright's Chromium instead of system Chrome.
  - `tests/update_smoke.py` — update page check, backup, mirror failover, retry, download, bridge flows against `admin/app.html`; needs system Chrome (`channel="chrome"`). Not in CI `browser-smoke`.
- Not covered as E2E in CI: real Android device/WebView, real Electron GUI, real NAS/Docker deployment (release workflows run targeted packaging smokes instead).

## Common Patterns

**Async Testing:**
- No async test runner. Concurrency is exercised with real threads: `threading.Thread(..., daemon=True)` for loopback servers and `ThreadPoolExecutor` in `tests/test_jsdev_queue.py`; Playwright tests use the synchronous API. Poll with a deadline rather than fixed sleeps where possible (`wait_health` in `test_jsdev_queue.py`, `page.wait_for_function("pending.length === 1")` in `test_preset_import_ui.py`).

**Error Testing:**
```python
# Raised errors
with self.assertRaises(ValueError):
    device_links.save_profile(self.root, payload)
with self.assertRaises(http.client.IncompleteRead):
    res.read()

# API errors are (code, body) tuples with Chinese message assertions
code, result = self.handler.api_service_preferences({"max_retries": 10})
self.assertEqual(code, 400)
code, denied = self.handler.api_sync_check({"url": base})
self.assertEqual(code, 502); self.assertIn("认证失败", denied["error"])
```
- Assert both the status/exception and the user-facing message or `ok` flag. For security gates assert the side effect did not happen (`preview` does not write config/locals; `save` not called).
- Skip guards: `@unittest.skipUnless(shutil.which("node"), ...)`, `@unittest.skipUnless(sync_playwright, ...)`; CI sets `TVBOX_REQUIRE_BROWSER_TESTS=1` to fail loudly when Playwright is expected. Loopback-only fixtures bind `127.0.0.1` port `0`; tests that call `urllib` pass `ProxyHandler({})` to bypass system proxies (`tests/test_android_boot.py`, `tests/test_lan_dualstack.py`, `tests/android_jsdev_diagnostics_smoke.py`).

## CI Jobs

**`.github/workflows/tests.yml`** — on `push`, `pull_request`, `workflow_dispatch`; `permissions: contents: read`; the primary test gate:
| Job | Runner | What runs |
| --- | --- | --- |
| `python-tests` | `ubuntu-latest` | Python 3.11 (`setup-python@v5`, pip cache on `player/requirements.txt`), Node 24, `pip install -r player/requirements.txt`, then `PYTHONIOENCODING=utf-8 python -B -m unittest discover -s tests -p "test*.py" -v`. Node is present so `test_jsdev_queue.py`/`test_desktop_boot.py` execute; Playwright is not installed, so `test_preset_import_ui.py` skips here. |
| `browser-smoke` | `ubuntu-24.04` (pinned for the Playwright release; `timeout-minutes: 10`) | `pip install playwright==1.55.0`, `python -m playwright install --with-deps chromium`; `TVBOX_REQUIRE_BROWSER_TESTS=1 python -B -m unittest discover -s tests -p test_preset_import_ui.py -v`; `python -B tests/stage_mobile_smoke.py --bundled-chromium`. |
| `js-syntax` | `ubuntu-latest` | Node 24; `node --check` on every `tools/jsdev/**/*.mjs` (`find` + sorted loop, fails on any syntax error). |

**Release/build workflows** (not unit-test workflows, but their embedded verification is part of CI):
| Workflow | Trigger | Verification performed |
| --- | --- | --- |
| `.github/workflows/release-all.yml` | tags `v*`, `workflow_dispatch` | Jobs `desktop` (win/mac/linux; PyInstaller server, Electron build; on Windows: silent install, reinstall over running server, `/api/state`, `/app`, player `/health`, Electron `--smoke-test` screenshot, uninstall), `android` (signed release build with keystore secrets; asserts 8 APKs, bundled assets, `libnode.so`/`libpython3.11.so` per ABI, apksigner cert `CN=TVBox-LAN` and not debug), `standalone` (win/linux zips), `publish` (GitHub Release on `v*` tags). |
| `.github/workflows/android.yml` | tags `android-v*`, `workflow_dispatch` (optional `jsdev_on_demand`, `node_runtime`) | Builds release or debug APK; runs `tools/verify_android_apks.py` (`--build-type`, `--mode`, `--commit`, `--signer-sha256`, `--apksigner`, `--apkanalyzer`) and `sha256sum --check SHA256SUMS`; asserts built HEAD equals `TVBOX_SOURCE_COMMIT`; releases APKs on tags. |
| `.github/workflows/desktop.yml` | tags `desktop-v*`, `workflow_dispatch` | Builds electron-builder artifacts for win/mac/linux (x64/arm64) and releases on tags; no test step. |
| `.github/workflows/integrated-desktop.yml` | tags `app-v*`, `workflow_dispatch` | Legacy integrated desktop build; same Windows installer + Electron GUI smoke as `release-all.yml`; releases on tags. |
| `.github/workflows/server-standalone.yml` | tags `server-standalone-v*`, `workflow_dispatch` | PyInstaller builds for Windows/macOS/Linux, launcher scripts, zips, release on tags; no test step. |
| `.github/workflows/server.yml` | push on `main`, tags `server-v*`, `workflow_dispatch` | Builds/pushes multi-arch (`linux/amd64,linux/arm64`) Docker image `ghcr.io/liwei9745/tvbox-lan` from `server/Dockerfile`; no test step. |

Notes: the unit workflow and browser workflow are the only ones exercised on every push/PR; device smokes and `update_smoke.py` are not run by CI. Release workflows depend on GitHub Secrets (`ANDROID_KEYSTORE_BASE64`, `ANDROID_STORE_PASSWORD`, `ANDROID_KEY_ALIAS`, `ANDROID_KEY_PASSWORD`); the android release job fails fast if the keystore is missing rather than signing with a debug key.

## Smoke and Device Scripts

**Commands (not discovered by unittest):**
```bash
# Browser smokes (need Chromium/Chrome; see CI install above)
python -B tests/stage_mobile_smoke.py                    # full stage UI smoke (system Chrome)
python -B tests/stage_mobile_smoke.py --bundled-chromium # use Playwright-managed Chromium (CI)
python -B tests/stage_mobile_smoke.py --tv-js-cancellation
python -B tests/stage_mobile_smoke.py --lazy-js
python -B tests/update_smoke.py                          # update flow (system Chrome required)
TVBOX_REQUIRE_BROWSER_TESTS=1 python -B -m unittest discover -s tests -p test_preset_import_ui.py -v

# Device smokes over an adb forward (physical Android device required)
python -B tests/android_jsdev_cancel_smoke.py --port 18095
python -B tests/android_jsdev_diagnostics_smoke.py --port 18095 [--browser]
python -B tests/android_jsdev_startup_bench.py --adb adb --serial <SERIAL> \
    [--runs 3] [--idle-seconds 10] [--node-off | --on-demand] [--parallel-first] \
    [--unreachable-remote] [--verify-relaunch]
```
- `tests/android_jsdev_cancel_smoke.py` / `diagnostics_smoke.py` talk to the device's admin API via an existing `adb forward tcp:18095 tcp:18090`; they assert queue cancellation and diagnostics schema/redaction without changing sources or settings. `--browser` for diagnostics copies exact JSON from Android through desktop Chrome.
- `tests/android_jsdev_startup_bench.py` force-stops the app and measures cold startup/idle on a dedicated device; it is a benchmark, not an assertion-based test.
- **GitHub release smokes** are embedded in workflows rather than `tests/`: Windows installer/reinstall/Electron screenshot smoke (`release-all.yml` desktop job) and APK matrix/signature checks (`tools/verify_android_apks.py`, `android.yml`). `tests/test_android_apk_verifier.py`, `tests/test_android_abi_splits.py`, `tests/test_lifecycle_static.py`, and `tests/test_allinone_deploy.py` keep those checks and packaging contracts covered offline.

---

*Testing analysis: 2026-12-29*
