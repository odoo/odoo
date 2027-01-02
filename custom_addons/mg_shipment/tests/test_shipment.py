from odoo import Command, fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged
from odoo.tests.common import new_test_user


@tagged('post_install', '-at_install')
class TestShipment(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.operator = new_test_user(cls.env, login='mg_shipment_operator',
                                    groups='mg_logistics_core.group_logistics_manager',
                                    company_id=cls.company.id, company_ids=[Command.set(cls.company.ids)])
        cls.partner = cls.env['res.partner'].create({'name': 'Shipment test customer'})
        cls.country = cls.env.ref('base.tr')
        cls.origin, cls.destination = cls.env['mg.location'].create([
            {'name': 'Shipment Origin', 'code': 'SHIP-ORIGIN', 'country_id': cls.country.id},
            {'name': 'Shipment Destination', 'code': 'SHIP-DEST', 'country_id': cls.country.id},
        ])
        cls.uom = cls.env.ref('uom.product_uom_unit')

    def _shipment(self):
        return self.env['mg.shipment'].with_user(self.operator).create({
            'partner_id': self.partner.id, 'origin_id': self.origin.id, 'destination_id': self.destination.id,
            'line_ids': [Command.create({'name': 'Cargo', 'quantity': 2, 'uom_id': self.uom.id, 'gross_weight': 100})],
            'leg_ids': [Command.create({'name': 'First mile', 'mode': 'road', 'origin_id': self.origin.id,
                                        'destination_id': self.destination.id})],
        })

    def test_lifecycle_requires_operational_completion(self):
        shipment = self._shipment()
        shipment.action_plan()
        with self.assertRaises(UserError):
            shipment.line_ids.write({'quantity': 9})
        shipment.action_start()
        with self.assertRaises(UserError):
            shipment.action_deliver()
        now = fields.Datetime.now()
        shipment.leg_ids.write({'actual_start': now, 'actual_end': now})
        shipment.action_deliver()
        self.assertEqual(shipment.state, 'delivered')
        self.assertTrue(shipment.delivered_at)
        with self.assertRaises(UserError):
            shipment.leg_ids.write({'actual_end': now})
        # Delivery is operational only; there is deliberately no financial close transition.
        self.assertNotIn('closed', dict(shipment._fields['state'].selection))

    def test_state_bypass_and_invalid_plan(self):
        shipment = self._shipment()
        with self.assertRaises(AccessError):
            shipment.with_context(mg_bypass_workflow=True).write({'state': 'delivered'})
        with self.assertRaises(AccessError):
            self.env['mg.shipment'].with_user(self.operator).create({
                'state': 'delivered', 'partner_id': self.partner.id,
                'origin_id': self.origin.id, 'destination_id': self.destination.id})
        with self.assertRaises(AccessError):
            self.env['mg.shipment'].with_user(self.operator).with_context(default_state='delivered').create({
                'partner_id': self.partner.id, 'origin_id': self.origin.id, 'destination_id': self.destination.id})
        empty = self.env['mg.shipment'].with_user(self.operator).create({
            'partner_id': self.partner.id, 'origin_id': self.origin.id, 'destination_id': self.destination.id})
        with self.assertRaises(UserError):
            empty.action_plan()

    def test_company_boundaries_and_immutable_events(self):
        shipment = self._shipment()
        other_company = self.env['res.company'].create({'name': 'Shipment Other Company'})
        remote = self.env['mg.location'].with_company(other_company).create({
            'name': 'Remote', 'code': 'SHIP-REMOTE', 'country_id': self.country.id})
        with self.assertRaises(UserError), self.cr.savepoint():
            shipment.write({'destination_id': remote.id})
        event = self.env['mg.shipment.event'].with_user(self.operator).create({
            'shipment_id': shipment.id, 'name': 'Cargo received', 'external_reference': 'RECEIPT-001'})
        with self.assertRaises(AccessError):
            event.write({'name': 'Hidden edit'})
        with self.assertRaises(AccessError):
            event.unlink()
        remote_shipment = self.env['mg.shipment'].with_company(other_company).create({
            'partner_id': self.partner.id, 'origin_id': remote.id, 'destination_id': remote.id})
        self.assertNotIn(remote_shipment.id, self.env['mg.shipment'].with_user(self.operator).search([]).ids)

    def test_document_attachment_cannot_expose_unrelated_resource(self):
        shipment = self._shipment()
        attachment = self.env['ir.attachment'].create({
            'name': 'Private shipment document', 'datas': 'dGVzdA==',
            'res_model': 'mg.shipment', 'res_id': shipment.id, 'company_id': self.company.id})
        document = self.env['mg.shipment.document'].with_user(self.operator).create({
            'shipment_id': shipment.id, 'name': 'BL-TEST', 'document_type': 'bl', 'attachment_id': attachment.id})
        with self.assertRaises(AccessError):
            document.write({'revision': 2})
        with self.assertRaises(AccessError):
            attachment.with_user(self.operator).write({'public': True})
        with self.assertRaises(AccessError):
            attachment.with_user(self.operator).write({'datas': 'YWx0ZXJlZA=='})
        unrelated = self._shipment()
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.shipment.document'].with_user(self.operator).create({
                'shipment_id': unrelated.id, 'name': 'BL-WRONG', 'document_type': 'bl', 'attachment_id': attachment.id})
