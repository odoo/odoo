# Part of Odoo. See LICENSE file for full copyright and licensing details.

from ast import literal_eval

from odoo.tests import Form, TransactionCase, tagged


@tagged('-at_install', 'post_install')
class TestOnsite(TransactionCase):
    def test_onsite_employee_registration(self):
        employee = self.env['hr.employee'].create({
            'name': 'Test Employee',
        })
        # We create this event to check that only events with employees registered are proposed in the resume line form view
        unrelated_event = self.env['event.event'].create({
            'name': 'Test Event',
        })

        # Before creating an onsite event for the employee, no event matches the event_id ui_domain
        event_domain = [('registration_ids', 'any', [('partner_id.employee_ids', '=', employee.id)])]
        self.assertEqual(self.env['event.event'].name_search('', domain=event_domain), [])

        # Creating an event from the resume line form context registers the employee automatically
        with Form(self.env['event.event'].with_context(
            hr_event_add_employee=True,
            default_employee_id=employee.id,
        )) as event_form:
            event_form.name = 'Event1'
        onsite_event = event_form.save()

        self.assertEqual(onsite_event.registration_ids.partner_id, employee.work_contact_id)
        proposed_events = self.env['event.event'].search(event_domain)
        self.assertEqual(proposed_events, onsite_event)
        self.assertNotIn(unrelated_event, proposed_events)

        # Add an onsite training resume line on the employee form
        training_type = self.env.ref('hr.resume_type_training')
        education_type = self.env.ref('hr.resume_type_education')
        with Form(employee) as emp_form:
            with emp_form.resume_line_ids.new() as resume_line:
                resume_line.line_type_id = training_type
                resume_line.course_type = 'onsite'
                resume_line.event_id = onsite_event
                self.assertEqual(resume_line.name, 'Event1')

                # Switching away from Training and back still allows selecting Event1
                resume_line.line_type_id = education_type
                resume_line.line_type_id = training_type
                resume_line.course_type = 'onsite'
                resume_line.event_id = onsite_event

        self.assertEqual(len(employee.resume_line_ids), 1)
        resume_line = employee.resume_line_ids
        self.assertEqual(resume_line.name, 'Event1')
        self.assertEqual(resume_line.event_id, onsite_event)
        self.assertEqual(resume_line.course_type, 'onsite')
        self.assertEqual(resume_line.color, '#714a66')

    def test_onsite_event_created_from_action(self):
        """ Ensure that an onsite event created from the Onsite action is visible in its kanban view. """
        # The current user needs an employee, as the action does not give any in its context
        employee = self.env.user.employee_id or self.env['hr.employee'].create({
            'name': 'Onsite Action Employee',
            'user_id': self.env.user.id,
        })
        event = self.env['event.event'].with_context(hr_event_add_employee=True).create({
            'name': 'Onsite Action Event',
        })
        self.assertEqual(
            event.registration_ids.partner_id, employee.work_contact_id,
            "The employee of the current user should be registered to the new event",
        )
        # The kanban of the action only shows the events having an employee registered
        onsite_action = self.env.ref('hr_event.event_training_onsite_action')
        self.assertIn(
            event, self.env['event.event'].search(literal_eval(onsite_action.domain)),
            "The new event should appear in the onsite kanban view",
        )
