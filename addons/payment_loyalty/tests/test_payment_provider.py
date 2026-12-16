# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo.tests import new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.payment.tests.common import PaymentCommon
from odoo.addons.payment_loyalty.tests.common import publish_loyalty_provider


@tagged("-at_install", "post_install")
class TestPaymentProvider(PaymentCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gift_card_provider = publish_loyalty_provider(cls.env, "gift_card", cls.company)
        cls.ewallet_provider = publish_loyalty_provider(cls.env, "ewallet", cls.company)

    def _find_available_providers(self, **kwargs):
        return self.env["payment.provider"]._find_available_providers(
            self.company.id, self.partner.id, self.amount, currency_id=self.currency.id, **kwargs
        )

    def test_gift_card_provider_is_hidden_from_payment_form(self):
        self.assertNotIn(self.gift_card_provider, self._find_available_providers())

    def test_ewallet_provider_is_hidden_from_payment_form(self):
        self.assertNotIn(self.ewallet_provider, self._find_available_providers())

    def _find_invoice_form_providers(self, user=None):
        provider_model = self.env["payment.provider"].with_user(user or self.portal_user).sudo()
        return provider_model._find_available_providers(
            self.company.id,
            self.portal_partner.id,
            self.amount,
            currency_id=self.company.currency_id.id,
            invoice_id=1,
        )

    def _create_ewallet(self, points, partner=None):
        program = self.env["loyalty.program"].create({
            "name": "eWallets",
            "program_type": "ewallet",
        })
        self.env["loyalty.card"].create({
            "program_id": program.id,
            "partner_id": (partner or self.portal_partner).id,
            "points": points,
        })

    def test_gift_card_provider_is_shown_in_invoice_payment_form(self):
        self.assertIn(self.gift_card_provider, self._find_invoice_form_providers())

    def test_ewallet_provider_is_shown_in_invoice_payment_form_of_ewallet_owner(self):
        self._create_ewallet(points=50)
        self.assertIn(self.ewallet_provider, self._find_invoice_form_providers())

    def test_ewallet_provider_is_hidden_from_invoice_payment_form_without_balance(self):
        self._create_ewallet(points=0)
        self.assertNotIn(self.ewallet_provider, self._find_invoice_form_providers())

    def test_ewallet_provider_is_hidden_from_invoice_payment_form_of_public_user(self):
        self._create_ewallet(points=50)
        providers = self._find_invoice_form_providers(user=self.public_user)
        self.assertNotIn(self.ewallet_provider, providers)

    def _get_spendable_ewallets(self, user):
        return self.ewallet_provider.with_user(user)._get_spendable_ewallets(
            self.portal_partner.id, self.company.currency_id.id
        )

    def test_ewallet_of_other_company_contact_is_not_spendable_from_payment_form(self):
        colleague = self.env["res.partner"].create({
            "name": "Colleague",
            "parent_id": self.portal_partner.id,
        })
        self._create_ewallet(points=50, partner=colleague)
        self.assertFalse(self._get_spendable_ewallets(self.portal_user))

    def test_ewallet_of_customer_is_not_spendable_by_contact_of_its_company(self):
        contact_user = new_test_user(self.env, login="customer_contact", groups="base.group_portal")
        contact_user.partner_id.parent_id = self.portal_partner
        self._create_ewallet(points=50)
        self.assertFalse(self._get_spendable_ewallets(contact_user))

    def test_ewallet_of_customer_is_not_spendable_by_user_of_other_company(self):
        self._create_ewallet(points=50)
        self.assertFalse(self._get_spendable_ewallets(self.internal_user))

    def test_ewallet_provider_supports_manual_capture(self):
        # The cart holds the eWallet balance until the order is confirmed
        self.assertEqual(self.ewallet_provider.support_manual_capture, "full_only")

    def test_non_payment_program_has_no_provider(self):
        provider = self.env["payment.provider"]._get_loyalty_provider("loyalty", self.company)
        self.assertFalse(provider)

    def test_gift_card_provider_is_live_after_install(self):
        self.assertTrue(self.gift_card_provider.is_live)

    def test_ewallet_provider_is_live_after_install(self):
        self.assertTrue(self.ewallet_provider.is_live)

    def test_copy_of_loyalty_card_provider_is_live(self):
        # The providers are copied for each new company; loyalty cards have no test environment
        self.assertTrue(self.gift_card_provider.copy().is_live)

    def test_program_creation_makes_provider_live(self):
        self.gift_card_provider.write({"is_live": False, "is_published": False})
        self.env["loyalty.program"].create({"name": "Gift Cards", "program_type": "gift_card"})
        self.assertTrue(self.gift_card_provider.is_live)

    def test_program_creation_publishes_provider(self):
        self.ewallet_provider.write({"is_live": False, "is_published": False})
        self.env["loyalty.program"].create({"name": "eWallets", "program_type": "ewallet"})
        self.assertTrue(self.ewallet_provider.is_published)

    def test_program_creation_does_not_enable_provider_of_other_company(self):
        other_company = self.env["res.company"].create({"name": "Other Company"})
        other_provider = self.gift_card_provider.copy({"company_id": other_company.id})
        self.env["loyalty.program"].create({"name": "Gift Cards", "program_type": "gift_card"})
        self.assertFalse(other_provider.is_published)


@tagged("-at_install", "post_install")
class TestPaymentProviderJournal(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.bank_journal = cls.company_data["default_journal_bank"]
        # Without a program, the bank journals have no line for the loyalty card providers
        cls.bank_journal.inbound_payment_method_line_ids.filtered(
            lambda line: line.code in ("gift_card", "ewallet")
        ).unlink()

    def _create_ewallet_program(self):
        self.env["loyalty.program"].sudo().create({"name": "eWallets", "program_type": "ewallet"})

    def _get_bank_journal_method_codes(self):
        return self.bank_journal.inbound_payment_method_line_ids.mapped("code")

    def test_ewallet_program_creation_adds_ewallet_method_to_bank_journal(self):
        self._create_ewallet_program()
        self.assertIn("ewallet", self._get_bank_journal_method_codes())

    def test_ewallet_program_creation_does_not_add_gift_card_method_to_bank_journal(self):
        self._create_ewallet_program()
        self.assertNotIn("gift_card", self._get_bank_journal_method_codes())
