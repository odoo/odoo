from odoo.tests.common import TransactionCase, tagged
from odoo.exceptions import AccessError, ValidationError


@tagged('post_install', '-at_install')
class TestVessel(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.vessel_type = cls.env['mg.vessel.type'].create({'name': 'Test bulk carrier'})
        cls.vessel = cls.env['mg.vessel'].create({
            'name': 'Test Vessel', 'code': 'TEST-VSL', 'vessel_type_id': cls.vessel_type.id,
            'imo_number': '9074729', 'operational_state': 'available',
        })

    def test_reservation_revision_is_private(self):
        with self.assertRaises(AccessError):
            self.vessel.write({'reservation_revision': 25})
        vessel = self.env['mg.vessel'].with_context(default_reservation_revision=25).create({
            'name': 'Context protected', 'code': 'CTX-VSL', 'vessel_type_id': self.vessel_type.id})
        self.assertEqual(vessel.reservation_revision, 0)
        vessel._lock_reservations()
        self.assertEqual(vessel.reservation_revision, 1)

    def test_imo_checksum(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.vessel.write({'imo_number': '9074728'})

    def test_history_is_immutable(self):
        self.vessel.write({'operational_state': 'maintenance'})
        history = self.vessel.history_ids
        self.assertEqual(len(history), 1)
        self.assertEqual(history.operational_state, 'available')
        with self.assertRaises(AccessError):
            history.write({'operational_state': 'available'})
        with self.assertRaises(AccessError):
            self.env['mg.vessel.history'].create({'vessel_id': self.vessel.id})
        with self.assertRaises(AccessError):
            history.unlink()

    def test_certificate_full_voyage_validity(self):
        certificate_type = self.env['mg.marine.certificate.type'].create({'name': 'Safety certificate', 'code': 'SAFETY'})
        self.vessel_type.write({'certificate_type_ids': [(4, certificate_type.id)], 'block_critical_maintenance': False})
        self.assertTrue(self.vessel._readiness_errors('2026-01-01 00:00:00', '2026-01-10 00:00:00'))
        self.env['mg.vessel.certificate'].create({
            'vessel_id': self.vessel.id, 'certificate_type_id': certificate_type.id,
            'reference': 'TEST-CERT', 'valid_from': '2025-01-01', 'valid_until': '2026-01-09',
        })
        self.assertTrue(self.vessel._readiness_errors('2026-01-01 00:00:00', '2026-01-10 00:00:00'))
        self.vessel.certificate_ids.write({'valid_until': '2026-01-10'})
        self.assertFalse(self.vessel._readiness_errors('2026-01-01 00:00:00', '2026-01-10 00:00:00'))
