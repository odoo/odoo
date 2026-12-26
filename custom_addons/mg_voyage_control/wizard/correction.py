from odoo import api,fields,models,_
from odoo.exceptions import ValidationError


class Correction(models.TransientModel):
    _name='mg.voyage.report.correction'
    _description='Correct a Filed Vessel Report'
    report_id=fields.Many2one('mg.voyage.noon.report',required=True,ondelete='cascade')
    company_id=fields.Many2one(related='report_id.company_id',store=True,readonly=True)
    reason=fields.Text(required=True)
    @api.model_create_multi
    def create(self,vals_list):
        for vals in vals_list:
            ref=vals.get('report_id',self.env.context.get('default_report_id'))
            if ref:self.env['mg.voyage.noon.report'].browse(ref).check_access('write')
        return super().create(vals_list)
    def action_create(self):
        self.ensure_one();self.check_access('write');self.report_id.check_access('write')
        return self.report_id.action_create_correction(self.reason)


class Plan(models.TransientModel):
    _name='mg.voyage.plan.capture'
    _description='Capture an Approved Voyage Planning Basis'
    voyage_id=fields.Many2one('mg.voyage',required=True,ondelete='cascade')
    company_id=fields.Many2one(related='voyage_id.company_id',store=True,readonly=True)
    estimate_id=fields.Many2one('mg.voyage.estimate',required=True,ondelete='restrict')
    kind=fields.Selection([('budget','Planning Baseline'),('forecast','Forecast')],required=True,default='forecast')
    reason=fields.Text(required=True)
    @api.model_create_multi
    def create(self,vals_list):
        for vals in vals_list:
            ref=vals.get('voyage_id',self.env.context.get('default_voyage_id'))
            if ref:self.env['mg.voyage'].browse(ref).check_access('write')
            ref=vals.get('estimate_id',self.env.context.get('default_estimate_id'))
            if ref:self.env['mg.voyage.estimate'].browse(ref).check_access('read')
        return super().create(vals_list)
    def action_create(self):
        self.ensure_one();self.check_access('write');self.voyage_id.check_access('write')
        if self.kind=='budget':return self.voyage_id.action_capture_budget(self.estimate_id.id,self.reason)
        return self.voyage_id.action_capture_forecast(self.estimate_id.id,self.reason)
