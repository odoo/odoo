# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import models
from odoo.exceptions import UserError


class HrApplicant(models.Model):
    _inherit = 'hr.applicant'

    def get_base_url(self):
        # The applicant only has a company, the job holds the website
        if self.job_id:
            return self.job_id.get_base_url()
        return super().get_base_url()

    def website_form_input_filter(self, request, values):
        if 'partner_id' in values:
            values.pop('email_from', None)
            values.pop('partner_phone', None)
        for fname in ('email_from', 'partner_phone'):
            val = values.get(fname)
            if not isinstance(val, str):
                continue
            field = self._fields[fname]
            if field.size and len(val) > field.size:
                raise UserError(self.env._(
                    "The value for %(field)s cannot exceed %(size)s characters.",
                    field=field._description_string(self.env),
                    size=field.size,
                ))
        if values.get('job_id'):
            job = self.env['hr.job'].browse(values.get('job_id'))
            if not job.sudo().active:
                raise UserError(self.env._("The job opportunity has been closed."))
            stage = self.env['hr.recruitment.stage'].sudo().search([
                ('fold', '=', False),
                '|', ('job_ids', '=', False), ('job_ids', '=', values['job_id']),
            ], order='sequence asc', limit=1)
            if stage:
                values['stage_id'] = stage.id
        return values
