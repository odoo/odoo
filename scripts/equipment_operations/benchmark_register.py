"""Synthetic register/read baseline on a disposable database, not a load SLA."""

import json
import sys
import time
from pathlib import Path
import odoo
from odoo import api, SUPERUSER_ID
from odoo.modules.registry import Registry
from odoo.tools import config

config.parse_config(sys.argv[1:])
odoo.modules.module.initialize_sys_path()
with Registry(config["db_name"][0]).cursor() as cr:
    env = api.Environment(cr, SUPERUSER_ID, {})
    Equipment = env["maintenance.equipment"].with_context(
        tracking_disable=True, mail_create_nolog=True
    )
    before = Equipment.search_count(
        [("operation_enabled", "=", True), ("company_id", "=", env.company.id)]
    )
    site = env["equipment.operation.location"].create(
        {"name": "Synthetic Benchmark Yard", "code": "BENCH"}
    )
    category = env["maintenance.equipment.category"].create(
        {"name": "Synthetic Benchmark Equipment"}
    )
    start = time.perf_counter()
    Equipment.create(
        [
            {
                "name": f"Benchmark equipment {index}",
                "operation_code": f"BENCH-{index:05d}",
                "operation_enabled": True,
                "operation_location_id": site.id,
                "category_id": category.id,
            }
            for index in range(5000)
        ]
    )
    env.flush_all()
    creation = time.perf_counter() - start
    dashboard = env["equipment.operation.dashboard"].create({})
    start = time.perf_counter()
    count = dashboard.equipment_count
    read_time = time.perf_counter() - start
    assert count == before + 5000, (before, count)
    result = {
        "synthetic_equipment": 5000,
        "batch_create_seconds": round(creation, 3),
        "dashboard_read_seconds": round(read_time, 3),
        "count_verified": count,
        "scope": "single-session synthetic register baseline; no concurrent load SLA",
    }
    output = Path("docs/equipment_operations/evidence/benchmark.json")
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    # No commit: all synthetic data is rolled back in this disposable database.
