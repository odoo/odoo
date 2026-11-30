from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install_l10n', 'post_install', '-at_install')
class TestL10nPlIdentifiers(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'PL Partner',
            'is_company': True,
            'country_id': cls.env.ref('base.pl').id,
        })

    def test_regon_invalid_checksum_blocked(self):
        """A REGON with a wrong check digit cannot be saved."""
        with self.assertRaises(ValidationError):
            self.partner.additional_identifiers = {'PL_REGON': '634608855'}
        self.assertFalse(self.partner._get_additional_identifier('PL_REGON'))

    def test_regon_valid(self):
        """Valid 9- and 14-digit REGONs are stored without spaces or dashes."""
        for value, expected in (
            ('634608854', '634608854'),
            ('634-608-854', '634608854'),
            ('12345678512347', '12345678512347'),
        ):
            self.partner.additional_identifiers = {'PL_REGON': value}
            self.assertEqual(self.partner._get_additional_identifier('PL_REGON'), expected)

    def test_regon_invalid_format_blocked(self):
        for value in ('12345', '1234567890', 'ABCDEFGHI'):
            with self.assertRaises(ValidationError):
                self.partner.additional_identifiers = {'PL_REGON': value}

    def test_krs_padded(self):
        """A KRS is stored padded to 10 digits; non-digit or too long values are rejected."""
        self.partner.additional_identifiers = {'PL_KRS': '216571'}
        self.assertEqual(self.partner._get_additional_identifier('PL_KRS'), '0000216571')
        for value in ('12345678901', 'KRS123'):
            with self.assertRaises(ValidationError):
                self.partner.additional_identifiers = {'PL_KRS': value}

    def test_bdo_padded(self):
        """A BDO is stored padded to 9 digits; more than 9 digits is rejected."""
        self.partner.additional_identifiers = {'PL_BDO': '520 356'}
        self.assertEqual(self.partner._get_additional_identifier('PL_BDO'), '000520356')
        with self.assertRaises(ValidationError):
            self.partner.additional_identifiers = {'PL_BDO': '1234567890'}
