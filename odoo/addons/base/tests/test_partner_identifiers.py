from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tools.partner_identifiers import TIN_METADATA, get_deduced_identifiers


@tagged('post_install', '-at_install')
class TestPartnerIdentifiers(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env['res.partner'].create({
            'name': 'Test Partner Identifiers',
            'country_id': cls.env.ref('base.fr').id,
        })

    def test_field_stores_json(self):
        """ Test that we can store and retrieve JSON from the new field. """
        self.partner.additional_identifiers = {'BE_EN': '0477472701'}
        self.assertEqual(self.partner.additional_identifiers, {'BE_EN': '0477472701'})

    def test_empty_value_not_stored(self):
        """ Test that empty string values are stripped before persistence. """
        self.partner.additional_identifiers = {'FR_SIRET': ''}
        self.assertFalse(self.partner.additional_identifiers)

    def test_mixed_empty_and_set_values(self):
        """ Test that empty strings are dropped while valid values remain. """
        self.partner.additional_identifiers = {'EAN_GLN': '9780471117094', 'FR_SIRET': ''}
        self.assertEqual(self.partner.additional_identifiers, {'EAN_GLN': '9780471117094'})
        self.assertNotIn('FR_SIRET', self.partner.additional_identifiers)

    def test_ba_jib(self):
        """ The JIB of a Bosnian and Herzegovinian partner is accepted only with 13 digits. """
        partner = self.env['res.partner'].create({'name': 'BA partner', 'country_id': self.env.ref('base.ba').id})
        self.assertIn('BA_EN', partner.available_additional_identifiers_metadata)
        partner.additional_identifiers = {'BA_EN': '4200000000000'}
        self.assertEqual(partner._get_additional_identifier('BA_EN'), '4200000000000')
        for jib in ('420000000000', '42000000000000', '420000000000A'):
            with self.subTest(jib=jib), self.assertRaises(ValidationError):
                partner.additional_identifiers = {'BA_EN': jib}

    def test_au_acn_deduction_requires_valid_acn(self):
        """Invalid ACNs should not prevent identifier enrichment from completing."""
        self.assertEqual(get_deduced_identifiers('AU_ACN', 'not a number'), {})
        self.assertEqual(
            get_deduced_identifiers('AU_ACN', '002724334'),
            {'AU_ABN': '43002724334'},
        )

    def test_identifier_metadata_duns_other(self):
        """ International metadata exposed by the computed field (no country). """
        partner = self.env['res.partner'].create({'name': 'No Country Partner'})
        metadata = partner.available_additional_identifiers_metadata
        self.assertTrue(isinstance(metadata, dict))
        self.assertEqual(len(metadata), 3)
        # Check standard properties for international
        self.assertIn('DUNS', metadata)
        self.assertIn('EAN_GLN', metadata)
        self.assertIn('OTHER', metadata)

    def test_identifier_metadata_by_country(self):
        """ Specific country check """
        partner = self.env['res.partner'].create({
            'name': 'BE Metadata Partner',
            'country_id': self.env.ref('base.be').id,
        })
        metadata_keys = partner.available_additional_identifiers_metadata.keys()
        self.assertIn('BE_EN', metadata_keys)
        self.assertNotIn('BE_VAT', metadata_keys)

    def test_vat_deduces_additional_identifiers(self):
        """Setting a Belgian VAT should automatically deduce BE_EN (enterprise number)."""
        partner = self.env['res.partner'].create({
            'name': 'BE Partner',
            'country_id': self.env.ref('base.be').id,
        })
        partner.vat = 'BE0477472701'
        self.assertEqual(
            (partner.additional_identifiers or {}).get('BE_EN'),
            '0477472701',
            "BE_EN should be deduced from BE VAT by stripping the country prefix",
        )

    def test_vat_change_updates_be_en(self):
        """Changing a Belgian VAT must update the existing BE_EN (BCE/KBO) to match."""
        partner = self.env['res.partner'].create({
            'name': 'BE Partner',
            'country_id': self.env.ref('base.be').id,
            'vat': 'BE0477472701',
        })
        self.assertEqual((partner.additional_identifiers or {}).get('BE_EN'), '0477472701')
        partner.vat = 'BE0428759497'
        self.assertEqual((partner.additional_identifiers or {}).get('BE_EN'), '0428759497')

    def test_vat_deduces_dk_cvr(self):
        """Setting a Danish VAT should automatically deduce DK_CVR."""
        partner = self.env['res.partner'].create({
            'name': 'DK Partner',
            'country_id': self.env.ref('base.dk').id,
        })
        partner.vat = 'DK12345674'
        self.assertEqual(
            (partner.additional_identifiers or {}).get('DK_CVR'),
            '12345674',
        )

    def test_vat_not_deduces_at_en(self):
        """Setting an Austrian VAT should not automatically deduce AT_EN (anymore)."""
        partner = self.env['res.partner'].create({
            'name': 'AT Partner',
            'country_id': self.env.ref('base.at').id,
        })
        partner.vat = 'ATU12345675'
        self.assertFalse((partner.additional_identifiers or {}).get('AT_EN'))

    def test_vat_deduces_se_en(self):
        """Setting a Swedish VAT should automatically deduce SE_EN, with or without the SE prefix."""
        for vat in ('SE123456789701', '123456789701'):
            with self.subTest(vat=vat):
                partner = self.env['res.partner'].create({
                    'name': 'SE Partner',
                    'country_id': self.env.ref('base.se').id,
                })
                partner.vat = vat
                self.assertEqual(
                    (partner.additional_identifiers or {}).get('SE_EN'),
                    '1234567897',
                )

    def test_vat_deduces_fi_en(self):
        """Setting a Finnish VAT should automatically deduce FI_EN."""
        partner = self.env['res.partner'].create({
            'name': 'FI Partner',
            'country_id': self.env.ref('base.fi').id,
        })
        partner.vat = 'FI01120389'
        self.assertEqual((partner.additional_identifiers or {}).get('FI_EN'), '01120389')

    def test_vat_deduces_no_en(self):
        """Setting a Norwegian VAT should automatically deduce NO_EN, with or without the MVA suffix."""
        for vat in ('NO974760673MVA', 'NO974760673'):
            with self.subTest(vat=vat):
                partner = self.env['res.partner'].create({
                    'name': 'NO Partner',
                    'country_id': self.env.ref('base.no').id,
                })
                partner.vat = vat
                self.assertEqual((partner.additional_identifiers or {}).get('NO_EN'), '974760673')

    def test_unknown_key_dropped(self):
        """Unknown identifier keys should be dropped on save with a logger warning."""
        with self.assertLogs('odoo.addons.base.models.res_partner', level='WARNING') as logger:
            partner = self.env['res.partner'].create({
                'name': 'Test Unknown Key',
                'country_id': self.env.ref('base.be').id,
                'additional_identifiers': {'UNKNOWN_KEY': '12345', 'BE_EN': '0477472701'},
            })
            self.assertIn('identifier UNKNOWN_KEY is not in supported identifiers.', logger.output[0])

        self.assertNotIn('UNKNOWN_KEY', partner.additional_identifiers or {})
        self.assertIn('BE_EN', partner.additional_identifiers or {})

    def test_display_name_falls_back_on_enterprise_number(self):
        """Without a VAT, the display name shows the preferred legal entity identifier."""
        self.partner.additional_identifiers = {'FR_SIRET': '33417522101010'}
        self.assertEqual(
            self.partner.with_context(show_identifier=True).display_name,
            'Test Partner Identifiers - 33417522101010',
        )

    def test_display_name_falls_back_on_citizen_number(self):
        self.partner.additional_identifiers = {'IE_PPSN': '6433435OA'}
        self.assertEqual(
            self.partner.with_context(show_identifier=True).display_name,
            'Test Partner Identifiers - 6433435OA',
        )

    def test_display_name_ignores_category_less_identifier(self):
        """Without a VAT, DUNS should not be shown since it is not a legal identifier."""
        self.partner.additional_identifiers = {'DUNS': '372441183'}
        self.assertEqual(
            self.partner.with_context(show_identifier=True).display_name,
            'Test Partner Identifiers',
        )

    def test_tin_metadata(self):
        # Please, set a category on the Tax ID.
        # The most generic is the "TIN". VAT is typically EU, and GST is typically ex-Commonwealth countries.
        tin_categories = {'VAT', 'GST', 'TIN'}
        for key, metadata in TIN_METADATA.items():
            self.assertIn('category', metadata)
            self.assertIn(metadata['category'], tin_categories)
            self.assertTrue(metadata['countries'])

    def test_no_dup_keys(self):
        """ Ensure no duplicate keys in the metadata dicts. """
        all_keys = set()
        for key in self.env['res.partner']._get_all_identifiers_metadata():
            self.assertNotIn(key, all_keys, f"Key {key} already exists in metadata")
            all_keys.add(key)

    def test_no_empty_str(self):
        # Don't leave empty values
        for identifier_name, metadata in self.env['res.partner']._get_all_identifiers_metadata().items():
            for key, value in metadata.items():
                self.assertNotEqual(value, '', f"Value for key {key} is empty for identifier {identifier_name}")

    def test_allowed_metadata_keys(self):
        # Ensure that we don't have any other keys than the allowed ones
        allowed_keys = self.env['res.partner']._get_allowed_identifier_metadata_keys()
        for identifier_name, metadata in self.env['res.partner']._get_all_identifiers_metadata().items():
            for key in metadata:
                self.assertIn(key, allowed_keys, f"Key '{key}' is not in allowed keys for identifier {identifier_name}")
                if key == 'countries':
                    # False is ok but must be explicitly stated
                    self.assertTrue(metadata[key] is not None, f"Countries must be set for identifier {key}")
                    self.assertTrue(isinstance(metadata[key], list) if metadata[key] else True, f"Value for key '{key}' is not a list or None for identifier {identifier_name}")
                if key == 'display_optional':
                    self.assertIn(metadata[key], ['show', 'hide', None], f"Value for key '{key}' is not in ['show', 'hide', None] for identifier {identifier_name}")
                if key == 'synced':
                    self.assertTrue(isinstance(metadata[key], bool), f"Value for key '{key}' is not a boolean for identifier {identifier_name}")

    def test_tin_metadata_single_entry_per_country(self):
        """ ``get_tin_metadata_of_country`` assumes a single tax ID per country, so each
        country must appear in at most one ``TIN_METADATA`` entry.
        """
        entries_per_country = {}
        for key, metadata in TIN_METADATA.items():
            for country in (metadata.get('countries') or []):
                entries_per_country.setdefault(country, []).append(key)
        duplicates = {country: keys for country, keys in entries_per_country.items() if len(keys) > 1}
        self.assertFalse(
            duplicates,
            "Each country must have a single TIN_METADATA entry, found duplicates: %s" % duplicates,
        )

    def test_mx_rfc_prefix_collision(self):
        """Mexican RFC starting with letters matching foreign country codes (e.g. RO)
        should be identified as MX_RFC, not RO_VAT."""
        partner = self.env['res.partner'].create({
            'name': 'Sofia Rodriguez',
            'country_id': self.env.ref('base.mx').id,
            'vat': 'ROS010101XYZ',
        })
        identifiers = partner._get_all_identifiers()
        self.assertIn('MX_RFC', identifiers)
        self.assertNotIn('RO_VAT', identifiers)

    def test_sg_uen_peppol_prefixes(self):
        """A plain UEN validates as-is; a Peppol prefix wrapping a UEN is validated and
        kept prefixed, while the other Peppol prefixes are taken as-is."""
        self.partner._set_additional_identifier('SG_UEN', '00192200M')
        self.assertEqual(self.partner.additional_identifiers['SG_UEN'], '00192200M')
        self.partner._set_additional_identifier('SG_UEN', 'sguxn00192200m')
        self.assertEqual(self.partner.additional_identifiers['SG_UEN'], 'SGUXN00192200M')
        self.partner._set_additional_identifier('SG_UEN', 'FRUIDsomeidentifier')
        self.assertEqual(self.partner.additional_identifiers['SG_UEN'], 'FRUIDsomeidentifier')
        with self.assertRaisesRegex(ValidationError, "Invalid identifier: SGUENnotauen"):
            self.partner._set_additional_identifier('SG_UEN', 'SGUENnotauen')

    def test_preferred_identifier_label_lt(self):
        """ The label of the preferred identifier must return as a plain string."""
        self.partner._set_additional_identifier('FR_SIRET', '33417522101010')
        label = self.partner._get_preferred_legal_entity_identifier_vals()['label']
        self.assertIsInstance(label, str)
        self.assertEqual(label, 'SIRET')

    def _assert_identifier(self, partner, code, value, valid):
        if valid:
            partner._set_additional_identifier(code, value)
        else:
            with self.assertRaises(ValidationError):
                partner._set_additional_identifier(code, value)

    def test_pl_identifiers(self):
        partner = self.env['res.partner'].create({
            'name': 'PL Partner',
            'is_company': True,
            'country_id': self.env.ref('base.pl').id,
        })
        for code, value, valid in (
            ('PL_REGON', '634608854', True),
            ('PL_REGON', '634-608-854', True),
            ('PL_REGON', '12345678512347', True),
            ('PL_REGON', '634608855', False),
            ('PL_REGON', '12345', False),
            ('PL_REGON', 'ABCDEFGHI', False),
            ('PL_KRS', '0000216571', True),
            ('PL_KRS', '216571', True),
            ('PL_KRS', '12345678901', False),
            ('PL_BDO', '000520356', True),
            ('PL_BDO', '520 356', True),
            ('PL_BDO', '1234567890', False),
        ):
            with self.subTest(code=code, value=value):
                self._assert_identifier(partner, code, value, valid)
