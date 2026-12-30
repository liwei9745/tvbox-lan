---
phase: 08-p2-tv
plan: 01
status: passed
verified: 2026-12-30
---

# Phase 8 Verification（最终 C 方案：底部 deck 唯一导航）

> 2026-12-30 复核（`0cc9d1f`，以下早期记录为 `00f0e6e` 基线）：462 项测试通过；P2 静态 6 + 浏览器 6。两种主题各 18 页、719 个焦点位置，初始状态都可达且可回导航；256 个位置仍超过 8 步。飞牛独立容器为 `b284207`，未同步本轮 APK 资源。详见 `docs/源测试体系.md` §59。 HK1 已保留数据安装 `0cc9d1f`，真机截图与 ADB 方向键确认检测中心默认“一键检测”、高级工具/刷新能力往返及底栏不透字；未启动检测。

- Full unit suite: `Ran 459 tests ... OK` local Edge (includes P0/P1/P2/preset browser tests).
- P2 browser: `test_responsive_p2_ui.py` — 4 tests OK (10-foot + deck targets + help; stage/library simplification; initial focus + stage D-pad; **bottom deck/More drawer/D-pad/route**); P2 static 5 OK; P1 5 OK; P0 3 OK; preset 4 OK.
- Full `stage_mobile_smoke.py` (Edge local) — passed (TV D-pad, cold JS, 320–1280 status grids, Android/Docker smoke).
- All-route TV audit (18 routes × classic/Apple = 36 loads @1280×720, tvMode mock): 0 page errors, 0 horizontal overflow, 0 core controls below 56px; every page hides the sidebar, shows 5 deck items, content bottom padding 120px, body 20/500, horizontal padding 40px, topbar 91/89px; stage highlights 检测中心; library/clients/help/settings highlight 更多.
- Real-page deck/More probe: 5 items each 230×64, 0 below 56; deck height 93px; content width 1280 / inner 1200; More drawer 18 items (64px/19px, 1080px wide, 3 columns) with 概览 highlighted/focused; Escape closes, focus returns to #bnMore, aria-expanded=false, aria-controls=sideNav; clicking 资源库 closes the drawer, switches to #/library and loads cards; D-pad from dashboard reaches deck in 4 ArrowDown, Right reaches bnMore, Enter opens drawer and focuses 概览; 0 page errors.
- Stage/library counts unchanged: stage 8 rows/16 buttons/8 More (18 with first row expanded); library 6 cards/12 buttons→7 with More→8 on show-all; clients 2/11 rows, 30/30 core controls ≥56px, 4 inline URL links.
- Screenshots visually checked: 1280×720 classic + Apple dashboard/stage/library/clients/help with bottom deck (10 images), classic/Apple More drawers, stage/library expanded states; no horizontal overflow/occlusion; help single column; KPI row single-line (6 current data columns; 7 when searchbad/unknown present).
- CI (final commit `00f0e6e`): Unit Tests success (run 52718990997 — browser-smoke ran P2 4 + P1 5 + P0 3 + full stage/TV smoke), Build Server Image success (run 52718990984), Build Android App success (run 52719073177). Previous A-scheme commits `337f147`/`5efde77` also all green.
- Deployment (fnOS): final container image `sha256:42a4529a…`, labels revision `00f0e6ec239f5e72f89b91be27bcd69c856a0b9`, created 2026-12-30T09:14:31Z; `/app` returns `?v=20261230s`; `/assets/tv.css` 200 / 12268 B containing `html.tv-mode .sidebar{display:none!important}`, `html.tv-mode .bottomnav{display:grid...}`, Apple deck rules and `.tv-more-*`; compose restored to original 1172 B; temporary pull_policy override/backups removed.
- HK1 (honest boundary): the initial A-scheme build `337f147` was installed, launched, screenshotted at 1920×1080 (single sidebar, no deck, 20px body) and remote-switched classic→Apple→classic without clipping; system bars are hidden in the TV host fullscreen. After switching to C, HK1 Wi-Fi adb repeatedly went offline/hung on force-stop, screencap and `adb install`; final `00f0e6e` APK was built (run 52719073177) and downloaded but **C-scheme HK1 screenshot and final APK reinstall were not completed**; `5efde77` APK also not reinstalled. C design was verified at the same 1280×720 CSS viewport measured on HK1, using local Edge and live fnOS assets.
- Known limits: C-scheme HK1 real-device capture/final APK install pending; Android phone/tablet system-bar visual and 3m manual viewing pending; P2-4 remote text input not implemented; clients inline URL links are the 56px exception; stage 400-row render cap retained.
