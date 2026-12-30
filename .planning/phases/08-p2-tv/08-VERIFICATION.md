---
phase: 08-p2-tv
plan: 01
status: passed
verified: 2026-12-30
---

# Phase 8 Verification

- Full unit suite: `Ran 458 tests ... OK` local Edge (includes P0/P1/P2/preset browser tests).
- P2 browser: `test_responsive_p2_ui.py` — 3 tests OK; P1 5 tests OK; P0 3 tests OK; preset 4 tests OK; P2 static 5 tests OK.
- Full `stage_mobile_smoke.py` (Edge local) — passed (TV D-pad, cold JS, 320–1280 status grids, Android/Docker smoke).
- All-route TV audit (18 routes × classic/Apple = 36 loads @1280×720, tvMode mock): 0 page errors, 0 horizontal overflow, 0 core controls below 56px, no bottom nav; body 20px/500, padding 40px, topbar 91/89px, sidebar 244/260.
- Real-page interactions: stage 8 rows default / 197 on show-all / collapse; library 6 cards default / 24 on show-all / collapse; clients 2 of 11 rows default / 11 expanded, 30/30 core controls ≥56px; More expands and focuses first enabled secondary action; stage library More click fixed by removing TV conflict with global focus smooth scrolling.
- Screenshots visually checked: classic + Apple dashboard/stage/library/clients/help (1280×720); stage table/more; library more; clients expanded; HK1 1920×1080 classic + Apple.
- CI (final commit `5efde77`): Unit Tests success (run 52697156904 — browser-smoke ran P2 3 + P1 5 + P0 3 + full stage/TV smoke), Build Server Image success (run 52697156862), Build Android App success (run 52697200320). Intermediate `337f147`: Unit Tests / Build Server Image / Build Android App success (Android run 52689728048).
- Deployment: fnOS container `ae259c8c…` runs image `sha256:88a1fe90…` (labels revision `5efde776a4c6cf20f60efc8326bdc5d5803747ba`, created 2026-12-30T06:45:20Z); `/app` returns `?v=20261230r`; `/assets/tv.css` 200 / 9823 B with 10-foot, client simplification and settings inline 56px rule; `core.js` has TV focusin guard; `clients.js` has `tvShowAllClients`. Compose file restored to original (1172 B); temporary `pull_policy` override/backups removed.
- HK1: P2 TV armeabi-v7a APK (build `337f147`) installed via `adb install -r`; launched; 1920×1080 screenshot shows single sidebar/no bottom deck/20px text/7-column KPI; D-pad Up → 经典, Right → Apple, Center switches, Left + Center back to classic; both themes visually checked with no clipping. System bar is hidden in the TV host fullscreen capture; system bar color/icon appearance and 3m manual viewing remain on-site follow-ups. Final `5efde77` APK was built and downloaded, but HK1 Wi-Fi adb repeatedly dropped/push-timed-out during reinstall; device remains on `337f147` APK loading latest `20261230r` assets from fnOS (settings 56px fix served by final CSS).
- Known limits: clients inline URL links (4 default, ~24px high) are accepted text-link exception; P2-4 remote text input not implemented; final APK reinstall on HK1 pending; 3m manual viewing and phone/tablet system-bar visual pending.
