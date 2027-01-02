from unittest.mock import patch

from odoo.exceptions import ValidationError
from odoo.tests import Form, tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install')
class TestPartnerRoutingFields(AccountTestInvoicingCommon):

    def test_routing_scheme_endpoint(self):
        def reset_routing_identifier(partner):
            partner.write({
                'routing_scheme': False,
                'routing_endpoint': False
            })

        partner = self.env['res.partner'].create({
            'name': "A new partner",
            'country_id': self.env.ref('base.nl').id,
            'additional_identifiers': {'DK_CVR': '12345674'},
            'vat': 'NL123456782B90'
        })

        # Base case -> (0184, additional_identifiers)
        self.assertEqual(
            (partner.routing_scheme, partner.routing_endpoint),
            ('0184', partner._get_additional_identifier('DK_CVR')),
        )
        reset_routing_identifier(partner)

        # No EN -> (9944, vat)
        partner.additional_identifiers = False
        self.assertEqual(
            (partner.routing_scheme, partner.routing_endpoint),
            ('9944', partner.vat),
        )
        reset_routing_identifier(partner)

        # No EN nor vat -> (0184, False)
        partner.vat = False
        self.assertEqual(
            (partner.routing_scheme, partner.routing_endpoint),
            (False, False),
        )

        # Create a partner, fill the peppol fields, then set the country
        partner_1 = self.env['res.partner'].create({
            'name': "A new partner",
            'routing_scheme': '0184',
            'routing_endpoint': '12345674'
        })
        partner_1.country_id = self.env.ref('base.ba').id
        self.assertEqual(
            (partner_1.routing_scheme, partner_1.routing_endpoint),
            ('0184', '12345674'),
        )

        # Create a partner, set the country, then fill the peppol fields
        partner_2 = self.env['res.partner'].create({
            'name': "A new partner",
            'country_id': self.env.ref('base.ba').id,
        })
        partner_2.write({
            'routing_scheme': '0184',
            'routing_endpoint': '12345674',
        })
        self.assertEqual(
            (partner_2.routing_scheme, partner_2.routing_endpoint),
            ('0184', '12345674'),
        )

        # Change the country, the value is not changed since there is no better value so far
        partner_2.country_id = self.env.ref('base.be')
        self.assertEqual(
            (partner_2.routing_scheme, partner_2.routing_endpoint),
            ('0184', '12345674'),
        )
        # Change the country and add a new additional identifier, endpoint is recomputed
        partner_2.additional_identifiers = {'BE_EN': '0477.472.701'}
        self.assertEqual(
            (partner_2.routing_scheme, partner_2.routing_endpoint),
            ('0208', '0477472701'),
        )

    def test_partner_ubl_cii_formats(self):
        def _get_ubl_cii_formats_info(self):
            return {
                'ubl_no_country': {
                    'on_peppol': True,
                    'countries': False,
                },
                'peppol': {
                    'on_peppol': True,
                    'countries': ['NZ', 'AU'],
                },
                'cii': {
                    'sequence': 90,
                    'on_peppol': False,
                    'countries': ['AU'],
                },
            }

        Partner = self.env['res.partner']
        partner_nz = self.env['res.partner'].create({
            'name': "NZ partner",
            'country_id': self.env.ref('base.nz').id,
        })
        partner_be = self.env['res.partner'].create({
            'name': "BE partner",
            'country_id': self.env.ref('base.be').id,
        })
        partner_au = self.env['res.partner'].create({
            'name': "AU partner",
            'country_id': self.env.ref('base.au').id,
        })
        with patch.object(self.env.registry['res.partner'], '_get_ubl_cii_formats_info', _get_ubl_cii_formats_info):
            self.assertEqual(Partner._get_ubl_cii_formats(), ['ubl_no_country', 'peppol', 'cii'])
            self.assertEqual(Partner._get_ubl_cii_formats_by_country()['NZ'], ['peppol'])
            self.assertEqual(Partner._get_ubl_cii_formats_by_country()['AU'], ['peppol', 'cii'])
            self.assertEqual(Partner._get_peppol_formats(), ['ubl_no_country', 'peppol'])
            self.assertEqual(partner_au._get_suggested_ubl_cii_edi_format(), 'cii')  # AU matches 2 formats but 'cii' has a lower sequence
            self.assertEqual(partner_nz._get_suggested_ubl_cii_edi_format(), 'peppol')
            self.assertFalse(partner_be._get_suggested_ubl_cii_edi_format())

    def test_routing_endpoint_sanitized_be_additional_identifiers(self):
        partner = self.env['res.partner'].create({
            'name': "BE partner dots",
            'country_id': self.env.ref('base.be').id,
            'additional_identifiers': {'BE_EN': '0477.472.701'},
            'vat': False
        })
        self.assertEqual(partner.routing_scheme, '0208')
        self.assertEqual(partner.routing_endpoint, '0477472701')

    def test_routing_endpoint_be_vat_form(self):
        """ Test that the scheme and endpoint are computed when adding a new partner with a BE VAT number in the form view. """
        with Form(self.env['res.partner']) as partner_form:
            partner_form.name = "BE partner"
            partner_form.country_id = self.env.ref('base.be')
            partner_form.vat = 'BE0477472701'
            # Onchange test
            self.assertEqual(partner_form.routing_scheme, '0208')
            self.assertEqual(partner_form.routing_endpoint, '0477472701')

    def test_routing_endpoint_not_deduced_from_invalid_vat(self):
        """ The routing must not be deduced from a mistyped VAT: otherwise, it is kept when the VAT is replaced
        by "/", and blocks the save on an identifier the user never typed.
        """
        self.ensure_installed('base_vat')
        partner_form = Form(self.env['res.partner'])
        partner_form.name = "BE partner"
        partner_form.country_id = self.env.ref('base.be')
        partner_form.vat = 'BE'
        self.assertFalse(partner_form.routing_scheme)
        self.assertFalse(partner_form.routing_endpoint)
        partner_form.vat = '/'
        partner = partner_form.save()
        self.assertRecordValues(partner, [{'vat': '/', 'routing_scheme': False, 'routing_endpoint': False}])

    def test_routing_endpoint_skips_invalid_identifier(self):
        """ An invalid identifier is skipped for the next valid one: the company number deduced from a mistyped
        VAT comes first, but the DUNS must be used.
        """
        self.ensure_installed('base_vat')
        partner = self.env['res.partner'].create({
            'name': "BE partner",
            'country_id': self.env.ref('base.be').id,
            'additional_identifiers': {'DUNS': '150483782'},
        })
        partner_form = Form(partner)
        partner_form.vat = 'BE0477472702'
        self.assertEqual(partner_form.routing_scheme, '0060')
        self.assertEqual(partner_form.routing_endpoint, '150483782')

    def test_validate_fr_vat_routing_identifier(self):
        """ A France VAT (EAS 9957) used as routing scheme/endpoint is validated as a VAT:
        a valid number is accepted and normalized, an invalid one raises a clear error.
        """
        self.ensure_installed('base_vat')
        partner = self.env['res.partner'].create({'name': "FR VAT Routing"})

        # A valid France VAT is accepted as the routing endpoint.
        partner.routing_identifier = '9957:FR23334175221'
        self.assertRecordValues(partner, [{
            'routing_scheme': '9957',
            'routing_endpoint': 'FR23334175221',
        }])

        # An invalid France VAT is rejected with a VAT validation error.
        with self.assertRaisesRegex(ValidationError, "for partner does not seem to be valid"):
            partner.routing_identifier = '9957:FR00000000000'

    def test_routing_endpoint_be_enterprise_number(self):
        # [IBR-113] (PINT 1.1.4) / [PEPPOL-COMMON-R043]: a Belgian enterprise number starts with 0 or 1.
        partner = self.env['res.partner'].create({
            'name': "BE partner",
            'country_id': self.env.ref('base.be').id,
            'routing_identifier': '0208:0477472701',
        })
        partner.routing_identifier = '0208:1477472722'
        self.assertEqual(partner.routing_endpoint, '1477472722')
        # 2477472743 has a valid checksum, only its first digit is wrong.
        for wrong_endpoint in ('2477472743', '047747270', '04774727011'):
            with self.subTest(endpoint=wrong_endpoint), self.assertRaises(ValidationError):
                partner.routing_identifier = f'0208:{wrong_endpoint}'
