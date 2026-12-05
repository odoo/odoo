#!/usr/bin/env python3
"""Build the data-only Apps importer entrypoint after native Git deployment."""

import ast
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "addons" / "warehouse_operations_suite"
OUTPUT = ROOT / "deploy" / "warehouse_operations_suite-import.zip"


def main():
    manifest = ast.literal_eval((MODULE / "__manifest__.py").read_text())
    assert not ast.parse((MODULE / "__init__.py").read_text()).body
    assert not any(
        p.name not in ("__init__.py", "__manifest__.py") for p in MODULE.rglob("*.py")
    )
    assert not any(
        manifest.get(key)
        for key in ("pre_init_hook", "post_init_hook", "uninstall_hook", "assets")
    )
    for name in manifest["depends"]:
        assert (ROOT / "addons" / name / "__manifest__.py").is_file(), name
    files = [MODULE / "__manifest__.py"]
    files += [MODULE / name for name in manifest["data"]]
    files += sorted((MODULE / "static").rglob("*"))
    files += sorted((MODULE / "i18n").glob("*.po"))
    OUTPUT.parent.mkdir(exist_ok=True)
    with ZipFile(OUTPUT, "w", ZIP_DEFLATED) as package:
        for path in files:
            if path.is_file():
                package.write(
                    path, MODULE.name + "/" + path.relative_to(MODULE).as_posix()
                )
    with ZipFile(OUTPUT) as package:
        assert package.testzip() is None
        assert [
            name
            for name in package.namelist()
            if name.count("/") == 1 and name.endswith("/__manifest__.py")
        ] == ["warehouse_operations_suite/__manifest__.py"]
    print(OUTPUT)


if __name__ == "__main__":
    main()
