---
phase: 07-p1-android
plan: 01
status: passed
verified: 2026-12-30
---

# Phase 7 Verification

- Full unit suite: `Ran 450 tests ... OK` (local Edge available, includes P0/P1 browser tests).
- P1 browser: `test_responsive_p1_ui.py` — 5 tests OK; P0 browser: 3 tests OK; preset browser: 4 tests OK.
- Full `stage_mobile_smoke.py` (Edge local) — passed (TV D-pad, cold JS, 320–1280 status grid and Android/Docker smoke).
- Real-page P1 probe (390/599/600/768/769/834/839/840/1024/1280/1440 × dashboard/settings/help): no pageerrors, no page-level horizontal scroll; 600–839 Rail 64, ≥840 sidebar 208 (Apple 260 @1280); settings 2-col @834/1024, single @840; help table fits @834/1024.
- All-route P1 audit (600/768/769/834/839/840/1024/1280; classic + Apple samples; 10 routes = 100 loads): 0 horizontal overflow, 0 pageerrors; modes as designed.
- Screenshots visually checked: 600/834 Rail, 834 Apple Rail, 840 sidebar, 834/1024 settings, 834 help, 1280 help.
- CI (push `1dd41e6`): Unit Tests success — browser-smoke ran P0 3 tests + P1 5 tests + full stage/TV smoke on Ubuntu bundled Chromium; python-tests success; Build Server Image success; Build Android App (workflow_dispatch) success.
- Deployment: fnOS image updated; `/app` returns `?v=20261230q`, `theme-color` + `nav-auto-rail` present; `layout.css` 200 (14999B, nav-auto-rail), `pages.css` 200 (39874B, `@container page` + help-table 640), `theme.js` 200 (2817B); browser probe available=true.
- HK1: P1 APK downloaded from run 52683009597, `adb install -r` success, MainActivity launched. System-bar theme sync compiled and installed; visual theme switch on HK1 remains a manual follow-up for P2 device pass.
- Known limits: TV 10-foot deferred to P2; old engines degrade to single-column settings/help; 840 sidebar settings single by content threshold.
