from odoo.tests import TransactionCase, tagged
from odoo.exceptions import ValidationError


@tagged('post_install', '-at_install')
class TestSP05Reports(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        vessel_type = cls.env['mg.vessel.type'].create({
            'name': 'SP05 test cargo', 'block_critical_maintenance': False})
        vessel = cls.env['mg.vessel'].create({
            'name': 'SP05 test vessel', 'code': 'SP05-REPORT', 'vessel_type_id': vessel_type.id,
            'operational_state': 'available', 'dwt': 100})
        cls.origin = cls.env['mg.location'].create({
            'name': 'SP05 origin', 'code': 'SP05-O', 'country_id': cls.env.ref('base.my').id})
        dest = cls.env['mg.location'].create({
            'name': 'SP05 destination', 'code': 'SP05-D', 'country_id': cls.env.ref('base.tr').id})
        vals = {'vessel_id': vessel.id, 'origin_id': cls.origin.id, 'destination_id': dest.id,
                'planned_start': '2026-12-10 00:00:00', 'planned_end': '2026-12-15 00:00:00'}
        # The native approval create() normalizes vals in-place. Do not reuse
        # the mutated dictionary for another create, which would inject
        # protected approval fields into the new document.
        cls.voyage = cls.env['mg.voyage'].create(dict(vals))
        cls.other = cls.env['mg.voyage'].create(dict(vals))
        cls.event = cls.env['mg.voyage.event'].create({
            'name': 'Departure', 'voyage_id': cls.voyage.id, 'event_type': 'departure',
            'occurred_at': '2026-12-10 01:00:00', 'location_id': cls.origin.id})

    def _report(self, **values):
        vals = {'voyage_id': self.voyage.id, 'reported_at': '2026-12-10 02:00:00'}
        vals.update(values)
        return self.env['mg.voyage.noon.report'].create(vals)

    def test_legacy_noon_and_voyage_identity(self):
        self.assertEqual(self.voyage.voyage_type, 'commercial')
        original = self.voyage.id
        self.voyage.write({'voyage_type': 'ballast'})
        self.assertEqual(self.voyage.id, original)
        self.assertIn('voyage_type', self.voyage._approval_material_fields())
        self.assertEqual(self._report().report_type, 'noon')

    def test_departure_requires_matching_event(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._report(report_type='departure')
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._report(report_type='arrival', event_id=self.event.id)
        report = self._report(report_type='departure', event_id=self.event.id)
        self.assertEqual(report.event_id, self.event)

    def test_event_cross_voyage_and_chronology(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._report(voyage_id=self.other.id, report_type='departure', event_id=self.event.id)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self._report(report_type='departure', event_id=self.event.id,
                         reported_at='2026-12-10 00:30:00')

    def test_event_clock_guard(self):
        self._report(report_type='departure', event_id=self.event.id)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.event.write({'occurred_at': '2026-12-10 01:30:00'})

    def test_typed_report_payloads(self):
        for report_type in ('in_port', 'bunker', 'sea_passage', 'technical', 'delay'):
            with self.subTest(report_type=report_type):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    self._report(report_type=report_type)
        planned_end = self.voyage.planned_end
        report = self._report(report_type='sea_passage', position_recorded=True,
                              latitude=0, longitude=0, forecast_eta='2026-12-12 00:00:00')
        self.assertTrue(report.position_recorded)
        self.assertEqual(self.voyage.planned_end, planned_end)

    def test_invalid_quantities_and_eta(self):
        for values in ({'rob_tonnes': -1}, {'speed_knots': -1},
                       {'fuel_received_tonnes': -1}, {'forecast_eta': '2026-12-09 00:00:00'}):
            with self.subTest(values=values):
                with self.assertRaises(ValidationError), self.cr.savepoint():
                    self._report(**values)

    def test_context_default_cannot_skip_validation(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.env['mg.voyage.noon.report'].with_context(default_report_type='technical').create({
                'voyage_id': self.voyage.id, 'reported_at': '2026-12-10 02:00:00'})

    def test_valid_operational_payloads(self):
        reports = [
            ('in_port', {'port_id': self.origin.id}),
            ('bunker', {'fuel_received_tonnes': 12}),
            ('technical', {'equipment_note': 'Pump inspection recorded'}),
        ]
        for hour, (report_type, values) in enumerate(reports, start=3):
            with self.subTest(report_type=report_type):
                report = self._report(report_type=report_type,
                    reported_at=f'2026-12-10 {hour:02d}:00:00', **values)
                self.assertEqual(report.report_type, report_type)
        for hour, report_type in enumerate(('arrival', 'loading', 'discharge', 'delay'), start=6):
            with self.subTest(report_type=report_type):
                timestamp = f'2026-12-10 {hour:02d}:00:00'
                event = self.env['mg.voyage.event'].create({
                    'name': report_type, 'voyage_id': self.voyage.id,
                    'event_type': report_type, 'occurred_at': timestamp,
                    'location_id': self.origin.id})
                report = self._report(report_type=report_type, reported_at=timestamp,
                                      event_id=event.id, remarks='Operational record')
                self.assertEqual(report.event_id, event)

    def test_invalid_report_write_is_rejected(self):
        report = self._report(report_type='departure', event_id=self.event.id)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            report.write({'event_id': False})
        self.assertEqual(report.event_id, self.event)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            report.write({'speed_knots': -1})
        self.assertEqual(report.speed_knots, 0)
