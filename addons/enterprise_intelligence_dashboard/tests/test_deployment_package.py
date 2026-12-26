"""Standalone stdlib tests: run this file directly, without importing Odoo."""

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "check_deployment.py"
spec = importlib.util.spec_from_file_location("eid_deployment_preflight", SCRIPT)
preflight = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preflight)


class TestDeploymentPackage(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.addon = self.root / "nested" / preflight.MODULE
        self.addon.mkdir(parents=True)
        self.write("__manifest__.py", repr({
            "name": "EID deployment fixture", "installable": True,
            "data": ["data/dashboards.xml"],
            "assets": {"web.assets_backend": [preflight.MODULE + "/static/src/*.js"]},
        }))
        for relative in preflight.PYTHON_FILES:
            self.write(relative, "# Server Python fixture\n")
        self.write("data/dashboards.xml", '<odoo><record id="fixture" model="spreadsheet.dashboard">'
                   '<field name="spreadsheet_binary_data" type="base64" file="'
                   + preflight.MODULE + '/data/files/executive_en.json"/></record></odoo>')
        for key in preflight.DASHBOARDS:
            for language in ("en", "ar"):
                self.write(f"data/files/{key}_{language}.json", json.dumps({"sheets": []}))
        self.write("static/src/fixture.js", "export const deploymentFixture = true;\n")

    def write(self, relative, content):
        path = self.addon / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def archive(self, extra_prefix=""):
        path = self.root / "server-addon.zip"
        with ZipFile(path, "w") as archive:
            for file in self.addon.rglob("*"):
                if file.is_file():
                    archive.write(file, extra_prefix + preflight.MODULE + "/" + file.relative_to(self.addon).as_posix())
        return path

    def test_valid_server_release_and_immediate_parent_are_accepted(self):
        report = preflight.check_deployment(self.addon, [self.addon.parent], self.archive())
        self.assertEqual(report["errors"], [])
        self.assertTrue(report["discovered_at"])
        self.assertIn("data/files/executive_en.json", report["checked_files"])

    def test_missing_referenced_executive_json_is_detected(self):
        (self.addon / "data/files/executive_en.json").unlink()
        report = preflight.check_deployment(self.addon)
        self.assertTrue(any("executive_en.json" in error for error in report["errors"]))

    def test_nested_only_addon_is_not_discovered_recursively(self):
        report = preflight.check_deployment(self.addon, [self.root])
        self.assertTrue(any("not discoverable" in error for error in report["errors"]))
        self.assertEqual(report["discovered_at"], [])

    def test_exposed_symlink_is_discoverable(self):
        exposed = self.root / preflight.MODULE
        exposed.symlink_to(self.addon, target_is_directory=True)
        report = preflight.check_deployment(self.addon, [self.root])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["discovered_at"], [str(exposed)])

    def test_missing_zip_resource_and_wrong_nested_zip_root_are_rejected(self):
        archive = self.archive(extra_prefix="repository/")
        report = preflight.check_deployment(self.addon, zip_path=archive)
        self.assertTrue(any("exact enterprise_intelligence_dashboard/ root" in error for error in report["errors"]))
        self.assertTrue(any("ZIP is missing" in error for error in report["errors"]))

    def test_resource_symlink_cannot_escape_addon_directory(self):
        outside = self.root / "outside.json"
        outside.write_text('{"sheets":[]}', encoding="utf-8")
        resource = self.addon / "data/files/executive_en.json"
        resource.unlink()
        resource.symlink_to(outside)
        report = preflight.check_deployment(self.addon)
        self.assertTrue(any("escapes the addon directory" in error for error in report["errors"]))

    def test_cli_exit_codes_and_import_route_guidance(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--addon-dir", str(self.addon)],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Do not use Apps > Import Module ZIP", result.stdout)
        self.assertIn("لا تستخدم", result.stdout)
        (self.addon / "models/stock_quant.py").unlink()
        result = subprocess.run([sys.executable, str(SCRIPT), "--addon-dir", str(self.addon)],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn("models/stock_quant.py", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
