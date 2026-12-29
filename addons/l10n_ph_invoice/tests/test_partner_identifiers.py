# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import Command
from odoo.exceptions import AccessError
from odoo.tests import tagged

from odoo.addons.l10n_ph_invoice.tests.common import TestPhInvoiceCommon


@tagged("post_install_l10n", "post_install", "-at_install")
class TestPartnerPrivilegeIdentifiers(TestPhInvoiceCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({
            "name": "Juan dela Cruz",
            "country_id": cls.env.ref("base.ph").id,
            "additional_identifiers": {"PH_SC_ID": "SC-456"},
        })
        cls.pwd_privilege = cls.env["l10n_ph.discount.privilege"].sudo().create({
            "name": "PWD",
            "discount_type": "pwd",
            "discount_amount": 0.2,
            "account_id": cls.company_data["default_account_revenue"].id,
        })
        cls.product = cls.env["product.product"].create({"name": "Office Lamp", "list_price": 100.0})

    def test_identifiers_available_for_ph_contacts(self):
        keys = {
            "PH_PWD_ID",
            "PH_SC_ID",
            "PH_NCAA_ID",
            "PH_SOLO_PARENT_ID",
            "PH_MEDAL_OF_VALOR_ID",
        }
        self.assertLessEqual(keys, set(self.partner.available_additional_identifiers_metadata))
        be_partner = self.partner.copy({"country_id": self.env.ref("base.be").id})
        self.assertFalse(keys & set(be_partner.available_additional_identifiers_metadata))

    def _create_partner_invoice(self, partner, privilege=None):
        invoice = self._create_invoice_with_lines(
            ("Lamp", self.product, 100.0),
            partner_id=partner.id,
        )
        if privilege:
            self._apply_privilege(invoice, privilege_id=privilege.id, apply_on="all")
        return invoice

    def test_discount_id_follows_the_privilege_and_the_customer(self):
        company = self.env["res.partner"].create({
            "name": "Dela Cruz Family",
            "is_company": True,
            "country_id": self.env.ref("base.ph").id,
            "additional_identifiers": {"PH_PWD_ID": "PWD-COMPANY"},
        })
        employee, other_contact = self.env["res.partner"].create([
            {
                "name": "Pedro dela Cruz",
                "parent_id": company.id,
                "country_id": self.env.ref("base.ph").id,
                "additional_identifiers": {"PH_PWD_ID": "PWD-123"},
            },
            {"name": "Maria dela Cruz", "parent_id": company.id, "country_id": self.env.ref("base.ph").id},
        ])

        invoice = self._create_partner_invoice(employee)
        self.assertFalse(invoice.l10n_ph_id_discount_type or invoice.l10n_ph_discount_id_no)  # no privilege

        # The ID of the contact itself, and not the one of its company
        invoice = self._create_partner_invoice(employee, self.pwd_privilege)
        self.assertEqual(invoice.l10n_ph_id_discount_type, "pwd")
        self.assertEqual(invoice.l10n_ph_discount_id_no, "PWD-123")

        self.assertFalse(self._create_partner_invoice(other_contact, self.pwd_privilege).l10n_ph_discount_id_no)
        # The customer only has a Senior Citizen ID
        self.assertFalse(self._create_partner_invoice(self.partner, self.pwd_privilege).l10n_ph_discount_id_no)

        invoice.partner_id = False
        self.assertFalse(invoice.l10n_ph_id_discount_type)

    def test_typing_the_discount_id_on_the_invoice(self):
        partner = self.env["res.partner"].create({"name": "No ID yet", "country_id": self.env.ref("base.ph").id})
        invoice = self._create_partner_invoice(partner, self.pwd_privilege)
        self.assertFalse(invoice.l10n_ph_discount_id_no)

        invoice.l10n_ph_discount_id_no = "PWD-999"  # recorded on the customer
        self.assertEqual(partner.additional_identifiers, {"PH_PWD_ID": "PWD-999"})
        self.assertEqual(invoice.l10n_ph_discount_id_no, "PWD-999")

        # The customer is only written when the ID changes: the user may not be allowed to
        user = self.env["res.users"].create({
            "name": "Invoicing user",
            "login": "invoicing_user_ph",
            "group_ids": [Command.set(self.env.ref("account.group_account_invoice").ids)],
        })
        invoice_as_user = invoice.with_user(user)
        invoice_as_user.l10n_ph_discount_id_no = "PWD-999"
        with self.assertRaises(AccessError):
            invoice_as_user.l10n_ph_discount_id_no = "PWD-456"
