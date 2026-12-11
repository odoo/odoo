from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user
from odoo.addons.mg_container.models.container import valid_iso6346


@tagged('post_install', '-at_install')
class TestContainer(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.operator = new_test_user(cls.env, login='mg_container_operator',
                                    groups='mg_logistics_core.group_logistics_manager',
                                    company_id=cls.env.company.id, company_ids=[Command.set(cls.env.company.ids)])
        cls.kind = cls.env['mg.container.type'].create({
            'name': '20 foot dry', 'code': '22G1-TEST', 'size_teu': 1, 'maximum_gross_weight': 30000})
        cls.responsible = cls.env['res.partner'].create({'name': 'Container test custodian'})
        cls.origin, cls.destination = cls.env['mg.location'].create([
            {'name': 'Container Origin', 'code': 'CONT-ORIGIN', 'country_id': cls.env.ref('base.tr').id},
            {'name': 'Container Destination', 'code': 'CONT-DEST', 'country_id': cls.env.ref('base.tr').id},
        ])

    def _container(self):
        return self.env['mg.container'].with_user(self.operator).create({
            'name': 'CSQU3054383', 'type_id': self.kind.id, 'location_id': self.origin.id})

    def _movement_values(self, container):
        return {'container_id': container.id, 'kind': 'transfer', 'location_id': self.destination.id,
                'responsible_id': self.responsible.id, 'external_reference': 'MOV-001'}

    def test_iso6346_and_weight_limits(self):
        self.assertTrue(valid_iso6346('CSQU3054383'))
        self.assertFalse(valid_iso6346('CSQU3054384'))
        self.assertFalse(valid_iso6346('CSQA3054383'))
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.container'].create({'name': 'CSQU3054384', 'type_id': self.kind.id})
        container = self._container()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            container.write({'gross_weight': 40000})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            container.write({'vgm': 10000})

    def test_protected_context_defaults(self):
        with self.assertRaises(AccessError):
            self.env['mg.container'].with_user(self.operator).with_context(
                default_last_movement_at=fields.Datetime.now()).create({
                    'name': 'CSQU3054383', 'type_id': self.kind.id})

    def test_movement_updates_location_and_is_immutable(self):
        container = self._container()
        movement = self.env['mg.container.movement'].with_user(self.operator).create(self._movement_values(container))
        self.assertEqual(movement.from_location_id, self.origin)
        self.assertEqual(container.location_id, self.destination)
        self.assertEqual(container.last_movement_at, movement.occurred_at)
        with self.assertRaises(AccessError):
            movement.write({'location_id': self.origin.id})
        with self.assertRaises(AccessError):
            movement.unlink()
        with self.assertRaises(AccessError):
            container.write({'location_id': self.origin.id})
        with self.assertRaises(UserError):
            container.unlink()

    def test_false_origins_and_backdated_movements_rejected(self):
        container = self._container()
        values = self._movement_values(container)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.container.movement'].with_user(self.operator).create({
                **values, 'from_location_id': self.destination.id})
        movement = self.env['mg.container.movement'].with_user(self.operator).create(values)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.container.movement'].with_user(self.operator).create({
                **values, 'external_reference': 'MOV-002', 'location_id': self.origin.id,
                'occurred_at': movement.occurred_at - timedelta(minutes=1)})
        self.assertEqual(container.location_id, self.destination)
