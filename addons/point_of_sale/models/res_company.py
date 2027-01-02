from odoo import api, models, fields, _
from odoo.exceptions import ValidationError
from odoo.fields import Domain


class ResCompany(models.Model):
    _name = 'res.company'
    _inherit = ['res.company', 'pos.load.mixin']

    point_of_sale_use_ticket_qr_code = fields.Boolean(
        string='Self-service invoicing',
        default=True,
        help="Print information on the receipt to allow the customer to easily access the invoice anytime, from Odoo's portal.")
    point_of_sale_ticket_unique_code = fields.Boolean(
        string='Generate a code on ticket',
        help="Add a 5-digit code on the receipt to allow the user to request the invoice for an order on the portal.")
    point_of_sale_ticket_portal_url_display_mode = fields.Selection([
            ('qr_code', 'QR code'),
            ('url', 'URL'),
            ('qr_code_and_url', 'QR code + URL'),
        ], default='qr_code_and_url',
        string='Print',
        help="Choose how the URL to the portal will be print on the receipt.",
        required=True)
    receipt_address = fields.Char(compute="_get_receipt_address", store=False)

    @api.depends('street', 'city', 'state_id', 'zip')
    def _get_receipt_address(self):
        for record in self:
            record.receipt_address = ", ".join(filter(None, [record.street, record.city, record.state_id.code, record.zip]))

    @api.model
    def _load_pos_data_domain(self, data):
        return [('id', '=', data['pos.config'].company_id.id)]

    @api.model
    def _load_pos_data_fields(self, config):
        return [
            'id', 'currency_id', 'email', 'website', 'vat', 'additional_identifiers', 'name', 'phone', 'partner_id',
            'country_id', 'state_id', 'tax_calculation_rounding_method', 'nomenclature_id', 'point_of_sale_use_ticket_qr_code',
            'point_of_sale_ticket_unique_code', 'point_of_sale_ticket_portal_url_display_mode', 'street', 'city', 'zip',
            'account_fiscal_country_id', 'street2',
        ]

    def _is_pos_self_invoicing_allowed(self):
        """Return whether customers can invoice their own orders from the portal."""
        self.ensure_one()
        return self.account_fiscal_country_id.code not in ('AR', 'PE')

    def write(self, vals):
        if 'nomenclature_id' not in vals:
            return super().write(vals)
        old_nomenclatures = {company: company.nomenclature_id for company in self}
        res = super().write(vals)
        # the fallback nomenclature must differ from the main one: swap them
        for company, old_nomenclature in old_nomenclatures.items():
            if not company.nomenclature_id or company.nomenclature_id == old_nomenclature:
                continue
            self.env['pos.config'].sudo().search([
                ('company_id', '=', company.id),
                ('fallback_nomenclature_id', '=', company.nomenclature_id.id),
            ]).fallback_nomenclature_id = old_nomenclature
        return res

    @api.constrains('fiscalyear_lock_date', 'tax_lock_date', 'sale_lock_date', 'hard_lock_date')
    def validate_lock_dates(self):
        """ This constrains makes it impossible to change the relevant lock dates if
        some open POS session would violate them. Without that, these POS sessions
        could not be closed (since the closing entries violate the lock dates).
        """
        pos_session_model = self.env['pos.session'].sudo()
        for record in self:
            record = record.with_context(ignore_exceptions=True)
            fiscal_lock_date = max(record.user_fiscalyear_lock_date, record.user_hard_lock_date)
            sessions_in_period = pos_session_model.search(
                Domain("company_id", "child_of", record.id)
                & Domain("state", "!=", "closed")
                & Domain.OR((
                    Domain("start_at", "<=", fiscal_lock_date),
                    Domain("start_at", "<=", record.user_tax_lock_date),
                    # The `config_id.journal_id.type` is either 'sale' or 'misc'
                    Domain("config_id.journal_id.type", "=", 'sale')
                        & Domain("start_at", "<=", record.user_sale_lock_date),
                ))
            )
            if sessions_in_period:
                sessions_str = ', '.join(sessions_in_period.mapped('name'))
                raise ValidationError(_("Please close all the point of sale sessions in this period before closing it. Open sessions are: %s ", sessions_str))
