"""Regenerate Arabic catalogs, reusing LGPL native Odoo terminology."""

import json
from pathlib import Path
import polib

root = Path(__file__).resolve().parents[2]
translations = {}
for module in (
    "base",
    "mail",
    "web",
    "maintenance",
    "stock",
    "sale",
    "purchase",
    "account",
    "hr",
    "project",
    "hr_timesheet",
    "fleet",
    "uom",
    "analytic",
):
    directory = (
        root / ("odoo/addons" if module == "base" else "addons") / module / "i18n"
    )
    source = directory / "ar.po"
    if source.exists():
        translations.update(
            {
                entry.msgid: entry.msgstr
                for entry in polib.pofile(str(source))
                if entry.msgstr and not entry.obsolete
            }
        )
translations.update(
    json.loads((root / "scripts/equipment_operations/ar_terms.json").read_text())
)
coverage = {}
for directory in (root / "addons").glob("equipment_operations_*/i18n"):
    template = next(directory.glob("*.pot"))
    catalog = polib.pofile(str(template))
    catalog.metadata.update(
        {
            "Language": "ar_001",
            "Content-Type": "text/plain; charset=UTF-8",
            "Plural-Forms": "nplurals=6; plural=n==0 ? 0 : n==1 ? 1 : n==2 ? 2 : n%100>=3 && n%100<=10 ? 3 : n%100>=11 && n%100<=99 ? 4 : 5;",
        }
    )
    for entry in catalog:
        entry.msgstr = translations.get(entry.msgid, "")
    catalog.save(str(directory / "ar.po"))
    coverage[directory.parent.name] = {
        "translated": len(catalog.translated_entries()),
        "total": len(catalog),
    }
(root / "docs/equipment_operations/TRANSLATION_COVERAGE.json").write_text(
    json.dumps(coverage, indent=2) + "\n"
)
print(json.dumps(coverage))
