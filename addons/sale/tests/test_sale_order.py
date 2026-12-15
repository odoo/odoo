# Part of Odoo. See LICENSE file for full copyright and licensing details.

import json
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Command
from odoo.tests import Form, HttpCase, tagged
from odoo.tools import html2plaintext

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.mail.tests.common import MailCommon
from odoo.addons.sale.tests.common import SaleCommon


@tagged("post_install", "-at_install")
class TestSaleOrder(SaleCommon):
    # Those tests do not rely on accounting common on purpose
    #   If you need the accounting setup, use other classes (TestSaleToInvoice probably)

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
        cls.partner1, cls.partner2 = cls.env["res.partner"].create([
            {"name": "Partner 1"},
            {"name": "Partner 2"},
        ])
        cls.confirmation_email_template = cls.sale_order._get_confirmation_template()
        cls.async_emails_cron = cls.env.ref("sale.send_pending_emails_cron")

    def test_is_unfulfilled_excludes_service_products(self):
        """Check that orders containing only service products or fully delivered physical products
        are not considered unfulfilled."""
        self.sale_order.action_confirm()
        self.assertIn(
            self.sale_order, self.env["sale.order"].search([("is_unfulfilled", "=", True)])
        )
        # deliver all storable products
        self.sale_order.order_line.filtered(
            lambda line: line.product_id.type != "service"
        ).qty_delivered = 5.0
        self.assertNotIn(
            self.sale_order, self.env["sale.order"].search([("is_unfulfilled", "=", True)])
        )

    def test_computes_auto_fill(self):
        free_product, dummy_product = self.env["product.product"].create([
            {"name": "Free product", "list_price": 0.0},
            {"name": "Dummy product", "list_price": 0.0},
        ])
        # Test pre-computes of lines with order
        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({"display_type": "line_section", "name": "Dummy section"}),
                Command.create({"display_type": "line_section", "name": "Dummy section"}),
                Command.create({"product_id": free_product.id}),
                Command.create({"product_id": dummy_product.id}),
            ],
        })

        # Test pre-computes of lines creation alone
        # Ensures the creation works fine even if the computes
        # are triggered after the defaults
        order = self.env["sale.order"].create({"partner_id": self.partner.id})
        self.env["sale.order.line"].create([
            {"display_type": "line_section", "name": "Dummy section", "order_id": order.id},
            {"display_type": "line_section", "name": "Dummy section", "order_id": order.id},
            {"product_id": free_product.id, "order_id": order.id},
            {"product_id": dummy_product.id, "order_id": order.id},
        ])

    def test_sale_order_standard_flow(self):
        self.assertEqual(self.sale_order.amount_total, 725.0, "Sale: total amount is wrong")
        self.sale_order.order_line._compute_product_updatable()
        self.assertTrue(self.sale_order.order_line[0].product_updatable)

        # send quotation
        email_act = self.sale_order.action_quotation_send()
        email_ctx = email_act.get("context", {})
        self.sale_order.with_context(**email_ctx).message_post_with_source(
            self.env["mail.template"].browse(email_ctx.get("default_template_id")),
            subtype_xmlid="mail.mt_comment",
        )
        self.assertTrue(self.sale_order.state == "sent", "Sale: state after sending is wrong")
        self.sale_order.order_line._compute_product_updatable()
        self.assertTrue(self.sale_order.order_line[0].product_updatable)

        # confirm quotation
        self.sale_order.action_confirm()
        self.assertTrue(self.sale_order.state == "sale")
        self.assertTrue(self.sale_order.invoice_status == "to invoice")

    def test_sale_order_send_to_self(self):
        # when sender(logged in user) is also present in recipients of the mail composer,
        # user should receive mail.
        sale_order = (
            self
            .env["sale.order"]
            .with_user(self.sale_user)
            .create({"partner_id": self.sale_user.partner_id.id})
        )
        email_ctx = sale_order.action_quotation_send().get("context", {})
        # We need to prevent auto mail deletion, and so we copy the template and send the mail with
        # added configuration in copied template. It will allow us to check whether mail is being
        # sent to to author or not (in case author is present in 'Recipients' of composer).
        mail_template = (
            self
            .env["mail.template"]
            .browse(email_ctx.get("default_template_id"))
            .sudo()
            .copy({"auto_delete": False})
        )
        # send the mail with same user as customer
        sale_order.with_context(**email_ctx).with_user(self.sale_user).message_post_with_source(
            mail_template, subtype_xmlid="mail.mt_comment"
        )
        self.assertTrue(sale_order.state == "sent", "Sale : state should be changed to sent")
        mail_message = sale_order.message_ids[0]
        self.assertEqual(
            mail_message.author_id, sale_order.partner_id, "Sale: author should be same as customer"
        )
        self.assertEqual(
            mail_message.author_id,
            mail_message.partner_ids,
            'Sale: author should be in composer recipients thanks to "partner_to" field set on'
            " template",
        )
        self.assertEqual(
            mail_message.partner_ids,
            mail_message.sudo().mail_ids.recipient_ids,
            "Sale: author should receive mail due to presence in composer recipients",
        )

    def test_sale_sequence(self):
        self.env["ir.sequence"].search([("code", "=", "sale.order")]).sudo().write({
            "use_date_range": True,
            "prefix": "SO/%(range_year)s/",
        })
        sale_order = self.sale_order.copy({"date_order": "2019-01-01"})
        self.assertTrue(sale_order.name.startswith("SO/2019/"))
        sale_order = self.sale_order.copy({"date_order": "2020-01-01"})
        self.assertTrue(sale_order.name.startswith("SO/2020/"))
        # In EU/BXL tz, this is actually already 01/01/2020
        sale_order = self.sale_order.with_context(tz="Europe/Brussels").copy({
            "date_order": "2019-12-31 23:30:00"
        })
        self.assertTrue(sale_order.name.startswith("SO/2020/"))

    def test_unlink_cancel(self):
        """Test deleting and cancelling sales orders depending on their state and on the user's
        rights."""
        # SO in state 'draft' can be deleted
        so_copy = self.sale_order.copy()
        with self.assertRaises(AccessError):
            so_copy.with_user(self.sale_user).unlink()
        self.assertTrue(so_copy.unlink(), "Sale: deleting a quotation should be possible")

        # SO in state 'cancel' can be deleted
        so_copy = self.sale_order.copy()
        so_copy.action_confirm()
        self.assertTrue(so_copy.state == "sale", 'Sale: SO should be in state "sale"')
        so_copy._action_cancel()
        self.assertTrue(so_copy.state == "cancel", 'Sale: SO should be in state "cancel"')
        with self.assertRaises(AccessError):
            so_copy.with_user(self.sale_user).unlink()
        self.assertTrue(so_copy.unlink(), "Sale: deleting a cancelled SO should be possible")

        # SO in state 'sale' cannot be deleted
        self.sale_order.action_confirm()
        self.assertTrue(self.sale_order.state == "sale", 'Sale: SO should be in state "sale"')
        with self.assertRaises(UserError):
            self.sale_order.unlink()

        self.sale_order.action_lock()
        self.assertTrue(self.sale_order.state == "sale")
        self.assertTrue(self.sale_order.locked)
        with self.assertRaises(UserError):
            self.sale_order.unlink()

    def _create_sale_order(self):
        """Create dummy sale order (without lines)."""
        return (
            self
            .env["sale.order"]
            .with_context(
                default_sale_order_template_id=False
                # Do not modify test behavior even if sale_management is installed
            )
            .create({"partner_id": self.partner.id})
        )

    def test_invoicing_terms(self):
        # Enable invoicing terms
        self.env["ir.config_parameter"].sudo().set_bool("account.use_invoice_terms", True)

        # Plain invoice terms
        self.env.company.sudo().terms_type = "plain"
        self.env.company.sudo().invoice_terms = "Coin coin"
        sale_order = self._create_sale_order()
        self.assertEqual(sale_order.note, "<p>Coin coin</p>")

        # Html invoice terms (/terms page)
        self.env.company.sudo().terms_type = "html"
        sale_order = self._create_sale_order()
        self.assertTrue(sale_order.note.startswith("<p>Terms &amp; Conditions: "))

    def test_validity_days(self):
        self.env.company.sudo().quotation_validity_days = 5
        with freeze_time("2020-05-02"):
            sale_order = self._create_sale_order()

            self.assertEqual(sale_order.validity_date, fields.Date.today() + timedelta(days=5))
        self.env.company.sudo().quotation_validity_days = 0
        sale_order = self._create_sale_order()
        self.assertFalse(
            sale_order.validity_date,
            "No validity date must be specified if the company validity duration is 0",
        )

    def test_so_names(self):
        """Test custom context key for display_name & name_search.

        Note: this key is used in sale_expense & sale_timesheet modules.
        """
        SaleOrder = self.env["sale.order"].with_context(sale_show_partner_name=True)

        res = SaleOrder.name_search(name=self.sale_order.partner_id.name)
        self.assertEqual(res[0][0], self.sale_order.id)

        self.assertNotIn(self.sale_order.partner_id.name, self.sale_order.display_name)
        self.assertIn(
            self.sale_order.partner_id.name,
            self.sale_order.with_context(sale_show_partner_name=True).display_name,
        )

    def test_sol_names(self):
        """Check that the SOL description gets used for the display name."""
        no_variant_attr = self.env["product.attribute"].create({
            "name": "Attribute",
            "create_variant": "no_variant",
            "value_ids": [
                Command.create({"name": "Value 1", "sequence": 1}),
                Command.create({"name": "Value 2", "sequence": 2}),
            ],
        })
        no_variant_product_tmpl = self.env["product.template"].create({
            "name": "No Variant",
            "attribute_line_ids": [
                Command.create({
                    "attribute_id": no_variant_attr.id,
                    "value_ids": no_variant_attr.value_ids.ids,
                })
            ],
        })
        no_variant_product = no_variant_product_tmpl.product_variant_id
        ptals = no_variant_product_tmpl.valid_product_template_attribute_line_ids
        ptav1 = ptals.product_template_value_ids[0]
        product_with_desc = self.env["product.product"].create({
            "name": "Product with description",
            "description_sale": "Additional\ninfo.",
        })

        self.sale_order.order_line = [
            Command.create({"is_downpayment": True}),
            Command.create({"display_type": "line_note", "name": "Foo\nBar\nBaz"}),
            Command.create({
                "product_id": no_variant_product.id,
                "product_no_variant_attribute_value_ids": ptav1.ids,
            }),
            Command.create({"product_id": product_with_desc.id}),
            Command.create({"name": "Productless SOL\nsub description", "price_unit": 12.0}),
            Command.create({
                "product_id": product_with_desc.id,
                "name": f"{product_with_desc.display_name}\nAdditional\ninfo.",
                "price_unit": 12.0,
            }),
        ]
        sol1, sol2, sol3, sol4, sol5, sol6, sol7, sol8 = self.sale_order.order_line
        sol1.name += "OK THANK YOU\nGOOD BYE"

        self.assertEqual(
            sol1.display_name,
            f"{self.sale_order.name} - OK THANK YOU ({self.partner.name})",
            "Product line with a custom description should display the first line of description",
        )
        self.assertEqual(
            sol2.display_name,
            f"{self.sale_order.name} - {sol2.product_id.display_name} ({self.partner.name})",
            "Product line without description should display the product name",
        )
        self.assertEqual(
            sol3.display_name,
            f"{self.sale_order.name} - {sol3.name} ({self.partner.name})",
            "Down payment line should display the down payment name",
        )
        self.assertEqual(
            sol4.display_name,
            f"{self.sale_order.name} - Foo ({self.partner.name})",
            "Multi-line note should display the first line only",
        )
        self.assertIn(f"{no_variant_attr.name}: {ptav1.name}", sol5.name.split("\n"))
        self.assertEqual(
            sol5.display_name,
            f"{self.sale_order.name} - {no_variant_product.name} ({self.partner.name})",
            "Lines with attribute-based descriptions should display the product name",
        )
        self.assertEqual(
            sol6.display_name,
            f"{self.sale_order.name} - {product_with_desc.display_name} ({self.partner.name})",
            "Product lines with standard sales description should display the product name",
        )
        self.assertEqual(
            sol7.display_name,
            f"{self.sale_order.name} - Productless SOL ({self.partner.name})",
            "Product lines without product should display the SOL name",
        )
        # This can happen with SOs created before v20. Keep this behavior to avoid breaking data
        # after migration.
        self.assertEqual(
            sol8.display_name,
            f"{self.sale_order.name} - {product_with_desc.display_name} ({self.partner.name})",
            "Product lines with the product's display_name on the first line and a default "
            "description on the second line should display the product name",
        )

    def test_state_changes(self):
        """Test some untested state changes methods & logic."""
        self.sale_order.action_quotation_sent()

        self.assertEqual(self.sale_order.state, "sent")
        self.assertNotIn(
            self.sale_order.partner_id,
            self.sale_order.message_partner_ids,
            "Customer should not be added automatically in followers",
        )

        self.env.ref("base.group_user").sudo()._apply_group(self.env.ref("sale.group_auto_done_setting"))
        self.sale_order.action_confirm()
        self.assertEqual(self.sale_order.state, "sale")
        self.assertTrue(self.sale_order.locked)
        with self.assertRaises(UserError):
            self.sale_order.action_confirm()

        order_line = self.sale_order.order_line[0]
        with self.assertRaises(UserError):
            order_line.order_id = self._create_sale_order()

        self.sale_order.action_unlock()
        self.assertEqual(self.sale_order.state, "sale")

    def test_sol_name_search(self):
        # Shouldn't raise
        self.env["sale.order"]._search([("order_line", "ilike", "product")])

        name_search_data = self.env["sale.order.line"].name_search(name=self.sale_order.name)
        sol_ids_found = dict(name_search_data).keys()
        self.assertEqual(list(sol_ids_found), self.sale_order.order_line.ids)

    def test_zero_quantity(self):
        """Test that changing the uom do not change the quantity, even if 0."""
        order_line = self.sale_order.order_line[0]
        order_line.product_uom_qty = 0.0
        order_line.product_uom_id = self.uom_dozen
        self.assertEqual(order_line.product_uom_qty, 0.0)

    def test_discount_rounding(self):
        """Check the discount is not rounded and the price subtotal is computed with the discount
        as provided."""
        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                (
                    0,
                    0,
                    {
                        "product_id": self.product.id,
                        "product_uom_qty": 1,
                        "price_unit": 192,
                        "discount": 74.246,
                    },
                )
            ],
        })
        self.assertEqual(
            sale_order.order_line.price_subtotal,
            49.45,
            "Subtotal should be equal to 192 * (1 - 0.74246)",
        )
        self.assertEqual(sale_order.order_line.discount, 74.246)

    def test_tax_amount_rounding(self):
        """Check order amounts are rounded according to settings."""
        tax_a = self.env["account.tax"].sudo().create({
            "name": "Test tax",
            "type_tax_use": "sale",
            "price_include_override": "tax_excluded",
            "amount_type": "percent",
            "amount": 15.0,
        })

        # Test Round per Line (default)
        self.env.company.sudo().tax_calculation_rounding_method = "round_per_line"
        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 6.7,
                    "discount": 0,
                    "tax_ids": tax_a.ids,
                }),
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 6.7,
                    "discount": 0,
                    "tax_ids": tax_a.ids,
                }),
            ],
        })
        self.assertEqual(sale_order.amount_total, 15.42, "")

        # Test Round Globally
        self.env.company.sudo().tax_calculation_rounding_method = "round_globally"
        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 6.7,
                    "discount": 0,
                    "tax_ids": tax_a.ids,
                }),
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 1,
                    "price_unit": 6.7,
                    "discount": 0,
                    "tax_ids": tax_a.ids,
                }),
            ],
        })
        self.assertEqual(sale_order.amount_total, 15.41, "")

    def test_order_auto_lock_with_public_user(self):
        public_user = self.env.ref("base.public_user")
        self.env.ref("base.group_user").sudo()._apply_group(self.env.ref("sale.group_auto_done_setting"))
        self.sale_order.with_user(public_user.id).sudo().action_confirm()

        self.assertFalse(public_user.has_group("sale.group_auto_done_setting"))
        self.assertTrue(self.sale_order.locked)

    def test_order_status_email_is_sent_synchronously_if_not_configured(self):
        """Test that the order status email is sent synchronously when nothing is configured."""
        self.env["ir.config_parameter"].sudo().set_bool("sale.async_emails", False)

        self.sale_order._send_order_notification_mail(self.confirmation_email_template)
        self.assertFalse(
            self.env["ir.cron.trigger"].sudo().search_count([("cron_id", "=", self.async_emails_cron.id)]),
            msg="The email should be sent synchronously when the system parameter is not set.",
        )

    def test_order_status_email_is_sent_asynchronously_if_configured(self):
        """Test that the order status email is sent asynchronously when configured."""
        self.env["ir.config_parameter"].sudo().set_bool("sale.async_emails", True)

        self.sale_order._send_order_notification_mail(self.confirmation_email_template)
        self.assertTrue(
            self.sale_order.pending_email_template_id,
            msg="The email template should be saved on the sales order.",
        )
        self.assertTrue(
            self.env["ir.cron.trigger"].sudo().search_count([("cron_id", "=", self.async_emails_cron.id)]),
            msg="The asynchronous email sending cron should be triggered.",
        )

    def test_async_emails_cron_does_not_trigger_itself(self):
        """Test that the asynchronous email sending cron does not loop indefinitely."""
        self.env["ir.config_parameter"].sudo().set_bool("sale.async_emails", True)
        self.sale_order.pending_email_template_id = self.confirmation_email_template

        with self.enter_registry_test_mode():
            self.env.ref("sale.send_pending_emails_cron").sudo().method_direct_trigger()
        self.assertFalse(
            self.sale_order.pending_email_template_id,
            msg="The email template should be removed from the sales order.",
        )
        self.assertFalse(
            self.env["ir.cron.trigger"].sudo().search_count([("cron_id", "=", self.async_emails_cron.id)]),
            msg="The email should be sent synchronously when requested by the cron.",
        )

    def test_async_emails_payment_email_keeps_the_pending_email(self):
        """ Test that a payment email does not replace the email that still waits. """
        self.env['ir.config_parameter'].sudo().set_bool('sale.async_emails', True)
        payment_email_template = self.env.ref('sale.mail_template_sale_payment_executed')
        self.sale_order._send_order_notification_mail(self.confirmation_email_template)

        with patch.object(
            self.registry['sale.order'], 'message_post_with_source', autospec=True,
        ) as message_post_mock:
            self.sale_order._send_order_notification_mail(payment_email_template)
        message_post_mock.assert_not_called()
        self.assertEqual(
            self.sale_order.pending_email_template_id, self.confirmation_email_template,
            msg="The confirmation email should keep waiting for the cron.",
        )

    def test_scheduled_mark_so_as_sent(self):
        """Check that a order gets marked as sent after a scheduled message was sent."""
        order = self.sale_order
        composer = (
            self
            .env["mail.compose.message"]
            .with_context(
                active_id=order.id,
                active_ids=order.ids,
                active_model=order._name,
                mark_so_as_sent=True,
            )
            .new({
                "body": "<h1>Your Sales Order</h1>",
                "scheduled_date": fields.Datetime.now() + timedelta(days=1),
            })
        )
        composer.action_schedule_message()

        scheduled_message = self.env["mail.scheduled.message"].search(
            [("model", "=", order._name), ("res_id", "=", order.id)], limit=1
        )
        self.assertEqual(order.state, "draft")
        scheduled_message.post_message()
        self.assertEqual(order.state, "sent")

    def test_so_discount_is_not_reset(self):
        """Check that discounts are not be recomputed on order confirmation."""
        with patch(
            "odoo.addons.sale.models.sale_order_line.SaleOrderLine._compute_discount"
        ) as patched:
            self.sale_order.action_confirm()
            self.sale_order.order_line.flush_recordset(["discount"])
            patched.assert_not_called()

    def test_so_company_empty(self):
        """Check emptying company on SO form."""
        self.env["res.company"].sudo().create({  # activate multi company for the form view
            "name": "Company 2"
        })
        so_form = Form(self.env["sale.order"])
        with self.assertRaises(ValidationError):
            so_form.company_id = self.env["res.company"]

    def test_so_is_not_invoiceable_if_only_discount_line_is_to_invoice(self):
        self.sale_order.order_line.product_id.invoice_policy = "delivery"
        self.sale_order.action_confirm()

        self.assertEqual(self.sale_order.invoice_status, "no")
        standard_lines = self.sale_order.order_line

        self.env["sale.order.discount"].create({
            "sale_order_id": self.sale_order.id,
            "discount_amount": 33,
            "discount_type": "amount",
        }).action_apply_discount()

        # Only the discount line is invoiceable (there are lines not invoiced and not invoiceable)
        discount_line = self.sale_order.order_line - standard_lines
        self.assertEqual(discount_line.invoice_status, "to invoice")
        self.assertEqual(self.sale_order.invoice_status, "no")

    def test_so_is_invoiceable_if_only_discount_line_remains_to_invoice(self):
        self.sale_order.order_line.product_id.invoice_policy = "delivery"
        self.sale_order.action_confirm()

        self.assertEqual(self.sale_order.invoice_status, "no")
        standard_lines = self.sale_order.order_line

        for sol in standard_lines:
            sol.qty_delivered = sol.product_uom_qty
        self.sale_order._create_invoices()

        self.assertEqual(self.sale_order.invoice_status, "invoiced")

        self.env["sale.order.discount"].create({
            "sale_order_id": self.sale_order.id,
            "discount_amount": 33,
            "discount_type": "amount",
        }).action_apply_discount()

        # Only the discount line is invoiceable (there are no other lines remaining to invoice)
        discount_line = self.sale_order.order_line - standard_lines
        self.assertEqual(discount_line.invoice_status, "to invoice")
        self.assertEqual(self.sale_order.invoice_status, "to invoice")

    def test_so_with_fixed_discount_zero_amount(self):
        """Applying a fixed discount of 0.0 should have no effect on the order total."""
        initial_total = self.sale_order.amount_total
        self.env["sale.order.discount"].create({
            "sale_order_id": self.sale_order.id,
            "discount_amount": 0.0,
            "discount_type": "amount",
        }).action_apply_discount()
        self.assertEqual(self.sale_order.amount_total, initial_total)

    def test_sale_order_line_product_taxes_on_branch(self):
        """Check taxes populated on SO lines from product on branch company.
        Taxes from the branch company should be taken with a fallback on parent company.
        """
        # create the following branch hierarchy:
        #     Parent company
        #         |----> Branch X
        #                   |----> Branch XX
        company = self.env.company
        branch_x = self.env["res.company"].sudo().create({
            "name": "Branch X",
            "country_id": company.country_id.id,
            "parent_id": company.id,
        })
        branch_xx = self.env["res.company"].sudo().create({
            "name": "Branch XX",
            "country_id": company.country_id.id,
            "parent_id": branch_x.id,
        })
        self.env.user.company_ids += branch_x + branch_xx
        # create taxes for the parent company and its branches
        tax_groups = self.env["account.tax.group"].sudo().create([
            {"name": "Tax Group", "company_id": company.id},
            {"name": "Tax Group X", "company_id": branch_x.id},
            {"name": "Tax Group XX", "company_id": branch_xx.id},
        ])
        tax_a = self.env["account.tax"].sudo().create({
            "name": "Tax A",
            "type_tax_use": "sale",
            "amount_type": "percent",
            "amount": 10,
            "tax_group_id": tax_groups[0].id,
            "company_id": company.id,
        })
        tax_b = self.env["account.tax"].sudo().create({
            "name": "Tax B",
            "type_tax_use": "sale",
            "amount_type": "percent",
            "amount": 15,
            "tax_group_id": tax_groups[0].id,
            "company_id": company.id,
        })
        tax_x = self.env["account.tax"].sudo().create({
            "name": "Tax X",
            "type_tax_use": "sale",
            "amount_type": "percent",
            "amount": 20,
            "tax_group_id": tax_groups[1].id,
            "company_id": branch_x.id,
        })
        tax_xx = self.env["account.tax"].sudo().create({
            "name": "Tax XX",
            "type_tax_use": "sale",
            "amount_type": "percent",
            "amount": 25,
            "tax_group_id": tax_groups[2].id,
            "company_id": branch_xx.id,
        })
        # create several products with different taxes combination
        product_all_taxes = self.env["product.product"].create({
            "name": "Product all taxes",
            "taxes_id": [Command.set((tax_a + tax_b + tax_x + tax_xx).ids)],
        })
        product_no_xx_tax = self.env["product.product"].create({
            "name": "Product no tax from XX",
            "taxes_id": [Command.set((tax_a + tax_b + tax_x).ids)],
        })
        product_no_branch_tax = self.env["product.product"].create({
            "name": "Product no tax from branch",
            "taxes_id": [Command.set((tax_a + tax_b).ids)],
        })
        product_no_tax = self.env["product.product"].create({
            "name": "Product no tax",
            "taxes_id": [],
        })
        # create a SO from Branch XX
        so_form = Form(self.env["sale.order"].with_company(branch_xx))
        so_form.partner_id = self.partner
        # add 4 SO lines with the different products:
        # - Product all taxes           => tax from Branch XX should be set
        # - Product no tax from XX      => tax from Branch X should be set
        # - Product no tax from branch  => 2 taxes from parent company should be set
        # - Product no tax              => no tax should be set
        with so_form.order_line.new() as line:
            line.product_id = product_all_taxes
        with so_form.order_line.new() as line:
            line.product_id = product_no_xx_tax
        with so_form.order_line.new() as line:
            line.product_id = product_no_branch_tax
        with so_form.order_line.new() as line:
            line.product_id = product_no_tax
        so = so_form.save()
        self.assertRecordValues(
            so.order_line,
            [
                {"product_id": product_all_taxes.id, "tax_ids": tax_xx.ids},
                {"product_id": product_no_xx_tax.id, "tax_ids": tax_x.ids},
                {"product_id": product_no_branch_tax.id, "tax_ids": (tax_a + tax_b).ids},
                {"product_id": product_no_tax.id, "tax_ids": []},
            ],
        )

    def test_price_recomputation_on_readonly_unit_price(self):
        """Make sure that price computation works fine when unit price is readonly.

        Since the client doesn't send readonly fields, flagging the field as readonly
        will result in the `price_unit` being absent from the values, but not the
        `technical_price_unit` field, which would disable the price computation.

        This test makes sure that the `technical_price_unit` is correctly discarded
        if not provided in the same request as the `price_unit`
        """
        self.pricelist = self._enable_pricelists()
        self.sale_order.pricelist_id = self.pricelist
        self.pricelist.item_ids = [
            Command.create({
                "product_id": self.product.id,
                "fixed_price": 22.0,
                "min_quantity": 3.0,
            })
        ]

        # Order update
        product_sol = self.sale_order.order_line[0]
        self.assertNotEqual(product_sol.price_unit, 22)
        self.sale_order.write({
            "order_line": [
                Command.update(
                    product_sol.id, {"product_uom_qty": 4.0, "technical_price_unit": 22.0}
                )
            ]
        })
        self.assertEqual(product_sol.price_unit, 22.0)

        # Order creation
        new_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({
                    "product_id": self.product.id,
                    "product_uom_qty": 5.0,
                    "technical_price_unit": 22.0,
                })
            ],
        })
        self.assertEqual(new_order.order_line.price_unit, 22.0)

    def test_technical_price_unit_if_precomputed_unit_price(self):
        # Pre-computed price (not in the create values) shouldn't be protected
        self.pricelist = self._enable_pricelists()
        self.pricelist.item_ids = [
            Command.create({
                "product_id": self.product.id,
                "fixed_price": 18.0,
                "min_quantity": 3.0,
            })
        ]
        order = self._create_so()
        sol = order.order_line

        self.assertRecordValues(sol, [{"price_unit": 20.0, "technical_price_unit": 20.0}])
        sol.product_uom_qty = 7
        self.assertRecordValues(sol, [{"price_unit": 18.0, "technical_price_unit": 18.0}])

    def _get_line_changes_message(self, order):
        self.env.cr.flush()  # Posts the tracking of the order
        return order.message_ids.filtered(
            lambda m: "Order lines updated" in m.body or "Prices updated" in m.body
        )

    def _get_last_message(self, order):
        self.env.cr.flush()  # Posts the tracking of the order
        return order.message_ids[0]

    def _get_text(self, message):
        return " ".join(html2plaintext(message.body).split())

    def _update_confirmed_order_lines(self):
        """Confirm the order, then change a unit price and a quantity and add a line at once."""
        order = self.sale_order
        order.action_confirm()
        product_line, service_line = order.order_line
        order.write({
            "order_line": [
                Command.update(product_line.id, {"price_unit": 15.0}),
                Command.update(service_line.id, {"product_uom_qty": 10.0}),
                Command.create({"product_id": self.product.id, "product_uom_qty": 1.0}),
            ]
        })
        return order

    def test_line_changes_are_logged_in_one_message(self):
        order = self._update_confirmed_order_lines()
        self.assertEqual(len(self._get_line_changes_message(order)), 1)

    def test_line_changes_message_lists_each_change_and_the_totals(self):
        order = self._update_confirmed_order_lines()
        text = self._get_text(self._get_line_changes_message(order))
        for expected_log in (
            "Test Product: Unit Price: $ 20.00 -> $ 15.00",
            "Test Service Product: Quantity: 12.5 -> 10 Units Invoiced Quantity: 0 Units",
            "Added: Test Product (Quantity: 1 Units, Unit Price: $ 20.00)",
            "$ 725.00 → *$ 595.00* (Total) $ 725.00 → *$ 595.00* (Untaxed Amount)",
        ):
            with self.subTest(expected_log=expected_log):
                self.assertIn(expected_log, text)

    def _update_order_from_catalog(self):
        """Send the quotation, then change a quantity and remove a line from the product catalog."""
        order = self.sale_order
        order.action_quotation_sent()
        # Serialized in JSON, as sent back by the catalog
        old_values = json.loads(json.dumps(order.get_catalog_line_changes_values()))
        catalog_order = order.with_context(catalog_update=True)
        for product, quantity in ((self.product, 7.0), (self.service_product, 0.0)):
            catalog_order._update_order_line_info(
                product, quantity, product.uom_id, child_field="order_line"
            )
        order.log_catalog_line_changes(old_values)
        return order

    def test_catalog_changes_are_logged_in_one_message(self):
        order = self._update_order_from_catalog()
        self.assertEqual(len(self._get_line_changes_message(order)), 1)

    def test_catalog_changes_message_lists_removed_line(self):
        order = self._update_order_from_catalog()
        self.assertIn(
            "Removed: Test Service Product (Quantity: 12.5 Units, Unit Price: $ 50.00)",
            self._get_text(self._get_line_changes_message(order)),
        )

    def test_line_changes_beyond_the_limit_are_summed_up(self):
        order = self.sale_order
        order.action_quotation_sent()
        order.order_line = [Command.create({"product_id": self.product.id}) for _i in range(12)]
        self.assertIn(
            "Added: Test Product (Quantity: 1 Units, Unit Price: $ 20.00) ... and 2 more changes",
            self._get_text(self._get_line_changes_message(order)),
        )

    def test_no_log_line_changes_on_order_creation(self):
        order = self._create_so(state="sale")
        self.assertFalse(self._get_line_changes_message(order))

    def test_line_set_to_zero_quantity_is_logged_as_removed(self):
        order = self.sale_order
        order.action_quotation_sent()
        order.order_line[0].product_uom_qty = 0.0
        self.assertIn(
            "Removed: Test Product (Quantity: 5 Units, Unit Price: $ 20.00)",
            self._get_text(self._get_line_changes_message(order)),
        )

    def test_line_set_from_zero_quantity_is_logged_as_added(self):
        order = self._create_so(
            order_line=[Command.create({"product_id": self.product.id, "product_uom_qty": 0.0})]
        )
        order.action_quotation_sent()
        order.order_line.product_uom_qty = 1.0
        self.assertIn(
            "Added: Test Product (Quantity: 1 Units, Unit Price: $ 20.00)",
            self._get_text(self._get_line_changes_message(order)),
        )

    def test_no_log_line_changes_on_draft_order(self):
        self.sale_order.order_line[0].write({"product_uom_qty": 2.0, "price_unit": 1.0})
        self.assertFalse(self._get_line_changes_message(self.sale_order))

    def test_draft_order_logs_only_the_totals(self):
        self.sale_order.order_line[0].product_uom_qty = 2.0
        self.assertEqual(
            self._get_text(self._get_last_message(self.sale_order)),
            "$ 725.00 → *$ 665.00* (Total) $ 725.00 → *$ 665.00* (Untaxed Amount)",
        )

    def test_draft_order_tracks_pricelist_change(self):
        pricelist = self._enable_pricelists()
        with Form(self.sale_order) as order_form:
            order_form.pricelist_id = pricelist
        self.assertIn(
            f"*{pricelist.display_name}* (Pricelist)",
            self._get_text(self._get_last_message(self.sale_order)),
        )

    def test_pricelist_change_logs_single_prices_updated_line(self):
        pricelist = self._enable_pricelists()
        pricelist.item_ids = [Command.create({"product_id": self.product.id, "fixed_price": 18.0})]
        order = self.sale_order
        order.action_quotation_sent()
        self.env.cr.flush()  # Posts the status change, as in a separate request
        with Form(order) as order_form:
            order_form.pricelist_id = pricelist

        self.assertEqual(
            self._get_text(self._get_line_changes_message(order)),
            f"Prices updated (Pricelist: {pricelist.display_name}) "
            "$ 725.00 → *$ 715.00* (Total) $ 725.00 → *$ 715.00* (Untaxed Amount)",
        )

    def _assert_reaching_pricelist_item_logs_only_quantity(self, item_vals):
        """Raise the quantity of a sent quotation to the minimum of a pricelist item that lowers the
        price to 18 (fixed price or discount), and check that only the quantity is logged."""
        pricelist = self._enable_pricelists()
        pricelist.item_ids = [
            Command.create({"product_id": self.product.id, "min_quantity": 10.0, **item_vals})
        ]
        order = self._create_so(pricelist_id=pricelist.id)
        order.action_quotation_sent()
        order.order_line.product_uom_qty = 10.0
        self.assertEqual(
            self._get_text(self._get_line_changes_message(order)),
            "*Order lines updated:* Test Product: Quantity: 1 -> 10 Units "
            "$ 20.00 → *$ 180.00* (Total) $ 20.00 → *$ 180.00* (Untaxed Amount)",
        )

    def test_price_set_by_pricelist_is_not_logged(self):
        self._assert_reaching_pricelist_item_logs_only_quantity({"fixed_price": 18.0})

    def test_manual_discount_is_logged(self):
        order = self.sale_order
        order.action_quotation_sent()
        order.order_line[0].discount = 10.0
        self.assertIn(
            "Test Product: Discount: 0.0% -> 10.0%",
            self._get_text(self._get_line_changes_message(order)),
        )

    def test_manual_price_set_back_to_product_price_is_logged(self):
        order = self.sale_order
        order.action_quotation_sent()
        product_line = order.order_line[0]
        product_line.price_unit = 15.0
        self.env.cr.flush()  # Logs the change, as in a separate request
        product_line.price_unit = 20.0
        self.assertIn(
            "Test Product: Unit Price: $ 15.00 -> $ 20.00",
            self._get_text(self._get_line_changes_message(order)[0]),
        )

    def test_discount_set_by_pricelist_is_not_logged(self):
        self._assert_reaching_pricelist_item_logs_only_quantity({
            "compute_price": "discount",
            "price_discount": 10.0,
        })

    def test_manual_discount_removed_is_logged(self):
        order = self.sale_order
        order.action_quotation_sent()
        product_line = order.order_line[0]
        product_line.discount = 10.0
        self.env.cr.flush()  # Logs the change, as in a separate request
        product_line.discount = 0.0
        self.assertIn(
            "Test Product: Discount: 10.0% -> 0.0%",
            self._get_text(self._get_line_changes_message(order)[0]),
        )

    def test_sale_warnings(self):
        """Test warnings when partner/products with sale warnings are used."""
        partner_with_warning = self.env["res.partner"].create({
            "name": "Test Partner",
            "sale_warn_msg": "Highly infectious disease",
        })
        child_partner = self.env["res.partner"].create({
            "type": "invoice",
            "parent_id": partner_with_warning.id,
            "sale_warn_msg": "Slightly infectious disease",
        })
        sale_order = self.env["sale.order"].create({"partner_id": partner_with_warning.id})
        sale_order2 = self.env["sale.order"].create({"partner_id": child_partner.id})

        product_with_warning1 = self.env["product.product"].create({
            "name": "Test Product 1",
            "sale_line_warn_msg": "Highly corrosive",
        })
        product_with_warning2 = self.env["product.product"].create({
            "name": "Test Product 2",
            "sale_line_warn_msg": "Toxic pollutant",
        })
        self.env["sale.order.line"].create([
            {"order_id": sale_order.id, "product_id": product_with_warning1.id},
            {"order_id": sale_order.id, "product_id": product_with_warning2.id},
            # Warnings for duplicate products should not appear.
            {"order_id": sale_order.id, "product_id": product_with_warning1.id},
            {"order_id": sale_order2.id, "product_id": product_with_warning1.id},
            {"order_id": sale_order2.id, "product_id": product_with_warning2.id},
            # Warnings for duplicate products should not appear.
            {"order_id": sale_order2.id, "product_id": product_with_warning1.id},
        ])

        sale_order2.action_confirm()
        sale_order2._create_invoices()
        invoice = Form(sale_order2.invoice_ids[0])

        expected_warnings = (
            "Test Partner - Highly infectious disease",
            "Test Product 1 - Highly corrosive",
            "Test Product 2 - Toxic pollutant",
        )
        expected_warnings_for_sale_order2 = (
            "Test Partner, Invoice - Slightly infectious disease",
            "Test Partner - Highly infectious disease",
            "Test Product 1 - Highly corrosive",
            "Test Product 2 - Toxic pollutant",
        )
        self.assertEqual(sale_order.sale_warning_text, "\n".join(expected_warnings))
        self.assertEqual(
            sale_order2.sale_warning_text, "\n".join(expected_warnings_for_sale_order2)
        )
        self.assertEqual(invoice.sale_warning_text, "\n".join(expected_warnings_for_sale_order2))

    def test_sale_order_email_subtitle(self):
        """Test email notification subtitle for Sale Order with and without partner name."""
        partner = self.env["res.partner"].create({"type": "invoice", "parent_id": self.partner.id})
        self.sale_order.partner_id = partner
        context = self.sale_order._notify_by_email_prepare_rendering_context(
            message=self.env["mail.message"]
        )
        self.assertEqual(context["subtitles"][0], self.sale_order.name)

        self.sale_order.partner_id.name = "Test Partner"
        context = self.sale_order._notify_by_email_prepare_rendering_context(
            message=self.env["mail.message"]
        )
        self.assertEqual(context["subtitles"][0], f"{self.sale_order.name} - Test Partner")

    def test_sale_order_unit_price_recompute_on_product_change(self):
        """Ensure price_unit is correctly recomputed when the product is
        changed after manually changing the price.
        """
        product2 = self.env["product.product"].create({"name": "Test Product2", "list_price": 0.0})
        sol = self.sale_order.order_line[0]
        # Manually change the product & price on the SO line
        with Form(sol) as sol_form:
            sol_form.product_id = product2
            sol_form.price_unit = 100
        # Expected price_subtotal = custom unit price * quantity
        self.assertAlmostEqual(
            sol.price_subtotal,
            100 * sol.product_uom_qty,
            msg="price_total should be equal to expected_total",
        )
        # Unit price should reset after changing the product
        with Form(sol) as sol_form:
            sol_form.product_id = self.product
        # Expected price_subtotal = list price * quantity
        self.assertAlmostEqual(
            sol.price_subtotal,
            self.product.list_price * sol.product_uom_qty,
            msg="price_total should be equal to expected_total",
        )

    def test_amount_to_invoice_at_date_with_uom(self):
        self.env.user.group_ids += self.env.ref('uom.group_uom')
        uom_dozens = self.env.ref('uom.product_uom_dozen')

        product_data = {
            'name': 'SuperProduct',
            'type': 'consu',
            'list_price': 100,
        }
        product = self.env['product.product'].create(product_data)

        so_form = Form(self.env['sale.order'])
        so_form.partner_id = self.partner
        with so_form.order_line.new() as so_line:
            so_line.product_id = product
            so_line.product_uom_id = uom_dozens
            so_line.product_uom_qty = 2
        so = so_form.save()

        so.order_line[0].qty_delivered = 2

        self.assertEqual(so.order_line[0].price_unit, 1200)
        self.assertEqual(so.order_line[0].amount_to_invoice_at_date, 2400)


@tagged("post_install", "-at_install")
class TestSaleOrderInvoicing(AccountTestInvoicingCommon, SaleCommon):
    _test_user_groups = None  # FIXME list needed groups

    def test_invoice_state_when_ordered_quantity_is_negative(self):
        """When you invoice a SO line with a product that is invoiced on ordered quantities and has
        a negative ordered quantity, this test ensures that the invoicing status of the SO line is
        'invoiced' (and not 'upselling')."""
        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({"product_id": self.product.id, "product_uom_qty": -1}),
                Command.create({"name": "Productless SOL", "product_uom_qty": -1}),
            ],
        })
        sale_order.action_confirm()
        sale_order._create_invoices(final=True)
        self.assertTrue(
            sale_order.invoice_status == "invoiced",
            'Sale: The invoicing status of the SO should be "invoiced"',
        )

    def test_action_close_invoicing(self):
        """Test manually closing invoicing for sales orders."""
        # Test with 0 records
        self.env["sale.order"].action_close_invoicing()

        sale_order_1 = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 5})],
        })
        sale_order_2 = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 3})],
        })

        # Draft orders cannot be closed
        with self.assertRaises(UserError, msg="Draft orders cannot be closed"):
            sale_order_1.action_close_invoicing()

        (sale_order_1 | sale_order_2).action_confirm()

        # Test closing 1 record
        sale_order_1.action_close_invoicing()
        self.assertTrue(sale_order_1.invoicing_closed)
        self.assertEqual(sale_order_1.invoice_status, "invoiced")
        self.assertTrue(sale_order_1.message_ids.filtered(lambda m: "Invoicing closed" in m.body))

        # Test closing 2+ records
        (sale_order_1 | sale_order_2).action_close_invoicing()
        self.assertTrue(sale_order_2.invoicing_closed)

        # Already closed orders don't duplicate messages
        message_count = len(sale_order_1.message_ids)
        sale_order_1.action_close_invoicing()
        self.assertEqual(len(sale_order_1.message_ids), message_count)

    def test_action_reopen_order(self):
        """Test reopening invoicing for manually closed sales orders."""
        # Test with 0 records
        self.env["sale.order"].action_reopen_order()

        sale_order_1 = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 5})],
        })
        sale_order_2 = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 3})],
        })

        (sale_order_1 | sale_order_2).action_confirm()

        # Reopening non-closed orders does nothing
        message_count = len(sale_order_1.message_ids)
        sale_order_1.action_reopen_order()
        self.assertEqual(len(sale_order_1.message_ids), message_count)

        # Close and reopen 1 record
        (sale_order_1 | sale_order_2).action_close_invoicing()
        sale_order_1.action_reopen_order()
        self.assertFalse(sale_order_1.invoicing_closed)
        self.assertTrue(sale_order_2.invoicing_closed)
        self.assertTrue(sale_order_1.message_ids.filtered(lambda m: "Invoicing reopened" in m.body))

        # Reopen 2+ records
        (sale_order_1 | sale_order_2).action_close_invoicing()
        (sale_order_1 | sale_order_2).action_reopen_order()
        self.assertFalse(sale_order_1.invoicing_closed)
        self.assertFalse(sale_order_2.invoicing_closed)

    def test_sol_invoice_policy(self):
        """SOL invoice policy should come from the product when available,
        otherwise fallback on the company policy.
        """
        self.env.company.sale_invoice_policy = "delivery"
        self.product.invoice_policy = "order"

        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({"product_id": self.product.id, "product_uom_qty": 4}),
                Command.create({"name": "Productless SOL", "product_uom_qty": 5, "price_unit": 42}),
            ],
        })

        product_line, productless_line = sale_order.order_line
        sale_order.action_confirm()

        self.assertEqual(product_line.invoice_policy, "order")
        self.assertEqual(product_line.qty_to_invoice, 4)

        self.assertEqual(productless_line.invoice_policy, "delivery")
        self.assertEqual(productless_line.qty_to_invoice, 0)

        productless_line.qty_delivered = 3
        self.assertEqual(productless_line.qty_to_invoice, 3)


@tagged("post_install", "-at_install")
class TestSalesTeam(SaleCommon):
    _test_user_groups = (
        'product.group_product_manager',
        'sales_team.group_sale_manager',  # FIXME: use sales_team.group_sale_salesman
    )

    _test_user_name = 'Test Sales & Product Manager'

    @classmethod
    def setUpClass(cls):
        super().setUpClass()

        # set up users
        cls.sale_team_2 = cls.env["crm.team"].create({"name": "Test Sales Team (2)"})
        cls.user_in_team = cls.env["res.users"].create({
            "email": "team0user@example.com",
            "login": "team0user",
            "name": "User in Team 0",
        })
        cls.sale_team.write({"member_ids": [(4, cls.user_in_team.id)]})
        cls.user_not_in_team = cls.env["res.users"].create({
            "email": "noteamuser@example.com",
            "login": "noteamuser",
            "name": "User Not In Team",
        })

    def test_assign_sales_team_from_partner_user(self):
        """Use the team from the customer's sales person, if it is set."""
        partner = self.env["res.partner"].create({
            "name": "Customer of User In Team",
            "user_id": self.user_in_team.id,
        })
        sale_order = self.env["sale.order"].create({"partner_id": partner.id})
        self.assertEqual(
            sale_order.team_id.id, self.sale_team.id, "Should assign to team of sales person"
        )

    def test_assign_sales_team_when_changing_user(self):
        """When we assign a sales person, change the team on the sales order to their team."""
        sale_order = self.env["sale.order"].create({
            "user_id": self.user_not_in_team.id,
            "partner_id": self.partner.id,
            "team_id": self.sale_team_2.id,
        })
        sale_order.user_id = self.user_in_team
        self.assertEqual(
            sale_order.team_id.id, self.sale_team.id, "Should assign to team of sales person"
        )

    def test_keep_sales_team_when_changing_user_with_no_team(self):
        """When we assign a sales person that has no team, do not reset the team to default."""
        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "team_id": self.sale_team_2.id,
        })
        sale_order.user_id = self.user_not_in_team
        self.assertEqual(
            sale_order.team_id.id, self.sale_team_2.id, "Should not reset the team to default"
        )

    def test_sale_order_analytic_distribution_change(self):
        self.env.user.group_ids += self.env.ref("analytic.group_analytic_accounting")

        analytic_plan = self.env["account.analytic.plan"].create({"name": "Plan Test"})
        analytic_account_super = self.env["account.analytic.account"].create({
            "name": "Super Account",
            "plan_id": analytic_plan.id,
        })
        analytic_account_great = self.env["account.analytic.account"].create({
            "name": "Great Account",
            "plan_id": analytic_plan.id,
        })
        super_product = self.env["product.product"].create({"name": "Super Product"})
        great_product = self.env["product.product"].create({"name": "Great Product"})
        self.env["account.analytic.distribution.model"].create([
            {
                "analytic_distribution": {analytic_account_super.id: 100},
                "product_id": super_product.id,
            },
            {
                "analytic_distribution": {analytic_account_great.id: 100},
                "product_id": great_product.id,
            },
        ])
        partner = self.env["res.partner"].create({"name": "Test Partner"})
        sale_order = self.env["sale.order"].create({"partner_id": partner.id})
        sol = self.env["sale.order.line"].create({
            "name": super_product.name,
            "product_id": super_product.id,
            "order_id": sale_order.id,
        })

        self.assertEqual(
            sol.analytic_distribution,
            {str(analytic_account_super.id): 100},
            "The analytic distribution should be set to Super Account",
        )
        sol.write({"product_id": great_product.id})
        self.assertEqual(
            sol.analytic_distribution,
            {str(analytic_account_great.id): 100},
            "The analytic distribution should be set to Great Account",
        )

        so_no_analytic_account = self.env["sale.order"].create({"partner_id": partner.id})
        sol_no_analytic_account = self.env["sale.order.line"].create({
            "name": super_product.name,
            "product_id": super_product.id,
            "order_id": so_no_analytic_account.id,
            "analytic_distribution": False,
        })
        so_no_analytic_account.action_confirm()
        self.assertFalse(
            sol_no_analytic_account.analytic_distribution,
            "The compute should not overwrite what the user has set.",
        )

        sale_order.action_confirm()
        sol_on_confirmed_order = self.env["sale.order.line"].create({
            "name": super_product.name,
            "product_id": super_product.id,
            "order_id": sale_order.id,
        })

        self.assertEqual(
            sol_on_confirmed_order.analytic_distribution,
            {str(analytic_account_super.id): 100},
            "The analytic distribution should be set to Super Account, even for confirmed orders",
        )

    def test_sale_order_line_analytic_distribution_computed_once_on_create(self):
        """The amounts of the lines are precomputed and read the analytic distribution, which should
        be precomputed as well instead of being computed again once the lines are created."""
        self.env.user.group_ids += self.env.ref("analytic.group_analytic_accounting")

        analytic_plan = self.env["account.analytic.plan"].create({"name": "Plan Test"})
        analytic_account = self.env["account.analytic.account"].create({
            "name": "Super Account",
            "plan_id": analytic_plan.id,
        })
        product = self.env["product.product"].create({"name": "Super Product"})
        self.env["account.analytic.distribution.model"].create({
            "analytic_distribution": {analytic_account.id: 100},
            "product_id": product.id,
        })

        DistributionModel = self.registry["account.analytic.distribution.model"]
        with patch.object(DistributionModel, "_get_distribution", autospec=True, side_effect=DistributionModel._get_distribution) as get_distribution:
            sale_order = self.env["sale.order"].create({
                "partner_id": self.partner.id,
                "order_line": [Command.create({"product_id": product.id})],
            })
            self.env.flush_all()

        self.assertEqual(get_distribution.call_count, 1, "The analytic distribution should be computed once")
        self.assertEqual(sale_order.order_line.analytic_distribution, {str(analytic_account.id): 100})

    def test_sale_order_analytic_distribution_computed_once_per_criteria(self):
        """Lines sharing the same criteria should look up the analytic distribution models only once."""
        self.env.user.group_ids += self.env.ref("analytic.group_analytic_accounting")

        analytic_plan = self.env["account.analytic.plan"].create({"name": "Plan Test"})
        analytic_account_super, analytic_account_great = self.env["account.analytic.account"].create([
            {"name": "Super Account", "plan_id": analytic_plan.id},
            {"name": "Great Account", "plan_id": analytic_plan.id},
        ])
        super_product, great_product = self.env["product.product"].create([
            {"name": "Super Product"},
            {"name": "Great Product"},
        ])
        self.env["account.analytic.distribution.model"].create([
            {"analytic_distribution": {analytic_account_super.id: 100}, "product_id": super_product.id},
            {"analytic_distribution": {analytic_account_great.id: 100}, "product_id": great_product.id},
        ])

        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [
                Command.create({"product_id": super_product.id}),
                Command.create({"product_id": super_product.id}),
                Command.create({"product_id": super_product.id}),
                Command.create({"product_id": great_product.id}),
            ],
        })

        other_partner = self.env["res.partner"].create({"name": "Other Partner"})

        DistributionModel = self.registry["account.analytic.distribution.model"]
        with patch.object(DistributionModel, "_get_distribution", autospec=True, side_effect=DistributionModel._get_distribution) as get_distribution:
            sale_order.partner_id = other_partner
            sale_order.flush_recordset()

        self.assertEqual(get_distribution.call_count, 2, "The distribution should be looked up once per distinct criteria")
        self.assertEqual(sale_order.order_line.mapped("analytic_distribution"), [
            {str(analytic_account_super.id): 100},
            {str(analytic_account_super.id): 100},
            {str(analytic_account_super.id): 100},
            {str(analytic_account_great.id): 100},
        ])

    def test_cannot_assign_tax_of_mismatch_company(self):
        """Test that sol cannot have assigned tax belonging to a different company."""
        company_a = self.env["res.company"].sudo().create({"name": "A"})
        company_b = self.env["res.company"].sudo().create({"name": "B"})
        self.env.user.company_ids += company_a + company_b
        tax_group_a = self.env["account.tax.group"].sudo().create({
            "name": "A",
            "company_id": company_a.id,
        })
        tax_group_b = self.env["account.tax.group"].sudo().create({
            "name": "B",
            "company_id": company_b.id,
        })
        country = self.env["res.country"].search([], limit=1)

        tax_a = self.env["account.tax"].sudo().create({
            "name": "A",
            "amount": 10,
            "company_id": company_a.id,
            "tax_group_id": tax_group_a.id,
            "country_id": country.id,
        })
        tax_b = self.env["account.tax"].sudo().create({
            "name": "B",
            "amount": 10,
            "company_id": company_b.id,
            "tax_group_id": tax_group_b.id,
            "country_id": country.id,
        })

        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "company_id": company_a.id,
        })
        product = self.env["product.product"].create({"name": "Product"})

        # In sudo to simulate an user that have access to both companies.
        sol = (
            self
            .env["sale.order.line"]
            .sudo()
            .create({
                "name": product.name,
                "product_id": product.id,
                "order_id": sale_order.id,
                "tax_ids": tax_a,
            })
        )

        with self.assertRaises(UserError):
            sol.tax_ids = tax_b

    def test_assign_tax_multi_company(self):
        root_company = self.env["res.company"].sudo().create({"name": "B0 company"})
        root_company.write({
            "child_ids": [
                Command.create({"name": "B1 company"}),
                Command.create({"name": "B2 company"}),
            ]
        })
        self.env.user.company_ids += root_company + root_company.child_ids

        country = self.env["res.country"].search([], limit=1)
        basic_tax_group = self.env["account.tax.group"].sudo().create({
            "name": "basic group",
            "country_id": country.id,
        })
        tax_b0 = self.env["account.tax"].sudo().create({
            "name": "B0 tax",
            "company_id": root_company.id,
            "amount": 10,
            "tax_group_id": basic_tax_group.id,
            "country_id": country.id,
        })
        tax_b1 = self.env["account.tax"].sudo().create({
            "name": "B1 tax",
            "company_id": root_company.child_ids[0].id,
            "amount": 11,
            "tax_group_id": basic_tax_group.id,
            "country_id": country.id,
        })
        tax_b2 = self.env["account.tax"].sudo().create({
            "name": "B2 tax",
            "company_id": root_company.child_ids[1].id,
            "amount": 20,
            "tax_group_id": basic_tax_group.id,
            "country_id": country.id,
        })

        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "company_id": root_company.child_ids[0].id,
        })
        product = self.env["product.product"].create({"name": "Product"})

        # In sudo to simulate an user that have access to both companies.
        sol_b1 = (
            self
            .env["sale.order.line"]
            .sudo()
            .create({
                "name": product.name,
                "product_id": product.id,
                "order_id": sale_order.id,
                "tax_ids": tax_b1,
            })
        )

        # should not raise anything
        sol_b1.tax_ids = tax_b0
        sol_b1.tax_ids = tax_b1
        # should raise (b2 is not on the same branch lineage as b1)
        with self.assertRaises(UserError):
            sol_b1.tax_ids = tax_b2

    def test_downpayment_amount_constraints(self):
        """Check that down payment amounts should be in the interval ]0, 1]."""
        self.sale_order.prepayment_percent = 1.0
        with self.assertRaises(ValidationError):
            self.sale_order.prepayment_percent = -1
        with self.assertRaises(ValidationError):
            self.sale_order.prepayment_percent = 1.01

    def test_qty_delivered_on_creation(self):
        """Check that the qty delivered of sol is automatically set to 0.0 when an so is created."""
        sale_order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id})],
        })
        self.assertEqual(
            self.env["sale.order.line"].search([
                "&",
                ("order_id", "=", sale_order.id),
                ("qty_delivered", "=", 0.0),
            ]),
            sale_order.order_line,
        )

    def test_recompute_taxes(self):
        """Test the action that can be triggered after a fiscal position change."""
        special_tax = self.env["account.tax"].sudo().create({
            "name": "special_tax_10",
            "amount_type": "percent",
            "amount": 25.0,
            "include_base_amount": True,
            "price_include_override": "tax_included",
        })

        mapping_a = self.env["account.fiscal.position"].sudo().create({"name": "Special Tax Reduction"})
        mapping_b = self.env["account.fiscal.position"].sudo().create({"name": "Special Tax Reduction"})
        self.env["account.tax"].sudo().create({
            "name": "tax_a",
            "amount_type": "percent",
            "amount": 12.5,
            "include_base_amount": True,
            "price_include_override": "tax_included",
            "fiscal_position_ids": mapping_a,
            "original_tax_ids": special_tax,
        })

        self.env["account.tax"].sudo().create({
            "name": "tax_b",
            "amount_type": "percent",
            "amount": 5.0,
            "include_base_amount": True,
            "price_include_override": "tax_included",
            "fiscal_position_ids": mapping_b,
            "original_tax_ids": special_tax,
        })

        sales_tax = self.env["account.tax"].sudo().create({
            "name": "VAT 20%",
            "amount_type": "percent",
            "amount": 20.0,
            "price_include_override": "tax_included",
        })

        # taxes and standard price need to be set on the product, as they will be
        # recomputed when changing the fiscal position.
        self.product.write({
            "lst_price": 300,
            "taxes_id": [Command.set((special_tax + sales_tax).ids)],
        })

        order = self.env["sale.order"].create({
            "partner_id": self.partner.id,
            "order_line": [Command.create({"product_id": self.product.id, "product_uom_qty": 1.0})],
        })

        self.assertEqual(order.amount_total, 300)
        self.assertEqual(order.amount_tax, 100)
        order.fiscal_position_id = mapping_a
        order._recompute_taxes()
        self.assertEqual(order.amount_total, 270)
        self.assertEqual(order.amount_tax, 70)
        order.fiscal_position_id = mapping_b
        order._recompute_taxes()
        self.assertEqual(order.amount_total, 252)
        self.assertEqual(order.amount_tax, 52)

        # Test `_onchange_fpos_id_recompute_taxes`

        (partner_no_fpos, partner_fpos_a_1, partner_fpos_a_2) = self.env["res.partner"].create([
            {"name": "Partner No FPOS"},
            {"name": "Partner 1 FPOS A", "property_account_position_id": mapping_a.id},
            {"name": "Partner 2 FPOS A", "property_account_position_id": mapping_a.id},
        ])

        with Form(self.env["sale.order"]) as order_form:
            order_form.partner_id = partner_no_fpos
            with order_form.order_line.new() as line_form:
                line_form.product_id = self.product
                line_form.product_uom_qty = 1.0
        form_order = order_form.save()
        self.assertEqual(form_order.amount_total, 300)
        self.assertEqual(form_order.amount_tax, 100)

        # Setting a partner with a different fpos should recompute taxes.
        order_form.partner_id = partner_fpos_a_1
        form_order = order_form.save()
        self.assertEqual(form_order.amount_total, 270)
        self.assertEqual(form_order.amount_tax, 70)
        self.assertEqual(form_order.fiscal_position_id, mapping_a)

        # Setting a partner with the same fpos shouldn't recompute taxes.
        with patch(
            "odoo.addons.sale.models.sale_order_line.SaleOrderLine._compute_tax_ids"
        ) as patched:
            order_form.partner_id = partner_fpos_a_2
            form_order = order_form.save()
            patched.assert_not_called()


@tagged("post_install", "-at_install")
class TestSaleMailComposerUI(MailCommon, HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["mail.alias.domain"].create({"name": "example.com"})
        cls.partner = cls.env["res.partner"].create({
            "name": "test customer",
            "lang": "en_US",
            "email": "en@example.com",
        })
        cls.quotation = cls.env["sale.order"].create({"partner_id": cls.partner.id})

    def test_mail_attachment_removal_tour(self):
        url = f"/odoo/sales/{self.quotation.id}"
        with self.mock_mail_app():
            self.start_tour(url, "mail_attachment_removal_tour", login="admin")

    def test_mail_button_translation(self):
        """Test the final rendering context to ensure the button is properly translated
        for each recipient's language, checking both the 'View' and the type_name."""
        self.env["res.lang"]._activate_lang("fr_FR")
        self.partner_fr = self.env["res.partner"].create({
            "name": "French Customer",
            "lang": "fr_FR",
            "email": "fr@example.com",
        })
        # Quotation -> SO
        self.quotation.action_confirm()
        self.message = self.env["mail.message"].create({
            "model": "sale.order",
            "res_id": self.quotation.id,
            "body": "Testing button translation",
            "message_type": "comment",
        })
        recipients_data = [
            {
                "id": self.partner.id,
                "lang": "en_US",
                "type": "customer",
                "notif": "email",
                "groups": [],
                "uid": self.partner.user_ids[0].id if self.partner.user_ids else False,
            },
            {
                "id": self.partner_fr.id,
                "lang": "fr_FR",
                "type": "follower",
                "notif": "email",
                "groups": [],
                "uid": self.partner_fr.user_ids[0].id if self.partner_fr.user_ids else False,
            },
        ]

        iterator = self.quotation._notify_get_classified_recipients_iterator(
            message=self.message, recipients_data=recipients_data
        )
        results = {lang: group for lang, render_values, group in iterator}

        button_en = results["en_US"].get("button_access", {}).get("title", "")
        button_fr = results["fr_FR"].get("button_access", {}).get("title", "")

        self.assertNotEqual(
            button_en,
            button_fr,
            "The button text is identical, the context language was not fetched correctly.",
        )

        self.assertEqual(
            button_en, "View Sales Order", f"Expected 'View Sales Order', got '{button_en}'"
        )
        self.assertEqual(
            button_fr, "Voir Commande client", f"Expected 'Voir Commande client', got '{button_fr}'"
        )
