import requests
from base64 import b64decode, b64encode
from cryptography.fernet import Fernet
from lxml import etree
from unittest import mock

from odoo import api, Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger
from odoo.tools.misc import file_open

from odoo.addons.l10n_fr_pdp.models.account_edi_xml_ubl_21_fr import CPRO_INVOICE_IDENTIFIER
from odoo.addons.mail.tests.common import MailCase

from .common import (
    FAKE_UUID,
    FILE_PATH,
    TestL10nFrPdpCommon,
    mock_pdp_annuaire_lookup,
    mock_pdp_peppol_lookup_not_found,
    mock_pdp_peppol_lookup_success,
    mock_pdp_registration,
)


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nFrPdp(TestL10nFrPdpCommon, MailCase):
    """ Partner, registration and UBL tests, grouped in one class to only pay the costly `setUpClass` once. """

    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ubl_namespaces = {
            'cbc': "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
            'cac': "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
        }

    @classmethod
    def subfolders(cls):
        return 'ubl_21_fr', 'invoice', 'fr'

    # -------------------------------------------------------------------------
    # PARTNER
    # -------------------------------------------------------------------------

    def test_compact_identifiers_in_test_mode(self):
        partner = self.env['res.partner'].create({
            'name': 'French partner',
            'country_id': self.env.ref('base.fr').id,
            'l10n_fr_siret': '397 471 822 00114',
        })
        self.assertEqual(partner.additional_identifiers['FR_SIRET'], '39747182200114')

        partner.write({
            'l10n_fr_siret': '397 471 822 00110',
            'l10n_fr_siren': '397 471 822',
        })
        self.assertEqual(partner.additional_identifiers['FR_SIRET'], '39747182200110')
        self.assertEqual(partner.additional_identifiers['FR_SIREN'], '397471822')

    def test_preserve_test_demo_identifiers(self):
        cases = (
            ('FR_SIREN', '397.471.822', '397471822'),
            ('FR_SIRET', '397.471.822.00110', '39747182200110'),
            ('FR_SIREN', '397 47A 822', '397 47A 822'),
            ('FR_SIREN', '397 471 82', '397 471 82'),
            ('FR_SIRET', '397 471 822 0011A', '397 471 822 0011A'),
            ('FR_SIRET', '397 471 822 0011', '397 471 822 0011'),
            ('FR_CTC', '397 471 822_00110', '397 471 822_00110'),
        )
        partner_model = self.env['res.partner']

        for edi_mode in ('test', 'demo'):
            with mock.patch.object(
                self.env.registry['res.company'],
                '_get_peppol_edi_mode',
                return_value=edi_mode,
            ):
                for key, value, expected in cases:
                    with self.subTest(edi_mode=edi_mode, key=key, value=value):
                        result = partner_model._validate_identifier(
                            key, value, validation='error',
                        )
                        self.assertTrue(result['valid'])
                        self.assertEqual(result['value'], expected)

    def test_pdp_identifier_derivation(self):
        # SIREN is derived from the FR SIRET/SIREN identifier and `routing_identifier` computed from SIREN
        partner = self.env["res.partner"].create({
            'name': 'SUPER FRENCH PARTNER',
            'street': 'Rue Fabricy, 16',
            'zip': '59000',
            'city': 'Lille',
            'country_id': self.env.ref('base.fr').id,
            'phone': '+33 1 23 45 67 89',
            'vat': 'FR23334175221',
            'additional_identifiers': {'FR_SIRET': '33417522117412'},
            'invoice_edi_format': 'ubl_21_fr',
        })
        # SIREN derived from the SIRET; routing endpoint is auto-filled.
        self.assertEqual(partner._l10n_fr_pdp_get_siren(), '334175221')
        self.assertEqual(partner.routing_identifier, '0225:334175221')

        # A partner identified by SIREN only (9 digits) derives the same SIREN.
        partner_siren = self.env["res.partner"].create({
            'name': 'SUPER FRENCH PARTNER 2',
            'country_id': self.env.ref('base.fr').id,
            'vat': 'FR23334175221',
            'additional_identifiers': {'FR_SIREN': '334175221'},
            'invoice_edi_format': 'ubl_21_fr',
        })
        self.assertEqual(partner_siren._l10n_fr_pdp_get_siren(), '334175221')
        self.assertEqual(partner_siren.routing_identifier, '0225:334175221')

        partner_pdp = self.env["res.partner"].create({
            'name': 'SUPER FRENCH PARTNER 3',
            'country_id': self.env.ref('base.fr').id,
            'vat': 'FR23334175221',
            'invoice_edi_format': 'ubl_21_fr',
        })
        self.assertTrue(partner_pdp.l10n_fr_is_pdp)
        self.assertEqual(partner_pdp._l10n_fr_pdp_get_siren(), '334175221')
        self.assertEqual(partner_pdp.routing_identifier, '0225:334175221')
        contact = self.env['res.partner'].create({'name': 'French contact', 'parent_id': partner_pdp.id})
        self.assertEqual(contact._l10n_fr_pdp_get_siren(), '334175221')
        # Setting the endpoint explicitly routes the partner via PDP (EAS 0225).
        partner_pdp.routing_identifier = '0225:334175221_33417522105821'
        self.assertTrue(partner_pdp.l10n_fr_is_pdp)

    def test_pdp_edi_formats(self):
        partner = self.partner_a
        partner.invoice_sending_method = 'peppol'
        self.assertTrue(partner.l10n_fr_is_pdp)
        with self.assertRaises(UserError):
            partner.invoice_edi_format = 'ubl_bis3'

        partner.invoice_sending_method = 'email'
        partner.invoice_edi_format = 'ubl_bis3'

    def test_create_partner_with_pdp_einvoicing_info(self):
        """Check that a new contact without a country can be saved with French e-invoicing information filled in."""
        partner = self.env['res.partner'].create({
            'name': 'New French e-invoicing partner',
            'invoice_sending_method': 'peppol',
            'invoice_edi_format': 'ubl_21_fr',
            'routing_scheme': '0225',
        })
        self.assertRecordValues(partner, [{
            'invoice_sending_method': 'peppol',
            'invoice_edi_format': 'ubl_21_fr',
            'routing_scheme': '0225',
        }])

        with self.assertRaisesRegex(ValidationError, r'only France E-Invoicing \(UBL 2.1\) is supported'):
            self.env['res.partner'].create({
                'name': 'New French e-invoicing partner',
                'invoice_sending_method': 'peppol',
                'invoice_edi_format': 'ubl_bis3',
                'routing_scheme': '0225',
            })

    def test_einvoicing_terminology_by_company(self):
        self.assertEqual(self.env.company._get_einvoicing_network_name(), "the Approved Platform")
        self.assertEqual(
            self.env.company._get_einvoicing_identifier_name(),
            "French e-invoicing identifier",
        )
        partner_fields = self.env['res.partner'].fields_get(['invoice_sending_method'])
        sending_methods = dict(partner_fields['invoice_sending_method']['selection'])
        self.assertEqual(sending_methods['peppol'], "by the Approved Platform")

        move = self._create_invoice(partner_id=self.belgian_partner.id)
        wizard = self.env['account.move.send.wizard'].new({'move_id': move})
        self.assertEqual(wizard._get_peppol_checkbox_label("by Peppol"), "by the Approved Platform")
        self.assertEqual(
            wizard._get_peppol_checkbox_addendum_disable_reason(),
            " (Customer not available for French E-Invoicing)",
        )
        move.peppol_move_state = 'done'
        self.assertEqual(
            wizard._get_peppol_checkbox_addendum_disable_reason(),
            " (Previously sent)",
        )
        with self.assertRaisesRegex(UserError, "sent via the Approved Platform"):
            move.action_cancel_peppol_documents()
        self.assertEqual(
            self.env['account.move.send']._get_peppol_partner_want_peppol_message(self.belgian_partner, move),
            f"{self.belgian_partner.display_name} has requested electronic invoices reception via French E-Invoicing.",
        )
        french_move = self._create_invoice(partner_id=self.partner_a.id)
        self.assertEqual(
            self.env['account.move.send']._get_peppol_partner_want_peppol_message(self.partner_a, french_move),
            f"{self.partner_a.display_name} has requested electronic invoices reception via French E-Invoicing.",
        )

        company_lu = self.add_company('base.test_company_template2', {
            'name': 'Luxembourg company',
            'country_id': self.env.ref('base.lu').id,
        })
        company_lu.partner_id.write({
            'routing_identifier': '0009:96851575905899',
        })
        self.assertTrue(company_lu._peppol_is_french_company())
        self.assertEqual(company_lu._get_einvoicing_network_name(), "Peppol")
        self.assertEqual(
            company_lu._get_einvoicing_identifier_name(),
            "Peppol EAS and/or Endpoint identifier",
        )
        partner_fields = self.env['res.partner'].with_company(company_lu).fields_get(['invoice_sending_method'])
        sending_methods = dict(partner_fields['invoice_sending_method']['selection'])
        self.assertEqual(sending_methods['peppol'], "by Peppol")

        company_fr_peppol = self.env['res.company'].create({
            'name': 'French company registered on Peppol',
            'country_id': self.env.ref('base.fr').id,
            'account_peppol_proxy_state': 'receiver',
        })
        self.assertEqual(company_fr_peppol._get_peppol_proxy_type(), 'peppol')
        self.assertEqual(company_fr_peppol._get_einvoicing_network_name(), "the Approved Platform")
        partner_fields = self.env['res.partner'].with_company(company_fr_peppol).fields_get(['invoice_sending_method'])
        sending_methods = dict(partner_fields['invoice_sending_method']['selection'])
        self.assertEqual(sending_methods['peppol'], "by the Approved Platform")

    def test_einvoicing_terminology_without_company(self):
        # Mail tracking can request fields_get without a current company.
        with mock.patch.object(api.Environment, 'company', property(lambda env: env['res.company'])):
            partner_model = self.env['res.partner']
            partner_model.fields_get(attributes=())
            partner_fields = partner_model.fields_get(['invoice_sending_method'])
        sending_methods = dict(partner_fields['invoice_sending_method']['selection'])
        self.assertEqual(sending_methods['peppol'], "by Peppol")

    def test_einvoicing_terminology_fields_get_without_selection(self):
        # Mail tracking calls fields_get without attributes during module installs, when
        # the res.company columns of the installed module may not exist yet
        with mock.patch.object(self.registry['res.company'], '_l10n_fr_pdp_uses_french_terminology') as mock_terminology:
            self.env['res.partner'].fields_get(['invoice_sending_method'], attributes=())
        mock_terminology.assert_not_called()

    def test_validate_partner_be_invalid_format(self):
        partner = self.belgian_partner
        with mock_pdp_peppol_lookup_not_found(['0208:0239843188']):  # not on Peppol
            partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'not_valid',
            'pdp_verification_display_state': 'peppol_not_valid',
            'invoice_edi_format': 'ubl_bis3',
        }])

        self.assertFalse(partner.l10n_fr_is_pdp)

        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock_pdp_peppol_lookup_success(['0208:0239843188']),
        ):
            partner.invoice_edi_format = 'xrechnung'
            partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'not_valid_format',
            'pdp_verification_display_state': 'peppol_not_valid_format',
        }])

    def test_validate_partner_be(self):
        partner = self.belgian_partner
        self.assertFalse(partner.l10n_fr_is_pdp)
        with mock_pdp_peppol_lookup_not_found(['0208:0239843188']):  # not on Peppol
            partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'not_valid',
            'pdp_verification_display_state': 'peppol_not_valid',
            'invoice_edi_format': 'ubl_bis3',
        }])

        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock_pdp_peppol_lookup_success(['0208:0239843188'], ubl_services=False),
        ):
            partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'not_valid_format',
            'pdp_verification_display_state': 'peppol_not_valid_format',
        }])

        partner.invoice_sending_method = False
        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock_pdp_peppol_lookup_success(['0208:0239843188']),
        ):
            partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'valid',
            'pdp_verification_display_state': 'peppol_valid',
            'invoice_sending_method': False,
        }])

    def test_validate_partner_fr(self):
        partner = self.partner_a
        self.assertTrue(partner.l10n_fr_is_pdp)
        with mock_pdp_annuaire_lookup():  # not in the annuaire
            partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'not_valid',
            'pdp_verification_display_state': 'pdp_not_valid',
            'invoice_edi_format': 'ubl_21_fr',
        }])

        partner.invoice_sending_method = False
        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock_pdp_annuaire_lookup('334175221_33417522105821'),
            mock_pdp_peppol_lookup_success(['0225:334175221_33417522105821']),
        ):
            partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'valid',
            'pdp_verification_display_state': 'pdp_valid',
            'invoice_sending_method': False,
        }])

    def test_track_pdp_verification_display_state(self):
        self.env = self.env(context={**self.env.context, 'lang': 'en_US'})
        partner = self.partner_a
        messages_before = partner.message_ids

        partner.button_account_peppol_check_partner_endpoint()
        self.env.cr.precommit.run()

        message = partner.message_ids - messages_before
        self.assertEqual(len(message), 1)
        self.assertMessageFields(message, {
            'tracking_values': [(
                'pdp_verification_display_state',
                'selection',
                'Not verified yet',
                'Partner is not in the annuaire',
            )],
        })

    def test_validate_partner_fr_b2g(self):
        self.env = self.env(context={**self.env.context, 'lang': 'en_US'})
        partner = self.partner_a
        self.assertTrue(partner.l10n_fr_is_pdp)
        with mock_pdp_annuaire_lookup():  # not in the annuaire
            partner.button_account_peppol_check_partner_endpoint()
        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'not_valid',
            'pdp_verification_display_state': 'pdp_not_valid',
            'invoice_edi_format': 'ubl_21_fr',
        }])

        partner.invoice_sending_method = False
        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock_pdp_annuaire_lookup('334175221_33417522105821', b2g=True),
            mock_pdp_peppol_lookup_success(['0225:334175221_33417522105821']),
        ):
            partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'valid',
            'pdp_verification_display_state': 'pdp_valid',
            'invoice_sending_method': False,
            'peppol_supported_documents': [CPRO_INVOICE_IDENTIFIER],
        }])
        self.assertTrue(self.env['account.edi.xml.ubl_21_fr']._pdp_is_b2g(partner))

    def test_account_move_send_annuaire_single_match(self):
        self.env.company.write({
            'account_peppol_proxy_state': 'receiver',
        })

        self.partner_a.write({
            'routing_scheme': False,
            'routing_endpoint': False,
        })

        self.assertEqual(self.partner_a.peppol_verification_state, 'not_verified')
        self.assertEqual(self.partner_a.pdp_verification_display_state, 'not_verified')

        invoice = self._create_french_invoice()
        invoice.action_post()

        mocked_lookup_result = {
            "lines": [{"identifier": "123456789_12345678900012"}],
        }

        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock.patch.object(self.env.registry['res.partner'], '_fetch_active_annuaire_lines', return_value=mocked_lookup_result),
            mock_pdp_annuaire_lookup('123456789_12345678900012'),
            mock_pdp_peppol_lookup_success(['0225:123456789_12345678900012']),
        ):
            wizard = self.env['account.move.send.wizard'].with_context(
                active_model='account.move',
                active_ids=invoice.ids
            ).create({})
            peppol_box = wizard.sending_method_checkboxes.get('peppol', {})

            self.assertRecordValues(self.partner_a, [{
                'routing_scheme': '0225',
                'routing_endpoint': '123456789_12345678900012',
                'peppol_verification_state': 'valid',
                'pdp_verification_display_state': 'pdp_valid',
            }])
            self.assertNotIn('l10n_fr_pdp_ambiguous_annuaire', wizard.alerts or {})
            self.assertTrue(peppol_box.get('checked'))

    def test_validate_partner_fr_without_contact_rights_test_mode(self):
        """ Verifying a partner's peppol status (e.g. when sending an invoice) only updates an
        internal cache field and must not be blocked by a lack of write access on res.partner. """
        user = self.simple_accountman
        self.assertFalse(user.has_group('base.group_partner_manager'))
        partner = self.partner_a.with_user(user)
        self.assertEqual(self.env.company._get_peppol_edi_mode(), 'test')

        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock_pdp_annuaire_lookup('334175221_33417522105821'),
            mock_pdp_peppol_lookup_success(['0225:334175221_33417522105821']),
        ):
            partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'valid',
            'pdp_verification_display_state': 'pdp_valid',
        }])

    def test_validate_partner_fr_without_contact_rights_demo_mode(self):
        """ Same as above, but going through the l10n_fr_pdp demo-mode verification shortcut
        (`_mock_get_peppol_verification_state`) instead of querying the PDP annuaire. """
        self.proxy_user.edi_mode = 'demo'
        self.assertEqual(self.env.company._get_peppol_edi_mode(), 'demo')

        user = self.simple_accountman
        self.assertFalse(user.has_group('base.group_partner_manager'))
        partner = self.partner_a.with_user(user)

        partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'valid',
            'pdp_verification_display_state': 'pdp_valid',
        }])

    def test_validate_partner_fr_b2g_without_contact_rights_test_mode(self):
        """ The B2G (Chorus Pro) placeholder on `peppol_supported_documents` is another automatic
        side effect of verifying a partner and must not require write access on res.partner either. """
        user = self.simple_accountman
        self.assertFalse(user.has_group('base.group_partner_manager'))
        partner = self.partner_a.with_user(user)

        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock_pdp_annuaire_lookup('334175221_33417522105821', b2g=True),
            mock_pdp_peppol_lookup_success(['0225:334175221_33417522105821']),
        ):
            partner.button_account_peppol_check_partner_endpoint()

        self.assertRecordValues(partner, [{
            'peppol_verification_state': 'valid',
            'pdp_verification_display_state': 'pdp_valid',
            'peppol_supported_documents': [CPRO_INVOICE_IDENTIFIER],
        }])
        self.assertTrue(self.env['account.edi.xml.ubl_21_fr']._pdp_is_b2g(partner))

    def test_account_move_send_annuaire_multiple_matches(self):
        self.env.company.write({
            'account_peppol_proxy_state': 'receiver',
        })

        self.partner_a.write({
            'routing_scheme': '9957',
            'routing_endpoint': 'FR23334175221',
        })

        self.assertEqual(self.partner_a.peppol_verification_state, 'not_verified')
        self.assertEqual(self.partner_a.pdp_verification_display_state, 'not_verified')

        invoice = self._create_french_invoice()
        invoice.action_post()

        mocked_lookup_result = {
            "lines": [
                {"identifier": "334175221_33417522117412"},
                {"identifier": "334175221"},
                {"identifier": "334175221_33417522100034"}
            ]
        }

        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock.patch.object(self.env.registry['res.partner'], '_fetch_active_annuaire_lines', return_value=mocked_lookup_result),
            mock_pdp_annuaire_lookup('334175221'),
            mock_pdp_peppol_lookup_success(['0225:334175221']),
        ):
            self.env['account.move.send.wizard'].with_context(
                active_model='account.move',
                active_ids=invoice.ids
            ).create({})

            self.assertRecordValues(self.partner_a, [{
                'routing_scheme': '0225',
                'routing_endpoint': '334175221',
                'peppol_verification_state': 'valid',
                'pdp_verification_display_state': 'pdp_valid',
            }])

    def test_account_move_send_annuaire_reverify_endpoint(self):
        self.env.company.write({
            'account_peppol_proxy_state': 'receiver',
        })

        self.partner_a.write({
            'routing_scheme': '0002',
            'routing_endpoint': '968515759',
            'peppol_verification_state': 'not_valid',
        })

        invoice = self._create_french_invoice()
        invoice.action_post()

        mocked_lookup_result = {
            "lines": [{"identifier": "968515759"}],
        }

        with (
            mock.patch.object(self.env.registry['res.company'], 'search', lambda *args, **kwargs: self.env.company),
            mock.patch.object(self.env.registry['res.partner'], '_fetch_active_annuaire_lines', return_value=mocked_lookup_result),
            mock_pdp_annuaire_lookup('968515759'),
            mock_pdp_peppol_lookup_success(['0225:968515759']),
        ):
            wizard = self.env['account.move.send.wizard'].with_context(
                active_model='account.move',
                active_ids=invoice.ids
            ).create({})

            peppol_box = wizard.sending_method_checkboxes.get('peppol', {})

            self.assertRecordValues(self.partner_a, [{
                'routing_scheme': '0225',
                'routing_endpoint': '968515759',
                'peppol_verification_state': 'valid',
                'pdp_verification_display_state': 'pdp_valid',
            }])
            self.assertTrue(peppol_box.get('checked'))

    def test_enable_pilot_phase_with_branch(self):
        proxy_client = self.env['account_edi_proxy_client.user'].search([('proxy_type', '=', 'pdp')], limit=1)
        branch = self.env['res.company'].create([{
            'name': "Branch",
            'parent_id': self.company_data['company'].id,
            'l10n_fr_pdp_pilot_phase': False,
            'account_fiscal_country_id': self.company_data['company'].account_fiscal_country_id.id,
            'account_edi_proxy_client_ids': [Command.set(proxy_client.ids)],
            'currency_id': self.env.ref('base.EUR').id,
            'l10n_fr_pdp_annuaire_start_date': fields.Date.today(),
        }])

        # Enabling the pilot phase on an authenticated branch should not raise a traceback
        branch.write({
            'l10n_fr_pdp_pilot_phase': True,
        })
        branch.env.flush_all()
        self.assertTrue(branch.l10n_fr_f10_enable_reporting)

    # -------------------------------------------------------------------------
    # REGISTRATION
    # -------------------------------------------------------------------------

    def _get_participant_vals(self):
        return {
            'pdp_identifier': '000000000',
            'contact_email': 'yourcompany@test.example.com',
        }

    def test_pdp_create_participant_missing_siren(self):
        self.env.company.partner_id.write({
            'routing_identifier': None,
            'additional_identifiers': {},
            'vat': False,
        })
        self.assertFalse(self.env.company.partner_id._l10n_fr_pdp_get_siren())
        wizard = self.env['pdp.registration'].create({'contact_email': "test@pdp.example.com"})
        # we can not suggest a pdp identifier; we display a warning instead
        self.assertFalse(wizard.pdp_identifier)
        self.assertTrue(wizard.warnings['company_siren_warning'])
        with self.assertRaisesRegex(UserError, "The Identifier is required."):
            wizard.button_register_pdp_participant()

    def test_pdp_create_participant_missing_pdp_identifier(self):
        # When the company does not have a 0225 peppol EAS set we should still suggest
        # an identifier in the wizard.
        self.env.company.partner_id.write({
            'vat': 'FR58944716448',
            'routing_identifier': '0002:944716448',
            'additional_identifiers': {'FR_SIREN': '944716448'},
        })
        self.assertFalse(self.env.company.pdp_identifier)
        wizard = self.env['pdp.registration'].create({'contact_email': 'yourcompany@test.example.com'})
        self.assertEqual(wizard.pdp_identifier, '944716448')
        with mock_pdp_registration():
            wizard.button_register_pdp_participant()
        self.assertRecordValues(self.env.company, [{
            'pdp_identifier': '944716448',
            'routing_identifier': '0225:944716448',
        }])

    def test_pdp_create_participant_invalid_identifier(self):
        # Registering a participant with an invalid identifier should raise an error
        wizard = self.env['pdp.registration'].create({
            'pdp_identifier': 'abc',
            'contact_email': 'yourcompany@test.example.com',
        })
        with self.assertRaisesRegex(UserError, "The Identifier is not valid. The expected format is: SIREN, SIREN_SIRET, SIREN_SIRET_CodeRoutage or SIREN_SuffixeAdressage"):
            wizard.button_register_pdp_participant()

    def test_pdp_create_participant_missing_data(self):
        # creating a participant without identifier should not be possible
        wizard = self.env['pdp.registration'].create({
            'pdp_identifier': '944716448',
            'contact_email': False,
        })
        with self.assertRaisesRegex(ValidationError, "The contact email is required."):
            wizard.button_register_pdp_participant()

        wizard = self.env['pdp.registration'].create({
            'pdp_identifier': False,
            'contact_email': 'yourcompany@test.example.com',
        })
        with self.assertRaisesRegex(UserError, "The Identifier is required."):
            wizard.button_register_pdp_participant()

    def test_pdp_create_participant_change_identifier(self):
        # Updating the identifier in the wizard should
        #  - Update the company `pdp_identifier`
        #  - Register the company with that value
        company = self.env.company
        self.env.company.partner_id.write({
            'routing_identifier': '0225:552008443',
        })
        wizard = self.env['pdp.registration'].create({})
        self.assertEqual(wizard.pdp_identifier, '552008443')
        wizard.write({
            'pdp_identifier': '944716448',
            'contact_email': 'yourcompany@test.example.com',
        })
        with mock_pdp_registration():
            wizard.button_register_pdp_participant()
        self.assertRecordValues(company, [{
            'account_peppol_proxy_state': 'smp_registration',
            'pdp_identifier': '944716448',
            'routing_identifier': '0225:944716448',
        }])

    def test_pdp_create_participant_receiver(self):
        company = self.env.company
        self.assertEqual(company.pdp_identifier, '968515759_96851575905899')
        wizard = self.env['pdp.registration'].create({
            'pdp_identifier': '944716448',
            'contact_email': 'yourcompany@test.example.com',
        })
        with mock_pdp_registration(peppol_state='receiver'):
            wizard.button_register_pdp_participant()
            self.assertRecordValues(company, [{
                'account_peppol_proxy_state': 'smp_registration',
                'pdp_identifier': '944716448',
                'routing_identifier': '0225:944716448',
            }])

            # The participant should be automatically registered as receiver after some time
            self.env['account_edi_proxy_client.user']._cron_peppol_get_participant_status()
            self.assertEqual(self.env.company.account_peppol_proxy_state, 'receiver')

    def test_pdp_create_reject_participant(self):
        # the account_peppol_proxy_state should change to rejected
        # if we reject the participant
        company = self.env.company
        wizard = self.env['pdp.registration'].create(self._get_participant_vals())

        with mock_pdp_registration(peppol_state='rejected'):
            wizard.button_register_pdp_participant()
            self.env['account_edi_proxy_client.user']._cron_peppol_get_participant_status()
            self.assertEqual(company.account_peppol_proxy_state, 'rejected')

    def test_pdp_create_duplicate_participant(self):
        """ If you create a duplicate participant, it will take over the previous one"""
        with mock_pdp_registration(peppol_state='receiver'):
            wizard = self.env['pdp.registration'].create(self._get_participant_vals())
            wizard.button_register_pdp_participant()

            wizard.company_id.account_peppol_proxy_state = 'not_registered'
            wizard.account_peppol_proxy_state = 'not_registered'
            wizard.button_register_pdp_participant()
            self.assertEqual(self.env.company.account_peppol_proxy_state, 'smp_registration')

            # The participant is still a receiver on IAP
            self.env['account_edi_proxy_client.user']._cron_peppol_get_participant_status()
            self.assertEqual(self.env.company.account_peppol_proxy_state, 'receiver')

    def test_peppol_pdp_unique_constraint(self):
        """Test that we can either have a PDP or a Peppol user per company (and per edi mode)"""
        self.assertRecordValues(self.proxy_user, [{
            'active': True,
            'company_id': self.env.company.id,
            'proxy_type': 'pdp',
            'edi_mode': 'test',
        }])

        with self.assertRaises(Exception), mute_logger('odoo.sql_db'):
            self.env['account_edi_proxy_client.user'].create([{
                'active': True,
                'id_client': 'client-demo',
                'company_id': self.env.company.id,
                'edi_identification': 'client-demo',
                'private_key_id': self.env['certificate.key'].sudo()._generate_rsa_private_key(self.env.company).id,
                'refresh_token': False,
                'proxy_type': 'pdp',
                'edi_mode': 'test',
            }])

        with self.assertRaises(Exception), mute_logger('odoo.sql_db'):
            self.env['account_edi_proxy_client.user'].create([{
                'active': True,
                'id_client': 'client-demo',
                'company_id': self.env.company.id,
                'edi_identification': 'client-demo',
                'private_key_id': self.env['certificate.key'].sudo()._generate_rsa_private_key(self.env.company).id,
                'refresh_token': False,
                'proxy_type': 'peppol',
                'edi_mode': 'test',
            }])

        other_company, other2_company = self.env['res.company'].create([
            {'name': 'other', 'country_id': self.env.ref('base.fr').id},
            {'name': 'other2', 'country_id': self.env.ref('base.fr').id},
        ])
        other_pdp_user = self.env['account_edi_proxy_client.user'].create([{
            'active': True,
            'id_client': 'client-demo-pdp',
            'company_id': other_company.id,
            'edi_identification': 'client-demo',
            'private_key_id': self.env['certificate.key'].sudo()._generate_rsa_private_key(self.env.company).id,
            'refresh_token': False,
            'proxy_type': 'pdp',
            'edi_mode': 'test',
        }])
        self.assertTrue(other_pdp_user)

        other2_peppol_user = self.env['account_edi_proxy_client.user'].create([{
            'active': True,
            'id_client': 'client-demo-peppol',
            'company_id': other2_company.id,
            'edi_identification': 'client-demo',
            'private_key_id': self.env['certificate.key'].sudo()._generate_rsa_private_key(self.env.company).id,
            'refresh_token': False,
            'proxy_type': 'peppol',
            'edi_mode': 'test',
        }])
        self.assertTrue(other2_peppol_user)

    def test_pdp_out_of_sync_disconnect_keeps_config(self):
        company = self.env.company
        company.write({
            'account_peppol_proxy_state': 'receiver',
            'account_peppol_contact_email': 'pdp@test.example.com',
        })
        self.proxy_user.is_token_out_of_sync = True

        self.proxy_user._peppol_out_of_sync_disconnect_this_database()

        self.assertFalse(self.proxy_user.exists())
        self.assertRecordValues(company, [{
            'account_peppol_proxy_state': 'not_registered',
            'account_peppol_contact_email': 'pdp@test.example.com',
        }])

    def test_pdp_peppol_supported_document_types(self):
        expected_peppol_doctypes = {
            'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2::CreditNote##urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:billing:3.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##urn:cen.eu:en16931:2017#compliant#urn:fdc:nen.nl:nlcius:v1.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2::CreditNote##urn:cen.eu:en16931:2017#compliant#urn:fdc:nen.nl:nlcius:v1.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:selfbilling:3.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2::CreditNote##urn:cen.eu:en16931:2017#compliant#urn:fdc:peppol.eu:2017:poacc:selfbilling:3.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:ApplicationResponse-2::ApplicationResponse##urn:fdc:peppol.eu:poacc:trns:invoice_response:3::2.1',
        }
        expected_pdp_doctypes = {
            'urn:un:unece:uncefact:data:standard:CrossDomainAcknowledgementAndResponse:100::CrossDomainAcknowledgementAndResponse##urn:peppol:france:billing:cdv:1.0::D22B',
            'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##urn:cen.eu:en16931:2017::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2::CreditNote##urn:cen.eu:en16931:2017::2.1',
            'urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100::CrossIndustryInvoice##urn:cen.eu:en16931:2017::D16B',
            'urn:peppol:doctype:pdf+xml##urn:cen.eu:en16931:2017#conformant#urn:peppol:france:billing:Factur-X:1.0::D22B',
            'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##urn:cen.eu:en16931:2017#compliant#urn:peppol:france:billing:cius:1.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2::CreditNote##urn:cen.eu:en16931:2017#compliant#urn:peppol:france:billing:cius:1.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##urn:cen.eu:en16931:2017#conformant#urn:peppol:france:billing:extended:1.0::2.1',
            'urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2::CreditNote##urn:cen.eu:en16931:2017#conformant#urn:peppol:france:billing:extended:1.0::2.1',
            'urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100::CrossIndustryInvoice##urn:cen.eu:en16931:2017#compliant#urn:peppol:france:billing:cius:1.0::D22B',
            'urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100::CrossIndustryInvoice##urn:cen.eu:en16931:2017#conformant#urn:peppol:france:billing:extended:1.0::D22B',
        }

        # Proxy user with 'pdp' proxy_type returns both Peppol and PDP types
        self.assertEqual(self.proxy_user.proxy_type, 'pdp')
        pdp_user_doctypes = set(self.proxy_user._get_peppol_supported_document_types())
        self.assertTrue((expected_peppol_doctypes | expected_pdp_doctypes).issubset(pdp_user_doctypes))

        # Proxy user with 'peppol' proxy_type returns only Peppol types
        peppol_company = self.env['res.company'].create(
            {'name': 'peppol_test_comp', 'country_id': self.env.ref('base.fr').id}
        )
        peppol_user = self.env['account_edi_proxy_client.user'].create([{
            'active': True,
            'id_client': 'client-demo-peppol',
            'company_id': peppol_company.id,
            'edi_identification': 'client-demo',
            'private_key_id': self.env['certificate.key'].sudo()._generate_rsa_private_key(self.env.company).id,
            'refresh_token': False,
            'proxy_type': 'peppol',
            'edi_mode': 'test',
        }])
        peppol_user_doctypes = set(peppol_user._get_peppol_supported_document_types())
        self.assertTrue(expected_peppol_doctypes.issubset(peppol_user_doctypes))
        self.assertTrue(expected_pdp_doctypes.isdisjoint(peppol_user_doctypes))
        self.assertTrue(peppol_user_doctypes.issubset(pdp_user_doctypes))

    # -------------------------------------------------------------------------
    # UBL 2.1 FR
    # -------------------------------------------------------------------------

    def test_export_invoice_partner_fr(self):
        invoice = self._create_french_invoice()
        invoice.action_post()
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice")

    def test_export_invoice_partner_fr_tax_unit(self):
        """
        Under French Single Taxpayer Group rules (Assujetti Unique, CGI art. 256 C):
        - BT-29 (Seller identifier): The Single Taxpayer Group's 9-digit SIREN must appear
          under cac:PartyIdentification with schemeID "0231" (BR-FR-32).
        - BT-21/BT-22: Mandatory note #TXD#MEMBRE_ASSUJETTI_UNIQUE must appear (BR-FR-CO-14).
        - BG-11 (Tax Representative): cac:TaxRepresentativeParty must be present and contain
          the Single Taxpayer Group's VAT under BT-63 (BR-FR-CO-15), along with name (BT-62)
          and postal address (BG-12).
        - BT-31: The member company's own VAT remains under cac:AccountingSupplierParty.
        """
        self.ensure_installed('account_reports')
        other_company = self.env['res.company'].create({
            'name': 'Company 2',
            'country_id': self.env.ref('base.fr').id,
            'currency_id': self.env.company.currency_id.id,
        })
        self.env['account.tax.unit'].create({  # noqa: OLS03001
            'name': 'company_1_data',
            'country_id': self.env.ref('base.fr').id,
            'vat': 'FR05677404089',
            'company_ids': [Command.set((self.env.company + other_company).ids)],
            'main_company_id': self.env.company.id,
        })

        invoice = self._create_french_invoice()
        invoice.action_post()
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_tax_unit")

    def test_pdf_fallback_is_limited_to_french_ubl(self):
        """Incomplete French UBL data may fall back to PDF for email delivery.

        Other EDI formats must still be generated so their validation errors
        are reported instead of silently dropping the XML attachment.
        """
        invoice = self._create_french_invoice()
        invoice.action_post()
        invoice.partner_id.write({
            'vat': False,
            'additional_identifiers': False,
            'routing_identifier': False,
        })
        invoice = invoice.with_context(sending_method=['email'])

        for edi_format, needs_xml in [('ubl_21_fr', False), ('ubl_bis3', True)]:
            with self.subTest(edi_format=edi_format):
                builder = invoice.partner_id.commercial_partner_id._get_edi_builder(edi_format)
                _xml_content, errors = builder._export_invoice(invoice)
                self.assertTrue(errors)
                self.assertEqual(invoice._need_ubl_cii_xml(edi_format), needs_xml)

    def test_export_invoice_partner_fr_foreign_tax_units(self):
        """ Tax units of other countries are not French Single Taxpayer Groups: they must be ignored. """
        self.ensure_installed('account_reports')
        other_company = self.env['res.company'].create({
            'name': 'Company 2',
            'country_id': self.env.ref('base.fr').id,
            'currency_id': self.env.company.currency_id.id,
        })
        self.env['account.tax.unit'].create([  # noqa: OLS03001
            {
                'name': f'Unit {country_code}',
                'country_id': self.env.ref(f'base.{country_code.lower()}').id,
                'vat': vat,
                'company_ids': [Command.set((self.env.company + other_company).ids)],
                'main_company_id': self.env.company.id,
            }
            for country_code, vat in (('DE', 'DE123456788'), ('ES', 'ESA12345674'))
        ])

        invoice = self._create_french_invoice()
        invoice.action_post()
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice")

    def test_export_invoice_partner_fr_without_pdp(self):
        """
        A French Peppol proxy user must have the BR-FR-05 mandatory notes
        (`PMT`, `PMD`, `AAB`) included in the `ubl_21_fr` exported XML.
        The export is tested directly rather than via send, as the patched
        send does not allow verifying the XML content in all versions.
        """
        self.env.company._reset_peppol_configuration()
        # To be able to generate the same XML as in `test_export_invoice_partner_fr`
        self.env.company.write({
            'routing_identifier': '0225:968515759_96851575905899',
        })
        # Simulate a company that isn't connected to the PDP proxy at all
        self.proxy_user.unlink()

        invoice = self._create_french_invoice()
        invoice.action_post()

        wizard = self.create_send_and_print(invoice, sending_methods=['manual'], extra_edis=['ubl_21_fr'])
        wizard.action_send_and_print()
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice")

    def test_export_rounding(self):
        """Test that the unit prices have at most 6 decimals. """
        invoice = self._create_french_invoice(invoice_line_ids=[Command.create({
            'product_id': self.product_a.id,
            'quantity': 6.0,
            'price_unit': 60.0,
            'discount': 33.33,
        })])
        invoice.action_post()
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_rounding")

    def test_export_credit_note_partner_fr(self):
        invoice = self._create_french_invoice()

        invoice.action_post()
        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((invoice.id,))],
                'date': self.fakenow.date(),
                'journal_id': invoice.journal_id.id,
            }
        ).reverse_moves()
        credit_note = invoice.reversal_move_ids
        credit_note.action_post()
        self._send_patched(credit_note)
        self._assert_invoice_ubl_file(credit_note, "ubl_21_fr_out_credit_note")

    def test_export_invoice_partner_fr_b2g(self):
        if self.env['ir.module.module']._get('l10n_fr_facturx_chorus_pro').state != 'installed':
            self.skipTest("'l10n_fr_facturx_chorus_pro' is not installed")

        self.partner_a.peppol_supported_documents = [CPRO_INVOICE_IDENTIFIER]
        self.assertTrue(self.env['account.edi.xml.ubl_21_fr']._pdp_is_b2g(self.partner_a))

        invoice = self._create_french_invoice(
            buyer_reference="Chorus Pro buyer reference",
            purchase_order_reference="Chorus Pro purchase order reference",
        )
        invoice.action_post()
        self._send_patched(invoice)
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_invoice_b2g")

    def test_export_downpayments_partner_fr(self):
        self.ensure_installed('sale')
        self.env.user.group_ids += self.env.ref('sales_team.group_sale_salesman')
        self.product_b.taxes_id = self.percent_tax(20.0).ids
        order = self._create_sale_order()
        order.order_line[1].product_uom_qty = 2
        payment_ctx = {
            "active_model": "sale.order",
            "active_ids": [order.id],
            "active_id": order.id,
        }
        wizard = (
            self.env["sale.advance.payment.inv"]
                .with_context(**payment_ctx)
                .create({
                    'advance_payment_method': 'downpayment',
                    'percentage': 0.2,
                })
        )
        wizard.sudo().create_invoices()
        downpayment_invoice = order.invoice_ids
        downpayment_invoice.action_post()
        self._send_patched(downpayment_invoice)
        self._assert_invoice_ubl_file(downpayment_invoice, "ubl_21_fr_out_downpayment_invoice")

        self.env['account.move.reversal'].with_company(self.company).create(
            {
                'move_ids': [Command.set((downpayment_invoice.id,))],
                'date': self.fakenow.date(),
                'journal_id': downpayment_invoice.journal_id.id,
            }
        ).reverse_moves()
        downpayment_credit_note = downpayment_invoice.reversal_move_ids
        downpayment_credit_note.invoice_line_ids[0].price_unit = 100.0
        downpayment_credit_note.invoice_line_ids[1].price_unit = 40.0
        downpayment_credit_note.action_post()
        self._send_patched(downpayment_credit_note)
        self._assert_invoice_ubl_file(downpayment_credit_note, "ubl_21_fr_out_downpayment_credit_note")

        wizard = (
            self.env["sale.advance.payment.inv"]
                .with_context(**payment_ctx)
                .create({
                    'advance_payment_method': 'delivered',
                })
        )
        wizard.sudo().create_invoices()
        final_invoice = order.invoice_ids.filtered(
            lambda m: m.id not in downpayment_invoice.ids + downpayment_credit_note.ids
        )
        final_invoice.action_post()
        self._send_patched(final_invoice)
        self._assert_invoice_ubl_file(final_invoice, "ubl_21_fr_out_final_invoice")

    def test_export_invoice_with_no_vat(self):
        self.company_data['company'].write({'vat': False, 'additional_identifiers': {'FR_SIRET': '96851575905899'}})
        invoice = self._create_french_invoice()
        invoice.action_post()

        wizard = self.create_send_and_print(invoice, sending_methods=['manual'], extra_edis=['ubl_21_fr'])
        wizard.action_send_and_print()
        self._assert_invoice_ubl_file(invoice, "ubl_21_fr_out_no_vat_invoice")

    def test_import_downpayments_partner_fr(self):
        downpayment_invoice = self._import_invoice_as_attachment_on('ubl_21_fr_in_downpayment_invoice')
        self.assertEqual(downpayment_invoice.move_type, 'in_invoice')
        self.assertEqual(downpayment_invoice.amount_untaxed, 280.0)
        self.assertEqual(downpayment_invoice.amount_total, 336.0)
        self.assertRecordValues(downpayment_invoice.invoice_line_ids, [
            {'price_subtotal': 200.0, 'price_total': 240.0},
            {'price_subtotal': 80.0, 'price_total': 96.0},
        ])
        downpayment_refund = self._import_invoice_as_attachment_on('ubl_21_fr_in_downpayment_credit_note')
        self.assertEqual(downpayment_refund.move_type, 'in_refund')
        self.assertEqual(downpayment_refund.amount_untaxed, 140.0)
        self.assertEqual(downpayment_refund.amount_total, 168.0)
        self.assertRecordValues(downpayment_refund.invoice_line_ids, [
            {'price_subtotal': 100.0, 'price_total': 120.0},
            {'price_subtotal': 40.0, 'price_total': 48.0},
        ])
        # first type of final invoice: downpayments lines are copied in the final invoice.
        final_invoice_copied_lines = self._import_invoice_as_attachment_on('ubl_21_fr_in_final_invoice_copied_lines')
        self.assertEqual(final_invoice_copied_lines.move_type, 'in_invoice')
        self.assertEqual(final_invoice_copied_lines.amount_untaxed, 1260.00)
        self.assertEqual(final_invoice_copied_lines.amount_total, 1512.00)
        self.assertRecordValues(final_invoice_copied_lines.invoice_line_ids, [
            {'price_subtotal': 1000.0, 'price_total': 1200.0},
            {'price_subtotal': 400.0, 'price_total': 480.0},
            {'price_subtotal': -100.0, 'price_total': -120.0},
            {'price_subtotal': -40.0, 'price_total': -48.0},
        ])
        # second type of final invoice: downpayments lines are not present in the invoice.
        # downpayment amount is noted as a prepaid amount.
        # At import, we search for the downpayments and copy the lines from them.
        final_invoice_prepaid_amount = self._import_invoice_as_attachment_on('ubl_21_fr_in_final_invoice_prepaid_amount')
        self.assertEqual(final_invoice_prepaid_amount.move_type, 'in_invoice')
        self.assertEqual(final_invoice_prepaid_amount.amount_untaxed, 1260.00)
        self.assertEqual(final_invoice_prepaid_amount.amount_total, 1512.00)
        self.assertRecordValues(final_invoice_prepaid_amount.invoice_line_ids, [
            {'price_subtotal': 100.0, 'price_total': 120.0},
            {'price_subtotal': 40.0, 'price_total': 48.0},
            {'price_subtotal': -200.0, 'price_total': -240.0},
            {'price_subtotal': -80.0, 'price_total': -96.0},
            {'price_subtotal': 1000.0, 'price_total': 1200.0},
            {'price_subtotal': 400.0, 'price_total': 480.0},
        ])

    def test_import_partner_with_siret(self):
        """ Test that Odoo retrieves correctly the partner using the SIRET """
        # partner a is SUPER FRENCH PARTNER with VAT FR23334175221
        self.partner_a.supplier_rank = 10
        other_establishment = self.env['res.partner'].create({
            'name': 'SUPER FRENCH PARTNER PARIS',
            'country_id': self.env.ref('base.fr').id,
            'vat': 'FR23334175221',
            'additional_identifiers': {'FR_SIRET': '33417522100012'},
        })
        bill = self._import_invoice_as_attachment_on('ubl_21_fr_in_invoice_establishment')
        self.assertEqual(bill.partner_id, other_establishment)
        self.assertEqual(bill.partner_bank_id.partner_id, other_establishment)

    def _import_invoice_from_pdp(self, test_name, uuid, sender=None):
        """ Simulate the reception of a document through the PDP proxy. """
        self.env.company.peppol_purchase_journal_id = self.company_data['default_journal_purchase']
        _filename, file_content = self._import_file_content(test_name, 'xml')
        enc_key = file_open(f'{FILE_PATH}/enc_key', 'rb').read()
        fernet_key = self.private_key._decrypt(b64decode(enc_key))
        document = b64encode(Fernet(fernet_key).encrypt(file_content))

        def _request_handler(s: requests.Session, r: requests.PreparedRequest, /, **kwargs):
            message = {
                'uuid': uuid,
                'origin_message_uuid': uuid,
                'accounting_supplier_party': None,
                'filename': test_name,
                'state': 'done',
                'direction': 'incoming',
                'document_type': 'Invoice',
            }
            responses = {
                '/api/pdp/1/get_all_documents': {'messages': [{
                    **message,
                    'sender': sender,
                    'receiver': self.proxy_user.edi_identification,
                }]},
                '/api/pdp/1/get_document': {uuid: {**message, 'enc_key': enc_key, 'document': document}},
                '/api/pdp/1/ack': {},
            }
            if r.path_url not in responses:
                return self._request_handler(s, r, **kwargs)
            response = requests.Response()
            response.status_code = 200
            response.json = lambda: {'result': responses[r.path_url]}
            return response

        with mock.patch.object(requests.sessions.Session, 'send', _request_handler):
            self.proxy_user._peppol_get_new_documents()
        return self.env['account.move'].search([('peppol_message_uuid', '=', uuid)])

    def test_import_retrieve_partner(self):
        """ Without the sender identifier of the envelope, the endpoint of the document is not used to check the
        retrieved partner: the matching partner is kept and left untouched.
        """
        invoice = self._import_invoice_from_pdp('ubl_21_fr_in_partial_invoice_retrieve_partner', FAKE_UUID[0])
        self.assertEqual(invoice.peppol_message_uuid, FAKE_UUID[0])
        self.assertEqual(invoice.partner_id, self.partner_a)

        self.partner_a.routing_scheme = False
        self.partner_a.routing_endpoint = False
        invoice = self._import_invoice_from_pdp('ubl_21_fr_in_partial_invoice_retrieve_partner', FAKE_UUID[1])
        self.assertEqual(invoice.peppol_message_uuid, FAKE_UUID[1])
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertRecordValues(self.partner_a, [{'routing_scheme': False, 'routing_endpoint': False}])

        self.partner_a.routing_scheme = '0225'
        self.partner_a.routing_endpoint = '334175221_33417522105821'
        partner_count = self.env['res.partner'].search_count([])
        invoice = self._import_invoice_from_pdp('ubl_21_fr_in_partial_invoice_retrieve_partner', FAKE_UUID[2])
        self.assertEqual(invoice.peppol_message_uuid, FAKE_UUID[2])
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertEqual(self.env['res.partner'].search_count([]), partner_count)

    def test_import_retrieve_partner_from_sender_identifier(self):
        """ Some platforms only put a SIRET/SIREN as seller endpoint in the document: the '0225' identifier
        to send responses to is then only known from the sender identifier of the envelope, which takes
        precedence over the endpoint in the document.
        """
        sender = '0225:334175221_33417522105821'

        self.partner_a.routing_endpoint = '334175221_33417522105821'
        invoice = self._import_invoice_from_pdp(
            'ubl_21_fr_in_partial_invoice_retrieve_partner_siret', 'sender-uuid-match', sender=sender,
        )
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertTrue(invoice.pdp_can_send_response)

        self.partner_a.routing_scheme = False
        self.partner_a.routing_endpoint = False
        invoice = self._import_invoice_from_pdp(
            'ubl_21_fr_in_partial_invoice_retrieve_partner_siret', 'sender-uuid-fill', sender=sender,
        )
        self.assertEqual(invoice.partner_id, self.partner_a)
        self.assertRecordValues(self.partner_a, [{'routing_scheme': '0225', 'routing_endpoint': '334175221_33417522105821'}])
        self.assertTrue(invoice.pdp_can_send_response)

        self.partner_a.routing_endpoint = '340577964_34057796400018'
        invoice = self._import_invoice_from_pdp(
            'ubl_21_fr_in_partial_invoice_retrieve_partner_siret', 'sender-uuid-mismatch', sender=sender,
        )
        self.assertNotEqual(invoice.partner_id, self.partner_a)
        self.assertRecordValues(invoice.partner_id, [{
            'name': 'SUPER FRENCH PARTNER',
            'routing_scheme': '0225',
            'routing_endpoint': '334175221_33417522105821',
        }])
        self.assertTrue(invoice.pdp_can_send_response)

    def test_ubl_use_correct_vat(self):
        """Test that UBL use the foreign VAT when available, else the company VAT."""
        germany = self.env.ref("base.de")

        tax_group = self.env['account.tax.group'].create({
            'name': 'German Taxes',
            'company_id': self.company.id,
            'country_id': germany.id,
        })
        tax = self.env['account.tax'].create({
            'name': 'DE VAT 19%',
            'amount': 19,
            'amount_type': 'percent',
            'type_tax_use': 'sale',
            'country_id': germany.id,
            'tax_group_id': tax_group.id,
        })

        fiscal_position = self.env['account.fiscal.position'].create({
            'name': 'German FP',
            'vat_required': True,
            'foreign_vat': 'DE123456788',
            'country_id': germany.id,
        })

        invoice_with_fp = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'fiscal_position_id': fiscal_position.id,
            'invoice_date': fields.Date.from_string('2025-12-22'),
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
                'tax_ids': [Command.set(tax.ids)],
            })],
        })
        local_invoice = self.env['account.move'].create({
            'partner_id': self.partner_a.id,
            'move_type': 'out_invoice',
            'invoice_date': fields.Date.from_string('2025-12-22'),
            'invoice_line_ids': [Command.create({
                'product_id': self.product_a.id,
            })],
        })
        invoice_with_fp.action_post()
        local_invoice.action_post()

        # Check XML for foreign VAT
        xml_bytes = self.env["account.edi.xml.ubl_21_fr"]._export_invoice(invoice_with_fp)[0]
        xml_tree = etree.fromstring(xml_bytes)
        node = xml_tree.xpath(
            "//cac:AccountingSupplierParty//cac:PartyTaxScheme/cbc:CompanyID",
            namespaces=self.ubl_namespaces,
        )
        self.assertEqual(node[0].text, fiscal_position.foreign_vat, "Foreign Fiscal Position VAT")

        # Check XML for company VAT fallback
        xml_bytes = self.env["account.edi.xml.ubl_21_fr"]._export_invoice(local_invoice)[0]
        xml_tree = etree.fromstring(xml_bytes)
        node = xml_tree.xpath(
            "//cac:AccountingSupplierParty//cac:PartyTaxScheme/cbc:CompanyID",
            namespaces=self.ubl_namespaces,
        )
        self.assertEqual(node[0].text, self.company.vat, "Company VAT fallback")

# Tests below tests unusuals invoice line.
# Since ubl 2.1 doesn't include the peppol rule https://docs.peppol.eu/poacc/billing/3.0/rules/ubl-peppol/PEPPOL-EN16931-R120/
# People can ends up with weird invoices that were validated by the Approved Plateform
# At the end, the imported line subtotal should match LineExtensionAmount

    def test_import_partial_invoice_line_charges_price_details(self):
        # Some invoice provider (FedEx) uses allowances and charges to details the price of an items
        invoice = self._import_invoice_as_attachment_on('ubl_21_fr_in_partial_invoice_line_charges_price_details')
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'quantity': 1, 'price_subtotal': 100.0},
        ])

    def test_import_partial_invoice_line_wrong_unit_price(self):
        # Some invoice provider puts the subtotal of the line (without charges and allowances) on the PriceAmount in the price section.
        # Without taking into account the invoiced quantity or the implicite PriceAmount quantity.
        invoice = self._import_invoice_as_attachment_on('ubl_21_fr_in_partial_invoice_line_wrong_unit_price')
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'quantity': 10, 'price_subtotal': 100.0},
        ])

    def test_import_en16931_customization_id(self):
        # Some Approved Platforms only set the EN16931 CustomizationID, but the documents still follow the French rules
        attachment = self._import_invoice_as_attachment('ubl_21_fr_in_partial_invoice_en16931_customization_id')
        file_data = self.env['account.move']._to_files_data(attachment)[0]
        self.assertEqual(self.env['account.move']._get_import_file_type(file_data), 'account.edi.xml.ubl_21_fr')
        invoice = self._import_invoice_as_attachment_on(attachment=attachment)
        self.assertRecordValues(invoice.invoice_line_ids, [
            {'quantity': 10, 'price_unit': 10.0, 'discount': 0.0, 'price_subtotal': 100.0},
        ])

        # Without PDP, the generic format is used
        with mock.patch.object(self.env.registry['res.company'], '_get_peppol_proxy_type', return_value='peppol'):
            self.assertEqual(self.env['account.move']._get_import_file_type(file_data), 'account.edi.xml.ubl_21')

    def test_ubl_uses_company_late_payment_penalties_rate(self):
        self.company.write({
            'l10n_fr_pdp_manual_late_payment_penalties_rate': 12.4,
            'l10n_fr_pdp_late_payment_penalties_automatic': False,
        })
        invoice = self._create_french_invoice()
        invoice.action_post()

        wizard = self.create_send_and_print(invoice, sending_methods=['manual'], extra_edis=['ubl_21_fr'])
        wizard.action_send_and_print()

        self.assertTrue(invoice.ubl_cii_xml_file)
        self.assertIn(
            b"#PMD#Late payment penalties at an annual rate of 12.40%",
            invoice.ubl_cii_xml_file.content,
        )
        self.assertIn(b"#PMT#In the event of late payment", invoice.ubl_cii_xml_file.content)
        self.assertIn(b"#AAB#", invoice.ubl_cii_xml_file.content)
