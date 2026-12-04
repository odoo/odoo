"""Finite ID-only whole-source scopes intersect native CRM and Sales access."""
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class Users(models.Model):
    _inherit = 'res.users'

    def _mg_charter_scope_domain(self, scope):
        self.ensure_one()
        if (not self.has_group('mg_maritime_security.group_vessel_restricted')
                or self.has_group('mg_maritime_security.group_fleet_wide')):
            return Domain.TRUE
        allowed = self.mg_allowed_vessel_ids.ids
        all_assets = Domain('active', 'in', [True, False])
        complete = (Domain('vessel_ids', 'any!', all_assets)
            & Domain('vessel_ids', 'not any!', all_assets & Domain('id', 'not in', allowed)))
        empty = (Domain('vessel_ids', '=', False) & Domain('state', 'in', ['draft', 'rejected'])
                 & Domain('create_uid', '=', self.id))
        lead_own = (Domain('mg_vessel_ids', '=', False)
            | Domain('mg_vessel_ids', 'not any!', all_assets & Domain('id', 'not in', allowed)))
        # any! is restricted to fixed relationship existence metadata. Ordinary
        # any would silently remove hidden vessel B from a shared A+B source.
        fixture_base = ((complete | empty)
            & (Domain('agreement_id', '=', False) | Domain('agreement_id', 'any!', self._mg_agreement_scope_domain('agreement')))
            & (Domain('lead_id', '=', False) | Domain('lead_id', 'any!', lead_own)))
        lead = lead_own & Domain('mg_charter_fixture_ids', 'not any!', ~fixture_base)
        fixture = fixture_base & (Domain('lead_id', '=', False) | Domain('lead_id', 'any!', lead))
        sale = ((Domain('mg_charter_fixture_id', '=', False) | Domain('mg_charter_fixture_id', 'any!', fixture))
            & (Domain('opportunity_id', '=', False) | Domain('opportunity_id', 'any!', lead)))
        request = (Domain('mg_charter_fixture_id', '=', False)
                   | Domain('mg_charter_fixture_id', 'any!', fixture))
        if scope == 'fixture': return fixture
        if scope == 'lead': return lead
        if scope == 'sale': return sale
        if scope == 'sale_line': return Domain('order_id', 'any!', sale)
        if scope == 'request': return request
        if scope == 'decision': return Domain('request_id', 'any!', request)
        raise ValueError('Unsupported commercial scope')


class ApprovalRequest(models.Model):
    _inherit = 'mg.approval.request'
    mg_charter_fixture_id = fields.Many2one('mg.charter.fixture', readonly=True,
        copy=False, check_company=True, ondelete='restrict', index=True)

    @api.model
    def _capture(self, source, values):
        return super()._capture(source, dict(values,
            mg_charter_fixture_id=source.id if source._name == 'mg.charter.fixture' else False))

    @api.constrains('source_model', 'source_id', 'mg_charter_fixture_id')
    def _check_fixture_source(self):
        for request in self:
            if ((request.source_model == 'mg.charter.fixture' and request.mg_charter_fixture_id.id != request.source_id)
                    or (request.source_model != 'mg.charter.fixture' and request.mg_charter_fixture_id)):
                raise ValidationError(_('Commercial approval history must bind to its actual fixture source.'))
