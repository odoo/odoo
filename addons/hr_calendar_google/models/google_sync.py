from datetime import datetime, date

from odoo import models
from odoo.addons.google_calendar.utils.google_event import GoogleEvent


class GoogleEventSync(models.AbstractModel):
    _inherit = 'google.event.sync'

    def _pre_process_google_events(self, gevents):
        """ Update Employee locations based on Google events. """
        super()._pre_process_google_events(gevents)
        working_location_gevents = [e for e in gevents if e.eventType == 'workingLocation']
        if working_location_gevents:
            self._sync_employee_locations(working_location_gevents, self.env.user)

    def _get_skipped_google_events(self, gevents):
        """ Filter out workingLocation events so they don't become Calendar Events. """
        ignored_gevents = [e for e in gevents if e.eventType == 'workingLocation']
        return super()._get_skipped_google_events(gevents) + GoogleEvent(ignored_gevents)

    def _get_location_data(self, gevent):
        """ Extract (Odoo Type, Name) from Google event. """
        props = gevent.workingLocationProperties
        if props.get('type') == 'customLocation':
            return 'other', props['customLocation'].get('label', 'Custom')  # names are not translatable
        if props.get('type') == 'homeOffice':
            return 'home', self._get_default_location_name('hr.home_work_location') or self.env._('Home')
        if props.get('type') == 'officeLocation':
            default_name = self._get_default_location_name('hr.home_work_office') or self.env._('Office')
            return 'office', props['officeLocation'].get('label', default_name)
        return None, None

    def _get_default_location_name(self, xml_id):
        """ Return the name of a default work location, which is the same in all languages. """
        location = self.env.ref(xml_id, raise_if_not_found=False)
        return location and location.sudo().name

    def _sync_employee_locations(self, gevents, user):
        """ Create missing locations and update the employee record. """
        # 1. Create a map with the gevents by location and a map with the location name by their type.
        gevents_by_location_data = {}
        for e in gevents:
            location_data = self._get_location_data(e)
            if location_data[1]:
                gevents_by_location_data.setdefault(location_data, []).append(e)
        existing = self.env['hr.work.location'].search([('name', 'in', [loc[1] for loc in gevents_by_location_data])])
        work_location_by_location_data = {(loc.location_type, loc.name): loc for loc in existing}

        # 2. List working locations to be created, create them and update the location map.
        to_create = []
        for location_data in gevents_by_location_data:
            if location_data not in work_location_by_location_data:
                location_type, name = location_data
                to_create.append({'name': name, 'location_type': location_type})
        if to_create:
            new_recs = self.env['hr.work.location'].sudo().create(to_create)
            work_location_by_location_data.update({(rec.location_type, rec.name): rec for rec in new_recs})

        # 3. Map the working locations updates.
        updates = {}
        days = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
        for location_data, evs in gevents_by_location_data.items():
            if location_data in work_location_by_location_data:
                loc_id = work_location_by_location_data[location_data].id
                for e in evs:
                    dt_str = e.start.get('date') or e.start.get('dateTime')
                    if dt_str:
                        dt = datetime.fromisoformat(dt_str).date() if 'T' in dt_str else date.fromisoformat(dt_str)
                        updates[f"{days[dt.weekday()]}_location_id"] = loc_id

        # 4. Write the working location updates in the employee record.
        if updates and user.employee_id:
            user.employee_id.sudo().write(updates)
