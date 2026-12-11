from odoo.exceptions import AccessError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase, new_test_user


@tagged("post_install", "-at_install")
class TestAllocatedStockValue(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.manager = new_test_user(
            cls.env, login="eid_value_manager", groups="base.group_user,stock.group_stock_manager",
            company_id=cls.company.id,
        )
        cls.stock_user = new_test_user(
            cls.env, login="eid_value_operator", groups="base.group_user,stock.group_stock_user",
            company_id=cls.company.id,
        )
        category = cls.env["product.category"].create({
            "name": "EID standard allocation fixture", "property_cost_method": "standard",
        })
        cls.product = cls.env["product.product"].with_company(cls.company).create({
            "name": "EID native valuation fixture", "type": "consu", "is_storable": True,
            "company_id": cls.company.id, "categ_id": category.id, "standard_price": 25,
        })
        cls.location = cls.env["stock.location"].create({
            "name": "EID allocation fixture", "usage": "internal", "company_id": cls.company.id,
        })
        cls.env["stock.quant"]._update_available_quantity(cls.product, cls.location, 10)
        cls.env["stock.quant"]._update_reserved_quantity(cls.product, cls.location, 4)
        cls.quant = cls.env["stock.quant"].search([
            ("product_id", "=", cls.product.id), ("location_id", "=", cls.location.id),
        ])

    def test_allocations_reconcile_to_native_value_and_aggregate(self):
        quant = self.quant.with_user(self.manager)
        self.assertAlmostEqual(quant.value, 250)
        self.assertAlmostEqual(quant.eid_reserved_value, 100)
        self.assertAlmostEqual(quant.eid_available_value, 150)
        self.assertAlmostEqual(quant.eid_reserved_value + quant.eid_available_value, quant.value)
        [(native, available, reserved)] = quant._read_group(
            [("id", "=", quant.id)], [],
            ["value:sum", "eid_available_value:sum", "eid_reserved_value:sum"],
        )
        self.assertAlmostEqual(native, 250)
        self.assertAlmostEqual(available, 150)
        self.assertAlmostEqual(reserved, 100)

    def test_zero_and_negative_quantities_preserve_native_policy(self):
        self.env["stock.quant"]._update_reserved_quantity(self.product, self.location, -4)
        self.env["stock.quant"]._update_available_quantity(self.product, self.location, -10)
        self.quant.invalidate_recordset()
        self.assertEqual(self.quant.quantity, 0)
        self.assertEqual(self.quant.eid_reserved_value, 0)
        self.assertEqual(self.quant.eid_available_value, 0)
        self.env["stock.quant"]._update_available_quantity(self.product, self.location, -2)
        self.quant.invalidate_recordset()
        self.assertAlmostEqual(self.quant.value, -50)
        self.assertAlmostEqual(self.quant.eid_available_value, -50)
        self.assertAlmostEqual(self.quant.eid_reserved_value, 0)

    def test_stock_operator_cannot_read_or_aggregate_cost_allocations(self):
        quant = self.quant.with_user(self.stock_user)
        self.assertEqual(quant.read(["quantity"])[0]["quantity"], 10)
        for field_name in ("eid_available_value", "eid_reserved_value"):
            with self.subTest(field=field_name), self.assertRaises(AccessError):
                quant.read([field_name])
            with self.subTest(aggregate=field_name), self.assertRaises(AccessError):
                quant._read_group([("id", "=", quant.id)], [], [field_name + ":sum"])
