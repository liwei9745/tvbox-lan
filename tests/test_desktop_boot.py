"""Isolated desktop autostart helper tests (no Electron or real login item changes)."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
HELPER = ROOT / "apps/tvbox-lan-desktop/boot-startup.js"
MAIN = ROOT / "apps/tvbox-lan-desktop/main.js"

@unittest.skipUnless(NODE, "node is required for desktop boot helper tests")
class DesktopBootTests(unittest.TestCase):
    def test_linux_autostart_writes_xdg_desktop_and_disables(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "tvbox-lan.desktop"
            script = r"""
const fs=require("node:fs");
const boot=require(process.argv[1]);
const file=process.argv[2];
const appPath="/opt/My TVBox/TVBox-LAN 100%.AppImage";
const text=boot.buildDesktopEntry(appPath);
boot.setLinuxAutostart(true,{file,execPath:appPath});
const enabled=boot.linuxAutostartEnabled(file);
console.log(JSON.stringify({text,enabled,written:fs.readFileSync(file,"utf8")}));
boot.setLinuxAutostart(false,{file});
console.log(JSON.stringify({after:boot.linuxAutostartEnabled(file)}));
"""
            cp = subprocess.run([NODE, "-e", script, str(HELPER), str(target)], capture_output=True, text=True, timeout=30)
            self.assertEqual(cp.returncode, 0, cp.stderr)
            first, second = [json.loads(line) for line in cp.stdout.strip().splitlines()]
            text = first["text"]
            self.assertIn("[Desktop Entry]", text)
            self.assertIn("Type=Application", text)
            self.assertIn("Terminal=false", text)
            self.assertEqual(text, first["written"])
            self.assertIn("Exec=\"/opt/My TVBox/TVBox-LAN 100%%.AppImage\" --hidden", text)
            self.assertTrue(first["enabled"])
            self.assertFalse(second["after"])
            self.assertFalse(target.exists())
            self.assertFalse(Path(str(target) + ".tmp").exists())

    def test_windows_uses_hidden_argument_and_desktop_uses_xdg(self):
        main = MAIN.read_text(encoding="utf-8")
        self.assertIn("args: [\"--hidden\"]", main)
        self.assertIn("desktopBoot.setLinuxAutostart", main)
        self.assertIn("desktopBoot.linuxAutostartEnabled", main)
        self.assertIn("const launchedByBoot = process.argv.includes(\"--hidden\")", main)
        pkg = (ROOT / "apps/tvbox-lan-desktop/package.json").read_text(encoding="utf-8")
        self.assertIn("boot-startup.js", pkg)

if __name__ == "__main__":
    unittest.main()
