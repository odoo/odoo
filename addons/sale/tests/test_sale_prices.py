# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from freezegun import freeze_time

from odoo import fields
from odoo.fields import Command
from odoo.tests import Form, tagged
from odoo.tools import float_compare, float_round, mute_logger

from odoo.addons.sale.tests.common import SaleCommon


@tagged("post_install", "-at_install")
class TestSalePrices(SaleCommon):
    _test_user_groups = (
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
        # FIXME: grants write on res.company, needed by sale.order.discount._get_discount_product
        # which lazily auto-creates the company's discount product on first use (business logic,
        # not test setup). Prefer the user-level group 'base.group_user' once that flow no longer
        # requires res.company write access.
        'base.group_erp_manager',
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        cls.pricelist = cls._enable_pricelists()
        cls.sale_order.pricelist_id = cls.pricelist
        cls._enable_discounts()
        cls.discount = 10  # %

        # Needed when run without demo data
        #   s.t. taxes creation doesn't fail
        belgium = cls.env.ref("base.be")
        cls.env.company.sudo().account_fiscal_country_id = belgium
        for model in ("account.tax", "account.tax.group"):
            cls.env.add_to_compute(
                cls.env[model]._fields["country_id"],
                cls.env[model].search([("company_id", "=", cls.env.company.id)]),
            )

    def _create_discount_pricelist_rule(self, **additional_values):
        return self.env["product.pricelist.item"].create({
            "pricelist_id": self.pricelist.id,
            "compute_price": "discount",
            "price_discount": self.discount,
            **additional_values,
        })

    def test_pricelist_minimal_qty(self):
        """Verify the quantity and uom are correctly provided to the pricelist API."""
        pricelist_rule = self._create_discount_pricelist_rule(min_quantity=4.0)
        product_price = self.product.lst_price
        product_dozen_price = product_price * 12

        order = self._create_so(
            order_line=[
                Command.create({"product_id": self.product.id, "product_uom_qty": 3.0}),
                Command.create({"product_id": self.product.id, "product_uom_qty": 4.0}),
                Command.create({"product_id": self.product.id, "product_uom_qty": 5.0}),
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1.0,
                    "product_uom_id": self.uom_dozen.id,
                }),
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 0.4,
                    "product_uom_id": self.uom_dozen.id,
                }),
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 0.3,
                    "product_uom_id": self.uom_dozen.id,
                }),
            ]
        )

        discounted_lines = order.order_line.filtered("pricelist_item_id")
        self.assertEqual(discounted_lines, order.order_line[1:5])
        self.assertEqual(discounted_lines.pricelist_item_id, pricelist_rule)
        self.assertTrue(all(not line.discount for line in order.order_line - discounted_lines))
        self.assertEqual(
            discounted_lines.mapped("price_unit"),
            [product_price, product_price, product_dozen_price, product_dozen_price],
        )
        self.assertEqual(
            discounted_lines.mapped("discount"), [self.discount] * len(discounted_lines)
        )

        discounted_lines[0].product_uom_qty = 3.0
        self.assertFalse(discounted_lines[0].discount)

    def test_pricelist_dates(self):
        """Verify the order date is correctly provided to the pricelist API."""
        today = fields.Datetime.today()
        tomorrow = today + timedelta(days=1)

        pricelist_rule = self._create_discount_pricelist_rule(
            date_start=today - timedelta(hours=1), date_end=today + timedelta(hours=23)
        )

        with freeze_time(today):
            # Create an order today, add line today, rule active today works
            order = self._create_so(date_order=today)
            order_line = order.order_line

            self.assertAlmostEqual(order_line.pricelist_item_id, pricelist_rule)
            self.assertAlmostEqual(order_line.price_unit, self.product.lst_price)
            self.assertEqual(order_line.discount, 10)

            # Create an order tomorrow, add line today, rule active today doesn't work
            order.date_order = tomorrow
            order_line = self.env["sale.order.line"].create({
                "order_id": order.id,
                "product_id": self.product.id,
            })

            self.assertFalse(order_line.pricelist_item_id)
            self.assertEqual(order_line.price_unit, self.product.lst_price)
            self.assertEqual(order_line.discount, 0.0)

        with freeze_time(tomorrow):
            # Create an order tomorrow, add line tomorrow, rule active today doesn't work
            order.date_order = tomorrow
            order_line = self.env["sale.order.line"].create({
                "order_id": order.id,
                "product_id": self.product.id,
            })

            self.assertFalse(order_line.pricelist_item_id)
            self.assertEqual(order_line.price_unit, self.product.lst_price)
            self.assertEqual(order_line.discount, 0.0)

            # Create an order today, add line tomorrow, rule active today works
            order.date_order = today
            order_line = self.env["sale.order.line"].create({
                "order_id": order.id,
                "product_id": self.product.id,
            })

            self.assertEqual(order_line.pricelist_item_id, pricelist_rule)
            self.assertEqual(order_line.price_unit, self.product.lst_price)
            self.assertEqual(order_line.discount, 10)

        self.assertEqual(
            order.amount_untaxed, self.product.lst_price * 3.8
        )  # Discount of 10% on 2 of the 4 sol

    def test_pricelist_product_context(self):
        """Verify that the product attributes extra prices are correctly considered."""
        no_variant_attribute = self.env["product.attribute"].create({
            "name": "No Variant Test Attribute",
            "create_variant": "no_variant",
            "value_ids": [
                Command.create({"name": "A"}),
                Command.create({"name": "B"}),
                Command.create({"name": "C"}),
            ],
        })
        product_template = self.env["product.template"].create({
            "name": "Test Template with no_variant attributes",
            "categ_id": self.product_category.id,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": no_variant_attribute.id,
                    "value_ids": [Command.set(no_variant_attribute.value_ids.ids)],
                })
            ],
            "list_price": 75.0,
            "taxes_id": False,
        })

        # Specify an extra_price on a variant
        ptavs = product_template.attribute_line_ids.product_template_value_ids
        ptavs[0].price_extra = 5.0
        ptavs[2].price_extra = 25.0

        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": product_template.product_variant_id.id,
                    "product_no_variant_attribute_value_ids": [Command.link(ptav.id)],
                })
                for ptav in ptavs
            ]
        )

        order_lines = order.order_line
        self.assertEqual(order_lines[0].price_unit, 80.0)
        self.assertEqual(order_lines[1].price_unit, 75.0)
        self.assertEqual(order_lines[2].price_unit, 100.0)

    def test_no_pricelist_rules(self):
        """Check currencies and uom conversions when no pricelist rule is available."""
        # UoM Conversion
        # Selling dozens => price_unit = 12*price by unit
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_id": self.uom_dozen.id,
                    "product_uom_qty": 2.0,
                })
            ]
        )
        self.assertEqual(order.order_line.price_unit, 240.0)

        other_currency = self._enable_currency("EUR")
        pricelist_in_other_curr = self.env["product.pricelist"].create({
            "name": "Test Pricelist (EUR)",
            "currency_id": other_currency.id,
        })
        with freeze_time("2022-08-19"):
            self.env["res.currency.rate"].sudo().create({
                "name": fields.Date.today() - timedelta(days=1),
                "rate": 2.0,
                "currency_id": other_currency.id,
                "company_id": self.env.company.id,
            })
            order_in_other_currency = self.env["sale.order"].create({
                "partner_id": self.partner.id,
                "pricelist_id": pricelist_in_other_curr.id,
                "order_line": [
                    Command.create({
                        "product_id": self.product.id,
                        "product_uom_id": self.uom_dozen.id,
                        "product_uom_qty": 2.0,
                    })
                ],
            })
            # 20.0 (product price) * 24.0 (2 dozens) * 2.0 (price rate USD -> EUR)
            self.assertEqual(order_in_other_currency.amount_total, 960.0)

    def test_negative_discounts(self):
        """Test surcharges (or negative discounts)."""
        self.discount = -10
        rule = self._create_discount_pricelist_rule()
        order = self._create_so()
        order_line = order.order_line
        self.assertEqual(order_line.price_unit, 22.0)
        self.assertEqual(order_line.pricelist_item_id, rule)

        # Even when the discount is supposed to be shown
        #   Surcharges shouldn't be shown to the user
        order_line = self.env["sale.order.line"].create({
            "order_id": order.id,
            "product_id": self.product.id,
        })
        self.assertEqual(order_line.price_unit, 22.0)
        self.assertEqual(order_line.pricelist_item_id, rule)

    def test_pricelist_based_on_another(self):
        """Test price and discount are correctly applied with a pricelist based on an other one."""
        self.product.lst_price = 100

        base_pricelist = self.env["product.pricelist"].create({
            "name": "First pricelist",
            "item_ids": [
                Command.create({
                    "compute_price": "discount",
                    "base": "list_price",
                    "price_discount": 10,
                    "applied_on": "3_global",
                    "name": "First discount",
                })
            ],
        })

        self.pricelist.sudo().write({
            "item_ids": [
                Command.create({
                    "compute_price": "discount",
                    "base": "pricelist",
                    "base_pricelist_id": base_pricelist.id,
                    "price_discount": 10,
                    "applied_on": "3_global",
                    "name": "Second discount",
                })
            ]
        })

        order = self._create_so(date_order="2018-07-11")
        order_line = order.order_line

        self.assertEqual(order_line.pricelist_item_id, self.pricelist.item_ids)
        self.assertEqual(order_line.price_subtotal, 81, "Second pricelist rule not applied")
        self.assertEqual(
            order_line.discount, 19, "Discount not computed correctly based on both pricelists"
        )

    def test_pricelist_with_another_currency(self):
        """Test prices are correctly applied with a pricelist with another currency."""
        self.product.lst_price = 100

        currency_eur = self._enable_currency("EUR")
        self.env["res.currency.rate"].sudo().create({
            "name": "2018-07-10",
            "rate": 2.0,
            "currency_id": currency_eur.id,
            "company_id": self.env.company.id,
        })
        with mute_logger("odoo.models.unlink"):
            self.env["res.currency.rate"].sudo().search([
                ("currency_id", "=", self.env.company.currency_id.id)
            ]).unlink()
        new_uom = self.env["uom.uom"].create({
            "name": "10 units",
            "relative_factor": 10,
            "relative_uom_id": self.uom_unit.id,
        })

        # This pricelist doesn't show the discount
        pricelist_eur = self.env["product.pricelist"].create({
            "name": "First pricelist",
            "currency_id": currency_eur.id,
            "item_ids": [
                Command.create({
                    "compute_price": "discount",
                    "base": "list_price",
                    "price_discount": 10,
                    "applied_on": "3_global",
                    "name": "First discount",
                })
            ],
        })

        order = self._create_so(date_order="2018-07-12", pricelist_id=pricelist_eur.id)
        order_line = order.order_line

        # force compute uom and prices
        self.assertEqual(order_line.discount, 10, "First pricelist rule not applied")
        order_line.product_uom_id = new_uom
        self.assertEqual(order_line.price_total, 1800, "First pricelist rule not applied")

    def test_pricelist_price_recompute_on_quantity_change(self):
        """
        Test price updates correctly when quantity changes with
        pricelist based on another pricelist.
        """
        pricelist_a = self.env["product.pricelist"].create({
            "name": "Pricelist A",
            "item_ids": [
                Command.create({
                    "applied_on": "3_global",
                    "compute_price": "fixed",
                    "fixed_price": 0.75,
                    "min_quantity": 0,
                }),
                Command.create({
                    "applied_on": "3_global",
                    "compute_price": "fixed",
                    "fixed_price": 0.50,
                    "min_quantity": 1000,
                }),
            ],
        })

        pricelist_b = self.env["product.pricelist"].create({
            "name": "Pricelist B",
            "item_ids": [
                Command.create({
                    "applied_on": "3_global",
                    "compute_price": "discount",
                    "price_discount": -10,
                    "base": "pricelist",
                    "base_pricelist_id": pricelist_a.id,
                })
            ],
        })

        with Form(self.env["sale.order"]) as order_form:
            order_form.partner_id = self.partner
            order_form.pricelist_id = pricelist_b
            with order_form.order_line.new() as line_form:
                line_form.product_id = self.product
                self.assertAlmostEqual(line_form.price_unit, 0.825)
                line_form.product_uom_qty = 1000
                self.assertAlmostEqual(line_form.price_unit, 0.55)

    def test_compute_price_unit_no_currency(self):
        new_order = self.env["sale.order"].new({
            "currency_id": False,
            "pricelist_id": False,
            "order_line": [Command.create({"product_id": self.product.id})],
        })
        new_line = new_order.order_line
        self.assertEqual(new_line.price_unit, self.product.list_price)

        new_line.price_unit = new_price = self.product.list_price + 0.5
        new_line.product_uom_qty += 1.0
        self.assertEqual(new_line.price_unit, new_price, "Manual unit price shouldn't change")

        new_order._recompute_prices()
        self.assertEqual(new_line.price_unit, self.product.list_price)

    def test_multi_currency_discount(self):
        """Verify the currency used for pricelist price & discount computation."""
        product_1 = self.product
        product_2 = self.service_product

        # Make sure the company is in USD
        main_company = self.env.ref("base.main_company")
        main_curr = main_company.currency_id
        current_curr = self.env.company.currency_id  # USD
        other_curr = self._enable_currency("EUR")
        # main_company.currency_id = other_curr # product.currency_id when no company_id set
        other_company = self.env["res.company"].sudo().create({
            "name": "Test",
            "currency_id": other_curr.id,
        })
        user_in_other_company = self.env["res.users"].sudo().create({
            "company_id": other_company.id,
            "company_ids": [Command.set([other_company.id])],
            "name": "E.T",
            "login": "hohoho",
            "group_ids": (
                self.env.ref("sales_team.group_sale_salesman")
                | self.env.ref("product.group_product_manager")
            ),
        })
        user_in_other_company.group_ids += self.env.ref("product.group_product_manager")
        with mute_logger("odoo.models.unlink"):
            self.env["res.currency.rate"].sudo().search([]).unlink()
        self.env["res.currency.rate"].sudo().create({
            "name": "2009-12-31",
            "rate": 2.0,
            "currency_id": main_curr.id,
            "company_id": False,
        })

        product_1.company_id = False
        product_2.company_id = False

        self.assertEqual(product_1.currency_id, main_curr)
        self.assertEqual(product_2.currency_id, main_curr)
        self.assertEqual(product_1.cost_currency_id, current_curr)
        self.assertEqual(product_2.cost_currency_id, current_curr)

        product_1_ctxt = product_1.with_user(user_in_other_company)
        product_2_ctxt = product_2.with_user(user_in_other_company)
        self.assertEqual(product_1_ctxt.currency_id, main_curr)
        self.assertEqual(product_2_ctxt.currency_id, main_curr)
        self.assertEqual(product_1_ctxt.cost_currency_id, other_curr)
        self.assertEqual(product_2_ctxt.cost_currency_id, other_curr)

        product_1.lst_price = 100.0
        product_2_ctxt.standard_price = 10.0  # cost is company_dependent

        pricelist = self.env["product.pricelist"].create({
            "name": "Test multi-currency",
            "company_id": False,
            "currency_id": other_curr.id,
            "item_ids": [
                Command.create({
                    "base": "list_price",
                    "product_id": product_1.id,
                    "compute_price": "discount",
                    "price_discount": 20,
                }),
                Command.create({
                    "base": "standard_price",
                    "product_id": product_2.id,
                    "compute_price": "discount",
                    "price_discount": 10,
                }),
            ],
        })

        # Create a SO in the other company
        ##################################
        # product_currency = main_company.currency_id when no company_id on the product

        # CASE 1:
        # company currency = so currency
        # product_1.currency != so currency
        # product_2.cost_currency_id = so currency
        sales_order = product_1_ctxt.env["sale.order"].create({
            "partner_id": user_in_other_company.partner_id.id,
            "pricelist_id": pricelist.id,
            "order_line": [
                Command.create({"product_id": product_1.id, "product_uom_qty": 1.0}),
                Command.create({"product_id": product_2.id, "product_uom_qty": 1.0}),
            ],
        })

        so_line_1 = sales_order.order_line[0]
        so_line_2 = sales_order.order_line[1]
        self.assertEqual(so_line_1.discount, 20)
        self.assertEqual(so_line_1.price_unit, 50.0)
        self.assertEqual(so_line_2.discount, 10)
        self.assertEqual(so_line_2.price_unit, 10)

        # CASE 2
        # company currency != so currency
        # product_1.currency == so currency
        # product_2.cost_currency_id != so currency
        pricelist.currency_id = main_curr
        sales_order = product_1_ctxt.env["sale.order"].create({
            "partner_id": user_in_other_company.partner_id.id,
            "pricelist_id": pricelist.id,
            "order_line": [
                # Verify discount is considered in create hack
                Command.create({"product_id": product_1.id, "product_uom_qty": 1.0}),
                Command.create({"product_id": product_2.id, "product_uom_qty": 1.0}),
            ],
        })

        so_line_1 = sales_order.order_line[0]
        so_line_2 = sales_order.order_line[1]
        self.assertEqual(so_line_1.discount, 20)
        self.assertEqual(so_line_1.price_unit, 100.0)
        self.assertEqual(so_line_2.discount, 10)
        self.assertEqual(so_line_2.price_unit, 20)

    def test_update_prices(self):
        """Test prices recomputation on SO's.

        `_recompute_prices` is shown as a button to update
        prices when the pricelist was changed.
        """
        sale_order = self.sale_order
        so_amount = sale_order.amount_total
        start_so_amount = so_amount
        sale_order._recompute_prices()
        self.assertEqual(
            sale_order.amount_total,
            so_amount,
            "Updating the prices of an unmodified SO shouldn't modify the amounts",
        )

        self.assertTrue(self.sale_order.pricelist_id)
        pricelist = sale_order.pricelist_id
        pricelist.item_ids = [Command.create({"price_discount": 5.0, "compute_price": "discount"})]
        sale_order._recompute_prices()

        self.assertTrue(all(line.discount == 5 for line in sale_order.order_line))
        advantage_tax_excl, _ = sale_order._get_advantages()
        # advantage_tax_ecl = amount_untaxed (with discounts) - amount untaxed (without discounts)
        self.assertEqual(advantage_tax_excl, sale_order.amount_untaxed - so_amount)
        self.assertEqual(sale_order.amount_total, 0.95 * so_amount)

        # A margin makes this more than a plain discount, so the reduction stays folded
        # into the unit price.
        pricelist.item_ids = [
            Command.create({
                "price_discount": 5,
                "price_max_margin": 1000,
                "compute_price": "discount",
            })
        ]
        sale_order._recompute_prices()

        self.assertTrue(all(line.discount == 0 for line in sale_order.order_line))
        advantage_tax_excl, _ = sale_order._get_advantages()
        # No advantage as no discounts were applied, the pricelist only lowered the price_unit
        self.assertEqual(advantage_tax_excl, False)
        self.assertEqual(sale_order.amount_total, 0.95 * so_amount)

        # Test taking off the pricelist
        sale_order.pricelist_id = False
        sale_order._recompute_prices()

        self.assertTrue(all(line.discount == 0 for line in sale_order.order_line))
        advantage_tax_excl, _ = sale_order._get_advantages()
        self.assertEqual(advantage_tax_excl, False)
        self.assertEqual(
            sale_order.amount_total,
            start_so_amount,
            "The SO amount without pricelist should be the same than with an empty pricelist",
        )

    def test_manual_price_prevents_recompute(self):
        sale_order_line = self.sale_order.order_line[0]
        # Ensure initial price is set correctly
        self.assertEqual(sale_order_line.price_unit, 20.0)

        # Update the price manually and then change the quantity
        with Form(sale_order_line) as line:
            line.price_unit = 100.0
            line.product_uom_qty = 10

        self.assertEqual(
            sale_order_line.price_unit,
            100.0,
            "Price should remain 100.0 after changing the quantity",
        )

        zero_price_product = self._create_product(list_price=0.0)
        self.assertEqual(zero_price_product.list_price, 0.0)
        so_line = self.env["sale.order.line"].create({
            "product_id": zero_price_product.id,
            "order_id": self.sale_order.id,
        })
        self.assertEqual(so_line.price_unit, 0.0)
        self.assertEqual(so_line.technical_price_unit, 0.0)

        with Form(so_line) as so_line:
            so_line.price_unit = 10.0
            so_line.product_uom_qty = 2.0
            so_line.save()

        self.assertEqual(so_line.price_unit, 10.0)

    def test_pricelist_change_manual_prices(self):
        """Switching to a pricelist in another currency converts the manual prices with the
        company rate and keeps their discount. The other lines get the new pricelist price.
        Switching back gives the original prices, whether the order is saved in between or not.
        A new quotation converts the same way. Switching to a pricelist in the same currency
        resets the manual price of product lines and their discount.
        """
        eur_currency = self._enable_currency("EUR")
        self.env["res.currency.rate"].sudo().create({"rate": 2.0, "currency_id": eur_currency.id})
        eur_pricelist = self._create_pricelist(currency_id=eur_currency.id)
        other_pricelist = self._create_pricelist()
        with Form(self.sale_order) as order_form:
            with order_form.order_line.edit(0) as line_form:
                line_form.price_unit = 15.0
                line_form.discount = 10.0
            with order_form.order_line.new() as line_form:
                line_form.name = "Consulting"
                line_form.price_unit = 100.0
        usd_values = [
            {"price_unit": 15.0, "discount": 10.0},
            {"price_unit": 50.0, "discount": 0.0},
            {"price_unit": 100.0, "discount": 0.0},
        ]

        with Form(self.sale_order) as order_form:
            order_form.pricelist_id = eur_pricelist
        self.assertRecordValues(self.sale_order.order_line, [
            {"price_unit": 30.0, "discount": 10.0},
            {"price_unit": 100.0, "discount": 0.0},
            {"price_unit": 200.0, "discount": 0.0},
        ])

        with Form(self.sale_order) as order_form:
            order_form.pricelist_id = self.pricelist
        self.assertRecordValues(self.sale_order.order_line, usd_values)

        with Form(self.sale_order) as order_form:
            order_form.pricelist_id = eur_pricelist
            order_form.pricelist_id = self.pricelist
        self.assertRecordValues(self.sale_order.order_line, usd_values)

        with Form(self.sale_order) as order_form:
            order_form.pricelist_id = other_pricelist
        self.assertRecordValues(self.sale_order.order_line, [
            {"price_unit": 20.0, "discount": 0.0},
            {"price_unit": 50.0, "discount": 0.0},
            {"price_unit": 100.0, "discount": 0.0},
        ])

        with Form(self.env["sale.order"]) as order_form:
            order_form.partner_id = self.partner
            with order_form.order_line.new() as line_form:
                line_form.product_id = self.product
                line_form.price_unit = 15.0
                line_form.discount = 10.0
            order_form.pricelist_id = eur_pricelist
        self.assertRecordValues(order_form.record.order_line, [
            {"price_unit": 30.0, "discount": 10.0},
        ])

    def test_pricelist_currency_change_skips_invoiced_lines(self):
        """An invoiced line keeps its manual price when the quotation switches to a pricelist in
        another currency, and its discount is reset as before."""
        eur_pricelist = self._create_pricelist(currency_id=self._enable_currency("EUR").id)
        with Form(self.sale_order) as order_form:
            with order_form.order_line.edit(0) as line_form:
                line_form.price_unit = 15.0
                line_form.discount = 10.0
        self.sale_order.action_confirm()
        self.sale_order._create_invoices().action_post()
        self.sale_order.action_cancel()
        self.sale_order.action_draft()

        with Form(self.sale_order) as order_form:
            order_form.pricelist_id = eur_pricelist
        self.assertRecordValues(self.sale_order.order_line[0], [
            {"qty_invoiced": 5.0, "price_unit": 15.0, "discount": 0.0},
        ])

    # Taxes tests:
    # We do not rely on accounting common on purpose to avoid
    # all the useless setup not needed here.
    # If you need the accounting common (journals, ...), use/make another test class

    def test_sale_tax_mapping(self):
        country_belgium = self.env["res.country"].search([("name", "=", "Belgium")], limit=1)
        fiscal_pos = self.env["account.fiscal.position"].sudo().create({
            "name": "Test Fiscal Position",
            "auto_apply": True,
            "country_id": country_belgium.id,
        })
        tax_a, tax_b = self.env["account.tax"].sudo().create([
            {
                "name": "Test tax A",
                "type_tax_use": "sale",
                "price_include_override": "tax_included",
                "amount": 15.0,
            },
            {
                "name": "Test tax B",
                "type_tax_use": "sale",
                "amount": 6.0,
                "fiscal_position_ids": fiscal_pos,
            },
        ])
        tax_b.original_tax_ids = tax_a

        # setting up partner:
        self.partner.country_id = country_belgium

        self.product.write({"lst_price": 115, "taxes_id": [Command.set(tax_a.ids)]})

        self.pricelist.sudo().write({
            "item_ids": [
                Command.create({
                    "applied_on": "3_global",
                    "compute_price": "discount",
                    "price_discount": 54,
                })
            ]
        })

        # creating SO
        order = self._create_so(fiscal_position_id=fiscal_pos.id)

        # Update Prices
        order._recompute_prices()

        # Check that the discount displayed is the correct one
        self.assertEqual(
            order.order_line.discount,
            54,
            "Wrong discount computed for specified product & pricelist",
        )
        # Additional to check for overall consistency
        self.assertEqual(
            order.order_line.price_unit,
            100,
            "Wrong unit price computed for specified product & pricelist",
        )
        self.assertEqual(
            order.order_line.price_subtotal,
            46,
            "Wrong subtotal price computed for specified product & pricelist",
        )
        self.assertEqual(
            order.order_line.tax_ids.id,
            tax_b.id,
            "Wrong tax applied for specified product & pricelist",
        )

    def test_fiscalposition_application(self):
        """Test application of a fiscal position mapping price included to price included tax."""
        # If test is run without demo data
        # pricelists are not automatically enabled
        pricelist = self.pricelist
        partner = self.partner

        (fpos_incl_incl, fpos_excl_incl, fpos_incl_excl, fpos_excl_excl) = self.env[
            "account.fiscal.position"
        ].sudo().create([
            {"name": "incl -> incl", "sequence": 1},
            {"name": "excl -> incl", "sequence": 2},
            {"name": "incl -> excl", "sequence": 3},
            {"name": "excl -> excl", "sequence": 4},
        ])

        (
            tax_fixed_incl,
            tax_fixed_excl,
            tax_include_src,
            tax_include_dst,
            tax_exclude_src,
            tax_exclude_dst,
        ) = self.env["account.tax"].sudo().create([
            {
                "name": "fixed include",
                "amount": 10.00,
                "amount_type": "fixed",
                "price_include_override": "tax_included",
            },
            {
                "name": "fixed exclude",
                "amount": 10.00,
                "amount_type": "fixed",
                "price_include_override": "tax_excluded",
            },
            {
                "name": "Include 21%",
                "amount": 21.00,
                "amount_type": "percent",
                "price_include_override": "tax_included",
            },
            {
                "name": "Include 6%",
                "amount": 6.00,
                "amount_type": "percent",
                "price_include_override": "tax_included",
            },
            {
                "name": "Exclude 15%",
                "amount": 15.00,
                "amount_type": "percent",
                "price_include_override": "tax_excluded",
            },
            {
                "name": "Exclude 21%",
                "amount": 21.00,
                "amount_type": "percent",
                "price_include_override": "tax_excluded",
            },
        ])

        tax_include_dst.write({
            "fiscal_position_ids": fpos_incl_incl | fpos_excl_incl,
            "original_tax_ids": tax_include_src | tax_exclude_src,
        })
        tax_exclude_dst.write({
            "fiscal_position_ids": fpos_incl_excl | fpos_excl_excl,
            "original_tax_ids": tax_include_src | tax_exclude_src,
        })

        (product_tmpl_a, product_tmpl_b, product_tmpl_c, product_tmpl_d) = self.env[
            "product.template"
        ].create([
            {"name": "Voiture", "list_price": 121, "taxes_id": [Command.set([tax_include_src.id])]},
            {"name": "Voiture", "list_price": 100, "taxes_id": [Command.set([tax_exclude_src.id])]},
            {
                "name": "Voiture",
                "list_price": 100,
                "taxes_id": [Command.set([tax_fixed_incl.id, tax_exclude_src.id])],
            },
            {
                "name": "Voiture",
                "list_price": 100,
                "taxes_id": [Command.set([tax_fixed_excl.id, tax_include_src.id])],
            },
        ])

        # Create the SO with one SO line and apply a pricelist and fiscal position on it
        # Then check if price unit and price subtotal matches the expected values

        SaleOrder = self.env["sale.order"]

        # Test Mapping included to included
        order_form = Form(SaleOrder)
        order_form.partner_id = partner
        order_form.pricelist_id = pricelist
        order_form.fiscal_position_id = fpos_incl_incl
        with order_form.order_line.new() as line:
            line.name = product_tmpl_a.product_variant_id.name
            line.product_id = product_tmpl_a.product_variant_id
            line.product_uom_qty = 1.0
        sale_order = order_form.save()
        self.assertRecordValues(sale_order.order_line, [{"price_unit": 106, "price_subtotal": 100}])

        # Test Mapping excluded to included
        order_form = Form(SaleOrder)
        order_form.partner_id = partner
        order_form.pricelist_id = pricelist
        order_form.fiscal_position_id = fpos_excl_incl
        with order_form.order_line.new() as line:
            line.name = product_tmpl_b.product_variant_id.name
            line.product_id = product_tmpl_b.product_variant_id
            line.product_uom_qty = 1.0
        sale_order = order_form.save()
        self.assertRecordValues(
            sale_order.order_line, [{"price_unit": 100, "price_subtotal": 94.34}]
        )

        # Test Mapping included to excluded
        order_form = Form(SaleOrder)
        order_form.partner_id = partner
        order_form.pricelist_id = pricelist
        order_form.fiscal_position_id = fpos_incl_excl
        with order_form.order_line.new() as line:
            line.name = product_tmpl_a.product_variant_id.name
            line.product_id = product_tmpl_a.product_variant_id
            line.product_uom_qty = 1.0
        sale_order = order_form.save()
        self.assertRecordValues(sale_order.order_line, [{"price_unit": 100, "price_subtotal": 100}])

        # Test Mapping excluded to excluded
        order_form = Form(SaleOrder)
        order_form.partner_id = partner
        order_form.pricelist_id = pricelist
        order_form.fiscal_position_id = fpos_excl_excl
        with order_form.order_line.new() as line:
            line.name = product_tmpl_b.product_variant_id.name
            line.product_id = product_tmpl_b.product_variant_id
            line.product_uom_qty = 1.0
        sale_order = order_form.save()
        self.assertRecordValues(sale_order.order_line, [{"price_unit": 100, "price_subtotal": 100}])

        # Test Mapping (included,excluded) to (included, included)
        order_form = Form(SaleOrder)
        order_form.partner_id = partner
        order_form.pricelist_id = pricelist
        order_form.fiscal_position_id = fpos_excl_incl
        with order_form.order_line.new() as line:
            line.name = product_tmpl_c.product_variant_id.name
            line.product_id = product_tmpl_c.product_variant_id
            line.product_uom_qty = 1.0
        sale_order = order_form.save()
        self.assertRecordValues(
            sale_order.order_line, [{"price_unit": 100, "price_subtotal": 84.91}]
        )

        # Test Mapping (excluded,included) to (excluded, excluded)
        order_form = Form(SaleOrder)
        order_form.partner_id = partner
        order_form.pricelist_id = pricelist
        order_form.fiscal_position_id = fpos_incl_excl
        with order_form.order_line.new() as line:
            line.name = product_tmpl_d.product_variant_id.name
            line.product_id = product_tmpl_d.product_variant_id
            line.product_uom_qty = 1.0
        sale_order = order_form.save()
        self.assertRecordValues(sale_order.order_line, [{"price_unit": 100, "price_subtotal": 100}])

    def test_so_tax_mapping(self):
        fpos = self.env["account.fiscal.position"].sudo().create({
            "name": "Test Fiscal Position",
            "sequence": 1,
        })

        tax_include, tax_exclude = self.env["account.tax"].sudo().create([
            {
                "name": "Include Tax",
                "amount": "21.00",
                "price_include_override": "tax_included",
                "type_tax_use": "sale",
            },
            {
                "name": "Exclude Tax",
                "amount": "0.00",
                "type_tax_use": "sale",
                "fiscal_position_ids": fpos,
            },
        ])
        tax_exclude.original_tax_ids = tax_include

        self.product.write({"list_price": 121, "taxes_id": [Command.set(tax_include.ids)]})

        order = self._create_so(fiscal_position_id=fpos.id)

        # Check the unit price of SO line
        self.assertEqual(
            100, order.order_line[0].price_unit, "The included tax must be subtracted to the price"
        )

    def test_so_tax_mapping_multicompany(self):
        fpos = self.env["account.fiscal.position"].sudo().create({"name": "B2B"})
        tax_group = self.env["account.tax.group"].sudo().create({"name": "10%"})
        tax_include = self.env["account.tax"].sudo().create({
            "name": "10% Tax Inc.",
            "type_tax_use": "sale",
            "amount": 10.0,
            "price_include_override": "tax_included",
            "tax_group_id": tax_group.id,
            "fiscal_position_ids": fpos.ids,
        })
        tax_exclude = tax_include.copy({
            "name": "10% Tax Exc.",
            "amount": 0.0,
            "price_include_override": "tax_excluded",
            "original_tax_ids": tax_include.ids,
        })
        self.product.write({"list_price": 110.0, "taxes_id": tax_include.ids})
        branch_company = self.env["res.company"].sudo().create({
            "name": "Branch Co.",
            "parent_id": self.env.company.id,
            "account_fiscal_country_id": self.env.company.account_fiscal_country_id.id,
        })
        self.env.user.company_ids += branch_company
        order = self._create_so(
            company_id=branch_company.id, fiscal_position_id=fpos.id, user_id=False, team_id=False
        ).with_company(branch_company)
        self.assertEqual(order.order_line.tax_ids, tax_exclude, "Line tax should be mapped")
        self.assertAlmostEqual(
            order.order_line.price_unit, 100.0, msg="Tax should not be included in unit price"
        )

    def test_free_product_and_price_include_fixed_tax(self):
        """Check that fixed tax include are correctly computed while the price_unit is 0."""
        taxes = self.env["account.tax"].sudo().create([
            {
                "name": "BEBAT 0.05",
                "type_tax_use": "sale",
                "amount_type": "fixed",
                "amount": 0.05,
                "price_include_override": "tax_included",
                "include_base_amount": True,
            },
            {
                "name": "Recupel 0.25",
                "type_tax_use": "sale",
                "amount_type": "fixed",
                "amount": 0.25,
                "price_include_override": "tax_included",
                "include_base_amount": True,
            },
        ])
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 0.0,
                    "tax_ids": [Command.set(taxes.ids)],
                })
            ]
        )

        self.assertRecordValues(
            order.order_line, [{"price_tax": 0.3, "price_subtotal": -0.3, "price_total": 0.0}]
        )
        self.assertRecordValues(
            order, [{"amount_untaxed": -0.30, "amount_tax": 0.30, "amount_total": 0.0}]
        )

    def test_sale_with_taxes(self):
        """Test SO with taxes applied on its lines and check subtotal applied on its lines and total
        applied on the SO."""
        tax_include, tax_exclude = self.env["account.tax"].sudo().create([
            {
                "name": "Tax with price include",
                "amount": 10,
                "price_include_override": "tax_included",
            },
            {"name": "Tax with no price include", "amount": 10},
        ])

        # Apply taxes on the sale order lines
        self.sale_order.order_line[0].write({"tax_ids": [Command.link(tax_include.id)]})
        self.sale_order.order_line[1].write({"tax_ids": [Command.link(tax_exclude.id)]})

        for line in self.sale_order.order_line:
            if line.tax_ids.price_include:
                price = line.price_unit * line.product_uom_qty - line.price_tax
            else:
                price = line.price_unit * line.product_uom_qty

            self.assertEqual(float_compare(line.price_subtotal, price, precision_digits=2), 0)

        self.assertAlmostEqual(
            self.sale_order.amount_total,
            self.sale_order.amount_untaxed + self.sale_order.amount_tax,
            places=2,
        )

    def test_discount_and_untaxed_subtotal(self):
        """When adding a discount on a SO line, this test ensures that the untaxed amount to invoice
        is equal to the untaxed subtotal."""
        self.product.invoice_policy = "delivery"
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 38,
                    "price_unit": 541.26,
                    "discount": 2.00,
                })
            ]
        )

        order.action_confirm()
        line = order.order_line
        self.assertEqual(line.untaxed_amount_to_invoice, 0)

        line.qty_delivered = 38
        # (541.26 - 0.02 * 541.26) * 38 = 20156.5224 ~= 20156.52
        self.assertEqual(line.price_subtotal, 20156.52)
        self.assertEqual(line.untaxed_amount_to_invoice, line.price_subtotal)

        # Same with an included-in-price tax
        order = order.copy()
        line = order.order_line
        line.tax_ids = [
            Command.create({
                "name": "Super Tax",
                "amount_type": "percent",
                "amount": 15.0,
                "price_include_override": "tax_included",
            })
        ]
        order.action_confirm()
        self.assertEqual(line.untaxed_amount_to_invoice, 0)

        line.qty_delivered = 38
        # (541,26 / 1,15) * ,98 * 38 = 17527,410782609 ~= 17527.41
        self.assertEqual(line.price_subtotal, 17527.41)
        self.assertEqual(line.untaxed_amount_to_invoice, line.price_subtotal)

    def test_discount_and_advantages(self):
        """When adding a discount on a SO line, this test ensures that advantages are
        consistent with the used tax."""
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 100.0,
                    "discount": 1.00,
                })
            ]
        )
        order.action_confirm()
        order_line = order.order_line

        # test discount and qty 1
        advantage_tax_excl, _ = order._get_advantages()
        self.assertEqual(advantage_tax_excl, -1.0)
        self.assertEqual(order_line.price_subtotal, 99.0)

        # more quantity 1 -> 3
        order_line.write({"product_uom_qty": 3.0, "price_unit": 100.0, "discount": 1.0})
        advantage_tax_excl, _ = order._get_advantages()
        self.assertEqual(advantage_tax_excl, -3.0)
        self.assertEqual(order_line.price_subtotal, 297.0)

        # undiscounted
        order_line.discount = 0.0
        self.assertEqual(order_line.price_subtotal, 300.0)
        advantage_tax_excl, _ = order._get_advantages()
        self.assertEqual(advantage_tax_excl, False)

        # Same with an included-in-price tax
        order = order.copy()
        line = order.order_line
        line.tax_ids = [
            Command.create({
                "name": "Super Tax",
                "amount_type": "percent",
                "amount": 10.0,
                "price_include_override": "tax_included",
            })
        ]
        line.discount = 50.0
        order.action_confirm()

        # 300 with 10% incl tax -> 272.73 total tax excluded without a discount
        advantage_tax_excl, _ = order._get_advantages()
        self.assertAlmostEqual(advantage_tax_excl, -136.37, places=2)
        self.assertEqual(line.price_subtotal, 136.36)

    def test_advantages_with_global_discounts(self):
        """This test ensures advantages remain intact with global discounts."""
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 100.0,
                })
            ]
        )
        wizard = self.env["sale.order.discount"].create({
            "sale_order_id": order.id,
            "discount_type": "so_discount",  # global discount
            "discount_percentage": 0.10,  # 10%
        })
        wizard.action_apply_discount()
        self.assertEqual(order.amount_untaxed, 90)  # global discount applied
        advantage_tax_excl, _ = order._get_advantages()
        self.assertEqual(advantage_tax_excl, -10)

    def test_advantages_with_decimal_numbers(self):
        """This test ensures advantages remain intact with decimal numbers."""
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 100.11,
                    "discount": 50.00,
                })
            ]
        )
        self.assertEqual(order.order_line.price_subtotal, 50.06)  # sol discount applied
        advantage_tax_excl, _ = order._get_advantages()
        self.assertEqual(advantage_tax_excl, -50.05)

    def test_product_quantity_rounding(self):
        """When adding a sale order line, product quantity should be rounded
        according to decimal precision."""
        product_uom_qty = 0.333333
        order = self._create_so(
            order_line=[
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": product_uom_qty,
                    "price_unit": 75.0,
                })
            ]
        )
        order.action_confirm()
        line = order.order_line
        quantity_precision = self.env["decimal.precision"].precision_get("Product Unit")
        self.assertEqual(
            line.product_uom_qty, float_round(product_uom_qty, precision_digits=quantity_precision)
        )
        expected_price_subtotal = line.currency_id.round(
            line.price_unit * float_round(product_uom_qty, precision_digits=quantity_precision)
        )
        self.assertAlmostEqual(line.price_subtotal, expected_price_subtotal)
        self.assertEqual(order.amount_total, order.tax_totals.get("total_amount_currency"))

    def test_show_discount(self):
        """
        Test that the discount is split out of the unit price only for a plain discount.
        With rounding, a surcharge or margins on top, the reduction is no longer a round
        percentage of the base price, so it stays folded into the unit price.
        """
        test_product_discount = self.env["product.product"].create({
            "name": "Test Product",
            "list_price": 100.0,
            "taxes_id": None,
        })
        test_product_incl_discount = self.env["product.product"].create({
            "name": "Test Product",
            "list_price": 100.0,
            "taxes_id": None,
        })
        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({"product_id": test_product_discount.id, "product_uom_qty": 1.0}),
                Command.create({"product_id": test_product_incl_discount.id, "product_uom_qty": 1}),
            ],
        })

        self.assertEqual(200, sale_order.amount_total)
        base_discount_pricelist = self.env["product.pricelist"].create({
            "name": "Base Discount Pricelist",
            "item_ids": [
                Command.create({
                    "name": "Discount",
                    "applied_on": "1_product",
                    "product_tmpl_id": test_product_discount.product_tmpl_id.id,
                    "compute_price": "discount",
                    "price_discount": 10,
                }),
                Command.create({
                    "name": "Discount with a surcharge",
                    "applied_on": "1_product",
                    "product_tmpl_id": test_product_incl_discount.product_tmpl_id.id,
                    "compute_price": "discount",
                    "price_discount": 10,
                    "price_surcharge": 5,
                }),
            ],
        })

        sale_order.pricelist_id = base_discount_pricelist
        sale_order._recompute_prices()
        show_discount_line = sale_order.order_line[0]
        included_discount_line = sale_order.order_line[1]

        self.assertEqual(show_discount_line.price_unit, 100)
        self.assertEqual(show_discount_line.price_subtotal, show_discount_line.price_unit * 0.9)
        self.assertEqual(show_discount_line.discount, 10)
        # 100 - 10% = 90, + 5.00 surcharge = 95, kept whole in the unit price.
        self.assertEqual(included_discount_line.price_unit, 95)
        self.assertEqual(included_discount_line.price_unit, included_discount_line.price_subtotal)
        self.assertEqual(included_discount_line.discount, 0)

        # Test with discount based on other pricelist
        discount_pricelist = self.env["product.pricelist"].create({
            "name": "Discount Pricelist",
            "item_ids": [
                Command.create({
                    "name": "Discount based on pricelist",
                    "applied_on": "1_product",
                    "product_tmpl_id": test_product_discount.product_tmpl_id.id,
                    "compute_price": "discount",
                    "price_discount": 10,
                    "base": "pricelist",
                    "base_pricelist_id": base_discount_pricelist.id,
                })
            ],
        })
        sale_order.pricelist_id = discount_pricelist
        sale_order._recompute_prices()

        self.assertEqual(show_discount_line.price_unit, 100)
        self.assertEqual(show_discount_line.price_subtotal, show_discount_line.price_unit * 0.81)
        self.assertEqual(show_discount_line.discount, 19)

    def test_combo_product_discount(self):
        """Ensure that pricelist discounts for combo products get applied to combo items."""
        product_a = self._create_product(name="Beefy burger")
        product_b = self._create_product(name="Belgian fries")
        combos = self.env["product.combo"].create([
            {"name": "Burger", "combo_item_ids": [Command.create({"product_id": product_a.id})]},
            {"name": "Side", "combo_item_ids": [Command.create({"product_id": product_b.id})]},
        ])
        product_combo = self._create_product(
            name="Meal Menu", list_price=10.0, type="combo", combo_ids=[Command.set(combos.ids)]
        )

        self._create_discount_pricelist_rule(product_tmpl_id=product_combo.product_tmpl_id.id)
        order = self._create_so(order_line=[])

        combo_line = self.env["sale.order.line"].create({
            "order_id": order.id,
            "product_id": product_combo.id,
        })
        item_lines = self.env["sale.order.line"].create([
            {
                "order_id": order.id,
                "product_id": product.id,
                "combo_item_id": combo.combo_item_ids.id,
                "linked_line_id": combo_line.id,
            }
            for product, combo in zip(product_a + product_b, combos)
        ])

        self.assertEqual(
            item_lines.mapped("discount"),
            [self.discount, self.discount],
            "Discount should apply to combo item lines",
        )
        advantage_tax_excl, _ = order._get_advantages()
        self.assertEqual(
            advantage_tax_excl, -1.0, msg="Pricelist discount should be applied to quotation"
        )

    def test_combo_product_zero_base_price_distributes_evenly(self):
        """When every combo's base price is 0, the combo product's price must be split evenly
        across combos instead of dumped onto the last one.
        """
        order = self._create_so(order_line=[])

        product_a = self._create_product(name="A", list_price=0.0)
        product_b = self._create_product(name="B", list_price=0.0)
        combos = self.env["product.combo"].create([
            {"name": "G1", "combo_item_ids": [Command.create({"product_id": product_a.id})]},
            {"name": "G2", "combo_item_ids": [Command.create({"product_id": product_b.id})]},
        ])
        product_combo = self._create_product(
            name="Meal Menu", list_price=100.0, type="combo", combo_ids=[Command.set(combos.ids)]
        )

        combo_line = self.env["sale.order.line"].create({
            "order_id": order.id,
            "product_id": product_combo.id,
        })
        item_lines = self.env["sale.order.line"].create([
            {
                "order_id": order.id,
                "product_id": product.id,
                "combo_item_id": combo.combo_item_ids.id,
                "linked_line_id": combo_line.id,
            }
            for product, combo in zip(product_a + product_b, combos)
        ])

        self.assertEqual(
            item_lines.mapped("price_unit"),
            [50.0, 50.0],
            "Combo price must be split evenly when all combos have zero base price",
        )
        self.assertEqual(order.amount_untaxed, 100.0)

    def test_so_included_tax_mapping(self):
        country_belgium = self.env["res.country"].search([("name", "=", "Belgium")], limit=1)

        fiscal_pos = self.env["account.fiscal.position"].sudo().create({
            "name": "Test tax mapping 21% to 6%",
            "auto_apply": True,
            "country_id": country_belgium.id,
        })
        tax_a, tax_b = self.env["account.tax"].sudo().create([
            {
                "name": "Test tax 21% inc",
                "type_tax_use": "sale",
                "price_include_override": "tax_included",
                "amount": 21.0,
            },
            {
                "name": "Test tax 6% inc",
                "type_tax_use": "sale",
                "price_include_override": "tax_included",
                "amount": 6.0,
                "fiscal_position_ids": fiscal_pos,
            },
        ])
        tax_b.original_tax_ids = tax_a

        self.partner.country_id = country_belgium

        self.product.write({"lst_price": 121, "taxes_id": [Command.set(tax_a.ids)]})

        order = self._create_so()

        order.write({"fiscal_position_id": fiscal_pos.id})
        order._recompute_taxes()

        self.assertEqual(
            order.order_line.price_unit,
            106.0,
            "Wrong unit price computed after tax mapping applied",
        )
        self.assertEqual(
            order.order_line.price_subtotal,
            100.0,
            "Wrong subtotal price computed after tax mapping applied",
        )

    def test_combo_product_extra_price_currency(self):
        """Ensure that the extra price for combo products and their no_variant attribute is
        correctly converted according to the sale order pricelist's currency."""
        no_variant_attribute = self.env["product.attribute"].create({
            "name": "Test No Variant Attribute",
            "create_variant": "no_variant",
            "value_ids": [Command.create({"name": "A"})],
        })
        product_template = self.env["product.template"].create({
            "name": "Test Product Template with no_variant attribute",
            "categ_id": self.product_category.id,
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": no_variant_attribute.id,
                    "value_ids": [Command.set(no_variant_attribute.value_ids.ids)],
                })
            ],
            "taxes_id": False,
        })
        ptav = product_template.attribute_line_ids.product_template_value_ids
        ptav.price_extra = 10.0
        combo = self.env["product.combo"].create([
            {
                "name": "Test Combo",
                "combo_item_ids": [
                    Command.create({
                        "product_id": product_template.product_variant_id.id,
                        "extra_price": 50,
                    })
                ],
            }
        ])
        combo_product_template = self.env["product.template"].create({
            "name": "Test Combo Product Template",
            "list_price": 100.0,
            "type": "combo",
            "combo_ids": [Command.set(combo.ids)],
            "categ_id": self.product_category.id,
            "taxes_id": False,
        })

        order = self.env["sale.order"].create({"partner_id": self.partner.id})
        combo_line = self.env["sale.order.line"].create({
            "order_id": order.id,
            "product_id": combo_product_template.product_variant_id.id,
        })
        self.env["sale.order.line"].create([
            {
                "order_id": order.id,
                "product_id": product_template.product_variant_id.id,
                "product_no_variant_attribute_value_ids": [Command.link(ptav.id)],
                "combo_item_id": combo.combo_item_ids.id,
                "linked_line_id": combo_line.id,
            }
        ])

        self.assertAlmostEqual(order.amount_total, (100 + 50 + 10), 2)

        eur_curr = self._enable_currency("EUR")
        eur_pricelist = self.env["product.pricelist"].create({
            "name": "EUR Pricelist",
            "currency_id": eur_curr.id,
        })
        order.pricelist_id = eur_pricelist
        order._recompute_prices()
        self.assertAlmostEqual(order.amount_total, (100 + 50 + 10) * eur_curr.rate, 2)

    def test_productless_line_pricelist_recompute(self):
        """Check the pricelist change doesn't reset the price_unit of a productless line."""
        order = self._create_so(
            order_line=[
                Command.create({"product_id": self.product.id, "product_uom_qty": 3.0}),
                Command.create({"name": "Productless Manual Service", "price_unit": 11}),
            ]
        )

        fixed_price_pricelist = self.env["product.pricelist"].create({
            "name": "Fixed Price Pricelist",
            "item_ids": [
                Command.create({
                    "applied_on": "3_global",
                    "compute_price": "fixed",
                    "fixed_price": 1,
                })
            ],
        })

        order.pricelist_id = fixed_price_pricelist
        order._onchange_pricelist_id_recompute_prices()

        self.assertEqual(order.order_line[0].price_unit, 1)
        self.assertEqual(order.order_line[1].price_unit, 11)
