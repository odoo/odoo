# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta

from odoo import Command, fields
from odoo.tests import Form, tagged

from odoo.addons.http_routing.tests.common import MockRequest
from odoo.addons.website_event.tests.common import TestEventOnlineCommon
from odoo.addons.website_event_track.controllers.event_track import EventTrackController


@tagged('post_install', '-at_install', 'event_track_conflict')
class TestTrackConflict(TestEventOnlineCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.location_a, cls.location_b, cls.location_c = cls.env['event.track.location'].create([
            {'name': 'Location A'}, {'name': 'Location B'}, {'name': 'Location C'},
        ])
        cls.speaker_1, cls.speaker_2, cls.speaker_3 = cls.env['res.partner'].create([
            {'name': 'Speaker 1', 'email': 'speaker1@example.com'},
            {'name': 'Speaker 2', 'email': 'speaker2@example.com'},
            {'name': 'Speaker 3', 'email': 'speaker3@example.com'},
        ])
        cls.cancel_stage = cls.env['event.track.stage'].create({
            'name': 'Cancelled (test)', 'is_cancel': True,
        })
        cls.other_event = cls.env['event.event'].create({
            'name': 'Other Event',
            'date_begin': cls.event_0.date_begin,
            'date_end': cls.event_0.date_end,
        })
        # in the future: tracks that are already over are ignored; at a fixed
        # hour so that all the tracks of a test (up to start + 6 hours) are on
        # the same day in the agenda, whatever the time the tests run
        cls.start = (fields.Datetime.now() + timedelta(days=7)).replace(hour=9, minute=0, second=0, microsecond=0)

    def _track(self, name, hours_from_start, duration, speakers=(), **vals):
        """ speakers: partners, or dicts of event.track.speaker values """
        return self.env['event.track'].create({
            'name': name,
            'event_id': self.event_0.id,
            'date': self.start + timedelta(hours=hours_from_start),
            'duration': duration,
            'speaker_ids': [
                Command.create(speaker if isinstance(speaker, dict) else {'partner_id': speaker.id})
                for speaker in speakers
            ],
            **vals,
        })

    def _check(self, track, expected, location=False, speaker_names=False):
        track.invalidate_recordset()
        # the search (SQL) gives the same result as the compute
        self.assertEqual(
            bool(self.env['event.track'].search([('id', '=', track.id), ('has_conflict', '=', True)])),
            bool(expected), f'{track.name}: search')
        self.assertEqual(track.conflicting_track_ids, expected, track.name)
        self.assertEqual(track.conflict_count, len(expected), track.name)
        self.assertEqual(track.has_conflict, bool(expected), track.name)
        self.assertEqual(track.has_location_conflict, location, track.name)
        self.assertEqual(track.has_speaker_conflict, bool(speaker_names), track.name)
        self.assertEqual(track.conflict_speaker_names, speaker_names, track.name)

    def test_location_conflict(self):
        track_1 = self._track('T1', 0, 1, location_id=self.location_a.id)
        track_2 = self._track('T2', 0.5, 1, location_id=self.location_a.id)
        self._check(track_1, track_2, location=True)
        self._check(track_2, track_1, location=True)

    def test_speaker_conflict_across_locations(self):
        track_1 = self._track('T1', 0, 1, [self.speaker_1], location_id=self.location_a.id)
        track_2 = self._track('T2', 0.5, 1, [self.speaker_1], location_id=self.location_b.id)
        self._check(track_1, track_2, speaker_names='Speaker 1')
        self._check(track_2, track_1, speaker_names='Speaker 1')

    def test_location_and_speaker_conflict(self):
        track_1 = self._track('T1', 0, 2, [self.speaker_1], location_id=self.location_a.id)
        track_2 = self._track('T2', 1, 1, [self.speaker_1], location_id=self.location_a.id)
        self._check(track_1, track_2, location=True, speaker_names='Speaker 1')
        self._check(track_2, track_1, location=True, speaker_names='Speaker 1')

    def test_several_speakers(self):
        """ Only the shared speakers are reported, for each conflicting track. """
        panel = self._track('Panel', 0, 2, [self.speaker_1, self.speaker_2, self.speaker_3])
        talk_1 = self._track('Talk 1', 0, 1, [self.speaker_2])
        talk_2 = self._track('Talk 2', 1, 1, [self.speaker_3, self.env['res.partner'].create({'name': 'Other'})])
        self._check(panel, talk_1 | talk_2, speaker_names='Speaker 2, Speaker 3')
        self._check(talk_1, panel, speaker_names='Speaker 2')
        self._check(talk_2, panel, speaker_names='Speaker 3')

    def test_speaker_matched_by_email(self):
        """ A speaker without contact is matched on their email, with another
        speaker without contact or with the contact having that email. """
        track_1 = self._track('T1', 0, 1, [self.speaker_1])
        track_2 = self._track('T2', 0, 1, [{'name': 'S. One', 'email': '"S. One" <SPEAKER1@example.com>'}])
        track_3 = self._track('T3', 0, 1, [{'name': 'Speaker One', 'email': 'speaker1@example.com'}])
        # same name only: not matched
        track_4 = self._track('T4', 0, 1, [{'name': 'Speaker 1'}])
        self._check(track_1, track_2 | track_3, speaker_names='Speaker 1')
        self._check(track_2, track_1 | track_3, speaker_names='S. One')
        self._check(track_3, track_1 | track_2, speaker_names='Speaker One')
        self._check(track_4, self.env['event.track'])

    def test_speaker_without_name(self):
        """ A speaker without name is still a conflict, named from their
        contact, or not named at all. """
        track_1 = self._track('T1', 0, 1, [{'partner_id': self.speaker_1.id, 'name': False}])
        track_2 = self._track('T2', 0, 1, [{'name': False, 'email': 'speaker1@example.com'}])
        self._check(track_1, track_2, speaker_names='Speaker 1')
        track_2.invalidate_recordset()
        self.assertEqual(track_2.conflicting_track_ids, track_1)
        self.assertTrue(track_2.has_speaker_conflict)
        self.assertFalse(track_2.conflict_speaker_names)

    def test_same_speaker_twice_on_track(self):
        track = self._track('T1', 0, 1, [self.speaker_1, {'name': 'Speaker 1', 'email': 'speaker1@example.com'}])
        self._check(track, self.env['event.track'])

    def test_no_conflict(self):
        # back-to-back in the same location: end == start is not an overlap
        track_1 = self._track('T1', 0, 1, location_id=self.location_a.id)
        track_2 = self._track('T2', 1, 1, location_id=self.location_a.id)
        # same time, different location and speaker
        track_3 = self._track('T3', 0, 1, [self.speaker_2], location_id=self.location_b.id)
        # same speaker, different time
        track_4 = self._track('T4', 5, 1, [self.speaker_2], location_id=self.location_c.id)
        # same time, nothing booked
        track_5 = self._track('T5', 0, 1)
        for track in track_1 | track_2 | track_3 | track_4 | track_5:
            self._check(track, self.env['event.track'])

    def test_location_scoped_to_event(self):
        track_1 = self._track('T1', 0, 1, [self.speaker_1], location_id=self.location_a.id)
        same_location = self._track(
            'Same location', 0, 1, location_id=self.location_a.id, event_id=self.other_event.id)
        same_speaker = self._track(
            'Same speaker', 0, 1, [self.speaker_1], location_id=self.location_b.id,
            event_id=self.other_event.id)
        self._check(same_location, self.env['event.track'])
        self._check(same_speaker, track_1, speaker_names='Speaker 1')
        self._check(track_1, same_speaker, speaker_names='Speaker 1')

    def test_finished_tracks_ignored(self):
        past_start = -24 * 30  # hours: 30 days ago
        track_1 = self._track('Past 1', past_start, 1, [self.speaker_1], location_id=self.location_a.id)
        track_2 = self._track('Past 2', past_start, 1, [self.speaker_1], location_id=self.location_a.id)
        self._check(track_1, self.env['event.track'])
        self._check(track_2, self.env['event.track'])
        self.assertFalse(
            self.env['event.track'].search([('id', 'in', (track_1 | track_2).ids), ('has_conflict', '=', True)]))

    def test_cancelled_and_archived_ignored(self):
        track_1 = self._track('T1', 0, 1, location_id=self.location_a.id)
        track_2 = self._track('T2', 0, 1, location_id=self.location_a.id)
        normal_stage = track_2.stage_id
        track_2.stage_id = self.cancel_stage
        self._check(track_1, self.env['event.track'])
        self._check(track_2, self.env['event.track'])
        track_2.stage_id = normal_stage
        self._check(track_1, track_2, location=True)
        track_2.active = False
        self._check(track_1, self.env['event.track'])

    def test_search_has_conflict(self):
        track_1 = self._track('T1', 0, 1, location_id=self.location_a.id)
        track_2 = self._track('T2', 0.5, 1, location_id=self.location_a.id)
        track_3 = self._track('T3', 5, 1, location_id=self.location_a.id)
        track_4 = self._track('T4', 0, 1, [self.speaker_1])
        track_5 = self._track('T5', 0, 1, [self.speaker_2, self.speaker_1])
        tracks = track_1 | track_2 | track_3 | track_4 | track_5
        self.assertEqual(tracks.filtered_domain([('has_conflict', '=', True)]), track_1 | track_2 | track_4 | track_5)
        self.assertEqual(
            self.env['event.track'].search([('id', 'in', tracks.ids), ('has_conflict', '=', True)]),
            track_1 | track_2 | track_4 | track_5)
        self.assertEqual(
            self.env['event.track'].search([('id', 'in', tracks.ids), ('has_conflict', '=', False)]),
            track_3)

    def test_form_warning(self):
        self._track('T1', 0, 1, [self.speaker_1], location_id=self.location_a.id)
        with Form(self.env['event.track']) as form:
            form.name = 'New talk'
            form.event_id = self.event_0
            form.date = self.start + timedelta(minutes=30)
            form.duration = 1
            form.location_id = self.location_b
            self.assertFalse(form.has_conflict)
            form.location_id = self.location_a
            self.assertTrue(form.has_conflict)
            self.assertTrue(form.has_location_conflict)
            # the location is booked per event
            form.event_id = self.other_event
            self.assertFalse(form.has_conflict)
            with form.speaker_ids.new() as speaker:
                speaker.partner_id = self.speaker_1
            self.assertTrue(form.has_speaker_conflict)
            self.assertEqual(form.conflict_speaker_names, 'Speaker 1')
            # warning only: saving is not blocked
        self.assertTrue(self.env['event.track'].search_count([('name', '=', 'New talk')]))

    def test_action_view_conflicting_tracks(self):
        track_1 = self._track('T1', 0, 1, location_id=self.location_a.id)
        track_2 = self._track('T2', 0.5, 1, location_id=self.location_a.id)
        action = track_1.action_view_conflicting_tracks()
        self.assertEqual(self.env['event.track'].search(action['domain']), track_1 | track_2)
        self.assertFalse(action['context']['create'])

    def _get_agenda_grid(self):
        with MockRequest(self.env):
            values = EventTrackController()._prepare_calendar_values(self.event_0)
        self.assertEqual(len(values['days']), 1)
        day = values['days'][0]
        return values['agenda_grid_by_day'][day], list(values['time_slots'][day])

    def _assert_grid_aligned(self, grid, time_slots):
        """ Each row must fill exactly the columns of the header, counting the
        cells spanning from the rows above: otherwise the table is shifted. """
        self.assertEqual(sum(colspan for _location, colspan in grid['columns']), grid['column_count'])
        covered = [0] * len(time_slots)  # columns covered by cells of the rows above
        for row, time_slot in enumerate(time_slots):
            cells = grid['cells'][time_slot]
            self.assertEqual(sum(cell['colspan'] for cell in cells) + covered[row], grid['column_count'],
                             f'row {time_slot} is not aligned with the header')
            for cell in cells:
                for next_row in range(row + 1, row + cell['rowspan']):
                    covered[next_row] += cell['colspan']

    def _grid_tracks(self, grid):
        return {
            cell['track']: (time_slot, cell['rowspan'], cell['colspan'])
            for time_slot, cells in grid['cells'].items() for cell in cells if cell['track']
        }

    def test_agenda_grid_double_booked_location(self):
        """ Overlapping tracks in a location are displayed side by side in
        the columns of that location, without shifting the other ones. """
        self.event_0.date_tz = 'UTC'
        common = {'is_published': True}
        track_1 = self._track('T1', 0, 1, location_id=self.location_a.id, **common)
        track_2 = self._track('T2', 0.5, 1, location_id=self.location_a.id, **common)
        track_3 = self._track('T3', 0.5, 0.5, location_id=self.location_a.id, **common)
        track_4 = self._track('T4', 0, 2, location_id=self.location_b.id, **common)
        # back to back in location A: reuses the first column
        track_5 = self._track('T5', 1, 1, location_id=self.location_a.id, **common)
        grid, time_slots = self._get_agenda_grid()

        self.assertEqual(grid['columns'], [(self.location_a, 3), (self.location_b, 1)])
        self.assertEqual(grid['column_count'], 4)
        self._assert_grid_aligned(grid, time_slots)
        cells = self._grid_tracks(grid)
        self.assertEqual(set(cells), {track_1, track_2, track_3, track_4, track_5})
        self.assertEqual(cells[track_1][1:], (4, 1))
        self.assertEqual(cells[track_4][1:], (8, 1))
        # same column for T1 and T5: the first one of the row in both cases
        self.assertEqual(grid['cells'][cells[track_1][0]][0]['track'], track_1)
        self.assertEqual(grid['cells'][cells[track_5][0]][0]['track'], track_5)

    def test_agenda_grid_without_location(self):
        """ A track without location spans all the columns when they are free,
        and gets its own column when it overlaps another track. """
        self.event_0.date_tz = 'UTC'
        common = {'is_published': True}
        self._track('T1', 0, 1, location_id=self.location_a.id, **common)
        self._track('T2', 0, 1, location_id=self.location_b.id, **common)
        plenary = self._track('Plenary', 1, 1, **common)
        overlapping = self._track('Overlapping', 0.5, 1, **common)
        grid, time_slots = self._get_agenda_grid()

        self.assertEqual(grid['columns'], [(self.location_a, 1), (self.location_b, 1), (False, 1)])
        self._assert_grid_aligned(grid, time_slots)
        cells = self._grid_tracks(grid)
        self.assertEqual(cells[overlapping][1:], (4, 1))
        # the locations are free: the plenary spans them, next to the track of the extra column
        self.assertEqual(cells[plenary][1:], (4, 2))

        lunch = self._track('Lunch', 3, 1, **common)
        grid, time_slots = self._get_agenda_grid()
        self._assert_grid_aligned(grid, time_slots)
        # nothing in the extra column either: the lunch spans all the columns
        self.assertEqual(self._grid_tracks(grid)[lunch][1:], (4, 3))
