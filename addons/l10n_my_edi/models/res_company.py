# Part of Odoo. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class ResCompany(models.Model):
    _inherit = 'res.company'

    # ------------------
    # Fields declaration
    # ------------------

    l10n_my_edi_is_branch = fields.Boolean(
        compute="_compute_l10n_my_edi_is_branch",
        export_string_translation=False,
    )
    l10n_my_edi_proxy_user_id = fields.Many2one(
        comodel_name="account_edi_proxy_client.user",
        compute="_compute_l10n_my_edi_proxy_user_id",
        recursive=True,
    )
    l10n_my_identification_type = fields.Selection(related='partner_id.l10n_my_identification_type', readonly=False)
    l10n_my_identification_number = fields.Char(related='partner_id.l10n_my_identification_number', readonly=False)
    l10n_my_identification_number_placeholder = fields.Char(compute="_compute_l10n_my_identification_number_placeholder")
    l10n_my_edi_industrial_classification = fields.Many2one(related='partner_id.l10n_my_edi_industrial_classification', readonly=False)
    l10n_my_edi_is_sole_proprietor = fields.Boolean()
    l10n_my_edi_mode = fields.Selection(
        selection=[
            ('test', 'Pre-Production'),
            ('prod', 'Production'),
        ],
        # Nothing will happen until the user register, so it can be set by default.
        default="test",
    )
    l10n_my_edi_default_import_journal_id = fields.Many2one(
        comodel_name="account.journal",
        ui_domain="[('type', '=', 'purchase')]",
        string="Default import journal",
        help="The journal on which invoices imported from MyInvois will be booked. Leave empty to use the default purchase journal.",
    )
    l10n_my_edi_received_sync_date = fields.Date(
        string="Sync Received E-Invoices From",
        help="The next sync lists the e-invoices received on MyInvois from this date. Leave empty to stop the daily sync.",
    )
    l10n_my_edi_received_sync_page = fields.Integer(
        compute='_compute_l10n_my_edi_received_sync_page',
        store=True,
        readonly=False,
        export_string_translation=False,
    )

    # --------------------------------
    # Compute, inverse, search methods
    # --------------------------------

    @api.depends('account_fiscal_country_id', 'vat', 'l10n_my_identification_number', 'parent_id')
    def _compute_l10n_my_edi_is_branch(self):
        """ A company is considered a branch if it shares the same country, VAT, and identification number
        as its parent. Branches use the parent company's proxy user instead of registering their own.
        """
        for company in self:
            company.l10n_my_edi_is_branch = (
                company.account_fiscal_country_id.code == 'MY'
                and company.parent_id.account_fiscal_country_id.code == 'MY'
                and company.vat == company.parent_id.vat
                and company.l10n_my_identification_number == company.parent_id.l10n_my_identification_number
            )

    @api.depends("account_edi_proxy_client_ids", 'l10n_my_edi_mode',
                 'l10n_my_edi_is_branch', 'parent_id.l10n_my_edi_proxy_user_id')
    def _compute_l10n_my_edi_proxy_user_id(self):
        """ Each company is expected to have at most one proxy user for malaysia for each mode.
        Branches inherit the proxy user from the parent company.
        """
        for company in self:
            if company.l10n_my_edi_is_branch:
                company.l10n_my_edi_proxy_user_id = company.parent_id.l10n_my_edi_proxy_user_id
            else:
                company.l10n_my_edi_proxy_user_id = company.account_edi_proxy_client_ids.filtered(
                    lambda u: u.proxy_type == 'l10n_my_edi' and u.edi_mode == company.l10n_my_edi_mode
                )[:1]

    @api.depends('l10n_my_identification_type')
    def _compute_l10n_my_identification_number_placeholder(self):
        """ Computes a dynamic placeholder that depends on the selected type to help the user inputs their data.
        The placeholders have been taken from the MyInvois doc.
        """
        for company in self:
            placeholder = 'N/A'
            if company.l10n_my_identification_type == 'NRIC':
                placeholder = '830503114923'
            elif company.l10n_my_identification_type == 'BRN':
                placeholder = '202201234565'
            elif company.l10n_my_identification_type == 'PASSPORT':
                placeholder = 'A00000000'
            elif company.l10n_my_identification_type == 'ARMY':
                placeholder = '830805134983'
            company.l10n_my_identification_number_placeholder = placeholder

    @api.depends('l10n_my_edi_received_sync_date')
    def _compute_l10n_my_edi_received_sync_page(self):
        self.l10n_my_edi_received_sync_page = 1

    @api.constrains('l10n_my_edi_received_sync_date')
    def _check_l10n_my_edi_received_sync_date(self):
        today = fields.Date.context_today(self.with_context(tz='Asia/Kuala_Lumpur'))
        for company in self:
            if company.l10n_my_edi_received_sync_date and not today - relativedelta(years=2) <= company.l10n_my_edi_received_sync_date <= today:
                raise ValidationError(self.env._("E-invoices can only be synced from a date in the last 2 years."))

    # ----------------
    # Business methods
    # ----------------

    def _l10n_my_edi_create_proxy_user(self):
        """ This method will create a new proxy user for the current company based on the selected mode, if no users already exists. """
        self.ensure_one()
        if self.l10n_my_edi_is_branch:
            raise UserError(self.env._(
                "This company is a branch. E-invoicing registration is managed by the parent company."
            ))
        if not self.l10n_my_edi_proxy_user_id:
            self.env['account_edi_proxy_client.user']._register_proxy_user(self, 'l10n_my_edi', self.l10n_my_edi_mode)

    def _l10n_my_edi_enabled(self):
        self.ensure_one()
        return bool(self.sudo().l10n_my_edi_proxy_user_id)
