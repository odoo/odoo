from odoo.addons.point_of_sale.tests.test_generic_localization import TestGenericLocalization
from odoo.tests import tagged
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged('post_install', '-at_install', 'post_install_l10n')
class TestGenericAR(TestGenericLocalization):

    _pos_partner_pos_form_fields = ['vat', 'additional_identifiers', 'l10n_ar_afip_responsibility_type_id']
    _test_user_groups = None  # FIXME list needed groups

    @classmethod
    @AccountTestInvoicingCommon.setup_country('ar')
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_a.write({
            'country_id': cls.env.ref('base.ar').id,
            'vat': False,
            'additional_identifiers': {'AR_SIGD': '0'},
            'l10n_ar_afip_responsibility_type_id': cls.env.ref('l10n_ar.res_CF').id,
        })

    def test_anonymous_final_consumer_is_loaded(self):
        final_consumer = self.env.ref('l10n_ar.par_cfa')
        self.patch(self.env.registry['pos.config'], '_get_limited_partner_count', lambda self: 1)
        self.main_pos_config.open_ui()
        data = self.main_pos_config.current_session_id.load_data({
            'only_records': True,
            'models': ['pos.config', 'res.partner'],
        })
        self.assertEqual(data['pos.config'][0]['_consumidor_final_anonimo_id'], final_consumer.id)
        self.assertIn(final_consumer.id, [partner['id'] for partner in data['res.partner']])
