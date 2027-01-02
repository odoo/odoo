#!/usr/bin/env python3
"""Static checks for MG Odoo add-ons; does not import Odoo or contact a database.

Usage: python3 scripts/check_addons.py --graph docs/dependencies.mmd
       --report .runtime/static-check.json

These checks complement installation and ORM tests. They cannot establish that
view fields exist, record rules isolate every access path, or workflows are safe.
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import re
import sys
from pathlib import Path
import xml.etree.ElementTree as ET


def literal_assignment(node: ast.ClassDef, name: str):
    for statement in node.body:
        if isinstance(statement, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name
            for target in statement.targets
        ):
            try:
                return ast.literal_eval(statement.value)
            except (ValueError, TypeError):
                return None
    return None


class Checker:
    def __init__(self, root: Path, addons: Path):
        self.root = root
        self.addons = addons
        self.manifests: dict[str, dict] = {}
        self.issues: list[dict] = []
        self.xml_ids: set[str] = set()
        self.xml_id_models: dict[str, str | None] = {}
        self.xml_updates: list[tuple[str, str, str | None, Path]] = []
        self.models: dict[str, dict] = {}
        self.acl_models: set[str] = set()
        self.global_rule_models: set[str] = set()
        self.references: list[tuple[Path, str]] = []
        self.counts = {"python": 0, "xml": 0, "acl": 0, "translations": 0}

    def issue(self, level: str, path: Path, message: str):
        try:
            display = str(path.relative_to(self.root))
        except ValueError:
            display = str(path)
        self.issues.append({"level": level, "file": display, "message": message})

    def declare_id(self, module: str, record_id: str, path: Path,
                   record_model: str | None = None, *, xml_update: bool = False):
        xml_id = record_id if "." in record_id else f"{module}.{record_id}"
        owner = xml_id.split(".", 1)[0]
        if owner != module:
            if xml_update:
                # A qualified XML record updates an existing dependency's ID.
                # Defer until all declarations have been collected: alphabetical
                # directory traversal is not Odoo's dependency loading order.
                self.xml_updates.append((module, xml_id, record_model, path))
            else:
                self.issue("error", path, f"Cross-module external ID is not a local declaration: {xml_id}")
            return
        if xml_id in self.xml_ids:
            self.issue("error", path, f"Duplicate external ID: {xml_id}")
        else:
            self.xml_id_models[xml_id] = record_model
        self.xml_ids.add(xml_id)

    def check_xml_updates(self):
        for module, xml_id, record_model, path in self.xml_updates:
            if xml_id not in self.xml_ids:
                self.issue("error", path, f"Qualified update targets an undeclared external ID: {xml_id}")
                continue
            owner = xml_id.split(".", 1)[0]
            dependencies: set[str] = set()
            pending = list(self.manifests[module].get("depends", []))
            while pending:
                dependency = pending.pop()
                if dependency in dependencies:
                    continue
                dependencies.add(dependency)
                pending.extend(self.manifests.get(dependency, {}).get("depends", []))
            if owner not in dependencies:
                self.issue("error", path, f"Qualified update requires a declared dependency on {owner}: {xml_id}")
            declared_model = self.xml_id_models.get(xml_id)
            if not record_model or not declared_model or record_model != declared_model:
                self.issue("error", path,
                           f"Qualified update model differs from its declaration: {xml_id} "
                           f"({record_model!r} != {declared_model!r})")

    def load_manifests(self):
        for path in sorted(self.addons.glob("mg_*/__manifest__.py")):
            module = path.parent.name
            try:
                manifest = ast.literal_eval(path.read_text(encoding="utf-8"))
                if not isinstance(manifest, dict):
                    raise ValueError("manifest must be a dictionary")
            except (SyntaxError, ValueError, TypeError) as exc:
                self.issue("error", path, f"Invalid manifest: {exc}")
                continue
            self.manifests[module] = manifest
            for key in ("name", "version", "license", "depends"):
                if key not in manifest:
                    self.issue("error", path, f"Missing manifest key: {key}")
            if not str(manifest.get("version", "")).startswith("19.0."):
                self.issue("error", path, "Version must use the Odoo 19.0 series")
            if not isinstance(manifest.get("depends", []), list):
                self.issue("error", path, "depends must be a list")
            if not (path.parent / "__init__.py").is_file():
                self.issue("error", path, "Missing module __init__.py")
            for key in ("data", "demo"):
                for filename in manifest.get(key, []):
                    data = (path.parent / filename).resolve()
                    if not data.is_relative_to(path.parent.resolve()):
                        self.issue("error", path, f"Data path escapes module: {filename}")
                    elif not data.is_file():
                        self.issue("error", path, f"Missing {key} file: {filename}")

    def check_python(self):
        for module in self.manifests:
            for path in sorted((self.addons / module).rglob("*.py")):
                self.counts["python"] += 1
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
                    compile(tree, str(path), "exec")
                except (SyntaxError, UnicodeError) as exc:
                    self.issue("error", path, f"Python syntax error: {exc}")
                    continue
                for node in ast.walk(tree):
                    if not isinstance(node, ast.ClassDef):
                        continue
                    model = literal_assignment(node, "_name")
                    if not isinstance(model, str) or not model.startswith("mg."):
                        continue
                    abstract = any(isinstance(base, ast.Attribute) and
                                   base.attr == "AbstractModel" for base in node.bases)
                    inherits = literal_assignment(node, "_inherit") or []
                    if isinstance(inherits, str):
                        inherits = [inherits]
                    self.models[model] = {
                        "module": module, "abstract": abstract,
                        "inherits": inherits, "file": path,
                    }
                    if not abstract:
                        model_xml_id = f"{module}.model_{model.replace('.', '_')}"
                        self.xml_ids.add(model_xml_id)
                        self.xml_id_models[model_xml_id] = "ir.model"

    def check_xml(self):
        for module in self.manifests:
            for path in sorted((self.addons / module).rglob("*.xml")):
                self.counts["xml"] += 1
                try:
                    tree = ET.parse(path)
                except (ET.ParseError, UnicodeError) as exc:
                    self.issue("error", path, f"Malformed XML: {exc}")
                    continue
                for element in tree.iter():
                    if element.tag in {"record", "menuitem", "template", "report", "act_window"}:
                        if element.get("id"):
                            record_model = (element.get("model") if element.tag == "record" else {
                                "menuitem": "ir.ui.menu", "template": "ir.ui.view",
                                "report": "ir.actions.report", "act_window": "ir.actions.act_window",
                            }[element.tag])
                            self.declare_id(module, element.get("id"), path, record_model,
                                            xml_update=True)
                    if element.get("ref"):
                        ref = element.get("ref")
                        self.references.append((path, ref if "." in ref else f"{module}.{ref}"))
                    for attribute in ("parent", "action"):
                        if element.tag == "menuitem" and element.get(attribute):
                            ref = element.get(attribute)
                            self.references.append((path, ref if "." in ref else f"{module}.{ref}"))
                    if element.tag == "tree":
                        self.issue("error", path, "Odoo 19 views must use list, not tree")
                    if "attrs" in element.attrib or "states" in element.attrib:
                        self.issue("error", path, "Legacy attrs/states view modifiers are unsupported")
                    if element.tag == "record" and element.get("model") == "ir.rule":
                        fields = {child.get("name"): child for child in element.findall("field")}
                        if "model_id" in fields and "groups" not in fields:
                            ref = fields["model_id"].get("ref", "")
                            self.global_rule_models.add(ref if "." in ref else f"{module}.{ref}")

    def check_acls(self):
        expected = ["id", "name", "model_id:id", "group_id:id", "perm_read",
                    "perm_write", "perm_create", "perm_unlink"]
        for module in self.manifests:
            for path in sorted((self.addons / module).rglob("ir.model.access.csv")):
                try:
                    with path.open(encoding="utf-8", newline="") as stream:
                        reader = csv.DictReader(stream)
                        if reader.fieldnames != expected:
                            self.issue("error", path, "Unexpected ACL header")
                            continue
                        for row_number, row in enumerate(reader, start=2):
                            self.counts["acl"] += 1
                            if not row.get("id") or None in row:
                                self.issue("error", path, f"Malformed ACL row {row_number}")
                                continue
                            self.declare_id(module, row["id"], path, "ir.model.access")
                            for column in ("model_id:id", "group_id:id"):
                                value = row.get(column, "")
                                if not value:
                                    self.issue("error", path, f"ACL row {row_number} requires explicit {column}")
                                    continue
                                xml_id = value if "." in value else f"{module}.{value}"
                                self.references.append((path, xml_id))
                                if column == "model_id:id":
                                    self.acl_models.add(xml_id)
                            if any(row.get(column) not in {"0", "1"} for column in expected[4:]):
                                self.issue("error", path, f"ACL permissions must be 0/1 at row {row_number}")
                except (OSError, UnicodeError, csv.Error) as exc:
                    self.issue("error", path, f"Cannot read ACL: {exc}")

    def check_translations(self):
        # PO entries use quoted string literals. Check structural quoting and
        # required gettext keys without requiring a gettext or polib package.
        directive = re.compile(r"^(msgctxt|msgid_plural|msgid|msgstr(?:\[\d+\])?)\s+(.*)$")
        for module in self.manifests:
            for path in sorted((self.addons / module / "i18n").glob("*.po")):
                self.counts["translations"] += 1
                has_id = has_translation = False
                for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                    stripped = line.strip()
                    if not stripped or stripped.startswith("#"):
                        continue
                    match = directive.match(stripped)
                    literal = match.group(2) if match else stripped
                    if match:
                        has_id |= match.group(1) == "msgid"
                        has_translation |= match.group(1).startswith("msgstr")
                    try:
                        if not isinstance(ast.literal_eval(literal), str):
                            raise ValueError("translation fragment must be text")
                    except (SyntaxError, ValueError):
                        self.issue("error", path, f"Invalid PO syntax at line {line_number}")
                if not has_id or not has_translation:
                    self.issue("error", path, "Translation lacks msgid/msgstr entries")

    def check_graph_and_security(self):
        for module, manifest in self.manifests.items():
            for dependency in manifest.get("depends", []):
                exists = dependency in self.manifests or any(
                    (directory / dependency / "__manifest__.py").is_file()
                    for directory in (self.root / "addons", self.root / "odoo/addons", self.addons)
                )
                if not exists:
                    self.issue("error", self.addons / module / "__manifest__.py",
                               f"Unknown dependency: {dependency}")
        visited: set[str] = set()
        active: list[str] = []

        def visit(module):
            if module in active:
                self.issue("error", self.addons / module / "__manifest__.py",
                           "Circular dependency: " + " -> ".join(active + [module]))
                return
            if module in visited:
                return
            active.append(module)
            for dependency in self.manifests[module].get("depends", []):
                if dependency in self.manifests:
                    visit(dependency)
            active.pop()
            visited.add(module)

        for module in self.manifests:
            visit(module)
        for path, xml_id in self.references:
            if xml_id.split(".", 1)[0] in self.manifests and xml_id not in self.xml_ids:
                self.issue("error", path, f"Unresolved local external ID: {xml_id}")
        for name, info in self.models.items():
            if info["abstract"]:
                continue
            model_id = f"{info['module']}.model_{name.replace('.', '_')}"
            if model_id not in self.acl_models:
                self.issue("error", info["file"], f"No explicit ACL for {name}")
            if model_id not in self.global_rule_models:
                self.issue("warning", info["file"], f"No global record rule detected for {name}; review isolation")

    def graph(self):
        lines = ["flowchart TD", "  %% Generated from manifests; arrows run dependency --> consumer."]
        for module in self.manifests:
            lines.append(f'  {module}["{module}"]')
        for module, manifest in self.manifests.items():
            for dependency in manifest.get("depends", []):
                if dependency in self.manifests:
                    lines.append(f"  {dependency} --> {module}")
        return "\n".join(lines) + "\n"

    def run(self):
        self.load_manifests()
        if not self.manifests:
            self.issue("error", self.addons, "No mg_ add-on manifests found")
        self.check_python()
        self.check_xml()
        self.check_acls()
        self.check_translations()
        self.check_xml_updates()
        self.check_graph_and_security()
        errors = sum(issue["level"] == "error" for issue in self.issues)
        return {
            "modules": sorted(self.manifests),
            "counts": self.counts,
            "errors": errors,
            "warnings": len(self.issues) - errors,
            "issues": self.issues,
            "scope": "Static validation only; Odoo installation and ORM/security tests remain required.",
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--addons", type=Path)
    parser.add_argument("--graph", type=Path, help="Write manifest DAG as Mermaid")
    parser.add_argument("--report", type=Path, help="Write machine-readable JSON results")
    args = parser.parse_args()
    root = args.root.resolve()
    checker = Checker(root, (args.addons or root / "custom_addons").resolve())
    result = checker.run()
    for destination, content in (
        (args.graph, checker.graph()),
        (args.report, json.dumps(result, ensure_ascii=False, indent=2) + "\n"),
    ):
        if destination:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(content, encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
