from odoo import api, fields, models

MAX_AMOUNT_MPP = 15000


class AccountMove(models.Model):
    _inherit = 'account.move'

    l10n_pl_vat_b_spv = fields.Boolean(
        string='B_SPV',
        help="Transfer of a single-purpose voucher effected by a taxable person acting on his/its own behalf",
    )
    l10n_pl_vat_b_spv_dostawa = fields.Boolean(
        string='B_SPV_Dostawa',
        help="Supply of goods and/or services covered by a single-purpose voucher to a taxpayer",
    )
    l10n_pl_vat_b_mpv_prowizja = fields.Boolean(
        string='B_MPV_Prowizja',
        help="Supply of agency and other services pertaining to the transfer of a single-purpose voucher",
    )
    l10n_pl_mpp = fields.Selection(
        selection=[('mpp', 'MPP'), ('no_mpp', 'No MPP')],
        compute='_compute_l10n_pl_mpp',
        store=True, readonly=False, copy=False,
    )
    l10n_pl_show_mpp = fields.Boolean(
        compute='_compute_l10n_pl_show_mpp',
    )
    l10n_pl_show_mpp_warning = fields.Boolean(
        compute='_compute_l10n_pl_show_mpp_warning',
    )

    @api.depends(
        'l10n_pl_show_mpp',
        'commercial_partner_id.is_company',
        'invoice_line_ids.price_total',
        'invoice_line_ids.product_id.l10n_pl_split_payment',
    )
    def _compute_l10n_pl_mpp(self):
        for move in self:
            move.l10n_pl_mpp = 'mpp' if move._l10n_pl_is_mpp_mandatory() else 'no_mpp'

    def _l10n_pl_is_mpp_mandatory(self):
        """
        The field MPP is mandatory if those 3 conditions are satisfied:
            * The transaction is B2B
            * The gross total exceeds PLN 15,000 (=MAX_AMOUNT_MPP)
            * The invoice includes at least one 'split_payment' product
        """
        self.ensure_one()

        return (
            self.l10n_pl_show_mpp and
            self.commercial_partner_id.is_company and
            sum(self.invoice_line_ids.mapped('price_total')) > MAX_AMOUNT_MPP and
            any(
                line.product_id.l10n_pl_split_payment
                for line in self.invoice_line_ids
            )
        )

    @api.depends('fiscal_position_id.is_domestic', 'currency_id')
    def _compute_l10n_pl_show_mpp(self):
        """
        The MPP field is shown when:
            * The fiscal position is Domestic
            * The currency is PLN
        """
        for move in self:
            move.l10n_pl_show_mpp = move.fiscal_position_id.is_domestic and move.currency_id.name == 'PLN'

    @api.depends('l10n_pl_mpp')
    def _compute_l10n_pl_show_mpp_warning(self):
        """
        Warning if MPP not checked when it is mandatory
        """
        for move in self:
            move.l10n_pl_show_mpp_warning = move._l10n_pl_is_mpp_mandatory() and move.l10n_pl_mpp == 'no_mpp'

    def _is_taxable_supply_date_used(self):
        # EXTENDS 'account'
        return self.country_code == 'PL' or super()._is_taxable_supply_date_used()

    def _is_accounting_date_from_taxable_supply_date(self):
        # EXTENDS 'account'
        return self.country_code != 'PL' and super()._is_accounting_date_from_taxable_supply_date()
