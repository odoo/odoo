"""Run only on a disposable, installed Odoo 19 test database.

Creates committed fixtures because independent transactions cannot see the
TransactionCase savepoint fixtures. Never run against production.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import psycopg2
import odoo
from odoo import api, Command, SUPERUSER_ID
from odoo.exceptions import ValidationError
from odoo.modules.registry import Registry
from odoo.tools import config

config.parse_config(sys.argv[1:])
odoo.modules.module.initialize_sys_path()
registry = Registry(config["db_name"][0])
resource = os.environ.get("EQ_CONCURRENCY_RESOURCE", "both")
assert resource in ("both", "equipment", "operator")
start = datetime(2027, 2, 1, 8)
end = start + timedelta(hours=4)
with registry.cursor() as cr:
    env = api.Environment(cr, SUPERUSER_ID, {})
    company = env.company
    location = env["equipment.operation.location"].create(
        {"name": "Concurrent Yard", "code": "CONCURRENT"}
    )
    category = env["maintenance.equipment.category"].create(
        {"name": "Concurrent Forklifts"}
    )
    operation = env["equipment.operation.type"].create(
        {"name": "Concurrency test", "qualification_required": False}
    )
    equipment = env["maintenance.equipment"].create(
        {
            "name": "Concurrent FL",
            "operation_code": "CFL",
            "operation_enabled": True,
            "company_id": company.id,
            "operation_location_id": location.id,
            "category_id": category.id,
        }
    )
    operator = env["res.users"].create(
        {
            "name": "Concurrent Operator",
            "login": "eq-concurrent",
            "company_id": company.id,
            "company_ids": [Command.set(company.ids)],
        }
    )
    equipment2 = (
        equipment.copy({"operation_code": "CFL-SECOND", "serial_no": False})
        if resource == "operator"
        else equipment
    )
    operator2 = (
        env["res.users"].create(
            {
                "name": "Other Concurrent Operator",
                "login": "eq-concurrent-other",
                "company_id": company.id,
                "company_ids": [Command.set(company.ids)],
            }
        )
        if resource == "equipment"
        else operator
    )
    ids = []
    for index in range(2):
        request = env["equipment.operation.request"].create(
            {
                "requester_id": operator.id,
                "location_id": location.id,
                "operation_type_id": operation.id,
                "category_id": category.id,
                "purpose": "Concurrency test",
                "planned_start": start,
                "planned_end": end,
                "uom_id": env.ref("uom.product_uom_unit").id,
            }
        )
        request.action_submit()
        request.action_approve()
        ids.append(
            (
                request.action_create_order()["res_id"],
                (equipment if index == 0 else equipment2).id,
                (operator if index == 0 else operator2).id,
            )
        )
    equipment_id, operator_id = equipment.id, operator.id
    cr.commit()  # Own fixture cursor, visible to the independent workers.

barrier = Barrier(2)


def reserve(values):
    order_id, equipment_id, operator_id = values
    retries = 0
    for attempt in range(3):
        try:
            with registry.cursor() as cr:
                env = api.Environment(cr, SUPERUSER_ID, {})
                env["equipment.operation.order"].browse(order_id).read(["state"])
                if attempt == 0:
                    barrier.wait(timeout=15)
                env["equipment.operation.assignment"].create(
                    {
                        "order_id": order_id,
                        "equipment_id": equipment_id,
                        "operator_id": operator_id,
                        "planned_start": start,
                        "planned_end": end,
                    }
                )
                cr.commit()  # Own worker cursor models a committed RPC transaction.
                return {"result": "reserved", "serialization_retries": retries}
        except psycopg2.errors.SerializationFailure:
            retries += 1
        except ValidationError:
            return {"result": "rejected_overlap", "serialization_retries": retries}
    raise AssertionError("Serialization did not settle after three attempts")


with ThreadPoolExecutor(max_workers=2) as pool:
    results = list(pool.map(reserve, ids))
assert sorted(r["result"] for r in results) == ["rejected_overlap", "reserved"], results
with registry.cursor() as cr:
    env = api.Environment(cr, SUPERUSER_ID, {})
    count = env["equipment.operation.assignment"].search_count(
        [("order_id", "in", [value[0] for value in ids]), ("state", "=", "reserved")]
    )
    assert count == 1, count
print(
    json.dumps(
        {
            "concurrent_reservation": "PASS",
            "resource": resource,
            "results": results,
            "committed_reservations": count,
        }
    )
)
