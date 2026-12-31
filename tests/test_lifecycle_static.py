"""Static offline lifecycle boundary checks."""
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "apps/tvbox-lan-android/app/src/main"
DESKTOP = ROOT / "apps/tvbox-lan-desktop"
class LifecycleStaticTests(unittest.TestCase):
    def test_android_manifest_opt_in_boot_receiver(self):
        root = ET.parse(ANDROID / "AndroidManifest.xml").getroot()
        ns = "{http://schemas.android.com/apk/res/android}"
        receiver = next(x for x in root.iter("receiver") if x.get(ns+"name") == ".BootReceiver")
        self.assertEqual(receiver.get(ns+"exported"), "false")
        action = next(x.get(ns+"name") for x in receiver.iter("action"))
        self.assertEqual(action, "android.intent.action.BOOT_COMPLETED")
    def test_boot_receiver_respects_manual_stop(self):
        text = (ANDROID / "java/com/liwei9745/tvboxlan/BootReceiver.kt").read_text(encoding="utf-8")
        self.assertIn("start_at_boot", text)
        self.assertIn("stopped", text)
        self.assertIn("catch", text)
    def test_android_health_is_shared_across_server_process(self):
        text = (ANDROID / "java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8")
        main = (ANDROID / "java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        self.assertIn("HEALTH_FILE", text); self.assertIn("readHealth", text); self.assertIn("scheduleHealthRefresh", text)
        self.assertNotIn("ServerService.healthSnapshot()", main)
        self.assertIn("ServerService.readHealth(this)", main)

    def test_android15_timeout_stops_and_no_sticky_restart(self):
        text = (ANDROID / "java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8")
        self.assertIn("override fun onTimeout", text)
        self.assertIn("START_NOT_STICKY", text)
        self.assertIn("retry_count", text)
        gradle = (ROOT / "apps/tvbox-lan-android/app/build.gradle").read_text(encoding="utf-8")
        self.assertIn("compileSdk 35", gradle); self.assertIn("targetSdk 35", gradle)
        main = (ANDROID / "java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        self.assertIn("WindowCompat.setDecorFitsSystemWindows(window, false)", main)
        self.assertIn("WindowInsetsCompat.Type.displayCutout()", main)
        svc = (ANDROID / "java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8")
        self.assertIn("publishHealth(false); super.onDestroy()", svc)
        self.assertIn('if(pref.getBoolean("stopped",false)) return HealthSnapshot', svc)
        self.assertIn("recreate()", main)
        self.assertIn("clearHistory()", main)
    def test_service_panel_avoids_duplicate_dialogs(self):
        panel = (ANDROID / "java/com/liwei9745/tvboxlan/ServicePanel.kt").read_text(encoding="utf-8")
        self.assertIn("dialog?.isShowing == true) return", panel)
        self.assertIn("d.listView?.let", panel)
        self.assertIn("list.requestFocus()", panel)
        self.assertNotIn("BUTTON_POSITIVE", panel)
        self.assertIn("停止服务并退出", panel)
        self.assertIn("showServicePanel(); return true", (ANDROID / "java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8"))
        self.assertIn("clearHistory()", (ANDROID / "java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8"))
    def test_service_ui_exposes_opt_in_docker_controls(self):
        settings = (ROOT / "admin/assets/pages/settings.js").read_text(encoding="utf-8")
        self.assertIn("data-sv-docker", settings)
        self.assertIn("/api/service/docker", settings)
        self.assertIn("Docker 控制未开启", settings)
        self.assertIn("sv.dockerControl", settings)

    def test_desktop_boot_ipc_has_platform_guard(self):
        text = (DESKTOP / "main.js").read_text(encoding="utf-8")
        self.assertIn("setLoginItemSettings", text)
        self.assertIn("getLoginItemSettings", text)
        self.assertIn("win32", text)
        self.assertIn("linux", text)
    def test_service_status_polling_is_non_disruptive_and_label_fixed(self):
        s = (ROOT / "admin/assets/pages/settings.js").read_text(encoding="utf-8")
        self.assertIn("refreshServiceStatus", s); self.assertIn("svHealthText", s); self.assertIn("svLifeStat", s)
        self.assertIn("运行时长：", s); self.assertNotIn("运行短时：", s)
        self.assertIn("setInterval(async () =>", s)

    def test_android15_boot_toggle_is_blocked_with_explanation(self):
        main = (ANDROID / "java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        boot = (ANDROID / "java/com/liwei9745/tvboxlan/BootReceiver.kt").read_text(encoding="utf-8")
        self.assertIn("Android 15+ 不允许从开机广播启动此类型前台服务", main)
        self.assertIn("Build.VERSION.SDK_INT >= 35", boot)
        self.assertIn("Android 15+ 不允许从开机广播启动 dataSync 前台服务", (ROOT / "admin/service_policy.py").read_text(encoding="utf-8"))

    def test_android_recovery_reads_ui_saved_service_json(self):
        svc = (ANDROID / "java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8")
        self.assertIn("recoverySettings()", svc)
        self.assertIn("data/service.json", svc)
        self.assertIn("optInt(\"max_retries\"", svc)
        self.assertIn("policy.first && !manual", svc)

    def test_sync_password_is_ephemeral_and_scopes_are_explicit(self):
        backup = (ROOT / "admin/assets/pages/backup.js").read_text(encoding="utf-8")
        sync = (ROOT / "admin/service_sync.py").read_text(encoding="utf-8")
        self.assertIn("id=\"syncPass\"", backup)
        self.assertIn('password:$("#syncPass").value', backup)
        self.assertIn("id=\"syncScope\"", backup)
        self.assertIn('value="settings"', backup); self.assertIn('value="sources"', backup); self.assertIn('value="settings+sources"', backup)
        self.assertIn("SYNC_SCOPES", sync); self.assertIn('"settings+sources"', sync)
        self.assertIn("preSyncBackup", backup)
        self.assertIn("/api/sync/backup", (ROOT / "admin/admin.py").read_text(encoding="utf-8"))
        self.assertIn("loadSyncBackups", backup)
        self.assertIn("auth_headers", sync); self.assertIn("Authorization", sync)
        self.assertNotIn("password", sync.split("def public_status",1)[1].split("def record",1)[0])

    def test_devices_page_is_registered_and_local_only(self):
        app = (ROOT / "admin/app.html").read_text(encoding="utf-8")
        page = (ROOT / "admin/assets/pages/devices.js").read_text(encoding="utf-8")
        self.assertIn("import devicesPage", app); self.assertIn('route("devices", devicesPage)', app)
        self.assertIn('data-route="devices"', app); self.assertIn("设备连接测试（仅本机）", page)
        self.assertIn("/api/device-connections", page)
        self.assertIn("配对码", page); self.assertIn("SSH 密码", page)
        self.assertIn("测试这条连接", page); self.assertIn("已保存 ", page)
        self.assertIn("devPickKey", page); self.assertIn("devKeyFile", page); self.assertIn("keyData", page)
        # devSshFields must be outside devAdbFields; otherwise switching to SSH hides its auth inputs.
        self.assertIn("</div></div></div>' +\n      '<div id=\"devSshFields\">", page, "devAdbFields 未正确闭合，SSH 认证输入会被隐藏")
        self.assertIn("data-reveal", page); self.assertIn("bindRevealButtons", page); self.assertIn("hostKeyMismatch", page); self.assertIn("trustHostKey:true", page)

    def test_android_build_supports_32bit_tv_and_json_health(self):
        gradle = (ROOT / "apps/tvbox-lan-android/app/build.gradle").read_text(encoding="utf-8")
        self.assertIn("armeabi-v7a", gradle); self.assertIn('version "3.11"', gradle); self.assertIn('buildPython "python3.11"', gradle)
        svc = (ANDROID / "java/com/liwei9745/tvboxlan/ServerService.kt").read_text(encoding="utf-8")
        boot = (ROOT / "apps/tvbox-lan-android/app/src/main/python/tvbox_boot.py").read_text(encoding="utf-8")
        self.assertIn("listener_health_json", boot); self.assertIn("JSONObject(raw)", svc); self.assertNotIn(".toJava(Map::class.java)", svc)
        manual = (ROOT / ".github/workflows/android.yml").read_text(encoding="utf-8")
        self.assertIn("tools/verify_android_apks.py", manual)
        for a in ("armeabi-v7a", "arm64-v8a", "x86_64"): self.assertIn(a, manual)
        release = (ROOT / ".github/workflows/release-all.yml").read_text(encoding="utf-8")
        if "\n  android:\n" in release:
            segment = release.split("\n  android:\n", 1)[1]
            self.assertIn("lib/%s/libnode.so", segment); self.assertIn("lib/%s/%s", segment); self.assertIn("('libnode.so', 'libpython3.11.so')", segment)
            for a in ("armeabi-v7a", "arm64-v8a", "x86_64"): self.assertIn(a, segment)

    def test_device_confirmations_are_inline_and_import_qr_is_wired(self):
        page = (ROOT / "admin/assets/pages/devices.js").read_text(encoding="utf-8")
        self.assertNotIn("confirm(", page)
        self.assertIn("data-dev-del-yes", page); self.assertIn("data-dev-del-no", page)
        self.assertIn("当前设备指纹（SHA256）", page)
        imp = (ROOT / "admin/assets/pages/import.js").read_text(encoding="utf-8")
        app = (ROOT / "admin/app.html").read_text(encoding="utf-8")
        self.assertIn("presetAll", imp); self.assertIn("presetMsg", imp); self.assertIn("r.added||[]", imp.replace(" ",""))
        self.assertIn("refreshSourceMeta", app); self.assertIn("importPairBtn", imp); self.assertIn("/api/import-pair", imp)
        self.assertIn("importPairBox", imp); self.assertIn("pollImportPair", imp)
        tv = (ROOT / "admin/assets/tv-nav.js").read_text(encoding="utf-8")
        self.assertIn("initTvNav", app); self.assertIn("tv-nav.js", app)
        self.assertIn("ArrowUp", tv); self.assertIn("dataset.tvInit", tv); self.assertIn("showKeyboard", tv)
        self.assertIn("tvMode", (ROOT / "admin/admin.py").read_text(encoding="utf-8"))
        self.assertIn("TVBoxHost", (ANDROID / "java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8"))

    def test_tv_scan_shortcuts_file_upload_and_focus_redesign(self):
        imp = (ROOT / "admin/assets/pages/import.js").read_text(encoding="utf-8")
        admin = (ROOT / "admin/admin.py").read_text(encoding="utf-8")
        for target in ("impUrl", "jsUrls", "catUrls", "catNodeUrls"):
            self.assertIn('data-scan-target="' + target + '"', imp)
        self.assertIn("importPhoneUploadBtn", imp); self.assertIn("startUploadPair", imp)
        self.assertIn("打开手机文件管理器上传", imp); self.assertIn('startPair(e.currentTarget, "file")', imp)
        self.assertIn("/api/import-inbox", imp); self.assertIn("CERTIFICATE_VERIFY_FAILED", imp)
        self.assertIn("/import-upload", admin); self.assertIn("import_upload_submit", admin)
        css = (ROOT / "admin/assets/base.css").read_text(encoding="utf-8")
        self.assertIn("box-shadow: 0 0 0 2px var(--accent)", css)
        self.assertNotIn("outline:3px solid var(--ring)", css)
        self.assertIn("prefers-reduced-motion", css)

    def test_local_player_client_loopback_probe_is_wired(self):
        page = (ROOT / "admin/assets/pages/devices.js").read_text(encoding="utf-8")
        admin = (ROOT / "admin/admin.py").read_text(encoding="utf-8")
        mod = (ROOT / "admin/player_clients.py").read_text(encoding="utf-8")
        self.assertIn("本机播放器客户端自动连接", page)
        self.assertIn("扫描并唤醒本机客户端", page); self.assertIn("ensurePlayerClient", page); self.assertIn("player-clients.js", page)
        self.assertNotIn('id="pcUrl"', page)
        helper = (ROOT / "admin/assets/player-clients.js").read_text(encoding="utf-8")
        self.assertIn("/api/player-clients/scan", helper)
        stage = (ROOT / "admin/assets/pages/stage.js").read_text(encoding="utf-8")
        self.assertIn("launchPlayerClient", helper); self.assertIn("launchKnownPlayerClient", helper); self.assertIn("returnToApp", stage)
        self.assertIn("allowInterrupt", stage); self.assertIn("/api/player-clients/test", stage); self.assertIn("handoffDelayMs", stage)
        self.assertIn("fun launchPlayerClient(uid: Int)", (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")); self.assertIn("fun returnToApp()", (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8"))
        self.assertIn("REORDER_TASKS", (ROOT / "apps/tvbox-lan-android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8"))
        manifest = (ROOT / "apps/tvbox-lan-android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
        self.assertIn("<queries>", manifest); self.assertIn("android.intent.category.LAUNCHER", manifest)
        bridge = (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        self.assertIn("FLAG_ACTIVITY_NEW_TASK.inv()", bridge); self.assertIn("FLAG_ACTIVITY_REORDER_TO_FRONT", bridge)
        self.assertIn("adminPageActive", bridge)
        self.assertIn("player_clients.scan()", admin); self.assertIn("allow_interrupt=body.get(\"allowInterrupt\") is True", admin)
        self.assertIn("127.0.0.1", mod); self.assertIn("do\": \"push\"", mod); self.assertIn("/media", mod); self.assertIn("lastPlaybackError", mod)

    def test_evidence_search_gate_agent_mvp_wired(self):
        admin = (ROOT / "admin/admin.py").read_text(encoding="utf-8")
        stage = (ROOT / "admin/assets/pages/stage.js").read_text(encoding="utf-8")
        pc = (ROOT / "admin/player_clients.py").read_text(encoding="utf-8")
        self.assertIn("import validation_evidence", admin); self.assertIn("validation_evidence.record_playback", admin)
        self.assertIn("search_state", admin); self.assertIn("searchbad", admin); self.assertIn("_cms_search_probe", admin)
        self.assertIn("api/source-agent/diagnose", admin); self.assertIn("import source_agent", admin)
        self.assertIn("localPlaybackCheck", stage); self.assertIn("data-playback", stage); self.assertIn("Agent 诊断", stage)
        self.assertIn("searchbad", stage); self.assertIn("searchState", stage)
        self.assertIn("state in (2, 3, 6)", pc)

    def test_mobile_safe_area_and_route_scroll_guard(self):
        main = (ROOT / "apps/tvbox-lan-android/app/src/main/java/com/liwei9745/tvboxlan/MainActivity.kt").read_text(encoding="utf-8")
        core = (ROOT / "admin/assets/core.js").read_text(encoding="utf-8")
        html = (ROOT / "admin/app.html").read_text(encoding="utf-8")
        self.assertIn("OnApplyWindowInsetsListener(safeRoot", main); self.assertIn("setContentView(safeRoot)", main)
        self.assertIn("renderSeq", core); self.assertIn("window.scrollTo(0, 0)", core)
        self.assertIn("sideNav.scrollTop = 0;", html)


    def test_import_results_use_mobile_cards(self):
        js = (ROOT / "admin/assets/pages/import.js").read_text(encoding="utf-8")
        css = (ROOT / "admin/assets/pages.css").read_text(encoding="utf-8")
        self.assertIn("imp-result-list", js)
        self.assertIn("statusLabel", js)
        self.assertIn(".imp-result-list{", css)
        self.assertNotIn("文件/地址</th><th>结果", js)
if __name__ == "__main__": unittest.main()
