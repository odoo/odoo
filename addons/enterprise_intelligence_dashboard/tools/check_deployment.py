#!/usr/bin/env python3
"""Offline preflight for this Python server addon; never installs anything."""

import argparse
import ast
import json
from pathlib import Path, PurePosixPath
import sys
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile


MODULE = "enterprise_intelligence_dashboard"
DASHBOARDS = ("executive", "sales", "collections", "inventory", "warehouse", "procurement", "profitability")
PYTHON_FILES = ("__init__.py", "models/__init__.py", "models/spreadsheet_dashboard.py", "models/stock_quant.py")
ROUTE_GUIDANCE = (
    "SERVER ADDON: deploy the extracted enterprise_intelligence_dashboard directory in the Odoo.sh Git repository "
    "under an immediate child of a configured addons path. Do not use Apps > Import Module ZIP.\n"
    "هذه إضافة خادم Python: ضع مجلد enterprise_intelligence_dashboard المستخرج في مستودع Git الخاص بـ Odoo.sh "
    "مباشرةً داخل مسار إضافات معتمد. لا تستخدم استيراد ZIP من شاشة التطبيقات.\n"
    "The web ZIP importer extracts data/static resources, not Python models, and skips referenced JSON outside static/. "
    "Moving JSON alone cannot install the required Python security/valuation fields.\n"
    "مستورد ZIP لا يثبت نماذج Python ويتجاوز ملفات JSON المشار إليها خارج static؛ نقل JSON وحده لا يثبت حقول الأمان والتقييم."
)


def check_deployment(addon_dir, addons_paths=None, zip_path=None):
    """Return findings without network access, model imports or filesystem writes."""
    addon = Path(addon_dir).expanduser().resolve()
    report = {"errors": [], "warnings": [], "checked_files": [], "discovered_at": []}
    checked = set()

    def error(message):
        report["errors"].append(message)

    def safe_file(relative, purpose):
        relative = str(relative)
        logical = PurePosixPath(relative)
        if logical.is_absolute() or ".." in logical.parts or "\\" in relative:
            error(f"Unsafe {purpose} path: {relative}")
            return None
        path = addon / relative
        try:
            resolved = path.resolve()
            if not resolved.is_relative_to(addon):
                error(f"{purpose} escapes the addon directory through a symlink: {relative}")
                return None
            if not resolved.is_file():
                error(f"Missing {purpose}: {relative}")
                return None
        except OSError as exc:
            error(f"Cannot access {purpose} {relative}: {exc}")
            return None
        checked.add(relative)
        return resolved

    manifest_path = safe_file("__manifest__.py", "manifest")
    manifest = None
    if manifest_path:
        try:
            manifest = ast.literal_eval(manifest_path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or not manifest.get("name"):
                raise ValueError("manifest must be a dictionary with a name")
            if manifest.get("installable") is False:
                error("The manifest marks this server addon as not installable.")
        except (OSError, SyntaxError, ValueError) as exc:
            error(f"Invalid __manifest__.py: {exc}")
            manifest = None

    for relative in PYTHON_FILES:
        path = safe_file(relative, "Python server file")
        if path:
            try:
                ast.parse(path.read_text(encoding="utf-8"), filename=relative)
            except (OSError, SyntaxError, ValueError) as exc:
                error(f"Invalid Python server file {relative}: {exc}")

    for key in DASHBOARDS:
        for language in ("en", "ar"):
            relative = f"data/files/{key}_{language}.json"
            path = safe_file(relative, "dashboard JSON")
            if path:
                try:
                    content = json.loads(path.read_text(encoding="utf-8"))
                    if not isinstance(content, dict) or not isinstance(content.get("sheets"), list):
                        raise ValueError("expected a native workbook object containing sheets")
                except (OSError, ValueError) as exc:
                    error(f"Invalid dashboard JSON {relative}: {exc}")

    if manifest:
        for relative in manifest.get("data", []):
            if not isinstance(relative, str):
                error(f"Invalid manifest data filename: {relative!r}")
                continue
            path = safe_file(relative, "manifest data file")
            if path and path.suffix.lower() == ".xml":
                try:
                    tree = ET.parse(path)
                    for node in tree.iter():
                        resource = node.get("file")
                        if node.get("type") != "base64" or not resource:
                            continue
                        if resource.startswith(MODULE + "/"):
                            safe_file(resource[len(MODULE) + 1:], f"base64 resource referenced by {relative}")
                        else:
                            # Cross-module resources belong to dependencies and
                            # are not certified by inspecting this addon alone.
                            report["warnings"].append(f"External/unqualified base64 resource not validated: {resource}")
                except (OSError, ET.ParseError) as exc:
                    error(f"Invalid manifest XML {relative}: {exc}")

        for bundle, declarations in manifest.get("assets", {}).items():
            for declaration in declarations:
                if not isinstance(declaration, str):
                    # Native asset directives, e.g. ('include', bundle), are
                    # resolved by Odoo rather than interpreted as filenames.
                    report["warnings"].append(f"Asset directive delegated to Odoo in {bundle}: {declaration!r}")
                    continue
                if not declaration.startswith(MODULE + "/"):
                    report["warnings"].append(f"External asset delegated to dependency loader: {declaration}")
                    continue
                relative = declaration[len(MODULE) + 1:]
                if any(token in relative for token in ("*", "?", "[")):
                    if PurePosixPath(relative).is_absolute() or ".." in PurePosixPath(relative).parts:
                        error(f"Unsafe asset glob: {declaration}")
                        continue
                    matches = sorted(path for path in addon.glob(relative) if path.is_file())
                    if not matches:
                        error(f"Asset glob has no files: {declaration}")
                    for match in matches:
                        safe_file(match.relative_to(addon).as_posix(), f"asset in {bundle}")
                else:
                    safe_file(relative, f"asset in {bundle}")

    if addons_paths is not None:
        if isinstance(addons_paths, str):
            addons_paths = [value.strip() for value in addons_paths.split(",") if value.strip()]
        for parent in addons_paths:
            parent = Path(parent).expanduser().resolve()
            candidate = parent / MODULE
            if (candidate / "__manifest__.py").is_file() and candidate.resolve() == addon:
                report["discovered_at"].append(str(candidate))
        if not report["discovered_at"]:
            error(
                "Addon is not discoverable as an immediate child of the supplied addons path(s). "
                f"Expected ADDONS_PATH/{MODULE}/__manifest__.py; nested directories are not searched recursively."
            )

    if zip_path is not None:
        try:
            with ZipFile(Path(zip_path).expanduser()) as archive:
                members = archive.namelist()
                if len(members) != len(set(members)):
                    error("ZIP contains duplicate member paths.")
                for member in members:
                    logical = PurePosixPath(member)
                    if (logical.is_absolute() or ".." in logical.parts or "\\" in member
                            or not logical.parts or logical.parts[0] != MODULE):
                        error(f"ZIP member is outside the exact {MODULE}/ root: {member}")
                bad_member = archive.testzip()
                if bad_member:
                    error(f"ZIP CRC check failed: {bad_member}")
                member_set = set(members)
                for relative in sorted(checked):
                    member = f"{MODULE}/{relative}"
                    if member not in member_set:
                        error(f"ZIP is missing required module-root file: {member}")
                    elif archive.read(member) != (addon / relative).read_bytes():
                        error(f"ZIP file differs from the checked addon source: {member}")
        except (OSError, BadZipFile, RuntimeError) as exc:
            error(f"Cannot validate ZIP package: {exc}")

    report["checked_files"] = sorted(checked)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline Odoo.sh/server-addon deployment preflight (not a ZIP importer).")
    parser.add_argument("--addon-dir", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--addons-path", help="Comma-separated configured addon parent directories; discovery is not recursive.")
    parser.add_argument("--zip", dest="zip_path", help="Optional server source archive to validate against the checked addon.")
    args = parser.parse_args(argv)
    print(ROUTE_GUIDANCE)
    report = check_deployment(args.addon_dir, args.addons_path, args.zip_path)
    for warning in report["warnings"]:
        print("WARNING / تنبيه:", warning)
    for error in report["errors"]:
        print("ERROR / خطأ:", error, file=sys.stderr)
    if report["errors"]:
        print(f"FAILED / غير مكتمل: {len(report['errors'])} deployment error(s).", file=sys.stderr)
        return 2
    print(f"PASS / مكتمل: {len(report['checked_files'])} required server-package files checked.")
    for location in report["discovered_at"]:
        print("DISCOVERABLE / قابل للاكتشاف:", location)
    print("Package completeness does not certify installation, financial reconciliation or production readiness.\n"
          "اكتمال الحزمة لا يثبت التثبيت أو المطابقة المالية أو جاهزية الإنتاج.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
