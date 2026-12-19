from uuid import uuid4
from odoo import fields
from odoo.exceptions import AccessError, ValidationError, UserError
from odoo.tests import TransactionCase, tagged, new_test_user


@tagged('post_install', '-at_install')
class TestBunkerReading(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        kind = cls.env['mg.vessel.type'].create({'name': 'Reading test type'})
        cls.vessel = cls.env['mg.vessel'].create({'name': 'Reading vessel', 'code': 'BR-1', 'vessel_type_id': kind.id})
        product = cls.env['product.product'].create({'name': 'Reading test fuel', 'uom_id': cls.env.ref('uom.product_uom_kgm').id})
        cls.tank = cls.env['mg.bunker.tank'].create({'name': 'Test tank', 'code': 'BR-T1', 'vessel_id': cls.vessel.id, 'product_id': product.id, 'capacity': 100, 'uom_id': product.uom_id.id, 'specification_reference': 'TEST only'})
        cls.user = new_test_user(cls.env, login='bunker_reading_user', groups='mg_logistics_core.group_logistics_user,mg_maritime_security.group_vessel_restricted')
        cls.user.mg_allowed_vessel_ids = cls.vessel

    def values(self, **kw):
        return dict({'tank_id': self.tank.id, 'client_reference': str(uuid4()), 'observed_at': fields.Datetime.now(), 'quantity': 20}, **kw)

    def test_receipt_identity_retry_and_zero(self):
        model = self.env['mg.bunker.reading'].with_user(self.user)
        values = self.values(quantity=0)
        record = model.browse(model.capture(values))
        self.assertEqual(model.capture(values), record.id)
        self.assertEqual(record.reported_by_id, self.user)
        self.assertEqual(record.capacity_at_capture, 100)
        self.assertTrue(record.received_at)
        with self.assertRaises(UserError):
            model.capture(dict(values, quantity=1))

    def test_immutable_and_append_correction(self):
        model = self.env['mg.bunker.reading'].with_user(self.user)
        old = model.create(self.values())
        with self.assertRaises(UserError):
            old.write({'quantity': 30})
        with self.assertRaises(UserError):
            old.unlink()
        corrected = model.create(self.values(quantity=15, correction_of_id=old.id, correction_reason='Corrected sounding'))
        self.assertEqual(old.quantity, 20)
        self.assertEqual(corrected.correction_of_id, old)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            model.create(self.values(correction_of_id=old.id))

    def test_provenance_and_context_are_not_caller_controlled(self):
        model = self.env['mg.bunker.reading'].with_user(self.user)
        with self.assertRaises(UserError):
            model.create(self.values(reported_by_id=self.env.uid))
        with self.assertRaises(UserError):
            model.with_context(default_capacity_at_capture=900).create(self.values())
        with self.assertRaises(ValidationError), self.cr.savepoint():
            model.with_context(default_correction_of_id=999999).create(self.values())

    def test_invalid_quantity_and_missing_explicit_zero(self):
        model = self.env['mg.bunker.reading']
        for quantity in (-1, float('inf'), False):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                model.create(self.values(quantity=quantity))
        values = self.values(); values.pop('quantity')
        with self.assertRaises(ValidationError):
            model.with_context(default_quantity=0).create(values)

    def test_authorize_source_before_uuid_retry(self):
        model = self.env['mg.bunker.reading']
        values = self.values(); record = model.create(values)
        self.user.mg_allowed_vessel_ids = False
        with self.assertRaises(AccessError):
            model.with_user(self.user).capture(values)
        with self.assertRaises(AccessError):
            record.with_user(self.user).read(['quantity'])

    def test_capacity_snapshot_and_archived_retry(self):
        model = self.env['mg.bunker.reading'].with_user(self.user)
        values = self.values(quantity=110)
        record = model.browse(model.capture(values))
        self.tank.capacity = 120
        self.tank.active = False
        self.assertEqual(record.capacity_at_capture, 100)
        self.assertEqual(model.capture(values), record.id)
        with self.assertRaises(UserError):
            model.create(self.values())

    def test_voyage_link_and_source_identity(self):
        from datetime import timedelta
        port = self.env['mg.location'].create({'name': 'Test port', 'code': 'BRPORT', 'kind': 'port', 'country_id': self.env.ref('base.my').id})
        start = fields.Datetime.now()
        voyage = self.env['mg.voyage'].create({'name': 'Bunker test voyage', 'vessel_id': self.vessel.id, 'origin_id': port.id, 'destination_id': port.id, 'planned_start': start, 'planned_end': start + timedelta(days=1)})
        model = self.env['mg.bunker.reading'].with_user(self.user)
        values = self.values(voyage_id=voyage.id)
        record = model.browse(model.capture(values))
        self.assertEqual(record.voyage_id, voyage)
        self.assertEqual(model.capture(values), record.id)
        self.assertEqual(voyage.mg_bunker_capture_revision, 1)
        other = self.env['mg.vessel'].create({'name': 'Other ship', 'code': 'BR-V2', 'vessel_type_id': self.vessel.vessel_type_id.id})
        with self.assertRaises(UserError):
            voyage.write({'vessel_id': other.id})
        with self.assertRaises(AccessError):
            voyage.write({'mg_bunker_capture_revision': 999})
        self.user.mg_allowed_vessel_ids = False
        with self.assertRaises(AccessError):
            model.capture(values)

    def test_wrong_voyage_is_rejected_from_values_and_context(self):
        from datetime import timedelta
        other = self.env['mg.vessel'].create({'name': 'Other ship', 'code': 'BR-V3', 'vessel_type_id': self.vessel.vessel_type_id.id})
        port = self.env['mg.location'].create({'name': 'Test port', 'code': 'BRPORT2', 'kind': 'port', 'country_id': self.env.ref('base.my').id})
        start = fields.Datetime.now()
        voyage = self.env['mg.voyage'].create({'name': 'Other voyage', 'vessel_id': other.id, 'origin_id': port.id, 'destination_id': port.id, 'planned_start': start, 'planned_end': start + timedelta(days=1)})
        with self.assertRaises(ValidationError):
            self.env['mg.bunker.reading'].create(self.values(voyage_id=voyage.id))
        with self.assertRaises(ValidationError):
            self.env['mg.bunker.reading'].with_context(default_voyage_id=voyage.id).create(self.values())
