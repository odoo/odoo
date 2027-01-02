from odoo import api, fields, models, _
from odoo.exceptions import AccessError


class Company(models.Model):
    _inherit = 'res.company'

    mg_approval_exposure_revision = fields.Integer(default=0, readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if values.get('mg_approval_exposure_revision'):
                raise AccessError(_('Approval synchronization revisions are server-controlled.'))
            values['mg_approval_exposure_revision'] = 0
        return super().create(vals_list)

    def write(self, values):
        if 'mg_approval_exposure_revision' in values:
            raise AccessError(_('Approval synchronization revisions are server-controlled.'))
        return super().write(values)

    def _mg_lock_approval_exposure(self):
        self.check_access('read')
        if not self.env.su and any(company not in self.env.companies for company in self):
            raise AccessError(_('Approval exposure is limited to enabled companies.'))
        self.lock_for_update()
        for company in self:
            # Narrow technical elevation: no financial/company-policy write.
            # Updating the locked common row forces stale repeatable-read
            # transactions to retry before aggregating new submission exposure.
            super(Company, company.sudo()).write({
                'mg_approval_exposure_revision': company.mg_approval_exposure_revision + 1})

        self.flush_recordset(['mg_approval_exposure_revision'])
