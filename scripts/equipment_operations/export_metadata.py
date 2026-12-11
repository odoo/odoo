"""Export actual registry data dictionary and translation templates from Odoo 19."""

import io
import json
import sys
from pathlib import Path
import odoo
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.tools import config
from odoo.tools.translate import trans_export

config.parse_config(sys.argv[1:])
odoo.modules.module.initialize_sys_path()
root = Path(__file__).resolve().parents[2]
modules = sorted(
    p.name
    for p in (root / "addons").glob("equipment_operations_*")
    if (p / "__manifest__.py").exists()
)
with Registry(config["db_name"][0]).cursor() as cr:
    env = api.Environment(cr, SUPERUSER_ID, {})
    dictionary = {}
    for name in sorted(env.registry.models):
        if name.startswith("equipment.operation."):
            model = env[name]
            dictionary[name] = {
                "description": model._description,
                "fields": {
                    key: {
                        "label": field.string,
                        "type": field.type,
                        "relation": field.comodel_name or None,
                        "required": field.required,
                        "readonly": field.readonly,
                        "stored": field.store,
                        "groups": field.groups or None,
                    }
                    for key, field in sorted(model._fields.items())
                    if not key.startswith(("message_", "activity_"))
                },
            }
    (root / "docs/equipment_operations/DATA_DICTIONARY.json").write_text(
        json.dumps(dictionary, ensure_ascii=False, indent=2, default=str) + "\n"
    )
    for module in modules:
        buffer = io.BytesIO()
        trans_export(None, [module], buffer, "po", env)
        directory = root / "addons" / module / "i18n"
        directory.mkdir(exist_ok=True)
        (directory / (module + ".pot")).write_bytes(buffer.getvalue())
print(json.dumps({"modules": len(modules), "models": len(dictionary)}))
