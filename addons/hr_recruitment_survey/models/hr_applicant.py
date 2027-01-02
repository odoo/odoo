# Part of Odoo. See LICENSE file for full copyright and licensing details.

from datetime import timedelta, datetime

from odoo import api, fields, models
from odoo.fields import Domain


class HrApplicant(models.Model):
    _inherit = "hr.applicant"

    survey_id = fields.Many2one('survey.survey', related='job_id.survey_id', string="Survey", readonly=True)
    response_ids = fields.One2many('survey.user_input', 'applicant_id', string="Responses")

    def _expire_survey_user_inputs(self):
        self.env['survey.user_input'].search([
            Domain('applicant_id', 'in', self.ids),
            Domain('state', 'in', ['new', 'in_progress']),
        ]).sudo().write({'deadline': datetime.now()})

    def write(self, vals):
        stage = self.env['hr.recruitment.stage'].browse(vals.get('stage_id'))
        if stage.hired_stage:
            self._expire_survey_user_inputs()
        return super().write(vals)

    @api.ondelete(at_uninstall=False)
    def _unlink_cancel_user_inputs(self):
        self._expire_survey_user_inputs()

    def action_archive(self):
        res = super().action_archive()
        self._expire_survey_user_inputs()
        return res

    def action_print_survey(self):
        """ If response is available then print this response otherwise print survey form (print template of the survey) """
        self.ensure_one()
        sorted_interviews = self.response_ids.sorted(lambda i: i.create_date, reverse=True)
        if not sorted_interviews:
            action = self.survey_id.action_print_survey()
            action['target'] = 'new'
            return action

        if len(sorted_interviews.survey_id) > 1:
            return {
                'type': 'ir.actions.act_window',
                'name': self.env._("Interviews"),
                'res_model': 'survey.user_input',
                'view_mode': 'list,form',
                'domain': [('applicant_id', '=', self.id)],
                'context': {'create': False},
            }

        survey = sorted_interviews.survey_id
        answered_interviews = sorted_interviews.filtered(lambda i: i.state == 'done')
        action = survey.action_print_survey(answer=(answered_interviews or sorted_interviews)[0])
        action['target'] = 'new'
        return action

    def action_send_survey(self):
        template = self.env.ref('hr_recruitment_survey.mail_template_applicant_interview_invite', raise_if_not_found=False)

        applicant_partner_ids = self.env['res.partner']

        # If an applicant does not already have an associated partner, search for it, or create it.
        self.sudo()._find_or_create_partner()
        for applicant in self:
            applicant_partner_ids += applicant.partner_id

        local_context = dict(
            default_applicant_ids=self.ids,
            default_survey_id=False,
            default_partner_ids=applicant_partner_ids.ids,
            default_use_template=bool(template),
            default_template_id=template and template.id or False,
            default_deadline=fields.Datetime.now() + timedelta(days=15),
            hide_mail_template_management_options=True,
            dialog_size='large',
        )

        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Send interviews"),
            'view_mode': 'form',
            'res_model': 'hr.recruitment.survey.invite',
            'target': 'new',
            'context': local_context,
        }
