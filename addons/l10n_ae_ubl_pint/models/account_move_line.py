from odoo import api, fields, models
from odoo.tools import frozendict

from odoo.addons.l10n_ae_ubl_pint.models.product_template import L10N_AE_GOODS_SERVICE_TYPE_SELECTION


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    l10n_ae_item_type = fields.Selection(
        string='Item Type',
        selection=[
            ('G', 'Goods'),
            ('S', 'Services'),
            ('B', 'Both'),
        ],
        compute='_compute_l10n_ae_item_values',
        store=True,
        readonly=False,
        precompute=True,
    )
    l10n_ae_goods_service_type = fields.Selection(
        string='RCM Goods Type',
        selection=L10N_AE_GOODS_SERVICE_TYPE_SELECTION,
        compute='_compute_l10n_ae_item_values',
        store=True,
        readonly=False,
        precompute=True,
    )
    l10n_ae_hs_code = fields.Char(
        string='HS Code',
        compute='_compute_l10n_ae_item_values',
        store=True,
        readonly=False,
        precompute=True,
    )
    l10n_ae_service_accounting_code = fields.Char(
        string='Service Accounting Code',
        compute='_compute_l10n_ae_item_values',
        store=True,
        readonly=False,
        precompute=True,
    )

    @api.depends(
        'product_id',
        'product_id.l10n_ae_is_good_and_service',
        'product_id.l10n_ae_goods_service_type',
        'product_id.l10n_ae_hs_code',
        'product_id.l10n_ae_service_accounting_code',
    )
    def _compute_l10n_ae_item_values(self):
        """ Follow the product while the invoice is a draft, like l10n_in's HSN/SAC code. """
        for line in self:
            product = line.product_id
            if product and line.display_type == 'product' and line.move_id.country_code == 'AE' and line.parent_state == 'draft':
                line.update({
                    'l10n_ae_item_type': product._l10n_ae_pint_get_item_type(),
                    'l10n_ae_goods_service_type': product.l10n_ae_goods_service_type,
                    'l10n_ae_hs_code': product.l10n_ae_hs_code,
                    'l10n_ae_service_accounting_code': product.l10n_ae_service_accounting_code,
                })

    def _l10n_ae_pint_get_errors(self):
        """ A tax on each line, global discounts included: without one, the export guesses 'E', which
        then lacks its exemption reason code (ibr-167-ae, ibr-168-ae, ibr-169-ae). Only one, as a line
        has one tax category (IBT-151).
        ibr-184-ae/185/186: Goods need an HS code, Services a service accounting code, Both
        one of each. Without an item type (BTAE-13 is 0..1), nothing is required.

        https://docs.peppol.eu/poac/ae/pint-ae/trn-invoice/rule/ibr-186-ae/
        """
        self.ensure_one()
        errors = []
        if self.display_type != 'product':
            return []
        if not self.tax_ids:
            errors.append(frozendict({
                'message': self.env._("Please set a tax on the invoice line(s)."),
                'error_code': 'l10n_ae_pint_line_tax_missing',
                'level': 'danger',
            }))
        if len(self.tax_ids) > 1:
            errors.append(frozendict({
                'message': self.env._("Please set only one tax on the invoice line(s)."),
                'error_code': 'l10n_ae_pint_line_multiple_taxes',
                'level': 'danger',
            }))
        if self.l10n_ae_item_type in ('G', 'B') and not self.l10n_ae_hs_code:
            errors.append(frozendict({
                'message': self.env._("Invoice line(s) for goods should have their HS Code set."),
                'error_code': 'l10n_ae_pint_line_classification_code_missing',
                'level': 'danger',
            }))
        if self.l10n_ae_item_type in ('S', 'B') and not self.l10n_ae_service_accounting_code:
            errors.append(frozendict({
                'message': self.env._("Invoice line(s) for services should have their Service Accounting Code set."),
                'error_code': 'l10n_ae_pint_line_service_accounting_code_missing',
                'level': 'danger',
            }))
        return errors

    def _l10n_ae_get_report_details(self):
        """ The item type, HS code, service accounting code and RCM goods type printed under the line on the
        invoice PDF. Like the XML: nothing without an item type, no HS code on services.
        """
        self.ensure_one()
        if not self.l10n_ae_item_type:
            return ''

        def get_label(field_name):
            return dict(self._fields[field_name]._description_selection(self.env))[self[field_name]]

        details = [self.env._("Goods and Services") if self.l10n_ae_item_type == 'B' else get_label('l10n_ae_item_type')]
        if self.l10n_ae_hs_code and self.l10n_ae_item_type != 'S':
            details.append(self.env._("HS Code: %s", self.l10n_ae_hs_code))
        if self.l10n_ae_service_accounting_code:
            details.append(self.env._("Service Accounting Code: %s", self.l10n_ae_service_accounting_code))
        if self.l10n_ae_goods_service_type:
            details.append(f"{self.l10n_ae_goods_service_type}-{get_label('l10n_ae_goods_service_type')}")
        return f"[{', '.join(details)}]"

    def _get_child_lines(self):
        # EXTENDS account
        move = self.move_id
        if move.country_code != 'AE' or move.currency_id == move.company_currency_id:
            return super()._get_child_lines()
        line = self.with_context(l10n_ae_tax_amounts=move._l10n_ae_get_tax_amount_per_line())
        return super(AccountMoveLine, line)._get_child_lines()

    def _get_collapsed_lines(self, children_lines):
        # EXTENDS account
        res = super()._get_collapsed_lines(children_lines)
        self._l10n_ae_add_tax_amounts(res, children_lines.filtered(lambda line: line.display_type == 'product'))
        return res

    def _get_subsection_lines(self, subsection_line, children_lines):
        # EXTENDS account
        res = super()._get_subsection_lines(subsection_line, children_lines)
        # Not collapsed, each tax group is a subsection row followed by its product rows.
        group_rows = [row for row in res if row['display_type'] == 'line_subsection'] or res
        self._l10n_ae_add_tax_amounts(group_rows, children_lines.filtered(lambda line: line.parent_id == subsection_line))
        return res

    def _get_detailed_lines(self, children_lines, direct_children_lines, subsection_lines):
        # EXTENDS account
        res = super()._get_detailed_lines(children_lines, direct_children_lines, subsection_lines)
        tax_amounts = self.env.context.get('l10n_ae_tax_amounts', {})
        res[0]['l10n_ae_tax_amount'] = sum(tax_amounts.get(line.id, 0.0) for line in children_lines)
        return res

    @api.model
    def _l10n_ae_add_tax_amounts(self, group_rows, lines):
        """ Add the VAT amount in company currency to the rows that print one tax group of the lines each.
        `_get_child_lines` passes the amounts in the context.
        """
        tax_amounts = self.env.context.get('l10n_ae_tax_amounts', {})
        amounts = []
        for taxes, group in lines.grouped('tax_ids').items():
            # account skips the empty groups
            if sum(group.mapped('price_subtotal')) or sum(group.mapped('price_total')) or any(taxes.mapped('tax_label')):
                amounts.append(sum(tax_amounts.get(line.id, 0.0) for line in group))
        for row, amount in zip(group_rows, amounts or [0.0]):
            row['l10n_ae_tax_amount'] = amount
