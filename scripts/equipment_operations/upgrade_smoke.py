"""Seed/verify persisted upgrade fixtures on a disposable installed database."""

import json
import sys
from pathlib import Path
import odoo
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.tools import config

stage = sys.argv.pop(1)
config.parse_config(sys.argv[1:])
odoo.modules.module.initialize_sys_path()
snapshot = Path("/workspace/eq-upgrade-snapshot.json")
with Registry(config["db_name"][0]).cursor() as cr:
    env = api.Environment(cr, SUPERUSER_ID, {})
    if stage == "seed":
        location = env["equipment.operation.location"].create(
            {"name": "Upgrade Yard", "code": "UPGRADE"}
        )
        category = env["maintenance.equipment.category"].create(
            {"name": "Upgrade Test Category"}
        )
        equipment = env["maintenance.equipment"].create(
            {
                "name": "Persisted Equipment",
                "operation_code": "UPGRADE-001",
                "operation_enabled": True,
                "operation_location_id": location.id,
                "category_id": category.id,
                "standard_daily_hours": 7.5,
            }
        )
        meter = env["equipment.operation.meter"].create(
            {
                "name": "Persisted Meter",
                "equipment_id": equipment.id,
                "uom_id": env.ref("uom.product_uom_hour").id,
            }
        )
        reading = env["equipment.operation.meter.reading"].create(
            {"meter_id": meter.id, "value": 123.125}
        )
        snapshot.write_text(
            json.dumps(
                {
                    "equipment_id": equipment.id,
                    "meter_id": meter.id,
                    "reading_id": reading.id,
                    "location_id": location.id,
                }
            )
        )
        cr.commit()  # Own disposable fixture cursor; persisted across the upgrade command.
        print("Upgrade fixture seeded")
    else:
        s = json.loads(snapshot.read_text())
        equipment = env["maintenance.equipment"].browse(s["equipment_id"])
        assert (
            equipment.operation_code == "UPGRADE-001"
            and equipment.standard_daily_hours == 7.5
        )
        assert equipment.operation_location_id.id == s["location_id"]
        assert (
            env["equipment.operation.meter.reading"].browse(s["reading_id"]).value
            == 123.125
        )
        assert (
            env["equipment.operation.meter"].browse(s["meter_id"]).current_value
            == 123.125
        )
        print(json.dumps({"upgrade_preservation": "PASS", **s}))
