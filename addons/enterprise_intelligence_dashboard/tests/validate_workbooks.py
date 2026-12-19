#!/usr/bin/env python3
"""Standalone workbook contract checks; does not execute Odoo or its formulas.

Run directly so Odoo is not imported via this directory's __init__.py.
"""

import json
import re
import unittest
from pathlib import Path


ADDON = Path(__file__).resolve().parents[1]
FILES = ADDON / "data" / "files"
KEYS = (
    "executive", "sales", "collections", "inventory", "warehouse",
    "procurement", "profitability",
)
SOURCE_MODELS = {
    "account.move.line", "account.move", "account.payment",
    "account.invoice.report", "sale.report", "sale.order",
    "purchase.report", "purchase.order", "purchase.order.line",
    "stock.quant", "stock.move", "stock.picking", "stock.warehouse.orderpoint",
}


def content(cell):
    return cell.get("content", "") if isinstance(cell, dict) else cell


def formula_ids(snapshot):
    return {str(pivot["formulaId"]) for pivot in snapshot.get("pivots", {}).values()}


class WorkbookContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.books = {}
        for key in KEYS:
            for lang in ("en", "ar"):
                path = FILES / f"{key}_{lang}.json"
                cls.books[(key, lang)] = json.loads(path.read_text(encoding="utf-8"))

    def test_seven_bilingual_native_workbooks(self):
        self.assertEqual(len(self.books), 14)
        for (key, lang), snapshot in self.books.items():
            with self.subTest(key=key, lang=lang):
                self.assertRegex(str(snapshot["version"]), r"^\d+(?:\.\d+)*$")
                sheets = snapshot["sheets"]
                self.assertEqual({s["id"] for s in sheets}, {"dashboard", "data", "methodology"})
                self.assertTrue(snapshot["pivots"])
                self.assertTrue(sheets[0].get("figures"))
                self.assertEqual(len(formula_ids(snapshot)), len(snapshot["pivots"]))
        for key in KEYS:
            en, ar = self.books[(key, "en")], self.books[(key, "ar")]
            self.assertNotEqual(en["sheets"][0]["name"], ar["sheets"][0]["name"])
            def sources(book):
                return {
                    str(source["formulaId"]): {
                        field: value for field, value in source.items()
                        if field != "name"
                    }
                    for source in book["pivots"].values()
                }
            self.assertEqual(sources(en), sources(ar), key)
            self.assertEqual(en["lists"], ar["lists"], key)

    def test_only_native_sources_without_embedded_operational_rows(self):
        for (key, lang), snapshot in self.books.items():
            with self.subTest(key=key, lang=lang):
                for source in list(snapshot["pivots"].values()) + list(snapshot.get("lists", {}).values()):
                    self.assertIn(source["model"], SOURCE_MODELS)
                    self.assertIsInstance(source["domain"], list)
                    self.assertNotIn("records", source)
                    self.assertNotIn("cache", source)
                    self.assertNotIn("sampleData", source)
                for source in snapshot["pivots"].values():
                    self.assertEqual(source["type"], "ODOO")
                    self.assertTrue(source["measures"])

    def test_kpis_are_formulas_not_hardcoded_business_values(self):
        for (key, lang), snapshot in self.books.items():
            with self.subTest(key=key, lang=lang):
                data = next(s for s in snapshot["sheets"] if s["id"] == "data")
                values = [
                    content(value) for address, value in data["cells"].items()
                    if re.fullmatch(r"B[2-9][0-9]*", address) or re.fullmatch(r"B1[0-9]+", address)
                ]
                self.assertTrue(values)
                for value in values:
                    self.assertTrue(
                        isinstance(value, str) and (value.startswith("=") or value == "N/A"),
                        f"Hardcoded KPI value in {key}_{lang}: {value!r}",
                    )

    def test_pivot_formulas_refer_to_defined_sources(self):
        for (key, lang), snapshot in self.books.items():
            ids = formula_ids(snapshot)
            with self.subTest(key=key, lang=lang):
                for sheet in snapshot["sheets"]:
                    for value in sheet.get("cells", {}).values():
                        value = content(value)
                        if isinstance(value, str) and value.startswith("="):
                            for pivot_id in re.findall(r"\bPIVOT(?:\.VALUE|\.HEADER)?\(\s*\"?(\d+)\"?", value):
                                self.assertIn(pivot_id, ids, value)
                            self.assertNotIn("IFERROR", value.upper(), "Source errors must not become fake zeroes")

    def test_current_balances_ignore_flow_period_and_units_stay_grouped(self):
        quantity_measures = {
            "quantity", "reserved_quantity", "available_quantity",
            "qty_ordered", "qty_received", "qty_billed",
        }
        for (key, lang), snapshot in self.books.items():
            with self.subTest(key=key, lang=lang):
                for source in snapshot["pivots"].values():
                    fields = {m["fieldName"] for m in source["measures"]}
                    if source["model"] == "stock.quant" or "amount_residual" in fields:
                        self.assertNotIn("period", source.get("fieldMatching", {}))
                    if fields & quantity_measures:
                        rows = {r["fieldName"] for r in source["rows"]}
                        self.assertTrue({"product_id", "product_uom_id"} <= rows)

    def test_every_scorecard_has_a_valid_native_drillthrough_source(self):
        for (key, lang), snapshot in self.books.items():
            with self.subTest(key=key, lang=lang):
                scorecards = {
                    figure["id"] for sheet in snapshot["sheets"]
                    for figure in sheet.get("figures", [])
                    if figure.get("data", {}).get("type") == "scorecard"
                }
                mappings = snapshot["eidScorecardPivots"]
                self.assertEqual(set(mappings), scorecards)
                for source_id in mappings.values():
                    self.assertIn(source_id, snapshot["pivots"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
