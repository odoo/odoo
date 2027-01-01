from base64 import b64encode

from odoo import Command
from odoo.exceptions import ValidationError
from odoo.tests.form import Form
from odoo.tests.common import tagged, TransactionCase, freeze_time
from odoo.tools import mute_logger
from odoo.tools.misc import file_open

from odoo.addons.account_edi_ubl_cii.models.account_edi_common import DEPRECATED_PEPPOL_EAS, GENERIC_PEPPOL_EAS
from odoo.addons.account_peppol.tests.common import PeppolConnectorCommon


@freeze_time('2023-01-01')
@tagged('-at_install', 'post_install')
class TestPeppolParticipant(PeppolConnectorCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env['ir.config_parameter'].sudo().set_param('account_peppol.edi.mode', 'test')
        cls.private_key = cls.env['certificate.key'].create({
            'name': 'Test key PEPPOL',
            'content': b64encode(file_open('account_peppol/tests/assets/private_key.pem', 'rb').read()),
        })

        cls.env.company.write({
            'country_id': cls.env.ref('base.be').id,
            'peppol_eas': '0208',
            'peppol_endpoint': '0239843188',
            'account_peppol_phone_number': '+32483123456',
            'account_peppol_contact_email': 'yourcompany@test.example.com',
        })

    def test_ignore_archived_edi_users(self):
        wizard = self.env['peppol.registration'].create({})
        with self._mock_requests([
            self._mock_create_user(),
            self._mock_lookup_participant(),
            self._mock_register_sender(),
        ]):
            wizard.button_peppol_sender_registration()

        self.env['account_edi_proxy_client.user'].create([{
            'active': False,
            'id_client': f'client-demo',
            'company_id': self.env.company.id,
            'edi_identification': f'client-demo',
            'private_key_id': self.env['certificate.key'].sudo()._generate_rsa_private_key(self.env.company).id,
            'refresh_token': False,
            'proxy_type': 'peppol',
            'edi_mode': 'demo',
        }])
        with self._mock_requests([
            self._mock_lookup_participant(),
        ]):
            self.env.company.with_context(active_test=False).partner_id.button_account_peppol_check_partner_endpoint()

    def test_create_participant_missing_data(self):
        # creating a participant without eas/endpoint/document should not be possible
        wizard = self.env['peppol.registration'].create({
            'peppol_eas': False,
            'peppol_endpoint': False,
        })
        with self.assertRaises(ValidationError), self.cr.savepoint():
            wizard.button_register_with_kyc()

    def test_register_participant_for_the_first_time_as_sender_then_receiver_then_unregister(self):
        # not_register -> sender
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_lookup_participant(already_exist=True),
            self._mock_connect(peppol_state='sender'),
        ]):
            wizard = self.env['peppol.registration'].create({})
            self.assertRecordValues(wizard, [{'smp_registration': False}])
            wizard.button_register_with_kyc()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'sender'}])

        # sender -> smp_registration.
        settings = self.env['res.config.settings'].create({})
        with self._mock_requests([
            self._mock_lookup_participant(),
            self._mock_register_sender_as_receiver(),
        ]):
            settings.button_peppol_smp_registration()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'smp_registration'}])

        # smp_registration -> receiver.
        with self._mock_requests([self._mock_participant_status('receiver')]):
            self.env.company.account_edi_proxy_client_ids._peppol_get_participant_status()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'receiver'}])

        # receiver -> not_registered.
        with self._mock_requests([
            self._mock_participant_status('receiver'),
            self._mock_get_all_documents(),
            self._mock_cancel_peppol_registration(),
        ]):
            wizard = self.env['peppol.registration'].create({})
            wizard.button_deregister_peppol_participant()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'not_registered'}])

    def test_register_participant_already_exists_on_peppol_as_receiver(self):
        # not_register -> smp_registration
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_lookup_participant(),
            self._mock_connect(),
        ]):
            wizard = self.env['peppol.registration'].create({})
            self.assertRecordValues(wizard, [{'smp_registration': True}])
            wizard.button_register_with_kyc()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'smp_registration'}])

        # smp_registration -> receiver
        with self._mock_requests([self._mock_participant_status('receiver')]):
            self.env.company.account_edi_proxy_client_ids._peppol_get_participant_status()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'receiver'}])

    def test_register_participant_rejected(self):
        # not_register -> smp_registration
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_lookup_participant(),
            self._mock_connect(),
        ]):
            wizard = self.env['peppol.registration'].create({})
            self.assertRecordValues(wizard, [{'smp_registration': True}])
            wizard.button_register_with_kyc()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'smp_registration'}])

        # smp_registration -> rejected
        with self._mock_requests([self._mock_participant_status('rejected')]):
            self.env.company.account_edi_proxy_client_ids._peppol_get_participant_status()
        self.assertRecordValues(self.env.company, [{'account_peppol_proxy_state': 'rejected'}])

    def test_save_migration_key(self):
        """ Ensure the migration_key is remove from the company after we've used it. """
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_connect(),
        ]):
            wizard = self.env['peppol.registration'].create({
                'account_peppol_migration_key': 'helloo',
            })
            wizard.button_register_with_kyc()
            self.assertRecordValues(self.env.company, [{
                'account_peppol_proxy_state': 'smp_registration',
                'account_peppol_migration_key': False,
            }])

    def test_peppol_registration_register_as_self(self):
        self.env.company.write({
            'child_ids': [Command.create({
                'name': 'Branch A',
                'country_id': self.env.ref('base.be').id,
            })],
        })
        branch = self.env.company.child_ids

        settings = self.env['res.config.settings'].with_context(allowed_company_ids=branch.ids).create({})
        self.assertRecordValues(settings, [{
            'account_peppol_proxy_state': 'not_registered',
            'peppol_use_parent_company': False,
        }])

        wizard = self.env['peppol.registration'].with_context(allowed_company_ids=branch.ids).create({})
        self.assertRecordValues(wizard, [{
            'company_id': branch.id,
            'parent_company_id': self.env.company.id,
            'selected_company_id': branch.id,
            'use_parent_connection_selection': 'use_self',
        }])

        # You must not use the same EAS/ENDPOINT than the parent company!
        wizard.write({
            'contact_email': "turlututu@tsointsoin.com",
            'phone_number': "+3236656565",
            'peppol_eas': '0208',
            'peppol_endpoint': '0477472701',
        })
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_lookup_participant(already_exist=True),
            self._mock_connect(peppol_state='sender'),
        ]):
            self.assertRecordValues(wizard, [{'smp_registration': False}])
            wizard.button_register_with_kyc()

        self.assertRecordValues(branch, [{
            'peppol_parent_company_id': False,
            'peppol_eas': '0208',
            'peppol_endpoint': '0477472701',
            'account_peppol_contact_email': "turlututu@tsointsoin.com",
            'account_peppol_phone_number': "+3236656565",
        }])

        settings = self.env['res.config.settings'].with_context(allowed_company_ids=branch.ids).create({})
        self.assertRecordValues(settings, [{
            'account_peppol_proxy_state': 'sender',
            'peppol_use_parent_company': False,
        }])

        # Disconnect from the network.
        with self._mock_requests([
            self._mock_participant_status('sender'),
            self._mock_cancel_peppol_registration(),
        ]):
            settings.button_deregister_peppol_participant()
        self.assertRecordValues(settings, [{
            'account_peppol_proxy_state': 'not_registered',
            'peppol_use_parent_company': False,
        }])

        # Back to the initial state.
        wizard = self.env['peppol.registration'].with_context(allowed_company_ids=(branch + self.env.company).ids).create({})
        self.assertRecordValues(wizard, [{
            'company_id': branch.id,
            'parent_company_id': self.env.company.id,
            'selected_company_id': branch.id,
            'use_parent_connection_selection': 'use_self',
        }])

    def test_peppol_registration_register_as_parent(self):
        self.env.company.write({'child_ids': [Command.create({'name': 'Branch A'})]})
        branch = self.env.company.child_ids

        settings = self.env['res.config.settings'].with_context(allowed_company_ids=branch.ids).create({})
        self.assertRecordValues(settings, [{
            'account_peppol_proxy_state': 'not_registered',
            'peppol_use_parent_company': False,
        }])

        # Check the initial state of the wizard for the branch.
        wizard = self.env['peppol.registration'].with_context(allowed_company_ids=(branch + self.env.company).ids).create({})
        self.assertRecordValues(wizard, [{
            'company_id': branch.id,
            'parent_company_id': self.env.company.id,
            'selected_company_id': branch.id,
            'use_parent_connection_selection': 'use_self',
            'peppol_eas': False,
            'peppol_endpoint': False,
            'phone_number': False,
            'contact_email': False,
        }])
        with self.assertRaisesRegex(ValidationError, "A country is required on the company to register on Peppol."):
            wizard.button_register_with_kyc()

        # Register the parent company.
        wizard = self.env['peppol.registration'].with_context(allowed_company_ids=self.env.company.ids).create({})
        self.assertRecordValues(wizard, [{
            'company_id': self.env.company.id,
            'parent_company_id': self.env.company.id,
            'selected_company_id': self.env.company.id,
            'use_parent_connection_selection': 'use_self',
        }])
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_connect(peppol_state='sender'),
        ]):
            wizard.button_register_with_kyc()

        settings = self.env['res.config.settings'].with_context(allowed_company_ids=self.env.company.ids).create({})
        self.assertRecordValues(settings, [{
            'account_peppol_proxy_state': 'sender',
            'peppol_use_parent_company': False,
        }])

        # Back to the branch.
        wizard = self.env['peppol.registration'].with_context(allowed_company_ids=branch.ids).create({})
        self.assertRecordValues(wizard, [{
            'company_id': branch.id,
            'parent_company_id': self.env.company.id,
            'selected_company_id': branch.id,
            'use_parent_connection_selection': 'use_self',
        }])
        wizard.write({
            'contact_email': "turlututu@tsointsoin",
            'phone_number': "+3236656565",
            'peppol_eas': '0208',
            'peppol_endpoint': '0239843188',
        })
        self.assertRecordValues(wizard, [{
            'company_id': branch.id,
            'parent_company_id': self.env.company.id,
            'selected_company_id': self.env.company.id,
            'use_parent_connection_selection': 'use_parent',
        }])
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_lookup_participant(already_exist=True),
            self._mock_connect(peppol_state='sender', id_client='test_id_client_branch'),
        ]):
            self.assertRecordValues(wizard, [{'smp_registration': False}])
            wizard.button_register_with_kyc()
        self.assertRecordValues(branch, [{
            'peppol_parent_company_id': self.env.company.id,
            'peppol_eas': '0208',
            'peppol_endpoint': '0239843188',
        }])

        settings = self.env['res.config.settings'].with_context(allowed_company_ids=branch.ids).create({})
        self.assertRecordValues(settings, [{
            'account_peppol_proxy_state': 'sender',
            'peppol_use_parent_company': True,
        }])

        # Disconnect from the network.
        with self._mock_requests([
            self._mock_cancel_peppol_registration(),
            self._mock_participant_status('sender'),
        ]):
            settings.button_deregister_peppol_participant()
        self.assertRecordValues(settings, [{
            'account_peppol_proxy_state': 'not_registered',
            'peppol_use_parent_company': False,
        }])

        # Back to the initial state.
        wizard = self.env['peppol.registration'].with_context(allowed_company_ids=branch.ids).create({})
        self.assertRecordValues(wizard, [{
            'company_id': branch.id,
            'parent_company_id': self.env.company.id,
            'selected_company_id': branch.id,
            'use_parent_connection_selection': 'use_self',
            'peppol_eas': False,
            'peppol_endpoint': False,
            'phone_number': False,
            'contact_email': False,
        }])

    def test_deregister_with_client_gone_error(self):
        """Test deregistration succeeds even when proxy returns client_gone error"""
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_lookup_participant(),
            self._mock_connect(),
        ]):
            wizard = self.env['peppol.registration'].create({})
            self.assertRecordValues(wizard, [{'smp_registration': True}])
            wizard.button_register_with_kyc()
        with self._mock_requests([self._mock_participant_status('sender')]):
            self.env.company.account_edi_proxy_client_ids._peppol_get_participant_status()
        self.assertEqual(self.env.company.account_peppol_proxy_state, 'sender')

        settings = self.env['res.config.settings'].create({})
        with self._mock_requests([
            self._mock_participant_status('sender', exists=False)
        ]):
            settings.button_deregister_peppol_participant()

        # Should successfully deregister despite Exception
        self.assertEqual(self.env.company.account_peppol_proxy_state, 'not_registered')

    def test_peppol_commercial_entity(self):
        receivable = self.env["account.account"].create({
            "account_type": "income",
            "name": "test_receiv",
            "code": "TESTR"
        })
        payable = self.env["account.account"].create({
            "account_type": "expense",
            "name": "test_pay",
            "code": "TESTP"
        })
        company_peppol = self.env["res.company"].create({
            "name": "test_be",
            "country_id": self.env.ref("base.be").id,
        })
        partner_view = self.env.ref("base.view_partner_form")
        self.env["ir.ui.view"].create({
            "name": "test_inherit",
            "inherit_id": partner_view.id,
            "model": "res.partner",
            "type": "form",
            "arch": """<xpath expr="//field" position="after">
                    <field name="commercial_partner_id" />
                </xpath>"""
        })
        env_partner = (self.env["res.partner"]
            .with_company(company_peppol)
            .with_context(
                default_property_account_receivable_id=receivable.id,
                default_property_account_payable_id=payable.id
            ))
        with Form(env_partner, view=partner_view) as partner_form:
            self.assertEqual(partner_form.peppol_verification_state, "not_verified")
            partner_form.name = "test"
            partner_form.vat = "BE0477472701"
            partner_form.peppol_eas = "odemo"
            self.assertFalse(partner_form.commercial_partner_id)
            p_rec = partner_form.save()
            self.assertEqual(partner_form.peppol_verification_state, "not_valid")
            self.assertEqual(p_rec.commercial_partner_id, p_rec)
            self.assertEqual(p_rec.commercial_partner_id.name, "test")

    def test_do_not_reset_peppol_endpoint(self):
        be_country = self.env.ref('base.be')
        self.env.company.write({
            'country_id': be_country.id,
            'vat': 'BE0477472701',
        })
        with self._mock_requests([
            self._mock_can_connect(),
            self._mock_lookup_participant(),
            self._mock_connect(),
        ]):
            wizard = self.env['peppol.registration'].create({
                'peppol_eas': '0208',
                'peppol_endpoint': '0239843188',
                'phone_number': '+32483123456',
                'contact_email': 'yourcompany@test.example.com',
            })
            wizard.button_register_with_kyc()
        with self._mock_requests([self._mock_participant_status('sender')]):
            self.env.company.account_edi_proxy_client_ids._peppol_get_participant_status()
        self.env.company.vat = 'BE0475646428'
        self.assertRecordValues(self.env.company.partner_id, [{
            'peppol_eas': '0208',
            'peppol_endpoint': '0239843188',
        }])

        with Form(self.env.company.partner_id) as partner:
            # Test with NewID record
            partner.vat = 'BE0477472701'
        self.assertRecordValues(self.env.company.partner_id, [{
            'peppol_eas': '0208',
            'peppol_endpoint': '0239843188',
        }])

        company_partner = self.env.company.partner_id

        other_company = self.env['res.company'].create({'name': 'new company 3', 'country_id': be_country.id})
        self.env = self.env(context=dict(allowed_company_ids=other_company.ids))
        # Do not raise even if no access to a registered company

        company_partner.vat = 'BE0477472701'
        self.assertRecordValues(company_partner, [{
            'peppol_eas': '0208',
            'peppol_endpoint': '0239843188',
        }])

        self.env.company.vat = 'BE0475646428'
        self.assertRecordValues(self.env.company.partner_id, [{
            'peppol_eas': '0208',
            'peppol_endpoint': '0475646428',
        }])

    def test_registration_wizard_peppol_eas(self):
        """ The registration wizard only offers the EAS registrable in the company's country:
        - countries with exclusive schemes (e.g. Belgium with 0208) only offer those,
        - other countries offer their national schemes and the generic ones (DUNS, GLN, LEI, GS1).
        """
        def selectable_eas(company=None):
            peppol_registration = self.env['peppol.registration'].with_company(company or self.env.company)
            return {eas for eas, _label in peppol_registration._get_peppol_eas_selection()}

        # Belgium has exclusive Peppol schemes (0208), so the wizard should only allow that scheme.
        self.assertEqual(selectable_eas(), {'0208'})

        # A non-registrable scheme already set on the company is cleared in the wizard
        self.env.company.partner_id.write({'peppol_eas': '9925', 'peppol_endpoint': 'BE0239843188'})
        self.assertFalse(self.env['peppol.registration'].create({}).peppol_eas)

        # A branch without an address falls back to its parent company's country
        self.env.company.write({'child_ids': [Command.create({'name': 'Branch without country'})]})
        self.assertEqual(selectable_eas(self.env.company.child_ids), {'0208'})

        # Other countries offer their national schemes and the generic ones
        self.env.company.country_id = self.env.ref('base.de')
        self.assertEqual(selectable_eas(), {'9930', '0246', '0204'} | GENERIC_PEPPOL_EAS)

        # France does not offer 0225: it is only used through the PDP registration
        self.env.company.country_id = self.env.ref('base.fr')
        self.assertEqual(selectable_eas(), {'0002', '0009', '9957'} | GENERIC_PEPPOL_EAS)

    def test_partner_available_peppol_eas(self):
        """ Contacts are offered the schemes of their address and VAT countries, the generic ones
        and the scheme they already use. """
        with self._mock_requests([self._mock_lookup_participant()]):
            partner_form = Form(self.env['res.partner'])
            partner_form.name = "Contact"

            # Without country nor VAT, nothing restricts the schemes
            all_eas = set(self.env['res.partner']._fields['peppol_eas'].get_values(self.env)) - DEPRECATED_PEPPOL_EAS - {'odemo'}
            self.assertEqual(set(partner_form.available_peppol_eas), all_eas)

            # Address country: its national schemes and the generic ones
            partner_form.country_id = self.env.ref('base.be')
            self.assertEqual(set(partner_form.available_peppol_eas), {'0208', '9925'} | GENERIC_PEPPOL_EAS)

            # A VAT number of another country adds that country's schemes
            partner_form.vat = 'FR23334175221'
            self.assertEqual(
                set(partner_form.available_peppol_eas),
                {'0208', '9925', '0002', '0009', '0225', '9957'} | GENERIC_PEPPOL_EAS,
            )

            # Greece VAT numbers start with EL, which is not a country code: the address country still gives 9933
            partner_form.vat = False
            partner_form.country_id = self.env.ref('base.gr')
            partner_form.vat = 'EL094259216'
            self.assertEqual(set(partner_form.available_peppol_eas), {'9933'} | GENERIC_PEPPOL_EAS)

            # The scheme already used stays available, even when deprecated
            partner_form.peppol_eas = '9955'
            self.assertEqual(set(partner_form.available_peppol_eas), {'9933', '9955'} | GENERIC_PEPPOL_EAS)
