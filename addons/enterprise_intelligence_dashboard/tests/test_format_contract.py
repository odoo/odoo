#!/usr/bin/env python3
"""Standalone format regression checks; execute this file without importing Odoo.

Native o-spreadsheet rejects Excel's [Red] color directive. Use the small
number-format set actually evaluated by this addon's browser smoke checks.
"""
import json
import unittest
from pathlib import Path


FILES = Path(__file__).resolve().parents[1] / "data" / "files"
NATIVE_FORMATS = {"#,##0.00", "0.0%", "#,##0"}


class NativeNumberFormatContract(unittest.TestCase):
    def test_all_workbook_formats_use_the_native_supported_subset(self):
        paths = list(FILES.glob("*.json"))
        self.assertEqual(len(paths), 14)
        for path in paths:
            with self.subTest(workbook=path.name):
                book = json.loads(path.read_text(encoding="utf-8"))
                self.assertTrue(book["formats"])
                self.assertLessEqual(set(book["formats"].values()), NATIVE_FORMATS)
                for sheet in book["sheets"]:
                    for format_id in sheet.get("formats", {}).values():
                        self.assertIn(str(format_id), book["formats"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
