#!/usr/bin/env python3
"""Exercise voyage reservation with two physical PostgreSQL connections.

Run only after suite installation has finished:
  .venv/bin/python scripts/check_concurrency.py --report .runtime/concurrency.json

The script commits its own fixtures in a uniquely named company. It deletes its
own operational fixtures through ORM workflows afterward; append-only audit
events and their archived fixture company remain as test evidence. It never
deletes existing records or bypasses workflow protections with SQL.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import sys
import uuid


def main():
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", default=os.environ.get("MG_DB_NAME", "mg_logistics_test"))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not args.database.startswith("mg_") or "test" not in args.database:
        parser.error("Only a disposable mg_*test* database may be used")
    sys.path.insert(0, str(root))
    import odoo.init  # noqa: F401 - Odoo19 bootstrap, before importing ORM
    from odoo import api, SUPERUSER_ID
    from odoo.exceptions import LockError, ValidationError
    from odoo.modules.registry import Registry
    from odoo.tools import config

    config.parse_config([
        "--addons-path", f"{root / 'addons'},{root / 'custom_addons'}",
        "--data-dir", str(root / ".runtime/odoo"),
        "--db_host", os.environ.get("MG_DB_HOST", "127.0.0.1"),
        "--db_port", os.environ.get("MG_DB_PORT", "55432"),
        "--db_user", os.environ.get("MG_DB_USER", "mg_test"),
        "--database", args.database, "--no-http",
    ])
    registry = Registry(args.database)
    token = uuid.uuid4().hex[:12]
    result = {"test": "voyage reservation across two PostgreSQL connections",
              "database": args.database, "fixture_token": token, "passed": False}
    owned = None

    def environment(cursor, company_id):
        return api.Environment(cursor, SUPERUSER_ID, {
            "allowed_company_ids": [company_id],
            "tracking_disable": True, "mail_create_nolog": True,
        })

    def create_fixtures():
        with registry.cursor() as cursor:
            initial = api.Environment(cursor, SUPERUSER_ID, {})
            company = initial["res.company"].create({"name": f"MG CONCURRENCY TEST {token}"})
            env = environment(cursor, company.id)
            country = env["res.country"].search([], limit=1)
            if not country:
                raise RuntimeError("A standard Odoo country is required for location fixtures")
            vessel_type = env["mg.vessel.type"].create({
                "name": f"Concurrency type {token}", "company_id": company.id,
                "block_critical_maintenance": False,
            })
            vessel = env["mg.vessel"].create({
                "name": f"Concurrency vessel {token}", "code": f"CONC-{token}",
                "company_id": company.id, "vessel_type_id": vessel_type.id,
                "operational_state": "available",
            })
            locations = env["mg.location"].create([
                {"name": f"Concurrency origin {token}", "code": f"CO-{token}",
                 "company_id": company.id, "country_id": country.id},
                {"name": f"Concurrency destination {token}", "code": f"CD-{token}",
                 "company_id": company.id, "country_id": country.id},
            ])
            start = datetime.utcnow().replace(microsecond=0) + timedelta(days=30)
            values = {
                "company_id": company.id, "currency_id": company.currency_id.id,
                "vessel_id": vessel.id, "origin_id": locations[0].id,
                "destination_id": locations[1].id, "planned_start": start,
                "planned_end": start + timedelta(days=2),
            }
            voyages = env["mg.voyage"].create([
                dict(values, name=f"CONC-FIRST-{token}"),
                dict(values, name=f"CONC-SECOND-{token}"),
            ])
            fixture = {"company": company.id, "vessel_type": vessel_type.id,
                       "vessel": vessel.id, "locations": locations.ids,
                       "voyages": voyages.ids}
            cursor.commit()
            return fixture

    def cleanup(fixture):
        with registry.cursor() as cursor:
            env = environment(cursor, fixture["company"])
            voyages = env["mg.voyage"].browse(fixture["voyages"]).exists()
            for voyage in voyages:
                if voyage.state == "planned":
                    voyage.action_replan()
                if voyage.state != "draft" or voyage.approval_revision:
                    raise RuntimeError("Unexpected fixture workflow state; refusing to bypass deletion controls")
            voyages.unlink()
            env["mg.vessel"].browse(fixture["vessel"]).exists().unlink()
            env["mg.vessel.type"].browse(fixture["vessel_type"]).exists().unlink()
            env["mg.location"].browse(fixture["locations"]).exists().unlink()
            env["res.company"].browse(fixture["company"]).write({"active": False})
            cursor.commit()
            return {"operational_fixtures_deleted": True,
                    "archived_evidence_company_id": fixture["company"],
                    "audit_events_preserved": True}

    try:
        owned = create_fixtures()
        result["fixture_company_id"] = owned["company"]
        with registry.cursor() as first, registry.cursor() as second:
            env1 = environment(first, owned["company"])
            env2 = environment(second, owned["company"])
            pids = [first._cnx.get_backend_pid(), second._cnx.get_backend_pid()]
            if pids[0] == pids[1]:
                raise AssertionError("Expected separate PostgreSQL backend connections")
            result["backend_pids"] = pids
            env1["mg.voyage"].browse(owned["voyages"][0]).action_plan()
            try:
                with second.savepoint():
                    env2["mg.voyage"].browse(owned["voyages"][1]).action_plan()
            except LockError:
                result["concurrent_reservation_blocked"] = True
            else:
                raise AssertionError("Concurrent overlapping action_plan unexpectedly succeeded")
            second.rollback()
            first.commit()
        # A new transaction must observe the committed reservation and reject
        # the overlapping voyage on its business constraint, not just its lock.
        with registry.cursor() as retry:
            env = environment(retry, owned["company"])
            try:
                with retry.savepoint():
                    env["mg.voyage"].browse(owned["voyages"][1]).action_plan()
            except ValidationError:
                result["committed_overlap_rejected"] = True
            else:
                raise AssertionError("Overlapping reservation succeeded after the first transaction committed")
            retry.rollback()
        result["passed"] = True
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if owned:
            try:
                result["cleanup"] = cleanup(owned)
            except Exception as exc:
                result["passed"] = False
                result["cleanup_error"] = f"{type(exc).__name__}: {exc}"
                result["owned_fixture_ids"] = owned
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(encoded)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(encoded, encoding="utf-8")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
