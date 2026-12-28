# Codebase Concerns

**Analysis Date:** 2026-12-29

Scope: brownfield concerns audit with extra depth on the source-detection pipeline in `admin/admin.py` and on how playback evidence is stored and consumed. Findings are grounded in the source paths cited; signals derived from control-flow analysis rather than a reproduced failure are labelled **Suspected**.

**Working-tree note:** this audit ran while detection work was in progress. The working tree already contains uncommitted changes that partially address these concerns: `admin/health_score.py` plus health-dimension recording (`health_update`, `health_record_many`, `_record_cms_health`, `_health_item`), `_media_check_detail`, structured media-probe metrics/error codes in `tools/media-probe.py`, `_should_downgrade_probe`, `_http_get_bytes` (gzip + bounded retries) and the new `admin/doh_pin.py` DoH-pinned fallback wired into `cms_probe` list/search/detail; new tests `tests/test_health_score.py`, `tests/test_health_metrics.py`, `tests/test_deep_probe_rules.py`, `tests/test_media_check.py`, `tests/test_media_probe_service.py`, `tests/test_fetch_resilience.py`, `tests/test_doh_pin.py`, `tests/test_cms_doh_fallback.py` (all of these targeted test files pass at the last check); changes to `admin/assets/pages/library.js`, `admin/source_agent.py` and `docs/源测试体系.md`. Findings below describe that working tree as of the last check; prefer the named functions over line numbers, which are drifting while edits continue.

Runtime state under `data/` is gitignored and absent from this checkout (only `data/inbox/README.txt` exists), so actual production counts, configured source mix, and contents of `data/*.json` are **UNKNOWN**. Whether host services (ffprobe on 18098, ADB agent on 18099, KO engine on 18101) are running in the target deployment is also **UNKNOWN**.

Detection entry points referenced by name throughout: `_fetch_json`, `_media_check_detail`/`_media_check`, `_cms_search_probe`, `cms_probe`, `_fetch_head`, `_hls_codec`, `_hls_first_seg`, `_stage_check_one`, `_probe_media`, `_should_downgrade_probe`, `_deep_check_one`, `_tier_of`, `health_update`, `_record_cms_health`, `unified_status`, `health_summary`, `cms_scan`, `start_cms_scan` (all in `admin/admin.py`).

## Tech Debt

**Monolithic detection module with duplicated probe implementations:**
- Issue: HTTP/media/HLS probing remains spread across several implementations in one ~11.7k-line file with diverged rules: `_media_check_detail`/`_media_check` for CMS, `_fetch_head` + `_hls_codec`/`_hls_first_seg` for stage checks, `_deep_check_one` for deep scans, `_stage_check_one` for monitor/rollout, and `_probe_media` for ffprobe. Example divergence that persists: deep scan fetches the first HLS segment with `_fetch_head(seg, {}, ...)` (no source headers) while the stage check passes `out["headers"]`; `_media_check_detail` checks only `#EXTM3U`/content-type while `_deep_check_one` also computes codec/score.
- Files: `admin/admin.py` (`_media_check_detail`, `_media_check`, `_fetch_head`, `_hls_codec`, `_hls_first_seg`, `_stage_check_one`, `_deep_check_one`, `_probe_media`, `_should_downgrade_probe`), `tools/media-probe.py`
- Impact: any improvement to retry, gzip, HLS depth, DNS, TLS policy, or evidence shape must be replicated across 4-5 code paths; results contradict each other across views; unit testing is difficult.
- Fix approach: extract a shared detection module (for example `admin/detection_http.py`, `admin/detection_hls.py`, `admin/detection_media.py`) with one fetch primitive and one HLS analyzer; make CMS, stage, deep, and monitor checks call them; keep thin compatibility wrappers in `admin.py` and define a versioned result schema.

**Detection HTTP client is improved but coverage is uneven (gzip/retry/DoH in flight):**
- Issue: the working tree now has a partial fetch upgrade. `_http_get_bytes` adds gzip decoding, one retry by default (`retries=1`) with capped exponential backoff and `Retry-After` handling for 408/429/5xx/connection/timeout/truncation failures, and `_fetch_json` strips a UTF-8 BOM; `tests/test_fetch_resilience.py` covers gzip, 429/500 retry, 404 no-retry, Retry-After, truncation, and timeout. `admin/doh_pin.py` adds DoH A-record resolution with pinned HTTP(S) connections and redirect re-resolution; `cms_probe` now falls back to it via `_doh_list` when direct + proxy `ac=list` fail or the list is empty, records `via_doh`/`doh`, and passes `_json_fetch` (direct or DoH) into search and detail. Remaining gaps: retry/gzip/DoH apply only to the CMS JSON path. `fetch_json_proxy` has no gzip, BOM, or retry; `_fetch_head`, `_media_check_detail`, `_probe_media`, stage checks, deep checks, and HLS segment probes have no retry, no gzip, and no DoH, so media evidence can still single-shot while list/search/detail succeeded through DoH. `_fetch_json` still decodes fixed `utf-8` (`replace`) after BOM stripping, so GBK/GB18030 JSON fails. DoH resolves IPv4 A records only (`type=A`, no AAAA) and hardcodes `doh.pub` and `cloudflare-dns.com`; its own DoH lookups use `urlopen` (system DNS). `_http_get_bytes` still uses system `getaddrinfo` through urlopen, which is not timeout-bounded (contrast `admin/source_network.py:24-25,103-119`). `_fetch_head` still reports `"redirects": 0`, and `Content-Length` validation only catches short reads (bodies larger than the 5 MiB cap fail at JSON decode).
- Files: `admin/admin.py` (`_http_get_bytes`, `_fetch_json`, `fetch_json_proxy`, `_cms_search_probe`, `cms_probe`, `_fetch_head`, `_media_check_detail`), `admin/doh_pin.py`, `admin/source_network.py` (`_resolve`, `_public`), `tests/test_fetch_resilience.py`
- Impact: list/search/detail are more resilient, but media and HLS evidence remains single-shot and can contradict JSON probes; GBK sources still fail; DoH is IPv4-only and bypasses an explicit proxy/egress policy; transport metadata remains incomplete.
- Fix approach: keep one transport decision per probe and extend it to every stage: reuse `_http_get_bytes`/DoH fallback (with AAAA + private-IP guards and a proxy-aware path) for head/media/stage/deep fetches; add charset sniffing; apply retry consistently while enforcing a per-source request budget; record `via`/attempts/redirects in evidence; keep `_fetch_head` and deep checks consistent with the CMS JSON path.

**Proxy and TLS policy are fragmented:**
- Issue: `fetch_json_proxy` uses `js_proxy()`, which reads only Settings `net.proxy_url`, and is used only as the `ac=list` fallback. `_media_check_detail` proxy fallback uses `net_proxy_url()`, which also considers `netprobe.json`. The new DoH fallback (`doh_pin.fetch`) establishes a direct pinned connection and ignores both proxy configurations, so a proxy-only deployment can now succeed via DoH only if direct DoH egress is allowed. `_fetch_json` uses the default verified TLS opener, `_fetch_head` and the media proxy force `_SSL` with `CERT_NONE`, and the liveness code retries unverified on certificate errors (`_NO_VERIFY`).
- Files: `admin/admin.py` (`_fetch_json`, `fetch_json_proxy`, `_media_check_detail`, `_fetch_head`, `_SSL`, `_NO_VERIFY`, `net_proxy_url`, `js_proxy`), `player/player.py` (`probe_direct`, `verify=False`)
- Impact: a source labeled "unreachable by server" may simply have needed the configured proxy or a different TLS policy; the same URL can be rejected by `ac=list` and accepted by `_media_check_detail`, producing contradictory evidence.
- Fix approach: centralize proxy selection with explicit precedence (`net.proxy_url` override, then `netprobe`, then environment), and make TLS verification an explicit per-check setting recorded in evidence rather than an accidental property of which helper is called.

**Hardcoded service topology and endpoints:**
- Issue: default service URLs still assume the Linux Docker bridge gateway `172.17.0.1`: `MEDIA_PROBE` 18098, `ADB_AGENT` 18099, `JS_DEV` 18097, `ENGINE_BASE` 18101, `PARSE_BRIDGE` 18092. `_media_check_detail` now goes through `_probe_media` (good), but `MEDIA_PROBE` still defaults to `172.17.0.1`, so CMS/deep fallbacks still depend on that bridge assumption. `load_netprobe` defaults to `http://192.168.100.2:7890`; tvverify routes default to host `192.168.100.158` (three places in `admin/admin.py`, plus `tools/tv-verify.py:82`); `tools/adb-agent.py` hardcodes `/vol1/1000/docker/tvbox-lan/{data,tools}` paths (`tools/adb-agent.py:20,322,325,347,350`).
- Files: `admin/admin.py` (module constants near the top, `load_netprobe`, tvverify routes), `tools/adb-agent.py`, `tools/tv-verify.py`, `server/entrypoint.sh` (`27-39`), `server/standalone.py` (`180-220,265`), `docker-compose.yml` (`1-102`), `docker-compose.allinone.yml` (`24-52`)
- Impact: `server/entrypoint.sh` starts only nginx/jsdev/admin/player; `server/standalone.py` sets `MEDIA_PROBE=http://127.0.0.1:18098` (`195`) but starts only player/admin/JS worker; neither compose file runs `tools/media-probe.py` (only a host systemd unit, `tools/tvbox-media-probe.service`). Deep/CMS ffprobe checks therefore silently cannot run in the all-in-one image or standalone/desktop builds. On Windows/macOS Docker the `172.17.0.1` gateway assumption is typically wrong. Hardcoded NAS paths break non-NAS installs.
- Fix approach: derive all helper URLs from environment with documented defaults; make media-probe a sidecar/entrypoint-managed process or surface it as an explicit capability with a skip reason; replace hardcoded NAS paths and default hosts with configuration.

**Deep-scan depth and scope caps; probe-unavailable semantics are inconsistent:**
- Issue: `_deep_check_one` inspects only the first home-list item, at most 2 lines x 2 episodes (`max_lines=2`, `max_eps=2`), makes up to four `/api/play` calls with 90-second player timeouts, then runs one ffprobe on the best URL. `start_deepscan` targets only local Python sources (`_player_site`), never CMS/JS/Conflux; it has a 600-second cooldown when no explicit keys and no force, and no stop/cancel flag. `_should_downgrade_probe` (new) correctly avoids downgrading on probe/environment error codes, but `ok-deep`/`pack_config(mode="deep")`/`guide_info` still use `probe_ok is not False` as the filter. With the new `tools/media-probe.py`, an `FFPROBE_NOT_FOUND`, `FFMPEG_TIMEOUT`, or `NETWORK` failure returns `ok=False` and a real `error_code`, so `probe_ok` becomes `False` while tier stays `direct`/`client`; those sources are then excluded from `ok-deep` even though the probe failure was environmental, not a decode failure.
- Files: `admin/admin.py` (`_deep_check_one`, `_should_downgrade_probe`, `start_deepscan`, `pack_config`, `guide_info`, `detection_capabilities`), `tools/media-probe.py` (`probe`, `classify_error`)
- Impact: deep coverage is a small sample of one listing and its first episodes; DASH/JS/CMS sources get no decode-level evidence; ffprobe unavailability is not reported in `detection_capabilities` (which checks player/jsdev/adb readiness only) and can silently remove sources from deep views or silently pass them depending on which failure path fires.
- Fix approach: make line/episode/sample counts configurable; extend deep checks beyond local py; check ffprobe readiness/version and record an explicit `probe_status` (`ok`/`unavailable`/`error`) separate from decode verdicts; make `ok-deep` gating distinguish "no probe" from "decode failed" using `probe_error_code`; add a cancellation flag polled inside the worker.

**HLS verification is single-level and permissive:**
- Issue: `_hls_first_seg` returns the first non-comment line. For a master playlist that line is a variant playlist, not a media segment; both `_stage_check_one` and `_deep_check_one` treat `seg_ok` as `sg["ok"] and len(sg["body"]) > 0`, with no content-type, EXT-M3U, or payload validation. There is no recursion from master to media playlist, no `#EXT-X-MAP` init segment handling, and `_hls_codec` only regexes `CODECS=`. `_media_check_detail` for CMS never inspects HLS segments; it accepts a `#EXTM3U` prefix or a media-like content type. `tools/media-probe.py` runs ffprobe with default probe settings (`-probesize 2000000 -analyzeduration 4000000`) and returns `ok` whenever any video or audio stream exists. DASH manifests are not recognized by `_is_media_ct`/`_media_like`.
- Files: `admin/admin.py` (`_hls_codec`, `_hls_first_seg`, `_media_check_detail`, `_stage_check_one`, `_deep_check_one`, `_is_media_ct`, `_media_like`), `tools/media-probe.py` (`probe`, `extract_metrics`)
- Impact: a master playlist whose variant is reachable but whose segments are all dead still gets `seg_ok=True` and a high deep score; HEVC/Dolby signals present only in variant/media playlists are missed; CMS HLS sources can be marked media-ok on header bytes alone; `.mpd` sources are false negatives.
- Fix approach: implement one recursive HLS validator (master -> variant, max depth and byte cap; first media segment + init segment with source headers; validate status, content type, non-HTML payload; optional ffprobe on the media playlist URL). Parse codecs at both levels and add DASH content types.

**Fragmented, unversioned evidence stores; new probe fields are dropped:**
- Issue: detection and publishing consume many state files with different schemas and producers: `data/engine_probe.json` (`load_engine`), `data/deepscan.json` (`load_deep`), `data/l5_tv.json` (`load_tvverify`/`save_tvverify`), `data/android_playback_verified.json` (`load_l5`/`save_l5`), `data/validation_evidence.json` (`admin/validation_evidence.py`), `data/playback_verified.json`, `data/usability.json`, `data/health.json` (now with `dims`), plus `liveness.json`, `samples.jsonl`, `staging.json`, `retry_queue.json`. None carry a schema version, source revision, or evidence TTL. `load_engine` whitelists fields and `cms_scan` builds a reduced projection, so new `cms_probe` fields (`search_ms`, `detail_ok`, `detail_checked`, `detail_ms`, `detail_transient`, `media_error`, `via_doh`, `doh`) are not persisted through `cms_scan` or returned by `load_engine`; only `start_cms_scan` stores the raw result. `load_l5` and several other loaders return an empty structure on any parse error without warning.
- Files: `admin/admin.py` (`load_engine`, `load_deep`, `load_l5`, `load_tvverify`, `cms_scan` projection, `start_cms_scan`), `admin/health_score.py`, `admin/validation_evidence.py`
- Impact: new evidence (HLS segment detail, decode metrics, DoH results) is lost at serialization boundaries; old evidence never expires; different UIs show contradictory states; debugging requires reading many files.
- Fix approach: define per-evidence-class records (probe/deep/device/L5/health) with `schemaVersion`, `checkedAt`, `sourceRevision`, `verdict`, `attempts[]`; add an adapter layer to read current files; implement TTL/decay and one documented reader API; preserve unknown fields on round-trip and update `cms_scan`/`load_engine` as part of the same change as any new probe field.

**Health score and dimension wiring are partial (new P0-1 work):**
- Issue: `admin/health_score.py` computes an explainable score from `health.json` dims (`search`, `detail`, `play`), but wiring is incomplete. `_record_cms_health` is called only inside `start_cms_scan`; the main quick-check/periodic path `cms_scan` projects a reduced result and never calls it (grep `_record_cms_health` finds only its definition and the `start_cms_scan` call). `tools/media-probe.py` now returns rich metrics (`fps`, `bit_rate`, `width`, `duration`, `error_code`, `elapsed_ms`) and `_deep_check_one` stores `probe_error_code` plus `probe`, but `cms_probe` via `_media_check_detail` drops `via`/`error_code` except `media_error`. `health_score` is display/sort only (`api_library`, `/api/health`, `health_summary`); `unified_status`, promotion, and publishing still ignore it. The new tests exercise `start_cms_scan`, not the `cms_scan`/quick-check path.
- Files: `admin/health_score.py`, `admin/admin.py` (`_record_cms_health`, `cms_scan`, `start_cms_scan`, `health_record_many`, `health_score.evaluate` call sites), `tools/media-probe.py`, `tests/test_health_metrics.py`
- Impact: "healthScore" shown in the library/health API mostly reflects play/legacy counters rather than search/detail outcomes; quick checks and the periodic loop do not improve it; new metrics are lost before they reach storage; operators may trust a score that is disconnected from the published status.
- Fix approach: record dims inside `cms_scan.one` (before projection), carry the new fields through `cms_scan`/`load_engine`, and keep `probe` metrics in deep/CMS evidence; decide and document whether the health score is advisory or feeds `unified_status`/publish policy; add an integration test that goes through `cms_scan`/quick check; implement or remove the `via_doh`/`doh` placeholders.

**Health counters are cumulative and two metrics can diverge:**
- Issue: `health_update` (now internally locked with `HEALTH_LOCK`) increments both the legacy top-level `ok`/`fail` and the `play` dim; `health_record` increments only a dim (for example the FongMi playback test writes `play` and leaves top-level at 0; `tests/test_health_metrics.py:142-160` asserts this). `api_library` shows both `rate` (computed from top-level `ok`/`fail`) and `healthScore` (from dims), so one source can show different rates/scores. The score formula uses all-time weighted counts with a ±18 recency bonus; search/detail latency only records the latest sample, and there is no window/decay. `_status` can return `good` when `play.last_ok >= play.last_fail` and `play.ok > 0` even with many historical fails, and `health_rate` remains unused.
- Files: `admin/admin.py` (`_health_item`, `_health_touch`, `health_update`, `health_record_many`, `health_record`, `api_library`, `health_rate`), `admin/health_score.py` (`evaluate`, `_status`, `normalize`), `tests/test_health_metrics.py`
- Impact: the same source can be `good` by healthScore while `status` is `untested` or `dead` (the test at `tests/test_health_metrics.py:116-126` explicitly expects `healthStatus == good` with `status == untested`); legacy and new metrics disagree; historical outliers dominate forever; migration/backfill semantics are subtle.
- Fix approach: document/derive one primary metric or explicitly label legacy `rate` as historical; backfill/update top-level counters consistently or stop exposing the legacy rate; add a rolling window/decay and per-dimension thresholds; test dual-metric behavior and backfill edge cases.

**Two CMS scan implementations and a stale engine path:**
- Issue: `start_cms_scan` (sequential, updates health/retry/stage and dims) and `cms_scan` (8-thread pool, writes engine file, demotes search-bad, calls `publish`, no health/dims updates) both exist with different side effects. `start_quick_check` and `engine_loop` use `cms_scan`; `/api/check` with `checker=cms` uses `start_cms_scan`; `/api/cms/scan` calls `cms_scan` synchronously in the request thread. The KO-engine path `start_engine_scan` is still wired to `/api/engine/scan`, `/api/retry run`, and default `/api/check`, although `engine_loop` no longer calls it. `/api/retry` ignores each entry's `checker` and always starts the engine scan, so CMS retry entries are retried via the KO engine path.
- Files: `admin/admin.py` (`start_cms_scan`, `cms_scan`, `start_engine_scan`, `engine_loop`, `/api/cms/scan`, `/api/engine/scan`, `/api/retry`, `/api/check` routes)
- Impact: identical sources get different promotion/health outcomes depending on trigger path; retries for CMS entries do nothing in all-in-one deployments without a host engine agent; quick checks never populate search/detail health dims.
- Fix approach: pick one CMS scan engine and one result schema; make all triggers call it via a job queue; either restore the KO engine to the periodic path or remove routes that depend on it; route retry entries by stored `checker`.

**Probe observability is still aggregate-only:**
- Issue: the new media-probe error codes/metrics and CMS `search_ms`/`detail_ms` improve evidence, but detection loops still swallow exceptions (quick-check phases, js/conflux), `_deep_check_one` attempts store booleans/ct but not HTTP status or timing for server/client probes, `_stage_check_one` samples record code/ct for server/client/segment, and `_fetch_head` always returns `"redirects": 0` even though `_RedirectCounter` counts hops (the counter instance is not retained). There is no persistent per-attempt probe log or metrics endpoint.
- Files: `admin/admin.py` (`_fetch_head`, `_RedirectCounter`, `_deep_check_one`, `_stage_check_one`, `start_quick_check`, `record_add`), `tools/media-probe.py`
- Impact: false positives/negatives cannot be triaged from stored evidence; upcoming detection changes cannot be evaluated before/after; no latency or error-class breakdown.
- Fix approach: structured per-attempt probe logs (checker, source key, URL hash, status, content-type, redirects, timing, error code, mode, verdict) with rotation, plus counters for outcomes; propagate the real redirect count; add a diagnostics endpoint.

## Known Bugs

**Deep-scan decode failure is still reported as playable by `unified_status`:**
- Symptoms: `_should_downgrade_probe` now only downgrades on hard media failures, and `_deep_check_one` sets tier `weak` (`能拉到但解不了码`) while leaving `direct_ok=True`; the concrete ffprobe error is now preserved for `weak` (the earlier overwrite with `拉不到媒体（N 次尝试）` was fixed, and `tests/test_deep_probe_rules.py` asserts the concrete error survives). `unified_status` still checks `deep.get("direct_ok") or deep.get("seg_ok")` before consulting tier, so the source is summarized as `ok: 可直接播放` even though `ok-deep` and `pack_config(mode="deep")` exclude tier `weak`. Separately, environment probe failures (`FFPROBE_NOT_FOUND`, `FFMPEG_TIMEOUT`, `NETWORK`) now yield `probe_ok=False` while leaving tier `direct`/`client`; `ok-deep`/`pack_config`/`guide_info` filter on `probe_ok is not False`, so these sources are excluded from deep views even though no decode failure occurred.
- Files: `admin/admin.py` (`_tier_of`, `_should_downgrade_probe`, `_deep_check_one`, `unified_status`, `pack_config`, `guide_info` config builder), `tools/media-probe.py` (`probe`, `classify_error`)
- Trigger: (a) source returns media bytes but ffprobe reports invalid data/no streams/4xx (tier `weak`, `direct_ok=True`) — **Suspected** from code, reproducible with a fake probe result; `tests/test_deep_probe_rules.py` covers the downgrade and error preservation but not the `unified_status` result; (b) ffprobe missing/times out during deep scan — **Suspected**; media-probe tests cover error codes but the `ok-deep` filter interaction is untested.
- Workaround: none in code; operators must inspect deep tier/probe fields instead of health status, and know that `probe_ok=False` may mean "probe unavailable".
- Fix approach: in `unified_status`, evaluate tier `weak` and `probe_error_code` before `direct_ok`/`seg_ok`; split "decode failed" from "probe unavailable" in `ok-deep` filters using `probe_error_code`/`_MEDIA_PROBE_ENV_CODES` (or require `probe_ok is True` when a probe is available); add a `unified_status` test for tier `weak` + `direct_ok=True`.

**Transient upstream failures are misclassified as search-gate failures and trigger auto-demotion:**
- Symptoms: `_cms_transient_exception` treats HTTP 429, text-matching network hints, and `doh_pin.DohError` as transient. `_http_get_bytes` retries 5xx once, but a final HTTP 500/502/503, a 403 anti-bot page, an HTML challenge, a JSON decode error, or a non-dict JSON response is still converted by `_cms_search_probe` into `list_only`. `search_state in ("polluting", "unsearchable", "list_only")` yields `searchbad` in `unified_status` and is treated as quarantine-worthy: `cms_scan` demotes promoted sources and calls `save_cfg`; `start_cms_scan` does the same. Detail failures now record `detail_transient`, but search failures still have no such distinction for non-429 statuses.
- Files: `admin/admin.py` (`is_net_failure`, `_cms_transient_exception`, `_cms_search_probe`, `cms_probe`, `start_cms_scan`, `cms_scan`, `unified_status`)
- Trigger: a CMS endpoint returns a transient 5xx, a 403/Cloudflare challenge, a rate-limit HTML page, or malformed JSON during one scan. **Suspected**; `tests/test_cms_search_gate.py:81-84` confirms `search500` is expected to become `list_only` today.
- Workaround: avoid rapid repeated scans and configure a proxy; but any single transient event can still demote a promoted source.
- Fix approach: add an error taxonomy (HTTP status, challenge/HTML content type, JSON validity, transport vs application) and map 429/5xx/403/challenge to `unknown`/transient; require repeated failures over a time window before demotion; make quarantine reversible with evidence.

**Non-object JSON can kill a CMS scan worker or lose a site:**
- Symptoms: after `_fetch_json`, `cms_probe` assumes a dict for the `ac=list` result and for `ac=detail` (`doc.get("list")`, `doc2.get("list")`) without an `isinstance` guard outside the try blocks. If an endpoint returns a JSON array/string, the first raises `AttributeError`; `cms_scan.one` catches per-site exceptions, but `start_cms_scan` calls `cms_probe` with no per-site guard, so the worker thread exits and remaining targets are never scanned.
- Files: `admin/admin.py` (`cms_probe`, `start_cms_scan.worker`, `cms_scan.one`)
- Trigger: CMS returns valid JSON whose top level is not an object (or `list` is a non-list type) for `ac=list` or `ac=detail`. **Suspected** from code paths.
- Workaround: none; re-run the scan; the site is skipped or recorded as a generic failure.
- Fix approach: validate `isinstance(doc, dict)` and the type of `list` before use; wrap each site scan in `try/except` inside `start_cms_scan.worker` and record a structured error.

**`_media_check_detail` is still permissive for CMS and loses detail in legacy paths:**
- Symptoms: `_media_check_detail` treats any `Content-Type` containing `octet-stream` or `video/` as success without inspecting the body; an anti-hotlink HTML/JSON page served as `application/octet-stream` yields `media_ok=True`. Its head and proxy stages never validate HLS segments; the ffprobe stage now correctly uses `_probe_media` with headers (hardcoded-host bug fixed), but `cms_probe` stores only `media_error` and discards `via`/`probe`/`error_code` from `_media_check_detail`, and the legacy wrapper `_media_check` discards them entirely. `_deep_check_one` and `_stage_check_one` still only validate `#EXTM3U`/content-type at the head stage before scoring HLS.
- Files: `admin/admin.py` (`_media_check_detail`, `_media_check`, `cms_probe`, `_is_media_ct`, `_media_like`, `_deep_check_one`, `_stage_check_one`), `tools/media-probe.py`
- Trigger: CMS play URL returns octet-stream error content (false positive), or needs header-based HLS segment validation that only happens in some paths. **Suspected**; `tests/test_media_check.py` covers the head/ffprobe/error-code branches but not octet-stream body validation or HLS segment checks; the base fixture only covers a `video/mp4` happy path (`tests/test_cms_search_gate.py:42-48`).
- Workaround: rely on deep-scan ffprobe/error-code evidence for the best URL; inspect `media_error`/`probe` fields.
- Fix approach: validate a small body prefix using `_media_like` semantics; store `via`/`error_code`/`probe` from `_media_check_detail` in `cms_probe`; reuse the shared HLS validator; record which stage produced the verdict.

**Monitor auto-rollout can demote auto-promoted sources when the player or network is down:**
- Symptoms: `monitor_once` samples each target with `_stage_check_one`, marks a sample `ok` only when verdict is `dual`, `client302`, or `server`, then auto-demotes any auto-promoted site with `fails > 0`. When the player service is unreachable, `_pj` raises, `_stage_check_one` leaves `verdict="none"` and sets a transport error; every sample becomes a failure, and `streak_of` counts it in `fails`.
- Files: `admin/admin.py` (`monitor_once`, `streak_of`, `read_samples`, `_stage_check_one`, `_pj`)
- Trigger: a monitor tick while the player container is restarting/unreachable or local networking is briefly down. **Suspected** from code; auto-demotion only affects sites with `auto=True`.
- Workaround: disable the monitor task during maintenance or set rollout `auto=false`; manual promoted sites are not auto-demoted.
- Fix approach: distinguish infrastructure failure from source failure in `_stage_check_one` (`infra: true`); exclude infrastructure samples from `samples.jsonl`/streak calculations; require consecutive failures over a grace window before demotion.

**Client-facing admin config endpoints become unreachable when `ADMIN_PASSWORD` is set:**
- Symptoms: `guide_info` advertises `ok-deep`, `ok-android`, and `ok-lab` as `admin + "/api/cfg/ok-..."` links for TVBox clients, and `about_info` does the same. The GET auth gate exempts only `PUB_FILES` and `/arcane.json`, so those `/api/cfg/*` URLs return 401 in password mode. The nginx regex proxies only `tvbox|ok|ok-safe|tgyy|catvod` JSON (`nginx.conf:23-29`), not the `ok-*` admin URLs.
- Files: `admin/admin.py` (`Handler.authed`, `do_GET` auth gate, `guide_info`, `about_info`, config builder routes), `nginx.conf` (`23-29`), `server/nginx.conf` (`11-16`)
- Trigger: set `ADMIN_PASSWORD` and try to load the `ok-android` or `ok-deep` subscription URL in a client. **Confirmed** by routing logic.
- Workaround: leave `ADMIN_PASSWORD` empty (default in both compose files) or put the client behind a credentialed reverse proxy; static `ok-safe.json` remains public.
- Fix approach: add a token/query-based read-only capability for published derived configs, or materialize `ok-android`/`ok-deep` as static files under `www/` like `ok-safe.json`; document the auth implication of each link.

**Dashboard view counts do not match the configs they describe:**
- Symptoms: `builtin_views` counts `ok-deep` as all `tier in ("direct","client") and stage != "rejected"` and `ok-engine` as all `media_ok`, while the actual config builders require `score >= 50`, `probe_ok is not False`, and `stage != "rejected"`. Counts can therefore be higher than the number of sites a client receives. `guide_info` applies the stricter deep filter, `builtin_views` does not.
- Files: `admin/admin.py` (`builtin_views`, `pack_config`, config builder routes for `ok-engine`/`ok-deep`/`ok-android`, `guide_info`)
- Trigger: view dashboard/API view counts when some deep results have score < 50 or `probe_ok=False`, or when rejected engine sources exist. **Confirmed** from differing predicates.
- Workaround: trust the client config/export count or `/api/cfg/ok-deep`; do not rely on dashboard counts.
- Fix approach: compute counts by calling the same filter helper (or build the configs and count their sites) so display and delivery share one predicate.

## Security Considerations

**Admin is unauthenticated by default and Basic auth is weak over plain HTTP:**
- Risk: `ADMIN_PASSWORD` defaults to empty in both compose files (`docker-compose.yml:33`, `docker-compose.allinone.yml:40`), and `authed()` returns True whenever `PASSWORD` is empty. When a password is set, it is checked with a non-constant-time string comparison over Basic auth on plain HTTP; there is no CSRF token, session rotation, or rate limiting. The admin listens on `0.0.0.0` and is mapped to host port 18090.
- Files: `admin/admin.py` (`PASSWORD`, `authed`, `need_auth`, `do_GET`/`do_POST` auth gates), `docker-compose.yml` (`26-33`), `docker-compose.allinone.yml` (`24-40`)
- Current mitigation: documentation warns not to expose to the public internet and suggests `ADMIN_PASSWORD` plus HTTPS behind a reverse proxy (`README.md:279,283-286`); published subscription files are intentionally public; subscription policy adds a view filter.
- Recommendations: keep LAN-only binding by default; set a password in setup guidance or generate one; compare hashes in constant time; require TLS/reverse proxy when `ADMIN_PASSWORD` is set; add CSRF protections for state-changing POSTs; add login-failure throttling.

**Host probe sidecars are unauthenticated SSRF/DoS surfaces:**
- Risk: `tools/media-probe.py` binds `0.0.0.0:18098` with no authentication, accepts an arbitrary `url` plus base64 headers, and starts an `ffprobe` subprocess for every request (`subprocess.run(..., timeout=20)`); the provided systemd unit runs it as `root`. Any LAN user (or any admin-API caller able to trigger media checks) can make the host probe fetch LAN/loopback URLs (SSRF) and spawn concurrent ffprobe processes (resource exhaustion). The service now returns richer metrics/error codes but still has no auth, rate limit, or URL allowlist. `tools/adb-agent.py` exposes shell-level `/site`, `/judge`, `/tvverify`, `/l5` endpoints on the host; `tools/engine-agent.py` is another host service. JS execution runs with `ALLOW_PRIVATE=1` in compose, and README explicitly states JS precheck is not a strong sandbox (`README.md:283`).
- Files: `tools/media-probe.py`, `tools/tvbox-media-probe.service`, `tools/adb-agent.py`, `tools/tvbox-adb-agent.service`, `tools/jsdev/worker.mjs`, `docker-compose.yml` (`82-100`)
- Current mitigation: media-probe is not mapped in either compose file and requires manual host installation; jsdev binds host loopback by default (`docker-compose.yml:97-98`, `docker-compose.allinone.yml:30`).
- Recommendations: bind sidecars to `127.0.0.1` or the Docker bridge only; require a shared token for `/probe`, `/tvverify`, `/judge`; reject private/loopback destinations after DNS resolution (reuse the public-IP check in `admin/source_network.py:93-119`); cap concurrent ffprobe jobs and request size; run as an unprivileged user with filesystem/network namespace limits; never expose these ports to the LAN.

**Detection fetchers allow SSRF and private-target access:**
- Risk: `_fetch_json`, `_media_check_detail`, `_fetch_head`, `_probe_media`, `fetch_url`, `/api/jar/probe`, `/api/sub/test`, `/api/websrc`, and import-from-URL all fetch operator- or source-supplied URLs. `_is_private_host` only string-matches a few IPv4/host patterns; it does not resolve DNS, does not cover IPv6 ULA/link-local, CGNAT, `169.254.0.0/16`, or hostnames resolving to private IPs, and `_fetch_head` follows up to five redirects without re-validating targets. The new `admin/doh_pin.py` pins the socket to whatever A records DoH returns and performs redirect re-resolution without any private/loopback/public-IP check, so wiring it into more detection paths (it is already used for CMS `ac=list` fallback) adds another SSRF path. `admin/source_network.py` implements a much stronger public-address resolve/connect guard (`93-143`) but is not used by detection.
- Files: `admin/admin.py` (`_is_private_host`, `_fetch_head`, `_RedirectCounter`, `_fetch_json`, `_media_check_detail`, `_probe_media`, `fetch_url`), `admin/doh_pin.py` (`doh_resolve`, `_fetch_once`), `admin/source_network.py` (`_public`, `_resolve`, `_connect`)
- Current mitigation: admin is nominally LAN-only and unauthenticated by default; source network check exists as a separate feature; media-probe is expected to be installed manually.
- Recommendations: reuse `source_network` resolve/connect logic (public-IP whitelist, no re-resolution, redirect origin check) for all fetchers that touch source-supplied URLs, including `doh_pin` resolved IPs, or route them through an egress policy; explicitly block loopback/link-local/metadata ranges; log blocked targets.

**Signed media URLs and credentials are persisted in plaintext evidence:**
- Risk: `_deep_check_one` stores the full selected media URL in `data/deepscan.json`, and `engine_probe.json` stores `direct` URLs; `attempts[]` also contains full URLs. The deep/engine HTTP APIs return these records. `validation_evidence.py` deliberately stores only `urlHash`/host (`admin/validation_evidence.py:1-3,59-66`), showing the intended privacy bar, but deep/engine/staging evidence does not follow it. `data/creds.json` stores source credentials in plaintext. `data/` is gitignored, so exposure depends on backups/export/shares.
- Files: `admin/admin.py` (`_deep_check_one`, `save_deep`, `load_engine`, `api/deep`/`api/engine` routes), `admin/validation_evidence.py` (`record_playback`)
- Current mitigation: `_public_import_url` strips userinfo from import URLs in public views; `data/*` is gitignored (`.gitignore`); no public endpoint returns deep/engine evidence without auth (auth gate in `do_GET`).
- Recommendations: store hashed URLs plus host/path metadata in deep/engine evidence, redact signed query strings, restrict evidence APIs, define retention and backup handling, and never include credential-bearing URLs in logs/exports.

**TLS verification is disabled in the checks that feed promotion:**
- Risk: `_fetch_head` and the proxy/media fallback use `_SSL` with `check_hostname=False` and `verify_mode=CERT_NONE`; liveness falls back to `_NO_VERIFY` on certificate errors; the player uses `verify=False`. Deep/stage/CMS media verdicts therefore can be forged by a network MITM, and auto-promotion (`start_cms_scan`, `start_engine_scan`, `start_quick_check`, `monitor_once`) consumes those verdicts.
- Files: `admin/admin.py` (`_SSL`, `_fetch_head`, `_media_check_detail`, `_NO_VERIFY`, `probe_url`, `start_cms_scan`, `start_engine_scan`, `start_quick_check`, `monitor_once`), `player/player.py` (`probe_direct`)
- Current mitigation: liveness classifies certificate problems as "warn" rather than "dead" after an unverified retry; verified TLS is used for `_fetch_json` and `probe_url` first attempts.
- Recommendations: verify certificates by default; allow an explicit per-source insecure mode recorded in evidence; do not let an unverified TLS verdict alone promote a source; store the TLS verification state alongside each verdict.

**Static file handlers use prefix checks without a separator:**
- Risk: `/py/`, `/js/`, `/catpaw/`, and `/assets/` handlers validate `target.startswith(root)`. A sibling path whose name begins with the root name (for example `www-backup`) would pass the prefix test if an escaped path could be produced. Paths are joined after stripping the leading slash, which makes exploitation require such a sibling directory; impact is low but the check is still incorrect.
- Files: `admin/admin.py` (static `/py/`/`/assets/` branches in `do_GET`)
- Current mitigation: nginx serves `/py/` directly in the compose nginx config (`nginx.conf:32-37`); files under `www/py` are only `py_<hash>.py`; no sibling prefixed directories are created by the app.
- Recommendations: replace `startswith(root)` with `os.path.commonpath([root, target]) == root` or `Path.is_relative_to`; normalize and reject `..` components.

## Performance Bottlenecks

**`cms_probe` serial fan-out under worst-case timeouts:**
- Problem: one CMS probe can issue `ac=list` (timeout 15s, plus up to two proxy fallbacks), up to three search requests (15s each), two detail requests (30s each), and up to eight `_media_check_detail` calls (each up to 15s head + about 40s ffprobe + 15s proxy = ~70s worst case). The theoretical worst case is roughly ten minutes for one source before any overhead; `cms_scan` uses an 8-thread pool, so one slow batch can occupy all workers. `_media_check_detail` calls `_probe_media(url, hdr, timeout=max(30, timeout + 25))`, so the ffprobe HTTP wait can reach 40s; the probe service itself runs ffprobe with a default 20s timeout.
- Files: `admin/admin.py` (`_fetch_json`, `_media_check_detail`, `cms_probe`, `cms_scan`), `tools/media-probe.py` (`probe`)
- Cause: sequential stages, no overall per-source deadline, no per-stage retry budget, no caching or deduplication of media URLs across sources/rounds, and ffprobe calls even when the probe service is absent (unless media-probe returns quickly).
- Improvement path: enforce a per-source deadline/budget; shorten or make ffprobe timeouts configurable; run search/detail/media in parallel where independent; deduplicate candidate URLs; check `MEDIA_PROBE` health before running ffprobe; return partial results instead of blocking the whole probe.

**Deep checks multiply player and ffprobe timeouts:**
- Problem: `_deep_check_one` makes up to four `/api/play` calls at 90s each, two `_fetch_head` calls per attempt (18s each by default), an optional HLS segment fetch, then one `_probe_media` (default 30s), with only 4-6 workers. A single slow player or source can take several minutes; `start_quick_check` waits on the whole deep batch with a polling loop. The `/api/check/quick` handler returns immediately, but `/api/cms/scan` invokes `cms_scan` synchronously in the request thread, tying up an HTTP thread for the full scan.
- Files: `admin/admin.py` (`_deep_check_one`, `start_deepscan`, `start_quick_check`, `/api/cms/scan` route, `_pj`)
- Cause: unbounded sequential operations per source, fixed small sample sizes, no per-item cancellation, synchronous route for the full CMS scan.
- Improvement path: per-call timeout budgets tied to a per-source deadline; parallelize independent line/episode probes (bounded); expose `cms_scan` as an async job; add cancellation checks in loops; degrade gracefully on player timeouts with a distinct infra error.

**Write amplification and fsync on every result:**
- Problem: `start_deepscan` rewrites the entire growing `deepscan.json` with fsync after each source while holding `LOCK`; `start_cms_scan` rewrites the whole engine file per source; `health_update`/`health_record_many` rewrite `health.json` with fsync per result (and `_record_cms_health` adds an extra health write per CMS source); each stage change calls `save_cfg` -> `publish`, rewriting published configs, snapshots, and CatPaw output. For ~200 sources this is O(n^2) serialized disk work and blocks request handlers that need `LOCK`.
- Files: `admin/admin.py` (`start_deepscan`, `start_cms_scan`, `save_deep`, `health_update`, `health_record_many`, `_record_cms_health`, `save_cfg`, `publish`, `atomic_write`)
- Cause: per-item full-file atomic writes and config rebuilds inside the per-result loop, with a single process-wide lock.
- Improvement path: batch state writes at the end of a scan (or every N results), append-only JSONL for per-result events, separate locks per state file, debounce `publish()`; avoid fsync for derived evidence or batch it.

**Monitor reads the whole sample log for every tick and scans it per target:**
- Problem: `read_samples` reads the entire `samples.jsonl` into memory and only then slices the last 6000 lines; the file is append-only and never rotated. `streak_of` iterates all loaded samples for each target, making each monitor tick O(targets x samples) plus full-file read.
- Files: `admin/admin.py` (`append_samples`, `read_samples`, `streak_of`, `monitor_once`)
- Cause: unbounded log growth with no rotation/index and repeated full reads.
- Improvement path: rotate/size-cap `samples.jsonl`; read only the tail or maintain a per-key daily summary; compute streaks from that summary.

**Health and view builders reload all evidence files on every request:**
- Problem: `health_summary` loads engine, deep, TV, Conflux, multinode, validation evidence, and health plus config on every call; `builtin_views` loads config/engine/deep/L5; `guide_info` loads config/deep/L5 again. No response cache or mtime check; the UI polls these endpoints. Health score evaluation and `hcounts` add per-site work on top.
- Files: `admin/admin.py` (`health_summary`, `builtin_views`, `guide_info`, `health_score.evaluate` call sites)
- Cause: per-request full-file JSON parsing and per-site recomputation with no caching layer.
- Improvement path: cache parsed state keyed by file mtimes and invalidate on write; build a single summary snapshot at scan completion; batch UI polling.

## Fragile Areas

**`unified_status` heuristic state machine and divergent metrics:**
- Files: `admin/admin.py` (`unified_status`, `is_net_failure`, `_deep_check_one`, `_should_downgrade_probe`), `admin/health_score.py` (`evaluate`, `_status`)
- Why fragile: status precedence mixes evidence types with string heuristics (`is_net_failure` substring list includes broad tokens like `connection`), and some branches are inverted by ordering (deep `direct_ok` beats tier `weak`). `unified_status` receives `tv` from `l5_tv.json` (ADB) while `health_summary` shows L5 manual evidence and healthScore separately; one display row combines `status`, `healthStatus`, `playbackOk`, and `tv` from different stores that can disagree (new test explicitly expects `healthStatus == good` with `status == untested`).
- Safe modification: add table-driven tests for every (engine, deep, tv, health) combination before changing precedence; introduce explicit `infra_error`, `decode_ok`, `search_verdict`, and evidence-source fields rather than inferring from free-text error strings; define one documented status policy.
- Test coverage: only a handful of cases in `tests/test_cms_search_gate.py:117-124`; new `tests/test_health_metrics.py` asserts current divergence but does not test the deep-tier/status matrix.

**Evidence-file corruption and silent reset:**
- Files: `admin/admin.py` (`load_l5`, `load_deep`, `load_tvverify`, `load_engine_raw`, `load_health`, `atomic_write`), `admin/validation_evidence.py` (`load`, `save`)
- Why fragile: loaders catch every exception and return empty/default state; a truncated or malformed state file temporarily erases prior evidence, and the next scan overwrites it. `atomic_write` uses a fixed `path + ".tmp"` name, so any writer outside the expected lock can collide on the temp file (for example a future async caller of `save_l5` or `health_record_many`). New health dimensions are backfilled in `_health_item` and in `health_score.normalize`; the two backfill paths can disagree if one is changed without the other.
- Safe modification: validate loaded structure and log/keep a backup of rejected files; use unique temp names (`tempfile.mkstemp` + `os.replace`, as `validation_evidence.py` already does); keep legacy mapping in one function; add tests for corrupt/partial files.
- Test coverage: `tests/test_validation_evidence.py` covers corrupt validation evidence; `tests/test_health_metrics.py` covers legacy backfill for `health_update` only; no equivalent tests for `health.json` dims corruption, `deepscan.json`, `engine_probe.json`, `l5_tv.json`, or `android_playback_verified.json`.

**In-memory scan orchestration and overlapping triggers:**
- Files: `admin/admin.py` (`ENGSCAN`, `DEEP`, `QUICK`, `TVVERIFY`, `STAGE`, `LIVE_STATE`, `start_quick_check`, `start_cms_scan`, `cms_scan`, `engine_loop`)
- Why fragile: running flags live in process memory; state is lost on restart; only some entry points share locks. `cms_scan` has no mutual exclusion, so `engine_loop`, quick check, and manual `/api/cms/scan` or `/api/check` can overlap; `start_quick_check` polls `while DEEP["running"]`/`while TVVERIFY["running"]` with no timeout; `/api/engine/scan/stop` only sets the old `ENGSCAN` stop flag and does not stop `cms_scan`, deep, or quick checks.
- Safe modification: introduce one job manager with per-checker locks and cancellation; persist only results (not in-progress state); have quick check wait on futures/events with deadlines instead of polling globals.
- Test coverage: no tests for concurrent scans, stop/cancel, or restart behavior.

**Evidence schema drift across serialization boundaries:**
- Files: `admin/admin.py` (`cms_probe`, `engine_probe_one`, `cms_scan`, `start_cms_scan`, `load_engine`, `load_deep`, `health_summary`, `_record_cms_health`), `admin/health_score.py`
- Why fragile: `cms_probe` returns a full dict, `engine_probe_one` reports a subset (and drops new `search_*`/detail fields on the KO-engine fallback path), `start_cms_scan` stores the raw dict, and `cms_scan` reconstructs a third shape; `load_engine` then whitelists a fourth shape. Adding a field to one producer without updating all adapters loses it. `health.json` has legacy top-level counters plus `dims`, and the two metrics are updated unevenly. `engine_probe.json` records from older versions may contain only a subset.
- Safe modification: centralize conversion in one `normalize_probe_result()` used by all producers/readers; add round-trip tests when adding fields; keep legacy field defaults; update `cms_scan` and `load_engine` in the same change as new probe fields.
- Test coverage: `tests/test_cms_search_gate.py` checks `load_engine` field preservation only for existing fields; `tests/test_health_metrics.py` covers `start_cms_scan` dimensions, not `cms_scan`; no test for `engine_probe_one` projections.

**Deployment-topology drift (host sidecars assumed but not launched):**
- Files: `server/entrypoint.sh` (`26-40`), `server/standalone.py` (`180-220,265`), `docker-compose.allinone.yml` (`24-52`), `docker-compose.yml`, `tools/tvbox-media-probe.service`, `tools/tvbox-engine-agent.service`, `tools/tvbox-adb-agent.service`, `admin/runtime_checks.py` (`detect`), `admin/admin.py` (`detection_capabilities`)
- Why fragile: detection features are conditional on separately installed host services (media probe, engine agent, adb agent) whose URLs default to Docker-bridge addresses. `detection_capabilities` hardcodes several capability booleans to `True` (`admin/runtime_checks.py:42-43`) and checks only player/jsdev/adb readiness; media-probe health/version is never checked. `server/standalone.py` sets `MEDIA_PROBE` to localhost without launching it (`195`). The same source behaves differently across Docker, all-in-one, standalone, desktop, and Android, and the reason is not reported in UI unless the skipped list is inspected.
- Safe modification: add a readiness/version probe for each sidecar and expose it in capabilities; derive defaults per runtime kind (`update_runtime`); make missing ffprobe an explicit evidence state; add a smoke test per deployment mode.
- Test coverage: `tests/test_allinone_deploy.py` checks compose/entrypoint shape; no test asserts that required sidecars are started or that `MEDIA_PROBE` points at a launched service.

**`vod_play_url` parsing edge cases:**
- Files: `admin/admin.py` (`cms_probe`)
- Why fragile: URLs are extracted with `seg.rsplit("$", 1)[1]`, so a media URL containing `$` (common in signed/tokenized query strings) is truncated at the last `$`. Splitting by `$$` and `#` also assumes the classic Apple CMS format and ignores separator lines used by some providers.
- Safe modification: parse from the known `name$url` split using the first `$` after a non-URL label, or detect URL start (`http`) and take the remainder; add fixtures for signed URLs containing `$`, `#`, and multi-line play lists.
- Test coverage: mock fixtures use `第1集$http://...` only (`tests/test_cms_search_gate.py:48`); no `$`-in-URL or multi-line case.

## Scaling Limits

**Fixed scan concurrency and per-scan caps:**
- Current capacity: `cms_scan` 8 workers, `start_deepscan` default 4 / quick check 6, liveness 10, JS scan capped at 60 sources (`js_scan` truncates `uniq[:60]`), quick-check deep targets capped at 200, TV verify capped at 40 keys with `max_tv` default 6, stage check keys capped at 60 (`start_stage_check`). Deep sample depth is 2 lines x 2 episodes (`_deep_check_one`).
- Limit: across ~200 sources each scan re-fetches every source; a slow CMS batch occupies all 8 workers; deep/quick path waits on player and ffprobe; larger libraries linearly increase wall time and false timeouts, which feed auto-demotion heuristics.
- Scaling path: persistent job queue with per-checker worker pools and priority; incremental/resume-by-staleness scheduling; per-source time budgets and jittered TTLs; cached DNS/TLS sessions; split CMS/JS/deep workers.

**Process-local job state and lack of persistence:**
- Current capacity: `ENGSCAN`, `DEEP`, `QUICK`, `TVVERIFY`, `STAGE`, `LIVE_STATE`, `MULTI` are module globals. In-progress results are not checkpointed; only completed result files persist.
- Limit: restart or crash loses progress and stop state; two admin instances (for example desktop + Docker pointed at the same data) can overwrite each other's evidence; long scans cannot resume.
- Scaling path: persist job records and per-item completion markers in `data/`; single-writer lock file; resume scans skipping fresh items; expose job status through a stable API.

**Unbounded growth of evidence and sample files:**
- Current capacity: `samples.jsonl` grows forever and is read fully per monitor tick; `deepscan.json` keeps `attempts[]` with full URLs; `engine_probe.json`, `health.json`, `staging.json` accumulate keys; no compaction or retention policy.
- Limit: read/write latency and disk use grow with history; `read_samples` memory grows linearly; stale entries remain in evidence forever and can re-enter views.
- Scaling path: retention windows for attempts/samples; periodic compaction removing superseded records; separate summary files; store only hashes/metadata for old attempts.

**Admin HTTP server threading and synchronous scans:**
- Current capacity: `ThreadingHTTPServer` spawns a thread per request; `/api/cms/scan` performs the whole CMS scan in the request thread; other scan routes return async flags. `MAX_BODY` is 64 MiB; ZIP/TAR imports read entries into memory within that cap.
- Limit: a long synchronous CMS request pins one thread and can hit browser/proxy timeouts; many concurrent admin API calls plus scans contend on the single `LOCK` and disk; uploads up to 64 MiB per request can pressure memory.
- Scaling path: make all scan routes async jobs; stream/limit archive extraction by entry count and total size; separate read-only status endpoints from write locks.

## Dependencies at Risk

**`ffprobe` / media-probe host service:**
- Risk: `ffprobe` is not installed in the all-in-one Docker image (`server/Dockerfile:17-20` installs nginx/curl/ca-certificates/tzdata only) and is not started by entrypoint or standalone. It is an optional host systemd unit (`tools/tvbox-media-probe.service:1-14`), addressed through `MEDIA_PROBE` whose default is `http://172.17.0.1:18098`. There is no version or availability check in detection capabilities. The new `tools/media-probe.py` exposes `FFPROBE_NOT_FOUND`/`FFMPEG_TIMEOUT` error codes, but the admin side does not yet distinguish those environmental failures consistently in filters.
- Impact: ffprobe-based decode evidence is absent on most deployment modes; `probe_ok=False` environment failures can silently exclude sources from `ok-deep`; "decodable" claims can be unverified.
- Migration plan: bundle `ffmpeg`/`ffprobe` in the server image or provide an optional sidecar; add `/health` + version checks to `detection_capabilities`; treat probe-unavailable as an explicit state with UI visibility; remove the 172.17.0.1 default.

**Host-side agents and third-party endpoints:**
- Risk: detection/tests depend on `ADB_AGENT` 18099, `ENGINE_BASE` 18101 (KO engine), `PARSE_BRIDGE` 18092, JS worker 18097, external `api.globalping.io`, GitHub/jsDelivr release endpoints, the libretv/Conflux catalogs on GitHub Pages, and the DoH endpoints `doh.pub`/`cloudflare-dns.com` (`admin/doh_pin.py`). The KO engine integration is documented against a separate KO影视 package (`部署说明.md:933-977`) whose API may change; host agents have hardcoded NAS paths (`tools/adb-agent.py:20,322,347`).
- Impact: feature availability and scan outcomes depend on external services and host-installed agents; external catalog format changes break import/baseline tests; network restrictions silently disable JS/Conflux/tvverify.
- Migration plan: make every external base URL configurable; add graceful degradation and explicit skipped reasons; pin/mirror catalog snapshots; replace hardcoded NAS paths with env/config.

**Python dependency ranges are unpinned; runtime versions differ between CI and image:**
- Risk: `player/requirements.txt` uses only lower bounds (`requests>=2.31`, `urllib3>=2.0`, `pycryptodome>=3.19`, `beautifulsoup4>=4.12`, `lxml>=5.0`, `cryptography>=42.0`, `pillow>=10.0`, `cssselect>=1.2`, `pyquery>=2.0`, `paramiko>=3.4`) with no lockfile; `server/Dockerfile:25-26` installs latest at build time; tests run Python 3.11 and Node 24 (`.github/workflows/tests.yml:20,25`), the image is Python 3.12 (`server/Dockerfile:5-7`) and Node 22 (`server/Dockerfile:5`).
- Impact: builds are not reproducible; a breaking dependency release can break player/source execution without a code change; CI does not match the production runtime.
- Migration plan: pin exact versions with hashes or a lockfile; add a CI job on Python 3.12 that builds the Docker image; align Node versions between tests and image.

**Vendored front-end JS and unbundled Node runtime:**
- Risk: `admin/hls.min.js` (415 KB) and `admin/qrcode.js` are vendored with no version metadata or update process; `tools/jsdev/` has a `package.json` but no lockfile in the repo, and the bundled Node binary is gitignored (`tools/jsdev/node`, `tools/jsdev/node.exe`).
- Impact: browser playback behavior and JS precheck behavior can drift from expected versions; a missing Node runtime silently disables JS/Conflux detection (`/api/js/scan` returns 503; `js_scan` returns skipped).
- Migration plan: record vendored library versions and update steps; add a lockfile or pinned dev dependencies for jsdev; surface Node availability in capabilities/UI.

## Missing Critical Features

**L5 evidence lifecycle is not automated or enforced:**
- Problem: `android_playback_verified.json` is written only by the manual POST endpoint `api_l5`; accepted statuses are `ok`, `black`, `nodep`, `parse`, `net`, but only `ok` is ever read. No code writes L5 evidence automatically from ADB tvverify (which writes a separate `data/l5_tv.json`) or from the FongMi local playback test (which writes `data/validation_evidence.json` and now also increments the `play` health dim). L5 records have no TTL, no URL/evidence hash, and no source revision, and L5 is not consulted by `published_cfg`, `unified_status`, `health_summary`, or quick-check promotion.
- Blocks: maintaining a trustworthy "实机版" (`ok-android`) view automatically; using negative L5 verdicts to suppress known-bad sources; comparing L5 with server/ADB/device evidence; detecting when a source changed after its last real-device pass.
- Build direction: consolidate L5/ADB/validation evidence into one device-evidence store with TTL, revision, and verdict; add a reconciler that expires/requeues stale records; define how L5 affects status and publishing; schedule periodic re-verification.

**DoH exists only as a CMS JSON fallback; IPv6 and transport-level evidence remain missing:**
- Problem: `admin/doh_pin.py` now provides DoH A-record resolution, pinned HTTP(S) connections, redirect re-resolution, gzip, and Content-Length checks, and `cms_probe` uses it as a list/search/detail fallback recording `via_doh`/`doh`. It is IPv4-only (`type=A`, no AAAA), hardcodes `doh.pub` and `cloudflare-dns.com`, and performs its DoH lookups via `urlopen` with system DNS; it is not used for media/stage/deep probes. Per-attempt DNS/TLS/connect timing is still not recorded (unlike `admin/source_network.py:103-187`), and failure classification still leans on substring matching in `is_net_failure`. There is no IPv6 preference/fallback or SNI/ALPN diagnostics.
- Blocks: verifying whether a source is truly unreachable or blocked in ISP-filtered/geo-restricted networks beyond the CMS list case; explaining "NAS fails, TV works" for media; deciding whether to proxy or switch DNS; IPv6-only sources.
- Build direction: wire the DoH/pinned transport (with AAAA, configurable endpoints, and a private-IP guard) into media/stage/deep probes as a network-class fallback; add a transport probe stage with DNS, TCP connect, TLS handshake, and HTTP status/timing; feed the chosen resolver/IP/TLS state into `unified_status` and evidence instead of text heuristics.

**Retry/backoff covers only JSON fetches; no circuit breaker or per-source budget:**
- Problem: `_http_get_bytes` now retries once by default for 408/429/5xx/connection/timeout/truncation with capped backoff and `Retry-After` handling, and `test_fetch_resilience.py` covers this. But `_fetch_head`, `_media_check_detail`, deep/stage probes, HLS segment fetches, and `fetch_json_proxy` have no retry/backoff; there is no per-host circuit breaker, domain concurrency limit, or per-source request budget, so the new retries can amplify load inside `cms_probe` (list + up to three search + two detail + up to eight media checks).
- Blocks: reliable results when CDNs rate-limit or flap; reducing false "dead"/"searchbad" verdicts; protecting targets from scan storms (deployment docs already note that repeated deep scans reduce `direct` from 48 to 37; `部署说明.md:911-929`).
- Build direction: extend retry/backoff consistently (with jitter) and add a per-host circuit breaker plus per-domain concurrency limits; enforce a per-source request/time budget; classify transient vs permanent; do not let retries convert a 5xx into a false `searchbad`.

**No HLS multi-level validation, DASH support, or decode matrix:**
- Problem: HLS checks stop at one playlist level and one first-segment fetch; there is no handling of master variants, init segments, audio/subtitle renditions, `EXT-X-KEY`, or DASH `.mpd`; ffprobe results are now richer in `tools/media-probe.py` (video/audio/width/height/fps/bitrate/duration/streams) and `_deep_check_one` stores `probe` + `probe_error_code`, but `cms_probe` discards most of that detail and the deep probe still targets a single URL once. Media-probe has no configurable probesize/analyzeduration policy.
- Blocks: reliable classification of HLS sources that are "server pullable" but unplayable on Android/TV; identifying HEVC/Dolby compatibility; supporting DASH sources.
- Build direction: shared HLS/DASH validator that selects representative variants/renditions, validates init + first media segment with source headers, records codec/height/duration and decode result; make ffprobe parameters configurable; record per-rendition evidence.

**No cancellation/stop coverage for most scans and no structured job status:**
- Problem: only the legacy engine scan exposes a stop flag (`/api/engine/scan/stop`); `cms_scan`, `start_cms_scan`, `start_deepscan`, and the quick-check deep/tv/js phases have no stop path (`DEEP`, `TVVERIFY`, `STAGE` have no stop flag; `QUICK` has `stop` but check loops do not honor it). Long scans cannot be aborted from the UI.
- Blocks: recovering from a scan that is hitting rate limits or a hung host; freeing worker resources during maintenance; safely changing thresholds mid-scan.
- Build direction: a unified job controller with cooperative cancellation checked between stages/items; expose stop endpoints for every job; report current item and elapsed time; make stopping leave prior results intact.

**Effective evidence is not unified for publishing decisions:**
- Problem: `published_cfg` mode `playable` uses only `data/playback_verified.json` keys; `promoted` sources bypass that whitelist; `ok-deep`/`ok-engine`/`ok-android` are separate config views with separate filters; `validation_evidence` device playback is displayed in `health_summary` but not used by `unified_status` or promotion; `health_score` is display/sort only; `samples.jsonl` streak evidence is used only by monitor auto-rollout. There is no single, documented evidence policy that combines server, deep, device, health, and time-decayed evidence into publish decisions.
- Blocks: consistent "what is playable and trusted" semantics across UI, `ok.json`, `ok-deep`, `ok-android`, and auto-promotion; explaining why a source shows `ok` yet is absent from a view or has a different health score; safely increasing automation.
- Build direction: define a versioned evidence policy per view (which checks, thresholds, TTL, required positive/negative evidence); derive all views and statuses from it; keep legacy files readable during migration.

## Test Coverage Gaps

**Deep scan, stage check, tiering, and decode-downgrade logic are only partially tested:**
- What is not tested: `tests/test_deep_probe_rules.py` now covers `_should_downgrade_probe` hard/env codes and `_deep_check_one` with mocked player/head/probe (hard failure to `weak`, timeout/unavailable keep `direct`, concrete error preserved); `tests/test_media_probe_service.py` covers media-probe parsing/classification. Still untested: `_stage_check_one`, `_tier_of` combinations beyond those fixtures, `unified_status` for `weak` + `direct_ok=True` (still `ok`), the `ok-deep`/`pack_config` filter excluding environment `probe_ok=False` while tier stays `direct`, and `monitor_once` interactions.
- Files: `admin/admin.py` (`_tier_of`, `_should_downgrade_probe`, `_deep_check_one`, `_stage_check_one`, `unified_status`, `pack_config`); tests: `tests/test_deep_probe_rules.py`, `tests/test_media_probe_service.py`, `tests/test_health_metrics.py`, `tests/test_cms_search_gate.py`
- Risk: the Known Bugs above (weak tier still `ok`, env probe failure excluded from `ok-deep`, infra failure counted as source failure) can regress silently; deep evidence drives `ok-deep` and auto-rollout.
- Priority: High

**HLS helpers and non-happy media paths are only partially tested:**
- What is not tested: `tests/test_media_check.py` now covers `_media_check_detail` head fast path, ffprobe branch, error-code propagation, unreachable probe, and CMS `media_error`; `tests/test_deep_probe_rules.py` exercises `_deep_check_one` with a minimal playlist body. Still untested: `_hls_codec`/`_hls_first_seg` master-to-variant recursion, real segment payload/type validation, source-header propagation to HLS segments, `_media_check_detail` proxy fallback, octet-stream false positives, and `DASH` handling. `tests/test_media_probe_service.py` mocks `subprocess.run`; no fixture exercises a real multi-level HLS HTTP server.
- Risk: HLS false positives/negatives and header-related regressions can ship unnoticed; HLS is the dominant format for many sources.
- Priority: High

**CMS fetcher robustness is incompletely tested:**
- What is not tested: `tests/test_fetch_resilience.py` covers `_fetch_json` gzip, 429/500 retry, 404 no-retry, Retry-After cap, truncation, and timeout; `tests/test_health_metrics.py` covers timing/detail fields on the happy path; `tests/test_media_check.py` covers `media_error` propagation; `tests/test_doh_pin.py` covers DoH resolve/pin/redirect re-resolution/gzip/redirect limit/non-200/disabled/parse filtering; `tests/test_cms_doh_fallback.py` covers DoH fallback for list/search/detail, empty list, DoH failure semantics, HTTP 500 not using DoH, and network-failure classification. Still untested: `fetch_json_proxy` gzip/retry, IPv6/AAAA and private-IP-target behavior for DoH (not implemented), non-dict JSON crashes in `cms_probe`, GBK/non-UTF-8 JSON, HTTP 403/challenge classification, `_fetch_head` gzip/redirect counts, malformed `vod_play_url` with `$`/multi-line data, and proxy-only source cases.
- Files: `admin/admin.py` (`_http_get_bytes`, `_fetch_json`, `_cms_search_probe`, `cms_probe`, `_fetch_head`), `admin/doh_pin.py`; `tests/test_cms_search_gate.py`, `tests/test_fetch_resilience.py`, `tests/test_health_metrics.py`, `tests/test_media_check.py`, `tests/test_doh_pin.py`, `tests/test_cms_doh_fallback.py`
- Risk: transient errors still trigger quarantine; real-world CMS quirks (encoding, JSON shape) are discovered only in production.
- Priority: High

**`unified_status` / `health_summary` / health-score cross-store matrix is untested:**
- What is not tested: deep `direct_ok` + tier `weak`, `probe_ok=False` + tier direct, engine infra, net failure branches, Conflux/multinode overrides, `searchbad` precedence, rejected stage handling, counts, playback evidence fields, and the interaction between `status`, `healthStatus`, `rate`, and dims. `tests/test_cms_search_gate.py:117-124` covers only search states + media_ok; `tests/test_source_evidence_api.py` covers one playback case; `tests/test_health_metrics.py` asserts one divergent case (good healthScore with untested status) but does not assert the policy.
- Files: `admin/admin.py` (`unified_status`, `health_summary`, `api_library`), `admin/health_score.py`; tests above
- Risk: status regressions directly reach the UI and auto-promotion; contradictions between dashboard and config views go undetected.
- Priority: High

**Monitor/rollout and auto-promotion/demotion are untested:**
- What is not tested: `monitor_once`, `streak_of`, `read_samples`, auto-promote/auto-demote rules, infra-failure sampling, and the `samples.jsonl` window logic.
- Files: `admin/admin.py` (`append_samples`, `read_samples`, `streak_of`, `monitor_once`); no dedicated tests under `tests/`.
- Risk: the suspected player-outage demotion bug could silently demote many auto-promoted sources; changes to sampling cadence could break promotion semantics.
- Priority: High

**L5/device playback endpoints and config filtering are untested:**
- What is not tested: `api_l5` validation/statuses, L5 TTL/lifecycle (none exists), `ok-android` config filtering, `ok-engine`/`ok-deep`/`ok-lab` filters and counts, `published_cfg` mode `playable`, and the auth gate for `/api/cfg/ok-*` in password mode.
- Files: `admin/admin.py` (`api_l5`, config builder routes, `published_cfg`, `builtin_views`, `guide_info`, `do_GET` auth gate); `tests/test_validation_evidence.py` covers only the hashed evidence store; `tests/test_health_metrics.py` covers the FongMi test writing a `play` dim but not the manual L5 store.
- Risk: stale L5 entries continue to be served; auth-mode regressions break client links; count/filter mismatches persist.
- Priority: Medium

**Scan concurrency, `start_cms_scan` side effects, and retry routing are untested:**
- What is not tested: concurrent `cms_scan`/`start_cms_scan` calls, worker exception handling for malformed JSON, stage/health mutations in `start_cms_scan`, `/api/retry` checker routing, and `publish()` write amplification. `tests/test_health_metrics.py:98-114` is named `test_cms_scan_wires_dimensions` but calls `start_cms_scan` with a mocked `cms_probe`, so the actual `cms_scan`/quick-check path is still uncovered.
- Files: `admin/admin.py` (`start_cms_scan`, `cms_scan`, `/api/retry`, `/api/cms/scan`, `publish`); `tests/test_health_metrics.py`
- Risk: thread death leaves partial scans; retry queue silently does nothing in all-in-one; concurrent scans overwrite newer evidence; health dims are missing after normal quick checks.
- Priority: Medium

**Deployment/runtime capability tests are missing:**
- What is not tested: whether media-probe/engine/adb sidecars are started or reachable in each deployment mode, whether hardcoded `172.17.0.1`/NAS paths are configurable, and whether `detection_capabilities` reflects ffprobe readiness. Existing deploy tests inspect compose/entrypoint text (`tests/test_allinone_deploy.py`); runtime checks cover basic helpers (`tests/test_runtime_checks.py`); `tests/test_media_probe_service.py` tests pure phone functions, not service startup or auth.
- Files: `server/entrypoint.sh`, `server/standalone.py`, `docker-compose*.yml`, `tools/*.service`, `admin/runtime_checks.py`, `admin/admin.py` (`detection_capabilities`); `tests/test_allinone_deploy.py`, `tests/test_runtime_checks.py`, `tests/test_media_probe_service.py`
- Risk: detection features pass unit tests while being inoperable (or stalling on unreachable hosts) in shipped all-in-one and standalone builds.
- Priority: Medium

**CI does not exercise detection network paths across a runtime matrix:**
- What is not tested: CI runs `python -B -m unittest discover -s tests -p "test*.py" -v` on `ubuntu-latest` with Python 3.11 and Node 24 (`.github/workflows/tests.yml:15-31`), plus a browser smoke job (`34-50`) and JS syntax checks (`52-61`); it does not run Docker build/runtime tests, Windows/macOS standalone tests, or a Python 3.12 job matching `server/Dockerfile`.
- Files: `.github/workflows/tests.yml`, `server/Dockerfile`, `server/standalone.py`
- Risk: platform-dependent hardcoded paths/endpoints (Windows `172.17.0.1` behavior, NAS-only paths, missing ffprobe) escape CI; dependency drift between Python 3.11 tests and 3.12 image is unverified.
- Priority: Medium

**Priority order for remaining detection improvements (derived from the above and the in-flight changes):**
1. Reconcile evidence semantics: `unified_status` still returns `ok` for tier `weak` plus `direct_ok`/`seg_ok`; `ok-deep`/`pack_config`/`guide_info` filter on `probe_ok is not False` and therefore exclude environment probe failures whose `error_code` is in `_MEDIA_PROBE_ENV_CODES`; align filters with `probe_error_code` (`admin/admin.py`, `tools/media-probe.py`).
2. Extend the new transport to all probes: reuse `_http_get_bytes`/DoH (with AAAA, charset handling, proxy awareness, private-IP guards) for `_fetch_head`, media checks, stage/deep, and `fetch_json_proxy`; record `via`/attempts/redirects; enforce a per-source request budget (`admin/admin.py`, `admin/doh_pin.py`).
3. Build a real HLS/DASH validator and carry `_media_check_detail`/deep probe detail into CMS/deep evidence; validate segments with source headers (`admin/admin.py`, `tools/media-probe.py`).
4. Classify transient/search failures before any auto-demotion; exclude infrastructure samples from rollout; add retry/circuit breaker (`admin/admin.py`).
5. Finish health-score wiring through `cms_scan` and decide its relationship to `unified_status`/publishing; keep top-level `rate` and dims consistent (`admin/health_score.py`, `admin/admin.py`).
6. Add fixture-server tests for real multi-level HLS, CMS encoding/transient cases, the deep↔status matrix, and per-runtime-mode deployment smoke tests (`tests/`); unit fixtures for deep probe rules, media check, media probe service, and health score now exist.
7. Unify evidence schema and L5 lifecycle, then add TTL/expiry and a reconciler (`admin/admin.py`, `admin/validation_evidence.py`).

---

*Concerns audit: 2026-12-29*
