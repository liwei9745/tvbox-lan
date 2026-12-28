# -*- coding: utf-8 -*-
"""全合一部署（单容器 / 源码 standalone）的静态与行为约束。"""
import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_standalone():
    path = ROOT / "server" / "standalone.py"
    spec = importlib.util.spec_from_file_location("standalone_allinone_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AllInOneComposeTests(unittest.TestCase):
    def test_recommended_compose_is_one_service(self):
        text = (ROOT / "docker-compose.allinone.yml").read_text(encoding="utf-8")
        services = re.findall(r"^  ([a-z0-9][a-z0-9-]*):\s*$", text, re.M)
        self.assertEqual(services, ["tvbox-lan"])
        self.assertEqual(re.findall(r"^  (tvbox-admin|tvbox-player|tvbox-jsdev):", text, re.M), [])
        self.assertIn("ghcr.io/liwei9745/tvbox-lan:latest", text)
        for port in ('"18080:80"', '"18090:8000"', '"18091:8001"', "18097:18097"):
            self.assertIn(port, text)
        self.assertIn("./data:/srv/data", text)
        self.assertIn("./www:/srv/www", text)
        self.assertIn('JSDEV_TOKEN: "${JSDEV_TOKEN:-}"', text)
        self.assertIn('JSDEV_HOST: "0.0.0.0"', text)

    def test_legacy_multi_compose_is_kept(self):
        text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        for name in ("tvbox-lan:", "tvbox-admin:", "tvbox-player:", "tvbox-jsdev:"):
            self.assertIn("  " + name, text)


class AllInOneImageTests(unittest.TestCase):
    def test_dockerfile_bundles_player_node_and_catpaw(self):
        text = (ROOT / "server" / "Dockerfile").read_text(encoding="utf-8")
        for need in (
            "COPY admin /srv/admin",
            "COPY player /srv/player",
            "COPY tools/jsdev /srv/tools/jsdev",
            "COPY tools/catpaw /srv/tools/catpaw",
            "COPY --from=jsdevrt /usr/local/bin/node /usr/local/bin/node",
            "JSDEV_HOST=0.0.0.0",
            "EXPOSE 80 8000 8001 18097",
        ):
            self.assertIn(need, text)

    def test_entrypoint_starts_all_bundled_runtimes(self):
        text = (ROOT / "server" / "entrypoint.sh").read_text(encoding="utf-8")
        for need in (
            "export JS_DEV=http://127.0.0.1:18097",
            'export JSDEV_HOST="${JSDEV_HOST:-0.0.0.0}"',
            'JSDEV_TOKEN="$JSDEV_TOKEN" node /srv/tools/jsdev/worker.mjs',
            "python3 /srv/admin/admin.py",
            "python3 -u /srv/player/player.py",
            "nginx -g",
        ):
            self.assertIn(need, text)
        # token 必须先于 worker 与 admin 生成，两边才能带同一个令牌。
        generated = text.index("token_hex(24)")
        self.assertLess(generated, text.index("worker.mjs"))
        self.assertLess(generated, text.index("admin/admin.py"))

    def test_entrypoint_uses_posix_supervision(self):
        # 镜像基于 Debian slim，/bin/sh 是 dash，不支持 wait -n。
        text = (ROOT / "server" / "entrypoint.sh").read_text(encoding="utf-8")
        self.assertNotRegex(text, r"(?m)^\s*wait\s+-n\b")
        self.assertIn("while kill -0", text)
        self.assertIn("sleep 1", text)
        self.assertIn("exit 1", text)
        self.assertTrue(text.startswith("#!/bin/sh\n"))


class StandaloneNodeTests(unittest.TestCase):
    def test_bundled_node_wins_when_present(self):
        standalone = load_standalone()
        with tempfile.TemporaryDirectory() as tmp:
            bundled = os.path.join(tmp, "node.exe" if os.name == "nt" else "node")
            Path(bundled).write_text("", encoding="utf-8")
            with patch.object(standalone.shutil, "which", return_value="/system/node") as which:
                self.assertEqual(standalone._jsdev_node(tmp), bundled)
                which.assert_not_called()

    def test_source_run_falls_back_to_system_node(self):
        standalone = load_standalone()
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(standalone.shutil, "which", return_value="/system/node"):
                self.assertEqual(standalone._jsdev_node(tmp), "/system/node")

    def test_frozen_build_never_uses_system_node(self):
        standalone = load_standalone()
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(standalone.sys, "frozen", True, create=True), \
                 patch.object(standalone.shutil, "which", return_value="/system/node") as which:
                self.assertEqual(standalone._jsdev_node(tmp), "")
                which.assert_not_called()

    def test_worker_start_forces_loopback(self):
        text = (ROOT / "server" / "standalone.py").read_text(encoding="utf-8")
        self.assertIn('env["JSDEV_HOST"] = "127.0.0.1"', text)
        self.assertIn("start_jsdev_worker(res_dir)", text)


class DocumentationTests(unittest.TestCase):
    def test_readme_recommends_single_container(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("docker compose -f docker-compose.allinone.yml up -d", readme)
        self.assertIn("不需要再单独部署", readme)
        self.assertIn("python server/standalone.py --no-browser", readme)


if __name__ == "__main__":
    unittest.main()
