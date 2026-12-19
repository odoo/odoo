"""Fixed-source correction dialogs retain original actor source checks."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError


class CargoTallyCorrection(models.TransientModel):
    _name = 'mg.cargo.tally.correction'
    _description = 'Correct a Filed Cargo Tally'
    _check_company_auto = True

    tally_id = fields.Many2one('mg.cargo.tally', required=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='tally_id.company_id', store=True, readonly=True)
    reason = fields.Text(required=True)

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if 'company_id' in values or 'default_company_id' in self.env.context:
                raise AccessError(_('Correction company is determined by its cargo source.'))
            source = values.get('tally_id', self.env.context.get('default_tally_id'))
            if source:
                self.env['mg.cargo.tally'].browse(source).check_access('write')
        return super().create(vals_list)

    def write(self, vals):
        if 'tally_id' in vals:
            self.env['mg.cargo.tally'].browse(vals['tally_id']).check_access('write')
        if 'company_id' in vals:
            raise AccessError(_('Correction company is determined by its cargo source.'))
        return super().write(vals)

    def action_create(self):
        self.ensure_one()
        self.check_access('write')
        self.tally_id.check_access('write')
        return self.tally_id.action_create_correction(self.reason)


class CargoSurveyCorrection(models.TransientModel):
    _name = 'mg.cargo.survey.correction'
    _description = 'Correct a Filed Cargo Survey'
    _check_company_auto = True

    survey_id = fields.Many2one('mg.cargo.survey', required=True, ondelete='cascade', check_company=True)
    company_id = fields.Many2one(related='survey_id.company_id', store=True, readonly=True)
    reason = fields.Text(required=True)

    @api.model_create_multi
    def create(self, vals_list):
        for values in vals_list:
            if 'company_id' in values or 'default_company_id' in self.env.context:
                raise AccessError(_('Correction company is determined by its cargo source.'))
            source = values.get('survey_id', self.env.context.get('default_survey_id'))
            if source:
                self.env['mg.cargo.survey'].browse(source).check_access('write')
        return super().create(vals_list)

    def write(self, vals):
        if 'survey_id' in vals:
            self.env['mg.cargo.survey'].browse(vals['survey_id']).check_access('write')
        if 'company_id' in vals:
            raise AccessError(_('Correction company is determined by its cargo source.'))
        return super().write(vals)

    def action_create(self):
        self.ensure_one()
        self.check_access('write')
        self.survey_id.check_access('write')
        return self.survey_id.action_create_correction(self.reason)
