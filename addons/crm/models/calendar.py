# -*- coding: utf-8 -*-
# Part of Odoo. See LICENSE file for full copyright and licensing details.

from odoo import api, fields, models


class CalendarEvent(models.Model):
    _inherit = 'calendar.event'

    @api.model
    def default_get(self, fields):
        if self.env.context.get('default_opportunity_id'):
            self = self.with_context(
                default_res_model_id=self.env.ref('crm.model_crm_lead').id,
                default_res_id=self.env.context['default_opportunity_id']
            )
        defaults = super(CalendarEvent, self).default_get(fields)

        # sync res_model / res_id to opportunity id (aka creating meeting from lead chatter)
        if 'opportunity_id' not in defaults:
            if self._is_crm_lead(defaults, self.env.context):
                defaults['opportunity_id'] = defaults.get('res_id', False) or self.env.context.get('default_res_id', False)

        return defaults

    opportunity_id = fields.Many2one(
        'crm.lead', 'Opportunity', ui_domain="[('type', '=', 'opportunity')]",
        compute='_compute_opportunity_id', inverse='_inverse_opportunity_id',
        readonly=False, store=True, index=True, ondelete='set null')

    @api.depends('res_model', 'res_id')
    def _compute_opportunity_id(self):
        """ Keep the opportunity in sync with the linked document, so that a lead
        set through the generic 'Linked to' field is also shown on the lead. """
        lead_ids = {event.res_id for event in self if event.res_model == 'crm.lead' and event.res_id}
        existing_lead_ids = set(self.env['crm.lead'].browse(lead_ids).exists().ids)
        for event in self:
            if event.res_model == 'crm.lead' and event.res_id in existing_lead_ids:
                event.opportunity_id = event.res_id
            else:
                event.opportunity_id = False

    def _inverse_opportunity_id(self):
        lead_model_id = self.env['ir.model']._get_id('crm.lead')
        for event in self:
            # keep links to other records, e.g. the sales order of a paid booking
            if event.res_model and event.res_model != 'crm.lead':
                continue
            lead = event.opportunity_id
            if (event.res_model or False, event.res_id or False) != ('crm.lead' if lead else False, lead.id):
                event.write({
                    'res_model_id': lead_model_id if lead else False,
                    'res_id': lead.id,
                })

    def _compute_is_highlighted(self):
        super(CalendarEvent, self)._compute_is_highlighted()
        if self.env.context.get('active_model') == 'crm.lead':
            opportunity_id = self.env.context.get('active_id')
            for event in self:
                if event.opportunity_id.id == opportunity_id:
                    event.is_highlighted = True

    @api.model_create_multi
    def create(self, vals_list):
        events = super().create(vals_list)
        for event in events:
            if event.opportunity_id and not event.meeting_activity_ids:
                event.opportunity_id.log_meeting(event)
        return events

    def _is_crm_lead(self, defaults, ctx=None):
        """
            This method checks if the concerned model is a CRM lead.
            The information is not always in the defaults values,
            this is why it is necessary to check the context too.
        """
        res_model = defaults.get('res_model', False) or ctx and ctx.get('default_res_model')
        res_model_id = defaults.get('res_model_id', False) or ctx and ctx.get('default_res_model_id')

        return res_model and res_model == 'crm.lead' or res_model_id and self.env['ir.model'].sudo().browse(res_model_id).model == 'crm.lead'
