from odoo import Command
from odoo.exceptions import AccessError, ValidationError, UserError
from odoo.tests import TransactionCase, tagged, new_test_user


@tagged('post_install', '-at_install')
class TestBunkerTank(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kind = cls.env['mg.vessel.type'].create({'name': 'Technical test type'})
        cls.vessel = cls.env['mg.vessel'].create({'name': 'Test vessel', 'code': 'BT-1', 'vessel_type_id': cls.kind.id})
        cls.other = cls.env['mg.vessel'].create({'name': 'Other vessel', 'code': 'BT-2', 'vessel_type_id': cls.kind.id})
        cls.kg = cls.env.ref('uom.product_uom_kgm')
        cls.product = cls.env['product.product'].create({'name': 'Test fuel', 'uom_id': cls.kg.id})
        cls.manager = new_test_user(cls.env, login='bunker_restricted_manager', groups='mg_logistics_core.group_logistics_manager,mg_maritime_security.group_vessel_restricted')
        cls.manager.mg_allowed_vessel_ids = [Command.set(cls.vessel.ids)]

    def values(self, **kw):
        return dict({'name': 'Service tank', 'code': ' tank-1 ', 'vessel_id': self.vessel.id,
                     'product_id': self.product.id, 'capacity': 100, 'uom_id': self.kg.id,
                     'specification_reference': 'Approved technical drawing TEST'}, **kw)

    def test_registry_does_not_create_stock_or_accounting(self):
        before = self.env['stock.move'].search_count([])
        tank = self.env['mg.bunker.tank'].with_user(self.manager).create(self.values())
        self.assertEqual(tank.code, 'TANK-1')
        self.assertEqual(tank.company_id, self.env.company)
        self.assertEqual(self.env['stock.move'].search_count([]), before)

    def test_invalid_capacity_and_unit(self):
        for capacity in (0, -1, float('inf')):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self.env['mg.bunker.tank'].create(self.values(capacity=capacity))
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.bunker.tank'].create(self.values(uom_id=self.env.ref('uom.product_uom_unit').id))

    def test_identity_and_delete_are_protected(self):
        tank = self.env['mg.bunker.tank'].create(self.values())
        with self.assertRaises(UserError):
            tank.write({'vessel_id': self.other.id})
        with self.assertRaises(UserError):
            tank.unlink()
        tank.active = False
        self.assertFalse(tank.active)

    def test_assigned_vessel_manager_cannot_read_or_create_other_tank(self):
        tank = self.env['mg.bunker.tank'].create(self.values(vessel_id=self.other.id))
        with self.assertRaises(AccessError):
            tank.with_user(self.manager).read(['name'])
        with self.assertRaises(AccessError), self.cr.savepoint():
            self.env['mg.bunker.tank'].with_user(self.manager).create(self.values(vessel_id=self.other.id, code='blocked'))

    def test_ordinary_user_cannot_edit_registry(self):
        user = new_test_user(self.env, login='bunker_reader', groups='mg_logistics_core.group_logistics_user')
        tank = self.env['mg.bunker.tank'].create(self.values())
        self.assertEqual(tank.with_user(user).name, 'Service tank')
        with self.assertRaises(AccessError):
            tank.with_user(user).write({'capacity': 200})

    def test_company_boundary_and_archived_vessel_scope(self):
        company = self.env['res.company'].create({'name': 'Isolated bunker test company'})
        kind = self.env['mg.vessel.type'].create({'name': 'Other type', 'company_id': company.id})
        vessel = self.env['mg.vessel'].create({'name': 'Other company vessel', 'code': 'BT-X', 'vessel_type_id': kind.id, 'company_id': company.id})
        tank = self.env['mg.bunker.tank'].create(self.values(vessel_id=vessel.id))
        with self.assertRaises(AccessError):
            tank.with_user(self.manager).read(['capacity'])
        archived = self.env['mg.bunker.tank'].create(self.values(vessel_id=self.other.id, code='archived'))
        archived.active = False
        self.assertNotIn(archived.id, self.env['mg.bunker.tank'].with_user(self.manager).with_context(active_test=False).search([]).ids)

    def test_attachment_inherits_parent_scope(self):
        tank = self.env['mg.bunker.tank'].create(self.values(vessel_id=self.other.id))
        attachment = self.env['ir.attachment'].create({'name': 'technical-test.txt', 'raw': b'synthetic specification', 'res_model': tank._name, 'res_id': tank.id})
        with self.assertRaises(AccessError):
            attachment.with_user(self.manager).read(['raw'])
