from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestMaritimeComposition(TransactionCase):
    def test_maritime_profile_excludes_land_and_legacy_finance(self):
        pending = ['mg_maritime_suite']
        seen = set()
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            module = self.env['ir.module.module'].search([('name', '=', name)], limit=1)
            self.assertTrue(module, name)
            pending.extend(module.dependencies_id.mapped('name'))
        self.assertTrue({'mg_vessel', 'mg_voyage', 'mg_shipment',
                         'mg_logistics_approval'} <= seen)
        self.assertFalse({'mg_land_transport', 'mg_container',
                          'mg_logistics_accounting', 'mg_logistics_suite'} & seen)

    def test_existing_model_and_identifier_continuity(self):
        for model in ('mg.vessel', 'mg.voyage', 'mg.shipment', 'mg.location',
                      'mg.approval.policy', 'mg.audit.event'):
            self.assertEqual(self.env[model]._name, model)
            self.assertTrue(self.env['ir.model']._get(model))
        self.assertTrue(self.env.ref('mg_logistics_core.group_logistics_user'))
        self.assertTrue(self.env.ref('mg_logistics_core.group_logistics_manager'))
        self.assertTrue(self.env.ref('mg_logistics_core.menu_mg_root'))
